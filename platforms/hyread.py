"""HyRead 平台：Camoufox（anti-detection Firefox）headless 過 Cloudflare Turnstile，查 HyRead One 與各館子網域。

camoufox 延遲到 _new_page() 才 import：沒裝時整個 MCP 仍可啟動，search() 回 errors。
"""

import asyncio
import json
import math
import re
import time
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlparse

from bs4 import BeautifulSoup

BASE_URL = "https://one.ebook.hyread.com.tw"
PROFILE_DIR = str(Path.home() / ".hermes" / "hyread-mcp" / "camoufox-profile")
# 限流解除時間寫檔：每個 MCP client 各跑一個程序，只存記憶體的話其他程序或重啟後的程序會繼續送請求、延長封鎖
BLOCK_FILE = Path.home() / ".hermes" / "hyread-mcp" / "blocked_until"
MIN_INTERVAL = 3.0  # 秒：兩次 HyRead 請求（導覽、搜尋 POST、重載）的最小間隔
# 不載入 HyRead 的圖片、字型、CSS：首頁一次載入約 156 張圖（2026-12-09 實測），全部算進 Cloudflare 限流次數。
# 只擋 hyread.com.tw，Cloudflare 挑戰的資源照常載入；不用 Camoufox block_images（它警告會洩漏指紋）
_HYREAD_HOSTS = re.compile(r"^https://([^/]+\.)?hyread\.com\.tw/")
_SKIP_TYPES = {"image", "font", "stylesheet", "media"}

# 全台公共圖書館 HyRead 子網域（社群 Library00.txt + 名稱對照）
LIBRARIES = [
    ("klccab", "基隆市文化局"), ("taichunggov", "臺中市立圖書館"), ("ncl", "國家圖書館"),
    ("tycccgov", "桃園市立圖書館"), ("hcmlgov", "新竹市圖書館"), ("hchcc", "新竹縣公共圖書館"),
    ("miaolilib", "苗栗縣立圖書館"), ("cabcygov", "嘉義市政府文化局"), ("tnml", "臺南市立圖書館"),
    ("cclttct", "臺東縣政府文化處"), ("matsucc", "連江縣公共圖書館"), ("phhcc", "澎湖縣圖書館"),
    ("shlinlib", "秀林鄉立圖書館"), ("ilccb", "宜蘭縣政府文化局"), ("hsinrong", "欣榮紀念圖書館"),
    ("hccc", "花蓮縣文化局"), ("jianlib", "花蓮縣吉安鄉立圖書館"), ("hualienlib", "花蓮縣花蓮市立圖書館"),
    ("kinmen", "金門縣文化局"), ("mlcg", "苗栗市立圖書館"), ("sanwan", "苗栗縣三灣鄉立圖書館"),
    ("dahu", "苗栗縣大湖鄉立圖書館"), ("gungguan", "苗栗縣公館鄉立圖書館"), ("xihu", "苗栗縣西湖鄉立圖書館"),
    ("nanchuang", "苗栗縣南庄鄉立圖書館"), ("houlong", "苗栗縣後龍鎮立圖書館"), ("yuanli", "苗栗縣苑裡鎮立圖書館"),
    ("tungshiau", "苗栗縣通霄鎮立圖書館"), ("zaociao", "苗栗縣造橋鄉立圖書館"), ("stan", "苗栗縣獅潭鄉圖書館"),
    ("toufenlib", "苗栗縣頭份市立圖書館"), ("ksml", "高雄市立圖書館"), ("sinchenlib", "苗栗縣頭屋鄉立圖書館"),
    ("chcedu", "彰化雲端電子書庫"), ("bocach", "彰化縣公共圖書館"),
    ("tpml", "臺北市立圖書館"), ("tphcc", "新北市立圖書館"),
    ("ntledu", "國立臺灣圖書館"), ("lieyu", "金門縣烈嶼鄉公所"), ("ylccb", "雲林縣公共圖書館"),
    ("nthccgov", "南投縣公共圖書館"), ("pthggov", "屏東縣公共圖書館"),
]

