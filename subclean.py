"""🧽 ลบซับที่ฝังในคลิปต้นฉบับ แล้วให้ AI เติมภาพตรงนั้น (แทนแถบเบลอ) — ในเครื่องบอส ฟรี
หาตำแหน่งตัวหนังสือด้วย PP-OCRv4 (Apache-2.0) → เติมพื้นหลังด้วย LaMa (Apache-2.0, github.com/advimman/lama)
ลบเฉพาะแถบซับที่ footage.caption_band หาเจอ และเฉพาะช่วงที่ขึ้นจอจริง · ไม่ยุ่งโลโก้/ลายน้ำ/ชื่อเจ้าของคลิป
ช้าเกินเพดาน/พัง/ยังไม่ได้โหลดตัวเสริม = กลับไปเบลอแบบเดิม"""
from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image

CAP = 75.0          # เพดานเวลาต่อคลิป (วิ)
W_MAX = 960         # ความกว้างที่ LaMa ทำงาน (ภาพใหญ่กว่านี้ย่อลง เติมเฉพาะตรงซับ ที่เหลือคมเท่าเดิม)
CHUNK = 48          # อ่านทีละกี่เฟรม
_m: dict = {}
_lock = threading.Lock()


def files() -> tuple[Path, Path]:
    import pipeline as P
    return Path(P.AI_DIR) / "big-lama.pt", Path(P.AI_DIR) / "ppocr_det.onnx"


def ready() -> bool:
    import aitools as AT
    import smart as SM
    return AT.have("subclean") and SM.status()["ready"]


