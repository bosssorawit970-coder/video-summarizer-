"""🎼 คลิปยาวจบในโปรแกรม: (1) เพลงประกอบตามช่วงอารมณ์ของเรื่อง (2) เสียงในฉากที่เป็นวิดีโอ
ผลลัพธ์เป็นของบนไทม์ไลน์หน้าตัดต่อ (edl.music / overlays) → บอสฟัง เปลี่ยน ลบ ได้ทุกชิ้น ไม่ต้องตัดฉากใหม่
· เพลง: เฉพาะเพลงฟรี CC0/PD/CC BY (เก็บเครดิตไว้ใส่คำอธิบาย) — ไม่หยิบเพลงจาก YouTube ในคลังมาใช้เอง
· เสียงฉาก: ไม่ใช้เสียงเดิมของฟุตเทจ (มักมีเสียงคนพูด/เพลงติดลิขสิทธิ์) ใช้เสียงบรรยากาศ CC0 หรือเสียงในโปรแกรม"""
from __future__ import annotations

import json
import re
import subprocess
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

import musicfind as MF
import musiclib as ML
import pipeline as P

XF = 2.0          # เพลงซ้อนกันตอนเปลี่ยนช่วง (วิ)
MIN_SEC = 25.0    # ช่วงเพลงสั้นสุด
PER_SEC = 45.0    # เปลี่ยนเพลงเฉลี่ยทุกกี่วิ (ไม่เกิน 8 ช่วง คลิปเกิน 8 นาทีไม่เกิน 14 · AI เปลี่ยนเฉพาะจุดที่อารมณ์บทเปลี่ยนจริง)
AMB_VOL = 0.5     # เสียงฉาก (ไฟล์ปรับไว้ -20 LUFS → ~-26 = เบากว่าพากย์ -14 ราว 12 dB)
SND_PRE = "ฉาก "  # ชื่อไฟล์เสียงฉากที่โปรแกรมโหลดมา (jobs/_assets/scene_sfx แยกจากคลังเสียงของบอส)

SECTION_PROMPT = """You are the music supervisor of a Thai narrated YouTube documentary.
Title: {title}
Numbered narration lines with start time (seconds):
{lines}

Split the WHOLE video into {lo}-{hi} consecutive sections where the emotional mood really changes (each at least 25 seconds).
For each section give:
- "feels": 1-3 words chosen ONLY from this list: {feels}
- "energy": 1 (very calm) to 5 (very intense), judged from what the narration says in that section
- "queries": 2 short English search queries (2-3 words) for INSTRUMENTAL background music that fits that mood.
The music sits under a narrator: match the story, never a funny track under a serious part. Neighbouring sections must feel different. Reply JSON only:
{{"sections": [{{"start": <first line number>, "mood": "Thai mood, max 12 chars", "feels": ["Mysterious"], "energy": 3, "queries": ["...", "..."]}}]}}"""

BLOCK_PROMPT = """You are the music supervisor of a Thai narrated YouTube video. Title: {title}
The video is already divided into {n} parts. Read each part and choose the INSTRUMENTAL background music under the narrator.
{blocks}

For every part give:
- "tone": in one short English phrase, what the narrator is doing there (e.g. "curious hook", "introducing the hero", "tense fight", "looking back fondly", "explaining facts")
- "feels": 1-3 words ONLY from this list: {feels}
- "energy": 1 (very calm) to 5 (very intense)
- "queries": 2 short English searches (2-3 words) for instrumental music
Judge the part as a whole, not single words: a sad word inside an exciting part is still exciting; a comedy series told seriously is not funny music.
Use Humorous or Bouncy only when the narrator is really joking in most of that part. Opening = hooks the viewer, never sleepy. Ending = warm or hopeful unless the story ends badly.
The whole video must feel like ONE film: use at most 4-5 different feelings overall, give neighbouring parts with the same purpose exactly the same "feels", and change only where the story really turns.
"style": the single sound world of the whole video in 2-5 English words (e.g. "epic orchestral strings", "traditional Chinese strings and flute", "modern sport electronic drums"). Every query must stay in that world.
Reply JSON only: {{"style": "...", "parts": [{{"part": 1, "tone": "...", "mood": "Thai mood, max 12 chars", "feels": ["Mysterious"], "energy": 3, "queries": ["...", "..."]}}]}}"""

