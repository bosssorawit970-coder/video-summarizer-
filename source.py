"""
อ่านเนื้อหาจากลิงก์โพสต์/ข่าว (Reddit, เว็บข่าว, บล็อก …) เพื่อให้ AI แปลเป็นไทยแล้วทำเป็นคลิป
  • Reddit → ใช้ .json ของโพสต์ (หัวข้อ + เนื้อหา + คอมเมนต์ยอดนิยม)
  • เว็บทั่วไป → trafilatura (ถ้าติดตั้ง) → ดึงจาก <p> เอง → ตัวอ่านหน้าเว็บ r.jina.ai (สำรอง)
"""
from __future__ import annotations

import html as htmllib
import json
import re
import urllib.error
import urllib.parse
import urllib.request

BROWSER_UA = ("Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/126.0 Mobile Safari/537.36")
REDDIT_UA = "sarupclip/1.0 (personal short-video maker; reads public posts)"
MAX_TEXT = 7000


_HOSTS = r"(?:youtube\.com|youtu\.be|tiktok\.com|facebook\.com|fb\.watch|instagram\.com|vimeo\.com|dailymotion\.com|bilibili\.com|x\.com|twitter\.com|twitch\.tv)"


def unglue(text: str) -> str:
    """🔗 ลิงก์ที่วางติดกัน (มือถือวางลิงก์ที่ 2 ต่อท้ายลิงก์แรกเลย) → คนละบรรทัด · ลิงก์คลิปที่ไม่มี https:// นำหน้า → เติมให้
    ลิงก์ที่มีลิงก์อื่นอยู่ข้างในจริงๆ (…?url=https://… · web.archive.org/…/https://…) ไม่ตัด"""
    t = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", str(text or ""))
    t = re.sub(r"(?<![\w/.:@=&?%-])((?:www\.|m\.|vt\.|vm\.)?" + _HOSTS + r"/[\w@?-])", r"https://\1", t, flags=re.I)
    out, last = [], 0
    for m in re.finditer(r"(?<=\S)https?://", t, re.I):
        w = re.search(r"\S*$", t[last:m.start()])[0]
        if t[m.start() - 1] == "=" or re.search(r"https?://web\.archive\.org/", w, re.I):
            continue
        out.append(t[last:m.start()])
        last = m.start()
    return "\n".join(out + [t[last:]])


def links(text: str, n: int = 5) -> list[str]:
    """ลิงก์ทั้งหมดในข้อความ (ตัดวงเล็บ/จุลภาคท้ายลิงก์ · ลิงก์คลิปตัดคำไทยที่ติดท้าย · ไม่เอาซ้ำ)"""
    got = []
    for u in re.findall(r"https?://[^\s<>\"']+", unglue(text), re.I):
        u = u.rstrip(").,];")
        if re.match(r"https?://(?:[\w-]+\.)*" + _HOSTS + "/", u, re.I):
            u = re.sub(r"[\u0e00-\u0e7f].*$", "", u)
        if len(u) > 10 and u not in got:
            got.append(u)
    return got[:n]


def find_url(text: str) -> str:
    return (links(text, 1) or [""])[0]


def _get(url: str, ua: str = BROWSER_UA, accept: str = "text/html,application/json;q=0.9,*/*;q=0.8",
         limit: int = 4 * 1024 * 1024) -> tuple[str, str]:
    """คืน (เนื้อหา, ลิงก์สุดท้ายหลัง redirect)"""
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": accept,
                                               "Accept-Language": "en-US,en;q=0.9,th;q=0.8"})
    with urllib.request.urlopen(req, timeout=25) as r:
        raw = r.read(limit)
        final = r.geturl()
        charset = r.headers.get_content_charset() or ""
    if not charset:
        m = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:4000], re.I)
        charset = m.group(1).decode() if m else "utf-8"
    return raw.decode(charset, "replace"), final


