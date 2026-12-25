"""🔎 ทำรูปเล็กให้คม (ในเครื่องบอส ฟรี): รูปจากเน็ตที่เล็กกว่าจอ ขยาย 4 เท่าด้วย AI + ลบรอยแตกของ JPEG ก่อนใส่คลิป
โมเดล 4xNomosWebPhoto RealPLKSR โดย Philip Hofmann (CC-BY-4.0) · โครงข่ายตาม PLKSR arXiv 2404.11848 (MIT)
ทำเฉพาะรูปที่ต้องขยายเกิน 1.3 เท่า · เก็บต้นฉบับไว้ใน _orig · เกินเพดานเวลา = รูปที่เหลือใช้ของเดิม"""
from __future__ import annotations

import shutil
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

CAP = 35.0       # เพดานเวลาต่อคลิป (วิ)
NEED = 1.3       # ต้องขยายเกินเท่านี้ถึงทำ
TILE = 640
_net = None
_lock = threading.Lock()


def _build():
    import torch
    from torch import nn

    class Lk(nn.Module):
        def __init__(self):
            super().__init__()
            self.conv = nn.Conv2d(16, 16, 17, 1, 8)

        def forward(self, x):
            return torch.cat([self.conv(x[:, :16]), x[:, 16:]], 1)

    class Ea(nn.Module):
        def __init__(self):
            super().__init__()
            self.f = nn.Sequential(nn.Conv2d(64, 64, 3, 1, 1), nn.Sigmoid())

        def forward(self, x):
            return x * self.f(x)

    class Block(nn.Module):
        def __init__(self):
            super().__init__()
            self.channel_mixer = nn.Sequential(nn.Conv2d(64, 128, 3, 1, 1), nn.Mish(), nn.Conv2d(128, 64, 3, 1, 1))
            self.lk, self.attn = Lk(), Ea()
            self.refine, self.norm = nn.Conv2d(64, 64, 1), nn.GroupNorm(4, 64)

        def forward(self, x):
            return x + self.norm(self.refine(self.attn(self.lk(self.channel_mixer(x)))))

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.feats = nn.Sequential(nn.Conv2d(3, 64, 3, 1, 1), *(Block() for _ in range(28)), nn.Identity(), nn.Conv2d(64, 48, 3, 1, 1))

        def forward(self, x):
            return nn.functional.pixel_shuffle(self.feats(x) + x.repeat_interleave(16, 1), 4)
    return Net()


def path() -> Path:
    import pipeline as P
    return Path(P.AI_DIR) / "webphoto_4x.safetensors"


def ready() -> bool:
    import aitools as AT
    import smart as SM
    return AT.have("upscale") and SM.status()["ready"]


def _load():
    global _net
    import smart as SM
    from safetensors.torch import load_file
    with _lock:
        if _net is None:
            n = _build()
            n.load_state_dict(load_file(str(path())))
            _net = n.to(SM._dev()).eval()
        return _net


def free() -> None:
    global _net
    _net = None
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass


def x4(a: np.ndarray) -> np.ndarray:
    """ภาพ (สูง, กว้าง, 3) → ใหญ่ขึ้น 4 เท่า (ภาพใหญ่ทำทีละแผ่นซ้อนขอบ)"""
    import torch
    n = _load()
    dev = next(n.parameters()).device
    H, W = a.shape[:2]
    out, pad = np.zeros((H * 4, W * 4, 3), np.uint8), 24
    ys, xs = range(0, H, TILE), range(0, W, TILE)
    with torch.inference_mode(), torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
        for y in ys:
            for x in xs:
                y0, x0, y1, x1 = max(0, y - pad), max(0, x - pad), min(H, y + TILE + pad), min(W, x + TILE + pad)
                t = torch.from_numpy(a[y0:y1, x0:x1].copy()).to(dev).permute(2, 0, 1)[None].float() / 255
                r = (n(t).float().clamp(0, 1) * 255).round().byte()[0].permute(1, 2, 0).cpu().numpy()
                h, w = min(TILE, H - y), min(TILE, W - x)
                out[y * 4:(y + h) * 4, x * 4:(x + w) * 4] = r[(y - y0) * 4:(y - y0 + h) * 4, (x - x0) * 4:(x - x0 + w) * 4]
    return out


