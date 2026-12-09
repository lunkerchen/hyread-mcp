"""純函式自我檢查：python test_server.py（不開瀏覽器、不連網）。"""
import server
from platforms import hyread

ONE = """<ul>
<li><a href="/bookDetail.jsp?id=1"><div class="bookCover"><img alt="書名甲"><div class="format"><span>EPUB</span><span>PDF</span></div></div>
<div class="book-title"><span>書名甲</span></div></a></li>
<li><a href="/bookDetail.jsp?id=2"><div class="book-title"><span>書名甲</span></div></a></li>
</ul>"""
books = hyread._parse_results(ONE, "https://one.ebook.hyread.com.tw")
assert [b["title"] for b in books] == ["書名甲", "書名甲"], books  # 不含格式標籤；同名不同版本都保留
assert books[0]["url"] == "https://one.ebook.hyread.com.tw/bookDetail.jsp?id=1", books

LIB = """<a href="/bookDetail.jsp?id=9">首頁推薦書</a>
<em id="totalpage">1</em>
<div id="searchbooklist">
<a href="/bookDetail.jsp?id=3"><img alt="#" title="書名乙"></a>
<h6 class="owl-title"><a href="/bookDetail.jsp?id=3">書名乙</a></h6>
</div>"""
books = hyread._parse_results(LIB, "https://tpml.ebook.hyread.com.tw")
assert books == [{"title": "書名乙", "url": "https://tpml.ebook.hyread.com.tw/bookDetail.jsp?id=3", "isbn": None}], books

LIB_DETAIL = """<h1></h1><h3>書名丙</h3><p class="note">作者：某人著</p><p class="note">出版年：2019</p>
<p class="note">出版社：某社</p><p class="note">ISBN：978</p>
<div class="detailbuy"><div class="menudiv"><a data-target="#Collection">臺北市立圖書館</a>
<div id="Collection" class="collapse in"><font>借閱已滿</font>，目前 <em>8</em> 人預約<input type="button" value="預約"></div></div></div>"""
u = "https://tpml.ebook.hyread.com.tw/bookDetail.jsp?id=3"
d = hyread._parse_detail(LIB_DETAIL, u)
assert (d["title"], d["author"], d["publisher"], d["published"], d["isbn"]) == ("書名丙", "某人著", "某社", "2019", "978"), d
assert d["libraries"] == [{"library": "臺北市立圖書館", "status": "借閱已滿 ，目前 8 人預約", "url": u}], d

ONE_DETAIL = """<h3 class="name">書名丁</h3><ul><li><span>作者：</span> 某人</li><li><span>出版日期：</span>2020</li></ul>
<table class="scroltable"><tr><th>館</th><th>狀態</th></tr>
<tr><td>新北市立圖書館</td><td>可借閱</td><td><a href="https://tphcc.ebook.hyread.com.tw/bookDetail.jsp?id=4">前往</a></td></tr></table>"""
d = hyread._parse_detail(ONE_DETAIL, "https://one.ebook.hyread.com.tw/bookDetail.jsp?id=4")
assert (d["title"], d["author"], d["published"]) == ("書名丁", "某人", "2020"), d
assert d["libraries"] == [{"library": "新北市立圖書館", "status": "可借閱",
                           "url": "https://tphcc.ebook.hyread.com.tw/bookDetail.jsp?id=4"}], d

COVER_FIRST = """<a href="/bookDetail.jsp?id=5"><img alt="封面替代文字"></a>
<a href="/bookDetail.jsp?id=5"><div class="book-title">書名戊</div></a>"""
assert hyread._parse_results(COVER_FIRST, "https://one.ebook.hyread.com.tw")[0]["title"] == "書名戊"  # 書名優先於封面 alt

for html in ('<a href="/bookDetail.jsp?id=6"><img alt="封面"><div class="format"><span>EPUB</span></div></a>'
             '<a href="/bookDetail.jsp?id=6">光</a>',
             '<a href="/bookDetail.jsp?id=6">光</a><a href="/bookDetail.jsp?id=6"><img alt="封面"></a>'):
    assert hyread._parse_results(html, "https://x") == [{"title": "光", "url": "https://x/bookDetail.jsp?id=6", "isbn": None}], html  # 單字書名；格式標籤不是書名
assert hyread._parse_results('<a href="/bookDetail.jsp?id=7"><img alt="#"></a><a href="/bookDetail.jsp?id=7">-</a>', "https://x") == []