def _clean(t: str) -> str:
    t = htmllib.unescape(t or "")
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", t)  # ลิงก์ markdown → ข้อความ
    t = re.sub(r"[ \t ]+", " ", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


# ───────────────────────── Reddit ─────────────────────────

def _is_reddit(url: str) -> bool:
    host = urllib.parse.urlparse(url).netloc.lower()
    return host.endswith("reddit.com") or host.endswith("redd.it")


def _reddit(url: str) -> dict:
    if "/s/" in url or urllib.parse.urlparse(url).netloc.lower().endswith("redd.it"):
        try:  # ลิงก์แชร์แบบสั้น → หาลิงก์จริงก่อน
            _, url = _get(url)
        except Exception:
            pass
    p = urllib.parse.urlparse(url)
    path = p.path.rstrip("/")
    last = None
    for host in ("www.reddit.com", "old.reddit.com", "api.reddit.com"):
        try:
            raw, _ = _get(f"https://{host}{path}.json?raw_json=1&limit=12&sort=top", REDDIT_UA, "application/json")
            data = json.loads(raw)
            break
        except Exception as e:
            last = e
    else:
        raise RuntimeError(f"Reddit ไม่ยอมให้อ่าน ({last})")
    post = data[0]["data"]["children"][0]["data"]
    title = _clean(post.get("title", ""))
    body = _clean(post.get("selftext", ""))
    sub = post.get("subreddit_name_prefixed") or ("r/" + post.get("subreddit", ""))
    link = post.get("url_overridden_by_dest") or ""
    extra = ""
    if not body and link and not _is_reddit(link) and not re.search(r"\.(jpe?g|png|gif|gifv|mp4|webp)$|i\.redd\.it|v\.redd\.it|imgur",
                                                                     link, re.I):
        try:  # โพสต์ที่แชร์ลิงก์ข่าว → อ่านข่าวต้นทางด้วย
            extra = _web(link)["text"]
        except Exception:
            pass
    comments = []
    for c in (data[1]["data"]["children"] if len(data) > 1 else []):
        d = c.get("data") or {}
        txt = _clean(d.get("body", ""))
        if c.get("kind") == "t1" and txt and txt not in ("[deleted]", "[removed]") and not d.get("stickied"):
            comments.append((int(d.get("score") or 0), txt[:500]))
    comments.sort(key=lambda x: -x[0])
    parts = [f"หัวข้อโพสต์: {title}"]
    if body:
        parts.append(f"เนื้อหาโพสต์:\n{body}")
    if extra:
        parts.append(f"เนื้อหาข่าวที่โพสต์แชร์มา:\n{extra[:4000]}")
    if comments:
        parts.append("คอมเมนต์ยอดนิยม:\n" + "\n".join(f"- ({s} คะแนน) {t}" for s, t in comments[:5]))
    return {"title": title, "text": "\n\n".join(parts)[:MAX_TEXT], "site": f"Reddit {sub}".strip(),
            "url": f"https://www.reddit.com{path}"}


# ───────────────────────── เว็บทั่วไป ─────────────────────────

def _meta(page: str, *names: str) -> str:
    for n in names:
        m = re.search(rf"<meta[^>]+(?:property|name)=[\"']{re.escape(n)}[\"'][^>]*content=[\"']([^\"']+)", page, re.I) or \
            re.search(rf"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]*(?:property|name)=[\"']{re.escape(n)}[\"']", page, re.I)
        if m:
            return _clean(m.group(1))
    return ""


def _paragraphs(page: str) -> str:
    """ดึงย่อหน้าเนื้อหาเอง (ไม่มี trafilatura): ตัดเมนู/สคริปต์ แล้วเก็บ <h1-3> <p> <li> ที่ยาวพอ"""
    page = re.sub(r"(?is)<(script|style|noscript|nav|footer|header|aside|form|svg)[^>]*>.*?</\1>", " ", page)
    body = re.search(r"(?is)<article[^>]*>(.*?)</article>", page)
    page = body.group(1) if body and len(body.group(1)) > 1500 else page
    out = []
    for tag, inner in re.findall(r"(?is)<(h[1-3]|p|li)[^>]*>(.*?)</\1>", page):
        t = _clean(re.sub(r"(?s)<[^>]+>", " ", inner))
        if (tag == "p" and len(t) >= 40) or (tag != "p" and 15 <= len(t) <= 200 and tag != "li") or \
                (tag == "li" and len(t) >= 60):
            if t not in out:
                out.append(t)
    return "\n\n".join(out)


def _jina(url: str) -> str:
    """ตัวอ่านหน้าเว็บสำรอง (เว็บที่ต้องรัน JavaScript / กันบอท)"""
    raw, _ = _get("https://r.jina.ai/" + url, BROWSER_UA, "text/plain")
    raw = re.sub(r"(?m)^(Title|URL Source|Published Time|Markdown Content):.*$", "", raw)
    raw = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", raw)  # รูป
    return _clean(raw)


def _web(url: str) -> dict:
    page, final = _get(url)
    title = _meta(page, "og:title", "twitter:title") or _clean(
        re.sub(r"(?s)<[^>]+>", "", (re.search(r"(?is)<title[^>]*>(.*?)</title>", page) or [None, ""])[1]))
    site = _meta(page, "og:site_name") or urllib.parse.urlparse(final).netloc.replace("www.", "")
    text = ""
    try:
        import trafilatura
        text = trafilatura.extract(page, include_comments=False, include_tables=False, favor_precision=True) or ""
    except Exception:
        pass
    if len(text) < 300:
        text = _paragraphs(page) if len(_paragraphs(page)) > len(text) else text
    if len(text) < 300:
        try:
            text = _jina(url) or text
        except Exception:
            pass
    desc = _meta(page, "og:description", "description")
    if len(text) < 80 and desc:
        text = desc
    return {"title": title, "text": _clean(f"หัวข้อ: {title}\n\n{text}")[:MAX_TEXT], "site": site, "url": final}


def fetch_source(url: str) -> dict:
    """อ่านโพสต์/ข่าวจากลิงก์ คืน {"title", "text", "site", "url"}"""
    url = find_url(url) or url.strip()
    if not url.startswith("http"):
        raise RuntimeError("ลิงก์ไม่ถูกต้อง ต้องขึ้นต้นด้วย https://")
    try:
        src = _reddit(url) if _is_reddit(url) else _web(url)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 429):
            try:  # เว็บกันบอท → ลองตัวอ่านสำรอง
                text = _jina(url)
                if len(text) > 200:
                    return {"title": "", "text": text[:MAX_TEXT],
                            "site": urllib.parse.urlparse(url).netloc.replace("www.", ""), "url": url}
            except Exception:
                pass
            raise RuntimeError(f"เว็บนี้ไม่ยอมให้โปรแกรมอ่าน (HTTP {e.code}) — ลองคัดลอกเนื้อหามาวางเองแทน") from e
        raise RuntimeError(f"เปิดลิงก์ไม่ได้ (HTTP {e.code})") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"เปิดลิงก์ไม่ได้: {e.reason}") from e
    body = re.sub(r"^หัวข้อ(โพสต์)?: .*$", "", src["text"], flags=re.M).strip()
    if len(body) < 60:
        raise RuntimeError("อ่านเนื้อหาจากลิงก์นี้ไม่ได้ (อาจเป็นโพสต์รูป/วิดีโอล้วน หรือเว็บต้องล็อกอิน) — ลองคัดลอกข้อความมาวางเองแทน")
    return src


