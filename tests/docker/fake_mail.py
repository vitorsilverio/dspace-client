"""A mail server that keeps what it gets, and shows it as a list in JSON at port 8025."""

import email
import email.policy
import json
import socketserver
import threading
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer

received = []


class Smtp(socketserver.StreamRequestHandler):
    def handle(self):
        self.say("220 ready")
        while line := self.rfile.readline():
            command = line.split()[0].upper() if line.split() else b""
            if command == b"DATA":
                self.say("354 go on")
                lines = []
                while (line := self.rfile.readline()) not in (b".\r\n", b""):
                    lines.append(line.removeprefix(b"."))
                message = email.message_from_bytes(b"".join(lines), policy=email.policy.default)
                body = message.get_body(("plain", "html"))
                text = body.get_content() if body else ""
                received.append({"to": message["to"], "subject": message["subject"], "text": text})
            if command == b"QUIT":
                self.say("221 bye")
                return
            self.say("250 ok")

    def say(self, text):
        self.wfile.write(f"{text}\r\n".encode())


class Web(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(received).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class SmtpServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True


threading.Thread(target=SmtpServer(("", 25), Smtp).serve_forever, daemon=True).start()
ThreadingHTTPServer(("", 8025), Web).serve_forever()
