#!/usr/bin/env python3
"""Build libraries.json: library codes for each Taiwan ebook platform.

Sources (all public, no login):
- ebookservice: https://www.ebookservice.tw/api/1.00/chateaux/web (id = API site code,
  domain or id = URL path code)
- udn: https://reading.udn.com/udnLibService/findLibrary (Public_Library type)
- airiti: partner list https://www.airitibooks.com/OtherLibraries/ToOtherLibraryLoginIndex
  (unitid=L public libraries), unioned with the airiti links on the MOC page below
- airiti (extra) / pubu: library links on https://ebook.moc.gov.tw/ (county -> platform links)
"""
import json
import re
import sys
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

OUT = Path(__file__).resolve().parent.parent / "libraries.json"
CLIENT = httpx.Client(timeout=15, transport=httpx.HTTPTransport(retries=2),
                      follow_redirects=True)
# Pubu libraries whose home page redirects to the login page, so no anonymous search
# (checked 2026-12-08: /library/<id> -> /library/<code>/login, search never binds to the library).
PUBU_LOGIN_REQUIRED = {"ilccb", "phhcc"}
UDN_REGIONS = ["all", "基隆市", "臺北市", "新北市", "桃園市", "新竹市", "新竹縣", "苗栗縣",
               "臺中市", "彰化縣", "南投縣", "雲林縣", "嘉義市", "嘉義縣", "臺南市", "高雄市",
               "屏東縣", "宜蘭縣", "花蓮縣", "臺東縣", "澎湖縣", "金門縣", "連江縣"]


def get(url, **kw):
    r = CLIENT.get(url, **kw)
    r.raise_for_status()
    return r


def ebookservice():
    rows = get("https://www.ebookservice.tw/api/1.00/chateaux/web").json()["payload"]
    out = []
    for x in rows:
        if x.get("release") != 1:
            continue
        out.append({"code": x["id"], "path": x.get("domain") or x["id"],
                    "name": re.sub(r"^台灣雲端書庫[@＠]", "", x["name"])})
    return out


def udn():
    # empty keyword returns nothing; "圖書館" alone misses 文化局-type sites, so union a few
    found = {}
    for kw in ("圖書館", "文化", "市", "縣"):
        for region in UDN_REGIONS:
            d = get("https://reading.udn.com/udnLibService/findLibrary",
                    params={"county": region, "kw": kw, "type": "Public_Library"}).json()
            for x in d["data"]["dataList"]:
                found[x["uid"]] = x["name"]
    # 使用者 2026-12-08 決定排除：澳門（非台灣）與限館內站點（館外無法借閱）
    return [{"code": k, "name": v} for k, v in found.items() if "澳門" not in v and "館內" not in v]


def moc():
    soup = BeautifulSoup(get("https://ebook.moc.gov.tw/").text, "html.parser")
    airiti, pubu = {}, {}
    for b in soup.select("div.popList b"):
        county = b.find("i")
        if not county:
            continue
        for a in b.find_all("a", href=True):
            href = a["href"]
            m = re.match(r"https?://([a-z0-9-]+)\.airitibooks\.com", href, re.I)
            if m and m.group(1).lower() != "www":
                airiti[m.group(1).lower()] = county.get_text(strip=True)
            m = re.match(r"https?://www\.pubu\.com\.tw/library/([^/?#]+)", href)
            if m:
                pubu[m.group(1)] = county.get_text(strip=True)
    return airiti, pubu


def airiti_partners():
    """Public libraries from Airiti's partner list. html.parser lowercases attributes.
    Overseas = areaid Oversea, or name says 海外 (CCSNCL is areaid TW_North but an overseas
    centre; its search returns nothing)."""
    soup = BeautifulSoup(get("https://www.airitibooks.com/OtherLibraries/ToOtherLibraryLoginIndex").text,
                         "html.parser")
    return {x["unwebsitecode"].lower(): x["unitname"].strip()
            for x in soup.select("li.ulLiClass[unitid=L]")
            if x["areaid"] != "Oversea" and "海外" not in x["unitname"] and x.get("unwebsitecode")}


def main():
    airiti, pubu = moc()
    airiti = {**airiti, **airiti_partners()}  # partner list wins on names
    data = {"ebookservice": ebookservice(), "udn": udn(),
            "airiti": [{"code": k, "name": v} for k, v in airiti.items()],
            "pubu": [{"code": k, "name": v, **({"login_required": True} if k in PUBU_LOGIN_REQUIRED else {})}
                     for k, v in pubu.items()]}
    for v in data.values():
        v.sort(key=lambda x: x["code"])
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print({k: len(v) for k, v in data.items()})


if __name__ == "__main__":
    sys.exit(main())
