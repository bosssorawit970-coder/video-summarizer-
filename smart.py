"""🧠 สมองการ์ดจอ — ใช้การ์ดจอ NVIDIA ในเครื่องบอส "ดู" ภาพ และ "ฟัง" เสียงจริง (ไม่ต้องส่งขึ้นเน็ต ไม่เสียค่า API)

- CLIP (openai/clip-vit-base-patch32 ~600 MB): ให้คะแนนว่าภาพ/เฟรมวิดีโอ ตรงกับคำค้นภาษาอังกฤษแค่ไหน
- 👁 SigLIP2 (google/siglip2-base-patch16-384 ~1.5 GB): ให้คะแนนภาพ↔ประโยค อ่าน "ภาษาไทย" ได้ตรงๆ — ใช้จับคู่/ตรวจภาพทุกโหมด
  (วัดจากภาพ 300 ใบ: เลือกภาพที่ตรงประโยคไทยจาก 20 ใบ CLIP เดิมถูก 14% · ตัวนี้ถูก 80% · อังกฤษ 94% → 98%)
- CLAP (laion/clap-htsat-unfused ~600 MB): ให้คะแนนว่าไฟล์เสียง ตรงกับคำบรรยายภาษาอังกฤษแค่ไหน

ต้องมี torch (รุ่น CUDA 12.8 สำหรับการ์ด RTX 50) + transformers — ติดตั้งจากหน้าเว็บได้ (ปุ่ม 🧠 ติดตั้ง)
ไม่มี/โหลดไม่ขึ้น → ready() = False แล้วโปรแกรมใช้วิธีเดิม (Gemini / ตามหมวด) ไม่พัง
"""
from __future__ import annotations

import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

CLIP_ID = "openai/clip-vit-base-patch32"
EYE_ID = "google/siglip2-base-patch16-384"
# คะแนนดิบของ SigLIP2 คนละสเกลกับ CLIP → แปลงให้เกณฑ์เดิมในโปรแกรม (0.24 = อาจไม่ตรง) ใช้ต่อได้
# (วัดจาก 300 ภาพ: ตรง 0.132 / ไม่เกี่ยว -0.038 → 0.284 / 0.135 เท่า CLIP พอดี)
EYE_A, EYE_B = 0.876, 0.168
CLAP_ID = "laion/clap-htsat-unfused"
_THAI = re.compile(r"[ก-๙]")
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


_FETCH: dict = {}


def _have(mid: str) -> bool:
    try:
        from huggingface_hub import try_to_load_from_cache as f
        return all(isinstance(f(mid, n), str) for n in ("model.safetensors", "config.json", "tokenizer_config.json"))
    except Exception:
        return True  # เช็กไม่ได้ → ให้ตัวโหลดปกติจัดการ


def _fetch(mid: str) -> None:
    if _FETCH.get(mid):
        return
    _FETCH[mid] = "working"

    def run():
        try:
            from huggingface_hub import snapshot_download
            t0 = time.time()
            print(f"👁 กำลังโหลด {mid} (~1.5 GB) เบื้องหลัง — โหลดครั้งเดียว")
            snapshot_download(mid)
            _FETCH[mid] = "done"
            print(f"👁 โหลด {mid} เสร็จ {time.time() - t0:.0f} วิ")
        except Exception as e:
            _FETCH.pop(mid, None)
            print("👁 โหลดตัวดูภาพไม่ได้ (จะลองใหม่รอบหน้า):", str(e)[-150:])
    threading.Thread(target=run, daemon=True).start()


