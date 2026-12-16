"""📣 เมนูโพสต์ — หากระแสตอนนี้ → เลือกหัวข้อที่น่าจะแมส → เขียนโพสต์ภาษาคน พร้อมโพสต์ทุกแพลตฟอร์ม

แหล่งกระแส (ฟรี ไม่ต้องใช้คีย์):
- Google Trends "กำลังมาแรง" ประเทศไทย (คำที่คนค้นพุ่งขึ้นตอนนี้ + จำนวนค้นหา + ข่าวที่เกี่ยวข้อง)
- Google News ไทย หมวดบันเทิง / เทคโนโลยี / ข่าวเด่น
AI ใช้เฉพาะข้อเท็จจริงจากข่าวเหล่านี้ — ห้ามแต่งตัวเลข/เหตุการณ์เอง
"""
from __future__ import annotations

import html
from pathlib import Path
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
    "facebook": "Facebook เพจแนวเล่าข่าว (แบบเพจแวดวง) — ยาว 180-350 คำ: บรรทัดแรกหยุดนิ้ว (เห็นแค่ 2 บรรทัดก่อน 'ดูเพิ่มเติม') "
                "→ ปูที่มาที่ไป/ย้อนเหตุการณ์ (\"ย้อนกลับไปเมื่อ...\") → เนื้อหาหลัก: ยกของจริงทีละอย่าง (ขึ้นบรรทัดใหม่ทีละเรื่อง มีชื่อ ตัวเลข วันที่ ตัวอย่าง จากข้อมูล) "
                "→ ทำไมเรื่องนี้สำคัญ/ความเห็นแอดมิน "
                "→ ปิดด้วยคำถามชวนคอมเมนต์ · ย่อหน้าสั้น 1-3 บรรทัด เว้นบรรทัดให้อ่านง่าย · แฮชแท็ก 2-4 อัน · บรรทัดสุดท้าย 'ที่มา: ชื่อแหล่ง' (เฉพาะแหล่งที่ให้ไว้)",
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
- ไม่ฟันธงเรื่องที่ยังไม่ยืนยัน ใช้ "ลือกันว่า", "มีข่าวว่า" · ไม่พาดหัวหลอกเกินจริง ไม่ดูถูกใคร

กฎเนื้อหา (คนอ่านต้องได้ของ — สำคัญเท่ากฎภาษา):
- เกริ่นอะไรต้องเฉลยในโพสต์เดียวกันเสมอ: เขียนว่า "มีความลับเยอะ/มีฟีเจอร์แปลก/มีข้อความลับ" แล้วต้องบอกเลยว่าคืออะไร ทีละอย่าง
  (ชื่อ/ตัวอย่างจริง/ตัวเลข/ปี) ห้ามทิ้งไว้ลอยๆ ให้คนอ่านเดาเอง
- โพสต์ต้องตอบ 3 อย่างที่คนอ่านอยากรู้: เกิดอะไร/คืออะไร (เจาะจง) → ทำไมถึงเป็นแบบนั้น/มาจากไหน → แล้วไง (น่าสนใจตรงไหน)
- ยกของจริงจากข้อมูลอย่างน้อย 3 อย่าง ถ้าข้อมูลมีน้อยกว่านั้น ให้เขียนสั้นลง (80-150 คำ) เล่าเท่าที่มีให้ชัด
  ห้ามยืดด้วยความรู้สึก/คำพูดลอยๆ และห้ามพูดว่า "เยอะ/มากมาย" ถ้าไม่ได้ยกตัวอย่าง
