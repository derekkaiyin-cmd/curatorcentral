#!/usr/bin/env python3
"""Build the clean publish package for 香港藝文節目資訊庫.

Copies only the files visitors need into dist-site/:
  index.html              (publish copy; the noindex, nofollow robots meta is removed here only)
  news.html               (latest day's culture news page; the noindex, nofollow robots meta is removed here only)
  news-YYYY-MM-DD.html    (one page per saved news day, including the latest day)
  data/dashboard-data.js  (the programme data the page reads)
  data/culture-news.js    (saved daily culture news records)
  robots.txt              (allows search engines; no sitemap, because there is no public URL yet)
  .nojekyll               (lets GitHub Pages serve the files unchanged; ignored by other hosts)

Each record in data/culture-news.js becomes its own page. news.html always shows
the newest date. Adding a later day to that data file and rebuilding creates the
new day's page and makes news.html show that new day.

Working copies of the dated pages are also written next to news.html, with the
noindex robots meta kept, so a local preview of the repository root can open
them. Those working copies are not the publish package.

Excluded: raw/, screenshots/, backups, __pycache__, update_dashboard.py, scripts/,
deploy/, logs/, data/last-good/ (source XML), data/last-update-report.json, README.

Nothing is uploaded or published. Usage:
  python3 scripts/build_public.py            build dist-site/ and dist-site.zip
  python3 scripts/build_public.py --no-zip   build dist-site/ only
"""
import glob
import html
import json
import os
import re
import shutil
import subprocess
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
BASE_ALLOWED = {"index.html", "news.html", "data/dashboard-data.js", "data/culture-news.js", "robots.txt", ".nojekyll"}
ROBOTS = "User-agent: *\nAllow: /\n"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DAY_PAGE_RE = re.compile(r"^news-\d{4}-\d{2}-\d{2}\.html$")
NOSCRIPT_RE = re.compile(r"<!--NEWS_NOSCRIPT-->.*?<!--/NEWS_NOSCRIPT-->", re.S)


def fail(msg):
    print("BUILD FAILED: " + msg, file=sys.stderr)
    sys.exit(1)


def load_data(path):
    text = open(path, encoding="utf-8").read().strip()
    prefix = "window.DASHBOARD_DATA = "
    if not text.startswith(prefix):
        fail("data/dashboard-data.js does not start with the expected assignment")
    return json.loads(text[len(prefix):].rstrip().rstrip(";"))


def load_culture_news(path):
    helper = r"""
const fs = require("fs");
const vm = require("vm");
const file = process.argv[1];
const src = fs.readFileSync(file, "utf8");
const sandbox = { window: {} };
vm.runInNewContext(src, sandbox, { filename: file, timeout: 1000 });
if (!Array.isArray(sandbox.window.CULTURE_NEWS)) {
  console.error("window.CULTURE_NEWS is not an array");
  process.exit(2);
}
process.stdout.write(JSON.stringify(sandbox.window.CULTURE_NEWS));
"""
    try:
        raw = subprocess.check_output(["node", "-e", helper, path], cwd=BASE)
    except (OSError, subprocess.CalledProcessError) as exc:
        fail("could not read data/culture-news.js: " + str(exc))
    try:
        records = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError:
        fail("data/culture-news.js did not produce readable news records")
    if not records:
        fail("data/culture-news.js has no saved news days")
    cleaned = []
    seen = set()
    for rec in records:
        if not isinstance(rec, dict):
            fail("a culture news record is not an object")
        date = str(rec.get("date") or "")
        if not DATE_RE.match(date):
            fail("a culture news record has an invalid date: " + date)
        if date in seen:
            fail("duplicate culture news date: " + date)
        seen.add(date)
        items = rec.get("items")
        if not isinstance(items, list) or not items:
            fail("culture news for " + date + " has no items")
        cleaned.append(rec)
    cleaned.sort(key=lambda rec: rec["date"], reverse=True)
    return cleaned


def day_page_name(date):
    return "news-" + date + ".html"


def render_noscript(rec):
    rows = []
    for item in rec.get("items") or []:
        event = html.escape(str(item.get("event") or ""), quote=True)
        source = str(item.get("source") or "")
        if source:
            link = (
                '<a class="source-link" href="' + html.escape(source, quote=True) +
                '" target="_blank" rel="noopener noreferrer">資料來源</a>'
            )
        else:
            link = ""
        rows.append("              <tr>\n                <td>" + event + "</td>\n                <td>" + link + "</td>\n              </tr>")
    title = html.escape(str(rec.get("title") or rec.get("date") or ""), quote=True)
    date = html.escape(str(rec.get("date") or ""), quote=True)
    return (
        "<!--NEWS_NOSCRIPT-->\n"
        '      <article class="brief" data-date="' + date + '">\n'
        '        <h3 class="brief-date">' + title + "</h3>\n"
        '        <div class="table-wrap">\n'
        '          <table class="brief-table">\n'
        "            <thead>\n"
        "              <tr>\n"
        '                <th scope="col">事件</th>\n'
        '                <th scope="col">資料來源</th>\n'
        "              </tr>\n"
        "            </thead>\n"
        "            <tbody>\n"
        + "\n".join(rows) + "\n"
        "            </tbody>\n"
        "          </table>\n"
        "        </div>\n"
        "      </article>\n"
        "      <!--/NEWS_NOSCRIPT-->"
    )


