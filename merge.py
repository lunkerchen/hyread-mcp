"""跨平台一鍵搜尋：並行查五個平台，合併同一本書。"""
import asyncio
import re
import unicodedata

from platforms import airiti, ebookservice, hyread, pubu, udn

PLATFORMS = {"hyread": hyread, "ebookservice": ebookservice, "udn": udn, "airiti": airiti, "pubu": pubu}
PRIORITY = ["ebookservice", "udn", "airiti", "pubu", "hyread"]  # 欄位資料較完整的平台優先
PLATFORM_TIMEOUT = 180
WHOLE = "（整個平台）"
TAI_SPLIT = {"ebookservice", "udn"}  # 實測不把「台」「臺」視為同字（2026-12-08「少年台灣史」查不到臺中館那本）


def _isbn(s):
    """只有 10 碼、或 978/979 開頭的 13 碼才算 ISBN；ISSN、977 期刊條碼等視為沒有。"""
    d = re.sub(r"[^0-9X]", "", str(s).upper()) if s else ""
    return d if len(d) == 10 or (len(d) == 13 and d[:3] in ("978", "979")) else None


def _norm(s):
    if not s:
        return None
    s = unicodedata.normalize("NFKC", s).lower().replace("臺", "台")
    return "".join(c for c in s if unicodedata.category(c)[0] in "LN") or None


_NOTE = re.compile(r"\([^)]*[附贈][^)]*\)")  # NFKC 後全形括號已是半形；含「附／贈」才是說明，(1) 這種集數不動


def _strip(title):
    return _NOTE.sub("", unicodedata.normalize("NFKC", title or ""))


def _main(title, minlen=4):
    """第一個「：:」之前的主書名（合併用，太短會誤併，預設 ≥ 4 字）。"""
    m = _norm(re.split(r"[：:]", _strip(title), 1)[0])
    return m if m and len(m) >= minlen else None


def _sub(title):
    """去掉說明後、第一個「：:」之後的副標；沒有副標回 None。"""
    parts = re.split(r"[：:]", _strip(title), 1)
    return _norm(parts[1]) if len(parts) > 1 else None


def _authors(a):
    """去掉括號內容、依「、，,;；/」拆成多位，正規化成集合；沒有作者回空集合。"""
    a = re.sub(r"\([^)]*\)", "", unicodedata.normalize("NFKC", a or ""))
    return {n for n in map(_norm, re.split(r"[、,;/]", a)) if n}


def _same(g, b):
    t, st, m, au = _norm(b.get("title")), _norm(_strip(b.get("title"))), _main(b.get("title")), _authors(b.get("author"))
    if t is None:
        return False
    if t in g["fulls"]:  # 完整書名相同：作者相符、或任一方沒有作者
        return not au or not g["authors"] or bool(au & g["authors"])
    if not (au & g["authors"]):  # 以下都要求雙方有作者且相符
        return False
    # 去掉附贈說明後書名相同；或一方去說明後的書名等於另一方的主書名（雙方各有不同副標則不會相等）
    sub = _sub(b.get("title"))
    if sub and any(x != sub for x in g["subs"]):  # 組內已有副標不同的書（含經由只有系列名的橋書併入的），不併
        return False
    return st in g["strips"] or (m is not None and m in g["strips"]) or (st in g["mains"] and st is not None and len(st) >= 4)


def _level(title, keyword):
    k = _norm(keyword)
    if not k:
        return 0
    t = _norm(title) or ""
    return 1 if k in (t, _main(title, 1)) else 2 if k in t else 3


