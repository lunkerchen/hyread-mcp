#!/usr/bin/env python3
"""
HyRead MCP Server v2 — Camoufox 版
===================================
查詢台灣公共圖書館 HyRead 電子書館藏。

Architecture:
  - Camoufox (anti-detection Firefox) — passes Cloudflare Turnstile headlessly,
    no visible windows, no system permissions needed.
  - Persistent context keeps cf_clearance + any library selection.

Tools:
  hyread_search(keyword, max_results)      -> HyRead One 統合搜尋
  hyread_search_all_libraries(keyword)     -> 全台公共圖書館逐館掃描（有/無 + 書名）
  hyread_book_detail(url)                  -> 書籍詳情 + 館藏狀態
  hyread_session_status()                  -> 健康檢查
"""

import asyncio
import sys
from pathlib import Path
from typing import Optional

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
    ("chcedu", "彰化雲端電子書庫"), ("tpml", "臺北市立圖書館"), ("tphcc", "新北市立圖書館"),
    ("ntledu", "國立臺灣圖書館"), ("lieyu", "金門縣烈嶼鄉公所"), ("ylccb", "雲林縣公共圖書館"),
    ("bocach", "南投縣政府公共圖書館"), ("pthggov", "屏東縣公共圖書館"),
]

_ctx = None
_pw = None


async def _browser():
    """Get-or-create the persistent Camoufox context."""
    global _ctx, _pw
    if _ctx is None:
        _pw = AsyncCamoufox(headless=True, persistent_context=True, user_data_dir=PROFILE_DIR)
        _ctx = await _pw.__aenter__()
    return _ctx


async def _page():
    ctx = await _browser()
    if ctx.pages:
        return ctx.pages[0]
    return await ctx.new_page()


async def _open(page, url: str, wait_ms: int = 2500) -> str:
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
    except Exception:
        pass
    await page.wait_for_timeout(wait_ms)
    return await page.content()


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
    # dedupe
    seen, out = set(), []
    for b in books:
        if b["title"] not in seen:
            seen.add(b["title"])
            out.append(b)
    return out


def _is_challenged(html: str) -> bool:
    return "請稍候" in html and "正在執行安全驗證" in html


def _load_libids() -> dict:
    """館名 → libid 對照。伺服器上限 30 間：29 公共館（優先序）+ HyRead電子書店。"""
    import json
    p = Path(__file__).parent / "libids.json"
    if p.exists():
        libids = json.loads(p.read_text())
    else:
        libids = {name: str(i + 1) for i, (_, name) in enumerate(LIBRARIES)}
    # 29 public libraries (in priority order) + HyRead 電子書店 = 30 max
    public = {k: v for k, v in libids.items() if k != "HyRead電子書店"}
    selected = dict(list(public.items())[:29])
    selected["HyRead電子書店"] = "0"
    return selected


# ------------------------------------------------------------------ tools ---

@mcp.tool()
async def hyread_search(keyword: str, max_results: int = 20) -> dict:
    """搜尋 HyRead One 統合入口（全台 41 館一次查詢）。回傳書籍清單。"""
    page = await _page()
    html = await _open(page, BASE_URL + "/")

    # Inject ALL libraries into the query-library list, then submit like the UI does.
    # (The site keeps the selection in page state only — nothing is persisted.)
    libids = _load_libids()
    submitted = await page.evaluate("""(payload) => {
        const spec = payload.spec, keyword = payload.keyword;
        const ul = document.querySelector('.libraryChoose ul');
        if (!ul) return false;
        // clear existing selection
        for (const li of [...ul.querySelectorAll('li.slib')]) li.remove();
        // rebuild with all libraries (name -> libid)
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
        if (window.searchFormSubmit) { searchFormSubmit(); return true; }
        return false;
    }""", {"spec": libids, "keyword": keyword})
    if not submitted:
        return {"error": "注入查詢館失敗", "cf_blocked": True}

    books = []
    for i in range(15):
        await page.wait_for_timeout(3000)
        html = await page.content()
        title = (await page.title()).strip()
        if "searchList.jsp" in page.url and not _is_challenged(html):
            books = _parse_results(html, BASE_URL)
            if books or "查無" in html or "沒有符合" in html:
                break
        if _is_challenged(html):
            # wait out the challenge (Camoufox usually auto-passes)
            await page.wait_for_timeout(5000)
    return {
        "keyword": keyword,
        "count": len(books),
        "books": books[:max_results],
        "cf_blocked": _is_challenged(html),
        "libraries_queried": len(libids),
    }