def _eye():
    """👁 ตัวดูภาพที่อ่านไทยได้ · โหลดไม่ได้ (เน็ตหลุด/ดิสก์เต็ม) → None แล้วใช้ CLIP เดิม ไม่พัง"""
    if "eye" not in _models and "eye" not in _fail and not _have(EYE_ID):
        _fetch(EYE_ID)  # ยังไม่เคยโหลด (~1.5 GB) → โหลดเบื้องหลัง ระหว่างนี้ใช้ CLIP เดิม งานไม่ต้องรอ
        return None
    with _lock:
        if "eye" not in _models and "eye" not in _fail:
            try:
                import torch
                from transformers import AutoModel, AutoProcessor
                t0 = time.time()
                m = AutoModel.from_pretrained(EYE_ID, torch_dtype=torch.float16 if _dev() == "cuda" else torch.float32)
                _models["eye"] = (m.to(_dev()).eval(), AutoProcessor.from_pretrained(EYE_ID))
                print(f"👁 โหลดตัวดูภาพ SigLIP2 (อ่านไทยได้) {time.time() - t0:.0f} วิ")
            except Exception as e:
                _fail["eye"] = str(e)[-300:]
                print("👁 โหลด SigLIP2 ไม่ได้ ใช้ CLIP เดิม:", str(e)[-160:])
        return _models.get("eye")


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


def _scale(x: np.ndarray) -> np.ndarray:
    """เติมมิติคงที่ให้ผลคูณ (dot) ออกมาเป็นคะแนนสเกลเดียวกับ CLIP พอดี — โค้ดที่ใช้ E @ Q.T ไม่ต้องแก้"""
    x = _norm(x) * EYE_A ** 0.5
    return np.concatenate([x, np.full((len(x), 1), EYE_B ** 0.5, np.float32)], axis=1)


def eye_text(texts: list[str]) -> np.ndarray:
    """ประโยค (ไทย/อังกฤษ) → เวกเตอร์ เอาไปคูณกับ eye_image ได้คะแนนความตรง (สเกลเดียวกับ CLIP)"""
    import torch
    got = _eye()
    if not got:
        return text_emb(texts)
    m, pr = got
    out = []
    for i in range(0, len(texts), 64):
        inp = pr(text=[(t[:400] or "a photo").lower() for t in texts[i:i + 64]], return_tensors="pt",
                 padding="max_length", max_length=64, truncation=True)
        with torch.no_grad():
            out.append(_feat(m.get_text_features(**{k: v.to(_dev()) for k, v in inp.items()})).float().cpu().numpy())
    return _scale(np.concatenate(out)) if out else np.zeros((0, 769), np.float32)


_SEEN: dict = {}  # ภาพที่ดูไปแล้ว (ไฟล์+เวลาแก้ไข) → ไม่ต้องดูซ้ำ ขั้นตรวจภาพจึงแทบไม่กินเวลาเพิ่ม


def _px384(f):
    """ภาพ → 384×384 แบบเดียวกับตัวเตรียมภาพของ SigLIP2 (ย่อเอง เร็วกว่า ทำพร้อมกันหลายเธรดได้)"""
    from PIL import Image
    try:
        with Image.open(f) as im:
            a = np.asarray(im.convert("RGB").resize((384, 384), Image.BILINEAR), np.float32)
    except Exception:
        a = np.zeros((384, 384, 3), np.float32)
    return (a / 127.5 - 1).transpose(2, 0, 1)


