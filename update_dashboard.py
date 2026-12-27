#!/usr/bin/env python3
"""Update the local Hong Kong culture dashboard from DATA.GOV.HK open data.

Downloads LCSD cultural programmes (events, dates, venues) and the URBTIX daily
event batch, keeps programmes that are on today or start later (Hong Kong date),
removes duplicates across the two sources, and rewrites data/dashboard-data.js.

If a download fails, the last successful copy in data/last-good/ is used and the
page shows that data date. Nothing is published and no schedule is installed.
"""
import datetime as dt
import html
import json
import os
import re
import shutil
import sys
import tempfile
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
LAST_GOOD = os.path.join(DATA, "last-good")
HK = ZoneInfo("Asia/Hong_Kong")

LCSD = {
    "events": "https://www.lcsd.gov.hk/datagovhk/event/events.xml",
    "eventDates": "https://www.lcsd.gov.hk/datagovhk/event/eventDates.xml",
    "venues": "https://www.lcsd.gov.hk/datagovhk/event/venues.xml",
}
URBTIX = "https://fs-open-1304240968.cos.ap-hongkong.myqcloud.com/prod/gprd/URBTIX_eventBatch_{d}.xml"

# LCSD category codes, from the dataset's data dictionary.
CAT1 = {
    "inc1": "康樂及體育活動",
    "inc3": "社區綠化活動",
    "inc4": "表演藝術及電影",
    "inc6": "文物及博物館活動",
    "inc7": "香港公共圖書館推廣活動",
    "inc9": "全港性節慶及免費文娛節目",
}
CAT2 = {
    "inc1sc1": "社區康樂體育活動", "inc1sc2": "體育推廣及大型活動", "inc1sc3": "其他",
    "inc4sc1": "音樂", "inc4sc10": "藝術節", "inc4sc11": "合家歡節目", "inc4sc12": "綜合表演",
    "inc4sc13": "觀眾拓展活動", "inc4sc14": "工作坊/課程", "inc4sc2": "中國戲曲", "inc4sc3": "舞蹈",
    "inc4sc4": "展覽", "inc4sc5": "電影", "inc4sc6": "戲劇", "inc4sc7": "跨媒體藝術",
    "inc4sc8": "其他", "inc4sc9": "流行音樂會",
    "inc6sc1": "展覽", "inc6sc2": "教育及推廣活動", "inc6sc3": "全天域電影", "inc6sc4": "天象節目",
    "inc6sc5": "其他", "inc6sc7": "公開比賽",
    "inc7sc1": "兒童節目", "inc7sc2": "讀者教育活動", "inc7sc3": "展覽", "inc7sc4": "閱讀活動",
    "inc7sc5": "專題講座 / 工作坊", "inc7sc6": "文學活動", "inc7sc8": "其他",
    "inc9sc1": "全港性節慶", "inc9sc2": "定期免費娛樂節目", "inc9sc3": "其他",
}
EXHIBITION_CODES = {"inc4sc4", "inc6sc1", "inc7sc3"}

# English category labels from the LCSD data dictionary, and from URBTIX English category fields.
CAT1_EN = {
    "inc1": "Recreation & Sports Activities",
    "inc3": "Community Greening Activities",
    "inc4": "Cultural Presentations and Film",
    "inc6": "Heritage & Museums Programme",
    "inc7": "Hong Kong Public Libraries Extension Activity",
    "inc9": "Territory-wide & Free Entertainment Programme",
}
CAT2_EN = {
    "inc1sc1": "Community Recreation & Sports Programme", "inc1sc2": "Sports Promotion & Major Events", "inc1sc3": "Others",
    "inc4sc1": "Music", "inc4sc10": "Festivals", "inc4sc11": "Family Entertainment", "inc4sc12": "Variety Shows",
    "inc4sc13": "Audience Building Activities", "inc4sc14": "Workshop / Course", "inc4sc2": "Chinese Opera", "inc4sc3": "Dance",
    "inc4sc4": "Exhibition", "inc4sc5": "Film", "inc4sc6": "Theatre", "inc4sc7": "Multi-Arts",
    "inc4sc8": "Others", "inc4sc9": "Pop Concerts",
    "inc6sc1": "Exhibition", "inc6sc2": "Education & Extension Activity", "inc6sc3": "Omnimax Show", "inc6sc4": "Sky Show",
    "inc6sc5": "Others", "inc6sc7": "Open Competition",
    "inc7sc1": "Children Programmes", "inc7sc2": "User Education", "inc7sc3": "Exhibitions", "inc7sc4": "Reading Activities",
    "inc7sc5": "Subject Talks / Workshops", "inc7sc6": "Literary Activities", "inc7sc8": "Others",
    "inc9sc1": "Territory-wide Carnivals", "inc9sc2": "Free Entertainment Programme", "inc9sc3": "Others",
}

