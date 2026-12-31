"""🎬 ฟุตเทจจากคลิปต้นฉบับที่บอสเลือก: วางลิงก์ (ตัวอย่างหนัง คลิปเกม ฯลฯ) → AI หาช่วงที่ตรงกับแต่ละประโยค → ตัดเป็นคลิปสั้น
วิธีทำ: ดึงภาพจากคลิปทุก 1-2 วิ → เรียงเป็นแผ่นรวมภาพ (มีรหัสกำกับทุกช่อง) → Gemini ดูแล้วบอกว่าประโยคไหนตรงกับภาพไหน
(ไม่ต้องอัปโหลดวิดีโอทั้งไฟล์ ใช้คีย์ Gemini เดิม) → ตัดคลิป 2-6 วิรอบจุดนั้น ไม่มีเสียง"""
from __future__ import annotations

import base64
import io
import re
import shutil

import numpy as np
from pathlib import Path

import pipeline as P

MAX_FRAMES = 140          # ต่อคลิป — คลิปยาวขึ้นจะห่างขึ้น
COLS, ROWS = 4, 3         # แผ่นรวมภาพละ 12 ช่อง
TILE_W = 320
MIN_SCORE = 6

MATCH_PROMPT = """You are a video editor. The creator wrote a Thai script and gave source footage.
Below are numbered script lines, then contact sheets of frames from the footage. Every frame has a code like "A17" printed on it.
For each line, pick the ONE frame whose moment best SHOWS what the line is about (same character/object/action/place).
Rules:
- Only match when the frame really depicts the line. If nothing fits, skip that line (do not guess).
- Prefer frames with clear action or a clear view of the subject.
- NEVER pick frames with burned-in subtitles/captions or any text overlay, channel logos/watermarks, title cards, end screens
  ("subscribe", channel logo on plain background), news tickers, or a person just talking to the camera (news anchor, interview, vlog).
- Do not use the same frame code twice, and avoid frames within 2 codes of each other for different lines when possible.
- score 0-10 = how well it matches (8+ = clearly the same thing).
Reply JSON only: {{"matches": [{{"line": <line number>, "frame": "<code>", "score": <0-10>}}]}}

Topic: {topic}
Script lines:
{lines}"""


# ---------------- 🧹 กันขยะจากคลิปคนอื่น: ซับ/ตัวหนังสือฝัง · โลโก้ช่องที่มุมจอ · หน้าจบช่อง (Subscribe) · อินโทร ----------------
# (คลิปพญานาค: ซับอังกฤษตัวใหญ่ฝังในภาพ + โลโก้ "TH" มุมขวาบน · คลิป Punch: ซับญี่ปุ่น + หน้าจบช่อง DRM NEWS)
TEXT_T = 10.0       # คะแนน "มีตัวหนังสือฝัง" (เส้นตัวอักษรต่อแถว) — ภาพธรรมดา ≤ 8 · ซับ/คำบรรยายฝัง 11-30
_TEXTY: dict[str, list[float]] = {}   # คลิป → เวลาที่มีตัวหนังสือฝัง (ใช้ตอนตัด ไม่ให้ยาวเลยเข้าไปช่วงมีซับ)
_LOGO: dict[str, float] = {}          # คลิป → ซูมเท่าไรถึงตัดโลโก้มุมจอออก (1 = ไม่มีโลโก้)


def text_score(img) -> float:
    """ภาพนี้มีตัวหนังสือฝังมากแค่ไหน: นับ "เส้นตัวอักษร" (จุดสว่างจัดติดขอบเข้ม เช่น ตัวหนังสือขาวขอบดำ) ต่อแถว
    ในแถบที่หนาแน่นที่สุด (สูง 7% ของภาพ) — ไม่ต้องมี OpenCV/OCR"""
    from PIL import Image, ImageFilter
    im = img if hasattr(img, "convert") else Image.open(img)
    g = im.convert("L")
    W = 320
    H = max(40, int(g.height * W / max(1, g.width)))
    g = g.resize((W, H))
    a = np.asarray(g, np.int16)
    mn = np.asarray(g.filter(ImageFilter.MinFilter(5)), np.int16)
    m = (a > 200) & (a - mn > 110)
    tr = (m[:, 1:] & ~m[:, :-1]).sum(1).astype(np.float32)
    bh = max(3, int(H * 0.07))
    return float((np.convolve(tr, np.ones(bh), "valid") / bh).max())


PERSIST_T = 6.0     # ตัวหนังสือที่ใส่ทับ "อยู่พิกเซลเดิมเป๊ะ" ข้ามเฟรม (คำบรรยายสถานที่/ป้ายชื่อคน/เครดิต/หน้า subscribe)
#                     วัดจากคลิปวาฬจริง 4 คลิป (NatGeo/BBC/newsflare): ซับ/ป้ายชื่อ 7.2-9.6 · ภาพปกติ ≤ 2.2 · ภาพนิ่งตั้งกล้อง ≤ 5.4


def _stroke_mask(img, W: int = 320) -> tuple[np.ndarray, np.ndarray]:
    from PIL import Image, ImageFilter
    im = img if hasattr(img, "convert") else Image.open(img)
    g = im.convert("L")
    g = g.resize((W, max(40, int(g.height * W / max(1, g.width)))))
    a = np.asarray(g, np.int16)
    mn = np.asarray(g.filter(ImageFilter.MinFilter(5)), np.int16)
    return (a > 170) & (a - mn > 60), a


def _band(m: np.ndarray) -> float:
    tr = (m[:, 1:] & ~m[:, :-1]).sum(1).astype(np.float32)
    bh = max(3, int(m.shape[0] * 0.07))
    return float((np.convolve(tr, np.ones(bh), "valid") / bh).max()) if len(tr) >= bh else 0.0


