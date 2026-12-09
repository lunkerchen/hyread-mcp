"""HyRead 結果頁解析：封面檔名帶 ISBN（/bookcover/<id><ISBN13><時間>.jpg）。"""
from platforms.hyread import _parse_results

HTML = """<div class="bookList"><ul>
<li><a href="/bookDetail.jsp?id=124806"><div class="bookCover">
<img alt="x" src="https://webcdn2.ebook.hyread.com.tw/bookcover/124806978986137227320172807080919.jpg"/></div>
<div class="book-title"><span>被討厭的勇氣:人生幸福的行動指南, 二部曲完結篇</span></div></a></li>
<li><a href="/bookDetail.jsp?id=500"><div class="bookCover">
<img alt="y" src="https://webcdn2.ebook.hyread.com.tw/bookcover/500978986137227420172807080919.jpg"/></div>
<div class="book-title"><span>檢查碼錯的書</span></div></a></li>
</ul></div>"""

books = {b["title"]: b for b in _parse_results(HTML, "https://one.ebook.hyread.com.tw")}
assert books["被討厭的勇氣:人生幸福的行動指南, 二部曲完結篇"].get("isbn") == "9789861372273", books
assert books["檢查碼錯的書"].get("isbn") is None, books  # 檢查碼不對就不當 ISBN
print("test_hyread ok")
