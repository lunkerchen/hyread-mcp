"""純函式自我檢查：python test_server.py（不開瀏覽器、不連網）。"""
import server

ONE = """<ul>
<li><a href="/bookDetail.jsp?id=1"><div class="bookCover"><img alt="書名甲"><div class="format"><span>EPUB</span><span>PDF</span></div></div>
<div class="book-title"><span>書名甲</span></div></a></li>
<li><a href="/bookDetail.jsp?id=2"><div class="book-title"><span>書名甲</span></div></a></li>
</ul>"""
books = server._parse_results(ONE, "https://one.ebook.hyread.com.tw")
assert [b["title"] for b in books] == ["書名甲", "書名甲"], books  # 不含格式標籤；同名不同版本都保留
assert books[0]["url"] == "https://one.ebook.hyread.com.tw/bookDetail.jsp?id=1", books

LIB = """<a href="/bookDetail.jsp?id=9">首頁推薦書</a>
<em id="totalpage">1</em>
<div id="searchbooklist">
<a href="/bookDetail.jsp?id=3"><img alt="#" title="書名乙"></a>
<h6 class="owl-title"><a href="/bookDetail.jsp?id=3">書名乙</a></h6>
</div>"""
books = server._parse_results(LIB, "https://tpml.ebook.hyread.com.tw")
assert books == [{"title": "書名乙", "url": "https://tpml.ebook.hyread.com.tw/bookDetail.jsp?id=3"}], books

LIB_DETAIL = """<h1></h1><h3>書名丙</h3><p class="note">作者：某人著</p><p class="note">出版年：2019</p>
<p class="note">出版社：某社</p><p class="note">ISBN：978</p>
<div class="detailbuy"><div class="menudiv"><a data-target="#Collection">臺北市立圖書館</a>
<div id="Collection" class="collapse in"><font>借閱已滿</font>，目前 <em>8</em> 人預約<input type="button" value="預約"></div></div></div>"""
u = "https://tpml.ebook.hyread.com.tw/bookDetail.jsp?id=3"
d = server._parse_detail(LIB_DETAIL, u)
assert (d["title"], d["author"], d["publisher"], d["published"], d["isbn"]) == ("書名丙", "某人著", "某社", "2019", "978"), d
assert d["libraries"] == [{"library": "臺北市立圖書館", "status": "借閱已滿 ，目前 8 人預約", "url": u}], d

ONE_DETAIL = """<h3 class="name">書名丁</h3><ul><li><span>作者：</span> 某人</li><li><span>出版日期：</span>2020</li></ul>
<table class="scroltable"><tr><th>館</th><th>狀態</th></tr>
<tr><td>新北市立圖書館</td><td>可借閱</td><td><a href="https://tphcc.ebook.hyread.com.tw/bookDetail.jsp?id=4">前往</a></td></tr></table>"""
d = server._parse_detail(ONE_DETAIL, "https://one.ebook.hyread.com.tw/bookDetail.jsp?id=4")
assert (d["title"], d["author"], d["published"]) == ("書名丁", "某人", "2020"), d
assert d["libraries"] == [{"library": "新北市立圖書館", "status": "可借閱",
                           "url": "https://tphcc.ebook.hyread.com.tw/bookDetail.jsp?id=4"}], d

COVER_FIRST = """<a href="/bookDetail.jsp?id=5"><img alt="封面替代文字"></a>
<a href="/bookDetail.jsp?id=5"><div class="book-title">書名戊</div></a>"""
assert server._parse_results(COVER_FIRST, "https://one.ebook.hyread.com.tw")[0]["title"] == "書名戊"  # 書名優先於封面 alt

for html in ('<a href="/bookDetail.jsp?id=6"><img alt="封面"><div class="format"><span>EPUB</span></div></a>'
             '<a href="/bookDetail.jsp?id=6">光</a>',
             '<a href="/bookDetail.jsp?id=6">光</a><a href="/bookDetail.jsp?id=6"><img alt="封面"></a>'):
    assert server._parse_results(html, "https://x") == [{"title": "光", "url": "https://x/bookDetail.jsp?id=6"}], html  # 單字書名；格式標籤不是書名
assert server._parse_results('<a href="/bookDetail.jsp?id=7"><img alt="#"></a><a href="/bookDetail.jsp?id=7">-</a>', "https://x") == []

assert server._hyread_host("https://tpml.ebook.hyread.com.tw/bookDetail.jsp?id=3") == "tpml.ebook.hyread.com.tw"
for bad in ("https://one.ebook.hyread.com.tw.evil.com/x", "http://one.ebook.hyread.com.tw/x",
            "file:///etc/passwd", "http://[broken/x", "https://[broken/x", "https://evil.com/?https://one.ebook.hyread.com.tw"):
    assert server._hyread_host(bad) is None, bad

assert list(server._load_libids())[:6] == ["臺北市立圖書館", "新北市立圖書館", "桃園市立圖書館",
                                            "臺中市立圖書館", "臺南市立圖書館", "高雄市立圖書館"]
assert len(server._load_libids()) == 30
# ---- 錯誤路徑（假分頁，不開瀏覽器）
import asyncio

CHALLENGE = "<title>Just a moment...</title>"


class FakePage:
    url = "https://one.ebook.hyread.com.tw/"

    async def close(self): pass
    async def wait_for_selector(self, *a, **k): pass
    async def evaluate(self, *a, **k): return True


async def _fake(value):
    return value

tool = lambda t: getattr(t, "fn", t)
server._new_page = lambda: _fake(FakePage())
server._sync_mylibs = lambda *a: _fake(None)

server._open = lambda *a, **k: _fake(CHALLENGE)
r = asyncio.run(tool(server.hyread_search)("x"))
assert r["cf_blocked"] and r["error"] and "count" not in r, r  # 首頁被擋：不送查詢、不回 0 筆
r = asyncio.run(tool(server.hyread_search_all_libraries)("x"))
errs = [e["error"] for e in r["errors"]]
assert errs[:3] == ["CF challenge"] * 3 and set(errs[3:]) == {"skipped: Cloudflare blocking"}, errs
assert len(errs) == len(server.LIBRARIES) and not r["libraries_without"], r

server._open = lambda *a, **k: _fake("<html></html>")
server._poll_for = lambda *a, **k: _fake("<html></html>")  # 一直沒到結果頁
r = asyncio.run(tool(server.hyread_search)("x"))
assert r.get("error") == "查詢逾時（未到結果頁）" and "count" not in r, r  # 逾時不可回報成 0 筆

FakePage.url = "https://one.ebook.hyread.com.tw/?from=searchList.jsp"  # 還在首頁，只是網址字串含 searchList.jsp
server._poll_for = lambda *a, **k: _fake('<a href="/bookDetail.jsp?id=9">首頁推薦書</a>')
r = asyncio.run(tool(server.hyread_search)("x"))
assert r.get("error") and "count" not in r, r


class BouncePage(FakePage):  # 到了結果頁，等載入時又被導回首頁
    url = "https://one.ebook.hyread.com.tw/searchList.jsp"

    async def wait_for_load_state(self, *a, **k):
        self.url = "https://one.ebook.hyread.com.tw/?from=searchList.jsp"

server._new_page = lambda: _fake(BouncePage())
server._content = lambda page: _fake('<a href="/bookDetail.jsp?id=9">首頁推薦書</a>')
r = asyncio.run(tool(server.hyread_search)("x"))
assert r.get("error") and "count" not in r, r
print("ok")