# Cultural institutions: name and official site or official programme page only.
INSTITUTIONS = [
    {"name": "非遺辦事處", "name_en": "Intangible Cultural Heritage Office", "full": "非物質文化遺產辦事處", "url": "https://www.icho.hk/tc/web/icho/public_programme.html", "label": "官方節目頁面"},
    {"name": "博物館", "name_en": "LCSD Museums", "full": "康文署博物館", "url": "https://www.museums.gov.hk/tc/web/portal/what-s-on.html", "label": "官方節目頁面"},
    {"name": "西九", "name_en": "West Kowloon Cultural District", "full": "西九文化區", "url": "https://www.westk.hk/tc/whats-on", "label": "官方節目頁面"},
    {"name": "大館", "name_en": "Tai Kwun", "full": "大館", "url": "https://www.taikwun.hk/zh/whats-on", "label": "官方節目頁面"},
    {"name": "PMQ 元創方", "name_en": "PMQ", "full": "PMQ 元創方", "url": "https://www.pmq.org.hk/happenings/current-upcoming/", "label": "官方節目頁面"},
    {"name": "南豐紗廠", "name_en": "The Mills", "full": "南豐紗廠 The Mills", "url": "https://www.themills.com.hk/event/", "label": "官方節目頁面"},
    {"name": "賽馬會創意藝術中心", "name_en": "Jockey Club Creative Arts Centre", "full": "賽馬會創意藝術中心 JCCAC", "url": "https://www.jccac.org.hk/?a=group&id=c_1", "label": "官方節目頁面"},
    {"name": "香港藝術中心", "name_en": "Hong Kong Arts Centre", "full": "香港藝術中心", "url": "https://www.hkac.org.hk/tc/calendar/", "label": "官方節目頁面"},
    {"name": "藝穗會", "name_en": "The Fringe Club", "full": "藝穗會", "url": "https://www.hkfringeclub.com/zh", "label": "官方網站"},
    {"name": "饒宗頤文化館", "name_en": "Jao Tsung-I Academy", "full": "饒宗頤文化館", "url": "https://www.jtia.hk/exhibitionsandprogrammes", "label": "官方節目頁面"},
    {"name": "油街實現", "name_en": "Oi!", "full": "油街實現", "url": "https://www.apo.hk/tc/web/apo/oi_projects_and_programmes.html", "label": "官方節目頁面"},
    {"name": "亞洲協會香港中心", "name_en": "Asia Society Hong Kong Center", "full": "亞洲協會香港中心", "url": "https://asiasociety.org/hong-kong/events", "label": "官方節目頁面"},
    {"name": "啟德體育園", "name_en": "Kai Tak Sports Park", "full": "啟德體育園", "url": "https://www.kaitaksportspark.com.hk/tc/events-tickets", "label": "官方節目頁面"},
    {"name": "香港會議展覽中心", "name_en": "Hong Kong Convention and Exhibition Centre", "full": "香港會議展覽中心", "url": "https://www.hkcec.com/zh/event-calendar", "label": "官方節目頁面"},
]


def log(msg):
    print(msg, flush=True)


def fetch(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (hk-culture-dashboard local test)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status} for {url}")
        return r.read()


def valid_xml(blob, root_tag):
    try:
        root = ET.fromstring(blob)
    except ET.ParseError:
        return False
    return root.tag == root_tag


def save_atomic(path, blob):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d)
    with os.fdopen(fd, "wb") as f:
        f.write(blob)
    os.replace(tmp, path)


