"""merge.py 離線測試（各平台 search 換成假函式，不連網）。"""
import asyncio
import sys

import merge
from platforms import airiti, ebookservice, hyread, pubu, udn

MODS = {"ebookservice": ebookservice, "udn": udn, "airiti": airiti, "pubu": pubu, "hyread": hyread}
calls = []


def B(platform, library, title, author=None, isbn=None, publisher=None):
    return {"platform": platform, "library": library, "title": title, "author": author, "publisher": publisher,
            "isbn": isbn, "url": f"https://{platform}/{title}", "status": None}


def fake(books=(), errors=(), skipped=None, exc=None, hang=False):
    async def search(keyword, max_results):
        calls.append(keyword)
        if hang:
            await asyncio.sleep(60)
        if exc:
            raise exc
        r = {"books": list(books), "errors": list(errors)}
        if skipped:
            r["skipped"] = skipped
        return r
    return search


def setup(**fakes):
    """沒給的平台回空結果。"""
    calls.clear()
    for n, m in MODS.items():
        m.search = fakes.get(n, fake())


def run(**kw):
    return asyncio.run(merge.search_all("原子習慣", **kw))


# 1. 同 ISBN（一個帶連字號）合併成一組、holdings 2 筆
setup(ebookservice=fake([B("ebookservice", "臺北", "原子習慣", "James Clear", "9786267195", "方智")]),
      udn=fake([B("udn", "新北", "原子習慣", "James Clear", "978-626-7195")]))
r = run()
assert r["count"] == 1 and len(r["books"][0]["holdings"]) == 2, r
assert r["books"][0]["publisher"] == "方智" and r["books"][0]["isbn"] == "9786267195", r

# 2. 無 ISBN 的 hyread 書（author None）依書名併入；書名相同但作者不同不合併
setup(ebookservice=fake([B("ebookservice", "臺北", "原子習慣", "James Clear", "9786267195"),
                         B("ebookservice", "臺北", "習慣", "甲", "111")]),
      airiti=fake([B("airiti", "A", "習慣", "乙")]),
      hyread=fake([B("hyread", "HyRead One（30 館）", "原子 習慣！")]))
r = run()
titles = {b["title"]: b for b in r["books"]}
assert len(titles["原子習慣"]["holdings"]) == 2 and titles["原子習慣"]["holdings"][1]["platform"] == "hyread", r
# 「習慣」兩本作者不同（甲、乙）：不合併
assert r["count"] == 3, r

# 2b. HyRead One 依出版時間新到舊排，原書可能在 20 筆之後：要整批交給合併，排序後才截斷
async def hyread_29(keyword, max_results):
    books = [B("hyread", "HyRead One（30 館）", f"新書{i}：原子習慣的應用") for i in range(28)]
    books.append(B("hyread", "HyRead One（30 館）", "原子習慣:細微改變帶來巨大成就的實證法則"))
    return {"books": books[:max_results], "errors": []}  # 與真的 hyread.search 一樣依 max_results 截斷
setup(hyread=hyread_29)
r = run()
assert r["books"][0]["title"] == "原子習慣:細微改變帶來巨大成就的實證法則", r["books"][:3]
assert r["count"] == 29 and len(r["books"]) == 20, r["count"]

# 3. 一個平台丟例外、一個逾時：其他平台照常，兩者各進 errors 一筆
setup(ebookservice=fake([B("ebookservice", "臺北", "書A", isbn="1")]), udn=fake(exc=RuntimeError("boom")),
      airiti=fake(hang=True))
merge.PLATFORM_TIMEOUT = 0.05
r = run()
merge.PLATFORM_TIMEOUT = 180
assert r["count"] == 1 and r["books"][0]["title"] == "書A", r
errs = {e["platform"]: e for e in r["errors"]}
assert set(errs) == {"udn", "airiti"} and len(r["errors"]) == 2, r["errors"]
assert "boom" in errs["udn"]["error"] and "逾時" in errs["airiti"]["error"] and errs["udn"]["library"] == "（整個平台）", errs

# 4. camoufox 不可用：真的 hyread.search 回 errors（不 monkeypatch），其他平台照常
import importlib
real_hyread_search = importlib.reload(hyread).search  # 還原先前被換掉的 search
saved = {k: sys.modules.get(k) for k in ("camoufox", "camoufox.async_api")}
sys.modules["camoufox"] = sys.modules["camoufox.async_api"] = None
try:
    setup(udn=fake([B("udn", "新北", "書B", isbn="2")]))
    hyread.search = real_hyread_search
    r = run()
