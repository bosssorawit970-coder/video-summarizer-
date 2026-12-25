"""🧽 ลบซับที่ฝังในคลิปต้นฉบับ แล้วให้ AI เติมภาพตรงนั้น (แทนแถบเบลอ) — ในเครื่องบอส ฟรี
หาตำแหน่งตัวหนังสือด้วย PP-OCRv4 (Apache-2.0) → เติมพื้นหลังด้วย LaMa (Apache-2.0, github.com/advimman/lama)
ลบเฉพาะแถบซับที่ footage.caption_band หาเจอ และเฉพาะช่วงที่ขึ้นจอจริง · ไม่ยุ่งโลโก้/ลายน้ำ/ชื่อเจ้าของคลิป
ช้าเกินเพดาน/พัง/ยังไม่ได้โหลดตัวเสริม = กลับไปเบลอแบบเดิม"""
from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image

CAP = 40.0          # เพดานเวลาต่อคลิป (วิ)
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
            o.intra_op_num_threads = 4
            _m["det"] = ort.InferenceSession(str(b), o, providers=["CPUExecutionProvider"])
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


def style(imgs: list[np.ndarray], det) -> dict | None:
    """ดูตัวอย่างทั้งคลิปก่อน: ซับสูงเท่าไร อยู่บรรทัดไหน มีแผ่นพื้นหลังไหม → ฉลาก/ป้ายในภาพจะได้ไม่โดนลบ"""
    W = imgs[0].shape[1]
    bs = [[b for b in text_boxes(f, det) if _mid(b, W)] for f in imgs]
    allb = [b for r in bs for b in r]
    if not allb:
        return None
    # บรรทัดที่เจอบ่อยที่สุด (ซับอยู่ที่เดิม ของในภาพย้ายที่)
    cy = np.array([(b[1] + b[3]) / 2 for b in allb])
    hh = np.array([b[3] - b[1] for b in allb], float)
    vote = [(int(((np.abs(cy - c) < 0.5 * h) & (np.abs(hh - h) < 0.35 * h)).sum()), k) for k, (c, h) in enumerate(zip(cy, hh))]
    k = max(vote)[1]
    same = np.abs(hh - hh[k]) < 0.35 * hh[k]
    h = float(np.median(hh[same & (np.abs(cy - cy[k]) < 0.5 * hh[k])]))
    ring = []
    for f, r in zip(imgs, bs):
        for b in r:
            if abs(b[3] - b[1] - h) < 0.35 * h and b[2] - b[0] > 2 * h:
                for y0, y1 in ((b[1] - 0.75 * h, b[1] - 0.45 * h), (b[3] + 0.45 * h, b[3] + 0.75 * h)):
                    q = f[max(0, int(y0)):max(1, int(y1)), b[0]:b[2]]
                    if q.size > 60:
                        ring.append((q.reshape(-1, 3).std(0).mean(), q.reshape(-1, 3).mean(0)))
    pill = False
    if len(ring) >= 2:  # รอบตัวหนังสือสีเรียบเหมือนกันทุกครั้ง = มีแผ่นพื้นหลัง
        sd = np.array([r[0] for r in ring])
        col = np.array([r[1] for r in ring])
        flat = sd < 14
        pill = flat.mean() > 0.6 and col[flat].std(0).mean() < 14
    return {"h": h, "cy": float(cy[k]), "pill": bool(pill)}


def caption_only(row: list[tuple], W: int, st: dict) -> list[tuple]:
    h, cy = st["h"], st["cy"]
    return [b for b in row if _mid(b, W) and 0.55 * h <= b[3] - b[1] <= 1.7 * h and abs((b[1] + b[3]) / 2 - cy) < 4.2 * h]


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
        dy, dx = (int(h * 1.4) + 3, int(h * 2.0) + 3) if pill else (int(h * 0.75) + 3, int(h * 0.95) + 4)  # แผ่นพื้นหลังทรงแคปซูล / แค่ขอบดำกับเงา
        m[max(0, y0 - dy):y1 + dy, max(0, x0 - dx):x1 + dx] = True
    return m


