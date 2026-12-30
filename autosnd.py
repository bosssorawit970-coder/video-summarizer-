"""🔊 คลิปสั้น: ใส่เสียงจริงให้เอง (เสียงคำราม หวูดเรือ เสียงสัตว์ เครื่องยนต์ กองเชียร์ ...) ต่อยอดจาก realsnd
1. sense()  AI อ่านบท → เรื่องนี้มี "เสียงจริง" ที่คนดูอยากได้ยินไหม ตรงประโยคไหน (ไม่มี = ไม่ใส่ ไม่ฝืน)
2. hunt()   ค้น YouTube → เลือกคลิปที่น่าจะมีเสียงนั้นจริง → โหลด → หาช่วงที่ตรง (การ์ดจอฟังเทียบ)
3. judge()  การ์ดจอเทียบเสียง + Gemini จับคนพูด/เพลงและดูภาพ → เอาเฉพาะที่ใช่จริง · ไม่แน่ใจ = ไม่ใส่
⏱ เพดาน CAP วิ ทำคู่ไปกับการตัดคลิป · พลาดขั้นไหน = คลิปแบบเดิม ไม่ทำให้งานล้ม"""
from __future__ import annotations

import base64
import io
import re
import shutil
import time
import wave
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

import numpy as np

CAP, MOST = 170.0, 2
SURE, NEAR = .52, .36   # คะแนนการ์ดจอ: ใช่แน่ / พอใช่ (ต้องมี AI ยืนยันด้วย)

SENSE = """You are the sound designer of a Thai YouTube Short: {title}
Numbered narration lines:
{lines}

At one or two moments the narrator can stop for about 2-3 seconds while a REAL recording plays with its own picture (example: a video about Godzilla's roar lets us hear the roar itself).
Decide whether this story has such a sound: the actual sound of the very thing the video is about. Good: an animal's call, a famous machine, engine, horn or alarm, a volcano, a movie monster's roar, an instrument, a rocket launch, a crowd at the event, a historic recording that is itself the subject.
Answer with an empty list when the sound would only be decoration: skin, food facts, money, medicine, old bones, documents, opinions, biographies, a silent object, anything where the viewer would ask "why did I hear that?".
Never: real people dying, being hurt, crying or screaming, gunshots or crashes with real victims, songs or music, sounds nobody could have recorded (say so by leaving it out), anybody just talking.
"after": the number of the line after which it plays; that line must have just named the thing, be a complete sentence, and not be one of the last two lines. Use 0 (before line 1) only when the first line itself is about that sound.
Name the exact thing when it is a known one ("the steam whistle of RMS Olympic", "a humpback whale song"), never vague effects ("distorted alarm", "tense rumble").
Two moments must be different lines at least 2 apart; the second only when it adds something. Most stories deserve 0 or 1.
Reply JSON only: {{"moments": [{{"after": 2, "sound": "ONE natural sound from ONE source, plain English, max 8 words, e.g. 'a cat meowing loudly'", "picture": "what must be visible, max 12 words", "queries": ["3 YouTube searches for real video in which the thing is SEEN making this sound (e.g. 'cat meowing loudly close up', 'ship horn blast harbour'), English or original language, never the words 'sound effect'"], "sure": <1-10 how much viewers would want to hear it>}}]}}"""

RANK = """Pick source videos that contain the REAL sound, heard clearly with its picture, for a YouTube Short.
{wants}
Prefer: raw footage, official or archive clips, close recordings, short videos. Reject: narrated documentaries, "true story", explainers and news reports (their sound is mixed with music and effects), reactions, tutorials, songs, remixes, AI-made, memes with music on top, compilations with a talking host, "10 hours", slideshows.
Reply JSON only: {{"picks": [{{"moment": 1, "codes": ["V2", "V5", "V1"]}}]}} best first, max 6 per moment, [] if none looks right."""

BLIND = """Listen to each short audio clip on its own. You are not told what it should be, so report only what you really hear.
Reply JSON only: {"clips": [{"code": "K1", "heard": "what makes this sound, max 12 words", "speech": <true if a person talks or sings in it>, "music": <true if music with a melody or beat plays in it>, "clear": <1-10, how clean and strong the main sound is>}]}"""