_browser_state = None  # (AsyncCamoufox, context) — keep the context manager alive
_browser_lock = asyncio.Lock()
_one_lock = asyncio.Lock()  # 併發搜尋不可各自開常駐分頁（外洩分頁、同時導覽同一頁）
_one_page = None  # 常駐在 HyRead One 首頁的分頁：搜尋在頁內 POST，不必每次開頁、過挑戰
_blocked_until = 0.0  # Cloudflare 1015 限流到何時（epoch 秒）；期間不再送請求，免得延長封鎖。與 BLOCK_FILE 取較晚者
_next_slot = 0.0  # 下一個請求最早可送出的時間（monotonic 秒）


IDLE_CLOSE = 600  # 秒：最後一次使用後閒置這麼久就關掉 Camoufox（常駐約 1–1.5 GB）；下次 HyRead 搜尋多約 5 秒重開
_idle_task = None


def _touch() -> None:
    """每次用到瀏覽器就重新計時。"""
    global _idle_task
    if _idle_task:
        _idle_task.cancel()
    _idle_task = asyncio.get_running_loop().create_task(_close_when_idle())


async def _close_when_idle() -> None:
    global _browser_state, _one_page
    await asyncio.sleep(IDLE_CLOSE)
    async with _browser_lock:
        state, _browser_state, _one_page = _browser_state, None, None
    if state:
        try:
            await state[0].__aexit__(None, None, None)
        except Exception:
            pass


class RateLimited(Exception):
    """Cloudflare 1015：這個 IP 被 HyRead 限流。重試無效，只能等。"""


def _file_blocked_until() -> float:
    try:
        return float(BLOCK_FILE.read_text())
    except (OSError, ValueError):  # 沒有檔案或寫到一半
        return 0.0


def _check_blocked():
    wait = max(_blocked_until, _file_blocked_until()) - time.time()
    if wait > 0:
        raise RateLimited(f"HyRead 限流中（Cloudflare 1015），約 {math.ceil(wait / 60)} 分鐘後恢復")


def _note_rate_limit(status: int, html: str, retry_after: str = "") -> None:
    """回應是限流頁就記下解除時間並拋 RateLimited。"""
    global _blocked_until
    if status == 429 or "error code: 1015" in html.lower() or "used Cloudflare to restrict access" in html:
        _blocked_until = time.time() + (int(retry_after) if str(retry_after).isdigit() else 600)
        try:
            BLOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
            BLOCK_FILE.write_text(str(_blocked_until))
        except OSError:
            pass  # 寫不進檔案仍有記憶體裡的封鎖
        _check_blocked()


async def _pace() -> None:
    """送出 HyRead 請求前呼叫：限流中就拋 RateLimited，否則等到與上一個請求至少相隔 MIN_INTERVAL。

    shortcut: 間隔只在同一程序內生效（Windows 沒有 fcntl 做跨程序檔案鎖）；多個 client 同時重度使用仍可能被限流時再改成跨程序。
    """
    global _next_slot
    _check_blocked()
    now = time.monotonic()
    slot, _next_slot = max(now, _next_slot), max(now, _next_slot) + MIN_INTERVAL  # 先佔位再睡，併發呼叫各拿不同時段
    await asyncio.sleep(slot - now)
    _check_blocked()  # 等待期間可能有別的請求撞到限流


async def _skip_assets(route) -> None:
    await (route.abort() if route.request.resource_type in _SKIP_TYPES else route.continue_())


async def _new_page():
    """開新分頁；瀏覽器未啟動或已死就（重）啟動。"""
    global _browser_state
    _touch()
    async with _browser_lock:  # 併發呼叫不可各自啟動 Camoufox 搶同一個 profile
        if _browser_state:
            try:
                return await _browser_state[1].new_page()
            except Exception:  # 瀏覽器已關閉或崩潰 → 收掉重啟
                try:
                    await _browser_state[0].__aexit__(None, None, None)
                except Exception:
                    pass
                _browser_state = None
        from camoufox.async_api import AsyncCamoufox  # 延遲 import：未安裝時不影響其他平台

        cmfx = AsyncCamoufox(headless=True, persistent_context=True, user_data_dir=PROFILE_DIR)
        ctx = await cmfx.__aenter__()
        await ctx.route(_HYREAD_HOSTS, _skip_assets)
        _browser_state = (cmfx, ctx)
        return await _browser_state[1].new_page()