assert hyread._hyread_host("https://tpml.ebook.hyread.com.tw/bookDetail.jsp?id=3") == "tpml.ebook.hyread.com.tw"
for bad in ("https://one.ebook.hyread.com.tw.evil.com/x", "http://one.ebook.hyread.com.tw/x",
            "file:///etc/passwd", "http://[broken/x", "https://[broken/x", "https://evil.com/?https://one.ebook.hyread.com.tw"):
    assert hyread._hyread_host(bad) is None, bad

assert list(hyread._load_libids())[:6] == ["臺北市立圖書館", "新北市立圖書館", "桃園市立圖書館",
                                            "臺中市立圖書館", "臺南市立圖書館", "高雄市立圖書館"]
assert len(hyread._load_libids()) == 30
# ---- 錯誤路徑（假分頁，不開瀏覽器）
import asyncio

CHALLENGE = "<title>Just a moment...</title>"
RESULT = '<a href="/bookDetail.jsp?id=1"><div class="book-title">書名甲</div></a>'
LIMITED = "<title>Access denied | one.ebook.hyread.com.tw used Cloudflare to restrict access</title>error code: 1015"


async def _fake(value):
    return value

tool = lambda t: getattr(t, "fn", t)
real_open = hyread._open


class FakeContext:
    def __init__(self, mylibs=""):
        self.jar = [{"name": "mylibs", "value": mylibs}] if mylibs else []

    async def cookies(self, *a): return self.jar
    async def add_cookies(self, cookies): self.jar = cookies


class FakePage:
    url = "https://one.ebook.hyread.com.tw/"

    def __init__(self, responses=()):
        self.responses, self.posts, self.gotos = list(responses), 0, 0
        self.context = FakeContext()

    def is_closed(self): return False
    async def close(self): pass
    async def wait_for_selector(self, *a, **k): pass
    async def goto(self, *a, **k): self.gotos += 1

    async def evaluate(self, js, arg=None):
        self.posts += 1
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def run_search(*pages):
    """依序把 pages 當常駐分頁；回傳 (結果, 重開首頁次數)。"""
    queue, opened = list(pages), []
    hyread._one_page = None
    hyread._new_page = lambda: _fake(queue.pop(0))
    hyread._open = lambda page, url, **k: (opened.append(url), _fake("<html></html>"))[1]
    return asyncio.run(tool(server.hyread_search)("x")), len(opened)

hyread._blocked_until = 0
page = FakePage([(200, "", RESULT)])
r, _ = run_search(page)
want = "#".join(hyread._load_libids().values())
assert page.posts == 1 and [(c["name"], c["value"], c["httpOnly"]) for c in page.context.jar] == [
    ("mylibs", want.replace("#", "%23"), True)], page.context.jar  # 查詢館寫進 cookie，不呼叫 myLib.jsp（連打會被限流）
assert r["count"] == 1 and r["books"][0]["title"] == "書名甲" and "error" not in r, r
NONE = '<div class="bookList"> <h3>您選的圖書館查無結果 </h3> </div>'  # 2026-12-09 真實查無頁的結構
r, _ = run_search(FakePage([(200, "", NONE)]))
assert r["count"] == 0 and "error" not in r, r  # 真的查無
r, _ = run_search(FakePage([(200, "", '<script>var msg="查無";</script><div class="bookList"></div>')]))
assert r.get("error") == "結果頁格式不符", r  # 「查無」出現在結果區塊外不算
r, _ = run_search(FakePage([(200, "", "<html>系統維護中</html>")]))
assert r.get("error") == "結果頁格式不符" and "count" not in r, r  # 看不懂的頁面不可回報成 0 筆
r, reopened = run_search(FakePage([(403, "", CHALLENGE), (200, "", RESULT)]))
assert r["count"] == 1 and reopened == 1, (r, reopened)  # 挑戰過期：重開首頁後重送一次
r, _ = run_search(FakePage([(403, "", CHALLENGE), (403, "", CHALLENGE)]))
assert r["cf_blocked"] and r.get("error") and "count" not in r, r
closed = []
class ClosingPage(FakePage):
    async def close(self): closed.append(self)
broken = ClosingPage([RuntimeError("fetch failed")])
r, _ = run_search(broken, FakePage([(200, "", RESULT)]))
assert r["count"] == 1 and closed == [broken], (r, closed)  # 常駐分頁出錯：先關掉再換新分頁（Codex review：不可留下分頁）

