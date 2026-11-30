import importlib.util,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from oauth_login import challenge,valid_callback
from mcp_client import decode_response
from secure_http import validate_url,open_request
class HelperTests(unittest.TestCase):
    def test_pkce_rfc7636_vector(self):
        self.assertEqual(challenge('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk'),'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM')
    def test_callback_requires_state(self):
        with self.assertRaises(ValueError):valid_callback('code=x&state=wrong','expected')
    def test_callback_rejects_error(self):
        with self.assertRaises(ValueError):valid_callback('error=access_denied&state=ok','ok')
    def test_callback_accepts_valid_state(self):self.assertEqual(valid_callback('code=abc&state=ok','ok'),'abc')
    def test_sse_multiline(self):self.assertEqual(decode_response(b'data: {"id":1,\ndata: "result":{}}\n\n','text/event-stream'),[{'id':1,'result':{}}])
    def test_sse_keepalive(self):self.assertEqual(decode_response(b': keepalive\n\ndata: {"id":2}\n\n','text/event-stream'),[{'id':2}])
    def test_json_denial_is_retained(self):self.assertEqual(decode_response(b'{"error":{"code":-32008}}','application/json')['error']['code'],-32008)
    def test_credentials_require_https(self):
        with self.assertRaises(ValueError):validate_url('http://example.com/mcp')
        with self.assertRaises(ValueError):validate_url('https://user:secret@example.com/mcp')
    def test_loopback_development_allowed(self):self.assertEqual(validate_url('http://127.0.0.1:8080/mcp').hostname,'127.0.0.1')
    def test_bearer_request_does_not_follow_redirect(self):
        import threading,urllib.request,urllib.error
        from http.server import BaseHTTPRequestHandler,HTTPServer
        visited=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                visited.append(self.path)
                self.send_response(302);self.send_header('Location','/target');self.end_headers()
        with HTTPServer(('127.0.0.1',0),Handler) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                request=urllib.request.Request(f'http://127.0.0.1:{server.server_port}/source',headers={'Authorization':'Bearer synthetic-test-only'})
                with self.assertRaises(urllib.error.HTTPError):open_request(request,timeout=2)
                self.assertEqual(visited,['/source'])
            finally:server.shutdown();thread.join()
if __name__=='__main__':unittest.main()
