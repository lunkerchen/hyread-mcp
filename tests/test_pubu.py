"""platforms/pubu.py 離線測試：假 transport + 存下的真實回應（tests/fixtures/pubu_*.html）。

假伺服器照真實行為：/library/<id> 在 cookie 綁館，/library/search 依 cookie 回應；
沒綁館回「沒綁館」頁（長得和查無一樣），所以共用 client 或漏了綁館步驟都會被抓到。
"""
import asyncio
from pathlib import Path

import httpx

from platforms import _http, pubu

FX = Path(__file__).parent / "fixtures"
LOGIN = (FX / "pubu_login.html").read_text(encoding="utf8")
HITS = (FX / "pubu_search_hits.html").read_text(encoding="utf8")
EMPTY = (FX / "pubu_search_empty.html").read_text(encoding="utf8")
NOSESSION = (FX / "pubu_search_nosession.html").read_text(encoding="utf8")
REAL_ID = "8a80a85b8c8007f4018c9ed9730e0000"  # 桃園 TYRL 的真實內部 id

LIBS = [
    {"code": "TYRL", "name": "桃園市"},
    {"code": "B2", "name": "乙館"},
    {"code": "SLOW", "name": "逾時館"},
    {"code": "BAD", "name": "壞結構館"},
    {"code": "LOGIN", "name": "需登入館", "login_required": True},
]
IDS = {"LOGIN": "10" * 16, "TYRL": REAL_ID, "B2": "b2" * 16, "SLOW": "51" * 16, "BAD": "ba" * 16}
BY_ID = {v: k for k, v in IDS.items()}
queries = []
urls = []


def for_lib(html, code):
    """把 TYRL 的真實頁面換成別館（館代碼出現在連結與 marker）。"""
    return html.replace("/library/TYRL/", f"/library/{code}/")


def handler(req):
    urls.append(str(req.url))
    path = req.url.path
    if path.startswith("/library/") and path.endswith("/login"):
        code = path.split("/")[2]
        if code == "SLOW":
            raise httpx.ConnectTimeout("t")
        return httpx.Response(200, text=LOGIN.replace(REAL_ID, IDS[code]))
    if path == "/library/search":
        code = req.headers.get("cookie", "").removeprefix("lib=")
        queries.append((code, dict(req.url.params)))
        if code not in IDS:
            return httpx.Response(200, text=NOSESSION)
        if code == "BAD":
            # 有綁館、但結果清單與「找不到」字樣都不在（網站改版）
            return httpx.Response(200, text=for_lib(EMPTY, code).replace("找不到相關項目", "改版了"))
        kw = req.url.params["query"]
        return httpx.Response(200, text=for_lib(HITS if kw == "原子習慣" else EMPTY, code))
    if path.startswith("/library/") and path.count("/") == 2:  # /library/<id>：綁館
        return httpx.Response(200, text="ok", headers={"set-cookie": f"lib={BY_ID[path.split('/')[2]]}; Path=/"})
    return httpx.Response(404)


_orig_client = _http.client
_http.client = lambda **kw: _orig_client(transport=httpx.MockTransport(handler), **kw)
_http.libraries = lambda platform: LIBS
_http.BACKOFF = 0


