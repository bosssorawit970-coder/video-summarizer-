"""🔎 ตรวจคำค้นภาพกับบท (ธ.ค. 2026)
คำค้นที่มาจาก AI รุ่นเล็กในคอม (Gemini ช้า/ล่ม และรุ่นใหญ่ใช้ไม่ได้) หรือคำค้นที่มีพิรุธ (ปีที่บทไม่ได้พูด · ซ้ำกับฉากอื่น · ไม่ใช่อังกฤษ)
→ ให้ AI แปลประโยคไทยก่อน แล้วบอกว่าคนดูควรเห็นอะไร จึงค่อยเขียนคำค้น (แปลก่อน = เข้าใจผิดน้อยกว่ามาก)
⏱ Gemini ตอบปกติและไม่มีพิรุธ = 0 วิ · ต้องตรวจ = ราว 10–50 วิ เพดาน 75 วิ (คลิปยาว 150 วิ) · พลาด = ใช้คำค้นเดิม"""
from __future__ import annotations

import re
import time

import pipeline as P

PROMPT = """You are the photo researcher of a Thai short documentary. Read the WHOLE Thai story first, then find one photo per scene.
Title: {title}
{facts}{story}

Do this for scene {ids}:
- "en": the Thai sentence translated to plain English (max 20 words)
- "see": the ONE concrete thing a viewer should see in this scene (max 8 words). It must be named or clearly meant in that sentence.
  If a Thai word has two meanings (a fruit and a bird, a sibling and a prefix), use the meaning that fits this sentence and this story.
- "search": 2-4 English words that a photo of that thing would be tagged with: visible nouns and looks only ("kiwi bird forest", "sliced kiwi fruit"),
  never what happened to it (not "kiwi fruit renamed after bird"). No commas. A real person, place, event, film or product: its exact English name.
  Never a name, country or year that the story does not mention. An abstract sentence: something concrete from the story's subject.
  A story set in the past: say the era ("old wooden sailing ship", "vintage classroom"), so no modern photo turns up.
Every scene needs a different search.
Reply JSON only: {{"scenes": [{{"id": 1, "en": "...", "see": "...", "search": "..."}}]}}"""

_YEAR = re.compile(r"\b(1[0-9]\d\d|20\d\d)\b")
_DIGIT = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")


def _key(q: str) -> str:
    return " ".join(sorted(set(re.findall(r"[a-z0-9]+", q.lower()))))


def tidy(q: str, script: str = "") -> str:
    """คำค้นสะอาด: อังกฤษล้วน ไม่มีจุลภาค ไม่เกิน 6 คำ · ตัดปีที่บทไม่ได้พูด (พ.ศ. เทียบให้)"""
    q = re.sub(r"[^A-Za-z0-9À-ɏ'\-\s]", " ", str(q or ""))
    if script:
        said = {int(y) for y in re.findall(r"\d{4}", script.translate(_DIGIT))}
        said |= {y - 543 for y in said}
        q = _YEAR.sub(lambda m: m.group(0) if int(m.group(0)) in said else " ", q)
    words = q.split()
    return " ".join(words[:6]).strip(" -'")[:60]


def doubt(scenes: list[dict]) -> list[int]:
    """ฉากที่คำค้นมีพิรุธ (ไม่ใช้ AI · 0 วิ)"""
    script = " ".join(str(s.get("narration") or "") for s in scenes)
    out, seen = [], set()
    for i, s in enumerate(scenes):
        q = str(s.get("search") or "")
        k = _key(q)
        if not q.strip() or s.get("generic") or s.get("_loc") or re.search(r"[^\x00-\u024f\u2010-\u201f]", q) \
                or k in seen or tidy(q, script) != tidy(q):
            out.append(i)
        seen.add(k)
    return out


