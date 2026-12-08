# PLAN：多平台電子書一鍵搜尋（hyread-mcp → tw-ebook-mcp）

目標：一個 MCP 工具 `ebook_search_all` 同時查 HyRead、台灣雲端書庫、udn 讀書館、華藝 iRead、Pubu，依 ISBN 合併同一本書，回報「哪本書在哪個平台、哪間圖書館」。HyRead 以外的平台不需要 Camoufox。

## 基準線（2026-12-08，commit 3217859）

- `python test_server.py` → `ok`，exit 0（Python 3.12，requirements.txt 全裝）。
- server.py 380 行、test_server.py 107 行；工具 4 個：`hyread_search`、`hyread_search_all_libraries`、`hyread_book_detail`、`hyread_session_status`。
- `import server` 需要 camoufox（頂層 import）。
- httpx 0.29.0 已是 fastmcp 的傳遞依賴，新平台不加新套件。
- 實測端點（curl 可直接拿 JSON，無 Cloudflare）：
  - 台灣雲端書庫：`GET https://www.ebookservice.tw/api/1.00/search/web/{site}/2/{size}/{page}?q=`（`tpe` 查「原子習慣」found=20）
  - udn：`GET https://reading.udn.com/udnLibService/libraryProduct/v4/searchBookData/{siteId}?kw=&opt=0&page=1&amount=`（`tpml` 查「村上春樹」total=2）
  - 華藝、Pubu：未實測。華藝各館子網域如 `tpml.airitibooks.com`；Pubu 館網址 `https://www.pubu.com.tw/library/<libId>`。
  - 對照表來源：`https://ebook.moc.gov.tw/` 首頁列出各縣市 × 平台連結；`https://www.ebookservice.tw/` 列出雲端書庫各縣市站。

## 共用約定（所有任務照這個寫）

- 平台模組放 `platforms/<name>.py`，每個模組提供：
  `async def search(keyword: str, max_results: int) -> {"books": [Book], "errors": [{"library": str, "error": str}]}`
- `Book` 是 dict：`platform`、`library`、`title`、`author`、`publisher`、`isbn`（無則 `None`，去掉連字號）、`url`、`status`（無則 `None`）。
- HTTP 一律用 `platforms/_http.py`（主控已寫，`tests/test_http.py` 驗過）：`client()`、`request(c, method, url, **kw)`（timeout 15 秒、5xx／連線錯誤重試 2 次）、`libraries(platform)`（讀 libraries.json）、`per_library(libs, fn)`（並行 5，單館失敗進 errors）。不要在 adapter 裡另寫重試或並行。
- 查不到和查失敗要分開：失敗進 `errors`，不可回報成 0 筆。
- 需登入才能搜尋的館（2026-12-08 使用者決定）：在 `libraries.json` 標 `"login_required": true`，adapter 不查，回傳多一個 `"skipped": [{"library": str, "reason": "需登入才能搜尋"}]`，不算 errors。`skipped` 是選填欄位，沒有略過的館可省略。
- 驗證一律用 `scripts/verify`（T0 產出），不另寫臨時腳本。

## 任務

格式：`[ ] id｜負責模型｜可改範圍｜依賴｜驗收條件｜證據｜狀態`