async def _open(page, url: str, challenge_timeout_ms: int = 30000) -> str:
    """開頁；遇 Cloudflare 受管挑戰時等 Camoufox 自動通過（實測約 10 秒）。限流時拋 RateLimited。"""
    await _pace()
    resp = None
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=45000)
    except Exception:
        pass  # 回傳當前內容讓呼叫者判斷（可能是挑戰頁）
    html = await _content(page)
    if resp is not None:
        _note_rate_limit(resp.status, html, (await resp.all_headers()).get("retry-after", ""))
    if not html or _is_challenged(html):
        html = await _poll_for(page, lambda p, h: h and not _is_challenged(h), timeout_ms=challenge_timeout_ms)
        try:  # 挑戰通過後會重新載入，等新頁面解析完再讀
            await page.wait_for_load_state("domcontentloaded", timeout=15000)
            html = await _content(page) or html
        except Exception:
            pass
        _note_rate_limit(0, html)  # 挑戰通過後可能落在 1015 限流頁
    return html


async def _content(page) -> str:
    try:
        return await page.content()
    except Exception:
        return ""  # 導覽中（挑戰通過後會重新載入）


def _text(el) -> str:
    return " ".join(el.get_text(" ", strip=True).split()) if el else ""


def _cover_isbn(src: str, url: str):
    """封面檔名是 <書 id><ISBN13><時間>.jpg：去掉書 id 後的 13 碼要 978/979 開頭、檢查碼正確，否則 None。"""
    m = re.search(r"[?&]id=(\d+)", url)
    name = src.rsplit("/", 1)[-1]
    if not m or not name.startswith(m.group(1)):
        return None
    d = name[len(m.group(1)):][:13]  # 不在檔名裡搜尋：書 id 含 978/979 時會跨 id 湊出假 ISBN
    ok = len(d) == 13 and d.isdigit() and d[:3] in ("978", "979")
    return d if ok and sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(d)) % 10 == 0 else None


_NOT_THE_BOOK = ("說書", "有聲書", "試讀")  # 這些封面帶的是原書 ISBN，但內容不是原書：不取 ISBN，免得併進原書


def _parse_results(html: str, base: str) -> list:
    """Parse a HyRead searchList page: books with title, detail URL and ISBN (from the cover file name)."""
    soup = BeautifulSoup(html, "html.parser")
    titled = set()
    books = {}  # url → title；同一本書有封面與書名兩個連結，同名不同版本則是不同 url
    isbns = {}
    # 分館結果頁的清單在 #searchbooklist（頁面其他區塊也有書籍連結）；one.ebook 沒有這個容器
    for a in (soup.select_one("#searchbooklist") or soup).select("a[href*='bookDetail.jsp']"):
        url = urljoin(base + "/", a.get("href", ""))
        img = a.select_one("img")
        # 封面連結的文字只有 EPUB/PDF 格式標籤，不是書名：有 .book-title 用它，否則只有純文字連結才取文字
        name = a.select_one(".book-title") or (None if img else a)
        title = _text(name)
        alt = (img.get("alt") or "").strip() if img else ""
        if img and _cover_isbn(img.get("src") or "", url):
            isbns[url] = _cover_isbn(img.get("src"), url)
        if title not in ("", "#", "-") and url not in titled:  # 書名文字優先於封面 alt
            books[url] = title
            titled.add(url)
        elif alt not in ("", "#", "-"):
            books.setdefault(url, alt)
    return [{"title": t, "url": u, "isbn": None if any(w in t for w in _NOT_THE_BOOK) else isbns.get(u)}
            for u, t in books.items()]


