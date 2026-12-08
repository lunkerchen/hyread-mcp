"""華藝 iRead eBooks 圖書館版（<code>.airitibooks.com）搜尋，免登入、無 CAPTCHA（2026-12-08 實測 tpml／ilccb）。

端點：GET https://<code>.airitibooks.com/Search/SearchResult   回應：HTML（無 JSON API）
參數（從站上 FilterMode_Search.js 的 initialFilter() 表單提交逆推）：
  p=1                頁碼
  ps=30              每頁筆數
  o=6                originWebPage.簡易查詢
  s=1                1 = 條列式（含作者、出版社；0 = 書封式，只有書名）
  BreadCrumbPath=檢索結果頁
  sl[i].k / .fn / .fl / .t / .fq   第 i 個條件：關鍵字／欄位／邏輯(0=AND)／類型(0=精確,1=模糊)／fq=false
    sl[0]: k=1 fn=27(書籍範圍) = 1(本館全部館藏)
    sl[1]: k=1 fn=28(書籍狀態) = 1(單位館)
    sl[2]: k=<關鍵字> fn=1(所有欄位_不含全文) t=1
回應：有結果 → div.searchResultSet 內每本 div.productList#<publicationID>；
      無結果 → 只有 div.noResultSet（有結果的頁面也帶一個隱藏的 noResultSet，要先判斷 searchResultSet）；兩者都沒有 = 頁面結構變了，拋例外。
書籍頁：/Publication/Details?publicationID=<id>。
只有一筆結果時，搜尋會 302 直接跳到該書詳目頁（2026-12-08 nlpi 查「村上春樹」實測），改用 parse_detail() 解析。
限制：列表頁沒有 ISBN 與借閱狀態（要逐本進詳目頁才有），isbn、status 固定 None；
      每館只取第 1 頁，最多 30 筆。
"""

import re
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from . import _http

PAGE_SIZE = 30


def _params(keyword: str) -> str:
    fields = [(27, 1, 0), (28, 1, 0), (1, keyword, 1)]  # (fn, k, t)
    q = [("p", 1), ("ps", PAGE_SIZE), ("o", 6), ("s", 1), ("BreadCrumbPath", "檢索結果頁")]
    for i, (fn, k, t) in enumerate(fields):
        q += [(f"sl[{i}].k", k), (f"sl[{i}].fn", fn), (f"sl[{i}].fl", 0), (f"sl[{i}].t", t), (f"sl[{i}].fq", "false")]
    return urlencode(q)


def parse(html: str, lib: dict, base: str, max_results: int) -> list:
    soup = BeautifulSoup(html, "html.parser")
    if not soup.select_one(".searchResultSet"):
        if soup.select_one(".noResultSet"):
            return []
        raise ValueError("找不到 .searchResultSet／.noResultSet，頁面結構可能已變")
    books = []
    for p in soup.select(".searchResultSet .productList")[:max_results]:
        a = p.select_one("h2 a")
        if not a:
            raise ValueError("productList 內找不到書名連結")
        pub = p.select_one(".pubName a")
        books.append({
            "platform": "airiti",
            "library": lib["name"],
            "title": a.get_text(strip=True),
            "author": _authors(p),
            "publisher": pub.get_text(strip=True) if pub else None,
            "isbn": None,
            "url": f"{base}{a['href']}",
            "status": None,
        })
    return books


def _authors(container) -> str | None:
    names = [re.sub(r"\s*\([^)]*\)\s*$", "", s.get_text(strip=True)) for s in container.select(".authorName span")]
    return "、".join(x for x in names if x and x != ";") or None


def parse_detail(html: str, lib: dict, url: str) -> list:
    """單筆結果時搜尋會 302 到詳目頁：解析成一本書（詳目頁有 ISBN）。"""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one(".bookBioContainer h2")
    if not title or not title.get_text(strip=True):
        raise ValueError("詳目頁找不到書名，頁面結構可能已變")
    fields = {}
    for row in soup.select(".publishContent .publishList"):
        label = row.select_one(".bioInfoTitle")
        if label:
            fields[label.get_text(strip=True)] = row
    pub = soup.select_one(".publishContent .pubName a")
    isbn = fields.get("ISBN")
    isbn = re.sub(r"[^0-9Xx]", "", isbn.get_text(" ", strip=True).replace("ISBN", "")) if isbn else ""
    return [{
        "platform": "airiti",
        "library": lib["name"],
        "title": title.get_text(strip=True),
        "author": _authors(soup.select_one(".publishContent") or soup),
        "publisher": pub.get_text(strip=True) if pub else None,
        "isbn": isbn.upper() or None,
        "url": url,
        "status": None,
    }]


async def search(keyword: str, max_results: int) -> dict:
    c = _http.shared("airiti")
    async def one(lib):
        base = f"https://{lib['code']}.airitibooks.com"
        r = await _http.request(c, "GET", f"{base}/Search/SearchResult?{_params(keyword)}")
        if r.url.path.lower() == "/publication/details":
            return parse_detail(r.text, lib, str(r.url))[:max_results]
        return parse(r.text, lib, base, max_results)

    return await _http.per_library(_http.libraries("airiti"), one)