class CamoufoxNotInstalled(FileNotFoundError): pass  # 與 camoufox.exceptions 同名；install.sh --no-hyread 時會拋

r, _ = run_search(FakePage([CamoufoxNotInstalled("browser missing")]))
assert r.get("error") == "HyRead 未啟用：未安裝 Camoufox 瀏覽器（install.sh --no-hyread）", r

# 兩個搜尋同時初始化常駐分頁：只能開一個分頁（Codex review：不可外洩分頁、不可同時導覽同一頁）
made = []
async def slow_new_page():
    await asyncio.sleep(0.01)
    made.append(FakePage([(200, "", RESULT)] * 2))
    return made[-1]
hyread._one_page, hyread._new_page = None, slow_new_page
hyread._open = lambda *a, **k: _fake("<html></html>")
async def two():
    return await asyncio.gather(tool(server.hyread_search)("x"), tool(server.hyread_search)("y"))
a, b = asyncio.run(two())
assert len(made) == 1 and a["count"] == b["count"] == 1, (len(made), a, b)

# 限流：回報解除時間；期間不再送任何請求（重試只會延長封鎖）
page = FakePage([(429, "3331", LIMITED)])
r, _ = run_search(page)
assert r.get("rate_limited") and "56 分鐘" in r["error"] and "count" not in r, r
hyread._one_page = page
r = asyncio.run(tool(server.hyread_search)("y"))
assert r.get("rate_limited") and page.posts == 1, (r, page.posts)
p2 = FakePage()
try:
    asyncio.run(real_open(p2, "https://tpml.ebook.hyread.com.tw/"))
    raise AssertionError("限流期間 _open 應拋 RateLimited")
except hyread.RateLimited:
    assert p2.gotos == 0
hyread._new_page, hyread._open = (lambda: _fake(FakePage())), real_open
# 挑戰頁自動重載後落在 1015 限流頁：也要記下封鎖（Codex review）
class Resp:
    status = 403
    async def all_headers(self): return {}


class ReloadPage(FakePage):
    def __init__(self):
        super().__init__(); self.pages = [CHALLENGE, LIMITED]
    async def goto(self, *a, **k): self.gotos += 1; return Resp()
    async def content(self): return self.pages.pop(0) if len(self.pages) > 1 else self.pages[0]
    async def wait_for_timeout(self, *a): pass
    async def wait_for_load_state(self, *a, **k): pass

hyread._blocked_until, hyread._content = 0, (lambda page: page.content())
try:
    asyncio.run(real_open(ReloadPage(), "https://one.ebook.hyread.com.tw/"))
    raise AssertionError("重載後的 1015 頁應拋 RateLimited")
except hyread.RateLimited:
    assert hyread._blocked_until > 0

r = asyncio.run(tool(server.hyread_book_detail)("https://tpml.ebook.hyread.com.tw/bookDetail.jsp?id=3"))
assert r.get("rate_limited") and r["error"], r
hyread._blocked_until = 0

# 導覽失敗（斷線、逾時、HTTP 錯誤頁）要回報錯誤，不可當成正常頁面
class FailPage(FakePage):
    def __init__(self, result, responses=(), html="<html><head></head><body></body></html>"):
        super().__init__(responses); self.result, self.html = result, html
    async def goto(self, *a, **k):
        self.gotos += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result
    async def content(self): return self.html
    async def wait_for_function(self, *a, **k): pass
    async def wait_for_timeout(self, *a): self.html = RESULT  # 等一輪後挑戰通過
    async def wait_for_load_state(self, *a, **k): pass

class Resp503(Resp):
    status = 503