def eye_image(paths: list[Path], progress=lambda p, m: None, fast: bool = False) -> np.ndarray:
    import torch
    from PIL import Image
    got = _eye()
    if not got:
        return image_emb(paths, progress)
    m, pr = got

    def key(p):
        try:
            st = Path(p).stat()
            return str(p), st.st_mtime_ns, st.st_size
        except OSError:
            return str(p), 0, 0
    keys = [key(p) for p in paths]
    todo = [k for k in dict.fromkeys(keys) if k not in _SEEN]
    B = 16
    if fast and todo:  # 🚀 หลายพันภาพ (เลือกฉากจากหลายตอน): อ่าน/ย่อภาพล่วงหน้าพร้อมกัน การ์ดจอไม่ต้องรอ
        from concurrent.futures import ThreadPoolExecutor
        B, dt = 32, next(m.parameters()).dtype
        with ThreadPoolExecutor(6) as ex:
            nxt = None
            for i in range(0, len(todo), B):
                cur = nxt or [ex.submit(_px384, k[0]) for k in todo[i:i + B]]
                nxt = [ex.submit(_px384, k[0]) for k in todo[i + B:i + 2 * B]]
                px = torch.from_numpy(np.stack([f.result() for f in cur])).to(_dev(), dtype=dt)
                with torch.no_grad():
                    e = _norm(_feat(m.get_image_features(pixel_values=px)).float().cpu().numpy())
                for k, v in zip(todo[i:i + B], e):
                    _SEEN[k] = v
                progress(100 * min(len(todo), i + B) / len(todo), f"การ์ดจอดูภาพ {min(len(todo), i + B)}/{len(todo)}")
        todo = []
    for i in range(0, len(todo), B):
        ims = []
        for k in todo[i:i + B]:
            try:
                with Image.open(k[0]) as im:
                    im.draft("RGB", (1024, 1024))
                    ims.append(im.convert("RGB").copy())
            except Exception:
                ims.append(Image.new("RGB", (384, 384)))
        inp = pr(images=ims, return_tensors="pt")
        with torch.no_grad():
            px = inp["pixel_values"].to(_dev(), dtype=next(m.parameters()).dtype)
            e = _norm(_feat(m.get_image_features(pixel_values=px)).float().cpu().numpy())
        for k, v in zip(todo[i:i + B], e):
            _SEEN[k] = v
        progress(100 * min(len(todo), i + B) / max(1, len(todo)), f"การ์ดจอดูภาพ {min(len(todo), i + B)}/{len(todo)}")
    out = _scale(np.stack([_SEEN[k] for k in keys])) if keys else np.zeros((0, 769), np.float32)
    while len(_SEEN) > 4000:
        _SEEN.pop(next(iter(_SEEN)))
    return out


def fit_matrix(scenes: list[dict], files: list[Path], cap: float = 25.0) -> np.ndarray | None:
    """👁 (ฉาก, ภาพ) → คะแนนความตรง (สเกลเดียวกันทั้งโปรแกรม: < 0.22 = น่าจะไม่ตรง) · การ์ดจอไม่พร้อม = None
    รวม 3 เสียง: SigLIP2 อ่านบทไทย + SigLIP2 อ่านคำบรรยายภาพ + CLIP เดิมอ่านคำบรรยายภาพ
    (วัดจริง: ภาพ 300 ใบ แบบเดิม 70% → 88% · งานของบอส 3 คลิป 26 ฉาก เดิม 22 → 23)"""
    if not scenes or not files or not ready():
        return None
    th = [str(s.get("narration") or s.get("text") or "")[:300] for s in scenes]
    en = [str(s.get("image") or s.get("search") or s.get("show") or "")[:300] for s in scenes]
    t0 = time.time()
    if not _eye():
        q = [e if e.strip() and not _THAI.search(e) else "a photo" for e in en]
        return text_emb(q) @ image_emb(files).T
    E = eye_image(files)
    T, V = eye_text(th) @ E.T, eye_text(en) @ E.T
    has_t = np.array([bool(t.strip()) for t in th])
    has_v = np.array([bool(t.strip()) for t in en])
    has_e = np.array([bool(t.strip()) and not _THAI.search(t) for t in en])
    out = np.where(has_v[:, None], np.where(has_t[:, None], 0.6 * V + 0.4 * T, V), T)
    if has_e.any() and time.time() - t0 < cap:
        C = text_emb([e if h else "a photo" for e, h in zip(en, has_e)]) @ image_emb(files).T
        out = np.where(has_e[:, None], np.where(has_t[:, None], 0.3 * C + 0.4 * V + 0.3 * T, 0.45 * C + 0.55 * V), out)
    return out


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