- ก่อนตอบ ถามตัวเองว่า "อ่านจบแล้วคนอ่านเล่าต่อให้เพื่อนได้ไหมว่าได้รู้อะไรใหม่" ถ้าไม่ได้ ให้เขียนใหม่"""


WIKI_UA = {"User-Agent": "WaitWhatClipTool/1.0 (personal content tool; Python urllib)"}  # Wikimedia บล็อก UA แบบเบราว์เซอร์ปลอม


def _get(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers=WIKI_UA if ".wikipedia.org/" in url else UA)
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


# ---------------- 🔎 ค้นข้อมูลจริงก่อนเขียน ----------------
def _article_text(url: str, limit: int = 2500) -> str:
    """อ่านเนื้อข่าวจากลิงก์ (ย่อหน้า <p>) — ลิงก์ Google News เป็นหน้าเปลี่ยนทาง อ่านไม่ได้ ข้าม"""
    if not url or "news.google." in url:
        return ""
    try:
        raw = _get(url, 12).decode("utf-8", "replace")
    except Exception:
        return ""
    raw = re.sub(r"(?is)<(script|style|nav|footer|header|aside)[^>]*>.*?</\1>", " ", raw)
    paras = [_txt(p) for p in re.findall(r"(?is)<p[^>]*>(.*?)</p>", raw)]
    paras = [p for p in paras if len(p) > 40 and not re.search(r"cookie|คุกกี้|subscribe|©", p, re.I)]
    return " ".join(paras)[:limit]


def _gemini_search(topic: str, hint: str = "") -> tuple[str, list[dict]]:
    """Gemini + Google Search: ค้นข้อมูลล่าสุดของหัวข้อ → ข้อเท็จจริงภาษาไทย + แหล่งที่มา (ชื่อเว็บ/ลิงก์)"""
    import os
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        return "", []
    prompt = (f"ค้นข้อมูลล่าสุดจากเว็บเกี่ยวกับ: {topic}\n{hint[:500]}\n"
              "สรุปเป็นข้อเท็จจริงภาษาไทย 6-12 ข้อ (ใคร ทำอะไร เมื่อไหร่ ตัวเลข สถิติ ที่มาที่ไป ปฏิกิริยาคน/แฟนๆ) "
              "บอกด้วยว่าข้อไหนยืนยันแล้ว ข้อไหนเป็นข่าวลือ · ห้ามเดาเอง ถ้าไม่เจอให้บอกว่าไม่เจอ")
    body = json.dumps({"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                       "tools": [{"google_search": {}}], "generationConfig": {"temperature": 0.2}}).encode()
    for model in (P.gemini_models() or P.GEMINI_FALLBACK)[:3]:
        try:
            r = P._gemini_post(model, body, key)
            c = (r.get("candidates") or [{}])[0]
            text = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts") or [])
            src = []
            for ch in (c.get("groundingMetadata") or {}).get("groundingChunks") or []:
                w = ch.get("web") or {}
                if w.get("uri") and w.get("title") and w["title"] not in [x["title"] for x in src]:
                    src.append({"title": w["title"], "url": w["uri"]})
            if text.strip():
                return text.strip(), src[:6]
        except Exception as e:
            print(f"ค้นข้อมูลด้วย Gemini ({model}) ไม่ได้:", str(e)[-200:])
    return "", []


def _wiki_search(topic: str, budget: float = 15.0) -> tuple[str, list[dict]]:
    """🔎 สำรองตอน Gemini ค้นไม่ได้ (โควตาหมด/ไม่มีคีย์): Wikipedia ไทย + อังกฤษ (ฟรี ไม่ใช้คีย์) — เพดานรวม 15 วิ"""
    import time as _t
    import urllib.parse
    t0, texts, src = _t.time(), [], []
    latin = " ".join(re.findall(r"[A-Za-z0-9][A-Za-z0-9'.:-]*", topic))
    for lang, q in (("th", topic), ("en", latin)):
        if not q.strip() or _t.time() - t0 > budget:
            continue
        try:
            base = f"https://{lang}.wikipedia.org/w/api.php?format=json&"
            js = json.loads(_get(base + urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": q[:200],
                                                                "srlimit": 2}), 8))
            for hit in (js.get("query") or {}).get("search") or []:
                if _t.time() - t0 > budget:
                    break
                title = hit["title"]
                ex = json.loads(_get(base + urllib.parse.urlencode({"action": "query", "prop": "extracts", "explaintext": 1,
                                                                    "titles": title}), 8))
                page = next(iter(((ex.get("query") or {}).get("pages") or {}).values()), {})
                txt = re.sub(r"\n{2,}", "\n", page.get("extract") or "").strip()[:3500]
                if len(txt) > 200:
                    texts.append(f"[{lang}.wikipedia: {title}]\n{txt}")
                    src.append({"title": f"Wikipedia: {title}",
                                "url": f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))})
        except Exception as e:
            print(f"ค้น Wikipedia ({lang}) ไม่ได้:", str(e)[-120:])
    if texts:
        print(f"⏱ 🔎 ค้นข้อมูลสำรองจาก Wikipedia {len(texts)} หน้า ใน {_t.time() - t0:.1f} วิ")
    return "\n\n".join(texts)[:5000], src


def research(topic: str, facts: list[str], links: list[str] | None = None) -> dict:
    """ข้อมูลประกอบโพสต์: เนื้อข่าวต้นทาง (อ่านจากลิงก์) + Gemini ค้น Google → ข้อเท็จจริง + ที่มา"""
    arts = []
    for u in (links or [])[:3]:
        t = _article_text(u)
        if t:
            arts.append({"url": u, "text": t})
    found, src = _gemini_search(topic, "\n".join(facts))
    wiki = False
    if not found:  # Gemini ค้นไม่ได้ → Wikipedia (ไม่งั้นโพสต์จะกว้างๆ ไม่มีเนื้อ)
        found, src = _wiki_search(topic)
        wiki = bool(found)
    sources = [{"title": re.sub(r"^https?://(www\.)?", "", a["url"]).split("/")[0], "url": a["url"]} for a in arts] + src
    seen, uniq = set(), []
    for x in sources:
        if x["title"] not in seen:
            seen.add(x["title"])
            uniq.append(x)
    return {"articles": arts, "found": found, "sources": uniq[:6], "wiki": wiki}


# ---------------- 💡 เรื่องน่าสนใจ (ไม่ต้องตามกระแส) แนวช่อง Wait What! ----------------
EVER_CATS = {
    "mystery": "เรื่องลึกลับ ปริศนาที่ยังไขไม่ได้ เหตุการณ์แปลกที่เกิดขึ้นจริง",
    "behind": "เบื้องหลังหนัง/ซีรีส์/การ์ตูน ที่คนไม่ค่อยรู้ เกร็ดการถ่ายทำ ทฤษฎีแฟน",
    "games": "เกร็ด/ประวัติเกม บั๊กดัง ความลับในเกม เรื่องวงการเกมที่น่าทึ่ง",
    "history": "ประวัติศาสตร์แปลกแต่จริง บุคคล/เหตุการณ์ที่คนลืม ที่มาของสิ่งรอบตัว",
    "science": "วิทยาศาสตร์/อวกาศ/ธรรมชาติที่ฟังแล้ว 'เดี๋ยวนะ!' สัตว์แปลก ปรากฏการณ์ประหลาด",
    "crime": "คดีดัง/การโจรกรรม/แผนการแยบยลระดับโลก (เล่าแบบสารคดี ไม่รุนแรงเกินไป)",
}
EVER_PROMPT = """คุณคือทีมคิดคอนเทนต์ของเพจ/ช่อง "{page}" แนว: {niche}
คิดเรื่องที่ "ไม่ต้องตามกระแส" แต่คนอ่านแล้วต้องร้อง "เดี๋ยวนะ!" (Wait What!) อยากแชร์/แท็กเพื่อน/เถียงในคอมเมนต์
หมวดที่อยากได้: {cats}

