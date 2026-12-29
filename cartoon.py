"""🧸 สไตล์ "การ์ตูนซีรีส์" (แบบคลิป What If การ์ตูนชิบิ): พื้นแสงพุ่งตามอารมณ์ + ภาพฉากในการ์ดขอบหนา
+ มาสคอตเปลี่ยนท่าตามอารมณ์โผล่จากขอบแถบซับ + ป้ายหัวข้อมุมซ้ายบน + แถบซับดำด้านล่างไฮไลต์คำสำคัญกล่องแดง
ภาพ = PIL (ไม่มีตัวหนังสือ) · ตัวหนังสือไทยทั้งหมด = libass (สระ/วรรณยุกต์ถูกตำแหน่ง) · เรนเดอร์ ffmpeg ครั้งเดียวต่อฉาก"""
from __future__ import annotations

import math
import re
from pathlib import Path

import graphics as G
import pipeline as P

INK = (24, 24, 30)
RED = "E82C34"
YEL = "FFCD28"
# อารมณ์ฉาก → (สีพื้น, สีแสงพุ่ง, ป้ายภาษาอังกฤษ, ไอคอน)
MOOD = {
    "hook": ((255, 196, 40), (255, 222, 90), "WAIT WHAT!?", "?"),
    "shock": ((70, 30, 110), (95, 45, 140), "NO WAY!", "!"),
    "exciting": ((232, 70, 60), (245, 105, 80), "LET'S GO!", "!"),
    "info": ((120, 200, 235), (155, 218, 245), "FUN FACT", "?"),
    "calm": ((150, 214, 240), (175, 226, 246), "STORY", ""),
    "sad": ((70, 90, 130), (90, 110, 150), "OH NO…", "💧"),
    "happy": ((255, 170, 110), (255, 196, 140), "NICE!", "♥"),
}
ICON_AT: dict[int, tuple[float, float]] = {}  # ตำแหน่งไอคอนอารมณ์ (ข้างหัวมาสคอต) ของแต่ละฉาก
STOP = set("ที่ และ ของ ใน ได้ ให้ ว่า เป็น มี การ ความ ก็ จะ ไป มา กับ แต่ หรือ ซึ่ง นี้ นั้น เขา เรา คุณ ครับ ค่ะ "
           "อยู่ แล้ว ยัง ไม่ ถึง จาก โดย เพื่อ ทำ คือ อย่าง เลย กัน ด้วย ทุก หนึ่ง".split())


def _burst(W, H, c1, c2, cx, cy, n=22):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (W, H), c1)
    d = ImageDraw.Draw(im)
    R = 2.5 * max(W, H)
    for k in range(n):
        a0 = 2 * math.pi * k / n
        a1 = a0 + math.pi / n
        d.polygon([(cx, cy), (cx + R * math.cos(a0), cy + R * math.sin(a0)),
                   (cx + R * math.cos(a1), cy + R * math.sin(a1))], fill=c2)
    return im


