"""Checks the real providers' request and reply handling against a local fake server."""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from noctis.providers import OpenRouterProvider, TokenBudget

# Keep a machine proxy from catching requests to the local fake server.
os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1"


class _Fake(BaseHTTPRequestHandler):
    seen = {}

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Fake.seen = {"path": self.path, "auth": self.headers.get("Authorization"), "body": body}
        out = json.dumps({"choices": [{"message": {"content": "hello"}}], "usage": {"total_tokens": 42}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


class OpenAICompatible(unittest.TestCase):
    def test_request_and_usage(self):
        srv = HTTPServer(("127.0.0.1", 0), _Fake)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            budget = TokenBudget(1000)
            p = OpenRouterProvider(budget, model="m", api_key="k",
                                   base_url=f"http://127.0.0.1:{srv.server_port}/v1")
            r = p.complete("sys", "hi")
            self.assertEqual(r.text, "hello")
            self.assertEqual(budget.used, 42)
            self.assertEqual(_Fake.seen["path"], "/v1/chat/completions")
            self.assertEqual(_Fake.seen["auth"], "Bearer k")
            self.assertEqual(_Fake.seen["body"]["messages"][0], {"role": "system", "content": "sys"})
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
