#!/usr/bin/env python3
"""
HyRead MCP Server — 台灣公共圖書館 HyRead 電子書館藏查詢。
實作在 platforms/hyread.py；這裡只留 FastMCP 工具定義。
Tools: hyread_search / hyread_search_all_libraries / hyread_book_detail / hyread_session_status
"""

from fastmcp import Context, FastMCP
from fastmcp.server.elicitation import AcceptedElicitation

import merge
from platforms import hyread

mcp = FastMCP("hyread")


@mcp.tool()
async def hyread_search(keyword: str, max_results: int = 20) -> dict:
    """搜尋 HyRead One 統合入口（29 公共館 + 電子書店一次查詢）。回傳書籍清單。"""
    return await hyread.hyread_search(keyword, max_results)


@mcp.tool()
async def hyread_search_all_libraries(keyword: str, max_results: int = 3) -> dict:
    """搜尋全台公共圖書館 HyRead 館藏（42 個館藏站點串行掃描，約 2-3 分鐘）。

    回傳：哪些圖書館有這本書、書名、館內詳情連結。
    """
    return await hyread.hyread_search_all_libraries(keyword, max_results)


@mcp.tool()
async def hyread_book_detail(url: str) -> dict:
    """取得書籍詳情：標題、作者、出版社、ISBN、各館可借狀態。"""
    return await hyread.hyread_book_detail(url)


@mcp.tool()
async def hyread_session_status() -> dict:
    """檢查 MCP 連線狀態：CF 是否放行。"""
    return await hyread.hyread_session_status()


PLATFORM_TITLES = {"hyread": "HyRead（需 Camoufox）", "ebookservice": "台灣雲端書庫", "udn": "udn 讀書館",
                   "airiti": "華藝 iRead", "pubu": "Pubu"}


async def _ask_platforms(ctx: Context) -> list[str] | None:
    """跳勾選框問使用者要搜哪些平台；客戶端不支援、取消或沒勾任何一個時回 None（全查）。"""
    try:
        r = await ctx.elicit("要搜尋哪些電子書平台？（不勾或取消＝全部）",
                             response_type=[{k: {"title": t} for k, t in PLATFORM_TITLES.items()}])
    except Exception:  # 客戶端不支援 elicitation
        return None
    return list(r.data) or None if isinstance(r, AcceptedElicitation) else None


@mcp.tool()
async def ebook_search_all(keyword: str, platforms: list[str] | None = None, max_per_library: int = 5,
                           max_results: int = 20, ctx: Context = None) -> dict:
    """一次搜尋台灣五個電子書平台，並合併同一本書。

    平台：hyread（HyRead One，需安裝 Camoufox）、ebookservice（台灣雲端書庫）、udn（udn 讀書館）、
    airiti（華藝 iRead）、pubu（Pubu）。platforms 省略時跳勾選框問使用者（客戶端不支援或取消時全查），
    填未知名稱會回 error。
    合併：先依有效 ISBN（期刊條碼、ISSN 不算），無 ISBN 時依書名（與作者，任一方缺作者視為相同）；
    一方無副標、書名等於另一方冒號前的主書名且作者相同時也合併（不同副標、不同集數不合併）。
    同一本書各平台各館列在 holdings。
    排序：書名或主書名等於關鍵字的書最前，其次書名含關鍵字，同級再依館藏數由多到少。
    max_per_library：每館最多取幾筆；max_results：合併後最多回傳幾本（count 為截斷前總數）。
    errors：失敗的平台或館（查失敗不等於 0 筆）；skipped：因需登入而略過的館（pubu），不算失敗。
    """
    if platforms is None and ctx is not None:
        platforms = await _ask_platforms(ctx)
    return await merge.search_all(keyword, platforms, max_per_library, max_results)


if __name__ == "__main__":
    mcp.run()
