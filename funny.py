"""🤣 โหมดสรุปคลิป แบบปั่น/รีแอค — คลิปฮา คลิปแกล้งกัน สัตว์ป่วน หรือคลิปที่ไม่มีคนพูด (ธ.ค. 2026)
1. watch(): AI ดูทั้งคลิป → มุกมีกี่มุก ปูตรงไหน พีควินาทีไหน พีคอยู่ตรงไหนของจอ (+ เช็กกับจุดที่เสียงดังสุด)
2. slots(): โค้ดหาช่องว่างให้แซว ไม่ทับจังหวะพีค ไม่ทับคนพูดในคลิป และต้องเหลือเสียงจริงให้ฟัง
3. write(): เขียนคำแซวตามช่อง + ตรวจว่าไม่เฉลยมุกก่อน/ไม่ยาวเกินช่อง · ไม่ผ่าน = แก้หนึ่งรอบ
4. clips(): ลำดับตามภาพจริง: แซว → เสียงจริง → พีคเต็มเสียง → ย้ำสโลว์+ซูม → ปิดกวนๆ
5. flow()/replay(): ตอนตัดต่อ ต่อเวลาให้พอดีเสียงพากย์จริง ภาพไม่กระโดด
⏱ เพดานรวม CAP วิ (แทนขั้นเขียนบทเดิม ไม่ใช่เพิ่มต่อ) · AI ไม่ว่าง → คืน None ให้ใช้แบบวิจารณ์เดิม"""
from __future__ import annotations

import base64
import re
import subprocess
import time
from pathlib import Path

import pipeline as P

CAP = 90.0
CPS = 12.5       # ตัวอักษร (ไม่นับช่องว่าง) ต่อวินาที
SLOWMO = 0.5     # ความเร็วช่วงย้ำมุก
DUCK = 0.35      # เสียงจริงใต้คำแซว
TAGS = re.compile(r"#?\b(?:funny|fails?|meme|memes|prank|pranks|comedy|lol|hilarious|try not to laugh|shitpost)\b|ฮา|ตลก|ขำ|แกล้ง|ปั่น|มีม|พีคมาก", re.I)

WATCH = """Watch this short clip like a comedy editor. Title: {title}
Length {dur:.1f} s. Loudest moments (s): {loud}
Speech transcript (may be wrong, may be empty):
{text}

Find the gag(s). A gag = setup, then the PEAK: the exact moment people laugh or gasp (the fall, the crash, the face, the punchline word).
If it is not comedy but has no useful speech (animal, satisfying, stunt, cute), use the most striking moment as the peak.
Answer JSON only:
{{"fit": true if this clip is funny/prank/fail/cute/striking footage that works best with short playful reactions, false if it is mainly someone explaining or telling information,
"what": "one Thai sentence: what happens in the clip, who, where",
"why": "one Thai sentence: why it is funny or striking",
"hurt": true if someone seems seriously injured or it is really tragic,
"gags": [{{"from": s where the needed setup starts, "peak": [start, end] of the peak (1-5 s, include the reaction right after), "to": s where it stops being interesting, "before": "Thai: what the viewer sees before the peak", "hit": "Thai: what happens at the peak", "x": 0-1, "y": 0-1 (where on screen the peak happens), "score": 1-10}}],
"end": s where the real footage ends (exclude end card, subscribe screen, black)}}
At most 4 gags, in time order, not overlapping. Seconds must be precise."""

