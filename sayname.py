"""🗣 ลองอ่านชื่อใหม่ก่อนพากย์จริง: ชื่อที่ยังไม่เคยลอง → ให้ Paxa อ่านสั้นๆ → ฟังด้วยการ์ดจอ → เพี้ยนก็เปลี่ยนตัวสะกด (ไม่เกิน 3 แบบ) → จำไว้ใช้ทุกคลิป
แล้วหลังพากย์ ถ้าตัวฟังตรวจยังจับได้ว่าเพี้ยน → พากย์ใหม่เฉพาะประโยคนั้น
⏱ เพดาน: ลองอ่าน 45 วิ · พากย์แก้ 40 วิ  💰 เพดาน Paxa ต่อคลิป: ลองอ่าน 500 ตัวอักษร (คลิปยาว 1,000) · พากย์แก้ 3 ประโยค/300 ตัวอักษร
ไม่ยุ่ง: คำที่บอสตั้งเอง (pron_mine) · คำที่บอสเคยเลือกแล้ว (TH_FIX) · เสียงเก่าที่พากย์ไว้แล้ว"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import earcheck as EC

CAP, FIX_CAP = 45.0, 40.0
CHARS, CHARS_LONG = 500, 1000
FIX_N, FIX_CHARS = 3, 300
MOST_TH = 6             # ชื่อที่เขียนไทยในบท ลองไม่เกินกี่ชื่อต่อคลิป
OK_EN, OK_TH = .18, .18  # เกณฑ์เสียงต่างจากที่ควรเป็น 0-1 (วัดจากไฟล์ Paxa จริง: ที่ถูก 0-.16 · ที่เพี้ยน .20-.79)
CARRY = "นั่นคือ "
TAIL = re.compile(r"[กคปบตทดนมงลซ]์?[สซ][ึะุิ]")  # เติมพยางค์ให้ได้ยินเสียง ส (ซิกสึ แม็กสึ เอ็กสะ) = คนไทยไม่พูดแบบนั้น
_LOCK = threading.Lock()
_UNIT = r"(?:ขวบ|ปี|ตัว|คน|ครั้ง|ร่าง|นาที|วัน|เดือน|ชั่วโมง|องศา|บาท|ล้าน|แสน|หมื่น|พัน|ร้อย|เท่า|เรื่อง|ภาค|ตอน|%)"
_CAPW = r"[a-z]?[A-Z][A-Za-z0-9'’.\-]*"
_NUMW = r"\d{1,3}(?![\d.,%]|\s?" + _UNIT + ")"
PHRASE = re.compile(rf"(?<![A-Za-z]){_CAPW}(?:[ \t]+(?:{_CAPW}|{_NUMW}|(?:(?:of|the|no|and)[ \t]+){{1,2}}{_CAPW}))*")
PLAIN = set("ai x vs the new king flash titan titans youtube tiktok facebook netflix dc ok ep ceo".split())
_EN = "ziro wan tu tri fo faif siks sewen eit nain ten ilewen twelf tertin fotin fiftin sikstin sewentin eitin naintin".split()
_TENS = ["", "", "twenti", "terti", "foti", "fifti", "siksti", "sewenti", "eiti", "nainti"]


# ───────────── คลังชื่อที่ลองอ่านแล้ว ─────────────
def _file() -> Path:
    import voice as V
    return V._pron_file().with_name("pron_names.json")


_mem: dict = {"sig": None, "d": {}}


def store() -> dict:
    """{ชื่อตามบท: {"say", "ok", "alts", "en", "score"}}"""
    try:
        f = _file()
        s = f.stat()
        sig = (str(f), s.st_mtime_ns, s.st_size)
        if _mem["sig"] != sig:
            _mem.update(sig=sig, d=json.loads(f.read_text(encoding="utf-8")))
        return _mem["d"]
    except Exception:
        return {}


def _put(new: dict) -> None:
    if not new:
        return
    with _LOCK:
        d = {**store(), **new}
        f = _file()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=0), encoding="utf-8")
        tmp.replace(f)
        _mem["sig"] = None


def tidy(say: str, en: str) -> str:
    """AI สะกดสระหน้าผิดที่ในคำ st/sp/sk: Deathstroke "เดธโสตรก" (อ่านเป็น โส-ตรก) → "เดธสโตรก" (31 ธ.ค.)"""
    say = re.sub(r"์ส(?=$|\s)", "์", say or "")  # มิวแทนท์ส → มิวแทนท์ (คนไทยออกเสียงตัวสะกดตัวเดียว)
    return re.sub(r"([เแโ])ส(?=[ตปกคทพ][ก-ฮะ-ฺ็-๎])", r"ส\1", say) if re.search(r"s[tpkc]", (en or "").lower()) else say


def patterns(mine: dict) -> list[tuple[str, str]]:
    """[(regex, คำอ่าน)] ไว้ให้ voice.speakable แทนทั้งก้อน (ชื่อยาวก่อน) · ชื่อที่ไปทับคำที่บอสตั้งเอง = ไม่ใช้"""
    import voice as V
    out = []
    for k in sorted(store(), key=len, reverse=True):
        say = tidy((store()[k] or {}).get("say"), k + " " + str((store()[k] or {}).get("en") or ""))
        if not say or any(m.lower() in k.lower() for m in mine):
            continue
        say = V.fixed(V.nohy(say))  # ไม่มีขีดกลางชื่อ (ไร-เดอร์ = Paxa หยุด) · คำที่บอสฟังแล้วเลือกเอง (TH_FIX) ชนะคำอ่านที่โปรแกรมหาเอง
        if re.search(r"[A-Za-z]", k):
            out.append((r"(?<![A-Za-z])" + re.escape(k).replace(r"\ ", "[ \t\x01]+") + (r"(?![\d.,%]|\s?" + _UNIT + ")" if k[-1].isdigit() else r"(?![A-Za-z])"), say))
        elif say != k:
            out.append((re.escape(k), say))
    return out


# ───────────── เสียง → รหัส → ต่างกันแค่ไหน ─────────────
def lat(t: str) -> str:
    """ตัวอังกฤษ → รหัสเสียงหยาบ (แบบคนไทยออกเสียง)"""
    out = ""
    for w in re.findall(r"[a-z'’]+|\d+", (t or "").lower()):
        if w.isdigit():
            n = int(w)
            out += re.sub(r"ks$", "k", EC._lat(_EN[n] if n < 20 else _TENS[n // 10] + (_EN[n % 10] if n % 10 else ""))) if n < 100 else ""
            continue
        w = re.sub(r"^gh", "g", re.sub(r"['’]", "", w))
        w = re.sub(r"(?<=[aeiou])h(?![aeiou])", "", w)
        w = re.sub(r"(?<=[^aeiou])y(?![aeiou])", "i", w)
        w = re.sub(r"(?<=[aeiou])r(?=[^aeiour]|e?$)", "", w)  # ร ท้ายพยางค์ คนไทยไม่ออกเสียง
        # คนไทยออกเสียงตัวสะกดตัวเดียว: six = ซิก · max = แม็ก · grant = แกรน (บอส 31 ธ.ค.: เอาแบบคนไทยพูดทุกอย่าง)
        out += re.sub(r"(?<=[aeiouIkptnmG])([kptnmG])[stk]+$", r"\1", EC._lat(w))
    return re.sub(r"(.)\1+", r"\1", out)


def code(t: str) -> str:
    out = ""
    for m in re.finditer(r"[A-Za-z][A-Za-z'’]*|\d+|[^A-Za-z\d]+", t or ""):
        s = m.group(0)
        out += lat(s) if re.match(r"[A-Za-z]", s) else EC.sound(EC._num(re.match(r".*", s))) if s.isdigit() else EC.sound(s)
    return re.sub(r"(.)\1+", r"\1", out)


def dist(z: str, h: str) -> float:
    """เสียง z อยู่ในที่ได้ยิน h ใกล้แค่ไหน (0 = ตรง)"""
    if not z or not h:
        return 1.0
    g = [EC._gap(c) for c in z]
    tot, best, cs = sum(g), 9.0, []
    for n in range(max(1, len(z) - 3), len(z) + 4):
        for q in range(0, max(1, len(h) - n + 1)):
            c = [v for v, _ in EC.diff(z, h[q:q + n])]
            if sum(c) / tot < best:
                best, cs = sum(c) / tot, c
    if len(z) > 7:  # ชื่อยาว/หลายคำ เพี้ยนแค่คำเดียว → ดูช่วง 5 เสียงที่แย่สุด (ไม่ให้ความยาวกลบ)
        best = max(best, max(sum(cs[q:q + 5]) / sum(g[q:q + 5]) for q in range(len(z) - 4)))
    return round(min(1.0, best), 3)


def judge(model, x, it: dict, say: str) -> tuple[float, str]:
    """ฟังตัวอย่าง → (คะแนนเพี้ยน น้อย = ดี, ที่ได้ยิน) · it = {"w", "en", "num"}"""
    import numpy as np
    zs = EC.sound(say)
    ze = lat(it.get("en") or "") if it.get("en") else ""
    near = not ze or dist(ze, zs) <= .15

    def hear(y, lang):
        segs, _ = model.transcribe(y, language=lang, beam_size=5, condition_on_previous_text=False, word_timestamps=lang == "th")
        segs = list(segs)
        return "".join(s.text for s in segs).strip(), [w for s in segs for w in (s.words or [])]

    def grade(t, lang):
        dig = bool(re.search(r"\d", t))
        if it.get("num") and dig and lang == "th":
            return 1.0  # ถอดเป็นเลข "10" → ไม่รู้ว่าอ่าน "สิบ" หรือ "เท็น"
        h = lat(t) if lang == "en" else code(t)
        a = dist(ze, h) if ze else 1.0
        # เทียบกับตัวสะกดไทยเองได้ เฉพาะเมื่อตัวสะกดนั้นน่าเชื่อ (ไม่งั้นสะกดผิดแล้วอ่านผิดตาม = ผ่าน เช่น เดธโสตรก)
        b = dist(zs, h) + (.04 if ze else 0) if not it.get("num") and (not ze or say == it.get("base") or near) else 1.0  # มีตัวเลขในชื่อ: คำอ่านไทยอาจเดาผิด → เชื่อเสียงอังกฤษ
        return min(a, b)
    t, ws = hear(x, "th")
    best, said = grade(t, "th"), t
    if best > .12 and ze:
        c, acc = 0.0, ""
        for w in ws:
            acc += w.word
            if "คือ" in acc:
                c = float(w.end)
                break
        y = np.concatenate([np.zeros(3000, np.float32), x[int(max(0, c - .05) * 16000):], np.zeros(6000, np.float32)])
        for lang in ("en", "th"):
            u, _ = hear(y, lang)
            g = grade(u, lang)
            if g < best:
                best, said = g, u
    return best, re.sub(r"^\s*นั่น\s?คือ\s*", "", said)[:40]


# ───────────── หาชื่อในบท ─────────────
def find(texts: list[str]) -> list[dict]:
    """ชื่อที่ควรลองอ่าน เรียงตามจำนวนครั้งที่พูด → [{"w", "th": เขียนไทย, "num", "n"}]"""
    import voice as V
    seen: dict[str, dict] = {}

    def put(w, th=False):
        k = w if th else next((q for q in seen if q.lower() == w.lower()), w)
        seen.setdefault(k, {"w": k, "th": th, "num": bool(re.search(r"\d", k)), "n": 0})["n"] += 1
    for t in texts:
        t = re.sub(r"https?://\S+|#\S+", " ", t or "")
        rest = t
        for m in PHRASE.finditer(t):
            w = m.group(0).strip(" .-'’")
            rest = rest.replace(m.group(0), " ", 1)
            if len(w.split()) <= 5:
                put(w)
        for w in V._WORD.findall(rest):
            put(w.strip("."))
    body = "\n".join(t for t in texts if t)
    for w in V.pron_th():  # ชื่อต่างชาติที่เขียนไทย: ใช้รายการที่ขั้น "เช็กคำเสี่ยงก่อนพากย์" คัดไว้แล้ว (ไม่ถาม AI เพิ่ม · ตัวตัดคำเองหั่นชื่อผิดบ่อย)
        if w in body and 4 <= len(w) <= 30 and len(re.findall(r"[ก-ฮ]", w)) >= 3 and re.fullmatch(r"[ก-ฮะ-ฺเ-ๅ็-๎ ]+", w):
            for _ in range(body.count(w)):
                put(w, True)
    out = []
    for w, x in seen.items():
        if not x["th"]:
            ws = re.findall(r"[A-Za-z'’\-.]+", w)
            if len(re.sub(r"[^A-Za-z]", "", w)) < 3 or (len(ws) == 1 and not x["num"] and (w.lower() in PLAIN or (w.isupper() and len(w) <= 5))):
                continue  # ตัวย่อ/คำพื้นๆ
        if V.ruled(w):
            continue
        out.append(x)
    return sorted(out, key=lambda x: (-x["n"], x["th"]))


def _ask(new: list[dict], context: str) -> dict:
    """Gemini (ครั้งเดียวทั้งชุด): คนไทยอ่านชื่อนี้ทั้งก้อนว่าอย่างไร + ตัวสะกดสำรองที่เสียงเดียวกัน"""
    import os
    import pipeline as P
    if not new or not (os.environ.get("GEMINI_API_KEY") or "").strip():
        return {}
    prompt = ("These names appear in a Thai YouTube narration about: " + context[:400] + "\n"
              "For EACH name decide how Thai fans really SAY THE WHOLE NAME, including any number in it "
              "(Ben 10 → เบนเท็น never เบนสิบ · Big Hero 6 → บิ๊กฮีโร่ซิกซ์ · iPhone 15 → ไอโฟนสิบห้า · Formula 1 → ฟอร์มูล่าวัน). "
              "Use the official pronunciation for fictional names (Zs'Skayr = \"zuh scare\"). Thai accent, not foreign accent.\n"
              "Return JSON only: {\"names\":[{\"w\":\"exact name\",\"en\":\"plain English respelling of that same reading, numbers spelled out, e.g. ben ten\","
              "\"say\":[\"Thai spelling 1\",\"2\",\"3\"]}]}\n"
              "say = 3 DIFFERENT Thai spellings of that same sound for a Thai text-to-speech, written joined without spaces. "
              "1st = the normal spelling Thai media/fans use (บิ๊กฮีโร่ซิกซ์, เบย์แม็กซ์, โกสต์ฟรีค). "
              "2nd and 3rd = easier spellings if the TTS misreads the 1st: drop silent การันต์ letters in the MIDDLE (โกสฟรีค), or write the sound plainly (ซิก, แม็ก). "
              "Always the way ordinary Thais say it: one final consonant only (six = ซิก, max = แม็ก). NEVER add an extra syllable to keep a final s/x (no ซิกสึ, แม็กสึ, เอ็กสะ). "
              "Every spelling must be readable Thai: keep tone marks and vowels, never end a syllable with two bare consonants (ซิกส, แมกส are wrong). "
              "For names already written in Thai, the first spelling must be exactly as given and \"en\" its romanization.\nNames:\n"
              + "\n".join(x["w"] for x in new[:40]))
    d = P._parse_json(P.run_cap(18.0, P._ask_gemini_core, prompt, None, True))
    out = {}
    for it in (d.get("names") if isinstance(d, dict) else d if isinstance(d, list) else None) or []:
        if not isinstance(it, dict):
            continue
        w = str(it.get("w") or "").strip()
        x = next((n for n in new if n["w"].lower() == w.lower()), None)
        says = [str(s).strip() for s in (it.get("say") or []) if isinstance(s, str)]
        if x:
            says = [q for q in says if q == says[0] or not (TAIL.search(q) and not TAIL.search(says[0]))]
            out[x["w"]] = {"en": re.sub(r"[^A-Za-z' \-]", " ", str(it.get("en") or ""))[:60].strip(), "say": [s for s in says if good(s)][:3]}
    return out


def numbered() -> list[str]:
    """คำอ่านของชื่อที่มีตัวเลข (เบนเท็น) — ตัวถอดเสียงชอบเขียนเป็น "10" ตัดสินไม่ได้ว่าอ่านสิบหรือเท็น"""
    return [re.sub(r"\s", "", v.get("say") or "") for k, v in store().items() if re.search(r"\d", k) and v.get("say")]


def good(s: str) -> bool:
    import voice as V
    # ท้ายพยางค์มีพยัญชนะเปลือย 2 ตัว (ซิกส แมกส) = เสียงพากย์อ่านแตกเป็น "ซิ-กด"
    bare = re.search(r"(?:[ัิ-ฺ็-๋][ก-ฮ]|[เแโ][ก-ฮ][่-๋]?[ก-ฮ])[สซศษ](?![ะ-ฺ็-์]|[ก-ฮ]์)(?=$|\s|[เแโใไก-ฮ])", s)
    return bool(s) and len(s) <= 60 and bool(re.fullmatch(r"[ก-๎ ]+", s)) and not V._BAD_TH.search(s) and not bare


def respell(s: str) -> list[str]:
    """ตัวสะกดสำรองแบบไม่ใช้ AI (ตัดการันต์กลางคำ · สลับ ก/ค ท้ายคำ)"""
    a = re.sub(r"[ก-ฮ][ิุ]?์(?=[ก-ฮเ-ไ])", "", s)
    b = re.sub(r"ก$", "ค", a) if a.endswith("ก") else re.sub(r"ค$", "ก", a)
    c = re.sub(r"็(?=อ|[ก-ฮ])", "", b)
    return [x for x in dict.fromkeys((a, b, c)) if x != s and good(x)]


# ───────────── ก่อนพากย์ ─────────────
def before(texts: list[str], voice: str, wd: Path, long: bool = False, cap: float = CAP, progress=None) -> dict:
    """ลองอ่านชื่อใหม่ → จำคำอ่านไว้ใน pron_names.json · พังตรงไหน = พากย์แบบเดิม"""
    res = {"tried": 0, "changed": [], "weak": [], "chars": 0, "sec": 0.0}
    t0 = time.time()
    try:
        import breath as BR
        import pipeline as P
        import voice as V
        if not str(voice).startswith("paxa:") or not V.paxa_ready() or V.paxa_off():
            return res
        have = {k.lower() for k, v in store().items() if v.get("ok") or v.get("full")}  # ยังไม่มั่นใจและลองไม่ครบ → คลิปหน้าลองต่อ
        new = [x for x in find([t for t in texts if t]) if x["w"].lower() not in have]
        th = [x for x in new if x["th"]][:MOST_TH]
        new = ([x for x in new if not x["th"]] + th)[:40]
        if not new:
            return res
        if progress:
            progress(f"🗣 ลองอ่านชื่อใหม่ {len(new)} ชื่อก่อนพากย์จริง")
        try:
            ai = _ask(new, " ".join(t for t in texts if t))
        except Exception as e:
            print("🗣 ถามคำอ่านทั้งก้อนไม่ได้ (ใช้คำอ่านเดิม):", str(e)[-120:])
            ai = {}
        budget = CHARS_LONG if long else CHARS
        for x in new:
            base, g = V.speakable(x["w"]), ai.get(x["w"]) or {}
            en = x["w"] + " " + (g.get("en") or "")
            gs = [tidy(s, en) for s in g.get("say") or []]
            x["base"] = ""
            if good(base) and not x["th"] and not x["num"] and (not gs or dist(lat(x["w"]), EC.sound(base)) <= dist(lat(x["w"]), EC.sound(gs[0])) + .03):
                x["base"] = V.fixed(base)  # คำอ่านที่รู้อยู่แล้วแม่นเท่าหรือกว่าที่ AI เพิ่งเดา → ลองแบบเดิมก่อน
            c = [base] if x["th"] or x["base"] else []
            c += gs
            if good(base):
                c += [base] + respell(re.sub(r"\s", "", base))
            x["cand"] = list(dict.fromkeys(V.fixed(s) for s in c))[:4]
            x["en"] = g.get("en") or ("" if x["th"] else x["w"])
            x["got"] = []
        new = [x for x in new if x["cand"]]
        if not P.has_gpu():  # ไม่มีการ์ดจอ = ฟังเองไม่ทัน → ใช้คำอ่านทั้งก้อนจาก AI อย่างเดียว (ไม่จำ)
            return res
        wd = Path(wd) / "sayname"
        wd.mkdir(parents=True, exist_ok=True)
        model, vid = P._load_whisper("large-v3-turbo"), str(voice)[5:]
        from concurrent.futures import ThreadPoolExecutor
        todo = list(new)
        for rnd in range(3):
            batch = []
            for x in todo:
                if len(x["cand"]) > rnd:
                    s = CARRY + x["cand"][rnd]
                    if res["chars"] + len(s) > budget:
                        break
                    res["chars"] += len(s)
                    batch.append((x, x["cand"][rnd], s, wd / f"{rnd}_{len(batch)}.mp3"))
            left = cap - (time.time() - t0)
            if not batch or left < 4:
                res["chars"] -= sum(len(b[2]) for b in batch)
                break

            def one(b):
                try:
                    V.paxa_tts(b[2], b[3], vid, 10)
                    return b[3].exists()
                except Exception as e:
                    print("🗣 ลองอ่านไม่ได้:", str(e)[-100:])
                    return False
            ex = ThreadPoolExecutor(4)
            fs = [ex.submit(one, b) for b in batch]
            for b, f in zip(batch, fs):
                try:
                    if not f.result(timeout=max(.5, cap - (time.time() - t0))):
                        res["chars"] -= len(b[2])  # สร้างไม่ได้ = ไม่เสียเครดิต
                        continue
                    if cap - (time.time() - t0) < 1:
                        continue
                    sc, said = judge(model, BR._read(b[3], 16000), b[0], b[1])
                    b[0]["got"].append((sc, rnd, b[1], said))
                except Exception as e:
                    print("🗣 ฟังตัวอย่างไม่ได้:", b[0]["w"], type(e).__name__, str(e)[-80:])
            ex.shutdown(wait=False, cancel_futures=True)
            todo = [x for x in todo if x["got"] and min(x["got"])[0] > (OK_TH if x["th"] else OK_EN)]
            if not todo:
                break
        save = {}
        for x in new:
            if not x["got"]:
                continue
            res["tried"] += 1
            lim = OK_TH if x["th"] else OK_EN
            top = min(x["got"], key=lambda q: q[0] + .03 * q[1])  # คะแนนใกล้กัน = ใช้แบบแรก (คนไทยสะกดแบบนั้น)
            used = {q[2] for q in x["got"]}
            save[x["w"]] = {"say": top[2], "ok": int(top[0] <= lim), "full": int(len(used) >= min(3, len(x["cand"]))), "score": top[0], "heard": top[3], "en": x["en"], "alts": [q[2] for q in sorted(x["got"]) if q[2] != top[2] and q[0] <= lim]
                            + [c for c in x["cand"] if c not in used]}  # แบบที่ลองแล้วเพี้ยน ไม่เก็บไว้ใช้
            if top[1] > 0 or (not x["th"] and top[2] != V.speakable(x["w"])):
                res["changed"].append(f"{x['w']} → {top[2]}")
            if top[0] > lim:
                res["weak"].append(x["w"])
        _put(save)
    except Exception as e:
        print("🗣 ลองอ่านชื่อก่อนพากย์ไม่ได้ (พากย์ตามปกติ):", str(e)[-200:])
    finally:
        import shutil
        shutil.rmtree(Path(wd), ignore_errors=True) if Path(wd).name == "sayname" else None
    res["sec"] = round(time.time() - t0, 1)
    if res["tried"]:
        print(f"⏱ 🗣 ลองอ่านชื่อก่อนพากย์ {res['tried']} ชื่อ {res['sec']} วิ · Paxa {res['chars']} ตัวอักษร"
              + (" · ใช้คำอ่านใหม่ " + ", ".join(res["changed"][:8]) if res["changed"] else "") + (" · ยังไม่มั่นใจ " + ", ".join(res["weak"][:6]) if res["weak"] else ""))
    return res


# ───────────── หลังพากย์: เพี้ยนแล้วแก้เอง ─────────────
def _alts(word: str) -> tuple[str, list[str]]:
    """คำในบทที่ส่งพากย์ → (ชื่อในคลัง, ตัวสะกดสำรอง)"""
    for k, v in store().items():
        say = re.sub(r"\s", "", v.get("say") or "")
        if say and (word in say or say in word):
            return k, [a for a in v.get("alts") or [] if a != v.get("say")] + respell(v["say"])
    return "", respell(word)


def after(files: list, texts: list[str], items: list[dict], voice: str, rate: int, wd: Path, fresh=None, cap: float = FIX_CAP) -> dict:
    """items = ผลฟังตรวจ [{scene, word, heard, why}] → พากย์ใหม่เฉพาะประโยคที่เพี้ยน · ดีขึ้นเท่านั้นถึงใช้
    → {"files": {ลำดับ: ไฟล์ใหม่}, "words": [(ลำดับ, คำ)], "chars"} (ไฟล์เสียงดิบจาก Paxa ยังไม่ตัดเสียงหายใจ)"""
    out: dict = {"files": {}, "words": [], "chars": 0, "sec": 0.0}
    t0 = time.time()
    try:
        import breath as BR
        import pipeline as P
        import voice as V
        if not str(voice).startswith("paxa:") or V.paxa_off() or not P.has_gpu():
            return out
        by: dict[int, list] = {}
        for it in items:
            if it.get("why") == "ear" and (fresh is None or it["scene"] in fresh):
                by.setdefault(it["scene"], []).append(it)
        learn, n = {}, 0
        for k, its in sorted(by.items(), key=lambda q: -len(q[1])):
            t = V.speakable(texts[k])
            swap, seen, ws = [], set(), sorted({it["word"].strip() for it in its if it["word"].strip() in t}, key=t.find)
            for q in range(len(ws) - 1, 0, -1):  # "โกสต์"+"ฟรีก" ติดกัน = ชื่อเดียวกัน (ตัวตัดคำหั่นไว้)
                if ws[q - 1] + ws[q] in t:
                    ws[q - 1:q + 1] = [ws[q - 1] + ws[q]]
            for w in ws:
                key, a = _alts(w)
                if a and (key or w) not in seen:
                    seen.add(key or w)
                    swap.append((w, key, a))
            new = t
            for w, key, a in swap:
                old = (store().get(key) or {}).get("say") if key else w
                old = old if old and old in new else w
                new = new.replace(old, a[0])
            if new == t or n >= FIX_N or out["chars"] + len(new) > FIX_CHARS or cap - (time.time() - t0) < 6:
                continue
            f = Path(wd) / f"say_fix_{k:03}.mp3"
            n += 1
            out["chars"] += len(new)
            V.paxa_tts(new, f, str(voice)[5:], rate)
            P._tidy_voice(f)
            model = P._load_whisper("large-v3-turbo")

            def bad(p):  # คำที่เพี้ยนในประโยค: คะแนนรวม (น้อย = ดี)
                txt = "".join(w[0] for w in EC._hear(model, BR._read(Path(p), 16000)))
                h = code(txt)
                q = {key: store().get(key) or {} for _, key, _ in swap}
                return sum(min(dist(EC.sound(q[key].get("say") or w), h), dist(lat(q[key].get("en") or ""), h)) for w, key, _ in swap) + .3 * len(EC.extra(texts[k], txt))
            a_, b_ = bad(files[k]), bad(f)
            if b_ < a_ - .08:
                out["files"][k] = f
                out["words"] += [(k, it["word"]) for it in its]
                for w, key, a in swap:
                    if key:
                        v = store()[key]
                        learn[key] = {**v, "say": a[0], "alts": [q for q in v.get("alts") or [] if q != a[0]]}
            print(f"🗣 ประโยค {k + 1} อ่านเพี้ยน ({', '.join(w for w, _, _ in swap)}) → พากย์ใหม่ {len(new)} ตัวอักษร · " + ("ดีขึ้น ใช้อันใหม่" if k in out["files"] else "ไม่ดีขึ้น ใช้อันเดิม"))
        _put(learn)
    except Exception as e:
        print("🗣 พากย์แก้คำเพี้ยนไม่ได้ (ใช้เสียงเดิม):", str(e)[-200:])
    out["sec"] = round(time.time() - t0, 1)
    if out["chars"]:
        print(f"⏱ 🗣 พากย์แก้คำเพี้ยน {len(out['files'])} ประโยค {out['sec']} วิ · Paxa {out['chars']} ตัวอักษร")
    return out


def note(a: dict, b: dict | None = None) -> str:
    """บรรทัดเดียวไว้บอกบอสในผลงาน"""
    b = b or {}
    n = (a.get("chars") or 0) + (b.get("chars") or 0)
    if not n:
        return ""
    s = [f"ลองอ่านชื่อใหม่ {a['tried']} ชื่อก่อนพากย์"] if a.get("tried") else []
    s += [f"แก้ประโยคที่เพี้ยนให้ {len(b['files'])} ประโยค"] if b.get("files") else []
    s += ["ลองฟังชื่อนี้หน่อย: " + ", ".join(a["weak"][:4])] if a.get("weak") else []
    return "🗣 " + " · ".join(s or ["ลองพากย์แก้คำที่น่าจะเพี้ยนแล้ว ยังไม่ดีขึ้น ใช้เสียงเดิม"]) + f" (Paxa {n} ตัวอักษร)"