async def main():
    r = await pubu.search("原子習慣", 20)
    by_lib = {}
    for b in r["books"]:
        by_lib.setdefault(b["library"], []).append(b)
    assert sorted(by_lib) == ["乙館", "桃園市"], sorted(by_lib)  # 逾時館、壞結構館不在
    # (1) 解析：書名（不被清單頁截斷）、作者、出版、url、library、status
    b = {x["title"]: x for x in by_lib["桃園市"]}
    assert len(by_lib["桃園市"]) == 4, [x["title"] for x in by_lib["桃園市"]]
    atomic = b["大師輕鬆讀 NO.722 原子習慣"]
    assert atomic == {
        "platform": "pubu", "library": "桃園市", "title": "大師輕鬆讀 NO.722 原子習慣",
        "author": "大師輕鬆讀編譯小組", "publisher": "大師輕鬆讀", "isbn": None,
        "url": f"https://www.pubu.com.tw/library/bookInfo/{REAL_ID}/161860", "status": "可閱讀數: 無限",
    }, atomic
    assert "小學生高效學習原子習慣 (附贈小學生考試學習自學手冊)" in b  # 完整書名
    # 每館用自己的 id 與 session：乙館的 url 帶乙館 id
    assert all(x["url"].startswith(f"https://www.pubu.com.tw/library/bookInfo/{IDS['B2']}/") for x in by_lib["乙館"])
    # (2) 逾時館、壞結構館進 errors，其他館照常
    assert sorted(e["library"] for e in r["errors"]) == ["壞結構館", "逾時館"], r["errors"]
    assert "ConnectTimeout" in next(e for e in r["errors"] if e["library"] == "逾時館")["error"]
    assert "回應結構" in next(e for e in r["errors"] if e["library"] == "壞結構館")["error"]
    # (2b) login_required 的館不發請求、列入 skipped、不在 errors
    assert r["skipped"] == [{"library": "需登入館", "reason": "需登入才能搜尋"}], r.get("skipped")
    assert all(e["library"] != "需登入館" for e in r["errors"]) and "需登入館" not in by_lib
    assert urls and not any("LOGIN" in u or IDS.get("LOGIN", "~") in u for u in urls), urls
    # (3) max_results 限制每館筆數，rows 取最小的可用值
    queries.clear()
    r = await pubu.search("原子習慣", 2)
    assert [sum(x["library"] == n for x in r["books"]) for n in ("桃園市", "乙館")] == [2, 2], r["books"]
    assert all(q["rows"] == "12" for _, q in queries), queries
    # (4) 真的查無：回 [] 且不進 errors
    r = await pubu.search("zzqxqxzz", 20)
    assert r["books"] == [] and sorted(e["library"] for e in r["errors"]) == ["壞結構館", "逾時館"], r
    # (5) 沒綁到館 session（頁面長得像查無）要進 errors，不能當成 0 筆
    async def no_bind(lib):
        async with _http.client() as c:  # 不做綁館那一步
            resp = await c.get("https://www.pubu.com.tw/library/search", params={"query": "原子習慣", "rows": 12})
            return pubu._books(resp.text, lib, REAL_ID, 5)
    r = await _http.per_library([LIBS[0]], no_bind)
    assert r["books"] == [] and "沒有綁到該館" in r["errors"][0]["error"], r
    # (6) 常駐重用：已綁過的館，下一次搜尋只打搜尋頁，不再打登入頁與綁館
    urls.clear()
    r = await pubu.search("原子習慣", 5)
    tyrl = [u for u in urls if "TYRL" in u or REAL_ID in u]
    assert tyrl == [] and sum("/library/search" in u for u in urls) == 3, urls  # 桃園、乙館、壞結構館各 1 次
    assert sum(x["library"] == "桃園市" for x in r["books"]) == 4, r
    # (7) 常駐期間 session 過期：重新綁館一次後照常回傳
    _http.shared("pubu:TYRL").cookies.clear()
    urls.clear()
    r = await pubu.search("原子習慣", 5)
    assert sum(x["library"] == "桃園市" for x in r["books"]) == 4 and all(e["library"] != "桃園市" for e in r["errors"]), r
    assert sum("/library/TYRL/login" in u for u in urls) == 1, urls
    # (8) 兩個並行搜尋同時發現同一館 session 過期：兩個都要重綁成功，不可有一個 KeyError（Codex review）
    _http.shared("pubu:TYRL").cookies.clear()
    request = _http.request

    async def slow(*a, **k):  # 假 transport 不讓出執行權；加網路延遲，兩個搜尋才會同時拿到過期頁
        await asyncio.sleep(0.01)
        return await request(*a, **k)
    _http.request = slow
    try:
        a, b = await asyncio.gather(*(pubu._search_one(LIBS[0], "原子習慣", 5) for _ in range(2)), return_exceptions=True)
    finally:
        _http.request = request
    assert all(isinstance(x, list) and len(x) == 4 for x in (a, b)), (a, b)


asyncio.run(main())
print("ok")
