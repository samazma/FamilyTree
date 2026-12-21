"""Loopback-only preview of the published files. Never serve repository internals."""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/robots.txt": ("robots.txt", "text/plain; charset=utf-8"),
    "/tree/": ("tree/index.html", "text/html; charset=utf-8"),
    "/tree/index.html": ("tree/index.html", "text/html; charset=utf-8"),
    "/tree/data/tree.v1.json": ("tree/data/tree.v1.json", "application/json"),
}
for asset in ("assets/cabinet.css", "assets/craft.js", "tree/assets/app.js",
              "tree/assets/family.js", "tree/assets/tree.css"):
    FILES["/" + asset] = (asset, "text/css" if asset.endswith(".css") else "text/javascript")
for family, weights in (("amiri", (400, 700)), ("plex", (400, 600))):
    for weight in weights:
        for script in ("arabic", "latin"):
            asset = f"assets/fonts/{family}-{script}-{weight}.woff2"
            FILES["/" + asset] = (asset, "font/woff2")


class Preview(BaseHTTPRequestHandler):
    # Chromium sends the ETag validator for an HTTP/1.1 response.
    protocol_version = "HTTP/1.1"

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlsplit(self.path).path
        if url == "/tree":
            self.send_response(301)
            self.send_header("Location", "/tree/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if url not in self.server.routes:
            return self.send_error(404)
        relative, mime = self.server.routes[url]
        path = self.server.root / relative
        if path.resolve() != path or not path.is_file():
            return self.send_error(404)
        content = path.read_bytes()
        etag = '"' + hashlib.sha256(content).hexdigest() + '"'
        incoming = self.headers.get("If-None-Match")
        status = 304 if incoming == etag else 200
        if self.server.probes is not None and url.endswith("tree.v1.json"):
            self.server.probes.append((incoming, status, etag))
        self.send_response(status)
        self.send_header("ETag", etag)
        # A fresh response lets the test prove the client explicitly revalidates.
        self.send_header("Cache-Control", "max-age=3600" if self.server.probes is not None else "no-cache")
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        if status == 200 and self.command != "HEAD":
            self.wfile.write(content)

    def log_message(self, *args):
        pass


def preview(root, port=0, probes=None):
    server = ThreadingHTTPServer(("127.0.0.1", port), Preview)
    server.root = root.resolve(strict=True)
    server.probes = probes
    server.routes = FILES.copy()
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--port", type=int, default=8720)
    args = parser.parse_args()
    with preview(args.root, args.port) as http:
        print(f"http://127.0.0.1:{http.server_port}/tree/", flush=True)
        http.serve_forever()