def merge_books(books: list, keyword: str | None = None) -> list:
    rank = {p: i for i, p in enumerate(PRIORITY)}
    books = sorted(books, key=lambda b: rank.get(b.get("platform"), len(rank)))  # stable
    groups, by_isbn = [], {}

    def add(g, b):
        g["books"].append(b)
        if _sub(b.get("title")):
            g["subs"].add(_sub(b.get("title")))
        for k, v in (("fulls", _norm(b.get("title"))), ("strips", _norm(_strip(b.get("title")))), ("mains", _main(b.get("title")))):
            if v:
                g[k].add(v)
        g["authors"] |= _authors(b.get("author"))

    for b in books:  # a. 有 ISBN 的依 ISBN 分組；ISBN 不同就是不同版本，不因書名合併
        i = _isbn(b.get("isbn"))
        if i is None:
            continue
        if i not in by_isbn:
            by_isbn[i] = {"isbn": i, "fulls": set(), "strips": set(), "mains": set(), "subs": set(), "authors": set(), "books": []}
            groups.append(by_isbn[i])
        add(by_isbn[i], b)
    for b in books:  # b. 無 ISBN：先比有 ISBN 的組，再比無 ISBN 的組
        if _isbn(b.get("isbn")) is not None:
            continue
        cands = [g for g in groups if g["isbn"]] + [g for g in groups if not g["isbn"]]
        g = next((g for g in cands if _same(g, b)), None)
        if g is None:
            g = {"isbn": None, "fulls": set(), "strips": set(), "mains": set(), "subs": set(), "authors": set(), "books": []}
            groups.append(g)
        add(g, b)
    out = []
    for g in groups:
        first = lambda k: next((b[k] for b in g["books"] if b.get(k)), None)
        out.append({
            "title": first("title"), "author": first("author"), "publisher": first("publisher"),
            "isbn": first("isbn"),
            "holdings": [{k: b.get(k) for k in ("platform", "library", "url", "status")} for b in g["books"]],
        })
    out.sort(key=lambda x: (_level(x["title"], keyword), -len(x["holdings"]), x["title"] or ""))
    return out


async def search_all(keyword: str, platforms: list[str] | None = None, max_per_library: int = 5, max_results: int = 20) -> dict:
    names = list(dict.fromkeys(platforms)) if platforms is not None else list(PLATFORMS)
    unknown = [n for n in names if n not in PLATFORMS]
    if unknown:
        return {"error": f"未知平台：{', '.join(unknown)}，可用：{', '.join(PLATFORMS)}"}

    async def one(name):
        # hyread 是單一入口、一次回全部且依出版時間排序：整批交給合併，排序後才截斷，否則舊的原書會被切掉
        n = None if name == "hyread" else max_per_library
        kws = [keyword]
        if name in TAI_SPLIT:
            kws = list(dict.fromkeys([keyword.replace("臺", "台"), keyword.replace("台", "臺")]))
        rs = await asyncio.wait_for(asyncio.gather(*(PLATFORMS[name].search(k, n) for k in kws)), PLATFORM_TIMEOUT)
        books, errors = {}, []
        for r in rs:
            for b in r.get("books", []):  # 兩種寫法查到同館同一筆只算一次
                books.setdefault((b["library"], b["url"]), b)
            errors += [e for e in r.get("errors", []) if e not in errors]
        return {**rs[0], "books": list(books.values()), "errors": errors}

    results = await asyncio.gather(*(one(n) for n in names), return_exceptions=True)
    books, errors, skipped = [], [], []
    for name, r in zip(names, results):
        if isinstance(r, BaseException):
            msg = f"逾時（{PLATFORM_TIMEOUT} 秒）" if isinstance(r, asyncio.TimeoutError) else f"{type(r).__name__}: {r}"
            errors.append({"platform": name, "library": WHOLE, "error": msg})
            continue
        books += r.get("books", [])
        errors += [{"platform": name, **e} for e in r.get("errors", [])]
        skipped += [{"platform": name, **s} for s in r.get("skipped", [])]
    merged = merge_books(books, keyword)
    return {"keyword": keyword, "count": len(merged), "books": merged[:max_results], "errors": errors,
            "skipped": skipped, "platforms_queried": names}