def get_lcsd(status):
    files = {}
    fresh = True
    try:
        for key, url in LCSD.items():
            blob = fetch(url)
            tag = {"events": "events", "eventDates": "event_dates", "venues": "venues"}[key]
            if not valid_xml(blob, tag):
                raise RuntimeError(f"LCSD {key} is not the expected XML")
            files[key] = blob
    except Exception as e:  # network or content problem
        fresh = False
        status["warnings"].append(f"康文署開放數據下載失敗（{e}），改用上次成功下載的副本。")
        files = {}
        for key in LCSD:
            p = os.path.join(LAST_GOOD, f"lcsd_{key}.xml")
            if not os.path.exists(p):
                raise SystemExit(f"LCSD download failed and no last-good copy: {e}")
            files[key] = open(p, "rb").read()
    if fresh:
        for key, blob in files.items():
            save_atomic(os.path.join(LAST_GOOD, f"lcsd_{key}.xml"), blob)
        status["lcsd_fresh"] = True
    else:
        status["lcsd_fresh"] = False
        meta = read_meta()
        status["lcsd_saved_at"] = meta.get("lcsd_saved_at")
    return files


def get_urbtix(today, status):
    for delta in (0, 1):
        d = (today - dt.timedelta(days=delta)).strftime("%Y%m%d")
        try:
            blob = fetch(URBTIX.format(d=d))
            if not valid_xml(blob, "BATCH"):
                raise RuntimeError("not URBTIX XML")
            save_atomic(os.path.join(LAST_GOOD, "urbtix.xml"), blob)
            status["urbtix_fresh"] = True
            status["urbtix_file_date"] = d
            return blob
        except Exception as e:
            status["warnings"].append(f"城市售票網 {d} 檔案未能下載（{e}）。")
    p = os.path.join(LAST_GOOD, "urbtix.xml")
    if not os.path.exists(p):
        raise SystemExit("URBTIX download failed and no last-good copy")
    status["warnings"].append("城市售票網改用上次成功下載的副本。")
    status["urbtix_fresh"] = False
    return open(p, "rb").read()


def read_meta():
    p = os.path.join(LAST_GOOD, "meta.json")
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))
    return {}


def txt(el, path=None):
    if el is None:
        return ""
    v = el.findtext(path) if path else el.text
    return html.unescape((v or "").strip())


def clean_url(u):
    u = (u or "").strip()
    if not u:
        return ""
    if not re.match(r"^https?://", u, re.I):
        if re.match(r"^(www\.|[a-z0-9-]+\.[a-z]{2,})", u, re.I):
            u = "https://" + u
        else:
            return ""
    p = urlparse(u)
    if not p.netloc:
        return ""
    return u


def is_homepage(u):
    p = urlparse(u)
    return p.path in ("", "/") and not p.query


def fmt_date(s):
    return f"{int(s[6:8])}/{int(s[4:6])}/{s[0:4]}"


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    return re.sub(r"[\W_]+", "", s)


PREFIXES = [
    "香港文化中心場地伙伴計劃", "香港大會堂場地伙伴計劃", "荃灣大會堂場地伙伴計劃", "沙田大會堂場地伙伴計劃",
    "屯門大會堂場地伙伴計劃", "牛池灣文娛中心場地伙伴計劃", "上環文娛中心場地伙伴計劃", "油麻地戲院場地伙伴計劃",
    "第五十五屆香港藝術節", "香港管弦樂團", "香港中樂團", "香港芭蕾舞團", "hkaf",
]


def core(s):
    s = norm(s)
    s = s.replace("夥伴", "伙伴")
    changed = True
    while changed:
        changed = False
        for p in PREFIXES:
            p = norm(p)
            if s.startswith(p) and len(s) > len(p) + 2:
                s = s[len(p):]
                changed = True
    s = s.replace("加場", "")
    # venue-partner labels also appear at the end of URBTIX titles
    s = re.sub(r"(?:香港文化中心|香港大會堂|荃灣大會堂|沙田大會堂|屯門大會堂|牛池灣文娛中心|上環文娛中心|油麻地戲院|西灣河文娛中心|元朗劇院|北區大會堂|大埔文娛中心)場地伙伴計劃", "", s)
    return s


def venue_key(v):
    v = norm(v)
    v = re.sub(r"\(.*?\)|（.*?）", "", v)
    return v


def quoted(s):
    s = unicodedata.normalize("NFKC", s or "")
    m = re.findall(r"《([^》]+)》", s)
    return norm(m[0]) if len(m) == 1 else ""


GENERIC_EN = {"cantonese opera", "concert", "recital", "performance", "exhibition", "chinese opera", "dance", "theatre", "music"}


def generic_en(s):
    return norm(s) in {norm(x) for x in GENERIC_EN} or len(norm(s)) < 8


