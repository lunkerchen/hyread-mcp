# tw-ebook-mcp

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![中文](https://img.shields.io/badge/README-繁體中文-red.svg)](README.md)
[![AI Agent](https://img.shields.io/badge/AI-MCP%20Ready-blue)](https://github.com/lunkerchen/tw-ebook-mcp)
[![Platform](https://img.shields.io/badge/Platform-macOS-lightgrey.svg)](https://github.com/lunkerchen/tw-ebook-mcp)

Search Taiwan's five public library e-book platforms from your AI agent in one call. The same book is merged into one entry, with a link and loan status for every platform and library that holds it.

| Platform | Description | Needs Camoufox |
|----------|-------------|----------------|
| `hyread` | HyRead One (30-library entry point) | Yes |
| `ebookservice` | Taiwan Cloud Library (台灣雲端書庫) | No |
| `udn` | udn Reading Library (udn 讀書館) | No |
| `airiti` | Airiti iRead (華藝) | No |
| `pubu` | Pubu | No |

The project was named hyread-mcp before; the four `hyread_*` tools are still there.

## Why this exists

HyRead (凌網) runs the e-book platform used by virtually every public library in Taiwan. There is no public API — and every endpoint sits behind Cloudflare Turnstile. This project wraps the site into a proper **MCP server** so any MCP-capable agent (Hermes, Claude, Cursor, ...) can search library holdings natively.

## Features

| Feature | Description |
|---------|-------------|
| **Five platforms, one call** | `ebook_search_all` queries HyRead, Taiwan Cloud Library, udn, Airiti iRead and Pubu in parallel and merges the same book |
| **30-lib one-shot search** | `hyread_search` queries HyRead One with 29 public libraries + the store injected (server cap = 30), ~3-5s |
| **Full 42-site scan** | `hyread_search_all_libraries` visits every configured library subdomain serially (throttle-safe), ~2-3 min |
| **Book details** | `hyread_book_detail` returns availability status (可借閱/借出) per library |
| **Cloudflare-proof** | HyRead uses [Camoufox](https://github.com/daijro/camoufox) (anti-detection Firefox) — headless, no permissions, no visible windows |
| **Zero infrastructure** | Runs locally via stdio; no server, no API keys, no cost |

## Architecture

```
Agent (Hermes / any MCP client)
        │  stdio (JSON-RPC)
        ▼
server.py (FastMCP) ── merge.py: parallel queries, merge by ISBN / title
        │
        ├── platforms/ebookservice.py, udn.py, airiti.py, pubu.py: httpx (15 s timeout, 2 retries)
        │
        └── platforms/hyread.py
        │  Camoufox headless (persistent profile)
        │  JS injects 30 library libids → searchFormSubmit()
        ▼
HyRead (one.ebook.hyread.com.tw + 42 *.ebook.hyread.com.tw)
        ▲
        └── Cloudflare Turnstile → passed by Camoufox fingerprint
```

HyRead key mechanism: the site keeps the selected-library list in page state only (nothing persisted server-side), and the server rejects more than 30 libraries (`searchLib invalid`). So `hyread_search` rebuilds the DOM list of 29 priority public libraries + HyRead 電子書店 before every submit, then reads the results page.

## Quick Start

### Prerequisites

- macOS (Apple Silicon or Intel)
- [Hermes Agent](https://hermes-agent.nousresearch.com) (or any MCP client)
- [uv](https://docs.astral.sh/uv/) (or Python 3.12 + venv)

### Install

```bash
git clone https://github.com/lunkerchen/tw-ebook-mcp.git
cd tw-ebook-mcp
./install.sh
```

The script: creates a venv → installs deps → downloads the Camoufox browser (~1.3GB, sha256-verified) → registers the `hyread` MCP server with Hermes.

If you only need the four non-HyRead platforms and do not want the 1.3GB browser:

```bash
./install.sh --no-hyread
```

`--no-hyread` skips the Camoufox browser download and its checksum check; every other step is the same (the Python packages are still installed; they are small). After that, the HyRead part of `ebook_search_all` reports "HyRead 未啟用：未安裝 Camoufox 瀏覽器（install.sh --no-hyread）" in `errors`, the other four platforms work as usual, and the `hyread_*` tools are unavailable.

**Restart your Hermes session**, then ask:

```
Find 原子習慣 on the Taiwan e-book platforms
```

### Manual registration (other MCP clients)

```json
{
  "mcpServers": {
    "hyread": {
      "command": "/path/to/tw-ebook-mcp/.venv/bin/python",
      "args": ["/path/to/tw-ebook-mcp/server.py"],
      "timeout": 900
    }
  }
}
```

## Tools

### ebook_search_all

```
ebook_search_all(keyword, platforms=None, max_per_library=5, max_results=20)
```

- `platforms`: any of `hyread`, `ebookservice`, `udn`, `airiti`, `pubu`; omit it and the user gets a checkbox prompt to pick platforms (if the client does not support MCP elicitation, or the user cancels or picks none, all five are queried). An unknown name returns `error`.
- `max_per_library`: max hits per library; `max_results`: max merged books returned (`count` is the total before truncation).
- Merging: by valid ISBN first (periodical barcodes and ISSNs do not count); without an ISBN, by title and author. Different volumes of a series and different issues of a magazine are not merged.
- Ranking: titles equal to the keyword first, then titles containing it; ties broken by number of holdings, high to low.
- Returns:
  - `books`: each has `title`, `author`, `publisher`, `isbn` and `holdings`; each holding is `platform`, `library`, `url`, `status` (which platform and library, the link, the loan status).
  - `errors`: platforms or libraries that failed (each has `platform`, `library`, `error`). A failed query is not the same as 0 hits.
  - `skipped`: libraries skipped because search needs a login (currently Pubu Yilan and Penghu); not counted as failures.
  - Also `keyword`, `count`, `platforms_queried`.

### HyRead tools

| Tool | Description | Latency |
|------|-------------|---------|
| `hyread_search(keyword)` | One-shot search across 30 libraries (29 public + store) | ~3-5s |
| `hyread_search_all_libraries(keyword)` | Serial scan of all 42 configured catalog sites | ~2-3 min |
| `hyread_book_detail(url)` | Book metadata + per-library availability | ~3s |
| `hyread_session_status()` | Cloudflare clearance health check | ~3s |

## Before and after

Measured on 2026-12-07 on one machine and one network (browser already running, separate profile, keyword "原子習慣"):

| Item | Before | After | Change |
|------|--------|-------|--------|
| `hyread_search` (30 libraries) | 10.8 s | 3.0 s | 3.6x faster |
| `hyread_book_detail` | 5.4 s | 2.5 s | 2.2x faster |
| Scan of 4 branch sites | 27.2 s | 4.4 s | 6.2x faster |
| Scan of 2 branch sites with no hits (includes browser start) | 40.4 s | 8.9 s | 4.5x faster |
| Full 42-site scan | not measured (docs estimated 6-8 min) | 138.7 s | — |

Where the time went:

- A fixed 2-3 s sleep after every page load is gone; polling runs every 0.5 s instead of 3 s.
- The scan opens each branch result page directly instead of loading the 0.5-1 MB home page and submitting the form.
- A branch site with no hits used to wait the full 12 s; it now ends when the hit count reads 0.
- The 31 library-selection requests are skipped when the cookie already matches.

Behaviour changed by the same set of fixes:

| Item | Before | After |
|------|--------|-------|
| Libraries in the 30-library search | First 29 in file order: 9 large libraries missing (Taipei, New Taipei, Kaohsiung, National Taiwan Library and others), 10 Miaoli township libraries included | Large libraries first (the order of `libids.json` is the priority) |
| Branch detail page (`https://<lib>.ebook.hyread.com.tw/bookDetail.jsp`) | Title, author and availability all empty | Returned |
| Search timeout or Cloudflare block | Reported as 0 hits | Returns `error` |
| Branch list not loaded (hit count present, list empty) | Reported as "not held" | Reloads once, then returns `error` |
| Titles | Carried `EPUB` / `PDF` labels; editions with the same title were merged | Clean titles; de-duplicated by URL |
| Two tool calls at once | Could each launch a browser on the same profile | Launch is locked; a crashed browser is relaunched |
| URL passed to `hyread_book_detail` | Any URL was opened | Only `https://*.ebook.hyread.com.tw` |

## Known limitations

- **ISBN**: results from Airiti, Pubu and HyRead carry no ISBN, so they are merged by title and author only; titles written very differently may stay as two entries.
- **Pubu**: Yilan and Penghu need a login to search; they are skipped and listed in `skipped`.
- **Loan status**: `status` is only provided by some platforms; otherwise it is `null`.
- **HyRead may be rate-limited by Cloudflare** (error 1015): `errors` then says "about N minutes until it recovers" and no further HyRead request is sent until then. Retrying only extends the block, so wait. The other four platforms are not affected.
- **Camoufox**: if it is not installed, HyRead goes to `errors` and the other platforms work as usual. The persistent profile can be used by one process at a time.

## Project Structure

```
tw-ebook-mcp/
├── server.py          # MCP tool definitions (FastMCP)
├── merge.py           # ebook_search_all: parallel queries, merge, ranking
├── platforms/         # per-platform adapters (hyread, ebookservice, udn, airiti, pubu) and shared HTTP
├── libraries.json     # library codes for the four HTTP platforms (built by scripts/build_libraries.py)
├── libids.json        # 41 HyRead library name → libid mapping; order is priority, first 29 go into the one-shot search
├── tests/             # offline tests for each platform and the merge
├── test_server.py     # offline self-check for HyRead parsing and URL checks
├── scripts/verify     # runs all offline tests; --live <platform> hits the real site
├── install.sh         # One-shot installer (venv + Camoufox + MCP registration; --no-hyread skips Camoufox)
├── requirements.txt
├── README.md          # 繁體中文（主頁）
└── README.en.md       # This file
```

## Notes & Caveats

- **Server cap**: HyRead accepts at most 30 libraries per query; the remaining 12 township libraries are only reachable via `hyread_search_all_libraries`.
- **Library selection is session-only** — the script re-injects the 30-library list on every search.
- **Borrowing/booking** still requires logging in at each library's site with a library card (the MCP exposes holdings, not accounts).
- Use the other platforms at a low rate too; do not bulk-scan.
- Camoufox browser cache lives at `~/Library/Caches/camoufox`.

## Credits

- [Camoufox](https://github.com/daijro/camoufox) — anti-detection Firefox
- [Michelle37101/Library-Hyread-Ebook-Searching](https://github.com/Michelle37101/Library-Hyread-Ebook-Searching) — original library-subdomain list & technique reference
- HyRead (凌網知識), Taiwan Cloud Library, udn Reading Library, Airiti iRead, Pubu — the platforms being queried

## License

MIT — see [LICENSE](LICENSE).
