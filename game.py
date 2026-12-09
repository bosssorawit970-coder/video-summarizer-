"""
โหมดเกม MLBB / LoL: หาช็อตเด็ดจากเสียงประกาศในเกม (Double Kill, Maniac, Savage …)
ร่วมกับช่วงที่เสียงไฟต์ดังขึ้น แล้วให้ AI เขียนบทพากย์แบบแคสเตอร์
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pipeline as P

# (รูปแบบคำในเสียงประกาศ, ป้ายที่แสดงบนจอ, คะแนนความเด็ด)
EVENTS = [
    (r"\bsavage\b", "SAVAGE", 10),
    (r"\bmaniac\b", "MANIAC", 8),
    (r"\bwiped?\s*out\b", "WIPED OUT", 8),
    (r"\btriple\s*kill", "TRIPLE KILL", 6),
    (r"\b(legendary|godlike|unstoppable|rampage|killing\s*spree|monster\s*kill|mega\s*kill)\b",
     "KILLING SPREE", 5),
    (r"\bvictory\b", "VICTORY", 5),
    (r"\bdouble\s*kill", "DOUBLE KILL", 4),
    (r"\blord\b", "LORD", 4),
    (r"\bshut\s*down\b", "SHUTDOWN", 3),
    (r"\bfirst\s*blood\b", "FIRST BLOOD", 3),
    (r"\bturtle\b", "TURTLE", 2),
    (r"(enemy has been slain|you have slain)", "KILL", 2),
]

# ป้ายสำหรับช็อตที่ AI ดูจากภาพ / ผู้ใช้กด ⭐ เอง (ไม่มีเสียงประกาศ)
EXTRA_LABELS = [("OUTPLAY", 6), ("NICE PLAY", 5), ("ESCAPE", 5), ("TEAMFIGHT", 4), ("CLUTCH", 6)]
# League of Legends (เสียงประกาศภาษาอังกฤษ) — Penta = เด็ดสุด
LOL_EVENTS = [
    (r"\bpenta\s*kill", "PENTA KILL", 10),
    (r"\bquadra\s*kill", "QUADRA KILL", 8),
    (r"\bace\b", "ACE", 7),
    (r"\btriple\s*kill", "TRIPLE KILL", 6),
    (r"\bbaron\b", "BARON", 6),
    (r"\b(legendary|godlike|unstoppable|rampage|dominating|killing\s*spree)\b", "KILLING SPREE", 5),
    (r"\bvictory\b", "VICTORY", 5),
    (r"\bdefeat\b", "DEFEAT", 3),
    (r"\bdouble\s*kill", "DOUBLE KILL", 4),
    (r"\b(elder|dragon|drake)\b", "DRAGON", 4),
    (r"\bshut\s*down\b", "SHUTDOWN", 3),
    (r"\bfirst\s*blood\b", "FIRST BLOOD", 3),
    (r"\binhibitor\b", "INHIBITOR", 2),
    (r"(enemy has been slain|you have slain)", "KILL", 2),
]

GAMES = {
    "mlbb": {"name": "Mobile Legends: Bang Bang (MLBB)", "short": "MLBB", "events": EVENTS,
             "hint": "First Blood. Double Kill. Triple Kill. Maniac. Savage. "
                     "An enemy has been slain. Wiped out. Shutdown. Lord. Victory.",
             "objectives": "ปิดลอร์ด/เทอร์เทิล", "obj_labels": "LORD, TURTLE",
             "tags": "#MLBB #MobileLegends #ไฮไลต์"},
    "lol": {"name": "League of Legends (LoL)", "short": "LoL", "events": LOL_EVENTS,
            "hint": "First Blood. Double Kill. Triple Kill. Quadra Kill. Penta Kill. Ace. "
                    "An enemy has been slain. Shutdown. Legendary. Baron. Dragon. Victory.",
            "objectives": "ปิดบารอน/มังกร", "obj_labels": "BARON, DRAGON",
            "tags": "#LeagueOfLegends #LoL #ไฮไลต์"},
}


def game_info(game: str) -> dict:
    return GAMES.get(game or "mlbb", GAMES["mlbb"])


LABEL_SCORE = ({lb: sc for _, lb, sc in LOL_EVENTS} | {lb: sc for _, lb, sc in EVENTS}
               | dict(EXTRA_LABELS))

BEFORE, AFTER = 7.0, 2.5   # ช็อตเริ่มก่อนเสียงประกาศ (จังหวะไฟต์) และจบหลังประกาศ


def loudness(wav: Path, hop: float = 0.5):
    """ความดังของเสียง (dB) ทุก 0.5 วินาที"""
    import numpy as np
    a = P.load_wav(wav)
    n = int(16000 * hop)
    frames = len(a) // n
    if frames == 0:
        return np.zeros(1), hop
    x = a[:frames * n].reshape(frames, n)
    db = 20 * np.log10(np.sqrt((x ** 2).mean(axis=1)) + 1e-6)
    k = np.ones(5) / 5  # เกลี่ยให้เรียบ
    return np.convolve(db, k, mode="same"), hop


def detect_events(wav: Path, model_name: str, duration: float, progress: P.Progress,
                  game: str = "mlbb") -> list[dict]:
    """ถอดเสียงประกาศในเกม (ภาษาอังกฤษ) แล้วหาคำสำคัญพร้อมเวลา"""
    progress(0, f"กำลังโหลดโมเดลฟังเสียงเกม ({model_name})")
    try:
        model = P._load_whisper(model_name)
        return _detect(model, wav, duration, progress, game)
    except Exception as e:
        if not P.has_gpu():
            raise
        print("GPU ใช้ไม่ได้ เปลี่ยนเป็น CPU:", e)
        return _detect(P._load_whisper(model_name, force_cpu=True), wav, duration, progress, game)


def _detect(model, wav: Path, duration: float, progress: P.Progress, game: str = "mlbb") -> list[dict]:
    gi = game_info(game)
    segments, _ = model.transcribe(
        P.load_wav(wav), language="en", vad_filter=False, word_timestamps=True,
        condition_on_previous_text=False, beam_size=5,
        initial_prompt=gi["hint"])
    events = []
    for s in segments:
        if duration > 0:
            progress(min(99, s.end / duration * 100),
                     f"ฟังเสียงเกมแล้ว {P.fmt_time(s.end)} / {P.fmt_time(duration)}")
        words = list(s.words or [])
        text = " ".join(w.word.strip() for w in words).lower() if words else s.text.lower()
        for pat, label, score in gi["events"]:
            for m in re.finditer(pat, text):
                t = s.start
                if words:  # หาเวลาของคำที่ตรงจริงๆ
                    pos = 0
                    for w in words:
                        pos += len(w.word.strip()) + 1
                        if pos > m.start():
                            t = w.start
                            break
                events.append({"t": round(float(t), 2), "label": label, "score": score})
    # ตัดซ้ำ: ป้ายเดียวกันห่างกันไม่ถึง 3 วินาที = ครั้งเดียวกัน
    events.sort(key=lambda e: e["t"])
    out = []
    for e in events:
        if out and out[-1]["label"] == e["label"] and e["t"] - out[-1]["t"] < 3:
            continue
        out.append(e)
    return out


VISION_PROMPT = """คุณเป็นโค้ชและแคสเตอร์เกม {game}
ด้านล่างคือภาพจากคลิปอัดหน้าจอของผู้เล่น ช่วงละ 3 ภาพ (ก่อน / ระหว่าง / หลังจังหวะที่เสียงไฟต์ดังที่สุด — ภาพหลังมักเห็นป้ายประกาศ)
ให้ดูภาพแล้วให้คะแนนว่าแต่ละช่วงน่าเอาไปทำคลิปไฮไลต์แค่ไหน
- 8-10: ช็อตเด็ดชัดเจน เช่น เก็บคิลหลายตัว หลบสกิลสวย เลือดน้อยแล้วรอด ไฟต์ใหญ่ชนะ {objectives}
- 5-7: ไฟต์ธรรมดาที่มีลุ้น
- 0-4: เดินเลน ฟาร์ม ไม่มีอะไร หรือภาพไม่ใช่ในเกม (หน้าเมนู โหลด)
สำคัญ: ถ้าเห็น "ป้ายประกาศบนจอ" (ตัวหนังสือใหญ่กลาง/บนจอ ภาษาอังกฤษหรือไทย เช่น Double Kill, Triple Kill,
Quadra Kill, Penta Kill, Ace, Shutdown, First Blood, ดับเบิ้ลคิล, ทริปเปิ้ลคิล, สังหาร…) หรือแถบแจ้งการฆ่า (kill feed)
ที่แสดงว่าผู้เล่นคนนี้เก็บได้หลายคิลติดกัน ให้ใช้ label ตามป้ายนั้น (เป็นภาษาอังกฤษตัวใหญ่) และให้คะแนน 8-10
label เลือกจาก: {kill_labels}, OUTPLAY, NICE PLAY, ESCAPE, TEAMFIGHT, CLUTCH, KILL, {obj_labels} หรือ "" ถ้าไม่เด่น
desc: อธิบายสั้นๆ ภาษาไทยว่าเกิดอะไรขึ้น (ไม่เกิน 60 ตัวอักษร ห้ามเดาชื่อฮีโร่ถ้าไม่แน่ใจ)
ตอบ JSON เท่านั้น: {{"moments": [{{"id": 1, "score": 0, "label": "", "desc": ""}}, ...]}} ครบทุกช่วง"""


def vision_moments(src: Path, loud, hop: float, duration: float, events: list[dict],
                   workdir: Path, progress=None, max_n: int = 12, game: str = "mlbb") -> list[dict]:
    """ให้ Gemini ดูภาพช่วงที่เสียงไฟต์ดังแต่ไม่มีเสียงประกาศ → หาช็อตเด็ดที่ระบบเสียงหาไม่เจอ"""
    gi = game_info(game)
    import base64
    import os
    import numpy as np
    if not (os.environ.get("GEMINI_API_KEY") or "").strip() or not len(loud):
        return []
    base = float(np.median(loud))
    taken = [e["t"] for e in events]
    peaks: list[float] = []
    for i in np.argsort(-loud):
        t = float(i) * hop
        if loud[i] < base + 3 or len(peaks) >= max_n:
            break
        if t < 3 or t > duration - 1 or any(abs(t - x) < 10 for x in taken + peaks):
            continue
        peaks.append(t)
    if not peaks:
        return []
    peaks.sort()
    workdir.mkdir(parents=True, exist_ok=True)
    out: list[dict] = []
    for g in range(0, len(peaks), 6):  # ส่งทีละ 6 ช่วง (18 ภาพ) ต่อครั้ง
        group = peaks[g:g + 6]
        if progress:
            progress(f"AI กำลังดูภาพเกม ช่วงที่ {g + 1}-{g + len(group)} จาก {len(peaks)}")
        parts = []
        for k, t in enumerate(group, 1):
            parts.append({"text": f"ช่วงที่ {k} (นาที {P.fmt_time(t)})"})
            for dt in (-1.6, 0.4, 1.8):  # ป้ายประกาศขึ้นหลังคิลราว 0.5-2 วิ
                f = workdir / f"vis_{g + k}_{dt}.jpg"
                try:
                    P.run(["ffmpeg", "-y", "-hide_banner", "-ss", f"{max(0.0, t + dt):.2f}", "-i", str(src),
                           "-frames:v", "1", "-vf", "scale='min(640,iw)':-2", "-q:v", "6", str(f)])
                    parts.append({"inline_data": {"mime_type": "image/jpeg",
                                                  "data": base64.b64encode(f.read_bytes()).decode()}})
                except Exception:
                    pass
                finally:
                    f.unlink(missing_ok=True)
        try:
            kills = ", ".join(dict.fromkeys(lb for _, lb, sc in gi["events"] if sc >= 3 and "KILL" in lb or lb in ("ACE", "SHUTDOWN", "SAVAGE", "MANIAC", "WIPED OUT")))
            data = P._parse_json(P._ask_gemini(VISION_PROMPT.format(game=gi["name"], objectives=gi["objectives"],
                                                                    obj_labels=gi["obj_labels"], kill_labels=kills), parts))
        except Exception as e:
            print("AI ดูภาพเกมไม่ได้:", e)
            break  # โควตาเต็ม/ผิดพลาด → ใช้ผลจากเสียงอย่างเดียว
        for m in data.get("moments") or []:
            try:
                k = int(m.get("id")) - 1
                score = float(m.get("score") or 0)
            except (TypeError, ValueError):
                continue
            if 0 <= k < len(group):
                label = str(m.get("label") or "").upper().strip()
                out.append({"t": group[k], "score": score,
                            "label": label if label in LABEL_SCORE else "",
                            "desc": P.clean_text(str(m.get("desc") or ""))[:80]})
    return out


def pick_clips(events: list[dict], loud, hop: float, duration: float,
               target: float, seen: list[dict] | None = None, series: bool = False,
               extra: list[dict] | None = None) -> list[dict]:
    import numpy as np
    base = float(np.median(loud)) if len(loud) else 0.0

    def loud_bonus(a, b):
        i, j = int(a / hop), max(int(a / hop) + 1, int(b / hop))
        seg = loud[i:j]
        return max(0.0, (float(seg.mean()) - base) / 3) if len(seg) else 0.0

    cands = []
    if events:
        # รวมเหตุการณ์ต่อเนื่อง (Double → Triple → Maniac) เป็นช็อตเดียว
        for e in sorted(events, key=lambda e: e["t"]):
            a, b = max(0.0, e["t"] - BEFORE), min(duration, e["t"] + AFTER)
            if cands and a <= cands[-1]["end"] + 1.5:
                c = cands[-1]
                c["end"] = max(c["end"], b)
                c["events"].append(e)
            else:
                cands.append({"start": a, "end": b, "events": [e]})
        for c in cands:
            c["events"].sort(key=lambda e: -e["score"])
            top = c["events"][0]
            # เสียงประกาศดังหลังคิลจริงราวครึ่งวินาที → ขยับจังหวะสโลว์/ภาพค้าง/ป้ายให้ตรงคิล
            c["label"], c["mark"] = top["label"], max(c["start"], top["t"] - 0.5)
            c["score"] = top["score"] + 0.5 * sum(e["score"] for e in c["events"][1:]) \
                + loud_bonus(c["start"], c["end"])
            c["end"] = min(c["end"], c["start"] + 22)  # ช็อตไม่ยาวเกิน
    # ช็อตที่ AI ดูภาพแล้วบอกว่าเด็ด (ไม่มีเสียงประกาศ)
    for v in seen or []:
        if v["score"] < 6:
            continue
        a, b = max(0.0, v["t"] - 5.5), min(duration, v["t"] + 2.5)
        if any(a < c["end"] and b > c["start"] for c in cands):
            continue
        cands.append({"start": a, "end": b, "label": v["label"], "mark": v["t"], "desc": v.get("desc", ""),
                      "score": v["score"] * 0.8 + loud_bonus(a, b), "events": []})
    for x in extra or []:  # ช่วงที่บอสพูด (โหมดเกมเพลย์ + เสียงพูด)
        if not any(x["start"] < c["end"] and x["end"] > c["start"] for c in cands):
            cands.append(dict(x))
    if not cands:
        # ไม่ได้ยินเสียงประกาศ → ใช้ช่วงที่เสียงดังที่สุด (ไฟต์)
        order = np.argsort(-loud)
        taken: list[float] = []
        for i in order:
            t = float(i) * hop
            if any(abs(t - x) < 15 for x in taken):
                continue
            taken.append(t)
            cands.append({"start": max(0.0, t - 5), "end": min(duration, t + 3),
                          "label": "", "mark": t, "score": float(loud[i]) - base, "events": []})
            if len(taken) >= 30:
                break

    chosen, total = [], 0.0
    budget = target * (0.7 if series else 1.0)  # ซีรีส์ไต่แรงก์: เก็บที่ให้ช่วงฟาร์ม/เดินเกม 30%
    for c in sorted(cands, key=lambda c: -c["score"]):
        if total >= budget:
            break
        chosen.append(c)
        total += c["end"] - c["start"]
    if series:
        # ช็อตเด็ดยังไม่พอ 70% → เติมช่วงไฟต์ (เสียงดัง) ก่อน แล้วค่อยเติมช่วงฟาร์ม ~30%
        base = float(np.median(loud)) if len(loud) else 0.0
        for i in np.argsort(-loud):
            if total >= budget or loud[i] < base + 3:
                break
            t = float(i) * hop
            pre, post = (10, 6) if target > 300 else (5, 3)  # คลิปยาว: ไฟต์เห็นต้นจนจบ
            a, b = max(0.0, t - pre), min(duration, t + post)
            if t < duration * 0.06 or any(a < c["end"] + 3 and b > c["start"] - 3 for c in chosen):
                continue
            chosen.append({"start": a, "end": b, "label": "", "mark": t, "score": 0, "events": [],
                           "desc": "ช่วงไฟต์"})
            total += b - a
        _add_flow(chosen, loud, hop, duration, target, total)
    chosen.sort(key=lambda c: c["start"])
    return [{"start": round(c["start"], 2), "end": round(c["end"], 2), "label": c["label"],
             "score": round(float(c["score"]), 2),
             "mark": round(c["mark"], 2) if c.get("mark") is not None else None,
             "events": [e["label"] for e in c["events"]],
             "desc": c.get("desc", ""), "narration": ""} for c in chosen]


# เสียงประกาศในเกม (ไทย/อังกฤษ) ที่ Whisper ถอดติดมา — ไม่ใช่คำพูดของบอส ห้ามขึ้นซับ
ANNOUNCER = re.compile(r"(สังหาร|ศัตรู|ป้อม.*(ทำลาย|พัง)|ถูกทำลาย|ยินดีต้อนรับ|มินเนี่ยน|มินเนียน|เกิดแล้ว|"
                       r"first blood|double kill|triple kill|quadra|penta|ace\b|shutdown|legendary|killing spree|"
                       r"enemy|slain|welcome to|minions|turret|inhibitor|victory|defeat)", re.I)


def pick_talk_clips(events: list[dict], loud, hop: float, duration: float, target: float,
                    segs: list[dict], seen: list[dict] | None = None) -> list[dict]:
    """🎙️ เกมเพลย์ + เสียงพูดของฉัน (แบบคลิป Gangplank ของบอส):
    หน้าเลือกตัว → ทั้งเกม (ไฟต์ + ช่วงที่บอสพูด + ฟาร์มนิดหน่อย) → หน้าชนะ/มอบเกียรติ
    ไม่ตัดกลางประโยค · ทุกช็อตมีซับคำพูดของบอส (cues = เวลาในช็อต)"""
    import numpy as np
    segs = [s for s in segs if (s.get("text") or "").strip() and not ANNOUNCER.search(s["text"])]
    # ช่วงที่บอสพูด: รวมประโยคที่ห่างกันไม่ถึง 2 วิ เป็น "โมเมนต์คุย"
    talks: list[dict] = []
    for s in segs:
        if talks and s["start"] - talks[-1]["end"] < 2.0 and talks[-1]["end"] - talks[-1]["start"] < 25:
            talks[-1]["end"] = s["end"]
            talks[-1]["n"] += len(s["text"])
        else:
            talks.append({"start": s["start"], "end": s["end"], "n": len(s["text"])})
    base = float(np.median(loud)) if len(loud) else 0.0

    def lb(a, b):
        seg = loud[int(a / hop):max(int(a / hop) + 1, int(b / hop))]
        return max(0.0, (float(seg.mean()) - base) / 3) if len(seg) else 0.0
    def win(a, b, n=14.0):  # ช็อตยาวอย่างน้อย ~14 วิ (คลิปบอสตัดช่วงละ 15-25 วิ ไม่ถี่)
        pad = max(1.5, (n - (b - a)) / 2)
        return max(0.0, a - pad), min(duration, b + pad)
    extra = [{"start": win(t["start"], t["end"])[0], "end": win(t["start"], t["end"])[1], "label": "",
              "mark": None, "events": [], "desc": "บอสพูด",
              "score": 3 + min(5.0, t["n"] / 15) + lb(t["start"], t["end"])} for t in talks]
    clips = pick_clips(events, loud, hop, duration, target, seen, series=True, extra=extra)
    for c in clips:  # ท้ายคลิป: หน้า Victory + หน้ามอบเกียรติ (~30 วิ)
        if c.get("desc") == "จบเกม":
            c["start"] = max(0.0, duration - 30)
    # หน้าเลือกตัว/รูน (ต้นคลิปที่อัด) — เก็บ 20 วิแรก
    if duration > 120 and not any(c["start"] < 20 for c in clips):
        clips.insert(0, {"start": 0.0, "end": 20.0, "label": "", "score": 0, "mark": 0.0, "events": [],
                         "desc": "เลือกตัว", "narration": ""})
    # ไม่ตัดกลางประโยค: ขยายช็อตให้ครอบประโยคที่คร่อมขอบ แล้วรวมช็อตที่ชนกัน
    for c in clips:
        for s in segs:
            if s["start"] < c["start"] < s["end"]:
                c["start"] = max(0.0, s["start"] - 0.2)
            if s["start"] < c["end"] < s["end"]:
                c["end"] = min(duration, s["end"] + 0.3)
    for c in clips:
        if c["end"] - c["start"] < 12:
            c["start"], c["end"] = win(c["start"], c["end"], 12.0)
    clips.sort(key=lambda c: c["start"])
    out: list[dict] = []
    for c in clips:
        if out and c["start"] <= out[-1]["end"] + 0.5:
            out[-1]["end"] = max(out[-1]["end"], c["end"])
            out[-1]["events"] += c.get("events") or []
            if (c.get("score") or 0) > (out[-1].get("score") or 0) and c.get("label"):
                out[-1]["label"], out[-1]["mark"] = c["label"], c["mark"]
        else:
            out.append(dict(c))
    # ยาวเกินเวลาที่ตั้งมาก → ตัดช็อตคะแนนต่ำทิ้ง (เก็บหน้าเลือกตัว/ฉากจบไว้เสมอ)
    while len(out) > 3 and sum(c["end"] - c["start"] for c in out) > target * 1.1:
        mid = out[1:-1]
        out.remove(min(mid, key=lambda c: (c.get("score") or 0, -(c["end"] - c["start"]))))
    for c in out:
        c["cues"] = [[round(max(0.0, s["start"] - c["start"]), 2), round(min(c["end"], s["end"]) - c["start"], 2),
                      s["text"].strip()] for s in segs if s["end"] > c["start"] + 0.2 and s["start"] < c["end"] - 0.2]
        c["start"], c["end"] = round(c["start"], 2), round(c["end"], 2)
        c["narration"] = ""
        c.setdefault("desc", "")
    return out


FARM_LEN = 7.0  # ช่วงฟาร์ม/เดินเลนสั้นๆ ให้เห็นการเล่นจริง


def _add_flow(chosen: list[dict], loud, hop: float, duration: float, target: float, total: float) -> None:
    """โหมดซีรีส์ไต่แรงก์: เติมช่วงฟาร์ม/เดินเกมกระจายทั้งเกม + ฉากจบเกม ให้เล่าเกมได้ครบตั้งแต่ต้นจนจบ"""
    import numpy as np

    def free(a, b):
        return not any(a < c["end"] + 2 and b > c["start"] - 2 for c in chosen)
    # ฉากจบเกม (ชนะ/แพ้) = 12 วิสุดท้าย
    a = max(0.0, duration - 12)
    if duration > 60 and free(a, duration):
        chosen.append({"start": a, "end": duration, "label": "", "mark": a, "score": 0, "events": [], "desc": "จบเกม"})
        total += duration - a
    # ช่วงฟาร์ม: แบ่งเกมเป็นช่วงๆ เลือกจุดเสียงปกติ (ไม่ใช่ไฟต์) ในช่วงที่ยังไม่มีช็อต — ข้ามหน้าโหลด 6% แรก
    flen = max(FARM_LEN, min(25.0, target * 0.3 / 8))  # คลิปยาว (เช่น 11 นาที) → ช่วงฟาร์มยาวขึ้น ไม่ตัดถี่
    lo, hi = duration * 0.06, duration - 15
    n = max(1, int((target - total) // flen))
    if hi - lo < flen * 2:
        return
    base = float(np.median(loud)) if len(loud) else 0.0
    edges = np.linspace(lo, hi, n + 1)
    for x, y in zip(edges, edges[1:]):
        if total >= target:
            break
        best = None
        for t in np.arange(x, max(x + 0.1, y - flen), 2.0):
            if not free(t, t + flen):
                continue
            i, j = int(t / hop), int((t + flen) / hop)
            seg = loud[i:j] if len(loud) else []
            d = abs(float(np.mean(seg)) - base) if len(seg) else 0.0  # ใกล้เสียงปกติ = เดินเลน/ฟาร์ม
            if best is None or d < best[0]:
                best = (d, float(t))
        if best:
            t = best[1]
            chosen.append({"start": t, "end": min(duration, t + flen), "label": "", "mark": t,
                           "score": 0, "events": [], "desc": "ช่วงฟาร์ม/เดินเกม"})
            total += flen


GAME_PROMPT = """คุณเป็นแคสเตอร์เกม {game} ชาวไทย พากย์มันส์ ใช้ศัพท์เกมเมอร์ไทยเป็นธรรมชาติ
ด้านล่างคือช็อตไฮไลต์จากคลิปเกมของผู้เล่น เรียงตามเวลา ระบบตรวจจับจากเสียงประกาศในเกม
{note}
งานของคุณ:
1. ตั้งชื่อคลิปสั้นๆ ดึงดูด สำหรับโพสต์ TikTok (มีอีโมจิได้ 1-2 ตัว)
2. เขียนแคปชันสรุปเกม 2-3 ประโยค พร้อมแฮชแท็ก 3-5 อัน
3. เขียนบทพากย์ช็อตละ 1 ท่อน ภาษาพูด มันส์ เล่าต่อเนื่องเหมือนแคสเตอร์ ท่อนแรกเปิดเรื่อง ท่อนสุดท้ายปิดท้าย
   ความยาวแต่ละท่อนต้องไม่เกินจำนวนตัวอักษรที่กำหนด ห้ามใส่อีโมจิในบทพากย์
   ห้ามแต่งข้อมูลที่ไม่รู้ เช่น ชื่อฮีโร่ฝั่งตรงข้าม หรือสกอร์