def title_match(a, b):
    """Return a score if two titles clearly refer to the same programme, else None."""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return None
    if na == nb:
        return 1.0
    ca, cb = core(a), core(b)
    if ca and ca == cb:
        return 0.99
    short, long_ = (ca, cb) if len(ca) <= len(cb) else (cb, ca)
    if len(short) >= 4 and short in long_ and len(short) / len(long_) >= 0.38:
        extra = long_.replace(short, "", 1)
        # A workshop attached to a show is a different programme.
        if ("工作坊" in extra) != ("工作坊" in short) and "工作坊" in extra:
            return None
        return 0.9
    # Same distinctive quoted title, same dates and venue checked by the caller.
    qa, qb = quoted(a), quoted(b)
    if qa and qa == qb and len(qa) >= 2:
        return 0.9
    r = SequenceMatcher(None, ca, cb).ratio()
    if r >= 0.8 and ("工作坊" in ca) == ("工作坊" in cb):
        return r
    return None


def dates_match(a, b):
    """Date ranges overlap and at least one endpoint agrees, or one range contains the other."""
    if a["end"] < b["start"] or b["end"] < a["start"]:
        return False
    if a["start"] == b["start"] or a["end"] == b["end"]:
        return True
    if a["start"] <= b["start"] and b["end"] <= a["end"]:
        return True
    if b["start"] <= a["start"] and a["end"] <= b["end"]:
        return True
    return False


def parse_lcsd(files, today_s, stats):
    events = ET.fromstring(files["events"]).findall("event")
    dates = {}
    for d in ET.fromstring(files["eventDates"]).findall("event"):
        dates[d.get("id")] = sorted((x.text or "").strip() for x in d.findall("indate"))
    venues = {v.get("id"): txt(v, "venuec") or txt(v, "venuee") for v in ET.fromstring(files["venues"]).findall("venue")}
    venues_en = {v.get("id"): re.sub(r"\s+", " ", txt(v, "venuee")).strip() for v in ET.fromstring(files["venues"]).findall("venue")}
    items = []
    for e in events:
        i = e.get("id")
        ds = dates.get(i, [])
        real = [x for x in ds if x.isdigit() and len(x) == 8 and not x.startswith("2099")]
        if not real:
            stats["lcsd_placeholder_dropped"] += 1
            stats["placeholders"].append({"id": i, "title": txt(e, "titlec"), "dates": ds, "predate": txt(e, "predateC")})
            continue
        start, end = real[0], real[-1]
        if end < today_s:
            stats["lcsd_ended_dropped"] += 1
            continue
        cat2 = (txt(e, "cat2") or "").lower()
        cat1 = (txt(e, "cat1") or "").lower()
        detail = clean_url(txt(e, "urlc"))
        ticket = clean_url(txt(e, "tagenturlc"))
        url, url_kind = "", ""
        if detail:
            url, url_kind = detail, "詳情"
        elif ticket and not is_homepage(ticket):
            url, url_kind = ticket, "購票"
        elif ticket:
            stats["lcsd_homepage_only_not_linked"] += 1
        predate = re.sub(r"\s+", " ", txt(e, "predateC")).strip()
        predate_en = re.sub(r"\s+", " ", txt(e, "predateE")).strip()
        items.append({
            "id": "lcsd-" + i,
            "source": "康文署",
            "sources": ["康文署"],
            "title": txt(e, "titlec") or txt(e, "titlee"),
            "title_en": txt(e, "titlee"),
            "start": start,
            "end": end,
            "date_text": predate or (fmt_date(start) if start == end else f"{fmt_date(start)} - {fmt_date(end)}"),
            "venue": venues.get(txt(e, "venueid"), ""),
            "venue_en": venues_en.get(txt(e, "venueid"), ""),
            "category": CAT2.get(cat2, ""),
            "category_group": CAT1.get(cat1, ""),
            "category_en": CAT2_EN.get(cat2, ""),
            "category_group_en": CAT1_EN.get(cat1, ""),
            "date_text_en": predate_en or (fmt_date(start) if start == end else f"{fmt_date(start)} - {fmt_date(end)}"),
            "exhibition": cat2 in EXHIBITION_CODES,
            "url": url,
            "url_kind": url_kind,
            "session_today": today_s in real,
        })
    stats["lcsd_total"] = len(events)
    return items


