"""udn 讀書館搜尋（免登入、無 Cloudflare）。

端點（皆為 GET，回 {"status": 200, "data": ...}）：
- 搜尋：https://reading.udn.com/udnLibService/libraryProduct/v4/searchBookData/{siteId}?kw=&opt=0&page=1&amount=
  只有 fid／iid／name／copy／maxCopy，沒有作者、出版社、ISBN。
- 詳情：.../libraryProduct/v4/getAllProductDetailData/{siteId}/B/{iid}（前端要求帶 X-Source: udnHead）
  有 author／publisher／isbn／copy／maxCopy。
- 書籍頁（前端路由 /{siteId}/{sort}/{iid}）：https://reading.udn.com/udnlib/{siteId}/B/{iid}
shortcut: 每本書多打一次詳情（N+1，單館最多 max_results 次），udn 沒有批次詳情端點時才需再優化。
"""
import asyncio

import httpx

from . import _http

API = "https://reading.udn.com/udnLibService/libraryProduct/v4"


async def _get(c: httpx.AsyncClient, url: str, **kw) -> dict:
    j = (await _http.request(c, "GET", url, **kw)).json()
    if j.get("status") != 200:
        raise RuntimeError(f"udn status {j.get('status')}: {j.get('msg')}")
    return j["data"]


def _status(d: dict) -> str | None:
    if d.get("hasCopy") == "Y":
        return f"可借 {d['copy']}/{d['maxCopy']}"
    return f"已借出（共 {d['maxCopy']} 冊）" if d.get("maxCopy") else None


async def search(keyword: str, max_results: int) -> dict:
    c = _http.shared("udn")

    async def one(lib: dict) -> list:
        code = lib["code"]
        found = await _get(c, f"{API}/searchBookData/{code}", params={"kw": keyword, "opt": 0, "page": 1, "amount": max_results})
        products = found["products"][:max_results]
        details = await asyncio.gather(*(  # 同館各書的詳情同時打；任一本失敗整館進 errors（不靜默）
            _get(c, f"{API}/getAllProductDetailData/{code}/B/{p['iid']}", headers={"X-Source": "udnHead"}) for p in products))
        return [{
            "platform": "udn",
            "library": lib["name"],
            "title": d["title"],
            "author": d.get("author") or None,
            "publisher": d.get("publisher") or None,
            "isbn": (d.get("isbn") or "").replace("-", "") or None,
            "url": f"https://reading.udn.com/udnlib/{code}/B/{p['iid']}",
            "status": _status(d),
        } for p, d in zip(products, details)]

    return await _http.per_library(_http.libraries("udn"), one)