JUDGE = """Pictures for a YouTube Short. While the picture is on screen the viewer hears: {sound}. Wanted picture: {picture}.
The sheet shows tiles from candidate videos (K1A = start, K1B = middle of candidate K1). A listener who did not know what was wanted described each clip's sound:
{heard}
For each candidate:
"shows": do the tiles show the thing that makes this sound, or the subject it belongs to? A logo, title card, wall of text, waveform, black screen or a person talking to the camera = false.
"words": true if big words, a title or captions lie across the middle of the picture (a small corner logo is fine).
"fits": false only when the description is clearly a different kind of sound (speech, a song, an animal instead of a machine or the other way round). Listeners describe unusual sounds loosely, so a rough likeness is fine = true.
"look": 1-10, how good the picture is for the video.
Reply JSON only: {{"clips": [{{"code": "K1", "shows": true, "words": false, "fits": true, "look": 7}}]}}"""

BAN = re.compile(r"\b(?:reaction|remix|song|lyrics|beatbox|asmr|10 hours|1 hour|hour loop|ringtone|how to (?:make|draw)|tutorial|prank|cover|karaoke|gameplay|minecraft|roblox|gta|ai generated|text to speech|soundboard)\b", re.I)


def sense(title: str, lines: list[str], ask) -> list[dict]:
    n = len(lines)
    if n < 4:
        return []
    d = ask(SENSE.format(title=title[:160], lines="\n".join(f"{k + 1}. {x[:260]}" for k, x in enumerate(lines))), 40)
    out: list[dict] = []
    for m in sorted((m for m in d.get("moments") or [] if isinstance(m, dict)), key=lambda m: -_num(m.get("sure"))):
        try:
            at = int(m.get("after"))
        except (TypeError, ValueError):
            continue
        qs = [re.sub(r"\s+", " ", str(q)).strip()[:90] for q in m.get("queries") or [] if len(str(q).strip()) > 3][:3]
        if not 0 <= at <= n - 2 or not qs or _num(m.get("sure")) < (9 if out else 7) or any(abs(o["at"] - at) < 2 for o in out):
            continue
        out.append({"at": at, "sound": str(m.get("sound") or "")[:90], "picture": str(m.get("picture") or "")[:110], "q": qs, "sure": _num(m.get("sure"))})
        if len(out) >= MOST:
            break
    return out


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def search(ms: list[dict], yt, ask, left) -> None:
    """เติม m["urls"] = [(url, ชื่อ)] เรียงดีสุดก่อน"""
    ex = ThreadPoolExecutor(4)
    fs = [(k, ex.submit(yt, q, 8)) for k, m in enumerate(ms) for q in m["q"]]
    wait([f for _, f in fs], timeout=min(25, max(5, left())))
    ex.shutdown(wait=False, cancel_futures=True)
    seen: dict[str, dict] = {}
    by: dict[int, list[str]] = {k: [] for k in range(len(ms))}
    for k, f in fs:
        if not f.done() or f.cancelled() or f.exception():
            continue
        for e in f.result():
            t, d = str(e.get("title") or ""), float(e.get("duration") or 0)
            if not 3 <= d <= 720 or BAN.search(t):
                continue
            seen.setdefault(e["id"], {"id": e["id"], "t": t, "d": d, "ch": str(e.get("channel") or e.get("uploader") or ""), "v": int(e.get("view_count") or 0)})
            if e["id"] not in by[k]:
                by[k].append(e["id"])
    code = {v: f"V{i + 1}" for i, v in enumerate(seen)}
    back = {c: v for v, c in code.items()}
    got = {}
    try:
        txt = "\n".join(f"MOMENT {k + 1}: sound: {m['sound']} | picture: {m['picture']}\n" + "\n".join(f"{code[v]} | {seen[v]['t'][:90]} | {seen[v]['ch'][:28]} | {seen[v]['d']:.0f}s | {seen[v]['v']} views" for v in by[k][:12]) for k, m in enumerate(ms))
        for x in ask(RANK.format(wants=txt), min(30, max(12, left()))).get("picks") or []:
            got[int(_num(x.get("moment"))) - 1] = [back[c] for c in dict.fromkeys(str(c).strip().upper() for c in x.get("codes") or []) if c in back][:6]
    except Exception as e:
        print("🔊 AI เลือกคลิปเสียงไม่ได้ ใช้อันดับค้นหา:", str(e)[:90])
        got = {k: by[k][:4] for k in by}
    for k in by:  # AI คัดทิ้งหมด → ยังลองอันดับต้นของการค้น (การ์ดจอเป็นด่านกันเสียงผิดอยู่แล้ว)
        got[k] = got.get(k) or by[k][:4]
    for k, m in enumerate(ms):
        m["urls"] = [(f"https://www.youtube.com/watch?v={v}", seen[v]["t"]) for v in got.get(k) or []]