ต้องเป็นเรื่องจริง มีข้อมูลตรวจสอบได้ (ไม่ใช่ข่าวลือ/ตำนานที่แต่งขึ้น เว้นแต่บอกชัดว่าเป็นตำนาน) · หลากหลาย ไม่ซ้ำแนวกัน
ห้ามซ้ำกับเรื่องที่เพจเคยทำแล้ว: {used}

คิดมา {n} เรื่อง ตอบ JSON: {{"ideas": [{{"topic": "หัวข้อสั้น เจาะจง (มีชื่อคน/สถานที่/ปี)", "angle": "มุมเล่าที่ทำให้ว้าว 1 ประโยค",
"why": "ทำไมคนจะอิน/แชร์ 1 ประโยค", "score": 1-10, "hook": "ประโยคเปิดโพสต์ที่หยุดนิ้ว", "clip": true/false,
"facts": ["ข้อเท็จจริงหลัก 2-4 ข้อที่มั่นใจว่าจริง (จะถูกค้นตรวจซ้ำก่อนเขียน)"], "cat": "หมวด"}}]}} เรียง score มากไปน้อย"""


def _hist_file():
    import os
    base = Path(os.environ.get("JOBS_DIR") or (Path(__file__).resolve().parent / "jobs"))
    return base / "_assets" / "post_history.json"


def history() -> list[str]:
    try:
        return json.loads(_hist_file().read_text(encoding="utf-8"))
    except Exception:
        return []


def remember(topic: str) -> None:
    h = [t for t in history() if t != topic] + [topic]
    f = _hist_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(h[-300:], ensure_ascii=False), encoding="utf-8")


def evergreen(niche: str, cats: list[str], n: int = 8, page: str = "", provider: str = "gemini") -> dict:
    cs = [EVER_CATS[c] for c in cats if c in EVER_CATS] or list(EVER_CATS.values())
    used = history()[-60:]
    raw = P.ask_ai(provider, EVER_PROMPT.format(page=page or "Wait What!", niche=niche or "เรื่องน่าทึ่ง", n=n,
                                                cats=" / ".join(cs), used="; ".join(used) or "-"))
    js = P._parse_json(raw)
    out = []
    for it in (js.get("ideas") if isinstance(js, dict) else js) or []:
        if isinstance(it, dict) and it.get("topic") and it["topic"] not in used:
            out.append({**{k: it.get(k) for k in ("topic", "angle", "why", "hook", "clip", "cat")},
                        "score": int(it.get("score") or 0), "facts": [str(f) for f in (it.get("facts") or [])][:5],
                        "links": [], "traffic": "", "evergreen": True})
    out.sort(key=lambda x: -x["score"])
    return {"ideas": out, "at": time.strftime("%H:%M"), "errors": [], "trends": []}


WRITE_PROMPT = """เขียนโพสต์โซเชียลให้เพจ "{page}" (แนว: {niche})
หัวข้อ: {topic}
มุมเล่า: {angle}
อารมณ์: {tone}
ข้อเท็จจริงที่ใช้ได้ (จากข่าว/การค้นจริง — ห้ามแต่งเพิ่ม ใช้ให้เยอะที่สุดเท่าที่เกี่ยว):
{facts}
{research}

{rules}

