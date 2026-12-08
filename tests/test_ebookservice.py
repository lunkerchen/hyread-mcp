"""platforms/ebookservice.py 離線測試（假 transport + 真實回應 fixture）。"""
import asyncio
import json
from pathlib import Path

import httpx

from platforms import _http, ebookservice

_http.BACKOFF = 0
FX = json.loads((Path(__file__).parent / "fixtures" / "ebookservice_search.json").read_text(encoding="utf-8"))
LIBS = _http.libraries("ebookservice")
TPE = next(x for x in LIBS if x["code"] == "tpe")


async def run(handler, max_results=5):
    real = _http.client
    _http.client = lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    try:
        return await ebookservice.search("原子習慣", max_results)
    finally:
        _http.client = real


def ok(req):
    return httpx.Response(200, json=FX)


async def main():
    r = await run(ok)
    assert r["errors"] == [], r["errors"]
    assert len(r["books"]) == 4 * len(LIBS)
    b = next(b for b in r["books"] if b["library"] == TPE["name"])
    assert b == {
        "platform": "ebookservice", "library": "臺北市",
        "title": "大師輕鬆讀第722期 - 原子習慣", "author": "大師輕鬆讀編譯小組",
        "publisher": "大師輕鬆讀股份有限公司", "isbn": "16847326",
        "url": "https://www.ebookservice.tw/tp/book/8cb9c268-a37d-4d76-a41e-99e2c66c9d19", "status": None,
    }, b
    assert any("逆轉糖尿病!" in b["title"] for b in r["books"])  # &#33; 已還原
    syn = next(b for b in r["books"] if b["url"].endswith("0000-4000-8000-000000000001") or b["url"].endswith("-000000000001"))
    assert syn["title"] == "逆轉! 雙重編碼", syn["title"]  # 雙重編碼實體要解到穩定
    assert syn["author"] is None, syn["author"]
    assert syn["isbn"] == "9789860000000", syn["isbn"]
    r = await run(ok, max_results=2)
    assert len(r["books"]) == 2 * len(LIBS)

    def one_timeout(req):
        if "/web/ks/" in req.url.path:
            raise httpx.ReadTimeout("t")
        return ok(req)

    r = await run(one_timeout)
    assert [e["library"] for e in r["errors"]] == ["高雄市"], r["errors"]
    assert len(r["books"]) == 4 * (len(LIBS) - 1)

    def fail_flag(req):
        if "/web/ks/" in req.url.path:
            return httpx.Response(200, json={"success": False, "payload": {}})
        return ok(req)

    r = await run(fail_flag)
    assert [e["library"] for e in r["errors"]] == ["高雄市"], r["errors"]
    assert len(r["books"]) == 4 * (len(LIBS) - 1)

asyncio.run(main())
print("ok")
