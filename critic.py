"""🗣 โหมดสรุปคลิป: เล่าแบบ "ดูแล้ววิจารณ์" + ตอบคำถามที่คลิปสัญญาไว้ + ความเห็นของช่อง (ธ.ค. 2026)
เดิม: คลิป "ถ้าดาวพฤหัสชนโลกจะเกิดอะไรขึ้น" พากย์จนจบโดยไม่ตอบ เพราะต้นฉบับ 3 นาทีถูกตัดก่อนเฉลย และ AI แค่แปลตาม · ท้ายคลิปเงียบ 9 วิ
1. look(): คลิปสัญญาว่าจะตอบอะไร ตอบไหม ถูกตัดจบไหม · ค้นเว็บหาคำตอบ/ข้อที่คลิปพูดเกินจริง (ค้นไม่ได้ → วิกิพีเดีย)
2. write(): บทใหม่ทั้งคลิป เปิดคำถาม → เล่าสิ่งสำคัญ → ตอบตรงๆ → วิจารณ์ → ความเห็นของเรา → ถามคนดู
3. faults(): ตรวจด้วยโค้ด + ให้ AI อีกตัวอ่านว่าได้คำตอบจริงไหม · ไม่ผ่าน = เขียนใหม่หนึ่งรอบ
⏱ เพดานรวม CAP วินาที (look ทำคู่กับขั้นเขียนบทเดิม) · AI ไม่ว่าง = ใช้บทเดิม แต่ไม่ปล่อยท้ายคลิปเงียบ"""
from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import pipeline as P

CAP = 110.0
CPS = 13.0  # วัดจากคลิปจริง: Paxa 13 · Edge เร็ว 10% 14.7 · ตัวอักษร (ไม่นับช่องว่าง) ต่อวินาที

LOOK = """Watch out for clickbait. A Thai channel wants to react to and review the video below. Read the title and the transcript.
Title: {title}
Length: {dur:.0f} s. The transcript's last words: "{last}"
Transcript:
{text}

Think about it like a sharp viewer and use web search to verify. "answer" is the most important field: explain step by step what really happens, the mechanism, and how it ends, with concrete numbers you are sure of, never "it depends" or "the video does not say". Then answer JSON only (no other text), all values in Thai except "query":
{{"kind": "funny (comedy skit, prank, fail, meme: people watch it to laugh)|knowledge|story|news|howto|opinion|other",
"promise": "คำถามหรือเรื่องที่ชื่อคลิป/ต้นคลิปสัญญาว่าจะตอบ (ประโยคเดียว)",
"answered": true or false (does the transcript itself really give that answer, concretely?),
"cut_off": true or false (does the video end in the middle, before its conclusion?),
"answer": "คำตอบตรงๆ ของ promise 3-5 ประโยค ลำดับเหตุการณ์ กลไก และจบยังไง (ถ้าคลิปไม่ได้ตอบ ให้ตอบจากความรู้ที่ค้นยืนยันแล้ว · เรื่องแต่ง/หนัง/อนิเมะ ห้ามเดาเนื้อเรื่องที่คลิปไม่ได้เล่า ให้เว้นว่าง)",
"facts": ["ข้อเท็จจริงเสริมที่คลิปไม่ได้บอกและยืนยันแล้ว สั้นๆ", "... ไม่เกิน 4 ข้อ"],
"doubts": ["จุดที่คลิปพูดผิด/เกินจริง/ข้ามไป พร้อมข้อมูลที่ถูก", "... ไม่เกิน 3 ข้อ ไม่มีก็เว้นว่าง"],
"query": "English Wikipedia article title that best helps to answer the promise"}}"""