เขียนแยกตามแพลตฟอร์ม (แต่ละแพลตฟอร์มเขียนใหม่ให้เข้ากับที่นั้น ไม่ใช่ก๊อปกัน):
{plats}

ตอบ JSON: {{"posts": [{{"platform": "facebook|tiktok|...", "text": "โพสต์พร้อมก๊อปวาง (รวมแฮชแท็กแล้ว)",
"alt": "อีกแบบ (มุม/ฮุกต่างกัน) สำหรับ facebook เท่านั้น ที่อื่นเว้นว่าง"}}],
"image_idea": "ไอเดียรูปประกอบโพสต์ 1 ประโยค", "best_time": "ช่วงเวลาโพสต์ที่น่าจะดี (เหตุผลสั้นๆ)",
"image_queries": ["คำค้นภาพภาษาอังกฤษ 3 แบบ เรียงจากเจาะจงสุด → กว้าง ทุกแบบต้องเห็นแล้วรู้ว่าเกี่ยวกับเรื่องนี้ เช่น เรื่อง PS6: 'PlayStation console', 'game console controller close up', 'gamer playing console 4K TV' (ห้ามคำกว้างจนไม่เกี่ยว เช่น 'neon light')"],
"image_prompt": "คำสั่งวาดรูปประกอบโพสต์ภาษาไทยให้บอสก๊อปไปวางในแอป Gemini: บรรยายฉากที่เห็นแล้วรู้ทันทีว่าเป็นเรื่องนี้ (สิ่งของ/ฉาก/อารมณ์/แสง/มุมกล้อง) ภาพจัตุรัส 1:1 สมจริงแบบภาพถ่ายหรือภาพยนตร์ เว้นที่ว่างครึ่งล่างสำหรับข้อความ ห้ามมีตัวหนังสือ/โลโก้ในภาพ ห้ามเป็นคนดังจริงหรือตัวละครลิขสิทธิ์ (ใช้แบบที่คล้ายบรรยากาศแทน)",
"headline": "ข้อความบนรูปภาษาไทย สั้นมาก 2-6 คำ ชวนหยุดดู ครอบคำเด่น 1 คำด้วย *ดอกจัน* เช่น Kong *โดนครอบงำ*?",
"card": {{"single": {{"kicker": "บรรทัดเกริ่น ≤45 ตัวอักษร เช่น ปิดฉาก ตำนานสตรีมเมอร์ผู้ที่(เคย)โด่งดังที่สุดบนพื้นปฐพี", "headline": "พาดหัวหลัก ≤26 ตัวอักษร เช่น 'Ninja' สั่งลาอาชีพสตรีมเมอร์?!", "keyword": "คำเด่นในพาดหัวที่จะเป็นสีส้ม เช่น 'NINJA'", "sub": "คำบรรยายในกล่องล่าง ≤50 ตัวอักษร เช่น ถอดบทเรียน จากราชา Fortnite สู่การตัดสินใจครั้งสำคัญ", "tag": "ป้ายมุมขวาบนภาษาอังกฤษ 1-3 คำ เช่น EXCLUSIVE REPORT / BREAKING NEWS / HISTORY / RUMOR",
  "scene": "ฉากหลังของโปสเตอร์ที่เข้ากับเรื่องนี้ (ภาษาไทย 1 ประโยค) เช่น ข่าวการเมือง: ห้องประชุมสภา/ธงชาติจางๆ/เมืองหลวงยามค่ำ · ประวัติศาสตร์: ภาพเก่าโทนซีเปีย แผนที่โบราณ เอกสารเก่า · สงคราม: ควันไฟ ซากเมือง โทนหม่น · เศรษฐกิจ: กราฟตลาดหุ้นเรืองแสง เมืองธุรกิจ · เกม: เวทีอีสปอร์ต · หนัง: ฉากภาพยนตร์ (ห้ามใช้เวทีเกมกับเรื่องที่ไม่ใช่เกม)",
  "palette": "โทนสีที่เข้ากับเรื่อง เช่น น้ำเงินเข้ม-ทอง (ข่าว) · น้ำตาลซีเปีย-ครีม-แดงเลือดหมู (ประวัติศาสตร์) · ดำ-แดง (สงคราม/วิกฤต) · น้ำเงิน-ส้ม (เกม)"}},
 "double": [{{"kicker": "ช่องบน: เกริ่น", "headline": "ช่องบน: ปูเรื่อง/สถานการณ์"}}, {{"kicker": "ช่องล่าง: เกริ่น เช่น และที่สำคัญเหนืออื่นใด..", "headline": "ช่องล่าง: หักมุม/ปมเด็ด/มุกปิด"}}]}}}}
