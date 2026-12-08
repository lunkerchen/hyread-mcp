"""各平台共用的 HTTP 與逐館並行查詢（timeout 15 秒、重試 2 次、同平台並行 20）。"""

import asyncio
import json
from pathlib import Path

import httpx

TIMEOUT = 15
RETRIES = 2
CONCURRENCY = 20  # 實測 5→20：ebookservice 0.54→0.17 秒、udn 0.97→0.47、airiti 1.89→1.22（2026-12-08）；請求總數不變
BACKOFF = 0.5  # 秒，第 n 次重試等 BACKOFF*n
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"


def client(**kw) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True, headers={"User-Agent": UA}, **kw)


async def request(c: httpx.AsyncClient, method: str, url: str, **kw) -> httpx.Response:
    """連線錯誤、連線逾時、5xx 重試最多 RETRIES 次；4xx 與讀取逾時直接拋出。"""
    for attempt in range(RETRIES + 1):
        try:
            r = await c.request(method, url, **kw)
            if r.status_code < 500:
                r.raise_for_status()
                return r
            r.raise_for_status()
        except httpx.ReadTimeout:  # 伺服器已收到、只是回得慢（Pubu 實測單次可達 47 秒）：重試只會讓等待加倍
            raise
        except (httpx.TransportError, httpx.HTTPStatusError) as e:
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code < 500 or attempt == RETRIES:
                raise
        await asyncio.sleep(BACKOFF * (attempt + 1))
    raise AssertionError("unreachable")


_shared: dict = {}


def shared(key: str) -> httpx.AsyncClient:
    """MCP server 是常駐程序：同一 key 重用同一個 client（連線池、cookie），省掉每次的 TLS 交握與登入步驟。

    依 event loop 與目前的 client() 工廠分開快取：測試換掉 client() 或換 loop 時會拿到新的 client。
    """
    loop = asyncio.get_running_loop()
    k = (key, id(loop), client)
    c = _shared.get(k)
    if c is None or c.is_closed:
        for old in [x for x in _shared if x[0] == key and x != k]:  # 舊 loop／舊工廠的 client 不再用
            del _shared[old]
        c = _shared[k] = client()
    return c


def libraries(platform: str) -> list:
    """libraries.json 裡該平台的館清單：[{"code", "name", ...}]。"""
    data = json.loads((Path(__file__).parent.parent / "libraries.json").read_text(encoding="utf-8"))
    return data[platform]


async def per_library(libs: list, fn) -> dict:
    """對每館呼叫 fn(lib) -> list[Book]，並行上限 CONCURRENCY；單館失敗進 errors，不影響其他館。"""
    sem = asyncio.Semaphore(CONCURRENCY)

    async def one(lib):
        async with sem:
            try:
                return lib, await fn(lib), None
            except Exception as e:  # 查失敗不可當成查無
                return lib, [], f"{type(e).__name__}: {e}"[:200]

    books, errors = [], []
    for lib, found, err in await asyncio.gather(*(one(lib) for lib in libs)):
        books += found
        if err:
            errors.append({"library": lib["name"], "error": err})
    return {"books": books, "errors": errors}