ตอบเป็น JSON อย่างเดียว:
{{"title": "...", "summary": "...", "narrations": ["ท่อนช็อต 1", "ท่อนช็อต 2", ...]}}
ต้องมี narrations {n} ท่อนพอดี

ช็อตไฮไลต์:
{shots}"""

TEMPLATES = {
    "SAVAGE": "ซาเวจจจ! เก็บครบห้าศพ โหดเกินต้าน!",
    "MANIAC": "มาเนียค! สี่ศพรวด คุมเกมอยู่หมัด!",
    "WIPED OUT": "กวาดเรียบทั้งทีม ไม่เหลือใครยืน!",
    "TRIPLE KILL": "ทริปเปิ้ลคิล! สามศพติด สวยมาก!",
    "KILLING SPREE": "ฟอร์มร้อนแรง ไล่เก็บไม่หยุด!",
    "VICTORY": "และนี่คือชัยชนะ! จบเกมสวยๆ",
    "DEFEAT": "เกมนี้พลาดไป แต่ไต่ต่อเกมหน้า!",
    "DOUBLE KILL": "ดับเบิ้ลคิล! เก็บสองศพในจังหวะเดียว",
    "LORD": "ปิดลอร์ดได้! ได้เปรียบเต็มๆ",
    "SHUTDOWN": "ชัตดาวน์! หยุดตัวตึงฝั่งตรงข้ามได้",
    "FIRST BLOOD": "เฟิร์สบลัด! เปิดเกมก่อนเลย",
    "TURTLE": "เก็บเต่าได้ ทีมได้ทองเพิ่ม",
    "PENTA KILL": "เพนต้าคิล! เก็บครบห้า โหดเกินต้าน!",
    "QUADRA KILL": "ควอดร้าคิล! สี่ศพรวด เกือบเพนต้าแล้ว!",
    "ACE": "เอซ! ล้างบางทั้งทีม!",
    "BARON": "ปิดบารอนได้! บัฟมาเต็ม ดันกันเลย",
    "DRAGON": "เก็บมังกรได้ ทีมแข็งขึ้นอีกขั้น",
    "INHIBITOR": "ทุบอินฮิบได้ ซูเปอร์มินเนียนมาแล้ว",
    "KILL": "เก็บคิลสวยๆ อีกหนึ่ง",
    "OUTPLAY": "เอาท์เพลย์! อ่านเกมขาด เล่นเหนือกว่าชัดๆ",
    "NICE PLAY": "จังหวะนี้สวยมาก ดูกันชัดๆ อีกที",
    "ESCAPE": "เลือดติ่งแต่รอด! หนีออกมาได้แบบหวาดเสียว",
    "TEAMFIGHT": "ไฟต์ใหญ่กลางแมพ ปะทะกันเดือดๆ",
    "CLUTCH": "ช็อตชี้เป็นชี้ตาย! พลิกเกมได้ในจังหวะเดียว",
    "": "จังหวะไฟต์เดือด ดูกันชัดๆ",
}


FLOW_LINES = {"ช่วงฟาร์ม/เดินเกม": "ช่วงนี้ฟาร์มเก็บของไปก่อน เดี๋ยวได้ของแล้วลุยกัน",
              "จบเกม": "และแล้วเกมนี้ก็จบลง ไปดูผลกันเลย"}


def make_game_plan(clips: list[dict], provider: str, note: str, game: str = "mlbb") -> dict:
    gi = game_info(game)
    if not clips:
        raise RuntimeError("หาช็อตไฮไลต์ไม่เจอ — คลิปอาจไม่มีเสียงเกม ลองใช้โหมดทั่วไปแทน")
    found = [c["label"] for c in clips if c["label"]]
    if provider != "none":
        shots = "\n".join(
            f"{i + 1}. เวลา {P.fmt_time(c['start'])}-{P.fmt_time(c['end'])} "
            f"เหตุการณ์: {', '.join(c['events']) or c.get('label') or 'ไฟต์ (เสียงดัง)'} "
            f"{('— ภาพ: ' + c['desc'] + ' ') if c.get('desc') else ''}"
            f"(บทพากย์ไม่เกิน {max(20, int((c['end'] - c['start']) * 10))} ตัวอักษร)"
            for i, c in enumerate(clips))
        prompt = GAME_PROMPT.format(game=gi["name"],
            note=f"ข้อมูลจากผู้เล่น: {note}" if note.strip() else "", n=len(clips), shots=shots)
        try:
            raw = P.ask_ai(provider, prompt)
            data = P._parse_json(raw)
            narr = [P.clean_text(str(x)) for x in data.get("narrations", [])]
            if len(narr) >= len(clips):
                for c, t in zip(clips, narr):
                    c["narration"] = t
                return {"title": str(data.get("title", "")), "summary": str(data.get("summary", "")),
                        "clips": clips}
        except Exception as e:
            print("AI เขียนบทไม่สำเร็จ ใช้บทสำเร็จรูปแทน:", e)
    for c in clips:
        c["narration"] = TEMPLATES.get(c["label"]) or FLOW_LINES.get(c.get("desc", ""), TEMPLATES[""])
    best = max(found, key=lambda l: LABEL_SCORE.get(l, 0), default="")
    return {"title": f"{best.title()} ในเกม {gi['short']} 🔥" if best else f"ไฮไลต์เกม {gi['short']} 🔥",
            "summary": f"ไฮไลต์เกมนี้: {', '.join(dict.fromkeys(found)) or 'ไฟต์เดือดๆ'}\n" + gi["tags"],
            "clips": clips}


# ───────── 💬 ข้อความในใจ (เกมเพียว ไม่มีเสียงพูด) + 🎣 ฮุกเปิดคลิป ─────────
CAPTION_PROMPT = """คุณคือคนเล่นเกม {game} ที่กำลังตัดคลิปเกมของตัวเองลง YouTube (ไม่ได้เปิดไมค์)
ด้านล่างคือภาพจากแต่ละช็อตในคลิป (ช็อตละ 2 ภาพ: ต้นช็อต / กลางช็อต) พร้อมเหตุการณ์ที่ระบบจับได้
เขียน "ข้อความในใจ" ภาษาไทยสั้นๆ ขึ้นจอ ช็อตละ 1 ข้อความ เหมือนคนเล่นพูดกับคนดู สไตล์วัยรุ่นเล่นเกม ขำๆ กวนๆ
- ยาวไม่เกิน 28 ตัวอักษร ใช้คำพูดธรรมชาติ เช่น "แกงค์มาแล้วว…", "ไม่รอดดด 555", "ตัวตึงของเกม", "ฟาร์มไปก่อน เดี๋ยวค่อยลุย"
- ห้ามเดาชื่อตัวละคร/สกอร์ที่ไม่เห็นชัด ห้ามคำหยาบรุนแรง อีโมจิได้ไม่เกิน 1 ตัว
- ช็อตธรรมดาที่ไม่มีอะไร ให้ข้อความว่าง "" ได้ (ไม่ต้องมีทุกช็อต ประมาณครึ่งหนึ่งพอ)
- hook: ข้อความเปิดคลิป 1 ข้อความ ชวนดูต่อ เช่น "ดูจบจะรู้ว่าทำไมแรงก์ขึ้น 🔥" (ไม่เกิน 32 ตัวอักษร)
ตอบ JSON เท่านั้น: {{"hook": "...", "captions": [{{"id": 1, "text": "..."}}, ...]}}"""


def ai_captions(src_of, clips: list[dict], workdir: Path, game: str = "mlbb", progress=None) -> dict:
    """ให้ Gemini ดูภาพแต่ละช็อตแล้วเขียนข้อความขึ้นจอ → {"hook": str, "captions": [{"t", "d", "text"}]}
    t = เวลาในไฟล์ต้นฉบับ (คงอยู่แม้แก้ช่วงคลิปภายหลัง)"""
    import base64
    import os
    if not (os.environ.get("GEMINI_API_KEY") or "").strip() or not clips:
        return {}
    gi = game_info(game)
    workdir.mkdir(parents=True, exist_ok=True)
    caps, hook = [], ""
    for g in range(0, len(clips), 12):
        group = clips[g:g + 12]
        if progress:
            progress(f"AI เขียนข้อความขึ้นจอ ช็อต {g + 1}-{g + len(group)} จาก {len(clips)}")
        parts = []
        for k, c in enumerate(group, 1):
            a, b = float(c["start"]), float(c["end"])
            ev = ", ".join(c.get("events") or []) or c.get("label") or c.get("desc") or "-"
            parts.append({"text": f"ช็อต {k}: เหตุการณ์ {ev}"})
            for t in (a + 1.0, (a + b) / 2):
                f = workdir / f"cap_{g + k}_{int(t * 10)}.jpg"
                try:
                    P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(src_of(c)),
                           "-frames:v", "1", "-vf", "scale='min(560,iw)':-2", "-q:v", "6", str(f)])
                    parts.append({"inline_data": {"mime_type": "image/jpeg",
                                                  "data": base64.b64encode(f.read_bytes()).decode()}})
                except Exception:
                    pass
                finally:
                    f.unlink(missing_ok=True)
        try:
            data = P._parse_json(P._ask_gemini(CAPTION_PROMPT.format(game=gi["name"]), parts))
        except Exception as e:
            print("AI เขียนข้อความขึ้นจอไม่ได้:", e)
            break
        hook = hook or P.clean_text(str(data.get("hook") or ""))[:40]
        for m in data.get("captions") or []:
            try:
                k = int(m.get("id")) - 1
            except (TypeError, ValueError):
                continue
            txt = P.clean_text(str(m.get("text") or ""))[:34]
            if 0 <= k < len(group) and txt:
                c = group[k]
                a, b = float(c["start"]), float(c["end"])
                t0 = a + min(1.0, (b - a) * 0.15)
                caps.append({"t": round(t0, 2), "d": round(min(2.8, b - t0 - 0.2), 2), "text": txt})
    return {"hook": hook, "captions": caps}


def pick_hook(clips: list[dict], length: float = 4.0) -> dict | None:
    """ช็อตเด็ดที่สุดของเกม → วางเปิดคลิป 3-5 วิ (ก่อนจังหวะคิลนิดหน่อย จนหลังคิล)"""
    cands = [c for c in clips if c.get("label") and c.get("mark") is not None]
    if not cands:
        return None
    best = max(cands, key=lambda c: (LABEL_SCORE.get(c["label"], 0), float(c.get("score") or 0)))
    m = float(best["mark"])
    a = max(float(best["start"]), m - length * 0.7)
    out = {"start": round(a, 2), "end": round(min(float(best["end"]), a + length), 2),
           "label": best["label"], "mark": round(m, 2), "events": [best["label"]], "desc": "ฮุก", "narration": "",
           "hook": True}
    if best.get("src"):
        out["src"] = best["src"]
    return out if out["end"] - out["start"] >= 1.5 else None