(card = ข้อความบนภาพแบบเพจข่าวเกม: ภาษาพูด กวนนิดๆ ได้ อ่านแล้วอยากกดเข้าไปดู ห้ามแต่งข้อเท็จจริงเพิ่ม)"""

TONES = {"friend": "เล่าแบบเพื่อนคุยกัน เป็นกันเอง", "hype": "ตื่นเต้น เร้าใจ แต่ไม่เวอร์",
         "funny": "ขำๆ กวนๆ มีมุก", "serious": "จริงจัง น่าเชื่อถือ แต่ยังอ่านง่าย"}


def write(topic: str, facts: list[str], platforms: list[str], tone: str = "friend", niche: str = "",
          page: str = "", angle: str = "", provider: str = "gemini", links: list[str] | None = None) -> dict:
    plats = [p for p in platforms if p in PLATFORMS] or ["facebook"]
    try:
        remember(topic)  # จำไว้ — รอบหน้าไม่เสนอเรื่องนี้ซ้ำ
    except Exception:
        pass
    try:  # 🔎 ค้นข้อมูลจริงก่อน (เนื้อข่าว + Google ผ่าน Gemini) → โพสต์มีข้อมูล ตัวเลข ที่มา
        research_data = research(topic, facts, links)
    except Exception as e:
        print("ค้นข้อมูลไม่ได้:", str(e)[-200:])
        research_data = {}
    res = research_data or {}
    rtxt = ""
    if res.get("found") and res.get("wiki"):
        rtxt += ("\nข้อมูลอ้างอิงทั่วไปจาก Wikipedia (อาจกว้างกว่าหัวข้อ — ใช้เฉพาะส่วนที่ตรงหัวข้อ "
                 "ห้ามเปลี่ยนไปเล่าเรื่องอื่น/ประวัติส่วนตัวที่ไม่เกี่ยว):\n") + res["found"][:5000]
    elif res.get("found"):
        rtxt += "\nข้อมูลที่ค้นจากเว็บล่าสุด:\n" + res["found"][:5000]
    for a in res.get("articles") or []:
        rtxt += f"\nเนื้อข่าวจาก {a['url']}:\n" + a["text"][:2000]
    if res.get("sources"):
        rtxt += "\nแหล่งที่มาที่อ้างได้: " + ", ".join(x["title"] for x in res["sources"])
    prompt = WRITE_PROMPT.format(page=page or "ของเรา", niche=niche or "ทั่วไป", topic=topic, angle=angle or "-",
                                 tone=TONES.get(tone, TONES["friend"]), research=rtxt,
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
    srcs = (research_data or {}).get("sources") or []
    for x in posts:  # ที่มาท้ายโพสต์ Facebook (ถ้า AI ไม่ได้ใส่)
        if x.get("platform") == "facebook" and srcs and "ที่มา" not in x["text"]:
            x["text"] += "\n\nที่มา: " + ", ".join(s_["title"] for s_ in srcs[:4])
    card = js.get("card") or {}
    return {"posts": posts, "image_idea": js.get("image_idea", ""), "best_time": js.get("best_time", ""),
            "sources": srcs, "researched": bool((research_data or {}).get("found") or (research_data or {}).get("articles")),
            "poster_prompt": poster_prompt(card.get("single") or {}, page, topic),
            "image_query": " | ".join(q for q in (js.get("image_queries") or [js.get("image_query", "")]) if q),
            "image_prompt": js.get("image_prompt", ""),
            "headline": js.get("headline", ""), "card": card}


LAYOUTS = {
    "one": "ใช้รูปที่แนบเป็นภาพหลัก",
    "versus": "แนบมา 2 รูป: ให้คนในรูปที่ 1 อยู่ฝั่งซ้าย คนในรูปที่ 2 อยู่ฝั่งขวา หันเข้าหากันแบบคู่กรณี/ปะทะกัน ขนาดเท่าๆ กัน "
              "รอยต่อกลางภาพกลืนกันด้วยแสง/ควันบางๆ (ไม่ต้องมีเส้นแบ่ง)",
    "main_bg": "แนบมา 2 รูป: รูปที่ 1 คือตัวหลัก (คน/สิ่งของ) วางเด่นด้านหน้า รูปที่ 2 คือสิ่งประกอบ (สถานที่/โลโก้/สินค้า/เหตุการณ์) "
               "ใช้เป็นฉากหลังหรือวางเล็กกว่าด้านหลังเยื้องข้าง ให้ดูเป็นภาพเดียวกันอย่างแนบเนียน",
    "then_now": "แนบมา 2 รูป: แบ่งภาพครึ่งซ้าย-ขวา ซ้าย = รูปที่ 1 (อดีต ปรับโทนซีเปีย/ขาวดำ) ขวา = รูปที่ 2 (ปัจจุบัน สีปกติ) "
                "รอยต่อเป็นแสงบางๆ แบบเทียบอดีต-ปัจจุบัน",
}


def poster_prompt(c: dict, page: str, topic: str, bg: str = "auto", layout: str = "one") -> str:
    """🎨 คำสั่งให้แอป Gemini ทำโปสเตอร์ทั้งใบ สไตล์ Special Report · bg: auto=ฉากตามเรื่อง / keep=ฉากเดิมของรูป
    layout: one / versus (2 คนซ้าย-ขวา) / main_bg (ตัวหลัก + ฉาก/สิ่งของ) / then_now (อดีต-ปัจจุบัน)"""
    head = c.get("headline") or topic
    kw = c.get("keyword") or ""
    if bg == "keep":
        scene = ("ใช้ฉากหลังเดิมของรูปที่แนบ (ห้ามเปลี่ยนฉาก) ปรับแสงสีให้ดูเป็นภาพยนตร์ ขยาย/เติมภาพให้เต็ม 4:5 อย่างกลมกลืน "
                 "ลบตัวหนังสือ/โลโก้งานที่อยู่ด้านหลังออก แล้วเบลอฉากหลังลงเล็กน้อยให้ตัวหลักเด่น")
    else:
        scene = f"ฉากหลัง: {c.get('scene') or 'สตูดิโอข่าวโทนมืด เบลอลึก มีแสงสปอตไลต์นุ่มๆ'} — เบลอลึกให้ตัวหลักเด่น"
    return f"""ออกแบบโปสเตอร์โซเชียลแนวตั้ง 4:5 (1080x1350) สไตล์เพจข่าว/สารคดีระดับพรีเมียม "Special Report"
{LAYOUTS.get(layout, LAYOUTS['one'])} (คงหน้าตา/รายละเอียดของจริงไว้ทุกอย่าง ห้ามเปลี่ยนหน้า ปรับแสงให้ดูเป็นภาพยนตร์)
{scene}
โทนสีทั้งภาพ: {c.get('palette') or 'น้ำเงินเข้ม-ทอง-ส้ม'}

