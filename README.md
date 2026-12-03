# Conduit

Conduit is a local WhatsApp workspace for browsing conversations, replying with text, and downloading attachments. It uses a Go bridge with whatsmeow, SQLite, and a Python web server.

## Features

- Search conversations and contacts, and filter messages by type.
- View recent activity, message totals, and connection status.
- Use the optional MCP server to query history or send text, files, and voice messages.

## Run locally

Install Go 1.24.1 or newer, Python 3.11 or newer, and a C compiler for SQLite. On macOS, run `xcode-select --install` if you need a compiler.

Start the bridge from the project root.

```sh
cd whatsapp-bridge
CGO_ENABLED=1 go run .
```

In a second terminal, start the web server from the project root.

```sh
python3 web/server.py
```

Open [http://127.0.0.1:8090](http://127.0.0.1:8090). In WhatsApp, open **Linked devices** and scan the QR code shown in the bridge terminal. Set `CONDUIT_OFFLINE=1` when starting the bridge to inspect the workspace without pairing. See `.env.example` for port settings.

## Optional MCP server

Install `uv`, then run these commands from the project root. Configure your MCP client to launch the resulting `.venv/bin/python` with the absolute path to `main.py` over stdio. Audio conversion requires FFmpeg.

```sh
cd whatsapp-mcp-server
uv sync --locked --no-install-project
uv run --no-sync python main.py
```

## Tests and API

Run `python3 -m unittest discover -s tests -v` from the project root and `go test ./...` from `whatsapp-bridge/`. The bridge exposes `GET /api/status`, `POST /api/send`, and `POST /api/download` on loopback port 8080 by default.

## Limitations

Conduit is intended for local, single-user use. It displays history synced to SQLite, and older attachments may expire. The bridge uses an unofficial WhatsApp integration.

## Attribution

The WhatsApp bridge and MCP tools are based on [WhatsApp MCP by Luke Harries](https://github.com/lharries/whatsapp-mcp), distributed under the MIT licence. See [LICENSE](LICENSE).