WRITE = """คุณคือเจ้าของช่อง YouTube ไทยแนว "ดูคลิปนี้แล้วมาคุยกัน" คนฟังอยากได้คำตอบกับมุมมองของเรา ไม่ใช่คำแปลของคลิป
ชื่อคลิปต้นฉบับ: {title}
สิ่งที่คลิปสัญญาว่าจะตอบ: {promise}
คลิปต้นฉบับตอบเรื่องนี้เองไหม: {answered}
คำตอบ: {answer}
ข้อมูลเสริม ({sure}): {facts}
จุดที่น่าติ/คลิปข้ามไป: {doubts}
{want}
คำถอดเสียงต้นฉบับ (เลขท่อน · เวลา):
{text}

เขียนบทพากย์ใหม่ทั้งคลิป {n} ท่อน รวมประมาณ {ask} ตัวอักษร ท่อนละ 1-2 ประโยค ไม่เกิน {each} ตัวอักษร (hook กับ close ไม่เกิน 80) เรียงตามนี้
1. hook: 1 ท่อน ตั้งคำถามหรือภาพที่ชวนอึ้งที่สุด ห้ามขึ้นต้นด้วย "คลิปนี้"
2. fact: 2-3 ท่อน เฉพาะเรื่องที่น่าทึ่งที่สุดในคลิป ใช้ตัวเลข/ชื่อจริงจากคลิป ห้ามเล่าเรื่องที่คนรู้อยู่แล้ว
3. answer: 2 ท่อน เป็นหัวใจของคลิป ท่อนแรกเล่าว่าเกิดอะไรขึ้นก่อน คนในเหตุการณ์จะเห็นหรือเจออะไร ท่อนต่อมาเล่าช่วงพีคว่าจบยังไงและเพราะอะไร ตอบ "{promise}" ให้ชัดว่าเกิดอะไรขึ้น จบยังไง คนฟังต้องได้คำตอบโดยไม่ต้องเดา{gap}
4. critique: 1-2 ท่อน วิจารณ์ "เนื้อหา" ที่คลิปเล่า อ้างสิ่งที่คลิปพูดจริง ตรงไหนน่าเชื่อ ตรงไหนน่าสงสัย หรือมุมไหนที่คลิปมองข้าม ห้ามบ่นเรื่องคลิปสั้น/ตัดจบ/ไม่เฉลย
5. opinion: 1-2 ท่อน ความเห็นส่วนตัวของเราต่อ "ตัวเรื่อง" (ไม่ใช่ต่อคนทำคลิป) ขึ้นด้วยคำอย่าง "ส่วนตัวเรามองว่า" "ถ้าเป็นเรา" พร้อมเหตุผล เลือกข้างให้ชัด ไม่กลางๆ
6. close: 1 ท่อนสั้น ถามคนดูด้วยคำถามเฉพาะของเรื่องนี้ ที่ตอบได้ด้วยประโยคเดียว

กติกา
- คำถอดเสียงมาจากเครื่อง อาจถอดผิด นั่นไม่ใช่ความผิดของคลิป ห้ามติเรื่องนี้ และห้ามพูดคำว่า ทรานสคริปต์/คำถอดเสียง/บทความอ้างอิง/ข้อมูลเสริม ในบท
- ห้ามติเรื่องที่ไม่แน่ใจ ห้ามพูดขัดกันเอง เรื่องที่ยังไม่ได้ยืนยันให้พูดเผื่อไว้ (น่าจะ/ตามหลักแล้ว)
- ภาษาพูดลื่นๆ เหมือนเล่าให้เพื่อนฟัง แต่ละท่อนต่อกัน ไม่ซ้ำความ แทนตัวเองว่า "เรา" ห้ามใช้ ผม/ฉัน/บอส ห้ามลงท้าย ครับ/ค่ะ ห้ามอีโมจิ
- ตัวเลขเขียนให้อ่านง่าย · ห้ามแต่งข้อเท็จจริงที่ไม่มีในคลิปหรือในข้อมูลเสริม · เรื่องแต่ง/อนิเมะ ห้ามเดาเนื้อเรื่องที่ไม่ได้เล่า
- seg = ท่อนของคำถอดเสียงที่ภาพเข้ากับบทท่อนนั้นที่สุด · see = ภาพที่ควรเห็น ภาษาอังกฤษไม่เกิน 12 คำ เป็นสิ่งที่น่าจะมีในคลิป
{fix}
ตอบ JSON อย่างเดียว:
{{"title": "ชื่อคลิปภาษาไทยไม่เกิน 60 ตัวอักษร ชวนคลิกแต่ไม่หลอก", "summary": "สรุป 2-3 ประโยค รวมคำตอบและมุมมองของเรา",
"beats": [{{"role": "hook", "narration": "...", "seg": 0, "see": "..."}}]}}"""