องค์ประกอบ:
- มุมซ้ายบน: เขียนชื่อเพจ "{page or 'ชื่อเพจ'}" เป็นตัวอักษรเล็กๆ สีทอง (เล็ก ไม่เด่น ไม่มีโลโก้ ไม่มีป้าย/แถบรองพื้น)
- มุมขวาบน: ข้อความเล็กสีทอง "{c.get('tag') or 'EXCLUSIVE REPORT'}"
- ไม่มีกรอบ ไม่มีเส้น HUD/ลายแถบที่ขอบ — ภาพเต็มใบสะอาดๆ (มีประกายไฟสีส้มจางๆ ด้านล่างได้นิดหน่อย)
- ครึ่งล่างไล่เงาเข้มให้ตัวหนังสืออ่านชัด
- บรรทัดเกริ่น (ตัวขาว หนา ขนาดกลาง): "{c.get('kicker') or ''}"
- พาดหัวใหญ่มาก 2 บรรทัด (ตัวขาวหนามาก มีเงา): "{head}" {f'โดยคำว่า "{kw}" เป็นสีส้ม-ทองไล่เฉดเรืองแสง' if kw else 'คำสำคัญคำแรกเป็นสีส้ม-ทองไล่เฉดเรืองแสง'} มีเส้นแสงสีส้มบางๆ ใต้บรรทัด
- กล่องโปร่งแสงขอบมนสีน้ำเงินเข้มขอบเทาด้านล่างสุด ข้อความขาว: "{c.get('sub') or ''}"