def parse_urbtix(blob, today_s, stats):
    root = ET.fromstring(blob)
    stats["urbtix_send_date"] = txt(root, "SEND_DATE")
    items = []
    for e in root.findall(".//EVENT"):
        start, end = txt(e, "ST_DATE"), txt(e, "ED_DATE")
        if not (start.isdigit() and end.isdigit()):
            stats["urbtix_bad_dates"] += 1
            continue
        if end < today_s:
            stats["urbtix_ended_dropped"] += 1
            continue
        main_en = txt(e, "CATEGORY/MAIN_CAT/EG")
        sub_en = txt(e, "CATEGORY/SUB_CAT/EG")
        sub_tc = txt(e, "CATEGORY/SUB_CAT/TC")
        main_tc = txt(e, "CATEGORY/MAIN_CAT/TC")
        title = txt(e, "EVENT_TC") or txt(e, "EVENT_EG")
        if sub_en.lower() == "sports" or main_en.lower() == "sports" or sub_tc == "體育節目":
            stats["urbtix_sports_excluded"].append({"title": title, "start": start, "end": end, "category": f"{main_tc}/{sub_tc}"})
            continue
        venue = txt(e, "LOCATION/VENUE_TC")
        if venue == "-":
            venue = ""
        venue_en = re.sub(r"\s+", " ", txt(e, "LOCATION/VENUE_EG")).strip()
        if venue_en == "-":
            venue_en = ""
        url = clean_url(txt(e, "REFERENCE_LINK"))
        cat = main_tc if (not sub_tc or sub_tc == main_tc) else f"{main_tc} · {sub_tc}"
        cat_en = main_en if (not sub_en or sub_en == main_en) else f"{main_en} · {sub_en}"
        items.append({
            "id": "urbtix-" + txt(e, "EVENT_CODE"),
            "source": "城市售票網",
            "sources": ["城市售票網"],
            "title": title,
            "title_en": txt(e, "EVENT_EG"),
            "start": start,
            "end": end,
            "date_text": fmt_date(start) if start == end else f"{fmt_date(start)} - {fmt_date(end)}",
            "venue": venue,
            "venue_en": venue_en,
            "category": cat,
            "category_group": main_tc,
            "category_en": cat_en,
            "category_group_en": main_en,
            "date_text_en": fmt_date(start) if start == end else f"{fmt_date(start)} - {fmt_date(end)}",
            "exhibition": "exhibition" in main_en.lower() or main_tc == "展覽",
            "url": url,
            "url_kind": "購票" if url else "",
            "session_today": None,
        })
    stats["urbtix_total"] = len(root.findall(".//EVENT"))
    return items


SPORT_TITLE = re.compile(r"羽毛球錦標賽|籃球賽|足球賽|排球賽|游泳比賽|田徑|馬拉松")


def dedupe(lcsd, urb, stats):
    pairs = []
    for ui, u in enumerate(urb):
        cands = []
        for li, l in enumerate(lcsd):
            if not dates_match(l, u):
                continue
            s = title_match(l["title"], u["title"])
            if s is None and l["title_en"] and u["title_en"] and generic_en(l["title_en"]) is False and generic_en(u["title_en"]) is False:
                s = title_match(l["title_en"], u["title_en"])
            if s is None:
                continue
            lv, uv = venue_key(l["venue"]), venue_key(u["venue"])
            # Different venue wording is allowed only when the titles are essentially identical.
            if lv and uv and not (lv in uv or uv in lv) and s < 0.99:
                continue
            # A workshop tied to a show is a separate programme.
            if ("工作坊" in u["title"]) != ("工作坊" in l["title"]):
                continue
            cands.append((s, li))
        if len(cands) == 1:
            pairs.append((cands[0][0], cands[0][1], ui))
        elif len(cands) > 1:
            cands.sort(reverse=True)
            if cands[0][0] > cands[1][0]:
                pairs.append((cands[0][0], cands[0][1], ui))
            else:
                stats["dedupe_ambiguous"].append({"urbtix": u["title"], "candidates": [lcsd[li]["title"] for _, li in cands]})
    # one LCSD record matched by several URBTIX records: accept only if exactly one
    # candidate is clearly the same listing (near-identical title, not an added show or workshop)
    by_l = {}
    for s, li, ui in pairs:
        by_l.setdefault(li, []).append((s, ui))
    drop_u, merged = set(), []
    used_l = set()
    for li, lst in by_l.items():
        if len(lst) > 1:
            strong = [(s, ui) for s, ui in lst if s >= 0.99 and "加場" not in urb[ui]["title"] and "工作坊" not in urb[ui]["title"]]
            if len(strong) == 1:
                lst = strong
            else:
                stats["dedupe_ambiguous"].append({"lcsd": lcsd[li]["title"], "urbtix_matches": [urb[ui]["title"] for _, ui in lst]})
                continue
        s, ui = lst[0]
        l, u = lcsd[li], urb[ui]
        if l["url"] or not u["url"]:
            keep, other = l, u
        else:
            keep, other = u, l
        keep = dict(keep)
        keep["sources"] = ["康文署", "城市售票網"]
        keep["exhibition"] = l["exhibition"] or u["exhibition"]
        if not keep["venue"]:
            keep["venue"] = other["venue"]
            if not keep.get("venue_en"):
                keep["venue_en"] = other.get("venue_en", "")
        used_l.add(li)
        drop_u.add(ui)
        merged.append(keep)
        stats["dedupe_pairs"].append({
            "kept": keep["source"], "lcsd": l["title"], "urbtix": u["title"],
            "lcsd_dates": [l["start"], l["end"]], "urbtix_dates": [u["start"], u["end"]],
            "score": round(s, 2),
        })
    out = [l for li, l in enumerate(lcsd) if li not in used_l] + merged + [u for ui, u in enumerate(urb) if ui not in drop_u]
    return out