# เสียงฉาก: (รหัส, ป้ายไทย, คำบรรยายภาพให้การ์ดจอเทียบ, คำค้นเสียง CC0, เสียงในโปรแกรมที่ใช้แทนได้, คำไทยในบท)
SOUNDS = [
    ("crowd", "กองเชียร์สนามกีฬา", "a football match in a stadium with a cheering crowd", "stadium crowd cheering", "", r"สนามกีฬา|สนามฟุตบอล|กองเชียร์|แฟนบอล|ทำประตู|ยิงเข้า|นักเตะ|อัฒจันทร์"),
    ("rain", "ฝนตก", "heavy rain falling", "rain ambience", "rain", r"ฝนตก|สายฝน|พายุฝน"),
    ("storm", "ฟ้าร้อง", "a thunderstorm with lightning", "thunder storm", "rain", r"ฟ้าร้อง|ฟ้าผ่า|พายุ"),
    ("sea", "ทะเล/คลื่น", "ocean waves on a beach or a ship at sea", "ocean waves", "waves", r"ทะเล(?!ทราย|าะ)|คลื่น(?!วิทยุ|สมอง)|มหาสมุทร|ชายหาด|เรือ(?!น|ง)"),
    ("river", "น้ำไหล", "a river, stream or waterfall", "river stream water", "", r"แม่น้ำ|น้ำตก|ลำธาร"),
    ("fire", "ไฟไหม้/กองไฟ", "a burning fire with flames", "fire crackling", "fire", r"ไฟไหม้|กองไฟ|เปลวไฟ|เผา"),
    ("war", "สนามรบ", "soldiers fighting in a battle with explosions", "distant battle explosions", "war", r"สงคราม|สู้รบ|สนามรบ|การรบ|ออกรบ|ระเบิด|กองทัพ|ข้าศึก"),
    ("swords", "ดาบปะทะ", "ancient warriors fighting with swords", "sword fight", "", r"ดาบ"),
    ("horses", "ม้าวิ่ง", "horses galloping with riders", "horses galloping", "", r"ม้า(?!นั่ง|ลาย)"),
    ("forest", "ป่า/นกร้อง", "a green forest or jungle with trees", "forest birds ambience", "", r"ป่า(?!ช้า|เถื่อน)|นกร้อง|ต้นไม้"),
    ("snow", "ลมหนาว/หิมะ", "a snowy winter landscape", "cold wind", "wind", r"หิมะ|หนาว|ลมแรง|ยอดเขา|ภูเขา"),
    ("night", "กลางคืน/จิ้งหรีด", "a dark night scene outdoors", "crickets night", "night", r"กลางคืน|ยามค่ำ|คืนนั้น"),
    ("city", "เมือง/รถวิ่ง", "a busy city street with traffic", "city street traffic", "", r"ถนน|รถติด|ในเมือง|กรุงเทพ|ตึก"),
    ("car", "รถแล่น", "a car driving fast on a road", "car engine driving", "", r"ขับรถ|รถแข่ง|เครื่องยนต์"),
    ("train", "รถไฟ", "a train on railway tracks", "train passing", "", r"รถไฟ"),
    ("plane", "เครื่องบิน", "an airplane flying or at an airport", "airplane flying", "", r"เครื่องบิน|สนามบิน|นักบิน"),
    ("market", "ตลาด/ผู้คน", "a crowded street market with many people", "market crowd ambience", "", r"ตลาด|ผู้คนมากมาย|ฝูงชน|เทศกาล"),
    ("office", "สำนักงาน", "people working on computers in an office", "office ambience keyboard", "", r"สำนักงาน|ออฟฟิศ|พนักงาน"),
    ("lab", "ห้องทดลอง", "scientists working in a laboratory", "laboratory ambience", "", r"ห้องทดลอง|นักวิทยาศาสตร์|วิจัย"),
    ("space", "อวกาศ", "outer space, planets, stars or a rocket", "space drone ambience", "space", r"อวกาศ|ดวงดาว|จรวด|ดาวเคราะห์"),
    ("kitchen", "ทำอาหาร", "cooking food in a kitchen with a sizzling pan", "cooking sizzling", "", r"ทำอาหาร|ของทอด|น้ำมันเดือด|ห้องครัว|ในครัว|เชฟ"),
    ("factory", "เครื่องจักร", "machines working in a factory", "factory machine", "", r"โรงงาน|เครื่องจักร"),
    ("animals", "ฟาร์ม/สัตว์", "farm animals or cattle in a field", "farm animals ambience", "", r"ฟาร์ม|วัว|แกะ|ฝูงสัตว์"),
    ("applause", "ปรบมือ", "an audience clapping at a ceremony or concert", "audience applause", "", r"ปรบมือ|รับรางวัล|คอนเสิร์ต|บนเวที"),
]
NEUTRAL = ["a close-up portrait of a person", "people talking indoors", "a poster or graphic with text", "a still photo of an object",
           "a logo or a user interface screenshot", "a person standing quietly", "a map or a chart"]


