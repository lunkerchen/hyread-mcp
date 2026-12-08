"""platforms/airiti.py 離線測試（假 transport + 存下的真實回應 fixture）。"""
import asyncio
from pathlib import Path

import httpx

from platforms import _http, airiti

FX = Path(__file__).parent / "fixtures"
RESULTS = (FX / "airiti_results.html").read_text(encoding="utf-8")
NORESULT = (FX / "airiti_noresult.html").read_text(encoding="utf-8")
_http.BACKOFF = 0
_orig_client = _http.client


def run(handler, max_results=5):
    _http.client = lambda **kw: _orig_client(transport=httpx.MockTransport(handler), **kw)
    return asyncio.run(airiti.search("原子習慣", max_results))


libs = _http.libraries("airiti")
assert len(libs) >= 2

# 1. 解析
r = run(lambda req: httpx.Response(200, text=RESULTS), max_results=2)
assert r["errors"] == [], r["errors"]
assert len(r["books"]) == 2 * len(libs), len(r["books"])  # 每館最多 max_results 筆
b = next(x for x in r["books"] if x["library"] == libs[0]["name"])
assert b["platform"] == "airiti" and b["isbn"] is None and b["status"] is None
assert b["title"] == "AI思維－原子習慣：把意志力換成可被維持的行為系統", b
assert b["author"] == "洪錦魁" and b["publisher"] == "深智數位股份有限公司", b
assert b["url"].endswith(".airitibooks.com/Publication/Details?publicationID=P202601160003"), b["url"]
three = run(lambda req: httpx.Response(200, text=RESULTS), max_results=10)["books"]
assert len(three) == 3 * len(libs)
assert any(x["author"] == "趙胤丞、電腦玩物站長Esor" for x in three), [x["author"] for x in three]

# 查無結果：0 筆且沒有 errors
r = run(lambda req: httpx.Response(200, text=NORESULT))
assert r == {"books": [], "errors": []}, r

# 2a. 一館逾時，其他館照常
bad = libs[0]["code"]


def h_timeout(req):
    if req.url.host.startswith(bad + "."):
        raise httpx.ConnectTimeout("t")
    return httpx.Response(200, text=RESULTS)


r = run(h_timeout)
assert [e["library"] for e in r["errors"]] == [libs[0]["name"]], r["errors"]
assert len(r["books"]) == 3 * (len(libs) - 1), len(r["books"])

# 2b. 回應結構不對進 errors，不當成 0 筆
r = run(lambda req: httpx.Response(200, text="<html><body><p>維護中</p></body></html>"))
assert r["books"] == [] and len(r["errors"]) == len(libs), r

# 3. 只有一筆結果時，華藝 302 直接跳詳目頁：解析成那一本書，不可當成結構錯誤
DETAIL = (FX / "airiti_detail.html").read_text(encoding="utf-8")


def h_single(req):
    if req.url.path == "/Search/SearchResult":
        return httpx.Response(302, headers={"Location": "/Publication/Details?publicationID=P202508160011"})
    return httpx.Response(200, text=DETAIL)


r = run(h_single)
assert r["errors"] == [], r["errors"]
assert len(r["books"]) == len(libs), r["books"]
b = next(x for x in r["books"] if x["library"] == libs[0]["name"])
assert (b["title"], b["author"], b["publisher"], b["isbn"]) == ("大亨小傳", "史考特．費茲傑羅、王和平", "逗點文創結社", "9786269867653"), b
assert b["url"] == f"https://{libs[0]['code']}.airitibooks.com/Publication/Details?publicationID=P202508160011", b["url"]

print("ok")
