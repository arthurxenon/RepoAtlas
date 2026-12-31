"""Check loopback binding and exercise HTTP handlers using in-memory streams."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from xenoravel import __version__
from xenoravel.server import serve_local


class FakeSocket:
    def __init__(self, raw):
        self.input = io.BytesIO(raw)
        self.output = bytearray()

    def makefile(self, mode, *args):
        return self.input

    def sendall(self, data):
        self.output.extend(data)


class FakeServer:
    def __init__(self, address, handler):
        self.server_port = address[1]
        self.handler = handler

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def serve_forever(self):
        pass

    def request(self, method, path, headers=None, body=b''):
        fields = {'Host': '127.0.0.1:8765', **(headers or {})}
        if body:
            fields['Content-Length'] = str(len(body))
        raw = f'{method} {path} HTTP/1.1\r\n' + ''.join(f'{key}: {value}\r\n' for key, value in fields.items()) + '\r\n'
        connection = FakeSocket(raw.encode() + body)
        self.handler(connection, ('127.0.0.1', 1234), self)
        head, payload = bytes(connection.output).split(b'\r\n\r\n', 1)
        return int(head.split()[1]), payload


class ListenerTests(unittest.TestCase):
    def test_busy_port_does_not_open_another_servers_page(self):
        from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
        with ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as previous:
            with patch("xenoravel.server.webbrowser.open") as launch, \
                    patch("xenoravel.server.ThreadingHTTPServer.serve_forever") as run:
                with self.assertRaisesRegex(OSError, "use --port 0"):
                    serve_local(".", previous.server_port)
                launch.assert_not_called()
                run.assert_not_called()


class ServerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root/'a.py').write_text('import b\n',encoding='utf-8')
        (self.root/'b.py').write_text('print(1)\n',encoding='utf-8')
        with patch('xenoravel.server.ThreadingHTTPServer', side_effect=FakeServer) as factory:
            serve_local(self.root, open_browser=False)
            self.server = FakeServer(*factory.call_args.args)

    def test_invalid_json_and_size(self):
        token = json.loads(self.server.request("GET", "/api/config")[1])["token"]
        headers = {"X-Xenoravel-Token": token, "Content-Type": "application/json"}
        for body in (b"{", b"[]", b" " * 65537, b'{"path":".","bad":NaN}'):
            self.assertEqual(self.server.request("POST", "/api/scan", headers, body)[0], 400)

    def test_assets_and_scan(self):
        status, body = self.server.request('GET','/')
        self.assertEqual(status,200)
        self.assertIn(b'Xenoravel',body)
        self.assertIn(f'<span class="version">{__version__}</span>'.encode(), body)
        self.assertIn(b'Hide tests', body)
        self.assertIn(b'Directories', body)
        for asset in ('/style.css','/app.js','/views.js','/explorer.js'):
            self.assertEqual(self.server.request('GET',asset)[0],200)
        self.assertIn(b'type_only', self.server.request('GET','/app.js')[1])
        self.assertIn(b'layoutDirectories', self.server.request('GET','/app.js')[1])
        status, body = self.server.request('GET','/api/config')
        self.assertEqual(status,200)
        token = json.loads(body)['token']
        request_body = json.dumps({'path':str(self.root)}).encode()
        status, body = self.server.request('POST','/api/scan',{'X-Xenoravel-Token':token,'Content-Type':'application/json','Origin':'http://127.0.0.1:8765'},request_body)
        self.assertEqual(status,200)
        report = json.loads(body)
        self.assertEqual(report['stats']['dependencies'],1)
        self.assertEqual(report['schema_version'],1)
        self.assertEqual(report['version'], __version__)
        self.assertIn('summary', report)
        self.assertIn('top_incoming', report['summary'])
        legacy_headers = {'X-RepoAtlas-Token':token, 'Content-Type':'application/json'}
        self.assertEqual(self.server.request('POST','/api/scan',legacy_headers,request_body)[0],200)
        preview_headers = {'X-RepoTrellis-Token':token, 'Content-Type':'application/json'}
        self.assertEqual(self.server.request('POST','/api/scan',preview_headers,request_body)[0],200)
        self.assertEqual(self.server.request('POST','/api/scan',{**preview_headers,'X-Xenoravel-Token':'invalid'},request_body)[0],403)
        self.assertEqual(self.server.request('POST','/api/scan',{**legacy_headers,'X-Xenoravel-Token':'invalid'},request_body)[0],403)

    def test_protection_and_errors(self):
        self.assertEqual(self.server.request('GET','/api/config',{'Host':'example.com'})[0],403)
        self.assertEqual(self.server.request('POST','/api/scan')[0],403)
        token=json.loads(self.server.request('GET','/api/config')[1])['token']
        headers={'X-Xenoravel-Token':token,'Content-Type':'application/json'}
        self.assertEqual(self.server.request('POST','/api/scan',{**headers,'Origin':'https://example.com'},b'{}')[0],403)
        self.assertEqual(self.server.request('POST','/api/scan',headers,b'{}')[0],400)
        self.assertEqual(self.server.request('GET','/../../README.md')[0],404)


if __name__=='__main__':
    unittest.main()
