"""🔊 เสียงจริงในฉากสำคัญ (คลิปยาว): พูดจบประโยคเด็ด → หยุดพากย์ 3-7 วิ ให้คลิปเล่นต่อพร้อมเสียงของมันเอง → พากย์ต่อ
1. ฟุตเทจของแต่ละช็อตจำได้ว่าตัดมาจากคลิปไหน วินาทีไหน → เล่น "ต่อจากตรงนั้น" ภาพกับเสียงจึงต่อเนื่องกับที่เพิ่งเห็น
2. AI เลือกประโยคที่ควรมีเสียงจริง → ฟังเสียงจริงของแต่ละจุด (ถอดคำพูด + การ์ดจอบอกว่าเป็นเสียงอะไร) → เลือก 2-6 จุดที่ฟังแล้วได้อารมณ์
3. แทรกลงเสียงพากย์จริงๆ (เวลาทุกประโยคหลังจากนั้นเลื่อนตาม) → ซับ เพลง กราฟิก หน้าตัดต่อ ใช้เวลาเดียวกันหมด
ไฟล์: <ชื่อ>_live.m4a = พากย์+เสียงจริง · <ชื่อ>_live_gap.m4a = พากย์อย่างเดียวเว้นช่องไว้ (ใช้จับจังหวะพูด)
⏱ เพดาน CAP วิ · ทำไม่ได้ = คลิปแบบเดิม"""
from __future__ import annotations

import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import pipeline as P

SINCE = 1798341000
CAP = 150.0
SR = 44100
LO, HI, SPAN = 2.6, 6.4, 10.0      # สั้นสุด/ยาวสุดของช่วงที่แทรก · ฟังต่อจากฉากเดิมไปกี่วิ
CONT = re.compile(r"(?:ที่|และ|ว่า|คือ|ของ|ให้|เพราะ|แต่|หรือ|กับ|ส่วน|เพื่อ|โดย|ใน|จาก|เป็น|ชื่อ|อย่าง)\s*$")   # ประโยคยังไม่จบ
CONT2 = re.compile(r"^\s*(?:ที่|และ|หรือ|ของ|เพื่อ|ซึ่ง|จน|โดย|ในการ|ด้วย|กับ|รวมถึง|ก่อนที่|ก่อนจะ|ว่า|ให้|จะ|ได้)")
STAT = re.compile(r"\d|เปอร์เซ็นต์|เอ็กซ์จี|อันดับ|สถิติ|ตัวเลข|คะแนน|รายงานว่า|พ\.ศ\.|เริ่มออกอากาศ|ตีพิมพ์|คำถาม|กดติดตาม|คอมเมนต์")   # ข้อมูล/ความเห็น ไม่ใช่เหตุการณ์
APART = 32.0                       # สองจุดห่างกันอย่างน้อย (วิ)
LEAD, TAIL = .12, .28              # เว้นหายใจก่อน/หลัง

TAGS = [("crowd", "เสียงเชียร์", "a big crowd cheering and roaring in a stadium", .30), ("shout", "ตะโกน", "a person shouting or screaming with strong emotion", .28),
        ("fight", "ต่อสู้", "fighting sounds, hits, swords clashing, explosions", .30), ("talk", "บทพูด", "a person talking, dialogue", .12),
        ("laugh", "หัวเราะ", "people laughing", .2), ("cry", "ร้องไห้", "a person crying", .22), ("engine", "เครื่องยนต์", "an engine, vehicle, aircraft or machine", .22),
        ("nature", "ธรรมชาติ", "wind, sea waves, rain, thunder or animals", .2), ("music", "ดนตรี", "instrumental background music only", -.05),
        ("song", "เพลงมีคนร้อง", "a song with singing vocals", -.45), ("quiet", "เงียบ", "silence, faint background noise", -.4)]

WHERE = """You are the sound designer of a Thai documentary video: {title}
Below is the narration, one numbered line at a time. At 3-6 key moments the narrator will stop for a few seconds and the REAL footage plays with its own sound.
{lines}

List the {n} best lines AFTER which such a moment would hit hardest: a goal or decisive action, the climax of a fight, a famous line of a character, a shocking or funny event, a reveal, a strong emotion.
Never after a line whose sentence is unfinished and continues in the next line (e.g. it ends with ส่วน..., ที่, และ, ว่า, หรือ, เพราะ, a name that starts the next clause).
Never after: greetings, sources, dates, numbers, table facts, opinions, transitions, the last lines. Spread them over the whole video.
Reply JSON only: {{"lines": [<line number>, ...]}} best first."""

