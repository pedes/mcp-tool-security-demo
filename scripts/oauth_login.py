#!/usr/bin/env python3
"""Authorization Code + PKCE through a browser, with a loopback callback."""
import argparse,base64,hashlib,json,os,secrets,time,urllib.parse,urllib.request,webbrowser
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
from secure_http import open_request,validate_url
def challenge(verifier):return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).rstrip(b'=').decode('ascii')
def valid_callback(query,state):
    p=urllib.parse.parse_qs(query)
    if not secrets.compare_digest(p.get('state',[''])[0],state):raise ValueError('OAuth state mismatch')
    if 'error' in p:raise ValueError('Authorization server rejected the request')
    if len(p.get('code',[]))!=1:raise ValueError('Missing authorization code')
    return p['code'][0]
def main():
    p=argparse.ArgumentParser();p.add_argument('--issuer',required=True);p.add_argument('--resource',required=True);p.add_argument('--client-id',default='mcp-presentation-client');p.add_argument('--scope',default='openid orders:read');p.add_argument('--out',required=True);p.add_argument('--port',type=int,default=8765);p.add_argument('--force',action='store_true',help='Replace an existing token file');a=p.parse_args()
    issuer=a.issuer.rstrip('/');u=validate_url(issuer);validate_url(a.resource)
    if u.query:p.error('Issuer must not contain a query')
    with open_request(issuer+'/.well-known/openid-configuration',timeout=20) as r:metadata=json.load(r)
    if metadata.get('issuer')!=issuer:raise SystemExit('Discovery issuer mismatch')
    for k in ['authorization_endpoint','token_endpoint']:
        e=urllib.parse.urlparse(metadata[k])
        if (e.scheme,e.netloc)!=(u.scheme,u.netloc):raise SystemExit('Cross-origin OAuth endpoint requires explicit configuration review')
    verifier=secrets.token_urlsafe(64);state=secrets.token_urlsafe(32);redirect=f'http://127.0.0.1:{a.port}/callback';result={}
    class Callback(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if urllib.parse.urlparse(self.path).path!='/callback':self.send_error(404);return
            try:result['code']=valid_callback(urllib.parse.urlparse(self.path).query,state)
            except ValueError:self.send_error(400,'OAuth callback rejected');return
            self.send_response(200);self.send_header('Content-Type','text/plain');self.end_headers();self.wfile.write(b'Authorization received. You can close this tab.')
    query=urllib.parse.urlencode({'response_type':'code','client_id':a.client_id,'redirect_uri':redirect,'scope':a.scope,'state':state,'code_challenge':challenge(verifier),'code_challenge_method':'S256','resource':a.resource,'prompt':'login'})
    with HTTPServer(('127.0.0.1',a.port),Callback) as server:
        server.timeout=1;webbrowser.open(metadata['authorization_endpoint']+'?'+query)
        print('Opened the authorization page. Sign in as the desired demo user. Callback listening on loopback.')
        deadline=time.monotonic()+180
        while 'code' not in result and time.monotonic()<deadline:server.handle_request()
    if 'code' not in result:raise SystemExit('OAuth callback timed out')
    body=urllib.parse.urlencode({'grant_type':'authorization_code','client_id':a.client_id,'code':result['code'],'redirect_uri':redirect,'code_verifier':verifier,'resource':a.resource}).encode()
    request=urllib.request.Request(metadata['token_endpoint'],data=body,headers={'Content-Type':'application/x-www-form-urlencoded'})
    with open_request(request,timeout=20) as r:tokens=json.load(r)
    if not tokens.get('access_token'):raise SystemExit('No access token returned')
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True)
    if a.force and out.exists():out.unlink()
    fd=os.open(out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:f.write(tokens['access_token'])
    print('Access token stored privately. Refresh and ID tokens were not persisted.')
if __name__=='__main__':main()
