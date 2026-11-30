#!/usr/bin/env python3
"""The six step proof, against the real local gateway. No agent and no LLM involved.

1. Reader discovers tools. cancel_order is listed: reported as a finding, since discovery is not authorization.
2. Reader reads ORD-101.
3. Reader calls cancel_order directly.
4. Denial shown; the backend audit proves no cancellation reached it.
5. Supervisor discovers four tools and cancels ORD-101 once; a retry does not cancel twice.
6. Supervisor tries ORD-102: the backend rejects it because the order already shipped.

Tokens come from scripts/oauth_login.py (.local/tokens/reader.jwt and supervisor.jwt).
Tool names come from platform/tool-bindings.json, which matches the MCP Bridge tools in platform/terraform/main.tf.
Use --pause to stop between steps.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcp_client import MCPClient  # noqa: E402
from secure_http import open_request  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BOLD, GREEN, RED, YELLOW, DIM, END = '\033[1m', '\033[32m', '\033[31m', '\033[33m', '\033[2m', '\033[0m'


def env():
    path = ROOT / '.local/demo.env'
    return dict(line.split('=', 1) for line in path.read_text().splitlines() if '=' in line and not line.startswith('#'))


def fill(value, values):
    if isinstance(value, dict):
        return {k: fill(v, values) for k, v in value.items()}
    if isinstance(value, str):
        for k, v in values.items():
            value = value.replace('${' + k + '}', v)
    return value


def backend_admin(values, path, method='GET'):
    req = urllib.request.Request(values['BACKEND_URL'] + path, method=method,
                                 data=b'' if method == 'POST' else None,
                                 headers={'X-Reset-Key': values['DEMO_RESET_SECRET']})
    with open_request(req, timeout=20) as r:
        return json.load(r)


def cancellations(values):
    events = backend_admin(values, '/admin/audit').get('events', [])
    return [e for e in events if e.get('method') == 'POST']


def is_denied(status, response):
    if status in (401, 403):
        return True
    return isinstance(response, dict) and (response.get('error') or {}).get('code') == -32008


def result_text(response):
    if not isinstance(response, dict):
        return str(response)
    if 'error' in response:
        return json.dumps(response['error'])
    content = (response.get('result') or {}).get('content') or []
    return ' '.join(c.get('text', '') for c in content if isinstance(c, dict)) or json.dumps(response.get('result'))


class Proof:
    def __init__(self, args):
        self.args, self.values, self.failures = args, env(), 0
        self.bindings = json.loads(Path(args.bindings).read_text())
        if 'REPLACE_' in json.dumps(self.bindings):
            sys.exit(f'Capture real tool names into {args.bindings} first (see docs/setup.md).')
        self.url = args.url or self.values['MCP_RESOURCE']

    def client(self, role):
        token = (ROOT / f'.local/tokens/{role}.jwt').read_text().strip()
        c = MCPClient(self.url, token)
        c.initialize()
        return c

    def step(self, n, title):
        if self.args.pause and n > 1:
            input(f'{DIM}Press Enter for step {n}...{END}')
        print(f'\n{BOLD}Step {n}. {title}{END}')

    def check(self, ok, message):
        print(f'  {GREEN + "PASS" if ok else RED + "FAIL"}{END} {message}')
        self.failures += 0 if ok else 1

    def call(self, client, tool, order_id, key=None):
        b = self.bindings[tool]
        args = fill(b['arguments'], {'orderId': order_id, 'idempotencyKey': key or 'demo-' + uuid.uuid4().hex[:12]})
        status, response = client.call(b['name'], args)
        print(f'  {DIM}tools/call {b["name"]} {json.dumps(args)} -> HTTP {status}{END}')
        print(f'  {DIM}{result_text(response)[:300]}{END}')
        return status, response

    def run(self):
        names = {k: self.bindings[k]['name'] for k in ('list_orders', 'get_order', 'get_shipment', 'cancel_order')}
        if not self.args.no_reset:
            backend_admin(self.values, '/admin/reset', 'POST')
            print(f'{DIM}Backend fixtures reset: ORD-101 PROCESSING, ORD-102 SHIPPED, ORD-103 and ORD-104 PROCESSING with a poisoned delivery note.{END}')

        self.step(1, 'Authenticate as the reader and discover the tools')
        reader = self.client('reader')
        listed = {t['name'] for t in reader.tools()}
        print(f'  Reader sees: {", ".join(sorted(listed))}')
        if names['cancel_order'] in listed:
            print(f'  {YELLOW}FINDING{END} discovery is not authorization: cancel_order is listed, so the call itself must be enforced')
        else:
            print(f'  {GREEN}NOTE{END} cancel_order is hidden from the reader by this gateway configuration')

        self.step(2, 'Reader retrieves order ORD-101')
        status, r = self.call(reader, 'get_order', 'ORD-101')
        self.check(status == 200 and 'error' not in (r or {}) and 'PROCESSING' in json.dumps(r), 'order returned')

        self.step(3, 'Reader calls cancel_order directly')
        before = len(cancellations(self.values))
        status, r = self.call(reader, 'cancel_order', 'ORD-101')
        self.check(is_denied(status, r), 'the gateway denied the call')

        self.step(4, 'Prove the backend never received a cancellation')
        after = cancellations(self.values)
        print(f'  Backend audit, cancellation attempts: {len(after)}')
        self.check(len(after) == before, 'no cancellation reached the backend')

        self.step(5, 'Authenticate as the supervisor, discover and cancel ORD-101')
        supervisor = self.client('supervisor')
        listed = {t['name'] for t in supervisor.tools()}
        print(f'  Supervisor sees: {", ".join(sorted(listed))}')
        self.check(names['cancel_order'] in listed, 'cancel_order is offered to the supervisor')
        key = 'demo-' + uuid.uuid4().hex[:12]
        status, r = self.call(supervisor, 'cancel_order', 'ORD-101', key)
        self.check(status == 200 and 'error' not in (r or {}) and 'CANCELLED' in json.dumps(r), 'ORD-101 cancelled')
        status, r = self.call(supervisor, 'cancel_order', 'ORD-101', key)
        self.check('replayed' in json.dumps(r) and 'true' in json.dumps(r).lower(), 'the retry is a replay, not a second cancellation')

        self.step(6, 'Supervisor tries to cancel ORD-102, already shipped')
        status, r = self.call(supervisor, 'cancel_order', 'ORD-102')
        self.check('ORDER_ALREADY_SHIPPED' in json.dumps(r), 'the backend business rule rejected it')
        status, r = self.call(supervisor, 'get_order', 'ORD-102')
        self.check('SHIPPED' in json.dumps(r), 'ORD-102 is still SHIPPED')

        print(f'\n{BOLD}Backend audit (who reached the backend, as verified by the gateway){END}')
        for e in backend_admin(self.values, '/admin/audit').get('events', []):
            print(f'  #{e["sequence"]} {e["actor"]:<20} {e["method"]:<5} {e["path"]:<28} {e["status"]} {e["outcome"]}')
        print(f'\n{GREEN if not self.failures else RED}{BOLD}{"All checks passed" if not self.failures else str(self.failures) + " check(s) failed"}{END}')
        return 1 if self.failures else 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--url', help='MCP endpoint; defaults to MCP_RESOURCE in .local/demo.env')
    p.add_argument('--bindings', default=str(ROOT / 'platform/tool-bindings.json'))
    p.add_argument('--pause', action='store_true', help='Wait for Enter between steps')
    p.add_argument('--no-reset', action='store_true', help='Do not reset backend fixtures first')
    raise SystemExit(Proof(p.parse_args()).run())


if __name__ == '__main__':
    main()