finally:
    for k, v in saved.items():
        if v is None:
            sys.modules.pop(k, None)
        else:
            sys.modules[k] = v
assert r["count"] == 1 and r["books"][0]["title"] == "書B", r
assert any(e["platform"] == "hyread" and "HyRead 未啟用" in e["error"] for e in r["errors"]), r["errors"]

# 5. pubu 的 skipped 帶 platform 欄位
setup(pubu=fake(skipped=[{"library": "宜蘭縣", "reason": "需登入才能搜尋"}]))
r = run()
assert r["skipped"] == [{"platform": "pubu", "library": "宜蘭縣", "reason": "需登入才能搜尋"}], r

# 6. 未知平台：回 error、不呼叫任何平台
setup()
r = run(platforms=["udn", "nope"])
assert "未知平台：nope" in r["error"] and "udn" in r["error"] and calls == [], (r, calls)
setup()
assert run(platforms=["udn"])["platforms_queried"] == ["udn"] and calls == ["原子習慣"]

# 7. 排序（holdings 多者在前、同數量依書名）與 max_results 截斷（count 為截斷前）
setup(ebookservice=fake([B("ebookservice", "L", "乙書", isbn="1"), B("ebookservice", "L", "甲書", isbn="2"),
                         B("ebookservice", "L", "丙書", isbn="3")]),
      udn=fake([B("udn", "L", "丙書", isbn="3")]))
r = run(max_results=2)
assert r["count"] == 3 and [b["title"] for b in r["books"]] == ["丙書", "乙書"], r

# 8. 真實樣本：作者寫法不同（括號、全形點、多位作者）仍合併；ISBN 不同的組不因書名合併
T = "原子習慣：細微改變帶來巨大成就的實證法則"
setup(airiti=fake([B("airiti", "A", T, "詹姆斯．克利爾、蔡世偉")]),
      udn=fake([B("udn", "新北", T, "詹姆斯‧克利爾（James Clear）", "9786267195")]),
      ebookservice=fake([B("ebookservice", "臺北", T, "James Clear", "9999999999")]))
r = run()
assert r["count"] == 2 and sorted(len(b["holdings"]) for b in r["books"]) == [1, 2], r
# 主書名相同（長書名）且作者相符 → 合併；一方作者 None → 不合併；作者完全不同 → 不合併
setup(ebookservice=fake([B("ebookservice", "L", "小學生高效學習原子習慣（附贈手冊）", "趙胤丞", "1")]),
      airiti=fake([B("airiti", "A", "小學生高效學習原子習慣：拆解8大策略", "趙胤丞")]),
      pubu=fake([B("pubu", "P", "小學生高效學習原子習慣：另一副標")]),
      hyread=fake([B("hyread", "H", "小學生高效學習原子習慣：別人寫的", "王大明")]))
r = run()
assert sorted(len(b["holdings"]) for b in r["books"]) == [1, 1, 2], r

# 9. 相關度：書名等於關鍵字的書排在 holdings 較多、書名只包含關鍵字的雜誌前面
setup(ebookservice=fake([B("ebookservice", "L1", "大師輕鬆讀第722期 - 原子習慣", isbn="1"),
                         B("ebookservice", "L2", "大師輕鬆讀第722期 - 原子習慣", isbn="1"),
                         B("ebookservice", "L1", "原子習慣：實證法則", "甲", "2"), B("ebookservice", "L1", "無關書", "乙", "3"),
                         B("ebookservice", "L2", "無關書", "乙", "3"), B("ebookservice", "L3", "無關書", "乙", "3")]))
r = run()
assert [b["title"] for b in r["books"]] == ["原子習慣：實證法則", "大師輕鬆讀第722期 - 原子習慣", "無關書"], r

# 10. 真實反例：不同書不可合併
# 期刊條碼（977 開頭）不是 ISBN：經理人 070／071 期不合併
setup(ebookservice=fake([B("ebookservice", "L1", "經理人070期", isbn="9771813239000"),
                         B("ebookservice", "L1", "經理人071期", isbn="9771813239000"),
                         B("ebookservice", "L2", "經理人070期", isbn="9771813239000")]))
