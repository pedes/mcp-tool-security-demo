"""Exercises scripts/demo_proof.py against an in-process stand-in for the gateway and backend.

This checks the proof script's own logic only. It is not evidence that the real gateway
enforces anything; that evidence comes from running the script against Omni Gateway.
"""
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'apps/orders-api/src/main/java'))
import demo_proof  # noqa: E402

TOOLS = {'list_orders': 'orders_get_orders', 'get_order': 'orders_get_orders_orderid',
         'get_shipment': 'orders_get_orders_orderid_shipment', 'cancel_order': 'orders_post_orders_orderid_cancel'}


class FakeBackend:
    """Same business rules as OrdersService, small enough to read in a test."""
    def __init__(self, leak=False):
        self.leak = leak
        self.reset()

    def reset(self):
        self.orders = {'ORD-101': 'PROCESSING', 'ORD-102': 'SHIPPED', 'ORD-103': 'CANCELLED'}
        self.keys, self.audit = {}, []

    def cancel(self, actor, order_id, key):
        if key in self.keys:
            out = {'order': {'orderId': order_id, 'status': self.orders[order_id]}, 'replayed': True}
        elif self.orders[order_id] == 'SHIPPED':
            out = {'error': 'ORDER_ALREADY_SHIPPED', 'message': 'Shipped orders cannot be cancelled'}
        else:
            self.orders[order_id] = 'CANCELLED'
            self.keys[key] = order_id
            out = {'order': {'orderId': order_id, 'status': 'CANCELLED'}, 'replayed': False}
        self.audit.append({'sequence': len(self.audit) + 1, 'actor': actor, 'method': 'POST',
                           'path': f'/api/orders/{order_id}/cancel', 'status': 409 if 'error' in out else 200,
                           'outcome': out.get('error', 'CANCELLED')})
        return out


def make_handler(backend):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, body, status=200):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Mcp-Session-Id', 'session-1')
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == '/admin/audit':
                return self.reply({'events': backend.audit})
            self.reply({}, 404)

        def do_POST(self):
            length = int(self.headers.get('Content-Length', 0))
            raw = self.rfile.read(length) if length else b''
            if self.path == '/admin/reset':
                backend.reset()
                return self.reply({'reset': True})
            role = self.headers.get('Authorization', '').removeprefix('Bearer ')
            if role not in ('reader', 'supervisor'):
                return self.reply({'error': 'unauthorized'}, 401)
            msg = json.loads(raw)
            if 'id' not in msg:
                self.send_response(202)
                self.end_headers()
                return
            allowed = set(TOOLS.values()) - ({TOOLS['cancel_order']} if role == 'reader' else set())
            if msg['method'] == 'initialize':
                return self.reply({'jsonrpc': '2.0', 'id': msg['id'], 'result': {'protocolVersion': '2025-06-18'}})
            if msg['method'] == 'tools/list':
                return self.reply({'jsonrpc': '2.0', 'id': msg['id'], 'result': {'tools': [{'name': n} for n in sorted(TOOLS.values())]}})  # like mcp-access-control 1.0.2: discovery is not filtered
            name, args = msg['params']['name'], msg['params']['arguments']
            if name not in allowed and not backend.leak:
                return self.reply({'jsonrpc': '2.0', 'id': msg['id'], 'error': {'code': -32008, 'message': f'Access denied to: {name}'}})
            if name == TOOLS['cancel_order']:
                body = backend.cancel('support.' + role, args['orderId'], args['Idempotency-Key'])
            else:
                body = {'orderId': args['orderId'], 'status': backend.orders[args['orderId']]}
            return self.reply({'jsonrpc': '2.0', 'id': msg['id'], 'result': {'content': [{'type': 'text', 'text': json.dumps(body)}]}})
    return Handler


class DemoProofTests(unittest.TestCase):
    def run_proof(self, leak=False):
        backend = FakeBackend(leak)
        server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(backend))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{server.server_port}'
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / '.local/tokens').mkdir(parents=True)
            (tmp / '.local/tokens/reader.jwt').write_text('reader')
            (tmp / '.local/tokens/supervisor.jwt').write_text('supervisor')
            (tmp / '.local/demo.env').write_text(f'MCP_RESOURCE={base}/mcp\nBACKEND_URL={base}\nDEMO_RESET_SECRET=x\n')
            bindings = {k: {'name': v, 'arguments': {'orderId': '${orderId}'}} for k, v in TOOLS.items()}
            bindings['cancel_order']['arguments']['Idempotency-Key'] = '${idempotencyKey}'
            (tmp / 'bindings.json').write_text(json.dumps(bindings))
            args = SimpleNamespace(url=None, bindings=str(tmp / 'bindings.json'), pause=False, no_reset=False)
            with mock.patch.object(demo_proof, 'ROOT', tmp), mock.patch('builtins.print'):
                code = demo_proof.Proof(args).run()
        server.shutdown()
        server.server_close()
        return code, backend

    def test_all_six_steps_pass_when_policies_enforce(self):
        code, backend = self.run_proof()
        self.assertEqual(code, 0)
        self.assertEqual(backend.orders['ORD-101'], 'CANCELLED')
        self.assertEqual(backend.orders['ORD-102'], 'SHIPPED')
        self.assertEqual([e['actor'] for e in backend.audit if e['outcome'] == 'CANCELLED'], ['support.supervisor', 'support.supervisor'])

    def test_proof_fails_when_the_gateway_lets_the_reader_cancel(self):
        code, backend = self.run_proof(leak=True)
        self.assertEqual(code, 1)
        self.assertIn('support.reader', [e['actor'] for e in backend.audit])


if __name__ == '__main__':
    unittest.main()