- [x] T0｜implementer｜`scripts/verify`｜-｜(1) `scripts/verify` exit 0 並執行 `test_server.py` 與 `tests/test_*.py`（沒有檔案時跳過）；(2) `scripts/verify --live <platform>` 呼叫 `platforms/<platform>.py` 的 `search("原子習慣", 5)`，印出筆數與 errors，`books` 為空或有 errors 時 exit 1；(3) 先在壞版本上失敗一次：把 `test_server.py` 一條 assert 改錯，`scripts/verify` 要 exit 非 0｜2026-12-08 主控複驗：無參數 exit 0；改壞 test_server.py 第 11 行 → exit 1；`--live` 假模組 1 筆 → 0、空結果 → 1、不存在 → 1；`bash -n` 0。主控補 tests/ 的 PYTHONPATH（未補時 `import platforms` ModuleNotFoundError，補後 exit 0）｜完成
- [x] T1｜implementer｜`server.py`、`platforms/__init__.py`、`platforms/hyread.py`、`test_server.py`｜T0:`scripts/verify`｜(1) HyRead 邏輯移到 `platforms/hyread.py`，server.py 只留工具定義，4 個 `hyread_*` 工具行為不變；(2) `platforms/hyread.py` 提供共用約定的 `search()`（包 `hyread_search`）；(3) camoufox 改成延遲 import：`python -c "import sys; sys.modules['camoufox']=None; import server"` exit 0；(4) `scripts/verify` exit 0reviewer PASS；主控複驗：verify exit 0；camoufox 擋掉時 import server exit 0；與 HEAD:server.py 逐行 diff 只有延遲 import、libids.json 路徑改 parent.parent、新增 search()；server.py 380→43 行。壞版本（except 改 ZeroDivisionError）verify 失敗。｜完成
- [x] T2｜implementer｜`scripts/build_libraries.py`、`libraries.json`｜-｜(1) 腳本從 ebook.moc.gov.tw 首頁與 www.ebookservice.tw 抓出各平台館別代碼，寫成 `libraries.json`：`{"ebookservice": [{"code","name"}], "udn": [...], "airiti": [...], "pubu": [...]}`；(2) 重跑腳本輸出相同（`git diff --exit-code libraries.json`）；(3) `python -c` 檢查 ebookservice ≥ 20 筆、其他三個平台各 ≥ 1 筆；實際筆數寫進證據欄｜2026-12-08 主控複驗：sha256 022b1cc0… 兩次相同；ebookservice 23（全部 23 站搜尋 API success:true）、udn 25（checkLibId 全過，含澳門 mcl 與「限館內」變體）、airiti 4、pubu 5（子網域與 libId 全部 HTTP 200）。airiti／pubu 只取自文化部首頁，非完整名單｜完成
- [x] T3｜implementer｜`platforms/ebookservice.py`、`tests/test_ebookservice.py`、`tests/fixtures/ebookservice*.json`｜T2:`libraries.json` 的 ebookservice 代碼；T0:`scripts/verify`｜(1) 離線測試：用存下的 API 回應 fixture 驗證解析出 title/author/isbn/url/library；(2) 一個站 timeout 時其他站照常回傳，該站進 errors（假 transport 測）；(3) `scripts/verify --live ebookservice` exit 0｜2026-12-08 主控複驗：verify exit 0；live 23 站 110 本 0 errors；移除 success 檢查 → 測試失敗；author 改回空字串 → 測試失敗。第 1 輪退回（標題實體、空作者→None）已修。註：雜誌 isbn 欄可能是 ISSN／條碼；各站同一本書 id 相同｜完成
- [x] T4｜implementer｜`platforms/udn.py`、`tests/test_udn.py`、`tests/fixtures/udn*.json`｜T2:`libraries.json` 的 udn 代碼；T0:`scripts/verify`｜同 T3 三條，平台換成 udn；`maxCopy` 等借閱欄位有就填 `status`｜2026-12-08 主控複驗：verify exit 0；live 5 本 0 errors，約 1.2 秒。implementer 附兩個壞版本（status 非 200 吞掉、單館例外吞掉）各自失敗。作者／ISBN 來自詳情 API（N+1，已註 shortcut）；單本詳情失敗會讓整館進 errors（不靜默）｜完成
- [x] T5｜implementer｜`platforms/airiti.py`、`tests/test_airiti.py`、`tests/fixtures/airiti*`｜T2:`libraries.json` 的 airiti 代碼；T0:`scripts/verify`｜(1) 找出不需登入的搜尋端點，把端點與參數寫在模組 docstring；(2) 同 T3 三條。找不到免登入端點或有 Turnstile／CAPTCHA 時停下，回報證據，不繞過｜2026-12-08 主控複驗：verify exit 0；live 4 館 20 本 0 errors。端點 `GET https://<code>.airitibooks.com/Search/SearchResult`（HTML，免登入）。implementer 附兩個壞版本失敗，並抓到「有結果頁也含隱藏 noResultSet 範本」的真實錯誤。列表頁無 ISBN／借閱狀態，isbn、status 固定 None｜完成
- [x] T6｜implementer｜`platforms/pubu.py`、`tests/test_pubu.py`、`tests/fixtures/pubu*`｜T2:`libraries.json` 的 pubu 代碼；T0:`scripts/verify`｜同 T5，平台換成 Pubu｜2026-12-08 主控複驗：verify exit 0；live 12 本、2 errors（宜蘭 ilccb、澎湖 phhcc 需登入才能綁館搜尋），驗收 4 未過。端點免登入：login 頁取館內部 id → GET /library/<id> 綁館 → /library/search。ISBN 一律 None。第 1 輪退回：依使用者決定，(5) `scripts/build_libraries.py` 對 pubu ilccb、phhcc 輸出 `login_required: true`，其他三段不變；(6) adapter 略過這些館並列入 `skipped`；離線測試驗證被略過的館不發請求、出現在 skipped、不在 errors（先在壞版本失敗一次）；(7) `--live pubu` exit 0｜第 1 輪修正後主控複驗：verify exit 0；sha256 bda9879f… 重跑相同；live 9–12 本 0 errors，skipped＝宜蘭縣、澎湖縣；拿掉 skipped 輸出 → 測試 KeyError｜完成
- [x] T2b｜implementer｜`scripts/build_libraries.py`、`libraries.json`｜T5:airiti 合作館清單 URL（本次只做 airiti；pubu 清單等 T6 回來另議）｜(1) airiti 改從 `https://www.airitibooks.com/OtherLibraries/ToOtherLibraryLoginIndex`（`li.ulLiClass`，`unitid=L` 公共館、排除 Oversea，`unWebsiteCode` 轉小寫為子網域）產生；主控已實測 17 個公共館子網域可連、亂打的子網域連不上；(2) 重跑輸出 sha256 相同；(3) airiti ≥ 15 筆，每個 code 的 `https://<code>.airitibooks.com/` 回 200；(4) `scripts/verify` 與 `--live airiti` exit 0｜2026-12-08 主控複驗：sha256 5aa3b945… 與 implementer 相同；ebookservice/udn/pubu 三段與舊檔相等；airiti 19 館（官方 18 公共館扣海外 ccsncl，加 culturalpthg、ilccb），live 90 本 0 errors｜完成
- [x] T7｜implementer｜`server.py`（只加工具；簽名含 max_per_library）、`merge.py`、`tests/test_merge.py`｜T1:`platforms/hyread.py` 的 `search()`；T3–T6:各 `platforms/*.py` 的 `search()`｜(1) 新工具 `ebook_search_all(keyword, platforms=None, max_results=20)` 並行呼叫各平台；(2) 回傳含各平台 `skipped`；`merge.py` 依 ISBN 合併，無 ISBN 時用正規化書名＋作者；同一本書的各館列在 `holdings`；(3) 離線測試：兩平台同 ISBN 合併成一筆；某平台丟例外時其他平台結果照常回傳、該平台進 `errors`；camoufox 不可用時 HyRead 進 `errors`（`"HyRead 未啟用：未安裝 Camoufox"`），其他平台照常；(4) `scripts/verify` exit 0；(5) 作者比對：去掉括號內容（全形與半形）、依「、，,;；/」拆成多位作者，正規化後任一位相同即視為相同作者；書名比對另接受「主書名相同」（第一個「：:（(」之前的部分，正規化後長度 ≥ 4）且作者相同；(6) 排序先看相關度：正規化書名或主書名等於正規化關鍵字 → 第 1 級，書名包含關鍵字 → 第 2 級，其他 → 第 3 級；同級再依 holdings 數由多到少；(7) live：`search_all('原子習慣')` 第 1 名是《原子習慣：細微改變帶來巨大成就的實證法則》，且 udn 與 airiti 的這本合併為同一組｜2026-12-08 主控複驗第 1 版：(1)–(4) 通過，live 5 平台約 6 秒、18 組 0 errors；但《原子習慣》因作者寫法不同（「詹姆斯．克利爾、蔡世偉」vs「詹姆斯‧克利爾（James Clear）」）分成第 8、13 名，雜誌因館數多排最前。補 (5)–(7)，第 1 輪退回。第 2 版主控複驗：verify exit 0；live「原子習慣」第 0 名為該書且 holdings 含 airiti、udn；「村上春樹」25 組正常。implementer 附合併、排序兩個壞版本失敗。觀察：hyread 偶發 Cloudflare 未通過、airiti「教育雲電子書」頁面結構不同（皆正確進 errors）；(8) ISBN 有效性：只把 10 碼或以 978／979 開頭的 13 碼當 ISBN 分組，其他值（8 碼 ISSN、977 開頭期刊條碼等）視為無 ISBN；(9) 主書名規則收緊（取代 (5) 的主書名部分）：先只移除含「附」或「贈」的括號說明，移除後書名相同且作者相符 → 合併；否則只有一方的完整書名（移除上述說明後）等於另一方的主書名、且作者相符，才合併；雙方都有副標而副標不同時不合併，括號內的集數（如「(1)」「(2)」）不可被移除；(10) 排序級別的主書名不受長度 ≥ 4 限制（關鍵字「三體」對「三體：地球往事」為第 1 級）；(11) hyread 是單一入口，傳 max_results 而非 max_per_library；(12) 測試含 reviewer 的真實反例：《經理人070期》與《經理人071期》（同 9771813239000）不合併；《天丹虎飛：雙蛇抱杖平行畢典》與《天丹虎飛：黃金小鎮黃金心》同作者不合併；《鬼滅之刃(1)》《鬼滅之刃(2)》同作者不合併；(7) 的兩組仍合併。各類至少一條先在現行版本失敗｜reviewer 2026-12-08：T1 PASS；T7 (1)–(7) PASS 但 blocking 2 項（雜誌期數共用 ISSN 條碼被併、系列不同集因主書名相同被併）→ 補 (8)–(12)，第 2 輪退回。第 2 輪主控複驗：verify exit 0；live 原子習慣第 0 名仍合併 airiti＋udn；經理人 070／071／076／092／107 期各自成組；鬼滅之刃(1)(2) 不合併；implementer 附 ISBN、主書名、排序、hyread max_results 四個壞版本失敗。server.py docstring 已同步；reviewer 第 2 次（2026-12-08）：(8)(10)(11)(12) PASS，(9) FAIL：只有系列名的橋書（《天丹虎飛》）會把《…雙蛇抱杖平行畢典》《…黃金小鎮黃金心》串成一組（`_same` 比對整組累積的主書名）→ 第 3 輪退回（最後一輪）。另記：HyRead 查無判斷靠整頁含「查無／沒有符合」，限流解除後要存真實結果頁與查無頁 fixture 並縮小判斷範圍。第 3 輪主控複驗：verify all ok；三本橋書 6 種排列皆無一組同時含兩個副標；implementer 附橋書測試在修正前失敗（三本併成 1 組）；live 四平台原子習慣第 0 名仍合併 airiti＋udn。剩餘觀察：作者以整組聯集比對，橋書理論上可串起作者不同的同名書（未處理，罕見）｜完成
- [x] T8｜implementer｜`README.md`、`README.en.md`、`install.sh`、`requirements.txt`｜T7:`ebook_search_all` 的參數與回傳格式｜(1) README 中英文加 `ebook_search_all` 與五平台說明，標題改 tw-ebook-mcp；(2) `install.sh --no-hyread` 不下載 Camoufox 也能註冊 MCP；`bash -n install.sh` exit 0；(3) requirements.txt 明確鎖 `httpx==0.29.0`；(4) `scripts/verify` exit 0｜2026-12-08 主控複驗：`bash -n install.sh` 0；verify all ok；implementer 以 stub 乾跑證明 `--no-hyread` 不呼叫 curl/shasum/unzip、不帶參數呼叫 curl 1 次、未知參數 exit 2；README 中英改名 tw-ebook-mcp、五平台、已知限制，Emoji／主理人 0 筆。主控補：只裝套件沒瀏覽器時 camoufox 拋 CamoufoxNotInstalled（不會自動下載），hyread_search 改回「HyRead 未啟用：未安裝 Camoufox 瀏覽器」；test_server.py 新斷言修正前失敗。未實跑完整安裝、未測 Linux｜完成
- [x] T9｜使用者｜GitHub repo 改名 `lunkerchen/hyread-mcp` → `lunkerchen/tw-ebook-mcp`｜T8:README 新名稱｜改名後 `git ls-remote https://github.com/lunkerchen/hyread-mcp` 仍可連（GitHub 轉址）｜2026-12-08 使用者核准後主控執行 `gh repo rename tw-ebook-mcp`：`git ls-remote` 新舊網址都回 HEAD 3217859；origin 改成新網址；README 中英連結與 git clone 改新名｜完成

## 平台選擇（2026-12-08 使用者指示「設計選項，問用戶要搜什麼平台」，選定：沒指定時跳勾選框）

- `ebook_search_all` 沒帶 `platforms` 時用 MCP elicitation 跳五平台多選框；有帶就不問；客戶端不支援、取消或都不勾 → 全查。`ctx` 由 FastMCP 注入，不出現在工具參數。
- 證據：test_server.py 新增 5 條斷言，壞版本（拿掉詢問）失敗；FastMCP 記憶體內 Client 實測：有 elicitation handler 回選擇的平台、無 handler 回全查，schema 為五個 const＋中文 title 的多選陣列。README 中英同步。

## 效能目標（2026-12-08 使用者 /goal：五平台都正常運作，並提效 100 倍以上）

- 比較對象：舊工具 `hyread_search_all_libraries`（HyRead 42 站逐館串行，回各館館藏）vs 新工具 `ebook_search_all`（五平台並行；HyRead 部分走 HyRead One 統合入口 30 館，不逐館列館藏）。兩者範圍不同，倍數只代表「查到全台電子書的等待時間」。
- 量法：`scripts/bench`（常駐程序內連續查 5 個關鍵字，記 cold 與 warm）；`scripts/bench --baseline`（舊工具）。
- 判定：warm 中位數 ≤ 基準線 ÷ 100；5 個關鍵字 errors 為空。
- 錯誤分兩類（2026-12-08 主控決定，取代原「HyRead 偶發 Cloudflare 也要能自動恢復」）：受管挑戰（Just a moment）→ 自動重開首頁重試一次；Cloudflare 1015 限流（HTTP 429）→ 不重試，回報「約 N 分鐘後恢復」，期間不再送任何 HyRead 請求。限流無法靠重試恢復，重試只會延長封鎖。
- 已做：
  - `_http.shared()` 常駐 client（連線池、cookie）；同平台並行 5→20。
  - Pubu 綁館狀態常駐（重用時每館 1 個請求，過期自動重綁一次；tests/test_pubu.py (6)(7) 在兩個壞版本上失敗過）。
  - udn 同館詳情並行。
  - HyRead：常駐分頁停在 HyRead One 首頁，搜尋改成頁內 POST `/searchList.jsp`（keyword＋searchLib，與首頁表單相同），不再每次開首頁（約 7 秒）。1015 偵測放在共用 `_open` 與 POST 回應，記住解除時間；`hyread_search`、`hyread_book_detail`、`hyread_session_status`、42 站掃描皆回報限流錯誤。test_server.py 新增 9 條斷言；兩個壞版本（`_open` 不檢查封鎖、POST 回應不檢查 1015）各自失敗。
- 實測（2026-12-08 23:15，四個 HTTP 平台，不含 HyRead）：原子習慣 4.14s（cold）、村上春樹 1.59s、哈利波特 1.58s、被討厭的勇氣 1.55s、三體 13.96s；全部 0 errors。三體慢在 udn：伺服器對 2 字關鍵字每館約 2 秒、同時約 12 個請求，21 館分兩波約 4.7 秒（curl 21 並行實測），客戶端無法再壓。
- 事件：23:03 左右 HyRead One 回 Cloudflare 1015（retry-after 3331 秒，約 00:03 解除）。主因是今晚實測量加上舊 42 站掃描。已停掉基準線掃描；解除前不送 HyRead 請求，不換 IP／proxy／profile 繞過。
- 2026-12-09 使用者實查「少年台灣史」發現兩個問題，主控修正：
  - Pubu 伺服器單次可達 47 秒（curl 同請求兩次：0.3 秒、46.9 秒），讀取逾時又重試 2 次 → 三館各約 47 秒、整次 71 秒。`_http.request` 改成讀取逾時不重試（連線錯誤、5xx 照舊）；tests/test_http.py 新斷言修正前失敗（calls=3）。
  - 「台／臺」：ebookservice、udn 不視為同字（用「台」查不到 udn 臺中館《少年讀臺灣：臺灣史》）。`merge.py` 對這兩平台兩種寫法都查、同館同網址去重；`_norm` 把臺視為台（排序與合併）。tests/test_merge.py 第 12 段修正前失敗。live「少年台灣史」三平台 1.2 秒，該書合併 udn 臺中（可借 4/4）＋ airiti 臺南。
- 2026-12-09 00:0x HyRead 實測（限流解除後）：常駐分頁 4.7 秒開好；頁內 POST 每次約 0.6 秒，「少年台灣史」找到《少年臺灣史 二○一九年增訂版》。但結果頁只列 7 館：伺服器不採用表單的 searchLib，只和 mylibs cookie 取交集（送第 8–14 館 → 0 館）。舊 `_sync_mylibs` 用 myLib.jsp 每館一個請求，第 10 次起回 429 → 再次觸發限流（很可能也是第一次限流的原因之一）。修正：`_sync_mylibs` 直接寫入同格式的 httpOnly cookie（`%23` 串接），不送請求；`_one()` 開好常駐分頁時同步一次。查無判斷縮到 `.bookList` 區塊（真實查無頁為「您選的圖書館查無結果」）。test_server.py 兩條新斷言各在修正前失敗；真實存檔頁：結果頁 1 本、查無頁判成查無。
- HyRead 請求預算：約 10 個以上的連續請求就會 429。量測時 HyRead 只跑 `scripts/bench`（1 次開頁＋5 次 POST）；舊 42 站掃描每站多個請求，不可整批實跑，只量 2–3 站外推並標註。
- 待做（HyRead 解除後，依序）：(a) 一次頁內 POST 確認可解析且 searchLib 生效；(b) 一次 `scripts/bench`；(c) 最後才量基準線，印每站耗時，遇第一個 429 即停，以乾淨站點外推並標註「外推」。
- 注意：Camoufox 持久 profile 同時只能一個程序使用（`A copy of Camoufox is already open`），量測時不可並行跑兩個含 HyRead 的程序。

## 閘門

- T0、T2–T6、T8：可逆小範圍，驗收通過即可合併。
- T1、T7：動到共用模組與工具介面，確定性檢查加 reviewer。
- 整體跨 3 個以上模組、預估超過 300 行 → 屬大型改動：reviewer 通過後交 gpt-6.2-sol 唯讀驗收（依本檔各列條件逐列 PASS／FAIL）。
- T9（改 repo 名稱、對外）：等使用者核准。

## 並行

- 第一批：T0、T2 並行。
- 第二批：T1、T3、T4、T5、T6 並行（各自只動自己的 `platforms/<name>.py` 與 `tests/test_<name>.py`，不互相衝突）。
- 第三批：T7 → T8 → T9。

## 下一步／阻礙

- 下一步：reviewer 一併審 T1、T7；通過後派 T8。
- 已修：airiti「教育雲電子書」錯誤（主控 2026-12-08）。根因：搜尋只有一筆結果時華藝 302 直接跳詳目頁，任何館都會發生。`platforms/airiti.py` 新增 `parse_detail()`（詳目頁有 ISBN）；`tests/test_airiti.py` 新增單筆 302 斷言，修正前 19 館全進 errors、修正後通過；fixture `tests/fixtures/airiti_detail.html`。live「村上春樹」55 本 0 errors（nlpi 回《大亨小傳》含 ISBN）、「原子習慣」90 本 0 errors；verify exit 0。
- 已決：udn 澳門與「限館內」站點排除（使用者 2026-12-08）。主控改 `scripts/build_libraries.py` 依館名過濾，移除 ksmin、mcl、tpc01、tpmlin，udn 25→21；其他三段不變；sha256 5d31b187… 重跑相同；verify exit 0；`--live udn` 5 本 0 errors。
- 阻礙：華藝、Pubu 端點未實測（T5、T6 可能卡在需登入）。
- 待決：pubu 5 館只取自文化部首頁，Pubu 沒有公開合作館清單（airiti 已由 T2b 補齊）。