# ───────── เพลงตามช่วง ─────────
def _mood_words(text: str) -> tuple[str, list[str]]:
    names = ["เศร้า", "ลึกลับ", "ยิ่งใหญ่", "ฮึกเหิม", "อบอุ่น", "ล้ำสมัย", "ย้อนอดีต", "ขำขัน"]
    best = max(((len(re.findall(pat, text)), k) for k, (pat, _) in enumerate(MF.MOODS)), default=(0, 0))
    return (names[best[1]], MF.MOODS[best[1]][1]) if best[0] else ("เล่าเรื่อง", MF.DEFAULT_Q)


def _tidy(out: list[dict], total: float) -> list[dict]:
    """ช่วงสั้นเกิน → รวมกับช่วงก่อน · อารมณ์เดิมติดกัน (ไม่ยาวเกิน) → ช่วงเดียว"""
    keep: list[dict] = []
    for s in sorted(out, key=lambda s: s["a"]):
        if keep and (s["a"] - keep[-1]["a"] < MIN_SEC or s["queries"] == keep[-1]["queries"] and s["a"] - keep[-1]["a"] < 120):
            continue
        keep.append(s)
    while len(keep) > 1 and total - keep[-1]["a"] < MIN_SEC:
        keep.pop()
    return keep


def _blocks(lines: list[tuple], total: float) -> list[tuple[float, float]]:
    """ช่วงเพลงตามหัวข้อบทที่บอสแบ่งไว้ · หัวข้อยาวเกิน 110 วิ → แบ่งครึ่งตรงต้นประโยค · สั้นเกิน → รวมกับช่วงก่อน"""
    m = [0.0] + [float(x[0]) for x in lines if len(x) > 3 and x[3] and float(x[0]) > 5]
    if len(m) < 3:  # ไม่ได้แบ่งหัวข้อ → ช่วงละราว 70 วิ
        n = max(1, round(total / 95))
        m = [0.0] + [min((float(x[0]) for x in lines), key=lambda v: abs(v - total * k / n)) for k in range(1, n)]
    m, out = sorted(set(m)), []
    for a in m:
        if not out or a - out[-1] >= MIN_SEC:
            out.append(a)
    while len(out) > 1 and total - out[-1] < MIN_SEC:
        out.pop()
    full: list[float] = []
    for a, b in zip(out, out[1:] + [total]):
        k = max(1, round((b - a) / 85)) if b - a > 110 else 1
        full += [a] + [min((float(x[0]) for x in lines), key=lambda v: abs(v - (a + (b - a) * i / k))) for i in range(1, k)]
    full = sorted(set(full))
    return list(zip(full, full[1:] + [total]))