def _b64wav(a: np.ndarray) -> dict:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(a.astype(np.int16).tobytes())
    return {"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(b.getvalue()).decode()}}


def tight(c: dict) -> dict:
    """เริ่มตรงที่เสียงดังขึ้นจริง จบตอนเสียงจาง · ยาว 1.6-3.4 วิ"""
    import live as LV
    db = LV._db(LV._pcm(c["f"], c["s"], 7.0), 16000)
    if len(db) < 20:
        return c
    top = float(np.percentile(db[:int(4.5 / .05)], 90))
    on = [bool(v) for v in db > top - 11]
    a = next((k for k in range(len(on) - 3) if all(on[k:k + 3])), 0)
    a = 0 if a <= 3 else a - 2
    e = next((k for k in range(a + 12, len(on) - 6) if not any(on[k:k + 6])), len(on))
    return {**c, "s": round(c["s"] + a * .05, 2), "len": round(float(min(3.4, max(1.6, (e - a) * .05 + .25))), 2)}


def refit(cs: list[dict], sound: str, wd: Path) -> None:
    """ให้คะแนนใหม่จากช่วงที่จะใช้จริง + ลองเลื่อนหน้าต่างไปมาให้ตรงเสียงที่อยากได้ที่สุด (เสียงรถ/ลมดังกว่าเสียงแมวที่มาทีหลัง = เคยได้แต่เสียงรถ)"""
    import live as LV
    import realsnd as RS
    import smart as SM
    if not cs or not SM.ready():
        return
    wd.mkdir(parents=True, exist_ok=True)
    fs, of = [], []
    for k, c in enumerate(cs):
        a = LV._pcm(c["f"], max(0.0, c["s"] - .8), 7.0)
        lead = min(.8, c["s"])
        n = min(c["len"], 2.4)
        for q, (o, m) in enumerate([(0.0, c["len"]), (-.8, n), (.7, n), (1.4, n), (2.2, n), (3.0, n)]):
            i = int((lead + o) * 16000)
            b = a[max(0, i):i + int(m * 16000)]
            if (q and i < 0) or len(b) < 16000 * 1.2 or float(np.percentile(LV._db(b, 16000), 85)) < -42:
                continue
            fs.append(RS._wav(wd / f"t{k:02}{q}.wav", b))
            of.append((k, round(c["s"] + max(o, -lead), 2), round(m, 2)))
    if not fs:
        return
    z = SM.audio_emb(fs) @ SM.audio_text_emb([sound, "the sound of " + sound, "a person talking, narration", "background music", "wind noise, traffic noise, room hum, static"]).T
    best: dict[int, tuple] = {}
    for (k, s_, n), v in zip(of, z):
        w = float(max(v[0], v[1]))
        f = w - .35 * max(0.0, float(v[2])) - .15 * max(0.0, float(v[3])) - .6 * max(0.0, float(v[4]) - w + .08)
        if k not in best or f > best[k][0] + (.03 if best[k][1] == cs[k]["s"] else 0):
            best[k] = (f, s_, n)
    for k, (f, s_, n) in best.items():
        cs[k].update(fit=round(f, 3), s=s_, len=n)


def still(f: Path, s: float, n: float) -> bool:
    """ภาพนิ่งแปะเสียง (ไม่ใช่คลิปที่เห็นของจริงขยับ) → ให้คลิปที่ภาพขยับมาก่อน"""
    import subprocess
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{s:.2f}", "-t", f"{n:.2f}", "-i", str(f), "-an", "-vf", "fps=4,scale=64:36,format=gray", "-f", "rawvideo", "-"], capture_output=True, timeout=30).stdout
    a = np.frombuffer(r, np.uint8).astype(np.float32)
    a = a[:len(a) // 2304 * 2304].reshape(-1, 2304)
    return len(a) > 2 and float(np.abs(np.diff(a, axis=0)).mean()) < .8


def judge(m: dict, cs: list[dict], wd: Path, gem, cap: float) -> dict | None:
    """ฟังจริง+ดูภาพจริงของแต่ละช่วง → ช่วงที่ดีที่สุด หรือ None"""
    import subprocess
    import footage as FT
    import live as LV
    parts, tiles = [], []
    for k, c in enumerate(cs):
        a = LV._pcm(c["f"], c["s"], c["len"] + .3)
        if len(a) < 8000:
            continue
        parts += [{"text": f"K{k + 1}:"}, _b64wav(a)]
        for t, q in ((.15, "A"), (.5, "B")):
            p = wd / f"k{k}{q}.jpg"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{c['s'] + c['len'] * t:.2f}", "-i", str(c["f"]), "-frames:v", "1", "-vf", "scale=480:-2", str(p)], capture_output=True, timeout=30)
            if p.is_file():
                tiles.append({"code": f"K{k + 1}{q}", "img": p})
    if not parts or not tiles:
        return None
    t0 = time.time()
    said = {}
    for x in gem(BLIND, parts, cap * .55).get("clips") or []:  # ฟังแบบไม่บอกโจทย์ (บอกโจทย์แล้ว AI ตอบว่าใช่ตามใจ)
        said[int(re.sub(r"\D", "", str(x.get("code"))) or 0) - 1] = x
    d = gem(JUDGE.format(sound=m["sound"], picture=m["picture"], heard="\n".join(f"K{k + 1}: {str((said.get(k) or {}).get('heard') or 'nothing clear')[:90]}" for k in range(len(cs)))),
            FT._sheets(tiles), max(12, cap - (time.time() - t0)))
    best = None
    for x in d.get("clips") or []:
        k = int(re.sub(r"\D", "", str(x.get("code"))) or 0) - 1
        h = said.get(k)
        if not 0 <= k < len(cs) or h is None:
            continue
        # การ์ดจอเทียบเสียงกับคำบรรยาย = ตัวตัดสินว่าใช่เสียงนั้นไหม (ตัวเลขจริง: ตรง .4-.7 · คนพูด .05) · Gemini = จับคนพูด/เพลง และดูว่าภาพใช่ไหม
        f, clear = cs[k]["fit"], _num(h.get("clear"))
        same = f >= SURE or f >= NEAR and x.get("fits") is True and clear >= 5 if f is not None else x.get("fits") is True and clear >= 8
        ok = same and h.get("speech") is not True and (h.get("music") is not True or f is not None and f >= SURE + .05) and x.get("shows") is True and x.get("words") is not True
        st = ok and still(cs[k]["f"], cs[k]["s"], cs[k]["len"])
        v = 6 * (f or .4) + clear / 10 + _num(x.get("look")) / 8 - (.9 if st else 0)
        print(f"   🔊 {'✓' if ok else '✗'} {cs[k]['title'][:34]} {cs[k]['s']:.1f} วิ · ได้ยิน: {str(h.get('heard') or '')[:52]} · ตรง {f if f is not None else '-'}" + (" · มีคนพูด" if h.get("speech") is True else "")
              + (" · มีเพลง" if h.get("music") is True else "") + ("" if x.get("shows") is True else " · ภาพไม่ใช่") + (" · มีตัวหนังสือกลางภาพ" if x.get("words") is True else "") + (" · ภาพนิ่ง" if st else ""))
        if ok and (best is None or v > best[0]):
            best = (v, {**cs[k], "pic": True})
    return best and best[1]


def run(title: str, lines: list[str], folder: Path, wd: Path, get, ask, gem, yt, cap: float = CAP, say=lambda m: None, brk=lambda: False, mine: list[tuple[str, str]] = ()) -> tuple[list[dict], list[dict]]:
    """mine = [(ลิงก์, ชื่อ)] คลิปที่บอสวางเอง (โหลดไว้แล้ว) ฟังก่อนไปหาที่อื่น · → (รายการแบบ realsnd.clean, [{sound, title}]) · get(url) = โหลดคลิป คืนชื่อไฟล์ใน folder"""
    import realsnd as RS
    t0 = time.time()
    left = lambda: 0 if brk() else cap - (time.time() - t0)
    ms = sense(title, lines, ask)
    if not ms:
        print(f"⏱ 🔊 เสียงจริง: เรื่องนี้ไม่มีเสียงที่ควรใส่ · {time.time() - t0:.0f} วิ")
        return [], []
    for m in ms:
        print(f"🔊 อยากได้เสียง “{m['sound']}” หลังประโยคที่ {m['at']}")
    say("🔊 หาเสียงจริงของเรื่องนี้")
    search(ms, yt, ask, left)
    wd.mkdir(parents=True, exist_ok=True)
    got: dict[str, str] = {}
    items, notes, used = [], [], set()

    def load(us: list[str], cap: float) -> None:
        ex = ThreadPoolExecutor(3)

        def one(u):
            got[u] = get(u)
        fs = [ex.submit(one, u) for u in us]
        wait(fs, timeout=max(1, cap))
        ex.shutdown(wait=False, cancel_futures=True)
        for f in fs:
            if f.done() and not f.cancelled() and f.exception():
                print("🔊 โหลดคลิปเสียงไม่ได้:", str(f.exception())[:80])

    def pick(k: int, m: dict, us: list[tuple[str, str]]) -> dict | None:
        cs = []
        for u, t in us:
            if u not in got or left() < 25:
                continue
            try:
                cs += [{**c, "f": folder / got[u], "src": got[u], "url": u, "title": t} for c in RS.find(folder / got[u], m["sound"], wd / f"f{k}", most=4)[:3]]
            except Exception as e:
                print("🔊 ฟังคลิปนี้ไม่ได้:", str(e)[:80])
        same: list[dict] = []
        for c in map(tight, sorted(cs, key=lambda c: -(c["fit"] if c["fit"] is not None else -1))[:9]):
            if not any(c["src"] == q["src"] and abs(c["s"] - q["s"]) < .8 for q in same) and (c["src"], c["s"]) not in used:
                same.append(c)
        if not same or left() < 12:
            return None
        try:
            refit(same, m["sound"], wd / f"f{k}")
        except Exception as e:
            print("🔊 การ์ดจอฟังซ้ำไม่ได้ ใช้คะแนนเดิม:", str(e)[:80])
        same.sort(key=lambda c: -(c["fit"] if c["fit"] is not None else -1))
        same = [c for q, c in enumerate(same) if not any(c["src"] == p["src"] and abs(c["s"] - p["s"]) < .8 for p in same[:q])]
        try:
            return judge(m, same[:7], wd, gem, min(70, left()))
        except Exception as e:
            print("🔊 ให้ AI ฟังตรวจไม่ได้ → ไม่ใส่ (กันเสียงผิด):", str(e)[:90])
            return None
    n1 = 3 if len(ms) == 1 else 2
    for u, _ in mine:
        try:
            got[u] = get(u)
        except Exception as e:
            print("🔊 คลิปที่บอสวางใช้ไม่ได้:", str(e)[:80])
    load(list(dict.fromkeys(u for m in ms for u, _ in m["urls"][:n1])), min(70, left() - 60))
    for k, m in enumerate(ms):
        b = (pick(k, m, list(mine)) if mine else None) or pick(k, m, m["urls"][:n1])
        if not b and len(m["urls"]) > n1 and left() > 70:  # รอบแรกไม่ใช่ → ลองคลิปถัดไปอีกรอบเดียว
            print(f"🔊 รอบแรกยังไม่ใช่ ลองคลิปอื่นของ “{m['sound']}”")
            load([u for u, _ in m["urls"][n1:n1 + 3]], min(45, left() - 50))
            b = pick(k, m, m["urls"][n1:n1 + 3])
        if not b:
            print(f"🔊 ไม่เจอเสียง “{m['sound']}” ที่ใช้ได้จริง → ไม่ใส่")
            continue
        used.add((b["src"], b["s"]))
        items.append({"at": m["at"], "src": b["src"], "url": b["url"], "s": b["s"], "len": b["len"], "gain": 0, "pic": b["pic"], "title": b["title"][:80]})
        notes.append({"sound": m["sound"], "title": b["title"]})
    keep = {o["src"] for o in items}
    for u, n in got.items():  # คลิปที่โหลดมาแต่ไม่ได้ใช้ → ลบ ไม่ให้รกในหน้าเลือกเสียง
        if n not in keep and n.startswith("real_"):
            for e in (".mp4", ".url", ".txt"):
                (folder / n).with_suffix(e).unlink(missing_ok=True)
    shutil.rmtree(wd, ignore_errors=True)
    print(f"⏱ 🔊 เสียงจริงอัตโนมัติ: ใส่ {len(items)}/{len(ms)} จุด · {time.time() - t0:.0f} วิ")
    return items, notes
