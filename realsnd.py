"""🔊 คลิปสั้น: เสียงจริงจากลิงก์ (เช่น เสียงคำรามก็อตซิลล่า) แทรกระหว่างประโยค
หยุดพากย์ชั่วครู่ → เล่นเสียงจริงพร้อมภาพจากคลิปนั้น → พากย์ต่อ · เสียงดังเท่าเสียงพากย์ (ปรับได้)
1. find()   หาในคลิปว่าช่วงไหนมีเสียงที่อยากได้ (การ์ดจอฟังเทียบกับคำบรรยาย · ไม่มีการ์ดจอ = เรียงตามความดัง)
2. insert() แทรกหลายจุดในรอบเดียว · ไม่พากย์ใหม่ ไม่แตะฉากเดิม
⏱ หาเสียง ~10-40 วิ · แทรก ~15-40 วิ · เพดานอย่างละ 5 นาที"""
from __future__ import annotations

import re
import shutil
import wave
from pathlib import Path

import numpy as np

import live as LV
import pipeline as P

SR = LV.SR
MOST, LO, HI = 6, .8, 8.0   # จุดต่อคลิป · สั้นสุด/ยาวสุดต่อจุด (วิ)


def _wav(f: Path, a: np.ndarray, sr: int = 16000) -> Path:
    with wave.open(str(f), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(sr)
        w.writeframes(a.astype(np.int16).tobytes())
    return f


def _starts(db: np.ndarray, step: float = .05) -> list[int]:
    """จุดที่เสียงดังขึ้นชัดเจน (เริ่มคำราม/ระเบิด/ตะโกน) → ลำดับช่อง"""
    k = int(.4 / step)
    out: list[int] = []
    for i in range(len(db) - k):
        was = float(np.median(db[max(0, i - k):i])) if i else -90.0
        now = float(np.median(db[i:i + k]))
        if now - was > 6 and now > -42 and (not out or i - out[-1] > int(.7 / step)):
            j = max(range(max(0, i - 3), min(len(db) - 1, i + k)), key=lambda q: db[q + 1] - db[max(0, q - 1)])
            out.append(max(0, j - 1))
    return out


def find(src: Path, want: str, wd: Path, say=lambda m: None, most: int = 8) -> list[dict]:
    """→ [{s, len, db, fit}] เรียงจากตรงที่สุด (fit = None ถ้าไม่มีการ์ดจอฟัง)"""
    wd.mkdir(parents=True, exist_ok=True)
    dur = min(1500.0, float(P.probe(src)["duration"] or 0))
    say("ฟังเสียงในคลิป")
    a = LV._pcm(src, 0, dur)
    if len(a) < 16000:
        raise RuntimeError("คลิปนี้ไม่มีเสียง")
    db = LV._db(a, 16000)
    at = [i * .05 for i in _starts(db)]
    at = sorted(set(round(t, 2) for t in at) | {round(t, 2) for t in np.arange(0, max(.1, dur - 1.5), max(2.5, dur / 160))})[:260]
    rows = []
    for k, s in enumerate(at):
        i = int(s / .05)
        seg = db[i:i + int(HI / .05)]
        if len(seg) < LO / .05:
            continue
        top = float(np.percentile(seg[:50], 85))
        if top < -45:
            continue
        nx = next((t for t in at[k + 1:] if t - s > 1.2 and int(t / .05) < len(db) and float(np.median(db[max(0, int(t / .05) - 6):int(t / .05)])) < top - 8), s + HI)
        q = next((j for j in range(int(LO / .05), len(seg) - 4) if float(seg[j:j + 5].max()) < top - 16), len(seg))  # เสียงจาง = จบ
        n = max(LO, min(HI, nx - s, q * .05 + .1, dur - s))
        rows.append({"s": round(float(s), 2), "len": round(float(min(n, 4.0)), 2), "db": round(top, 1), "fit": None})
    if not rows:
        return []
    try:
        import smart as SM
        if want and SM.ready():
            say(f"การ์ดจอฟัง {len(rows)} ช่วง")
            en = want
            if re.search(r"[ก-๙]", want):
                import imagegen as IG
                en = IG.translate_th_en(want) or want
            fs = [_wav(wd / f"r{k:03}.wav", a[int(r["s"] * 16000):int((r["s"] + max(1.5, r["len"])) * 16000)]) for k, r in enumerate(rows)]
            z = SM.audio_emb(fs) @ SM.audio_text_emb([en, "the sound of " + en, "a person talking, narration", "background music"]).T
            for r, v in zip(rows, z):
                r["fit"] = round(float(max(v[0], v[1]) - .35 * max(0.0, v[2]) - .15 * max(0.0, v[3])), 3)
    except Exception as e:
        print("🔊 การ์ดจอฟังเสียงไม่ได้ เรียงตามความดัง:", str(e)[:120])
    finally:
        for f in wd.glob("r*.wav"):
            f.unlink(missing_ok=True)
    rows.sort(key=lambda r: -(r["fit"] if r["fit"] is not None else r["db"] / 100))
    out: list[dict] = []
    for r in rows:
        if all(abs(r["s"] - o["s"]) > 1.3 for o in out):
            out.append(r)
        if len(out) >= most:
            break
    return out


def clean(items: list, scenes: int) -> list[dict]:
    """ค่าจากหน้าเว็บ → [{at, src, url, s, len, gain, pic, cx}] · at = แทรกก่อนฉากที่เท่าไร (0 = เปิดคลิป)"""
    out = []
    for x in (items or [])[:MOST]:
        try:
            src = str(x.get("src") or "")
            if not re.fullmatch(r"[\w-]{1,40}\.mp4", src):
                continue
            out.append({"at": max(0, min(scenes, int(x.get("at") or 0))), "src": src, "url": str(x.get("url") or "")[:300], "s": round(max(0.0, float(x["s"])), 2),
                        "len": round(max(LO, min(HI, float(x["len"]))), 2), "gain": max(-12.0, min(8.0, float(x.get("gain") or 0))), "pic": x.get("pic") is not False,
                        **({"cx": max(0.0, min(1.0, float(x["cx"])))} if x.get("cx") is not None else {}), **({"ps": round(max(0.0, float(x["ps"])), 2)} if x.get("ps") is not None else {}),
                        **({"title": str(x["title"])[:80]} if x.get("title") else {})})
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
    return sorted(out, key=lambda o: o["at"])


def _quiet(raw: Path, t: float, dur: float) -> float:
    """รอยต่อฉาก t → จุดเงียบที่ใกล้ t ที่สุด (ไม่ตัดกลางคำ ภาพไม่ค้างฉากเก่า)"""
    a0 = max(0.0, t - .5)
    d = LV._db(LV._pcm(raw, a0, .7), 16000, .02)
    if len(d) < 8:
        return t
    m = np.convolve(np.pad(d, 2, "edge"), np.ones(5) / 5, "valid")
    ok = [q for q in range(len(m)) if m[q] < max(-46.0, float(m.min()) + 3)]
    k = min(ok, key=lambda q: abs(a0 + q * .02 - t))
    return round(min(dur, a0 + k * .02), 3)


def _texts(fs: list[Path]) -> list[tuple[float, float, float, float]]:
    """ตัวหนังสือ/โลโก้ที่ค้างอยู่ที่เดิมในช่วงนี้ → กรอบ 0..1"""
    from PIL import Image
    ims = [np.asarray(Image.open(f).convert("RGB")) for f in fs]
    H, W = ims[0].shape[:2]
    out = []
    try:
        import onnxruntime as ort
        import subclean as SC
        f = SC.files()[1]
        if f.is_file():
            det = SC._m.get("det") or ort.InferenceSession(str(f), providers=["CPUExecutionProvider"])
            for im in ims[::3]:
                out += [(x0 / W, y0 / H, x1 / W, y1 / H) for x0, y0, x1, y1 in SC.text_boxes(im, det) if (x1 - x0) * (y1 - y0) > .0006 * W * H]
    except Exception as e:
        print("🔊 หาตัวหนังสือในภาพไม่ได้:", str(e)[:100])
    g = np.stack([i.mean(2) for i in ims[-6:]])      # สำรอง: จุดสว่างจัดที่นิ่งสนิทขณะที่ภาพขยับ
    if len(g) >= 4 and float(g.std(0).mean()) > .5:
        m = (g.min(0) > 165) & (g.std(0) < 5)
        gy, gx = 18, 32
        c = m[:H // gy * gy, :W // gx * gx].reshape(gy, H // gy, gx, W // gx).mean((1, 3))
        e = np.abs(np.diff(g.mean(0), axis=1))[:H // gy * gy, :]
        for y, x in zip(*np.nonzero((c > .06) & (c < .75))):
            q = e[y * (H // gy):(y + 1) * (H // gy), x * (W // gx):(x + 1) * (W // gx)]
            if q.size and float((q > 60).mean()) > .03:
                out.append((x / gx, y / gy, (x + 1) / gx, (y + 1) / gy))
    return out


def _frame(src: Path, s: float, n: float, wd: Path, r: float, cx: float | None) -> tuple[int, int, int, int]:
    """กรอบภาพ (x, y, กว้าง, สูง) สัดส่วน r: ตัดขอบดำ หลบตัวหนังสือ/โลโก้ เอาตัวเด่นไว้ในกรอบ"""
    from PIL import Image
    i = P.probe(src)
    W, H = int(i["width"]), int(i["height"])
    fd = wd / "box"
    shutil.rmtree(fd, ignore_errors=True)
    fd.mkdir(parents=True)
    P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.2f}", "-t", f"{n:.2f}", "-i", str(src), "-an", "-vf", f"fps={9 / n:.3f},scale=640:-2", "-q:v", "3", str(fd / "a%03d.jpg")], timeout=60)
    fs = sorted(fd.glob("a*.jpg"))
    P0 = [0.0, 0.0, 1.0, 1.0]
    txt: list = []
    fx, fy = .5, .45
    if fs:
        g = np.stack([np.asarray(Image.open(f).convert("L").resize((160, 90)), np.float32) for f in fs])
        pic = np.percentile(g, 90, axis=0)
        col, row = np.median(pic, axis=0), np.median(pic, axis=1)

        def lead(v, most):                               # ขอบดำสนิทต่อเนื่องจากริม (ไม่ใช่แค่ฉากมืด)
            k = next((q for q in range(len(v)) if v[q] > 9), len(v))
            return k if 2 <= k <= most else 0
        P0 = [lead(col, 45) / 160, lead(row, 22) / 90, 1 - lead(col[::-1], 45) / 160, 1 - lead(row[::-1], 22) / 90]
        P0 = [P0[0] + .006 * (P0[0] > 0), P0[1] + .008 * (P0[1] > 0), P0[2] - .006 * (P0[2] < 1), P0[3] - .008 * (P0[3] < 1)]
        txt = _texts(fs) if cx is None else []           # ระบุตำแหน่งกรอบเอง → ไม่หลบตัวหนังสือ (เลข 3 บนเข็มขัด V3 เคยดันภาพหลุดกรอบ)
        try:
            import story as ST
            im = Image.open(fs[len(fs) // 2])
            f = fd / "m.jpg"
            im.crop((int(P0[0] * im.width), int(P0[1] * im.height), int(P0[2] * im.width), int(P0[3] * im.height))).save(f, quality=90)
            a, b = ST.focus_of(f)
            fx, fy = P0[0] + a * (P0[2] - P0[0]), P0[1] + b * (P0[3] - P0[1])
        except Exception:
            pass
    if cx is not None:
        fx = P0[0] + cx * (P0[2] - P0[0])
    pw, ph = (P0[2] - P0[0]) * W, (P0[3] - P0[1]) * H
    bh = min(ph, pw / r)
    best = None
    for z in np.arange(1.0, .59, -.04):                   # ใหญ่สุดที่ไม่ติดตัวหนังสือ
        h, w = bh * z, bh * z * r
        for y in np.linspace(0, ph - h, 7):
            for x in np.linspace(0, pw - w, 13):
                q = ((P0[0] * W + x) / W, (P0[1] * H + y) / H)
                q = (*q, q[0] + w / W, q[1] + h / H)
                bad = sum(max(0.0, min(q[2], t[2] + .008) - max(q[0], t[0] - .008)) * max(0.0, min(q[3], t[3] + .01) - max(q[1], t[1] - .01)) for t in txt)
                v = z - (3 if bad > 1e-5 else 0) - bad * 20 - (1.6 if cx is None else 4) * abs((q[0] + q[2]) / 2 - fx) - .7 * abs(q[1] + (q[3] - q[1]) * .42 - fy)
                if best is None or v > best[0]:
                    best = (v, q)
    q = best[1]
    ev = lambda v: int(v) // 2 * 2
    return ev(q[0] * W), ev(q[1] * H), ev((q[2] - q[0]) * W), ev((q[3] - q[1]) * H)


def _after_cut(src: Path, s: float) -> float:
    """ภาพเปลี่ยนฉากภายใน 0.5 วิแรก → เริ่มภาพหลังรอยตัด (ไม่ให้เห็นฉากก่อนแวบเดียว) · เสียงไม่เลื่อน"""
    r = P.subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{s:.3f}", "-t", "0.6", "-i", str(src), "-an", "-vf", "fps=30,scale=48:27,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, timeout=30).stdout
    a = np.frombuffer(r, np.uint8).astype(np.float32)
    a = a[:len(a) // 1296 * 1296].reshape(-1, 1296)
    if len(a) < 4:
        return s
    d = np.abs(np.diff(a, axis=0)).mean(1)
    k = int(d.argmax())
    return s + (k + 2) / 30 if d[k] > 9 and d[k] > 4 * float(np.median(d)) + 3 else s


def _segment(o: dict, raw: Path, src: Path, cut: float, W: int, H: int, ref: float, wd: Path, k: int, lead: float = 0.0) -> tuple[Path, Path, float]:
    """จุดเดียว → (วิดีโอไม่มีเสียง, ไฟล์เสียง, ยาวกี่วิ)"""
    n = o["len"]
    x = LV._pcm(src, o["s"], n, SR, 2).astype(np.float32)
    if len(x) < SR * .4:
        raise RuntimeError("ช่วงเสียงนี้สั้นเกินไป หรือคลิปไม่มีเสียง")
    n = len(x) / SR
    x *= 10 ** ((float(np.clip(ref - LV._level(x.astype(np.int16)), -20, 16)) + o["gain"]) / 20)
    if float(np.abs(x).max()) > 30000:
        x = np.tanh(x / 30000) * 30000
    u, d = int(.02 * SR), int(min(.35, n / 3) * SR)
    x[:u] *= np.linspace(0, 1, u)[:, None]
    x[-d:] *= (np.linspace(1, 0, d) ** 1.3)[:, None]
    n = round(n * 30) / 30 - lead                       # เปิดคลิป: เสียงเริ่มตั้งแต่ภาพปก ภาพจริงต่อจากปก
    x = np.pad(x, ((0, max(0, int((n + lead) * SR) - len(x))), (0, 0)))[:int((n + lead) * SR)]
    au, vi = wd / f"real{k}.wav", wd / f"real{k}.mp4"
    with wave.open(str(au), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes(np.clip(x, -32000, 32000).astype(np.int16).tobytes())
    enc = ["-r", "30", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-an", str(vi)]
    zz = f"(1+0.05*t/{n:.2f})/2)"
    slow = f"scale=w='2*trunc(iw*{zz}':h='2*trunc(ih*{zz}':eval=frame"   # ซูมเข้าช้าๆ นิ่งๆ
    if o["pic"]:
        ps = o.get("ps", o["s"] + lead)
        if o.get("ps") is None:
            ps = _after_cut(src, ps)
        r = .8 if H > W else W / H                        # แนวตั้ง: ช่องภาพ 4:5 ขอบเบลอ · แนวนอน: เต็มจอ
        cx, cy, cw, ch = _frame(src, ps, n, wd, r, o.get("cx"))
        fh = min(H, int(W / r)) // 2 * 2
        have = max(0.5, float(P.probe(src)["duration"]) - ps)
        fc = (f"[0:v]crop={cw}:{ch}:{cx}:{cy},setsar=1,fps=30,tpad=stop_mode=clone:stop_duration={n:.2f},split[a][b];"
              f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:3,eq=brightness=-0.12[bg];"
              f"[b]scale={W}:{fh}:flags=lanczos,setsar=1,{slow},crop={W}:{fh}[fg];[bg][fg]overlay=(W-w)/2:(H-h)*0.42,trim=duration={n:.3f},setpts=PTS-STARTPTS[v]")
        P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ps:.3f}", "-t", f"{min(have, n + .1):.3f}", "-i", str(src), "-filter_complex", fc, "-map", "[v]", *enc], timeout=180)
    else:  # ไม่เอาภาพ → ภาพเดิมค้าง ซูมเข้าช้าๆ
        f = wd / f"hold{k}.png"
        P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, cut - .05):.3f}", "-i", str(raw), "-frames:v", "1", str(f)], timeout=60)
        P.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "30", "-t", f"{n:.3f}", "-i", str(f), "-vf", f"{slow},crop={W}:{H},setsar=1", *enc], timeout=180)
    return vi, au, n


def insert(raw: Path, starts: list[float], items: list[dict], folder: Path, out: Path, wd: Path, say=lambda m: None, t0: float = 0.0, cover: Path | None = None) -> list[tuple[int, float, float]]:
    """แทรกทุกจุดลงคลิป raw → out · starts = เวลาเริ่มของแต่ละฉากใน raw · t0 = ภาพปกต้นคลิปยาวกี่วิ → [(at, จุดตัดใน raw, ยาวกี่วิ)]"""
    wd.mkdir(parents=True, exist_ok=True)
    i = P.probe(raw)
    W, H, dur = int(i["width"]), int(i["height"]), float(i["duration"])
    ref = LV._level(LV._pcm(raw, 0, dur, SR, 2))
    segs, got = [], []
    for k, o in enumerate(items):
        say(f"🔊 เตรียมเสียงจริงจุดที่ {k + 1}/{len(items)}")
        lead = round(t0 * 30) / 30 if o["at"] <= 0 and not segs and t0 < o["len"] - .5 else 0.0
        t = round(t0 * 30) / 30 if o["at"] <= 0 else dur if o["at"] >= len(starts) else _quiet(raw, starts[o["at"]], dur)
        vi, au, n = _segment(o, raw, folder / o["src"], t, W, H, ref, wd, k, lead)
        segs.append((t, vi, au, n, lead, min(.8, max(0.0, starts[o["at"]] - t) + .35) if 0 < o["at"] < len(starts) else 0.0))
        got.append((o["at"], t, n))
    inp, fc, seq = ["-i", str(raw)], "", ""
    pic = bool(cover and Path(cover).is_file() and t0 > .1)   # ปกที่เลือกอยู่ตอนนี้ → ภาพปกต้นคลิป (เปลี่ยนปกทีหลังได้)
    if pic:
        inp += ["-i", str(cover)]
    af = f"aresample={SR},aformat=sample_fmts=fltp:channel_layouts=stereo"
    cut = [0.0]
    m = 0
    cov = None   # (วิดีโอที่เพิ่งแทรก, กี่วิ) → เฟรมสุดท้ายค้างบังรอยต่อ แล้วจางเข้าฉากถัดไป (เดิมรูปฉากก่อนหน้าโผล่กลับมาแวบหนึ่ง)
    vf = "fps=30,format=yuv420p,setsar=1,settb=1/30"

    def first(b: float, name: str) -> str:
        """ช่วงแรกของคลิปเดิม 0..b (+ ปก)"""
        if not pic:
            return f"[0:v]trim=0:{b:.3f},setpts=PTS-STARTPTS,{vf}[{name}];"
        return (f"[0:v]trim=0:{b:.3f},setpts=PTS-STARTPTS,{vf}[{name}q];[1:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,format=yuv420p[{name}c];"
                f"[{name}q][{name}c]overlay=enable='lt(n,{round(t0 * 30)})',{vf}[{name}];")

    def part(a: float, b: float) -> None:
        nonlocal fc, seq, m, cov, inp
        if b - a < .04:
            return
        c = cov if cov and a > 0 and b - a > cov[1] + .1 else None
        cov = None
        f1 = f",afade=t=in:st=0:d=0.03" if a > 0 else ""
        f2 = f",afade=t=out:st={b - a - .04:.3f}:d=0.04" if b < dur - .05 else ""
        if c:
            q, n = inp.count("-i"), c[1]
            inp += ["-sseof", "-0.05", "-i", str(c[0])]
            fc += (f"[{q}:v]setpts=PTS-STARTPTS,fps=30,tpad=stop_mode=clone:stop_duration={n:.3f},trim=duration={n:.3f},format=yuva420p,fade=t=out:st={n - .18:.3f}:d=0.18:alpha=1[o{m}];"
                   f"[0:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS,{vf}[b{m}];[b{m}][o{m}]overlay=eof_action=pass,{vf}[v{m}];")
        fc += ("" if c else first(b, f"v{m}") if a == 0 else f"[0:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS,{vf}[v{m}];") + f"[0:a]{af},atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS{f1}{f2}[a{m}];"
        seq += f"[v{m}][a{m}]"
        m += 1
    for t, vi, au, n, lead, hide in segs:
        if not lead:
            part(cut[0], t)
        cut[0] = t
        q = inp.count("-i")
        inp += ["-i", str(vi), "-i", str(au)]
        if lead:
            fc += first(lead, f"p{m}") + f"[{q}:v]setpts=PTS-STARTPTS,{vf}[r{m}];[p{m}][r{m}]concat=n=2:v=1:a=0[v{m}];"
        else:
            fc += f"[{q}:v]setpts=PTS-STARTPTS,{vf}[v{m}];"
        fc += f"[{q + 1}:a]{af},asetpts=PTS-STARTPTS[a{m}];"
        seq += f"[v{m}][a{m}]"
        m += 1
        cov = (vi, hide) if hide else None
    part(cut[0], dur)
    say("🔊 แทรกลงคลิป")
    cmd = ["ffmpeg", "-y", "-hide_banner", *inp, "-filter_complex", f"{fc}{seq}concat=n={m}:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]", "-r", "30"]
    tail = ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)]
    try:
        P.run(cmd + P._final_video_args(P._has_nvenc()) + tail, timeout=300)
    except RuntimeError:
        P.run(cmd + P._final_video_args(False) + tail, timeout=300)
    return got



def to_raw(t: float, got: list) -> float:
    """เวลาในคลิปที่แทรกแล้ว → เวลาในคลิปก่อนแทรก"""
    add = 0.0
    for _, c, n in got or []:
        if t < c + add:
            break
        if t < c + add + n:
            return c
        add += n
    return t - add


def to_new(t: float, got: list) -> float:
    return t + sum(n for _, c, n in got or [] if t >= c - .001)


def shift_scenes(scenes: list[dict], got: list) -> None:
    """เวลาเริ่มฉากหลังแทรก (เก็บเวลาเดิมไว้ใน t_raw)"""
    for k, s in enumerate(scenes):
        r = float(s.get("t_raw", s.get("t") or 0))
        if got:
            s["t_raw"] = r
        else:
            s.pop("t_raw", None)
        s["t"] = round(r + sum(n for at, _, n in got if at <= k), 2)


def preview(o: dict, raw: Path, starts: list[float], src: Path, out: Path, wd: Path, ref: float, tall: bool) -> None:
    wd.mkdir(parents=True, exist_ok=True)
    t = starts[o["at"]] if 0 <= o["at"] < len(starts) else 0.0
    vi, au, n = _segment(o, raw, src, t, *((360, 640) if tall else (640, 360)), ref, wd, 0)
    P.run(["ffmpeg", "-y", "-v", "error", "-i", str(vi), "-i", str(au), "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-movflags", "+faststart", "-t", f"{n:.3f}", str(out)], timeout=90)
