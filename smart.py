"""🧠 สมองการ์ดจอ — ใช้การ์ดจอ NVIDIA ในเครื่องบอส "ดู" ภาพ และ "ฟัง" เสียงจริง (ไม่ต้องส่งขึ้นเน็ต ไม่เสียค่า API)

- CLIP (openai/clip-vit-base-patch32 ~600 MB): ให้คะแนนว่าภาพ/เฟรมวิดีโอ ตรงกับคำค้นภาษาอังกฤษแค่ไหน
- CLAP (laion/clap-htsat-unfused ~600 MB): ให้คะแนนว่าไฟล์เสียง ตรงกับคำบรรยายภาษาอังกฤษแค่ไหน

ต้องมี torch (รุ่น CUDA 12.8 สำหรับการ์ด RTX 50) + transformers — ติดตั้งจากหน้าเว็บได้ (ปุ่ม 🧠 ติดตั้ง)
ไม่มี/โหลดไม่ขึ้น → ready() = False แล้วโปรแกรมใช้วิธีเดิม (Gemini / ตามหมวด) ไม่พัง
"""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

CLIP_ID = "openai/clip-vit-base-patch32"
CLAP_ID = "laion/clap-htsat-unfused"
_lock = threading.Lock()
_models: dict = {}
_fail: dict = {}
INSTALL = {"status": "idle", "log": "", "started": 0.0}


def _has(mod: str) -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec(mod) is not None
    except Exception:
        return False


def status() -> dict:
    out = {"torch": _has("torch"), "transformers": _has("transformers"), "cuda": False, "gpu": "",
           "install": {k: INSTALL[k] for k in ("status", "log")}, "error": _fail.get("clip") or _fail.get("clap") or ""}
    if out["torch"]:
        try:
            import torch
            out["cuda"] = bool(torch.cuda.is_available())
            out["gpu"] = torch.cuda.get_device_name(0) if out["cuda"] else ""
            out["torch_ver"] = torch.__version__
        except Exception as e:
            out["error"] = str(e)[-200:]
    out["ready"] = out["torch"] and out["transformers"] and out["cuda"]
    return out


def ready() -> bool:
    return bool(status()["ready"]) and "clip" not in _fail


def _dev():
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"


def _clip():
    with _lock:
        if "clip" not in _models:
            try:
                import torch
                from transformers import CLIPModel, CLIPProcessor
                m = CLIPModel.from_pretrained(CLIP_ID, torch_dtype=torch.float16 if _dev() == "cuda" else torch.float32)
                _models["clip"] = (m.to(_dev()).eval(), CLIPProcessor.from_pretrained(CLIP_ID))
            except Exception as e:
                _fail["clip"] = str(e)[-300:]
                raise
        return _models["clip"]


def _clap():
    with _lock:
        if "clap" not in _models:
            try:
                from transformers import ClapModel, ClapProcessor
                _models["clap"] = (ClapModel.from_pretrained(CLAP_ID).to(_dev()).eval(), ClapProcessor.from_pretrained(CLAP_ID))
            except Exception as e:
                _fail["clap"] = str(e)[-300:]
                raise
        return _models["clap"]


def _feat(x):
    """transformers 5.x: get_*_features คืนเป็นกล่อง (ค่าจริงอยู่ใน pooler_output) · รุ่นเก่าคืนเป็นตัวเลขตรงๆ
    (เครื่องบอส transformers 5.22 → เดิมตรวจภาพพังทุกครั้ง: 'BaseModelOutputWithPooling' has no attribute 'float')"""
    if not hasattr(x, "float"):
        for k in ("pooler_output", "image_embeds", "text_embeds", "audio_embeds"):
            v = getattr(x, k, None)
            if v is not None:
                return v
    return x


def _norm(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    return x / np.maximum(1e-6, np.linalg.norm(x, axis=-1, keepdims=True))


def text_emb(texts: list[str]) -> np.ndarray:
    import torch
    m, pr = _clip()
    out = []
    for i in range(0, len(texts), 64):
        inp = pr(text=[t[:300] or "a photo" for t in texts[i:i + 64]], return_tensors="pt", padding=True, truncation=True)
        with torch.no_grad():
            out.append(_feat(m.get_text_features(**{k: v.to(_dev()) for k, v in inp.items()})).float().cpu().numpy())
    return _norm(np.concatenate(out)) if out else np.zeros((0, 512), np.float32)


def image_emb(paths: list[Path], progress=lambda p, m: None) -> np.ndarray:
    import torch
    from PIL import Image
    m, pr = _clip()
    out = []
    B = 64
    for i in range(0, len(paths), B):
        ims = []
        for p in paths[i:i + B]:
            try:
                with Image.open(p) as im:
                    ims.append(im.convert("RGB").copy())
            except Exception:
                ims.append(Image.new("RGB", (224, 224)))
        inp = pr(images=ims, return_tensors="pt")
        with torch.no_grad():
            px = inp["pixel_values"].to(_dev(), dtype=next(m.parameters()).dtype)
            out.append(_feat(m.get_image_features(pixel_values=px)).float().cpu().numpy())
        progress(100 * min(len(paths), i + B) / max(1, len(paths)), f"การ์ดจอดูภาพ {min(len(paths), i + B)}/{len(paths)}")
    return _norm(np.concatenate(out)) if out else np.zeros((0, 512), np.float32)


def _load_audio(p: Path, sr: int = 48000, secs: float = 10.0) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-t", f"{secs}", "-ac", "1", "-ar", str(sr),
                        "-f", "f32le", "-"], capture_output=True, timeout=120)
    a = np.frombuffer(r.stdout, np.float32)
    return a if a.size else np.zeros(sr, np.float32)