def scale_for(w: int, h: int, W: int, H: int) -> float:
    """ภาพนี้ต้องขยายกี่เท่าถึงเต็มจอ (แผนภาพ/ภาพกว้างมากโชว์ทั้งใบ จะขยายน้อยกว่านี้ แต่เผื่อไว้ได้)"""
    return min(4.0, max(W / w, H / h) * 1.08)


def original(f: Path) -> Path:
    """ไฟล์ต้นฉบับของรูปที่ทำให้คมแล้ว (รูปถูกเปลี่ยนเป็นรูปอื่นทีหลัง = คืนรูปปัจจุบัน)"""
    o = f.parent / "_orig" / f.name
    try:
        if o.is_file() and int((o.parent / (f.name + ".size")).read_text()) == f.stat().st_size:
            return o
    except (OSError, ValueError):
        pass
    return f


def prepare(folder: Path, names: list[str], W: int, H: int, cap: float = CAP, progress=None) -> int:
    """ทำรูปในโฟลเดอร์ให้คมพอสำหรับจอ W×H (แทนที่ไฟล์เดิม · ต้นฉบับเก็บใน _orig) → จำนวนรูปที่ทำ"""
    if not ready():
        return 0
    todo = []
    for n in dict.fromkeys(names):
        f = folder / n
        try:
            if Path(n).suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp") or not f.is_file() or original(f) != f:
                continue
            with Image.open(f) as im:
                w, h = im.size
                if "A" in im.getbands() and im.getchannel("A").getextrema()[0] < 250 or "transparency" in im.info:
                    continue  # รูปพื้นใส (โลโก้/สติกเกอร์) → ไม่แตะ
            if min(w, h) >= 64 and scale_for(w, h, W, H) >= NEED:
                todo.append((w * h, n))
        except OSError:
            continue
    if not todo:
        return 0
    t0, k = time.time(), 0
    if progress:
        progress(f"🔎 ทำรูปเล็กให้คม {len(todo)} รูป (ไม่เกิน {cap:.0f} วิ)")
    try:
        for px, n in sorted(todo):  # รูปเล็กสุดก่อน (แตกหนักสุด)
            if time.time() - t0 > cap:
                break
            f = folder / n
            with Image.open(f) as im:
                icc, im = im.info.get("icc_profile"), ImageOps.exif_transpose(im).convert("RGB")
                w, h = im.size
                a = np.asarray(im)
            s = scale_for(w, h, W, H)
            size = (round(w * s), round(h * s))
            big = Image.blend(im.resize(size, Image.LANCZOS), Image.fromarray(x4(a)).resize(size, Image.LANCZOS), 0.72)  # ผสมของเดิมไว้หน่อย ผิว/พื้นไม่เป็นลายประดิษฐ์
            org = folder / "_orig"
            org.mkdir(exist_ok=True)
            shutil.copy2(f, org / n)
            tmp = f.with_name("~up_" + f.name)
            if f.suffix.lower() == ".png":
                big.save(tmp, compress_level=1, icc_profile=icc)
            else:
                big.save(tmp, quality=94, subsampling=0, icc_profile=icc)
            (org / (n + ".size")).write_text(str(tmp.stat().st_size))
            tmp.replace(f)
            k += 1
        print(f"⏱ 🔎 ทำรูปให้คม {k}/{len(todo)} รูป · {time.time() - t0:.1f} วิ")
    except Exception as e:
        print("🔎 ทำรูปให้คมไม่ได้ (ใช้รูปเดิม):", str(e)[-160:] or type(e).__name__)
    finally:
        free()
    return k