def _card(photo, w, h, u):
    """ภาพฉากในการ์ดขอบดำหนา มุมมน + เงาทึบเยื้อง (สไตล์การ์ตูน)"""
    from PIL import Image, ImageDraw, ImageOps
    b, r, sh = int(10 * u), int(34 * u), int(16 * u)
    pic = ImageOps.fit(photo, (w - 2 * b, h - 2 * b), Image.LANCZOS, centering=(0.5, 0.42))
    out = Image.new("RGBA", (w + sh, h + sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(out)
    d.rounded_rectangle((sh, sh, w + sh - 1, h + sh - 1), r, fill=INK + (255,))
    d.rounded_rectangle((0, 0, w - 1, h - 1), r, fill=INK + (255,))
    m = Image.new("L", pic.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, pic.width - 1, pic.height - 1), max(1, r - b), fill=255)
    out.paste(pic, (b, b), m)
    return out


def _keyword(chunk: str, prefer: list[str]) -> tuple[str, str, str] | None:
    """คำที่ไฮไลต์กล่องแดง: คำจากหัวข้อ/คำเด่นของฉากที่อยู่ในท่อนนี้ก่อน ไม่งั้นคำยาวสุดที่ไม่ใช่คำทั่วไป
    คืน (ก่อนคำ, คำ, หลังคำ)"""
    for kw in prefer:
        kw = kw.strip()
        if len(kw) >= 2 and kw in chunk:
            k = chunk.index(kw)
            return chunk[:k], kw, chunk[k + len(kw):]
    try:
        from pythainlp.tokenize import word_tokenize
        toks = word_tokenize(chunk, engine="newmm")
    except Exception:
        toks = chunk.split()
    best, pos, acc = "", 0, 0
    for t in toks:
        w = t.strip()
        if len(w) >= 3 and w not in STOP and not re.fullmatch(r"[\W\d_]+", w) and len(w) > len(best):
            best, pos = w, acc + (len(t) - len(t.lstrip()))
        acc += len(t)
    if not best or len(best) >= len(chunk) - 1:
        return None
    return chunk[:pos], best, chunk[pos + len(best):]


def _envelope(narr: Path | None, D: float, start: float, fps: int = 30) -> list[float]:
    """ความดังเสียงพากย์ต่อเฟรม (0..1) — ไว้ให้มาสคอตขยับตามจังหวะพูด"""
    import subprocess
    n = int(D * fps) + 1
    env = [0.0] * n
    if not narr or not Path(narr).exists():
        return env
    sr = 8000
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(narr), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                         capture_output=True).stdout
    import array
    a = array.array("h", raw[: len(raw) // 2 * 2])
    hop = sr // fps
    vals = []
    for k in range(0, len(a), hop):
        seg = a[k:k + hop]
        vals.append((sum(x * x for x in seg[::4]) / max(1, len(seg[::4]))) ** 0.5 if seg else 0.0)
    top = sorted(vals)[int(len(vals) * 0.95)] if vals else 1.0
    off = int(start * fps)
    sm = 0.0
    for k, v in enumerate(vals):
        if 0 <= k + off < n:
            x = min(1.0, v / max(1.0, top))
            sm = x if x > sm else sm * 0.65 + x * 0.35  # ขึ้นไว ลงนุ่ม
            env[k + off] = sm
    return env


def _face_only(base, var):
    """เอาเฉพาะส่วนที่ต่างจริง (ตา/ปาก) จากภาพคู่มาแปะบนภาพหลัก — AI แก้ภาพแล้วตัว/แขนมักขยับไปนิด
    ถ้าสลับทั้งภาพจะเห็นตัวกระตุก · แปะแค่ส่วนหน้า = ตัวนิ่ง เหลือแค่ปาก/ตาที่ขยับ"""
    import numpy as np
    from PIL import Image, ImageFilter
    a = np.asarray(base.convert("RGB")).astype(int)
    b = np.asarray(var.convert("RGB")).astype(int)
    d = (np.abs(a - b).sum(axis=2) > 90).astype("uint8") * 255
    h = d.shape[0]
    d[int(h * 0.62):] = 0  # ส่วนหน้าอยู่ครึ่งบน (ตัว/มือด้านล่างไม่เอา)
    m = Image.fromarray(d, "L").filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MaxFilter(9))
    m = m.filter(ImageFilter.GaussianBlur(max(2, base.width // 120)))
    out = base.copy()
    out.paste(var, (0, 0), m)
    return out


def _mascot_clip(mascot: Path, mw: int, D: float, narr: Path | None, start: float, workdir: Path, i: int, mood: str = "info"):
    """มาสคอตขยับ (.mov มีพื้นใส): เด้งเข้า · ยืด-หดและกระดึ๊บตามเสียงพูด · โยกซ้ายขวา · หายใจตอนเงียบ"""
    import subprocess
    from PIL import Image
    sp = Image.open(mascot).convert("RGBA")
    sp = sp.resize((mw, int(sp.height * mw / sp.width)), Image.LANCZOS)
    import puppet as PU
    if PU.is_puppet(Path(mascot).parent):  # 🐷 มาสคอตขยับได้จากรูปจริง
        out = workdir / f"ct{i}_mascot.mov"
        return out, PU.scene_clip(Path(mascot).parent, mw // 2 * 2, sp.height // 2 * 2, D, narr, start, out, i, mood)
    # ภาพคู่ของท่านี้ (ถ้ามี): _talk = ปากเปิด · _blink = หลับตา · _talk_blink = ทั้งสองอย่าง
    # ปรับให้ขนาดเท่าภาพหลักเป๊ะ → สลับภาพแล้วไม่กระตุก
    var = {}
    for k in ("talk", "blink", "talk_blink"):
        f = mascot.with_name(f"{mascot.stem}_{k}.png")
        if f.exists():
            try:
                var[k] = _face_only(sp, Image.open(f).convert("RGBA").resize(sp.size, Image.LANCZOS))
            except Exception:
                pass
    import random
    rnd = random.Random(i * 31 + 7)
    blinks, tb = [], rnd.uniform(0.8, 2.0)
    while tb < D:  # กะพริบตาทุก 2-4.5 วิ (สุ่ม) ครั้งละ ~0.13 วิ
        blinks.append(tb)
        tb += rnd.uniform(2.0, 4.5)
    pad = int(mw * 0.12)
    bw, bh = mw + 2 * pad, sp.height + 2 * pad
    env = _envelope(narr, D, start)
    out = workdir / f"ct{i}_mascot.mov"
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{bw}x{bh}",
                           "-r", "30", "-i", "-", "-c:v", "qtrle", str(out)], stdin=subprocess.PIPE)
    n = int(D * 30) + 1
    for f in range(n):
        t = f / 30
        e = env[f] if f < len(env) else 0.0
        pop = min(1.0, max(0.0, (t - 0.15) / 0.35))
        pop = 1 + 2.7 * (pop - 1) ** 3 + 1.7 * (pop - 1) ** 2 if pop < 1 else 1.0  # เด้งเกินนิดแล้วเข้าที่
        breathe = 0.008 * math.sin(t * 2.0)
        sy = (1 + 0.03 * e + breathe) * pop
        sx = (1 - 0.012 * e - breathe * 0.5) * pop
        rot = 1.4 * math.sin(t * 1.6 + i) + 1.2 * e * math.sin(t * 6 + i)
        hop = 7 * e * abs(math.sin(t * 6))
        w2, h2 = max(1, int(mw * sx)), max(1, int(sp.height * sy))
        talk = "talk" in var and (e > 0.45 or (e > 0.18 and (f // 3) % 2 == 0))  # ปากขยับตามพยางค์
        blink = any(b <= t < b + 0.13 for b in blinks)
        base = (var.get("talk_blink") if talk and blink else None) or (var.get("talk") if talk else None) \
            or (var.get("blink") if blink else None) or sp
        fr = base.resize((w2, h2), Image.BILINEAR).rotate(rot, Image.BICUBIC, expand=True)
        canvas = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        x = (bw - fr.width) // 2
        y = bh - pad - fr.height + int((fr.height - h2) / 2) - int(hop)  # ยึดเท้าไว้ที่ขอบล่าง
        if pop > 0:
            canvas.alpha_composite(fr, (x, max(0, y)) if y >= 0 else (x, 0))
        ff.stdin.write(canvas.tobytes())
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg เข้ารหัสมาสคอตขยับไม่สำเร็จ")
    return out, pad


def draw_label(dr, scene: dict, i: int, W: int, H: int, D: float, mood: str, plan_title: str = "",
               n_scenes: int = 0) -> None:
    """ป้ายหัวข้อมุมซ้ายบน (อังกฤษแดง + ไทย) เลื่อนเข้าจากซ้าย — ใช้ทั้งแบบการ์ตูนซีรีส์และแบบผสม"""
    vertical = H > W
    s = dr.s
    font = P.thai_font()
    m = MOOD.get(mood, MOOD["calm"])
    th = (scene.get("headline") or scene.get("chapter") or (plan_title if i == 0 else "") or "").strip()
    th = re.sub(r"\s+", " ", th)[:34]
    en = "WAIT WHAT!" if i == 0 else m[2]
    if i == n_scenes - 1 and n_scenes > 2:
        en = "TO BE CONTINUED?"
    fs1, fs2 = (72, 60) if vertical else (54, 46)
    lw = max(G.text_w(en, fs1 * s), G.text_w(th, fs2 * s) if th else 0) + 64 * s
    lh = (fs1 + fs2 + 70 if th else fs1 + 40) * s
    lx, ly = 36 * s, (130 if vertical else 40) * s  # แนวตั้ง: ใต้แถบบนของแอป (~120px)

    def mv(dx=0.0, dy=0.0):
        return f"\\move({int(lx - lw - 60 + dx)},{int(ly + dy)},{int(lx + dx)},{int(ly + dy)},80,420)"
    dr.shape(0, 0, D, 0, 0, G._rect(lw, lh, 18 * s), "18181E", 0, mv(12 * s, 12 * s))
    dr.shape(1, 0, D, 0, 0, G._rect(lw, lh, 18 * s), "FFFAEE", 0, mv())
    x0, x1 = int(lx - lw - 60 + 30 * s), int(lx + 30 * s)
    dr.ev(2, 0, D, f"\\an7\\move({x0},{int(ly + 16 * s)},{x1},{int(ly + 16 * s)},80,420)"
                   f"\\fn{font}\\fs{int(fs1 * s)}\\b1\\bord0\\shad0\\1c{G._c(RED)}", P.ass_text(en))
    if th:
        dr.ev(2, 0, D, f"\\an7\\move({x0},{int(ly + (fs1 + 34) * s)},{x1},{int(ly + (fs1 + 34) * s)},80,420)"
                       f"\\fn{font}\\fs{int(fs2 * s)}\\b1\\bord0\\shad0\\1c{G._c('18181E')}", P.ass_text(th))


def draw_icon(dr, ix: float, iy: float, mood: str, D: float) -> None:
    """ไอคอนอารมณ์ (! ? หัวใจ หยดเหงื่อ) เด้งขึ้นข้างหัวมาสคอต"""
    ic = MOOD.get(mood, MOOD["calm"])[3]
    if not ic:
        return
    s = dr.s
    dr.ev(3, 0.45, D, f"\\an5\\pos({int(ix)},{int(iy)})\\fn{P.thai_font()}\\fs{int(160 * s)}\\b1\\bord{int(7 * s)}"
                      f"\\3c{G._c('18181E')}\\shad0\\1c{G._c(RED if ic == '!' else YEL)}\\fscx0\\fscy0"
                      f"\\t(0,180,\\fscx120\\fscy120)\\t(180,300,\\fscx100\\fscy100)", P.ass_text(ic))


def hybrid_mascot(mascot: Path, W: int, H: int, D: float, narr: Path | None, narr_start: float,
                  workdir: Path, i: int) -> tuple[Path, int, int, float, float]:
    """แบบผสม: มาสคอตตัวเล็กมุมซ้ายล่าง (เหนือซับ · พ้นปุ่มด้านขวาของ Shorts) ขยับปาก/กะพริบตา/เด้งตามเสียง
    คืน (คลิป .mov, x, y มุมซ้ายบนของคลิป, จุดวางไอคอน x, y)"""
    vertical = H > W
    mw = int(W * (0.30 if vertical else 0.16))
    clip, pad = _mascot_clip(Path(mascot), mw, D, narr, narr_start, workdir, i)
    from PIL import Image
    with Image.open(mascot) as im:
        mh = int(im.height * mw / im.width)
    foot = int(H * (0.69 if vertical else 0.80))  # เท้าอยู่เหนือซับ (ซับแบบเด้งอยู่ราว y 0.70-0.76)
    x = int(W * 0.03) - pad
    y = foot - mh - pad
    return clip, x, y, x + pad + mw * 1.05, foot - mh * 1.08


def build(img: Path, scene: dict, i: int, W: int, H: int, D: float, workdir: Path, *,
          narr_start: float, narr_dur: float, mood: str, mascot: Path | None, subtitles: bool,
          narr: Path | None = None,
          plan_title: str = "", n_scenes: int = 0) -> Path:
    """วิดีโอเงียบของฉาก (มีซับในแถบล่างแล้ว) คืน path .mp4"""
    from PIL import Image
    import story as S
    vertical = H > W
    u = min(W, H) / 1080
    m = MOOD.get(mood, MOOD["calm"])
    band_y = int(H * (0.70 if vertical else 0.80))  # แนวตั้ง: ล่างสุด ~300px โดนชื่อช่อง/คำอธิบายของ Shorts บัง → ซับต้องอยู่เหนือนั้น
    # พื้น: แสงพุ่งสีตามอารมณ์ + แถบซับดำ + เส้นแดงคั่น
    bg = _burst(W, band_y, m[0], m[1], W // 2, int(band_y * 0.55))
    full = Image.new("RGB", (W, H), (22, 20, 30))
    full.paste(bg, (0, 0))
    full.paste(Image.new("RGB", (W, max(4, int(9 * u))), tuple(int(RED[k:k + 2], 16) for k in (0, 2, 4))), (0, band_y))
    bgp = workdir / f"ct{i}_bg.png"
    full.save(bgp)
    # การ์ดภาพฉาก (คลิป → ภาพตัวอย่าง)
    src = img.parent / S.poster(img.name) if S.is_video(img.name) else img
    ins = ["-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", str(bgp)]
    parts, last, n_in = ["[0:v]format=rgb24[b0]"], "b0", 1
    left = i % 2 == 0  # มาสคอตสลับซ้าย/ขวาทุกฉาก
    try:
        photo = Image.open(src).convert("RGB")
        if vertical:
            cw = int(W * 0.86)
            ch = int(min(band_y * 0.55, cw * 1.0))
            cx0, cy0 = (W - cw) // 2, int(band_y * 0.15)
        else:
            ch = int(band_y * 0.78)
            cw = int(min(W * 0.62, ch * 1.6))
            cx0, cy0 = (int(W * 0.34) if left else int(W * 0.04)), int(band_y * 0.12)
        cardp = workdir / f"ct{i}_card.png"
        _card(photo, cw, ch, u).save(cardp)
        ins += ["-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", str(cardp)]
        e = "(1-pow(1-min(max((t-0.05)/0.45,0),1),3))"  # เลื่อนขึ้น ease-out
        parts.append(f"[{n_in}:v]format=rgba[c]")
        parts.append(f"[{last}][c]overlay=x={cx0}:y='{cy0}+{int(0.25 * H)}*(1-{e})':eval=frame:format=auto[b1]")
        last, n_in = "b1", n_in + 1
    except Exception as ex:
        print("ทำการ์ดภาพฉากไม่ได้:", ex)
    # มาสคอต: ท่าตามอารมณ์ โผล่จากขอบแถบซับ · เด้ง/ยืด-หดตามเสียงพากย์ (เหมือนกำลังพูด) + โยกตัว
    if mascot and Path(mascot).exists():
        mw = int(W * (0.36 if vertical else 0.2))
        mx = int(W * 0.02) if left else W - mw - int(W * 0.02)
        ICON_AT[i] = mx + (mw * 1.08 if left else -mw * 0.08), band_y - mw * 1.22  # เหนือหัว เยื้องออกด้านข้าง ไม่ทับหน้า
        try:
            clip, pad = _mascot_clip(Path(mascot), mw, D, narr, narr_start, workdir, i, mood)
            ins += ["-i", str(clip)]
            parts.append(f"[{n_in}:v]format=rgba[m]")
            parts.append(f"[{last}][m]overlay=x={mx - pad}:y={band_y + int(28 * u)}-h+{pad}:eof_action=repeat:format=auto[b2]")
        except Exception as ex:  # ทำท่าขยับไม่ได้ → ภาพนิ่งโยกเบาๆ แบบเดิม
            print("ทำมาสคอตขยับตามเสียงไม่ได้:", str(ex)[-200:])
            ins += ["-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", str(mascot)]
            p = "min(max((t-0.2)/0.35,0),1)"
            parts.append(f"[{n_in}:v]scale={mw}:-1,format=rgba[m]")
            parts.append(f"[{last}][m]overlay=x={mx}:y='{band_y + int(28 * u)}-h+(1-{p})*(1-{p})*h+7*sin(t*4.2+{i})'"
                         f":eval=frame:format=auto[b2]")
        last, n_in = "b2", n_in + 1
    # ── ตัวหนังสือ (libass) ──
    ass = P.Ass(W, H)
    dr = G._Draw(ass, 0, D)
    s = dr.s
    font = P.thai_font()
    draw_label(dr, scene, i, W, H, D, mood, plan_title, n_scenes)
    if m[3] and mascot:  # ไอคอนอารมณ์เด้งข้างหัวมาสคอต
        draw_icon(dr, *ICON_AT.get(i, (W * 0.5, band_y * 0.5)), mood, D)
    # แถบซับ: ท่อนตามเสียง · คำสำคัญอยู่ในกล่องแดงเด้ง
    narr = (scene.get("narration") or "").strip()
    if subtitles and narr and narr_dur > 0:
        size = (150 if vertical else 84) * s
        cy = band_y + (H - band_y) * (0.30 if vertical else 0.42)  # แนวตั้ง ≈ y 1520 (พ้นโซน UI ล่างของ Shorts)
        prefer = [w for w in re.split(r"[\s,]+", " ".join(
            str(x) for x in (scene.get("headline"), (scene.get("graphic") or {}).get("text"), scene.get("search")) if x)) if len(w) >= 2]
        for t0, t1, chunk in P.sub_chunks(narr, narr_start, narr_dur, 18 if vertical else 30):
            chunk = chunk.strip()
            sz = size
            while G.text_w(chunk, sz) > W * 0.88 and sz > 60 * s:
                sz *= 0.92
            hl = _keyword(chunk, prefer)
            nb = max(2, int(3 * s))
            norm = f"\\3c{G._c('000000')}\\bord{nb}\\fscx100\\fscy100"
            if hl:  # คำสำคัญ: ขอบแดงหนาๆ รอบตัวอักษร = กล่องแดงที่อยู่ตรงคำเป๊ะ (libass วางให้เอง ไม่ต้องกะความกว้าง)
                pre, kw, post = hl
                big = max(8, int(sz * 0.2))
                body = (P.ass_text(pre) + "{\\3c" + G._c(RED) + f"\\bord{big}\\fscx85\\fscy85\\t(0,140,\\fscx100\\fscy100)}}"
                        + P.ass_text(kw) + "{" + norm + "}" + P.ass_text(post))
            else:
                body = P.ass_text(chunk)
            dr.ev(5, t0, t1, f"\\an5\\pos({W // 2},{int(cy)})\\fn{font}\\fs{int(sz)}\\b1{norm}\\shad0\\1c{G._c('FFFFFF')}", body)
    chain = f"[{last}]fps=30"
    if ass.write(workdir / f"ct{i}.ass"):
        chain += "," + P.ass_filter(f"ct{i}.ass")
    parts.append(chain + ",format=yuv420p[v]")
    out = workdir / f"ct{i}_scene.mp4"
    P.run(["ffmpeg", "-y", "-hide_banner", *ins, "-filter_complex", ";".join(parts), "-map", "[v]",
           "-t", f"{D:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-an", out.name], cwd=workdir)
    (workdir / f"ct{i}_mascot.mov").unlink(missing_ok=True)  # ไฟล์ท่าขยับ (ใหญ่) ใช้เสร็จแล้วลบทิ้ง
    return out