def by_blocks(lines: list[tuple], total: float, title: str, cap: float) -> list[dict]:
    """คลิปยาว: อารมณ์เพลงของแต่ละหัวข้อบท ให้ AI อ่านทั้งท่อน (เดิม AI แบ่งเองได้ 4 ช่วงใน 11 นาที เปิดเรื่องด้วยเพลงหม่น ฉากโดนโจมตีได้เพลงตลก)"""
    bl = _blocks(lines, total)
    tx = [" ".join(x[2] for x in lines if a - .3 <= float(x[0]) < b - .3) for a, b in bl]
    pr = BLOCK_PROMPT.format(title=title[:200], n=len(bl), feels=", ".join(ML.FEELS),
                             blocks="\n".join(f"PART {k + 1} ({b - a:.0f}s): {t[:900]}" for k, ((a, b), t) in enumerate(zip(bl, tx))))
    d, t0 = {}, time.time()
    try:
        import eppick as EP
        d = EP._gem(pr, None, cap * .6)
    except Exception as e:
        print("🎼 Gemini เลือกอารมณ์เพลงไม่ได้:", str(e)[:100])
        try:
            import eyes as EY
            if EY.ready():
                d = P._parse_json(EY.ask(pr, None, timeout=max(20, cap - (time.time() - t0))))
        except Exception as e2:
            print("🎼 AI ในคอมเลือกอารมณ์เพลงไม่ได้:", str(e2)[:100])
    got = {}
    for s in d.get("parts") or []:
        try:
            got[int(s["part"]) - 1] = s
        except (KeyError, TypeError, ValueError):
            continue
    out: list[dict] = []
    for k, ((a, b), t) in enumerate(zip(bl, tx)):
        s = got.get(k) or {}
        fl = [f for f in s.get("feels") or [] if f in ML.FEELS][:3]
        qs = [q for q in (re.sub(r"[^A-Za-z0-9 \-]", " ", str(q)).strip()[:40] for q in s.get("queries") or []) if q][:2]
        if not fl:  # AI ไม่ตอบ → คำในบทต้องชี้ชัดหลายคำ ไม่งั้นใช้เพลงเล่าเรื่องกลางๆ
            w, n, lead = ML.by_words(t)
            fl = list(w) if n >= 4 and lead >= 2 and "Humorous" not in w else ["Mysterious", "Driving"] if not k else ["Uplifting", "Relaxed"] if k == len(bl) - 1 else ["Grooving", "Relaxed"]
        x = {"a": a, "b": b, "mood": ML.thai_mood(str(s.get("mood") or ""), fl), "feels": fl, "queries": qs or [f"{fl[0].lower()} cinematic", f"{fl[-1].lower()} background"],
             "style": re.sub(r"[^A-Za-z0-9 \-]", " ", str(d.get("style") or "")).strip()[:50],
             "energy": int(s["energy"]) if str(s.get("energy")) in ("1", "2", "3", "4", "5") else 0, "tone": str(s.get("tone") or "")[:60]}
        if out and (set(out[-1]["feels"]) == set(fl) or out[-1]["feels"][0] == fl[0] and abs(out[-1]["energy"] - x["energy"]) <= 1) and b - out[-1]["a"] <= 150:  # อารมณ์เดียวกันติดกัน = เพลงเดียวต่อเนื่อง
            out[-1]["b"] = b
            continue
        out.append(x)
    print("🎼 ช่วงเพลง:", " · ".join(f"{s['a']:.0f}s {s['mood']} ({s['tone'] or '-'})" for s in out))
    return out


def sections(lines: list[tuple], total: float, title: str = "", provider: str = "", cap: float = 25) -> list[dict]:
    """แบ่งเรื่องเป็นช่วงตามอารมณ์ → [{a, b, mood, queries}] ครอบทั้งคลิป · lines = [(เริ่ม, จบ, ข้อความ, หัวข้อบท?)]"""
    lines = [x for x in lines if x[2]]
    if not lines or total < 20:
        return []
    hi = max(1, min(8 if total < 480 else 14, round(total / PER_SEC + 0.2)))
    lo = max(1, min(hi, 2 if total < 150 else 3))
    out: list[dict] = []
    if provider:  # คลิปสั้นช่วงเดียวก็ให้ AI อ่านทั้งบทก่อนเลือกอารมณ์ (เคยเดาจากคำเดียวได้เพลงอบอุ่นในเรื่องลึกลับ)
        try:
            with P.gemini_deadline(cap):
                raw = P._ask_gemini(SECTION_PROMPT.format(
                    title=title[:200], lo=lo, hi=hi, feels=", ".join(ML.FEELS),
                    lines="\n".join(f"{k + 1}. [{x[0]:.0f}s] {x[2][:140]}" for k, x in enumerate(lines))[:24000]), lite_first=True)
            for s in P._parse_json(raw).get("sections") or []:
                k = int(s.get("start") or 0) - 1
                qs = [re.sub(r"[^A-Za-z0-9 \-]", " ", str(q)).strip()[:40] for q in s.get("queries") or []]
                qs = [q for q in qs if q][:2]
                if 0 <= k < len(lines) and qs:
                    fl = [f for f in s.get("feels") or [] if f in ML.FEELS][:3]
                    out.append({"a": 0.0 if not out else float(lines[k][0]), "mood": ML.thai_mood(str(s.get("mood") or ""), fl), "queries": qs,
                                "feels": fl, "energy": int(s["energy"]) if str(s.get("energy")) in "12345" and str(s.get("energy")) else 0})
        except Exception as e:
            print("🎼 AI แบ่งช่วงเพลงไม่ได้ ใช้คำในบทแทน:", str(e)[:120])
            out = []
    if len(out) < lo:  # AI ไม่ตอบ/แบ่งมาน้อยไป (AI ตัวเล็กในเครื่องชอบตอบช่วงเดียว) → แบ่งจากคำในบท
        w = ML.split(lines, total, hi, MIN_SEC)
        if len(w) > len(out) or not out:
            out = w
    if not out:  # ไม่มี AI: แบ่งตามเวลา ตัดตรงต้นบท/ต้นประโยค อารมณ์จากคำในช่วงนั้น
        marks = [0.0]
        heads = [float(x[0]) for x in lines if len(x) > 3 and x[3]]
        for k in range(1, hi):
            want = total * k / hi
            near = [h for h in heads if abs(h - want) < total / hi * 0.45]
            t = min(near or [float(x[0]) for x in lines], key=lambda v: abs(v - want))
            if t - marks[-1] >= MIN_SEC and total - t >= MIN_SEC:
                marks.append(t)
        for k, a in enumerate(marks):
            b = marks[k + 1] if k + 1 < len(marks) else total
            tx = " ".join(x[2] for x in lines if a <= x[0] < b)
            mood, qs = _mood_words(tx)
            s = {"a": a, "mood": mood, "queries": list(qs)}
            out.append(ML.settle(s, tx) if ML.by_words(tx)[1] >= 2 else s)
    keep = _tidy(out, total)
    if len(keep) < lo:  # AI ให้จุดเริ่มเพี้ยน (กระจุกต้น/ท้ายเรื่อง) ตัดแล้วเหลือช่วงเดียว → แบ่งจากคำในบท
        w = _tidy(ML.split(lines, total, hi, MIN_SEC), total)
        keep = w if len(w) > len(keep) else keep
    keep[0]["a"] = 0.0
    for k, s in enumerate(keep):
        s["b"] = keep[k + 1]["a"] if k + 1 < len(keep) else total
        ML.settle(s, " ".join(x[2] for x in lines if s["a"] - 0.5 <= x[0] < s["b"] - 0.5))
    return keep


