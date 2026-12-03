import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sqlite3
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from web import server as web

JID = "fixture@s.whatsapp.net"


def setup_store(path):
    with sqlite3.connect(path / "messages.db") as db:
        db.executescript("""
            CREATE TABLE chats (jid TEXT PRIMARY KEY, name TEXT, last_message_time TIMESTAMP);
            CREATE TABLE messages (
                id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp TIMESTAMP,
                is_from_me BOOLEAN, media_type TEXT, filename TEXT
            );
            INSERT INTO chats VALUES
                ('fixture@s.whatsapp.net', 'Sample Contact', '2026-12-03 10:00:00'),
                ('fixture@g.us', 'Sample Group', '2026-12-02 10:00:00');
            INSERT INTO messages VALUES
                ('1', 'fixture@s.whatsapp.net', 'Sample', 'Hello', '2026-12-03 09:00:00', 0, '', ''),
                ('2', 'fixture@s.whatsapp.net', 'Me', '', '2026-12-03 10:00:00', 1, 'image', 'test.png'),
                ('3', 'fixture@g.us', 'Other', '', '2026-12-02 10:00:00', 0, 'audio', 'test.ogg');
        """)
    file = path / "media" / "test.png"
    file.parent.mkdir(exist_ok=True)
    file.write_bytes(b"test attachment")
    return file


class MockBridge(BaseHTTPRequestHandler):
    calls = []

    def respond(self, result):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())

    def do_GET(self):
        self.respond({"state": "connected"})

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.calls.append((self.path, payload))
        self.respond({"success": True, "path": str(self.file)})

    def log_message(self, *args):
        pass


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.store = Path(temporary.name)
        MockBridge.file = setup_store(cls.store)
        cls.bridge = cls.start(MockBridge)
        cls.workspace = cls.start(web.Handler)
        cls.base = f"http://127.0.0.1:{cls.workspace.server_port}"
        env = patch.multiple(web, STORE=cls.store, BRIDGE=f"http://127.0.0.1:{cls.bridge.server_port}")
        env.start()
        cls.addClassCleanup(env.stop)

    @classmethod
    def start(cls, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.addClassCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.shutdown)
        return server

    def request(self, path, payload=None, origin=None, host=None):
        headers = {}
        if payload is not None:
            headers = {"Origin": origin or self.base, "Content-Type": "application/json"}
        if host:
            headers["Host"] = host
        body = json.dumps(payload).encode() if payload is not None else None
        return urlopen(Request(self.base + path, body, headers), timeout=3)

    def data(self, path, payload=None):
        with self.request(path, payload) as response:
            return json.load(response)

    def test_home_and_status(self):
        with self.request("/") as response:
            self.assertIn(b"Conduit", response.read())
        self.assertEqual(self.data("/api/status"), {"state": "connected"})
        with patch.object(web, "BRIDGE", self.base + "/missing"):
            self.assertEqual(self.data("/api/status"), {"state": "unavailable"})

    def test_overview(self):
        result = self.data("/api/overview")
        self.assertEqual(result["counts"], {"conversations": 2, "sent": 1, "received": 2})
        self.assertEqual(result["recent"][0]["id"], "2")
        self.assertEqual(len(result["distribution"]), 3)
        with patch.object(web, "STORE", self.store / "missing"):
            result = self.data("/api/overview")
            self.assertFalse(result["store_ready"])
            self.assertEqual(result["counts"]["sent"], 0)

    def test_search_and_contacts(self):
        self.assertEqual([c["jid"] for c in self.data("/api/conversations?q=contact")], [JID])
        self.assertEqual(len(self.data("/api/contacts")), 1)
        self.assertEqual(self.data("/api/conversations?q=%25"), [])
        self.assertEqual(self.data("/api/conversations?offset=2"), [])

    def test_filters(self):
        self.assertEqual([m["id"] for m in self.data(f"/api/messages?jid={JID}&kind=text")], ["1"])
        self.assertEqual([m["id"] for m in self.data("/api/media?kind=audio")], ["3"])
        self.assertEqual(len(self.data("/api/media")), 2)
        self.assertEqual(len(self.data("/api/media?kind=media")), 2)

    def test_send_returns_mock_result(self):
        self.assertTrue(self.data("/api/send", {"recipient": JID, "message": "test"})["success"])
        self.assertEqual(MockBridge.calls[-1], ("/api/send", {"recipient": JID, "message": "test"}))

    def test_download_returns_attachment(self):
        with self.request("/api/download", {"chat_jid": JID, "message_id": "2"}) as response:
            self.assertIn("attachment", response.headers["Content-Disposition"])
            self.assertEqual(response.read(), b"test attachment")

    def test_write_validation(self):
        for payload, expected, origin in [
            ({"recipient": JID, "message": " "}, 400, None),
            ({"recipient": "unknown", "message": "test"}, 404, None),
            ({"recipient": JID, "message": "test"}, 403, "https://example.test"),
            (["invalid"], 400, None),
        ]:
            with self.assertRaises(HTTPError) as result:
                self.request("/api/send", payload, origin)
            self.assertEqual(result.exception.code, expected)
        with self.assertRaises(HTTPError) as result:
            self.request("/api/overview", host="invalid.test:8090")
        self.assertEqual(result.exception.code, 403)


if __name__ == "__main__":
    unittest.main()
