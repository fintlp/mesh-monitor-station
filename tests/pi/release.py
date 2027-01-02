"""Stands in for GitHub inside the simulated computer: the releases in a folder, one folder per version, over HTTPS.

python3 release.py FOLDER CERTIFICATE KEY      The file FOLDER/latest names the version that is offered.
"""
import json
import ssl
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FOLDER = Path(sys.argv[1]).resolve()
REPO = "/fintlp/mesh-monitor-station/"


class Answer(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        host, path = self.headers["Host"], self.path
        data = None
        if host == "api.github.com" and path == f"/repos{REPO}releases/latest":
            data = json.dumps({"tag_name": (FOLDER / "latest").read_text().strip(), "body": "For the test"}).encode()
        else:
            start = REPO + ("releases/download/" if host == "github.com" else "")
            file = (FOLDER / path.removeprefix(start)).resolve()
            if path.startswith(start) and file.is_relative_to(FOLDER) and file.is_file():
                data = file.read_bytes()
        self.send_response(200 if data is not None else 404)
        self.send_header("Content-Length", str(len(data or b"")))
        self.end_headers()
        self.wfile.write(data or b"")


context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.minimum_version = ssl.TLSVersion.TLSv1_2
context.load_cert_chain(sys.argv[2], sys.argv[3])
server = ThreadingHTTPServer(("127.0.0.1", 443), Answer)
server.socket = context.wrap_socket(server.socket, server_side=True)
server.serve_forever()