JUDGE = """คำถาม: {promise}
บทพากย์: {story}

อ่านบทอย่างเดียวแล้วตอบ JSON: {{"got": true/false (บทตอบคำถามนี้ชัดๆ ไหม ไม่ใช่แค่ตั้งคำถามซ้ำหรือบอกให้ไปคิดเอง), "view": true/false (มีความเห็นส่วนตัวของผู้เล่าที่เลือกข้างและมีเหตุผลไหม), "odd": ["ประโยคที่ขัดกันเองในบท หรือผิดหลักความจริงชัดเจน พร้อมบอกว่าผิดตรงไหน (ไม่มี = เว้นว่าง · ความเห็น ตัวเลขประมาณ เรื่องสมมติ และสิ่งที่บอกว่า 'คลิปอ้างว่า' ไม่ต้องตรวจ)"], "why": "ขาดอะไร สั้นๆ"}}
ข้อมูลที่ยืนยันแล้วไว้เทียบ: {ref}"""

OPINION = re.compile(r"ส่วนตัว|เรามองว่า|เราคิดว่า|เรารู้สึก|เราว่า|ถ้าเป็นเรา|สำหรับเรา|เราเชื่อ|เราไม่ (?:เชื่อ|เห็นด้วย)|เราไม่เห็นด้วย|เราชอบ|เรากลัว")
META = re.compile(r"ทรานสคริป|ทรานสคลิป|คำถอดเสียง|transcript|บทความอ้างอิง|ข้อมูลเสริม|วิกิพีเดีย", re.I)
_n = lambda t: len(re.sub(r"\s", "", t or ""))


def _ground(pr: str, cap: float) -> tuple[dict, list[str]]:
    """ถาม Gemini แบบค้นเว็บจริง → (คำตอบ, ชื่อเว็บที่ใช้)"""
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("ไม่มีคีย์ Gemini")
    body = json.dumps({"contents": [{"role": "user", "parts": [{"text": pr}]}], "tools": [{"google_search": {}}],
                       "generationConfig": {"temperature": 0.2}}).encode()
    t0, err = time.time(), None
    ms = list(P.gemini_models() or P.GEMINI_FALLBACK)
    ms = [m for m in ms if "lite" in m][:2] + [m for m in ms if "lite" not in m][:1]
    for m in ms:
        left = cap - (time.time() - t0)
        if left < 6:
            break
        try:
            with P.gemini_quick(), P.gemini_deadline(min(left, 24)):
                c = (P._gemini_post(m, body, key).get("candidates") or [{}])[0]
            web = [str((x.get("web") or {}).get("title") or "") for x in (c.get("groundingMetadata") or {}).get("groundingChunks") or []]
            d = P._parse_json("".join(p.get("text", "") for p in (c.get("content") or {}).get("parts") or []))
            if d.get("promise"):
                return d, list(dict.fromkeys(w for w in web if w))[:5]
        except Exception as e:
            err = e
            print(f"🗣 ค้นเว็บด้วย {m} ไม่ได้:", str(e)[:90])
    raise err or RuntimeError("ค้นเว็บไม่ได้")