def _parse_detail(html: str, url: str) -> dict:
    """Parse a bookDetail page（one.ebook 與各館子網域兩種版型）。"""
    soup = BeautifulSoup(html, "html.parser")

    def pick(*selectors):
        for s in selectors:
            txt = _text(soup.select_one(s))
            if txt:  # 分館頁有空的 <h1>
                return txt
        return ""

    fields = {}
    for li in soup.select("li"):  # one.ebook：<li><span>作者：</span> ...</li>
        label = _text(li.select_one("span"))
        if label.endswith("："):
            fields.setdefault(label.rstrip("："), _text(li)[len(label):].strip())
    for p in soup.select("p.note"):  # 分館頁：<p class="note">作者：...</p>
        label, sep, value = _text(p).partition("：")
        if sep:
            fields.setdefault(label, value)

    libs = []
    for tr in soup.select("table.scroltable tr"):  # one.ebook：各館一列
        tds = tr.select("td")
        if len(tds) >= 2:
            link = tr.select_one("a[href*='bookDetail.jsp']")
            libs.append({"library": _text(tds[0]), "status": _text(tds[1]),
                         "url": urljoin(url, link["href"]) if link else ""})
    for box in soup.select(".detailbuy .menudiv"):  # 分館頁：本館借閱狀態
        name, status = box.select_one("a"), box.select_one(".collapse")
        if name and status:
            libs.append({"library": _text(name), "status": _text(status), "url": url})
    return {
        "title": pick("h3.name", "h1", ".bookTitle", "h3", ".title"),
        "author": fields.get("作者") or pick(".author", "[class*='author']"),
        "publisher": fields.get("出版社") or pick(".publisher", "[class*='publisher']"),
        "published": fields.get("出版日期") or fields.get("出版年", ""),
        "isbn": fields.get("ISBN") or pick(".isbn", "[class*='isbn']"),
        "url": url,
        "libraries": libs,
    }


def _hyread_host(url: str):
    """只放行 https://*.ebook.hyread.com.tw；其餘回 None（不讓 agent 把瀏覽器導去任意網址）。"""
    try:
        u = urlparse(url)
        host = u.hostname or ""
    except ValueError:  # 例如 https://[broken/x
        return None
    return host if u.scheme == "https" and host.endswith(".ebook.hyread.com.tw") else None


def _is_challenged(html: str) -> bool:
    return ("請稍候" in html and "正在執行安全驗證" in html) or "<title>Just a moment...</title>" in html \
        or "_cf_chl_opt" in html


