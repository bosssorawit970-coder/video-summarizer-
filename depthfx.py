"""🧊 ภาพมีมิติ: รูปนิ่ง → ฉากหน้ากับฉากหลังขยับคนละจังหวะเหมือนกล้องเคลื่อนจริง (รูปเดิม ไม่ได้ให้ AI วาดใหม่)
วัดความลึกด้วย Depth Anything V2 Small (Apache-2.0) แล้วเลื่อนพิกเซลตามความลึกด้วย torch
รูปที่ไม่เหมาะ (แผนที่ เอกสาร กราฟ มีตัวหนังสือเยอะ แบนๆ) / เกินเพดานเวลา / อะไรพัง → คืน None = ใช้รูปนิ่งแบบเดิม"""
from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

import pipeline as P

CAP = float(os.environ.get("DEPTH_CAP") or 60)  # เพดานเวลารวมต่อคลิป (วิ)
FPS = 30
_lock = threading.Lock()  # ทีละรูป: เวลาที่ใช้ = เวลาที่คลิปช้าลงจริงไม่เกินนี้
_m: dict = {}
_st = {"used": 0.0, "n": 1, "ok": 0, "skip": 0, "late": 0, "rate": 0.0}


def ready() -> bool:
    try:
        import importlib.util as iu

        import aitools as AT
        import smart as SM
        return AT.have("depth") and iu.find_spec("onnxruntime") is not None and bool(SM.status()["ready"])
    except Exception:
        return False


def begin(n: int) -> None:
    """เริ่มคลิปใหม่ n ฉาก → เริ่มนับเพดานเวลาใหม่"""
    _st.update(used=0.0, n=max(1, n), ok=0, skip=0, late=0)


def end() -> None:
    if _st["ok"] or _st["skip"] or _st["late"]:
        print(f"⏱ 🧊 ภาพมีมิติ {_st['ok']} รูป {_st['used']:.1f} วิ · ไม่เหมาะ {_st['skip']} · เกินเวลา {_st['late']} (เพดาน {CAP:.0f} วิ)")
    _m.clear()
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass


def _sess(key: str, name: str):
    if key not in _m:
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads = max(2, min(8, (os.cpu_count() or 4) // 2))
        _m[key] = ort.InferenceSession(str(Path(P.AI_DIR) / name), o, providers=["CPUExecutionProvider"])
    return _m[key]


def _texty(a: np.ndarray) -> bool:
    """มีตัวหนังสือในรูปมากพอที่ขยับแล้วจะเห็นว่าบิด"""
    import aitools as AT
    if not AT.have("subclean"):
        return False
    import subclean as SC
    h, w = a.shape[:2]
    bx = [b for b in SC.text_boxes(a, _sess("det", "ppocr_det.onnx")) if b[2] - b[0] > 0.03 * w]
    return len(bx) >= 4 or sum((b[2] - b[0]) * (b[3] - b[1]) for b in bx) > 0.012 * w * h


def _depth(a: np.ndarray) -> np.ndarray | None:
    """ความลึก 0 (ไกล) .. 1 (ใกล้) ขนาด 518×518 · None = รูปแบน แยกหน้า-หลังไม่ออก"""
    from PIL import Image
    x = np.asarray(Image.fromarray(a).resize((518, 518), Image.LANCZOS), np.float32) / 255
    x = ((x - np.array([.485, .456, .406], np.float32)) / np.array([.229, .224, .225], np.float32)).transpose(2, 0, 1)[None]
    s = _sess("depth", "depth_v2_small.onnx")
    d = s.run(None, {s.get_inputs()[0].name: x})[0][0].astype(np.float32)
    lo, hi = np.percentile(d, (1, 99))
    if layers(d) < 0.13:
        return None
    return np.clip((d - lo) / max(1e-6, hi - lo), 0, 1).astype(np.float32)


def layers(d: np.ndarray) -> float:
    """ความลึกแยกเป็นชั้นแค่ไหน: ส่วนที่เหลือหลังหักระนาบเอียงออก เทียบกับช่วงความลึกทั้งรูป (พื้นเรียบ/กระดาษ ≈ 0)"""
    s = d[::14, ::14]
    y, x = np.mgrid[:s.shape[0], :s.shape[1]] / s.shape[0]
    A = np.stack([x.ravel(), y.ravel(), np.ones(s.size)], 1)
    k, *_ = np.linalg.lstsq(A, s.ravel(), rcond=None)
    r = s.ravel() - A @ k
    return float(r.std() / max(1e-6, np.percentile(d, 99)))


def _dirs(cam: str, i: int) -> tuple[float, float]:
    """(ทิศเลื่อนข้าง, เดินหน้า/ถอยหลัง) ให้เข้ากับกล้องเดิมของฉาก"""
    if cam in ("pan_right", "pan_shake"):
        return -1.0, 0.4
    if cam == "pan_left":
        return 1.0, 0.4
    side = 1.0 if i % 2 else -1.0
    return (0.8 * side, -1.0) if cam == "zoom_out" else (0.8 * side, 1.0)


def clip(still: Path, D: float, out: Path, i: int, cam: str, target: tuple[int, int], rect: tuple[int, int, int, int] | None = None) -> Path | None:
    """รูปนิ่ง → วิดีโอ (ไม่มีเสียง) ยาว D วิ กรอบภาพเท่าเดิม ขยับเฉพาะความต่างหน้า-หลัง · None = ใช้รูปนิ่งต่อ
    target = พื้นที่ที่รูปจะไปอยู่บนจอ (กันทำใหญ่เกินจำเป็น) · rect = บริเวณรูปจริงในภาพ (นอกนั้นเป็นขอบเบลอ ไม่ขยับ)"""
    if cam == "still" or D < 1.2:
        return None
    with _lock:
        left = CAP * min(1.0, 0.2 + 0.8 * (i + 1) / _st["n"]) - _st["used"]  # เฉลี่ยเวลาทั้งคลิป ไม่หมดที่ช่วงต้น
        if left < 1.5:
            _st["late"] += 1
            return None
        t0 = time.time()
        try:
            r = _make(Path(still), D, Path(out), i, cam, target, rect, left)
            _st["ok" if r else "skip"] += 1
            return r
        except TimeoutError:
            _st["late"] += 1
        except Exception as e:
            _st["skip"] += 1
            print("ทำภาพมีมิติไม่ได้ ใช้รูปนิ่งเดิม:", str(e)[-160:])
        finally:
            _st["used"] += time.time() - t0
    return None


def _make(still: Path, D: float, out: Path, i: int, cam: str, target, rect, left: float) -> Path | None:
    import torch
    import torch.nn.functional as F
    from PIL import Image

    import shortfx as SX
    import smart as SM
    t0 = time.time()
    with Image.open(still) as im0:
        im = im0.convert("RGB")
    if rect:
        x0, y0, w, h = rect
        full, im = im, im.crop((x0, y0, x0 + w, y0 + h))
    else:
        if SX.is_info(still):
            return None
        k = min(1.0, 1.12 * max(target[0] / im.width, target[1] / im.height))
        im = im.resize((max(64, int(im.width * k) // 2 * 2), max(64, int(im.height * k) // 2 * 2)), Image.LANCZOS)
        full, (w, h), (x0, y0) = im, im.size, (0, 0)
    a = np.asarray(im)
    if min(w, h) < 240 or _texty(a):
        return None
    d = _depth(a)
    if d is None:
        return None
    N = int(round(D * FPS)) + 6
    if _st["rate"] and _st["rate"] * N * w * h > left - (time.time() - t0):
        raise TimeoutError
    dev = SM._dev()
    q = 4  # คิดทิศทางการเลื่อนที่ 1/4 ขนาด (ลื่นพอ เร็วกว่ามาก) แล้วขยายกลับ
    lw, lh = max(16, w // q), max(16, h // q)
    with torch.inference_mode():
        dt = F.interpolate(torch.from_numpy(d)[None, None].to(dev), (lh, lw), mode="bilinear", align_corners=True)
        r = max(2, round(0.019 * w / q))  # ขยายฉากหน้าให้คลุมขอบขน/ผม → ขอบเลื่อนไปด้วยกัน ไม่โดนตัด
        dt = F.max_pool2d(F.pad(dt, (r,) * 4, mode="replicate"), 2 * r + 1, 1)
        sg = max(1.0, 0.0075 * w / q)
        n = int(3 * sg) + 1
        g = torch.exp(-torch.arange(-n, n + 1, device=dev, dtype=torch.float32) ** 2 / (2 * sg * sg))
        g = g / g.sum()
        dt = F.conv2d(F.pad(dt, (n, n, 0, 0), mode="replicate"), g[None, None, None])
        dt = F.conv2d(F.pad(dt, (0, 0, n, n), mode="replicate"), g[None, None, :, None])
        src = torch.from_numpy(a.copy()).to(dev).permute(2, 0, 1)[None].float()
        yy, xx = torch.meshgrid(torch.linspace(-1, 1, lh, device=dev), torch.linspace(-1, 1, lw, device=dev), indexing="ij")
        sx, dz = _dirs(cam, i)
        amp = min(1.15, max(0.5, D / 4))  # ช็อตสั้นขยับน้อยลง ความเร็วจึงเท่าๆ กัน ไม่กระชาก
        L, A = 0.017 * amp * sx * 2, 0.055 * amp * dz  # หน่วยพิกัด -1..1 (2 = ทั้งความกว้าง)
        Z = 1.0 + 0.012 + 0.65 * abs(L) / 2 + 0.3 * abs(A)
        p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{full.width}x{full.height}",
                              "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-pix_fmt", "yuv444p", str(out)],
                             stdin=subprocess.PIPE)
        base = np.asarray(full).copy()
        try:
            B = 4
            t1 = time.time()
            for f0 in range(0, N, B):
                fs = torch.arange(f0, min(N, f0 + B), device=dev, dtype=torch.float32)
                e = (fs / max(1, N - 7)).clamp(0, 1)
                e = (0.65 * e + 0.35 * e * e * (3 - 2 * e) - 0.5)[:, None, None]
                X, Y = xx[None].expand(len(fs), -1, -1), yy[None].expand(len(fs), -1, -1)
                D1 = dt.expand(len(fs), -1, -1, -1)
                gx, gy = X / Z, Y / Z
                for _ in range(8):  # หาว่าจุดนี้บนจอมาจากจุดไหนในรูป
                    v = F.grid_sample(D1, torch.stack([gx, gy], -1), mode="bilinear", padding_mode="border", align_corners=True)[:, 0] - 0.35
                    z = Z * (1 + A * e * v)
                    gx, gy = (X - L * e * v) / z, Y / z
                grid = F.interpolate(torch.stack([gx, gy], 1), (h, w), mode="bilinear", align_corners=True).permute(0, 2, 3, 1)
                o = F.grid_sample(src.expand(len(fs), -1, -1, -1), grid, mode="bicubic", padding_mode="border", align_corners=True)
                o = o.clamp(0, 255).add(0.5).byte().permute(0, 2, 3, 1).contiguous().cpu().numpy()
                for fr in o:
                    if rect:
                        base[y0:y0 + h, x0:x0 + w] = fr
                        p.stdin.write(base.tobytes())
                    else:
                        p.stdin.write(fr.tobytes())
                done = f0 + len(fs)
                per = (time.time() - t1) / done
                if done >= 8 and (N - done) * per > left - (time.time() - t0):
                    raise TimeoutError
            _st["rate"] = (time.time() - t1) / N / (w * h)
            p.stdin.close()
            if p.wait(60):
                raise RuntimeError("เข้ารหัสไม่ได้")
        except BaseException:
            p.kill()
            p.wait()
            out.unlink(missing_ok=True)
            raise
    return out