def ask(title: str, lines: list[str], ids: list[int], facts: str = "", provider: str = "gemini") -> dict[int, dict]:
    """ถาม 1 ครั้ง → {ฉาก: {"en","see","search"}}"""
    story, near = "", set()
    if len(lines) <= 40:
        near = set(range(len(lines)))
    else:  # คลิปยาว: ให้อ่านเฉพาะช่วงรอบๆ (คำสั่งยาวเกิน AI ในคอมช้า)
        near = {k for i in ids for k in range(max(0, i - 3), min(len(lines), i + 4))}
    story = "\n".join(f"Scene {k + 1}: {str(lines[k])[:260]}" for k in sorted(near))
    q = PROMPT.format(title=title or "-", facts=(facts.strip() + "\n") if facts.strip() else "",
                      story=story, ids=", ".join(str(i + 1) for i in ids))
    # เลือก Ollama ไว้ = ไม่ส่งบทออกนอกเครื่อง
    d = P._parse_json(P._ask_local(q, 90) if provider == "ollama" else P._ask_gemini(q, lite_first=True))
    script, out = " ".join([title, facts, *map(str, lines)]), {}
    for x in d.get("scenes") or []:
        try:
            i = int(re.findall(r"\d+", str(x.get("id")))[0]) - 1
        except (IndexError, AttributeError):
            continue
        q = tidy(x.get("search"), script)
        if i in ids and len(q) >= 3:
            out[i] = {"en": str(x.get("en") or "").strip()[:200], "see": str(x.get("see") or "").strip()[:100], "search": q}
    return out


def fix(plan: dict, facts: str = "", say=lambda m: None, cap: float | None = None,
        provider: str = "gemini") -> int:
    """🔎 ตรวจคำค้นทั้งคลิป → แก้ search/image ของฉากที่ไม่น่าไว้ใจ · คืนจำนวนฉากที่คำค้นเปลี่ยน"""
    scenes = plan.get("scenes") or []
    todo = doubt(scenes)
    local = any(s.get("_loc") for s in scenes)
    for s in scenes:
        s.pop("_loc", None)
    if not todo:
        return 0
    cap = cap or (75 if len(scenes) <= 20 else 150)
    t0, n, lines = time.time(), 0, [str(s.get("narration") or "") for s in scenes]
    used = {_key(str(s.get("search") or "")) for i, s in enumerate(scenes) if i not in todo}
    say(f"🔎 ตรวจคำค้นภาพกับบท ({len(todo)} ฉาก)")
    for g in range(0, len(todo), 15):
        left = cap - (time.time() - t0)
        if left < 12:
            break
        part = todo[g:g + 15]
        try:
            with P.picture_words(), P.gemini_deadline(min(20, left)):
                got = ask(str(plan.get("title") or ""), lines, part, facts, provider)
        except Exception as e:
            print("🔎 ตรวจคำค้นไม่ได้ (ใช้คำค้นเดิม):", str(e)[:150])
            break
        for i, x in got.items():
            s = scenes[i]
            if _key(x["search"]) in used:  # ซ้ำฉากอื่น → เติมสิ่งที่ควรเห็น
                x["search"] = tidy(x["see"]) or x["search"]
            used.add(_key(x["search"]))
            if _key(x["search"]) != _key(str(s.get("search") or "")):
                n += 1
                print(f"🔎 ฉาก {i + 1}: “{s.get('search') or '-'}” → “{x['search']}”")
            s["search"] = x["search"]
            if (local or s.get("generic") or not s.get("image")) and x["see"]:
                s["image"] = f"{x['see']}. {x['en']}".strip()[:300]
            s.pop("generic", None)
    if not any(s.get("generic") for s in scenes) and str(plan.get("note") or "").startswith("AI คิดภาพให้ตรงเนื้อหาไม่ได้"):
        plan.pop("note")  # คิดคำค้นให้ครบแล้ว ไม่ต้องเตือน
    print(f"⏱ 🔎 ตรวจคำค้นภาพ {len(todo)}/{len(scenes)} ฉาก แก้ {n} ({P.answered_by()}) {time.time() - t0:.0f} วิ")
    return n
