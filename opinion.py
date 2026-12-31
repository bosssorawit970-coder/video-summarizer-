"""🐷 คลิปยาว: มาสคอตโผล่ช่วงให้ความเห็นแบบ "จอแยก" — ภาพย่อไปอยู่ซ้าย มาสคอตยืนพูดฝั่งขวา ซับตัวใหญ่เท่าเดิมใต้ภาพ
จับช่วงความเห็นจากบทเอง (ไม่ใช้ AI ไม่เสียโควตา) · ไม่เจอความเห็น = ไม่โผล่ · ไม่ใช้เครดิตพากย์
⏱ เพดาน CAP วิ ต่อคลิป — เกินแล้วช่วงที่เหลือเป็นภาพเต็มจอตามปกติ"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import mascot as MS
import pipeline as P
import puppet as PU

SINCE = 1798688600      # งานที่สร้างก่อนมีฟีเจอร์นี้ไม่เติมให้เอง
VER = "1"
CAP = 240.0
LO, HI, GAP = 3.6, 13.0, 5.0      # ช่วงสั้นสุด / ยาวสุด / ห่างจากช่วงก่อน (วิ)
SHARE, MOST = .20, 110.0          # รวมทั้งคลิปไม่เกิน 20% และไม่เกิน 110 วิ
CHAP = 3.2                        # ป้ายเปิดบทยังอยู่บนจอ → รอก่อน
_ME = r"(?<!ทรง)(?<!เส้น)(?<!ตัด)(?<!สระ)(?<!ไว้)(?:ผม|บอส)"
STRONG = [re.compile(p) for p in (
    r"สิ่งที่" + _ME + r"(?:ชอบ|ประทับใจ|เสียดาย|รู้สึก|ไม่ชอบ|ว่า|คิด)",
    r"(?<!ให้)" + _ME + r"ว่า(?![งย])",
    r"ที่" + _ME + r"(?:ชอบ|ประทับใจ|รัก)",
    _ME + r"(?:ขอ)?(?:ให้|ยกให้|เลือก)(?!ดู|ฟัง|เห็น|รู้|ได้)",
    _ME + r"(?:ไม่|ก็|เลย|แอบ|โคตร|กลับ|เอง|ยัง)*(?:ชอบ|คิดว่า|มองว่า|รู้สึก|เชื่อ|เดา|เห็นด้วย|ประทับใจ|เสียดาย|แนะนำ|อยากรู้|ไม่อยาก|สงสัย)",
    _ME + r"ขอ(?:แยก|ค้าน|เถียง|พูดตรง|บอกตรง|เทียบ|ยก)",
    r"(?:ทำให้|ในมุม|ในสายตา|ความเห็น|มุมมอง|ใจ)(?:ส่วนตัว)?(?:ของ)?" + _ME,
    r"ส่วนตัว(?:แล้ว)?\s*" + _ME,
    r"พูดกันตรงๆ|บอกตรงๆ|เอาตรงๆ|พูดตรงๆ")]
NOT = re.compile(r"ผมจะ(?:เล่า|พา|บอก|สรุป|อธิบาย)|ผมเล่า|บอกผม|ถามผม|เจอผม|ให้ผม(?:ทำ|เล่า|รีวิว)|ผม(?:ยาว|สั้น|หงอก|ร่วง|เปีย|สี|ดำ|ทอง|แดง|ขาว)|ผมขอ(?:ตัว|บอก)")
CTA = re.compile(r"กดติดตาม|กดไลก์|กดไลค์|คอมเมนต์มา|พิมพ์.{0,20}คอมเมนต์|เจอกันคลิปหน้า")
JOIN = re.compile(r"^(?:เพราะ|แค่|แล้ว|ที่|และ|จาก|ไปสู่|ระหว่าง|กับ|แต่|ซึ่ง|คือ|ถึง|จน|หรือ|ให้|ต้อง|ไม่(?!ว่า)|ก็|จะ|เห็น|พูด|ภาพ|ฉาก|ตรงที่|เลย|ถ้า)")


def score(text: str) -> int:
    """บทช็อตนี้เป็นความเห็นของคนเล่าแค่ไหน (0 = ไม่ใช่)"""
    t = re.sub(r"[“\"][^”\"]*[”\"]", " ", text or "")  # คำพูดตัวละครในเครื่องหมายคำพูด ไม่ใช่ความเห็นเรา
    if not t.strip() or CTA.search(t):
        return 0
    n = sum(bool(p.search(t)) for p in STRONG) + 2 * bool(MS.VIEW.search(" " + t))
    return 0 if NOT.search(t) and n < 2 else n


def pick(shots: list[dict], total: float, busy=()) -> list[dict]:
    """→ [{a, b, is: [ลำดับช็อต], s: คะแนน}] เรียงตามเวลา · busy = [(a, b)] ช่วงที่มีกราฟิก/ของที่บอสวางไว้แล้ว"""
    chap, body = -9.0, []
    for i, x in enumerate(shots):
        a, b = float(x.get("start") or 0), float(x.get("end") or 0)
        if x.get("head"):
            chap = a
            continue
        t = (x.get("text") or "").strip()
        no = bool(not t or x.get("live") or (isinstance(x.get("gfx"), dict) and x["gfx"].get("kind")) or a < 6 or a < chap + CHAP - .3
                  or any(a < q[1] and b > q[0] for q in busy))
        body.append({"i": i, "a": a, "b": b, "t": t, "s": 0 if no else score(t), "no": no, "ch": chap})
    out, k = [], 0
    while k < len(body):
        if not body[k]["s"]:
            k += 1
            continue
        g, e = [body[k]], k + 1
        while e < len(body):
            y, d = body[e], g[-1]["b"] - g[0]["a"]
            if y["no"] or y["ch"] != g[0]["ch"] or y["a"] - g[-1]["b"] > .8 or y["b"] - g[0]["a"] > HI or CTA.search(y["t"]):
                break
            if not (y["s"] or d < LO or (d < 7.5 and JOIN.search(y["t"])) or (d < 10 and y["b"] - y["a"] <= 2.4)):  # เศษท้ายประโยคสั้นๆ ไปด้วยกัน
                break
            g.append(y)
            e += 1
        if g[-1]["b"] - g[0]["a"] >= LO - .4:
            out.append({"a": g[0]["a"], "b": g[-1]["b"], "is": [y["i"] for y in g], "s": sum(y["s"] for y in g)})
        k = e
    keep, used, room = [], 0.0, min(MOST, max(26.0, total * SHARE))
    for w in sorted(out, key=lambda w: (-w["s"], w["a"])):  # ความเห็นชัดสุดได้ก่อน · ไม่ถี่เกิน
        if used + w["b"] - w["a"] <= room and all(w["a"] >= q["b"] + GAP or w["b"] <= q["a"] - GAP for q in keep):
            keep.append(w)
            used += w["b"] - w["a"]
    return sorted(keep, key=lambda w: w["a"])


def folder(root: Path) -> Path | None:
    """มาสคอตขยับได้ตัวแรกในคลัง"""
    try:
        return next((f for f in sorted(Path(root).iterdir()) if PU.is_puppet(f)), None)
    except OSError:
        return None


def mark(scenes: list[dict], sc: list[dict], wins: list[dict]) -> list[tuple[int, int]]:
    """ช่วงความเห็น (ลำดับช็อต) → ฉากที่ตัดจริง (ฉากรวมหลายช็อตได้) ติดธง _boss · คืน [(ฉากแรก, ฉากสุดท้าย)]"""
    want = {i: n for n, w in enumerate(wins) for i in w["is"]}
    tag: list[int] = []
    for x, s in zip(scenes, sc):
        by: dict[int, float] = {}
        for p in s.get("_parts") or [s]:
            for i in p.get("_is") or []:
                by[want.get(i, -1)] = by.get(want.get(i, -1), 0) + (float(p["b"]) - float(p["a"])) / max(1, len(p["_is"]))
        n = max(by, key=by.get) if by else -1
        tag.append(-1 if s.get("live") or (s.get("gfx") or x.get("gfx")) else n)
    out, k = [], 0
    while k < len(tag):
        e = k
        while e + 1 < len(tag) and tag[e + 1] == tag[k]:
            e += 1
        if tag[k] >= 0 and float(sc[e]["b"]) - float(sc[k]["a"]) >= LO - .6:
            out.append((k, e))
            for x in scenes[k:e + 1]:
                x["_boss"] = VER
        k = e + 1
    return out


def geom(W: int, H: int) -> dict:
    """ตำแหน่งในจอแยก (คลิปแนวนอน): ภาพ x,y,w,h · มาสคอต O,mx,my · ซับ ขอบซ้าย/ขวา/ล่าง"""
    s = .67
    w, h = int(W * s) // 2 * 2, int(H * s) // 2 * 2
    x, y = int(W * .033), int(H * .085)
    O = int(H * .70) // 2 * 2
    mx = int(W * .985 - O * PU.FIG[2])
    return {"s": s, "x": x, "y": y, "w": w, "h": h, "O": O, "mx": mx, "my": int(H * .965 - O * PU.FIG[3]),
            "ml": x, "mr": W - int(mx + O * PU.FIG[0]) + int(W * .018), "mv": int((H - y - h) * .40)}


def sub_style(ass, W: int, H: int, k: float = 1.0) -> None:
    """ซับในจอแยก: อยู่กลางใต้ภาพที่ย่อ ขนาดเท่าซับปกติ"""
    g = geom(W, H)

    def one(st: str) -> str:
        if not re.match(r"Style: (?:Sub|Pop),", st):
            return st
        f = st.split(",")
        f[19], f[20], f[21] = str(g["ml"]), str(g["mr"]), str(g["mv"])
        if st.startswith("Style: Sub,") and k != 1:
            f[2] = f"{float(f[2]) * k:.1f}"
        return ",".join(f)
    ass.styles = [one(st) for st in ass.styles]


def _frame_png(W: int, H: int, pad: int, d: Path) -> tuple[Path, Path]:
    """หน้ากากมุมมน + กรอบขาวบางมีเงา (วาดครั้งเดียวต่อคลิป)"""
    from PIL import Image, ImageDraw, ImageFilter
    m, f = d / "boss_mask.png", d / "boss_frame.png"
    if not (m.exists() and f.exists()):
        r, b = int(H * .036), int(H * .0055)
        a = Image.new("L", (W, H), 0)
        ImageDraw.Draw(a).rounded_rectangle((0, 0, W - 1, H - 1), r, fill=255)
        a.save(m)
        S = (W + 2 * pad, H + 2 * pad)
        sh = Image.new("L", S, 0)
        ImageDraw.Draw(sh).rounded_rectangle((pad, pad + 18, pad + W, pad + H + 18), r, fill=150)
        sh = sh.filter(ImageFilter.GaussianBlur(26))
        im = Image.merge("RGBA", (Image.new("L", S, 0),) * 3 + (sh,))
        ImageDraw.Draw(im).rounded_rectangle((pad - b, pad - b, pad + W + b - 1, pad + H + b - 1), r + b, fill=(245, 245, 247, 255))
        im.save(f)
    return m, f


def segment(joined: Path, voice: Path, f0: int, n: int, lines: list, fold: Path, wd: Path, out: Path, W: int, H: int, cap: float) -> None:
    """เฟรม f0..f0+n ของคลิปที่ต่อฉากแล้ว → จอแยก + มาสคอตพูดตามเสียงพากย์ (ภาพอย่างเดียว ไม่มีเสียง)
    lines = [(เริ่ม, จบ, อารมณ์, บท)] เวลาในช่วงนี้"""
    D, g, pad = n / 30, geom(W, H), 80
    mask, frame = _frame_png(W, H, pad, wd)
    v = wd / f"{out.stem}.wav"
    P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{f0 / 30:.3f}", "-t", f"{D:.3f}", "-i", str(voice), "-ac", "1", "-ar", "16000", str(v)], timeout=60)
    fr = PU.track(D, 30, [(0.0, str(v))], [(*x, 1) for x in lines], seed=f0 % 9973)[:n]
    fr += [fr[-1]] * (n - len(fr))
    pup = PU.Pup(fold, g["O"])
    q = f"clip(min(t/0.45,({D:.3f}-t)/0.40),0,1)"
    e = f"({q}*{q}*(3-2*{q}))"
    S = f"(1.03-{1.03 - g['s']:.4f}*{e})"             # เริ่มใหญ่กว่าจอนิดเดียว → ขอบ/มุมมนไม่โผล่ก่อนย่อ
    cx, cy = g["x"] + g["w"] / 2, g["y"] + g["h"] / 2
    pop = f"(1-pow(max(0,1-max(0,t-0.10)/0.40),3)-pow(max(0,1-({D:.3f}-t)/0.30),2))"
    fc = (f"[0:v]setpts=N/30/TB,scale={W}:{H},setsar=1,split[p][q];"
          f"[p]scale=96:54,gblur=sigma=4,scale={W}:{H}:flags=bicubic,format=gbrp,lutrgb=r='val*0.30+14':g='val*0.30+18':b='val*0.30+39'[bg];"
          f"[1:v]format=gray[mk];[q]format=yuv420p[q1];[q1][mk]alphamerge[q2];"
          f"[2:v]format=rgba[fr];[fr][q2]overlay={pad}:{pad}:format=auto:shortest=1,format=rgba,"
          f"scale=w='2*trunc({W + 2 * pad}*{S}/2)':h='2*trunc({H + 2 * pad}*{S}/2)':eval=frame:flags=bilinear[fg];"
          f"[bg][fg]overlay=x='{W / 2:.1f}+({cx - W / 2:.1f})*{e}-w/2':y='{H / 2:.1f}+({cy - H / 2:.1f})*{e}-h/2':format=auto[v1];"
          f"[3:v]format=rgba[pg];[v1][pg]overlay=x={g['mx']}:y='{H}+({g['my'] - H})*clip({pop},0,1)':format=auto:eof_action=repeat,format=yuv420p[v]")
    tmp = out.with_name(out.stem + ".part.mp4")
    err = wd / f"{out.stem}.log"
    with open(err, "wb") as ef:
        ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, (f0 - .5) / 30):.4f}", "-i", str(joined),
                               "-loop", "1", "-framerate", "30", "-i", str(mask), "-loop", "1", "-framerate", "30", "-i", str(frame),
                               "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{g['O']}x{g['O']}", "-r", "30", "-thread_queue_size", "64", "-i", "-",
                               "-filter_complex", fc, "-map", "[v]", "-frames:v", str(n), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-r", "30", str(tmp)],
                              stdin=subprocess.PIPE, stderr=ef)
        try:
            for im in PU._render(pup, fr, cap):
                ff.stdin.write(im.tobytes())
        except (BrokenPipeError, OSError):
            pass  # ffmpeg ได้ครบแล้ว
        finally:
            try:
                ff.stdin.close()
            except OSError:
                pass
        try:
            rc = ff.wait(timeout=cap + 60)
        except subprocess.TimeoutExpired:
            ff.kill()
            rc = 1
    if rc or not tmp.exists() or abs(float(P.probe(tmp)["duration"]) - D) > .2:
        raise RuntimeError("ทำจอแยกไม่สำเร็จ: " + err.read_text(encoding="utf-8", errors="ignore")[-200:])
    tmp.replace(out)


def render(joined: Path, voice: Path, spans: list[tuple[int, int]], scenes: list[dict], sc: list[dict], fold: Path, wd: Path,
           cache: Path | None = None, keys: list[str] | None = None, progress=None) -> list[dict]:
    """ทำทุกช่วง → [{src, pos}] ไว้วางทับตอนรวมคลิป · ช่วงไหนพัง/เกินเวลา = ภาพเต็มจอตามปกติ"""
    if not spans:
        return []
    info = P.probe(joined)
    W, H = int(info["width"]), int(info["height"])
    wd.mkdir(parents=True, exist_ok=True)
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
    t0, out, used, hit = time.time(), [], set(), 0
    for n, (k0, k1) in enumerate(spans):
        if progress:
            progress(n, len(spans))
        a, b = float(sc[k0]["a"]), float(sc[k1]["b"])
        f0 = round(a * 30)
        N = min(round(b * 30), int(float(info["duration"]) * 30) - 1) - f0
        if N < 60:
            continue
        lines = []
        for x, s in zip(scenes[k0:k1 + 1], sc[k0:k1 + 1]):
            for p in s.get("_parts") or [s]:
                lines.append((max(0.0, float(p["start"]) - a), min(b, float(p.get("_said") or p["end"])) - a, x.get("mood") or "info", p.get("text") or ""))
        key = hashlib.sha1(json.dumps([VER, W, H, N, [[round(q, 2) if isinstance(q, float) else q for q in x] for x in lines], (keys or [])[max(0, k0 - 1):k1 + 2],
                                       [[f.name, f.stat().st_size] for f in sorted(fold.glob("*.png")) if f.name != "poster.png"]], ensure_ascii=False).encode()).hexdigest()[:20]
        f = (cache if cache and keys and all(keys[k0:k1 + 1]) else wd) / f"{key}.mp4"
        used.add(f.stem)
        try:
            if f.is_file():
                hit += 1
            else:
                left = CAP - (time.time() - t0)
                if left < 12:
                    print(f"🐷 เกินเพดาน {CAP:.0f} วิ · ช่วงที่เหลือ {len(spans) - n} ช่วงเป็นภาพเต็มจอ")
                    break
                segment(joined, voice, f0, N, lines, fold, wd, f, W, H, min(60.0, max(12.0, left / (len(spans) - n) * 1.5)))
            out.append({"src": f, "pos": f0 / 30, "n": N})
        except Exception as e:
            print(f"🐷 ช่วงความเห็นที่ {n + 1} ทำไม่ได้ (ใช้ภาพเต็มจอ):", str(e)[-250:])
    if cache:
        for f in cache.glob("*.mp4"):
            if f.stem not in used:
                f.unlink(missing_ok=True)
    print(f"⏱ 🐷 มาสคอตให้ความเห็น {len(out)}/{len(spans)} ช่วง รวม {sum(x['n'] for x in out) / 30:.0f} วิ" + (f" (ใช้ของเดิม {hit})" if hit else "") + f" · ใช้เวลา {time.time() - t0:.1f} วิ")
    return out


def drop(d: Path) -> None:
    shutil.rmtree(d, ignore_errors=True)