ข้อความภาษาไทยต้องสะกดตรงตามที่ให้ทุกตัวอักษร ห้ามเพิ่มข้อความอื่น ฟอนต์ไทยหนาแบบหัวข่าว (คล้าย Kanit/Prompt) ดูหรู คมชัด"""


def make_images(folder, topic: str, query: str, prompt: str, headline: str, page: str = "",
                progress=lambda m: None, user_img=None, card: dict | None = None, logo=None) -> list[dict]:
    """🖼 รูปโพสต์: ภาพสต็อกฟรี 3 + ภาพวาด AI 1 → (การ์ดจอเลือกที่ตรงสุด) → รูปจัตุรัส 1080 ใส่ข้อความใหญ่ + ภาพเปล่า"""
    from pathlib import Path
    import cover as CV
    import imagegen as IG
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    cands = []
    qs = [x.strip() for x in (query or "").split("|") if x.strip()] or [IG.translate_th_en(topic)]
    q = qs[0]
    for qi, qq in enumerate([] if user_img else qs[:3]):  # คำค้นเจาะจง → กว้าง (ละ 3 ภาพ) แล้วคัดภาพที่ตรงเรื่องที่สุด
        progress(f"ค้นภาพฟรี: {qq}")
        try:
            cands += [(f, "photo") for f in IG.search_photos(qq, [folder / f"src_{qi}_{k}.png" for k in range(3)])]
        except Exception as e:
            print("ค้นภาพโพสต์ไม่ได้:", str(e)[-200:])
        try:  # วิกิมีเดียคอมมอนส์: ภาพของจริง/สินค้า/สถานที่ที่มีชื่อ (เจาะจงกว่าคลังภาพสต็อก)
            if qi == 0:
                cands += [(f, "photo") for f in IG.commons_photos(qq, [folder / f"src_c_{k}.png" for k in range(2)])]
        except Exception:
            pass
    for u in reversed(user_img if isinstance(user_img, list) else ([user_img] if user_img else [])):
        cands.insert(0, (Path(u), "mine"))
    if prompt and not user_img:  # คีย์ที่วาดภาพได้ (เปิดจ่ายเงินแล้ว) / การ์ดจอ → วาดให้เลย · ไม่ได้ก็ข้าม (ใช้แอป Gemini แทน)
        progress("ให้ AI วาดภาพประกอบ")
        f = folder / "src_ai.png"
        try:
            ok = IG.gemini_image(prompt + " ห้ามมีตัวหนังสือในภาพ", f)
            if not ok and IG.available():
                IG.generate(IG.translate_th_en(prompt), f, 1024, 1024)
                ok = f.exists()
            if ok and f.exists():
                cands.append((f, "ai"))
        except Exception as e:
            print("วาดภาพโพสต์ไม่ได้:", str(e)[-200:])
    if not cands:
        raise RuntimeError("หาภาพไม่ได้ — ใส่คีย์ Pexels/Pixabay ในตั้งค่า หรือเปิดใช้ภาพวาด Gemini")
    mine = [c for c in cands if c[1] == "mine"]
    stock = [c for c in cands if c[1] != "mine"]
    if len(stock) > 1:
        import story as ST
        sc = [{"search": q, "image": topic, "narration": topic, "options": [c[0].name for c in stock], "img": stock[0][0].name}]
        ranked = False
        try:  # 🧠 การ์ดจอเรียงภาพที่ตรงหัวข้อสุด (ไม่มีตัวหนังสือ/ลายน้ำ)
            ranked = bool(ST.clip_rank_photos(sc, folder))
        except Exception:
            pass
        if ST.vision_ready():  # 👁 Gemini ดูภาพจริงแล้วเลือกภาพที่ตรงเรื่อง (ใช้โควตาฟรี 1 ครั้ง)
            try:
                progress("ให้ AI ดูภาพแล้วเลือกที่ตรงเรื่องที่สุด")
                ST.rank_photos(sc, folder, topic)
                ranked = True
            except Exception as e:
                print("AI เลือกภาพไม่ได้:", str(e)[-200:])
        if ranked:
            order = {n: k for k, n in enumerate(sc[0]["options"])}
            if sc[0].get("img") in order:
                order[sc[0]["img"]] = -1
            stock.sort(key=lambda c: order.get(c[0].name, 99))
    cands = mine + stock
    text, accent = CV.parse_user_text(headline or topic)
    out = []
    # 🗞 การ์ดแบบเพจข่าวเกม (4:5) — ภาพเดียว 2 แบบ + 2 ช่องซ้อน 1 แบบ
    card = card or {}
    single = card.get("single") or {"kicker": "", "headline": text}
    double = [c for c in (card.get("double") or []) if isinstance(c, dict)][:2]
    pick = (mine + stock)[:3]
    for k, (src, kind) in enumerate(pick[:2]):
        progress(f"ทำการ์ดแบบเพจข่าว {k + 1}")
        o = folder / f"card_{k}.jpg"
        try:
            news_card([src], [single], o, page, logo)
            out.append({"file": o.name, "kind": kind, "text": True, "credit": IG.credit_of(src), "style": "card"})
        except Exception as e:
            print("ทำการ์ดไม่ได้:", str(e)[-200:])
    if len(double) == 2 and len(pick) >= 2:
        o = folder / "card_d.jpg"
        try:
            news_card([pick[0][0], pick[1][0]], double, o, page, logo)
            cr = " · ".join(x for x in (IG.credit_of(pick[0][0]), IG.credit_of(pick[1][0])) if x)
            out.append({"file": o.name, "kind": pick[0][1], "text": True, "credit": cr, "style": "card2"})
        except Exception as e:
            print("ทำการ์ด 2 ช่องไม่ได้:", str(e)[-200:])
    styles = [("bold", CV.YELLOW)]
    if mine:
        cands = mine[:1]
    for k, (src, kind) in enumerate(cands[:1]):
        progress(f"ทำรูปโพสต์ {k + 1}/{min(3, len(cands))}")
        o = folder / f"post_{k}.jpg"
        st, col = styles[0]
        try:
            CV.compose(src, o, 1080, 1080, text, accent, "", page, st, col, folder)
            out.append({"file": o.name, "kind": kind, "text": True, "credit": IG.credit_of(src)})
        except Exception as e:
            print("ทำรูปโพสต์ไม่ได้:", str(e)[-200:])
        try:  # ภาพเปล่า (ไม่มีตัวหนังสือ) ไว้ใส่ข้อความเองใน Canva/CapCut
            from PIL import Image
            p2 = folder / f"plain_{k}.jpg"
            CV._cover_fit(Image.open(src).convert("RGB"), 1080, 1080).save(p2, quality=92)
            out.append({"file": p2.name, "kind": kind, "text": False, "credit": IG.credit_of(src)})
        except Exception:
            pass
    return out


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


# ---------------- 🗞 การ์ดแบบเพจข่าวเกม (แนวแวดวง): ภาพ 4:5 · โลโก้มุมซ้ายบน · เกริ่นขาว + พาดหัวส้มขอบดำ ----------------
ORANGE = "FF9A1F"


def _fit_size(lines: list[str], max_w: float, base: int) -> int:
    import cover as CV
    longest = max((CV._vis_len(x) for x in lines), default=1) or 1
    return int(max(base * 0.55, min(base, max_w / (longest * 0.56))))


def news_card(images: list, captions: list[dict], out, page: str = "", logo=None, W: int = 1080, H: int = 1350) -> None:
    """captions: [{"kicker": "บรรทัดเกริ่น (ขาว)", "headline": "พาดหัว (ส้ม)"}] ต่อช่อง — 1 ช่อง = ภาพเดียว · 2 ช่อง = ซ้อนบน/ล่าง"""
    from pathlib import Path
    from PIL import Image, ImageDraw
    import cover as CV
    out = Path(out)
    n = max(1, min(2, len(captions), len(images)))
    ph = H // n
    canvas = Image.new("RGB", (W, H), (0, 0, 0))
    ev = []
    for k in range(n):
        im = CV._cover_fit(Image.open(images[k]).convert("RGB"), W, ph)
        # เงาดำไล่จากล่าง (ตัวหนังสืออ่านชัดทุกภาพ)
        sh = Image.new("L", (1, ph))
        for y in range(ph):
            t = max(0.0, (y - ph * 0.45) / (ph * 0.55))
            sh.putpixel((0, y), int(235 * min(1.0, t) ** 1.3))
        im = Image.composite(Image.new("RGB", (W, ph), (0, 0, 0)), im, sh.resize((W, ph)))
        canvas.paste(im, (0, k * ph))
        if k:  # เส้นคั่นระหว่างช่อง
            ImageDraw.Draw(canvas).rectangle((0, k * ph - 3, W, k * ph + 3), fill=(0, 0, 0))
        cap = captions[k] if k < len(captions) else {}
        ht = P.clean_text(cap.get("headline") or "")
        head = CV._lines(ht, 26)
        if len(head) > 2:  # ยาว → บรรทัดยาวขึ้น (แบบเพจข่าว: พาดหัวเต็มความกว้าง 1-2 บรรทัด ไม่ตัดทิ้ง)
            head = CV._lines(ht, 34)
        head = head[:3]
        kick = CV._lines(P.clean_text(cap.get("kicker") or ""), 34)[:1]
        hs = _fit_size(head, W * 0.95, int(ph * (0.15 if n == 2 else 0.1)))
        ks = int(min(hs * 0.7, _fit_size(kick, W * 0.9, hs)))
        y = (k + 1) * ph - int(ph * 0.06)
        for ln in reversed(head):  # จากล่างขึ้นบน
            ev.append(CV._ev("Hook", P.ass_text(ln), f"\\an2\\pos({W // 2},{y})\\fs{hs}{CV._heavy()}\\c{P._ass_color(ORANGE)}"
                                                       f"\\bord{max(6, int(hs * 0.13))}\\shad{max(3, int(hs * 0.05))}"))
            y -= int(hs * 1.08)
        for ln in kick:
            ev.append(CV._ev("Hook", P.ass_text(ln), f"\\an2\\pos({W // 2},{y})\\fs{ks}{CV._heavy()}\\c&H00FFFFFF&"
                                                       f"\\bord{max(4, int(ks * 0.12))}\\shad{max(2, int(ks * 0.05))}"))
    if logo and Path(logo).exists():  # โลโก้เพจมุมซ้ายบน
        try:
            lg = Image.open(logo).convert("RGBA")
            lw = int(W * 0.1)
            lg = lg.resize((lw, max(1, int(lg.height * lw / lg.width))))
            canvas.paste(lg, (int(W * 0.03), int(W * 0.03)), lg)
        except Exception:
            logo = None
    if not (logo and Path(logo).exists()) and page:
        ps = int(W * 0.03)  # ชื่อเพจตัวเล็กๆ ไม่แย่งซีน
        ev.append(CV._ev("Hook", P.ass_text(page), f"\\an7\\pos({int(W * 0.04)},{int(W * 0.03)})\\fs{ps}{CV._heavy()}"
                                                     f"\\c{P._ass_color(ORANGE)}\\bord{max(3, ps // 8)}\\shad2"))
    base = out.with_name(out.stem + "_base.png")
    canvas.save(base)
    ass = out.with_name(out.stem + ".ass")
    CV._ass(W, H, ev, ass)
    try:
        P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", base.name, "-vf", P.ass_filter(ass.name),
               "-frames:v", "1", "-q:v", "2", out.name], cwd=out.parent)
    except Exception:
        canvas.save(out, quality=92)