def _free_local(music_dir: Path) -> list[Path]:
    """เพลงฟรีที่โหลดไว้แล้ว (มีไฟล์เครดิต + สัญญาอนุญาตใช้ได้) — เพลงอื่นในคลังไม่หยิบเอง อาจติดลิขสิทธิ์"""
    out = []
    for c in music_dir.glob("*.credit.json"):
        try:
            if json.loads(c.read_text(encoding="utf-8")).get("license") in MF.OK_LICENSES:
                f = c.with_name(c.name[:-len(".credit.json")])
                if f.is_file():
                    out.append(f)
        except Exception:
            continue
    return sorted(out)


LOUD = re.compile(r"drum ?(and|n|&) ?bass|dnb|hardcore|dubstep|techno|trance|house|edm|metal|punk|rap|hip ?hop|remix|vocal|song|lyric", re.I)


def hissy(f: Path) -> bool:
    """เพลงมีเสียงจี่/ซ่าค้างตลอด (เคยได้เพลงที่ช่วงเบามีแต่เสียงแหลมแถว 10 kHz น่ารำคาญ) → ดูว่ามีช่วงที่ย่านแหลมเด่นนานเกินไหม · ~0.5 วิ/เพลง"""
    import subprocess
    import numpy as np
    try:
        r = subprocess.run(["ffmpeg", "-v", "error", "-t", "90", "-i", str(f), "-ac", "1", "-ar", "32000", "-f", "f32le", "-"], capture_output=True, timeout=20)
        x = np.frombuffer(r.stdout, np.float32)
        n = len(x) // 4096
        if n < 40:
            return False
        P = np.abs(np.fft.rfft(x[:n * 4096].reshape(n, 4096) * np.hanning(4096), axis=1)) ** 2
        hi = P[:, 512:].sum(1) / (P.sum(1) + 1e-12)  # ช่อง 512 = 4 kHz · เพลงปกติ ≤3% ของเวลา เพลงที่จี่ 70%
        return float((hi > 0.15).mean()) > 0.3
    except Exception:
        return False