# ───────────────────────── 🔎 พิมพ์แค่หัวข้อ → ค้นข้อมูลจาก Wikipedia ─────────────────────────
WIKI_UA = "sarupclip/1.0 (personal Thai short-video maker; reads Wikipedia API)"
_CUT = re.compile(r"\n(ดูเพิ่ม|อ้างอิง|แหล่งข้อมูลอื่น|เชิงอรรถ|บรรณานุกรม|See also|References|External links|"
                  r"Notes|Further reading|Bibliography|Sources)\s*\n")


def _wiki(lang: str, **params) -> dict:
    q = urllib.parse.urlencode({"format": "json", "formatversion": 2, **params})
    raw, _ = _get(f"https://{lang}.wikipedia.org/w/api.php?{q}", ua=WIKI_UA, accept="application/json")
    return json.loads(raw)


def _wiki_article(lang: str, query: str, limit: int) -> dict | None:
    """ค้นหัวข้อ → บทความที่ตรงที่สุด (ข้อความล้วน ตัดส่วนอ้างอิงท้ายบท)"""
    hits = _wiki(lang, action="query", list="search", srsearch=query, srlimit=3).get("query", {}).get("search", [])
    for h in hits:
        pages = _wiki(lang, action="query", prop="extracts", explaintext=1, redirects=1,
                      titles=h["title"]).get("query", {}).get("pages", [])
        text = (pages[0].get("extract") or "") if pages else ""
        text = re.sub(r"^=+\s*(.*?)\s*=+\s*$", r"\1", text, flags=re.M)
        text = _CUT.split("\n" + text + "\n")[0]
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if len(text) > 300:
            title = pages[0].get("title") or h["title"]
            return {"title": title, "text": text[:limit], "lang": lang,
                    "url": f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))}
    return None