WRITE = """คุณเป็นคนพากย์คลิปฮาในยูทูบไทย พูดเหมือนเพื่อนที่นั่งดูอยู่ข้างๆ แล้วแซวสด
คลิปนี้: {what}
ที่มันฮา/สะดุดตา: {why}
{gags}{want}
เขียนคำแซวให้ครบทุกช่อง แต่ละช่องมีเวลาจำกัด ห้ามเกินจำนวนตัวอักษร (ไม่นับช่องว่าง)
{slots}

หลักการ
- แซวสิ่งที่ "คนดูคิดอยู่ในใจ" ไม่ใช่บรรยายสิ่งที่เห็นอยู่แล้ว · พูดแทนใจตัวละคร/สัตว์ในคลิป หรือเปรียบกับเรื่องที่คนไทยเจอทุกวัน
- ช่องก่อนพีค: ปูให้คนลุ้น ทำเป็นมั่นใจหรือเอะใจ ห้ามบอกหรือใบ้ผลว่าจะเกิดอะไร
- ช่องย้ำมุก (again): พูดตอนภาพสโลว์ซ้ำ ชี้รายละเอียดที่ฮาที่สุด 1 อย่าง
- ช่องปิด (close): ความเห็นกวนๆ ของเราหนึ่งประโยค หรือถามคนดูแบบตอบสั้นได้
- ภาษาพูดจริง สั้น ห้วนได้ แทนตัวเองว่า "เรา" ห้าม ผม/ฉัน/บอส ห้ามลงท้าย ครับ/ค่ะ ห้ามอีโมจิ ห้ามคำหยาบ ห้ามใช้มุกเดียวซ้ำ ห้ามขึ้นต้นเหมือนกันสองช่อง
- ห้ามล้อรูปร่าง หน้าตา เชื้อชาติ ศาสนา เพศ ความพิการ{hurt}
- ห้ามพูดถึงสิ่งที่ไม่มีในคลิป

แนวเสียงที่ต้องการ (ตัวอย่างจากคลิปอื่น ห้ามลอก)
แมวจ้องแก้วบนโต๊ะ → "สายตาแบบนี้ ไม่ได้หิวน้ำแน่" · พ่อปีนบันไดเปลี่ยนหลอดไฟ → "แม่บอกให้เรียกช่าง พ่อบอกจะเรียกทำไม"
ย้ำมุก → "ดูหน้าเขา รู้ตัวก่อนพื้นอีก" · ปิด → "บ้านใครมีคนแบบนี้ ส่งคลิปนี้ให้เขาดู"
{th}{fix}
ตอบ JSON อย่างเดียว: {{"title": "ชื่อคลิปไทยไม่เกิน 55 ตัวอักษร กวนๆ ไม่เฉลยมุก", "summary": "1-2 ประโยค", "lines": {{"1": "...", "2": "..."}}{thk}}}"""

CHECK = """คลิปฮา: {what}
สิ่งที่เกิดตอนพีค: {hit}
คำแซวที่พูด "ก่อน" พีค:
{pre}
ตอบ JSON: {{"spoil": [เลขของประโยคที่บอกตรงๆ หรือใบ้ชัดว่าตอนพีคจะเกิดอะไร]}} ไม่มี = []"""

_n = lambda t: len(re.sub(r"\s", "", t or ""))


# ───────── ดูคลิป ─────────
def loud_at(src: Path) -> list[tuple[float, float]]:
    """[(วินาที, ดังกว่าปกติกี่ dB)] จุดที่เสียงพุ่งสุด ไม่เกิน 6 จุด"""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-t", "180", "-i", str(src), "-vn", "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], capture_output=True, timeout=40)
    a = np.frombuffer(r.stdout, np.float32)
    n = len(a) // 2000
    if n < 8:
        return []
    db = 20 * np.log10(np.sqrt((a[:n * 2000].reshape(n, 2000) ** 2).mean(1)) + 1e-5)
    up = db - np.median(db)
    out: list[tuple[float, float]] = []
    for k in np.argsort(-up):
        if up[k] < 4 or len(out) >= 6:
            break
        if all(abs(k * .25 - t) > 1.5 for t, _ in out):
            out.append((round(float(k) * .25, 2), round(float(up[k]), 1)))
    return sorted(out)