def _rank(files: list[Path], text: str) -> list[Path]:
    """การ์ดจอฟังเพลง เทียบกับอารมณ์ · หักเพลงที่มีเสียงร้อง (ชนกับเสียงพากย์)"""
    files = [f for f in files if (f.name.startswith(ML.MARK) or not LOUD.search(f.stem)) and not hissy(f)]  # แนวตื๊ด/มีเสียงร้อง ชนเสียงพากย์
    try:
        import smart as SM
        if not files or not SM.ready():
            return files
        E = SM.audio_emb(files)
        q = SM.audio_text_emb([f"{text} instrumental background music", "a person singing vocals", "speech, a person talking"])
        sc = E @ q[0] - 0.6 * (E @ q[1:].T).max(1).clip(0)
        for k, f in enumerate(files):  # คลังเพลงเรียงตามอารมณ์ที่คนแต่งระบุมาแล้ว → การ์ดจอเปลี่ยนลำดับเมื่อต่างชัดเท่านั้น
            sc[k] -= 0.03 * k if f.name.startswith(ML.MARK) else 0
        ok = E @ q[0] > (E @ q[1:].T).max(1)  # ฟังแล้วเหมือนมีคนร้อง/พูดมากกว่าดนตรี = ไม่ใช้
        return [files[k] for k in (-sc).argsort() if ok[k]]
    except Exception as e:
        print("🎼 การ์ดจอเลือกเพลงไม่ได้:", str(e)[-120:])
        return files


def fetch_music(secs: list[dict], music_dir: Path, cap: float = 90) -> list[list[Path]]:
    """หาเพลงให้ทุกช่วง (ค้น+โหลดพร้อมกัน ใช้แค่เน็ต ทำคู่กับการตัดฉากได้) → ตัวเลือกของแต่ละช่วง"""
    t0 = time.time()
    music_dir.mkdir(parents=True, exist_ok=True)

    lib: list[list[Path]] = [[] for _ in secs]
    try:  # 🎼 คลังเพลงบรรเลงที่บอกอารมณ์ทุกเพลงก่อน (ตรงบทกว่าค้นด้วยคำ) · ช่วงที่ไม่ได้ค่อยค้นเว็บอื่น
        lib = ML.pick(secs, music_dir, cap * 0.65)
    except Exception as e:
        print("🎼 เลือกจากคลังเพลงไม่ได้:", str(e)[:120])

    def one(s: dict) -> list[Path]:
        got: list[Path] = []
        for q in s["queries"]:
            if time.time() - t0 > cap * 0.7:
                break
            try:
                for t in MF.search(q, 3)[:2]:
                    f = MF.download(t, music_dir)
                    if f:
                        got.append(f)
            except Exception as e:
                print("🎼 ค้นเพลงไม่ได้:", q, str(e)[:100])
            if got:
                break
        return got
    ex = ThreadPoolExecutor(2)
    futs = [ex.submit(one, s) if not l else ex.submit(lambda l=l: l) for s, l in zip(secs, lib)]
    wait(futs, timeout=max(1, cap - (time.time() - t0)))
    ex.shutdown(wait=False, cancel_futures=True)
    return [f.result() if f.done() and not f.cancelled() and not f.exception() else [] for f in futs]


def choose_music(secs: list[dict], cands: list[list[Path]], music_dir: Path) -> list[Path | None]:
    """เลือกเพลงของแต่ละช่วง ไม่ซ้ำกัน · ช่วงที่หาไม่ได้ → เพลงฟรีที่มีในคลังแล้ว"""
    free, used, out = _free_local(music_dir), set(), []
    for s, c in zip(secs, cands):
        local = ML.local_best(s, free)
        want = f"{s.get('style') or ''} {s['queries'][0]}".strip()  # แนวเสียงเดียวกันทั้งคลิป
        c = _rank([x for x in c if x not in used], want) or _rank([x for x in local if x not in used], want)
        pick = c[0] if c else None
        if pick:
            used.add(pick)
        out.append(pick)
    ML.note_used(out, music_dir)
    print("🎼 เพลงตามช่วง:", " · ".join(f"{s['mood']} → {f.stem if f else 'ไม่มี'}" for s, f in zip(secs, out)))
    return out


def music_items(secs: list[dict], files: list[Path | None], total: float, vol: float = 0.2) -> list[dict]:
    """ช่วง+เพลง → รายการเพลงบนไทม์ไลน์ เฟดซ้อนกันตอนเปลี่ยน · ช่วงที่ไม่มีเพลง → เพลงก่อนหน้ายาวต่อ"""
    out: list[dict] = []
    for s, f in zip(secs, files):
        if not f:
            if out:
                out[-1]["dur"] = round(s["b"] - out[-1]["at"], 2)
            continue
        at = max(0.0, s["a"] - (XF / 2 if out else 0))
        if out:  # เพลงก่อนหน้าจบเลยจุดเปลี่ยนไปนิด ให้สองเพลงซ้อนกันพอดี
            out[-1]["dur"] = round(s["a"] + XF / 2 - out[-1]["at"], 2)
        out.append({"name": f.name, "at": round(at, 2), "dur": round(s["b"] - at, 2), "off": 0, "vol": vol,
                    "fin": 1.5 if not out else XF, "fout": XF, "duck": True, "mood": s["mood"], "auto": True})
    if out:
        out[0]["at"], out[0]["dur"] = 0.0, round(out[0]["dur"] + out[0]["at"], 2)
        out[-1]["fout"] = 4.0
    return out