# Display groups, based on the source category fields, plus a title rule for workshops and classes.
SUBJECTS = ["表演藝術", "展覽", "電影", "工作坊", "文化", "其他"]
PERFORMING_GROUPS = {"音樂", "中國戲曲", "舞蹈", "戲劇", "流行音樂會", "藝術節", "跨媒體藝術"}
PERFORMING_LCSD = {"音樂", "中國戲曲", "舞蹈", "戲劇", "流行音樂會", "綜合表演", "藝術節", "跨媒體藝術", "合家歡節目", "其他"}
FILM = {"電影", "全天域電影", "天象節目"}
WORKSHOP = {"工作坊/課程", "專題講座 / 工作坊"}


# Title words that clearly mean a workshop, training class or course.
WORKSHOP_TITLE_WORDS = ("工作坊", "訓練班", "訓練課程", "研習班", "興趣班", "培訓班", "大師班", "課程", "教授")
# "班" used as a class name, e.g. 舞蹈班, 口琴專題班：低音口琴班, 長者班 (1). Not 唱家班, which is a troupe.
CLASS_BAN = re.compile(r"(?<!唱家)班(?=$|[\s：:，,、/╱（）()．.·\-—])")
# "課" as a class, e.g. 肚皮舞演出課. 課程 is covered above.
CLASS_KE = re.compile(r"(?<!唱家)課(?!程)(?=$|[\s：:，,、/╱（）()．.·\-—])")
EXHIBITION_TITLE = re.compile(r"作品展|展覽|展出")


def title_is_workshop_or_class(title):
    t = (title or "").strip()
    if not t:
        return False
    if any(w in t for w in WORKSHOP_TITLE_WORDS):
        return True
    return bool(CLASS_BAN.search(t) or CLASS_KE.search(t))


def subject_of(it):
    base = subject_from_category(it)
    # Exhibitions stay in 展覽, including exhibitions of workshop works.
    if base == "展覽":
        return base
    title = it.get("title") or ""
    if base in ("表演藝術", "文化") and title_is_workshop_or_class(title) and not EXHIBITION_TITLE.search(title):
        return "工作坊"
    return base


def subject_from_category(it):
    group = it.get("category_group") or ""
    cat = it.get("category") or ""
    sub = cat.split(" · ", 1)[0]
    if it.get("exhibition") or cat == "展覽" or group == "展覽":
        return "展覽"
    if cat in WORKSHOP:
        return "工作坊"
    if group in FILM or cat in FILM or sub in FILM:
        return "電影"
    if group in PERFORMING_GROUPS:
        return "表演藝術"
    if group == "表演藝術及電影" and cat in PERFORMING_LCSD:
        return "表演藝術"
    if group in ("香港公共圖書館推廣活動", "全港性節慶及免費文娛節目"):
        return "文化"
    return "其他"


def section_of(it, today_s):
    if it["end"] < today_s:
        return None
    if it["start"] <= today_s:
        return "today"
    return "future"