def paint(imgs: list[np.ndarray], masks: list[np.ndarray]) -> list[np.ndarray]:
    """เติมภาพตรง mask (ทุกภาพขนาดเท่ากัน)"""
    import torch
    lama, _ = _load()
    dev = next(lama.parameters()).device
    H, W = imgs[0].shape[:2]
    k = min(1.0, W_MAX / W)
    w, h = max(64, int(W * k) // 8 * 8), max(64, int(H * k) // 8 * 8)
    out = []
    step = 6 if dev.type == "cuda" else 1
    for i in range(0, len(imgs), step):
        x = np.stack([np.asarray(Image.fromarray(a).resize((w, h), Image.BILINEAR)) for a in imgs[i:i + step]])
        m = np.stack([np.asarray(Image.fromarray(a).resize((w, h), Image.NEAREST)) for a in masks[i:i + step]])
        with torch.inference_mode():
            y = lama(torch.from_numpy(x).to(dev).permute(0, 3, 1, 2).float() / 255, torch.from_numpy(m).to(dev)[:, None].float())
        y = (y.clamp(0, 1) * 255).byte().permute(0, 2, 3, 1).cpu().numpy()
        out += [np.asarray(Image.fromarray(a).resize((W, H), Image.BICUBIC)) for a in y]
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
    use = spans_used(spans, windows, dur)
    if not use:
        return None
    info = P.probe(video)
    W, H = int(info["width"]), int(info["height"])
    fps = min(60.0, max(10.0, float(info.get("fps") or 30)))
    a = int(max(0, (y0 - 0.10) * H)) // 2 * 2
    h = int(min(H - a, (y1 + 0.10) * H - a)) // 2 * 2
    fr = [(round(s * fps), max(round(s * fps) + 1, round(e * fps))) for s, e in use]
    total = sum(e - s for s, e in fr)
    tmp = out.with_suffix(".strip.mp4")
    rd = wr = None
    try:
        lama, det = _load()
        look, n_ = [], max(1, round(total / fps / 40 * 2))
        for s_, e_ in use:  # ตัวอย่างทุก ~0.5 วิ (ไม่เกิน ~40 ภาพ)
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{s_:.2f}", "-t", f"{e_ - s_:.2f}", "-i", str(video), "-vf",
                                  f"fps={2 / n_:.3f},crop={W}:{h}:0:{a}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=40).stdout
            look += list(np.frombuffer(raw[:len(raw) // (W * h * 3) * (W * h * 3)], np.uint8).reshape(-1, h, W, 3))
        st = style(look, det) if look else None
        if not st:
            raise RuntimeError("หาตัวหนังสือซับไม่เจอ")
        sel = "+".join(f"between(n,{s},{e - 1})" for s, e in fr)
        rd = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={fps:.5f},select='{sel}',crop={W}:{h}:0:{a}",
                               "-fps_mode", "passthrough", "-t", f"{use[-1][1] + 1:.2f}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        wr = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{h}", "-r", f"{fps:.5f}",
                               "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", "-pix_fmt", "yuv420p", str(tmp)],
                              stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        size, done, painted = W * h * 3, 0, 0
        every = max(1, round(fps / 6))
        tail = None  # ภาพที่เติมล่าสุดของชุดก่อน (ต่อชุดไม่กระพริบ)
        while True:
            buf = rd.stdout.read(size * CHUNK)
            T = len(buf) // size
            if not T:
                break
            F = np.frombuffer(buf[:T * size], np.uint8).reshape(T, h, W, 3)
            ks = sorted(set(range(0, T, every)) | {T - 1})
            rows = [caption_only(text_boxes(F[k], det), W, st) for k in ks]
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
            fills = dict(zip(keys, paint([F[i] for i in keys], [masks[i] for i in keys]))) if keys else {}
            painted += len(keys)
            res = F.copy()
            sm = {i: soft(masks[i]) for i in keys}
            nxt = {k: v for k, v in zip(keys, keys[1:])}
            for i, k in ref.items():
                y = fills[k]
                if i != k and k in nxt and nxt[k] - i == 1 and G[nxt[k]] == G[k]:
                    y = ((y.astype(np.uint16) + fills[nxt[k]]) // 2).astype(np.uint8)  # เฟรมคั่น = เฉลี่ยสองข้าง
                elif i == k and i == 0 and tail is not None and tail[0] == G[0]:
                    y = ((y.astype(np.uint16) + tail[1]) // 2).astype(np.uint8)
                s = sm[k]
                res[i] = ((y.astype(np.uint32) * s + F[i].astype(np.uint32) * (256 - s)) >> 8).astype(np.uint8)
            tail = (G[T - 1], fills[ref[T - 1]]) if G[T - 1] else None
            wr.stdin.write(res.tobytes())
            done += T
            el = time.time() - t0
            if el > cap or (done >= CHUNK * 2 and el / done * total > cap * 1.15):
                raise TimeoutError(f"ต้องใช้ราว {el / done * total:.0f} วิ เกินเพดาน {cap:.0f} วิ")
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
        print(f"⏱ 🧽 ลบซับฝังแล้วเติมภาพ: {sum(e - s for s, e in use):.0f} วิของต้นฉบับ · เติม {painted} ภาพ{' (ซับมีแผ่นพื้น)' if st['pill'] else ''} · {time.time() - t0:.1f} วิ")
        return out
    except Exception as e:
        print("🧽 ลบซับไม่ได้ (เบลอแบบเดิม):", str(e)[-160:] or type(e).__name__)
        out.unlink(missing_ok=True)
        return None
    finally:
        for p in (rd, wr):
            if p and p.poll() is None:
                p.kill()
        tmp.unlink(missing_ok=True)
        free()
