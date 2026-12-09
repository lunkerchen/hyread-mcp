# tw-ebook-mcp

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![English](https://img.shields.io/badge/README-English-green.svg)](README.en.md)
[![MCP](https://img.shields.io/badge/MCP-server-blue)](https://github.com/lunkerchen/tw-ebook-mcp)
[![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Windows-lightgrey.svg)](https://github.com/lunkerchen/tw-ebook-mcp)

在 AI agent 裡用一句話查遍台灣公共圖書館的五個電子書平台。同一本書會合併成一筆，並列出每個平台、每個館的連結與借閱狀態。

```
你：查《少年台灣史》哪些電子書平台有
```

| 平台 | 代號 | 館數 | 需要 Camoufox |
|------|------|------|---------------|
| HyRead One（凌網） | `hyread` | 30 館統合入口 | 是 |
| 台灣雲端書庫 | `ebookservice` | 23 | 否 |
| udn 讀書館 | `udn` | 21 | 否 |
| 華藝 iRead | `airiti` | 19 | 否 |
| Pubu | `pubu` | 5（2 館需登入，略過） | 否 |

本專案原名 hyread-mcp。舊的四個 `hyread_*` 工具仍可使用。

## 安裝

需要 macOS 或 Windows 10/11 x64、[uv](https://docs.astral.sh/uv/)，以及 [Hermes Agent](https://hermes-agent.nousresearch.com) 或其他 MCP client。

```bash
git clone https://github.com/lunkerchen/tw-ebook-mcp.git
cd tw-ebook-mcp
./install.sh
```

`install.sh` 會建立 venv、安裝套件、下載 Camoufox 瀏覽器（約 1.3 GB，下載後驗證 sha256），並把 MCP server 以 `hyread` 這個名稱註冊到 Hermes。完成後重開 Hermes session。

不需要 HyRead 時，可以不下載瀏覽器：

```bash
./install.sh --no-hyread
```

這樣裝好後，其他四個平台照常可用；HyRead 會在 `errors` 回報「HyRead 未啟用：未安裝 Camoufox 瀏覽器」。

### Windows

在 PowerShell 執行：

```powershell
git clone https://github.com/lunkerchen/tw-ebook-mcp.git
cd tw-ebook-mcp
powershell -ExecutionPolicy Bypass -File install.ps1
```

不需要 HyRead 時加 `-NoHyread`。`install.ps1` 做的事跟 `install.sh` 相同。電腦上沒有 Hermes 時，它會印出一段 MCP 設定，貼進 MCP client 的設定檔即可（例如 Claude Desktop 的 `claude_desktop_config.json`）。

Windows 的 Python 路徑是 `.venv\Scripts\python.exe`，不是 `.venv/bin/python`。

### 其他 MCP client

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

## 使用方法

裝好後不用記工具名稱，直接用中文問 agent。agent 會自己挑工具、帶參數，再把結果整理給你看。

### 1. 查一本書在哪裡借得到

```
查《原子習慣》哪些電子書平台有
少年台灣史 有哪些圖書館可以借電子書？
```

agent 會呼叫 `ebook_search_all("原子習慣")`。如果你的 MCP client 支援勾選框，會先跳出五個平台讓你勾選；直接按確定或取消，就是五個全查。

回來的結果大致長這樣（2026-12-09 實查「少年台灣史」的節錄，欄位已簡化）：

```
少年讀臺灣：臺灣史（許耀雲、九子，未來出版）
  udn 讀書館   臺中市立圖書館   可借 4/4
  華藝 iRead   臺南市立圖書館   （無借閱狀態）
少年臺灣史 二○一九年增訂版
  HyRead One   https://one.ebook.hyread.com.tw/bookDetail.jsp?id=388916
```

閱讀方式：

- 一本書底下的每一行是一個館藏（`holdings`）：哪個平台、哪個館、借閱狀態，以及可直接點開的連結。
- 同一本書在不同平台、不同館的館藏已經合併在一起，不用自己比對。
- 想借就點連結，到該館網站用借書證登入後借閱或預約。

### 2. 只查某幾個平台

在問題裡直接說平台名稱即可：

```
只查台灣雲端書庫和 udn，有沒有《被討厭的勇氣》
不要查 HyRead，幫我找《三體》
```

agent 會帶 `platforms=["ebookservice", "udn"]` 之類的參數，這時不會再跳勾選框。平台代號：`hyread`、`ebookservice`（台灣雲端書庫）、`udn`、`airiti`（華藝）、`pubu`。

只要快，可以跳過 HyRead 和 Pubu：這兩個平台最慢，也最容易被擋。

### 3. 看更多結果

預設最多回 20 本，每館最多取 5 筆。想看更多就直接說：

```
查「村上春樹」，列 50 本
```

agent 會調整 `max_results`。`count` 是合併後的總本數，可以判斷有沒有被截掉。

### 4. 查某一館能不能借

先查到書，再問借閱狀態：

```
這本在臺北市立圖書館現在可以借嗎？
```

- HyRead 的書：agent 會用 `hyread_book_detail(<連結>)` 查各館的「可借閱／借出／預約人數」。
- udn：搜尋結果本身就有「可借 x/y」。
- 其他平台搜尋時不提供借閱狀態，請點連結到館方頁面看。

### 5. 想知道 HyRead 全台 42 個館各自有沒有

```
用 HyRead 全台掃描查《AI 2041》，列出每間圖書館
```

agent 會呼叫 `hyread_search_all_libraries`。要 2–3 分鐘，送出的請求很多，容易讓你的 IP 被 HyRead 暫時封鎖。一般情況用 `ebook_search_all` 就夠了：HyRead One 已涵蓋 30 個主要圖書館。

### 搜尋技巧

- **用書名裡最特別的幾個字**：「原子習慣」比「原子習慣：細微改變帶來巨大成就的實證法則」好。各平台比對全文的方式不同，太長的書名反而可能查不到。
- **「台」「臺」不用管**：兩種寫法會自動都查。
- **查不到時換作者名**：雲端書庫、udn、華藝都能用作者名查（2026-12-09 實測「周婉窈」）。
- **兩個字的關鍵字比較慢**：例如「三體」，udn 要 4–5 秒，屬正常現象。
- **同一本書出現兩筆**：沒有 ISBN 的平台（華藝、Pubu、HyRead）只能靠書名和作者合併；寫法差太多時就會分開。看書名、作者、出版社判斷即可。

### 看懂 `errors` 和 `skipped`

結果裡如果有 `errors`，代表某些平台或館這次**沒查成功**，不代表那裡沒有這本書。常見情況：

| 訊息 | 意思 | 怎麼辦 |
|------|------|--------|
| `ReadTimeout`（Pubu 各館） | Pubu 伺服器太慢或故障 | 晚點再查，或先看其他平台的結果 |
| HyRead 限流中，約 N 分鐘後恢復 | 你的 IP 對 HyRead 送了太多請求 | 等時間過了再查；其他平台不受影響 |
| HyRead 未啟用 | 沒裝 Camoufox 瀏覽器 | 需要 HyRead 就重跑 `./install.sh` |
| 逾時（180 秒） | 整個平台都沒回應 | 稍後再試 |

`skipped` 列出的是需登入才能搜尋、所以沒查的館（目前是 Pubu 宜蘭縣、澎湖縣），這不是錯誤。

### 直接呼叫（給開發者）

不透過 agent，也可以用 FastMCP client 直接呼叫：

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

在專案資料夾內用 `.venv/bin/python` 執行。

## 工具

### `ebook_search_all`：五平台一鍵搜尋

```
ebook_search_all(keyword, platforms=None, max_per_library=5, max_results=20)
```

| 參數 | 說明 |
|------|------|
| `platforms` | 要查的平台代號清單。沒填時會跳出勾選框讓使用者選；客戶端不支援勾選框（MCP elicitation）、使用者取消或都沒勾時，五個平台全查。 |
| `max_per_library` | 每館最多取幾筆。 |
| `max_results` | 合併後最多回傳幾本。`count` 是截斷前的總數。 |

回傳：

- `books`：每本有 `title`、`author`、`publisher`、`isbn`、`holdings`。`holdings` 每筆是 `platform`、`library`、`url`、`status`。
- `errors`：查失敗的平台或館。**查失敗不等於沒有這本書。**
- `skipped`：需登入才能搜尋而略過的館（Pubu 宜蘭縣、澎湖縣），不算失敗。
- `keyword`、`count`、`platforms_queried`。

合併與排序規則：

- 先用有效的 ISBN 合併。期刊條碼和 ISSN 不算 ISBN。
- 沒有 ISBN 時，比對書名和作者。同系列的不同集數、同一刊物的不同期數不會合併。
- 「台」和「臺」視為同一個字。台灣雲端書庫和 udn 會兩種寫法都查。
- 書名等於關鍵字的排最前面，其次是書名包含關鍵字的；同一級再依館數多寡排序。

### HyRead 工具

| 工具 | 用途 |
|------|------|
| `hyread_search(keyword, max_results=20)` | 查 HyRead One 的 30 館統合入口（29 個公共圖書館加 HyRead 電子書店）。 |
| `hyread_search_all_libraries(keyword, max_results=3)` | 逐一查全台 42 個 HyRead 館站，列出每館有沒有。約 2–3 分鐘，送出的請求很多，容易被 Cloudflare 限流，請少用。 |
| `hyread_book_detail(url)` | 書目資料與各館借閱狀態。只接受 `https://*.ebook.hyread.com.tw` 的網址。 |
| `hyread_session_status()` | 檢查 Cloudflare 是否放行。 |

## 速度與資源

在 2026-12-09 實測，連線已建立：

| 情況 | 耗時 |
|------|------|
| 雲端書庫、udn、華藝三平台一起查 | 中位數約 1.5 秒（同條件逐館串行約 5.8 秒） |
| HyRead 一次查詢（瀏覽器已開） | 約 0.6 秒 |
| HyRead 第一次查詢（要啟動瀏覽器） | 多約 5 秒 |

- 整次搜尋會等最慢的平台回來。udn 處理兩個字的關鍵字較慢（約 4–5 秒）。Pubu 伺服器有時要 15 秒以上才回應，逾時的館會列在 `errors`。
- Camoufox 開著時約佔 1–1.5 GB 記憶體。最後一次使用 10 分鐘後會自動關閉，下次查 HyRead 再開。不用 HyRead 時，MCP 只佔約 95 MB。

## 運作方式

```
MCP client
 └─ server.py（FastMCP，stdio）
     └─ merge.py：五平台並行查詢，合併、排序
         ├─ platforms/hyread.py：Camoufox 常駐分頁
         └─ platforms/ebookservice.py、udn.py、airiti.py、pubu.py：httpx
             └─ platforms/_http.py：共用連線、timeout、重試
```

- **HTTP 平台**：共用常駐連線，每平台同時查最多 20 館。連線錯誤和 5xx 最多重試 2 次；讀取逾時不重試，因為伺服器已收到請求，只是回得慢。
- **Pubu**：每館各自一個連線並保留綁館狀態，之後每次搜尋只送 1 個請求。綁館狀態過期時會自動重綁一次。
- **HyRead**：網站在 Cloudflare 後面，所以用 [Camoufox](https://github.com/daijro/camoufox)（反偵測 Firefox，headless）開一個分頁停在 HyRead One 首頁，搜尋時在分頁裡直接送出表單。要查哪些館由 `mylibs` cookie 決定，程式會直接寫入這個 cookie，不逐館呼叫網站的選館 API，因為連續呼叫十幾次就會被限流。為了少送請求，HyRead 的圖片、字型、CSS 一律不載入，每次請求至少間隔 3 秒；被限流後解除時間寫在 `~/.hermes/hyread-mcp/blocked_until`，同一台電腦上的每個 MCP 程序都會等到這個時間才再送請求。
- **錯誤**：任一平台或館失敗只會列進 `errors`，其他結果照常回傳。逾時、被擋、看不懂的頁面都不會被當成「查無」。

## 疑難排解

| 症狀 | 原因與處理 |
|------|-----------|
| `errors` 出現「HyRead 限流中（Cloudflare 1015），約 N 分鐘後恢復」 | 這個 IP 短時間送太多請求給 HyRead。等到時間過了再查；期間程式不會再送 HyRead 請求，重試只會延長封鎖。其他平台不受影響。 |
| `errors` 出現「Cloudflare 驗證未通過」 | Camoufox 沒通過挑戰。過幾分鐘再試。 |
| Pubu 各館 `ReadTimeout` | Pubu 伺服器回應太慢或暫時故障。其他平台結果仍有效。 |
| HyRead 回報「HyRead 未啟用」 | 用 `--no-hyread` 安裝，或 Camoufox 瀏覽器不存在。重跑 `./install.sh`。 |
| `ModuleNotFoundError` | MCP 設定的 `command` 要指向 `.venv/bin/python`，不是系統 Python。 |

## 已知限制

- 華藝、Pubu、HyRead 的搜尋結果沒有 ISBN，只能靠書名和作者合併；寫法差太多時，同一本書可能分成兩筆。
- 只有部分平台提供借閱狀態，沒有時 `status` 是 `null`。
- Pubu 沒有公開的合作館清單，目前只收文化部入口頁列出的 5 館。
- HyRead 統合入口一次最多 30 館。其他鄉鎮館只能用 `hyread_search_all_libraries` 查。
- Camoufox 的持久 profile 同時只能被一個程序使用。
- 在 macOS 上實際使用過；Windows 由 GitHub Actions 驗證安裝、離線測試和 Camoufox 啟動，沒有在 Windows 上實際查過 HyRead。

## 開發

```
tw-ebook-mcp/
├── server.py                 MCP 工具定義
├── merge.py                  一鍵搜尋：並行、合併、排序
├── platforms/                各平台 adapter 與共用 HTTP
├── libraries.json            四個 HTTP 平台的館別代碼（由 scripts/build_libraries.py 產生）
├── libids.json               HyRead 館名與 libid；順序即優先序，前 29 館進統合查詢
├── tests/、test_server.py     離線測試（不連網）
├── scripts/verify            執行所有離線測試；--live <平台> 連線實測一次
├── scripts/bench             連續查 5 個關鍵字量速度
├── install.sh                macOS 安裝
└── install.ps1               Windows 安裝
```

```bash
scripts/verify                # 離線測試
scripts/verify --live udn     # 實際查一次 udn
```

每個平台的搜尋函式都回傳 `{"books": [...], "errors": [...]}`，需登入而略過的館另外放在 `skipped`。新增平台時照這個格式寫，`merge.py` 就能直接合併。

## 使用原則

- 本工具只用來查個人想借的書。不要用來大量抓取或批次掃描館藏。
- 借閱與預約仍要到各館網站用借書證登入。本工具不碰帳號。
- HyRead 有 Cloudflare 保護。請保持低頻使用，尤其是 `hyread_search_all_libraries`。

## 致謝

- [Camoufox](https://github.com/daijro/camoufox)
- [Michelle37101/Library-Hyread-Ebook-Searching](https://github.com/Michelle37101/Library-Hyread-Ebook-Searching)：HyRead 館站清單
- HyRead（凌網）、台灣雲端書庫、udn 讀書館、華藝 iRead、Pubu

## License

MIT，見 [LICENSE](LICENSE)。
