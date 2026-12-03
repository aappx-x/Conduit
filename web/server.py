"""Local browser workspace for the WhatsApp bridge."""

from contextlib import closing, contextmanager
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import shutil
import sqlite3
from typing import Iterator
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request, urlopen

STATIC = Path(__file__).resolve().parent / "static"
DEFAULT_STORE = STATIC.parents[1] / "whatsapp-bridge" / "store"
STORE = Path(os.environ.get("CONDUIT_STORE", DEFAULT_STORE)).resolve()
BRIDGE = os.environ.get("CONDUIT_BRIDGE_URL", "http://127.0.0.1:8080").rstrip("/")
PORT = int(os.environ.get("CONDUIT_WEB_PORT", "8090"))

CHAT_COLUMNS = """
    c.jid, COALESCE(NULLIF(c.name, ''), c.jid) AS name, c.last_message_time AS time
"""
MESSAGE_COLUMNS = """
    m.id, m.chat_jid, m.sender, m.content, m.timestamp AS time,
    m.is_from_me AS outgoing, COALESCE(NULLIF(m.media_type, ''), 'text') AS kind,
    m.filename, COALESCE(NULLIF(c.name, ''), c.jid) AS chat
"""


class RequestError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


@contextmanager
def database() -> Iterator[sqlite3.Connection | None]:
    if not (STORE / "messages.db").is_file():
        yield None
        return
    with closing(sqlite3.connect((STORE / "messages.db").as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        yield db


def rows(db: sqlite3.Connection | None, query: str, params: tuple = ()) -> list[dict]:
    if db is None:
        return []
    return [dict(row) for row in db.execute(query, params)]


def conversations(db: sqlite3.Connection | None, search="", contacts=False, limit=100, offset=0):
    return rows(db, f"""
        SELECT {CHAT_COLUMNS} FROM chats c
        WHERE (? = 0 OR c.jid LIKE '%@s.whatsapp.net' OR c.jid LIKE '%@lid')
          AND (instr(lower(COALESCE(c.name, '')), lower(?)) > 0
               OR instr(lower(c.jid), lower(?)) > 0)
        ORDER BY c.last_message_time DESC, c.jid LIMIT ? OFFSET ?
    """, (contacts, search, search, limit, offset))


def messages(db: sqlite3.Connection | None, jid="", kind="all", limit=50, offset=0):
    return rows(db, f"""
        SELECT {MESSAGE_COLUMNS} FROM messages m JOIN chats c ON c.jid = m.chat_jid
        WHERE (? = '' OR m.chat_jid = ?)
          AND (? = 'all' OR (? = 'media' AND COALESCE(m.media_type, '') <> '')
               OR COALESCE(NULLIF(m.media_type, ''), 'text') = ?)
        ORDER BY m.timestamp DESC, m.id DESC, m.chat_jid DESC LIMIT ? OFFSET ?
    """, (jid, jid, kind, kind, kind, limit, offset))


def overview(db: sqlite3.Connection | None) -> dict:
    counts = rows(db, """
        SELECT (SELECT COUNT(*) FROM chats) AS conversations,
            COUNT(CASE WHEN is_from_me = 1 THEN 1 END) AS sent,
            COUNT(CASE WHEN is_from_me = 0 THEN 1 END) AS received
        FROM messages
    """)
    distribution = rows(db, """
        SELECT COALESCE(NULLIF(media_type, ''), 'text') AS kind, COUNT(*) AS total
        FROM messages GROUP BY kind ORDER BY total DESC, kind
    """)
    return {
        "counts": counts[0] if counts else {"conversations": 0, "sent": 0, "received": 0},
        "distribution": distribution,
        "recent": messages(db, limit=5),
        "conversations": conversations(db, limit=5),
        "store_ready": db is not None,
    }


def bridge(path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    request = Request(BRIDGE + path, data, {"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=35 if data else 2) as response:
            return json.load(response)
    except HTTPError as exc:
        with exc:
            try:
                message = json.load(exc).get("message", "The bridge rejected the request.")
            except ValueError:
                message = "The bridge rejected the request."
        raise RequestError(exc.code, message) from exc
    except (URLError, OSError, ValueError) as exc:
        raise RequestError(503, "The WhatsApp bridge is unavailable.") from exc


class Handler(BaseHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        super().end_headers()

    def allowed_host(self) -> bool:
        return self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}",
                                            f"localhost:{self.server.server_port}"}

    def reply(self, value: dict | list, status: int = HTTPStatus.OK):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.dispatch(self.get)

    def do_POST(self):
        self.dispatch(self.post)

    def dispatch(self, action):
        try:
            if not self.allowed_host():
                raise RequestError(403, "Open Conduit using its local address.")
            action()
        except RequestError as exc:
            self.reply({"message": str(exc)}, exc.status)
        except sqlite3.Error:
            logging.exception("Unable to query the message store")
            self.reply({"message": "Could not read the message store."}, 503)

    def get(self):
        url = urlsplit(self.path)
        files = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript; charset=utf-8"),
            "/style.css": ("style.css", "text/css; charset=utf-8"),
            "/conduit.svg": ("conduit.svg", "image/svg+xml"),
        }
        if url.path in files:
            name, content_type = files[url.path]
            body = (STATIC / name).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if url.path == "/api/status":
            try:
                self.reply(bridge("/api/status"))
            except RequestError:
                self.reply({"state": "unavailable"})
            return
        query = parse_qs(url.query)
        search = query.get("q", [""])[0][:200]
        kind = query.get("kind", ["all"])[0]
        try:
            offset = max(0, int(query.get("offset", ["0"])[0]))
            if offset > 1_000_000:
                raise ValueError
        except ValueError as exc:
            raise RequestError(400, "Invalid page offset.") from exc
        with database() as db:
            if url.path == "/api/overview":
                value = overview(db)
            elif url.path in {"/api/conversations", "/api/contacts"}:
                value = conversations(db, search, url.path == "/api/contacts", offset=offset)
            elif url.path in {"/api/messages", "/api/media"}:
                jid = query.get("jid", [""])[0]
                if url.path == "/api/messages" and not jid:
                    raise RequestError(400, "Choose a conversation.")
                allowed = {"all", "image", "audio", "video", "document"}
                if url.path == "/api/messages":
                    allowed.add("text")
                else:
                    allowed.add("media")
                    if kind == "all":
                        kind = "media"
                if kind not in allowed:
                    raise RequestError(400, "Invalid message type.")
                value = messages(db, jid, kind, offset=offset)
            else:
                raise RequestError(404, "Page not found.")
        self.reply(value)

    def post(self):
        if self.headers.get("Origin") != f"http://{self.headers['Host']}":
            raise RequestError(403, "Use the Conduit workspace for this action.")
        if self.headers.get_content_type() != "application/json":
            raise RequestError(415, "Expected a JSON request.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                raise ValueError
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError
        except (ValueError, UnicodeError) as exc:
            raise RequestError(400, "Invalid request body.") from exc

        path = urlsplit(self.path).path
        if path == "/api/send":
            recipient = payload.get("recipient")
            message = payload.get("message")
            if not isinstance(recipient, str) or not isinstance(message, str) or not message.strip():
                raise RequestError(400, "Provide a conversation and a message.")
            if len(message) > 4000:
                raise RequestError(400, "Messages are limited to 4,000 characters.")
            with database() as db:
                if not rows(db, "SELECT jid FROM chats WHERE jid = ?", (recipient,)):
                    raise RequestError(404, "Conversation not found.")
            self.reply(bridge(path, {"recipient": recipient, "message": message}))
        elif path == "/api/download":
            keys = ("message_id", "chat_jid")
            if any(not isinstance(payload.get(key), str) or not payload[key] for key in keys):
                raise RequestError(400, "Choose a media message.")
            result = bridge(path, {key: payload[key] for key in keys})
            file = Path(result.get("path") or "").resolve()
            if not file.is_relative_to(STORE / "media") or not file.is_file():
                raise RequestError(404, "Downloaded file is unavailable.")
            with file.open("rb") as stream:
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(file.name))
                self.send_header("Content-Length", str(file.stat().st_size))
                self.end_headers()
                shutil.copyfileobj(stream, self.wfile)
        else:
            raise RequestError(404, "Endpoint not found.")

    def log_request(self, code="-", size="-"):
        # Search strings and chat identifiers are private.
        logging.info("%s request returned %s", self.command, code)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        print(f"Conduit · http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