def look(segs: list[dict], title: str, dur: float, provider: str, cap: float = 60) -> dict:
    """คลิปสัญญาอะไร ตอบหรือยัง + ข้อมูลที่ค้นยืนยัน · {"web": [...]} ว่าง = ไม่ได้ยืนยันจากเว็บ"""
    t0 = time.time()
    text = "\n".join(s["text"] for s in segs)[:9000]
    pr = LOOK.format(title=title[:200] or "-", dur=dur, last=" ".join(s["text"] for s in segs[-2:])[-160:], text=text)
    d, web = {}, []
    if provider == "gemini":
        try:
            d, web = _ground(pr, cap * .7)
        except Exception as e:
            print("🗣 ค้นเว็บไม่ได้:", str(e)[:100])
    if not d:
        d = _ask(pr.replace("use web search to verify", "use only what you are certain of"), provider, max(12, cap - (time.time() - t0)), True)
    if not web and d.get("kind") != "story" and d.get("query"):  # ค้นเว็บไม่ได้ → วิกิพีเดียช่วยยืนยัน
        try:
            import source as SRC
            a = P.run_cap(12, SRC._wiki_article, "en", str(d["query"])[:80], 5000)
            if a:
                d["wiki"], web = a["text"][:3500], ["Wikipedia: " + a["title"]]
        except Exception as e:
            print("🗣 เปิดวิกิพีเดียไม่ได้:", str(e)[:80])
    d["web"] = web
    print("🗣 คำตอบที่หามาได้:", str(d.get("answer"))[:600])
    print(f"⏱ 🗣 คลิปสัญญา: {str(d.get('promise'))[:80]} · ต้นฉบับตอบ: {d.get('answered')} · ตัดจบกลางคัน: {d.get('cut_off')} · ยืนยันจาก {len(web)} แหล่ง · {time.time() - t0:.0f} วิ")
    return d


def _ask(pr: str, provider: str, cap: float, big: bool = False) -> dict:
    """big = ถามรุ่นใหญ่กับรุ่นเล็กพร้อมกัน รุ่นใหญ่ทันเวลา = ใช้ (เขียนดีกว่า) · Gemini ไม่ตอบ → AI ในคอม"""
    if provider != "gemini":
        return P._parse_json(P.run_cap(cap, P.ask_ai, provider, pr))
    import eppick as EP
    t0 = time.time()
    ex = ThreadPoolExecutor(2)
    lo = ex.submit(EP._gem, pr, None, cap)
    hi = ex.submit(EP._gem, pr, None, min(cap, 42), 40, True) if big else None
    ex.shutdown(wait=False)
    for f, sec in ((hi, 43), (lo, cap)):
        if f:
            try:
                return f.result(timeout=max(1, min(sec, cap) - (time.time() - t0) + (1 if f is lo else 0)))
            except Exception as e:
                err = e
    import eyes as EY
    if EY.ready():
        return P._parse_json(EY.ask(pr, None, timeout=60))
    raise err


def faults(d: dict, chars: int, answer: bool) -> list[str]:
    """ปัญหาของบทที่ตรวจได้ด้วยโค้ด (ว่าง = ผ่าน)"""
    b = [x for x in d.get("beats") or [] if isinstance(x, dict) and _n(x.get("narration")) >= 12]
    out, roles = [], [str(x.get("role")) for x in b]
    if len(b) < 5:
        out.append(f"มีแค่ {len(b)} ท่อน ต้องอย่างน้อย 6")
    tot = sum(_n(x["narration"]) for x in b)
    if tot < .8 * chars:
        out.append(f"บทสั้นไป ได้ {tot} จาก {chars} ตัวอักษร")
    if tot > 1.3 * chars:
        out.append(f"บทยาวไป ได้ {tot} จาก {chars} ตัวอักษร ให้ตัดท่อน " + " ".join(f"{i}({_n(x['narration'])})" for i, x in enumerate(b, 1) if _n(x["narration"]) > chars / len(b)) + " ให้สั้นลง")
    if answer and "answer" not in roles:
        out.append("ไม่มีท่อน answer ที่ตอบคำถาม")
    elif answer and sum(_n(x["narration"]) for r, x in zip(roles, b) if r == "answer") < .2 * chars:
        out.append(f"ท่อน answer ตอบห้วนไป ต้องเล่ารวมอย่างน้อย {int(.24 * chars)} ตัวอักษร: เกิดอะไรก่อน แล้วจบยังไง เพราะอะไร")
    if "critique" not in roles:
        out.append("ไม่มีท่อน critique ที่วิจารณ์คลิป")
    if not any(r in ("opinion", "critique") and OPINION.search(x["narration"]) for r, x in zip(roles, b)):
        out.append('ไม่มีความเห็นส่วนตัวที่พูดชัดๆ เช่น "ส่วนตัวเรามองว่า"')
    if any(re.search(r"(?<![ก-๙])(?:ผม|ฉัน|ดิฉัน|บอส)(?![ก-๙])", x["narration"]) for x in b):
        out.append("ใช้คำว่า ผม/ฉัน/บอส ให้ใช้ เรา")
    if sum(bool(re.search(r"ไม่ได้(?:เฉลย|ตอบ|บอก)|ตัดจบ|กลางคัน", x["narration"])) for x in b) > 1:
        out.append("พูดเรื่องคลิปไม่เฉลย/ตัดจบซ้ำหลายท่อน ให้เหลือครั้งเดียว ที่เหลือใช้เล่าคำตอบกับมุมมอง")
    if any(META.search(x["narration"]) for x in b):
        out.append("พูดถึงทรานสคริปต์/บทความอ้างอิง ซึ่งคนดูไม่เห็น ให้ตัดออก")
    return out


