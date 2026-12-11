"""📣 เมนูโพสต์ — หากระแสตอนนี้ → เลือกหัวข้อที่น่าจะแมส → เขียนโพสต์ภาษาคน พร้อมโพสต์ทุกแพลตฟอร์ม

แหล่งกระแส (ฟรี ไม่ต้องใช้คีย์):
- Google Trends "กำลังมาแรง" ประเทศไทย (คำที่คนค้นพุ่งขึ้นตอนนี้ + จำนวนค้นหา + ข่าวที่เกี่ยวข้อง)
- Google News ไทย หมวดบันเทิง / เทคโนโลยี / ข่าวเด่น
AI ใช้เฉพาะข้อเท็จจริงจากข่าวเหล่านี้ — ห้ามแต่งตัวเลข/เหตุการณ์เอง
"""
from __future__ import annotations

import html
import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET

import pipeline as P

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
TREND_URLS = ["https://trends.google.com/trending/rss?geo=TH",
              "https://trends.google.com/trends/trendingsearches/daily/rss?geo=TH"]
NEWS = {
    "top": "https://news.google.com/rss?hl=th&gl=TH&ceid=TH:th",
    "entertainment": "https://news.google.com/rss/headlines/section/topic/ENTERTAINMENT?hl=th&gl=TH&ceid=TH:th",
    "technology": "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=th&gl=TH&ceid=TH:th",
}
_cache: dict = {}
PLATFORMS = {
    "facebook": "Facebook เพจ — เปิดด้วยประโยคแรกที่หยุดนิ้ว (เห็นแค่ 2 บรรทัดก่อนกด 'ดูเพิ่มเติม') เล่าแบบคุยกับเพื่อน "
                "ย่อหน้าสั้น 1-2 บรรทัด ยาว 60-150 คำ ปิดด้วยคำถามชวนคอมเมนต์ที่ตอบง่าย แฮชแท็ก 2-4 อันท้ายโพสต์",
    "tiktok": "แคปชัน TikTok — สั้น 1-2 บรรทัด มีฮุก + แฮชแท็ก 3-5 อัน (#fyp ได้)",
    "instagram": "แคปชัน Instagram — บรรทัดแรกเด็ด เว้นบรรทัดให้อ่านง่าย 40-100 คำ แฮชแท็ก 5-8 อันท้ายโพสต์",
    "x": "โพสต์ X (Twitter) — ไม่เกิน 260 ตัวอักษร คมๆ ตรงประเด็น แฮชแท็กไม่เกิน 2",
    "threads": "Threads — เหมือนคิดดังๆ ชวนถกเถียง/แชร์ความเห็น 1-4 ประโยค ไม่ใช้แฮชแท็กหรือใช้ 1 อัน",
    "youtube": "YouTube Community — สั้น ชวนโหวต/ตอบ (เสนอคำถาม + ตัวเลือก 2-4 ข้อ) โยงว่าช่องกำลังจะทำคลิปเรื่องนี้",
}
HUMAN_RULES = """กฎภาษา (สำคัญที่สุด — ต้องอ่านแล้วเหมือนแอดมินเพจคนไทยพิมพ์เอง ไม่ใช่ AI):
- พูดแบบคนจริง ใช้คำพูดธรรมดา มีความเห็น/ความรู้สึกของแอดมินได้ ("คือแบบ...", "ใครเป็นเหมือนกันบ้าง", "ไม่ไหวละ")
- ห้ามสำนวน AI: "ในยุคปัจจุบัน", "มาดูกัน!", "ไม่ว่าจะเป็น...หรือ...", "นอกจากนี้", "ท้ายที่สุดแล้ว", "เรียกได้ว่า",
  "ถือเป็น", "อย่างไรก็ตาม", "สรุปได้ว่า", "พร้อมแล้วหรือยัง", "🚀✨🔥 เต็มโพสต์", ขึ้นต้นด้วย "รู้หรือไม่"
- ไม่ใช้หัวข้อตัวหนา/บูลเล็ตแบบบทความ · อีโมจิไม่เกิน 3 ตัวทั้งโพสต์ วางให้เป็นธรรมชาติ
- ข้อเท็จจริง (ชื่อ ตัวเลข วันที่ เหตุการณ์) ใช้ได้เฉพาะที่อยู่ในข้อมูลข่าวที่ให้ ถ้าไม่แน่ใจให้พูดกว้างๆ หรือตั้งเป็นคำถาม ห้ามแต่งเพิ่ม
- ไม่ฟันธงเรื่องที่ยังไม่ยืนยัน ใช้ "ลือกันว่า", "มีข่าวว่า" · ไม่พาดหัวหลอกเกินจริง ไม่ดูถูกใคร"""


