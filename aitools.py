"""🧰 ตัวเสริม AI ในคอมบอส: โหลดครั้งเดียว เก็บที่ jobs/_assets/_ai ใช้การ์ดจอ ไม่เสียค่าใช้จ่าย
ทุกไฟล์ตรวจลายนิ้วมือ (sha256) ก่อนใช้ — ไฟล์เสีย/ถูกเปลี่ยน = ไม่ใช้ · โหลดไม่ได้ = โปรแกรมทำแบบเดิม"""
from __future__ import annotations

import hashlib
import threading
import urllib.request
from pathlib import Path

# รหัส: (ชื่อที่บอสเห็น, ทำอะไรให้, [(ไฟล์, ขนาด, sha256, [ลิงก์สำรองตามลำดับ])])
TOOLS = {
    "stems": ("แยกเสียงคนออกจากเสียงฉาก", "ตอนพากย์ทับ ได้ยินเสียงฉากจริงเบาๆ", [
        ("bandit_plus_dnr.chpt", 148891175, "c48284779f7d1258a6527d3aaa18a532d45c1f506e2dcc25d5ab179a8c5e2573",
         ["https://github.com/ZFTurbo/Music-Source-Separation-Training/releases/download/v.1.0.3/model_bandit_plus_dnr_sdr_11.47.chpt"])]),
    "subclean": ("ลบซับฝัง", "ลบซับในคลิปต้นฉบับ ไม่เหลือแถบเบลอ", [
        ("big-lama.pt", 205803670, "7ba7aa7ac37a4d41fdbbeba3a2af7ead18058552997e3a3cd1a3b2210c9e6b4c",
         ["https://github.com/enesmsahin/simple-lama-inpainting/releases/download/v0.1.0/big-lama.pt"]),
        ("ppocr_det.onnx", 4745517, "d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9",
         ["https://huggingface.co/SWHL/RapidOCR/resolve/main/PP-OCRv4/ch_PP-OCRv4_det_infer.onnx"]),
        ("ppocr_rec.onnx", 10857958, "48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b",
         ["https://huggingface.co/SWHL/RapidOCR/resolve/main/PP-OCRv4/ch_PP-OCRv4_rec_infer.onnx"])]),
    "upscale": ("ทำรูปเล็กให้คม", "รูปจากเน็ตที่เล็กกว่าจอ คมขึ้นตอนเต็มจอ", [
        ("webphoto_4x.safetensors", 29590440, "9be0228f98156a100d6636d99b373ed2785b999723f9adc4cca504329ab157f2",
         ["https://huggingface.co/Phips/4xNomosWebPhoto_RealPLKSR/resolve/main/4xNomosWebPhoto_RealPLKSR.safetensors"])]),
    "depth": ("ภาพมีมิติ", "รูปนิ่งขยับแบบมีระยะใกล้ไกล", [
        ("depth_v2_small.onnx", 99373606, "d2b11a11c1d4a12b47608fa65a17ee9a4c605b55ee1730c8e3b526304f2562be",
         ["https://github.com/fabio-sim/Depth-Anything-ONNX/releases/download/v2.0.0/depth_anything_v2_vits.onnx"])]),
}
STATE: dict = {"status": "idle", "tool": "", "pct": 0, "log": ""}
_ok: dict[str, tuple] = {}


def folder() -> Path:
    import pipeline as P
    d = Path(P.AI_DIR)
    d.mkdir(parents=True, exist_ok=True)
    return d


def have(tool: str) -> bool:
    """ไฟล์ครบและขนาดตรง (ลายนิ้วมือตรวจตอนโหลดเสร็จแล้ว)"""
    fs = TOOLS[tool][2]
    try:
        return bool(fs) and all((folder() / n).stat().st_size == size for n, size, _, _ in fs)
    except OSError:
        return False


def _get(name: str, size: int, sha: str, urls: list[str], base: int, total: int) -> None:
    out, tmp = folder() / name, folder() / (name + ".part")
    err = ""
    for u in urls:
        try:
            h, got = hashlib.sha256(), 0
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "clip-app"}), timeout=60) as r, open(tmp, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    STATE.update(pct=round(100 * (base + got) / total), log=f"{(base + got) / 1e6:.0f}/{total / 1e6:.0f} MB")
            if got != size or h.hexdigest() != sha:
                raise RuntimeError(f"ไฟล์ {name} ไม่ตรงกับที่ตรวจไว้")
            tmp.replace(out)
            return
        except Exception as e:
            err = str(e)[-160:]
            tmp.unlink(missing_ok=True)
    raise RuntimeError(err or "โหลดไม่ได้")


def install(tools: list[str] | None = None) -> None:
    """โหลดตัวที่ยังไม่มี เบื้องหลัง"""
    if STATE["status"] == "working":
        return
    want = [t for t in (tools or TOOLS) if t in TOOLS and TOOLS[t][2] and not have(t)]
    STATE.update(status="working" if want else "done", tool="", pct=0 if want else 100, log="" if want else "มีครบแล้ว")
    if not want:
        return

    def run():
        try:
            todo = [(t, f) for t in want for f in TOOLS[t][2] if not ((folder() / f[0]).exists() and (folder() / f[0]).stat().st_size == f[1])]
            total, base = sum(f[1] for _, f in todo) or 1, 0
            for t, f in todo:
                STATE["tool"] = TOOLS[t][0]
                _get(*f, base, total)
                base += f[1]
            STATE.update(status="done", pct=100, log="โหลดครบแล้ว", tool="")
            print(f"🧰 โหลดตัวเสริมเสร็จ: {', '.join(TOOLS[t][0] for t in want)}")
        except Exception as e:
            STATE.update(status="error", log=str(e)[-200:])
            print("🧰 โหลดตัวเสริมไม่ได้:", str(e)[-200:])
    threading.Thread(target=run, daemon=True).start()


def status() -> dict:
    return {**STATE, "tools": [{"id": k, "name": v[0], "does": v[1], "mb": round(sum(f[1] for f in v[2]) / 1e6), "have": have(k)}
                               for k, v in TOOLS.items() if v[2]]}