def _place(b: list[dict], segs: list[dict], dur: float) -> list[dict]:
    """บทแต่ละท่อน → ช่วงเวลาในต้นฉบับ เรียงไปข้างหน้า ไม่ทับกัน (หน้าแก้บทเรียงตามเวลา) · ภาพจริงให้ขั้นเลือกภาพจับคู่จาก see อีกที"""
    dur = max(.8 * dur, dur - 1.5)  # ท้ายต้นฉบับมักเฟดดำ
    need = [_n(x["narration"]) / CPS + 1.2 for x in b]
    k = min(1.0, .97 * dur / sum(need))  # ต้นฉบับสั้นกว่าบท → บีบช่วงลง ตัวตัดต่อยืดภาพให้เอง
    need = [max(1.2, v * k) for v in need]
    out, at = [], 0.0
    for i, x in enumerate(b):
        try:
            want = float(segs[max(0, min(len(segs) - 1, int(x.get("seg") or 0)))]["start"])
        except (TypeError, ValueError):
            want = at
        a = max(at, min(want, dur - sum(need[i:])))
        e = min(dur, a + need[i])
        out.append({"start": round(a, 2), "end": round(e, 2), "narration": P.clean_text(str(x["narration"])), "role": str(x.get("role") or ""),
                    **({"see": str(x["see"])[:120]} if x.get("see") else {})})
        at = e
    return out


def quiet_tail(plan: dict, foreign: bool) -> None:
    """ช่วงเปิดเสียงต้นฉบับ: ห้ามอยู่ท้ายคลิป (จบแบบเงียบ/ค้าง) · ต้นฉบับภาษาอื่นไม่มีซับไทย คนดูฟังไม่รู้เรื่อง → ไม่ใช้"""
    c = plan.get("clips") or []
    if foreign and any(not P.keeps_original(x) for x in c):
        c[:] = [x for x in c if not P.keeps_original(x)]
    while len(c) > 1 and P.keeps_original(c[-1]):
        c.pop()