def _corner_logo(files: list, shp: tuple) -> tuple[np.ndarray, float]:
    """โลโก้ช่องที่มุมจอ: ขอบภาพ "อยู่ที่เดิม" บ่อยกว่าบริเวณรอบๆ ชัดเจน (โลโก้โปร่งแสง/บาง เช่น NatGeo, BBC ก็จับได้)
    คืน (หน้ากากตำแหน่งโลโก้, ซูมที่ต้องใช้ตัดออก · 0 = ตัดไม่ได้)"""
    from PIL import Image
    H, W = shp
    fs = files[:: max(1, len(files) // 120)]
    if len(fs) < 8:
        return np.zeros(shp, bool), 1.0
    acc = np.zeros(shp, np.float32)
    n = 0
    for f in fs:
        try:
            with Image.open(f) as im:
                g = im.convert("L")
                g = g.resize((W, H)) if g.size != (W, H) else g
                a = np.asarray(g, np.float32)
        except Exception:
            continue
        gx = np.zeros_like(a)
        gy = np.zeros_like(a)
        gx[:, 1:-1] = a[:, 2:] - a[:, :-2]
        gy[1:-1] = a[2:] - a[:-2]
        acc += np.hypot(gx, gy) > 20
        n += 1
    if n < 8:
        return np.zeros(shp, bool), 1.0
    freq = acc / n
    logo = np.zeros(shp, bool)
    zoom = 1.0
    ch, cw = int(H * 0.25), int(W * 0.25)
    for top in (True, False):
        for left in (True, False):
            ys = slice(0, ch) if top else slice(H - ch, H)
            xs = slice(0, cw) if left else slice(W - cw, W)
            sub = freq[ys, xs]
            hit = sub >= max(0.25, 2.5 * float(np.median(sub)) + 0.05)
            if hit.sum() < 15:
                continue
            yy, xx = np.nonzero(hit)
            y0, y1, x0, x1 = yy.min(), yy.max(), xx.min(), xx.max()
            if y1 - y0 < 2 or x1 - x0 < 2:
                continue
            if (x1 - x0) > cw * 0.9 or (y1 - y0) > ch * 0.9:  # ลากยาวทั้งมุม = ขอบฟ้า/แถบดำ ไม่ใช่โลโก้
                continue
            logo[ys.start + max(0, y0 - 2):ys.start + y1 + 3, xs.start + max(0, x0 - 2):xs.start + x1 + 3] = True
            dx = ((x1 + 1) / W if left else (W - (xs.start + x0)) / W) + 0.02
            dy = ((y1 + 1) / H if top else (H - (ys.start + y0)) / H) + 0.02
            z = min(1 / max(0.1, 1 - 2 * dx), 1 / max(0.1, 1 - 2 * dy))
            if z > 1.35:
                zoom = 0.0  # ตัดไม่ได้ (เกินซูมสูงสุด) — ค้างเป็น 0 แม้มุมอื่นตัดได้
            elif zoom:
                zoom = max(zoom, z)
    return logo, round(zoom, 3)


def persist_scan(files: list, mid: list[bool]) -> tuple[list[float], float]:
    """🧹 ตัวหนังสือ/โลโก้ที่ "นิ่ง" ขณะภาพเปลี่ยน (เทียบเฟรมก่อน-หลัง) → (คะแนนรายเฟรม, ซูมตัดโลโก้มุมจอ)
    · โลโก้ช่อง (BBC/NatGeo/newsflare) ติดมุมเกือบทั้งคลิป → ซูมตัดออก (≤1.35) · ตัดไม่ได้ → ซูม 0 = ห้ามใช้คลิปนี้
    · คำบรรยาย/ป้ายชื่อ/เครดิต/หน้า subscribe (นอกตำแหน่งโลโก้) → คะแนนเฟรมสูง = ห้ามใช้ช่วงนั้น"""
    ms, gs = [], []
    for f in files:
        try:
            m, a = _stroke_mask(f)
        except Exception:
            m, a = None, None
        ms.append(m)
        gs.append(a)
    shp = next((m.shape for m in ms if m is not None), None)
    if shp is None or len(ms) < 3:
        return [0.0] * len(ms), 1.0
    ok = [m is not None and m.shape == shp for m in ms]
    ms = [m if k else np.zeros(shp, bool) for m, k in zip(ms, ok)]
    gs = [a if k else np.zeros(shp, np.int16) for a, k in zip(gs, ok)]
    per = []
    for i, m in enumerate(ms):
        # ตัวหนังสือที่ใส่ทับ = อยู่พิกเซลเดิมเป๊ะ ความสว่างเท่าเดิม · ฟอง/ซี่กรองวาฬขยับนิดเดียวก็ไม่ผ่าน
        p_ = m.copy()
        for j in (i - 1, i + 1):
            if 0 <= j < len(ms):
                p_ &= ms[j] & (np.abs(gs[j] - gs[i]) < 12)
        per.append(p_)
    H, W = shp
    logo, zoom = _corner_logo([f for f, ok in zip(files, mid) if ok] or files, shp)
    if zoom > 1.0:  # ส่วนที่ถูกซูมตัดทิ้งไม่ต้องนับ
        mh, mw = int(H * (1 - 1 / zoom) / 2), int(W * (1 - 1 / zoom) / 2)
        keep = np.zeros(shp, bool)
        keep[mh:H - mh, mw:W - mw] = True
    else:
        keep = np.ones(shp, bool)
    keep &= ~logo
    return [_band(p_ & keep) for p_ in per], zoom


TALK_PROMPTS = ("a person talking to the camera in an interview", "a man being interviewed, face close-up",
                "a news presenter speaking to camera", "a selfie video of a person talking")
TALK_T = -0.01
LOOSE = [False]  # บอสสั่ง "ใส่มาเลย ไม่ซีเรียส" → ยอมให้มีโลโก้/ซับติดมา (ยังเลือกช่วงที่สะอาดกว่าก่อน) · ปกติ False


class NoCleanFootage(RuntimeError):
    """ทุกคลิปติดโลโก้/ซับ — ไม่ต้องลองวิธีอื่นต่อ (Gemini ก็จะเจอคลิปเดิม)"""


def usable_span(dur: float) -> tuple[float, float]:
    """ช่วงที่ใช้ได้ของคลิปต้นทาง: ข้ามอินโทร 1.5 วิแรก และหน้าจบช่อง (YouTube ให้ใส่ได้ถึง 20 วิท้าย)"""
    if dur <= 20:
        return 0.0, dur
    tail = 20.0 if dur > 90 else dur * 0.15
    return 1.5, max(2.0, dur - tail)


def logo_zoom(imgs: list) -> float:
    """โลโก้/ลายน้ำนิ่งๆ ที่มุมจอ (ภาพเปลี่ยนแต่จุดนั้นไม่เปลี่ยน) → ซูมเท่าไรถึงตัดออก (สูงสุด 1.35 · ไม่มี = 1.0)"""
    from PIL import Image
    if len(imgs) < 6:
        return 1.0
    W, arr = 160, []
    for f in imgs:
        try:
            with Image.open(f) as im:
                g = im.convert("L")
                arr.append(np.asarray(g.resize((W, max(20, int(g.height * W / g.width)))), np.float32))
        except Exception:
            continue
    if len(arr) < 6 or len({x.shape for x in arr}) != 1:
        return 1.0
    A = np.stack(arr)
    std, mean = A.std(0), A.mean(0)
    edge = np.maximum(np.abs(np.diff(mean, axis=1, prepend=mean[:, :1])), np.abs(np.diff(mean, axis=0, prepend=mean[:1])))
    m = (std < 10) & (edge > 30)
    H = m.shape[0]
    cw, ch = int(W * 0.25), int(H * 0.25)
    zoom = 1.0
    for top in (True, False):
        for left in (True, False):
            ys = slice(0, ch) if top else slice(H - ch, H)
            xs = slice(0, cw) if left else slice(W - cw, W)
            sub = m[ys, xs]
            if sub.sum() < 8:
                continue
            yy, xx = np.nonzero(sub)
            y0, y1, x0, x1 = yy.min(), yy.max(), xx.min(), xx.max()
            if y1 - y0 < 2 or x1 - x0 < 2:
                continue
            inner_x = x1 >= cw - 2 if left else x0 <= 1      # ลากยาวเลยมุม = ไม่ใช่โลโก้ (เส้นขอบ/แถบดำ)
            inner_y = y1 >= ch - 2 if top else y0 <= 1
            if inner_x or inner_y:
                continue
            # ระยะจากขอบภาพถึงด้านในของโลโก้ (สัดส่วน) + เผื่อ 2%
            dx = ((x1 + 1) / W if left else (W - (xs.start + x0)) / W) + 0.02
            dy = ((y1 + 1) / H if top else (H - (ys.start + y0)) / H) + 0.02
            z = min(1 / max(0.1, 1 - 2 * dx), 1 / max(0.1, 1 - 2 * dy))
            if z <= 1.35:
                zoom = max(zoom, z)
    return round(zoom, 3)


_ANCH: dict[str, tuple[float, float, float]] = {}  # คลิป → (ตัดซ้าย, ตัดบน, เหลือกี่ส่วน) สำหรับโลโก้โปร่งแสงมุมจอ


def corner_logo(imgs: list) -> tuple[float, float, float] | None:
    """โลโก้ "โปร่งแสง" มุมจอ: สีเปลี่ยนตามฉากหลัง (logo_zoom มองไม่เห็น) แต่ขอบของมันอยู่ที่เดิมทุกภาพ
    → ค่ากลางของเส้นขอบข้ามทุกฉาก: ฉากหลังหักล้างเหลือ 0 เหลือแต่ขอบโลโก้ · คืนกรอบที่ตัดเฉพาะด้านนั้นออก (เสียภาพน้อยกว่าซูมกลาง)"""
    import itertools
    from PIL import Image
    if len(imgs) < 12:
        return None
    W, H, arr = 320, 180, []
    for f in imgs:
        try:
            with Image.open(f) as im:
                arr.append(np.asarray(im.convert("L").resize((W, H)), np.float32))
        except Exception:
            continue
    if len(arr) < 12:
        return None
    A = np.stack(arr)
    A = A[(A.std((1, 2)) > 12)]
    if len(A) < 12:
        return None
    gx, gy = np.diff(A, axis=2, prepend=A[:, :, :1]), np.diff(A, axis=1, prepend=A[:, :1])

    def steady(g):  # ขอบที่ทิศเดียวกันเกือบทุกฉาก
        return (np.abs(np.median(g, 0)) > 2.5) & (np.maximum((g > 1).mean(0), (g < -1).mean(0)) > 0.72)
    m = steady(gx) | steady(gy)
    cw, ch, b = int(W * 0.2), int(H * 0.28), 4
    m[:b], m[-b:], m[:, :b], m[:, -b:] = False, False, False, False  # ขอบภาพ/แถบดำ
    cuts = []
    for top in (True, False):
        for left in (True, False):
            sub = m[(slice(0, ch) if top else slice(H - ch, H)), (slice(0, cw) if left else slice(W - cw, W))]
            if sub.sum() < 28:
                continue
            yy, xx = np.nonzero(sub)
            y0, y1 = np.percentile(yy, [3, 97])
            x0, x1 = np.percentile(xx, [3, 97])
            if y1 - y0 < 5 or x1 - x0 < 5:
                continue
            fx = (x1 + 5) / W if left else (cw - x0 + 5) / W
            fy = (y1 + 5) / H if top else (ch - y0 + 5) / H
            cuts.append((("L" if left else "R", fx), ("T" if top else "B", fy)))
    if not cuts:
        return None
    best = None
    for combo in itertools.product(*cuts):
        c = {k: max([v for kk, v in combo if kk == k] or [0]) for k in "LRTB"}
        size = min(1 - c["L"] - c["R"], 1 - c["T"] - c["B"])
        x = c["L"] if c["L"] and not c["R"] else (1 - size - c["R"] if c["R"] else (1 - size) / 2)
        y = c["T"] if c["T"] and not c["B"] else (1 - size - c["B"] if c["B"] else (1 - size) / 2)
        if best is None or size > best[2]:
            best = (max(0, x), max(0, y), size)
    return tuple(round(v, 3) for v in best) if best[2] >= 0.7 else None


_SUBC: dict[str, tuple[float, float, float]] = {}   # คลิป → กรอบที่ตัดแถบซับ/ป้ายออก (ซ้าย, บน, เหลือกี่ส่วน) — ตัดก่อนโลโก้
_LABEL: dict[str, list[float]] = {}                 # คลิป → เวลาที่มีตัวหนังสือบนจอ (หลักฐานว่าใครเป็นใคร)
SUB_KEEP = 0.66                                     # ครอปแล้วต้องเหลือภาพอย่างน้อยเท่านี้ ไม่งั้นภาพแตก


def sub_crop(files: list) -> tuple[tuple[float, float, float] | None, list[int]]:
    """✂️ ซับ/ป้ายฝังอยู่แถวเดิมตลอดคลิป (ล่างหรือบนจอ) → กรอบที่ครอปทิ้งแค่แถบนั้น แทนการทิ้งทั้งคลิป
    ดูจากเส้นตัวอักษรที่อยู่พิกเซลเดิม 2 เฟรมติดกันทั้งที่ภาพขยับ แล้วเทียบว่าแถวไหนมีบ่อยผิดปกติ
    → (กรอบ | None, ลำดับเฟรมที่มีตัวหนังสือในแถบนั้น)"""
    from PIL import Image, ImageFilter
    W, H = 320, 180
    pairs = range(1, len(files), max(1, len(files) // 360))
    rows, idx = [], []

    def load(f):
        with Image.open(f) as im:
            g = im.convert("L").resize((W, H))
        a = np.asarray(g, np.int16)
        return (a > 175) & (a - np.asarray(g.filter(ImageFilter.MinFilter(5)), np.int16) > 75), a
    for k in pairs:
        try:
            (m0, a0), (m1, a1) = load(files[k - 1]), load(files[k])
        except Exception:
            continue
        df = np.abs(a1 - a0)
        if (df < 6).mean() >= 0.8:  # ภาพนิ่ง บอกไม่ได้ว่าอันไหนตัวหนังสือ
            continue
        q = m0 & m1 & (df < 14)
        tr = (q[:, 1:] & ~q[:, :-1]).sum(1).astype(np.float32)
        rows.append(np.convolve(tr, np.ones(5) / 5, "same") >= 5)
        idx.append(k)
    if len(rows) < 40:
        return None, []
    R = np.array(rows)
    f = R.mean(0) * 100
    thr = max(12.0, 1.7 * float(np.median(f[int(H * 0.35):int(H * 0.7)])) + 1)
    hot = f >= thr
    top, bot = 0, H
    lo = np.nonzero(hot[int(H * 0.74):])[0]
    hi = np.nonzero(hot[:int(H * 0.22)])[0]
    if len(lo) >= 5:
        bot = int(H * 0.74) + int(lo[0]) - 1
    if len(hi) >= 5:
        top = int(hi[-1]) + 2
    if not top and bot == H:
        return None, []
    band = np.zeros(H, bool)
    band[:top], band[bot:] = True, True
    seen = [k for k, r in zip(idx, R) if (r & band).any()]
    s = (bot - top) / H
    if s < SUB_KEEP:
        return None, seen
    return (round((1 - s) / 2, 3), round(top / H, 3), round(s, 3)), seen


def titles(videos: list[Path]) -> dict[Path, str]:
    """ชื่อคลิปต้นทาง (จดไว้ตอนโหลด)"""
    out = {}
    for v in videos:
        try:
            s = Path(v).with_suffix(".txt").read_text(encoding="utf-8").strip()
        except Exception:
            continue
        if s:
            out[v] = s
    return out


def label_frames(videos: list[Path], n: int = 48) -> list[tuple[Path, float]]:
    """🏷 จังหวะที่มีตัวหนังสือบนจอ (ป้ายชื่อ/ซับที่เรียกชื่อ/ชื่อท่า) กระจายทุกคลิป → [(คลิป, เวลา)]"""
    per = {}
    for v in videos:
        ts = []
        for t in sorted(_LABEL.get(str(v)) or []):
            if not ts or t - ts[-1] >= 1.5:
                ts.append(t)
        if ts:
            per[v] = ts
    out, left = [], n
    for i, (v, ts) in enumerate(sorted(per.items(), key=lambda x: len(x[1]))):
        k = min(len(ts), max(1, left // (len(per) - i)))
        out += [(v, ts[int(j * len(ts) / k)]) for j in range(k)]
        left -= k
    return sorted(out, key=lambda x: (str(x[0]), x[1]))


def _crop_vf(video: Path) -> str:
    sc = _SUBC.get(str(video))
    if sc:
        return f"crop=iw*{sc[2]}:ih*{sc[2]}:iw*{sc[0]}:ih*{sc[1]}," + _logo_vf(video)
    return _logo_vf(video)


def _logo_vf(video: Path) -> str:
    an = _ANCH.get(str(video))
    if an:
        x, y, s = an
        z = _LOGO.get(str(video), 1.0)  # ถ้าซูมกลางด้วย ให้ตัดต่อจากกรอบนี้
        return f"crop=iw*{s}:ih*{s}:iw*{x}:ih*{y}," + (f"crop=iw/{z:.3f}:ih/{z:.3f}," if 1.001 < z and s > 0.999 else "")
    z = _LOGO.get(str(video), 1.0)
    return f"crop=iw/{z:.3f}:ih/{z:.3f}," if z > 1.001 else ""


def _clean_len(video: Path, start: float, length: float) -> float:
    """ตัดให้จบก่อนถึงช่วงที่มีตัวหนังสือฝัง/หน้าจบช่อง (คืนความยาวที่ใช้ได้)"""
    dur = P.probe(video)["duration"]
    _, t1 = usable_span(dur)
    end = min(start + length, t1)
    for t in ([] if LOOSE[0] else _TEXTY.get(str(video), [])):
        if start + 0.3 < t < end:
            end = t - 0.2
            break
    return max(0.0, end - start)


def same_once(urls: list[str]) -> list[str]:
    """คลิป YouTube เดียวกันคนละรูปแบบลิงก์ (youtu.be / watch?v=) → เหลือลิงก์เดียว"""
    out, seen = [], set()
    for u in urls:
        m = re.search(r"(?:[?&]v=|youtu\.be/|/shorts/)([\w-]{11})", u)
        k = m.group(1) if m and re.search(r"youtu\.?be", u, re.I) else u  # Facebook ก็มี ?v= แต่คนละแบบ
        if k not in seen:
            seen.add(k)
            out.append(u)
    return out


PICKEP = """A Thai video essay needs scenes from a series. Below: the narration outline, then the numbered playlist.
Using what you know about the series, choose the {n} playlist numbers whose episodes contain the scenes the narration talks about
(first meeting, each arc, each named fight or character). Cover the WHOLE outline from start to end, not only the beginning; no trailers or recaps if real episodes exist.
Title: {title}
Outline:
{script}

Playlist:
{items}
Reply JSON only: {{"pick": [1, 24, 57]}}"""


def _episodes(es: list[dict], n: int, title: str, lines: list[str]) -> list[int]:
    """เลือกตอนที่มีฉากในบท (AI รู้จักเรื่อง) · ไม่ได้ = กระจายเท่าๆ กัน"""
    even = [round(i * (len(es) - 1) / max(1, n - 1)) for i in range(n)]
    if len(es) <= n or not lines:
        return even
    try:
        items = "\n".join(f"{i + 1}. {str(e.get('title') or '')[:70]}" for i, e in enumerate(es[:400]))
        step = max(1, len(lines) // 90)
        with P.picture_words(), P.gemini_deadline(30):
            d = P._parse_json(P._ask_gemini(PICKEP.format(n=n, title=title or "-", script="\n".join(x[:110] for x in lines[::step])[:9000], items=items), lite_first=True))
        got = list(dict.fromkeys(int(x) - 1 for x in d.get("pick") or [] if str(x).isdigit() and 0 < int(x) <= len(es)))[:n]
        if len(got) >= max(2, n // 2):
            return sorted(got)
    except Exception as e:
        print("AI เลือกตอนไม่ได้ (กระจายเท่าๆ กัน):", str(e)[:120])
    return even


def expand(urls: list[str], minutes: float = 1.0, title: str = "", lines: list[str] | None = None) -> list[str]:
    """📃 ลิงก์เพลย์ลิสต์ → หลายคลิปกระจายทั้งเพลย์ลิสต์ (เดิมใช้แค่คลิปแรก) · คลิปยาวขึ้น = ใช้หลายตอนขึ้น สูงสุด 8 · AI เลือกตอนที่ตรงกับบท"""
    out: list[str] = []
    for u in urls:
        if not (re.search(r"[?&]list=", u) and not re.search(r"[?&]v=|youtu\.be/[\w-]{6,}", u)):
            out.append(u)
            continue
        n = max(2, min(8, round(minutes / 1.4)))
        ep = re.search(r"#ep=([\d,]+)", u)  # 🎯 ระบุตอนเองได้: ลิงก์เพลย์ลิสต์#ep=1,25,34 (ดูจาก "ตอน 25" ในชื่อคลิป)
        u = u.split("#")[0]
        try:
            import yt_dlp
            o = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True, "playlistend": 400}
            with yt_dlp.YoutubeDL(o) as y:
                es = [e for e in ((y.extract_info(u, download=False) or {}).get("entries") or []) if e and e.get("id")]
            es = [e for e in es if 40 <= float(e.get("duration") or 300) <= 3600 and "private" not in str(e.get("title") or "").lower()]
            k = min(n, len(es))
            if ep:
                want = list(dict.fromkeys(int(x) for x in ep[1].split(",") if x))[:48]
                no = {int(m[1]): e for e in reversed(es) if (m := re.search(r"(?:ตอน(?:ที่)?|EP\.?|Episode)\s*0*(\d+)", str(e.get("title") or ""), re.I))}
                pick = [no[x] for x in want if x in no]
                k = 0
            else:
                pick = [es[i] for i in _episodes(es, k, title, lines or [])] if k else []
            print(f"📃 เพลย์ลิสต์ {len(es)} คลิป → ใช้ {len(pick)}: " + " · ".join((str(es.index(e) + 1) + ") " + str(e.get("title") or "")[-24:]) for e in pick))
            out += [f"https://www.youtube.com/watch?v={e['id']}" for e in pick] or [u]
        except Exception as e:
            print("อ่านเพลย์ลิสต์ไม่ได้ (ใช้คลิปแรก):", str(e)[:150])
            out.append(u)
    return same_once(out)


FETCH_CAP = 420.0  # ⏱ โหลดคลิปประกอบรวมกันไม่เกินนี้ — ที่โหลดไม่ทันข้ามไป


FAILED: dict[str, str] = {}  # ลิงก์ → เหตุผลที่โหลดไม่ได้ (รอบล่าสุด) ไว้บอกบอสว่าลิงก์ไหนไม่ได้ใช้


def fetch(urls: list[str], outdir: Path, progress=lambda p, m: None, cap: float = 0) -> list[Path]:
    """ดาวน์โหลดลิงก์ทั้งหมด (≤720p) พร้อมกันทีละ 3 → ไฟล์ src_1.mp4, src_2.mp4 …"""
    from concurrent.futures import ThreadPoolExecutor, wait
    outdir.mkdir(parents=True, exist_ok=True)
    pct = [0.0] * len(urls)

    def one(k: int, u: str) -> Path | None:
        dst = outdir / f"src_{k}.mp4"
        mark = dst.with_suffix(".url")  # ไฟล์เก่าของลิงก์อื่น → โหลดใหม่ (เดิมเปลี่ยนลิงก์แล้วยังได้คลิปเก่า)
        FAILED.pop(u, None)
        if dst.exists() and dst.stat().st_size > 0 and (not mark.exists() or mark.read_text(encoding="utf-8") == u):
            return dst
        tmp = outdir / f"dl_{k}"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()

        def p_(p, m):
            pct[k - 1] = p
            progress(sum(pct) / len(urls), f"โหลดคลิปที่ {k}/{len(urls)}: {m}")
        try:
            f, title = P.download_url(u, tmp, p_)
            dst.with_suffix(".txt").write_text(str(title or "")[:200], encoding="utf-8")  # ชื่อคลิป = หลักฐานว่าใครอยู่ในคลิป
            shutil.move(str(f), dst)
            mark.write_text(u, encoding="utf-8")
            return dst
        except Exception as e:
            print(f"โหลดลิงก์ที่ {k} ไม่ได้:", str(e)[:200])
            FAILED[u] = str(e)
            return None
        finally:
            pct[k - 1] = 100
            shutil.rmtree(tmp, ignore_errors=True)
    ex = ThreadPoolExecutor(3)
    fs = [ex.submit(one, k, u) for k, u in enumerate(urls, 1)]
    wait(fs, timeout=cap or FETCH_CAP)
    late = sum(not f.done() for f in fs)
    if late:
        print(f"⏱ โหลดคลิปประกอบเกิน {(cap or FETCH_CAP) / 60:.0f} นาที — ข้าม {late} คลิป")
        FAILED.update({u: "โหลดนานเกินเวลา" for u, f in zip(urls, fs) if not f.done()})
    ex.shutdown(wait=False, cancel_futures=True)
    return [r for f in fs if f.done() and not f.cancelled() and (r := f.result())]


def _frames(videos: list[Path], work: Path) -> list[dict]:
    """ภาพจากทุกคลิป → [{"code","video","t","img"}]"""
    from PIL import Image
    out = []
    letters = "ABCDEFGHIJ"
    for vi, v in enumerate(videos[:len(letters)]):
        dur = P.probe(v)["duration"]
        if dur <= 0:
            continue
        step = max(1.0, dur / MAX_FRAMES)
        d = work / f"fr_{vi}"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        P.run(["ffmpeg", "-y", "-v", "error", "-i", str(v), "-vf", f"fps=1/{step:.3f},scale={TILE_W}:-2",
               "-q:v", "5", str(d / "f_%04d.jpg")])
        t0, t1 = usable_span(dur)
        files = sorted(d.glob("f_*.jpg"))
        mid = [f for k, f in enumerate(files) if t0 <= (k + 0.5) * step <= t1]  # โลโก้: ดูเฉพาะเนื้อคลิป (ไม่รวมหน้าจบ)
        _, pz = persist_scan(files, [t0 <= (k + 0.5) * step <= t1 for k in range(len(files))])
        if pz == 0.0 and not LOOSE[0]:
            print(f"🧹 คลิป {v.name}: มีโลโก้ช่องอื่นที่ตัดออกไม่ได้ — ข้ามคลิปนี้")
            continue
        _LOGO[str(v)] = max(pz, logo_zoom(mid[:: max(1, len(mid) // 30)]))
        _SUBC.pop(str(v), None)  # ทางนี้ดูภาพเต็มจอ (ไม่ครอปซับ)
        texty = _TEXTY[str(v)] = []
        for k, f in enumerate(files):
            t = min(dur - 0.5, (k + 0.5) * step)
            try:
                with Image.open(f) as im:  # ข้ามเฟรมดำ/ขาวล้วน
                    lo, hi = im.convert("L").getextrema()
                    if text_score(im) >= TEXT_T:  # 🧹 มีซับ/ตัวหนังสือฝัง → ไม่ให้ AI เลือก
                        texty.append(t)
                        continue
                if hi - lo < 25:
                    continue
            except Exception:
                continue
            if not t0 <= t <= t1:  # 🧹 อินโทร/หน้าจบช่อง
                continue
            out.append({"code": f"{letters[vi]}{k + 1}", "video": v, "t": t, "img": f})
        n_in = sum(1 for k in range(len(files)) if t0 <= (k + 0.5) * step <= t1)
        if n_in and len([t for t in texty if t0 <= t <= t1]) >= 0.35 * n_in and not LOOSE[0]:  # ซับฝังเกือบทั้งคลิป → ไม่ใช้ทั้งคลิป
            print(f"🧹 คลิป {v.name}: มีซับฝังเกือบทั้งคลิป — ข้ามคลิปนี้")
            out = [x for x in out if x["video"] != v]
    return out


def _sheets(frames: list[dict], cols: int = 0, tw: int = 0) -> list[dict]:
    """แผ่นรวมภาพ 4×3 พร้อมรหัสตัวใหญ่ทุกช่อง → inline_data ส่งให้ Gemini"""
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 26)
    except Exception:
        font = ImageFont.load_default()
    parts = []
    cols, tw = cols or COLS, tw or TILE_W
    per = cols * ROWS
    for g in range(0, len(frames), per):
        grp = frames[g:g + per]
        th = tw * 9 // 16
        sheet = Image.new("RGB", (cols * tw, ROWS * th), "black")
        dr = ImageDraw.Draw(sheet)
        for k, fr in enumerate(grp):
            with Image.open(fr["img"]) as im:
                im = im.convert("RGB")
                im.thumbnail((tw, th))
                x, y = (k % cols) * tw, (k // cols) * th
                sheet.paste(im, (x + (tw - im.width) // 2, y + (th - im.height) // 2))
            dr.rectangle((x, y, x + 74, y + 34), fill=(255, 230, 0))
            dr.text((x + 6, y + 3), fr["code"], fill="black", font=font)
            dr.rectangle((x, y, x + tw - 1, y + th - 1), outline=(60, 60, 60))
        buf = io.BytesIO()
        sheet.save(buf, "JPEG", quality=72)
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}})
    return parts


VERIFY_PROMPT = """Each numbered tile is one frame from a footage clip chosen for one line of a Thai documentary narration.
Topic: {topic}
{lines}
For each number, does the frame really SHOW what its line describes (right subject/animal/person/action/place)?
Generic but on-topic shots (e.g. the right animal doing something else) are OK. Wrong subject, unrelated scene,
a person talking to the camera, a title card or an end screen are NOT OK.
Reply JSON only: {{"bad": [numbers that are NOT OK]}}"""


def verify_matches(m: dict[int, dict], texts: list[str], work: Path, topic: str = "", cap: float = 60) -> dict[int, dict]:
    """🤖 ช่วงฟุตเทจที่การ์ดจอเลือก → ให้ Gemini ดูภาพกลางช่วงเทียบกับประโยค ไม่ตรงก็ไม่ใช้ (ไปใช้ภาพอื่นแทน)
    ⏱ ส่งรวมเป็นแผ่นละ 12 ภาพ · ไม่รอคิว Gemini (เพดาน 60 วิ) · Gemini ใช้ไม่ได้ → คืนผลเดิม"""
    if not m:
        return m
    work.mkdir(parents=True, exist_ok=True)
    frames, keys = [], []
    for li, r in sorted(m.items()):
        f = work / f"v_{li:03}.jpg"
        try:
            t = float(r.get("start", r.get("t", 0))) + float(r.get("len", 2)) / 2
            P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(r["video"]), "-frames:v", "1",
                   "-vf", f"scale={TILE_W}:-2", str(f)])
            if f.exists():
                frames.append({"img": f, "code": str(len(keys) + 1)})
                keys.append(li)
        except Exception:
            continue
    if not frames:
        return m
    bad: set[int] = set()
    per = COLS * ROWS
    try:
        with P.gemini_quick(), P.gemini_deadline(cap):
            for g in range(0, len(frames), per):
                grp = keys[g:g + per]
                lines = "\n".join(f"{g + k + 1}. {texts[li][:150]}" for k, li in enumerate(grp))
                d = P._parse_json(P._ask_gemini(VERIFY_PROMPT.format(topic=topic[:200] or "-", lines=lines),
                                                _sheets(frames[g:g + per])))
                for x in d.get("bad") or []:
                    k = int(x) - 1
                    if 0 <= k < len(keys):
                        bad.add(keys[k])
    except Exception as e:
        print("Gemini ตรวจฟุตเทจไม่ได้ (ใช้ผลเดิม):", str(e)[-150:])
        return m
    if bad:
        print(f"🤖 Gemini ตัดฟุตเทจที่ไม่ตรงฉาก {len(bad)}/{len(m)} ช็อต")
    return {k: v for k, v in m.items() if k not in bad}


def match(lines: list[str], videos: list[Path], work: Path, topic: str = "", progress=lambda p, m: None,
          per_call: int = 30) -> dict[int, dict]:
    """ประโยค (index) → {"video", "t", "score", "code"} เฉพาะที่ AI มั่นใจ"""
    import story as ST
    if not ST.vision_ready():
        raise RuntimeError("ต้องตั้งค่าคีย์ Gemini ก่อน (AI ต้องดูภาพในคลิป)")
    progress(5, "ดึงภาพจากคลิปต้นฉบับ")
    frames = _frames(videos, work)
    if not frames:
        raise RuntimeError("ดึงภาพจากคลิปไม่ได้")
    by_code = {f["code"]: f for f in frames}
    sheets = _sheets(frames)
    res: dict[int, dict] = {}
    used: set[str] = set()
    idx = [i for i, t in enumerate(lines) if (t or "").strip()]
    for g in range(0, len(idx), per_call):
        grp = idx[g:g + per_call]
        progress(10 + 85 * g / max(1, len(idx)), f"AI หาช่วงที่ตรงกับบท ({g + 1}-{g + len(grp)}/{len(idx)})")
        text = "\n".join(f"{k + 1}. {lines[i][:200]}" for k, i in enumerate(grp))
        note = f"\nAlready used frames (do not reuse): {', '.join(sorted(used))[:1500]}" if used else ""
        try:
            data = P._parse_json(P._ask_gemini(MATCH_PROMPT.format(topic=topic[:300] or "-", lines=text) + note, sheets))
        except Exception as e:
            print("AI หาช่วงในคลิปไม่สำเร็จ:", str(e)[:300])
            if not res:
                raise
            break
        for m in data.get("matches") or []:
            try:
                k, code, sc = int(m.get("line")) - 1, str(m.get("frame") or "").strip().upper(), float(m.get("score") or 0)
            except (TypeError, ValueError):
                continue
            if 0 <= k < len(grp) and code in by_code and code not in used and sc >= MIN_SCORE:
                f = by_code[code]
                res[grp[k]] = {"video": f["video"], "t": f["t"], "score": sc, "code": code}
                used.add(code)
    progress(100, f"เจอช่วงที่ตรง {len(res)}/{len(idx)} ประโยค")
    return res


def _note(out: Path, video: Path, s: float, length: float) -> None:
    """จดว่าคลิปนี้ตัดมาจากไหน → ตอนตัดต่อดึงเสียงฉากจริงของช่วงเดียวกันมาใช้ได้"""
    import json
    try:
        out.with_suffix(".src.json").write_text(json.dumps({"v": str(Path(video).resolve()), "s": round(s, 2), "len": round(length, 2)}), encoding="utf-8")
    except OSError:
        pass


def bars(f: Path) -> tuple[int, int, int, int] | None:
    """⬛ ขอบดำที่ฝังมาในคลิป (ซ้าย/ขวา/บน/ล่าง) → (กว้าง, สูง, x, y) ของส่วนที่มีภาพจริง · ไม่มี = None
    ต้องดำสนิทตลอดคลิป และตัดกับภาพเป็นเส้นตรงชัด (ฉากกลางคืนที่มืดจริงไม่โดนตัด)"""
    import subprocess
    try:
        i = P.probe(f)
        W, H = int(i["width"]), int(i["height"])
        w, h = 320, max(2, round(320 * H / W / 2) * 2)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", f"fps=2,scale={w}:{h}:flags=area,format=gray", "-frames:v", "10",
                              "-f", "rawvideo", "-"], capture_output=True, timeout=30).stdout
        a = np.frombuffer(raw, np.uint8)
        a = a[:len(a) // (w * h) * w * h].reshape(-1, h, w).astype(np.float32)
        if len(a) < 2:
            return None

        def side(v: np.ndarray, m: np.ndarray, lim: float) -> int:
            """v = ความสว่างสูงสุดของแถว/คอลัมน์ · m = เฉลี่ย → จำนวนแถวที่เป็นขอบดำ"""
            k = 0
            while k < len(v) * lim and v[k] < 20:
                k += 1
            if not 2 <= k < len(v) * lim:
                return 0
            return k + 2 if m[k + 2:k + 8].mean() - m[:max(1, k - 1)].mean() > 14 and v[k + 2:k + 8].min() > 45 else 0
        c, cm = np.percentile(a, 98, axis=(0, 1)), a.mean(axis=(0, 1))
        r, rm = np.percentile(a, 98, axis=(0, 2)), a.mean(axis=(0, 2))
        x0, x1 = side(c, cm, 0.4), side(c[::-1], cm[::-1], 0.4)
        y0, y1 = side(r, rm, 0.25), side(r[::-1], rm[::-1], 0.25)
        if not (x0 or x1 or y0 or y1):
            return None
        s = W / w
        x, y = int(np.ceil(x0 * s / 2)) * 2, int(np.ceil(y0 * s / 2)) * 2
        cw, ch = int((W - x - x1 * s) // 2) * 2, int((H - y - y1 * s) // 2) * 2
        return (cw, ch, x, y) if cw >= 120 and ch >= 120 else None
    except Exception as e:
        print("ตรวจขอบดำไม่ได้:", str(e)[-100:])
        return None


def _trim_bars(out: Path) -> None:
    """ตัดขอบดำออกจากคลิปที่ตัดมาแล้ว (~0.3 วิ/คลิป · ไม่มีขอบดำ = ไม่เข้ารหัสซ้ำ)"""
    b = bars(out)
    if not b:
        return
    tmp = out.with_name(out.stem + "_nb.mp4")
    try:
        P.run(["ffmpeg", "-y", "-v", "error", "-i", str(out), "-an", "-vf", f"crop={b[0]}:{b[1]}:{b[2]}:{b[3]},format=yuv420p",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(tmp)])
        tmp.replace(out)
        print(f"⬛ ตัดขอบดำ {out.name}: เหลือ {b[0]}x{b[1]}")
    except Exception as e:
        print("ตัดขอบดำไม่ได้ (ใช้คลิปเดิม):", str(e)[-100:])
        tmp.unlink(missing_ok=True)


def cut(video: Path, t: float, length: float, out: Path) -> Path:
    """ตัดคลิปรอบจุดที่ AI เลือก (เริ่มก่อน 1 วิ) ไม่มีเสียง + ภาพตัวอย่าง .png"""
    dur = P.probe(video)["duration"]
    length = max(2.0, min(length, 8.0, dur))
    s = max(usable_span(dur)[0] if dur > 20 else 0.0, min(t - 1.0, dur - length))
    ok = _clean_len(video, s, length)
    if ok < 1.5:
        raise RuntimeError("ช่วงนี้มีซับ/ตัวหนังสือฝังหรือเป็นหน้าจบช่อง")
    length = ok
    P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.2f}", "-i", str(video), "-t", f"{length:.2f}", "-an",
           "-vf", _crop_vf(video) + "scale='min(1280,iw)':-2,fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           str(out)])
    _trim_bars(out)
    P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{min(1.0, length / 2):.2f}", "-i", str(out), "-frames:v", "1",
           "-vf", "scale=640:-2", str(out.with_suffix(".png"))])
    _note(out, video, s, length)
    return out


# ---------------- 🤖 ให้ AI หาคลิปจาก YouTube เอง ----------------
QUERY_PROMPT = """A Thai creator needs real source footage (movie/trailer/game/documentary clips) for a video.
Write {n} different YouTube search queries that would find videos SHOWING the things in this script: the exact
characters, scenes, events or places (e.g. "Hulk vs Doomsday animated fight", "Bruce Banner gamma transformation scene").
Mostly English (the words people use in video titles). If the story happens in a non-English-speaking country, make ONE
query in that country's language (e.g. Japanese "市川市動植物園 パンチ" for a Japanese zoo) — original local uploads rarely
have foreign subtitles. Prefer original/raw footage, official scenes, trailers or gameplay over reaction/compilation channels.
{extra}Reply JSON only: {{"queries": ["...", "..."]}}

Title: {title}
Script:
{script}"""

def _search(query: str, n: int = 6) -> list[dict]:
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{n}:{query}", download=False)
    out = []
    for e in (info or {}).get("entries") or []:
        url = e.get("url") or e.get("webpage_url") or ""
        if url and not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={e.get('id') or url}"
        out.append({"url": url, "title": e.get("title") or "", "duration": float(e.get("duration") or 0)})
    return out


_LAST_Q: list[str] = []


def auto_urls(lines: list[str], title: str = "", provider: str = "gemini", n_videos: int = 4,
              progress=lambda p, m: None, exclude: set[str] | None = None, retry: bool = False) -> list[str]:
    """ให้ AI คิดคำค้น → ค้น YouTube → เลือกคลิปยาว 1-15 นาที ไม่ซ้ำกัน (ไม่เอา Shorts/ไลฟ์/คลิปยาวเป็นชั่วโมง)
    retry=True: รอบสอง (รอบแรกเจอแต่คลิปติดซับ/โลโก้) → คำค้นใหม่ไม่ซ้ำเดิม + ข้ามลิงก์ที่ลองแล้ว"""
    ls = [x[:160] for x in lines if x]
    script = "\n".join(ls)[:3500]
    size = sum(len(x) + 1 for x in ls)
    part = min(4, -(-size // 3000)) if size > 4500 and not retry else 1  # 📺 บทยาว: ถามทีละช่วง (เดิม AI เห็นแค่ต้นเรื่อง ครึ่งหลังไม่มีคลิปเลย)
    queries: list[str] = []
    exclude = set(exclude or ())
    extra = ""
    if retry and _LAST_Q:
        extra = ("The previous queries " + "; ".join(_LAST_Q) + " only found re-uploads with burned-in subtitles or big "
                 "channel logos. Write DIFFERENT queries (other wording, the local language, 'raw footage', 'original').\n")
    try:
        progress(2, "AI คิดคำค้นหาคลิป" + (" (รอบสอง)" if retry else ""))
        for g in range(part):
            sc_ = script if part == 1 else "\n".join(ls[g * len(ls) // part:(g + 1) * len(ls) // part])[:3500]
            note = extra if part == 1 else (f"This is part {g + 1} of {part} of the script: name the arc, characters or events of THIS part in the queries, "
                                            "prefer scene clips and fights without subtitles.\n")
            try:
                with P.picture_words(), P.gemini_deadline(30):
                    data = P._parse_json(P.ask_ai(provider, QUERY_PROMPT.format(n=4 if part == 1 else 2, title=title or "-", script=sc_, extra=note)))
                queries += [str(q).strip()[:100] for q in data.get("queries") or [] if str(q).strip()][:4 if part == 1 else 2]
            except Exception as e:
                if part == 1 or (g == part - 1 and not queries):
                    raise
                print("AI คิดคำค้นช่วงหนึ่งไม่ได้:", str(e)[:120])
        queries = list(dict.fromkeys(queries))
        if part > 1:
            n_videos = max(n_videos, len(queries))
        _LAST_Q[:] = queries
    except Exception as e:
        print("AI คิดคำค้นไม่ได้ ใช้ชื่อเรื่องแทน:", str(e)[:200])
    if not queries and title:
        queries = [title]
    if not queries:
        raise RuntimeError("ไม่มีข้อมูลพอให้ค้นหาคลิป — ใส่ชื่อเรื่อง หรือวางลิงก์เอง")
    picked: list[str] = []
    per = max(1, -(-n_videos // len(queries)))  # ปัดขึ้น
    for k, q in enumerate(queries):
        progress(5 + 20 * k / len(queries), f"ค้น YouTube: {q}")
        try:
            res = _search(q)
        except Exception as e:
            print("ค้น YouTube ไม่ได้:", str(e)[:200])
            continue
        good = [r for r in res if 45 <= r["duration"] <= 900 and r["url"] not in picked and r["url"] not in exclude
                and "/shorts/" not in r["url"]]
        picked += [r["url"] for r in good[:per]]
    if not picked:
        raise RuntimeError("ค้น YouTube ไม่เจอคลิปที่เหมาะ — ลองวางลิงก์เอง")
    return picked[:n_videos]


# ---------------- 🧠 จับคู่ด้วยการ์ดจอ (CLIP) — ดูทุกครึ่งวินาที · ตัดตรงรอยต่อซีน · ไม่ใช้ช่วงซ้ำ ----------------
FPS_SMART = 2.0
SUBS_PROMPTS = ("a video frame with subtitles or caption text", "a frame with a big logo or watermark text overlay",
                "a youtube end screen with a subscribe button", "a news anchor or person talking to the camera")
CLEAN_PROMPTS = ("a cinematic movie frame", "a scene from a film")


LOOK = """These are {n} numbered frames from ONE video (yellow numbers were added by us, ignore them).
"text": numbers of frames with text ADDED ON TOP of the picture by an editor: subtitles, captions, lyrics, credits, name labels, a title card, an end screen.
Text that belongs to the scene itself (signs, books, screens, clothes, sound-effect lettering in a cartoon) does NOT count, and white lines, eyes or hair are not text.
"logo": numbers of frames with a TV or channel logo / watermark in a corner.
Reply JSON only: {{"text": [1, 2], "logo": []}}"""
_LOOKED: dict = {}


def second_look(v: Path, files: list, times: list, t0: float, t1: float) -> tuple[list[tuple[float, bool]], float] | None:
    """👀 ก่อนทิ้งคลิปทั้งไฟล์เพราะ "มีซับ/โลโก้": ให้ AI ดูภาพจริงอีกรอบ (ตัวตรวจด้วยพิกเซลเข้าใจผิดกับการ์ตูน —
    เส้นขอบขาวดำ ฉากนิ่ง → เคยทิ้งรีบอร์นตอน 1 ที่ภาพสะอาดทั้งตอน) · ~5-15 วิ เฉพาะคลิปที่กำลังจะโดนทิ้ง
    → ([(เวลา, มีตัวหนังสือไหม)], สัดส่วนภาพที่มีโลโก้) · AI ใช้ไม่ได้ = None (ทิ้งแบบเดิม)"""
    key = (str(v), v.stat().st_size if Path(v).exists() else 0)
    if key in _LOOKED:
        return _LOOKED[key]
    use = [(t, f) for t, f in zip(times, files) if t0 <= t <= t1]
    n = min(len(use), 48 if t1 - t0 > 150 else 24)
    if n < 6:
        return None
    pick = [use[int((i + 0.5) * len(use) / n)] for i in range(n)]
    parts, pr, d = _sheets([{"code": str(i + 1), "img": f} for i, (_, f) in enumerate(pick)]), LOOK.format(n=n), None
    try:
        with P.gemini_deadline(40):
            d = P._parse_json(P._ask_gemini(pr, parts, lite_first=True))
    except Exception as e:
        print("👀 Gemini ดูซับในคลิปไม่ได้:", str(e)[:120])
        try:
            import eyes as EY
            if EY.ready():
                d = P._parse_json(EY.ask(pr, parts, timeout=75))
        except Exception as e2:
            print("👀 AI ในคอมดูซับในคลิปไม่ได้:", str(e2)[:120])
    if not isinstance(d, dict) or not isinstance(d.get("text"), list):
        return None

    def nums(x):
        out = set()
        for q in x or []:
            try:
                out.add(int(str(q).strip()))
            except ValueError:
                pass
        return out
    tx, lg = nums(d.get("text")), nums(d.get("logo"))
    r = [(t, i + 1 in tx) for i, (t, _) in enumerate(pick)], len(lg) / n
    _LOOKED[key] = r
    print(f"👀 ดูคลิป {Path(v).name} ซ้ำ {n} ภาพ: มีตัวหนังสือ {len(tx)} · มีโลโก้ {len(lg)}")
    return r


THIN_OVER, THIN_KEEP, THIN_SEG = 480.0, 420.0, 30.0   # คลิปยาวเกิน 8 นาที: ดู 7 นาทีที่กระจายทั้งเรื่อง (ท่อนละ 30 วิ) — เร็วขึ้น 3 เท่า ฉากให้เลือกยังเหลือเฟือ


def _frames_of(vi: int, v: Path, work: Path, thin: bool = False) -> list[dict]:
    from PIL import Image, ImageFilter
    out: list[dict] = []
    dur = P.probe(v)["duration"]
    if dur <= 0:
        return []
    d = work / f"sf_{vi}"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    P.run(["ffmpeg", "-y", "-v", "error", "-i", str(v), "-vf", f"fps={FPS_SMART},scale=320:-2", "-q:v", "6",
           str(d / "f_%05d.jpg")])
    t0, t1 = usable_span(dur)
    clean = False  # AI ยืนยันแล้วว่าไม่มีโลโก้มุมจอ
    files = sorted(d.glob("f_*.jpg"))
    T = [k / FPS_SMART for k in range(len(files))]  # เวลาจริงของแต่ละเฟรม
    if thin and dur > THIN_OVER:
        per = dur / (THIN_KEEP / THIN_SEG)
        keep = [k for k in range(len(files)) if T[k] % per < THIN_SEG]
        files, T = [files[k] for k in keep], [T[k] for k in keep]
    _SUBC.pop(str(v), None)
    _ANCH.pop(str(v), None)
    box, lab = (None, []) if LOOSE[0] else sub_crop(files)
    seen = None
    if box:  # ก่อนครอปทิ้ง 15-30% ของภาพ: มีซับจริงไหม (การ์ตูน/ฉากนิ่งหลอกตัวตรวจได้)
        seen = second_look(v, files, T, t0, t1)
        if seen and sum(s for _, s in seen[0]) <= 0.2 * len(seen[0]):
            box, lab = None, []
    _LABEL[str(v)] = [T[k] for k in lab]
    if box:  # ✂️ จากตรงนี้ไปทุกขั้นดูเฉพาะภาพที่ครอปแล้ว = ภาพที่จะขึ้นคลิปจริง
        _SUBC[str(v)] = box
        print(f"✂️ คลิป {v.name}: มีซับ/ป้ายฝัง → ครอปออก เหลือ {box[2] * 100:.0f}% ของภาพ")
        for f in files:
            try:
                with Image.open(f) as im:
                    w, h = im.size
                    im.crop((int(w * box[0]), int(h * box[1]), int(w * (box[0] + box[2])), int(h * (box[1] + box[2])))).resize((w, h)).save(f, quality=88)
            except Exception:
                continue
    mid = [f for f, t in zip(files, T) if t0 <= t <= t1]
    pers, pz = persist_scan(files, [t0 <= t <= t1 for t in T])
    if pz == 0.0 and LOOSE[0]:
        pz = 1.0
    if pz == 0.0:
        seen = seen or second_look(v, files, T, t0, t1)
        if seen and seen[1] <= 0.15:
            pz = 1.0
            clean = True
    if pz == 0.0:  # โลโก้ช่องอื่นใหญ่/ลึกเกินซูมตัด → ไม่ใช้คลิปนี้เลย
        print(f"🧹 คลิป {v.name}: มีโลโก้ช่องอื่นที่ตัดออกไม่ได้ — ข้ามคลิปนี้")
        _TEXTY[str(v)] = [0.0]
        return []
    _LOGO[str(v)] = 1.0 if clean else max(pz, logo_zoom(mid[:: max(1, len(mid) // 30)]))
    an = None if clean else corner_logo(mid[:: max(1, len(mid) // 80)])
    if an:
        _ANCH[str(v)] = an
        print(f"🧹 คลิป {v.name}: เจอโลโก้โปร่งแสงมุมจอ → ตัดเหลือ {an[2] * 100:.0f}% ของภาพ")
    elif _LOGO[str(v)] > 1.0:
        print(f"🧹 คลิป {v.name}: เจอโลโก้มุมจอ → ซูม {_LOGO[str(v)]:.2f} เท่าตัดออก")
    texty = _TEXTY[str(v)] = []
    prev = None
    for k, f in enumerate(files):
        t = T[k]
        if t > dur - 0.3:
            break
        try:
            with Image.open(f) as im:
                g = im.convert("L").resize((112, 63))
                tx = text_score(im) >= TEXT_T or (k < len(pers) and pers[k] >= PERSIST_T)
            lo, hi = g.getextrema()
            ga = np.asarray(g, np.float32)
            sharp = float(np.asarray(g.filter(ImageFilter.FIND_EDGES), np.float32).var())
        except Exception:
            continue
        mot = float(np.abs(ga - prev).mean()) if prev is not None else 0.0  # 🏃 ความเคลื่อนไหวจากเฟรมก่อน (ครึ่งวิ)
        prev = ga
        if tx:
            texty.append(t)
        out.append({"video": v, "vi": vi, "t": t, "img": f, "range": hi - lo, "sharp": sharp,
                    "texty": tx, "edge": not t0 <= t <= t1, "mot": mot})
    mine = [x for x in out if x["vi"] == vi]
    # ช่องว่างสั้นๆ ระหว่างเฟรมที่มีซับ (ตอนซับเปลี่ยนประโยค คะแนนตก) = ยังมีซับอยู่
    for a, b, c in zip(mine, mine[1:], mine[2:]):
        if a["texty"] and c["texty"] and not b["texty"]:
            b["texty"] = True
            texty.append(b["t"])
    if not box:
        _LABEL[str(v)] = sorted(set(_LABEL[str(v)]) | set(texty))
    body = [x for x in mine if not x["edge"]]
    if body and sum(x["texty"] for x in body) >= (0.6 if box else 0.35) * len(body) and not LOOSE[0]:
        seen = seen or second_look(v, files, T, t0, t1)
        if seen and sum(s for _, s in seen[0]) <= 0.3 * len(seen[0]):  # เข้าใจผิด: ใช้ผลที่ AI ดูแทน (ช่วงเพลงเปิด/เครดิตท้ายยังไม่ใช้)
            for x in mine:
                x["texty"] = min(seen[0], key=lambda s: abs(s[0] - x["t"]))[1]
            texty[:] = [x["t"] for x in mine if x["texty"]]
            print(f"👀 คลิป {v.name}: ไม่ใช่ซับ (เส้นการ์ตูน/ฉากนิ่ง) → ใช้คลิปนี้ได้")
    if body and sum(x["texty"] for x in body) >= (0.6 if box else 0.35) * len(body) and not LOOSE[0]:
        # 🧹 ซับฝังเกือบทั้งคลิป (ช่องรวมคลิป/รีโพสต์ใส่ซับ) → ช่วงที่ "ดูเหมือนไม่มีซับ" ก็มักมี แค่ตรวจไม่ติด → ไม่ใช้ทั้งคลิป
        print(f"🧹 คลิป {v.name}: มีซับฝัง {100 * sum(x['texty'] for x in body) // len(body)}% ของคลิป — ข้ามคลิปนี้")
        out = [x for x in out if x["vi"] != vi]
        _TEXTY[str(v)] = [0.0]
    else:
        texty.sort()
    return out


def _smart_frames(videos: list[Path], work: Path, progress=lambda p, m: None, thin: bool = False) -> list[dict]:
    """ทุกคลิป → เฟรมทุก 0.5 วิ (224px) + ความคมชัด/ความสว่าง · ดูพร้อมกันทีละ 3 คลิป"""
    from concurrent.futures import ThreadPoolExecutor
    done = [0]

    def one(a):
        try:
            return _frames_of(a[0], a[1], work, thin)
        except Exception as e:
            print(f"ดูคลิป {Path(a[1]).name} ไม่ได้:", str(e)[-150:])
            return []
        finally:
            done[0] += 1
            progress(100 * done[0] / max(1, len(videos)), f"ดูคลิปต้นฉบับ {done[0]}/{len(videos)} (ทุกครึ่งวินาที)")
    progress(0, f"ดูคลิปต้นฉบับ 0/{len(videos)} (ทุกครึ่งวินาที)")
    with ThreadPoolExecutor(3) as ex:
        return [x for r in ex.map(one, list(enumerate(videos))) for x in r]


def smart_match(queries: list[str], lens: list[float], videos: list[Path], work: Path,
                progress=lambda p, m: None, emb=None) -> dict[int, dict]:
    """ประโยค (index) → {"video", "start", "len", "score"}
    queries: คำค้นภาษาอังกฤษของแต่ละช็อต (จากช็อตลิสต์) · lens: ความยาวช็อต (วินาที)
    - ให้คะแนนทุกช่วงเวลา (เฉลี่ยทั้งช่วงช็อต ไม่ใช่เฟรมเดียว) · หักคะแนนช่วงมืด/เบลอ/มีซับหรือโลโก้ฝัง · ข้ามรอยต่อซีนน้อยที่สุด
    - ช็อตที่มั่นใจที่สุดได้เลือกก่อน · ช่วงที่ใช้แล้วห้ามใช้ซ้ำ · เริ่มตรงรอยต่อซีนถ้าอยู่ใกล้ (ภาพไม่เปลี่ยนกลางช็อต)
    emb: (text_emb, image_emb) สำหรับทดสอบ — ปกติใช้ smart.py"""
    import smart as SM
    te, ie = emb or (SM.text_emb, SM.image_emb)
    frames = _smart_frames(videos, work, lambda p, m: progress(p * 0.25, m))
    if not frames:
        raise NoCleanFootage("คลิปที่หาได้มีโลโก้ช่องอื่น/ซับฝังทั้งหมด — ไม่ใส่ฟุตเทจ (ใช้ภาพแทน)")
    E = ie([f["img"] for f in frames], lambda p, m: progress(25 + p * 0.5, m))
    idx = [i for i, q in enumerate(queries) if (q or "").strip()]
    Q = te([queries[i] for i in idx])
    pen_t = te(list(SUBS_PROMPTS)), te(list(CLEAN_PROMPTS))
    textish = (E @ pen_t[0].T).max(1) - (E @ pen_t[1].T).max(1)        # สูง = มีตัวหนังสือ/โลโก้ฝัง
    sharp = np.array([f["sharp"] for f in frames], np.float32)
    rng = np.array([f["range"] for f in frames], np.float32)
    bad = (rng < 30) | (sharp < np.percentile(sharp, 10))               # มืด/ขาวล้วน/เบลอสุด 10%
    S = Q @ E.T                                                         # (ประโยค, เฟรม)
    S = S - 0.6 * np.clip(textish, 0, None)[None, :]
    S[:, bad] -= 0.08
    junk = np.array([f.get("texty") or f.get("edge") for f in frames], bool)
    # 🗣 คนนั่งพูดหน้ากล้อง/สัมภาษณ์/หน้าจบช่อง: ภาพ "เหมือนคนพูด" มากกว่า "เหมือนเนื้อหาช็อตไหนเลย" → ห้ามใช้
    #    (เทียบกับคำค้นของคลิปเอง ไม่ใช่คำตายตัว → คลิปฟุตบอล/ข่าวที่บทพูดถึงคนก็ไม่โดนตัดผิด)
    #    วัดจากคลิปจริง: หน้าคนพูด -0.006..+0.052 · ภาพปกติ 90% ต่ำกว่า -0.044
    talk = (E @ te(list(TALK_PROMPTS)).T).max(1) - (Q @ E.T).max(0)
    talky = talk > TALK_T
    if talky.any() and not LOOSE[0]:
        print(f"🗣 ข้ามเฟรมคนพูดหน้ากล้อง/หน้าจบช่อง {int(talky.sum())} เฟรม")
        junk |= talky
    S[:, junk] -= 0.05 if LOOSE[0] else 1.0                             # 🧹 ซับฝัง/อินโทร/หน้าจบช่อง = ห้ามใช้ (โหมดไม่ซีเรียส: แค่เลือกทีหลัง)
    # รอยต่อซีน: เฟรมติดกันต่างกันมาก (ในคลิปเดียวกัน)
    cut = np.zeros(len(frames), bool)
    for k in range(1, len(frames)):
        if frames[k]["vi"] != frames[k - 1]["vi"] or float(E[k] @ E[k - 1]) < 0.80:
            cut[k] = True
    cut[0] = True
    # 🏃 ช่วงที่มีแอ็กชันได้คะแนนเพิ่มนิดหน่อย (ช่วงนิ่งๆ/กล้องค้างโดนหักนิดหน่อย) — ความตรงบทยังสำคัญที่สุด
    mot = np.array([f.get("mot", 0.0) for f in frames], np.float32)
    vids_ = np.array([f["vi"] for f in frames])
    motn = np.zeros(len(frames), np.float32)
    for vi_ in set(vids_.tolist()):
        mk = (vids_ == vi_) & ~cut  # รอยต่อซีน = ภาพเปลี่ยนทั้งจอ ไม่ใช่แอ็กชัน
        if mk.sum() >= 4:
            med = float(np.median(mot[mk]))
            iqr = float(np.subtract(*np.percentile(mot[mk], [75, 25]))) or 1.0
            motn[vids_ == vi_] = np.clip((mot[vids_ == vi_] - med) / iqr, -1.0, 1.5)
    motn[cut] = 0.0
    cm = np.concatenate([[0.0], np.cumsum(motn)])
    progress(80, "เลือกช่วงที่ตรงบทที่สุดของแต่ละช็อต")
    vids_of = np.array([f["vi"] for f in frames])
    cj = np.concatenate([[0], np.cumsum(junk.astype(int))])
    cands = []  # (คะแนนมั่นใจ, ประโยค, เฟรมเริ่ม, จำนวนเฟรม)
    for r, i in enumerate(idx):
        n = max(2, int(round(min(15.0, max(1.5, lens[i])) * FPS_SMART)))
        s = S[r]
        cs = np.concatenate([[0.0], np.cumsum(s)])
        cc = np.concatenate([[0], np.cumsum(cut.astype(int))])
        best = []
        for st in range(0, len(frames) - 1):
            en = min(len(frames), st + n)
            if vids_of[en - 1] != vids_of[st]:
                continue
            if cj[en] - cj[st] and not LOOSE[0]:  # ช่วงที่มีซับฝัง/หน้าจบ = ห้ามใช้ และไม่เอามาคิดสถิติ (เดิมคะแนน -1 ทำให้ z ต่ำจนไม่ผ่านสักช็อต)
                continue
            mean = (cs[en] - cs[st]) / (en - st)
            ncut = cc[en] - cc[st + 1]                                  # รอยต่อซีนกลางช่วง
            act = (cm[en] - cm[st]) / (en - st)
            best.append((mean - 0.015 * ncut - (0.01 if en - st < n else 0) + 0.012 * act, st, en - st))
        if not best:
            continue
        sc = np.array([b[0] for b in best])
        z = (sc.max() - sc.mean()) / max(1e-4, sc.std())
        for b in sorted(best, reverse=True)[:12]:
            cands.append((float(b[0]) + 0.01 * z, i, b[1], b[2], float(z), float(b[0])))
    if not emb and cands:  # 👁 ช่วงที่เข้ารอบ → ให้ SigLIP2 (แม่นกว่า) ดูซ้ำภาพกลางช่วง แล้วเฉลี่ยคะแนน (~1 วิ ต่อ 60 ภาพ · ไม่เกิน 900 ภาพ)
        try:
            top = sorted(cands, reverse=True)[:900]
            mids = sorted({c[2] + c[3] // 2 for c in top})
            E2 = SM.eye_image([frames[k]["img"] for k in mids])
            Q2 = SM.eye_text([queries[i] for i in idx])
            if E2.shape[1] == Q2.shape[1]:
                S2, at, row = Q2 @ E2.T, {k: n for n, k in enumerate(mids)}, {i: r for r, i in enumerate(idx)}
                cands = [(c[0] - c[5] + v, *c[1:5], v) for c in top
                         for v in [0.5 * c[5] + 0.5 * float(S2[row[c[1]], at[c[2] + c[3] // 2]])]]
        except Exception as e:
            print("👁 ดูช่วงคลิปซ้ำไม่ได้ (ใช้คะแนนเดิม):", str(e)[-120:])
    cands.sort(reverse=True)
    used = np.zeros(len(frames), bool)
    res: dict[int, dict] = {}
    for conf, i, st, n, z, raw in cands:
        if i in res or used[st:st + n].any():
            continue
        if raw < 0.20 or z < 1.2:   # ไม่มั่นใจ → ไม่ใส่ (ช็อตนั้นใช้ภาพก่อนหน้า/หาภาพอื่นแทน)
            continue
        # เริ่มตรงรอยต่อซีนถ้าอยู่ไม่เกิน 1 วิก่อนหน้า (ภาพไม่ตัดกลางท่า)
        for b in range(st, max(-1, st - 3), -1):
            if cut[b] and vids_of[b] == vids_of[st] and not used[b:st + 1].any():
                st = b
                break
        used[max(0, st - 1):st + n + 1] = True                          # กันช่วงซ้ำ (+เผื่อขอบ)
        f = frames[st]
        res[i] = {"video": f["video"], "start": f["t"], "len": n / FPS_SMART, "score": round(raw, 3),
                  "code": f"{chr(65 + f['vi'])}{st}"}
    progress(100, f"จับคู่ได้ {len(res)}/{len(idx)} ช็อต")
    return res


def scene_pool(videos: list[Path], work: Path, n: int = 72, progress=lambda p, m: None) -> list[dict]:
    """ทุกคลิป → ฉากที่สะอาด (ไม่มีซับฝัง/โลโก้/หัวท้ายช่อง/มืด/เบลอ) กระจายทั่วเรื่อง → [{video, start, len, img}] ให้ Gemini เลือก"""
    fr = _smart_frames(videos, work, progress, thin=True)
    if not fr:
        return []
    sharp = np.array([f["sharp"] for f in fr], np.float32)
    lo = float(np.percentile(sharp, 10))
    runs: list[list[dict]] = []
    for vi in sorted({f["vi"] for f in fr}):
        mine = [f for f in fr if f["vi"] == vi]
        lim = max(18.0, float(np.percentile([f["mot"] for f in mine], 88)))
        cur: list[dict] = []
        for f in mine:
            ok = not (f["texty"] or f["edge"] or f["range"] < 30 or f["sharp"] < lo)
            if cur and (not ok or f["mot"] > lim or f["t"] - cur[-1]["t"] > 0.75 or f["t"] - cur[0]["t"] >= 8):
                runs.append(cur)
                cur = []
            if ok:
                cur.append(f)
        if cur:
            runs.append(cur)
    out = [{"video": r[0]["video"], "start": r[0]["t"] + 0.1, "len": r[-1]["t"] - r[0]["t"] + 0.4, "img": r[len(r) // 2]["img"]}
           for r in runs if len(r) >= 4]
    if len(out) > n:  # กระจายเท่าๆ กันทั้งเรื่อง ช่วงใกล้กันเอาฉากที่ยาวกว่า · แบ่งโควตาตามคลิป (คลิปยาวไม่กินที่คลิปสั้นที่ตรงเรื่อง)
        per: dict = {}
        for s in out:
            per.setdefault(str(s["video"]), []).append(s)
        out, left = [], n
        for j, g in enumerate(sorted(per.values(), key=len)):
            m = min(len(g), max(1, left // (len(per) - j)))
            left -= m
            k = len(g) / m
            out += [max(g[int(i * k):max(int(i * k) + 1, int((i + 1) * k))], key=lambda s: min(s["len"], 5)) for i in range(m)]
        order = {str(v): i for i, v in enumerate(videos)}
        out.sort(key=lambda s: (order.get(str(s["video"]), 99), s["start"]))
    return out


def cut_at(video: Path, start: float, length: float, out: Path) -> Path:
    """ตัดคลิปตรงจุดเริ่มที่เลือก (ยาวได้ถึง 15 วิ — ไม่ต้องวนซ้ำภาพ) ไม่มีเสียง + ภาพตัวอย่าง .png"""
    dur = P.probe(video)["duration"]
    length = max(1.5, min(length, 15.0, dur))
    s = max(0.0, min(start, dur - length))
    ok = _clean_len(video, s, length)
    if ok < 1.5:
        raise RuntimeError("ช่วงนี้มีซับ/ตัวหนังสือฝังหรือเป็นหน้าจบช่อง")
    length = ok
    P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.2f}", "-i", str(video), "-t", f"{length:.2f}", "-an",
           "-vf", _crop_vf(video) + "scale='min(1280,iw)':-2,fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           str(out)])
    _trim_bars(out)
    P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{min(1.0, length / 2):.2f}", "-i", str(out), "-frames:v", "1",
           "-vf", "scale=640:-2", str(out.with_suffix(".png"))])
    _note(out, video, s, length)
    return out


# ---------------- 🧽 เบลอซับที่ฝังในคลิปต้นฉบับ (โหมดสรุปคลิป: ซับอังกฤษเดิมซ้อนกับซับไทยของเรา) ----------------
def caption_band(video: Path, dur: float, step: float = 0.5) -> tuple[float, float, list[tuple[float, float]]] | None:
    """หาแถบที่มีซับฝัง (สัดส่วนความสูง y0-y1) + ช่วงเวลาที่มีซับ · ไม่เจอ = None
    สุ่มภาพทุก 0.5 วิ (ไม่เกิน 360 ภาพ) ขนาดเล็ก 240px — คลิป 1 นาที ~2 วิ"""
    import subprocess
    step = max(step, dur / 360) if dur else step
    W = 240
    try:
        p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={1 / step:.4f},scale={W}:-2,format=gray",
                            "-f", "rawvideo", "-"], capture_output=True, timeout=60)
        pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                             "-of", "csv=p=0", str(video)], capture_output=True, text=True, timeout=15)
        w0, h0 = [int(x) for x in pr.stdout.strip().split(",")[:2]]
    except Exception as e:
        print("หาซับฝังไม่ได้:", str(e)[:100])
        return None
    H = int(round(h0 * W / w0 / 2)) * 2
    n = len(p.stdout) // (W * H)
    if n < 4:
        return None
    from PIL import Image, ImageFilter
    _MinF = ImageFilter.MinFilter
    fr = np.frombuffer(p.stdout[:n * W * H], np.uint8).reshape(n, H, W)
    bh = max(3, int(H * 0.07))
    cen, texty, tops, bots = [], [], [], []
    for k in range(n):
        a_ = fr[k].astype(np.int16)
        mn = np.asarray(Image.fromarray(fr[k]).filter(_MinF(5)), np.int16)
        m = (a_ > 200) & (a_ - mn > 110)  # ตัวหนังสือขาวขอบเข้ม (แบบเดียวกับ text_score — เข้มกว่า _stroke_mask กันขอบฉากธรรมดา)
        tr = (m[:, 1:] & ~m[:, :-1]).sum(1).astype(np.float32)
        band = np.convolve(tr, np.ones(bh), "valid") / bh
        c = int(np.argmax(band))
        hit = band[c] >= 5.0  # 240px (เกณฑ์ภาพ 320px = 10 · ซับเล็กแบบ TikTok ได้ราว 6-12)
        texty.append(c if hit else None)
        if hit:
            win = tr[c:c + bh]
            on = np.where(win >= 0.4 * win.max())[0]
            # ขยายขึ้น/ลงตามแถวที่ยังมีเส้นตัวอักษรหนาแน่น (ซับ 2 บรรทัด)
            t0, t1 = c + int(on[0]), c + int(on[-1])
            while t0 > 0 and tr[t0 - 1] >= 0.4 * win.max():
                t0 -= 1
            while t1 < H - 1 and tr[t1 + 1] >= 0.4 * win.max():
                t1 += 1
            cen.append(c + bh / 2)
            tops.append(t0)
            bots.append(t1)
    if len(cen) < max(3, 0.15 * n):
        return None  # มีตัวหนังสือแค่ไม่กี่ภาพ = ไม่ใช่ซับ (ป้าย/ฉากหลัง)
    # ตำแหน่งที่ตัวหนังสือโผล่บ่อยที่สุด (ซับอยู่ที่เดิม) ต้องเป็นอย่างน้อย 30% ของภาพที่มีตัวหนังสือ
    cen_a = np.array(cen)
    bins = np.arange(0, H + 1, max(2, int(H * 0.04)))
    hist, _ = np.histogram(cen_a, bins)
    j = int(np.argmax(np.convolve(hist, [1, 1, 1], "same")))
    mid = (bins[j] + bins[j + 1]) / 2
    near = np.abs(cen_a - mid) <= H * 0.08
    if near.sum() < max(3, 0.3 * len(cen)):
        return None
    tp, bt = np.array(tops)[near], np.array(bots)[near]
    y0 = max(0.0, float(np.percentile(tp, 10)) / H - 0.02)
    y1 = min(1.0, float(np.percentile(bt, 90) + 1) / H + 0.02)
    if y1 - y0 > 0.4:
        return None  # ตัวหนังสือกระจายทั้งจอ (ฉากป้าย/เอกสาร) — ไม่เบลอ จะเสียภาพ
    keep = [(c is not None and abs(c + bh / 2 - mid) <= H * 0.08) for c in texty]
    spans: list[list[float]] = []
    for k, t in enumerate(keep):
        if t:
            s, e = k * step - step, k * step + step * 1.5
            if spans and s <= spans[-1][1]:
                spans[-1][1] = e
            else:
                spans.append([max(0.0, s), e])
    return y0, y1, [(s, e) for s, e in spans]


def blur_captions(video: Path, out: Path, dur: float, cb: tuple | None = None) -> Path | None:
    """เบลอแถบซับฝังเฉพาะช่วงที่มีซับ · คืนไฟล์ใหม่ หรือ None (ไม่มีซับ/ทำไม่ได้ → ใช้ต้นฉบับ) · เพดาน 3 นาที"""
    import pipeline as P
    cb = cb or caption_band(video, dur)
    if not cb:
        return None
    y0, y1, spans = cb
    glue: list[list[float]] = []  # ซับหายแป๊บเดียวระหว่างประโยค = ช่วงเดียวกัน (ไม่กะพริบ) · ช่วงที่ไม่มีซับจริงๆ ไม่เบลอ ภาพไม่เสีย
    for s, e in spans:
        if glue and s - glue[-1][1] <= 2.5:
            glue[-1][1] = max(e, glue[-1][1])
        else:
            glue.append([s, e])
    spans = [(s, e) for s, e in glue]
    whole = sum(e - s for s, e in spans) >= 0.35 * dur or len(spans) > 40  # ตัวจับซับบางๆ พลาดบางประโยค → มีซับเกินหนึ่งในสาม = เบลอตลอด (กันซับซ้อน)
    en = "" if whole else ":enable='" + "+".join(f"between(t,{s:.2f},{e:.2f})" for s, e in spans) + "'"
    i0 = P.probe(video)
    W, H = int(i0["width"]) // 2 * 2, int(i0["height"]) // 2 * 2
    top, bh = int(H * y0) // 2 * 2, max(8, int(H * (y1 - y0)) // 2 * 2)
    bh = min(bh, H - top)  # ย่อเล็กแล้วขยาย = เบลอ (ตัวเลขตายตัว — boxblur เดิมล้มกับคลิปบางขนาดบนคอมบอส → ซับอังกฤษซ้อนซับไทย)
    fc = (f"[0:v]split[a][b];[b]crop={W}:{bh}:0:{top},scale={max(4, W // 40)}:{max(2, bh // 40)}:flags=area,scale={W}:{bh}:flags=bicubic,"
          f"drawbox=c=black@0.15:t=fill[bl];[a][bl]overlay=0:{top}{en}[v]")
    try:
        P.run(["ffmpeg", "-y", "-hide_banner", "-i", str(video), "-filter_complex", fc, "-map", "[v]", "-map", "0:a?",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-c:a", "copy", str(out)], timeout=180)
        print(f"🧽 เบลอซับฝังในคลิปต้นฉบับ: แถบ {y0 * 100:.0f}-{y1 * 100:.0f}% ของความสูง · "
              + ("ทั้งคลิป" if whole else f"{len(spans)} ช่วง"))
        return out
    except Exception as e:
        print("เบลอซับฝังไม่ได้ (ใช้คลิปเดิม):", str(e)[:500])
        out.unlink(missing_ok=True)
        return None