def _load():
    import torch
    import onnxruntime as ort
    import smart as SM
    with _lock:
        if not _m:
            a, b = files()
            _m["lama"] = torch.jit.load(str(a), map_location=SM._dev()).eval()
            o = ort.SessionOptions()
            o.intra_op_num_threads = max(2, min(8, (os.cpu_count() or 4) // 2))
            _m["det"] = ort.InferenceSession(str(b), o, providers=["CPUExecutionProvider"])
            _m["rec"] = ort.InferenceSession(str(b.with_name("ppocr_rec.onnx")), o, providers=["CPUExecutionProvider"])
        return _m["lama"], _m["det"]


def free() -> None:
    _m.clear()
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass


def text_boxes(img: np.ndarray, det) -> list[tuple[int, int, int, int]]:
    """กล่องตัวหนังสือในภาพ (x0, y0, x1, y1) — กล่องแน่นพอดีแกนตัวอักษร ยังไม่ขยาย"""
    H, W = img.shape[:2]
    w = 640
    h = max(32, round(H * w / W / 32) * 32)
    x = np.asarray(Image.fromarray(img).resize((w, h), Image.BILINEAR), np.float32)[..., ::-1] / 255
    x = ((x - np.array([.485, .456, .406], np.float32)) / np.array([.229, .224, .225], np.float32)).transpose(2, 0, 1)[None]
    p = det.run(None, {det.get_inputs()[0].name: x.astype(np.float32)})[0][0, 0] > 0.3
    bx = [b for b in _blobs(p) if b[3] - b[1] >= 4 and b[2] - b[0] >= 6]
    bx.sort()
    out: list[list[int]] = []
    for b in bx:  # คำที่อยู่บรรทัดเดียวกันติดกัน = กล่องเดียว
        for o in out:
            ho, hb = o[3] - o[1], b[3] - b[1]
            if abs((o[1] + o[3]) - (b[1] + b[3])) < 0.8 * min(ho, hb) and b[0] - o[2] < 2.2 * max(ho, hb) and max(ho, hb) < 1.8 * min(ho, hb):
                o[0], o[1], o[2], o[3] = min(o[0], b[0]), min(o[1], b[1]), max(o[2], b[2]), max(o[3], b[3])
                break
        else:
            out.append(list(b))
    return [(int(a * W / w), int(b * H / h), int(c * W / w), int(d * H / h)) for a, b, c, d in out]


def _blobs(p: np.ndarray) -> list[tuple[int, int, int, int]]:
    """กลุ่มจุดที่ติดกัน → กรอบของแต่ละกลุ่ม (ไม่ต้องใช้ OpenCV)"""
    box: list[list[int]] = []
    up: list[int] = []

    def root(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    prev: list[tuple[int, int, int]] = []
    for y in range(p.shape[0]):
        d = np.flatnonzero(np.diff(np.concatenate(([0], p[y].astype(np.int8), [0]))))
        cur = []
        for a, b in zip(d[::2].tolist(), d[1::2].tolist()):
            me = -1
            for pa, pb, k in prev:
                if pa < b and a < pb:
                    r = root(k)
                    if me < 0:
                        me = r
                    elif r != me:
                        up[r] = me
                        A, B = box[me], box[r]
                        box[me] = [min(A[0], B[0]), min(A[1], B[1]), max(A[2], B[2]), max(A[3], B[3])]
            if me < 0:
                me = len(up)
                up.append(me)
                box.append([a, y, b, y + 1])
            else:
                A = box[me]
                box[me] = [min(A[0], a), A[1], max(A[2], b), y + 1]
            cur.append((a, b, me))
        prev = cur
    return [tuple(box[i]) for i in range(len(up)) if up[i] == i]


def _mid(b: tuple, W: int) -> bool:
    return abs((b[0] + b[2]) / 2 - W / 2) < 0.14 * W or b[2] - b[0] > 0.45 * W


def tone(f: np.ndarray, b: tuple) -> tuple[float, float]:
    """ความมืดสุด/สว่างสุดในกล่องตัวหนังสือ (ซับขาวขอบดำ ต่างจากฉลากสินค้า) ไม่สนสีของคำเน้น"""
    q = f[b[1]:b[3], b[0]:b[2]].max(2)
    return (float(np.percentile(q, 8)), float(np.percentile(q, 92))) if q.size else (0.0, 0.0)


def readable(f: np.ndarray, b: tuple) -> float:
    """อ่านออกเป็นตัวหนังสือแค่ไหน 0-1 (สร้อยคอ/ลายผ้าที่หน้าตาคล้ายตัวหนังสือจะได้ต่ำ)"""
    rec = _m.get("rec")
    if rec is None:
        return 1.0
    h = b[3] - b[1]
    q = Image.fromarray(f[max(0, b[1] - int(0.35 * h) - 1):b[3] + int(0.35 * h) + 1, max(0, b[0] - int(0.4 * h)):b[2] + int(0.4 * h)])
    w = min(640, max(48, round(48 * q.width / q.height)))
    x = np.asarray(q.resize((w, 48), Image.BILINEAR), np.float32)[..., ::-1] / 127.5 - 1
    p = rec.run(None, {rec.get_inputs()[0].name: x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0]
    on = p.argmax(1) > 0
    return float(p.max(1)[on].mean()) if on.any() else 0.0


def _same_tone(t: tuple, st: dict) -> bool:
    return abs(t[0] - st["tone"][0]) <= st["tol"][0] and abs(t[1] - st["tone"][1]) <= st["tol"][1]


def style(imgs: list[np.ndarray], det, zone: tuple = (0.0, 1.0), on: list | None = None) -> dict | None:
    """ดูตัวอย่างทั้งคลิปก่อน: ซับสูงเท่าไร อยู่บรรทัดไหนบ้าง สีแบบไหน มีแผ่นพื้นหลังไหม → ฉลาก/ป้ายในภาพจะได้ไม่โดนลบ
    zone = แถบที่ footage.caption_band บอกว่าเป็นซับ (บรรทัดหลักต้องอยู่ในนี้ — ชื่อเจ้าของภาพ/เครดิตมุมจอไม่เกี่ยว) · on = ภาพไหนอยู่ในช่วงที่มีซับ"""
    H, W = imgs[0].shape[:2]
    bs = [[b for b in text_boxes(f, det) if _mid(b, W)] for f in imgs]
    allb = [(b, k) for k, r in enumerate(bs) for b in r]
    if not allb:
        return None
    # บรรทัดที่เจอบ่อยที่สุด (ซับอยู่ที่เดิม ของในภาพย้ายที่)
    cy = np.array([(b[1] + b[3]) / 2 for b, _ in allb])
    hh = np.array([b[3] - b[1] for b, _ in allb], float)
    can = (cy > (zone[0] - 0.02) * H) & (cy < (zone[1] + 0.02) * H) & np.array([on is None or on[k] for _, k in allb])
    if not can.any():
        return None
    rd = np.array([readable(imgs[f], b) if c else 0.0 for (b, f), c in zip(allb, can)])
    read = int((rd > 0.88).sum()) >= 3  # ภาษาที่ตัวอ่านรู้จัก (อังกฤษ/จีน/ญี่ปุ่น) → ใช้ "อ่านออกไหม" กรองได้
    if read:
        can &= rd > 0.7
    vote = [(int(((np.abs(cy - c) < 0.5 * h) & (np.abs(hh - h) < 0.35 * h) & can).sum()), k) for k, (c, h) in enumerate(zip(cy, hh)) if can[k]]
    k = max(vote)[1]
    main = (np.abs(hh - hh[k]) < 0.35 * hh[k]) & (np.abs(cy - cy[k]) < 0.5 * hh[k]) & can
    h = float(np.median(hh[main]))
    tn = np.array([tone(imgs[f], b) for b, f in allb])
    mid = np.median(tn[main], 0)
    tol = np.clip(3.0 * np.median(np.abs(tn[main] - mid), 0), 60, 140)
    st = {"read": read, "h": h, "tone": (float(mid[0]), float(mid[1])), "tol": (float(tol[0]), float(tol[1]))}
    lines = [float(cy[k])]
    # 📍 ซับย้ายไปบรรทัดอื่นบางช่วง: ตัวเท่ากัน สีเดียวกัน อยู่กลางจอพอดี เจออย่างน้อย 2 ครั้งที่ความสูงเดิม
    xc = np.array([(b[0] + b[2]) / 2 for b, _ in allb])
    ok = (np.abs(hh - h) < 0.35 * h) & (np.abs(xc - W / 2) < 0.04 * W) & np.array([_same_tone(t, st) for t in tn])
    wd = np.array([b[2] - b[0] for b, _ in allb], float)
    for q in np.argsort(-np.array([((np.abs(cy - c) < 0.35 * h) & ok).sum() for c in cy])):
        g = (np.abs(cy - cy[q]) < 0.35 * h) & ok
        if ok[q] and g.sum() >= 2 and np.ptp(wd[g]) > 0.6 * h and min(abs(cy[q] - c) for c in lines) > 2.0 * h and len(lines) < 4 \
                and (not read or np.mean([readable(imgs[allb[m][1]], allb[m][0]) > 0.7 for m in np.flatnonzero(g)]) > 0.6):
            lines.append(float(cy[q]))  # คำเปลี่ยนไปเรื่อยๆ = ซับ · ข้อความเดิมค้างไว้ = เครดิต/ชื่อช่อง ไม่แตะ
    st["lines"] = lines
    ring = []
    row = [(b, f) for (b, f), t in zip(allb, tn) if caption_ok(b, W, st) and _same_tone(t, st)]
    for b, f in row:
        if (on is None or on[f]) and b[2] - b[0] > 3 * h:
            two = []
            for y0, y1 in ((b[1] - 0.75 * h, b[1] - 0.45 * h), (b[3] + 0.45 * h, b[3] + 0.75 * h)):
                q = imgs[f][max(0, int(y0)):max(1, int(y1)), b[0]:b[2]].reshape(-1, 3)
                if q.size > 60:
                    two.append((float(q.std(0).mean()), q.mean(0)))
            if two:
                ring.append(min(two, key=lambda r: r[0]))  # ด้านที่เรียบกว่า (อีกด้านอาจเป็นช่องว่างระหว่างสองบรรทัด)
    pill = False
    if len(ring) >= 3:  # รอบตัวหนังสือสีเรียบเหมือนกันแทบทุกครั้ง = มีแผ่นพื้นหลัง
        col = np.array([r[1] for r in ring])
        same = (np.array([r[0] for r in ring]) < 14) & (np.abs(col - np.median(col, 0)).max(1) < 22)
        pill = same.mean() > 0.6
    st["pill"] = bool(pill)
    st["y"] = (min([b[1] for b, _ in row] + [c - h / 2 for c in lines]), max([b[3] for b, _ in row] + [c + h / 2 for c in lines]))
    return st


def caption_ok(b: tuple, W: int, st: dict) -> bool:
    h, c = st["h"], (b[1] + b[3]) / 2
    if not (_mid(b, W) and 0.55 * h <= b[3] - b[1] <= 1.7 * h):
        return False
    return any(abs(c - y) < (5.2 if k == 0 else 1.0) * h for k, y in enumerate(st["lines"]))


def near_lines(img: np.ndarray, det, st: dict) -> list[tuple]:
    """หาตัวหนังสือเฉพาะแถบรอบบรรทัดซับ (เร็วกว่าดูทั้งภาพหลายเท่า)"""
    H, h = img.shape[0], st["h"]
    seg: list[list[int]] = []
    for a, b in sorted((c - (6.2 if k == 0 else 2.2) * h, c + (6.2 if k == 0 else 2.2) * h) for k, c in enumerate(st["lines"])):
        a, b = int(max(0, a)), int(min(H, b))
        if seg and a <= seg[-1][1]:
            seg[-1][1] = max(seg[-1][1], b)
        elif b - a > h:
            seg.append([a, b])
    out, y = [], 0
    if not seg:
        return out
    bx = text_boxes(np.concatenate([img[a:b] for a, b in seg]), det)
    for a, b in seg:
        out += [(x0, y0 - y + a, x1, min(y1 - y + a, b)) for x0, y0, x1, y1 in bx if y <= (y0 + y1) / 2 < y + b - a]
        y += b - a
    return [(x0, max(0, y0), x1, y1) for x0, y0, x1, y1 in out if y1 > max(0, y0)]


def caption_only(img: np.ndarray, row: list[tuple], W: int, st: dict, sure: bool = True) -> list[tuple]:
    """กล่องไหนเป็นซับ (sure=False: ช่วงที่ตัวหาแถบซับบอกว่าไม่มีซับ → ต้องเหมือนซับจริงๆ ถึงนับ)"""
    h = st["h"]
    got = [b for b in row if caption_ok(b, W, st) and _same_tone(tone(img, b), st)]
    if st.get("read"):
        def spot(b):  # คำสั้นมาก (it, a) อ่านได้คะแนนต่ำ แต่ตรงบรรทัดซับเป๊ะและอยู่กลางจอพอดี
            return abs(b[0] + b[2] - W) < 0.04 * W and min(abs((b[1] + b[3]) / 2 - y) for y in st["lines"]) < 0.35 * h and 0.75 * h < b[3] - b[1] < 1.25 * h
        return [b for b in got if (r := readable(img, b)) > 0.62 or (r > 0.3 and spot(b))]
    return [b for b in got if (sure or (b[2] - b[0] > 1.6 * h and 0.7 * h < b[3] - b[1] < 1.65 * h and abs(b[0] + b[2] - W) < 0.08 * W))]


def fade(rows: list, raws: list, tiny: list, before: tuple, after: tuple, W: int, st: dict) -> tuple[list, tuple]:
    """ซับค่อยๆ จางเข้า/ออก: สีเพี้ยนไปแต่อยู่ที่เดิม → นับเป็นซับต่อ และลบเผื่ออีก 1-2 ช่วงตรวจ (ถ้าฉากยังไม่ตัด)
    before/after = (กล่องซับ, ภาพย่อ) ของจุดตรวจสุดท้ายในชุดก่อน / จุดแรกในชุดถัดไป"""
    def like(b, c):
        return max(abs(x - y) for x, y in zip(b, c)) < 0.035 * W

    def same(a, b):
        return a is not None and b is not None and float(np.percentile(np.abs(a - b).mean(-1), 35)) < 10  # ดูส่วนที่ซับไม่ได้บัง
    R = [list(before[0])] + [list(r) for r in rows] + [list(after[0])]
    t = [before[1]] + tiny + [after[1]]
    n = len(rows)
    for ks, step in ((range(1, n + 1), -1), (range(n, 0, -1), 1)):
        for k in ks:
            R[k] += [b for b in raws[k - 1] if b not in R[k] and caption_ok(b, W, st) and any(like(b, c) for c in R[k + step])]
    last = R[n]
    for turn in range(2 if st["pill"] else 1):  # แผ่นพื้นหลังจางช้ากว่าตัวหนังสือ → เผื่อ 2 ช่วง
        out = [list(r) for r in R]
        for k in range(1, n + 1):
            if R[k] and not st["pill"]:
                continue
            for m in (k - 1, k + 1):
                if R[m] and same(t[m], t[k]):
                    out[k] += [b for b in R[m] if not any(like(b, c) for c in out[k])]
                    if not st["pill"]:
                        break
        R = out
        if not turn:
            last = R[n]
    return R[1:n + 1], (last, t[n])


def steady(rows: list[list[tuple]], W: int) -> list[list[tuple]]:
    """ซับประโยคเดียวกันที่ค้างอยู่ → ใช้กล่องเดียวกันตลอด (กล่องไม่สั่น ภาพที่เติมไม่กระพริบ)"""
    out: list[list[tuple]] = []
    grp: list[int] = []
    for r in rows:
        r = sorted(r, key=lambda b: (b[1], b[0]))
        if grp and r and len(r) == len(out[grp[0]]) and all(max(abs(x - y) for x, y in zip(b, c)) < 0.035 * W for b, c in zip(r, out[grp[-1]])):
            grp.append(len(out))
            u = [(min(b[0], c[0]), min(b[1], c[1]), max(b[2], c[2]), max(b[3], c[3])) for b, c in zip(r, out[grp[0]])]
            out.append(u)
            for k in grp:
                out[k] = u
        else:
            grp = [len(out)]
            out.append(r)
    return out


def to_mask(boxes: list[tuple], H: int, W: int, pill: bool) -> np.ndarray:
    m = np.zeros((H, W), bool)
    for x0, y0, x1, y1 in boxes:
        h = y1 - y0
        dy, dx = (int(h * 1.75) + 5, int(h * 2.5) + 6) if pill else (int(h * 0.75) + 3, int(h * 0.95) + 4)  # แผ่นพื้นหลังทรงแคปซูล / แค่ขอบดำกับเงา
        m[max(0, y0 - dy):y1 + dy, max(0, x0 - dx):x1 + dx] = True
    return m


WIDE = [0]  # ความกว้างที่ให้ AI เติมในงานนี้ (0 = W_MAX) · คลิปยาวใช้ภาพเล็กลง ไม่งั้นเกินเพดานเวลา


def paint(imgs: list[np.ndarray], masks: list[np.ndarray]) -> list[np.ndarray]:
    """เติมภาพตรง mask (ทุกภาพขนาดเท่ากัน)"""
    import torch
    lama, _ = _load()
    dev = next(lama.parameters()).device
    H, W = imgs[0].shape[:2]
    k = min(1.0, (WIDE[0] or W_MAX) / W)
    w, h = max(64, int(W * k) // 8 * 8), max(64, int(H * k) // 8 * 8)
    out = []
    step = 6 if dev.type == "cuda" else 1
    for i in range(0, len(imgs), step):
        x = np.stack([np.asarray(Image.fromarray(a).resize((w, h), Image.BILINEAR)) for a in imgs[i:i + step]])
        m = np.stack([np.asarray(Image.fromarray(a).resize((w, h), Image.NEAREST)) for a in masks[i:i + step]])
        with torch.inference_mode(), torch.jit.optimized_execution(False):  # ไม่ต้องอุ่นเครื่องใหม่ทุกครั้งที่ขนาดภาพเปลี่ยน
            y = lama(torch.from_numpy(x).to(dev).permute(0, 3, 1, 2).float() / 255, torch.from_numpy(m).to(dev)[:, None].float())
        y = (y.clamp(0, 1) * 255).byte().permute(0, 2, 3, 1).cpu().numpy()
        out += [np.asarray(Image.fromarray(a).resize((W, H), Image.BICUBIC)) for a in y]
    return out


def paint_near(imgs: list[np.ndarray], masks: list[np.ndarray], near: int) -> list[np.ndarray]:
    """เติมเฉพาะแถบรอบซับของแต่ละเฟรม (ซับมีหลายบรรทัดห่างกัน → ไม่ต้องคำนวณทั้งแถบ)"""
    H = imgs[0].shape[0]
    rng = []
    for m in masks:
        y = np.flatnonzero(m.any(1))
        rng.append((int(y[0]), int(y[-1]) + 1))
    size = min(H, max(near, max(b - a for a, b in rng) + near // 2))
    at = [min(max(0, (a + b) // 2 - size // 2), H - size) for a, b in rng]
    got = paint([f[t:t + size] for f, t in zip(imgs, at)], [m[t:t + size] for m, t in zip(masks, at)])
    out = []
    for f, g, t in zip(imgs, got, at):
        x = f.copy()
        x[t:t + size] = g
        out.append(x)
    return out


def soft(m: np.ndarray, r: int = 5) -> np.ndarray:
    """ขอบ mask นุ่มลง (0-256) ไม่เห็นรอยต่อ"""
    from PIL import ImageFilter
    s = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.BoxBlur(r)), np.uint16)
    return np.minimum(256, s * 257 // 255)[..., None]


def spans_used(spans: list, windows: list | None, dur: float, pad: float = 0.0) -> list[list[float]]:
    """ช่วงที่ต้องลบจริง = มีซับ ∩ ขึ้นจอ"""
    out: list[list[float]] = []
    for s, e in spans:
        for a, b in (windows or [(0.0, dur)]):
            x, y = max(s - 0.3, a - pad, 0.0), min(e + 0.3, b + pad, dur)
            if y - x > 0.1:
                out.append([x, y])
    glue: list[list[float]] = []
    for s, e in sorted(out):
        if glue and s - glue[-1][1] <= 1.0:
            glue[-1][1] = max(glue[-1][1], e)
        else:
            glue.append([s, e])
    return glue


def clean(video: Path, out: Path, dur: float, band: tuple, windows: list | None = None, cap: float = CAP) -> Path | None:
    """→ ไฟล์ใหม่ที่ไม่มีซับ หรือ None (ทำไม่ได้/ช้าไป → ให้เบลอแทน)"""
    import pipeline as P
    if not ready():
        return None
    t0 = time.time()
    y0, y1, spans = band
    use = spans_used([(0.0, dur)], windows, dur)  # ดูทุกช่วงที่ขึ้นจอ (ตัวตรวจตัวหนังสือบอกเองว่าเฟรมไหนมีซับ)
    if not use:
        return None
    info = P.probe(video)
    W, H = int(info["width"]), int(info["height"])
    fps = min(60.0, max(10.0, float(info.get("fps") or 30)))
    fr = [(round(s * fps), max(round(s * fps) + 1, round(e * fps))) for s, e in use]
    total = sum(e - s for s, e in fr)
    WIDE[0] = 400 if total > 900 else 0
    tmp = out.with_suffix(".strip.mp4")
    rd = wr = None
    try:
        lama, det = _load()
        sw = min(W, 640)
        sh = round(H * sw / W / 2) * 2
        see = [[0.0, dur]] if dur <= 120 else use  # คลิปสั้น: ดูตัวอย่างทั้งคลิป (รู้ครบว่าซับย้ายไปบรรทัดไหนบ้าง)
        rate = min(3.0, 40 / max(1.0, sum(e - s for s, e in see)))
        look, on = [], []
        for s_, e_ in see:  # ตัวอย่างเต็มจอกระจายทั้งคลิป (ราว 36 ภาพ)
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{s_:.2f}", "-t", f"{e_ - s_:.2f}", "-i", str(video), "-vf",
                                  f"fps={rate:.3f},scale={sw}:{sh}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=40).stdout
            z = sw * sh * 3
            got = list(np.frombuffer(raw[:len(raw) // z * z], np.uint8).reshape(-1, sh, sw, 3))
            look += got
            on += [any(s - 0.4 <= s_ + k / rate <= e + 0.4 for s, e in spans) for k in range(len(got))]
        st = style(look, det, (y0, y1), on) if look else None
        if not st:
            raise RuntimeError("หาตัวหนังสือซับไม่เจอ")
        look, f_ = [], H / sh
        st = {**st, "h": st["h"] * f_, "lines": [c * f_ for c in st["lines"]], "y": (st["y"][0] * f_, st["y"][1] * f_)}
        pad = max(0.10 * H, 3.2 * st["h"])  # เผื่อพื้นที่รอบซับให้ AI เห็นฉาก
        a = int(max(0, st["y"][0] - pad)) // 2 * 2
        h = int(min(H, st["y"][1] + pad) - a) // 2 * 2
        st["lines"] = [c - a for c in st["lines"]]
        t_look = time.time() - t0
        sel = "+".join(f"between(n,{s},{e - 1})" for s, e in fr)
        rd = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={fps:.5f},select='{sel}',crop={W}:{h}:0:{a}",
                               "-fps_mode", "passthrough", "-t", f"{use[-1][1] + 1:.2f}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        wr = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{h}", "-r", f"{fps:.5f}",
                               "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", "-pix_fmt", "yuv420p", str(tmp)],
                              stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        at = [k for s, e in fr for k in range(s, e)] + [fr[-1][1]] * CHUNK  # เฟรมที่อ่าน → เวลาในคลิป
        last_row: tuple = ([], None)
        tm = [0.0, 0.0]  # เวลาหาซับ / เติมภาพ (ไว้ดูใน log)
        size, done, painted, warm = W * h * 3, 0, 0, 0.0
        every = max(1, round(fps / 6))
        tail = None  # ภาพที่เติมล่าสุดของชุดก่อน (ต่อชุดไม่กระพริบ)
        ahead = rd.stdout.read(size * CHUNK)
        while True:
            buf, ahead = ahead, b"" if len(ahead) < size * CHUNK else rd.stdout.read(size * CHUNK)
            T = len(buf) // size
            if not T:
                break
            F = np.frombuffer(buf[:T * size], np.uint8).reshape(T, h, W, 3)
            ks = sorted(set(range(0, T, every)) | {T - 1})
            tt = [at[done + k] / fps for k in ks]
            t1 = time.time()
            raws = [near_lines(F[k], det, st) for k in ks]
            rows = [caption_only(F[k], r, W, st, any(s - 0.4 <= t <= e + 0.4 for s, e in spans)) for k, r, t in zip(ks, raws, tt)]
            nx: tuple = ([], None)
            if len(ahead) >= size:  # ชุดถัดไปเริ่มด้วยซับไหม (ซับที่กำลังจางเข้ามาตรงรอยต่อ)
                f1 = np.frombuffer(ahead[(q0 := min(every, len(ahead) // size - 1) * size):q0 + size], np.uint8).reshape(h, W, 3)
                nx = (caption_only(f1, near_lines(f1, det, st), W, st), f1[::16, ::16].astype(np.int16))
            rows, last_row = fade(rows, raws, [F[k][::16, ::16].astype(np.int16) for k in ks], last_row, nx, W, st)
            rows = steady(rows, W)
            G = []
            for i in range(T):  # ซับเปลี่ยนคำระหว่างจุดที่ตรวจ → รวมกล่องของจุดก่อนและหลัง
                j = int(np.searchsorted(ks, i))
                G.append(tuple(sorted(set(rows[j] + (rows[j - 1] if j and ks[j] != i else [])))))
            small = F[:, ::8, ::8].astype(np.int16)
            keys, ref = [], {}
            for i in range(T):
                if not G[i]:
                    continue
                last = keys[-1] if keys else None
                if last is not None and G[last] == G[i]:
                    d = float(np.abs(small[i] - small[last]).mean())
                    if d < 1.0 or (i - last < 2 and d < 8):  # นิ่ง → ใช้ภาพเติมเดิม · ขยับนิดเดียว → เติมเฟรมเว้นเฟรม
                        ref[i] = last
                        continue
                keys.append(i)
                ref[i] = i
            masks = {i: to_mask(list(G[i]), h, W, st["pill"]) for i in keys}
            t2 = time.time()
            fills = dict(zip(keys, paint_near([F[i] for i in keys], [masks[i] for i in keys], int(2 * pad + 2.2 * st["h"])))) if keys else {}
            tm[0] += t2 - t1
            tm[1] += time.time() - t2
            painted += len(keys)
            res = F.copy()
            sm, bb = {}, {}
            for i in keys:  # ผสมเฉพาะกรอบรอบซับ (ไม่ต้องคำนวณทั้งแถบ)
                yy, xx = np.flatnonzero(masks[i].any(1)), np.flatnonzero(masks[i].any(0))
                bb[i] = (slice(max(0, int(yy[0]) - 6), int(yy[-1]) + 7), slice(max(0, int(xx[0]) - 6), int(xx[-1]) + 7))
                sm[i] = soft(masks[i][bb[i]])
            nxt = {k: v for k, v in zip(keys, keys[1:])}
            for i, k in ref.items():
                q = bb[k]
                y = fills[k][q]
                if i != k and k in nxt and nxt[k] - i == 1 and G[nxt[k]] == G[k]:
                    y = ((y.astype(np.uint16) + fills[nxt[k]][q]) // 2).astype(np.uint8)  # เฟรมคั่น = เฉลี่ยสองข้าง
                elif i == k and i == 0 and tail is not None and tail[0] == G[0]:
                    y = ((y.astype(np.uint16) + tail[1][q]) // 2).astype(np.uint8)
                s = sm[k]
                res[i][q] = ((y.astype(np.uint32) * s + F[i][q].astype(np.uint32) * (256 - s)) >> 8).astype(np.uint8)
            tail = (G[T - 1], fills[ref[T - 1]]) if G[T - 1] else None
            wr.stdin.write(res.tobytes())
            done += T
            el = time.time() - t0
            if done <= CHUNK:
                warm = el  # ชุดแรกรวมเวลาเปิดโมเดล/อุ่นเครื่อง → ไม่เอามาคิดความเร็ว
            need = warm + (el - warm) / max(1, done - CHUNK) * (total - CHUNK)
            if done < total and (el > cap or (done >= CHUNK * 4 and need > cap * 1.15)):
                raise TimeoutError(f"ต้องใช้ราว {need:.0f} วิ เกินเพดาน {cap:.0f} วิ (เปิดเครื่อง {t_look:.0f} ชุดแรก {warm - t_look:.0f} หาซับ {tm[0]:.1f} เติม {tm[1]:.1f} ใน {done}/{total} เฟรม)")
        wr.stdin.close()
        wr.wait(timeout=60)
        rd.wait(timeout=20)
        if not painted:
            return None
        fc, cur, o = f"[0:v]fps={fps:.5f}[b0];", "b0", 0
        fc += f"[1:v]split={len(fr)}" + "".join(f"[r{k}]" for k in range(len(fr))) + ";"
        for k, (s, e) in enumerate(fr):
            fc += (f"[r{k}]trim=start_frame={o}:end_frame={o + e - s},setpts=PTS-STARTPTS+{s / fps:.6f}/TB[s{k}];"
                   f"[{cur}][s{k}]overlay=0:{a}:eof_action=pass[b{k + 1}];")
            cur, o = f"b{k + 1}", o + e - s
        P.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(tmp), "-filter_complex", fc.rstrip(";"), "-map", f"[{cur}]", "-map", "0:a?",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "copy", str(out)], timeout=180)
        print(f"⏱ 🧽 ลบซับฝังแล้วเติมภาพ: {sum(e - s for s, e in use):.0f} วิของต้นฉบับ · เติม {painted} ภาพ{' (ซับมีแผ่นพื้น)' if st['pill'] else ''} · ซับ {len(st['lines'])} บรรทัด · เปิดเครื่อง {t_look:.0f} หาซับ {tm[0]:.0f} เติม {tm[1]:.0f} วิ · รวม {time.time() - t0:.1f} วิ")
        return out
    except Exception as e:
        print("🧽 ลบซับไม่ได้ (เบลอแบบเดิม):", str(e)[-160:] or type(e).__name__)
        P.free_file(out)
        return None
    finally:
        for p in (rd, wr):
            if not p:
                continue
            try:  # Windows: ต้องรอให้ ffmpeg ปิดจริงก่อน ไม่งั้นลบไฟล์ไม่ได้
                if p.poll() is None:
                    p.kill()
                p.wait(timeout=10)
                for h_ in (p.stdin, p.stdout):
                    if h_:
                        h_.close()
            except Exception:
                pass
        P.free_file(tmp)
        free()
