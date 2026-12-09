# tw-ebook-mcp

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![中文](https://img.shields.io/badge/README-繁體中文-green.svg)](README.md)
[![MCP](https://img.shields.io/badge/MCP-server-blue)](https://github.com/lunkerchen/tw-ebook-mcp)
[![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Windows-lightgrey.svg)](https://github.com/lunkerchen/tw-ebook-mcp)

Search the five e-book platforms of Taiwan's public libraries from your AI agent in one sentence. The same book is merged into one entry that lists every platform and library that holds it, with links and loan status.

```
You: Which e-book platforms have 少年台灣史?
```

| Platform | Code | Libraries | Needs Camoufox |
|----------|------|-----------|----------------|
| HyRead One | `hyread` | 30-library unified search | Yes |
| Taiwan Cloud Library | `ebookservice` | 23 | No |
| udn Library | `udn` | 21 | No |
| Airiti iRead | `airiti` | 19 | No |
| Pubu | `pubu` | 5 (2 need a login and are skipped) | No |

This project was named hyread-mcp before. The four `hyread_*` tools still work.

## Install

You need macOS or Windows 10/11 x64, [uv](https://docs.astral.sh/uv/), and [Hermes Agent](https://hermes-agent.nousresearch.com) or another MCP client.

```bash
git clone https://github.com/lunkerchen/tw-ebook-mcp.git
cd tw-ebook-mcp
./install.sh
```

`install.sh` creates a venv, installs the packages, downloads the Camoufox browser (about 1.3 GB, checked against its sha256), and registers the MCP server in Hermes under the name `hyread`. Then restart your Hermes session.

If you do not need HyRead, skip the browser download:

```bash
./install.sh --no-hyread
```

The other four platforms then work as usual. HyRead reports "HyRead 未啟用：未安裝 Camoufox 瀏覽器" in `errors`.

### Windows

In PowerShell:

```powershell
git clone https://github.com/lunkerchen/tw-ebook-mcp.git
cd tw-ebook-mcp
powershell -ExecutionPolicy Bypass -File install.ps1
```

Add `-NoHyread` to skip HyRead. `install.ps1` does the same steps as `install.sh`. If Hermes is not installed, it prints an MCP config block. Paste it into your MCP client's config file (for example `claude_desktop_config.json` for Claude Desktop).

On Windows the Python path is `.venv\Scripts\python.exe`, not `.venv/bin/python`.

### Other MCP clients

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

## How to use

After installing, you do not need to remember tool names. Ask your agent in plain language; it picks the tool, fills in the parameters and summarizes the results.

### 1. Find where you can borrow a book

```
Which e-book platforms have 原子習慣?
Which libraries lend 少年台灣史 as an e-book?
```

The agent calls `ebook_search_all("原子習慣")`. If your MCP client supports checkbox prompts, you first get the five platforms to tick. Confirm or cancel without changes to search all five.

A result looks like this (an excerpt from a real search for 少年台灣史 on 2026-12-09, fields simplified):

```
少年讀臺灣：臺灣史 (許耀雲, 九子; 未來出版)
  udn Library    臺中市立圖書館   可借 4/4 (4 of 4 available)
  Airiti iRead   臺南市立圖書館   (no loan status)
少年臺灣史 二○一九年增訂版
  HyRead One     https://one.ebook.hyread.com.tw/bookDetail.jsp?id=388916
```

How to read it:

- Each line under a book is one holding: platform, library, loan status and a link you can open.
- Holdings of the same book on different platforms and libraries are already merged.
- To borrow, open the link and sign in on that library's site with your library card.

### 2. Search only some platforms

Name them in your question:

```
Only search Taiwan Cloud Library and udn for 被討厭的勇氣
Skip HyRead and find 三體
```

The agent passes `platforms=["ebookservice", "udn"]` or similar, and no checkbox prompt appears. Codes: `hyread`, `ebookservice` (Taiwan Cloud Library), `udn`, `airiti` (Airiti iRead), `pubu`.

For speed, skip HyRead and Pubu. They are the slowest and the most often blocked.

### 3. See more results

By default you get up to 20 books, and up to 5 results per library. Ask for more:

```
Search 村上春樹 and list 50 books
```

The agent raises `max_results`. `count` is the merged total, so you can see whether the list was cut.

### 4. Check whether a library can lend it now

Find the book first, then ask:

```
Can I borrow this one from 臺北市立圖書館 right now?
```

- HyRead books: the agent calls `hyread_book_detail(<link>)` for each library's available, on-loan or hold count.
- udn: the search result already says 可借 x/y (x of y available).
- Other platforms give no loan status in search; open the link to see it on the library's page.

### 5. Check all 42 HyRead libraries one by one

```
Use the full HyRead scan for AI 2041 and list every library
```

The agent calls `hyread_search_all_libraries`. It takes 2–3 minutes and sends many requests, so HyRead can block your IP for a while. Usually `ebook_search_all` is enough: HyRead One already covers the 30 main libraries.

### Search tips

- **Use the most distinctive words of the title.** 原子習慣 works better than the full title with its subtitle, because each platform matches text differently.
- **Do not worry about 台 and 臺.** Both spellings are searched.
- **Try the author's name if the title finds nothing.** Taiwan Cloud Library, udn and Airiti all match author names (tested with 周婉窈 on 2026-12-09).
- **Two-character keywords are slower.** For example 三體 takes 4–5 s on udn. This is normal.
- **The same book shows twice?** Platforms without an ISBN (Airiti, Pubu, HyRead) merge on title and author only. Compare title, author and publisher.

### Reading `errors` and `skipped`

An entry in `errors` means that platform or library was **not searched successfully**. It does not mean the book is not there.

| Message | Meaning | What to do |
|---------|---------|------------|
| `ReadTimeout` (Pubu libraries) | Pubu is slow or down | Try later; results from other platforms are still valid |
| HyRead 限流中，約 N 分鐘後恢復 | Your IP sent HyRead too many requests | Wait the stated time; other platforms are not affected |
| HyRead 未啟用 | The Camoufox browser is not installed | Run `./install.sh` if you need HyRead |
| 逾時（180 秒） | A whole platform did not answer | Try later |

`skipped` lists libraries that need a login to search and so were not searched (Pubu Yilan and Penghu). This is not an error.

### Call it directly (for developers)

Without an agent, call the server with the FastMCP client:

```python
import asyncio
from fastmcp import Client

async def main():
    async with Client("server.py") as c:
        r = await c.call_tool("ebook_search_all", {
            "keyword": "少年台灣史",
            "platforms": ["ebookservice", "udn", "airiti"],
            "max_results": 10,
        })
        for book in r.data["books"]:
            print(book["title"])
            for h in book["holdings"]:
                print("  ", h["platform"], h["library"], h["status"], h["url"])
        print("errors:", r.data["errors"])

asyncio.run(main())
```

Run it with `.venv/bin/python` from the project folder.

## Tools

### `ebook_search_all`: search all five platforms

```
ebook_search_all(keyword, platforms=None, max_per_library=5, max_results=20)
```

| Parameter | Meaning |
|-----------|---------|
| `platforms` | Platform codes to search. If omitted, the user gets a checkbox prompt. If the client does not support it (MCP elicitation), or the user cancels or picks none, all five are searched. |
| `max_per_library` | Most results to take from each library. |
| `max_results` | Most merged books to return. `count` is the total before this cut. |

Returns:

- `books`: each has `title`, `author`, `publisher`, `isbn` and `holdings`. Each holding has `platform`, `library`, `url` and `status`.
- `errors`: platforms or libraries that failed. **A failure does not mean the book is not there.**
- `skipped`: libraries skipped because they need a login (Pubu Yilan and Penghu). These are not failures.
- `keyword`, `count`, `platforms_queried`.

Merge and sort rules:

- Books merge on a valid ISBN first. Periodical barcodes and ISSNs do not count.
- Without an ISBN, title and author are compared. Different volumes of a series and different issues of a periodical are kept apart.
- 台 and 臺 count as the same character. Taiwan Cloud Library and udn are searched with both spellings.
- A title equal to the keyword comes first, then titles that contain it. Within each level, more libraries comes first.

### HyRead tools

| Tool | Use |
|------|-----|
| `hyread_search(keyword, max_results=20)` | Search HyRead One's 30-library unified search (29 public libraries and the HyRead e-book store). |
| `hyread_search_all_libraries(keyword, max_results=3)` | Visit all 42 HyRead library sites one by one and list which have the book. Takes 2–3 minutes and sends many requests, so Cloudflare can rate-limit you. Use it rarely. |
| `hyread_book_detail(url)` | Book data and loan status per library. Accepts only `https://*.ebook.hyread.com.tw` URLs. |
| `hyread_session_status()` | Check whether Cloudflare lets requests through. |

## Speed and resources

Measured on 2026-12-09 with connections already open:

| Case | Time |
|------|------|
| Taiwan Cloud Library, udn and Airiti together | median about 1.5 s (about 5.8 s when libraries are queried one by one) |
| One HyRead search, browser already open | about 0.6 s |
| First HyRead search (browser starts) | about 5 s more |

- A search waits for the slowest platform. udn is slower for two-character keywords (about 4–5 s). Pubu sometimes takes more than 15 s; libraries that time out are listed in `errors`.
- Camoufox uses about 1–1.5 GB of memory while open. It closes 10 minutes after its last use and reopens on the next HyRead search. Without HyRead, the MCP server uses about 95 MB.

## How it works

```
MCP client
 └─ server.py (FastMCP, stdio)
     └─ merge.py: query platforms in parallel, merge, sort
         ├─ platforms/hyread.py: parked Camoufox tab
         └─ platforms/ebookservice.py, udn.py, airiti.py, pubu.py: httpx
             └─ platforms/_http.py: shared connections, timeout, retry
```

- **HTTP platforms**: shared long-lived connections, up to 20 libraries at once per platform. Connection errors and 5xx are retried up to 2 times. Read timeouts are not retried: the server got the request and is only slow.
- **Pubu**: one connection per library that keeps its library session, so later searches send 1 request each. An expired session is bound again once.
- **HyRead**: the site is behind Cloudflare, so [Camoufox](https://github.com/daijro/camoufox) (an anti-detection headless Firefox) keeps one tab on the HyRead One home page and submits the search form from that tab. The `mylibs` cookie decides which libraries are searched. The code writes that cookie directly instead of calling the site's per-library API, because a dozen calls in a row trigger a rate limit. To send fewer requests, HyRead images, fonts and CSS are not loaded, and requests are at least 3 seconds apart. After a rate limit, the end time is written to `~/.hermes/hyread-mcp/blocked_until`, and every MCP process on the computer waits until then.
- **Errors**: a failed platform or library only goes into `errors`; the other results still return. Timeouts, blocks and unknown pages are never reported as "no results".

## Troubleshooting

| Symptom | Cause and fix |
|---------|---------------|
| `errors` says "HyRead 限流中（Cloudflare 1015），約 N 分鐘後恢復" | This IP sent HyRead too many requests. Wait the stated time. Until then no HyRead requests are sent, because retrying only extends the block. Other platforms are not affected. |
| `errors` says "Cloudflare 驗證未通過" | Camoufox did not pass the challenge. Try again in a few minutes. |
| `ReadTimeout` for every Pubu library | Pubu is slow or down. Results from other platforms are still valid. |
| HyRead reports "HyRead 未啟用" | Installed with `--no-hyread`, or the Camoufox browser is missing. Run `./install.sh` again. |
| `ModuleNotFoundError` | The MCP `command` must point to `.venv/bin/python`, not the system Python. |

## Known limits

- Airiti, Pubu and HyRead search results have no ISBN, so they merge on title and author only. If the titles differ too much, one book can show as two.
- Only some platforms give a loan status. Otherwise `status` is `null`.
- Pubu publishes no list of partner libraries. Only the 5 libraries listed on the Ministry of Culture portal are included.
- HyRead's unified search covers at most 30 libraries. The other township libraries are only in `hyread_search_all_libraries`.
- Only one process can use the Camoufox profile at a time.
- Used on macOS. On Windows, GitHub Actions checks the install, the offline tests and that Camoufox starts. HyRead searches have not been run on Windows.

## Development

```
tw-ebook-mcp/
├── server.py                 MCP tool definitions
├── merge.py                  one-call search: parallel, merge, sort
├── platforms/                one adapter per platform, shared HTTP
├── libraries.json            library codes for the four HTTP platforms (made by scripts/build_libraries.py)
├── libids.json               HyRead library names and libids; order is priority, first 29 go into the unified search
├── tests/, test_server.py    offline tests (no network)
├── scripts/verify            run all offline tests; --live <platform> runs one real search
├── scripts/bench             time 5 keywords in a row
├── install.sh                macOS install
└── install.ps1               Windows install
```

```bash
scripts/verify                # offline tests
scripts/verify --live udn     # one real udn search
```

Each platform's search function returns `{"books": [...], "errors": [...]}`, with login-only libraries in `skipped`. A new platform that returns this shape is merged by `merge.py` without other changes.

## Fair use

- Use this tool to look up books you want to borrow. Do not use it to scrape or scan catalogs in bulk.
- Borrowing and holds still happen on each library's site with your library card. This tool does not touch accounts.
- HyRead is behind Cloudflare. Keep your use light, especially `hyread_search_all_libraries`.

## Thanks

- [Camoufox](https://github.com/daijro/camoufox)
- [Michelle37101/Library-Hyread-Ebook-Searching](https://github.com/Michelle37101/Library-Hyread-Ebook-Searching): HyRead library site list
- HyRead, Taiwan Cloud Library, udn Library, Airiti iRead, Pubu

## License

MIT. See [LICENSE](LICENSE).