@mcp.tool()
async def hyread_search_all_libraries(keyword: str, max_results: int = 3) -> dict:
    """搜尋全台公共圖書館 HyRead 館藏（41 館逐館掃描）。

    回傳：哪些圖書館有這本書、書名、館內詳情連結。
    掃描約 1-3 分鐘（依網路）。
    """
    ctx = await _browser()
    keyword_q = keyword.replace(" ", "+")

    async def scan_one(sub, name):
        base = f"https://{sub}.ebook.hyread.com.tw"
        try:
            page = await ctx.new_page()
            # 1) homepage
            await page.goto(base + "/index.jsp", wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(2000)
            # 2) fill search box like a human (input#search_input on library sites)
            ok = await page.evaluate("""(kw) => {
                const box = document.querySelector('input#search_input, input[name="search_input"], input[name="keyword"]');
                if (!box) return false;
                box.focus();
                box.value = kw;
                box.dispatchEvent(new Event('input', {bubbles: true}));
                return true;
            }""", keyword)
            if not ok:
                await page.close()
                return {"library": name, "error": "no search box", "books": []}
            await page.keyboard.press("Enter")
            # 3) wait for results (serial-safe; library hosts throttle parallel hits)
            for _ in range(6):
                await page.wait_for_timeout(2000)
                html = await page.content()
                if "searchList.jsp" in page.url:
                    if "bookDetail.jsp" in html or "查無" in html or "沒有符合" in html:
                        break
                if "請稍候" in html and "正在執行安全驗證" in html:
                    break
            html = await page.content()
            await page.close()
        except Exception as e:
            return {"library": name, "error": str(e)[:80], "books": []}
        if _is_challenged(html):
            return {"library": name, "error": "CF challenge", "books": []}
        # only trust results from an actual searchList.jsp page
        if "searchList.jsp" not in getattr(page, "url", ""):
            return {"library": name, "error": "not on results page", "books": []}
        books = _parse_results(html, base)
        return {"library": name, "error": None, "books": books[:max_results]}

    # fully serial — HyRead hosts throttle concurrent scans
    results = []
    for s, n in LIBRARIES:
        results.append(await scan_one(s, n))

    have = [r for r in results if r["books"]]
    have_not = [r for r in results if not r["books"] and not r["error"]]
    errors = [r for r in results if r["error"]]

    return {
        "keyword": keyword,
        "total_libraries": len(LIBRARIES),
        "libraries_with_book": len(have),
        "results": have,
        "libraries_without": [r["library"] for r in have_not],
        "errors": errors,
    }


@mcp.tool()
async def hyread_book_detail(url: str) -> dict:
    """取得書籍詳情：標題、作者、出版社、ISBN、可借狀態（若頁面有）。"""
    page = await _page()
    html = await _open(page, url, wait_ms=3000)
    soup = BeautifulSoup(html, "html.parser")

    def pick(*selectors):
        for s in selectors:
            el = soup.select_one(s)
            if el:
                return _text(el)
        return ""

    detail = {
        "title": pick("h1", ".bookTitle", ".title"),
        "author": pick(".author", "[class*='author']"),
        "publisher": pick(".publisher", "[class*='publisher']"),
        "isbn": pick(".isbn", "[class*='isbn']"),
        "url": url,
    }
    # availability rows
    libs = []
    for row in soup.select("tr, [class*='libItem'], [class*='library'], [class*='hold']"):
        txt = _text(row)
        if any(k in txt for k in ("可借", "借出", "預約", "館藏")):
            cells = [_text(c) for c in row.select("td, th")]
            libs.append({"row": cells or txt[:120]})
        if len(libs) > 15:
            break
    detail["libraries"] = libs
    detail["cf_blocked"] = _is_challenged(html)
    return detail


@mcp.tool()
async def hyread_session_status() -> dict:
    """檢查 MCP 連線狀態：CF 是否放行。"""
    page = await _page()
    html = await _open(page, BASE_URL + "/")
    return {
        "ok": not _is_challenged(html),
        "cf_clearance": not _is_challenged(html),
        "libraries_configured": len(LIBRARIES),
    }


def main():
    mcp.run()


if __name__ == "__main__":
    main()
