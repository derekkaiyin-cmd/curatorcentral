#!/usr/bin/env python3
"""Build the clean publish package for 香港藝文節目資訊庫.

Copies only the files visitors need into dist-site/:
  index.html              (publish copy; the noindex, nofollow robots meta is removed here only)
  news.html               (daily culture news page; the noindex, nofollow robots meta is removed here only)
  data/dashboard-data.js  (the programme data the page reads)
  data/culture-news.js    (saved daily culture news records)
  robots.txt              (allows search engines; no sitemap, because there is no public URL yet)
  .nojekyll               (lets GitHub Pages serve the files unchanged; ignored by other hosts)

Excluded: raw/, screenshots/, backups, __pycache__, update_dashboard.py, scripts/,
deploy/, logs/, data/last-good/ (source XML), data/last-update-report.json, README.

Nothing is uploaded or published. Usage:
  python3 scripts/build_public.py            build dist-site/ and dist-site.zip
  python3 scripts/build_public.py --no-zip   build dist-site/ only
"""
import json
import os
import shutil
import sys
import tempfile
import zipfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "dist-site")
ZIP = os.path.join(BASE, "dist-site.zip")
NOINDEX = '<meta name="robots" content="noindex, nofollow">'
REQUIRED_TEXT = ["博物志略 ．curatorcentral", "香港藝文節目資訊庫", 'id="lang-en"', 'src="data/dashboard-data.js"', 'href="news.html"', "每日文化新聞資訊"]
REQUIRED_NEWS_TEXT = ["博物志略 ．curatorcentral", "香港藝文節目資訊庫", 'id="lang-en"', "每日文化新聞資訊", 'src="data/culture-news.js"', "月曆查詢"]
REQUIRED_NEWS_DATA = ["window.CULTURE_NEWS", 'date: "2026-12-31"', "每日文化新聞資訊｜2026年12月31日", "https://www.wenweipo.com/a/202612/31/AP6b35710de4b0ab208cde3450.html", "https://www.bbc.com/news/articles/cqx22g7npx1go"]
ALLOWED = {"index.html", "news.html", "data/dashboard-data.js", "data/culture-news.js", "robots.txt", ".nojekyll"}
ROBOTS = "User-agent: *\nAllow: /\n"


def fail(msg):
    print("BUILD FAILED: " + msg, file=sys.stderr)
    sys.exit(1)


def load_data(path):
    text = open(path, encoding="utf-8").read().strip()
    prefix = "window.DASHBOARD_DATA = "
    if not text.startswith(prefix):
        fail("data/dashboard-data.js does not start with the expected assignment")
    return json.loads(text[len(prefix):].rstrip().rstrip(";"))


def main():
    index_src = os.path.join(BASE, "index.html")
    news_src = os.path.join(BASE, "news.html")
    data_src = os.path.join(BASE, "data", "dashboard-data.js")
    news_data_src = os.path.join(BASE, "data", "culture-news.js")
    for p in (index_src, news_src, data_src, news_data_src):
        if not os.path.exists(p):
            fail("missing " + p)
    html = open(index_src, encoding="utf-8").read()
    for s in REQUIRED_TEXT:
        if s not in html:
            fail("index.html is missing expected text: " + s)
    news_html = open(news_src, encoding="utf-8").read()
    for s in REQUIRED_NEWS_TEXT:
        if s not in news_html:
            fail("news.html is missing expected text: " + s)
    news_data = open(news_data_src, encoding="utf-8").read()
    for s in REQUIRED_NEWS_DATA:
        if s not in news_data and s not in news_html:
            fail("culture news records are missing expected text: " + s)
    data = load_data(data_src)
    for key in ("for_date", "today", "future", "institutions"):
        if key not in data:
            fail("dashboard data is missing " + key)

    tmp = tempfile.mkdtemp(prefix=".dist-site-build-", dir=BASE)
    try:
        # Publish copy: allow search engines. The working index.html is not changed.
        pub = html.replace("  " + NOINDEX + "\n", "").replace(NOINDEX + "\n", "").replace(NOINDEX, "")
        if "noindex" in pub or "nofollow" in pub:
            fail("could not remove the robots meta cleanly")
        with open(os.path.join(tmp, "index.html"), "w", encoding="utf-8") as f:
            f.write(pub)
        news_pub = news_html.replace("  " + NOINDEX + "\n", "").replace(NOINDEX + "\n", "").replace(NOINDEX, "")
        if "noindex" in news_pub or "nofollow" in news_pub:
            fail("could not remove the robots meta from news.html cleanly")
        with open(os.path.join(tmp, "news.html"), "w", encoding="utf-8") as f:
            f.write(news_pub)
        os.makedirs(os.path.join(tmp, "data"))
        shutil.copyfile(data_src, os.path.join(tmp, "data", "dashboard-data.js"))
        shutil.copyfile(news_data_src, os.path.join(tmp, "data", "culture-news.js"))
        with open(os.path.join(tmp, "robots.txt"), "w", encoding="utf-8") as f:
            f.write(ROBOTS)
        open(os.path.join(tmp, ".nojekyll"), "w").close()

        found = set()
        for root, dirs, files in os.walk(tmp):
            for name in files:
                found.add(os.path.relpath(os.path.join(root, name), tmp))
        if found != ALLOWED:
            fail("unexpected package contents: " + ", ".join(sorted(found ^ ALLOWED)))
        for root, dirs, files in os.walk(tmp):
            os.chmod(root, 0o755)
            for name in files:
                os.chmod(os.path.join(root, name), 0o644)

        if os.path.exists(OUT):
            shutil.rmtree(OUT)
        os.replace(tmp, OUT)
        tmp = None
    finally:
        if tmp and os.path.exists(tmp):
            shutil.rmtree(tmp)

    made_zip = "--no-zip" not in sys.argv
    if made_zip:
        fd, ztmp = tempfile.mkstemp(prefix=".dist-site-", suffix=".zip", dir=BASE)
        os.close(fd)
        with zipfile.ZipFile(ztmp, "w", zipfile.ZIP_DEFLATED) as z:
            for rel in sorted(ALLOWED):
                z.write(os.path.join(OUT, rel), rel)
        os.chmod(ztmp, 0o644)
        os.replace(ztmp, ZIP)

    print(json.dumps({
        "output": OUT,
        "zip": ZIP if made_zip else None,
        "files": sorted(ALLOWED),
        "for_date": data.get("for_date"),
        "generated_at": data.get("generated_at"),
        "today": len(data["today"]),
        "future": len(data["future"]),
        "institutions": len(data["institutions"]),
        "robots_meta_in_package": "noindex" in open(os.path.join(OUT, "index.html"), encoding="utf-8").read() or "noindex" in open(os.path.join(OUT, "news.html"), encoding="utf-8").read(),
        "published": False,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
