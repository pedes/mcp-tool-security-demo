#!/usr/bin/env python3
"""Anypoint Platform helper for the demo, using a Connected App (client credentials).

Credentials are read from ~/.mcp-demo/anypoint.env (ANYPOINT_CLIENT_ID, ANYPOINT_CLIENT_SECRET,
optional ANYPOINT_ORG_ID, ANYPOINT_ENV_NAME, ANYPOINT_BASE_URL). Nothing secret is printed or written
inside the repository.

Subcommands:
  whoami              Organization and environment ids for the gateway registration.
  apis                API instances in the environment.
  policies API_ID     Policies applied to one API instance, in order.
  templates [FILTER]  Policy templates available to the org (asset ids and versions).
  capture API_ID      Write redacted instance and policy configuration to .local/captured/.
  apply FILE API_ID   Apply the policies listed in a JSON file (see platform/policies.json).
  publish-oas         Publish api/orders-api.yaml to this org's Exchange (server URL = BACKEND_URL/api).
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CRED_FILE = Path(os.environ.get('ANYPOINT_ENV_FILE', Path.home() / '.mcp-demo' / 'anypoint.env'))
SECRET_KEYS = ('secret', 'password', 'token', 'key')


def load_creds():
    if not CRED_FILE.exists():
        sys.exit(f'Missing {CRED_FILE}. Create it with ANYPOINT_CLIENT_ID and ANYPOINT_CLIENT_SECRET.')
    if CRED_FILE.stat().st_mode & 0o077:
        sys.exit(f'{CRED_FILE} is readable by other users. Run: chmod 600 {CRED_FILE}')
    env = dict(line.strip().split('=', 1) for line in CRED_FILE.read_text().splitlines()
               if '=' in line and not line.lstrip().startswith('#'))
    for k in ('ANYPOINT_CLIENT_ID', 'ANYPOINT_CLIENT_SECRET'):
        if not env.get(k):
            sys.exit(f'{k} is missing in {CRED_FILE}')
    return env


class Anypoint:
    def __init__(self, env):
        self.base = env.get('ANYPOINT_BASE_URL', 'https://anypoint.mulesoft.com').rstrip('/')
        if not self.base.startswith('https://'):
            sys.exit('ANYPOINT_BASE_URL must use HTTPS')
        body = urllib.parse.urlencode({'grant_type': 'client_credentials',
                                       'client_id': env['ANYPOINT_CLIENT_ID'],
                                       'client_secret': env['ANYPOINT_CLIENT_SECRET']}).encode()
        token = self._send('POST', '/accounts/api/v2/oauth2/token', body,
                           {'Content-Type': 'application/x-www-form-urlencoded'}, auth=False)
        self.token = token['access_token']
        self.org = env.get('ANYPOINT_ORG_ID') or self._org_from_me()
        self.env_name = env.get('ANYPOINT_ENV_NAME', 'Sandbox')
        self.env_id = self._env_id()

    def _send(self, method, path, body=None, headers=None, auth=True):
        h = {'Accept': 'application/json', **(headers or {})}
        if auth:
            h['Authorization'] = 'Bearer ' + self.token
        req = urllib.request.Request(self.base + path, data=body, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            detail = e.read()[:600].decode('utf-8', 'replace')
            sys.exit(f'{method} {path} failed with HTTP {e.code}: {detail}')

    def get(self, path):
        return self._send('GET', path)

    def post(self, path, payload):
        return self._send('POST', path, json.dumps(payload).encode(), {'Content-Type': 'application/json'})

    def _org_from_me(self):
        me = self.get('/accounts/api/me')
        org = (me.get('client') or {}).get('org_id') or ((me.get('user') or {}).get('organization') or {}).get('id')
        if not org:
            sys.exit('Could not read the organization id; set ANYPOINT_ORG_ID in the credentials file')
        return org

    def _env_id(self):
        envs = self.get(f'/accounts/api/organizations/{self.org}/environments').get('data', [])
        for e in envs:
            if e.get('name') == self.env_name:
                return e['id']
        sys.exit(f'Environment {self.env_name} not found. Available: {[e.get("name") for e in envs]}')

    @property
    def apim(self):
        return f'/apimanager/api/v1/organizations/{self.org}/environments/{self.env_id}'


def redact(value):
    if isinstance(value, dict):
        # A {"key": "x-backend-key", "value": "..."} pair, as in header-injection, carries the secret under "value".
        named = str(value.get('key', '')).lower()
        pair_secret = 'value' in value and any(s in named for s in SECRET_KEYS)
        return {k: ('<redacted>' if (any(s in k.lower() for s in SECRET_KEYS) or (pair_secret and k == 'value'))
                    and isinstance(v, str) else redact(v))
                for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def show(value):
    print(json.dumps(redact(value), indent=2))


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'):
        print(__doc__)
        return
    cmd, args = sys.argv[1], sys.argv[2:]
    ap = Anypoint(load_creds())
    if cmd == 'whoami':
        show({'organizationId': ap.org, 'environmentName': ap.env_name, 'environmentId': ap.env_id})
    elif cmd == 'apis':
        data = ap.get(ap.apim + '/apis?limit=100')
        rows = [{'id': i.get('id'), 'assetId': asset.get('assetId'), 'version': i.get('productVersion'),
                 'technology': i.get('technology'), 'instanceLabel': i.get('instanceLabel'),
                 'endpoint': (i.get('endpoint') or {}).get('proxyUri') or (i.get('endpoint') or {}).get('uri')}
                for asset in data.get('assets', []) for i in asset.get('apis', [])]
        show(rows)
    elif cmd == 'policies':
        show(ap.get(f'{ap.apim}/apis/{args[0]}/policies'))
    elif cmd == 'templates':
        flt = (args[0] if args else '').lower()
        data = ap.get(f'/apimanager/xapi/v1/organizations/{ap.org}/exchange-policy-templates'
                      f'?environmentId={ap.env_id}&includeAllVersions=false&latest=true')
        rows = [{'groupId': t.get('groupId'), 'assetId': t.get('assetId'), 'version': t.get('version'),
                 'name': t.get('name')} for t in (data if isinstance(data, list) else data.get('templates', data.get('data', [])))]
        show([r for r in rows if flt in json.dumps(r).lower()])
    elif cmd == 'capture':
        api_id = args[0]
        out = ROOT / '.local' / 'captured'
        out.mkdir(parents=True, exist_ok=True)
        (out / 'api-instance.json').write_text(json.dumps(redact(ap.get(f'{ap.apim}/apis/{api_id}')), indent=2) + '\n')
        (out / 'policies.json').write_text(json.dumps(redact(ap.get(f'{ap.apim}/apis/{api_id}/policies')), indent=2) + '\n')
        print(f'Captured redacted configuration to {out.relative_to(ROOT)}/')
    elif cmd == 'apply':
        spec = json.loads(Path(args[0]).read_text())
        api_id = args[1]
        values = dict(line.split('=', 1) for line in (ROOT / '.local/demo.env').read_text().splitlines() if '=' in line)
        bindings_file = ROOT / 'platform/tool-bindings.json'
        if bindings_file.exists():
            bindings = json.loads(bindings_file.read_text())
            for tool in ('list_orders', 'get_order', 'get_shipment', 'cancel_order'):
                if tool in bindings:
                    values['TOOL_' + tool.upper()] = bindings[tool]['name']
        existing = {(p.get('template') or {}).get('assetId') or p.get('assetId')
                    for p in (ap.get(f'{ap.apim}/apis/{api_id}/policies') or {}).get('policies', [])}
        for policy in spec['policies']:
            if policy['assetId'] in existing:
                print(f'Skip {policy["assetId"]}: already applied. Remove it in API Manager to re-apply.')
                continue
            text = json.dumps(policy['configurationData'])
            allowed = set(policy.get('secrets', []))  # only the backend key, and only where a policy declares it
            for k, v in values.items():
                if ('SECRET' in k or 'PASSWORD' in k) and k not in allowed:
                    continue
                text = text.replace('${' + k + '}', v)
            if '${' in text:
                sys.exit(f'Unresolved placeholder in {policy["assetId"]}: {text}')
            body = {'groupId': policy.get('groupId', '68ef9520-24e9-4cf2-b2f5-620025690913'),
                    'assetId': policy['assetId'], 'assetVersion': policy['assetVersion'],
                    'configurationData': json.loads(text), 'pointcutData': policy.get('pointcutData')}
            result = ap.post(f'{ap.apim}/apis/{api_id}/policies', body)
            print(f'Applied {policy["assetId"]} {policy["assetVersion"]} as policy {result.get("id")}')
        # The MCP Bridge adds its own policies (mcp-support, transcoding) first; they answer initialize and
        # tools/list before authentication runs. Move the policies named in "first" ahead of them.
        first = spec.get('first', [])
        if first:
            current = ap.get(f'{ap.apim}/apis/{api_id}/policies')
            current = current.get('policies', current) if isinstance(current, dict) else current
            name = lambda p: (p.get('template') or {}).get('assetId') or p.get('assetId')
            ranked = sorted(current, key=lambda p: (first.index(name(p)) if name(p) in first else len(first), p['order']))
            ap._send('PATCH', f'{ap.apim}/apis/{api_id}/policies',
                     json.dumps([{'id': p['policyId'], 'order': n + 1} for n, p in enumerate(ranked)]).encode(),
                     {'Content-Type': 'application/json'})
            print('Policy order:', ', '.join(name(p) for p in ranked))
        # The bridge's transcoding router appends a path to the base path (it creates "/mcp", so the endpoint was
        # /mcp/mcp). "/" makes the endpoint equal the base path, which is what JWT Validation advertises as the
        # protected resource. The Terraform provider does not expose this setting, so enforce it here.
        transcoding = (spec.get('bridge') or {}).get('transcodingPath')
        if transcoding is not None:
            current = ap.get(f'{ap.apim}/apis/{api_id}/policies')
            current = current.get('policies', current) if isinstance(current, dict) else current
            for p in current:
                if ((p.get('template') or {}).get('assetId') or p.get('assetId')) != 'mcp-transcoding-router':
                    continue
                cfg = ap.get(f'{ap.apim}/apis/{api_id}/policies/{p["policyId"]}').get('configurationData') or {}
                if cfg.get('transcodingPath') != transcoding:
                    cfg['transcodingPath'] = transcoding
                    ap._send('PATCH', f'{ap.apim}/apis/{api_id}/policies/{p["policyId"]}',
                             json.dumps({'configurationData': cfg}).encode(), {'Content-Type': 'application/json'})
                print(f'Bridge transcoding path: {transcoding}')
    elif cmd == 'publish-oas':
        import uuid
        values = dict(line.split('=', 1) for line in (ROOT / '.local/demo.env').read_text().splitlines() if '=' in line)
        spec = (ROOT / 'api/orders-api.yaml').read_text().replace(
            'https://replace-with-orders-app.cloudhub.io/api', values['BACKEND_URL'] + '/api')
        asset, version = 'mcp-security-orders-api-spec', '1.0.0'  # the Mule app owns mcp-security-orders-api
        fields = {'name': 'MCP Security Orders API', 'type': 'rest-api',
                  'properties.mainFile': 'orders-api.yaml', 'properties.apiVersion': 'v1'}
        boundary = uuid.uuid4().hex
        parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k, v in fields.items()]
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="files.oas.yaml"; filename="orders-api.yaml"\r\n'
                     f'Content-Type: application/yaml\r\n\r\n{spec}\r\n--{boundary}--\r\n')
        result = ap._send('POST', f'/exchange/api/v2/organizations/{ap.org}/assets/{ap.org}/{asset}/{version}',
                          ''.join(parts).encode(), {'Content-Type': f'multipart/form-data; boundary={boundary}',
                                                    'x-sync-publication': 'true'})
        print(json.dumps({'assetId': asset, 'version': version, 'groupId': ap.org,
                          'status': result.get('status') if isinstance(result, dict) else None}, indent=2))
    else:
        sys.exit(f'Unknown command {cmd}. Use --help.')


if __name__ == '__main__':
    main()
