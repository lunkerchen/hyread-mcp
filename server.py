#!/usr/bin/env python3
"""
HyRead MCP Server — 台灣公共圖書館 HyRead 電子書館藏查詢。
Camoufox (anti-detection Firefox) headless 過 Cloudflare Turnstile。
Tools: hyread_search / hyread_search_all_libraries / hyread_book_detail / hyread_session_status
"""

import asyncio
import json
import re
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlparse

from bs4 import BeautifulSoup
from camoufox.async_api import AsyncCamoufox
from fastmcp import FastMCP

BASE_URL = "https://one.ebook.hyread.com.tw"
PROFILE_DIR = str(Path.home() / ".hermes" / "hyread-mcp" / "camoufox-profile")

mcp = FastMCP("hyread")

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


async def _new_page():
    """開新分頁；瀏覽器未啟動或已死就（重）啟動。"""
    global _browser_state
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
        cmfx = AsyncCamoufox(headless=True, persistent_context=True, user_data_dir=PROFILE_DIR)
        _browser_state = (cmfx, await cmfx.__aenter__())
        return await _browser_state[1].new_page()


async def _open(page, url: str, challenge_timeout_ms: int = 30000) -> str:
    """開頁；遇 Cloudflare 受管挑戰時等 Camoufox 自動通過（實測約 10 秒）。"""
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
    except Exception:
        pass  # 回傳當前內容讓呼叫者判斷（可能是挑戰頁）
    html = await _content(page)
    if not html or _is_challenged(html):
        html = await _poll_for(page, lambda p, h: h and not _is_challenged(h), timeout_ms=challenge_timeout_ms)
        try:  # 挑戰通過後會重新載入，等新頁面解析完再讀
            await page.wait_for_load_state("domcontentloaded", timeout=15000)
            html = await _content(page) or html
        except Exception:
            pass
    return html


async def _content(page) -> str:
    try:
        return await page.content()
    except Exception:
        return ""  # 導覽中（挑戰通過後會重新載入）


def _text(el) -> str:
    return " ".join(el.get_text(" ", strip=True).split()) if el else ""


def _parse_results(html: str, base: str) -> list:
    """Parse a HyRead searchList page: books with title + detail URL."""
    soup = BeautifulSoup(html, "html.parser")
    titled = set()
    books = {}  # url → title；同一本書有封面與書名兩個連結，同名不同版本則是不同 url
    # 分館結果頁的清單在 #searchbooklist（頁面其他區塊也有書籍連結）；one.ebook 沒有這個容器
    for a in (soup.select_one("#searchbooklist") or soup).select("a[href*='bookDetail.jsp']"):
        url = urljoin(base + "/", a.get("href", ""))
        img = a.select_one("img")
        # 封面連結的文字只有 EPUB/PDF 格式標籤，不是書名：有 .book-title 用它，否則只有純文字連結才取文字
        name = a.select_one(".book-title") or (None if img else a)
        title = _text(name)
        alt = (img.get("alt") or "").strip() if img else ""
        if title not in ("", "#", "-") and url not in titled:  # 書名文字優先於封面 alt
            books[url] = title
            titled.add(url)
        elif alt not in ("", "#", "-"):
            books.setdefault(url, alt)
    return [{"title": t, "url": u} for u, t in books.items()]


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
    libids = json.loads((Path(__file__).parent / "libids.json").read_text())
    public = {k: v for k, v in libids.items() if k != "HyRead電子書店"}
    selected = dict(list(public.items())[:29])
    selected["HyRead電子書店"] = "0"
    return selected


async def _sync_mylibs(page, libids: dict) -> None:
    """查詢館存在 mylibs cookie（myLib.jsp）；詳情頁借閱資訊只列這些館。cookie 已一致就不重送 31 個請求。"""
    mylibs = next((unquote(c["value"]) for c in await page.context.cookies(BASE_URL) if c["name"] == "mylibs"), "")
    if set(mylibs.split("#")) == set(libids.values()):
        return
    if urlparse(page.url).hostname != urlparse(BASE_URL).hostname:
        await _open(page, BASE_URL + "/")  # fetch 要同源
    await page.evaluate("""async (ids) => {
        await fetch('/Template/GO/ajax/myLib.jsp?act=delall');
        for (const id of ids) await fetch('/Template/GO/ajax/myLib.jsp?act=add&libid=' + id);
    }""", list(libids.values()))


# ------------------------------------------------------------------ tools ---

@mcp.tool()
async def hyread_search(keyword: str, max_results: int = 20) -> dict:
    """搜尋 HyRead One 統合入口（29 公共館 + 電子書店一次查詢）。回傳書籍清單。"""
    page = await _new_page()
    try:
        html = await _open(page, BASE_URL + "/")
        if _is_challenged(html):
            return {"keyword": keyword, "error": "Cloudflare 驗證未通過", "cf_blocked": True}
        try:
            await page.wait_for_selector(".libraryChoose ul", state="attached", timeout=15000)
        except Exception:
            pass

        # 選館只存在頁面狀態（不持久化）→ 每次搜尋前重建 30 館清單再提交
        libids = _load_libids()
        await _sync_mylibs(page, libids)
        submitted = await page.evaluate("""(payload) => {
            const spec = payload.spec, keyword = payload.keyword;
            const ul = document.querySelector('.libraryChoose ul');
            if (!ul) return false;
            for (const li of [...ul.querySelectorAll('li.slib')]) li.remove();
            for (const [name, libid] of Object.entries(spec)) {
                const li = document.createElement('li');
                li.className = 'slib';
                li.setAttribute('libid', libid);
                const a = document.createElement('a');
                a.href = 'javascript:;';
                a.textContent = name;
                li.appendChild(a);
                ul.insertBefore(li, ul.querySelector('.addLibrary') || null);
            }
            const box = document.querySelector('input[name="keyword"]');
            if (!box) return false;
            box.value = keyword;
            // Camoufox evaluate 在隔離環境，看不到頁面的 searchFormSubmit；點原生按鈕讓 onclick 在頁面環境執行
            const btn = document.querySelector('button[onclick*="searchFormSubmit"]');
            if (!btn) return false;
            btn.click();
            return true;
        }""", {"spec": libids, "keyword": keyword})
        if not submitted:
            return {"keyword": keyword, "error": "注入查詢館失敗", "cf_blocked": _is_challenged(await _content(page))}

        def on_results(page, html):
            if _is_challenged(html):
                return False  # Camoufox 通常自動過，多等一輪
            return urlparse(page.url).path.endswith("/searchList.jsp") and ("bookDetail.jsp" in html or "查無" in html or "沒有符合" in html)

        html = await _poll_for(page, on_results, timeout_ms=45000)
        if on_results(page, html):
            try:  # 結果頁是伺服器端直出；等解析完再讀，避免只讀到半頁
                await page.wait_for_load_state("domcontentloaded", timeout=15000)
                html = await _content(page) or html
            except Exception:
                pass
        if not on_results(page, html):  # 逾時或中途被導走，不可回報成「0 筆」
            blocked = _is_challenged(html)
            return {"keyword": keyword, "error": "Cloudflare 驗證未通過" if blocked else "查詢逾時（未到結果頁）",
                    "cf_blocked": blocked}
        books = _parse_results(html, BASE_URL)
        return {
            "keyword": keyword,
            "count": len(books),
            "books": books[:max_results],
            "cf_blocked": False,
            "libraries_queried": len(libids),
        }
    finally:
        await page.close()


@mcp.tool()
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


@mcp.tool()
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
    finally:
        await page.close()


@mcp.tool()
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
    finally:
        await page.close()


if __name__ == "__main__":
    mcp.run()
