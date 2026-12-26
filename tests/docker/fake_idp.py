"""An OpenID Connect provider where everyone is already logged in as the same person."""

import json
import os
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit

USER = {
    "sub": "1",
    "email": "browser@example.org",
    "email_verified": True,
    "given_name": "Browser",
    "family_name": "User",
}
# Where DSpace waits for the browser. A provider only sends people to the addresses that it knows
BACK = f"http://localhost:{os.environ['DSPACE_PORT']}/server/api/authn/oidc?code=test"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/authorize":
            self.send_response(302)
            self.send_header("Location", BACK)
            self.end_headers()
        elif url.path == "/userinfo":
            self.send_json(USER)
        else:
            self.send_error(404)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_json({"access_token": "test", "id_token": "test", "token_type": "Bearer", "expires_in": 300})

    def send_json(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


ThreadingHTTPServer(("", 9000), Handler).serve_forever()
