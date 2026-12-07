"""Serve one public synthetic fixture to the Chrome runner; never expose app data."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


class FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/image.png':
            self.send_error(404)
            return
        data = Path('test/fixtures/handwritten-extrema-mistake.png').read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', 'image/png')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Access-Control-Allow-Origin', 'http://localhost:5173')
        self.end_headers()
        self.wfile.write(data)


HTTPServer(('127.0.0.1', 5174), FixtureHandler).serve_forever()