def main():
    os.makedirs(LAST_GOOD, exist_ok=True)
    now = dt.datetime.now(HK)
    today = now.date()
    if len(sys.argv) > 2 and sys.argv[1] == "--today":
        today = dt.date.fromisoformat(sys.argv[2])
    today_s = today.strftime("%Y%m%d")
    status = {"warnings": []}
    meta = read_meta()

    lcsd_files = get_lcsd(status)
    urb_blob = get_urbtix(today, status)
    if status.get("lcsd_fresh"):
        meta["lcsd_saved_at"] = now.isoformat(timespec="minutes")
    if status.get("urbtix_fresh"):
        meta["urbtix_saved_at"] = now.isoformat(timespec="minutes")
    save_atomic(os.path.join(LAST_GOOD, "meta.json"), json.dumps(meta, ensure_ascii=False, indent=1).encode())

    stats = {
        "lcsd_placeholder_dropped": 0, "placeholders": [], "lcsd_ended_dropped": 0,
        "urbtix_ended_dropped": 0, "urbtix_bad_dates": 0, "urbtix_sports_excluded": [],
        "lcsd_homepage_only_not_linked": 0, "dedupe_pairs": [], "dedupe_ambiguous": [],
    }
    lcsd = parse_lcsd(lcsd_files, today_s, stats)
    urb = parse_urbtix(urb_blob, today_s, stats)

    # Obvious sports competitions that are also listed in the LCSD cultural data.
    sports_lcsd = [x for x in lcsd if SPORT_TITLE.search(x["title"])]
    stats["lcsd_sports_excluded"] = [{"title": x["title"], "start": x["start"], "end": x["end"]} for x in sports_lcsd]
    lcsd = [x for x in lcsd if not SPORT_TITLE.search(x["title"])]

    items = dedupe(lcsd, urb, stats)
    today_items, future_items = [], []
    for it in items:
        sec = section_of(it, today_s)
        it["section"] = sec
        it["subject"] = subject_of(it)
        if sec == "today":
            today_items.append(it)
        elif sec == "future":
            future_items.append(it)
    key = lambda x: (x["start"], x["venue"], x["title"])
    today_items.sort(key=key)
    future_items.sort(key=key)

    send = stats.get("urbtix_send_date") or ""
    data_dates = {
        "lcsd": (meta.get("lcsd_saved_at") or "")[:10],
        "urbtix": f"{send[0:4]}-{send[4:6]}-{send[6:8]}" if len(send) == 8 else (meta.get("urbtix_saved_at") or "")[:10],
    }
    subject_counts = {}
    for sec, lst in (("today", today_items), ("future", future_items)):
        subject_counts[sec] = {name: sum(1 for x in lst if x["subject"] == name) for name in SUBJECTS}
    payload = {
        "subjects": SUBJECTS,
        "subject_counts": subject_counts,
        "generated_at": now.isoformat(timespec="minutes"),
        "for_date": today.isoformat(),
        "data_dates": data_dates,
        "fresh": {"lcsd": status.get("lcsd_fresh", False), "urbtix": status.get("urbtix_fresh", False)},
        "warnings": status["warnings"],
        "today": today_items,
        "future": future_items,
        "institutions": INSTITUTIONS,
        "counts": {
            "today": len(today_items),
            "future": len(future_items),
            "with_link": sum(1 for x in today_items + future_items if x["url"]),
            "today_with_link": sum(1 for x in today_items if x["url"]),
            "future_with_link": sum(1 for x in future_items if x["url"]),
            "deduplicated": len(stats["dedupe_pairs"]),
            "urbtix_sports_excluded": len(stats["urbtix_sports_excluded"]),
            "lcsd_sports_excluded": len(stats["lcsd_sports_excluded"]),
        },
    }
    js = "window.DASHBOARD_DATA = " + json.dumps(payload, ensure_ascii=False, indent=1) + ";\n"
    save_atomic(os.path.join(DATA, "dashboard-data.js"), js.encode("utf-8"))
    report = {"status": status, "stats": stats, "counts": payload["counts"], "data_dates": data_dates, "for_date": today.isoformat()}
    save_atomic(os.path.join(DATA, "last-update-report.json"), json.dumps(report, ensure_ascii=False, indent=1).encode())
    log(json.dumps({"counts": payload["counts"], "warnings": status["warnings"], "data_dates": data_dates,
                    "placeholders": stats["lcsd_placeholder_dropped"], "lcsd_ended": stats["lcsd_ended_dropped"],
                    "urbtix_ended": stats["urbtix_ended_dropped"], "ambiguous": len(stats["dedupe_ambiguous"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