def improve(plan: dict, segs: list[dict], title: str, dur: float, target: float, provider: str, info: dict | None, want: str = "", cap: float = CAP) -> bool:
    """เขียนบทใหม่แบบวิจารณ์ลงใน plan · False = ใช้บทเดิม"""
    t0 = time.time()
    left = lambda: cap - (time.time() - t0)
    foreign = len(re.findall(r"[ก-๙]", " ".join(s["text"] for s in segs))) < 20
    d = info or {}
    ok = False
    try:
        if not d.get("promise"):
            raise RuntimeError("วิเคราะห์คลิปไม่ได้")
        secs = max(35.0, min(float(target), 180.0))
        chars = int(secs * CPS * .93)
        n = max(8, min(16, round(chars / 95)))
        ans = str(d.get("answer") or "").strip()
        txt = "\n".join(f"[{i}] {s['start']:.0f}s {s['text']}" for i, s in enumerate(P.merge_segments(segs, 160)))[:12000]
        sg = P.merge_segments(segs, 160)
        gap = ""
        if ans and not d.get("answered"):
            gap = "\n   (ต้นฉบับ" + ("ถูกตัดจบก่อนเฉลย" if d.get("cut_off") else "ไม่ได้ตอบเรื่องนี้") + " ให้บอกแค่ครั้งเดียวทั้งบท สั้นๆ เช่น 'คลิปไม่ได้เฉลย เราลองหาคำตอบให้' แล้วเล่าคำตอบข้างบนให้ครบ)"
        elif not ans:
            gap = "\n   (คลิปไม่ได้บอกตอนจบ และเรายืนยันไม่ได้ ให้บอกตรงๆ ว่าคลิปไม่ได้เล่าต่อ แล้วสรุปสิ่งที่รู้แน่ๆ ห้ามเดา)"
        base = dict(title=title[:200] or "-", promise=str(d["promise"])[:200], answered="ตอบแล้ว" if d.get("answered") else "ไม่ได้ตอบ",
                    answer=ans or "(ไม่มีข้อมูลยืนยัน)", sure="ถ้าขัดกับบทความอ้างอิงข้างล่าง ให้ยึดบทความ" if d.get("wiki") else "ค้นเว็บยืนยันแล้ว" if d.get("web") else "ยังไม่ได้ยืนยันจากเว็บ ใช้เฉพาะที่แน่ใจ และพูดแบบเผื่อไว้ เช่น ตามหลักแล้ว",
                    facts=" | ".join(map(str, d.get("facts") or [])) + (("\nบทความอ้างอิง: " + d["wiki"]) if d.get("wiki") else "") or "-",
                    doubts=" | ".join(map(str, d.get("doubts") or [])) or "- (หาเองจากคำถอดเสียง)",
                    want=f"ความเห็นที่เจ้าของช่องฝากไว้ ต้องอยู่ในท่อน opinion ตามความหมายเดิม: {want.strip()[:500]}\n" if want.strip() else "",
                    text=txt, n=n, ask=int(chars * 1.12), each=int(chars / n * 1.5), gap=gap)
        best, bad, fix, miss = None, ["x"] * 99, "", 1e9
        for turn in range(3):
            if left() < 14:
                break
            got = _ask(WRITE.format(**base, fix=fix), provider, min(left(), 46), big=not turn)
            for x in got.get("beats") or []:
                if isinstance(x, dict):
                    x["narration"] = re.sub(r"\s*(?:ครับ|ค่ะ|คะ)(?=[\s?!.,]|$)", "", str(x.get("narration") or "")).strip()
            f = faults(got, chars, bool(ans))
            if not f and left() > 10:  # 👀 ให้ AI อีกตัวอ่านเฉพาะบท: ได้คำตอบจริงไหม
                try:
                    v = _ask(JUDGE.format(promise=base["promise"], ref=(ans + " " + str(d.get("wiki") or base["facts"]))[:2500], story=" ".join(str(x.get("narration")) for x in got["beats"])[:4000]), provider, min(16, left()))
                    if ans and v.get("got") is False:
                        f.append("คนอ่านบอกว่ายังไม่ได้คำตอบ: " + str(v.get("why"))[:120])
                    f += ["ประโยคนี้ผิด/ขัดกันเอง: " + str(o)[:160] for o in (v.get("odd") or [])[:2] if len(str(o)) > 12]
                    if v.get("view") is False:
                        f.append("ความเห็นส่วนตัวยังไม่ชัด: " + str(v.get("why"))[:120])
                except Exception:
                    pass
            off = abs(sum(_n(x.get("narration")) for x in got.get("beats") or [] if isinstance(x, dict)) - chars)
            if (len(f), off) < (len(bad), miss):  # ผ่านเท่ากัน → เอาอันที่ความยาวใกล้เป้ากว่า
                best, bad, miss = got, f, off
            if not f:
                break
            print("🗣 บทยังไม่ผ่าน แก้อีกรอบ:", " · ".join(f)[:240])
            fix = "\nรอบก่อนมีปัญหา ต้องแก้ให้หมด: " + " · ".join(f) + "\nบทรอบก่อน: " + json.dumps(got.get("beats"), ensure_ascii=False)[:5000]
        if best and not any(x.startswith(("มีแค่", "ไม่มีท่อน answer")) for x in bad):
            b = [x for x in best["beats"] if isinstance(x, dict) and _n(x.get("narration")) >= 12][:18]
            plan["clips"] = _place(b, sg, dur)
            for k in ("title", "summary"):
                if str(best.get(k) or "").strip():
                    plan[k] = P.clean_text(str(best[k]))[:400]
            if want.strip():
                P.put_opinion(plan["clips"], want, provider)
            plan["critic"] = {"promise": base["promise"], "answered": bool(d.get("answered")), "cut_off": bool(d.get("cut_off")), "web": d.get("web") or [], "left": bad if bad != ["x"] * 99 else []}
            if not d.get("answered") and ans and (d.get("wiki") or not d.get("web")):
                plan["check"] = "🗣 คลิปต้นฉบับไม่ได้เฉลยเอง AI ตอบให้จากความรู้ทั่วไปและยังค้นเว็บยืนยันไม่ได้ ช่วยอ่านท่อนที่ตอบก่อนลงคลิป"
            ok = True
            print(f"⏱ 🗣 เขียนบทแบบวิจารณ์ {len(b)} ท่อน ~{P.est_seconds(plan['clips']):.0f} วิ · รอบที่ {turn + 1} · {time.time() - t0:.0f} วิ")
    except Exception as e:
        print("🗣 เขียนบทแบบวิจารณ์ไม่ได้ (ใช้บทเดิม):", str(e)[:160] or type(e).__name__)
    quiet_tail(plan, foreign)
    return ok