def audio_emb(paths: list[Path], progress=lambda p, m: None) -> np.ndarray:
    import torch
    m, pr = _clap()
    out = []
    for i in range(0, len(paths), 16):
        wavs = [_load_audio(p) for p in paths[i:i + 16]]
        try:  # transformers รุ่นใหม่เปลี่ยนชื่อช่องจาก audios เป็น audio (เคยพังทั้งรอบ → เลือกเพลง/เสียงมั่ว)
            inp = pr(audio=wavs, sampling_rate=48000, return_tensors="pt")
        except (TypeError, ValueError):
            inp = pr(audios=wavs, sampling_rate=48000, return_tensors="pt")
        with torch.no_grad():
            out.append(_feat(m.get_audio_features(**{k: v.to(_dev()) for k, v in inp.items()})).float().cpu().numpy())
        progress(100 * min(len(paths), i + 16) / max(1, len(paths)), f"การ์ดจอฟังเสียง {min(len(paths), i + 16)}/{len(paths)}")
    return _norm(np.concatenate(out)) if out else np.zeros((0, 512), np.float32)


def audio_text_emb(texts: list[str]) -> np.ndarray:
    import torch
    m, pr = _clap()
    inp = pr(text=[t[:200] or "sound" for t in texts], return_tensors="pt", padding=True)
    with torch.no_grad():
        e = _feat(m.get_text_features(**{k: v.to(_dev()) for k, v in inp.items()})).float().cpu().numpy()
    return _norm(e)


# ---------------- 🧠 ติดตั้งจากหน้าเว็บ ----------------
def install() -> None:
    """torch (CUDA 12.8 รองรับการ์ด RTX 50) + transformers — รันเบื้องหลัง ดูความคืบหน้าที่ status()["install"]"""
    if INSTALL["status"] == "working":
        return
    INSTALL.update(status="working", log="เริ่มติดตั้ง…", started=time.time())

    def run():
        cmds = [[sys.executable, "-m", "pip", "install", "--upgrade", "torch", "torchvision",
                 "--index-url", "https://download.pytorch.org/whl/cu128"],
                [sys.executable, "-m", "pip", "install", "--upgrade", "transformers>=4.44", "accelerate"]]
        try:
            for c in cmds:
                INSTALL["log"] = "กำลังติดตั้ง " + (" ".join(c[4:6]))
                p = subprocess.Popen(c, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                     errors="replace")
                for line in p.stdout:  # type: ignore[union-attr]
                    line = line.strip()
                    if line:
                        INSTALL["log"] = line[-160:]
                if p.wait() != 0:
                    raise RuntimeError(INSTALL["log"])
            _fail.clear()
            INSTALL.update(status="done", log="ติดตั้งเสร็จ — ครั้งแรกที่ใช้จะดาวน์โหลดโมเดลอีก ~1.2 GB")
        except Exception as e:
            INSTALL.update(status="error", log=str(e)[-300:])
    threading.Thread(target=run, daemon=True).start()


COVER_GOOD = ("an epic dramatic action moment, vivid colors, sharp close-up", "an exciting highlight moment")
COVER_BAD = ("a blurry frame", "a menu, loading screen or a screen full of text", "a dark empty frame")


def cover_scores(paths: list[Path], emb=None) -> list[float] | None:
    """🧠 ภาพไหนเหมาะทำปก (เด็ด คมชัด สีสด ไม่ใช่หน้าเมนู/โหลด/มืด) — การ์ดจอไม่พร้อม → None"""
    if not paths or (not emb and not ready()):
        return None
    te, ie = emb or (text_emb, image_emb)
    E = ie(paths)
    g, b = te(list(COVER_GOOD)), te(list(COVER_BAD))
    return [float(x) for x in (E @ g.T).max(1) - (E @ b.T).max(1)]
