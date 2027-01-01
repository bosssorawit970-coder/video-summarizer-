"""📝 ตรวจบทก่อนพากย์: ช่วงเปิด · ช่วงยืด · ข้อมูลผิด/ไม่มีที่มา · มุมมองของช่อง → ประโยคแก้ให้บอสกดเลือก
อ่านอย่างเดียว ไม่แก้บทเอง · ไม่ใช้เครดิตเสียง · ถาม AI 2 เรื่องพร้อมกัน (เรียบเรียง + ค้นเว็บเช็กข้อเท็จจริง) เพดานรวม 60 วิ
ทุกจุดแก้ต้องอ้างข้อความที่มีอยู่ในบทจริงแบบตรงตัว อ้างผิด = ทิ้ง (กัน AI แก้ผิดที่)"""
from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import pipeline as P

CAP = 60
MAX = 24000  # ตัวอักษร (คลิปยาวราว 25 นาที)

EDIT = """คุณเป็นบรรณาธิการบทของช่อง YouTube เล่าเรื่องภาษาไทย บทนี้จะเอาไปพากย์เป็น{kind}
หน้าที่: หาเฉพาะจุดที่ทำให้คนเลื่อนหนีหรือตามเรื่องไม่ทันจริงๆ แล้วเสนอประโยคแก้ ห้ามจับผิดเรื่องเล็ก บทดีอยู่แล้วให้ตอบรายการว่าง
{rules}
บท:
<<<
{text}
>>>

ตอบ JSON อย่างเดียว:
{{"open": {{"level": "ดี|พอใช้|อ่อน", "why": "เหตุผลสั้นๆ 1 ประโยค", "old": "ประโยคเปิดเดิม คัดลอกตรงตัวจากต้นบท", "new": ["ประโยคเปิดใหม่", "...", "..."]}},
 "edits": [{{"kind": "ยืด|วกวน|เข้าใจยาก|ซ้ำ", "old": "ข้อความเดิม คัดลอกตรงตัวจากบท", "new": "ข้อความใหม่ (ว่าง = ตัดทิ้ง)", "why": "เหตุผลสั้นๆ"}}],
 "gaps": [{{"after": "ข้อความที่ควรปูทางต่อท้าย คัดลอกตรงตัวจากบท", "miss": "คนดูยังไม่รู้อะไร เช่น ทำไมเขาถึงแค้น", "new": "1-2 ประโยคสั้นที่ปูทางให้เข้าใจ"}}],
 "view": {{"has": true, "after": "", "new": "", "why": ""}}}}

กติกา
- "old" และ "after" ต้องคัดลอกจากบททุกตัวอักษร ห้ามย่อ ห้ามใส่ ... ยาว 10-300 ตัวอักษร
- open.new 3 แบบต่างมุมกัน: คำถามค้างคา / ข้อเท็จจริงที่น่าทึ่งที่สุดในบท / เข้ากลางเหตุการณ์ · ยาวใกล้เคียงของเดิม ต้องต่อกับประโยคถัดไปได้
- edits ห้ามตัดหรือย่อเพียงเพื่อให้เร็วขึ้น ห้ามตัดประโยคที่บอกสาเหตุหรือปูเรื่อง คนดูต้องมีเวลาคิดตาม
- edits ไม่เกิน {n} จุด เลือกที่คุ้มที่สุด ข้อความใหม่ต้องสั้นลงหรือเท่าเดิม
- gaps = จุดที่เรื่องกระโดด คนที่ไม่เคยรู้เรื่องมาก่อนจะงง (บอกผลแต่ไม่บอกสาเหตุ ตัวละครโผล่มาโดยไม่แนะนำ แรงจูงใจไม่สมเหตุผล) ไม่เกิน 3 จุด เรียงจุดที่งงที่สุดก่อน ไม่มี = รายการว่าง
  ไล่ถามทุกเหตุการณ์ใหญ่ (แค้น ทรยศ ล้างแค้น สร้างโลก เปลี่ยนฝ่าย ได้พลัง ตาย) ว่า "ทำไมเขาถึงทำ และทำได้ยังไง" ถ้าบทตอบแค่ครึ่งประโยค
  เช่น "แค้นเพราะลูกเมียตาย เลยสร้างโลกใหม่" = เรื่องกระโดด ต้องชี้ เพราะไม่ได้เล่าว่าเกิดอะไรกับลูกเมีย และไปเรียนรู้วิธีสร้างโลกมาจากไหน
  new ใช้ได้เฉพาะข้อเท็จจริงที่อยู่ในบท ถ้าต้องใช้ข้อมูลนอกบท ให้ new ว่าง แล้วบอกใน miss ว่าควรหาเรื่องอะไรมาเล่าเพิ่ม
- view = บทมีความเห็นหรือบทวิเคราะห์ของผู้เล่าเองหรือยัง (ไม่ใช่แค่เล่าข้อมูล) ถ้ายัง ให้เสนอ 1 ประโยคแทรกหลังข้อความ "after" แทนตัวเองว่า "เรา"
- ห้ามเพิ่มข้อเท็จจริงใหม่ที่ไม่มีในบท ห้ามเปลี่ยนชื่อคน ตัวเลข ปี · ภาษาพูดธรรมชาติ ไม่มีอีโมจิ"""