def research(topic: str, english_query=None, deep: bool = False) -> dict:
    """พิมพ์แค่หัวข้อ → รวมข้อมูลจาก Wikipedia ไทย (+ อังกฤษ ซึ่งมักละเอียดกว่า) ให้ AI เขียนบทจากข้อเท็จจริง
    english_query: ฟังก์ชันแปลหัวข้อเป็นคำค้นภาษาอังกฤษ (ไม่ใส่ = ค้นด้วยคำเดิม)
    คืน {"title", "text", "site", "url", "sources": [...]}"""
    topic = topic.strip()
    found = []
    try:
        th = _wiki_article("th", topic, 12000 if deep else 6000)
        if th:
            found.append(th)
    except Exception as e:
        print("ค้น Wikipedia ไทยไม่ได้:", e)
    try:
        q = topic
        if english_query and re.search(r"[฀-๿]", topic):
            q = english_query(topic) or topic
        en = _wiki_article("en", q, 16000 if deep else 7000)
        if en and not any(f["title"] == en["title"] for f in found):
            found.append(en)
        if deep and en:  # คลิปยาว: บทความที่เกี่ยวข้องเพิ่มอีก 2 เรื่อง (คน/เหตุการณ์/ทฤษฎีที่เกี่ยวกัน)
            hits = _wiki("en", action="query", list="search", srsearch=q, srlimit=6).get("query", {}).get("search", [])
            for h in hits:
                if len(found) >= 4:
                    break
                if any(f["title"] == h["title"] for f in found):
                    continue
                more = _wiki_article("en", h["title"], 5000)
                if more and not any(f["title"] == more["title"] for f in found):
                    found.append(more)
    except Exception as e:
        print("ค้น Wikipedia อังกฤษไม่ได้:", e)
    if not found:
        raise RuntimeError(f"หาข้อมูลเรื่อง \"{topic}\" ใน Wikipedia ไม่เจอ — ลองพิมพ์หัวข้อให้ชัดขึ้น (เช่น ชื่อเต็ม) "
                           "หรือวางเนื้อหา/ลิงก์ข่าวเองแทน")
    body = f"หัวข้อที่ผู้ใช้อยากทำคลิป: {topic}\n\n" + "\n\n".join(
        f"[ข้อมูลจาก Wikipedia ภาษา{'ไทย' if f['lang'] == 'th' else 'อังกฤษ'}: {f['title']}]\n{f['text']}" for f in found)
    return {"title": topic, "text": body, "site": "Wikipedia", "url": found[0]["url"],
            "sources": [f["url"] for f in found]}
