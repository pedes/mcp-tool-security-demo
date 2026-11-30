#!/usr/bin/env python3
"""Small MCP Streamable HTTP diagnostic client. No agent or model required."""
import argparse,json,urllib.request,urllib.error
from pathlib import Path
from secure_http import open_request,validate_url
def decode_response(raw,content_type):
    text=raw.decode('utf-8')
    if not text.strip():return None
    if 'text/event-stream' not in content_type:
        try:return json.loads(text)
        except json.JSONDecodeError:return {'transportBody':text[:512]}
    events=[];lines=[]
    for line in text.replace('\r\n','\n').split('\n')+['']:
        if line.startswith('data:'):lines.append(line[5:].lstrip())
        elif line=='' and lines:
            try:events.append(json.loads('\n'.join(lines)))
            except json.JSONDecodeError:pass
            lines=[]
    return events
class MCPClient:
    def __init__(self,url,token=None):
        validate_url(url)
        self.url=url;self.token=token;self.session=None;self.protocol='2025-06-18';self.sequence=0
    def request(self,method,params=None,notification=False):
        self.sequence+=1;data={'jsonrpc':'2.0','method':method}
        if not notification:data['id']=self.sequence
        if params is not None:data['params']=params
        headers={'Content-Type':'application/json','Accept':'application/json, text/event-stream','MCP-Protocol-Version':self.protocol}
        if self.token:headers['Authorization']='Bearer '+self.token
        if self.session:headers['Mcp-Session-Id']=self.session
        req=urllib.request.Request(self.url,data=json.dumps(data).encode(),headers=headers)
        try:r=open_request(req,timeout=30)
        except urllib.error.HTTPError as e:r=e
        with r:
            if r.headers.get('Mcp-Session-Id'):self.session=r.headers['Mcp-Session-Id']
            decoded=decode_response(r.read(),r.headers.get('Content-Type',''))
            if isinstance(decoded,list):decoded=next((x for x in decoded if x.get('id')==data.get('id')),None)
            return r.status,decoded
    def initialize(self):
        status,response=self.request('initialize',{'protocolVersion':self.protocol,'capabilities':{},'clientInfo':{'name':'mcp-tool-security-client','version':'1.0.0'}})
        if status!=200 or not response or 'result' not in response:raise RuntimeError('MCP initialization failed; check authentication and protocol configuration')
        selected=response['result'].get('protocolVersion')
        if selected!=self.protocol:raise RuntimeError('Server negotiated an unverified protocol version: '+str(selected))
        status,_=self.request('notifications/initialized',notification=True)
        if status not in [200,202,204]:raise RuntimeError('MCP initialized notification failed')
    def tools(self):
        tools=[];cursor=None
        while True:
            status,r=self.request('tools/list',{'cursor':cursor} if cursor else {})
            if status!=200 or not r or 'result' not in r:raise RuntimeError('Tool discovery failed')
            tools.extend(r['result'].get('tools',[]));cursor=r['result'].get('nextCursor')
            if not cursor:return tools
    def call(self,name,arguments):return self.request('tools/call',{'name':name,'arguments':arguments})
def main():
    p=argparse.ArgumentParser();p.add_argument('--url',required=True);p.add_argument('--token-file',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    client=MCPClient(a.url,Path(a.token_file).read_text().strip());client.initialize();catalog=client.tools();Path(a.out).write_text(json.dumps(catalog,indent=2)+'\n');print('Captured tool schemas without recording credentials.')
if __name__=='__main__':main()