FACT = """ตรวจข้อเท็จจริงในบทวิดีโอนี้ด้วยการค้นเว็บ เลือกข้อที่ถ้าผิดแล้วเสียหายที่สุดไม่เกิน {n} ข้อ (ปี ตัวเลข ชื่อ ใครทำอะไร)
บท:
<<<
{text}
>>>

ตอบ JSON อย่างเดียว ไม่มีข้อความอื่น:
{{"checked": จำนวนข้อที่ค้นแล้ว, "bad": [{{"old": "ข้อความในบท คัดลอกตรงตัว 10-300 ตัวอักษร", "verdict": "ผิด|ไม่พบที่มา", "note": "ข้อมูลที่ถูกคืออะไร สั้นๆ", "new": "ข้อความแก้แล้ว ใช้แทน old ได้ทันที (ไม่พบที่มา = ว่าง)", "src": "ชื่อเว็บที่ยืนยัน"}}]}}
ใส่ใน bad เฉพาะข้อที่ผิดหรือไม่พบที่มา · "ผิด" ต้องมีเว็บยืนยันชัดเจนเท่านั้น ไม่แน่ใจให้ใส่ "ไม่พบที่มา" · ความเห็นหรือสำนวนเล่าเรื่องไม่ต้องตรวจ"""


def _u16(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def _find(text: str, old: str) -> tuple[int, int] | None:
    """ตำแหน่งข้อความในบท (ต่างกันได้แค่ช่องว่าง/ขึ้นบรรทัด) · ไม่เจอหรือเจอหลายที่ = None"""
    parts = str(old or "").strip().strip('"“”').split()
    if not parts or len("".join(parts)) < 6:
        return None
    m = list(re.finditer(r"\s+".join(map(re.escape, parts)), text))
    return m[0].span() if len(m) == 1 else None


def _clean(s, n: int = 400) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().strip('"“”')[:n]


def _edit(text: str, long: bool, left: float) -> dict:
    try:
        import ytstats as YS
        rules = YS.prompt_rules()
    except Exception:
        rules = ""
    with P.gemini_deadline(left):
        return P._parse_json(P.ask_ai("gemini", EDIT.format(
            kind="คลิปยาว เปิดเรื่อง 30 วินาทีแรกสำคัญที่สุด" if long else "คลิปสั้นแนวตั้ง 3 วินาทีแรกสำคัญที่สุด",
            rules=rules, text=text, n=8 if long else 4)))


def _facts(text: str, long: bool, left: float) -> tuple[dict, list[dict]]:
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("ยังไม่มีคีย์ Gemini")
    body = json.dumps({"contents": [{"role": "user", "parts": [{"text": FACT.format(text=text, n=10 if long else 5)}]}],
                       "tools": [{"google_search": {}}], "generationConfig": {"temperature": 0.1}}).encode()
    err: Exception | None = None
    with P.gemini_deadline(left):
        for model in (P.gemini_models() or P.GEMINI_FALLBACK)[:3]:
            if (P._time_left() or 0) < 6:
                break
            try:
                c = (P._gemini_post(model, body, key).get("candidates") or [{}])[0]
                src = []
                for ch in (c.get("groundingMetadata") or {}).get("groundingChunks") or []:
                    w = ch.get("web") or {}
                    if str(w.get("uri") or "").startswith("https://") and w.get("title") and w["title"] not in [x["title"] for x in src]:
                        src.append({"title": str(w["title"])[:60], "url": w["uri"]})
                if not src:  # ไม่ได้ค้นเว็บจริง = ตอบจากความจำ ไม่นับ
                    raise RuntimeError("AI ไม่ได้ค้นเว็บ")
                return P._parse_json("".join(p.get("text", "") for p in (c.get("content") or {}).get("parts") or [])), src
            except Exception as e:
                err = e
                print(f"📝 เช็กข้อมูลด้วย {model} ไม่ได้:", str(e)[-140:])
    raise err or TimeoutError("เกินเวลา")


def check(text: str, long: bool = False) -> dict:
    """→ {open, items:[{id, group, kind, a, b, old, new, why, src, on}], view, facts:{ok, checked, sources}}
    a/b = ตำแหน่งแบบ UTF-16 (นับเหมือนในหน้าเว็บ) · on = เลือกไว้ให้ก่อน"""
    t0 = time.time()
    text = text[:MAX]
    ex = ThreadPoolExecutor(2)
    fe, ff = ex.submit(_edit, text, long, CAP - 5), ex.submit(_facts, text, long, CAP - 5)
    ex.shutdown(wait=False)

    def got(f):
        try:
            return f.result(timeout=max(1, CAP - (time.time() - t0)))
        except Exception as e:
            print("📝 ตรวจบท:", type(e).__name__, str(e)[-140:])
            return None
    ed, fc = got(fe), got(ff)
    if not isinstance(ed, dict) and not fc:
        raise RuntimeError("AI ตอบไม่ได้ตอนนี้ ลองใหม่อีกครั้ง หรือทำคลิปต่อได้เลย")
    ed = ed if isinstance(ed, dict) else {}
    used: list[tuple[int, int]] = []
    items: list[dict] = []

    def add(group, kind, old, new, why, on, src=None):
        sp = _find(text, old)
        new = _clean(new)
        if not sp or any(a < sp[1] and sp[0] < b for a, b in used) or new == _clean(text[sp[0]:sp[1]]):
            return None
        used.append(sp)
        items.append({"id": len(items), "group": group, "kind": kind, "a": _u16(text[:sp[0]]), "b": _u16(text[:sp[1]]),
                      "old": text[sp[0]:sp[1]], "new": new, "why": _clean(why, 160), "on": on, **({"src": src} if src else {})})
        return items[-1]
    facts = {"ok": bool(fc), "checked": 0, "sources": []}
    if fc:
        d, src = fc
        facts["sources"] = src[:6]
        try:
            facts["checked"] = max(0, min(20, int(d.get("checked") or 0)))
        except (TypeError, ValueError):
            pass
        for x in [x for x in (d.get("bad") or []) if isinstance(x, dict)][:10]:
            name = _clean(x.get("src"), 60).lower()
            hit = next((s for s in src if name and (name in s["title"].lower() or s["title"].lower() in name)), None)
            wrong = x.get("verdict") == "ผิด" and hit and _clean(x.get("new"))
            it = add("fact", "ข้อมูลน่าจะผิด" if wrong else "ยังไม่พบที่มา", x.get("old"), x.get("new") if wrong else "", x.get("note"), bool(wrong), hit)
            if it and not wrong:
                it["look"] = True  # ให้บอสดูเอง ไม่มีประโยคแก้ (ห้ามตีความว่าตัดทิ้ง)
    o = ed.get("open") if isinstance(ed.get("open"), dict) else {}
    opening = None
    sp = _find(text, o.get("old"))
    if sp and not text[:sp[0]].strip():
        news = list(dict.fromkeys(n for n in (_clean(x, 260) for x in (o.get("new") or []) if isinstance(x, str)) if len(n) > 8))[:3]
        opening = {"level": o.get("level") if o.get("level") in ("ดี", "พอใช้", "อ่อน") else "", "why": _clean(o.get("why"), 160),
                   "a": _u16(text[:sp[0]]), "b": _u16(text[:sp[1]]), "old": text[sp[0]:sp[1]], "new": news}
    for x in [x for x in (ed.get("edits") or []) if isinstance(x, dict)][:8]:
        if len(_clean(x.get("new"))) <= len(_clean(x.get("old"))) * 1.15:
            add("edit", _clean(x.get("kind"), 20) or "ยืด", x.get("old"), x.get("new"), x.get("why"), True)
    for x in [x for x in (ed.get("gaps") or []) if isinstance(x, dict)][:3]:  # 🧩 เรื่องกระโดด: เติมประโยคปูทาง (ไม่ติ๊กให้ก่อน)
        sp, br = _find(text, x.get("after")), _clean(x.get("new"), 260)
        if not sp or not _clean(x.get("miss")):
            continue
        old = text[sp[0]:sp[1]]
        it = add("edit", "ควรปูทางก่อน", old, f"{old} {br}" if br else "", x.get("miss"), False)
        if it and not br:
            it["look"] = True
    v = ed.get("view") if isinstance(ed.get("view"), dict) else {}
    view = {"has": bool(v.get("has", True))}
    sp = None if view["has"] else _find(text, v.get("after"))
    if sp and _clean(v.get("new")):
        view.update(at=_u16(text[:sp[1]]), after=text[sp[0]:sp[1]][-60:], new=_clean(v["new"], 260))
    items.sort(key=lambda x: x["a"])
    print(f"⏱ 📝 ตรวจบท {len(text)} ตัวอักษร · แก้ {sum(x['group'] == 'edit' for x in items)} · ข้อมูล {sum(x['group'] == 'fact' for x in items)}"
          f"{'' if fc else ' (ค้นเว็บไม่ได้)'} · {time.time() - t0:.1f} วิ")
    return {"open": opening, "items": items, "view": view, "facts": facts, "edited": bool(ed), "sec": round(time.time() - t0)}