def strip_noindex(page, label):
    pub = page.replace("  " + NOINDEX + "\n", "").replace(NOINDEX + "\n", "").replace(NOINDEX, "")
    if "noindex" in pub or "nofollow" in pub:
        fail("could not remove the robots meta from " + label + " cleanly")
    return pub


def with_noscript(page, rec, label):
    if not NOSCRIPT_RE.search(page):
        fail(label + " is missing the news noscript markers")
    return NOSCRIPT_RE.sub(render_noscript(rec), page, count=1)


def with_news_date(page, date):
    if re.search(r"<body\b[^>]*>", page) is None:
        fail("news page is missing a body tag")
    return re.sub(r"<body\b[^>]*>", '<body data-news-date="' + date + '">', page, count=1)


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def remove_stale_day_pages(keep_names):
    for path in glob.glob(os.path.join(BASE, "news-*.html")):
        name = os.path.basename(path)
        if DAY_PAGE_RE.match(name) and name not in keep_names:
            os.remove(path)


def main():
    index_src = os.path.join(BASE, "index.html")
    news_src = os.path.join(BASE, "news.html")
    data_src = os.path.join(BASE, "data", "dashboard-data.js")
    news_data_src = os.path.join(BASE, "data", "culture-news.js")
    for p in (index_src, news_src, data_src, news_data_src):
        if not os.path.exists(p):
            fail("missing " + p)
    html_index = open(index_src, encoding="utf-8").read()
    for s in REQUIRED_TEXT:
        if s not in html_index:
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
    records = load_culture_news(news_data_src)
    latest = records[0]
    day_names = [day_page_name(rec["date"]) for rec in records]
    allowed = set(BASE_ALLOWED)
    allowed.update(day_names)

    news_html = with_noscript(news_html, latest, "news.html")
    write_text(news_src, news_html)
    remove_stale_day_pages(set(day_names))
    for rec in records:
        day_page = with_news_date(with_noscript(news_html, rec, "news.html"), rec["date"])
        write_text(os.path.join(BASE, day_page_name(rec["date"])), day_page)

    tmp = tempfile.mkdtemp(prefix=".dist-site-build-", dir=BASE)
    try:
        pub = strip_noindex(html_index, "index.html")
        write_text(os.path.join(tmp, "index.html"), pub)
        news_pub = strip_noindex(news_html, "news.html")
        write_text(os.path.join(tmp, "news.html"), news_pub)
        for rec in records:
            day_src = open(os.path.join(BASE, day_page_name(rec["date"])), encoding="utf-8").read()
            day_pub = strip_noindex(day_src, day_page_name(rec["date"]))
            write_text(os.path.join(tmp, day_page_name(rec["date"])), day_pub)
        os.makedirs(os.path.join(tmp, "data"))
        shutil.copyfile(data_src, os.path.join(tmp, "data", "dashboard-data.js"))
        shutil.copyfile(news_data_src, os.path.join(tmp, "data", "culture-news.js"))
        write_text(os.path.join(tmp, "robots.txt"), ROBOTS)
        open(os.path.join(tmp, ".nojekyll"), "w").close()

        found = set()
        for root, dirs, files in os.walk(tmp):
            for name in files:
                found.add(os.path.relpath(os.path.join(root, name), tmp))
        if found != allowed:
            fail("unexpected package contents: " + ", ".join(sorted(found ^ allowed)))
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
            for rel in sorted(allowed):
                z.write(os.path.join(OUT, rel), rel)
        os.chmod(ztmp, 0o644)
        os.replace(ztmp, ZIP)

    print(json.dumps({
        "output": OUT,
        "zip": ZIP if made_zip else None,
        "files": sorted(allowed),
        "latest_news_date": latest["date"],
        "news_days": [rec["date"] for rec in records],
        "for_date": data.get("for_date"),
        "generated_at": data.get("generated_at"),
        "today": len(data["today"]),
        "future": len(data["future"]),
        "institutions": len(data["institutions"]),
        "robots_meta_in_package": any(
            "noindex" in open(os.path.join(OUT, name), encoding="utf-8").read()
            for name in ["index.html", "news.html"] + day_names
        ),
        "published": False,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
