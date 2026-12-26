"""🎼 คลังเพลงบรรเลงฟรีสำหรับคลิปยาว — incompetech.com (Kevin MacLeod, CC BY 4.0: ใช้ได้แม้ช่องเปิดรายได้ ต้องใส่เครดิต)
เว็บทำรายการเพลงไว้ให้โปรแกรมอ่านโดยเฉพาะ (incompetech.com/agent-section) มีอารมณ์ เครื่องดนตรี จังหวะ ของทุกเพลง
· starter() โหลดชุดตั้งต้น 11 อารมณ์ อารมณ์ละ 4 เพลง ไว้ในคลังครั้งเดียว
· pick() คลิปยาว: เลือกเพลงจากทั้ง 1,400 เพลงให้ตรงอารมณ์ของแต่ละช่วงบท (โหลดเฉพาะที่ใช้)"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import musicfind as MF

LIST = "https://incompetech.com/music/royalty-free/pieces.json"
MP3 = "https://incompetech.com/music/royalty-free/mp3-royaltyfree/"
MARK = "♫ "  # ขึ้นต้นชื่อไฟล์ของคลังนี้: "♫ ลึกลับ - ชื่อเพลง.mp3"
FEELS = ["Dark", "Grooving", "Relaxed", "Bright", "Calming", "Bouncy", "Driving", "Mysterious", "Intense", "Eerie", "Unnerving",
         "Somber", "Mystical", "Uplifting", "Humorous", "Epic", "Action", "Suspenseful", "Aggressive"]
# แนวที่ไม่เหมาะเป็นเพลงรองเสียงพากย์: เพลงเทศกาล · เสียงสั้น · โพลก้า · เปียโนหนังเงียบ ฯลฯ
BAD_GENRE = {"3", "6", "9", "12", "15", "18", "20", "21", "23", "26"}
FAMOUS = {"sneaky snitch", "monkeys spinning monkeys", "fluffing a duck", "carefree", "scheming weasel faster", "scheming weasel slower",
          "local forecast", "local forecast - elevator", "local forecast - slower", "wallpaper", "cipher", "investigations", "hyperfun",
          "pixelland", "merry go", "the builder", "run amok", "hall of the mountain king"}  # ได้ยินจนชิน/กลายเป็นมีม → ใช้เป็นตัวหลังๆ
# อารมณ์ในคลัง: (ชื่อ, ความรู้สึกที่ต้องมี, ความรู้สึกที่ห้ามมี, แนวที่เข้ากัน)
MOODS = [
    ("ลึกลับ", {"Mysterious", "Suspenseful"}, {"Humorous", "Bouncy", "Bright", "Aggressive"}, {"22", "10", "5", "7"}),
    ("น่ากลัว", {"Eerie", "Unnerving", "Dark"}, {"Humorous", "Bouncy", "Bright", "Grooving"}, {"10", "22"}),
    ("ตื่นเต้น", {"Driving", "Intense", "Action"}, {"Humorous", "Relaxed", "Calming"}, {"22", "7", "5"}),
    ("ยิ่งใหญ่", {"Epic", "Uplifting", "Intense"}, {"Humorous", "Relaxed", "Unnerving", "Bouncy"}, {"22", "5", "4"}),
    ("เศร้า", {"Somber", "Calming", "Relaxed"}, {"Humorous", "Bouncy", "Bright", "Unnerving", "Eerie", "Grooving"}, {"5", "22", "4"}),
    ("สงบ", {"Calming", "Relaxed"}, {"Dark", "Eerie", "Unnerving", "Humorous", "Somber", "Intense"}, {"5", "22", "7"}),
    ("อบอุ่น", {"Uplifting", "Bright", "Relaxed"}, {"Dark", "Eerie", "Humorous", "Aggressive", "Epic"}, {"5", "22"}),
    ("สนุก", {"Bright", "Bouncy", "Grooving"}, {"Dark", "Eerie", "Somber", "Unnerving"}, {"5", "7", "8", "16"}),
    ("ตลก", {"Humorous", "Bouncy"}, {"Dark", "Eerie", "Somber", "Aggressive"}, {"22", "24", "5", "11"}),
    ("ล้ำสมัย", {"Mystical", "Mysterious", "Driving"}, {"Humorous", "Bouncy"}, {"7"}),
    ("เล่าเรื่อง", {"Grooving", "Relaxed", "Mysterious"}, {"Humorous", "Aggressive", "Unnerving", "Bouncy"}, {"5", "7", "22"}),
]
# คำอารมณ์ไทยที่ soundscape เดาเองตอนไม่มี AI → ความรู้สึกของเพลง
THAI = {"เศร้า": ["Somber", "Calming"], "ลึกลับ": ["Mysterious", "Suspenseful"], "ยิ่งใหญ่": ["Epic", "Intense"], "ฮึกเหิม": ["Driving", "Uplifting"],
        "อบอุ่น": ["Relaxed", "Bright"], "ล้ำสมัย": ["Mystical", "Mysterious"], "ย้อนอดีต": ["Somber", "Mystical"], "ขำขัน": ["Humorous", "Bouncy"],
        "เล่าเรื่อง": ["Grooving", "Relaxed"]}
FEEL_TH = {"Mysterious": "ลึกลับ", "Suspenseful": "ลุ้น", "Eerie": "หลอน", "Unnerving": "น่ากลัว", "Dark": "มืดหม่น", "Epic": "ยิ่งใหญ่", "Intense": "เข้มข้น",
           "Action": "ตื่นเต้น", "Driving": "เร่งเร้า", "Aggressive": "ดุดัน", "Somber": "เศร้า", "Calming": "สงบ", "Relaxed": "ผ่อนคลาย", "Uplifting": "มีหวัง",
           "Bright": "สดใส", "Bouncy": "สนุก", "Grooving": "เพลินๆ", "Humorous": "ขำขัน", "Mystical": "เวทมนตร์"}
OPP = {"Humorous": 2.5, "Bouncy": 1.5, "Bright": 1.2, "Aggressive": 1.5, "Unnerving": 1.5, "Eerie": 1.2, "Epic": 0.8, "Somber": 0.8, "Dark": 0.6, "Grooving": 0.7}
_lock = threading.Lock()
_mem: list[dict] = []
_state = {"status": "", "done": 0, "total": 0, "message": ""}


def _secs(t: str) -> int:
    try:
        h, m, s = (int(x) for x in str(t).split(":"))
        return h * 3600 + m * 60 + s
    except ValueError:
        return 0


def catalog(root: Path) -> list[dict]:
    """รายการเพลงทั้งหมดที่ใช้เป็นเพลงรองพากย์ได้ (เก็บไว้ 30 วัน · เน็ตล่ม → ใช้ของเดิม)"""
    global _mem
    if _mem:
        return _mem
    f = Path(root) / "musiclib.json"
    raw = None
    if not f.is_file() or time.time() - f.stat().st_mtime > 30 * 86400:
        try:
            with urllib.request.urlopen(urllib.request.Request(LIST, headers=MF.UA), timeout=30) as r:
                raw = json.loads(r.read(8 * 1024 * 1024))
            if not isinstance(raw, list) or len(raw) < 200:
                raise ValueError("รายการเพลงผิดปกติ")
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            print("🎼 อ่านรายการเพลงไม่ได้:", str(e)[:100])
            raw = None
    if raw is None:
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
    out = []
    for t in raw:
        try:
            feel = {x.strip() for x in str(t.get("feel") or "").split(",") if x.strip() in FEELS}
            n = _secs(t.get("length"))
            if not feel or str(t.get("genre")) in BAD_GENRE or not 80 <= n <= 900 or "/by/4.0" not in str(t.get("license")) \
                    or re.search(r"\b(vocals?|voices?|choir|chant|singing|spoken)\b", f"{t.get('instruments')}", re.I):
                continue
            fn = str(t.get("filename") or "")
            if not fn.lower().endswith(".mp3") or "/" in fn or "\\" in fn:
                continue
            out.append({"title": str(t["title"]), "url": MP3 + urllib.parse.quote(fn), "feel": feel, "sec": n, "genre": str(t.get("genre")),
                        "bpm": int(re.sub(r"\D", "", str(t.get("bpm") or "")) or 0), "credit": str(t.get("credit") or ""),
                        "words": set(re.findall(r"[a-z]{4,}", f"{t.get('instruments')} {t.get('description')} {t.get('title')}".lower()))})
        except (KeyError, TypeError, ValueError):
            continue
    _mem = out
    return out


def mood_of(t: dict) -> str:
    """หมวดอารมณ์ของเพลง (เพลงเดิมได้หมวดเดิมเสมอ → ชื่อไฟล์ไม่เปลี่ยน)"""
    def sc(m):
        return len(t["feel"] & m[1]) / len(m[1] | t["feel"]) * 3 - len(t["feel"] & m[2]) + (0.4 if t["genre"] in m[3] else 0)
    return max(MOODS, key=sc)[0]


def fname(t: dict) -> str:
    return f"{MARK}{mood_of(t)} - {MF._safe(t['title'])}.mp3"


def download(t: dict, dest: Path) -> Path | None:
    """โหลดเพลง + ไฟล์เครดิต · เพลงที่บอสลบทิ้งไม่กลับมา"""
    dest = Path(dest)
    out = dest / fname(t)
    if out.is_file():
        return out
    if out.name in MF.skipped(dest):
        return None
    dest.mkdir(parents=True, exist_ok=True)
    raw = dest / f".dl_{abs(hash(t['url'])) % 10**8}"
    tmp = dest / f".mk_{abs(hash(t['url'])) % 10**8}.mp3"
    try:
        with urllib.request.urlopen(urllib.request.Request(t["url"], headers=MF.UA), timeout=40) as r, open(raw, "wb") as f:
            got, t0 = 0, time.time()
            while chunk := r.read(1 << 16):
                got += len(chunk)
                if time.time() - t0 > 120:
                    raise RuntimeError("เว็บเพลงส่งช้าเกินไป")
                if got > 60 * 1024 * 1024:
                    raise RuntimeError("ไฟล์ใหญ่เกิน")
                f.write(chunk)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-vn", "-map_metadata", "-1", "-t", "420", "-c:a", "libmp3lame", "-b:a", "160k", str(tmp)],
                       check=True, timeout=120)
        c = {"title": t["title"], "creator": "Kevin MacLeod", "license": "by", "license_version": "4.0", "link": "https://incompetech.com",
             "duration": t["sec"], "mood": mood_of(t), "feel": sorted(t["feel"]), "lib": 1,
             "credit": f'🎵 "{t["title"]}" Kevin MacLeod (incompetech.com) · Licensed under Creative Commons: By Attribution 4.0 · '
                       "http://creativecommons.org/licenses/by/4.0/"}
        out.with_name(out.name + ".credit.json").write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
        tmp.replace(out)
        return out
    except Exception as e:
        print("🎼 โหลดเพลงไม่ได้:", t["title"], str(e)[:100])
        return None
    finally:
        raw.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)


# ───────── ชุดตั้งต้น ─────────

def starter_list(root: Path, per: int = 4) -> list[dict]:
    cat, out, seen = catalog(root), [], set()
    for name, want, no, genre in MOODS:
        c = []
        for t in cat:
            if mood_of(t) != name or t["title"].lower() in FAMOUS or not 120 <= t["sec"] <= 420:
                continue
            s = 3 * len(t["feel"] & want) / len(want) - 2 * len(t["feel"] & no) - 0.5 * len(t["feel"] - want) + (1 if t["genre"] in genre else 0) \
                + (0.3 if t["sec"] >= 180 else 0)
            c.append((-s, t["title"], t))
        got = 0
        for _, ti, t in sorted(c, key=lambda x: x[:2]):
            base = re.sub(r"\W.*$", "", ti.lower())  # ชื่อชุดเดียวกัน (Long Note One/Two/…) เอาแค่เพลงเดียว
            if base in seen and len(base) > 3:
                continue
            seen.add(base)
            out.append(t)
            got += 1
            if got >= per:
                break
    return out


def have(music_dir: Path) -> int:
    return sum(1 for _ in Path(music_dir).glob(MARK + "*.mp3")) if Path(music_dir).is_dir() else 0


def status(music_dir: Path) -> dict:
    return {**_state, "have": have(music_dir)}


def starter(music_dir: Path) -> None:
    """โหลดชุดตั้งต้นเบื้องหลัง (ทีละเพลง เว้นจังหวะ ไม่รบกวนเว็บเขา) · กดซ้ำ = โหลดเฉพาะที่ขาด"""
    with _lock:
        if _state["status"] == "working":
            return
        _state.update(status="working", done=0, total=0, message="")

    def run():
        try:
            ls = starter_list(Path(music_dir).parent)
            if not ls:
                raise RuntimeError("ต่อเว็บเพลงไม่ได้ ลองใหม่อีกครั้ง")
            _state["total"], bad = len(ls), 0
            for t in ls:
                new = not (Path(music_dir) / fname(t)).is_file()
                ok = download(t, music_dir)
                bad = 0 if ok or not new or fname(t) in MF.skipped(Path(music_dir)) else bad + 1
                if bad >= 4:
                    raise RuntimeError("โหลดเพลงไม่ได้หลายเพลงติดกัน ลองใหม่ภายหลัง")
                _state["done"] += 1
                if new:
                    time.sleep(1)
            _state["status"] = "done"
        except Exception as e:
            _state.update(status="error", message=str(e)[:120])
    threading.Thread(target=run, daemon=True).start()


# ───────── เลือกเพลงให้ตรงช่วงของบท ─────────

def _used(root: Path, add: list[str] | None = None) -> list[str]:
    """เพลงที่คลิปก่อนๆ ใช้ไป (จำ 60 เพลงล่าสุด) → คลิปถัดไปไม่ซ้ำเพลงเดิม"""
    f = Path(root) / "music_used.json"
    try:
        got = [str(x) for x in json.loads(f.read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError):
        got = []
    if add:
        got = ([x for x in got if x not in add] + add)[-60:]
        try:
            f.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return got


# คำในบทไทย → อารมณ์เพลง (ใช้ตรวจ AI: เคยให้เพลงล่องลอยในฉากพ่อแม่หายไปกับทะเล)
WORDS = [
    (["Intense", "Driving", "Action"], r"พายุ|ซัด|โถม|ถล่ม|ระเบิด|หนีตาย|หนีเอาชีวิต|เอาชีวิตรอด|แข่งกับเวลา|ไล่ล่า|รุนแรง|วินาที(?:เดียว|สุดท้าย)|ปะทะ|ต่อสู้|โจมตี|บุก|พุ่งชน|ตะโกน|ฉุกเฉิน|เฉียดตาย|วิ่งหนี"),
    (["Epic", "Intense"], r"สงคราม|กองทัพ|สู้รบ|ออกรบ|จักรวรรดิ|ยิ่งใหญ่|ศึก|ราชา|ผู้พิชิต|มหากาพย์"),
    (["Somber", "Calming"], r"เสียชีวิต|จากไป|สูญเสีย|เศร้า|ร้องไห้|น้ำตา|คิดถึง|อาลัย|ไม่มีวัน(?:กลับ|มาถึง)|ไม่ได้(?:พบ|เจอ).{0,12}อีกเลย|รอ.{0,14}ทั้งชีวิต|เฝ้ารอ|กำพร้า|เดียวดาย|เงียบงัน|ลูก(?:สาว|ชาย)|ภรรยา|พ่อแม่|โศก|หัวใจสลาย"),
    (["Mysterious", "Suspenseful"], r"ลึกลับ|ปริศนา|ไร้ร่องรอย|หายตัว|หายไปอย่าง|ไม่มีใครรู้|ไม่มีคำอธิบาย|คำสาป|ความลับ|ซ่อนอยู่|เบาะแส|น่าสงสัย|ตำนาน|คำถาม"),
    (["Eerie", "Unnerving"], r"ผี|หลอน|สยอง|ศพ|ปีศาจ|วิญญาณ|ฆาตกร|เลือดสาด|ขนลุก|น่ากลัว|ต้องสาป"),
    (["Uplifting", "Bright"], r"ความหวัง|สำเร็จ|ชัยชนะ|กล้าหาญ|แรงบันดาลใจ|ภูมิใจ|รอดชีวิต|เริ่มต้นใหม่|แสงแรก|ฝันเป็นจริง|แชมป์|ปาฏิหาริย์"),
    (["Humorous", "Bouncy"], r"ตลก|ขำ|ฮา(?![วยมก-ฮ])|เพี้ยน|เกรียน|ป่วน|หัวเราะ"),
    (["Mystical", "Mysterious"], r"อวกาศ|จักรวาล|กาแล็กซี|ดวงดาว|หลุมดำ|เวทมนตร์|มิติ|ควอนตัม|เอเลี่ยน|มนุษย์ต่างดาว"),
    (["Relaxed", "Bright"], r"น่ารัก|อบอุ่น|ครอบครัว|เด็กน้อย|ลูกแมว|ลูกหมา|สบายๆ|อร่อย|ธรรมชาติ"),
]


def by_words(text: str) -> tuple[list[str], int, int]:
    """อารมณ์จากคำในบท → (ความรู้สึก, กี่คำ, นำที่สองกี่คำ)"""
    n = sorted(((len(set(re.findall(p, text))), -k) for k, (_, p) in enumerate(WORDS)), reverse=True)
    top, k = n[0]
    return (WORDS[-k][0], top, top - n[1][0]) if top else ([], 0, 0)


def split(lines: list[tuple], total: float, hi: int, min_sec: float) -> list[dict]:
    """แบ่งช่วงอารมณ์จากคำในบทล้วนๆ (ไม่ต้องมี AI): หาจุดตัดที่ทำให้แต่ละช่วงมีคำไปทางเดียวกันที่สุด · บทไม่มีคำบอกอารมณ์ → []"""
    n = len(lines)
    if not n:
        return []
    V = [[len(set(re.findall(p, x[2]))) for _, p in WORDS] for x in lines]
    acc = [[0] * len(WORDS)]
    for v in V:
        acc.append([a + b for a, b in zip(acc[-1], v)])
    T = [0.0] + [float(x[0]) for x in lines[1:]] + [total]
    head = [len(x) > 3 and bool(x[3]) for x in lines] + [False]

    def val(i: int, j: int) -> tuple[float, int]:
        c = [b - a for a, b in zip(acc[i], acc[j])]
        k = max(range(len(c)), key=lambda q: c[q])
        return c[k] - 0.35 * (sum(c) - c[k]), k
    most = max(120.0, 2 * total / hi)  # เพลงเดียวไม่ลากยาวเกินไป (คลิป 20 นาทีเคยได้เพลงท้ายยาว 16 นาที)
    best: dict = {(0, 0): (0.0, [])}
    for m in range(1, hi + 1):
        for j in range(1, n + 1):
            for i in range(j):
                p = best.get((m - 1, i))
                if p is None or T[j] - T[i] > most or T[j] - T[i] < min_sec and not (i == 0 and j == n):
                    continue
                v, k = val(i, j)
                sc = p[0] + v - (1.2 if i else 0) + (0.4 if i and head[i] else 0)
                if (m, j) not in best or sc > best[m, j][0]:
                    best[m, j] = (sc, p[1] + [(i, k)])
    end = [best[m, n] for m in range(1, hi + 1) if (m, n) in best]
    if not end or not any(acc[-1]):
        return []
    out = []
    for i, k in max(end, key=lambda x: x[0])[1]:
        out.append({"a": T[i], "mood": thai_mood("", WORDS[k][0]), "feels": list(WORDS[k][0]), "queries": [f"{WORDS[k][0][0].lower()} cinematic", f"{WORDS[k][0][-1].lower()} background"]})
    return out


def settle(s: dict, text: str) -> dict:
    """AI กับคำในบทเห็นต่างกันชัด (คำชี้ไปทางเดียว ≥3 คำ และไม่ทับกับที่ AI ตอบเลย) → ยึดคำในบท · AI ไม่ตอบอารมณ์ → ใช้คำในบท"""
    fl, n, lead = by_words(text)
    ai = [f for f in s.get("feels") or [] if f in FEELS]
    if fl and (not ai or (n >= 3 and lead >= 1 and not set(ai) & set(fl))):
        if ai:
            print(f"🎼 ช่วง {s.get('a', 0):.0f} วิ: AI ว่า {', '.join(ai)} แต่คำในบทไปทาง {', '.join(fl)} → ใช้ตามบท")
        s["feels"], s["mood"] = list(fl), thai_mood("", fl)
        s["queries"] = [f"{fl[0].lower()} cinematic", f"{fl[-1].lower()} background"]
        s["energy"] = {"Intense": 5, "Epic": 5, "Somber": 1, "Mysterious": 2, "Eerie": 2, "Uplifting": 3, "Humorous": 3, "Mystical": 2, "Relaxed": 2}.get(fl[0], 0)
    elif fl and n >= 3 and lead >= 1:  # เห็นตรงกันบางส่วน (AI ว่า เศร้า+น่ากลัว · บทว่าเศร้า) → ตัดส่วนที่บทไม่รองรับออก
        s["feels"] = [f for f in ai if f in fl] + [f for f in fl if f not in ai][:1]
    return s


def thai_mood(m: str, feels: list[str]) -> str:
    """ป้ายอารมณ์บนไทม์ไลน์เป็นไทยเสมอ (AI ในเครื่องชอบตอบอังกฤษ)"""
    if re.search(r"[ก-๙]", m):
        return m[:14]
    return next((FEEL_TH[f] for f in feels if f in FEEL_TH), "เล่าเรื่อง")


def feels_of(s: dict) -> list[str]:
    got = [f for f in s.get("feels") or [] if f in FEELS]
    return got or THAI.get(s.get("mood") or "", []) or ["Relaxed", "Mysterious"]


def score(t: dict, s: dict, used: list[str], local: set[str]) -> float:
    want = set(feels_of(s))
    sc = 4 * len(t["feel"] & want) / len(want) - 0.45 * len(t["feel"] - want)
    sc -= sum(OPP.get(x, 0) for x in t["feel"] - want)  # อารมณ์ตรงข้าม (เพลงตลกในฉากเศร้า) = ตกไปเลย
    kw = {w for q in s.get("queries") or [] for w in re.findall(r"[a-z]{4,}", q.lower())} - {"music", "background", "instrumental", "cinematic", "ambient"}
    sc += 0.5 * min(2, len(kw & t["words"]))
    e = s.get("energy") or 0
    if e and t["bpm"]:
        sc -= min(1.0, abs((60 + 18 * e) - t["bpm"]) / 90) * 0.8
    need = float(s.get("b") or 0) - float(s.get("a") or 0)
    if need > t["sec"] * 1.3:  # เพลงสั้นกว่าช่วงมาก → ต้องวนซ้ำ ฟังแล้วรู้
        sc -= 0.8
    if t["title"].lower() in FAMOUS:
        sc -= 1.5
    if t["genre"] in ("8", "11", "16", "19") and not want & {"Grooving", "Bouncy", "Humorous", "Action", "Aggressive"}:  # ฟังก์/แจ๊ส/ป๊อป/ร็อก เด่นเกินเป็นเพลงรองเล่าเรื่อง
        sc -= 0.8
    n = fname(t)
    if n in used:
        sc -= 2.5 if n in used[-24:] else 1.0
    return sc + (0.6 if n in local else 0)


def pick(secs: list[dict], music_dir: Path, cap: float = 60, per: int = 3) -> list[list[Path]]:
    """ตัวเลือกเพลงของทุกช่วง (ดีสุดก่อน ไม่ซ้ำข้ามช่วง) — ให้การ์ดจอฟังตัดสินต่อใน soundscape"""
    from concurrent.futures import ThreadPoolExecutor, wait
    t0, music_dir = time.time(), Path(music_dir)
    cat = catalog(music_dir.parent)
    if not cat:
        return [[] for _ in secs]
    used, skip = _used(music_dir.parent), set(MF.skipped(music_dir))
    local = {p.name for p in music_dir.glob(MARK + "*.mp3")} if music_dir.is_dir() else set()
    taken: set[str] = set()
    plan = []
    for s in secs:
        r = sorted(((score(t, s, used, local), t["title"], t) for t in cat if fname(t) not in skip and t["title"] not in taken),
                   key=lambda x: (-x[0], x[1]))[:per]
        plan.append([t for v, _, t in r if v > 0.8])
        taken.update(t["title"] for t in plan[-1])
    ex = ThreadPoolExecutor(3)
    futs: list[list] = [[] for _ in plan]
    for k in range(per):  # เพลงที่ตรงสุดของทุกช่วงก่อน แล้วค่อยตัวสำรอง (เน็ตช้าก็ได้ครบทุกช่วง)
        for i, p in enumerate(plan):
            if k < len(p):
                futs[i].append(ex.submit(download, p[k], music_dir))
    first = [f for fs in futs for f in fs]
    if first:
        wait(first, timeout=max(1, cap - (time.time() - t0)))
    ex.shutdown(wait=False, cancel_futures=True)
    return [[f.result() for f in fs if f.done() and not f.cancelled() and not f.exception() and f.result()] for fs in futs]


def local_best(s: dict, files: list[Path], n: int = 6) -> list[Path]:
    """เน็ตใช้ไม่ได้: เพลงฟรีที่มีในเครื่อง เรียงตามอารมณ์ที่ตรงช่วงนี้ (เพลงนอกคลังที่ไม่รู้อารมณ์อยู่ท้าย)"""
    want = set(feels_of(s))

    def sc(f: Path) -> float:
        try:
            fl = set(json.loads(f.with_name(f.name + ".credit.json").read_text(encoding="utf-8")).get("feel") or [])
        except (OSError, ValueError):
            fl = set()
        return 4 * len(fl & want) / len(want) - sum(OPP.get(x, 0.3) for x in fl - want) if fl else 0.5
    return sorted(files, key=lambda f: -sc(f))[:n]


def note_used(files: list[Path | None], music_dir: Path) -> None:
    ns = [Path(f).name for f in files if f and Path(f).name.startswith(MARK)]
    if ns:
        _used(Path(music_dir).parent, ns)