def _get(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _txt(x) -> str:
    return re.sub(r"<[^>]+>", "", html.unescape((x or "").strip()))


def parse_trends(xml: bytes) -> list[dict]:
    root = ET.fromstring(xml)
    ns = {"ht": "https://trends.google.com/trending/rss"}
    out = []
    for it in root.iter("item"):
        def f(tag):
            for k in (tag, f"{{https://trends.google.com/trending/rss}}{tag}",
                      f"{{https://trends.google.com/trends/trendingsearches/daily}}{tag}"):
                e = it.find(k)
                if e is not None and e.text:
                    return e.text
            return ""
        news = []
        for n in list(it.iter()):
            if n.tag.endswith("news_item"):
                g = {c.tag.split("}")[-1]: _txt(c.text) for c in n}
                if g.get("news_item_title"):
                    news.append({"title": g.get("news_item_title", ""), "url": g.get("news_item_url", ""),
                                 "source": g.get("news_item_source", ""), "snippet": g.get("news_item_snippet", "")})
        out.append({"title": _txt(f("title")), "traffic": _txt(f("approx_traffic")), "date": _txt(f("pubDate")),
                    "news": news[:3], "kind": "trend"})
    _ = ns
    return [x for x in out if x["title"]]


def parse_news(xml: bytes, cat: str) -> list[dict]:
    root = ET.fromstring(xml)
    out = []
    for it in root.iter("item"):
        t = _txt(it.findtext("title"))
        src = _txt(it.findtext("source"))
        if src and t.endswith(" - " + src):
            t = t[: -len(src) - 3]
        out.append({"title": t, "url": it.findtext("link") or "", "source": src, "date": _txt(it.findtext("pubDate")),
                    "kind": "news", "cat": cat})
    return [x for x in out if x["title"]]


def gather(force: bool = False) -> dict:
    """เทรนด์ + ข่าว (แคช 20 นาที) — แหล่งไหนล่มก็ข้าม ไม่ให้ทั้งหน้าพัง"""
    if not force and _cache.get("t", 0) > time.time() - 1200:
        return _cache["data"]
    trends, errs = [], []
    for u in TREND_URLS:
        try:
            trends = parse_trends(_get(u))
            if trends:
                break
        except Exception as e:
            errs.append(f"Google Trends: {str(e)[:80]}")
    news = []
    for cat, u in NEWS.items():
        try:
            news += parse_news(_get(u), cat)[:15]
        except Exception as e:
            errs.append(f"Google News {cat}: {str(e)[:80]}")
    data = {"trends": trends[:25], "news": news, "errors": errs, "at": time.strftime("%H:%M")}
    if trends or news:
        _cache.update(t=time.time(), data=data)
    return data


IDEA_PROMPT = """คุณคือแอดมินเพจโซเชียลไทยที่เก่งเรื่องจับกระแส
แนวเพจ/ช่อง: {niche}
ด้านล่างคือ "สิ่งที่คนไทยค้นหาพุ่งขึ้นตอนนี้" (Google Trends) และ "ข่าวล่าสุด" (Google News)

เลือก {n} หัวข้อที่โพสต์แล้วน่าจะแมสที่สุดสำหรับเพจนี้ (คนอยากคอมเมนต์/แชร์/แท็กเพื่อน) — เลือกได้ทั้งเรื่องที่ตรงแนวเพจ
และเรื่องกระแสใหญ่ที่เอามาเล่าในมุมของเพจได้แบบไม่ฝืน · ข้ามข่าวเศร้า/อุบัติเหตุ/การเมืองที่เสี่ยงดราม่า เว้นแต่เพจเป็นแนวนั้น

ข้อมูล:
{data}

ตอบ JSON: {{"ideas": [{{"ref": "หมายเลขข้อมูลที่ใช้ เช่น T3 หรือ N7 (หลายอันคั่นด้วย ,)", "topic": "หัวข้อสั้น",
"angle": "มุมเล่าของเพจเรา 1 ประโยค", "why": "ทำไมน่าจะแมส 1 ประโยค (ภาษาคน)", "score": 1-10,
"hook": "ประโยคเปิดโพสต์ตัวอย่างที่หยุดนิ้ว", "clip": true/false (เหมาะทำคลิปสั้นต่อไหม)}}]}}
เรียงจาก score มากไปน้อย"""


def _data_lines(d: dict) -> tuple[str, dict]:
    lines, refs = [], {}
    for k, t in enumerate(d.get("trends") or [], 1):
        nw = " | ".join(f"{n['title']} ({n['source']})" for n in t.get("news") or [])
        lines.append(f"T{k}. {t['title']} · ค้นหา {t.get('traffic') or '?'} · ข่าว: {nw or '-'}")
        refs[f"T{k}"] = t
    for k, n in enumerate(d.get("news") or [], 1):
        lines.append(f"N{k}. [{n.get('cat')}] {n['title']} ({n.get('source', '')})")
        refs[f"N{k}"] = n
    return "\n".join(lines), refs


def ideas(niche: str, n: int = 8, provider: str = "gemini", force: bool = False) -> dict:
    d = gather(force)
    if not (d["trends"] or d["news"]):
        raise RuntimeError("ดึงกระแสไม่ได้ (เน็ต/Google ไม่ตอบ) — ลองใหม่อีกครั้ง หรือพิมพ์หัวข้อเองด้านล่าง")
    txt, refs = _data_lines(d)
    raw = P.ask_ai(provider, IDEA_PROMPT.format(niche=niche or "ทั่วไป", n=n, data=txt))
    js = P._parse_json(raw)
    out = []
    for it in (js.get("ideas") if isinstance(js, dict) else js) or []:
        if not isinstance(it, dict) or not it.get("topic"):
            continue
        src = [refs[r.strip()] for r in str(it.get("ref", "")).split(",") if r.strip() in refs]
        facts = []
        for s_ in src:
            facts.append(s_["title"] + (f" (ค้นหา {s_['traffic']})" if s_.get("traffic") else ""))
            for nw in s_.get("news") or []:
                sn = f" — {nw['snippet']}" if nw.get("snippet") else ""
                facts.append(f"{nw['title']}{sn}" + (f" ({nw['source']})" if nw.get("source") else ""))
            if s_.get("kind") == "news":
                facts[-1] += f" ({s_.get('source', '')})"
        links = [x.get("url") for s_ in src for x in ([s_] + (s_.get("news") or [])) if x.get("url")][:3]
        out.append({**{k: it.get(k) for k in ("topic", "angle", "why", "hook", "clip")},
                    "score": int(it.get("score") or 0), "facts": facts[:8], "links": links,
                    "traffic": next((s_.get("traffic") for s_ in src if s_.get("traffic")), "")})
    out.sort(key=lambda x: -x["score"])
    return {"ideas": out, "at": d["at"], "errors": d["errors"], "trends": d["trends"][:15]}


WRITE_PROMPT = """เขียนโพสต์โซเชียลให้เพจ "{page}" (แนว: {niche})
หัวข้อ: {topic}
มุมเล่า: {angle}
อารมณ์: {tone}
ข้อเท็จจริงที่ใช้ได้ (จากข่าวจริง — ห้ามแต่งเพิ่ม):
{facts}

{rules}

เขียนแยกตามแพลตฟอร์ม (แต่ละแพลตฟอร์มเขียนใหม่ให้เข้ากับที่นั้น ไม่ใช่ก๊อปกัน):
{plats}

ตอบ JSON: {{"posts": [{{"platform": "facebook|tiktok|...", "text": "โพสต์พร้อมก๊อปวาง (รวมแฮชแท็กแล้ว)",
"alt": "อีกแบบ (มุม/ฮุกต่างกัน) สำหรับ facebook เท่านั้น ที่อื่นเว้นว่าง"}}],
"image_idea": "ไอเดียรูปประกอบโพสต์ 1 ประโยค", "best_time": "ช่วงเวลาโพสต์ที่น่าจะดี (เหตุผลสั้นๆ)"}}"""

TONES = {"friend": "เล่าแบบเพื่อนคุยกัน เป็นกันเอง", "hype": "ตื่นเต้น เร้าใจ แต่ไม่เวอร์",
         "funny": "ขำๆ กวนๆ มีมุก", "serious": "จริงจัง น่าเชื่อถือ แต่ยังอ่านง่าย"}


def write(topic: str, facts: list[str], platforms: list[str], tone: str = "friend", niche: str = "",
          page: str = "", angle: str = "", provider: str = "gemini") -> dict:
    plats = [p for p in platforms if p in PLATFORMS] or ["facebook"]
    prompt = WRITE_PROMPT.format(page=page or "ของเรา", niche=niche or "ทั่วไป", topic=topic, angle=angle or "-",
                                 tone=TONES.get(tone, TONES["friend"]),
                                 facts="\n".join(f"- {f}" for f in facts) or "- (ไม่มีข่าวแนบ: เขียนจากหัวข้อ ห้ามอ้างตัวเลข/ข่าวที่ไม่รู้)",
                                 rules=HUMAN_RULES, plats="\n".join(f"- {p}: {PLATFORMS[p]}" for p in plats))
    js = P._parse_json(P.ask_ai(provider, prompt))
    posts = [x for x in (js.get("posts") or []) if isinstance(x, dict) and x.get("text")] if isinstance(js, dict) else []
    if not posts:
        raise RuntimeError("AI ตอบกลับมาไม่ครบ ลองกดใหม่อีกครั้ง")
    for x in posts:
        x["text"] = _de_ai(x["text"])
        if x.get("alt"):
            x["alt"] = _de_ai(x["alt"])
    return {"posts": posts, "image_idea": js.get("image_idea", ""), "best_time": js.get("best_time", "")}


AI_PHRASES = [r"ในยุคปัจจุบัน[ ,]*", r"มาดูกัน(เลย)?(ว่า)?[!！]*[ \t]*", r"ท้ายที่สุดแล้ว[ ,]*", r"อย่างไรก็ตาม[ ,]*"]


def _de_ai(t: str) -> str:
    """เก็บกวาดสำนวน AI ที่หลุดมา + อีโมจิเกิน 3 ตัว + บูลเล็ต/ตัวหนาแบบ markdown"""
    for p in AI_PHRASES:
        t = re.sub(p, "", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"(?m)^\s*[-•]\s+", "", t)
    emo = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
    n = 0

    def keep(m):
        nonlocal n
        n += 1
        return m.group(0) if n <= 3 else ""
    t = emo.sub(keep, t)
    return re.sub(r"[ \t]{2,}", " ", t).strip()
