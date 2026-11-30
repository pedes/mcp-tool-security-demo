#!/usr/bin/env python3
"""Turn the MCP Access Control (Cedar) policy off or on for the demo, and measure how long the local
gateway takes to enforce the change.

  python3 scripts/access_control.py status
  python3 scripts/access_control.py off      # Act 1: JWT Validation stays, per-tool authorization goes
  python3 scripts/access_control.py on       # Act 2: apply the policy from platform/policies.json

"off" removes the policy instance; "on" applies it again with the same configuration and puts JWT
Validation first, as `anypoint.py apply` does. Both then probe the gateway once a second with the
reader's token, calling cancel_order on ORD-102 (already shipped, so the probe can never change an
order): -32008 means the policy is enforced, a backend 409 means it is not. The time until the probe
flips is the propagation delay. The probe adds rows to the backend audit; reset before each act.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from anypoint import Anypoint, load_creds  # noqa: E402
from mcp_client import MCPClient  # noqa: E402

ASSET = 'mcp-access-control'


def api_id():
    bindings = json.loads((ROOT / 'platform/tool-bindings.json').read_text())
    src = bindings.get('apiId') or ''
    if src:
        return str(src)
    for line in (ROOT / '.local/demo.env').read_text().splitlines():
        if line.startswith('API_ID='):
            return line.split('=', 1)[1]
    sys.exit('Set API_ID in .local/demo.env to the MCP API instance id (python3 scripts/anypoint.py apis).')


def policies(ap, api):
    data = ap.get(f'{ap.apim}/apis/{api}/policies')
    return data.get('policies', data) if isinstance(data, dict) else data


def name(p):
    return (p.get('template') or {}).get('assetId') or p.get('assetId')


def probe(url, token):
    """True when the gateway denies the reader's cancel_order, False when the call reaches the backend."""
    c = MCPClient(url, token)
    c.initialize()
    _, r = c.call('cancel_order', {'orderId': 'ORD-102', 'Idempotency-Key': f'probe-{int(time.time() * 1000)}'})
    return r is not None and 'error' in r and r['error'].get('code') == -32008


def wait_for(expected, timeout=180):
    url = next(l.split('=', 1)[1] for l in (ROOT / '.local/demo.env').read_text().splitlines()
               if l.startswith('MCP_RESOURCE='))
    token = (ROOT / '.local/tokens/reader.jwt').read_text().strip()
    start = time.time()
    while time.time() - start < timeout:
        try:
            if probe(url, token) == expected:
                return time.time() - start
        except Exception as e:  # gateway reloading, expired token
            print(f'  probe: {e}')
        time.sleep(1)
    return None


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'status'
    ap = Anypoint(load_creds())
    api = api_id()
    current = [p for p in policies(ap, api) if name(p) == ASSET]
    if cmd == 'status':
        print(f'{ASSET}: {"APPLIED as " + str(current[0]["policyId"]) if current else "NOT APPLIED"}')
        return
    if cmd == 'off':
        for p in current:
            ap._send('DELETE', f'{ap.apim}/apis/{api}/policies/{p["policyId"]}')
            print(f'Removed {ASSET} policy {p["policyId"]} at {time.strftime("%H:%M:%S")}')
        expected = False
    elif cmd == 'on':
        if current:
            print(f'{ASSET} already applied')
        else:
            spec = json.loads((ROOT / 'platform/policies.json').read_text())
            one = {**spec, 'policies': [x for x in spec['policies'] if x['assetId'] == ASSET]}
            tmp = ROOT / '.local/policy-access-control.json'
            tmp.write_text(json.dumps(one))
            subprocess.run([sys.executable, str(ROOT / 'scripts/anypoint.py'), 'apply', str(tmp), api], check=True)
            print(f'Applied {ASSET} at {time.strftime("%H:%M:%S")}')
        expected = True
    else:
        sys.exit('Use status, off or on')
    took = wait_for(expected)
    state = 'enforced' if expected else 'not enforced'
    print(f'Gateway reports the policy {state} after {took:.1f} s' if took is not None
          else 'Gateway did not change within 180 s')


if __name__ == '__main__':
    main()
