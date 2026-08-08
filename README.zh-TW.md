# hyread-mcp

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![English](https://img.shields.io/badge/README-English-green.svg)](README.md)
[![AI Agent](https://img.shields.io/badge/AI-MCP%20Ready-blue)](https://github.com/lunkerchen/hyread-mcp)
[![Platform](https://img.shields.io/badge/Platform-macOS-lightgrey.svg)](https://github.com/lunkerchen/hyread-mcp)

直接在你的 AI Agent 裡查詢台灣公共圖書館 HyRead 電子書館藏 — 一次呼叫搜尋全台 41 間公共圖書館。

## 為什麼有這個專案

HyRead（凌網）是台灣公共圖書館電子書平台的事實標準，但**沒有公開 API**，且所有端點都在 Cloudflare Turnstile 後面。這個專案把網站包成一個正式的 **MCP server** — 任何支援 MCP 的 agent（Hermes、Claude、Cursor...）都能原生查詢館藏。

## 功能

| 功能 | 說明 |
|------|------|
| 🏛️ **30 館一次查詢** | `hyread_search` 對 HyRead One 注入 29 公共圖書館 + 電子書店（伺服器上限 30），約 20 秒 |
| 🔭 **全台 41 館掃描** | `hyread_search_all_libraries` 串行拜訪每個圖書館子網域（避免限流），約 6-8 分鐘 |
| 📖 **書籍詳情** | `hyread_book_detail` 回傳各館可借狀態（可借閱/借出） |
| 🛡️ **Cloudflare 免疫** | 使用 [Camoufox](https://github.com/daijro/camoufox)（反偵測 Firefox）— headless、免權限、無視窗 |
| 🪶 **零基礎設施** | 本地 stdio 執行；無伺服器、無 API key、零成本 |

## 架構

```
Agent（Hermes 或任何 MCP client）
        │  stdio (JSON-RPC)
        ▼
server.py (FastMCP)
        │  Camoufox headless（持久 profile）
        │  JS 注入 30 館 libid → searchFormSubmit()
        ▼
HyRead（one.ebook.hyread.com.tw + 41 個 *.ebook.hyread.com.tw）
        ▲
        └── Cloudflare Turnstile → Camoufox 指紋通過
```

關鍵機制：網站把「已選查詢館」只存在頁面狀態（伺服器端不持久化），且伺服器拒絕超過 30 間（`searchLib invalid`）。因此 `hyread_search` 每次提交前先重建 29 個優先公共館 + HyRead 電子書店的 DOM 清單，再讀結果頁。

## 快速開始

### 前置需求

- macOS（Apple Silicon 或 Intel）
- [Hermes Agent](https://hermes-agent.nousresearch.com)（或其他 MCP client）
- [uv](https://docs.astral.sh/uv/)（或 Python 3.12 + venv）

### 安裝

```bash
git clone https://github.com/lunkerchen/hyread-mcp.git
cd hyread-mcp
./install.sh
```

腳本會：建 venv → 安裝依賴 → 下載 Camoufox 瀏覽器（約 300MB）→ 註冊 `hyread` MCP server 到 Hermes。

**重啟 Hermes session**，然後直接說：

```
查《原子習慣》HyRead 哪幾間圖書館有
```

### 手動註冊（其他 MCP client）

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

## 工具

| 工具 | 說明 | 延遲 |
|------|------|------|
| `hyread_search(keyword)` | 30 館一次查詢（29 公共 + 電子書店） | ~20 秒 |
| `hyread_search_all_libraries(keyword)` | 全台 41 館串行掃描 | ~6-8 分鐘 |
| `hyread_book_detail(url)` | 書目資料 + 各館可借狀態 | ~5 秒 |
| `hyread_session_status()` | Cloudflare 放行狀態檢查 | ~3 秒 |

## 專案結構

```
hyread-mcp/
├── server.py          # MCP server（FastMCP + Camoufox）
├── libids.json        # 41 館名稱 → libid 對照（從官方 modal dump）
├── install.sh         # 一鍵安裝（venv + Camoufox + MCP 註冊）
├── requirements.txt
├── README.md          # English
└── README.zh-TW.md    # 本檔
```

## 注意事項

- **伺服器上限**：HyRead 每次查詢最多 30 館；其餘 11 間鄉鎮圖書館只能透過 `hyread_search_all_libraries` 查。
- **選館是 session 級**：腳本每次搜尋前重新注入 30 館清單。
- **借閱/預約**仍需要在各館網站用借書證登入（MCP 暴露館藏，不碰帳號）。
- Camoufox 瀏覽器快取在 `~/Library/Caches/camoufox`。

## 致謝

- [Camoufox](https://github.com/daijro/camoufox) — 反偵測 Firefox
- [Michelle37101/Library-Hyread-Ebook-Searching](https://github.com/Michelle37101/Library-Hyread-Ebook-Searching) — 圖書館子網域清單與技術參考
- HyRead（凌網知識）— 被查詢的平台

## License

MIT — 見 [LICENSE](LICENSE)。