async def _poll_for(page, check, timeout_ms: int, interval_ms: int = 500):
    """Poll until check(page, html) is truthy or timeout. Returns last html."""
    html = await _content(page)
    for _ in range(timeout_ms // interval_ms):
        if check(page, html):
            break
        await page.wait_for_timeout(interval_ms)
        html = await _content(page)
    return html


def _load_libids() -> dict:
    """館名 → libid 對照。伺服器上限 30 間：29 公共館（優先序）+ HyRead電子書店。"""
    libids = json.loads((Path(__file__).parent.parent / "libids.json").read_text(encoding="utf-8"))
    public = {k: v for k, v in libids.items() if k != "HyRead電子書店"}
    selected = dict(list(public.items())[:29])
    selected["HyRead電子書店"] = "0"
    return selected


async def _sync_mylibs(page, libids: dict) -> None:
    """查詢館存在 mylibs cookie：搜尋與詳情頁只看這些館，表單送的 searchLib 只會和它取交集（2026-12-09 實測）。

    網站介面用 myLib.jsp 每館一個請求寫入；連打 31 次會觸發 Cloudflare 1015 限流（2026-12-09 實測第 10 次起 429），
    所以直接寫入同格式的 cookie，不送任何請求。
    """
    mylibs = next((unquote(c["value"]) for c in await page.context.cookies(BASE_URL) if c["name"] == "mylibs"), "")
    if set(mylibs.split("#")) == set(libids.values()):
        return
    await page.context.add_cookies([{
        "name": "mylibs", "value": quote("#".join(libids.values()), safe=""), "domain": urlparse(BASE_URL).hostname,
        "path": "/", "expires": time.time() + 365 * 86400, "httpOnly": True, "secure": True, "sameSite": "Lax"}])



# ------------------------------------------------------------------ tools ---

async def _one():
    """取得常駐分頁（已在 HyRead One 首頁、已過 Cloudflare）；沒有或已關閉就開新的。"""
    global _one_page
    _touch()
    async with _one_lock:
        if _one_page is None or _one_page.is_closed():
            _one_page = await _new_page()
        if urlparse(_one_page.url).hostname != urlparse(BASE_URL).hostname:
            html = await _open(_one_page, BASE_URL + "/")
            if _is_challenged(html):
                raise RuntimeError("Cloudflare 驗證未通過")
        await _sync_mylibs(_one_page, _load_libids())  # cookie 已一致時不做事
        return _one_page


# 與首頁 searchFormSubmit() 送出的表單相同：keyword + searchLib（libid 以 # 串接，伺服器上限 30 館）
_POST_JS = """async (a) => {
    const r = await fetch('/searchList.jsp', {method: 'POST', body: new URLSearchParams({keyword: a.keyword, searchLib: a.lib})});
    return [r.status, r.headers.get('retry-after') || '', await r.text()];
}"""


async def hyread_search(keyword: str, max_results: int = 20) -> dict:
    """搜尋 HyRead One 統合入口（29 公共館 + 電子書店一次查詢）。回傳書籍清單。"""
    global _one_page
    libids = _load_libids()
    try:
        _check_blocked()
        for attempt in range(2):
            try:
                page = await _one()
                await _pace()
                status, retry, html = await page.evaluate(_POST_JS, {"keyword": keyword, "lib": "#".join(libids.values())})
            except RateLimited:
                raise
            except Exception as e:  # 分頁或瀏覽器掛了：丟掉常駐分頁重來一次
                if type(e).__name__ == "CamoufoxNotInstalled":  # 只裝套件沒下載瀏覽器，重試無用
                    return {"keyword": keyword, "error": "HyRead 未啟用：未安裝 Camoufox 瀏覽器（install.sh --no-hyread）",
                            "cf_blocked": False}
                if _one_page is not None:  # 丟掉前先關，常駐程序反覆出錯時才不會累積分頁
                    try:
                        await _one_page.close()
                    except Exception:
                        pass
                _one_page = None
                if attempt:
                    return {"keyword": keyword, "error": f"查詢失敗：{str(e)[:80]}", "cf_blocked": False}
                continue
            _note_rate_limit(status, html, retry)
            if status != 200 or _is_challenged(html):  # 挑戰過期：重開首頁讓 Camoufox 重過，再送一次
                await _open(page, BASE_URL + "/")
                continue
            books = _parse_results(html, BASE_URL)
            listing = BeautifulSoup(html, "html.parser").select_one(".bookList")  # 結果與「查無結果」都在這個區塊
            if not books and "查無" not in _text(listing):  # 不可把看不懂的頁面回報成 0 筆
                return {"keyword": keyword, "error": "結果頁格式不符", "cf_blocked": False}
            return {"keyword": keyword, "count": len(books), "books": books[:max_results], "cf_blocked": False,
                    "libraries_queried": len(libids)}
    except RateLimited as e:
        return {"keyword": keyword, "error": str(e), "cf_blocked": True, "rate_limited": True}
    return {"keyword": keyword, "error": "Cloudflare 驗證未通過", "cf_blocked": True}


async def hyread_search_all_libraries(keyword: str, max_results: int = 3) -> dict:
    """搜尋全台公共圖書館 HyRead 館藏（42 個館藏站點串行掃描，約 2-3 分鐘）。

    回傳：哪些圖書館有這本書、書名、館內詳情連結。
    """
    async def scan_one(sub, name):
        base = f"https://{sub}.ebook.hyread.com.tw"
        page = await _new_page()
        try:
            # 直接開結果頁（省掉 0.5–1MB 的首頁）；清單由 ajax 分批插入 #searchbooklist，等到與總筆數相符
            html = await _open(page, f"{base}/searchList.jsp?search_field=FullText&search_input={quote(keyword)}")
            if _is_challenged(html):
                return {"library": name, "error": "CF challenge", "books": []}
            for attempt in range(2):
                try:
                    await page.wait_for_function("""() => {
                        const t = document.querySelector('#totalpage');
                        if (!t) return false;
                        const links = document.querySelectorAll("#searchbooklist a[href*='bookDetail.jsp']");
                        const n = new Set([...links].map(a => a.getAttribute('href'))).size;
                        return n >= Math.min(parseInt(t.textContent) || 0, 30);  // 每頁 30 筆
                    }""", timeout=8000)
                    break
                except Exception:
                    if attempt or _parse_results(await _content(page), base):
                        break
                    # 清單 ajax 偶爾回空（總筆數有、清單沒有），重載一次
                    await _pace()
                    await page.reload(wait_until="domcontentloaded", timeout=45000)
            html = await _content(page)
            total = re.search(r"""id=["']totalpage["'][^>]*>\s*(\d+)""", html)
            if not total:
                return {"library": name, "error": "CF challenge" if _is_challenged(html) else "no search result",
                        "books": []}
            books = _parse_results(html, base)
            if int(total.group(1)) and not books:  # 不可把「沒載到」回報成「館內沒有」
                return {"library": name, "error": f"result list not loaded ({total.group(1)} hits)", "books": []}
            return {"library": name, "error": None, "books": books[:max_results]}
        except Exception as e:
            return {"library": name, "error": str(e)[:80], "books": []}
        finally:
            await page.close()

    # 串行 — HyRead 主機限流，並行即 timeout（ponytail: ceiling=串行；upgrade=若 HyRead 解除限流可 semaphore=2）
    results, cf_streak = [], 0
    for sub, name in LIBRARIES:
        if cf_streak >= 3:  # IP 被 Cloudflare 擋時每站要等 30 秒，掃完會超過 MCP timeout 而整批沒結果
            results.append({"library": name, "error": "skipped: Cloudflare blocking", "books": []})
            continue
        r = await scan_one(sub, name)
        cf_streak = cf_streak + 1 if r["error"] == "CF challenge" else 0
        results.append(r)

    have = [r for r in results if r["books"]]
    return {
        "keyword": keyword,
        "total_libraries": len(LIBRARIES),
        "libraries_with_book": len(have),
        "results": have,
        "libraries_without": [r["library"] for r in results if not r["books"] and not r["error"]],
        "errors": [r for r in results if r["error"]],
    }


async def hyread_book_detail(url: str) -> dict:
    """取得書籍詳情：標題、作者、出版社、ISBN、各館可借狀態。"""
    host = _hyread_host(url)
    if not host:
        return {"url": url, "error": "只接受 https://*.ebook.hyread.com.tw 的網址"}
    page = await _new_page()
    try:
        if host == urlparse(BASE_URL).hostname:
            await _sync_mylibs(page, _load_libids())
        html = await _open(page, url)
        if host != urlparse(BASE_URL).hostname:  # 分館頁的借閱狀態區塊可能晚於 DOM 出現
            try:
                await page.wait_for_function(
                    "() => (document.querySelector('.detailbuy .collapse') || {}).textContent?.trim()", timeout=5000)
            except Exception:
                pass
            html = await _content(page) or html
        return {**_parse_detail(html, url), "cf_blocked": _is_challenged(html)}
    except RateLimited as e:
        return {"url": url, "error": str(e), "cf_blocked": True, "rate_limited": True}
    finally:
        await page.close()


async def hyread_session_status() -> dict:
    """檢查 MCP 連線狀態：CF 是否放行。"""
    page = await _new_page()
    try:
        html = await _open(page, BASE_URL + "/")
        return {
            "ok": not _is_challenged(html),
            "cf_clearance": not _is_challenged(html),
            "max_libraries": len(LIBRARIES),
        }
    except RateLimited as e:
        return {"ok": False, "cf_clearance": False, "error": str(e), "rate_limited": True}
    finally:
        await page.close()


async def search(keyword: str, max_results: int) -> dict:
    """共用約定：{"books": [Book], "errors": [...]}。包 HyRead One 統合搜尋。"""
    try:
        import camoufox.async_api  # noqa: F401
    except ImportError:
        return {"books": [], "errors": [{"library": "HyRead", "error": "HyRead 未啟用：未安裝 Camoufox"}]}
    r = await hyread_search(keyword, max_results)
    if r.get("error"):  # 失敗不可變成 0 筆
        return {"books": [], "errors": [{"library": "HyRead", "error": r["error"]}]}
    books = [{"platform": "hyread", "library": "HyRead One（30 館）", "title": b["title"], "author": None,
              "publisher": None, "isbn": b.get("isbn"), "url": b["url"], "status": None} for b in r["books"]]
    return {"books": books, "errors": []}
