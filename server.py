#!/usr/bin/env python3
"""
HyRead MCP Server — 台灣公共圖書館 HyRead 電子書館藏查詢。
Camoufox (anti-detection Firefox) headless 過 Cloudflare Turnstile。
Tools: hyread_search / hyread_search_all_libraries / hyread_book_detail / hyread_session_status
"""

from pathlib import Path
from urllib.parse import unquote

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


async def _browser():
    global _browser_state
    if _browser_state is None:
        cmfx = AsyncCamoufox(headless=True, persistent_context=True, user_data_dir=PROFILE_DIR)
        _browser_state = (cmfx, await cmfx.__aenter__())
    return _browser_state[1]


async def _open(page, url: str, wait_ms: int = 2500, challenge_timeout_ms: int = 30000) -> str:
    """開頁；遇 Cloudflare 受管挑戰時等 Camoufox 自動通過（實測約 10 秒）。"""
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
    except Exception:
        pass  # 回傳當前內容讓呼叫者判斷（可能是挑戰頁）
    await page.wait_for_timeout(wait_ms)
    html = await _content(page)
    if not html or _is_challenged(html):
        html = await _poll_for(page, lambda p, h: h and not _is_challenged(h),
                               rounds=challenge_timeout_ms // 1500, interval_ms=1500)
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
    books = []
    for a in soup.select("a[href*='bookDetail.jsp']"):
        title = _text(a)
        if not title:
            img = a.select_one("img")
            title = (img.get("alt") or "").strip() if img else ""
        if not title or title in ("#", "-") or len(title) < 2:
            continue
        href = a.get("href", "")
        url = href if href.startswith("http") else base + href
        books.append({"title": title, "url": url})
    return list({b["title"]: b for b in books}.values())


def _is_challenged(html: str) -> bool:
    return ("請稍候" in html and "正在執行安全驗證" in html) or "<title>Just a moment...</title>" in html \
        or "_cf_chl_opt" in html


async def _poll_for(page, check, rounds: int, interval_ms: int):
    """Poll until check(page) is truthy or rounds elapsed. Returns last html."""
    html = ""
    for _ in range(rounds):
        await page.wait_for_timeout(interval_ms)
        html = await _content(page)
        if check(page, html):
            break
    return html


def _load_libids() -> dict:
    """館名 → libid 對照。伺服器上限 30 間：29 公共館（優先序）+ HyRead電子書店。"""
    import json

    libids = json.loads((Path(__file__).parent / "libids.json").read_text())
    public = {k: v for k, v in libids.items() if k != "HyRead電子書店"}
    selected = dict(list(public.items())[:29])
    selected["HyRead電子書店"] = "0"
    return selected


async def _sync_mylibs(page, libids: dict) -> None:
    """查詢館存在 HyRead session + mylibs cookie（myLib.jsp）；詳情頁借閱資訊只列這些館。"""
    await page.evaluate("""async (ids) => {
        await fetch('/Template/GO/ajax/myLib.jsp?act=delall');
        for (const id of ids) await fetch('/Template/GO/ajax/myLib.jsp?act=add&libid=' + id);
    }""", list(libids.values()))


# ------------------------------------------------------------------ tools ---

@mcp.tool()
async def hyread_search(keyword: str, max_results: int = 20) -> dict:
    """搜尋 HyRead One 統合入口（29 公共館 + 電子書店一次查詢）。回傳書籍清單。"""
    ctx = await _browser()
    page = await ctx.new_page()
    try:
        html = await _open(page, BASE_URL + "/")
        try:
            await page.wait_for_selector(".libraryChoose ul", timeout=15000)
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
            return {"error": "注入查詢館失敗", "cf_blocked": _is_challenged(await _content(page) or html)}

        def on_results(page, html):
            if _is_challenged(html):
                return False  # Camoufox 通常自動過，多等一輪
            return "searchList.jsp" in page.url and ("bookDetail.jsp" in html or "查無" in html or "沒有符合" in html)

        html = await _poll_for(page, on_results, rounds=15, interval_ms=3000)
        books = _parse_results(html, BASE_URL) if "searchList.jsp" in page.url and not _is_challenged(html) else []
        return {
            "keyword": keyword,
            "count": len(books),
            "books": books[:max_results],
            "cf_blocked": _is_challenged(html),
            "libraries_queried": len(libids),
        }
    finally:
        await page.close()


@mcp.tool()
async def hyread_search_all_libraries(keyword: str, max_results: int = 3) -> dict:
    """搜尋全台公共圖書館 HyRead 館藏（42 個館藏站點串行掃描，約 6-8 分鐘）。

    回傳：哪些圖書館有這本書、書名、館內詳情連結。
    """
    ctx = await _browser()

    async def scan_one(sub, name):
        base = f"https://{sub}.ebook.hyread.com.tw"
        page = await ctx.new_page()
        try:
            await _open(page, base + "/index.jsp", wait_ms=2000)
            ok = await page.evaluate("""(kw) => {
                const box = document.querySelector('input#search_input, input[name="search_input"], input[name="keyword"]');
                if (!box) return false;
                box.focus();
                box.value = kw;
                box.dispatchEvent(new Event('input', {bubbles: true}));
                return true;
            }""", keyword)
            if not ok:
                return {"library": name, "error": "no search box", "books": []}
            await page.keyboard.press("Enter")

            def on_results(page, html):
                if _is_challenged(html):
                    return True
                return "searchList.jsp" in page.url and ("bookDetail.jsp" in html or "查無" in html or "沒有符合" in html)

            html = await _poll_for(page, on_results, rounds=6, interval_ms=2000)
            # 只信真正的結果頁（防誤抓首頁書）
            if "searchList.jsp" not in page.url or _is_challenged(html):
                return {"library": name, "error": "CF challenge" if _is_challenged(html) else "not on results page", "books": []}
            books = _parse_results(html, base)
            return {"library": name, "error": None, "books": books[:max_results]}
        except Exception as e:
            return {"library": name, "error": str(e)[:80], "books": []}
        finally:
            await page.close()

    # 串行 — HyRead 主機限流，並行即 timeout（ponytail: ceiling=串行6-8分；upgrade=若 HyRead 解除限流可 semaphore=2）
    results = [await scan_one(s, n) for s, n in LIBRARIES]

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
    ctx = await _browser()
    page = await ctx.new_page()
    try:
        if url.startswith(BASE_URL):
            libids = _load_libids()
            mylibs = next((unquote(c["value"]) for c in await ctx.cookies(BASE_URL) if c["name"] == "mylibs"), "")
            if set(mylibs.split("#")) != set(libids.values()):
                await _open(page, BASE_URL + "/")
                await _sync_mylibs(page, libids)
        html = await _open(page, url, wait_ms=3000)
        soup = BeautifulSoup(html, "html.parser")

        def pick(*selectors):
            for s in selectors:
                el = soup.select_one(s)
                if el:
                    return _text(el)
            return ""

        # 新版 one.ebook：<li><span>作者：</span> ...</li>
        fields = {}
        for li in soup.select("li"):
            label = _text(li.select_one("span"))
            if label.endswith("："):
                fields.setdefault(label.rstrip("："), _text(li)[len(label):].strip())

        libs = []
        for tr in soup.select("table.scroltable tr"):
            tds = tr.select("td")
            if len(tds) >= 2:
                link = tr.select_one("a[href*='bookDetail.jsp']")
                libs.append({"library": _text(tds[0]), "status": _text(tds[1]), "url": link["href"] if link else ""})
        if not libs:  # 各館子網域頁面沿用舊版啟發式
            for row in soup.select("tr, [class*='libItem'], [class*='library'], [class*='hold']"):
                txt = _text(row)
                if any(k in txt for k in ("可借", "借出", "預約", "館藏")):
                    cells = [_text(c) for c in row.select("td, th")]
                    libs.append({"row": cells or txt[:120]})
                if len(libs) > 15:
                    break
        return {
            "title": pick("h3.name", "h1", ".bookTitle", ".title"),
            "author": fields.get("作者") or pick(".author", "[class*='author']"),
            "publisher": fields.get("出版社") or pick(".publisher", "[class*='publisher']"),
            "published": fields.get("出版日期", ""),
            "isbn": fields.get("ISBN") or pick(".isbn", "[class*='isbn']"),
            "url": url,
            "libraries": libs,
            "cf_blocked": _is_challenged(html),
        }
    finally:
        await page.close()


@mcp.tool()
async def hyread_session_status() -> dict:
    """檢查 MCP 連線狀態：CF 是否放行。"""
    ctx = await _browser()
    page = await ctx.new_page()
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
