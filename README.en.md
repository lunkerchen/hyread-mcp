# hyread-mcp

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![中文](https://img.shields.io/badge/README-繁體中文-red.svg)](README.md)
[![AI Agent](https://img.shields.io/badge/AI-MCP%20Ready-blue)](https://github.com/lunkerchen/hyread-mcp)
[![Platform](https://img.shields.io/badge/Platform-macOS-lightgrey.svg)](https://github.com/lunkerchen/hyread-mcp)

Query Taiwan public library HyRead e-book holdings directly from your AI agent — search 42 catalog sites across Taiwan in one call.

## Why this exists

HyRead (凌網) runs the e-book platform used by virtually every public library in Taiwan. There is no public API — and every endpoint sits behind Cloudflare Turnstile. This project wraps the site into a proper **MCP server** so any MCP-capable agent (Hermes, Claude, Cursor, ...) can search library holdings natively.

## Features

| Feature | Description |
|---------|-------------|
| 🏛️ **30-lib one-shot search** | `hyread_search` queries HyRead One with 29 public libraries + the store injected (server cap = 30), ~20s |
| 🔭 **Full 42-site scan** | `hyread_search_all_libraries` visits every configured library subdomain serially (throttle-safe), ~6-8 min |
| 📖 **Book details** | `hyread_book_detail` returns availability status (可借閱/借出) per library |
| 🛡️ **Cloudflare-proof** | Uses [Camoufox](https://github.com/daijro/camoufox) (anti-detection Firefox) — headless, no permissions, no visible windows |
| 🪶 **Zero infrastructure** | Runs locally via stdio; no server, no API keys, no cost |

## Architecture

```
Agent (Hermes / any MCP client)
        │  stdio (JSON-RPC)
        ▼
server.py (FastMCP)
        │  Camoufox headless (persistent profile)
        │  JS injects 30 library libids → searchFormSubmit()
        ▼
HyRead (one.ebook.hyread.com.tw + 42 *.ebook.hyread.com.tw)
        ▲
        └── Cloudflare Turnstile → passed by Camoufox fingerprint
```

Key mechanism: the site keeps the selected-library list in page state only (nothing persisted server-side), and the server rejects more than 30 libraries (`searchLib invalid`). So `hyread_search` rebuilds the DOM list of 29 priority public libraries + HyRead 電子書店 before every submit, then reads the results page.

## Quick Start

### Prerequisites

- macOS (Apple Silicon or Intel)
- [Hermes Agent](https://hermes-agent.nousresearch.com) (or any MCP client)
- [uv](https://docs.astral.sh/uv/) (or Python 3.12 + venv)

### Install

```bash
git clone https://github.com/lunkerchen/hyread-mcp.git
cd hyread-mcp
./install.sh
```

The script: creates a venv → installs deps → downloads the Camoufox browser (~300MB) → registers the `hyread` MCP server with Hermes.

**Restart your Hermes session**, then:

```
查《原子習慣》HyRead 哪幾間圖書館有
```

### Manual registration (other MCP clients)

```json
{
  "mcpServers": {
    "hyread": {
      "command": "/path/to/hyread-mcp/.venv/bin/python",
      "args": ["/path/to/hyread-mcp/server.py"],
      "timeout": 900
    }
  }
}
```

## Tools

| Tool | Description | Latency |
|------|-------------|---------|
| `hyread_search(keyword)` | One-shot search across 30 libraries (29 public + store) | ~20s |
| `hyread_search_all_libraries(keyword)` | Serial scan of all 42 configured catalog sites | ~6-8 min |
| `hyread_book_detail(url)` | Book metadata + per-library availability | ~5s |
| `hyread_session_status()` | Cloudflare clearance health check | ~3s |

## Project Structure

```
hyread-mcp/
├── server.py          # MCP server (FastMCP + Camoufox)
├── libids.json        # 41 library name → libid mapping (dumped from the official modal)
├── install.sh         # One-shot installer (venv + Camoufox + MCP registration)
├── requirements.txt
├── README.md          # 繁體中文（主頁）
└── README.en.md       # This file
```

## Notes & Caveats

- **Server cap**: HyRead accepts at most 30 libraries per query; the remaining 11 rural township libraries are only reachable via `hyread_search_all_libraries`.
- **Library selection is session-only** — the script re-injects the 30-library list on every search.
- **Borrowing/booking** still requires logging in at each library's site with a library card (the MCP exposes holdings, not accounts).
- Camoufox browser cache lives at `~/Library/Caches/camoufox`.

## Credits

- [Camoufox](https://github.com/daijro/camoufox) — anti-detection Firefox
- [Michelle37101/Library-Hyread-Ebook-Searching](https://github.com/Michelle37101/Library-Hyread-Ebook-Searching) — original library-subdomain list & technique reference
- HyRead (凌網知識) — the platform being queried

## License

MIT — see [LICENSE](LICENSE).