def _parts(video: Path) -> list[dict]:
    return [{"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(video.read_bytes()).decode()}}]


def _stills(src: Path, dur: float) -> list[dict]:
    """ตาสำรองในคอมดูวิดีโอไม่ได้ → ภาพนิ่ง 16 ใบพร้อมเวลา"""
    out = []
    for k in range(16):
        t = dur * (k + .5) / 16
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", "-vf", "scale=-2:360", "-f", "mjpeg", "-"], capture_output=True, timeout=15)
        if r.stdout:
            out += [{"text": f"t={t:.1f}s"}, {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(r.stdout).decode()}}]
    return out


def watch(src: Path, video: Path | None, segs: list[dict], title: str, dur: float, cap: float = 50) -> dict:
    t0 = time.time()
    loud = loud_at(src)
    pr = WATCH.format(title=title[:200] or "-", dur=dur, loud=", ".join(f"{t:.1f}" for t, _ in loud) or "-",
                      text="\n".join(f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in segs)[:3500] or "(no speech)")
    d: dict = {}
    if video:
        import eppick as EP
        try:
            d = EP._gem(pr, _parts(video), cap * .75, 30)
        except Exception as e:
            print("🤣 Gemini ดูคลิปไม่ได้:", str(e)[:120])
    if not d.get("gags"):
        import eyes as EY
        if EY.ready():
            d = P._parse_json(EY.ask(pr, _stills(src, dur), timeout=max(15, cap - (time.time() - t0))))
    d["gags"] = tidy(d, loud, dur)
    print(f"⏱ 🤣 ดูคลิป: {str(d.get('what'))[:90]} · เข้าแนวปั่น: {d.get('fit')} · มุก {len(d['gags'])} · พีค {[g['peak'] for g in d['gags']]} · {time.time() - t0:.0f} วิ")
    return d


def tidy(d: dict, loud: list, dur: float) -> list[dict]:
    """ตัวเลขจาก AI → มุกที่ใช้ได้จริง: เวลาอยู่ในคลิป ไม่ทับกัน พีคยาว 1-5 วิ และขยับไปคลุมจุดเสียงพุ่งที่ใกล้ที่สุด"""
    try:
        end = min(dur, float(d.get("end") or dur))
    except (TypeError, ValueError):
        end = dur
    if end < .4 * dur:
        end = dur
    out: list[dict] = []
    for g in d.get("gags") or []:
        try:
            a, b = (float(x) for x in g["peak"][:2])
            f, t = float(g.get("from") or 0), float(g.get("to") or b)
            xy = [min(.85, max(.15, float(g.get(k) if g.get(k) is not None else .5))) for k in "xy"]
            sc = float(g.get("score") or 5)
        except (KeyError, TypeError, ValueError):
            continue
        a, b = max(0.0, a), min(end, b)
        if a >= end - .3:
            continue
        near = [t_ for t_, _ in loud if a - 1.5 <= t_ <= b + 1.5]
        if near:
            a, b = min(a, near[0] - .4), max(b, near[-1] + .9)
        a, b = max(0.0, a), min(end, max(b, a + 1.2))
        if b - a > 5.5:
            b = a + 5.5
        f = max(out[-1]["to"] if out else 0.0, min(f, a))
        t = min(end, max(t, b))
        if a < f:
            continue
        out.append({"from": round(f, 2), "peak": [round(a, 2), round(b, 2)], "to": round(t, 2), "before": str(g.get("before") or ""), "hit": str(g.get("hit") or ""), "xy": xy, "score": sc})
    return out[:4]


# ───────── วางช่องแซว ─────────
def trim(gags: list[dict], target: float) -> list[dict]:
    """รวมไม่เกินเวลาที่ตั้ง (เผื่อย้ำมุก+ปิดท้าย 8 วิ): ตัดมุกคะแนนต่ำก่อน แล้วค่อยหดช่วงปู"""
    g = [dict(x) for x in gags]
    room = max(12.0, target - 8)
    tot = lambda: sum(x["to"] - x["from"] for x in g)
    while len(g) > 1 and tot() > room:
        for x in g:  # หดช่วงปู/ท้ายก่อน
            x["from"] = max(x["from"], x["peak"][0] - 12)
            x["to"] = min(x["to"], x["peak"][1] + 3)
        if tot() > room:
            g.remove(min(g, key=lambda x: x["score"]))
    if tot() > room:
        x = g[0]
        x["to"] = min(x["to"], x["peak"][1] + 4)
        x["from"] = max(x["from"], min(x["peak"][0], x["to"] - room))
    return g


def slots(gags: list[dict], segs: list[dict]) -> list[dict]:
    """ช่องพากย์: {"k": pre/react/again/close, "g": มุกที่, "t": เริ่มวินาทีไหน, "room": วิ}"""
    best = max(range(len(gags)), key=lambda i: gags[i]["score"])
    talk = [(float(s["start"]), float(s["end"])) for s in segs]
    hit = lambda a, b: sum(max(0.0, min(b, e) - max(a, s)) for s, e in talk) / max(.1, b - a)
    out: list[dict] = []
    for i, g in enumerate(gags):
        a, pk = g["from"], g["peak"]
        pre = pk[0] - a
        t = a
        if i == 0 or pre >= 2.0:  # ประโยคเปิด: คลิปแรกต้องมีเสมอ (พีคมาเร็ว = ค้างภาพแรกระหว่างพูด)
            r = min(3.4, max(1.8, pre - .4))
            out.append({"k": "pre", "g": i, "t": a, "room": r})
            t = a + r + 2.6
        while t + 1.6 <= pk[0] - .9:  # แซวเพิ่มทุก ~6 วิ ตรงที่ไม่มีใครพูด
            r = min(2.8, pk[0] - .9 - t)
            if hit(t, t + r) < .3:
                out.append({"k": "pre", "g": i, "t": round(t, 2), "room": r})
                t += r + 3.4
            else:
                t += .5
        if i == best:
            out.append({"k": "again", "g": i, "t": pk[0], "room": min(2.4, pk[1] - pk[0]) / SLOWMO - .5})
        elif i < len(gags) - 1 and g["to"] - pk[1] >= 1.5:
            out.append({"k": "react", "g": i, "t": pk[1], "room": min(2.6, g["to"] - pk[1])})
    out.append({"k": "close", "g": len(gags) - 1, "t": gags[-1]["peak"][1], "room": 4.0})
    for s in out:
        s["max"] = max(16, int(s["room"] * CPS))
    return out


# ───────── เขียนคำแซว ─────────
def _bad(lines: dict, sl: list[dict]) -> list[str]:
    out = []
    for i, s in enumerate(sl, 1):
        t = str(lines.get(str(i)) or "")
        if _n(t) < 5:
            out.append(f"ช่อง {i} ว่าง")
        elif _n(t) > s["max"] * 1.2:
            out.append(f"ช่อง {i} ยาว {_n(t)} ให้ไม่เกิน {s['max']}")
    return out


def write(d: dict, gags: list[dict], sl: list[dict], segs: list[dict], provider: str, want: str, foreign: bool, cap: float) -> dict:
    import critic as CR
    t0 = time.time()
    left = lambda: cap - (time.time() - t0)
    name = {"pre": "ก่อนพีค", "react": "หลังพีคมุกนี้", "again": "ย้ำมุก (ภาพสโลว์ซ้ำ)", "close": "ปิดคลิป"}
    gtx = "".join(f"มุก {i}: ก่อนพีคเห็น {g['before']} · ตอนพีค {g['hit']}\n" for i, g in enumerate(gags, 1))
    stx = "\n".join(f"ช่อง {i} [{name[s['k']]} มุก {s['g'] + 1}] ไม่เกิน {s['max']} ตัวอักษร" for i, s in enumerate(sl, 1))
    used = [s for s in segs if any(g["from"] - .2 <= s["start"] < g["to"] for g in gags)][:40]
    th = ""
    if foreign and used:
        th = "\nคลิปมีคนพูดภาษาอื่น แปลเป็นซับไทยสั้นๆ แบบคนพูดจริงด้วย (คำถอดเสียงมั่ว/ไม่มีความหมาย = เว้นว่าง)\n" + "\n".join(f"s{i}: {s['text']}" for i, s in enumerate(used))
    base = dict(what=d.get("what") or "-", why=d.get("why") or "-", gags=gtx, slots=stx, th=th, thk=', "th": {"s0": "..."}' if th else "",
                want=f"ความเห็นที่เจ้าของช่องฝากไว้ ให้อยู่ในช่องปิดหรือช่องย้ำมุก ตามความหมายเดิม: {want.strip()[:300]}\n" if want.strip() else "",
                hurt=" · มีคนเจ็บจริง ห้ามล้อคนเจ็บ ให้ออกแนวตกใจและเป็นห่วง" if d.get("hurt") else "")
    best, bad, fix = {}, ["x"] * 99, ""
    for turn in range(3):
        if left() < 10:
            break
        try:
            got = CR._ask(WRITE.format(**base, fix=fix), provider, min(left(), 40), big=not turn)
        except Exception as e:
            print("🤣 เขียนคำแซวไม่ได้:", str(e)[:100])
            break
        L = got.get("lines") if isinstance(got.get("lines"), dict) else {}
        L = {str(k): re.sub(r"\s*(?:ครับ|ค่ะ|คะ)(?=[\s?!.,]|$)", "", P.clean_text(str(v))).strip() for k, v in L.items()}
        got["lines"], f = L, _bad(L, sl)
        pre = [(i, L.get(str(i), "")) for i, s in enumerate(sl, 1) if s["k"] == "pre"]
        if not f and left() > 8:
            try:
                sp = CR._ask(CHECK.format(what=base["what"], hit=" / ".join(g["hit"] for g in gags), pre="\n".join(f"{i}. {t}" for i, t in pre)), provider, min(12, left())).get("spoil") or []
                f += [f"ช่อง {i} เฉลยมุกก่อน ให้เปลี่ยนเป็นปูให้ลุ้น" for i, _ in pre if str(i) in {str(x) for x in sp}]
            except Exception:
                pass
        if len(f) < len(bad):
            best, bad = got, f
        if not f:
            break
        print("🤣 คำแซวยังไม่ผ่าน แก้อีกรอบ:", " · ".join(f)[:200])
        fix = "\nรอบก่อนมีปัญหา แก้เฉพาะช่องที่บอก: " + " · ".join(f) + "\nรอบก่อน: " + str(L)[:2500]
    if any("ว่าง" in x for x in bad) or not best:
        return {}
    t = best.get("th") if isinstance(best.get("th"), dict) else {}
    best["subs"] = [{"start": s["start"], "end": s["end"], "text": P.clean_text(str(t.get(f"s{i}") or ""))[:120]} for i, s in enumerate(used) if _n(str(t.get(f"s{i}") or "")) > 1]
    print(f"⏱ 🤣 เขียนคำแซว {len(sl)} ช่อง · เหลือปัญหา {bad} · {time.time() - t0:.0f} วิ")
    return best


# ───────── บทตัดต่อ ─────────
def clips(gags: list[dict], sl: list[dict], lines: dict) -> list[dict]:
    """ทุกช่วงเรียงตามภาพจริง ต่อกันไม่มีช่องว่าง (ย้ำมุก = ย้อนพีคครั้งเดียว)"""
    out: list[dict] = []
    say = {i: str(lines[str(i)]) for i in range(1, len(sl) + 1)}
    real = lambda a, b, **k: out.append({"start": round(a, 2), "end": round(b, 2), "narration": "", "keep_audio": True, "orig_vol": 1.0, "fun": "real", **k}) if b - a >= .5 else None
    for g_i, g in enumerate(gags):
        at, pk = g["from"], g["peak"]
        for i, s in enumerate(sl, 1):
            if s["g"] != g_i or s["k"] != "pre":
                continue
            real(at, s["t"])
            e = min(pk[0], s["t"] + _n(say[i]) / CPS + .5)
            e = max(e, s["t"] + .5)
            out.append({"start": round(s["t"], 2), "end": round(e, 2), "narration": say[i], "orig_vol": DUCK, "fun": "say", "stop": pk[0]})
            at = e
        real(min(at, pk[0]), pk[1], score=100 * g["score"], mark=round(pk[0] + .35 * (pk[1] - pk[0]), 2), peak=True)
        at = pk[1]
        for i, s in enumerate(sl, 1):
            if s["g"] != g_i or s["k"] == "pre":
                continue
            if s["k"] == "again":
                m = (pk[0] + pk[1]) / 2 if pk[1] - pk[0] > 2.4 else pk[0] + min(2.4, pk[1] - pk[0]) / 2
                h = min(2.4, pk[1] - pk[0]) / 2
                out.append({"start": round(m - h, 2), "end": round(m + h, 2), "narration": say[i], "orig_vol": .5, "fun": "replay", "where": g["xy"]})
            else:
                e = min(g["to"], at + _n(say[i]) / CPS + .5)
                if e - at < .5:  # ภาพหมดแล้ว → ปิดคลิปบนภาพหลังพีค (ค้างเฟรมท้าย)
                    at = max(g["from"], pk[1] - .6)
                    e = pk[1]
                out.append({"start": round(at, 2), "end": round(e, 2), "narration": say[i], "orig_vol": DUCK, "fun": "say", "stop": max(g["to"], e)})
                at = e
        if g_i < len(gags) - 1:
            real(at, min(g["to"], at + 1.0))
    return out


def run(src: Path, video: Path | None, segs: list[dict], title: str, dur: float, target: float, provider: str, want: str = "",
        force: bool = False, seen: dict | None = None, cap: float = CAP) -> dict | None:
    """แผนตัดต่อแบบปั่น · None = ไม่ใช่แนวนี้ หรือ AI ไม่ว่าง"""
    t0 = time.time()
    try:
        d = seen or watch(src, video, segs, title, dur, cap * .55)
        if not d["gags"] or not (force or d.get("fit") is not False):
            return None
        g = trim(d["gags"], max(15.0, target))
        foreign = len(re.findall(r"[ก-๙]", " ".join(s["text"] for s in segs))) < 8
        sl = slots(g, segs)
        w = write(d, g, sl, segs, provider, want, foreign, max(25.0, cap - (time.time() - t0)))
        if not w:
            return None
        return {"title": P.clean_text(str(w.get("title") or title))[:120], "summary": P.clean_text(str(w.get("summary") or d.get("what") or ""))[:400],
                "clips": clips(g, sl, w["lines"]), "fun": {"what": d.get("what"), "why": d.get("why"), "hurt": bool(d.get("hurt")), "gags": g}, "th": w["subs"]}
    except Exception as e:
        print("🤣 ทำแบบปั่นไม่ได้:", str(e)[:200] or type(e).__name__)
        return None


# ───────── ตอนตัดต่อ ─────────
def flow(cl: list[dict], narrs: list, subs: list[dict] | None = None) -> tuple[list[dict], list]:
    """เสียงพากย์จริงสั้น/ยาวกว่าที่กะไว้ → ขยับจุดต่อให้ภาพต่อเนื่องพอดี ไม่ทับจังหวะพีค (พูดเกิน = ค้างภาพก่อนพีคแป๊บเดียว)"""
    out, keep, prev_old, prev_new = [], [], None, None
    for c, n in zip(cl, narrs):
        c = dict(c)
        old = (float(c["start"]), float(c["end"]))
        if c.get("fun") == "replay":
            out.append(c); keep.append(n)
            continue
        if prev_old is not None and abs(old[0] - prev_old) < .06:
            c["start"] = prev_new
        if n and (c.get("narration") or "").strip():
            need = P.probe(n)["duration"] + P.LEAD_IN + .15
            stop = float(c.get("stop") or old[1] + 9)
            c["end"] = min(max(c["start"] + .3, stop), c["start"] + need)
            c["_max"] = c["end"] - c["start"]
            if not c.get("keep_audio") and c.get("orig_vol") is None:
                c["orig_vol"] = DUCK
        prev_old, prev_new = old[1], float(c["end"])
        if float(c["end"]) - float(c["start"]) < .3:
            prev_new = float(c["start"])
            continue
        if not n and subs:
            a, b = float(c["start"]), float(c["end"])
            c["cues"] = [[round(max(0.0, s["start"] - a), 2), round(min(b, s["end"]) - a, 2), s["text"]] for s in subs if s["end"] > a + .25 and s["start"] < b - .25]
        out.append(c); keep.append(n)
    for i, c in enumerate(out):
        c["_join"] = True
        c["_hard"] = i < len(out) - 1
    return out, keep


def replay(src: Path, c: dict, info: dict, out: Path, need: float, fps: int) -> Path:
    """ย้ำมุก: ช่วงพีคสโลว์ + ซูมเข้าจุดเกิดเหตุ · เสียงจริงช้าลงด้วย"""
    a, L = float(c["start"]), float(c["end"]) - float(c["start"])
    k = max(.4, min(SLOWMO, L / max(.1, need)))  # คำแซวยาวกว่า → ช้าลงอีกนิด (ไม่ต่ำกว่า 0.4)
    x, y = (c.get("where") or [.5, .5])[:2]
    W, H = int(info["width"]) // 2 * 2, int(info["height"]) // 2 * 2
    z = 1.35
    vf = f"setpts=(PTS-STARTPTS)/{k:.3f},fps={fps},crop=iw/{z}:ih/{z}:min(max(iw*{x:.3f}-ow/2\\,0)\\,iw-ow):min(max(ih*{y:.3f}-oh/2\\,0)\\,ih-oh),scale={W}:{H}:flags=lanczos,setsar=1,format=yuv420p"
    af = f"aresample=44100,atempo={max(.5, k):.3f}" + (f",atempo={k / .5:.3f}" if k < .5 else "")
    P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{L:.3f}", "-i", str(src), "-vf", vf, *(["-af", af] if info["has_audio"] else ["-an"]),
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", *(["-c:a", "aac", "-b:a", "160k"] if info["has_audio"] else []), str(out)], timeout=90)
    return out