def run(segs: list[dict], title: str, dur: float, target: float, provider: str, want: str, base, tick=None, fun=None) -> dict:
    """base() = ตัวเขียนบทเดิม (ดูทั้งคลิป) ทำคู่กัน: คลิปที่มีคำพูดพอ → เสร็จพร้อมๆ กัน · คลิปแทบไม่มีคำพูด → เอาสิ่งที่ AI เห็นจากบทเดิมมาวิจารณ์ต่อ
    บทเดิมล่มแต่บทวิจารณ์ผ่าน = ใช้บทวิจารณ์ · บทวิจารณ์ไม่ผ่าน = บทเดิม"""
    if provider == "none":
        return base()
    t0, thin = time.time(), sum(_n(s["text"]) for s in segs) < 220
    new: dict = {}

    def work(sg, cap):
        info = look(sg, title, dur, provider, cap * .45)
        if fun and str(info.get("kind") or "").startswith("funny"):  # 🤣 คลิปพูดเยอะแต่เป็นคลิปฮา → แบบปั่น
            p = fun()
            if p:
                new.update(p)
                return True
        return improve(new, sg, title, dur, target, provider, info, want, cap * .8)
    ex = ThreadPoolExecutor(1)
    fut = None if thin else ex.submit(work, segs, CAP)
    err, plan = None, None
    try:
        plan = base()
    except Exception as e:
        if not fut:
            raise
        err = e
    if thin and plan:
        seen = [{"start": c["start"], "end": c["end"], "text": c["narration"]} for c in plan["clips"] if (c.get("narration") or "").strip()]
        t0 = time.time()
        fut = ex.submit(work, seen, 80.0) if seen else None
    ok = False
    if fut:
        if tick:
            tick("🗣 เขียนบทวิจารณ์ + ความเห็น และเช็กว่าตอบคำถามครบ")
        try:
            ok = fut.result(timeout=max(5, (80 if thin else CAP + 15) - (time.time() - t0)))
        except Exception as e:
            print("🗣 บทวิจารณ์ไม่ทัน (ใช้บทเดิม):", str(e)[:120] or type(e).__name__)
    ex.shutdown(wait=False)
    if ok:
        return {**{k: v for k, v in (plan or {}).items() if k != "note"}, **new}
    if err:
        raise err
    quiet_tail(plan, len(re.findall(r"[ก-๙]", " ".join(s["text"] for s in segs))) < 20)
    plan["note"] = (str(plan.get("note") or "") + " · 🗣 AI ไม่ว่าง ยังไม่ได้ใส่บทวิจารณ์/ความเห็นแบบเต็ม กด 🔁 ลองใหม่ได้").strip(" ·")
    return plan
