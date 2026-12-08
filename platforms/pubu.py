"""Pubu 電子書圖書館（計次借閱）免登入館藏搜尋。

流程（每館一個獨立、常駐的 client，session cookie 就是「目前是哪一館」；綁過的館之後只需第 3 步）：
1. GET  https://www.pubu.com.tw/library/<code>/login
   公開登入頁，form action 為 /app/<館內部 id>/login，從這裡取得內部 id（不寫死）。
   這裡只讀 id，不送出登入。
2. GET  https://www.pubu.com.tw/library/<id>
   伺服器把該館綁到 session（只訪問 /library/<code>/ 不會綁，搜尋會一律回「找不到」）。
3. GET  https://www.pubu.com.tw/library/search?query=<關鍵字>&rows=<12|24|36|48|120>
   回 HTML；結果在 ul#search-list-content > li，每筆有書名、作者、出版、可閱讀數。

書籍連結用 https://www.pubu.com.tw/library/bookInfo/<id>/<書號>（與文化部跨平台搜尋相同）。
清單頁沒有 ISBN（只在詳細頁），為避免每本多一次請求，isbn 一律 None。

連結與 marker 的館代碼大小寫會和 libraries.json 不同（miaoli 對 MIAOLI），一律忽略大小寫比對。

需要登入的館（ilccb、phhcc：館首頁直接轉到登入頁）：libraries.json 標 login_required，
不發任何請求，列入回傳的 skipped，不算 errors。若沒標記的館沒綁到 session
（搜尋頁的 #logoutRedirectUrl 是空的），視為失敗進 errors，不繞過。
"""

import re

from bs4 import BeautifulSoup

from . import _http

BASE = "https://www.pubu.com.tw"
ROWS = (12, 24, 36, 48, 120)  # 伺服器接受的每頁筆數


def _lib_id(html: str) -> str:
    m = re.search(r"/app/([0-9a-f]+)/login", html)
    if not m:
        raise ValueError("找不到館內部 id（登入頁結構改變）")
    return m.group(1)


def _books(html: str, lib: dict, lib_id: str, limit: int) -> list:
    code = lib["code"]
    soup = BeautifulSoup(html, "html.parser")
    # 沒綁到這一館時，頁面長得和「查無」一樣，只有這個欄位會是空的
    marker = soup.select_one("#logoutRedirectUrl")
    if marker is None or not marker.get_text(strip=True).lower().endswith(f"/library/{code}/login".lower()):
        raise NotBound("搜尋頁沒有綁到該館 session（該館可能需登入才能搜尋）")
    ul = soup.select_one("ul#search-list-content")
    if ul is None:
        if "找不到相關項目" in soup.get_text():
            return []
        raise ValueError("回應結構不符：找不到結果清單")
    books = []
    for li in ul.find_all("li", recursive=False):
        a = li.select_one(".tip_title a[alt]")
        title = li.select_one(".searchResultContent > a")
        m = a and re.fullmatch(rf"/library/{re.escape(code)}/(?:ebook|magazine)/(\d+)", a["alt"], re.I)
        if not (m and title):
            raise ValueError("回應結構不符：書目缺連結或書名，或連結不屬於該館")
        info = {}
        for f in li.select(".searchResultContent .info font"):
            label = f.previous_sibling
            if isinstance(label, str):
                info[label.strip().rstrip("：")] = f.get_text(strip=True)
        limit_p = li.select_one("p.tip_list.js-limit")
        books.append({
            "platform": "pubu",
            "library": lib["name"],
            "title": title.get_text(strip=True),
            "author": info.get("作者") or None,
            "publisher": info.get("出版") or None,
            "isbn": None,
            "url": f"{BASE}/library/bookInfo/{lib_id}/{m.group(1)}",
            "status": re.sub(r"\s+", " ", limit_p.get_text(" ", strip=True)) if limit_p else None,
        })
        if len(books) >= limit:
            break
    return books


_bound: dict = {}  # client → 館內部 id：這個 client 的 session 已綁到該館


class NotBound(ValueError):
    pass


async def _bind(c, lib: dict) -> str:
    r = await _http.request(c, "GET", f"{BASE}/library/{lib['code']}/login")
    lib_id = _lib_id(r.text)
    await _http.request(c, "GET", f"{BASE}/library/{lib_id}")
    _bound[c] = lib_id
    return lib_id


async def _search_one(lib: dict, keyword: str, max_results: int) -> list:
    rows = next((r for r in ROWS if r >= max_results), ROWS[-1])
    c = _http.shared(f"pubu:{lib['code']}")  # 每館獨立 client：cookie 就是「目前綁哪一館」，不可共用
    reused = c in _bound
    lib_id = _bound.get(c) or await _bind(c, lib)
    r = await _http.request(c, "GET", f"{BASE}/library/search", params={"query": keyword, "rows": rows})
    try:
        return _books(r.text, lib, lib_id, max_results)
    except NotBound:
        if not reused:
            raise
        _bound.pop(c, None)  # 常駐期間 session 過期：重新綁館一次（並行搜尋可能已先移除）
        lib_id = await _bind(c, lib)
        r = await _http.request(c, "GET", f"{BASE}/library/search", params={"query": keyword, "rows": rows})
        return _books(r.text, lib, lib_id, max_results)


async def search(keyword: str, max_results: int) -> dict:
    libs = _http.libraries("pubu")
    todo = [lib for lib in libs if not lib.get("login_required")]
    r = await _http.per_library(todo, lambda lib: _search_one(lib, keyword, max_results))
    skipped = [{"library": lib["name"], "reason": "需登入才能搜尋"} for lib in libs if lib.get("login_required")]
    return {**r, "skipped": skipped} if skipped else r