r = run()
assert r["count"] == 2 and sorted(len(b["holdings"]) for b in r["books"]) == [1, 2], r
# 同作者、各有不同副標：天丹虎飛兩本不合併
setup(airiti=fake([B("airiti", "A", "天丹虎飛：雙蛇抱杖平行畢典", "黃文海"), B("airiti", "A", "天丹虎飛：黃金小鎮黃金心", "黃文海")]))
assert run()["count"] == 2
# 集數括號不是說明：鬼滅之刃(1)(2) 不合併（全形、半形都一樣）
setup(airiti=fake([B("airiti", "A", "鬼滅之刃(1)", "吾峠呼世晴"), B("airiti", "A", "鬼滅之刃（2）", "吾峠呼世晴")]))
assert run()["count"] == 2
# 附贈說明與副標：小學生那本（ISBN 組）＋ airiti 副標版 ＋ 無作者的 pubu 副標版
setup(ebookservice=fake([B("ebookservice", "L", "小學生高效學習原子習慣（附贈小學生考試學習自學手冊）", "趙胤丞", "9786267000000")]),
      airiti=fake([B("airiti", "A", "小學生高效學習原子習慣：拆解8大策略×23個實作心法", "趙胤丞")]),
      pubu=fake([B("pubu", "P", "小學生高效學習原子習慣：另一個副標")]))
r = run()
assert sorted(len(b["holdings"]) for b in r["books"]) == [1, 2], r  # 主書名規則要求雙方有作者，pubu 不併入
# 排序：「三體」對「三體：地球往事」（主書名短於 4 字）仍是第 1 級
setup(ebookservice=fake([B("ebookservice", "L", "三體問題導論", "甲", "1"), B("ebookservice", "M", "三體問題導論", "甲", "1"),
                         B("ebookservice", "L", "三體：地球往事", "劉慈欣", "2")]))
r = asyncio.run(merge.search_all("三體"))
assert r["books"][0]["title"] == "三體：地球往事", r
# hyread 不截斷（None，合併後才截），其餘平台收到 max_per_library
seen = {}
def spy(n):
    async def search(keyword, max_results):
        seen[n] = max_results
        return {"books": [], "errors": []}
    return search
setup(**{n: spy(n) for n in MODS})
run(max_per_library=3, max_results=7)
assert seen == {"hyread": None, "ebookservice": 3, "udn": 3, "airiti": 3, "pubu": 3}, seen

# 11. 橋書：只有系列名的《天丹虎飛》不可把兩本不同副標的書串成同一組（兩種輸入順序）
A, X, Y = "天丹虎飛", "天丹虎飛：雙蛇抱杖平行畢典", "天丹虎飛：黃金小鎮黃金心"
for order in ([A, X, Y], [X, A, Y], [X, Y, A], [A, Y, X]):
    setup(airiti=fake([B("airiti", "A", t, "黃文海") for t in order]))
    r = run()
    assert max(len(b["holdings"]) for b in r["books"]) == 2 and r["count"] == 2, (order, r)
    for b in r["books"]:  # 兩本副標不同的書絕不同組
        urls = " ".join(h["url"] for h in b["holdings"])
        assert not (X in urls and Y in urls), (order, b)

# 12. 台／臺：ebookservice、udn 不把兩字視為同字 → 兩種寫法都查、同一筆去重；其他平台只查一次；排序與合併視為同字
def by_kw(table):
    async def search(keyword, max_results):
        calls.append(keyword)
        return {"books": list(table.get(keyword, [])), "errors": []}
    return search
TAI = B("udn", "臺中", "少年臺灣史", "周婉窈")
setup(udn=by_kw({"少年臺灣史": [TAI]}), ebookservice=by_kw({"少年台灣史": [B("ebookservice", "L", "少年台灣史", "周婉窈")],
                                                             "少年臺灣史": [B("ebookservice", "L", "少年台灣史", "周婉窈")]}))
r = asyncio.run(merge.search_all("少年台灣史", platforms=["udn", "ebookservice", "airiti"]))
assert r["count"] == 1 and len(r["books"][0]["holdings"]) == 2, r  # 兩平台同書合併；ebookservice 兩次查到同一筆只算一次
assert sorted(calls) == sorted(["少年台灣史", "少年臺灣史"] * 2 + ["少年台灣史"]), calls
print("ok")
