"""👀 ตาสำรองในคอมบอส (ฟรี ไม่ใช้โควตา) — AI ดูภาพผ่าน Ollama ใช้ตอน Gemini ล่ม/ช้า/โควตาหมด

ทำไมต้องมี: ล็อกของบอสเจอ Gemini 503/ตอบไม่ทัน 49 ครั้ง กระจุกช่วง 18:00 กับ 22:00 — ตอนนั้นโปรแกรมเคยวางรูปเรียงตามลำดับโดยไม่ดูภาพเลย
รุ่นที่ใช้: Qwen3.5 (อ่านภาพ + ภาษาไทย) 9B 6.6 GB ถ้าการ์ดจอ ≥ 7.5 GB · ไม่งั้น 4B 3.4 GB
⏱ ทุกคำถามมีเพดานเวลา · ไม่ได้ติดตั้ง/ไม่ทัน → โปรแกรมใช้คะแนนการ์ดจอ (smart.fit_matrix) แทน ไม่พัง
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.request

import pipeline as P

BIG, SMALL = "qwen3.5:9b", "qwen3.5:4b"
KNOWN = ("qwen3.5", "qwen3-vl", "qwen2.5vl", "gemma4", "minicpm-v", "llama3.2-vision")
INSTALL = {"status": "idle", "log": "", "pct": 0, "model": ""}
_M: dict = {"t": 0.0, "name": None, "all": []}


def model() -> str | None:
    """รุ่นดูภาพที่ติดตั้งแล้ว (เช็คทุก 60 วิ) · ตั้งเองได้ที่ OLLAMA_VISION"""
    if time.time() - _M["t"] < 60:
        return _M["name"]
    _M["t"], _M["name"] = time.time(), None
    try:
        with urllib.request.urlopen(f"{P.OLLAMA_URL}/api/tags", timeout=2) as r:
            names = [m.get("name", "") for m in json.loads(r.read()).get("models", [])]
    except Exception:
        _M["all"] = []
        return None
    _M["all"] = names
    want = os.environ.get("OLLAMA_VISION")
    order = ([want] if want else []) + [BIG, SMALL]
    _M["name"] = next((w for w in order if w in names), None) or \
        next((n for k in KNOWN for n in names if n.lower().startswith(k)), None)
    return _M["name"]


def status() -> dict:
    m = model()
    return {"model": m or "", "ready": bool(m), "ollama": bool(_M["all"]) or bool(P.ollama_model()), "install": dict(INSTALL)}


def _vram_gb() -> float:
    try:
        import torch
        return torch.cuda.get_device_properties(0).total_memory / 2**30 if torch.cuda.is_available() else 0.0
    except Exception:
        return 0.0


def install(name: str = "") -> None:
    """โหลดรุ่นดูภาพเบื้องหลัง (ไม่กระทบงานที่ทำอยู่) — ดูความคืบหน้าที่ status()["install"]"""
    if INSTALL["status"] == "working":
        return
    name = name or (BIG if _vram_gb() >= 7.5 else SMALL)
    INSTALL.update(status="working", log="เริ่มโหลด…", pct=0, model=name)

    def run():
        try:
            req = urllib.request.Request(f"{P.OLLAMA_URL}/api/pull", data=json.dumps({"model": name}).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=600) as r:
                for line in r:
                    d = json.loads(line)
                    if d.get("error"):
                        raise RuntimeError(d["error"])
                    if d.get("total"):
                        INSTALL.update(pct=round(100 * d.get("completed", 0) / d["total"]),
                                       log=f"{d.get('completed', 0) / 1e9:.1f}/{d['total'] / 1e9:.1f} GB")
                    else:
                        INSTALL["log"] = str(d.get("status") or "")[:120]
            _M["t"] = 0.0
            INSTALL.update(status="done", log="ติดตั้งเสร็จ", pct=100)
        except Exception as e:
            INSTALL.update(status="error", log=("ยังไม่ได้เปิด Ollama ในคอม" if "refused" in str(e).lower() or "10061" in str(e) else str(e))[-200:])
    threading.Thread(target=run, daemon=True).start()


def ready() -> bool:
    return bool(model()) and not P._gpu_busy_painting()


def free() -> None:
    """คืนการ์ดจอทันที (ก่อนขั้นวาดภาพ/การ์ดจอเลือกภาพ) — ไม่ได้โหลดอยู่ก็ไม่มีผล"""
    if not _M["name"]:
        return
    try:
        req = urllib.request.Request(f"{P.OLLAMA_URL}/api/generate", data=json.dumps({"model": _M["name"], "keep_alive": 0}).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=8).read()
    except Exception as e:
        print("คืนการ์ดจอจากตาสำรองไม่ได้:", str(e)[:100])


def ask(prompt: str, parts: list | None = None, timeout: float = 60, name: str = "", keep: str = "60s") -> str:
    """ถามพร้อมภาพ · parts รูปแบบเดียวกับที่ส่ง Gemini ({"text"} / {"inline_data"}) · ข้อความก่อนภาพ = ป้ายของภาพนั้น"""
    name = name or model() or ""
    if not name:
        raise RuntimeError("ยังไม่ได้ติดตั้งตาสำรองในคอม")
    t0, msgs, label = time.time(), [], []
    for p in parts or []:
        if p.get("text"):
            label.append(p["text"])
        elif p.get("inline_data"):
            if not str(p["inline_data"].get("mime_type", "")).startswith("image/"):
                raise RuntimeError("ตาสำรองดูได้เฉพาะภาพนิ่ง")
            msgs.append({"role": "user", "content": "\n".join(label) or "Picture:", "images": [p["inline_data"]["data"]]})
            label = []
    msgs.append({"role": "user", "content": "\n".join(label + [prompt])})
    n_img = sum(1 for m in msgs if m.get("images"))
    ctx = min(16384, max(4096, 1 << (len(prompt) + sum(map(len, label)) + 600 * n_img + 1500).bit_length()))
    d = {"model": name, "stream": False, "think": False, "format": "json", "keep_alive": keep, "messages": msgs,
         "options": {"num_ctx": ctx, "temperature": 0.1}}
    req = urllib.request.Request(f"{P.OLLAMA_URL}/api/chat", data=json.dumps(d).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=max(5, timeout)) as r:
        out = json.loads(r.read())["message"]["content"]
    print(f"⏱ 👀 ตาสำรอง {name} {f'ดู {n_img} ภาพ' if n_img else 'ตอบคำถาม'} {time.time() - t0:.0f} วิ")
    return P._ollama_clean(out)