PICK = """You are the sound designer of a Thai documentary video: {title}
At {n} moments the narrator stops for {lo}-{hi} seconds and the real clip plays with its own sound. Below are candidate spots. For each: the narration just said, the next narration, what the clip sounds like, how loud it is (0-10), and the speech heard in it (seconds inside the clip).
{cands}

Pick up to {n}, best first. A good spot: the sound itself adds something (a crowd roaring, a goal call, a clash, a scream, an animal, a complete and meaningful spoken line of the character just mentioned) and belongs to what was just said.
Bad: the narration sentence is not finished yet and goes on in "next", singing, only soft music, near silence, a channel host or advert talking, half a sentence, speech about something else.
Fewer is better than weak ones. "from"/"to" are seconds inside the clip; start before the first word and end after the last word of what should be heard, {lo}-{hi} seconds long.
"th": if the speech is not Thai, a short natural Thai subtitle of exactly what is said in that window (keep names as in the narration); if it is Thai or there is no speech: "".
Reply JSON only: {{"pick": [{{"code": "C3", "from": 0.4, "to": 5.2, "th": "", "why": "max 8 words"}}]}}"""

TAGS_AT = {t[0]: k for k, t in enumerate(TAGS)}


def _pcm(f: Path, s: float, d: float, sr: int = 16000, ch: int = 1) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, s):.3f}", "-t", f"{d:.3f}", "-i", str(f), "-vn", "-ac", str(ch), "-ar", str(sr), "-f", "s16le", "-"], capture_output=True, timeout=60).stdout
    a = np.frombuffer(r, np.int16)
    return a if ch == 1 else a[:len(a) // ch * ch].reshape(-1, ch)


def _db(a: np.ndarray, sr: int, step: float = .05) -> np.ndarray:
    """ความดังทุก step วิ (dBFS)"""
    x = a.astype(np.float32) / 32768
    x = x.mean(1) if x.ndim == 2 else x
    n = int(sr * step)
    x = x[:len(x) // n * n].reshape(-1, n)
    return 20 * np.log10(np.sqrt((x ** 2).mean(1)) + 1e-5) if len(x) else np.zeros(0, np.float32)


def spots(shots: list[dict], own: Path, total: float) -> list[dict]:
    """ช็อตที่เล่นคลิปต้นทางต่อได้ → [{i, v, s, room, box}] · s = วินาทีที่ภาพของช็อตนั้นจบในคลิปต้นทาง · room = เล่นต่อได้อีกกี่วิก่อนชนฉากที่ใช้ที่อื่น"""
    src: dict[int, dict] = {}
    for i, x in enumerate(shots):
        nm = str(x.get("own") or "")
        if x.get("head") or not (x.get("text") or "").strip() or not nm.startswith("foot_"):
            continue
        try:
            m = json.loads((own / nm).with_suffix(".src.json").read_text(encoding="utf-8"))
            m = {**m, **(m.get("last") or {})}
            src[i] = {"v": m["v"], "a": float(m["s"]), "b": float(m["s"]) + float(m["len"]), "box": m.get("box")}
        except (OSError, ValueError, KeyError, TypeError):
            continue
    info: dict[str, tuple[float, bool]] = {}
    for v in {m["v"] for m in src.values()}:
        try:
            q = P.probe(Path(v))
            info[v] = (float(q["duration"] or 0), bool(q["has_audio"]))
        except Exception:
            info[v] = (0.0, False)
    body = [i for i, x in enumerate(shots) if not x.get("head") and (x.get("text") or "").strip()]
    out = []
    for i, m in src.items():
        d, au = info[m["v"]]
        x = shots[i]
        g = x.get("gfx") if isinstance(x.get("gfx"), dict) else {}
        if not au or float(x.get("end") or 0) < 10 or float(x.get("end") or 0) > total - 12 or i in body[-3:] or g.get("kind"):
            continue
        end = min([d - (20 if d > 90 else 2), m["b"] + SPAN] + [o["a"] for k, o in src.items() if k != i and o["v"] == m["v"] and o["a"] >= m["b"] - .3])
        if end - m["b"] >= LO + .4:
            out.append({"i": i, "v": m["v"], "s": m["b"], "room": end - m["b"], "box": m["box"]})
    return out


def _hear(cs: list[dict], wd: Path, model: str) -> None:
    """ฟังทุกจุด: ความดัง + คำพูดพร้อมเวลา + ชนิดเสียง (ใส่กลับใน cs)"""
    import wave
    wd.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as ex:
        for c, a in zip(cs, ex.map(lambda c: _pcm(Path(c["v"]), c["s"], c["room"]), cs)):
            c["pcm"], c["db"], c["say"] = a, _db(a, 16000), []
    cs[:] = [c for c in cs if len(c["db"]) >= LO / .05]
    if not cs:
        return
    gap, at, wav = np.zeros(24000, np.int16), [], []
    pos = 0
    for c in cs:
        at.append(pos / 16000)
        wav += [c["pcm"], gap]
        pos += len(c["pcm"]) + len(gap)
    f = wd / "hear.wav"
    with wave.open(str(f), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(np.concatenate(wav).tobytes())
    try:
        for x in P.transcribe(f, model, pos / 16000, lambda p, m: None):
            k = max(q for q in range(len(cs)) if at[q] <= x["start"] + .05)
            a, b = x["start"] - at[k], min(x["end"] - at[k], cs[k]["room"])
            if b - a > .2:
                cs[k]["say"].append([round(max(0.0, a), 2), round(b, 2), x["text"][:120]])
    except Exception as e:
        print("🔊 ถอดคำพูดในคลิปไม่ได้:", str(e)[:100])
    try:
        import smart as SM
        if SM.ready():
            fs = []
            for q, c in enumerate(cs):
                p = wd / f"c{q:03}.wav"
                with wave.open(str(p), "wb") as w:
                    w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
                    w.writeframes(c["pcm"].tobytes())
                fs.append(p)
            z = SM.audio_emb(fs) @ SM.audio_text_emb([t[2] for t in TAGS]).T
            for c, r in zip(cs, z):
                o = np.argsort(-r)
                c["tag"], c["tv"] = [int(o[0]), int(o[1])], float(TAGS[o[0]][3] * .7 + TAGS[o[1]][3] * .3)
    except Exception as e:
        print("🔊 การ์ดจอฟังเสียงไม่ได้:", str(e)[:100])
    for c in cs:
        c.setdefault("tag", [])
        c.setdefault("tv", 0.0)
        c["loud"] = float(np.percentile(c["db"], 85))


def window(c: dict, a: float, b: float) -> tuple[float, float]:
    """ขยับหัว-ท้ายไม่ให้ตัดกลางคำ: คลุมประโยคที่เลือกให้ครบ แล้วหาจุดเบาใกล้ๆ"""
    a, b = max(0.0, a), min(c["room"], b)
    for s, e, _ in c["say"]:  # ท้ายตกกลางประโยค → รอให้จบถ้าไม่ยาวเกิน ไม่งั้นตัดก่อนประโยคนั้น
        if s < b < e:
            b = e if e - a <= HI and e <= c["room"] else (s if s - a >= LO else b)
        if s < a < e:
            a = s if b - s <= HI else a
    b = min(b, a + HI, c["room"])
    if b - a < 3.6:  # สั้นไปฟังไม่ทันรู้เรื่อง → ยืดท้ายให้ราว 4 วิ (ไม่ตัดกลางประโยคถัดไป)
        w = min(c["room"], a + 4.2)
        for s, e, _ in c["say"]:
            if s < w < e and s >= b - .1:
                w = e if e - a <= HI and e <= c["room"] else max(b, s - .05)
        b = max(b, w)
        a = max(0.0, min(a, b - LO))

    def quiet(t: float, lo: float, hi: float) -> float:
        k0, k1 = int(max(0, lo) / .05), int(min(c["room"], hi) / .05)
        d = c["db"][k0:k1]
        return (k0 + int(np.argmin(d))) * .05 if len(d) else t
    a2, b2 = quiet(a, a - .25, a + .15), quiet(b, b - .1, b + .45)
    return (a2, b2) if LO - .3 <= b2 - a2 <= HI + .5 else (a, b)


def _pauses(shots: list[dict], voice: Path) -> dict[int, float]:
    """ช็อต → เงียบกี่วิก่อนประโยคถัดไป (พูดต่อกันไม่หยุด = ประโยคยังไม่จบ ห้ามแทรก)"""
    import autocut as AC
    timed, _, _ = AC.time_lines(shots, voice)
    sil = AC._silences(voice)
    body = [i for i, x in enumerate(shots) if not x.get("head") and (x.get("text") or "").strip()]
    out = {}
    for i, k in zip(body, body[1:]):
        t = float(timed[k]["start"]) + .06
        out[i] = max([b - a for a, b in sil if a - .1 <= t <= b + .25] + [0.0])
    return out


def choose(shots: list[dict], own: Path, total: float, title: str, wd: Path, model: str, say=lambda m: None, cap: float = CAP, sport: bool = False, voice: Path | None = None, real: bool = False) -> list[dict]:
    """→ [{i, v, s, len, th, why, box}] เรียงตามเวลา"""
    import anyfoot as AF
    import eppick as EP
    t0 = time.time()
    left = lambda: cap - (time.time() - t0)
    cs = spots(shots, own, total)
    if voice:
        ps = _pauses(shots, voice)
        need = .3 if sum(ps.get(c["i"], 0) >= .3 for c in cs) >= 6 else .18
        cs = [c for c in cs if ps.get(c["i"], 0) >= need]
    n = max(2, min(6, round(total / 115)))
    if len(cs) < 2:
        print(f"🔊 ไม่มีฟุตเทจให้เอาเสียงจริง ({len(cs)} จุด)")
        return []
    say("🔊 เลือกฉากสำคัญที่ควรมีเสียงจริง")
    body = [i for i, x in enumerate(shots) if not x.get("head") and (x.get("text") or "").strip()]
    rank: dict[int, int] = {}
    try:
        d = AF._ai(WHERE.format(title=title[:200], n=24, lines="\n".join(f"{i}. {shots[i]['text'][:130]}" for i in body)[:24000]), min(45, left() * .3))
        rank = {int(v): k for k, v in enumerate(d.get("lines") or []) if str(v).isdigit()}
    except Exception as e:
        print("🔊 AI เลือกประโยคไม่ได้ (ฟังเสียงอย่างเดียว):", str(e)[:100])
    nx = dict(zip(body, body[1:]))
    cs = [c for c in cs if not CONT.search(shots[c["i"]]["text"]) and not (c["i"] in nx and CONT2.search(shots[nx[c["i"]]]["text"]))] or cs
    cs.sort(key=lambda c: (rank.get(c["i"], 99), c["i"] % 3))
    cs = cs[:max(26, min(30, len(rank)))]
    say(f"🔊 ฟังเสียงจริงของ {len(cs)} ฉาก")
    _hear(cs, wd, model)
    if len(cs) < 2:
        return []
    for c in cs:  # บทพูดที่มีดนตรีคลอ การ์ดจอชอบบอกว่าเป็นเพลงร้อง → มีคำพูดหลายท่อน = บทพูด
        k = [TAGS[q][0] for q in c["tag"]]
        if "song" in k and sum(b - a for a, b, _ in c["say"]) > 2.5 and not sport:
            c["tag"] = [3 if v == "song" else TAGS_AT[v] for v in k]
            c["tv"] = float(TAGS[c["tag"][0]][3] * .7 + TAGS[c["tag"][1]][3] * .3)
        q = [x for x in c["say"] if x[1] >= c["room"] - .08 and x[1] - x[0] > .5]  # ประโยคสุดท้ายโดนตัดกลางคัน → จบก่อนประโยคนั้น
        if q and q[0][0] >= LO + .3:
            c["room"], c["say"] = max(LO, q[0][0] - .05), [x for x in c["say"] if x is not q[0]]
            c["db"] = c["db"][:int(c["room"] / .05)]
    if sport:  # กองเชียร์ร้องเพลงเชียร์ = บรรยากาศสนาม ไม่ใช่เพลงมีลิขสิทธิ์
        for c in cs:
            c["tv"] = max(c["tv"], .12)
    ld = np.array([c["loud"] for c in cs])
    lv = np.clip((ld - np.percentile(ld, 10)) / max(6.0, np.percentile(ld, 90) - np.percentile(ld, 10)), 0, 1)
    for c, v in zip(cs, lv):
        c["lv"] = float(v)
        c["base"] = .35 * float(v) + c["tv"] + (.12 if c["say"] else 0) + (.25 * (1 - rank[c["i"]] / 26) if c["i"] in rank else -.1) - (.3 if STAT.search(re.sub(r"[๐-๙0-9]+\s*-\s*[๐-๙0-9]+", "", shots[c["i"]]["text"])) else 0)
    cs = [c for c in cs if ld.max() - c["loud"] < 24 and (sport or not (c["tag"] and TAGS[c["tag"][0]][0] in ("song", "quiet") and not c["say"]))]
    cs.sort(key=lambda c: c["i"])
    txt = "\n".join(f"C{q + 1} | said: \"{shots[c['i']]['text'][:110]}\" | next: \"{(shots[nx[c['i']]]['text'] if c['i'] in nx else '')[:60]}\" | sounds like: {', '.join(TAGS[k][2].split(',')[0] for k in c['tag']) or '?'} | loud {c['lv'] * 10:.0f}"
                    f" | clip {c['room']:.1f}s | heard: " + (" ".join(f"[{a:.1f}-{b:.1f}] {t}" for a, b, t in c["say"])[:260] or "no speech") for q, c in enumerate(cs))
    def auto(c: dict) -> tuple[float, float]:
        """ช่วงที่ดีสุดเมื่อ AI ไม่ได้ระบุ: บทพูดเต็มประโยค ไม่งั้นช่วงที่ดังสุด"""
        s = [x for x in c["say"] if 1.2 <= x[1] - x[0] <= HI]
        k = int(np.argmax(np.convolve(c["db"], np.ones(80) / 80, "valid"))) * .05 if len(c["db"]) > 80 else 0.0
        a, b = (s[0][0] - .15, max(s[0][1] + .3, s[0][0] + 3)) if s else (k, k + 4)
        return window(c, a, max(b, a + LO))
    got: list[dict] = []
    say("🔊 AI เลือกจังหวะที่ฟังแล้วได้อารมณ์")
    try:
        d = AF._ai(PICK.format(title=title[:200], n=n + 2, lo=3, hi=6.5, cands=txt[:26000]), max(20, min(60, left() * .5)))
        for p in d.get("pick") or []:
            k = int(re.sub(r"\D", "", str(p.get("code"))) or 0) - 1
            if 0 <= k < len(cs) and not any(g["i"] == cs[k]["i"] for g in got):
                a, b = float(p.get("from") or 0), float(p.get("to") or 0)
                a, b = window(cs[k], a, b if b - a >= 1 else a + 4.5)
                got.append({**cs[k], "a": a, "b": b, "th": re.sub(r"\s+", " ", str(p.get("th") or "")).strip()[:110], "why": str(p.get("why") or "")[:60]})
    except Exception as e:
        print("🔊 AI เลือกจังหวะไม่ได้ ใช้คะแนนเสียง:", str(e)[:100])
    # คะแนนรวม: AI เลือก + เสียงจริงน่าฟังแค่ไหน (AI ตัวเล็กเคยเลือกจุดที่มีแต่เพลงร้อง/เสียงเบา)
    for q, g in enumerate(got):
        g["pt"] = g["base"] + .4 - .05 * q
    lone = len(got) >= 2  # AI เลือกมาให้แล้ว → จุดที่มีแต่คะแนนเสียงต้องเด่นจริง และไม่ใช่เสียงหัวเราะ (เคยได้ฉากตลกกลางช่วงซีเรียส)
    for c in cs:
        if not any(g["i"] == c["i"] for g in got):
            if lone and (not c["tag"] or TAGS[c["tag"][0]][0] not in ("crowd", "shout", "fight") or c["base"] < .5):
                continue
            a, b = auto(c)
            got.append({**c, "a": a, "b": b, "th": "", "why": "คะแนนเสียง", "pt": c["base"]})
    top = max((g["pt"] for g in got), default=0)
    got = sorted((g for g in got if g["pt"] >= max(.3, top - .55)), key=lambda g: -g["pt"])
    out: list[dict] = []
    spare: list[dict] = []  # ฉากสำรองให้บอสเปลี่ยนเองในหน้าตัดต่อ
    t1 = time.time()
    for g in [*got, *({**c, "a": w[0], "b": w[1], "th": "", "why": ""} for c in sorted(cs, key=lambda c: -c["base"]) if not any(x["i"] == c["i"] for x in got) for w in [auto(c)])]:
        t = float(shots[g["i"]]["end"])
        full = "pt" not in g or len(out) >= n or any(abs(t - float(shots[o["i"]]["end"])) < APART for o in out)
        words = [len(t_.split()) for *_, t_ in g["say"]]
        if real and (not any(TAGS[k][0] in ("engine", "crowd", "shout", "fight") for k in g["tag"]) or g["tag"] and TAGS[g["tag"][0]][0] == "talk" and sum(words) > 7 * max(1, len(words))) and sum(max(0.0, min(b_, g["b"]) - max(a_, g["a"])) for a_, b_, _ in g["say"]) > .4 * (g["b"] - g["a"]):
            full = True  # สารคดี/ข่าว: ช่วงที่คนพูดยาว = ผู้บรรยาย/สัมภาษณ์ของช่องอื่น → ไม่แทรกเอง · เสียงวิทยุปนเครื่องยนต์/ฝูงชน = เหตุการณ์จริง ใช้ได้ (มีให้เลือกในหน้าตัดต่อ)
        if full and (len(spare) >= 10 or time.time() - t1 > 25):
            continue
        f = {"video": Path(g["v"]), "t": g["s"] + g["a"], "box": g["box"]}
        if not sport and EP._texty(f, g["b"] - g["a"]):  # จอดำ/ตัวหนังสือเต็มจอ/ซับฝัง
            continue
        foreign = any(not re.search(r"[ก-๙]", t_) for a_, b_, t_ in g["say"] if b_ > g["a"] + .3 and a_ < g["b"] - .3)
        if foreign and sum(max(0.0, min(b_, g["b"]) - max(a_, g["a"])) for a_, b_, _ in g["say"]) < .3 * (g["b"] - g["a"]):
            foreign = False  # มีคำพูดหลุดมานิดเดียวในเสียงบรรยากาศ → ไม่ต้องขึ้นซับ
        if foreign and not re.search(r"[ก-๙]", g["th"]) and not sport and g["tag"] and TAGS[g["tag"][0]][0] == "talk":  # พูดภาษาอื่นล้วนๆ แต่ไม่มีคำแปล → คนดูไม่เข้าใจ
            continue
        (spare if full else out).append({"id": f"L{g['i']}", "i": g["i"], "v": g["v"], "s": round(g["s"] + g["a"], 2), "len": round(g["b"] - g["a"], 2), "box": g["box"], "why": g["why"],
                    "tag": "" if not g["tag"] else "กองเชียร์ร้องเพลง" if sport and TAGS[g["tag"][0]][0] == "song" else TAGS[g["tag"][0]][1], "th": g["th"] if foreign and re.search(r"[ก-๙]", g["th"]) else ""})
    out.sort(key=lambda o: o["i"])
    try:
        (own.parent / "live_pool.json").write_text(json.dumps({o["id"]: {**o, "line": shots[o["i"]]["text"][:90]} for o in out + spare}, ensure_ascii=False), encoding="utf-8")
    except (OSError, TypeError) as e:
        print("🔊 เก็บฉากสำรองไม่ได้:", str(e)[:80])
    try:  # ไว้ตรวจว่าทำไมเลือก/ไม่เลือก
        (own.parent / "live.json").write_text(json.dumps([{"line": shots[c["i"]]["text"][:80], "v": Path(c["v"]).stem, "s": round(c["s"], 1), "room": round(c["room"], 1), "tags": [TAGS[k][0] for k in c["tag"]], "loud": round(c["loud"], 1),
                                                          "base": round(c["base"], 2), "say": c["say"], "pt": next((round(g["pt"], 2) for g in got if g["i"] == c["i"]), None), "win": next(([round(g["a"], 2), round(g["b"], 2), g["th"], g["why"]] for g in got if g["i"] == c["i"]), None),
                                                          "use": any(o["i"] == c["i"] for o in out)} for c in cs], ensure_ascii=False, indent=1), encoding="utf-8")
    except (OSError, TypeError):
        pass
    print(f"⏱ 🔊 เสียงจริงในฉากสำคัญ: เลือก {len(out)}/{len(cs)} จุด · {time.time() - t0:.0f} วิ")
    for o in out:
        print(f"   🔊 หลัง “{shots[o['i']]['text'][:46]}” · {o['len']:.1f} วิ · {o['tag']} · {o['why']}" + (f" · ซับ: {o['th'][:50]}" if o["th"] else ""))
    return out


def gap_file(voice: Path) -> Path:
    """พากย์ล้วนที่เว้นช่องให้เสียงจริง (จับจังหวะพูดจากไฟล์นี้) · ไม่มี = ไฟล์เดิม"""
    g = voice.with_name(voice.stem + "_gap.m4a")
    return g if voice.stem.endswith("_live") and g.is_file() else voice


def _level(a: np.ndarray) -> float:
    d = _db(a, SR, .1)
    return float(np.percentile(d, 80)) if len(d) else -20.0


def insert(shots: list[dict], voice: Path, items: list[dict], own: Path, wd: Path) -> tuple[list[dict], Path, float]:
    """แทรกช่วงเสียงจริงหลังช็อต i ของแต่ละรายการ → (ช็อตชุดใหม่, ไฟล์เสียงใหม่, ความยาวใหม่) · ไฟล์เดิมไม่แตะ"""
    import autocut as AC
    import eppick as EP
    timed, _, _ = AC.time_lines(shots, voice)
    base = _pcm(voice, 0, 1e5, SR, AC._channels(voice) if AC._channels(voice) in (1, 2) else 2)
    if base.ndim == 1:
        base = np.stack([base, base], 1)
    ref = _level(base)
    sil = AC._silences(voice)
    body = [i for i, x in enumerate(shots) if not x.get("head") and (x.get("text") or "").strip()]
    nx = dict(zip(body, body[1:]))
    todo = []
    for k, o in enumerate(items):
        if o["i"] not in nx:
            continue
        t = float(timed[nx[o["i"]]]["start"]) + .06
        c = [(a, b) for a, b in sil if a - .05 <= t <= b + .25 or abs((a + b) / 2 - t) < .5]
        if c:  # ตัดกลางช่วงเงียบระหว่างสองประโยค
            a, b = max(c, key=lambda q: min(q[1], t + .6) - max(q[0], t - .8))
            t = a + min(.4, (b - a) * .6)
        f = {"video": Path(o["v"]), "t": o["s"], "box": o["box"]}
        nm = f"live_{k:02}_{int(o['s'] * 10):06}.mp4"
        try:
            EP.cut([(0, o["len"] + LEAD + TAIL)], [{**f, "t": max(0.0, o["s"] - LEAD - .04)}], own / nm)  # ภาพเริ่มก่อนเสียงเท่าช่วงเว้นหายใจ → ปากตรงเสียง
            snd = _pcm(Path(o["v"]), o["s"], o["len"], SR, 2)
        except Exception as e:
            print("🔊 ตัดช่วงเสียงจริงไม่ได้:", str(e)[:100])
            continue
        if len(snd) < SR:
            continue
        x = snd.astype(np.float32) * 10 ** ((float(np.clip(ref - _level(snd) - .5, -20, 16)) + float(o.get("gain") or 0)) / 20)
        pk = float(np.abs(x).max())
        if pk > 30000:  # ไม่ให้แตก: กดเฉพาะยอด
            x = np.tanh(x / 30000 * 1.0) * 30000 if pk < 60000 else np.tanh(x / 30000) * 30000
        u, d = int(.12 * SR), int(.45 * SR)
        x[:u] *= np.linspace(0, 1, u)[:, None]
        x[-d:] *= (np.linspace(1, 0, d) ** 1.4)[:, None]
        todo.append((t, o, nm, x))
    if not todo:
        return shots, voice, len(base) / SR
    todo.sort(key=lambda q: q[0])
    mix, dry, last, at = [], [], 0, []
    z = lambda s: np.zeros((int(s * SR), 2), np.int16)
    pos = 0
    for t, o, nm, x in todo:
        k = min(len(base), int(t * SR))
        a = base[last:k].copy()
        e = min(len(a), int(.02 * SR))
        if e:
            a[-e:] = (a[-e:] * np.linspace(1, 0, e)[:, None]).astype(np.int16)
        L = np.concatenate([z(LEAD), np.clip(x, -32000, 32000).astype(np.int16), z(TAIL)])
        g = SR // 10  # ยาวเป็นช่องละ 0.1 วิ → ลบ/เปลี่ยนจุดนี้ทีหลัง ฉากอื่นใช้ของเดิมได้
        L = np.concatenate([L, np.zeros(((-len(L)) % g, 2), np.int16)])
        mix += [a, L]
        dry += [a, np.zeros_like(L)]
        pos += len(a)
        at.append((t, pos / SR, len(L) / SR))
        pos += len(L)
        last = k
    mix.append(base[last:]), dry.append(base[last:])
    total = (pos + len(base) - last) / SR
    stem = voice.stem.removesuffix("_live")
    out, gap = voice.with_name(stem + "_live.m4a"), voice.with_name(stem + "_live_gap.m4a")
    for f, ps in ((out, mix), (gap, dry)):
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "-", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(f)], input=np.concatenate(ps).tobytes(), capture_output=True, timeout=240)
        if r.returncode:
            raise RuntimeError("เขียนไฟล์เสียงไม่ได้: " + r.stderr.decode(errors="ignore")[-120:])

    def mv(t: float) -> float:
        return round(t + sum(d for c, _, d in at if t >= c - .12), 3)
    new: list[dict] = []
    after = {o["i"]: q for q, (_, o, _, _) in enumerate(todo)}
    pend = None
    for i, x in enumerate(shots):
        if pend is not None and i >= pend[0]:
            new.append(pend[1])
            pend = None
        y = dict(x)
        y["_t0"] = [y.get("start"), y.get("end"), y.get("_said")]
        for key in ("start", "end", "_said"):
            if isinstance(y.get(key), (int, float)):
                y[key] = mv(float(y[key]))
        if new and new[-1].get("live") and not x.get("head"):  # ประโยคถัดไปเริ่มหลังเสียงจริงจบ
            y["start"] = max(float(y["start"]), new[-1]["end"])
        if i in after:
            t, a, d = at[after[i]]
            o, nm = todo[after[i]][1], todo[after[i]][2]
            y["end"] = round(min(float(y["end"]), a), 3) if float(y["end"]) > a else y["end"]
            pend = (i + 1, {"text": "", "cap": o["th"], "live": round(d, 2), "start": round(a, 3), "end": round(a + d, 3), "chapter": x.get("chapter") or "", "type": "clip", "lid": o.get("id") or "", "gain": float(o.get("gain") or 0),
                            "show": "🔊 เสียงจริงจากคลิป" + (f" ({o['tag']})" if o["tag"] else ""), "search": "", "onscreen": "", "own": nm, "pin": True, "tr": "cut", "doubt": False})
        new.append(y)
    if pend is not None:
        new.append(pend[1])
    return new, out, total


def strip(shots: list[dict]) -> list[dict]:
    """เอาช่วงเสียงจริงออก เวลาทุกประโยคกลับไปเท่าเดิม (ใช้คู่กับไฟล์พากย์เดิม)"""
    out, d = [], 0.0
    for x in shots:
        if x.get("live"):
            d += float(x["end"]) - float(x["start"])
            continue
        y = dict(x)
        t0 = y.pop("_t0", None)
        for q, k in enumerate(("start", "end", "_said")):
            if isinstance(y.get(k), (int, float)):
                y[k] = t0[q] if t0 and isinstance(t0[q], (int, float)) else round(float(y[k]) - d, 3)
        out.append(y)
    return out


def marks(shots: list[dict]) -> list[tuple[float, float]]:
    """จุดที่แทรกเสียงจริง → [(เวลาบนพากย์เดิม, ยาวกี่วิ)]"""
    out, d = [], 0.0
    for x in shots:
        if x.get("live"):
            n = float(x["end"]) - float(x["start"])
            out.append((float(x["start"]) - d, n))
            d += n
    return out


def shift(old: list[tuple[float, float]], new: list[tuple[float, float]], t: float) -> float:
    """เวลาบนคลิปชุดเดิม → เวลาบนคลิปหลังแก้จุดเสียงจริง (อยู่กลางช่วงที่ลบ = ต้นช่วงนั้น)"""
    o, d = t, 0.0
    for c, n in old:
        if t >= c + d + n - .02:
            d += n
        elif t > c + d:  # อยู่กลางเสียงจริงช่วงนี้
            keep = [m for a, m in new if abs(a - c) < .3]
            return shift([], new, c - .01) + min(t - c - d, keep[0] if keep else 0.0)
        else:
            break
    o = t - d
    return o + sum(n for c, n in new if o >= c - .005)


def edit(items: list[dict], chg: dict[str, dict], pool: dict[str, dict]) -> list[dict]:
    """chg = {id: {del} | {gain} | {to: id ของฉากสำรอง}} → รายการใหม่"""
    out = []
    for o in items:
        c = chg.get(o["id"]) or {}
        if c.get("del"):
            continue
        if c.get("to") in pool and not any(x["id"] == c["to"] for x in items):
            o = {**pool[c["to"]], "gain": o.get("gain") or 0}
        if "gain" in c:
            o = {**o, "gain": max(-12.0, min(8.0, float(c["gain"])))}
        out.append(o)
    seen: set[int] = set()
    return [o for o in sorted(out, key=lambda o: o["i"]) if not (o["i"] in seen or seen.add(o["i"]))]


def windows(shots: list[dict]) -> list[tuple[float, float]]:
    return [(float(x["start"]), float(x["end"])) for x in shots if x.get("live")]