def credits(items: list[dict], music_dir: Path) -> str:
    lines = []
    for m in items:
        try:
            c = json.loads((music_dir / (m["name"] + ".credit.json")).read_text(encoding="utf-8")).get("credit")
            if c and c not in lines:
                lines.append(c)
        except Exception:
            continue
    return "\n".join(lines)


# ───────── เสียงในฉากวิดีโอ ─────────
def classify(frames: list[Path | None], texts: list[str]) -> list[str]:
    """ฉากวิดีโอแต่ละฉากควรมีเสียงอะไร ("" = ไม่ใส่) · การ์ดจอดูภาพ + คำในบทช่วยยืนยัน · ไม่มีการ์ดจอ = คำในบทอย่างเดียว"""
    word = []
    for t in texts:
        word.append({s[0] for s in SOUNDS if re.search(s[5], t or "")})
    try:
        import smart as SM
        ok = SM.ready() and any(frames)
    except Exception:
        ok = False
    if not ok:
        return [next((s[0] for s in SOUNDS if s[0] in w), "") for w in word]
    import numpy as np
    idx = [k for k, f in enumerate(frames) if f and Path(f).is_file()]
    E = SM.image_emb([frames[k] for k in idx])
    Q, N = SM.text_emb([f"a photo of {s[2]}" for s in SOUNDS]), SM.text_emb(NEUTRAL)
    out = [""] * len(frames)
    amb = {"rain", "storm", "sea", "river", "fire", "forest", "snow", "night", "city", "space"}
    may = np.array([[s[0] in amb or s[0] in word[k] for s in SOUNDS] for k in range(len(frames))])
    for e, k in zip(E, idx):
        sc = Q @ e + np.array([0.025 if s[0] in word[k] else 0.0 for s in SOUNDS])
        sc[~may[k]] = -1  # เสียงการกระทำ (ดาบ/รถ/ระเบิด/กองเชียร์) ต้องมีในบทด้วย ภาพอย่างเดียวเดาผิดบ่อย
        j, base = int(sc.argmax()), float((N @ e).max())
        if sc[j] >= 0.23 and sc[j] > base + 0.015:  # ต้องชัดกว่าภาพทั่วไป ไม่ชัด = ไม่ใส่ดีกว่าใส่ผิด
            out[k] = SOUNDS[j][0]
    return out


def fetch_sound(code: str, sfx_dir: Path) -> str:
    """รหัสเสียง → ref ที่ใช้ได้: ไฟล์ที่มีแล้ว → โหลดเสียง CC0 → เสียงในโปรแกรม → "" """
    s = next((x for x in SOUNDS if x[0] == code), None)
    if not s:
        return ""
    f = sfx_dir / f"{SND_PRE}{s[1].replace('/', '-')}.m4a"
    if f.is_file():
        return "file:" + f.name
    try:
        sfx_dir.mkdir(parents=True, exist_ok=True)
        res = MF._get_json(MF.API + urllib.parse.urlencode(
            {"q": s[3], "license": "cc0,pdm", "page_size": 20, "mature": "false"})).get("results") or []
        cand = [r for r in res if r.get("url") and 6000 <= (r.get("duration") or 0) <= 300000][:3]
        got = []
        for k, r in enumerate(cand):
            raw, tmp = sfx_dir / f".dl_{code}{k}", sfx_dir / f".dl_{code}{k}.m4a"
            try:
                with urllib.request.urlopen(urllib.request.Request(r["url"], headers=MF.UA), timeout=15) as h:
                    raw.write_bytes(h.read(15 * 1024 * 1024))
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-vn", "-t", "40", "-af",
                                "silenceremove=start_periods=1:start_threshold=-50dB,highpass=f=60,loudnorm=I=-20:TP=-3:LRA=7",
                                "-ar", "44100", "-ac", "2", "-c:a", "aac", "-b:a", "128k", str(tmp)], check=True, timeout=40)
                if P.probe(tmp)["duration"] >= 4:
                    got.append(tmp)
            except Exception as e:
                print("🔊 โหลดเสียงไม่ได้:", str(e)[:100])
            finally:
                raw.unlink(missing_ok=True)
        if got:
            best = got[0]
            try:  # การ์ดจอฟังว่าเป็นเสียงนั้นจริง ไม่มีคนพูด/ดนตรีปน
                import smart as SM
                if SM.ready():
                    E = SM.audio_emb(got)
                    q = SM.audio_text_emb([s[3], "a person talking", "music"])
                    sc = E @ q[0] - 0.7 * (E @ q[1:].T).max(1).clip(0)
                    best = got[int(sc.argmax())]
            except Exception:
                pass
            best.replace(f)
            for g in got:
                g.unlink(missing_ok=True)
            return "file:" + f.name
    except Exception as e:
        print("🔊 ค้นเสียงฉากไม่ได้:", s[3], str(e)[:100])
    return "amb:" + s[4] if s[4] else ""


