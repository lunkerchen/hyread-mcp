"""platforms/_http.py 自我檢查（假 transport，不連網）。"""
import asyncio

import httpx

from platforms import _http

_http.BACKOFF = 0  # 測試不等重試間隔
calls = {"n": 0}


def handler(req):
    calls["n"] += 1
    if req.url.path == "/flaky" and calls["n"] < 3:
        return httpx.Response(503)
    if req.url.path == "/404":
        return httpx.Response(404)
    if req.url.path == "/down":
        raise httpx.ConnectTimeout("t")
    if req.url.path == "/slow":
        raise httpx.ReadTimeout("t")
    return httpx.Response(200, json={"ok": True})


async def main():
    async with _http.client(transport=httpx.MockTransport(handler)) as c:
        assert (await _http.request(c, "GET", "https://x/flaky")).json() == {"ok": True}
        assert calls["n"] == 3, calls  # 兩次 503 後成功
        calls["n"] = 0
        try:
            await _http.request(c, "GET", "https://x/404")
            raise AssertionError("404 要拋出")
        except httpx.HTTPStatusError:
            assert calls["n"] == 1, calls  # 4xx 不重試
        calls["n"] = 0
        try:
            await _http.request(c, "GET", "https://x/down")
            raise AssertionError("連不上要拋出")
        except httpx.TransportError:
            assert calls["n"] == 3, calls
        calls["n"] = 0
        try:
            await _http.request(c, "GET", "https://x/slow")
            raise AssertionError("讀取逾時要拋出")
        except httpx.ReadTimeout:
            assert calls["n"] == 1, calls  # 伺服器已收到請求但回得慢：重試只會讓等待變三倍（Pubu 實測單次 47 秒）

        async def fn(lib):
            if lib["code"] == "bad":
                raise httpx.ConnectTimeout("t")
            return [{"title": lib["code"]}]

        r = await _http.per_library([{"code": "a", "name": "A"}, {"code": "bad", "name": "B"}], fn)
        assert r["books"] == [{"title": "a"}] and [e["library"] for e in r["errors"]] == ["B"], r

asyncio.run(main())
assert len(_http.libraries("ebookservice")) >= 20
print("ok")