for result, want in ((RuntimeError("NS_ERROR_UNKNOWN_HOST\nCall log:"), "NS_ERROR_UNKNOWN_HOST"), (Resp503(), "HTTP 503")):
    hyread._new_page = lambda: _fake(FailPage(result))
    r = asyncio.run(tool(server.hyread_session_status)())
    assert r["ok"] is False and r["cf_clearance"] is False and r["error"] == f"開頁失敗：{want}", r
    for host in ("tpml", "one"):
        r = asyncio.run(tool(server.hyread_book_detail)(f"https://{host}.ebook.hyread.com.tw/bookDetail.jsp?id=3"))
        assert want in r.get("error", "") and "title" not in r, r
    # 搜尋途中重開首頁失敗：換新分頁重試一次；仍失敗就回報，不可拋出工具外
    pages = [FailPage(result, [(403, "", CHALLENGE)]), FailPage(Resp(), [(200, "", RESULT)])]
    hyread._one_page, hyread._new_page = None, lambda: _fake(pages.pop(0))
    r = asyncio.run(tool(server.hyread_search)("x"))
    assert r.get("count") == 1, r
    hyread._one_page, hyread._new_page = None, lambda: _fake(FailPage(result, [(403, "", CHALLENGE)]))
    r = asyncio.run(tool(server.hyread_search)("x"))
    assert want in r.get("error", "") and r["cf_blocked"] is False and "count" not in r, r
hyread._one_page = None
# goto 逾時但停在挑戰頁、403 挑戰頁、挑戰重載中讀不到內容：照舊等挑戰通過，不算失敗
for result in (RuntimeError("Timeout 45000ms exceeded"), Resp()):
    for html in (CHALLENGE, ""):
        assert asyncio.run(real_open(FailPage(result, html=html), "https://one.ebook.hyread.com.tw/")) == RESULT

hyread._new_page = lambda: _fake(FakePage())
hyread._sync_mylibs = lambda *a: _fake(None)
hyread._open = lambda *a, **k: _fake(CHALLENGE)
r = asyncio.run(tool(server.hyread_search_all_libraries)("x"))
errs = [e["error"] for e in r["errors"]]
assert errs[:3] == ["CF challenge"] * 3 and set(errs[3:]) == {"skipped: Cloudflare blocking"}, errs
assert len(errs) == len(hyread.LIBRARIES) and not r["libraries_without"], r

# ---- camoufox 不可用：search() 回 errors，不可變成 0 本書
import sys

saved = {k: sys.modules.get(k) for k in ("camoufox", "camoufox.async_api")}
sys.modules["camoufox"] = sys.modules["camoufox.async_api"] = None  # import 會拋 ImportError
try:
    r = asyncio.run(hyread.search("x", 5))
finally:
    for k, v in saved.items():
        if v is None:
            sys.modules.pop(k, None)
        else:
            sys.modules[k] = v
assert r == {"books": [], "errors": [{"library": "HyRead", "error": "HyRead 未啟用：未安裝 Camoufox"}]}, r

# ---- ebook_search_all 沒指定 platforms 時問使用者（elicitation）
from fastmcp.server.elicitation import AcceptedElicitation, CancelledElicitation

calls = []
import merge
merge.search_all = lambda kw, platforms, *a: (calls.append(platforms), _fake({"platforms": platforms}))[1]


class Ctx:
    def __init__(self, reply): self.reply, self.asked = reply, 0

    async def elicit(self, *a, **k):
        self.asked += 1
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

f = tool(server.ebook_search_all)
c = Ctx(AcceptedElicitation(data=["udn", "pubu"]))
assert asyncio.run(f("x", ctx=c))["platforms"] == ["udn", "pubu"] and c.asked == 1
c = Ctx(AcceptedElicitation(data=["udn"]))
assert asyncio.run(f("x", platforms=["airiti"], ctx=c))["platforms"] == ["airiti"] and c.asked == 0  # 有指定就不問
for reply in (AcceptedElicitation(data=[]), CancelledElicitation(), RuntimeError("elicitation not supported")):
    assert asyncio.run(f("x", ctx=Ctx(reply)))["platforms"] is None, reply  # 沒勾、取消、不支援 → 全查

# ---- 閒置自動關閉 Camoufox（釋放約 1–1.5 GB）：最後一次使用後 IDLE_CLOSE 秒才關；期間再用就重新計時
class FakeCmfx:
    closed = 0
    async def __aexit__(self, *a): FakeCmfx.closed += 1

async def idle():
    hyread.IDLE_CLOSE = 0.05
    hyread._browser_state, hyread._one_page = (FakeCmfx(), None), FakePage()
    hyread._touch()
    await asyncio.sleep(0.03)
    hyread._touch()  # 還在用：重新計時
    await asyncio.sleep(0.03)
    assert FakeCmfx.closed == 0 and hyread._browser_state, "閒置未滿就關了"
    await asyncio.sleep(0.05)
    assert FakeCmfx.closed == 1 and hyread._browser_state is None and hyread._one_page is None
asyncio.run(idle())
print("ok")