def scene_items(scenes: list[dict], sfx_dir: Path, cap: float = 60) -> list[dict]:
    """scenes = [{a, b, frame, text, si}] เฉพาะฉากวิดีโอ → ของบนไทม์ไลน์ (ฉากติดกันเสียงเดียวกัน = ชิ้นเดียว)"""
    if not scenes:
        return []
    codes = classify([s.get("frame") for s in scenes], [s.get("text") or "" for s in scenes])
    need = [c for c in dict.fromkeys(codes) if c]
    ex = ThreadPoolExecutor(4)
    futs = {c: ex.submit(fetch_sound, c, sfx_dir) for c in need}
    wait(list(futs.values()), timeout=cap)
    ex.shutdown(wait=False, cancel_futures=True)
    refs = {}
    for c, f in futs.items():
        syn = next((s[4] for s in SOUNDS if s[0] == c), "")
        refs[c] = f.result() if f.done() and not f.exception() else ("amb:" + syn if syn else "")
    out: list[dict] = []
    for s, c in zip(scenes, codes):
        ref = refs.get(c)
        if not ref or s["b"] - s["a"] < 0.8:
            continue
        if out and out[-1]["fx"] == ref and s["a"] - (out[-1]["t"] + out[-1]["d"]) < 0.3 and s["b"] - out[-1]["t"] <= 60:
            out[-1]["d"] = round(s["b"] - out[-1]["t"], 2)
            out[-1]["si"] += s["si"]
            continue
        out.append({"kind": "sfx", "fx": ref, "t": round(s["a"], 2), "d": round(s["b"] - s["a"], 2), "vol": AMB_VOL,
                    "auto": True, "si": list(s["si"])})
    return out


def real_items(scenes: list[dict], sfx_dir: Path, jid: str, cap: float = 25) -> tuple[list[dict], list[dict]]:
    """🔊 ฉากที่เป็นฟุตเทจ: เอาเสียงจริงของช่วงนั้นมาตัดเสียงคนพูด/เพลงออก → (ของบนไทม์ไลน์, ฉากที่ยังไม่มีเสียง)"""
    import json
    import stems as ST2
    if not scenes or not ST2.ready():
        return [], scenes
    jobs, idx = [], []
    for k, s in enumerate(scenes):
        try:
            m = json.loads(Path(s["frame"]).with_suffix(".src.json").read_text(encoding="utf-8"))
            f, t = Path(m["v"]), min(float(m["len"]), s["b"] - s["a"])
            if t < 0.8 or not f.is_file() or not P.probe(f)["has_audio"]:
                continue
            jobs.append(([(f, float(m["s"]), t, 1.0)], sfx_dir / f"real_{jid}_{Path(s['frame']).stem}.m4a"))
            idx.append((k, t))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    if not jobs:
        return [], scenes
    sfx_dir.mkdir(parents=True, exist_ok=True)
    got = ST2.beds(jobs, target=-21.0, cap=cap)
    out, used = [], set()
    for (k, t), f in zip(idx, got):
        if f:
            s = scenes[k]
            out.append({"kind": "sfx", "fx": "file:" + f.name, "t": round(s["a"], 2), "d": round(t, 2), "vol": AMB_VOL, "auto": True, "si": list(s["si"])})
            used.add(k)
    return out, [s for k, s in enumerate(scenes) if k not in used]


def label(ref: str) -> str:
    if ref.startswith("file:real_"):
        return "เสียงจริงในฉาก"
    if ref.startswith("file:"):
        return Path(ref[5:]).stem.replace(SND_PRE, "")
    if ref.startswith("amb:"):
        import graphics as G
        return re.sub(r"^\W+", "", (G.AMB.get(ref[4:]) or [ref[4:]])[0])
    return ref
