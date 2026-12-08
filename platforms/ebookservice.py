"""台灣雲端書庫（遠流 ebookservice.tw）搜尋 adapter，逐縣市站查詢。

端點：GET https://www.ebookservice.tw/api/1.00/search/web/{code}/2/{size}/{page}?q=<keyword>
書籍頁：https://www.ebookservice.tw/{path}/book/{id}（path 為網址路徑碼，臺北市 code=tpe、path=tp）。
搜尋回應沒有可借冊數，status 一律 None。
"""
import html

from . import _http



def _unescape(t: str) -> str:
    while (u := html.unescape(t)) != t:  # API 偶有雙重編碼（&amp;#33;）
        t = u
    return t


API = "https://www.ebookservice.tw/api/1.00/search/web/{code}/2/{size}/1"


async def search(keyword: str, max_results: int) -> dict:
    c = _http.shared("ebookservice")

    async def one(lib):
        r = await _http.request(c, "GET", API.format(code=lib["code"], size=max_results), params={"q": keyword})
        data = r.json()
        if data.get("success") is not True:
            raise RuntimeError(f"API success={data.get('success')!r}")
        books = []
        for h in data["payload"]["hits"]["hit"][:max_results]:
            f = h["fields"]
            isbns = f.get("isbn") or []
            books.append({
                "platform": "ebookservice",
                "library": lib["name"],
                "title": _unescape(f["title"]),
                "author": "、".join(f.get("creators") or []) or None,
                "publisher": f.get("publisher"),
                "isbn": isbns[0].replace("-", "") if isbns else None,
                "url": f"https://www.ebookservice.tw/{lib['path']}/book/{h['id']}",
                "status": None,
            })
        return books

    return await _http.per_library(_http.libraries("ebookservice"), one)
