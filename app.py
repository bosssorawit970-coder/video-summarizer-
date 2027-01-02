"""
เว็บแอปสรุปคลิปวิดีโอ + ตัดต่อ + พากย์เสียงไทย
รัน:  python app.py   แล้วเปิด http://localhost:8000
"""
from __future__ import annotations

import asyncio
import io
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import shutil
import threading
import time
import traceback
import urllib.parse
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

BASE = Path(__file__).resolve().parent

# settings.txt ที่สร้างไว้นานแล้ว → เติมหัวข้อคีย์ใหม่จาก settings-example.txt ให้เอง (ค่าเดิมไม่แตะ)
try:
    _st, _ex = BASE / "settings.txt", BASE / "settings-example.txt"
    if _st.exists() and _ex.exists():
        _cur = _st.read_text(encoding="utf-8-sig", errors="replace")
        _have = {l.split("=", 1)[0].strip().lstrip("#").strip() for l in _cur.splitlines() if "=" in l}
        _add, _lines = [], _ex.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        for _k, _l in enumerate(_lines):
            if "=" in _l and not _l.strip().startswith("#") and _l.split("=", 1)[0].strip() not in _have:
                if _k and _lines[_k - 1].strip().startswith("#"):
                    _add.append(_lines[_k - 1])
                _add.append(_l.split("=", 1)[0].strip() + "=")
        if _add:
            _st.write_text(_cur.rstrip("\n") + "\n\n" + "\n".join(_add) + "\n", encoding="utf-8")
            print("เพิ่มหัวข้อใหม่ใน settings.txt:", ", ".join(a.split("=")[0] for a in _add if "=" in a and not a.startswith("#")))
except Exception as _e:
    print("เติมหัวข้อใน settings.txt ไม่ได้:", _e)

# โหลดค่าจากไฟล์ตั้งค่า (ใช้บนคอม): "ตั้งค่า.txt" / settings.txt / .env  — รูปแบบ ชื่อ=ค่า บรรทัดละค่า
for _name in ("ตั้งค่า.txt", "settings.txt", ".env"):
    env_file = BASE / _name
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                v = "".join(v.split()).strip('"\'') if k.strip().endswith("_KEY") else v.strip().strip('"')
                if v:
                    os.environ.setdefault(k.strip(), v)
# คีย์ Gemini ที่เผลอวางในช่อง ANTHROPIC_API_KEY (คีย์ Claude ขึ้นต้น sk-ant- เสมอ)
_ak = os.environ.get("ANTHROPIC_API_KEY", "")
if _ak and not _ak.startswith("sk-ant") and not os.environ.get("GEMINI_API_KEY"):
    os.environ["GEMINI_API_KEY"] = os.environ.pop("ANTHROPIC_API_KEY")

import pipeline as P  # noqa: E402 (ต้องโหลด .env ก่อน)
import game as G  # noqa: E402
import imagegen  # noqa: E402
import story as ST  # noqa: E402
import voice as V  # noqa: E402
import graphics as G2  # noqa: E402
import source as SRC  # noqa: E402
import product as PR  # noqa: E402
import motion as MO  # noqa: E402
import cover as CV  # noqa: E402
import mascot as MS  # noqa: E402
import opinion as OPN  # noqa: E402
import sayname as SAY  # noqa: E402
import puppet as PUP  # noqa: E402
import showmatch as SH  # noqa: E402
import aitools as AT  # noqa: E402
import upscale as UP  # noqa: E402
import breath as BR  # noqa: E402
import earcheck as EC  # noqa: E402
import series as SR  # noqa: E402
import sfxpro as SP  # noqa: E402
import musiclib as ML  # noqa: E402
import variety as VR  # noqa: E402

JOBS_DIR = Path(os.environ.get("JOBS_DIR", BASE / "jobs")).resolve()
JOBS_DIR.mkdir(parents=True, exist_ok=True)
POST_DIR = JOBS_DIR / "_posts"  # 📣 รูปประกอบโพสต์
THUMB_DIR = JOBS_DIR / "_thumbs"  # 🎨 ปกคลิปยาว (ภาพวาด AI + ตัวหนังสือ)
KEYS_FILE = JOBS_DIR / ".keys.json"  # คีย์ที่ใส่ผ่านหน้าโปรแกรม (ElevenLabs) — อยู่ในโฟลเดอร์งาน (Colab = Drive) ไม่ขึ้น GitHub
try:
    for _k, _v in json.loads(KEYS_FILE.read_text("utf-8")).items():
        if _v and _k.endswith("_KEY"):
            os.environ.setdefault(_k, _v)
except Exception:
    pass


APP_PIN = (os.environ.get("APP_PIN") or "").strip()


def _pin_sig(tok: str) -> str:
    """เปลี่ยน PIN ในตั้งค่า → บัตรผ่านเดิมในมือถือใช้ไม่ได้"""
    return hmac.new(tok.encode(), APP_PIN.encode(), "sha256").hexdigest()


def _tunnel_keys() -> tuple[str, str]:
    """บัตรผ่านในมือถือ + กุญแจในลิงก์ ntfy: ใช้ต่อได้เท่าที่ลิงก์มือถือเดิมยังอยู่ · ลิงก์ใหม่ = สุ่มใหม่"""
    import phonelink as PL
    d = PL.load(_TUNNEL)
    if d.get("url") and PL.alive(d.get("pid")) and d.get("pin") == _pin_sig(str(d.get("tok") or "")) and len(str(d.get("tok") or "")) >= 40 and len(str(d.get("key") or "")) >= 24:
        return str(d["tok"]), str(d["key"])
    return secrets.token_hex(24), secrets.token_urlsafe(24)


_TUNNEL = Path(__file__).resolve().parent / ".tools" / "tunnel.json"
PIN_TOKEN, PHONE_KEY = _tunnel_keys()  # ห้ามพิมพ์ลง log

executor = ThreadPoolExecutor(max_workers=1)  # ทำทีละงาน ไม่ให้เครื่องอืด
jobs: dict[str, dict] = {}
lock = threading.Lock()


def job_dir(jid: str) -> Path:
    return JOBS_DIR / jid


class JobCancelled(Exception):
    pass


def save(jid: str, **changes) -> None:
    # ผู้ใช้กดยกเลิก → หยุดงานตรงจุดรายงานความคืบหน้าถัดไป
    if jobs.get(jid, {}).get("cancel") and not ({"status", "capcut", "fb", "ccd", "cutcc", "retime", "sfoot", "simg", "cut", "scut", "foot", "gshorts", "realst", "preview_progress", "cancel"} & changes.keys()):
        raise JobCancelled("ยกเลิกแล้ว")
    with lock:  # มีหลายเธรดเขียนพร้อมกัน (ถอดเสียง + วิดีโอตัวอย่าง)
        _done_watch(jid, changes)
        _timeline(jobs[jid], changes)
        m = changes.get("message")
        if isinstance(m, str) and m and re.sub(r" · ⏱ .*$", "", m) != re.sub(r" · ⏱ .*$", "", str(jobs[jid].get("message") or "")):
            print(f"[{jid}] {m}")  # 📝 ลง _log.txt พร้อมเวลา → รู้ว่าแต่ละขั้นย่อยใช้เวลาเท่าไร
        jobs[jid].update(changes, updated=time.time())
        f = job_dir(jid) / "job.json"
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(jobs[jid], ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)


# ⏱ บันทึกเวลาแต่ละขั้นของทุกงาน (เปลี่ยนขั้น/สถานะ/งานย่อย → จดเวลา) — ช้าที่ไหนรู้ทันที ไม่ต้องเดา
SUBTASKS = ("cut", "scut", "capcut", "fb", "foot", "gshorts", "review", "ccd", "simg", "sfoot", "retime", "cutcc", "realst")


def _timeline(j: dict, ch: dict) -> None:
    tl = j.setdefault("timeline", [])
    now = round(time.time(), 1)
    st, step = ch.get("status", j.get("status")), ch.get("step", j.get("step"))
    if "status" in ch or "step" in ch:
        k = f"{st}:{step}" if st in ("queued", "analyzing", "rendering") else str(st)
        if not tl or tl[-1].get("k") != k:
            tl.append({"k": k, "t": now})
    for name in SUBTASKS:
        v = ch.get(name)
        if isinstance(v, dict) and v.get("status"):
            k = f"{name}:{v['status']}"
            if not any(e.get("k") == k and now - e["t"] < 2 for e in tl[-3:]) and \
                    not (tl and tl[-1].get("k") == k):
                tl.append({"k": k, "t": now})
    if len(tl) > 300:
        del tl[:len(tl) - 300]


STEP_TH = {"queued": "รอคิว", "download": "โหลดคลิป", "transcribe": "ถอดเสียง", "plan": "เขียนบท/แบ่งฉาก",
           "images": "หาภาพ/วาดภาพ", "render": "ตัดต่อ+พากย์", "preview": "ทำวิดีโอตัวอย่าง", "shots": "แบ่งช็อต",
           "cut": "ตัดต่อคลิปยาว", "scut": "ตัด Shorts", "capcut": "ส่งออก CapCut", "fb": "เวอร์ชัน Facebook",
           "foot": "หาคลิปประกอบ", "gshorts": "Shorts เกม", "review": "ตรวจคลิป", "ccd": "CapCut ภาพดิบ",
           "simg": "หาภาพแทนภาพซ้ำ", "sfoot": "แทรกวิดีโอ", "retime": "ฟังเสียงใหม่", "cutcc": "CapCut คลิปยาว", "realst": "ใส่เสียงจากลิงก์"}


def timing(j: dict) -> list[tuple[str, float]]:
    """timeline → [(ชื่อขั้น, วินาที)] เฉพาะช่วงที่โปรแกรมทำงาน (ไม่นับเวลาที่รอบอสตรวจบท)"""
    tl = j.get("timeline") or []
    out: list[tuple[str, float]] = []
    open_sub: dict[str, float] = {}
    main = [e for e in tl if ":" not in e["k"] or e["k"].split(":")[0] in ("queued", "analyzing", "rendering")
            or e["k"] in ("review", "done", "error", "cancelled")]
    for a, b in zip(main, main[1:]):
        st, _, step = a["k"].partition(":")
        if st in ("queued", "analyzing", "rendering"):
            out.append((STEP_TH.get(step, step or st), b["t"] - a["t"]))
    for e in tl:
        name, _, st = e["k"].partition(":")
        if name in SUBTASKS:
            if st in ("working", "queued"):
                open_sub.setdefault(name, e["t"])
            elif name in open_sub:
                out.append((STEP_TH.get(name, name), e["t"] - open_sub.pop(name)))
    merged: dict[str, float] = {}
    for k, v in out:  # ขั้นเดียวกันหลายรอบ (สร้างใหม่) → รวม
        merged[k] = merged.get(k, 0) + v
    return [(k, round(v, 1)) for k, v in merged.items()]


# 🔔 งานเสร็จ/พัง → เด้งแจ้งเตือนเข้ามือถือ (ntfy ช่องเดียวกับลิงก์เปิดโปรแกรม)
NOTIFY_TASKS = {"status": "", "cut": "ตัดต่อคลิปยาว", "gshorts": "Shorts", "capcut": "ส่งออก CapCut",
                "scut": "Shorts จากคลิปยาว", "foot": "หาคลิปประกอบ", "fb": "คลิป Facebook", "review": "ตรวจคลิปอัตโนมัติ"}
PREFS_FILE = JOBS_DIR / "_assets" / "prefs.json"


def _prefs() -> dict:
    try:
        return json.loads(PREFS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _done_watch(jid: str, changes: dict) -> None:
    j = jobs.get(jid) or {}
    for k, label in NOTIFY_TASKS.items():
        if k not in changes:
            continue
        new = changes[k] if k == "status" else (changes[k] or {}).get("status")
        old = j.get(k) if k == "status" else (j.get(k) or {}).get("status")
        if new == old or old not in ("analyzing", "rendering", "queued", "working"):
            continue
        if new not in ("done", "error", "review"):
            continue
        if k == "status" and new == "done" and (j.get("opts") or {}).get("auto_cut"):
            continue  # คลิปยาวแบบกดครั้งเดียว: ยังเหลือขั้นตัดต่อ → แจ้งตอนคลิปเสร็จจริง
        what = label or ("วิเคราะห์ — รอบอสตรวจบท" if new == "review" else "ทำคลิป")
        msg = (changes.get("message") if k == "status" else (changes[k] or {}).get("message")) or ""
        name = changes.get("name") or j.get("name") or "งาน"
        q_ = (changes.get("qc") or j.get("qc")) if k == "status" else (changes[k] or {}).get("qc")
        vid = None
        if new == "done":
            vid = job_dir(jid) / ("final.mp4" if k == "cut" else "output.mp4" if k == "status" else "_none_")
        weak = ((changes.get("plan") or j.get("plan") or {}).get("match_weak") or []) if k == "status" else []
        threading.Thread(target=_push_done, args=(jid, name, what, new != "error", msg, q_, vid, weak), daemon=True).start()
    # 👀 คลิปยาวทำเสร็จ → ตรวจคลิปให้เองทันที (บอสไม่ต้องนั่งกด) แล้วแจ้งคะแนนเข้ามือถือ
    if changes.get("status") == "done" and j.get("status") in ("rendering", "analyzing", "queued") \
            and (j.get("opts") or {}).get("longform") and _prefs().get("auto_review", True) is not False \
            and (j.get("review") or {}).get("status") != "working":
        def _go():
            try:
                if (jobs.get(jid) or {}).get("status") == "done" and (job_dir(jid) / "output.mp4").exists():
                    save(jid, review={"status": "working", "progress": 0, "message": "ตรวจอัตโนมัติ"})
                    do_review(jid)
            except Exception:
                traceback.print_exc()
        threading.Timer(4.0, lambda: executor.submit(_go)).start()


def _run_qc(jid: str, out: Path, scenes: list[dict] | None = None) -> dict | None:
    """🩺 ตรวจคลิปที่ทำเสร็จ (จอดำ/ภาพค้าง/เสียงหาย/ดังเกิน/ภาพซ้ำ) — พังก็ไม่กระทบงาน"""
    try:
        import qc as QC
        if jid in jobs:
            save(jid, message="🩺 ตรวจคลิปก่อนส่ง (จอดำ/ภาพค้าง/เสียงหาย)")
        q = QC.check(out, scenes)
        print(QC.summary(q, 10))
        return q
    except Exception as e:
        print("ตรวจคลิปไม่ได้:", str(e)[-150:])
        return None


def _push_done(jid: str, name: str, what: str, ok: bool, msg: str, q_: dict | None = None,
               vid: Path | None = None, weak: list | None = None) -> None:
    if _prefs().get("notify", True) is False:
        return
    import urllib.request
    try:
        url = (PHONE.get("url") or "").rstrip("/")
        title = f"{'✅' if ok else '❌'} {what}{'' if 'รอ' in what else (' เสร็จแล้ว' if ok else ' ไม่สำเร็จ')}"
        body = f"{name}" + (f"\n{msg[:200]}" if (not ok or what.startswith("ตรวจ")) and msg else "")
        try:
            import qc as QC
            if ok and q_:
                body += "\n" + QC.summary(q_, 3)[:300]
        except Exception:
            pass
        if ok and weak:
            body += "\n🎯 ภาพอาจไม่ตรงบท: ฉาก " + ", ".join(map(str, weak[:12])) + " — เปิดงาน → แก้บทแล้วสร้างใหม่ → กด 🔁 ในฉากนั้น"
        h = {"Title": "Sarup Clip", "Tags": "white_check_mark" if ok else "x", "Priority": "default" if ok else "high"}
        if url:
            h["Click"] = _phone_link(url, jid)
        sheet = None
        if ok and vid and Path(vid).is_file():  # 🖼 ภาพจากคลิป 6 ภาพ ดูในแจ้งเตือนได้เลย ไม่ต้องเปิดวิดีโอ (เพดาน 40 วิ · ทำหลังคลิปเสร็จ ไม่เพิ่มเวลาทำคลิป)
            try:
                import qc as QC
                sheet = QC.contact_sheet(Path(vid), job_dir(jid) / "preview_sheet.jpg")
            except Exception as e:
                print("  (ทำภาพตัวอย่างแจ้งเตือนไม่ได้:", str(e)[:80], ")")
        if sheet:
            from urllib.parse import urlencode
            qs = urlencode({"message": f"{title}\n{body}", "filename": "preview.jpg"})
            req = urllib.request.Request(f"https://ntfy.sh/{_phone_topic()}?{qs}", data=sheet.read_bytes(), headers=h, method="PUT")
            try:
                urllib.request.urlopen(req, timeout=30).read()
                return
            except Exception as e:
                print("  (ส่งภาพตัวอย่างไม่ได้ ส่งแค่ข้อความ:", str(e)[:80], ")")
        req = urllib.request.Request(f"https://ntfy.sh/{_phone_topic()}", data=f"{title}\n{body}".encode(), headers=h)
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as e:
        print("  (แจ้งเตือนมือถือไม่ได้:", str(e)[:80], ")")


def _work(d: Path, name: str = "work") -> Path:
    """โฟลเดอร์ทำงานชั่วคราว — งานเก็บใน Google Drive (Colab) → ทำงานบนดิสก์เครื่องแทน
    (Drive เขียนไฟล์เล็กๆ ถี่ๆ แล้วไฟล์/โฟลเดอร์หายกลางทางได้ → "No such file or directory") ผลลัพธ์สุดท้ายยังเก็บใน Drive"""
    if str(JOBS_DIR).startswith("/content/drive"):
        p = Path("/content/sc_work") / d.name / name
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
    return d / name


def load_existing() -> None:
    for f in JOBS_DIR.glob("*/job.json"):
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if j.get("status") in ("queued", "analyzing", "rendering"):
            j.update(status="error", message="งานถูกหยุดเพราะปิดโปรแกรมระหว่างทำ")
        if (j.get("capcut") or {}).get("status") == "working":
            j["capcut"] = {"status": "error", "message": "ถูกหยุดกลางทาง ลองส่งออกใหม่"}
        if (j.get("fb") or {}).get("status") == "working":
            j["fb"] = {"status": "error", "message": "ถูกหยุดกลางทาง ลองทำใหม่"}
        if (j.get("ccd") or {}).get("status") == "working":
            j["ccd"] = {"status": "error", "message": "ถูกหยุดกลางทาง ลองทำใหม่"}
        if (j.get("cutcc") or {}).get("status") == "working":
            j["cutcc"] = {"status": "error", "message": "ถูกหยุดกลางทาง ลองทำใหม่"}
        if (j.get("retime") or {}).get("status") == "working":
            j["retime"] = {"status": "error", "message": "ถูกหยุดกลางทาง ลองทำใหม่"}
        if (j.get("sfoot") or {}).get("status") == "working":
            j["sfoot"] = {"status": "error", "message": "ถูกหยุดกลางทาง ลองทำใหม่"}
        if (j.get("simg") or {}).get("status") == "working":
            j["simg"] = {"status": "error", "message": "ถูกหยุดกลางทาง ลองทำใหม่"}
        if (j.get("review") or {}).get("status") == "working":
            j["review"] = {"status": "error", "message": "ถูกหยุดกลางทาง ลองตรวจใหม่"}
        if (j.get("cut") or {}).get("status") == "working" or \
                ((j.get("opts") or {}).get("auto_cut") and j.get("status") == "done" and not j.get("cut")):
            j["cut"] = {"status": "error", "message": "ถูกหยุดกลางทาง ลองทำใหม่"}
        if (j.get("scut") or {}).get("status") == "working":
            j["scut"] = {"status": "error", "message": "ถูกหยุดกลางทาง ลองทำใหม่"}
        if (j.get("gshorts") or {}).get("status") == "working":
            j["gshorts"] = {"status": "error", "message": "ถูกหยุดกลางทาง ลองทำใหม่"}
        if (j.get("foot") or {}).get("status") == "working":
            j["foot"] = {"status": "error", "message": "ถูกหยุดกลางทาง ลองทำใหม่"}
        jobs[j["id"]] = j


def provider_available(p: str) -> bool:
    if p == "claude":
        return bool(os.environ.get("ANTHROPIC_API_KEY"))
    if p == "gemini":
        return bool(os.environ.get("GEMINI_API_KEY"))
    if p == "ollama":
        try:
            import urllib.request
            urllib.request.urlopen(f"{P.OLLAMA_URL}/api/tags", timeout=1.5)
            return True
        except Exception:
            return False
    return True


# ───────────────────────── งานเบื้องหลัง ─────────────────────────

def fail_job(jid: str, e: Exception) -> None:
    if isinstance(e, JobCancelled):
        save(jid, status="cancelled", message="ยกเลิกแล้ว", cancel=False)
        return
    traceback.print_exc()
    save(jid, status="error", message=P.error_text(e), detail=traceback.format_exc()[-1500:])


def do_analyze(jid: str) -> None:
    d, j = job_dir(jid), jobs[jid]
    if j.get("status") == "cancelled":
        return
    try:
        if j["opts"].get("mode") == "shots":
            return do_shots(jid)
        if j["opts"].get("mode") == "story":
            plan = analyze_story(jid)
            finish_analyze(jid, plan)
            return
        if j.get("url") and not j.get("source"):
            save(jid, status="analyzing", step="download", progress=0, message="กำลังอ่านข้อมูลจากลิงก์")
            path, title = P.download_url(j["url"], d, lambda pct, msg: save(
                jid, step="download", progress=pct, message=msg))
            save(jid, source=path.name, name=title)
        src = d / j["source"]
        info = P.probe(src)
        if not info["has_video"]:
            raise RuntimeError("ไฟล์นี้ไม่มีภาพวิดีโอ")
        save(jid, status="analyzing", duration=info["duration"],
             step="extract", progress=2, message="แยกเสียงจากวิดีโอ")
        # วิดีโอตัวอย่างใช้แค่ในหน้าตรวจบท → โหมดอัตโนมัติไม่ต้องทำ
        # และทำคู่ขนานไปกับการถอดเสียง ไม่ต้องรอ
        if not j["opts"].get("auto") and P.needs_preview(info):
            threading.Thread(target=build_preview, args=(jid, src, info["duration"]),
                             daemon=True).start()
        if j["opts"].get("mode") == "game":
            plan = analyze_game(jid, src, info)
        else:
            plan = analyze_talk(jid, src, info)
        finish_analyze(jid, plan)
    except Exception as e:
        fail_job(jid, e)
    finally:
        if j.get("batch"):
            check_batch(j["batch"])


def finish_analyze(jid: str, plan: dict) -> None:
    j = jobs[jid]
    if j["opts"].get("auto"):
        save(jid, plan=plan, render_opts=j["opts"]["render"], status="rendering",
             step="render", progress=0, message="เริ่มตัดต่ออัตโนมัติ")
        do_render(jid)
        return
    save(jid, plan=plan, status="review", step="review", progress=100,
         message="วิเคราะห์เสร็จ รอรวมคลิป" if j["opts"].get("batch_hold") else "พร้อมให้ตรวจบทพากย์")


def analyze_product(jid: str) -> dict:
    d, j = job_dir(jid), jobs[jid]
    o = j["opts"]
    media, shots, pimg = PR.move_uploads(Path(o.get("upload_dir") or ""), d / "product_files")
    save(jid, status="analyzing", step="plan", progress=5,
         message="AI กำลังเขียนบทป้ายยา" + (" (อ่านภาพหน้าจอสินค้าด้วย)" if shots else ""))
    plan = PR.make_product_plan(o["product_info"], o["provider"], o["target_seconds"], shots,
                                graphics=o.get("graphics", True))
    save(jid, plan=plan, step="images", progress=30, message=f"ได้บท {len(plan['scenes'])} ฉาก — ใส่รูป/วิดีโอสินค้า")
    visual = o["product_info"].get("visual") or ("media" if media else "anim")
    if visual == "shots" and shots:  # ผู้ใช้เลือกใช้ภาพหน้าจอร้านในคลิปเอง (ภาพของร้านค้า)
        media = media + shots
    used = PR.add_media(plan, media, d / "scenes", lambda m: save(jid, step="images", progress=40, message=m)) \
        if visual != "anim" else 0
    if not used and visual in ("anim", "media", "shots"):  # ไม่มีสินค้าจริง → แอนิเมชันกราฟิกทั้งคลิป
        save(jid, step="images", progress=60, message="สร้างฉากแอนิเมชัน")
        (d / "scenes").mkdir(parents=True, exist_ok=True)
        card = d / "scenes" / "prodcard.png"
        pb = plan.get("product_box")
        if o["product_info"].get("use_img", "1") != "0":  # รูปสินค้าลอยในแอนิเมชัน (ไฟล์ที่ผู้ใช้ให้ หรือ AI ตัดจากภาพหน้าจอ)
            want = o["product_info"].get("img_style") or "studio"
            style = "sticker" if want == "studio" else want  # สตูดิโอ = ตัดพื้นหลังแล้ววางบนแท่น
            save(jid, step="images", progress=55,
                 message="AI กำลังจัดฉากถ่ายสินค้าใหม่" if style == "restage" else "กำลังตัดพื้นหลังรูปสินค้า")
            got = ""
            if pimg:
                got = PR.product_card(pimg, card, None, style)
            elif pb and shots and 1 <= pb["shot"] <= len(shots):
                got = PR.product_card(shots[pb["shot"] - 1], card, pb["box"], style)
            if got:
                msg = {"sticker": "ตัดพื้นหลังรูปสินค้าแล้ว — วางบนแท่นในฉากสตูดิโอ" if want == "studio"
                       else "ตัดพื้นหลังรูปสินค้าเป็นสติกเกอร์แล้ว",
                       "restage": "AI จัดฉากถ่ายสินค้าใหม่แล้ว — ตรวจดูว่าฉลาก/ตัวหนังสือบนสินค้ายังตรงของจริง ถ้าเพี้ยนให้เปลี่ยนเป็นแบบสติกเกอร์",
                       "card": "ใช้รูปสินค้าแบบกรอบ (ตัดพื้นหลังไม่ได้)"}[got]
                if style == "restage" and got != "restage":
                    msg = "AI จัดฉากใหม่ไม่ได้ (คีย์ฟรีอาจไม่มีรุ่นทำภาพ) จึง" + msg
                plan["note"] = ((plan.get("note") or "") + f" · {msg}").strip(" ·")
        PR.add_animation(plan, d / "scenes", o["render"].get("layout", "vertical_crop"),
                         studio=(o["product_info"].get("img_style") or "studio") == "studio")
        plan["note"] = ((plan.get("note") or "") + " · ทำเป็นแอนิเมชันกราฟิกทั้งคลิป — แก้ \"ข้อความบนจอ\" ได้ทุกฉาก "
                        "(ข้อความนี้จะเด้งตัวใหญ่กลางจอ) หรือกด 📷/📹 เปลี่ยนเป็นภาพฟรีเฉพาะบางฉาก").strip(" ·")
    elif not used:  # visual == "photo" → ภาพ/วิดีโอฟรีประกอบ (ไม่ใช่ตัวสินค้าจริง)
        ST.draw_images(plan, d / "scenes", o["render"].get("layout", "vertical_crop"), "cinematic",
                       lambda pct, msg: save(jid, step="images", progress=40 + pct * 0.58, message=msg), source="photo")
        plan["note"] = ((plan.get("note") or "") + " · ยังไม่มีรูป/วิดีโอสินค้าจริง จึงใช้ภาพฟรีประกอบไปก่อน — "
                        "แนะนำกด 📁 รูปของฉัน ใส่รูปสินค้าที่ถ่ายเองทีละฉาก คนดูจะเชื่อมากกว่า").strip(" ·")
    return plan


def analyze_story(jid: str) -> dict:
    try:
        return _analyze_story(jid)
    finally:  # ปิดโหมด Gemini ไม่รอ + งบเวลา (เธรดนี้อาจไปทำงานอื่นต่อ)
        P._GQ.on = False
        ST.set_budget(None)
        ST.FACTS.t = ""


def _preload_painter(o: dict) -> None:
    """⚡ โหลดโมเดลวาดภาพ (~30-40 วิ) ไปพร้อมกับขั้นแบ่งฉาก (รอ Gemini อยู่แล้ว) — งานที่จะให้ AI วาดเท่านั้น
    ไม่เพิ่มเวลา: ถ้าโหลดอยู่ ขั้นวาดภาพจะรอต่อจากจุดนั้น ไม่โหลดซ้ำ · โมเดลอยู่ใน RAM ไม่ค้างการ์ดจอ (โหลดทีละส่วน)"""
    if o.get("ref_only") or o.get("cartoon") or o.get("editorial") or o.get("image_source", "ai") not in ("ai", "mixed"):
        return
    try:
        import imagegen
        if imagegen._pipe is not None or imagegen._pipe_err is not None or not imagegen.available():
            return
    except Exception:
        return

    def go():
        try:
            with imagegen._lock:
                imagegen._load()
        except Exception as e:
            print("โหลดโมเดลวาดภาพล่วงหน้าไม่ได้:", e)
    threading.Thread(target=go, daemon=True).start()


def _analyze_story(jid: str) -> dict:
    d, j = job_dir(jid), jobs[jid]
    o = j["opts"]
    if o.get("product_info"):
        return analyze_product(jid)
    rewrite = o.get("script_mode") == "rewrite"
    text, extra, source = o.get("text", ""), "", None
    _preload_painter(o)
    if o.get("research"):
        if o["provider"] == "none" or not provider_available(o["provider"]):
            raise RuntimeError("โหมดพิมพ์แค่หัวข้อต้องใช้ AI เขียนบท — เลือก Gemini (ฟรี) หรือ Claude แล้วลองใหม่")
        save(jid, status="analyzing", step="plan", progress=3, message=f"🔎 กำลังค้นข้อมูลเรื่อง \"{o['research']}\" จาก Wikipedia…")

        def en_query(t):
            try:
                return str(P._parse_json(P.ask_ai(o["provider"], (
                    'แปลหัวข้อนี้เป็นคำค้น Wikipedia ภาษาอังกฤษที่ตรงที่สุด (ชื่อเรื่อง/ชื่อคน/ชื่อเหตุการณ์ ภาษาอังกฤษ) '
                    f'ตอบ JSON อย่างเดียว {{"en": "..."}}\nหัวข้อ: {t}'))).get("en") or "")
            except Exception:
                return ""
        topic, _, wiki = o["research"].partition(" | ")  # หัวข้อจาก 🎲 AI คิดให้: "ไทย | ชื่อบทความอังกฤษ"
        source = SRC.research(topic.strip(), (lambda t: wiki.strip()) if wiki.strip() else en_query,
                              deep=bool(o.get("longform")))
        text = source["text"]
        extra = ("- ผู้ใช้พิมพ์มาแค่หัวข้อ ข้อมูลด้านบนค้นมาจาก Wikipedia: " + (
            "เล่าให้ครบทุกแง่มุมที่น่าสนใจ ใช้ข้อมูลจากทุกบทความ" if o.get("longform") else
            "เลือกมุมที่น่าทึ่ง/น่าสงสัยที่สุดของเรื่องมาเล่า ไม่ต้องเล่าทุกอย่าง")
            + " เปิดด้วยคำถามหรือข้อเท็จจริงที่คนไม่รู้ ใช้เฉพาะข้อเท็จจริงในข้อมูล")
        save(jid, name=topic.strip()[:60], source={k: source[k] for k in ("site", "url", "title")},
             message=f"ได้ข้อมูลจาก Wikipedia {len(source['sources'])} บทความ — AI กำลังเขียนบท")
    elif o.get("source_url"):
        if o["provider"] == "none" or not provider_available(o["provider"]):
            raise RuntimeError("โหมดลิงก์โพสต์/ข่าวต้องใช้ AI ช่วยแปลและเรียบเรียง — เลือก Gemini (ฟรี) หรือ Claude แล้วลองใหม่")
        save(jid, status="analyzing", step="plan", progress=3, message="กำลังอ่านโพสต์/ข่าวจากลิงก์…")
        source = SRC.fetch_source(o["source_url"])
        text = source["text"]
        if o.get("source_note"):
            extra = f"- คำสั่งเพิ่มจากผู้ใช้ (ทำตามนี้): {o['source_note']}"
        save(jid, name=(source.get("title") or source["site"])[:60], source=source,
             message=f"อ่านจาก {source['site']} แล้ว — AI กำลังแปลและเรียบเรียงเป็นบทไทย")
    else:
        save(jid, status="analyzing", step="plan", progress=5,
             message="AI กำลังเรียบเรียงบทและแบ่งฉาก" if rewrite else "แบ่งฉากตามบท + คิดภาพประกอบ")
    # ⏱ เพดาน Gemini ขั้นแบ่งฉาก: บทของบอสเอง 60 วิ · ให้ AI เขียนบท 150 วิ · คลิปยาวไม่จำกัด (งานใหญ่จริง) → เลยแล้วใช้ Ollama
    cap = None if o.get("longform") else 150 if (rewrite or source) else 60
    def _ask_title(p: str) -> dict:
        with P.gemini_deadline(20):
            return ST._ask(o["provider"], p)
    srs = {} if o.get("cartoon") else SR.find(text, None if o["provider"] == "none" else _ask_title)  # 🎌 บทพูดถึงอนิเมะ/มังงะเรื่องไหน (~1 วิ)
    ver_ = SR.ver_note(srs.get("ver") or SR.vetoed(text))  # 🎌 ชื่อซ้ำหลายเวอร์ชัน → บอก AI ว่าภาพต้องเป็นของเวอร์ชันไหน
    ST.FACTS.t = (SR.facts(srs) + "\n" + ver_).strip()
    if srs or ver_:
        extra = (extra + "\n" + ST.FACTS.t).strip()
    with P.gemini_deadline(cap):
        plan = ST.make_story_plan(text, o["provider"], o["target_seconds"],
                                  "rewrite" if rewrite else "verbatim", graphics=o.get("graphics", True), extra=extra,
                                  strict=bool(source), longform=bool(o.get("longform")))
    if o["provider"] != "none":
        try:  # 🔎 คำค้นจาก AI ในคอม (Gemini ช้า/ล่ม) หรือมีพิรุธ → ตรวจกับบทก่อนหาภาพ (ปกติ 0 วิ · เพดาน 75 วิ)
            import seek as SK
            SK.fix(plan, ST.FACTS.t or "", lambda m: save(jid, step="plan", progress=18, message=m), provider=o["provider"])
        except Exception as e:
            print("🔎 ตรวจคำค้นภาพไม่ได้:", str(e)[-150:])
        if P.answered_by() == "big":  # รุ่นใหญ่ในคอมเพิ่งใช้การ์ดจอ → คืนก่อนหาภาพ/วาดภาพ
            import eyes as EY
            EY.free()
    if source:
        plan["source"] = {k: source[k] for k in ("site", "url", "title")}
    if o.get("editorial"):  # 📰 สารคดีนิตยสาร: ทุกฉากใช้ภาพจริง (Wikimedia Commons ก่อน) ไม่ให้ AI วาดหน้าคนจริง
        for s_ in plan["scenes"]:
            s_["real"] = True
    save(jid, plan=plan, step="images", progress=20, message=f"ได้บท {len(plan['scenes'])} ฉาก — เริ่มหาภาพ")
    _t0 = time.time()
    ST.set_budget(150 + 35 * len(plan["scenes"]))  # ⏱ งานเสริมความสวยของภาพ: คลิป 15 ฉาก ≈ 11 นาทีรวม เกินแล้วข้าม
    P._GQ.on = True  # ⚡ ช่วงหาภาพ: Gemini ไม่ตอบ/ยุ่ง/โควตาเต็ม → ข้ามทันที ไม่รอเป็นนาที

    def _tm(m: str) -> str:
        e = int(time.time() - _t0)
        return f"{m} · ⏱ {e // 60}:{e % 60:02d}"
    refs = sorted(r for r in Path(o["ref_dir"]).glob("ref_*")  # ไม่นับภาพตัวอย่าง .png ของคลิป
                  if not (r.suffix == ".png" and r.with_suffix(".mp4").exists())) if o.get("ref_dir") else []
    nr = 0

    def _refs(p0: float) -> int:
        n_ = ST.apply_refs(plan, refs, d / "scenes", o["render"].get("layout", "vertical_crop"),
                           o.get("style", "cinematic"), o.get("ref_use", "direct"),
                           lambda pct, msg: save(jid, step="images", progress=p0 + pct * 0.05, message=_tm(msg)),
                           want_video=bool(o.get("videos")))
        ST.dedupe_images(plan, d / "scenes")
        return n_
    if refs:  # 🖼 รูปของบอสได้ลงฉากก่อนเสมอ · 🎨 แบบ "ทำให้คล้าย" ก็ทำก่อน → ฉากนั้นไม่ต้องวาดซ้ำอีกรอบ (เดิมวาดทุกฉากก่อนแล้วทำทับ)
        nr = _refs(20)

    def _fnote(t: str) -> None:
        plan["note"] = ((plan.get("note") or "") + " · " + t).strip(" ·")
    if o.get("foot_auto") or o.get("foot_urls"):  # 🎬 วิดีโอจริงจากลิงก์/YouTube ลงฉากที่ตรง (ก่อนหาภาพฉากที่เหลือ)
        import footage as FT
        FT.LOOSE[0] = bool(o.get("foot_loose"))  # บอสติ๊ก "ไม่ซีเรียสโลโก้/ซับ" (เฉพาะงานนี้)
        try:
            _n, msg = story_footage(plan, d, o.get("foot_urls") or [], bool(o.get("foot_auto")),
                                    lambda p, m: save(jid, step="images", progress=20 + p * 0.06, message=_tm(m)),
                                    skip=lambda x: bool(x.get("img")))
            _fnote(msg)
        except Exception as e:
            print("ใช้คลิปจากลิงก์ไม่ได้:", e)
            _fnote(f"🎬 ใช้คลิปจากลิงก์ไม่ได้: {P.error_text(e)[:150]}")
        finally:
            FT.LOOSE[0] = False
    if nr and o.get("ref_only"):  # ใช้แต่รูปของบอส → ฉากที่เหลือ (ที่ไม่มีคลิปจากลิงก์) ใช้รูปเดิมซ้ำ สลับมุมกล้อง ไม่วาดเลย
        nre = ST.fill_with_refs(plan, d / "scenes")
        if nre:
            plan["note"] = ((plan.get("note") or "") + f" · 🔁 ใช้รูปของบอสซ้ำใน {nre} ฉาก (สลับมุมกล้องไม่ให้ดูซ้ำ)").strip(" ·")
    if not srs and not o.get("cartoon") and not SR.vetoed(text):
        srs = SR.find("\n".join(str(x.get("narration") or "") for x in plan["scenes"]))
    if srs and o.get("image_source", "ai") != "ai":  # 🎌 ภาพของเรื่องนั้นจริงๆ ก่อนคลังภาพฟรี (เคยได้ตุ๊กตาเด็กในคลิปรีบอร์น)
        try:
            main_ = SR.is_main(srs, plan["scenes"])
            na = SR.fill(plan["scenes"], srs, d / "scenes", lambda i, n_: ST.next_names(d / "scenes", i, n_), weak_ok=main_,
                         wide=o["render"].get("layout") == "original",
                         progress=lambda m: save(jid, step="images", progress=24, message=_tm(m)))
            if na:
                plan["series"], plan["srefs"] = [w["title"] for w in srs["works"]], srs.get("refs") or []
        except Exception as e:
            print("ใส่ภาพจากอนิเมะไม่ได้ (หาภาพแบบเดิม):", str(e)[-150:])
    ok = ST.draw_images(plan, d / "scenes", o["render"].get("layout", "vertical_crop"), o.get("style", "cinematic"),
                        lambda pct, msg: save(jid, step="images", progress=25 + pct * 0.65, message=_tm(msg)),
                        source=o.get("image_source", "ai"), quick=bool(o.get("quick")))
    if plan.get("series"):
        _fnote(f"🎌 ใช้ภาพจาก {', '.join(plan['series'])} {sum(1 for x in plan['scenes'] if x.get('series'))} ฉาก (ใส่เครดิตในคำอธิบายคลิปให้แล้ว)")
    if nr:
        plan["note"] = ((plan.get("note") or "") + f" · 🎯 ใช้รูปของบอสใน {nr} ฉาก (ฉากที่มี 🎯)").strip(" ·")
        ok = max(ok, 1)
    if o.get("longform") and not o.get("verify") and not o.get("quick") and ST.vision_ready():
        # คลิปยาว: ตรวจเฉพาะฉากเสี่ยง (ภาพจากคลังภาพฟรี มักเป็นภาพกว้างๆ ไม่ตรงเรื่อง) — ประหยัดโควตา
        risky = [i for i, sc in enumerate(plan["scenes"]) if sc.get("auto_photo") and not sc.get("img_locked")]
        if risky:
            try:
                ST.verify_images(plan, d / "scenes", o["render"].get("layout", "vertical_crop"), o.get("style", "cinematic"),
                                 lambda pct, msg: save(jid, step="images", progress=95, message=_tm(msg)), only=risky)
            except Exception as e:
                print("ตรวจภาพฉากเสี่ยงไม่ได้:", e)
    if o.get("verify", True) and ST.vision_ready():  # 🧠 ตรวจว่าภาพตรงบท ไม่ตรง → หาภาพ/วาดใหม่
        nf = ST.verify_images(plan, d / "scenes", o["render"].get("layout", "vertical_crop"), o.get("style", "cinematic"),
                              lambda pct, msg: save(jid, step="images", progress=90 + pct * 0.07, message=_tm(msg)))
        if nf:
            plan["note"] = ((plan.get("note") or "") + f" · 🧠 AI ตรวจแล้วเปลี่ยนภาพที่ไม่ตรงบท {nf} ฉาก").strip(" ·")
    if o.get("videos"):  # แทรกวิดีโอฟรีบางฉาก
        nv = ST.add_videos(plan, d / "scenes",
                           lambda pct, msg: save(jid, step="images", progress=97, message=_tm(msg)),
                           [i for i in ST.video_scenes(plan["scenes"]) if not plan["scenes"][i].get("img_locked")])
        if nv:
            plan["note"] = ((plan.get("note") or "") + f" · แทรกวิดีโอฟรีแล้ว {nv} ฉาก (▶) — ภาพนิ่งเดิมยังเลือกกลับได้").strip(" ·")
    if ok == 0 and not plan.get("note"):
        plan["note"] = "วาดภาพด้วย AI ไม่ได้ (ไม่มีไลบรารี/การ์ดจอ) จึงใช้ภาพพื้นหลังไล่สีแทน"
    save(jid, step="images", progress=98, message=_tm("🎯 ให้คะแนนว่าภาพตรงบทแค่ไหน"))
    ST.match_scores(plan, d / "scenes", cap=25)  # ⏱ เพดาน 25 วิ
    try:  # 🎯 ภาพคะแนนต่ำ → ใช้ตัวเลือกที่ตรงกว่า · ที่ยังไม่ตรง → บอกบอสว่าฉากไหนควรใส่รูปเอง (เด้งเข้ามือถือตอนเสร็จ)
        nsw, still = ST.fix_weak(plan, d / "scenes")
        if nsw:
            plan["note"] = ((plan.get("note") or "") + f" · 🎯 เปลี่ยนภาพที่ไม่ตรงบทเป็นตัวเลือกที่ตรงกว่า {nsw} ฉาก").strip(" ·")
        if still:
            plan["match_weak"] = [k + 1 for k in still]  # แจ้งเข้ามือถือตอนเสร็จ (_push_done)
            plan["note"] = ((plan.get("note") or "") + f" · ⚠️ ฉาก {', '.join(str(k + 1) for k in still[:8])} ภาพอาจไม่ตรงบท และไม่มีภาพที่ดีกว่า — ใส่รูปเองในหน้าตัดต่อ").strip(" ·")
    except Exception as e:
        print("เปลี่ยนภาพที่ไม่ตรงไม่ได้:", str(e)[-150:])
    import thname as TN
    TN.plan(plan, str(o.get("text") or "")[:4000])  # 🔤 ชื่อเฉพาะที่ AI สะกดมั่ว → แบบที่บอสเขียน
    return plan


def build_preview(jid: str, src: Path, duration: float) -> None:
    d = job_dir(jid)
    part = d / "preview.part.mp4"
    try:
        P.make_preview(src, part, duration, lambda pct, _: save(jid, preview_progress=round(pct)))
        part.rename(d / "preview.mp4")
        save(jid, preview_progress=100)
    except Exception as e:
        print("สร้างวิดีโอตัวอย่างไม่ได้:", e)
        part.unlink(missing_ok=True)
        save(jid, preview_progress=-1)


def analyze_game(jid: str, src: Path, info: dict) -> dict:
    """วิเคราะห์เกม + 🎣 ฮุกเปิดคลิป + 💬 ข้อความในใจ (AI เขียนขึ้นจอ สำหรับเกมเพียวไม่มีเสียงพูด)"""
    plan = _analyze_game_core(jid, src, info)
    o = jobs[jid]["opts"]
    if o.get("hook"):
        plan["hook"] = G.pick_hook(plan["clips"])
    if o.get("aicap") and not o.get("talk") and not o.get("narrate", True):
        save(jid, step="plan", progress=95, message="AI กำลังเขียนข้อความขึ้นจอ")
        try:
            res = G.ai_captions(lambda c: _resolve(c["src"]) if c.get("src") else src, plan["clips"],
                                job_dir(jid) / "capwork", o.get("game", "mlbb"),
                                lambda m: save(jid, step="plan", progress=95, message=m))
            plan["captions"], plan["hook_text"] = res.get("captions") or [], res.get("hook") or ""
        except Exception as e:
            print("AI เขียนข้อความขึ้นจอไม่ได้:", e)
        shutil.rmtree(job_dir(jid) / "capwork", ignore_errors=True)
    return plan


def _analyze_game_core(jid: str, src: Path, info: dict) -> dict:
    d, j = job_dir(jid), jobs[jid]
    if not info["has_audio"]:
        raise RuntimeError("คลิปนี้ไม่มีเสียง โหมดเกมต้องใช้เสียงเกมในการหาช็อตเด็ด "
                           "(ตอนอัดหน้าจอให้เปิดบันทึกเสียงภายในเครื่องด้วย)")
    wav = d / "audio.wav"
    P.extract_audio(src, wav)
    # เสียงประกาศในเกมเป็นภาษาอังกฤษชัดๆ ใช้โมเดล small ก็พอ และเร็วกว่ามาก
    game = j["opts"].get("game", "mlbb")
    events = G.detect_events(wav, "small", info["duration"], lambda pct, msg: save(
        jid, step="transcribe", progress=5 + pct * 0.75, message=msg), game=game)
    loud, hop = G.loudness(wav)
    wav.unlink(missing_ok=True)
    seen = []
    if j["opts"].get("vision", True) and provider_available("gemini"):
        try:
            # เสียงประกาศจับได้น้อย (เช่น เกมตั้งเสียงภาษาไทย) → ให้ AI ดูภาพมากขึ้น อ่านป้ายคิลบนจอแทน
            per10 = len([e for e in events if e["label"] not in ("VICTORY", "DEFEAT")]) / max(1.0, info["duration"] / 600)
            many = per10 < 1.5 and info["duration"] > 300
            # ⏱ เพดาน 4 นาที: Gemini ตอบช้า/ยุ่ง (เคยวัดได้ 16 นาทีในขั้นนี้ — ตอบช้าครั้งละ 3-5 นาที) → ช่วงที่เหลือข้าม ใช้เสียงประกาศ/ความดังแทน
            with P.gemini_deadline(240):
                seen = G.vision_moments(src, loud, hop, info["duration"], events, d / "vision",
                                    lambda m: save(jid, step="plan", progress=81, message=m),
                                        max_n=min(36, max(12, int(info["duration"] / 50))) if many else 12, game=game)
        except Exception as e:
            print("AI ดูภาพเกมไม่ได้:", e)
        shutil.rmtree(d / "vision", ignore_errors=True)
    found = ", ".join(dict.fromkeys(e["label"] for e in events)) or "ไม่พบเสียงประกาศ"
    extra = [v for v in seen if v["score"] >= 6]
    if extra:
        found += f" + AI เห็นช็อตเด็ดจากภาพอีก {len(extra)} ช็อต"
    elif not events:
        found += " ใช้ช่วงไฟต์ที่เสียงดังแทน"
    narrate = j["opts"].get("narrate", True)
    save(jid, events=events, vision=seen, step="plan", progress=82,
         message=f"พบ: {found} — " + ("กำลังเขียนบทพากย์" if narrate else "ตัดไฮไลต์ (ไม่พากย์)"))
    if j["opts"].get("talk"):
        segs = j.get("transcript") or []
        if not segs:  # ถอดเสียงพูดภาษาไทยของบอส (ไมค์) ทั้งเกม
            wav = d / "audio.wav"
            P.extract_audio(src, wav)
            segs = P.transcribe(wav, j["opts"].get("whisper_model") or "small", info["duration"],
                                lambda pct, msg: save(jid, step="transcribe", progress=82 + pct * 0.12,
                                                      message="ถอดเสียงพูดของบอส: " + msg))
            wav.unlink(missing_ok=True)
            save(jid, transcript=segs)
        clips = G.pick_talk_clips(events, loud, hop, info["duration"], j["opts"]["target_seconds"], segs, seen)
        for c in clips:
            c["plain"] = True
        plan = G.make_game_plan(clips, "none", j["opts"].get("note", ""), game)
        for c in plan["clips"]:
            c["narration"] = ""
        return _series_title(plan, j["opts"])
    clips = G.pick_clips(events, loud, hop, info["duration"], j["opts"]["target_seconds"], seen,
                         series=bool(j["opts"].get("series")))
    if not narrate:  # ไม่พากย์: ใช้ชื่อคลิป/สรุปแบบพื้นฐาน ไม่เรียก AI เขียนบท
        plan = G.make_game_plan(clips, "none", j["opts"].get("note", ""), game)
        for c in plan["clips"]:
            c["narration"] = ""
        return _series_title(plan, j["opts"])
    return _series_title(G.make_game_plan(clips, j["opts"]["provider"], _series_note(j["opts"]), game), j["opts"])


def _series_note(o: dict) -> str:
    note = o.get("note", "")
    if o.get("series"):
        note += (" (คลิปนี้เป็นซีรีส์ไต่แรงก์" + (f" EP.{o['ep']}" if o.get("ep") else "")
                 + (f" แรงก์ตอนนี้ {o['rank']}" if o.get("rank") else "")
                 + " เล่าแบบสตรีมเมอร์เล่นไปคุยไป: ช่วงฟาร์มเล่าแผน/ของที่ออก ช่วงไฟต์มันส์ ท่อนสุดท้ายสรุปผลเกมและชวนดูตอนต่อไป)")
    return note


def _series_title(plan: dict, o: dict) -> dict:
    if o.get("series"):
        head = f"ไต่แรงก์ {G.game_info(o.get('game'))['short']}" + (f" EP.{o['ep']}" if o.get("ep") else "")
        if not plan.get("title", "").startswith("ไต่แรงก์"):
            plan["title"] = f"{head} | {plan.get('title', '')}".strip(" |")
        plan["summary"] = plan.get("summary", "") + " #ไต่แรงก์"
    return plan


def analyze_talk(jid: str, src: Path, info: dict) -> dict:
    d, j = job_dir(jid), jobs[jid]
    segs = j.get("transcript") or []
    if segs:  # กดลองใหม่หลังถอดเสียงเสร็จแล้ว → ใช้ข้อความเดิม ไม่ต้องถอดซ้ำ
        save(jid, step="plan", progress=82, message="ใช้คำถอดเสียงเดิม — AI กำลังสรุปเนื้อหาใหม่")
    elif info["has_audio"]:
        wav = d / "audio.wav"
        P.extract_audio(src, wav)
        segs = P.transcribe(
            wav, j["opts"]["whisper_model"], info["duration"],
            lambda pct, msg: save(jid, step="transcribe",
                                  progress=5 + pct * 0.75, message=msg))
        wav.unlink(missing_ok=True)
    save(jid, transcript=segs, step="plan", progress=82,
         message="AI กำลังสรุปเนื้อหาและเลือกไฮไลต์")
    if j["opts"].get("talk_style") == "song":  # 🎵 วิเคราะห์เพลง
        import songmode as SG
        save(jid, message="🎵 กำลังหาท่อนฮุคและเขียนบทวิเคราะห์เพลง")
        return SG.make_song_plan(segs, j["opts"]["provider"], j["opts"]["target_seconds"], info["duration"],
                                 j.get("name") or "", src, d, j["opts"].get("whisper_model") or "small")
    has_v = info.get("has_video", True)
    frames = P.clip_frames(src, info["duration"], d) if has_v else []
    video = P.plan_video(src, info["duration"], d) if has_v and j["opts"]["provider"] == "gemini" else None
    if video:
        save(jid, message="🎬 AI กำลังดูทั้งคลิปแล้วเขียนบท (ไม่เกิน 1 นาทีครึ่ง)")
    try:
        want = str(j["opts"].get("note") or "")
        style, fun = j["opts"].get("talk_style") or "", None  # "" = ดูเองว่าคลิปแนวไหน
        if has_v and j["opts"]["provider"] != "none" and style != "critic":
            import funny as FN
            name, dur = j.get("name") or "", info["duration"]
            fun = lambda cap=FN.CAP: FN.run(src, video, segs, name, dur, j["opts"]["target_seconds"], j["opts"]["provider"], want, style == "fun", cap=cap)
            quiet = dur <= 180 and sum(len(s["text"].replace(" ", "")) for s in segs) / max(1.0, dur) < 5  # แทบไม่มีคนพูด
            if style == "fun" or quiet or (dur <= 180 and FN.TAGS.search(name)):
                save(jid, message="🤣 AI กำลังดูคลิป หาจังหวะพีค แล้วเขียนคำแซว (ไม่เกิน 1 นาทีครึ่ง)")
                plan = fun()
                if plan:
                    return plan
        base = lambda: P.make_plan(segs, j["opts"]["provider"], j["opts"]["target_seconds"], info["duration"],
                                   title=j.get("name") or "", frames=frames, video=video, want=want)
        import critic as CR  # 🗣 วิจารณ์ + ความเห็นของช่อง + ต้องตอบคำถามที่คลิปตั้งไว้ (ทำคู่กับบทเดิม)
        plan = CR.run(segs, j.get("name") or "", info["duration"], j["opts"]["target_seconds"], j["opts"]["provider"], want, base,
                      lambda m: save(jid, message=m), fun=(lambda: fun(60.0)) if fun and info["duration"] <= 180 else None)
        if style == "fun" and not plan.get("fun"):
            plan["note"] = (str(plan.get("note") or "") + " · 🤣 หาจังหวะฮาไม่เจอหรือ AI ไม่ว่าง ใช้แบบวิจารณ์แทน").strip(" ·")
        if has_v and not plan.get("fun"):
            save(jid, progress=92, message="🎬 เลือกภาพในคลิปให้ตรงบท (ไม่เกิน 45 วิ)")
            SH.match(plan, src, info["duration"], d / "_show")
        return plan
    finally:
        for f in frames + ([video] if video else []):
            f.unlink(missing_ok=True)


def _breath_on(jid: str) -> bool:
    """🌬 ลบเสียงหายใจ Paxa: เปิดในตั้งค่า + งานใหม่ (คลิปเก่าก่อนมีฟีเจอร์นี้ จังหวะเสียงไม่เปลี่ยน)"""
    return _prefs().get("breath", True) and float((jobs.get(jid) or {}).get("created") or 0) > 1798203900


BR.GATE = _breath_on


def _depth_on(j: dict) -> bool:
    """🧊 ภาพมีมิติ: เปิดในตั้งค่า + โหลดตัวเสริมแล้ว + งานใหม่ (คลิปเก่าก่อนมีฟีเจอร์นี้ หน้าตาไม่เปลี่ยน)"""
    import depthfx as DF
    return _prefs().get("depth", True) and float(j.get("created") or 0) > 1798174800 and DF.ready()


def _brand(r: dict) -> dict:
    return {"text": r.get("channel") or "", "logo": asset_path("logo", r.get("logo") or ""),
            "mascot": asset_path("mascot", r.get("mascot") or ""), "mascot_pos": r.get("mascot_pos") or "top_right",
            "mascot_pack": MS.load_pack(asset_path("mascot", r.get("mascot") or "")),
            "top": r.get("toptext") or "", "sfx_lib": r.get("sfx_lib", True),
            "amb_bed": r.get("amb_bed", False), "sfx_calm": r.get("sfx_calm", True), "mascot_end": bool(r.get("mascot_end")),
            **({"depth": 1} if r.get("depth") else {}),
            **({"mascot_show": "view"} if r.get("mascot") and r.get("mascot_show") == "view" else {}),
            "gfx_style": r.get("gfx_style") or "neon"}  # เสียงบรรยากาศคลอทั้งฉาก: ปิดเป็นค่าเริ่มต้น (บอสบอกว่ารำคาญ)


def _cue_segs(j: dict) -> list[dict]:
    """ข้อความที่ขึ้นจอในงานเกม (เวลาในต้นฉบับ): คำพูดของบอส (🎙️) + ข้อความในใจที่ AI เขียน (💬)"""
    o, plan = j.get("opts") or {}, j.get("plan") or {}
    segs = []
    if o.get("talk"):
        segs += [x for x in (j.get("transcript") or []) if (x.get("text") or "").strip() and not G.ANNOUNCER.search(x["text"])]
    segs += [{"start": float(x["t"]), "end": float(x["t"]) + float(x["d"]), "text": x["text"]}
             for x in plan.get("captions") or [] if x.get("text")]
    return segs


def _set_cues(c: dict, segs: list[dict]) -> None:
    a, b = float(c["start"]), float(c["end"])
    c["cues"] = [[round(max(0.0, x["start"] - a), 2), round(min(b, x["end"]) - a, 2), x["text"].strip()]
                 for x in segs if x["end"] > a + 0.2 and x["start"] < b - 0.2]


def _game_clips(j: dict) -> list[dict]:
    """ช็อตที่จะตัดจริงของงานเกม: (🎣 ฮุก) + ช็อตในแผน พร้อมซับในช็อต (cues) คิดใหม่ทุกครั้งจากเวลาในต้นฉบับ
    — คำพูดของบอส (โหมด 🎙️) และ 💬 ข้อความในใจที่ AI เขียน · แก้ช่วงคลิปแล้วซับยังตรง"""
    import copy as _cp
    o, plan = j.get("opts") or {}, j.get("plan") or {}
    clips = [_cp.deepcopy(c) for c in plan.get("clips") or [] if float(c["end"]) > float(c["start"])]
    if o.get("mode") != "game":
        if plan.get("fun") and plan.get("th") and clips:  # 🤣 ซับไทยของคำพูดในคลิปต่างประเทศ (เวลาในต้นฉบับ)
            clips[0]["th"] = plan["th"]
        return clips
    segs = _cue_segs(j)
    for c in clips:
        if o.get("talk"):
            c["plain"] = True
        _set_cues(c, segs)
    h = plan.get("hook")
    if h and o.get("hook", True):
        h = _cp.deepcopy(h)
        ht = plan.get("hook_text") or ""
        h["cues"] = [[0.2, max(1.0, float(h["end"]) - float(h["start"]) - 0.2), ht]] if ht else []
        if o.get("talk"):
            h["plain"] = True
        clips.insert(0, h)
    return clips


def _out_fps(j: dict, src: Path) -> int:
    """โหมดเกม: ส่งออก 60fps ถ้าต้นฉบับ 60 (เกมเพลย์ 30fps ดูกระตุก) · โหมดอื่น 30fps เหมือนเดิม"""
    if (j.get("opts") or {}).get("mode") != "game":
        return 30
    try:
        return P.game_fps(P.probe(src))
    except Exception:
        return 30


def _best_clip(clips: list[dict]) -> dict:
    rank = G.LABEL_SCORE
    return max(clips, key=lambda c: (float(c.get("score") or 0), rank.get(c.get("label") or "", 0)))


def _mvol(j: dict, r: dict) -> float:
    """🤣 คลิปปั่น: เพลงเบาลงครึ่งหนึ่ง ให้เสียงจริงในคลิปเด่น"""
    return r.get("music_volume", 0.25) * (0.5 if (j.get("plan") or {}).get("fun") else 1)


def _mark(c: dict) -> float:
    """วินาทีที่ใช้ทำปก: มีภาพที่เลือกให้ตรงบท (show) → กลางภาพนั้น · จังหวะเด็ด (mark) ที่ไม่ใช่แค่ต้นช่วง → ใช้ mark"""
    m = c.get("mark")
    if c.get("show") or not m or abs(float(m) - float(c["start"])) < 0.01:
        return SH.middle(c)
    return float(m)


def _resolve(rel: str) -> Path:
    """ช็อตจากต้นฉบับของงานอื่น (คลิปรวมหลายเกม): "<งาน>/source.mp4" """
    return JOBS_DIR / rel


def do_render(jid: str) -> None:
    P.TTS_NOTES.clear()
    V.reset()
    if jobs[jid]["opts"].get("mode") == "story":
        return do_render_story(jid)
    d, j = job_dir(jid), jobs[jid]
    try:
        r = j["render_opts"]
        work = _work(d)
        shutil.rmtree(work, ignore_errors=True)
        out = d / "output.mp4"
        clips = _game_clips(j)
        if (j.get("plan") or {}).get("check"):
            P.TTS_NOTES.append(j["plan"]["check"])
        brand = _brand(r)
        if brand.get("mascot_show") == "view" and str(j["opts"].get("note") or "").strip():  # ความเห็นที่บอสพิมพ์มากับลิงก์
            brand["want"] = str(j["opts"]["note"])[:300]
        src = _resolve(j["source"]) if j.get("multi") else d / j["source"]
        src = _nosub(jid, src, clips)
        # ภาพปก: เฟรมจังหวะเด็ดที่สุด + ชื่อคลิป
        thumb = d / "thumb.jpg"
        thumb.unlink(missing_ok=True)
        try:
            best = _best_clip(clips)
            title = j["plan"].get("title") or Path(j.get("name", "")).stem
            save(jid, message="ทำภาพปก (3 แบบ)")
            work.mkdir(parents=True, exist_ok=True)
            frames = []
            for k, c in enumerate(_spread(clips, 3, best)):  # เฟรมจังหวะเด็ด + ช่วงอื่นๆ
                csrc = _resolve(c["src"]) if c.get("src") else src
                t_ = _mark(c)
                frames.append(CV.grab_frame(csrc, t_, work / f"cframe_{k}.png"))
            tag = CV.tag_from_top(brand.get("top", "")) or (best.get("label") or "").title()
            lay = r.get("layout", "original")
            if not _covers(jid, frames, lay.startswith("vertical") or (lay == "original" and _tall(frames)), title,
                           "คลิปฮา ห้ามบอกหรือใบ้ว่าเกิดอะไรขึ้น ให้ชวนลุ้น" if j["plan"].get("fun") else j["plan"].get("summary", ""), tag, work, brand):
                raise RuntimeError("ทำปกแบบใหม่ไม่ได้")
        except Exception as e:
            print("ทำปกแบบใหม่ไม่ได้ ใช้แบบเรียบ:", e)
            try:
                best = _best_clip(clips)
                bsrc = _resolve(best["src"]) if best.get("src") else src
                t_ = _mark(best)
                P.make_thumbnail(bsrc, t_, r.get("layout", "original"),
                                 j["plan"].get("title") or Path(j.get("name", "")).stem,
                                 best.get("label") or "", thumb, work, brand)
            except Exception as e2:
                print("ทำภาพปกไม่ได้:", e2)
        rfiles = P.render(src, clips, work, out,
                 voice=r["voice"], tone=r.get("tone", "natural"), rate=r["rate"], orig_volume=r["orig_volume"], orig_mode=r.get("orig_mode", "all"),
                 subtitles=_subs(r) or any(c.get("cues") for c in clips), layout=_song_layout(j, r.get("layout", "original")),
                 fx=r.get("fx", False), brand=brand,
                 cover=thumb if r.get("cover") and thumb.exists() else None,
                 src_resolver=_resolve, fps=_out_fps(j, src), scene_fx=bool(r.get("scene_fx", True) and r.get("ambience", True)) and j["opts"].get("mode") == "talk",
                 progress=lambda pct, msg: save(jid, progress=pct * 0.97, message=msg))
        if brand.get("mascot"):
            save(jid, progress=97, message="ใส่มาสคอต")
            try:
                tmp = d / "output_mascot.mp4"
                MS.put(out, tmp, brand, progress=lambda p: save(jid, message=f"🐷 มาสคอตพูดตามเสียง {p * 100:.0f}%"))
            except Exception as e:
                print("ใส่มาสคอตไม่ได้:", str(e)[-300:])
                P.TTS_NOTES.append("ใส่มาสคอตในคลิปไม่สำเร็จ")
        music = asset_path("music", r.get("music") or "")
        if r.get("endscreen") and not str(r.get("layout", "original")).startswith("vertical"):
            save(jid, progress=97, message="ต่อฉากจบ 20 วิ (ไว้วางปุ่มติดตาม/คลิปถัดไป)")
            try:
                P.end_screen(out, out, _work(d, "work_end"), r.get("channel") or "")
            except Exception as e:
                print("ต่อฉากจบไม่ได้:", str(e)[-300:])
                P.TTS_NOTES.append("ต่อฉากจบไม่สำเร็จ")
            shutil.rmtree(_work(d, "work_end"), ignore_errors=True)
        shutil.copy(out, d / "nomusic.mp4")  # 🎵 เก็บแบบไม่มีเพลงไว้ → เปลี่ยน/ลบเพลงหลังทำคลิปได้ในไม่กี่วิ ไม่ต้องทำใหม่
        if music:
            save(jid, progress=98, message="ใส่เพลงประกอบ")
            tmp = d / "output_music.mp4"
            P.add_music(out, music, _mvol(j, r), tmp)
            tmp.replace(out)
        if j["opts"].get("mode") == "game":  # 🎮 แพ็กลงคลิป: ภาพทำปก + ข้อความปก + ชื่อ/คำอธิบาย/แท็ก/บท
            try:
                durs = [P.probe(f)["duration"] for f in (rfiles or [])][-len(clips):] if rfiles else []
                _game_pack(jid, clips, durs, src)
            except Exception as e:
                traceback.print_exc()
                print("ทำแพ็กลงคลิปไม่ได้:", e)
        shutil.rmtree(work, ignore_errors=True)
        _make_post(jid)
        save(jid, qc=EC.add(_run_qc(jid, out), d, (j.get("plan") or {}).get("clips")))
        save(jid, status="done", step="done", progress=100, message="เสร็จแล้ว!",
             output_duration=P.probe(out)["duration"], warn=" • ".join(P.TTS_NOTES))
    except Exception as e:
        fail_job(jid, e)


def _game_pack(jid: str, clips: list[dict], durs: list[float], src: Path) -> None:
    import gamekit as GK
    d, j = job_dir(jid), jobs[jid]
    save(jid, progress=98, message="ทำแพ็กลงคลิป (ภาพทำปก + ชื่อ/คำอธิบาย/แท็ก/บท)")
    src_of = (lambda c: _resolve(c["src"]) if c.get("src") else src)
    frames = GK.sharp_frames(src_of, clips, d)
    if len(durs) != len(clips):
        durs = [float(c["end"]) - float(c["start"]) for c in clips]
    pk = GK.pack(j.get("plan") or {}, j["opts"], clips, durs, j["opts"].get("provider", "none"))
    pk["frames"] = [f.name for f in frames]
    save(jid, gpack=pk)


def _song_layout(j: dict, lay: str) -> str:
    """🎵 วิเคราะห์เพลง: แนวตั้งแบบครอปตัด MV/Lyric Video แนวนอนเหลือแค่ขอบภาพ → เห็นภาพเต็ม พื้นหลังเบลอ"""
    return "vertical_blur" if (j.get("opts") or {}).get("talk_style") == "song" and lay == "vertical_crop" else lay


def _windows(clips: list[dict], dur: float) -> list[tuple[float, float]]:
    """ช่วงของต้นฉบับที่จะขึ้นจอจริง (เผื่อบทพากย์ยาวกว่าภาพ)"""
    w = []
    for c in clips or []:
        if c.get("src"):
            continue
        if c.get("show"):
            w += [(float(x[0]), float(x[1])) for x in c["show"]]
        else:
            a = float(c["start"])
            w.append((a, min(dur, max(float(c["end"]), a + (0 if c.get("keep_audio") else SH.need_of(c)) + 1.0))))
    return w


def _nosub(jid: str, src: Path, clips: list[dict] | None = None) -> Path:
    """🧽 โหมดสรุปคลิป: ต้นฉบับมีซับฝัง (เช่น ซับอังกฤษคำต่อคำ) → ลบแล้วเติมภาพ (การ์ดจอ ไม่เกิน 60 วิ) ทำไม่ได้/ช้าไป → เบลอแถบนั้น
    ไม่ให้ซ้อนกับซับไทยของเรา · เฉพาะคลิปไม่เกิน 10 นาที · ทำครั้งเดียวต่องาน (เก็บไว้ใช้ตอนตัดต่อใหม่) · หาซับ ~2 วิ/นาที"""
    import footage as FT
    import subclean as SC
    j = jobs[jid]
    if j["opts"].get("mode") != "talk" or j.get("multi") or not src.exists() or j["opts"].get("talk_style") == "song":
        return src  # 🎵 วิเคราะห์เพลง: ตัวหนังสือใน MV/Lyric Video เป็นของคลิปเอง — เบลอแล้วเป็นแถบใหญ่กลางจอ (บอสไม่ชอบ)
    out = job_dir(jid) / "src_nosub.mp4"
    if (j.get("plan") or {}).get("fun") and not j["plan"].get("th"):
        return src  # 🤣 ตัวหนังสือในคลิปฮามักเป็นส่วนของมุก · ลบเฉพาะตอนที่เราขึ้นซับไทยทับ
    st = j.get("nosub") or {}
    mt = src.stat().st_mtime
    dur = float(j.get("duration") or 0) or float(P.probe(src).get("duration") or 0)
    win = _windows(clips, dur)
    if st.get("mtime") == mt and not (st.get("file") and not out.exists()):
        if not st.get("file"):
            return src
        if st.get("how") != "clean" or all(any(x[0] - 0.05 <= a and b <= x[1] + 0.05 for x in st.get("win") or []) for a, b in win):
            return out
    made, how = None, ""
    if 0 < dur <= 600:
        save(jid, message="🧽 ตรวจซับที่ฝังในคลิปต้นฉบับ")
        cb = FT.caption_band(src, dur)
        if cb and SC.ready() and win:
            save(jid, message="🧽 ลบซับที่ฝังในคลิป แล้วเติมภาพ (ไม่เกิน 75 วิ)")
            big = sorted((max(0.0, a - 2.0), min(dur, b + 2.0)) for a, b in win)  # เผื่อบอสแก้บทแล้วช่วงขยับ จะได้ไม่ต้องลบใหม่
            glue: list[list[float]] = []
            for a, b in big:
                if glue and a <= glue[-1][1] + 0.5:
                    glue[-1][1] = max(glue[-1][1], b)
                else:
                    glue.append([a, b])
            made, how, win = SC.clean(src, out, dur, cb, glue), "clean", glue
        if cb and not made:
            made, how = FT.blur_captions(src, out, dur, cb), "blur"
    save(jid, nosub={"mtime": mt, "file": bool(made), "how": how, "win": [[round(a, 2), round(b, 2)] for a, b in win]})
    return made or src


def _tall(frames: list) -> bool:
    """เฟรมจากคลิปต้นฉบับเป็นแนวตั้งไหม (โหมดคงขนาดเดิม: คลิปตั้ง → ปกตั้ง 1080x1920 · เคยได้ปกแนวนอนกับคลิปตั้ง)"""
    from PIL import Image
    for f in frames:
        try:
            with Image.open(f) as im:
                return im.height > im.width
        except Exception:
            continue
    return False


def _covers(jid: str, frames: list[Path], vertical: bool, title: str, summary: str, tag: str,
            work: Path, brand: dict) -> bool:
    """ปกดึงสายตา 3 แบบ (cover_1..3.jpg) → แบบแรกเป็น thumb.jpg  คืน False ถ้าทำไม่ได้เลย"""
    d, j = job_dir(jid), jobs[jid]
    r = j.get("render_opts") or {}
    work.mkdir(parents=True, exist_ok=True)
    for f in d.glob("cover_*.jpg"):
        f.unlink(missing_ok=True)
    rows: list = []  # บรรทัดที่ AI แบ่งไว้ (ปกแบบบล็อกเอียง)
    if r.get("cover_text"):
        text, accent = CV.parse_user_text(r["cover_text"])
    else:
        cached = j.get("cover_auto") or {}
        if cached.get("title") == title and cached.get("text"):
            text, accent, rows = cached["text"], cached.get("accent", ""), cached.get("lines") or []
        else:
            with P.gemini_deadline(45):  # ⏱ ข้อความบนปก: Gemini ยุ่ง → Ollama ในเครื่องเขียนแทน (เคยรอหลายนาทีก่อนเริ่มตัดต่อ)
                text, accent = CV.cover_text(title, summary, j["opts"].get("provider", "gemini"),
                                              "\n".join(str(s_.get("narration") or "") for s_ in (j.get("plan") or {}).get("scenes") or []))
            rows = CV.LINES.get(text) or []
            j["cover_auto"] = {"title": title, "text": text, "accent": accent, "lines": rows}
    if not text or not frames:
        return False
    W, H = (1080, 1920) if vertical else (1280, 720)
    outs = [d / f"cover_{k + 1}.jpg" for k in range(len(frames))]
    made = CV.make_covers(frames, outs, W, H, text, accent, tag, (brand or {}).get("text", ""), work,
                          None, rows, {k: (v or {}).get("box") for k, v in (((j.get("plan") or {}).get("look") or {}).get("imgs") or {}).items()})  # ปกไม่ใส่มาสคอต (บอสขอ — ปกโล่งดูสวยกว่า มาสคอตมีในคลิปแล้ว)
    if not made:
        return False
    shutil.copyfile(made[0], d / "thumb.jpg")
    save(jid, covers=[m.name for m in made], cover_pick=made[0].name, cover_used=text,
         cover_args={"W": W, "H": H, "text": text, "accent": accent, "tag": tag, "brand": (brand or {}).get("text", ""), "lines": rows})
    return True


async def cover_custom(req: Request):
    """📷 ทำปกจากรูปของบอสเอง (ข้อความ + 3 สไตล์เดียวกับปกอัตโนมัติ) → เพิ่มเป็นตัวเลือกที่ 4-6"""
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    a = j.get("cover_args")
    c1 = job_dir(jid) / "cover_1.jpg"
    if not a and j.get("cover_used") and c1.exists():  # งานเก่าก่อนอัปเดต: ใช้ขนาด/ข้อความจากปกเดิม
        from PIL import Image
        with Image.open(c1) as im:
            W_, H_ = im.size
        acc = (j.get("cover_auto") or {}).get("accent", "")
        a = {"W": W_, "H": H_, "text": j["cover_used"], "accent": acc,
             "tag": CV.tag_from_top((j.get("render_opts") or {}).get("toptext", "")), "brand": ""}
    if not a:
        return JSONResponse({"error": "งานนี้ยังไม่มีปก — สร้างคลิปให้เสร็จก่อน (ติ๊ก \"ภาพปกต้นคลิป\")"}, status_code=409)
    form = await req.form()
    up = form.get("image")
    if not up or not hasattr(up, "read"):
        return JSONResponse({"error": "เลือกรูปก่อน"}, status_code=400)
    data = await up.read()
    if len(data) > 30 * 1024 * 1024:
        return JSONResponse({"error": "รูปใหญ่เกิน 30MB"}, status_code=400)
    d = job_dir(jid)
    work = _work(d, "work_cover")
    work.mkdir(parents=True, exist_ok=True)
    src = work / "mine.png"
    try:
        from PIL import Image, ImageOps
        Image.open(io.BytesIO(data)).convert("RGB").save(src)  # รองรับ jpg/png/webp/heic(ถ้ามีตัวอ่าน)
        ImageOps.exif_transpose(Image.open(src)).save(src)
    except Exception:
        return JSONResponse({"error": "เปิดรูปนี้ไม่ได้ — ลองไฟล์ .jpg หรือ .png"}, status_code=400)
    text = str(form.get("text") or "").strip()[:60]
    if text:
        t_, acc = CV.parse_user_text(text)
    else:
        t_, acc = a["text"], a.get("accent", "")
    outs = [d / f"cover_{k}.jpg" for k in (4, 5, 6)]
    for f in outs:
        f.unlink(missing_ok=True)
    made = await asyncio.to_thread(CV.make_covers, [src, src, src], outs, a["W"], a["H"], t_, acc,
                                   a.get("tag", ""), a.get("brand", ""), work, None, a.get("lines") or [])
    shutil.rmtree(work, ignore_errors=True)
    if not made:
        return JSONResponse({"error": "ทำปกจากรูปนี้ไม่ได้"}, status_code=500)
    base = [c for c in (j.get("covers") or []) if c not in {o.name for o in outs}][:3]
    covers = base + [m.name for m in made]
    CV.choose(d, int(made[0].stem.split("_")[1]))
    save(jid, covers=covers, cover_pick=made[0].name)
    return JSONResponse({"ok": True, "covers": covers, "pick": made[0].name})


def _spread(items: list, n: int, first=None) -> list:
    """เลือก n อย่างกระจายทั่วรายการ (ให้ first มาก่อน)"""
    rest = [x for x in items if x is not first]
    pick = [first] if first is not None else []
    if rest:
        step = max(1, len(rest) // max(1, n - len(pick)))
        pick += rest[step // 2::step]
    return pick[:n]


def do_render_story(jid: str) -> None:
    d, j = job_dir(jid), jobs[jid]
    try:
        r, plan = j["render_opts"], j["plan"]
        r["depth"] = _depth_on(j)
        if plan.get("product") and str(r.get("voice", "")).startswith("clone:"):
            # โมเดลโคลนเสียงห้ามใช้เชิงพาณิชย์ (CC BY-NC-SA) — งานขายของ/affiliate ใช้ไม่ได้
            r = {**r, "voice": "gemini:Leda" if V.gemini_ready() else P.THAI_VOICES[0]["id"]}
            P.TTS_NOTES.append("งานขายสินค้าใช้เสียงโคลนไม่ได้ (สัญญาอนุญาตห้ามใช้เชิงพาณิชย์) จึงใช้เสียงอื่นแทน")
        ra = _auto_real(jid)  # 🔊 หาเสียงจริงคู่ไปกับการตัดคลิป
        work = _work(d)
        shutil.rmtree(work, ignore_errors=True)
        out = d / "output.mp4"
        brand = _brand(r)
        layout = "original" if r.get("layout") == "original" else "vertical_crop"
        thumb = d / "thumb.jpg"
        quick = bool(j.get("quick")) and thumb.exists()  # ✂️ ทำใหม่จากหน้าตัดต่อ: ใช้ปก/แคปชันเดิม (ไม่รอ Gemini ทำปก/แคปชันใหม่)
        (d / "output_base.mp4").unlink(missing_ok=True)
        if not quick:
            thumb.unlink(missing_ok=True)
        UP.prepare(d / "scenes", [s.get("img") or "" for s in plan["scenes"]], *((1920, 1080) if layout == "original" else (1080, 1920)),
                   progress=lambda m: save(jid, message=m))  # 🔎 รูปเล็กจากเน็ต → คมขึ้นก่อนทำปกและฉาก
        first = (d / "scenes" / plan["scenes"][0]["img"]) if plan["scenes"] and plan["scenes"][0].get("img") else None
        try:  # ปก 3 แบบจากภาพฉากเด่น (ฉากเปิด + ฉากช็อก/ตื่นเต้น + อื่นๆ)
            if quick:
                raise StopIteration
            save(jid, message="ทำภาพปก (3 แบบ)")
            imgs, seen = [], set()
            order = sorted(range(len(plan["scenes"])), key=lambda i: (
                0 if i == 0 else 1 if plan["scenes"][i].get("mood") in ("shock", "exciting", "hook") else 2, i))
            for i in order:
                im = plan["scenes"][i].get("img") or ""
                p_ = d / "scenes" / (ST.poster(im) if im else "")
                if im and p_.is_file() and p_ not in seen:
                    seen.add(p_)
                    imgs.append(p_)
                if len(imgs) == 3:
                    break
            if not _covers(jid, imgs, layout != "original", plan.get("title") or j["name"],
                           plan.get("summary", ""), CV.tag_from_top(brand.get("top", "")), work, brand):
                raise RuntimeError("ทำปกแบบใหม่ไม่ได้")
        except StopIteration:
            pass
        except Exception as e:
            print("ทำปกแบบใหม่ไม่ได้ ใช้แบบเรียบ:", e)
            if first and first.exists():
                try:
                    P.make_thumbnail(first, 0, "original" if layout == "original" else "vertical_blur",
                                     plan.get("title") or j["name"], "", thumb, work, brand)
                except Exception as e2:
                    print("ทำภาพปกไม่ได้:", e2)
        try:  # 🎯 ภาพที่บอสเปลี่ยนเองตอนตรวจบท ยังไม่มีคะแนน → ให้คะแนนเฉพาะภาพที่ใช้จริง (เพดาน 10 วิ)
            plan["match_weak"] = [k + 1 for k in ST.match_scores(plan, d / "scenes", cap=10, current_only=True)]
        except Exception as e:
            print("ให้คะแนนภาพไม่ได้:", e)
        ST.render_story(plan, d / "scenes", work, out, voice=r["voice"], tone=r.get("tone", "natural"), rate=r["rate"], layout=layout,
                        sfx=r.get("gfx_sfx", True), ai_motion=bool(r.get("ai_motion")),
                        ambience=r.get("ambience", True), sound_dir=ASSETS / "sfx",
                        frame=r.get("frame", "full"), less_text=r.get("less_text", True),
                        subtitles=_subs(r), brand=brand, style=j["opts"].get("style", "cinematic"),
                        cover=thumb if r.get("cover") and thumb.exists() else None,
                        punchy=bool(r.get("punchy")),
                        music=asset_path("music", r.get("music") or "") or None,
                        progress=lambda pct, msg: save(jid, progress=pct * 0.97, message=msg))
        # เครดิตภาพสัญญาอนุญาตเสรี (Wikimedia Commons) ที่ใช้จริง → ใส่ในคำอธิบายคลิป
        plan["credits"] = list(dict.fromkeys(
            c for c in (imagegen.credit_of(d / "scenes" / s_["img"]) for s_ in plan["scenes"] if s_.get("img")) if c))
        if r.get("music") and (mc := SS_credit(r["music"])):  # 🎵 เพลง CC BY ต้องมีเครดิตในคำอธิบาย (ไม่มี = โดนเคลม)
            plan["credits"].append(mc)
        save(jid, plan=plan)  # ภาพที่วาดเพิ่มระหว่างตัดต่อ
        if brand.get("mascot") and not MS.is_pack(brand["mascot"]):  # ชุดหลายท่า = ใส่ทีละฉากไปแล้ว
            save(jid, progress=97, message="ใส่มาสคอต")
            try:
                tmp = d / "output_mascot.mp4"
                MS.put(out, tmp, brand, r.get("frame", "full"), progress=lambda p: save(jid, message=f"🐷 มาสคอตพูดตามเสียง {p * 100:.0f}%"))
            except Exception as e:
                print("ใส่มาสคอตไม่ได้:", str(e)[-300:])
                P.TTS_NOTES.append("ใส่มาสคอตในคลิปไม่สำเร็จ")
        music = asset_path("music", r.get("music") or "")
        if r.get("endscreen") and not str(r.get("layout", "original")).startswith("vertical"):
            save(jid, progress=97, message="ต่อฉากจบ 20 วิ (ไว้วางปุ่มติดตาม/คลิปถัดไป)")
            try:
                P.end_screen(out, out, _work(d, "work_end"), r.get("channel") or "")
            except Exception as e:
                print("ต่อฉากจบไม่ได้:", str(e)[-300:])
                P.TTS_NOTES.append("ต่อฉากจบไม่สำเร็จ")
            shutil.rmtree(_work(d, "work_end"), ignore_errors=True)
        (d / "noreal.mp4").unlink(missing_ok=True)
        for s_ in plan["scenes"]:
            s_.pop("t_raw", None)
        if ra:
            save(jid, progress=97, message="หาเสียงจริงของเรื่องนี้")
            its, nt = ra(out)
            if its:
                save(jid, real=its)
                P.TTS_NOTES.append("🔊 ใส่เสียงจริงให้ " + str(len(its)) + " จุด (" + " · ".join(x["title"][:40] for x in nt) + ") แก้หรือลบได้ที่ปุ่ม ใส่เสียงจริง")
        if j.get("real"):  # 🔊 เสียงจริงจากลิงก์ที่บอสวางไว้ → แทรกให้เหมือนเดิม
            save(jid, progress=97, message="แทรกเสียงจริงจากลิงก์")
            try:
                shutil.copy(out, d / "noreal.mp4")
                _real_insert(jid, plan, out)
            except Exception as e:
                print("แทรกเสียงจริงไม่ได้:", str(e)[-200:])
                P.TTS_NOTES.append("แทรกเสียงจริงจากลิงก์ไม่สำเร็จ")
                save(jid, real_got=[])
        shutil.copy(out, d / "nomusic.mp4")  # 🎵 เก็บแบบไม่มีเพลงไว้ → เปลี่ยน/ลบเพลงหลังทำคลิปได้ในไม่กี่วิ ไม่ต้องทำใหม่
        if music:
            save(jid, progress=98, message="ใส่เพลงประกอบ")
            tmp = d / "output_music.mp4"
            P.add_music(out, music, _mvol(j, r), tmp)
            tmp.replace(out)
        if j.get("overlays"):  # ✨ ตัวหนังสือ/สติกเกอร์/เสียงที่บอสใส่จากหน้าตัดต่อ
            save(jid, progress=99, message="ใส่ตัวหนังสือ/สติกเกอร์/เสียงที่เพิ่มไว้")
            try:
                _apply_overlays(jid)
            except Exception as e:
                print("ใส่ของที่เพิ่มไว้ไม่ได้:", str(e)[-200:])
        shutil.rmtree(work, ignore_errors=True)
        if not quick:
            _make_post(jid)
        own = [f"ฉาก {k + 1} ({int(s_.get('t') or 0) // 60}:{int(s_.get('t') or 0) % 60:02d})"
               + (f" {s_['search']}" if s_.get("search") else "")
               for k, s_ in enumerate(plan["scenes"]) if s_.get("need_own")]
        if own:  # ⚡ ฉากที่ต้องใส่ภาพเองใน CapCut พร้อมเวลาในคลิป
            P.TTS_NOTES.append(f"📌 ใส่ภาพเองใน CapCut {len(own)} ฉาก: " + " · ".join(own))
        fnotes = [x.strip() for x in (plan.get("note") or "").split("·") if x.strip().startswith(("🎬", "🤖"))]
        P.TTS_NOTES.extend(fnotes)  # ผลการใช้คลิปจากลิงก์ ให้เห็นในหน้าเสร็จด้วย (โหมดทำให้เสร็จอัตโนมัติไม่ผ่านหน้าตรวจบท)
        save(jid, qc=EC.add(_run_qc(jid, out, plan.get("scenes")), d, plan.get("scenes")))
        save(jid, status="done", step="done", progress=100, message="เสร็จแล้ว!", quick=False,
             output_duration=P.probe(out)["duration"], warn=" • ".join(P.TTS_NOTES))
    except Exception as e:
        save(jid, quick=False)
        fail_job(jid, e)


VID_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv")


def _save_own(part: Path, folder: Path, stem: str) -> Path | None:
    """ไฟล์ที่บอสอัปโหลด → folder/stem.jpg (รูป) หรือ stem.mp4 + stem.png ภาพตัวอย่าง (คลิป)"""
    from PIL import Image, ImageOps
    folder.mkdir(parents=True, exist_ok=True)
    try:
        if _is_video_file(part):
            out = folder / f"{stem}.mp4"
            shutil.move(str(part), out)
            P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", "0.5", "-i", str(out), "-frames:v", "1",
                   "-vf", "scale=640:-2", str(out.with_suffix(".png"))])
            return out
        out = folder / f"{stem}.jpg"
        im = ImageOps.exif_transpose(Image.open(part)).convert("RGB")
        im.thumbnail((2560, 2560))
        im.save(out, quality=92)
        part.unlink(missing_ok=True)
        return out
    except Exception as e:
        print("ใช้ไฟล์ประกอบไม่ได้:", str(e)[-200:])
        part.unlink(missing_ok=True)
        return None


def _shots_public(sh: list[dict]) -> list[dict]:
    return [{k: x.get(k, "") for k in ("start", "end", "text", "chapter", "head", "type", "show", "search", "onscreen", "own",
                                       "auto", "auto_alts", "focus", "cam", "tr", "trd", "a_off", "split", "hold", "gfx", "pin")}
            | ({"live": x["live"], "cap": x.get("cap") or "", "lid": x.get("lid") or "", "gain": x.get("gain") or 0, "show": x.get("show") or ""} if x.get("live") else {}) for x in sh]


def _match_own(sh: list[dict], ref_dir: Path, d: Path, prog, title: str = "", out: dict | None = None, later: bool = False) -> int:
    """จับคู่รูป/คลิปของบอสกับช็อต (AI ดูภาพ+ประโยค · AI ไม่ว่าง = เรียงตามลำดับชื่อไฟล์) → shot["own"]"""
    import story as ST
    own = d / "own"
    own.mkdir(parents=True, exist_ok=True)
    refs = []
    for f in sorted(ref_dir.iterdir()):
        if f.suffix.lower() in (".jpg",) + VID_EXT:
            dst = own / f.name
            shutil.move(str(f), dst)
            if f.with_suffix(".png").exists():
                shutil.move(str(f.with_suffix(".png")), dst.with_suffix(".png"))
            refs.append(dst)
    shutil.rmtree(ref_dir, ignore_errors=True)
    body = [x for x in sh if not x.get("head")]
    if not refs or not body or later:
        return 0
    return _match_photos(sh, body, refs, prog, title, out)


def _match_photos(sh: list[dict], body: list[dict], refs: list[Path], prog, title: str, out: dict | None = None) -> int:
    prog(97, f"🖼 จับคู่รูป/คลิปของบอส {len(refs)} ไฟล์กับประโยค")
    import visionmatch as VM
    r = VM.assign([x["text"] for x in body], [float(x.get("end") or 0) - float(x.get("start") or 0) for x in body], refs, [], title,
                  say=lambda m: prog(97, "🎯 " + m))
    n = 0
    for k, (x, f) in enumerate(zip(body, r["pick"])):
        x["doubt"] = k in r["doubt"]
        if f is not None:
            x["own"] = f.name
            n += 1
    if out is not None:
        out["how"] = r["how"]
    return n


def _anime(jid: str, shots: list[dict]) -> dict | None:
    """🎭 เรื่องอนิเมะของคลิปนี้ (ใช้ภาพตัวละครทางการเทียบหน้า) · ไม่ใช่อนิเมะ/ต่อเน็ตไม่ได้ = None"""
    try:
        import castcheck as CC
        return CC.work_of(SR.of_shots(jobs[jid].get("name") or "", shots))
    except Exception as e:
        print("🎭 หาข้อมูลตัวละครไม่ได้:", str(e)[:120])
        return None


def _vis_footage(jid: str, sh: list[dict], vids: list[Path], prog) -> int | None:
    """🎯 รูปของบอส + ฉากจากคลิปต้นฉบับ → Gemini เลือกให้ทุกช็อตพร้อมกันโดยรู้ทั้งเรื่อง · None = Gemini ไม่ว่าง (ใช้วิธีเดิม)"""
    import autocut as AC
    import footage as FT
    import visionmatch as VM
    d = job_dir(jid)
    own = d / "own"
    own.mkdir(exist_ok=True)
    body = [x for x in sh if not x.get("head") and (x.get("text") or "").strip()]
    photos = [f for f in AC._pool(own) if not f.name.startswith(("foot_", AC.AUTO))]
    wk = _work(d, "work_foot")
    sc = FT.scene_pool(vids, wk, max(150, min(240, round(1.4 * len(body)))), lambda p, m: prog(30 + p * 0.3, m)) if vids else []
    if not sc and len(photos) < 2:
        return None
    lens = [float(x.get("end") or 0) - float(x.get("start") or 0) for x in body]
    r = VM.assign([x["text"] for x in body], lens, photos, sc, (jobs[jid].get("opts") or {}).get("title") or "",
                  say=lambda m: prog(62, "🎯 " + m), videos=vids, work=wk / "names", anime=_anime(jid, body))
    if r["how"] != "gemini":
        return None
    n, made = 0, {}
    for k, (x, p) in enumerate(zip(body, r["pick"])):
        if x.get("pin"):
            continue
        x["doubt"] = k in r["doubt"]
        for key in ("own", "auto", "auto_alts", "hold"):
            x.pop(key, None)
        if p is None:
            continue
        if isinstance(p, Path):
            x["own"] = p.name
            n += 1
            continue
        prog(70 + 28 * k / max(1, len(body)), f"ตัดฉากจากคลิป ช็อต {k + 1}/{len(body)}")
        key = (str(p["video"]), p["start"])
        if key not in made:
            out = own / f"foot_{sh.index(x):03}.mp4"
            try:
                FT.cut_at(p["video"], p["start"], max(1.6, min(p["len"], lens[k] + 0.8)), out)
                made[key] = out.name
            except Exception as e:
                print(f"ไม่ใช้ฉากของช็อต {k + 1}:", str(e)[:120])
                made[key] = ""
        if made[key]:
            x["own"] = made[key]
            n += 1
    clips = {own / v for v in made.values() if v}
    prog(93, "🔍 ตรวจซ้ำว่าภาพถูกตัวไหม + ตรวจซับ/โลโก้ในฉากที่ตัดมา")
    ri = r.get("r") or {}
    cast, need = ri.get("cast") or {}, ri.get("need") or (lambda i: [])
    used = sorted({own / x["own"] for x in body if x.get("own") and not x.get("pin")})
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as ex:  # ถามพร้อมกัน ไม่บวกเวลากัน
        f1 = ex.submit(VM.text_check, sorted(clips), wk / "txt") if clips else None
        f2 = ex.submit(VM.confirm, used, ri, wk / "who")
        nogo, sure = ({f.name for f in f1.result()} if f1 else set()), f2.result()
    if clips:
        import imgcheck as IC
        IC.subs_ok(own, [c.name for c in clips if c.name not in nogo])  # Gemini ดูแล้วว่าสะอาด → ไม่ต้องเตือนบอสซ้ำ

    def clash(m: str, k: int) -> bool:
        """สองรอบเห็นไม่ตรงกัน: รอบหลังแน่ใจว่าเป็นคนละตัวกับที่ประโยคพูดถึง"""
        return bool(sure.get(m)) and VM.fits(sure[m], need(k), cast) == 9
    todo = [k for k, x in enumerate(body) if x.get("own") and not x.get("pin") and (x["own"] in nogo or clash(x["own"], k))]
    ncl = sum(clash(body[k]["own"], k) for k in todo)
    if ncl > 0.5 * max(1, len(body)):  # ขัดกันเกินครึ่ง = รอบไหนผิดก็ไม่รู้ → ไม่สลับมั่ว แจ้งบอส
        print(f"🔍 สองรอบเห็นไม่ตรงกัน {ncl}/{len(body)} ช็อต — ไม่สลับเอง แจ้งให้ดู")
        for k in todo:
            body[k]["doubt"] = body[k].get("doubt") or clash(body[k]["own"], k)
        todo, sure = [k for k in todo if body[k]["own"] in nogo], {}
    sw = 0
    for k in todo:  # ผิดตัว/มีตัวหนังสือฝัง → ภาพตัวเลือกถัดไปที่เป็นตัวละครเดียวกันและผ่านการตรวจ
        x = body[k]
        near = {body[q].get("own") for q in (k - 1, k + 1) if 0 <= q < len(body)}
        opts = [p.name if isinstance(p, Path) else made.get((str(p["video"]), p["start"]), "") for p in r["rank"].get(k) or []]
        opts = [m for m in opts if m and m not in nogo and not clash(m, k)]
        nx = next((m for m in opts if m not in near), "")
        if nx:
            x["own"] = nx
            sw += 1
        else:
            x.pop("own", None)
            x["doubt"] = True
            n -= 1
    print(f"🔍 ภาพผิดตัว {ncl} · มีตัวหนังสือฝัง {len(todo) - ncl if ncl <= len(todo) else 0} → เปลี่ยนให้ {sw} · ไม่มีภาพที่ตรง {len(todo) - sw}")
    try:
        n += _find_missing(jid, sh, body, lens, vids, prog, who=ri)
    except Exception as e:
        print("🔎 หาฉากที่ขาดไม่ได้:", str(e)[-150:])
    save(jid, vis=True)
    return n


def _find_missing(jid: str, sh: list[dict], body: list[dict], lens: list[float], vids: list[Path], prog, cap: float = 300,
                  who: dict | None = None) -> int:
    """🔎 ช็อตที่ไม่มีภาพตรงเลย → ค้น YouTube เฉพาะฉากนั้น → Gemini เทียบกับบทก่อนใส่ · เพดานรวม ~5 นาที · ไม่ตรง = ไม่ใส่"""
    import footage as FT
    import visionmatch as VM
    from collections import defaultdict
    from concurrent.futures import ThreadPoolExecutor, wait
    d, t0 = job_dir(jid), time.time()
    o = jobs[jid].get("opts") or {}
    from collections import Counter
    cnt: Counter = Counter()
    over = set()
    for k, x in enumerate(body):  # 🔁 รูปเดิมวนเกิน 3 ครั้ง (รูปน้อยกว่าบท) → นับเป็นช็อตที่ขาดด้วย
        cnt[x.get("own") or ""] += 1
        if x.get("own") and cnt[x["own"]] > 3 and not x.get("pin"):
            over.add(k)
    miss = [k for k, x in enumerate(body) if (x.get("doubt") or k in over) and not x.get("pin")]
    if len(miss) < 2 or not (o.get("foot_auto") or o.get("foot_urls")):
        return 0
    qs: dict = defaultdict(float)
    for k in miss:
        q = (body[k].get("search") or "").strip()
        if q:
            qs[q] += lens[k]
    top = sorted(qs, key=lambda q: -qs[q])[:5]
    prog(94, f"🔎 หาฉากที่ขาด {len(miss)} ช็อต")
    known, urls = set(o.get("foot_urls") or []) | set(jobs[jid].get("foot_found") or []), []
    for q in top:
        try:
            for r in FT._search(q, 5):
                if 40 <= r["duration"] <= 900 and r["url"] not in known and "/shorts/" not in r["url"]:
                    known.add(r["url"])
                    urls.append(r["url"])
                    break
        except Exception as e:
            print("🔎 ค้นไม่ได้:", q, str(e)[:100])
        if time.time() - t0 > 60 or len(urls) >= 4:
            break
    if not urls:
        return 0
    ex = ThreadPoolExecutor(2)
    fs = [ex.submit(FT.fetch, [u], d / "footage3" / str(k)) for k, u in enumerate(urls)]
    wait(fs, timeout=max(20, cap * 0.45 - (time.time() - t0)))
    ex.shutdown(wait=False, cancel_futures=True)
    new = [v for f in fs if f.done() and not f.cancelled() and not f.exception() for v in f.result()]
    if not new or time.time() - t0 > cap * 0.65:
        return 0
    sc = FT.scene_pool(new, _work(d, "work_foot3"), 90)
    if not sc:
        return 0
    prog(96, f"🔎 Gemini ดู {len(sc)} ฉากใหม่")
    tiles = [{"code": f"V{k + 1}", "img": s["img"]} for k, s in enumerate(sc)]
    r = VM.ask([x["text"] for x in body], tiles, o.get("title") or "", max(25, cap - (time.time() - t0)), only=set(miss), known=who)
    n, old = 0, {}
    if r:
        want = {i: r["lines"].get(k) or [] for i, k in enumerate(miss)}
        codes = VM.choose(want, len(miss), [lens[k] for k in miss], {f"V{k + 1}": {"key": f"V{k + 1}", "len": s["len"]} for k, s in enumerate(sc)})
        for i, (k, c) in enumerate(zip(miss, codes)):
            if not c or c not in want[i]:  # เอาเฉพาะที่ Gemini บอกว่าตรงกับประโยคนี้เอง
                continue
            p, out = sc[int(c[1:]) - 1], d / "own" / f"foot_{sh.index(body[k]):03}b.mp4"  # คนละชื่อกับรอบแรก (ช็อตอื่นอาจใช้ไฟล์เดิมอยู่)
            try:
                FT.cut_at(p["video"], p["start"], max(1.6, min(p["len"], lens[k] + 0.8)), out)
                old[k] = (body[k].get("own"), body[k].get("doubt"))
                body[k]["own"], body[k]["doubt"] = out.name, False
                n += 1
            except Exception as e:
                print("🔎 ตัดฉากไม่ได้:", str(e)[:100])
        if n:  # 🧹 คลิปที่เพิ่งหา: มีซับ/โลโก้/หน้ายูทูบเบอร์ → ไม่ใช้ กลับไปใช้ภาพเดิม
            bad = {f.name for f in VM.text_check(sorted({d / "own" / body[k]["own"] for k in old}), _work(d, "work_foot3") / "txt", 40)}
            for k, (o_, dt) in old.items():
                if body[k]["own"] in bad:
                    body[k].pop("own", None)
                    if o_:
                        body[k]["own"] = o_
                    body[k]["doubt"] = True if dt or not o_ else dt
                    n -= 1
    shutil.rmtree(_work(d, "work_foot3"), ignore_errors=True)
    print(f"⏱ 🔎 หาฉากที่ขาด {len(miss)} ช็อต → ได้ {n} · {time.time() - t0:.0f} วิ")
    return n


def _match_new(jid: str) -> None:
    """🎯 ปุ่ม "จับคู่ภาพใหม่ทั้งคลิป": ใช้คลิปต้นฉบับที่โหลดไว้แล้ว + รูปของบอส (ช็อตที่บอสเลือกเองไม่แตะ)"""
    d = job_dir(jid)

    def prog(pct, msg):
        save(jid, foot={"status": "working", "progress": round(pct), "message": msg})
    try:
        if _ep_footage(jid, list((jobs[jid].get("opts") or {}).get("foot_urls") or []), prog):  # 📺 มีเพลย์ลิสต์: เลือกตอน+ฉากใหม่ (ตอนที่โหลดแล้วไม่โหลดซ้ำ)
            return
        sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        vids = [f for k in ("footage", "footage2") if (d / k).is_dir() for f in sorted((d / k).iterdir()) if f.suffix.lower() in VID_EXT]
        n = _vis_footage(jid, sh, vids, prog)
        if n is None:
            raise RuntimeError("Gemini ไม่ว่าง/โควตาหมดตอนนี้ — ภาพเดิมยังอยู่ครบ ลองกดใหม่อีกครั้งภายหลัง")
        (d / "shots.json").write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
        shutil.rmtree(_work(d, "work_foot"), ignore_errors=True)
        save(jid, shots=_shots_public(sh), imgchk=None,
             foot={"status": "done", "progress": 100, "message": "จับคู่ภาพใหม่แล้ว — กดตัดต่อเลยได้", "matched": n, "total": n, "how": "gemini"})
    except Exception as e:
        traceback.print_exc()
        save(jid, foot={"status": "error", "progress": 0, "message": P.error_text(e)})


def _voice_chunks(text: str, hi: int = 1500) -> list[tuple[str, float]]:
    """บทคลิปยาว → [(ข้อความ, เงียบหลังท่อน วิ)] · รวมหลายย่อหน้าเป็นก้อนยาว ~1,500 ตัว
    (เคยส่งทีละย่อหน้า → 89 ท่อน น้ำเสียง/ระดับเสียงเริ่มใหม่ทุกประโยค ฟังเพี้ยน · ในเว็บ Paxa วางทั้งบทจึงเนียนกว่า)"""
    import shots as SH
    out: list = []
    for para in re.split(r"\n+", text or ""):
        m = SH.HEAD.match(para)
        hd, rest = (m.group(1), "") if m else P.script_heading(para)
        if hd is not None:  # ชื่อบท: ไม่พากย์ แค่เว้นจังหวะนานขึ้น
            if out:
                out[-1][1] = 0.7
            continue
        rest = P.glue_mai_yamok(rest).strip()
        cur, parts = "", []
        for w in re.split(r"(?<=\s)", rest):
            if cur and len(cur) + len(w) > hi:
                parts.append(cur.strip())
                cur = ""
            cur += w
        if cur.strip():
            if parts and len(cur) < 40:
                parts[-1] += " " + cur.strip()
            else:
                parts.append(cur.strip())
        for k, t in enumerate(parts):
            if out and out[-1][1] == 0.35 and k == 0 and len(out[-1][0]) + len(t) < hi:
                out[-1][0] += "\n\n" + t  # ย่อหน้าถัดไป ก้อนเดียวกัน
                out[-1][1] = 0.35 if len(parts) == 1 else 0.12
            else:
                out.append([t, 0.35 if k == len(parts) - 1 else 0.12])
    if len(out) > 1 and len(out[-1][0]) < 200 and out[-2][1] < 0.7:  # เศษท้ายสั้นๆ → รวมกับก้อนก่อน
        tail = out.pop()
        out[-1][0] += "\n\n" + tail[0]
    return [(t, g) for t, g in out if re.search(r"\w", t)]


def _pitch(f: Path) -> float:
    """ระดับเสียงกลาง (Hz) ของไฟล์พากย์ — ฟังสูงสุด 3 นาทีแรก"""
    import subprocess
    import numpy as np
    a = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-t", "180", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                                     capture_output=True, timeout=120).stdout, np.float32)
    out = []
    for i in range(0, len(a) - 1024, 800):
        w = a[i:i + 1024]
        if float((w ** 2).mean()) < 9e-4:
            continue
        w = w - w.mean()
        r = np.fft.irfft(np.abs(np.fft.rfft(w, 2048)) ** 2)[:260]
        k = int(np.argmax(r[45:230])) + 45
        if r[k] > 0.45 * r[0]:
            out.append(16000 / k)
    return float(np.median(out)) if len(out) >= 40 else 0.0


def _same_tone(files: list[Path]) -> int:
    """🗣 ก้อนที่ระดับเสียงเพี้ยนจากค่ากลางของคลิป 2-12% → ปรับเข้าหากัน (ความเร็วเท่าเดิม) · ต่างกว่านั้น = ไม่ฝืน เสียงจะผิดธรรมชาติ"""
    if len(files) < 2:
        return 0
    ps = [_pitch(f) for f in files]
    ok = sorted(p for p in ps if p)
    if len(ok) < 2:
        return 0
    mid, n = (ok[(len(ok) - 1) // 2] + ok[len(ok) // 2]) / 2, 0
    for f, p in zip(files, ps):
        r = mid / p if p else 1.0
        if 0.02 < abs(r - 1) <= 0.12:
            tmp = f.with_name(f.stem + "_tone.mp3")
            P.run(["ffmpeg", "-y", "-hide_banner", "-i", str(f), "-af",
                   f"aresample=44100,asetrate={round(44100 * r)},aresample=44100,atempo={1 / r:.5f}", "-c:a", "libmp3lame", "-q:a", "2", str(tmp)], timeout=180)
            tmp.replace(f)
            n += 1
    print("🗣 ระดับเสียงแต่ละก้อน (Hz):", [round(p) for p in ps], f"· ปรับ {n} ก้อน")
    return n


def _make_long_voice(jid: str, prog) -> str:
    """🗣 สร้างเสียงพากย์ทั้งบทด้วยเสียงที่เลือก → voice.wav เป็นไฟล์เสียงของงาน · คืนคำเตือน (ถ้าได้เสียงสำรอง)"""
    d, o = job_dir(jid), jobs[jid]["opts"]
    v_ = str(o["voice"])  # Paxa รับได้ 4,900 ตัว/ครั้ง → ก้อนใหญ่สุดเท่าที่ปลอดภัย (รอยต่อน้อย โทนเดียวกัน)
    ch = _voice_chunks(o["text"], 300 if v_.startswith("clone:") else 3900 if v_.startswith("paxa:") else 1500)
    if not ch:
        raise RuntimeError("บทว่าง")
    t0, wd = time.time(), d / "voice_parts"
    wd.mkdir(exist_ok=True)
    prog(1, "🗣 เตรียมคำอ่านชื่อ")
    V.prepare([t for t, _ in ch])
    tried = SAY.before([t for t, _ in ch], v_, wd, long=True, progress=lambda m: prog(1, m))  # 🗣 ลองอ่านชื่อใหม่ก่อนพากย์ทั้งบท (เพดาน 45 วิ)
    files = P.tts_all([t for t, _ in ch], wd, o["voice"], int(o.get("rate") or 0), o.get("tone") or "natural",
                      lambda p, m: prog(min(2, p / 50), "🗣 " + m), total=100)
    miss = [k for k, f in enumerate(files) if not f or not Path(f).exists()]
    if miss:
        raise RuntimeError(f"สร้างเสียงพากย์ไม่ครบ ({len(miss)} จาก {len(ch)} ท่อน) — ลองใหม่ หรือเลือกเสียงอื่น")
    for k, (f, (t, _)) in enumerate(zip(files, ch)):  # ก้อนยาวอาจถูกตัดจบก่อน → เสียงสั้นผิดปกติ = พากย์ก้อนนั้นใหม่เป็นสองท่อน
        if len(t) > 200 and float(P.probe(Path(f))["duration"]) < len(t) / 24:
            print(f"🗣 ก้อน {k + 1} เสียงสั้นผิดปกติ — พากย์ใหม่")
            two = _voice_chunks(t, max(200, len(t) // 2 + 60))
            sub = wd / f"re{k}"
            sub.mkdir(exist_ok=True)
            ff = [x for x in P.tts_all([a for a, _ in two], sub, o["voice"], int(o.get("rate") or 0), o.get("tone") or "natural",
                                       lambda p, m: None, total=100) if x]
            (sub / "l.txt").write_text("\n".join(f"file '{Path(x).name}'" for x in ff), encoding="utf-8")
            P.run(["ffmpeg", "-y", "-hide_banner", "-f", "concat", "-safe", "0", "-i", str(sub / "l.txt"), "-c:a", "libmp3lame", "-q:a", "2", str(wd / f"fix{k}.mp3")], timeout=120)
            files[k] = wd / f"fix{k}.mp3"
    try:
        _same_tone([Path(f) for f in files])
    except Exception as e:
        print("🗣 ปรับโทนเสียงไม่ได้ (ใช้เสียงเดิม):", str(e)[-150:])
    if BR.on(jid, o["voice"]) and {u for u in P.LAST_TTS_USED if u} <= {o["voice"]}:  # 🌬 บทยาว เว้นช่องกว้างกว่าคลิปสั้น ฟังไม่รัว
        files = BR.clean_all(files, keep=0.45, cap=60)
    lst = []
    for k, (f, (_, gap)) in enumerate(zip(files, ch)):
        w = wd / f"p{k:03}.wav"
        P.run(["ffmpeg", "-y", "-hide_banner", "-i", str(f), "-af", f"apad=pad_dur={gap}", "-ar", "44100", "-ac", "2", str(w)], timeout=120)
        lst.append(f"file '{w.name}'")
    (wd / "list.txt").write_text("\n".join(lst), encoding="utf-8")
    P.run(["ffmpeg", "-y", "-hide_banner", "-f", "concat", "-safe", "0", "-i", str(wd / "list.txt"), "-c", "copy", str(d / "source.wav")], timeout=300)
    used = {u for u in P.LAST_TTS_USED if u}
    shutil.rmtree(wd, ignore_errors=True)
    save(jid, source="source.wav")
    print(f"⏱ 🗣 พากย์ทั้งบท {len(ch)} ท่อน {time.time() - t0:.0f} วิ")
    save(jid, say_tried=tried)
    return "" if not used or used == {o["voice"]} else "เสียงที่เลือกใช้ไม่ได้ตอนนี้ (เครดิต/โควตา) — คลิปนี้ได้เสียงสำรองมาแทน"


def _fix_long_voice(jid: str, sh: list[dict], audio: Path) -> str:
    """🗣 คลิปยาว: ช็อตที่ตัวฟังตรวจจับได้ว่าอ่านเพี้ยน → พากย์ใหม่เฉพาะช็อตนั้น (≤3 ช็อต/300 ตัวอักษร) แทนลงที่เดิม เวลาไม่เลื่อน"""
    d, o = job_dir(jid), jobs[jid]["opts"]
    tried, fx, wd = jobs[jid].get("say_tried") or {}, {}, d / "say_fix"
    try:
        f = d / "ear.json"
        its = [{**i, "scene": i["shot"]} for i in (json.loads(f.read_text(encoding="utf-8")).get("items") or []) if i.get("why") == "ear" and i.get("shot") is not None] if f.exists() else []
        if its:
            wd.mkdir(exist_ok=True)
            seg: dict = {}
            for k in {i["scene"] for i in its}:
                seg[k] = wd / f"old_{k:03}.wav"
                P.run(["ffmpeg", "-y", "-hide_banner", "-ss", f"{sh[k]['start']:.3f}", "-to", f"{sh[k]['end']:.3f}", "-i", str(audio), "-ac", "1", "-ar", "44100", str(seg[k])], timeout=60)
            fx = SAY.after(seg, [x.get("text") or "" for x in sh], its, str(o["voice"]), int(o.get("rate") or 0), wd)
            reps = []
            for k, p in fx["files"].items():
                p = BR.clean_all([p], keep=0.45)[0] if BR.on(jid, o["voice"]) else p
                a, b = _pitch(seg[k]), _pitch(Path(p))
                if a and b and .02 < abs(a / b - 1) <= .12:  # โทนเสียงเท่าประโยครอบข้าง
                    q = wd / f"tone_{k:03}.mp3"
                    P.run(["ffmpeg", "-y", "-hide_banner", "-i", str(p), "-af", f"aresample=44100,asetrate={round(44100 * a / b)},aresample=44100,atempo={b / a:.5f}", "-c:a", "libmp3lame", "-q:a", "2", str(q)], timeout=60)
                    p = q
                reps.append({"a": sh[k]["start"], "b": sh[k]["end"], "path": Path(p)})
            if reps:
                tmp = d / "source_fix.wav"
                P.voice_replace(audio, reps, tmp)
                if abs(float(P.probe(tmp)["duration"]) - float(P.probe(audio)["duration"])) < .3:
                    tmp.replace(audio)
                    EC.fixed(d, set(fx["words"]))
                else:
                    tmp.unlink(missing_ok=True)
                    fx["files"] = {}
    except Exception as e:
        print("🗣 พากย์แก้คำเพี้ยนในคลิปยาวไม่ได้ (ใช้เสียงเดิม):", str(e)[-200:])
        fx = {**fx, "files": {}}
    shutil.rmtree(wd, ignore_errors=True)
    return SAY.note(tried, fx)


def do_shots(jid: str) -> None:
    """📋 แบ่งช็อตตามเสียงจริง + AI แนะนำภาพ → ไฟล์ให้บอสไปตัดต่อเองใน CapCut"""
    import shots as SH
    V.reset()  # เติมเครดิตเสียงแล้ว → ลองใหม่ทุกครั้งที่เริ่มงาน (เดิมจำว่า "หมด" ค้างจนกว่าจะเปิดโปรแกรมใหม่)
    d, j = job_dir(jid), jobs[jid]
    o = j["opts"]

    def prog(pct, msg):
        save(jid, status="analyzing", step="transcribe", progress=round(pct), message=msg)
    try:
        save(jid, name="📋 " + (o.get("title") or "คลิปยาว"))
        vwarn, new_voice = "", bool(o.get("voice") and not j.get("source"))
        if o.get("voice") and not j.get("source"):  # 🗣 พากย์ในโปรแกรม ไม่ต้องไปสร้างเสียงที่เว็บอื่น
            vwarn = _make_long_voice(jid, prog)
        audio = d / j["source"]
        sh = SH.split_script(o["text"])
        if not [x for x in sh if not x.get("head")]:
            raise RuntimeError("บทว่าง")
        prog(2, f"แบ่งบทได้ {len([x for x in sh if not x.get('head')])} ช็อต — กำลังหาเวลาของแต่ละช็อต")
        total = SH.align(sh, audio, d, prog, hq=True)  # 🎯 โมเดลใหญ่ (การ์ดจอ) เวลาประโยคแม่นตั้งแต่แรก
        if o.get("voice"):  # 👂 ฟังตรวจคำที่อ่านเพี้ยน (เพดาน 75 วิ · เฉพาะเสียงที่พากย์ในโปรแกรม)
            prog(60, "👂 ฟังตรวจคำที่อ่านเพี้ยน")
            EC.run_long(sh, audio, d)
            if new_voice:
                prog(60, "🗣 พากย์ใหม่ประโยคที่อ่านเพี้ยน")
                vwarn = " · ".join(x for x in (vwarn, _fix_long_voice(jid, sh, audio)) if x)
        n = SH.suggest(sh, o.get("provider", "gemini"), o.get("title", ""), prog)
        if o.get("ref_dir") and Path(o["ref_dir"]).is_dir():
            try:
                how: dict = {}
                later = any(re.search(r"[?&]list=", str(u)) for u in o.get("foot_urls") or [])  # 📺 มีเพลย์ลิสต์: จับคู่รูปพร้อมฉากจากตอนทีเดียว (เดิมทำสองรอบ เสียไป ~5 นาที)
                _match_own(sh, Path(o["ref_dir"]), d, prog, o.get("title") or "", how, later)
                save(jid, vis=how.get("how") == "gemini")
            except Exception as e:
                print("จับคู่รูปของบอสไม่ได้:", e)
        info = SH.write_outputs(sh, total, d, o.get("title", ""))
        SH.guide_video(sh, audio, total, d / "guide.mp4", d, prog)
        warn = "" if n or o.get("provider") == "none" else "AI แนะนำภาพไม่ได้ (โควตาหมด/ไม่มีคีย์) — ได้ตารางช็อต+เวลา+ซับครบ แต่ช่องภาพที่แนะนำว่าง"
        warn = " · ".join(w for w in (vwarn, warn) if w)
        fo = {"urls": o.get("foot_urls") or [], "auto": bool(o.get("foot_auto")), "replace": False,
              "photos_later": bool(o.get("ref_dir")) and any(re.search(r"[?&]list=", str(u)) for u in o.get("foot_urls") or [])}
        extra = {"foot": {"status": "working", "progress": 0, "message": "เตรียมหาช่วงจากคลิปที่ส่งมา"}} \
            if fo["urls"] or fo["auto"] else {}
        save(jid, status="done", step="done", progress=100, message="เสร็จแล้ว!", output_duration=total,
             shots=_shots_public(sh), shots_info=info, warn=warn, **extra)
        if extra:  # 🎬 ลิงก์วิดีโอที่ส่งมาตอนเริ่ม → AI หาช่วงที่ตรงกับช็อตที่ยังไม่มีรูปของบอส แล้วใส่ให้เลย
            do_footage(jid, fo)
        if o.get("auto_cut"):
            save(jid, cut={"status": "working", "progress": 0, "message": "เริ่มตัดต่อ"}, cut_opts=o["auto_cut"])
            do_autocut(jid, dict(o["auto_cut"]))
    except Exception as e:
        traceback.print_exc()
        save(jid, status="error", message=P.error_text(e), detail=traceback.format_exc()[-2000:])


def do_ccdraft(jid: str, photos: bool, videos: bool = True) -> None:
    """🎬 ช็อตลิสต์ → โปรเจกต์ CapCut ในเครื่อง (ภาพจริงที่หาเจอ / การ์ดบอกว่าต้องใส่อะไร + ซับ + เสียงพากย์)"""
    import capcut_draft as CC
    import imagegen as IG
    from concurrent.futures import ThreadPoolExecutor
    d, j = job_dir(jid), jobs[jid]

    def prog(pct, msg):
        save(jid, ccd={"status": "working", "progress": round(pct), "message": msg})
    try:
        root = CC.drafts_root()
        if not root:
            raise RuntimeError("ไม่เจอโฟลเดอร์โปรเจกต์ของ CapCut ในคอมเครื่องนี้ — ใช้ได้เฉพาะคอม Windows ที่ติดตั้ง CapCut (ไม่ใช่ Colab)")
        shots = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        body = [s for s in shots if not s.get("head")]
        pics, work = {}, _work(d, "work_ccd")
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True, exist_ok=True)
        for i, s in enumerate(body):  # รูป/คลิปของบอสมาก่อนเสมอ
            if s.get("own") and (d / "own" / s["own"]).exists():
                pics[i] = d / "own" / s["own"]
        mine = len(pics)
        if photos:
            want = [(i, s) for i, s in enumerate(body) if s.get("search") and s.get("type") != "graphic" and i not in pics]
            done = [0]

            def one(item):
                i, s = item
                if videos and s.get("type") == "clip":  # 🎬 ช็อตที่ AI แนะนำว่าเป็นคลิป → หาวิดีโอฟรีก่อน
                    try:
                        got = IG.search_videos(s["search"], [work / f"v{i:03}.mp4"])
                        if got:
                            pics[i] = got[0]
                    except Exception as e:
                        print(f"ช็อต {i + 1} หาคลิปไม่ได้:", str(e)[:120])
                out = work / f"p{i:03}.png"
                try:
                    if i not in pics and IG.search_photos(s["search"], [out]):
                        pics[i] = out
                except Exception as e:
                    print(f"ช็อต {i + 1} หาภาพไม่ได้:", str(e)[:120])
                done[0] += 1
                prog(2 + 16 * done[0] / max(1, len(want)), f"หาภาพ/คลิปให้แต่ละช็อต {done[0]}/{len(want)}")
            with ThreadPoolExecutor(3) as ex:
                list(ex.map(one, want))
        title = (j.get("opts") or {}).get("title") or "คลิปยาว"
        folder = CC.build(shots, d / j["source"], float(j.get("output_duration") or body[-1]["end"]),
                          title, root, pics, title, prog)
        tpl = CC.template_v9(root, ASSETS / "capcut9_tpl.json")
        if tpl:  # CapCut ในเครื่องบอสเป็นรุ่น 9 → ปรับโปรเจกต์ให้ตรงรุ่น (ไม่งั้นขึ้น "Update needed 10.0.0")
            CC.upgrade_to_v9(folder, tpl, root)
        shutil.rmtree(work, ignore_errors=True)
        save(jid, ccd={"status": "done", "progress": 100, "name": folder.name, "found": len(pics) - mine, "mine": mine,
                       "clips": sum(1 for i, f in pics.items() if f.suffix.lower() in VID_EXT and f.parent == work), "shots": len(body),
                       "message": "พร้อมแล้ว"})
    except Exception as e:
        traceback.print_exc()
        save(jid, ccd={"status": "error", "progress": 0, "message": P.error_text(e)})


def _apply_swaps(jid: str, swap: dict) -> None:
    """🖼 เปลี่ยนภาพที่ไม่ตรงให้เอง (ยังนับเป็นภาพของโปรแกรม ไม่ปักหมุด)"""
    for i, nm in swap.items():
        _set_own(jid, int(i), nm, pin=False)


def _prep_images(jid: str, shots: list[dict], total: float, fill: str, fresh: bool, prog) -> None:
    """หาภาพให้ครบทุกช็อต → ตรวจ → เปลี่ยนภาพที่ไม่ตรงให้เอง · ที่ไม่แน่ใจเก็บใน j["imgchk"] ให้บอสดู (ตัดต่อไปได้เลย ไม่ต้องรอ)"""
    import autocut as AC
    import imgcheck as IC
    import story as ST
    d, wd = job_dir(jid), _work(job_dir(jid), "work_prep")
    vis, fresh0 = bool(jobs[jid].get("vis")), fresh
    ep = bool(jobs[jid].get("ep"))  # 📺 เลือกฉากตามตอน: ไม่ซ้ำและเทียบหน้าแล้ว → ข้ามสองด่านนี้ (~4 นาที)
    if ep:
        fresh = fresh0 = False
    if fill in ("mixed", "web") and not ep and float(jobs[jid].get("created") or 0) > VR.SINCE and (fresh or not jobs[jid].get("vary")):
        try:  # 🔁 คลิปซ้ำ/ไม่ตรงประโยค → ภาพนิ่งที่ตรงแทน (เพดาน 4 นาที · ครั้งแรกของงาน)
            if fresh:  # หาใหม่ทั้งหมด: ล้างภาพที่โปรแกรมหาไว้ก่อน แล้วไม่ให้ขั้นถัดไปทิ้งภาพที่เพิ่งหา
                for x in shots:
                    for key in ("auto", "auto_alts", "srs", "hold"):
                        x.pop(key, None)
                (d / "shots.json").write_text(json.dumps(shots, ensure_ascii=False), encoding="utf-8")
                fresh = False
            st = VR.run(shots, d / "own", _work(d, "work_vary"), str((jobs[jid].get("opts") or {}).get("title") or jobs[jid].get("name") or ""),
                        empties=vis, series=SR.of_shots(jobs[jid].get("name") or "", shots) or None, real=bool(jobs[jid].get("anyfoot")), wide=(jobs[jid].get("anyfoot") or {}).get("genre") in ("sports", "film_series", "anime", "game"), say=lambda m: prog(3, "🔁 " + m))
            if jobs[jid].get("anyfoot"):
                import picks as PK
                st["filled"] = PK.fill(d, shots)
                if st["filled"]:
                    print(f"🖼 ช็อตที่หาภาพไม่ได้ ใช้ฉากสำรองแทนภาพค้าง {st['filled']} ช็อต")
            if st["changed"] or st.get("filled"):
                (d / "shots.json").write_text(json.dumps(shots, ensure_ascii=False), encoding="utf-8")
            save(jid, shots=_shots_public(shots), vary=st)
        except Exception as e:
            traceback.print_exc()
            print("🔁 ตรวจภาพซ้ำไม่ได้ (ใช้ภาพเดิม):", str(e)[-150:])
            shots = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        finally:
            shutil.rmtree(_work(d, "work_vary"), ignore_errors=True)
    import castcheck as CC
    if not ep and float(jobs[jid].get("created") or 0) > CC.SINCE and (fresh0 or not jobs[jid].get("castchk")):
        try:  # 🎭 ประโยคที่เอ่ยชื่อใคร ภาพต้องเป็นคนนั้น (อนิเมะ/มังงะ · เพดาน 3 นาที · ครั้งแรกของงาน)
            st = CC.gate(shots, d / "own", _work(d, "work_cast"), SR.of_shots(jobs[jid].get("name") or "", shots) or None, say=lambda m: prog(4, "🎭 " + m))
            if st["fixed"] or st["left"]:
                (d / "shots.json").write_text(json.dumps(shots, ensure_ascii=False), encoding="utf-8")
            save(jid, shots=_shots_public(shots), castchk=st)
        except Exception as e:
            traceback.print_exc()
            print("🎭 ตรวจตัวละครไม่ได้ (ใช้ภาพเดิม):", str(e)[-150:])
            shots = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        finally:
            shutil.rmtree(_work(d, "work_cast"), ignore_errors=True)
    if vis:  # Gemini จับคู่ทั้งเรื่องแล้ว → ไม่เอาภาพสต็อกจากเน็ตมาแทรก (เคยได้รูปชนเผ่าใส่หน้ากากแทนตัวละคร)
        fill = "reuse"
    try:
        r = AC.build(shots, d / jobs[jid]["source"], total, d / "own", wd, d / "prep.mp4", fill=fill, fresh=fresh,
                     topic=str(jobs[jid].get("name") or ""), prep_only=True, keep_holds=vis, progress=lambda p, m: prog(min(9, p * 0.6), m))
        _save_auto(jid, r.get("auto") or {}, fresh)
        sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        fd = wd / "find"
        fd.mkdir(parents=True, exist_ok=True)

        srs = SR.of_shots(jobs[jid].get("name") or "", sh)
        if srs and any(x.get("srs") for x in sh):
            save(jid, pic_credit=SR.credit(srs))

        def fetch(i: int, x: dict) -> str:  # 🌐 หาภาพจริงจากเน็ตใหม่ให้ช็อตนี้ (การ์ดจอคัดเฉพาะที่ตรงพอ)
            import hashlib
            got = ST.photo_first({"narration": x.get("text") or "", "search": x["search"]}, i, fd, 4, query=x["search"])
            if not got or ST.is_video(got[0]):
                return ""
            f = fd / got[0]
            nm = f"{AC.AUTO}{hashlib.sha1(f.read_bytes()).hexdigest()[:10]}{f.suffix.lower()}"
            shutil.copy(f, d / "own" / nm)
            return nm
        res = IC.check(sh, d / "own", fetch=fetch if fill != "reuse" and not srs else None, trust=vis, progress=lambda p, m: prog(9 + p * 0.03, "🖼 " + m))
        _apply_swaps(jid, res.pop("swap"))
        save(jid, imgchk={**res, "status": "done"})
    except Exception as e:  # ตรวจไม่ได้ = ตัดต่อแบบเดิม
        traceback.print_exc()
        save(jid, imgchk={"status": "error", "message": P.error_text(e), "items": [], "changed": []})
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def _music_auto(jid: str, o: dict, total: float) -> bool:
    """ต้องจัดเพลงตามช่วงให้ไหม: เลือก "เพลงตามช่วง" และยังไม่เคยจัด (หรือหาใหม่ทั้งหมด) · เพลงที่บอสแก้/ลบเองไม่ทับ"""
    if o.get("music") != "__auto__" or o.get("_editor"):
        return False
    m = _edl_clean(jobs[jid].get("edl"))["music"]
    return m is None or (bool(m) and all(x.get("auto") for x in m) and bool(o.get("fresh")))


def _music_start(jid: str, shots: list[dict], total: float, o: dict):
    """🎼 แบ่งช่วงอารมณ์ + หาเพลงฟรี ทำคู่ไปกับการตัดฉาก (ไม่ต้องรอเพิ่ม)"""
    if not _music_auto(jid, o, total):
        return None
    import soundscape as SS
    from concurrent.futures import ThreadPoolExecutor
    lines, head = [], False
    for x in shots:
        if x.get("head"):
            head = True
        elif (x.get("text") or "").strip():
            lines.append((float(x.get("start") or 0), float(x.get("end") or 0), x["text"], head))
            head = False

    def run():
        secs = SS.by_blocks([x for x in lines if x[2]], total, str((jobs[jid].get("opts") or {}).get("title") or ""), 110) if total >= 150 and lines else []
        secs = secs or SS.sections(lines, total, str((jobs[jid].get("opts") or {}).get("title") or ""),
                           "gemini" if os.environ.get("GEMINI_API_KEY") else "", cap=60)  # ทำคู่กับการตัดฉาก รอได้ ไม่ทำให้คลิปช้า
        return secs, SS.fetch_music(secs, ASSETS / "music")
    ex = ThreadPoolExecutor(1)
    f = ex.submit(run)
    ex.shutdown(wait=False)
    return f


def _soundscape(jid: str, o: dict, tl: dict, mu) -> str:
    """🎼 หลังตัดฉากเสร็จ: วางเพลงตามช่วง (edl.music) + เสียงในฉากวิดีโอ (overlays) → แก้/ลบได้ในหน้าตัดต่อ
    ตัดใหม่: ของที่บอสแก้หรือลบไว้ไม่กลับมาเอง · คืนข้อความบอกผล"""
    import overlays as OV
    import soundscape as SS
    d, j, note, t0 = job_dir(jid), jobs[jid], [], time.time()
    cuts = _edl_clean(j.get("edl_applied"))["cuts"]  # เวลาในหน้าตัดต่อ = หลังลบช่วงครั้งล่าสุด
    if not o.get("_editor") and o.get("music") != "__auto__":  # บอสเลือกเพลงเดียว/ไม่ใส่เพลง → เอาเพลงที่จัดให้อัตโนมัติออก
        m = _edl_clean(j.get("edl"))["music"]
        if m and all(x.get("auto") for x in m):
            save(jid, edl={**_edl_clean(j.get("edl")), "music": None}, music_credit=None)
        if o.get("music"):
            save(jid, music_credit=SS_credit(o["music"]) or None)
    if mu is not None:
        try:
            secs, cands = mu.result(timeout=220)
            starts = [float(s["a"]) for s in tl["scenes"]]
            for k, s in enumerate(secs):  # เปลี่ยนเพลงตรงรอยต่อฉาก
                if k:
                    near = min(starts, key=lambda v: abs(v - s["a"]))
                    s["a"] = near if abs(near - s["a"]) < 3 else s["a"]
                    secs[k - 1]["b"] = s["a"]
            end = float(P.probe(d / "final_nomusic.mp4")["duration"])
            if secs:
                secs[-1]["b"] = end
            for s in secs:
                s["a"], s["b"] = _cut_map(cuts, s["a"]), _cut_map(cuts, s["b"])
            secs2 = [(s, c) for s, c in zip(secs, cands) if s["b"] - s["a"] > 2]
            files = SS.choose_music([s for s, _ in secs2], [c for _, c in secs2], ASSETS / "music")
            items = SS.music_items([s for s, _ in secs2], files, end, float(o.get("music_volume") or 0.2))
            if items:
                save(jid, edl={**_edl_clean(j.get("edl")), "music": items})
                note.append(f"เพลง {len(items)} ช่วง")
            else:
                note.append("หาเพลงฟรีไม่ได้รอบนี้ (คลิปยังไม่มีเพลง)")
        except Exception as e:
            traceback.print_exc()
            note.append("จัดเพลงตามช่วงไม่ได้: " + str(e)[-80:])
    elif o.get("music") == "__auto__" and (m := _edl_clean(j.get("edl"))["music"]):
        note.append(f"เพลง {len(m)} ช่วง (ชุดเดิม)")
    try:
        sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        ov = list(j.get("overlays") or [])
        if not o.get("sfx", True):  # ไม่มีเอฟเฟกต์ = เงียบจริง
            rest = [x for x in ov if not x.get("auto")]
            if len(rest) != len(ov):
                save(jid, overlays=rest)
            save(jid, amb_seen=None)
        elif not (o.get("_editor") and j.get("amb_seen") is None):  # งานเก่าที่แก้ในหน้าตัดต่อ: ไม่เติมเสียงให้เอง
            seen, last, key = set(j.get("amb_seen") or []), "", {}
            for i, x in enumerate(sh):
                if not x.get("head"):
                    last = x.get("hold") or x.get("own") or x.get("auto") or last
                    key[i] = f"{i}|{last}"
            keep = [x for x in ov if not x.get("auto") or all(key.get(i) in seen for i in x.get("si") or [])]
            for x in ov:
                if x not in keep:  # ภาพของฉากนี้เปลี่ยน → เสียงเดิมไม่ตรงแล้ว ดูใหม่
                    seen -= {k for k in seen if int(k.split("|")[0]) in (x.get("si") or [])}
            todo, now = [], set()
            for s in tl["scenes"]:
                i0 = s["is"][0]
                nm = key.get(i0, "|").split("|", 1)[1]
                vid = Path(nm).suffix.lower() in VID_EXT and not (sh[i0].get("gfx") or {}).get("kind") if isinstance(sh[i0].get("gfx") or {}, dict) else False
                now |= {key[i] for i in s["is"] if i in key}
                a, b = _cut_map(cuts, s["a"]), _cut_map(cuts, s["b"])
                if vid and key[i0] not in seen and b - a > 0.8 and not sh[i0].get("live"):
                    todo.append({"a": a, "b": b, "si": list(s["is"]), "frame": (d / "own" / nm).with_suffix(".png"),
                                 "text": " ".join(f"{sh[i].get('text') or ''} {sh[i].get('show') or ''}" for i in s["is"])})
            newer = float(j.get("created") or 0) > SP.SINCE
            if newer:  # 🔊 เสียงฉากสั้นๆ 2 วิ/ไฟไหม้สังเคราะห์ฟังแล้วกาก → เฉพาะฟุตเทจจริงที่ยาวพอ (อนิเมะไม่ใส่)
                todo = [] if todo and _anime(jid, sh) else [x for x in todo if x["b"] - x["a"] >= 3.5]
            real, todo = SS.real_items(todo, ASSETS / "scene_sfx", jid)
            new = real + SS.scene_items(todo, ASSETS / "scene_sfx")
            if newer:
                new = [{**x, "vol": min(x["vol"], 0.35)} for x in new if not str(x["fx"]).startswith("amb:")]
            done = OV.clean(keep + new)
            save(jid, overlays=done, amb_seen=sorted(now))
            n = sum(1 for x in done if x.get("auto"))
            if n:
                note.append(f"เสียงในฉากวิดีโอ {n} ช่วง")
    except Exception as e:
        traceback.print_exc()
        note.append("ใส่เสียงฉากไม่ได้: " + str(e)[-80:])
    print(f"⏱ 🎼 เพลงตามช่วง + เสียงฉาก {time.time() - t0:.1f} วิ")
    return " · ".join(note)


def _boss(jid: str, o: dict, shots: list[dict], total: float) -> dict | None:
    """🐷 คลิปยาว: หาช่วงความเห็นไว้ให้มาสคอตโผล่แบบจอแยก (ไม่ใช้ AI) · ไม่มีมาสคอตขยับได้/ปิดไว้ = ไม่ทำ"""
    if not o.get("boss"):
        return None
    try:
        f = OPN.folder(ASSETS / "mascot")
        if not f:
            return None
        j = jobs[jid]
        cuts = _edl_clean(j.get("edl_applied"))["cuts"]
        keep_mg = (j.get("mg_done") and not o.get("fresh") or o.get("_editor")) and o.get("motion", True)
        busy = [(_cut_unmap(cuts, float(x["t"])), _cut_unmap(cuts, float(x["t"]) + float(x.get("d") or 2))) for x in j.get("overlays") or []
                if x.get("kind") in ("text", "sticker", "motion") and (not x.get("mg") or keep_mg)]
        w = OPN.pick(shots, total, busy)
        print(f"🐷 ช่วงความเห็นในบท {len(w)} ช่วง รวม {sum(x['b'] - x['a'] for x in w):.0f} วิ")
        return {"folder": f, "wins": w, "cache": job_dir(jid) / "cut_boss"}
    except Exception as e:
        print("🐷 หาช่วงความเห็นไม่ได้ (ไม่ใส่มาสคอต):", str(e)[-200:])
        return None


def _motions(jid: str, o: dict, boss: dict | None = None) -> str:
    """✨ กราฟิกโมชั่น: เลือกครั้งแรกที่ตัด (หรือหาใหม่ทั้งหมด) → เป็นของบนไทม์ไลน์ · บอสแก้/ลบแล้วไม่เติมกลับ · ปิดได้"""
    import mograph as MG
    import overlays as OV
    d, j = job_dir(jid), jobs[jid]
    if o.get("_editor"):
        return ""
    ov = list(j.get("overlays") or [])
    if not o.get("motion", True):
        rest = [x for x in ov if not x.get("mg")]
        if len(rest) != len(ov):
            save(jid, overlays=rest)
        save(jid, mg_done=False)
        return ""
    if j.get("mg_done") and not o.get("fresh"):
        return ""
    t0 = time.time()
    try:
        sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        lines, head, busy = [], "", []
        for x in sh:
            if x.get("head"):
                head = str(x.get("chapter") or x.get("text") or "")
                continue
            if x.get("live"):  # 🔊 ช่วงเสียงจริง: ไม่ให้กราฟิกบัง
                busy.append((float(x["start"]) - .3, float(x["end"])))
            if not (x.get("text") or "").strip():
                continue
            a, b = float(x.get("start") or 0), float(x.get("end") or 0)
            lines.append((a, b, x["text"], head))
            head = ""
            if isinstance(x.get("gfx"), dict) and x["gfx"].get("kind"):
                busy.append((a - 1, b + 1))
            elif x.get("type") == "number" or re.search(r"ตอนที่\s*\d|\d[\d,.]*\s*(%|ล้าน|พัน|หมื่น|แสน)", x["text"]):
                busy.append((a, b, "stat"))  # ฉากนี้ตัวตัดต่อขึ้นการ์ดตัวเลขเองอยู่แล้ว (เคยซ้อนกันสองอัน)
        busy += [(float(x["t"]), float(x["t"]) + float(x["d"])) for x in ov if x["kind"] in ("text", "sticker")]
        busy += [(w["a"] - .3, w["b"] + .3) for w in (boss or {}).get("wins") or []]  # 🐷 จอแยก: ไม่ให้ป้ายทับมาสคอต
        total = float(j.get("output_duration") or 0) or (lines[-1][1] if lines else 0)
        got = MG.pick(lines, total, str((j.get("opts") or {}).get("title") or ""), "gemini" if os.environ.get("GEMINI_API_KEY") else "", busy=busy)
        cuts = _edl_clean(j.get("edl_applied"))["cuts"]
        for x in got:
            x["t"], x["snd"] = _cut_map(cuts, x["t"]), bool(o.get("sfx", True))
            if float(j.get("created") or 0) > SP.SINCE:
                x["pro"] = True
        save(jid, overlays=OV.clean([x for x in ov if not x.get("mg")] + got), mg_done=True)
        print(f"⏱ ✨ เลือกกราฟิกโมชั่น {len(got)} จุด {time.time() - t0:.0f} วิ")
        return f"กราฟิกโมชั่น {len(got)} จุด" if got else ""
    except Exception as e:
        traceback.print_exc()
        return "ใส่กราฟิกโมชั่นไม่ได้: " + str(e)[-80:]


def _live_ok(jid: str, o: dict) -> bool:
    """🔊 แทรกเสียงจริงไหม: คลิปยาวที่มีฟุตเทจ ครั้งแรกที่ตัด (o.live = สั่งเอง) · แทรกแล้วไม่ทำซ้ำ · คลิปที่บอสแก้ในหน้าตัดต่อแล้วไม่แตะ"""
    import live as LV
    j = jobs[jid]
    if o.get("_editor") or (j.get("live") and o.get("live") != "force") or not o.get("live") or not (j.get("foot") or {}).get("matched"):
        return False
    e = _edl_clean(j.get("edl"))
    mine = e["cuts"] or e["vol"] or e["rep"] or any(not x.get("auto") for x in e["music"] or []) or any(not x.get("auto") and not x.get("mg") for x in j.get("overlays") or [])
    return not mine and float(j.get("created") or 0) > (0 if o["live"] == "force" else LV.SINCE)


def _live_put(jid: str, shots: list[dict], total: float, say) -> tuple[list[dict], float]:
    """🔊 เลือก + แทรกเสียงจริงลงเสียงพากย์ (เวลาทุกช็อตหลังจากนั้นเลื่อนตาม) · พลาด = คลิปแบบเดิม"""
    import live as LV
    import shots as SH
    d, j = job_dir(jid), jobs[jid]
    try:
        title = str((j.get("opts") or {}).get("title") or j.get("name") or "")
        if (j.get("live") or {}).get("src0"):  # สั่งเลือกใหม่ → เริ่มจากพากย์เดิม
            was, shots = shots, LV.strip(shots)
            total = float(P.probe(d / j["live"]["src0"])["duration"])
            SH.write_outputs(shots, total, d, title)
            # รอบนี้อาจไม่เจอจุดที่ดีเลย → รายการช็อตต้องกลับเป็นแบบไม่มีเสียงจริงด้วย
            save(jid, source=j["live"]["src0"], live=None, shots=_shots_public(shots), output_duration=round(total, 3), imgchk=_chk_shift(j.get("imgchk"), was, shots), edl=None, overlays=[], mg_done=False)
        elif any(x.get("live") for x in shots):  # รายการช็อตค้างจุดเก่าไว้ทั้งที่เสียงไม่มีแล้ว
            shots = LV.strip(shots)
            SH.write_outputs(shots, total, d, title)
            save(jid, shots=_shots_public(shots))
        wd = _work(d, "work_live")
        its = LV.choose(shots, d / "own", total, title, wd, "large-v3-turbo" if P.has_gpu() else "small", say, sport=(j.get("anyfoot") or {}).get("genre") == "sports", voice=d / j["source"],
                        real=(j.get("anyfoot") or {}).get("genre", "anime") not in ("anime", "film_series", "sports", "game", "music"))
        shutil.rmtree(wd, ignore_errors=True)
        if not its:
            save(jid, live={"n": 0})
            return shots, total
        say(f"🔊 แทรกเสียงจริง {len(its)} จุด")
        new, src, tot = LV.insert(shots, d / j["source"], its, d / "own", wd)
        n = sum(bool(x.get("live")) for x in new)
        if not n:
            return shots, total
        SH.write_outputs(new, tot, d, title)
        done = {x["lid"] for x in new if x.get("live")}
        save(jid, imgchk=_chk_shift(j.get("imgchk"), shots, new))
        save(jid, shots=_shots_public(new), source=src.name, output_duration=round(tot, 3), live={"n": n, "sec": round(tot - total, 1), "src0": j["source"], "items": [o for o in its if o["id"] in done]},
             edl=None, overlays=[], amb_seen=None, mg_done=False)
        return new, tot
    except Exception as e:
        traceback.print_exc()
        print("🔊 แทรกเสียงจริงไม่ได้ (คลิปแบบเดิม):", str(e)[-150:])
        return shots, total


def _chk_shift(ck: dict | None, old: list[dict], new: list[dict]) -> dict | None:
    """ผลตรวจภาพอ้างลำดับช็อต → แทรก/ลบช่วงเสียงจริงแล้วเลื่อนลำดับตาม"""
    if not ck or not ck.get("items"):
        return ck
    a, b = [i for i, x in enumerate(old) if not x.get("live")], [i for i, x in enumerate(new) if not x.get("live")]
    m = dict(zip(a, b))
    return {**ck, "items": [{**x, "i": m[x["i"]]} for x in ck["items"] if x["i"] in m]}


def _live_edit(jid: str, chg: dict) -> tuple[list[dict], float]:
    """🔊 ลบ/เปลี่ยนฉาก/ปรับดัง-เบา เสียงจริงทีละจุด → ทำเสียงใหม่จากพากย์เดิม แล้วเลื่อนเพลง ตัวหนังสือ ช่วงที่ลบ ตามเวลาที่เปลี่ยน"""
    import live as LV
    import overlays as OV
    import shots as SH
    d, j = job_dir(jid), jobs[jid]
    sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
    lv = j["live"]
    src0 = d / lv["src0"]
    base, old = LV.strip(sh), LV.marks(sh)
    its = LV.edit(lv["items"], chg, _live_pool(d))
    if its:
        new, src, tot = LV.insert(base, src0, its, d / "own", _work(d, "work_live"))
        shutil.rmtree(d / "work_live", ignore_errors=True)
    else:
        new, src, tot = base, src0, float(P.probe(src0)["duration"])
    now = LV.marks(new)
    f = lambda t: LV.shift(old, now, float(t))
    e, ap = _edl_clean(j.get("edl")), _edl_clean(j.get("edl_applied"))
    c0 = e["cuts"]
    c1 = [[round(f(a), 3), round(f(b), 3)] for a, b in c0]
    c1 = [c for c in c1 if c[1] - c[0] > .05]

    def g(t, was):  # เวลาบนคลิปหลังลบช่วง
        return round(max(0.0, _cut_map(c1, f(_cut_unmap(was, float(t))))), 3)
    e["vol"] = [[g(a, ap["cuts"]), g(b, ap["cuts"]), v] for a, b, v in e["vol"]]
    e["rep"] = [{**r, "a": round(f(r["a"]), 3), "b": round(f(r["b"]), 3)} for r in e["rep"]]
    if e["music"]:
        for m in e["music"]:
            a = g(m["at"], ap["cuts"])
            m["dur"] = round(max(.5, g(float(m["at"]) + float(m["dur"]), ap["cuts"]) - a), 3)
            m["at"] = a
    e["cuts"] = c1
    ov = []
    for x in j.get("overlays") or []:
        ov.append({**x, "t": g(x["t"], ap["cuts"])})
    done = {x["lid"] for x in new if x.get("live")}
    SH.write_outputs(new, tot, d, str((j.get("opts") or {}).get("title") or j.get("name") or ""))
    save(jid, shots=_shots_public(new), source=src.name, output_duration=round(tot, 3), imgchk=_chk_shift(j.get("imgchk"), sh, new),
         live={**lv, "n": len(done), "items": [o for o in its if o["id"] in done], "sec": round(sum(n for _, n in now), 1)}, edl=e, edl_applied={**ap, "cuts": c1}, overlays=OV.clean(ov))
    print(f"🔊 แก้เสียงจริง: {len(old)} → {len(now)} จุด")
    return new, tot


def _live_pool(d: Path) -> dict:
    try:
        return json.loads((d / "live_pool.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def do_autocut(jid: str, o: dict) -> None:
    """🎬 ตัดต่อคลิปยาวให้เสร็จทั้งคลิป จากช็อตลิสต์ + เสียงพากย์ + รูปของบอส → final.mp4"""
    import autocut as AC
    d, j = job_dir(jid), jobs[jid]

    def prog(pct, msg):
        save(jid, cut={"status": "working", "progress": round(pct), "message": msg})
    if o.get("fill") in ("mixed", "web") and not j.get("foot") and os.environ.get("GEMINI_API_KEY"):
        # 🎬 ฉากจริงก่อนภาพ AI: งานนี้ยังไม่เคยหาคลิป → หาคลิปจาก YouTube ให้เองก่อน (ข้ามคลิปติดซับ/โลโก้ · ใช้เวลา ~2-4 นาที)
        prog(1, "🎬 หาคลิปจริงจาก YouTube ให้ช็อตก่อน (ครั้งแรกของงานนี้)")
        try:
            do_footage(jid, {"urls": [], "auto": True, "replace": False})
        except Exception as e:
            print("หาคลิปจาก YouTube ก่อนตัดต่อไม่ได้:", str(e)[-200:])
    try:
        if o.get("live_edit"):
            prog(1, "🔊 แก้เสียงจริงตามที่เลือก")
            _live_edit(jid, o["live_edit"])
        shots = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        import gfx3d as _GXa
        if _GXa.AUTO and not o.get("_editor") and not j.get("gfx_auto") and float(j.get("created") or 0) > 1797765182 \
                and not any(x.get("gfx") for x in shots):  # งานเก่าก่อนมีฟีเจอร์นี้ไม่เติมให้เอง
            # 🎬 ครั้งแรกที่ตัดงานนี้: เลือกประโยคที่มีปี/ตัวเลข/เปรียบเทียบ ทำเป็นฉากกราฟิกให้เอง (ลบได้ในหน้าตัดต่อ)
            try:
                prog(2, "🎬 เลือกฉากที่ควรทำเป็นกราฟิก")
                body_i = [i for i, x in enumerate(shots) if not x.get("head") and (x.get("text") or "").strip()]
                prov = "gemini" if os.environ.get("GEMINI_API_KEY") else ""
                mx = min(6, len(body_i) // 25 + 2)
                import gfx3d as GX
                if GX.find_browser():
                    picks = GX.auto_pick([shots[i]["text"] for i in body_i], prov, mx)
                    for k_, g in picks.items():
                        own_ = str(shots[body_i[k_]].get("own") or "")
                        if g.get("kind") == "map" and own_ and not own_.startswith("foot_"):
                            continue  # บอสใส่รูปเองช็อตนี้ → ไม่เอาแผนที่ไปทับ
                        shots[body_i[k_]]["gfx"] = g
                    if picks:
                        (d / "shots.json").write_text(json.dumps(shots, ensure_ascii=False, indent=1), encoding="utf-8")
                        save(jid, shots=_shots_public(shots))
                        print(f"🎬 เลือกฉากกราฟิกให้เอง {len(picks)} ฉาก")
            except Exception as e:
                print("เลือกฉากกราฟิกให้เองไม่ได้:", str(e)[-150:])
            save(jid, gfx_auto=True)
        total = float(j.get("output_duration") or 0) or P.probe(d / j["source"])["duration"]
        fill, fresh = o.get("fill", "reuse"), bool(o.get("fresh"))
        if not o.get("_editor"):  # 🖼 หาภาพให้ครบ → ตรวจ/เปลี่ยนภาพที่ไม่ตรง → ค่อยตัด (แก้ภาพในหน้าตัดต่อ = บอสเลือกเอง ไม่ตรวจซ้ำ)
            if fresh or o.get("check_only") or not (j.get("imgchk") or {}).get("ready"):
                _prep_images(jid, shots, total, fill, fresh, prog)
            save(jid, imgchk={**(j.get("imgchk") or {}), "ready": bool(o.get("check_only"))})  # กดตรวจไว้แล้ว → ตัดเลยไม่ตรวจซ้ำ
            shots = json.loads((d / "shots.json").read_text(encoding="utf-8"))
            if j.get("vis") or any(x.get("auto") or x.get("hold") for x in shots):
                fill, fresh = "reuse", False
            if o.get("check_only"):
                save(jid, cut={**(j.get("cut_was") or {"status": "", "progress": 0}), "message": ""})
                return
        if _live_ok(jid, o):
            prog(5, "🔊 เลือกฉากสำคัญที่ควรมีเสียงจริง")
            shots, total = _live_put(jid, shots, total, lambda m: prog(6, m))
        mu = _music_start(jid, shots, total, o)
        UP.prepare(d / "own", [x.get(k_) or "" for x in shots for k_ in ("own", "hold", "auto")], 1920, 1080, progress=lambda m: prog(1, m))  # 🔎 รูปเล็ก → คมขึ้น
        tmp = d / "final.part.mp4"
        from concurrent.futures import ThreadPoolExecutor
        mx = ThreadPoolExecutor(1)
        bs = _boss(jid, o, shots, total)
        mf = mx.submit(_motions, jid, o, bs)  # ✨ เลือกกราฟิกโมชั่นไปพร้อมกับตัดฉาก (เดิมรอหลังตัดเสร็จ ~45 วิ)
        mx.shutdown(wait=False)
        r = AC.build(shots, d / j["source"], total, d / "own", _work(d, "work_cut"), tmp,
                     fill=fill, subtitles=o.get("subtitles", True), sfx=o.get("sfx", True),
                     brand={"sfx_lib": True, "amb_bed": False, "gfx_style": o.get("gfx_style") or "neon",
                            **({"sfx_pro": 1, "sfx_heads": [float(x.get("start") or 0) for x in shots if x.get("head")]}
                               if float(j.get("created") or 0) > SP.SINCE else {}),  # 🔊 เสียงเอฟเฟกต์ชุดใหม่ (งานเก่าใช้เสียงเดิม)
                            **({"depth": 1} if _depth_on(j) else {})},
                     music=asset_path("music", o.get("music") or ""),
                     music_volume=o.get("music_volume", 0.2), progress=prog, endscreen=bool(o.get("endscreen")),
                     keep_dir=d / "cut_cc", topic=str(j.get("name") or ""),
                     cache_dir=d / "cut_cache", fresh=fresh, keep_holds=bool(j.get("vis")), rel=bool((jobs[jid].get("live") or {}).get("src0")), boss=bs)
        _save_auto(jid, r.pop("auto", None) or {}, fresh)
        try:  # ✂️ หน้าตัดต่อเทียบกับตอนนี้ → รู้ว่าช็อตไหนแก้หลังตัดครั้งล่าสุด
            r["sig"] = [[x.get(k) or "" for k in ("own", "auto", "focus", "cam", "tr", "trd", "a_off", "split", "hold", "gfx")]
                        for x in json.loads((d / "shots.json").read_text(encoding="utf-8"))]
        except Exception:
            pass
        tmp.replace(d / "final.mp4")
        nm = tmp.with_name(tmp.stem + "_nomusic.mp4")
        if nm.exists():
            nm.replace(d / "final_nomusic.mp4")
        sx = tmp.with_name(tmp.stem + "_sfx.m4a")
        if sx.exists():
            sx.replace(d / "final_sfx.m4a")
        (d / "final_edit.mp4").unlink(missing_ok=True)  # คลิปตัดใหม่ → ช่วงที่ลบ/ความดังต้องทำจากไฟล์ใหม่
        (d / "final_base.mp4").unlink(missing_ok=True)  # ✨ ของที่บอสใส่เพิ่ม (ตัวหนังสือ/สติกเกอร์/เสียง) ใส่ใหม่ลงคลิปที่ตัดใหม่
        prog(96, "🎼 ใส่เพลงตามช่วง + เสียงในฉากวิดีโอ")
        note = _soundscape(jid, o, r["tl"], mu)
        mo = mf.result()
        nb = (f"🐷 มาสคอตให้ความเห็น {r['boss']} ช่วง" if r.get("boss") else "🐷 บทนี้ไม่มีประโยคความเห็น (เช่น \"ผมว่า…\" \"ผมชอบ…\") มาสคอตเลยไม่โผล่" if not bs["wins"] else "") if bs else ""
        note = " · ".join(x for x in (note, mo, nb) if x)
        save(jid, cut={**(j.get("cut") or {}), "music": o.get("music") or "", "music_volume": o.get("music_volume", 0.2)})
        if _edl_on(j):
            prog(97, "✂️ ตัดช่วงที่ลบ + ปรับเสียง + ใส่เพลงตามหน้าตัดต่อ")
            try:
                _finish_final(jid, fresh=True)
            except Exception as e:
                print("ทำตามหน้าตัดต่อไม่ได้:", str(e)[-300:])
        elif j.get("overlays"):
            prog(98, "✨ ใส่ตัวหนังสือ/สติกเกอร์/เสียงที่บอสเพิ่มไว้")
            try:
                _apply_overlays(jid)
            except Exception as e:
                print("ใส่ของที่เพิ่มไว้ไม่ได้:", str(e)[-200:])
        shutil.rmtree(_work(d, "work_cut"), ignore_errors=True)
        if _edl_on(jobs[jid]):
            r["duration"] = round(float(P.probe(d / "final.mp4")["duration"]), 2)
        prog(99, "🩺 ตรวจคลิปก่อนส่ง (จอดำ/ภาพค้าง/เสียงหาย)")
        t_q = time.time()
        q = _run_qc("", d / "final.mp4")
        try:  # 🔍 ช็อตที่ไม่มั่นใจว่าภาพถูกตัว → บอกตรงๆ ในผลตรวจ (เดิมบอก "ผ่าน" ทั้งที่ภาพผิดตัว)
            sh_ = [x for x in json.loads((d / "shots.json").read_text(encoding="utf-8")) if not x.get("head")]
            dn = [(k + 1, float(x.get("start") or 0)) for k, x in enumerate(sh_) if x.get("doubt") and not x.get("pin")]
            if q and dn:
                q.pop("skipped", None)
                q["issues"] = (list(q.get("issues") or []) + [{"t": s_, "kind": "doubt", "msg": f"ช็อต {k_}: ไม่มั่นใจว่าภาพตรงกับที่พูด"} for k_, s_ in dn[:15]]
                               + ([{"t": dn[15][1], "kind": "doubt", "msg": f"และอีก {len(dn) - 15} ช็อตที่ไม่มั่นใจ"}] if len(dn) > 15 else []))
                q["ok"] = False
        except Exception as e:
            print("สรุปช็อตที่ไม่มั่นใจไม่ได้:", str(e)[:100])
        q = EC.add(q, d, fixed={x.get("i") for x in (jobs[jid].get("edl") or {}).get("rep") or [] if isinstance(x, dict)})  # 👂 ช็อตที่พากย์ใหม่แล้ว ไม่เตือนซ้ำ
        print(f"⏱ 🩺 ตรวจคลิป {time.time() - t_q:.1f} วิ")
        save(jid, cut={"status": "done", "progress": 100, "message": "เสร็จแล้ว", **r, "qc": q, "note": note,
                       "music": o.get("music") or "", "music_volume": o.get("music_volume", 0.2)})
    except Exception as e:
        traceback.print_exc()
        save(jid, cut={"status": "error", "progress": 0, "message": P.error_text(e)})


def _clean_sub(t: str) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


def do_retime(jid: str) -> None:
    """🎯 ฟังเสียงพากย์ใหม่ด้วย Whisper รุ่นใหญ่ → เวลาแต่ละประโยคแม่นขึ้น (ไม่ต้องทำช็อตลิสต์ใหม่ รูป/บทเดิมอยู่ครบ)"""
    import autocut as AC
    import shots as SH
    d, j = job_dir(jid), jobs[jid]

    def prog(pct, msg):
        save(jid, retime={"status": "working", "progress": round(pct), "message": msg})
    try:
        sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        before = AC.time_lines(sh, d / j["source"])[2]
        import live as LV
        SH.align(sh, LV.gap_file(d / j["source"]), d, prog, hq=True)
        prog(92, "ตรวจเวลาแต่ละประโยคกับจังหวะพูด")
        after = AC.time_lines(sh, d / j["source"])[2]
        (d / "shots.json").write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
        save(jid, shots=_shots_public(sh), output_duration=round(float(P.probe(d / j["source"])["duration"]), 3),  # เสียงถูกแก้ให้ยาวขึ้น/สั้นลง → ความยาวคลิปตามเสียงจริง
             retime={"status": "done", "progress": 100, "before": before, "after": after, "message": "เสร็จแล้ว"})
    except Exception as e:
        traceback.print_exc()
        save(jid, retime={"status": "error", "progress": 0, "message": P.error_text(e)})


async def post_ideas(req: Request):
    """📣 หากระแสตอนนี้ → หัวข้อที่น่าจะแมสสำหรับเพจ"""
    import posts as PO
    b = await req.json()
    try:
        return JSONResponse(await asyncio.to_thread(PO.ideas, str(b.get("niche") or "")[:300], int(b.get("n") or 8),
                                                    b.get("provider") or "gemini", bool(b.get("force"))))
    except Exception as e:
        return JSONResponse({"error": P.error_text(e)}, status_code=400)


async def post_evergreen(req: Request):
    """💡 เรื่องน่าสนใจไม่ต้องตามกระแส (แนว Wait What!) — ไม่ซ้ำเรื่องที่เคยเขียน"""
    import posts as PO
    b = await req.json()
    try:
        return JSONResponse(await asyncio.to_thread(PO.evergreen, str(b.get("niche") or "")[:300],
                                                    [str(c) for c in (b.get("cats") or [])][:6], int(b.get("n") or 8),
                                                    str(b.get("page") or "")[:80], b.get("provider") or "gemini"))
    except Exception as e:
        return JSONResponse({"error": P.error_text(e)}, status_code=400)


async def post_write(req: Request):
    """📣 เขียนโพสต์ภาษาคน แยกตามแพลตฟอร์ม"""
    import posts as PO
    b = await req.json()
    if not str(b.get("topic") or "").strip():
        return JSONResponse({"error": "ใส่หัวข้อก่อน"}, status_code=400)
    try:
        return JSONResponse(await asyncio.to_thread(
            PO.write, str(b["topic"])[:500], [str(x)[:400] for x in (b.get("facts") or [])][:10],
            b.get("platforms") or ["facebook"], b.get("tone") or "friend", str(b.get("niche") or "")[:300],
            str(b.get("page") or "")[:80], str(b.get("angle") or "")[:300], b.get("provider") or "gemini",
            [str(u)[:500] for u in (b.get("links") or [])][:3]))
    except Exception as e:
        return JSONResponse({"error": P.error_text(e)}, status_code=400)


async def post_images(req: Request):
    """🖼 รูปประกอบโพสต์ (JSON = หาภาพเอง · form + file = รูปของบอสจากแอป Gemini → ใส่ข้อความ)"""
    import posts as PO
    stamp = time.strftime("%Y%m%d_%H%M%S")
    user_img = None
    if req.headers.get("content-type", "").startswith("multipart/"):
        form = await req.form()
        b = {k: form.get(k) for k in ("topic", "headline", "page", "logo")}
        try:
            b["card"] = json.loads(form.get("card") or "{}")
        except Exception:
            b["card"] = {}
        ups = [u for u in form.getlist("file") if getattr(u, "filename", "")][:2]
        if not ups:
            return JSONResponse({"error": "ยังไม่ได้เลือกรูป"}, status_code=400)
        (POST_DIR / stamp).mkdir(parents=True, exist_ok=True)
        user_img = []
        for k, up in enumerate(ups):
            ext = Path(up.filename).suffix.lower() if Path(up.filename).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") else ".png"
            f = POST_DIR / stamp / f"mine{k}{ext}"
            f.write_bytes(await up.read())
            user_img.append(f)
    else:
        b = await req.json()
    try:
        imgs = await asyncio.to_thread(PO.make_images, POST_DIR / stamp, str(b.get("topic") or "")[:200],
                                       str(b.get("query") or "")[:300], str(b.get("prompt") or "")[:800],
                                       str(b.get("headline") or "")[:60], str(b.get("page") or "")[:40],
                                       lambda m: None, user_img, b.get("card") if isinstance(b.get("card"), dict) else None,
                                       asset_path("logo", str(b.get("logo") or "")) or None)
        return JSONResponse({"images": [{**x, "url": f"/api/post/img/{stamp}/{x['file']}"} for x in imgs]})
    except Exception as e:
        return JSONResponse({"error": P.error_text(e)}, status_code=400)


async def post_img(req: Request):
    d, n = req.path_params["d"], req.path_params["name"]
    f = POST_DIR / d / n
    if not re.fullmatch(r"[\d_]+", d) or not re.fullmatch(r"(post|plain|card)_(\d|d)\.jpg", n) or not f.exists():
        return JSONResponse({"error": "ไม่พบรูป"}, status_code=404)
    return FileResponse(f, media_type="image/jpeg")


async def post_poster(req: Request):
    """🎨 คำสั่งโปสเตอร์ Gemini ใหม่ตามตัวเลือก (ฉากหลัง/จำนวนรูป)"""
    import posts as PO
    b = await req.json()
    card = b.get("card") if isinstance(b.get("card"), dict) else {}
    return JSONResponse({"prompt": PO.poster_prompt(card.get("single") or {}, str(b.get("page") or "")[:40],
                                                    str(b.get("topic") or "")[:200], str(b.get("bg") or "auto"),
                                                    str(b.get("layout") or "one"))})


async def speakable_api(req: Request):
    """🗣 บทสำหรับวางในเว็บ Paxa: แปลงตัวย่อ/ชื่อ/คำอังกฤษ/สัญลักษณ์เป็นคำอ่าน (บรรทัด ## = ชื่อบท ตัดออก) · เพดาน 45 วิ"""
    body = await req.json()
    text = str(body.get("text") or "")[:60000]
    lines = text.split("\n")
    keep = [ln for ln in lines if not ln.strip().startswith("##")]

    def _go():
        V.prepare([ln for ln in keep if ln.strip()])
        return [V.speakable(ln) if ln.strip() else "" for ln in keep]
    try:
        out = await asyncio.wait_for(asyncio.to_thread(_go), timeout=45)
    except asyncio.TimeoutError:
        return JSONResponse({"error": "นานเกิน 45 วิ — ลองใหม่อีกครั้ง"}, status_code=504)
    res = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    changed = sum(1 for a, b in zip([ln for ln in keep], out) if re.sub(r"\s+", " ", a).strip() != re.sub(r"\s+", " ", b).strip())
    return JSONResponse({"text": res, "changed": changed})


async def pron_api(req: Request):
    """🗣 คำอ่านของฉัน (คำในบท → คำที่ให้เสียงพากย์อ่าน)"""
    import voice as V
    if req.method == "POST":
        body = await req.json()
        V.set_pron_mine(body.get("mine") or {})
    mine = V.pron_mine()
    return JSONResponse({"mine": mine, "total": len({**V.PRON_BUILTIN, **V._pron_load(), **mine})})


async def smart_status(req: Request):
    """🧠 สมองการ์ดจอ: พร้อมไหม / ติดตั้ง"""
    import smart as SM
    if req.method == "POST":
        SM.install()
    return JSONResponse(await asyncio.to_thread(SM.status))


async def eyes_api(req: Request):
    """👀 ตาสำรองในคอม (ดูภาพแทนตอน Gemini ล่ม): สถานะ / ติดตั้ง"""
    import eyes as EY
    if req.method == "POST":
        b = await req.json()
        if b.get("action") == "try":  # ลองถามพร้อมภาพ (วัดเวลา/ความแม่นรุ่นต่างๆ)
            t0 = time.time()
            try:
                out = await asyncio.to_thread(EY.ask, str(b.get("prompt") or "")[:20000], (b.get("parts") or [])[:80], 240,
                                              str(b.get("model") or ""), str(b.get("keep") or "60s"))
                return JSONResponse({"out": out, "sec": round(time.time() - t0, 1)})
            except Exception as e:
                return JSONResponse({"error": P.error_text(e)[:300], "sec": round(time.time() - t0, 1)})
        if b.get("action") == "match":  # 🎯 ลองจับคู่ภาพของงานนี้ใหม่ (ไม่แก้งาน) → ดูว่าใครเลือกอะไร ใช้เวลาเท่าไร
            j, err = _get(str(b.get("job") or ""))
            if err:
                return err

            def go():
                import matcher as MT
                sc = (j.get("plan") or {}).get("scenes") or []
                sd = job_dir(j["id"]) / "scenes"
                fs = list(dict.fromkeys(sd / ST.poster(x["img"]) for x in sorted(sc, key=lambda x: x.get("ref") or 99) if x.get("img")))
                t0 = time.time()
                r = MT.pair(sc, fs, (j.get("plan") or {}).get("title") or "", gemini=not b.get("local"))
                r["files"], r["sec"] = [f.name for f in fs], round(time.time() - t0, 1)
                r["unsure"] = {str(k + 1): v for k, v in r["unsure"].items()}
                r["seen"] = [MT.seen(f) for f in fs]
                return r
            return JSONResponse(await asyncio.to_thread(go))
        EY.install(str(b.get("model") or ""))
    return JSONResponse(await asyncio.to_thread(EY.status))


async def retime_shots(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if (j.get("retime") or {}).get("status") == "working":
        return JSONResponse({"error": "กำลังฟังเสียงอยู่"}, status_code=409)
    save(jid, retime={"status": "working", "progress": 0, "message": "รอคิว"})
    executor.submit(do_retime, jid)
    return JSONResponse({"ok": True})


def do_cutcc(jid: str) -> None:
    """🎬 คลิปยาวที่ตัดเสร็จ → โปรเจกต์ CapCut แบบเดียวกับที่ Claude ตัด
    ทุกฉากเป็นชิ้นแยก (กล้อง/กราฟิก/เสียงประกอบติดมาในฉาก) + เสียงพากย์แทร็กแยก + เพลงแทร็กแยก + ซับเป็นข้อความ (ถ้าไม่ได้ฝังซับ)"""
    import capcut_draft as CC
    d, j = job_dir(jid), jobs[jid]

    def prog(pct, msg):
        save(jid, cutcc={"status": "working", "progress": round(pct), "message": msg})
    try:
        root = CC.drafts_root()
        if not root:
            raise RuntimeError("ไม่เจอโฟลเดอร์โปรเจกต์ของ CapCut ในคอมเครื่องนี้ — ใช้ได้เฉพาะคอม Windows ที่ติดตั้ง CapCut")
        kd = d / "cut_cc"
        if not (kd / "plan.json").exists():
            raise RuntimeError("ยังไม่มีฉากที่ตัดไว้ — กด \"ตัดต่อเลย\" (หรือ \"ตัดต่อใหม่อีกรอบ\") ก่อน แล้วค่อยส่งเข้า CapCut")
        plan = json.loads((kd / "plan.json").read_text(encoding="utf-8"))
        tpl = CC.template_v9(root, ASSETS / "capcut9_tpl.json")
        if not tpl:
            raise RuntimeError("ไม่เจอโปรเจกต์ CapCut ตัวอย่างในเครื่อง — เปิด CapCut สร้างโปรเจกต์ใส่คลิปสั้นๆ 1 คลิปก่อน 1 ครั้ง แล้วลองใหม่")
        jf = kd / (plan.get("joined") or "-")
        if jf.is_file():  # คลิปที่ต่อฉากพร้อม Dissolve แล้ว → แบ่งเป็นชิ้นตามฉาก (ทรานซิชันติดมา)
            # ชี้ไฟล์ตรงจากโฟลเดอร์งาน (แบบเดียวกับคลิปเกมที่เปิดได้) — ไฟล์ที่ก๊อปเข้าโฟลเดอร์โปรเจกต์ CapCut 9 หาไม่เจอ (ขึ้น Link media)
            items = [{"file": jf, "start": x["pos"], "dur": x["dur"], "copy": False, "volume": 0.0} for x in plan["scenes"]]
            sfx = kd / "เสียงเอฟเฟกต์.m4a"  # 🔊 เสียงเอฟเฟกต์/บรรยากาศแยกแทร็ก (ปรับดัง/ลบทีละจุดได้)
            if not sfx.exists():
                try:
                    P.run(["ffmpeg", "-y", "-v", "error", "-i", str(jf), "-vn", "-c:a", "copy", str(sfx)])
                except Exception:
                    sfx.unlink(missing_ok=True)
                    for it in items:
                        it.pop("volume", None)  # แยกไม่ได้ → เก็บเสียงไว้ในคลิปเหมือนเดิม
        else:  # แบบเก่า: ไฟล์ฉากแยก
            items = [{"file": kd / x["file"], "start": 0, "dur": x["dur"], "copy": True}
                     for x in plan["scenes"] if x.get("file") and (kd / x["file"]).exists()]
        if not items:
            raise RuntimeError("ไฟล์ฉากหายไปแล้ว (อาจถูกล้างพื้นที่) — กดตัดต่อใหม่อีกรอบ")
        texts = None
        if not plan.get("subtitles"):  # ไม่ได้ฝังซับในภาพ → ใส่เป็นข้อความ CapCut สไตล์ของบอส แก้ทีละบรรทัดได้
            texts = None
            try:  # 🎯 จัดเวลาซับใหม่จากเสียงพูดจริงทุกครั้ง (โปรแกรมรุ่นใหม่แม่นกว่าตอนตัด — ไม่ต้องตัดต่อใหม่)
                import autocut as AC
                sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
                prog(5, "จัดเวลาซับตามเสียงพูดจริง")
                sh, _how, _bad = AC.time_lines(sh, d / j["source"])
                texts = [(float(x["start"]), float(x.get("_said") or x["end"]), x["text"]) for x in sh
                         if not x.get("head") and (x.get("text") or "").strip()]
            except Exception as e:
                print("จัดเวลาซับใหม่ไม่ได้ ใช้เวลาตอนตัด:", str(e)[-200:])
            if texts:
                pass
            elif plan.get("subs"):  # เวลาที่ขยับตามเสียงพูดจริงแล้ว (เหมือนคลิปที่ตัด)
                texts = [tuple(x) for x in plan["subs"]]
            else:
                sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
                texts = [(x["start"], x["end"], x["text"]) for x in sh if not x.get("head") and (x.get("text") or "").strip()]
        audios = [{"file": d / j["source"], "name": "เสียงพากย์" + Path(j["source"]).suffix.lower(), "volume": 1.0}]
        if jf.is_file() and (kd / "เสียงเอฟเฟกต์.m4a").exists():
            audios.append({"file": kd / "เสียงเอฟเฟกต์.m4a", "name": "เสียงเอฟเฟกต์.m4a", "volume": 1.0})
        if plan.get("music") and Path(plan["music"]).exists():
            audios.append({"file": Path(plan["music"]), "name": "เพลง" + Path(plan["music"]).suffix.lower(),
                           "volume": float(plan.get("music_volume") or 0.2)})
        info = P.probe(items[0]["file"])
        if texts:  # ประโยคยาว → แบ่งเป็นท่อนสั้น ไม่ตัดกลางคำ (ซับข้อความ CapCut ไม่ตัดบรรทัดเอง ล้นจอ)
            vert = info.get("height", 0) > info.get("width", 1)
            texts = [c for a, b, t in texts for c in P.sub_chunks(_clean_sub(t), float(a), max(0.3, float(b) - float(a)),
                                                                   16 if vert else 30)]
        title = ((j.get("opts") or {}).get("title") or "คลิปยาว") + " (แบบ Claude ตัด)"
        overlays = [{"file": kd / g["file"], "pos": g["pos"], "dur": g["dur"]}
                    for g in plan.get("gfx") or [] if (kd / g["file"]).exists()]
        folder = CC.build_v9(tpl, items, title, root, fps=30.0, vertical=info.get("height", 0) > info.get("width", 1),
                             texts=texts, audios=audios, overlays=overlays, progress=lambda p, m: prog(min(95, (p - 85) * 9), m))
        save(jid, cutcc={"status": "done", "progress": 100, "name": folder.name, "scenes": len(items),
                         "subs": "text" if texts else "baked", "music": any(a["name"].startswith("เพลง") for a in audios), "gfx": len(overlays), "message": "พร้อมแล้ว"})
    except Exception as e:
        traceback.print_exc()
        save(jid, cutcc={"status": "error", "progress": 0, "message": P.error_text(e)})


async def cutcc_export(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if (j.get("cutcc") or {}).get("status") == "working":
        return JSONResponse({"error": "กำลังส่งเข้า CapCut อยู่"}, status_code=409)
    save(jid, cutcc={"status": "working", "progress": 0, "message": "รอคิว"})
    executor.submit(do_cutcc, jid)
    return JSONResponse({"ok": True})


def _urls(text: str, n: int = 5) -> list[str]:
    return SRC.links(text, n)


def story_footage(plan: dict, d: Path, urls: list[str], auto: bool, prog, skip=lambda x: False) -> tuple[int, str]:
    """ลิงก์ที่บอสวางเองต้องได้ใช้อย่างน้อย 1 ฉาก: รูปลงครบทุกฉากแล้ว หรือรอบแรกไม่ตรงสักฉาก → เทียบกับทุกฉาก เอาฉากที่ตรงสุด 1-2 ฉาก (รูปเดิมยังอยู่ในตัวเลือก)
    (คลิป V3: รูปครบ 10 ฉาก เลยไม่ใช้คลิปแปลงร่างที่บอสวาง) · เพิ่มเวลา ~20-40 วิ เฉพาะงานที่วางลิงก์"""
    import footage as FT
    urls = list(urls or [])
    full = all(skip(x) for x in plan["scenes"])
    if full and not urls:
        return 0, "🎬 ทุกฉากใช้รูป/คลิปของบอสอยู่แล้ว"
    for x in plan["scenes"]:
        x.pop("_lk", None)
    n, msg = (0, "") if full else _story_footage(plan, d, urls, auto, prog, skip)
    if not urls:
        return n, msg
    if any(str(x.get("img") or "").startswith("foot_") and x.get("_mine") for x in plan["scenes"]):
        n += (more := _more_links(plan, d, urls, prog))
        return n, " · ".join(x for x in (msg, f"🎬 ใส่คลิปจากลิงก์อื่นของบอสเพิ่ม {more} ฉาก" if more else "", _link_note(plan, d, urls)) if x)
    if not full and not _link_files(d, urls):  # โหลดไม่ได้สักลิงก์ ไม่ต้องเสียเวลาโหลดซ้ำอีกรอบ
        return n, " · ".join(x for x in (msg if n else "", _link_note(plan, d, urls)) if x) or msg
    was, FT.LOOSE[0] = FT.LOOSE[0], True  # บอสเลือกคลิปนี้เอง ไม่คัดทิ้งเพราะมีโลโก้/ซับ
    try:
        k, m2 = _story_footage(plan, d, urls, False, prog, lambda x: bool(x.get("footage")), most=1 if len(plan["scenes"]) < 8 else 2)
    finally:
        FT.LOOSE[0] = was
    if k:
        k += _more_links(plan, d, urls, prog)
        m2 = f"🎬 ใส่คลิปจากลิงก์ของบอส {k} ฉาก (รูปเดิมของฉากนั้นยังเลือกกลับได้)" + (f" · {msg}" if n else "")
    else:
        m2 = msg or m2
    return n + k, " · ".join(x for x in (m2, _link_note(plan, d, urls)) if x)


def _link_files(d: Path, urls: list[str]) -> dict[int, Path]:
    """{ลิงก์ที่ (นับจาก 1): ไฟล์ที่โหลดได้}"""
    out = {}
    for k, u in enumerate(urls[:6], 1):
        f = d / "footage" / f"src_{k}.mp4"
        m = f.with_suffix(".url")
        if f.is_file() and f.stat().st_size and (not m.is_file() or m.read_text(encoding="utf-8") == u):
            out[k] = f
    return out


def _more_links(plan: dict, d: Path, urls: list[str], prog, cap: float = 60) -> int:
    """🔗 วางหลายลิงก์: ลิงก์ที่ยังไม่ได้ใช้ → หาฉากที่ตรงที่สุดให้ลิงก์ละ 1 ฉาก (AI ดูแล้วไม่ตรง = ไม่ใส่) · ทับรูปที่มีอยู่ไม่เกินครึ่งคลิป
    ⏱ เฉพาะงานที่มีลิงก์เหลือ: ลิงก์ละ ~5-20 วิ เพดาน 60 วิ + ให้ Gemini ตรวจรอบเดียวไม่เกิน 30 วิ"""
    import footage as FT
    import smart as SM
    sc, sd = plan["scenes"], d / "scenes"
    left = {k: f for k, f in _link_files(d, urls).items() if k not in {x.get("_lk") for x in sc}}
    if not left or not SM.ready():
        return 0
    free = [i for i, x in enumerate(sc) if not x.get("footage")]
    mine = lambda i: bool(sc[i].get("img"))  # ฉากที่มีรูปอยู่แล้ว: ทับได้ไม่เกินครึ่งคลิป · ฉากว่าง: ใส่ได้หมด
    room = max(1, len(sc) // 2) - sum(1 for x in sc if x.get("footage") and len(x.get("options") or []) > 1)
    t0, got, work, was = time.time(), {}, _work(d, "work_foot"), FT.LOOSE[0]
    FT.LOOSE[0] = True  # บอสเลือกคลิปนี้เอง ไม่คัดทิ้งเพราะมีโลโก้/ซับ
    try:
        for k, f in left.items():
            full = sum(map(mine, got)) >= room
            fr = [i for i in free if i not in got and not (full and mine(i))]
            if not fr or time.time() - t0 > cap:
                break
            prog(92, f"หาฉากที่ตรงกับลิงก์ที่ {k}")
            ln = [max(2.0, len(sc[i].get("narration", "")) / 11 + 1.5) for i in fr]
            try:
                m = FT.smart_match([ST.search_terms(sc[i]) for i in fr], ln, [f], work)
            except Exception as e:
                print(f"🔗 ดูคลิปจากลิงก์ที่ {k} ไม่ได้:", str(e)[-120:])
                continue
            if m:
                q, r = max(m.items(), key=lambda x: float(x[1].get("score") or 0))
                got[fr[q]] = {**r, "_k": k, "_ln": ln[q]}
        if got:
            prog(95, "🤖 Gemini เช็กว่าวิดีโอที่เลือกตรงฉากจริง")
            got = FT.verify_matches(got, [x.get("narration", "") for x in sc], work / "verify", topic=plan.get("title", ""), cap=30)
        n = 0
        for i, r in got.items():
            out, x = sd / f"foot_{i:03}.mp4", sc[i]
            try:
                FT.cut_at(r["video"], r["start"], max(r["_ln"], r["len"]), out)
            except Exception as e:
                print(f"ตัดวิดีโอฉาก {i + 1} ไม่ได้:", str(e)[-150:])
                continue
            x.update(img=out.name, options=[out.name] + [o for o in x.get("options") or [] if o != out.name], img_locked=True, ref_direct=True, footage=True, _mine=True, _lk=r["_k"])
            n += 1
        print(f"⏱ 🔗 ลิงก์ที่ยังไม่ได้ใช้ {len(left)} ลิงก์ ใส่เพิ่มได้ {n} ฉาก · {time.time() - t0:.0f} วิ")
        return n
    finally:
        FT.LOOSE[0] = was
        shutil.rmtree(work, ignore_errors=True)


def _why_short(s: str) -> str:
    return re.split(r"\n| ลองใหม่| — |\(รายละเอียด", str(s))[0].replace("·", ",").strip()[:60]


def _link_note(plan: dict | None, d: Path, urls: list[str], unused=()) -> str:
    """บอกบอสว่าลิงก์ไหนไม่ได้ใช้ เพราะอะไร (เดิมโหลดไม่ได้แล้วเงียบ เหมือนใส่ได้ลิงก์เดียว)"""
    import footage as FT
    used = {x.get("_lk") for x in plan["scenes"]} if plan else set()
    have, out, idle = _link_files(d, urls) if plan else {}, [], []
    for k, u in enumerate(urls[:6], 1):
        if u in FT.FAILED:
            out.append(f"🎬 ลิงก์{f'ที่ {k} ' if len(urls) > 1 else 'ที่วาง'}โหลดไม่ได้ ({_why_short(FT.FAILED[u])})")
        elif u in unused or k in have and k not in used and used - {None}:
            idle.append(str(k))
    if idle:
        out.append(f"🎬 ลิงก์{'ที่ ' + ', '.join(idle) if len(urls) > 1 else 'ที่วาง'} ไม่มี{'ฉากที่ตรงพอ' if plan else 'ช่วงที่ตรงบท หรือติดลายน้ำ/ซับ'} เลยไม่ได้ใช้")
    return " · ".join(out)


def _story_footage(plan: dict, d: Path, urls: list[str], auto: bool, prog, skip=lambda x: False, most: int = 0) -> tuple[int, str]:
    """🎬 ฉาก (โหมด Shorts/เรื่องเล่า) ← ช่วงวิดีโอจริงจากลิงก์/YouTube ที่ตรงกับฉาก (เช่น ฉากยิงประตู → คลิปยิงประตู)
    🧠 การ์ดจอพร้อม → ดูทุกครึ่งวิ ตัดตรงรอยต่อซีน ไม่ซ้ำ · ไม่พร้อม → Gemini ดูภาพ · ไม่มีทั้งคู่ → บอกเหตุผล
    คืน (จำนวนฉากที่ใส่วิดีโอ, ข้อความสรุป)"""
    import footage as FT
    import smart as SM
    smart = SM.ready()
    if not (smart or ST.vision_ready()):
        return 0, "🎬 แทรกวิดีโอไม่ได้: ต้องมีคีย์ Gemini หรือติดตั้ง 🧠 สมองการ์ดจอก่อน (ต้องมีตัว 'ดู' ภาพในคลิป)"
    urls = list(urls or [])
    nm_ = len(urls[:6])  # ลิงก์ที่บอสวางเอง = src_1..src_nm_
    if auto:
        try:
            urls += FT.auto_urls([x.get("narration", "") for x in plan["scenes"]], plan.get("title", ""), "gemini",
                                 progress=lambda p, m: prog(p * 0.1, m))
        except Exception as e:
            print("AI หาคลิปเองไม่ได้:", e)
            if not urls:
                return 0, f"🤖 AI หาคลิปจาก YouTube ไม่ได้: {P.error_text(e)[:150]}"
    if not urls:
        return 0, "🎬 ยังไม่มีลิงก์คลิป"
    vids = FT.fetch(urls[:6], d / "footage", lambda p, m: prog(10 + p * 0.3, m))
    if not vids:
        return 0, "🎬 โหลดคลิปจากลิงก์ไม่ได้ — ลิงก์อาจเป็นส่วนตัว/ถูกบล็อก ลองลิงก์อื่น"
    sd = d / "scenes"
    sd.mkdir(parents=True, exist_ok=True)
    free = [i for i, x in enumerate(plan["scenes"]) if not skip(x)]
    if not free:
        return 0, "🎬 ทุกฉากใช้รูป/คลิปของบอสอยู่แล้ว"
    lens = [max(2.0, len(plan["scenes"][i].get("narration", "")) / 11 + 1.5) for i in free]
    work = _work(d, "work_foot")
    m0, how = None, "gemini"
    if smart:
        qs_ = [ST.search_terms(plan["scenes"][i]) for i in free]
        try:
            try:
                m0 = FT.smart_match(qs_, lens, vids, work, progress=lambda p, msg: prog(40 + p * 0.5, msg))
            except FT.NoCleanFootage:
                m0 = {}
            if auto and len(m0) < max(1, len(free) // 10):  # 🔁 รอบแรกติดซับ/โลโก้หมด → ค้นใหม่อีก 1 รอบ
                try:
                    extra = FT.auto_urls([x.get("narration", "") for x in plan["scenes"]], plan.get("title", ""), "gemini",
                                         progress=lambda p, m: prog(40 + p * 0.05, m), exclude=set(urls), retry=True)
                    more = FT.fetch(extra[:4], d / "footage2", lambda p, m: prog(45 + p * 0.1, m))
                except Exception as e:
                    print("ค้น YouTube รอบสองไม่ได้:", str(e)[-150:])
                    more = []
                if more:
                    vids = list(vids) + list(more)
                    try:
                        m0 = FT.smart_match(qs_, lens, vids, work, progress=lambda p, msg: prog(55 + p * 0.3, msg))
                    except FT.NoCleanFootage:
                        m0 = {}
            how = "smart"
            raw_ = dict(m0)
            if m0:
                prog(88, "🤖 Gemini เช็กว่าวิดีโอที่เลือกตรงฉากจริง")
                m0 = FT.verify_matches(m0, [plan["scenes"][i].get("narration", "") for i in free], work / "verify",
                                       topic=plan.get("title", ""))
            if most:  # ลิงก์ของบอส: AI ไม่ยืนยันสักฉาก → ใช้ฉากที่คะแนนสูงสุดฉากเดียว
                m0 = dict(sorted((m0 or raw_).items(), key=lambda q: -float(q[1].get("score") or 0))[:most if m0 else 1])
            if not m0:
                return 0, "🎬 คลิปที่หาได้ติดซับ/โลโก้หรือไม่ตรงฉาก" + (" (ค้นแล้ว 2 รอบ)" if auto else "") + " — ใช้ภาพแทน"
        except Exception as e:
            print("การ์ดจอจับคู่วิดีโอไม่ได้ ใช้ Gemini:", str(e)[-200:])
            m0 = None
    if m0 is None:
        if not ST.vision_ready():
            return 0, "🎬 การ์ดจอจับคู่วิดีโอไม่สำเร็จ และไม่มีคีย์ Gemini สำรอง"
        m0 = FT.match([plan["scenes"][i].get("narration", "") for i in free], vids, work, topic=plan.get("title", ""),
                      progress=lambda p, msg: prog(40 + p * 0.5, msg))
        if most:
            m0 = dict(sorted(m0.items(), key=lambda q: -float(q[1].get("score") or 0))[:most])
    n = 0
    for k, r in m0.items():
        i = free[k]
        x = plan["scenes"][i]
        out = sd / f"foot_{i:03}.mp4"
        prog(90 + 10 * n / max(1, len(m0)), f"ตัดวิดีโอใส่ฉาก {i + 1}")
        try:
            if how == "smart":
                FT.cut_at(r["video"], r["start"], max(lens[k], r["len"]), out)
            else:
                FT.cut(r["video"], r["t"], lens[k], out)
        except Exception as e:
            print(f"ตัดวิดีโอฉาก {i + 1} ไม่ได้:", e)
            continue
        opts = [o_ for o_ in (x.get("options") or []) if o_ != out.name]
        x.update(img=out.name, options=[out.name] + opts, img_locked=True, ref_direct=True, footage=True, _mine=Path(r["video"]).stem in {f"src_{q + 1}" for q in range(nm_)} and Path(r["video"]).parent.name == "footage")
        if x["_mine"]:
            x["_lk"] = int(Path(r["video"]).stem[4:])
        n += 1
    shutil.rmtree(work, ignore_errors=True)
    tag = " (🧠 การ์ดจอเลือก)" if how == "smart" else ""
    return n, (f"🎬 แทรกวิดีโอจริงใน {n}/{len(plan['scenes'])} ฉาก{tag}" if n else
               f"🎬 ดูคลิปแล้ว ({len(vids)} คลิป) แต่ไม่เจอช่วงที่ตรงกับฉากไหนพอ — ลองลิงก์ที่ภาพตรงเรื่องกว่านี้ (เช่น คลิปไฮไลต์)")


def do_story_foot(jid: str, o: dict) -> None:
    """🎬 แทรกวิดีโอจริงให้งาน Shorts ที่ทำเสร็จแล้ว (หน้าแก้บท) → กดสร้างวิดีโอใหม่ เรนเดอร์เฉพาะฉากที่เปลี่ยน"""
    d, j = job_dir(jid), jobs[jid]

    def prog(pct, msg):
        save(jid, sfoot={"status": "working", "progress": round(pct), "message": msg})
    try:
        plan = j["plan"]
        own = lambda x: bool(x.get("ref_direct") and not x.get("footage"))  # รูปของบอสเอง ไม่แตะ
        n, msg = story_footage(plan, d, o.get("urls") or [], bool(o.get("auto")), prog,
                               skip=own if not o.get("all") else (lambda x: False))
        save(jid, plan=plan, sfoot={"status": "done", "progress": 100, "n": n, "message": msg})
    except Exception as e:
        traceback.print_exc()
        save(jid, sfoot={"status": "error", "progress": 0, "message": P.error_text(e)})


async def story_foot_api(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if not j.get("plan"):
        return JSONResponse({"error": "งานนี้ยังไม่มีบท"}, status_code=400)
    if (j.get("sfoot") or {}).get("status") == "working":
        return JSONResponse({"error": "กำลังแทรกวิดีโออยู่"}, status_code=409)
    b = await req.json()
    urls = _urls(str(b.get("urls") or ""), 5)
    if not urls and not b.get("auto"):
        return JSONResponse({"error": "วางลิงก์คลิป หรือกด 🤖 ให้ AI หาคลิปให้"}, status_code=400)
    save(jid, sfoot={"status": "working", "progress": 0, "message": "รอคิว"})
    executor.submit(do_story_foot, jid, {"urls": urls, "auto": bool(b.get("auto")), "all": bool(b.get("all"))})
    return JSONResponse({"ok": True})


def do_story_imgfix(jid: str) -> None:
    """🔎 แก้ภาพซ้ำ: ฉากที่ได้ภาพเดียวกับฉากอื่น → ค้นภาพใหม่ตามเนื้อหาฉากนั้น (ไม่แตะรูปของบอสเอง) → สร้างวิดีโอใหม่เฉพาะฉากที่เปลี่ยน"""
    d, j = job_dir(jid), jobs[jid]
    try:
        plan = j["plan"]
        save(jid, simg={"status": "working", "progress": 5, "message": "กำลังหาภาพซ้ำ…"})
        n = ST.diversify_images(plan, d / "scenes", lambda m: save(jid, simg={"status": "working", "progress": 50, "message": m}),
                                max_scenes=60)
        save(jid, plan=plan, simg={"status": "done", "progress": 100, "n": n,
                                   "message": f"หาภาพใหม่ให้ {n} ฉาก" if n else "ไม่มีฉากที่ภาพซ้ำ (หรือหาภาพใหม่ไม่เจอ)"})
    except Exception as e:
        traceback.print_exc()
        save(jid, simg={"status": "error", "progress": 0, "message": P.error_text(e)})


async def story_imgfix_api(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if not j.get("plan"):
        return JSONResponse({"error": "งานนี้ยังไม่มีบท"}, status_code=400)
    if (j.get("simg") or {}).get("status") == "working":
        return JSONResponse({"error": "กำลังหาภาพอยู่"}, status_code=409)
    save(jid, simg={"status": "working", "progress": 0, "message": "รอคิว"})
    executor.submit(do_story_imgfix, jid)
    return JSONResponse({"ok": True})


# ───────────────────────── 🎨 ปกคลิปยาว (ภาพวาด AI + ตัวหนังสือไทย) ─────────────────────────
async def thumb_idea(req: Request):
    import thumbart as TA
    b = await req.json()
    title, summary = str(b.get("title") or "").strip(), str(b.get("summary") or "")
    jid = str(b.get("job") or "")
    if jid in jobs and not title:
        j = jobs[jid]
        p = j.get("plan") or {}
        title = p.get("title") or j.get("opts", {}).get("title") or Path(j.get("name", "")).stem
        summary = summary or p.get("summary") or ""
    if not title:
        return JSONResponse({"error": "ใส่ชื่อคลิป/หัวข้อก่อน"}, status_code=400)
    page = str(b.get("page") or "").strip()[:40] or "Wait What!"
    r = await asyncio.to_thread(TA.idea, title[:200], summary[:1500], page)
    return JSONResponse({**r, "title": title})


def _job_story(j: dict) -> tuple[str, str]:
    """ชื่อ + เนื้อเรื่องของงาน (บทจริงที่พากย์ ไม่ใช่แค่ชื่อ → ปกตรงเรื่อง)"""
    p, o = j.get("plan") or {}, j.get("opts") or {}
    said = " ".join(str(x.get("narration") or "") for x in (p.get("scenes") or p.get("clips") or []) if isinstance(x, dict)) or str(o.get("text") or "")
    return str(p.get("title") or o.get("title") or Path(j.get("name", "")).stem), (str(p.get("summary") or "") + " " + said).strip()


async def thumb_three(req: Request):
    """🅰🅱 GET = ชุดล่าสุดที่คิดไว้ (สลับไปแอปอื่นแล้วกลับมายังอยู่) · POST = คิดชื่อ+ปก 3 แบบ"""
    import thumbart as TA
    keep = THUMB_DIR / "last3.json"
    if req.method == "GET":
        try:
            return JSONResponse(json.loads(keep.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return JSONResponse({})
    b = await req.json()
    title, jid, summary = str(b.get("title") or "").strip()[:4000], str(b.get("job") or ""), ""
    if jid in jobs:
        t, summary = _job_story(jobs[jid])
        title = title or t
    if len(title) < 4:
        return JSONResponse({"error": "ใส่ชื่อคลิป หัวข้อ หรือวางบทก่อน"}, status_code=400)
    if len(title) > 200:  # วางบททั้งบทมา
        summary = title
    try:
        packs = await asyncio.to_thread(TA.three, title, summary)
    except Exception as e:
        return JSONResponse({"error": P.error_text(e)[:200]}, status_code=502)
    r = {"title": title, "job": jid, "packs": packs}
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    keep.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    return JSONResponse(r)


SCHECK: dict = {}  # 📝 ตรวจบท: รหัส → {status, result} (เก็บ 8 ชุดล่าสุด บทเดิม = ใช้ผลเดิม)


async def scriptcheck_api(req: Request):
    """POST {text, long} → {id} · GET ?id= → สถานะ/ผล"""
    import scriptcheck as SK
    if req.method == "GET":
        return JSONResponse(SCHECK.get(req.query_params.get("id") or "") or {"status": "error", "error": "ไม่เจอผลตรวจ กดตรวจใหม่อีกครั้ง"})
    b = await req.json()
    text, long = str(b.get("text") or ""), bool(b.get("long"))
    if len(text.strip()) < 80:
        return JSONResponse({"error": "บทสั้นไป วางบททั้งบทก่อน"}, status_code=400)
    if len(text) > SK.MAX:
        return JSONResponse({"error": f"บทยาวเกิน {SK.MAX:,} ตัวอักษร ตรวจทีละครึ่งได้"}, status_code=400)
    k = hashlib.sha1(f"{long}|{text}".encode()).hexdigest()[:16]
    if (SCHECK.get(k) or {}).get("status") in ("working", "done"):
        return JSONResponse({"id": k})
    while len(SCHECK) >= 8:
        SCHECK.pop(next(iter(SCHECK)))
    SCHECK[k] = {"status": "working"}

    def run():
        try:
            SCHECK[k] = {"status": "done", "result": SK.check(text, long)}
        except Exception as e:
            SCHECK[k] = {"status": "error", "error": P.error_text(e)[:200]}
    threading.Thread(target=run, daemon=True).start()
    return JSONResponse({"id": k})


async def thumb_tprompt(req: Request):
    """prompt แบบให้ AI วาดตัวหนังสือในภาพเลย (จากข้อความที่บอสแก้แล้ว)"""
    import thumbart as TA
    b = await req.json()
    t = lambda k, n=60: str(b.get(k) or "").strip()[:n]
    return JSONResponse({"prompt": TA.text_prompt(t("base", 1500), t("top"), t("main"), t("accent"), t("banner"),
                                                  t("num", 12), t("side", 6) or "left", t("brand"))})


async def thumb_upload(req: Request):
    from PIL import Image, ImageOps
    form = await req.form()
    f = form.get("file")
    if not f or not getattr(f, "filename", ""):
        return JSONResponse({"error": "ไม่มีไฟล์ภาพ"}, status_code=400)
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    tid = secrets.token_hex(6)
    dst = THUMB_DIR / f"{tid}_src.jpg"
    try:
        data = await f.read()
        tmp = THUMB_DIR / f"{tid}_up"
        tmp.write_bytes(data)
        im = ImageOps.exif_transpose(Image.open(tmp)).convert("RGB")
        im.thumbnail((2560, 2560))
        im.save(dst, quality=93)
        tmp.unlink(missing_ok=True)
    except Exception:
        return JSONResponse({"error": "เปิดไฟล์ภาพไม่ได้ (ใช้ JPG/PNG/WebP)"}, status_code=400)
    return JSONResponse({"id": tid, "w": im.width, "h": im.height})


async def thumb_make(req: Request):
    import thumbart as TA
    b = await req.json()
    tid = str(b.get("id") or "")
    src = THUMB_DIR / f"{tid}_src.jpg"
    if not re.fullmatch(r"[0-9a-f]{12}", tid) or not src.exists():
        return JSONResponse({"error": "ไม่เจอภาพ — อัปภาพใหม่อีกครั้ง"}, status_code=400)
    t = lambda k, n=40: str(b.get(k) or "").strip()[:n]
    if not (t("main") or t("banner") or t("top")):
        return JSONResponse({"error": "ใส่ข้อความบนปกอย่างน้อย 1 ช่อง"}, status_code=400)
    n = int(time.time() * 1000) % 10**9
    out = THUMB_DIR / f"{tid}_{n}.jpg"
    try:
        await asyncio.to_thread(TA.compose, src, out, t("top"), t("main", 24), t("accent", 24), t("banner", 48),
                                t("num", 12), t("side", 6) or "left", t("brand"), t("color", 8) or "yellow",
                                _work(JOBS_DIR, "_thumbwork"))
    except Exception as e:
        return JSONResponse({"error": "ทำปกไม่ได้: " + P.error_text(e)[:200]}, status_code=500)
    for old in THUMB_DIR.glob(f"{tid}_*.jpg"):  # เก็บแค่ภาพต้นฉบับ + ปกล่าสุด
        if old != out and not old.name.endswith("_src.jpg"):
            old.unlink(missing_ok=True)
    return JSONResponse({"url": f"/api/thumb/img/{out.name}", "name": out.name})


async def thumb_img(req: Request):
    name = req.path_params["name"]
    f = THUMB_DIR / name
    if not re.fullmatch(r"[0-9a-f]{12}_\d+\.jpg", name) or not f.exists():
        return JSONResponse({"error": "ไม่พบภาพ"}, status_code=404)
    dl = req.query_params.get("download")
    return FileResponse(f, filename=f"ปก_{name}" if dl else None)


# ───────────────────────── 👀 ตรวจคลิปก่อนอัป ─────────────────────────
def do_review(jid: str) -> None:
    import review as RV
    import ytstats as YS
    d, j = job_dir(jid), jobs[jid]

    def prog(pct, msg):
        save(jid, review={"status": "working", "progress": round(pct), "message": msg})
    try:
        out = d / "output.mp4"
        if not out.exists():
            raise RuntimeError("ยังไม่มีคลิปที่ทำเสร็จ")
        rv = RV.run(j.get("plan") or {}, out, d / "scenes", _work(d, "work_review"), j.get("render_opts") or {},
                    nomusic=d / "nomusic.mp4", rules=YS.review_rules(), progress=prog)
        shutil.rmtree(_work(d, "work_review"), ignore_errors=True)
        n_iss = len(rv.get("issues") or [])
        save(jid, review={"status": "done", "progress": 100, "at": time.strftime("%H:%M"), **rv,
                          "message": f"คะแนน {rv.get('score', '?')}/100 · " + (f"พบ {n_iss} จุดที่ควรดู" if n_iss else "ไม่พบจุดที่ต้องแก้")})
    except Exception as e:
        traceback.print_exc()
        save(jid, review={"status": "error", "progress": 0, "message": P.error_text(e)})


async def review_api(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if j.get("status") != "done":
        return JSONResponse({"error": "ทำคลิปให้เสร็จก่อนค่อยตรวจ"}, status_code=400)
    if (j.get("review") or {}).get("status") == "working":
        return JSONResponse({"error": "กำลังตรวจอยู่"}, status_code=409)
    save(jid, review={"status": "working", "progress": 0, "message": "รอคิว"})
    executor.submit(do_review, jid)
    return JSONResponse({"ok": True})


async def review_fix(req: Request):
    """กดแก้ตามที่ตรวจเจอ → แก้บท/ภาพในงาน (กด 🔁 สร้างใหม่ ทีหลัง = เรนเดอร์เฉพาะฉากที่เปลี่ยน)"""
    import review as RV
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    rv = j.get("review") or {}
    if rv.get("status") != "done":
        return JSONResponse({"error": "ตรวจคลิปก่อน"}, status_code=400)
    b = await req.json()
    plan = j.get("plan") or {}
    try:
        msg = RV.apply_fix(plan, rv, int(b.get("id", -1)), int(b.get("choice") or 0))
    except (ValueError, IndexError, KeyError) as e:
        return JSONResponse({"error": str(e) or "แก้ไม่ได้"}, status_code=400)
    if msg == "music":  # เพลงดังเกิน → ลดเพลงแล้วผสมใหม่ (ไม่ต้องเรนเดอร์)
        x = next(i for i in rv["issues"] if i.get("id") == int(b.get("id", -1)))
        r = j.get("render_opts") or {}
        music = asset_path("music", r.get("music") or "")
        src = job_dir(jid) / "nomusic.mp4"
        if not (music and src.exists()):
            x.pop("done", None)
            return JSONResponse({"error": "ไม่เจอไฟล์เพลง/คลิปไม่มีเพลง — ปรับในกล่อง 🎵 แทน"}, status_code=400)
        tmp = job_dir(jid) / "output_music.mp4"
        await asyncio.to_thread(P.add_music, src, music, x["fix"]["vol"], tmp)
        tmp.replace(job_dir(jid) / "output.mp4")
        r["music_volume"] = x["fix"]["vol"]
        save(jid, render_opts=r, review=rv, music_ver=int(j.get("music_ver") or 0) + 1)
        return JSONResponse({"ok": True, "message": f"ลดเพลงเหลือ {round(x['fix']['vol'] * 100)}% แล้ว", "reload": True})
    save(jid, plan=plan, review=rv)
    return JSONResponse({"ok": True, "message": msg})


async def review_rerender(req: Request):
    """🔁 สร้างใหม่หลังกดแก้ — ใช้บท/ตั้งค่าเดิม เรนเดอร์เฉพาะฉากที่เปลี่ยน (ที่เหลือใช้แคช)"""
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if j["status"] in ("queued", "analyzing", "rendering"):
        return JSONResponse({"error": "งานนี้กำลังทำอยู่"}, status_code=409)
    if j.get("opts", {}).get("mode") != "story" or not (j.get("plan") or {}).get("scenes"):
        return JSONResponse({"error": "สร้างใหม่อัตโนมัติได้เฉพาะโหมดบท → Shorts — กด \"แก้บทแล้วสร้างใหม่\" แทน"}, status_code=400)
    d = job_dir(jid)
    (d / "output.mp4").unlink(missing_ok=True)
    shutil.rmtree(d / "capcut", ignore_errors=True)
    (d / "capcut.zip").unlink(missing_ok=True)
    (d / "facebook.mp4").unlink(missing_ok=True)
    j.pop("capcut", None)
    j.pop("fb", None)
    j.pop("review", None)
    save(jid, status="rendering", step="render", progress=0, message="สร้างใหม่ (เฉพาะฉากที่แก้)", cancel=False)
    executor.submit(do_render, jid)
    return JSONResponse({"ok": True})


# ───────────────────────── 📊 สถิติช่อง YouTube ─────────────────────────
YT_SYNC: dict = {}
YT_STATE: dict = {}


def _yt_redirect(req: Request) -> str:
    base = str(req.url).split("/api/yt")[0].rstrip("/")
    proto = req.headers.get("x-forwarded-proto")
    if proto and "://" in base:
        base = proto.split(",")[0].strip() + base[base.index("://"):]
    return base + "/api/yt/callback"


def _yt_jobs() -> tuple[list[dict], dict]:
    lst, plans = [], {}
    for jid, j in list(jobs.items()):
        if j.get("status") != "done":
            continue
        p = j.get("plan") or {}
        lst.append({"id": jid, "title": p.get("title") or Path(j.get("name", "")).stem, "dur": j.get("output_duration")})
        if p.get("scenes"):
            plans[jid] = p
    return lst, plans


def do_yt_sync() -> None:
    import ytstats as YS
    try:
        lst, plans = _yt_jobs()
        YS.sync(lst, plans, lambda p, m: YT_SYNC.update(status="working", progress=round(p), message=m))
        YT_SYNC.update(status="done", progress=100, message="อัปเดตแล้ว")
    except Exception as e:
        traceback.print_exc()
        YT_SYNC.update(status="error", progress=0, message=P.error_text(e))


async def yt_api(req: Request):
    import ytstats as YS
    if req.method == "GET":
        if YT_SYNC.get("status") != "working":
            try:
                YS.reanalyze(*_yt_jobs())
            except Exception as e:
                print("วิเคราะห์สถิติใหม่ไม่ได้:", e)
        st = YS.status()
        names = {jid: ((j.get("plan") or {}).get("title") or j.get("name", "")) for jid, j in jobs.items()}
        for v in st["videos"]:
            v.pop("curve", None)
            if v.get("job"):
                v["job_name"] = names.get(v["job"], "")
            v["hold3"] = None
        full = {v["id"]: v for v in YS.stats().get("videos") or []}
        for v in st["videos"]:
            r3 = YS.ret_at(full.get(v["id"], {}), 3)
            v["hold3"] = round(r3 * 100) if r3 is not None else None
        return JSONResponse({**st, "redirect": _yt_redirect(req), "sync": YT_SYNC})
    b = await req.json()
    act = b.get("action")
    if act == "setup":
        cid, sec = str(b.get("client_id") or "").strip(), str(b.get("client_secret") or "").strip()
        if not cid.endswith(".apps.googleusercontent.com") or len(sec) < 10:
            return JSONResponse({"error": "Client ID ต้องลงท้ายด้วย .apps.googleusercontent.com และต้องมี Client secret"}, status_code=400)
        YS.set_client(cid, sec)
        return JSONResponse({"ok": True})
    if act == "disconnect":
        YS.disconnect()
        return JSONResponse({"ok": True})
    if act == "use":
        YS.set_use(bool(b.get("on")))
        return JSONResponse({"ok": True})
    if act == "sync":
        if not YS.cred().get("refresh_token"):
            return JSONResponse({"error": "เชื่อมช่องก่อน"}, status_code=400)
        if YT_SYNC.get("status") == "working":
            return JSONResponse({"error": "กำลังดึงข้อมูลอยู่"}, status_code=409)
        YT_SYNC.update(status="working", progress=0, message="เริ่ม")
        executor.submit(do_yt_sync)
        return JSONResponse({"ok": True})
    return JSONResponse({"error": "ไม่รู้จักคำสั่ง"}, status_code=400)


async def yt_connect(req: Request):
    import ytstats as YS
    if not YS.status()["configured"]:
        return HTMLResponse("ใส่ Client ID / secret ในโปรแกรมก่อน", status_code=400)
    state = secrets.token_urlsafe(16)
    YT_STATE.clear()
    YT_STATE[state] = time.time()
    return RedirectResponse(YS.auth_url(_yt_redirect(req), state), status_code=302)


async def yt_callback(req: Request):
    import ytstats as YS
    q = req.query_params
    home = str(req.url).split("/api/yt")[0].rstrip("/") + "/#stats"

    def page(msg, ok):
        return HTMLResponse(f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<body style="font:17px system-ui;padding:24px;text-align:center"><h2>{'✅' if ok else '❌'} {html.escape(msg)}</h2>
<a href="{html.escape(home)}" style="font-size:18px">← กลับไปที่โปรแกรม</a>
{'<script>setTimeout(()=>location.href=' + json.dumps(home) + ',1500)</script>' if ok else ''}</body>""")
    if q.get("error"):
        return page("ยกเลิก/ไม่อนุญาต: " + q.get("error", ""), False)
    if not q.get("state") or q.get("state") not in YT_STATE or time.time() - YT_STATE[q["state"]] > 900:
        return page("ลิงก์หมดอายุ — กดเชื่อมช่องใหม่อีกครั้ง", False)
    YT_STATE.clear()
    try:
        await asyncio.to_thread(YS.exchange, q.get("code", ""), _yt_redirect(req))
    except Exception as e:
        return page(str(e), False)
    return page("เชื่อมช่อง " + ((YS.cred().get("channel") or {}).get("title") or "") + " แล้ว", True)


_VID_EXT = (".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi")


def _foot_slots(sh: list[dict], body: list[int]) -> list[int]:
    """ช็อตที่ใส่ฟุตเทจได้โดยไม่ทับของบอส: ช็อตว่าง + ช็อตที่ใช้ "รูป" ของบอสซ้ำ (ครั้งที่ 2 เป็นต้นไป) ที่ AI อยากได้วิดีโอ
    รูปของบอสแต่ละรูปยังได้ลงที่แรกเสมอ · วิดีโอของบอสไม่แตะ · หาคลิปไม่เจอ = ช็อตนั้นใช้รูปเดิม
    (เดิม: รูป 20 รูปถูกวนใส่ 176 ช็อต → "ทุกช็อตมีรูปแล้ว" หาคลิปจาก YouTube ไม่ได้เลย)"""
    seen, out = set(), []
    for k in body:
        own = str(sh[k].get("own") or "")
        if not own:
            out.append(k)
        elif not own.lower().endswith(_VID_EXT):
            if own in seen and sh[k].get("type") in ("clip", "", None):
                out.append(k)
            seen.add(own)
    return out


def _ep_footage(jid: str, urls: list[str], prog) -> bool:
    """📺 เพลย์ลิสต์ของซีรีส์/อนิเมะ → เลือกตอนตามเนื้อหา + ฉากไม่ซ้ำ (eppick) · False = ไม่เข้าเงื่อนไข ใช้วิธีเดิม"""
    import autocut as AC
    import eppick as EP
    d, wk = job_dir(jid), _work(job_dir(jid), "work_ep")
    try:
        sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        title = str((jobs[jid].get("opts") or {}).get("title") or jobs[jid].get("name") or "")
        if not any(re.search(r"[?&]list=", str(u)) for u in urls):  # 📺 บอสไม่ได้แปะเพลย์ลิสต์ → อนิเมะ/ซีรีส์: หาจากช่องทางการให้เอง
            if sum(bool((x.get("text") or "").strip()) and not x.get("head") for x in sh) < 20:
                return False
            import anyfoot as AF
            s_ = SR.of_shots(jobs[jid].get("name") or "", sh) or None
            eps_ = EP.episodes(s_) if s_ else []
            if not eps_:
                return False
            prog(1, "📺 หาเพลย์ลิสต์ตอนเต็มจากช่องทางการ")
            u_ = AF.find_list(s_, title, eps_)
            if not u_:
                return False
            urls = [*urls, u_]
            save(jid, ep_list=u_)
        (d / "own").mkdir(exist_ok=True)
        photos = [f for f in AC._pool(d / "own") if not f.name.startswith(("foot_", AC.AUTO))]
        st = EP.run(d, sh, [str(u) for u in urls], title, SR.of_shots(jobs[jid].get("name") or "", sh) or None, photos, JOBS_DIR / "_eps", wk, prog)
        if not st:
            if jobs[jid].get("ep"):
                save(jid, ep=None)
            return False
        (d / "shots.json").write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
        nd = len(st["doubt"])
        save(jid, shots=_shots_public(sh), vis=True, imgchk=None, ep=st,
             foot={"status": "done", "progress": 100, "matched": st["matched"], "total": st["shots"], "how": "episodes",
                   "message": f"เลือกฉากจาก {len(st['eps'])} ตอน ไม่ใช้ซ้ำ" + (f" · ไม่มั่นใจ {nd} ช็อต" if nd else "")})
        return True
    except Exception as e:
        traceback.print_exc()
        print("📺 เลือกฉากตามตอนไม่สำเร็จ ใช้วิธีเดิม:", str(e)[-200:])
        return False
    finally:
        shutil.rmtree(wk, ignore_errors=True)


def _any_footage(jid: str, urls: list[str], prog) -> bool:
    """🌍 คลิปยาวทุกแนว: หาฟุตเทจจริงตามช่วงของบท (anyfoot) · ช็อตที่มีรูป/คลิปของบอสไม่แตะ · False = ใช้วิธีเดิม"""
    import anyfoot as AF
    d, wk = job_dir(jid), _work(job_dir(jid), "work_any")
    try:
        sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        body = [k for k, x in enumerate(sh) if not x.get("head") and (x.get("text") or "").strip()]
        if len(body) < 20:
            return False
        for k in body:
            if not sh[k].get("pin") and str(sh[k].get("own") or "").startswith("foot_"):
                sh[k]["own"] = ""
        save(jid, anyfoot=None)
        title = str((jobs[jid].get("opts") or {}).get("title") or jobs[jid].get("name") or "")
        sx = ThreadPoolExecutor(1)
        sf = sx.submit(SR.of_shots, jobs[jid].get("name") or "", [dict(x) for x in sh])  # ⚡ ค้นข้อมูลเรื่องคู่ไปกับการอ่านบท (เดิมรอก่อน ~15 วิ)
        sx.shutdown(wait=False)
        st = AF.run(d, sh, _foot_slots(sh, body), urls, title, sf, JOBS_DIR / "_eps", wk, prog)
        if not st:
            return False
        (d / "shots.json").write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
        save(jid, shots=_shots_public(sh), vis=True, imgchk=None, vary=None, anyfoot=st,
             foot={"status": "done", "progress": 100, "matched": st["matched"], "total": st["shots"], "how": "any",
                   "message": f"ฟุตเทจจริง {st['matched']} ช็อต จาก {st['videos']} คลิป" + (f" · อีก {st['empty']} ช็อตใช้ภาพนิ่ง/กราฟิก" if st["empty"] else "")})
        return True
    except Exception as e:
        traceback.print_exc()
        print("🌍 หาฟุตเทจทุกแนวไม่สำเร็จ ใช้วิธีเดิม:", str(e)[-200:])
        return False
    finally:
        shutil.rmtree(wk, ignore_errors=True)


def do_footage(jid: str, o: dict) -> None:
    """🎬 ลิงก์คลิปต้นฉบับ → AI หาช่วงที่ตรงกับแต่ละช็อต → ใส่เป็นคลิปประกอบของช็อตนั้น"""
    import footage as FT
    d, j = job_dir(jid), jobs[jid]

    def prog(pct, msg):
        save(jid, foot={"status": "working", "progress": round(pct), "message": msg})
    FT.LOOSE[0] = bool(o.get("loose"))  # บอสสั่งเองว่าไม่ซีเรียสโลโก้/ซับ (เฉพาะรอบนี้)
    for u in o.get("urls") or []:
        FT.FAILED.pop(u, None)
    try:
        if not o.get("only") and not o.get("replace") and _ep_footage(jid, list(o["urls"]), prog):
            return
        if o.get("photos_later"):  # 📺 ไม่เข้าเงื่อนไขเลือกตามตอน → จับคู่รูปของบอสแบบเดิมก่อน
            import autocut as AC
            sh1 = json.loads((d / "shots.json").read_text(encoding="utf-8"))
            b1 = [x for x in sh1 if not x.get("head")]
            p1 = [f for f in AC._pool(d / "own") if not f.name.startswith(("foot_", AC.AUTO))]
            if p1 and b1 and not any(x.get("own") for x in b1):
                how1: dict = {}
                _match_photos(sh1, b1, p1, prog, j["opts"].get("title") or "", how1)
                (d / "shots.json").write_text(json.dumps(sh1, ensure_ascii=False), encoding="utf-8")
                save(jid, vis=how1.get("how") == "gemini", shots=_shots_public(sh1))
        web = o.get("auto") or ((j["opts"].get("auto_cut") or {}).get("fill") in ("web", "mixed"))  # ส่งลิงก์มาเอง + ให้หาภาพจากเน็ต → ใช้ลิงก์บอสก่อน ที่ขาดค้นเพิ่ม
        if web and not o.get("only") and not o.get("replace") and _any_footage(jid, list(o["urls"]), prog):
            return
        sh_ = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        urls = FT.expand(list(o["urls"]), float(j.get("output_duration") or 60) / 60, j["opts"].get("title") or "",
                         [str(x.get("chapter") if x.get("head") else x.get("text") or "") for x in sh_])
        if o.get("auto"):  # 🤖 ให้ AI ค้น YouTube เอง
            sh0 = json.loads((d / "shots.json").read_text(encoding="utf-8"))
            urls += FT.auto_urls([x.get("text", "") for x in sh0 if not x.get("head")], j["opts"].get("title") or "",
                                 "gemini", progress=lambda p, m: prog(p * 0.1, m))
            save(jid, foot_found=urls)
        urls = FT.same_once(urls)
        print(f"🎬 คลิปต้นฉบับ {len(urls)} ลิงก์")
        if o.get("only"):  # 📥 โหลดคลิปเก็บไว้เลือกฉากเอง ไม่จับคู่
            t_f = time.time()
            got = FT.fetch(urls, d / "footage_pick", lambda p, m: prog(p, m), cap=900)
            print(f"⏱ 📥 โหลดตอนไว้เลือกฉาก {len(got)}/{len(urls)} · {time.time() - t_f:.0f} วิ")
            save(jid, foot={"status": "done", "progress": 100, "message": f"โหลดแล้ว {len(got)} คลิป", "matched": 0, "total": 0})
            return
        t_f = time.time()
        vids = FT.fetch(urls, d / "footage", lambda p, m: prog(10 + p * 0.2, m))
        print(f"⏱ 🎬 โหลดคลิปต้นฉบับ {len(vids)}/{len(urls)} คลิป {time.time() - t_f:.0f} วิ")
        if not vids:
            raise RuntimeError("โหลดคลิปจากลิงก์ไม่ได้เลย — ลองลิงก์อื่น หรือดาวน์โหลดแล้วอัปเป็นไฟล์ผ่าน 📎 แทน")
        sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        body = [k for k, x in enumerate(sh) if not x.get("head") and (x.get("text") or "").strip()]
        for k in body:  # ฟุตเทจที่หามาเองรอบก่อน (ไม่ใช่ของบอส) → ล้างก่อนหาใหม่ (รอบก่อนอาจติดซับ/โลโก้)
            if not sh[k].get("pin") and str(sh[k].get("own") or "").startswith("foot_"):
                sh[k]["own"] = ""
        want = body if o.get("replace") else _foot_slots(sh, body)
        if not want:
            raise RuntimeError("ทุกช็อตมีรูป/คลิปของบอสแล้ว (ไม่มีรูปที่ใช้ซ้ำ) — ติ๊ก \"แทนที่ของเดิม\" ถ้าอยากให้ใช้คลิปจากลิงก์แทน")
        if not o.get("replace"):  # 🎯 Gemini ดูรูปของบอส+ฉากจากคลิป เทียบกับบททั้งเรื่อง (รู้จักชื่อตัวละคร)
            try:
                nv = _vis_footage(jid, sh, vids, prog)
            except Exception as e:
                traceback.print_exc()
                print("🎯 จับคู่ทั้งเรื่องไม่สำเร็จ ใช้วิธีเดิม:", str(e)[-200:])
                sh, nv = json.loads((d / "shots.json").read_text(encoding="utf-8")), None
            if nv is not None:
                (d / "shots.json").write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
                shutil.rmtree(_work(d, "work_foot"), ignore_errors=True)
                save(jid, shots=_shots_public(sh), foot={"status": "done", "progress": 100, "message": "เสร็จแล้ว (Gemini ดูภาพเทียบกับบททั้งเรื่อง)",
                     "matched": sum(1 for x in sh if str(x.get("own") or "").startswith("foot_")), "total": len(body), "how": "gemini"})
                return
        import smart as SM
        m, how = None, "gemini"
        qs_ = [sh[k].get("search") or sh[k].get("show") or sh[k]["text"] for k in want]
        lens_ = [float(sh[k].get("end", 0)) - float(sh[k].get("start", 0)) + 0.8 for k in want]

        def _round2() -> list:
            """🔁 รอบแรกเจอแต่คลิปติดซับ/โลโก้ (หรือแทบไม่ตรง) → ค้นใหม่ด้วยคำค้นอื่น/ภาษาต้นเรื่อง 1 รอบ (~2-3 นาที)"""
            if not o.get("auto"):
                return []
            try:
                extra = FT.auto_urls([x.get("text", "") for x in sh if not x.get("head")], j["opts"].get("title") or "",
                                     "gemini", progress=lambda p, msg: prog(30 + p * 0.05, msg), exclude=set(urls),
                                     retry=True)
            except Exception as e:
                print("ค้น YouTube รอบสองไม่ได้:", str(e)[-150:])
                return []
            save(jid, foot_found=list(urls) + extra)
            return FT.fetch(extra, d / "footage2", lambda p, msg: prog(35 + p * 0.1, msg))
        if SM.ready():  # 🧠 การ์ดจอดูทุกครึ่งวินาที ให้คะแนนทั้งช่วงช็อต · ตัดตรงรอยต่อซีน · ไม่ใช้ช่วงซ้ำ
            try:
                try:
                    m = FT.smart_match(qs_, lens_, vids, _work(d, "work_foot"),
                                       progress=lambda p, msg: prog(30 + p * 0.55, msg))
                except FT.NoCleanFootage:
                    m = {}
                if len(m) < max(2, len(want) // 10):
                    more = _round2()
                    if more:
                        vids = list(vids) + list(more)
                        try:
                            m = FT.smart_match(qs_, lens_, vids, _work(d, "work_foot"),
                                               progress=lambda p, msg: prog(45 + p * 0.4, msg))
                        except FT.NoCleanFootage:
                            m = {}
                if not m:
                    raise FT.NoCleanFootage("คลิปที่หาได้มีโลโก้ช่องอื่น/ซับฝังทั้งหมด (ค้นแล้ว 2 รอบ) — ไม่ใส่ฟุตเทจ (ใช้ภาพแทน)")
                how = "smart"
                prog(85, "🤖 Gemini เช็กว่าคลิปที่เลือกตรงฉากจริง")
                m = FT.verify_matches(m, [sh[k]["text"] for k in want], _work(d, "work_foot") / "verify",
                                      topic=j["opts"].get("title") or "")
            except FT.NoCleanFootage:
                (d / "shots.json").write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
                save(jid, shots=_shots_public(sh))
                raise
            except Exception as e:
                print("การ์ดจอจับคู่ฟุตเทจไม่สำเร็จ ใช้ Gemini แทน:", str(e)[-300:])
                m = None
        if m is None:
            m = FT.match([sh[k]["text"] for k in want], vids, _work(d, "work_foot"),
                         topic=j["opts"].get("title") or "", progress=lambda p, msg: prog(30 + p * 0.55, msg))
        (d / "own").mkdir(exist_ok=True)
        for n, (li, r) in enumerate(sorted(m.items())):
            k = want[li]
            prog(85 + 15 * n / max(1, len(m)), f"ตัดคลิป {n + 1}/{len(m)}")
            ln = float(sh[k].get("end", 0)) - float(sh[k].get("start", 0)) + 0.8
            out = d / "own" / f"foot_{k:03}.mp4"
            try:
                if how == "smart":
                    FT.cut_at(r["video"], r["start"], max(ln, r["len"]), out)
                else:
                    FT.cut(r["video"], r["t"], ln, out)
            except Exception as e:  # 🧹 ช่วงนั้นมีซับฝัง/หน้าจบช่อง → ช็อตนี้ไม่ใช้คลิป (ใช้ภาพอื่นแทน)
                print(f"ไม่ใช้คลิปช็อต {k + 1}:", str(e)[:150])
                continue
            sh[k]["own"] = out.name
        (d / "shots.json").write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
        shutil.rmtree(_work(d, "work_foot"), ignore_errors=True)
        save(jid, shots=_shots_public(sh),
             foot={"status": "done", "progress": 100, "message": "เสร็จแล้ว (ข้ามช่วงที่มีซับฝัง/โลโก้/หน้าจบช่อง)", "matched": sum(1 for k in want if str(sh[k].get("own") or "").startswith("foot_")), "total": len(want), "how": how})
    except Exception as e:
        traceback.print_exc()
        save(jid, foot={"status": "error", "progress": 0, "message": P.error_text(e)})
    finally:
        FT.LOOSE[0] = False
        j_ = jobs.get(jid) or {}
        ft = j_.get("foot") or {}
        note = _link_note(None, d, list(o.get("urls") or []), (j_.get("anyfoot") or {}).get("idle") or () if ft.get("how") == "any" else ())
        if note and ft.get("status") == "done":  # 🔗 ลิงก์ที่โหลดไม่ได้ ต้องบอก ไม่เงียบ
            t = note.replace("🎬 ", "").replace(" · ", ", ")
            old = [x for x in str(jobs[jid].get("warn") or "").split(" · ") if x and not x.startswith("🔗")]
            save(jid, foot={**ft, "message": f"{ft.get('message') or ''} · {t}"}, warn=" · ".join([*old, "🔗 " + t]))


async def footage_export(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if j["status"] != "done" or (j.get("opts") or {}).get("mode") != "shots":
        return JSONResponse({"error": "ใช้ได้กับช็อตลิสต์ (โหมดคลิปยาว) ที่ทำเสร็จแล้ว"}, status_code=409)
    if (j.get("foot") or {}).get("status") == "working":
        return JSONResponse({"ok": True})
    body = await req.json()
    urls = _urls(str(body.get("urls") or ""))
    auto = bool(body.get("auto"))
    if not urls and not auto:
        return JSONResponse({"error": "วางลิงก์คลิปอย่างน้อย 1 ลิงก์ หรือกด \"ให้ AI หาคลิปให้\""}, status_code=400)
    if not ST.vision_ready():
        return JSONResponse({"error": "ต้องตั้งค่าคีย์ Gemini ก่อน (AI ต้องดูภาพในคลิป)"}, status_code=400)
    save(jid, foot={"status": "working", "progress": 0, "message": "รอคิว"}, cancel=False)
    executor.submit(do_footage, jid, {"urls": urls, "replace": bool(body.get("replace")), "auto": auto,
                                      "loose": bool(body.get("loose")), "only": bool(body.get("only"))})
    return JSONResponse({"ok": True})


def do_autoshorts(jid: str, o: dict) -> None:
    """✂️ คลิปยาว → Shorts แนวตั้ง 3 ตัว (ใช้เสียงพากย์ + รูปของบอสเดิม)"""
    import autocut as AC
    d, j = job_dir(jid), jobs[jid]

    def prog(pct, msg):
        save(jid, scut={"status": "working", "progress": round(pct), "message": msg})
    try:
        shots = json.loads((d / "shots.json").read_text(encoding="utf-8"))
        total = float(j.get("output_duration") or 0) or P.probe(d / j["source"])["duration"]
        for f in d.glob("short_*.mp4"):
            f.unlink(missing_ok=True)
        r = AC.make_shorts(shots, d / j["source"], total, d / "own", _work(d, "work_shorts"), d,
                           provider=j["opts"].get("provider", "none") if provider_available(j["opts"].get("provider", "none")) else "none",
                           n=o.get("n", 3), music=asset_path("music", o.get("music") or ""), progress=prog)
        shutil.rmtree(_work(d, "work_shorts"), ignore_errors=True)
        save(jid, scut={"status": "done", "progress": 100, "message": "เสร็จแล้ว", "items": r})
    except Exception as e:
        traceback.print_exc()
        save(jid, scut={"status": "error", "progress": 0, "message": P.error_text(e)})


def do_game_shorts(jid: str, n: int = 3) -> None:
    """🎮 เกมเดียวได้หลายคลิป: Shorts แนวตั้ง 2-3 คลิปจากช็อตเด็ด + ป้าย "ดูเต็มในช่อง" """
    import gamekit as GK
    d, j = job_dir(jid), jobs[jid]

    def prog(pct, msg):
        save(jid, gshorts={"status": "working", "progress": round(pct), "message": msg})
    try:
        r = dict(j["render_opts"])
        src = _resolve(j["source"]) if j.get("multi") else d / j["source"]
        clips = [c for c in _game_clips(j) if not c.get("hook")]
        picks = GK.pick_shorts(clips, n)
        if not picks:
            raise RuntimeError("ไม่มีช็อตเด็ดพอทำ Shorts")
        segs = _cue_segs(j)
        top = " ".join(x for x in (GK.SHORT_CTA,) if x)
        r["toptext"] = top
        brand = _brand(r)
        for f in d.glob("short_*.mp4"):
            f.unlink(missing_ok=True)
        names = []
        for k, c in enumerate(picks, 1):
            _set_cues(c, segs)
            work = _work(d, f"work_gs{k}")
            shutil.rmtree(work, ignore_errors=True)
            out = d / f"short_{k}.mp4"
            P.render(src, [c], work, out, voice=r["voice"], tone=r.get("tone", "natural"), rate=r["rate"],
                     orig_volume=1.0, orig_mode="all", subtitles=True, layout="vertical_blur",
                     fx=not j["opts"].get("talk"), brand=brand, src_resolver=_resolve, fps=_out_fps(j, src),
                     progress=lambda pct, msg, k=k: prog(((k - 1) + pct / 100) * 100 / len(picks),
                                                         f"Shorts {k}/{len(picks)}: {msg}"))
            shutil.rmtree(work, ignore_errors=True)
            names.append({"file": out.name, "label": c.get("label") or c.get("desc") or f"ช็อต {k}",
                          "dur": round(P.probe(out)["duration"], 1)})
        save(jid, gshorts={"status": "done", "progress": 100, "files": names,
                           "message": f"ได้ Shorts {len(names)} คลิป"})
    except Exception as e:
        traceback.print_exc()
        save(jid, gshorts={"status": "error", "progress": 0, "message": P.error_text(e)})


# ───────── 💾 จัดการพื้นที่: ไฟล์ต้นฉบับ (คลิปเกม 3GB) กินที่ → ลบเองหรือลบอัตโนมัติ เก็บคลิปที่ทำเสร็จไว้ ─────────
KEEP_FILES = re.compile(r"^(output\.mp4|noreal\.mp4|final\.mp4|final_base\.mp4|nomusic\.mp4|final_nomusic\.mp4|facebook\.mp4|guide\.mp4|short_\d+\.mp4|thumb\.jpg|cover_\d+\.jpg|"
                        r"frame_\d+\.jpg|.*\.(json|srt|csv|txt))$")
STORAGE_CFG = JOBS_DIR / "_assets" / "storage.json"


def _du(p: Path) -> int:
    try:
        return p.stat().st_size if p.is_file() else sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
    except OSError:
        return 0


def _cleanable(d: Path) -> list[Path]:
    """ไฟล์ที่ลบได้โดยคลิปที่ทำเสร็จยังอยู่: ต้นฉบับ, ไฟล์ทำงานชั่วคราว, ไฟล์ส่งออก CapCut"""
    out = []
    for f in d.iterdir() if d.is_dir() else []:
        if f.is_dir() and f.name not in ("own", "scenes", "cut_cc"):  # cut_cc = ไฟล์ที่โปรเจกต์ CapCut ชี้อยู่
            out.append(f)
        elif f.is_file() and not KEEP_FILES.match(f.name) and f.stat().st_size > 2_000_000:
            out.append(f)
    return out


def _storage_cfg() -> dict:
    try:
        return json.loads(STORAGE_CFG.read_text(encoding="utf-8"))
    except Exception:
        return {"auto_days": 0}


def clean_sources(jid: str) -> int:
    d, j = job_dir(jid), jobs.get(jid)
    if not j or j.get("status") in ("queued", "analyzing", "rendering", "working"):
        return 0
    freed = 0
    for f in _cleanable(d):
        freed += _du(f)
        shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
    if freed:
        save(jid, source_deleted=True)
    return freed


def auto_clean() -> int:
    try:  # 🖼 รูปโพสต์เก่ากว่า 7 วัน (ดาวน์โหลดไปใช้แล้ว ไม่ต้องเก็บ)
        old = time.time() - 7 * 86400
        for d in (POST_DIR.iterdir() if POST_DIR.exists() else []):
            if d.is_dir() and d.stat().st_mtime < old:
                shutil.rmtree(d, ignore_errors=True)
        for f in (THUMB_DIR.iterdir() if THUMB_DIR.exists() else []):
            if f.is_file() and f.stat().st_mtime < old:
                f.unlink(missing_ok=True)
    except Exception:
        pass
    days = float(_storage_cfg().get("auto_days") or 0)
    if days <= 0:
        return 0
    cut, freed = time.time() - days * 86400, 0
    for jid, j in list(jobs.items()):
        if j.get("status") in ("done", "error") and float(j.get("created") or time.time()) < cut and not j.get("source_deleted"):
            freed += clean_sources(jid)
    if freed:
        print(f"ล้างไฟล์ต้นฉบับงานเก่ากว่า {days:g} วัน คืนพื้นที่ {freed / 1e9:.1f} GB")
    return freed


def remix_music(jid: str, music: str, vol: float, target: str = "output") -> None:
    """🎵 เปลี่ยน/ลบเพลงประกอบหลังทำคลิปเสร็จ: ใช้ไฟล์แบบไม่มีเพลงที่เก็บไว้ → ใส่เพลงใหม่ (ไม่ต้องตัดต่อใหม่)"""
    d, j = job_dir(jid), jobs[jid]
    out, base = (d / "final.mp4", d / "final_nomusic.mp4") if target == "final" else (d / "output.mp4", d / "nomusic.mp4")
    had = ((j.get("cut") or {}) if target == "final" else (j.get("render_opts") or {})).get("music")
    if not base.exists() and out.exists() and not had:  # คลิปเก่าที่ไม่ได้ใส่เพลง = ไฟล์ไม่มีเพลงอยู่แล้ว
        shutil.copy(out, base)
    if not base.exists():
        raise RuntimeError("คลิปนี้ทำก่อนอัปเดต ยังไม่มีไฟล์แบบไม่มีเพลงเก็บไว้ — กด \"สร้างวิดีโอใหม่\" 1 ครั้ง แล้วเปลี่ยนเพลงได้ตลอด")
    f = asset_path("music", music) if music else None
    if music and not f:
        raise RuntimeError("ไม่พบเพลงนี้")
    if target == "final" and _edl_on(j):  # ✂️ มีของจากหน้าตัดต่อ → เพลงทั้งคลิปแทนเพลงหลายช่วง แล้วทำตามหน้าตัดต่อต่อ
        cut = dict(j.get("cut") or {})
        cut.update(music=music, music_volume=vol)
        e = dict(j.get("edl") or {})
        e["music"] = None
        save(jid, cut=cut, edl=e)
        _finish_final(jid)
        return
    tmp = out.with_name(out.stem + "_remix.mp4")
    if f:
        P.add_music(base, f, vol, tmp)
    else:
        shutil.copy(base, tmp)
    tmp.replace(out)
    if target == "final":
        (d / "final_base.mp4").unlink(missing_ok=True)
        if j.get("overlays"):
            _apply_overlays(jid)
        cut = dict(j.get("cut") or {})
        cut.update(music=music, music_volume=vol)
        save(jid, cut=cut)
    else:
        (d / "output_base.mp4").unlink(missing_ok=True)
        if j.get("overlays") and (j.get("opts") or {}).get("mode") == "story":
            _apply_overlays(jid)
        r = dict(j.get("render_opts") or {})
        r.update(music=music, music_volume=vol)
        save(jid, render_opts=r, music_ver=int(time.time()))


async def music_api(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    body = await req.json()
    target = "final" if body.get("target") == "final" else "output"
    if target == "output" and j["status"] != "done":
        return JSONResponse({"error": "สร้างวิดีโอให้เสร็จก่อน"}, status_code=409)
    try:
        await asyncio.to_thread(remix_music, jid, str(body.get("music") or ""),
                                max(0.0, min(1.0, _num(body.get("music_volume"), 0.25))), target)
    except Exception as e:
        return JSONResponse({"error": P.error_text(e)}, status_code=400)
    cf = ASSETS / "music" / (str(body.get("music") or "") + ".credit.json")
    try:  # ✨ เพลงที่โปรแกรมหาให้ (CC BY ต้องให้เครดิต) → จำไว้แสดงให้ใส่คำอธิบายคลิป
        save(jid, music_credit=json.loads(cf.read_text(encoding="utf-8")).get("credit") if body.get("music") and cf.exists() else None)
    except Exception:
        pass
    return JSONResponse({"ok": True, "job": public(jobs[jid])})


async def musicfind_api(req: Request):
    """✨ หาเพลงประกอบให้คลิปนี้ (ดูอารมณ์จากชื่อเรื่อง/สรุป → เพลงฟรี CC0/CC BY) โหลดมาให้กดฟัง/เลือกใช้"""
    import musicfind as MF
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    plan = j.get("plan") or {}
    title = plan.get("title") or j.get("name") or ""
    summary = plan.get("summary") or " ".join(s.get("narration", "") for s in (plan.get("scenes") or [])[:8])
    try:
        try:
            body = await req.json()
        except Exception:
            body = {}
        r = await asyncio.to_thread(MF.find_music, title, summary, ASSETS / "music", 4, None, bool(body.get("nc")))
    except Exception as e:
        return JSONResponse({"error": P.error_text(e)}, status_code=400)
    if not r["tracks"]:
        return JSONResponse({"error": "ไม่เจอเพลงที่เข้ากับคลิปนี้ ลองกด 🔗 เพลงจาก YouTube หรือ + เพิ่มเพลง"}, status_code=404)
    return JSONResponse(r)


# ───────── 🩺 รายงานส่ง Claude + ทดสอบตัวเอง ─────────
def _env_lines() -> list[str]:
    """ข้อมูลเครื่อง (ไม่มีคีย์/PIN/อีเมล) — ให้ Claude รู้ว่าเครื่องบอสทำอะไรได้บ้าง"""
    import platform
    out = [f"เครื่อง: {platform.system()} {platform.release()} · Python {platform.python_version()}"]
    ver = ""
    try:
        ver = (Path(__file__).parent / ".version").read_text().strip()[:7]
    except Exception:
        try:
            ver = __import__("subprocess").run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                                 cwd=Path(__file__).parent, timeout=5).stdout.strip()
        except Exception:
            pass
    out.append(f"เวอร์ชันโปรแกรม: {ver or 'ไม่ทราบ'}")
    try:
        import smart as SM
        smart = SM.ready()
    except Exception:
        smart = False
    out.append(f"วาดภาพด้วยการ์ดจอ: {'ได้' if imagegen.available() else 'ไม่ได้'} · สมองการ์ดจอ: {'พร้อม' if smart else 'ไม่พร้อม'}"
               f" · เข้ารหัสวิดีโอด้วยการ์ดจอ: {'ได้' if P._has_nvenc() else 'ไม่ได้'}")
    try:
        import gfx3d as GX
        out.append(f"ฉากกราฟิก 3D: {GX.status()}")
    except Exception as e:
        out.append(f"ฉากกราฟิก 3D: ไม่ได้ ({str(e)[-80:]})")
    out.append(f"คีย์ Gemini: {'มี' if ST.vision_ready() else 'ไม่มี'} · คลังภาพฟรี: {imagegen.photo_source()}"
               f" · Ollama: {P.ollama_model() or 'ไม่ได้เปิด/ไม่มีรุ่น'}")
    try:
        import eyes as EY
        out.append(f"👀 ตาสำรองในคอม (ดูภาพแทนตอน Gemini ล่ม): {EY.model() or 'ยังไม่ได้ติดตั้ง'}")
    except Exception:
        pass
    try:
        free = shutil.disk_usage(JOBS_DIR).free / 1e9
        out.append(f"ที่ว่างในดิสก์: {free:.0f} GB")
    except Exception:
        pass
    return out


_LOG_HOT = re.compile(r"ไม่ได้|ผิดพลาด|ล้มเหลว|Error|Exception|Traceback|🦙|🧹|🎯|🔍|🔎|🗣|✨|ยุ่ง|โควตา|ไม่ตอบ|FAILED", re.I)


def _log_lines(j: dict, limit: int = 18) -> list[str]:
    """📝 บรรทัดสำคัญจาก jobs/_log.txt ช่วงเวลาที่งานนี้ทำ (error/ช้า/Gemini ยุ่ง) → แนบในรายงาน ให้ Claude เห็นสาเหตุจริง"""
    f = JOBS_DIR / "_log.txt"
    tl = j.get("timeline") or []
    t0 = float(j.get("created") or (tl[0]["t"] if tl else 0))
    t1 = float(tl[-1]["t"] if tl else j.get("updated") or 0) + 10
    if not f.exists() or not t0 or time.time() - t0 > 3 * 86400:
        return []
    try:
        with open(f, "rb") as fh:
            fh.seek(max(0, f.stat().st_size - 600_000))
            raw = fh.read().decode("utf-8", "replace").splitlines()
    except Exception:
        return []
    day = time.strftime("%Y-%m-%d", time.localtime(t0))
    out = []
    for ln in raw:
        m = re.match(r"(\d\d):(\d\d):(\d\d) (.*)", ln)
        msg = m.group(4) if m else ""
        # บรรทัดจับเวลา (ขึ้นต้น ⏱) + บรรทัด error · ไม่เอาข้อความความคืบหน้าของงาน ("… · ⏱ 1:02")
        if not m or not (msg.startswith("⏱") or _LOG_HOT.search(re.sub(r" · ⏱ .*$", "", msg))):
            continue
        try:
            t = time.mktime(time.strptime(f"{day} {m.group(1)}:{m.group(2)}:{m.group(3)}", "%Y-%m-%d %H:%M:%S"))
        except Exception:
            continue
        if t < t0 - 5 and t + 86400 <= t1:  # ข้ามเที่ยงคืน
            t += 86400
        if t0 - 5 <= t <= t1:
            ln = re.sub(r"https?://\S+", "<ลิงก์>", ln)
            out.append(ln[:180])
    if not out:
        return []
    return [f"บันทึกช่วงทำงานนี้ ({min(len(out), limit)} บรรทัดล่าสุด):"] + ["  " + x for x in out[-limit:]]


def job_report(j: dict) -> str:
    d = job_dir(j["id"])
    lines = ["🩺 รายงานจากโปรแกรมสรุปคลิป (ส่งให้ Claude)",
             f"งาน: {j.get('name', '')} · id {j['id']} · โหมด {(j.get('opts') or {}).get('mode', '-')} · สถานะ {j.get('status')}"]
    if j.get("message"):
        lines.append(f"ข้อความล่าสุด: {str(j['message'])[:200]}")
    tm = timing(j)
    if tm:
        tot = sum(v for _, v in tm)
        lines.append("เวลาแต่ละขั้น: " + " · ".join(f"{k} {int(v // 60)}:{int(v % 60):02d}" for k, v in tm)
                     + f" (รวม {int(tot // 60)}:{int(tot % 60):02d})")
    for name in ("output.mp4", "final.mp4"):
        f = d / name
        if f.exists():
            try:
                pr = P.probe(f)
                lines.append(f"ไฟล์ {name}: ยาว {pr['duration']:.1f} วิ · {pr.get('width')}x{pr.get('height')} · "
                             f"{f.stat().st_size / 1e6:.1f} MB · เสียง {'มี' if pr.get('has_audio') else 'ไม่มี ⚠️'}")
            except Exception as e:
                lines.append(f"ไฟล์ {name}: อ่านไม่ได้ ({str(e)[:80]})")
    sc = (j.get("plan") or {}).get("scenes") or []
    if sc:
        c = lambda k: sum(1 for x in sc if x.get(k))
        lines.append(f"ฉาก: {len(sc)} · วิดีโอจากลิงก์ {c('footage')} · AI วาด {c('ai_painted')} · รูปของบอส {sum(1 for x in sc if x.get('ref_direct') and not x.get('footage'))} "
                     f"· ภาพอนิเมะ {c('series')} · ภาพถ่ายอัตโนมัติ {c('auto_photo')} · ไม่มีภาพ {sum(1 for x in sc if not x.get('img'))}")
    note = (j.get("plan") or {}).get("note") or j.get("warn")
    if note:
        lines.append(f"หมายเหตุ: {str(note)[:600]}")
    if sc and any(x.get("opt_match") for x in sc):
        mw = sorted({k + 1 for k, x in enumerate(sc) if (x.get("opt_match") or {}).get(x.get("img"), 1) < ST.MATCH_WEAK} | {k + 1 for k in ST.weak_scenes(sc)})
        lines.append("🎯 คะแนนภาพตรงบท: " + (f"อาจไม่ตรง ฉาก {', '.join(map(str, mw[:20]))}" if mw else "ผ่านทุกฉาก")
                     + f" (มีคะแนน {sum(1 for x in sc if x.get('opt_match'))}/{len(sc)} ฉาก)")
    if j.get("status") == "error" and j.get("detail"):
        lines.append("รายละเอียดข้อผิดพลาด:\n" + str(j["detail"])[-1500:])
    for name in SUBTASKS:
        v = j.get(name)
        if isinstance(v, dict) and v.get("status") == "error":
            lines.append(f"งานย่อย {STEP_TH.get(name, name)} ผิดพลาด: {str(v.get('message'))[:300]}")
    try:
        import qc as QC
        for q_ in (j.get("qc"), (j.get("cut") or {}).get("qc")):
            if q_:
                lines.append(QC.summary(q_, 12))
    except Exception:
        pass
    lines += _log_lines(j)
    lines += _env_lines()
    txt = "\n".join(lines)
    for secret in (os.environ.get("GEMINI_API_KEY"), os.environ.get("ANTHROPIC_API_KEY"), os.environ.get("TMDB_API_KEY"), os.environ.get("APP_PIN"), os.environ.get("PHONE_TOPIC"), PHONE_KEY):
        if secret and len(secret) > 3:
            txt = txt.replace(secret, "•••")  # กันคีย์/PIN หลุดไปในรายงาน
    return txt


async def aitools_api(req: Request):
    """🧰 GET = สถานะตัวเสริม · POST = โหลดตัวที่ยังไม่มี (เบื้องหลัง)"""
    if req.method == "POST":
        AT.install()
    return JSONResponse(AT.status())


async def report_api(req: Request):
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    return JSONResponse({"text": await asyncio.to_thread(job_report, j)})


SELFTEST_TEXT = ("รู้ไหมว่า ปลาหมึกยักษ์มีหัวใจถึงสามดวง และเลือดของมันเป็นสีฟ้า\n\n"
                 "หัวใจสองดวงสูบเลือดไปที่เหงือก ส่วนอีกดวงส่งเลือดไปทั่วร่างกาย\n\n"
                 "ที่แปลกกว่านั้นคือ เวลามันว่ายน้ำ หัวใจดวงหลักจะหยุดเต้นชั่วคราว\n\n"
                 "นี่อาจเป็นเหตุผลที่ปลาหมึกชอบคลานมากกว่าว่ายน้ำ แล้วคุณเคยรู้เรื่องนี้ไหม")


async def selftest_api(req: Request):
    """🩺 ทดสอบโปรแกรมทั้งระบบ: คลิปสั้น 4 ฉาก (เสียงฟรี ไม่เสียเครดิต Paxa/ElevenLabs) ทำจนเสร็จอัตโนมัติ → ดูเวลาแต่ละขั้น + รายงาน"""
    music = sorted(p.name for p in (ASSETS / "music").glob("*") if p.suffix.lower() in ASSET_EXT["music"]) \
        if (ASSETS / "music").is_dir() else []
    form = {"mode": "story", "text": SELFTEST_TEXT, "provider": "gemini" if ST.vision_ready() else "none",
            "target_seconds": "30", "auto": "1", "image_source": "mixed", "verify": "1", "graphics": "1",
            "voice": P.THAI_VOICES[0]["id"], "rate": "10", "layout": "vertical_crop", "subtitles": "1",
            "music": music[0] if music else "", "music_volume": "0.25", "script_mode": "verbatim"}
    opts = job_opts(form)
    opts["selftest"] = True
    return JSONResponse({"id": new_job("🩺 ทดสอบโปรแกรม", "", None, opts)})


# ───────── 🎵 เพลงจากลิงก์ YouTube: โหลดเสียง → บอสเลือกท่อน → บันทึกเป็นเพลงประกอบ ─────────
YTM: dict[str, dict] = {}
YTM_MAX = 15 * 60


def _ytm_fetch(tok: str, url: str) -> None:
    import yt_dlp
    st = YTM[tok]
    tmp = ASSETS / "_yt"
    tmp.mkdir(parents=True, exist_ok=True)

    def hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                st.update(progress=round(min(95, (d.get("downloaded_bytes") or 0) / total * 95)), message="กำลังโหลดเสียง")
    opts = {"outtmpl": str(tmp / f"{tok}.%(ext)s"), "format": "bestaudio/best", "noplaylist": True,
            "quiet": True, "no_warnings": True, "noprogress": True, "progress_hooks": [hook],
            "retries": 5, "js_runtimes": {"deno": {}, "node": {}}}
    cookies = os.environ.get("YTDLP_COOKIES")
    if cookies and Path(cookies).exists():
        opts["cookiefile"] = cookies
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info.get("_type") == "playlist":
                raise RuntimeError("ลิงก์นี้เป็นเพลย์ลิสต์ — ใช้ลิงก์ของเพลงเดียว")
            if info.get("is_live"):
                raise RuntimeError("ลิงก์นี้เป็นไลฟ์สด")
            if float(info.get("duration") or 0) > YTM_MAX:
                raise RuntimeError("คลิปยาวเกิน 15 นาที — ใช้ลิงก์ของเพลงเดียว")
            st.update(title=str(info.get("title") or "เพลง")[:80], message="กำลังโหลดเสียง")
            ydl.download([url])
        src = next(f for f in tmp.glob(f"{tok}.*") if f.suffix != ".mp3")
        mp3 = tmp / f"{tok}.mp3"  # ฟังตัวอย่างในเบราว์เซอร์ได้ทุกเครื่อง (รวม iPhone)
        P.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "2", "-ar", "44100", "-b:a", "192k", str(mp3)])
        src.unlink(missing_ok=True)
        st.update(status="done", progress=100, duration=round(P.probe(mp3)["duration"], 2), message="พร้อม")
    except Exception as e:
        st.update(status="error", message=P.error_text(e))


async def ytmusic_api(req: Request):
    """POST {url} = เริ่มโหลด · GET ?tok= = สถานะ · GET ?tok=&audio=1 = ไฟล์ฟังตัวอย่าง · POST {tok,start,end,name} = บันทึกท่อน"""
    if req.method == "GET":
        tok = req.query_params.get("tok", "")
        st = YTM.get(tok)
        if not st:
            return JSONResponse({"error": "ไม่พบ"}, status_code=404)
        if req.query_params.get("audio"):
            f = ASSETS / "_yt" / f"{tok}.mp3"
            return FileResponse(f, media_type="audio/mpeg") if f.exists() else JSONResponse({"error": "ยังไม่พร้อม"}, status_code=404)
        return JSONResponse(st)
    body = await req.json()
    if body.get("url"):
        url = _urls(str(body["url"]), 1)
        if not url:
            return JSONResponse({"error": "ลิงก์ไม่ถูกต้อง"}, status_code=400)
        tok = secrets.token_hex(6)
        YTM[tok] = {"status": "working", "progress": 0, "message": "กำลังอ่านลิงก์", "title": ""}
        threading.Thread(target=_ytm_fetch, args=(tok, url[0]), daemon=True).start()
        return JSONResponse({"tok": tok})
    tok = str(body.get("tok") or "")
    st = YTM.get(tok)
    f = ASSETS / "_yt" / f"{tok}.mp3"
    if not st or st.get("status") != "done" or not f.exists():
        return JSONResponse({"error": "ยังโหลดเพลงไม่เสร็จ"}, status_code=409)
    dur = float(st.get("duration") or 0)
    a = max(0.0, min(dur, _num(body.get("start"), 0)))
    b = max(0.0, min(dur, _num(body.get("end"), dur)))
    if b - a < 3:
        return JSONResponse({"error": "ท่อนสั้นเกินไป (อย่างน้อย 3 วินาที)"}, status_code=400)
    name = re.sub(r'[\\/:*?"<>|]+', " ", str(body.get("name") or st.get("title") or "เพลง"))
    name = re.sub(r"\s+", " ", name).strip()[:60] or "เพลง"
    out = ASSETS / "music" / f"{name}.mp3"
    k = 2
    while out.exists():
        out, k = ASSETS / "music" / f"{name} ({k}).mp3", k + 1
    out.parent.mkdir(parents=True, exist_ok=True)
    fo = min(1.5, (b - a) / 4)
    await asyncio.to_thread(P.run, ["ffmpeg", "-y", "-v", "error", "-ss", f"{a:.2f}", "-to", f"{b:.2f}", "-i", str(f),
                                    "-af", f"afade=t=in:st=0:d=0.3,afade=t=out:st={b - a - fo:.2f}:d={fo:.2f}",
                                    "-b:a", "192k", str(out)])
    return JSONResponse({"ok": True, "name": out.name})


async def delete_asset(req: Request):
    """🗑 ลบเพลง/เสียงที่อัปไว้ (คลิปที่ทำเสร็จแล้วไม่กระทบ)"""
    kind, name = req.path_params["kind"], req.path_params["name"]
    if kind not in ("music", "sfx", "logo", "mascot") or "/" in name or "\\" in name or name.startswith("."):
        return JSONResponse({"error": "ลบไม่ได้"}, status_code=400)
    f = ASSETS / kind / name
    if not f.is_file():
        return JSONResponse({"error": "ไม่พบไฟล์"}, status_code=404)
    if kind == "music" and any(_job_busy(j) and (name in _songs_of(j) or name.startswith("✨")) for j in jobs.values()):
        return JSONResponse({"error": "มีคลิปกำลังทำอยู่ ลบได้ตอนทำเสร็จ"}, status_code=409)
    for k in range(6):  # Windows ล็อกไฟล์ไว้ครู่หนึ่งถ้าเพิ่งกดฟัง → รอแล้วลองใหม่
        try:
            f.unlink(missing_ok=True)
            break
        except OSError:
            if k == 5:
                return JSONResponse({"error": "ไฟล์นี้ถูกเปิดอยู่ ลองอีกครั้ง"}, status_code=409)
            await asyncio.sleep(0.5)
    P.free_file(f.with_name(f.name + ".credit.json"))  # ✨ เครดิตของเพลงที่โปรแกรมหาให้
    if kind == "music" and name.startswith("✨"):
        import musicfind as MF
        MF.skipped(ASSETS / "music", add=name)
    return JSONResponse({"ok": True})


def _job_busy(j: dict) -> bool:
    return j.get("status") in ("queued", "analyzing", "rendering") or any((j.get(k) or {}).get("status") == "working" for k in ("cut", "fb", "capcut", "gshorts"))


def _songs_of(j: dict) -> set[str]:
    """เพลงที่คลิปนี้ใช้อยู่"""
    o = j.get("opts") or {}
    s = {d.get("music") for d in (j.get("render_opts"), o.get("render"), o.get("auto_cut"), j.get("cut")) if isinstance(d, dict)}
    s |= {m.get("name") for m in ((j.get("edl") or {}).get("music") or []) if isinstance(m, dict)}
    return {x for x in s if isinstance(x, str) and x and x != "__auto__"}


async def music_use_api(_: Request):
    """เพลงไหนใช้อยู่ในกี่คลิป (ให้เห็นก่อนกดลบ)"""
    n: dict[str, int] = {}
    for j in list(jobs.values()):
        for s in _songs_of(j):
            n[s] = n.get(s, 0) + 1
    return JSONResponse(n)


async def prefs_api(req: Request):
    """ค่าตั้งเล็กๆ ของโปรแกรม: notify (แจ้งเตือนมือถือเมื่องานเสร็จ) · presets (ชุดค่าที่บันทึกไว้)"""
    p = _prefs()
    if not p.get("pace10"):  # ⏸ ครั้งเดียว: +5% ที่ตั้งให้เมื่อเช้า 2 ม.ค. 70 ทำให้เสียงเนือย → กลับเป็น +10% (จังหวะเว้นท้ายประโยคยังอยู่) · บอสเลือกใหม่เองได้ตลอด
        for v in (p.get("last") or {}).values():
            if isinstance(v, dict) and str((v.get("v") or {}).get("rate0")) == "5":
                v["v"]["rate0"] = "10"
        p["pace10"] = True
        PREFS_FILE.parent.mkdir(parents=True, exist_ok=True)
        PREFS_FILE.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    if req.method == "POST":
        body = await req.json()
        if "notify" in body:
            p["notify"] = bool(body["notify"])
        for k in ("depth", "breath"):
            if k in body:
                p[k] = bool(body[k])
        if "preset" in body:  # {"name": ..., "data": {...}} บันทึก · {"name": ..., "data": null} ลบ
            name = str((body["preset"] or {}).get("name") or "").strip()[:40]
            if name:
                pr = p.setdefault("presets", {})
                if (body["preset"] or {}).get("data") is None:
                    pr.pop(name, None)
                else:
                    pr[name] = body["preset"]["data"]
        if isinstance(body.get("last"), dict):  # ค่าที่ใช้ครั้งก่อนของแต่ละแบบ (จำที่คอม ลิงก์มือถือเปลี่ยนก็ยังอยู่)
            for k, v in body["last"].items():
                if k in ("story", "talk", "shots") and isinstance(v, dict) and len(json.dumps(v)) < 6000:
                    p.setdefault("last", {})[k] = v
        if body.get("ui") in ("new", "old"):
            p["ui"] = body["ui"]
        PREFS_FILE.parent.mkdir(parents=True, exist_ok=True)
        PREFS_FILE.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    return JSONResponse({"notify": p.get("notify", True), "depth": p.get("depth", True), "breath": p.get("breath", True), "presets": p.get("presets", {}), "ui": p.get("ui", "new"),
                         "last": {**_last_used(), **(p.get("last") or {})}})


def _short(t: str, n: int = 40) -> str:
    """ชื่องานจากบทบรรทัดแรก: ตัดที่ช่องว่าง ไม่ให้ค้างกลางคำ"""
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= n:
        return t
    k = t.rfind(" ", n // 2, n + 1)
    return t[:k if k > 0 else n].strip()


def _last_used() -> dict:
    """ยังไม่เคยใช้หน้าใหม่ → เอาค่าจากงานล่าสุดที่ทำเสร็จของแต่ละแบบมาตั้งให้"""
    out: dict = {}
    for j in sorted(jobs.values(), key=lambda j: -(j.get("created") or 0)):
        o = j.get("opts") or {}
        k = o.get("mode")
        if k not in ("story", "talk", "shots") or k in out or j.get("status") != "done" or o.get("selftest"):
            continue
        r = j.get("render_opts") or o.get("render") or {}
        v = {"voice0": r.get("voice"), "rate0": str(r.get("rate")) if r.get("rate") in (-10, 0, 5, 10, 20) else None,
             "music0": r.get("music"), "mascot0": r.get("mascot"), "channel0": r.get("channel"), "gstyle0": r.get("gfx_style"),
             "logo0": r.get("logo"), "shVoice": o.get("voice") if k == "shots" else None}
        out[k] = {"v": {a: b for a, b in v.items() if b is not None}, "c": {}, "r": {}}
        if k != "shots":
            out[k]["c"] = {"cover0": bool(r.get("cover", True))}
        if k == "story" and o.get("image_source"):
            out[k]["r"]["image_source"] = o["image_source"]
    return out


async def storage_api(req: Request):
    if req.method == "POST":
        body = await req.json()
        act = body.get("action")
        if act == "settings":
            cfg = _storage_cfg()
            cfg["auto_days"] = max(0, min(365, int(_num(body.get("auto_days"), 0))))
            STORAGE_CFG.parent.mkdir(parents=True, exist_ok=True)
            STORAGE_CFG.write_text(json.dumps(cfg), encoding="utf-8")
            freed = await asyncio.to_thread(auto_clean)
            return JSONResponse({"ok": True, "freed": freed})
        if act == "clean":
            ids = [i for i in body.get("ids") or [] if i in jobs]
            freed = 0
            for i in ids:
                freed += await asyncio.to_thread(clean_sources, i)
            return JSONResponse({"ok": True, "freed": freed})
        return JSONResponse({"error": "ไม่รู้จักคำสั่ง"}, status_code=400)

    def scan():
        rows = []
        for jid, j in list(jobs.items()):
            d = job_dir(jid)
            if not d.is_dir():
                continue
            total = _du(d)
            rows.append({"id": jid, "name": j.get("name") or jid, "created": j.get("created"), "status": j.get("status"),
                         "total": total, "cleanable": sum(_du(f) for f in _cleanable(d)),
                         "source_deleted": bool(j.get("source_deleted"))})
        rows.sort(key=lambda r: -r["total"])
        du = shutil.disk_usage(JOBS_DIR)
        return {"jobs": rows, "free": du.free, "disk": du.total, "auto_days": _storage_cfg().get("auto_days", 0)}
    return JSONResponse(await asyncio.to_thread(scan))


async def game_shorts_export(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if j["status"] != "done" or (j.get("opts") or {}).get("mode") != "game":
        return JSONResponse({"error": "ใช้ได้กับงานเกมที่ทำเสร็จแล้ว"}, status_code=409)
    if j.get("source_deleted"):
        return JSONResponse({"error": "ไฟล์ต้นฉบับของงานนี้ถูกลบไปแล้ว (จัดการพื้นที่) — ทำใหม่ไม่ได้ ต้องอัปคลิปใหม่"}, status_code=409)
    if (j.get("gshorts") or {}).get("status") == "working":
        return JSONResponse({"ok": True})
    try:
        body = await req.json()
    except Exception:
        body = {}
    save(jid, gshorts={"status": "working", "progress": 0, "message": "รอคิว"})
    executor.submit(do_game_shorts, jid, int(max(1, min(5, _num(body.get("n"), 3)))))
    return JSONResponse({"ok": True})


async def autoshorts_export(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if j["status"] != "done" or (j.get("opts") or {}).get("mode") != "shots":
        return JSONResponse({"error": "ใช้ได้กับช็อตลิสต์ (โหมดคลิปยาว) ที่ทำเสร็จแล้ว"}, status_code=409)
    if (j.get("scut") or {}).get("status") == "working":
        return JSONResponse({"ok": True})
    try:
        body = await req.json()
    except Exception:
        body = {}
    o = {"n": int(max(1, min(5, _num(body.get("n"), 3)))), "music": str(body.get("music") or "")}
    save(jid, scut={"status": "working", "progress": 0, "message": "รอคิว"})
    executor.submit(do_autoshorts, jid, o)
    return JSONResponse({"ok": True})


async def autocut_export(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if j["status"] != "done" or (j.get("opts") or {}).get("mode") != "shots":
        return JSONResponse({"error": "ใช้ได้กับช็อตลิสต์ (โหมดคลิปยาว) ที่ทำเสร็จแล้ว"}, status_code=409)
    if (j.get("cut") or {}).get("status") == "working":
        return JSONResponse({"ok": True})
    try:
        body = await req.json()
    except Exception:
        body = {}
    if body.get("check_only"):  # 🖼 หาภาพ+ตรวจอย่างเดียว ยังไม่ตัด (คลิปที่ตัดไว้แล้วอยู่เหมือนเดิม)
        o = {"fill": body.get("fill") if body.get("fill") in ("photos", "mixed", "web") else "reuse", "check_only": True,
             "fresh": _bool(body.get("fresh"), False)}
        save(jid, cut_was=j.get("cut") if (j.get("cut") or {}).get("status") == "done" else None)
        save(jid, cut={"status": "working", "progress": 0, "message": "รอคิว"}, cancel=False)
        executor.submit(do_autocut, jid, o)
        return JSONResponse({"ok": True})
    o = {"fill": body.get("fill") if body.get("fill") in ("photos", "mixed", "web") else "reuse",
         "subtitles": _bool(body.get("subtitles"), True), "sfx": _bool(body.get("sfx"), True),
         "music": str(body.get("music") or ""), "music_volume": max(0.0, min(1.0, _num(body.get("music_volume"), 0.2))),
         "motion": _bool(body.get("motion"), True), "endscreen": _bool(body.get("endscreen"), False), "fresh": _bool(body.get("fresh"), False), "live": "force" if body.get("live") == "force" else _bool(body.get("live"), False),
         "gfx_style": str(body.get("gfx_style") or "neon") if str(body.get("gfx_style") or "neon") in G2.STYLES else "neon"}
    was = (j.get("cut_opts") or {}).get("boss")  # 🐷 มาสคอตช่วงความเห็น: งานเก่าก่อนมีฟีเจอร์นี้ไม่เติมให้เอง · แก้จากหน้าตัดต่อ = ตามที่เลือกไว้
    o["boss"] = bool(was) if body.get("from_editor") else _bool(body.get("boss"), was if was is not None else float(j.get("created") or 0) > OPN.SINCE)
    if body.get("from_editor"):
        o["_editor"] = True
        if isinstance(body.get("live_edit"), dict) and (j.get("live") or {}).get("items"):
            o["live_edit"] = {str(k): v for k, v in body["live_edit"].items() if isinstance(v, dict)}
    if body.get("from_editor"):  # ✂️ หน้าตัดต่อ: ใช้ภาพเดิม (ไม่หาใหม่) แต่ไม่เปลี่ยนค่าตั้งตัดต่อที่บอสเลือกไว้
        save(jid, cut={"status": "working", "progress": 0, "message": "รอคิว"}, cancel=False)
    else:
        save(jid, cut={"status": "working", "progress": 0, "message": "รอคิว"}, cut_opts=o, cancel=False)
    executor.submit(do_autocut, jid, o)
    return JSONResponse({"ok": True})


def _save_auto(jid: str, auto: dict, fresh: bool) -> None:
    """🤖 จดว่าแต่ละช็อตได้ภาพอะไรจากโปรแกรม (กระดานช็อตโชว์ภาพจริง → บอสเปลี่ยน/จัดตำแหน่งได้) + ลบภาพ auto ที่ไม่ได้ใช้แล้ว"""
    import autocut as AC
    d = job_dir(jid)
    sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
    for i, x in enumerate(sh):
        if fresh or i in auto:
            x.pop("auto", None)
            x.pop("auto_alts", None)
            x.pop("srs", None)
            x.pop("hold", None)
    for i, info in auto.items():
        if not 0 <= int(i) < len(sh):
            continue
        if info.get("hold"):  # 🖼 ภาพแทนตอนภาพค้างนาน (ช็อตที่มีรูปของบอสก็จำ)
            sh[int(i)]["hold"] = info["hold"]
        elif not sh[int(i)].get("own"):
            sh[int(i)]["auto"], sh[int(i)]["auto_alts"] = info["img"], info.get("alts") or []
            if info.get("srs"):
                sh[int(i)]["srs"] = 1
    (d / "shots.json").write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
    used = {n for x in sh for n in [x.get("auto"), x.get("own"), x.get("hold"), *(x.get("auto_alts") or [])] if n}
    for f in (d / "own").glob(AC.AUTO + "*"):
        if f.name not in used and f.with_suffix(".mp4").name not in used:
            f.unlink(missing_ok=True)
    save(jid, shots=_shots_public(sh))


CAM_CHOICES = ("zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "still", "punch")


def _set_look(jid: str, idxs: list[int], focus, cam, tr=None, trd=None, a_off=None, split=None, gfx=None) -> list[dict]:
    """✋ จัดตำแหน่งภาพ (จุดที่อยู่กลางเฟรม) + แบบกล้อง ของช็อต · None = ให้โปรแกรมเลือกเอง
    🎞 tr/trd = ทรานซิชันเข้าช็อตนี้ (แบบ/ความยาว) · "" = กลับเป็นค่าเดิม (Dissolve)"""
    import story as ST
    d = job_dir(jid)
    sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
    if idxs == [-1]:  # ใช้ทุกรอยต่อ
        idxs = [i for i, x in enumerate(sh) if not x.get("head")]
    for idx in idxs:
        if not (0 <= idx < len(sh)) or sh[idx].get("head"):
            continue
        if tr is not None:
            if tr in ST.XF_TYPES and tr != "fade":
                sh[idx]["tr"] = tr
            else:
                sh[idx].pop("tr", None)
        if trd is not None:
            try:
                v = min(ST.XF_SPEEDS, key=lambda s_: abs(s_ - float(trd)))
            except (TypeError, ValueError):
                v = ST.XF
            if abs(v - ST.XF) > 0.01:
                sh[idx]["trd"] = v
            else:
                sh[idx].pop("trd", None)
        if focus is not None:
            if focus == "auto":
                sh[idx].pop("focus", None)
            else:
                sh[idx]["focus"] = [round(min(1.0, max(0.0, float(v))), 3) for v in focus][:2]
        if cam is not None:
            if cam in CAM_CHOICES:
                sh[idx]["cam"] = cam
            else:
                sh[idx].pop("cam", None)
        if a_off is not None:  # ✂️ ยืด/หดฉาก: เลื่อนจุดเปลี่ยนภาพเข้าฉากนี้ (−2..+2 วิ)
            v = round(max(-2.0, min(2.0, float(a_off))), 2)
            if abs(v) >= 0.05:
                sh[idx]["a_off"] = v
            else:
                sh[idx].pop("a_off", None)
        if gfx is not None:  # 🎬 ฉากกราฟิก 3D · {} = เลิกใช้ กลับเป็นภาพเดิม
            import gfx3d as GX
            g = GX.clean(gfx)
            if g:
                sh[idx]["gfx"] = g
            elif isinstance(gfx, dict) and gfx.get("kind") == "map":
                raise ValueError("หาสถานที่บนแผนที่ไม่เจอ ลองพิมพ์ชื่ออังกฤษแบบใน Wikipedia เช่น London")
            else:
                sh[idx].pop("gfx", None)
        if split is not None:  # ✂️ แบ่งภาพ: {"at": วินาที, "img": ภาพครึ่งหลัง} · {} = เลิกแบ่ง
            if isinstance(split, dict) and split.get("img") and (d / "own" / Path(str(split["img"])).name).is_file():
                sh[idx]["split"] = {"at": round(float(split.get("at") or 0), 2), "img": Path(str(split["img"])).name}
            else:
                sh[idx].pop("split", None)
    (d / "shots.json").write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
    pub = _shots_public(sh)
    save(jid, shots=pub)
    return pub


async def shot_look(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    try:
        body = await req.json()
        idxs = [-1] if body.get("all") else [int(req.path_params["idx"])] + [int(k) for k in (body.get("also") or [])][:200]
        focus = body.get("focus")
        if focus is not None and focus != "auto" and (not isinstance(focus, list) or len(focus) != 2):
            return JSONResponse({"error": "ตำแหน่งไม่ถูกต้อง"}, status_code=400)
        return JSONResponse({"shots": await asyncio.to_thread(_set_look, jid, idxs, focus, body.get("cam"), body.get("tr"), body.get("trd"),
                                                              body.get("a_off"), body.get("split"), body.get("gfx"))})
    except (TypeError, ValueError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)


# ───────── ✂️ หน้าตัดต่อแบบ CapCut: ลบช่วง / ความดังเสียงพากย์ / เพลงหลายช่วง (ทำบนคลิปที่ตัดเสร็จ ไม่ต้องตัดฉากใหม่) ─────────
def _edl_clean(e) -> dict:
    """cuts = [[a,b]] เวลาบนคลิปที่ตัดจากโปรแกรม · vol = [[a,b,เท่า]] / music = [{name,at,dur,off,vol,fin,fout,duck}] เวลาบนคลิปหลังตัด
    music = None → ใช้เพลงทั้งคลิปแบบเดิม (เลือกในหน้าตัดต่อคลิปยาว)"""
    e = e if isinstance(e, dict) else {}

    def num(v, d=0.0):
        try:
            return float(v)
        except (TypeError, ValueError):
            return d
    cuts = []
    for c in (e.get("cuts") or [])[:300]:
        try:
            a, b = sorted([max(0.0, num(c[0])), max(0.0, num(c[1]))])
        except (TypeError, IndexError):
            continue
        if b - a >= 0.05:
            cuts.append([round(a, 3), round(b, 3)])
    cuts.sort()
    merged: list = []
    for a, b in cuts:
        if merged and a <= merged[-1][1] + 0.02:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    vol = []
    for v in (e.get("vol") or [])[:200]:
        try:
            a, b = sorted([max(0.0, num(v[0])), max(0.0, num(v[1]))])
            g = max(0.0, min(2.0, num(v[2], 1.0)))
        except (TypeError, IndexError):
            continue
        if b - a >= 0.05 and abs(g - 1.0) > 0.01:
            vol.append([round(a, 3), round(b, 3), round(g, 2)])
    music = None
    if isinstance(e.get("music"), list):
        music = []
        for m in e["music"][:20]:
            if not isinstance(m, dict) or not asset_path("music", str(m.get("name") or "")):
                continue
            music.append({"name": str(m["name"]), "at": round(max(0.0, num(m.get("at"))), 2),
                          "dur": round(max(0.5, num(m.get("dur"), 30.0)), 2), "off": round(max(0.0, num(m.get("off"))), 2),
                          "vol": round(max(0.0, min(1.0, num(m.get("vol"), 0.2))), 2),
                          "fin": round(max(0.0, min(10.0, num(m.get("fin"), 1.0))), 1),
                          "fout": round(max(0.0, min(10.0, num(m.get("fout"), 2.0))), 1), "duck": m.get("duck") is not False,
                          **({"mood": str(m["mood"])[:14]} if m.get("mood") else {}), **({"auto": True} if m.get("auto") else {})})
        music.sort(key=lambda m: m["at"])
    rep = []  # 🗣 พากย์ประโยคใหม่แทนท่อนเดิม: [{a,b,file}] เวลาบนคลิปที่ตัดจากโปรแกรม (= เวลาบนไฟล์เสียงพากย์)
    for r in (e.get("rep") or [])[:60]:
        try:
            a, b, f = max(0.0, num(r.get("a"))), num(r.get("b")), str(r.get("file") or "")
        except AttributeError:
            continue
        if b - a >= 0.2 and re.fullmatch(r"rep_[0-9a-f]{12}\.(wav|mp3|m4a)", f):
            rep.append({"a": round(a, 3), "b": round(b, 3), "file": f})
    rep.sort(key=lambda r: r["a"])
    return {"cuts": merged, "vol": sorted(vol), "music": music, "rep": rep}


def _edl_on(j: dict) -> bool:
    e = _edl_clean(j.get("edl"))
    return bool(e["cuts"] or e["vol"] or e["rep"] or e["music"] is not None or _edl_clean(j.get("edl_applied"))["cuts"]
                or _edl_clean(j.get("edl_applied"))["rep"])


def _cut_map(cuts: list, t: float) -> float:
    """เวลาบนคลิปเดิม → เวลาหลังลบช่วง (อยู่ในช่วงที่ลบ = จุดต่อ)"""
    out = t
    for a, b in cuts:
        if t >= b:
            out -= b - a
        elif t > a:
            out -= t - a
    return max(0.0, out)


def _cut_unmap(cuts: list, t: float) -> float:
    """เวลาหลังลบช่วง → เวลาบนคลิปเดิม"""
    for a, b in cuts:
        if a <= t + 1e-6:
            t += b - a
        else:
            break
    return t


def _edl_remap(items: list, old: list, new: list, tk: str, dk: str | None = None, ek: str | None = None) -> list:
    """ลบ/คืนช่วงแล้ว ของที่วางตามเวลาบนคลิป (ตัวหนังสือ เพลง ความดัง) เลื่อนตาม · อยู่ในช่วงที่ลบทั้งชิ้น = ลบทิ้ง"""
    out = []
    for it in items:
        it = list(it) if isinstance(it, list) else dict(it)
        t0 = float(it[tk])
        t1 = t0 + float(it[dk]) if dk is not None else float(it[ek])
        n0, n1 = _cut_map(new, _cut_unmap(old, t0)), _cut_map(new, _cut_unmap(old, t1))
        if n1 - n0 < 0.1 and t1 - t0 >= 0.1:
            continue
        it[tk] = round(n0, 2)
        if dk is not None:
            it[dk] = round(max(0.5, n1 - n0), 2)
        else:
            it[ek] = round(n1, 2)
        out.append(it)
    return out


def _finish_final(jid: str, fresh: bool = False) -> None:
    """คลิปยาว: final_nomusic.mp4 (จากการตัดฉาก) → ลบช่วง/ปรับเสียงพากย์ → เพลง (หลายช่วง หรือทั้งคลิป) → ตัวหนังสือ/สติกเกอร์ → final.mp4
    fresh = เพิ่งตัดฉากใหม่ (ไฟล์คลิปที่ลบช่วงไว้ใช้ไม่ได้แล้ว)"""
    import overlays as OV
    d, j = job_dir(jid), jobs[jid]
    base = d / "final_nomusic.mp4"
    if not base.exists():
        if (d / "final.mp4").exists() and not (j.get("cut") or {}).get("music"):
            shutil.copy(d / "final.mp4", base)
        else:
            raise RuntimeError("คลิปนี้ตัดก่อนอัปเดต — กด \"ตัดต่อ\" ใหม่ 1 ครั้ง แล้วแก้ในหน้าตัดต่อได้ตลอด")
    e, old = _edl_clean(j.get("edl")), _edl_clean(j.get("edl_applied"))
    bdur = float(P.probe(base)["duration"])
    e["cuts"] = [[a, min(b, bdur - 0.5)] for a, b in e["cuts"] if a < bdur - 0.6]
    if e["cuts"] != old["cuts"]:  # ช่วงที่ลบเปลี่ยน → ของที่วางตามเวลาหลังตัดเลื่อนตาม
        e["vol"] = _edl_remap(e["vol"], old["cuts"], e["cuts"], 0, ek=1)
        if e["music"]:
            e["music"] = _edl_remap(e["music"], old["cuts"], e["cuts"], "at", "dur")
        ov = _edl_remap(j.get("overlays") or [], old["cuts"], e["cuts"], "t", "d")
        save(jid, overlays=OV.clean(ov))
    t0 = time.time()
    if e["cuts"] or e["vol"] or e["rep"]:
        ed = d / "final_edit.mp4"
        sig = json.dumps([e["cuts"], e["vol"], e["rep"], base.stat().st_size, int(base.stat().st_mtime)])
        if fresh or j.get("edl_sig") != sig or not ed.exists():
            import autocut as AC
            voice = d / j["source"] if j.get("source") else None
            mono = bool(voice and voice.exists() and AC._channels(voice) == 1)
            if e["rep"]:  # 🗣 เอาเสียงประโยคใหม่ไปแทนท่อนเดิมในเสียงพากย์ก่อน แล้วค่อยตัด/ปรับความดัง
                if not (voice and voice.exists() and (d / "final_sfx.m4a").exists()):
                    raise RuntimeError("คลิปนี้ตัดก่อนมีเสียงแยก — กด \"ตัดต่อ\" ใหม่ 1 ครั้ง แล้วค่อยพากย์ประโยคใหม่")
                vr = d / "voice_rep.wav"
                P.voice_replace(voice, [dict(r, path=d / "rep" / r["file"]) for r in e["rep"]], vr, mono)
                voice, mono = vr, False
            tmp = d / "final_edit.part.mp4"
            P.edit_cut(base, e["cuts"], e["vol"], tmp, voice, d / "final_sfx.m4a", mono=mono, stems=bool(e["rep"]))
            tmp.replace(ed)
            save(jid, edl_sig=sig)
    else:
        ed = base
    t1 = time.time()
    tmp = d / "final.edl.mp4"
    cut = j.get("cut") or {}
    if e["music"] is not None:
        clips = [dict(m, path=asset_path("music", m["name"])) for m in e["music"]]
        P.add_music_clips(ed, clips, tmp, under=j["opts"].get("mode") == "shots" and float(j.get("created") or 0) > 1798329600,
                          dips=[(_cut_map(e["cuts"], float(x.get("start") or 0)), _cut_map(e["cuts"], float(x.get("end") or 0))) for x in j.get("shots") or [] if x.get("live")])  # 🎼 คลิปยาวที่ทำหลังอัปเดตนี้: เพลงได้ยินชัดใต้เสียงพากย์ (งานเก่าดังเท่าเดิม)
    elif cut.get("music") and asset_path("music", cut["music"]):
        P.add_music(ed, asset_path("music", cut["music"]), float(cut.get("music_volume") or 0.2), tmp)
    else:
        shutil.copy(ed, tmp)
    tmp.replace(d / "final.mp4")
    (d / "final_base.mp4").unlink(missing_ok=True)
    save(jid, edl=e, edl_applied=e, cut={**(jobs[jid].get("cut") or {}), "duration": round(float(P.probe(d / "final.mp4")["duration"]), 2)})
    if e["music"] is not None:  # เครดิตเพลงฟรีทุกเพลงที่ใช้จริง (ก๊อปไปใส่คำอธิบาย)
        import soundscape as SS
        save(jid, music_credit=SS.credits(e["music"], ASSETS / "music") or None)
    if jobs[jid].get("overlays"):
        _apply_overlays(jid)
    print(f"⏱ ✂️ หน้าตัดต่อ: ตัดช่วง/เสียง {t1 - t0:.1f} วิ · เพลง+ของที่เพิ่ม {time.time() - t1:.1f} วิ")


def do_edl(jid: str) -> None:
    t0 = time.time()
    try:
        save(jid, edlw={"status": "working", "message": "กำลังทำ (ตัดช่วง/เสียง/เพลง)"})
        _finish_final(jid)
        save(jid, edlw={"status": "done", "message": f"เสร็จ ({time.time() - t0:.0f} วิ)", "v": int(time.time())})
    except Exception as e:
        traceback.print_exc()
        save(jid, edlw={"status": "error", "message": P.error_text(e)})


async def gfx_preview_api(req: Request):
    """🎬 ภาพตัวอย่างฉากกราฟิก (ก่อนทำวิดีโอ) · ~3-6 วิ"""
    import gfx3d as GX
    body = await req.json()
    bg = None  # ภาพของฉากนั้นเป็นพื้น (แบบภาพ + ตัวเลขทับ)
    jid_ = str(body.get("job") or "")

    def _find(nm):
        nm = str(nm or "")
        if jid_ not in jobs or not re.fullmatch(SCENE_FILE, nm):
            return None
        d_ = job_dir(jid_)
        for c_ in (d_ / "scenes" / nm, _work(d_, "work_cut") / "scenes" / nm):
            c_ = c_.with_suffix(".png") if c_.suffix == ".mp4" else c_
            if c_.is_file() and c_.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                return c_
        return None
    bg = _find(body.get("img"))
    bg2 = next((p_ for p_ in map(_find, body.get("img2") or []) if p_ and p_ != bg), None)  # ภาพที่ 2 (การ์ดภาพ/แบ่งจอ)
    g = body.get("gfx") or {}
    if g.get("kind") in GX.NEED_BG2 and not bg2:
        return JSONResponse({"error": "แบบนี้ต้องมีภาพ 2 ภาพ — ฉากนี้/ฉากข้างๆ ยังไม่มีภาพ"}, status_code=400)
    if g.get("kind") == "callout" and not g.get("pt"):
        pt = await asyncio.to_thread(GX.locate, bg, str(g.get("name") or ""))
        if not pt:
            return JSONResponse({"error": f"AI หา “{g.get('name') or ''}” ในภาพของฉากนี้ไม่เจอ (ต้องมีคีย์ Gemini) — ลองพิมพ์ชื่อให้ตรงกับที่เห็นในภาพ"}, status_code=400)
        g = {**g, "pt": pt}
    try:
        img = await asyncio.to_thread(GX.preview, g, float(body.get("dur") or 6), bool(body.get("portrait")), bg, bg2)
    except Exception as e:
        return JSONResponse({"error": P.error_text(e)}, status_code=400)
    return Response(img, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


async def edl_api(req: Request):
    """GET = ของจากหน้าตัดต่อ · POST {edl, overlays?, apply} = บันทึก (+ ทำวิดีโอ)"""
    import overlays as OV
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if req.method == "GET":
        return JSONResponse({"edl": _edl_clean(j.get("edl")), "applied": _edl_clean(j.get("edl_applied"))})
    if (j.get("opts") or {}).get("mode") == "story":
        return JSONResponse({"error": "ตัดช่วง/เพลงหลายช่วงยังใช้ได้เฉพาะคลิปยาว"}, status_code=400)
    if (j.get("cut") or {}).get("status") != "done":
        return JSONResponse({"error": "ตัดต่อคลิปยาวให้เสร็จก่อน"}, status_code=409)
    if (j.get("edlw") or {}).get("status") == "working" or (j.get("ovl") or {}).get("status") == "working":
        return JSONResponse({"error": "กำลังทำอยู่ รอสักครู่"}, status_code=409)
    body = await req.json()
    e = _edl_clean(body.get("edl"))
    upd = {"edl": e}
    if isinstance(body.get("overlays"), list):
        upd["overlays"] = OV.clean(body["overlays"])
    save(jid, **upd)
    if body.get("apply"):
        save(jid, edlw={"status": "working", "message": "รอคิว"})
        executor.submit(do_edl, jid)
    return JSONResponse({"edl": e, "job": public(jobs[jid])})


async def revoice_api(req: Request):
    """🗣 คลิปยาว: พากย์ประโยคเดียวใหม่ (POST json {a,b,text,voice}) หรืออัปไฟล์เสียงเอง (POST form file,a,b)
    → ไฟล์ใน rep/ ให้หน้าตัดต่อฟังก่อน แล้วค่อยใส่ใน edl.rep · เพดาน 90 วิ"""
    import hashlib
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    d = job_dir(jid)
    rd = d / "rep"
    rd.mkdir(exist_ok=True)
    ct = req.headers.get("content-type", "")
    if ct.startswith("multipart/"):
        form = await req.form()
        up = form.get("file")
        if not up or not getattr(up, "filename", ""):
            return JSONResponse({"error": "เลือกไฟล์เสียงก่อน"}, status_code=400)
        ext = Path(up.filename).suffix.lower()
        if ext not in (".wav", ".mp3", ".m4a"):
            return JSONResponse({"error": "ใช้ไฟล์ mp3 / wav / m4a"}, status_code=400)
        data = await up.read()
        if len(data) > 30 * 1024 * 1024:
            return JSONResponse({"error": "ไฟล์ใหญ่เกิน 30 MB (ประโยคเดียวไม่ควรเกิน 1 นาที)"}, status_code=400)
        name = f"rep_{hashlib.sha1(data).hexdigest()[:12]}{ext}"
        (rd / name).write_bytes(data)
    else:
        body = await req.json()
        text = str(body.get("text") or "").strip()[:500]
        voice = str(body.get("voice") or "").strip()
        if not text or not voice:
            return JSONResponse({"error": "ไม่มีประโยค/เสียง"}, status_code=400)
        name = f"rep_{hashlib.sha1(f'{text}|{voice}'.encode()).hexdigest()[:12]}.wav"
        if not (rd / name).exists():
            import concurrent.futures as cf
            def _tts():
                wd = rd / f"tmp_{name[:-4]}"
                wd.mkdir(exist_ok=True)
                try:
                    out = P.tts_all([text], wd, voice, 0, "", lambda *a: None, total=100)[0]
                    if not out or not Path(out).exists():
                        raise RuntimeError("สร้างเสียงไม่ได้")
                    if P.LAST_TTS_USED and P.LAST_TTS_USED[0] != voice:
                        raise RuntimeError(f"เสียง {voice} ใช้ไม่ได้ตอนนี้ (ได้เสียงสำรองมาแทน — ไม่ใช้)")
                    if BR.on(jid, voice):
                        out = BR.clean_all([out])[0]
                    P.run(["ffmpeg", "-y", "-hide_banner", "-i", str(out), "-ar", "44100", str(rd / name)], timeout=60)
                finally:
                    shutil.rmtree(wd, ignore_errors=True)
            try:
                await asyncio.wait_for(asyncio.to_thread(_tts), timeout=90)
            except asyncio.TimeoutError:
                return JSONResponse({"error": "สร้างเสียงนานเกิน 90 วิ — ลองใหม่อีกครั้ง"}, status_code=504)
            except Exception as e:
                return JSONResponse({"error": str(e)[-200:]}, status_code=500)
    try:
        dur = round(float(P.probe(rd / name)["duration"]), 2)
    except Exception:
        dur = 0.0
    return JSONResponse({"file": name, "dur": dur, "url": f"/api/jobs/{jid}/rep/{name}"})


async def rep_file_api(req: Request):
    jid, name = req.path_params["jid"], req.path_params["name"]
    j, err = _get(jid)
    if err:
        return err
    f = job_dir(jid) / "rep" / name
    if not re.fullmatch(r"rep_[0-9a-f]{12}\.(wav|mp3|m4a)", name) or not f.is_file():
        return JSONResponse({"error": "ไม่พบไฟล์"}, status_code=404)
    return FileResponse(f)


def _apply_overlays(jid: str) -> None:
    """✨ ใส่ตัวหนังสือ/สติกเกอร์/เสียงที่บอสเลือกลงคลิปยาว (ทำจาก final_base.mp4 ทุกครั้ง แก้/ลบได้)"""
    import overlays as OV
    d, j = job_dir(jid), jobs[jid]
    story = (j.get("opts") or {}).get("mode") == "story"
    out, base = (d / "output.mp4", d / "output_base.mp4") if story else (d / "final.mp4", d / "final_base.mp4")
    if not out.exists() and not base.exists():
        raise RuntimeError("ยังไม่มีคลิปที่ตัดเสร็จ")
    if not base.exists():
        shutil.copy(out, base)
    tmp = d / "final.ovl.mp4"
    OV.apply(base, j.get("overlays") or [], tmp, _work(d, "work_ovl"))
    tmp.replace(out)
    shutil.rmtree(_work(d, "work_ovl"), ignore_errors=True)


def do_overlays(jid: str) -> None:
    import time as _t
    t0 = _t.time()
    try:
        save(jid, ovl={"status": "working", "message": "กำลังใส่ลงคลิป"})
        _apply_overlays(jid)
        save(jid, ovl={"status": "done", "message": f"ใส่แล้ว ({_t.time() - t0:.0f} วิ)", "v": int(_t.time())})
    except Exception as e:
        traceback.print_exc()
        save(jid, ovl={"status": "error", "message": P.error_text(e)})


async def overlays_api(req: Request):
    """GET = รายการของที่ใส่เพิ่ม · POST {items, apply} = บันทึก (+ ใส่ลงคลิป)"""
    import mograph as MG
    import overlays as OV
    import soundscape as SS
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if req.method == "GET":
        return JSONResponse({"items": j.get("overlays") or [], "emoji": OV.EMOJI, "fx": G2.FX_NAMES, "credit": OV.CREDIT,
                             "motion": MG.STYLES, "scene": [[x[0], x[1], "file:" + SS.SND_PRE + x[1].replace("/", "-") + ".m4a"] for x in SS.SOUNDS],
                             "amb": {"amb:" + k: SS.label("amb:" + k) for k in G2.AMB}})
    story = (j.get("opts") or {}).get("mode") == "story"
    if (j.get("status") != "done") if story else ((j.get("cut") or {}).get("status") != "done"):
        return JSONResponse({"error": "ทำคลิปให้เสร็จก่อน" if story else "ตัดต่อคลิปยาวให้เสร็จก่อน"}, status_code=409)
    if (j.get("ovl") or {}).get("status") == "working":
        return JSONResponse({"error": "กำลังใส่ลงคลิปอยู่ รอสักครู่"}, status_code=409)
    body = await req.json()
    items = OV.clean(body.get("items") or [])
    save(jid, overlays=items)
    if body.get("apply"):
        save(jid, ovl={"status": "working", "message": "รอคิว"})
        executor.submit(do_overlays, jid)
    return JSONResponse({"items": items})


async def shots_back_api(req: Request):
    """↶ ย้อนกลับในหน้าตัดต่อ: คืนภาพ/ตำแหน่ง/รอยต่อของช็อตเป็นค่าก่อนหน้า (ค่ามาจากช็อตลิสต์เดิมของงานนี้)"""
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if (j.get("cut") or {}).get("status") == "working":
        return JSONResponse({"error": "กำลังทำวิดีโออยู่ รอสักครู่"}, status_code=409)
    items = (await req.json()).get("items") or {}
    d = job_dir(jid)
    f = d / "shots.json"
    sh = json.loads(f.read_text(encoding="utf-8"))
    ok = lambda n: isinstance(n, str) and Path(n).name == n and (d / "own" / n).is_file()
    for i, x in items.items():
        i = int(i)
        if not 0 <= i < len(sh) or not isinstance(x, dict):
            continue
        for k in ("own", "auto", "auto_alts", "focus", "cam", "tr", "trd", "a_off", "split", "hold", "gfx", "pin"):
            v = x.get(k)
            if k in ("own", "auto", "hold") and v and not ok(v):
                continue
            if k == "auto_alts":
                v = [n for n in v or [] if ok(n)]
            if v in ("", None, []):
                sh[i].pop(k, None)
            else:
                sh[i][k] = v
    f.write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
    save(jid, shots=_shots_public(sh))
    return JSONResponse({"shots": jobs[jid]["shots"]})


async def imgchk_api(req: Request):
    """🖼 ผลตรวจภาพ: POST {i} = ใช้ภาพเดิมช็อตนี้ (ไม่เตือนอีก) · {all:true} = ผ่านทั้งหมด"""
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    body = await req.json()
    ck = dict(j.get("imgchk") or {})
    items = ck.get("items") or []
    done = [x["i"] for x in items] if body.get("all") else [int(body.get("i", -1))]
    f = job_dir(jid) / "shots.json"
    sh = json.loads(f.read_text(encoding="utf-8"))
    for i in done:
        if 0 <= i < len(sh):
            sh[i]["pin"] = True
    f.write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
    ck["items"] = [x for x in items if x["i"] not in done]
    save(jid, imgchk=ck, shots=_shots_public(sh))
    return JSONResponse({"shots": jobs[jid]["shots"], "imgchk": ck})


async def pics_api(req: Request):
    """🖼 ตรวจภาพแบบแตะ: GET = ช็อตที่ไม่มั่นใจ + ฉากสำรอง · POST {i, f|n} = ใช้ภาพนี้ · {i, keep} = ใช้ภาพเดิม · {i, back} = ย้อน"""
    import picks as PK
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    d = job_dir(jid)
    f = d / "shots.json"
    if not f.is_file():
        return JSONResponse({"items": []})

    def read() -> list[dict]:
        return json.loads(f.read_text(encoding="utf-8"))
    if req.method == "GET":
        sh = await asyncio.to_thread(read)
        cuts = _edl_clean(j.get("edl_applied"))["cuts"]
        its = await asyncio.to_thread(PK.unsure, d, sh, j.get("imgchk"))
        for x in its:
            x["a"], x["b"] = round(_cut_map(cuts, x["a"]), 2), round(_cut_map(cuts, x["b"]), 2)
        return JSONResponse({"items": its, "total": sum(1 for x in sh if (x.get("text") or "").strip() and not x.get("head"))})
    if (j.get("cut") or {}).get("status") == "working":
        return JSONResponse({"error": "กำลังทำวิดีโออยู่ รอสักครู่"}, status_code=409)
    body = await req.json()

    def work() -> list[dict]:
        i = int(body.get("i", -1))
        sh = read()
        if not 0 <= i < len(sh) or sh[i].get("head") or sh[i].get("live"):
            raise ValueError("ไม่พบช็อตนี้")
        nm = ""
        if body.get("f"):
            nm = PK.take(d, sh, i, Path(str(body["f"])).name)
        elif body.get("v"):  # 🎬 ฉาก ณ วินาทีที่กำหนดจากคลิปต้นทางที่โหลดไว้
            v = JOBS_DIR / "_eps" / f"{body['v']}.mp4"
            if not re.fullmatch(r"[\w-]{11}", str(body["v"])) or not v.is_file():
                raise ValueError("ไม่พบคลิปต้นทางนี้แล้ว")
            b = body.get("box")
            b = [max(0.0, min(1.0, float(q))) for q in b] if isinstance(b, list) and len(b) == 3 and float(b[2]) >= .3 else None
            nm = PK.take_at(d, sh, i, v, max(0.0, float(body.get("t") or 0)), b, max(0.0, float(body.get("sl") or 0)))
        elif body.get("n"):
            nm = Path(str(body["n"])).name
            if not (d / "own" / nm).is_file():
                raise ValueError("ไม่พบภาพนี้แล้ว")
        with _PICK:  # แตะเร็วๆ หลายช็อตติดกัน → เขียนทีละรายการ
            if nm:
                _set_own(jid, i, nm)
            sh = read()
            if body.get("back"):
                for k in ("own", "auto", "hold", "pin"):
                    sh[i].pop(k, None)
                was = body["back"] if isinstance(body["back"], dict) else {}
                for k in ("own", "auto", "hold"):
                    v = str(was.get(k) or "")
                    if v and Path(v).name == v and (d / "own" / v).is_file():
                        sh[i][k] = v
                sh[i]["doubt"] = True
            else:
                sh[i]["pin"], sh[i]["doubt"] = True, False
            f.write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
            ck = dict(j.get("imgchk") or {})
            if ck.get("items") and not body.get("back"):
                ck["items"] = [x for x in ck["items"] if x["i"] != i]
            save(jid, shots=_shots_public(sh), imgchk=ck or None)
        return jobs[jid]["shots"]
    try:
        return JSONResponse({"shots": await asyncio.to_thread(work)})
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    except Exception as e:
        return JSONResponse({"error": "ตัดฉากนี้ไม่ได้ ลองภาพอื่น (" + str(e)[-60:] + ")"}, status_code=500)


_PICK = threading.Lock()


# ───────── 🔊 คลิปสั้น: เสียงจริงจากลิงก์ ─────────
def _real_srcs(d: Path) -> list[dict]:
    out = []
    for f in sorted((d / "footage").glob("*.mp4"), key=lambda f: (not f.name.startswith("real_"), f.name)):
        if not re.fullmatch(r"(src_\d+|real_[0-9a-f]+)\.mp4", f.name):
            continue
        rd = lambda x: f.with_suffix(x).read_text(encoding="utf-8", errors="ignore").strip() if f.with_suffix(x).is_file() else ""
        out.append({"src": f.name, "url": rd(".url"), "title": rd(".txt")[:90] or f.stem})
    return out


def _real_get(d: Path, url: str, say=lambda m: None) -> str:
    """ลิงก์ → ชื่อไฟล์ใน footage/ (มีแล้วไม่โหลดซ้ำ) · เพดาน 5 นาที"""
    from concurrent.futures import TimeoutError as FutTimeout
    for x in _real_srcs(d):
        if x["url"] == url:
            return x["src"]
    fd = d / "footage"
    fd.mkdir(exist_ok=True)
    dst = fd / f"real_{hashlib.md5(url.encode()).hexdigest()[:8]}.mp4"
    tmp = fd / (dst.stem + "_dl")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    ex = ThreadPoolExecutor(1)
    try:
        f, title = ex.submit(P.download_url, url, tmp, lambda p, m: say(f"โหลดคลิปจากลิงก์ {p:.0f}%")).result(timeout=300)
        shutil.move(str(f), dst)
        dst.with_suffix(".url").write_text(url, encoding="utf-8")
        dst.with_suffix(".txt").write_text(str(title or "")[:200], encoding="utf-8")
    except (TimeoutError, FutTimeout):
        raise RuntimeError("โหลดคลิปจากลิงก์นานเกิน 5 นาที ลองคลิปที่สั้นกว่านี้")
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
        shutil.rmtree(tmp, ignore_errors=True)
    return dst.name


def _real_insert(jid: str, plan: dict, out: Path, say=lambda m: None) -> None:
    """noreal.mp4 + รายการที่บอสวาง → out (ยังไม่มีเพลง) + เลื่อนเวลาฉากและของที่ใส่เพิ่ม"""
    import realsnd as RS
    d, j = job_dir(jid), jobs[jid]
    sc, t0 = plan.get("scenes") or [], float(plan.get("t0") or 0)
    items = RS.clean(j.get("real") or [], len(sc))
    old, got = j.get("real_got") or [], []
    if items:
        have = {x["src"]: x["url"] for x in _real_srcs(d)}
        for o in items:  # ไฟล์ต้นฉบับถูกล้าง/เปลี่ยนเป็นลิงก์อื่นไปแล้ว → โหลดของเดิมกลับมา
            if o["src"] not in have or (o["url"] and have[o["src"]] and have[o["src"]] != o["url"]):
                if not o["url"]:
                    raise RuntimeError("ไม่พบคลิปต้นทางของเสียงนี้แล้ว ใส่ลิงก์ใหม่")
                o["src"] = _real_get(d, o["url"], say)
        tmp, wd = out.with_name(out.stem + "_real.mp4"), _work(d, "work_real")
        try:
            got = RS.insert(d / "noreal.mp4", [t0 + float(s.get("t_raw", s.get("t") or 0)) for s in sc], items, d / "footage", tmp, wd, say, t0, d / "thumb.jpg")
            tmp.replace(out)
        finally:
            shutil.rmtree(wd, ignore_errors=True)
            tmp.unlink(missing_ok=True)
    else:
        shutil.copy(d / "noreal.mp4", out)
    RS.shift_scenes(sc, got)
    ov = [dict(x, t=round(RS.to_new(RS.to_raw(float(x.get("t") or 0), old), got), 2)) for x in j.get("overlays") or []]
    save(jid, plan=plan, real=items, real_got=got, **({"overlays": ov} if ov else {}))


def _real_hunt(jid: str, **kw) -> tuple[list, list]:
    """AI อ่านบทของงานนี้ → หาเสียงจริงที่ตรง (autosnd) → (รายการ, ที่มา)"""
    import anyfoot as AF
    import autosnd as AS
    import eppick as EP
    d, j = job_dir(jid), jobs[jid]
    plan = j.get("plan") or {}
    return AS.run(plan.get("title") or j.get("name") or "", [str(s.get("narration") or "") for s in plan.get("scenes") or []], d / "footage", _work(d, "work_autosnd"),
                  lambda u: _real_get(d, u), lambda q, c: AF._ai(q, c), lambda q, p, c: EP._gem(q, p, c, each=30), AF._yt,
                  mine=[(x["url"], x["title"]) for x in _real_srcs(d) if x["url"] in set((j.get("opts") or {}).get("foot_urls") or [])], **kw)


def do_real_auto(jid: str) -> None:
    """ปุ่มในคลิปที่เสร็จแล้ว: หาเสียงจริงให้เอง → แทรกเลย"""
    try:
        if not os.environ.get("GEMINI_API_KEY"):
            raise RuntimeError("ต้องตั้งค่าคีย์ Gemini ก่อน (AI ต้องฟังเสียงตรวจ)")
        its, _ = _real_hunt(jid, say=lambda m: save(jid, realst={"status": "working", "message": m}))
        if not its:
            save(jid, realst={"status": "done", "message": "ไม่เจอเสียงจริงที่ตรงกับเรื่องนี้ เลยไม่ได้ใส่ ลองวางลิงก์เองได้", "op": "auto"})
            return
        save(jid, real=its)
    except Exception as e:
        traceback.print_exc()
        save(jid, realst={"status": "error", "message": P.error_text(e), "op": "auto"})
        return
    do_real(jid)


def _auto_real(jid: str):
    """🔊 คลิปสั้น: เริ่มหาเสียงจริงของเรื่องนี้เบื้องหลัง → ฟังก์ชันรอผล(ไฟล์คลิป) · None = ไม่ต้องหา
    หาครั้งเดียวต่องาน: บอสลบออก/แก้เองแล้ว ไม่ใส่กลับมาอีก"""
    import autosnd as AS
    j = jobs[jid]
    r, o, plan = j.get("render_opts") or {}, j.get("opts") or {}, j.get("plan") or {}
    sc = plan.get("scenes") or []
    if not r.get("real_auto") or o.get("longform") or plan.get("product") or j.get("real") is not None or j.get("real_try") or len(sc) < 4 or not os.environ.get("GEMINI_API_KEY"):
        return None
    save(jid, real_try=True)
    t0, stop = time.time(), [False]
    ex = ThreadPoolExecutor(1)
    f = ex.submit(_real_hunt, jid, brk=lambda: stop[0])
    ex.shutdown(wait=False)

    def result(out: Path) -> tuple[list, list]:
        try:
            its, nt = f.result(timeout=max(1.0, AS.CAP + 10 - (time.time() - t0)))
            if its and P.probe(out)["duration"] + sum(x["len"] for x in its) > 179:  # Shorts เกิน 3 นาที = ไม่ใช่ Shorts
                return [], []
            return its, nt
        except Exception as e:
            stop[0] = True
            print("🔊 หาเสียงจริงไม่ทัน/ไม่ได้ ใช้คลิปแบบเดิม:", str(e)[:120] or type(e).__name__)
            return [], []
    return result


def do_real(jid: str) -> None:
    t0 = time.time()
    say = lambda m: save(jid, realst={"status": "working", "message": m})
    d, j = job_dir(jid), jobs[jid]
    try:
        r, nm = j.get("render_opts") or {}, d / "nomusic.mp4"
        if not (d / "noreal.mp4").exists():
            if not nm.exists():
                if r.get("music") or j.get("overlays"):
                    raise RuntimeError("คลิปนี้ไม่มีไฟล์แบบไม่มีเพลงเก็บไว้ ต้องกดทำวิดีโอใหม่ก่อน")
                shutil.copy(d / "output.mp4", nm)
            shutil.copy(nm, d / "noreal.mp4")
        say("เตรียมเสียงจริง")
        _real_insert(jid, j["plan"], nm, say)
        say("ใส่เพลงและประกอบคลิป")
        remix_music(jid, r.get("music") or "", r.get("music_volume", .25))
        save(jid, output_duration=P.probe(d / "output.mp4")["duration"], music_ver=int(time.time()),
             realst={"status": "done", "message": f"เสร็จแล้ว ใช้เวลา {time.time() - t0:.0f} วิ", "op": "apply"})
    except Exception as e:
        traceback.print_exc()
        save(jid, realst={"status": "error", "message": P.error_text(e), "op": "apply"})


def do_real_find(jid: str, src: str, url: str, want: str) -> None:
    import realsnd as RS
    d = job_dir(jid)
    say = lambda m: save(jid, realst={"status": "working", "message": m})
    try:
        src = src or _real_get(d, url, say)
        x = next(x for x in _real_srcs(d) if x["src"] == src)
        wd = _work(d, "work_real")
        fs = RS.find(d / "footage" / src, want, wd, say, 6)
        shutil.rmtree(wd, ignore_errors=True)
        save(jid, real_found={**x, "want": want, "items": fs}, realst={"status": "done", "message": "" if fs else "คลิปนี้ไม่มีช่วงเสียงที่ใช้ได้", "op": "find"})
    except Exception as e:
        traceback.print_exc()
        save(jid, realst={"status": "error", "message": P.error_text(e), "op": "find"})


async def real_api(req: Request):
    """🔊 เสียงจริงจากลิงก์ (คลิปสั้น): GET = รายการ+คลิปที่มี · POST {op: find, src|url, want} | {op: apply, items} | {op: auto}"""
    import realsnd as RS
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    d = job_dir(jid)
    if (j.get("opts") or {}).get("mode") != "story" or not (d / "output.mp4").exists():
        return JSONResponse({"error": "ใช้ได้กับคลิปที่ทำเสร็จแล้ว"}, status_code=409)
    if req.method == "GET":
        return JSONResponse({"items": j.get("real") or [], "srcs": _real_srcs(d), "found": j.get("real_found"), "st": j.get("realst"),
                             "scenes": [str(s.get("narration") or "")[:160] for s in (j.get("plan") or {}).get("scenes") or []]})
    if j.get("status") != "done" or (j.get("realst") or {}).get("status") == "working":
        return JSONResponse({"error": "กำลังทำงานอยู่ รอสักครู่"}, status_code=409)
    b = await req.json()
    if b.get("op") == "find":
        src, url = str(b.get("src") or ""), (_urls(str(b.get("url") or ""), 1) or [""])[0]  # แชร์จาก TikTok มีข้อความปนมาด้วย
        if src and src not in {x["src"] for x in _real_srcs(d)}:
            return JSONResponse({"error": "ไม่พบคลิปนี้"}, status_code=404)
        if not src and not url:
            return JSONResponse({"error": "วางลิงก์คลิปก่อน"}, status_code=400)
        save(jid, realst={"status": "working", "message": "เริ่มหาเสียง"})
        threading.Thread(target=do_real_find, args=(jid, src, url, str(b.get("want") or "").strip()[:80]), daemon=True).start()
    elif b.get("op") == "auto":
        if j.get("real"):
            return JSONResponse({"error": "คลิปนี้มีเสียงจริงอยู่แล้ว ลบออกก่อนถ้าจะให้หาใหม่"}, status_code=409)
        shutil.rmtree(d / "real_prev", ignore_errors=True)
        save(jid, realst={"status": "working", "message": "AI อ่านบทหาจังหวะที่ควรมีเสียงจริง"})
        threading.Thread(target=do_real_auto, args=(jid,), daemon=True).start()
    elif b.get("op") == "apply":
        items = RS.clean(b.get("items"), len(j["plan"]["scenes"]))
        shutil.rmtree(d / "real_prev", ignore_errors=True)
        save(jid, real=items, realst={"status": "working", "message": "เริ่มแทรกเสียง"})
        threading.Thread(target=do_real, args=(jid,), daemon=True).start()
    else:
        return JSONResponse({"error": "คำสั่งไม่ถูกต้อง"}, status_code=400)
    return JSONResponse({"ok": True})


_REAL_REF: dict = {}


async def real_prev(req: Request):
    """ตัวอย่างช่วงเสียง+ภาพ ก่อนแทรกจริง (~2-5 วิ)"""
    import live as LV
    import realsnd as RS
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    q, d = dict(req.query_params), job_dir(jid)
    if q.get("pic") == "0":
        q["pic"] = False
    sc = (j.get("plan") or {}).get("scenes") or []
    it = RS.clean([q], len(sc))
    if not it or it[0]["src"] not in {x["src"] for x in _real_srcs(d)}:
        return JSONResponse({"error": "ไม่พบ"}, status_code=404)
    out = d / "real_prev" / (hashlib.md5(json.dumps(it[0], sort_keys=True).encode()).hexdigest()[:12] + ".mp4")

    def work():
        raw = next((f for f in (d / "noreal.mp4", d / "nomusic.mp4", d / "output.mp4") if f.exists()))
        i = P.probe(raw)
        k = (jid, int(raw.stat().st_mtime))
        if k not in _REAL_REF:
            _REAL_REF[k] = LV._level(LV._pcm(raw, 0, float(i["duration"]), LV.SR, 2))
        out.parent.mkdir(exist_ok=True)
        wd = out.with_suffix("")
        t0 = float(j["plan"].get("t0") or 0)
        RS.preview(it[0], raw, [t0 + float(s.get("t_raw", s.get("t") or 0)) for s in sc], d / "footage" / it[0]["src"], out, wd, _REAL_REF[k], i["height"] > i["width"])
        shutil.rmtree(wd, ignore_errors=True)
    try:
        if not out.is_file():
            await asyncio.to_thread(work)
    except Exception as e:
        return JSONResponse({"error": P.error_text(e)}, status_code=500)
    return FileResponse(out, media_type="video/mp4", headers={"Cache-Control": "max-age=3600"})


async def alt_file(req: Request):
    f = job_dir(req.path_params["jid"]) / "alts" / Path(req.path_params["name"]).name
    return FileResponse(f, headers={"Cache-Control": "max-age=86400"}) if f.is_file() else JSONResponse({"error": "ไม่พบ"}, status_code=404)


async def live_api(req: Request):
    """🔊 ฉากสำรองของเสียงจริง (หน้าตัดต่อ → เปลี่ยนฉาก)"""
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    lv, pool = j.get("live") or {}, _live_pool(job_dir(jid))
    now = {o["id"] for o in lv.get("items") or []}
    rows = [{"id": k, "line": o.get("line") or "", "tag": o.get("tag") or "", "len": o["len"], "th": o.get("th") or ""} for k, o in sorted(pool.items(), key=lambda q: q[1]["i"]) if k not in now and Path(o["v"]).is_file()]
    return JSONResponse({"ok": bool(lv.get("items")), "pool": rows})


async def live_prev(req: Request):
    """▶ ตัวอย่างฉาก+เสียงจริง (ย่อเล็ก ดูจากมือถือได้เร็ว)"""
    d, lid = job_dir(req.path_params["jid"]), re.sub(r"[^A-Za-z0-9]", "", req.path_params["lid"])
    o = _live_pool(d).get(lid)
    if not o or not Path(o["v"]).is_file():
        return JSONResponse({"error": "ไม่พบฉากนี้"}, status_code=404)
    out = d / "live_prev" / f"{lid}_{int(o['s'] * 10)}.mp4"
    if not out.is_file():
        out.parent.mkdir(exist_ok=True)
        tmp = out.with_suffix(f".{uuid.uuid4().hex[:6]}.mp4")
        b = o.get("box")
        vf = (f"crop=iw*{b[2]}:ih*{b[2]}:iw*{b[0]}:ih*{b[1]}," if b else "") + "scale=640:360:force_original_aspect_ratio=increase,crop=640:360"
        await asyncio.to_thread(P.run, ["ffmpeg", "-y", "-v", "error", "-ss", f"{o['s']:.2f}", "-t", f"{o['len']:.2f}", "-i", o["v"], "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "27",
                                        "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-movflags", "+faststart", str(tmp)])
        tmp.replace(out)
    return FileResponse(out, media_type="video/mp4")


async def scene_sound_api(req: Request):
    """🔊 เลือกเสียงฉากในหน้าตัดต่อ → ยังไม่มีไฟล์ก็โหลดเสียงฟรี CC0 ให้ (≤60 วิ)"""
    import soundscape as SS
    code = req.path_params["code"]
    try:
        ref = await asyncio.wait_for(asyncio.to_thread(SS.fetch_sound, code, ASSETS / "scene_sfx"), 60)
    except asyncio.TimeoutError:
        ref = ""
    if not ref:
        return JSONResponse({"error": "หาเสียงนี้ไม่ได้ตอนนี้ ลองเสียงอื่น"}, status_code=404)
    return JSONResponse({"ref": ref, "label": SS.label(ref)})


_SFX_PREVIEW = JOBS_DIR / "_assets" / "sfx_preview"


async def emoji_png(req: Request):
    import overlays as OV
    name = req.path_params["name"]
    f = OV.EMOJI_DIR / f"{name}.png"
    if name not in OV.EMOJI or not f.is_file():
        return JSONResponse({"error": "ไม่พบ"}, status_code=404)
    return FileResponse(f, headers={"Cache-Control": "max-age=86400"})


async def sfx_preview(req: Request):
    """▶ ฟังเสียงเอฟเฟกต์ก่อนเลือก"""
    import overlays as OV
    name = req.path_params["name"]
    if name == "ref":  # เสียงฉาก: file:/amb:/lib:
        f = await asyncio.to_thread(OV.amb_file, str(req.query_params.get("r") or ""), _SFX_PREVIEW)
        return FileResponse(f) if f else JSONResponse({"error": "ไม่พบเสียงนี้"}, status_code=404)
    if name not in G2.FX_NAMES:
        return JSONResponse({"error": "ไม่พบเสียงนี้"}, status_code=404)
    f = await asyncio.to_thread(OV.sfx_file, name, _SFX_PREVIEW)
    if not f:
        return JSONResponse({"error": "ไม่พบเสียงนี้"}, status_code=404)
    return FileResponse(f)


def _set_own(jid: str, idx: int, name: str, pin: bool = True) -> list[dict]:
    d = job_dir(jid)
    sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
    if not (0 <= idx < len(sh)) or sh[idx].get("head"):
        raise ValueError("ไม่พบช็อตนี้")
    # ไฟล์เก่าเก็บไว้ในคลังรูปของงานนี้ (กระดานช็อตเลือกกลับมาใช้ช็อตอื่นได้) — ลบทิ้งเมื่อลบงาน
    sh[idx].pop("pin", None)
    if pin and name:  # 📌 บอสเลือกเอง → ตัวตรวจภาพไม่แตะช็อตนี้อีก
        sh[idx]["pin"] = True
        if (sh[idx].get("gfx") or {}).get("kind") == "map":  # 🗺 เลือกรูปเอง = ใช้รูปแทนแผนที่
            sh[idx].pop("gfx", None)
    sh[idx].pop("hold", None)  # บอสเลือกภาพเอง → ไม่ใช้ภาพแทนที่โปรแกรมเปลี่ยนให้ตอนภาพค้างนาน
    if name.startswith("auto_"):  # 🤖 ภาพที่โปรแกรมหาให้ (ของช็อตอื่น/ตัวเลือกอื่น) → ยังนับเป็นภาพของโปรแกรม (ปรับสี/ตัดหลายภาพได้)
        sh[idx].pop("own", None)
        alts = [a for a in [sh[idx].get("auto")] + list(sh[idx].get("auto_alts") or []) if a and a != name]
        sh[idx]["auto"], sh[idx]["auto_alts"] = name, alts[:4]
    elif name:
        sh[idx]["own"] = name
    else:
        sh[idx].pop("own", None)
    (d / "shots.json").write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
    pub = _shots_public(sh)
    save(jid, shots=pub)
    return pub


async def shot_own(req: Request):
    """📎 ใส่/เปลี่ยน/เอาออก รูปหรือคลิปของบอสในช็อตเดียว"""
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    idx = int(req.path_params["idx"])
    try:
        if req.method == "DELETE":
            return JSONResponse({"shots": await asyncio.to_thread(_set_own, jid, idx, "")})
        if req.headers.get("content-type", "").startswith("application/json"):  # 🖼 เลือกจากคลังรูปของงานนี้
            body = await req.json()
            name = Path(str(body.get("name") or "")).name
            if not name or not (job_dir(jid) / "own" / name).is_file():
                return JSONResponse({"error": "ไม่พบรูปนี้ในคลัง"}, status_code=404)
            idxs = [idx] + [int(k) for k in (body.get("also") or [])][:200]
            pub = None
            for k in idxs:
                try:
                    pub = await asyncio.to_thread(_set_own, jid, k, name)
                except ValueError:
                    continue
            return JSONResponse({"shots": pub})
        form = await req.form()
        up = form.get("file")
        if up is None or not getattr(up, "filename", ""):
            return JSONResponse({"error": "เลือกรูปหรือคลิป"}, status_code=400)
        UPLOADS.mkdir(parents=True, exist_ok=True)
        part = UPLOADS / uuid.uuid4().hex
        with open(part, "wb") as f:
            shutil.copyfileobj(up.file, f, 1024 * 1024)
        got = await asyncio.to_thread(_save_own, part, job_dir(jid) / "own", f"s{idx:03}_{uuid.uuid4().hex[:6]}")
        if not got:
            return JSONResponse({"error": "เปิดไฟล์นี้ไม่ได้ ลองรูป JPG/PNG หรือคลิป MP4"}, status_code=400)
        return JSONResponse({"shots": await asyncio.to_thread(_set_own, jid, idx, got.name)})
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=404)


def _own_pool(jid: str) -> list[dict]:
    import autocut as AC
    d = job_dir(jid)
    sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
    out = []
    for f in AC._pool(d / "own", auto=True):
        vid = f.suffix.lower() in VID_EXT
        if vid and not f.with_suffix(".png").exists():
            try:
                P.run(["ffmpeg", "-y", "-v", "error", "-ss", "0.5", "-i", str(f), "-frames:v", "1",
                       "-vf", "scale=640:-2", str(f.with_suffix(".png"))])
            except Exception:
                pass
        dur = 0.0
        if vid:
            try:
                dur = round(P.probe(f)["duration"], 1)
            except Exception:
                pass
        out.append({"name": f.name, "video": vid, "dur": dur, "auto": f.name.startswith(AC.AUTO),
                    "used": [k for k, x in enumerate(sh) if f.name in (x.get("own"), x.get("auto"))]})
    return out


async def own_pool(req: Request):
    """🖼 คลังรูป/คลิปทั้งหมดของงานนี้ (ให้กระดานช็อตเลือกใส่ช็อตไหนก็ได้)"""
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    try:
        return JSONResponse({"pool": await asyncio.to_thread(_own_pool, jid)})
    except FileNotFoundError:
        return JSONResponse({"pool": []})


def _rematch(jid: str, only_empty: bool) -> list[dict]:
    import autocut as AC
    d = job_dir(jid)
    sh = json.loads((d / "shots.json").read_text(encoding="utf-8"))
    refs = AC._pool(d / "own")
    if not refs:
        raise ValueError("ยังไม่มีรูป/คลิปในคลัง — กด 📎 อัปโหลดก่อน")
    body = [x for x in sh if not x.get("head") and (x.get("text") or "").strip()]
    picks = AC.assign_own([x["text"] for x in body], refs, [x.get("search") or x.get("show") or "" for x in body])
    for x, k in zip(body, picks):
        if only_empty and x.get("own"):
            continue
        if k is not None:
            x["own"] = refs[k].name
        elif not only_empty:
            x.pop("own", None)
    (d / "shots.json").write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
    pub = _shots_public(sh)
    save(jid, shots=pub)
    return pub


async def own_rematch(req: Request):
    """🤖 ให้ AI จับคู่รูปในคลังกับทุกประโยคใหม่ (หรือเฉพาะช็อตที่ยังว่าง)"""
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    body = await req.json() if req.headers.get("content-type", "").startswith("application/json") else {}
    try:
        return JSONResponse({"shots": await asyncio.to_thread(_rematch, jid, bool(body.get("only_empty")))})
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)


async def visall_api(req: Request):
    """🎯 ให้ Gemini จับคู่ภาพใหม่ทั้งคลิป (เบื้องหลัง ~1-4 นาที)"""
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if "working" in ((j.get("cut") or {}).get("status"), (j.get("foot") or {}).get("status")):
        return JSONResponse({"error": "กำลังทำงานอยู่ รอให้เสร็จก่อน"}, status_code=409)
    save(jid, foot={"status": "working", "progress": 0, "message": "รอคิว"}, cancel=False)
    executor.submit(_match_new, jid)
    return JSONResponse({"ok": True})


async def redo_long(req: Request):
    """🔁 ทำใหม่ทั้งคลิป (พากย์+จับคู่ภาพใหม่) เป็นงานใหม่ ใช้บท/รูป/ลิงก์เดิม — งานเดิมอยู่ครบ"""
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    o = dict(j.get("opts") or {})
    if o.get("mode") != "shots" or not o.get("text"):
        return JSONResponse({"error": "ใช้ได้กับงานคลิปยาว"}, status_code=409)
    try:
        body = await req.json()
    except Exception:
        body = {}
    o["voice"] = str(body.get("voice") or o.get("voice") or "")[:120]
    if not o["voice"]:
        return JSONResponse({"error": "เลือกเสียงพากย์ก่อน"}, status_code=400)
    own = job_dir(jid) / "own"
    mine = [f for f in sorted(own.iterdir()) if f.is_file() and not f.name.startswith(("foot_", "auto_", "_"))] if own.is_dir() else []
    o.pop("ref_dir", None)
    if mine:
        rd = JOBS_DIR / "_uploads" / f"refs_{uuid.uuid4().hex}"
        rd.mkdir(parents=True)
        for f in mine:
            shutil.copy(f, rd / f.name)
        o["ref_dir"] = str(rd)
    return JSONResponse({"id": new_job("📋 " + (o.get("title") or "คลิปยาว") + ".mp3", "", None, o)})


async def own_file(req: Request):
    """ภาพตัวอย่างของรูป/คลิปที่บอสใส่ (คลิป → ภาพนิ่ง .png)"""
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    name = Path(req.path_params["name"]).name
    f = job_dir(j["id"]) / "own" / name
    if f.suffix.lower() in VID_EXT:
        f = f.with_suffix(".png")
    if not f.exists():
        return JSONResponse({"error": "ไม่พบไฟล์"}, status_code=404)
    return FileResponse(f)


async def ccdraft_export(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if j["status"] != "done" or (j.get("opts") or {}).get("mode") != "shots":
        return JSONResponse({"error": "ใช้ได้กับช็อตลิสต์ (โหมดคลิปยาว) ที่ทำเสร็จแล้ว"}, status_code=409)
    if (j.get("ccd") or {}).get("status") == "working":
        return JSONResponse({"ok": True})
    try:
        body = await req.json()
    except Exception:
        body = {}
    save(jid, ccd={"status": "working", "progress": 0, "message": "รอคิว"})
    executor.submit(do_ccdraft, jid, bool(body.get("photos", True)), bool(body.get("videos", True)))
    return JSONResponse({"ok": True})


SHOT_FILES = {**{f"short_{k}.mp4": f"Short{k}.mp4" for k in range(1, 6)},
              **{f"frame_{k}.jpg": f"ภาพทำปก{k}.jpg" for k in range(1, 7)}, "final.mp4": "คลิปตัดต่อเสร็จ.mp4", "guide.mp4": "วิดีโอไกด์.mp4", "subtitles.srt": "ซับ.srt", "shots.csv": "ตารางช็อต.csv",
              "chapters.txt": "บทในคลิป_YouTube.txt"}


async def shot_file(req: Request):
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    name = req.path_params["name"]
    f = job_dir(j["id"]) / name
    if name not in SHOT_FILES or not f.exists():
        return JSONResponse({"error": "ไม่พบไฟล์"}, status_code=404)
    base = re.sub(r'[\\/:*?"<>|]', "", (j.get("opts") or {}).get("title") or "คลิปยาว")[:50]
    dl = req.query_params.get("download")
    return FileResponse(f, filename=f"{base}_{SHOT_FILES[name]}" if dl else None,
                        content_disposition_type="attachment" if dl else "inline")


def do_facebook(jid: str) -> None:
    """📘 เวอร์ชัน Facebook Reels: ~35 วิ (AI เลือกฉากสำคัญ) ไม่มีภาพปกต้นคลิป ฮุกตัวใหญ่ 2 วิแรก คำถามชวนคอมเมนต์ตอนจบ"""
    d, j = job_dir(jid), jobs[jid]

    def prog(pct, msg):
        save(jid, fb={"status": "working", "progress": round(pct), "message": msg})
    work = _work(d, "work_fb")
    try:
        shutil.rmtree(work, ignore_errors=True)
        r = j["render_opts"]
        plan = j["plan"]
        prog(2, "AI กำลังเลือกฉากเด่นสำหรับ Facebook")
        pick = ST.fb_pick(plan, r.get("rate", 10), 35, j["opts"].get("provider", "gemini"))
        layout = "original" if r.get("layout") == "original" else "vertical_crop"
        brand = _brand(r)
        cut = d / "fb_cut.mp4"
        ST.render_story(plan, d / "scenes", work, cut, voice=r["voice"], tone=r.get("tone", "natural"), rate=r["rate"],
                        layout=layout, sfx=r.get("gfx_sfx", True), ambience=r.get("ambience", True),
                        sound_dir=ASSETS / "sfx", frame=r.get("frame", "full"), less_text=r.get("less_text", True),
                        subtitles=_subs(r), brand=brand, style=j["opts"].get("style", "cinematic"), cover=None,
                        keep=pick["keep"], progress=lambda pct, msg: prog(5 + pct * 0.8, msg))
        prog(88, "ใส่ฮุกตัวใหญ่ + คำถามท้ายคลิป")
        out = d / "facebook.mp4"
        ST.fb_overlay(cut, out, pick["hook"], pick["question"], work)
        cut.unlink(missing_ok=True)
        music = asset_path("music", r.get("music") or "")
        if music:
            prog(95, "ใส่เพลงประกอบ")
            tmp = d / "facebook_music.mp4"
            P.add_music(out, music, _mvol(j, r), tmp)
            tmp.replace(out)
        shutil.rmtree(work, ignore_errors=True)
        save(jid, fb={"status": "done", "progress": 100, "message": "พร้อมแล้ว",
                      "duration": round(P.probe(out)["duration"], 1), "scenes": len(pick["keep"]),
                      "of": len(plan["scenes"]), "hook": pick["hook"], "question": pick["question"]})
    except Exception as e:
        traceback.print_exc()
        save(jid, fb={"status": "error", "progress": 0, "message": P.error_text(e)})


async def facebook_export(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if j["status"] != "done" or j.get("opts", {}).get("mode") != "story":
        return JSONResponse({"error": "ใช้ได้กับคลิปโหมดเล่าเรื่องที่สร้างเสร็จแล้ว"}, status_code=409)
    if (j.get("fb") or {}).get("status") == "working":
        return JSONResponse({"ok": True})
    (job_dir(jid) / "facebook.mp4").unlink(missing_ok=True)
    save(jid, fb={"status": "working", "progress": 0, "message": "รอคิว"})
    executor.submit(do_facebook, jid)
    return JSONResponse({"ok": True})


async def facebook_file(req: Request):
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    f = job_dir(j["id"]) / "facebook.mp4"
    if not f.exists():
        return JSONResponse({"error": "ยังไม่ได้ทำเวอร์ชัน Facebook"}, status_code=404)
    dl = req.query_params.get("download")
    name = re.sub(r'[\\/:*?"<>|]', "", (j.get("plan") or {}).get("title") or "คลิป")[:60] + "_Facebook.mp4"
    return FileResponse(f, filename=name if dl else None, content_disposition_type="attachment" if dl else "inline")


def _slow_split(c: dict):
    """ช่วงสโลว์ในโปรเจกต์ CapCut (เวลาในต้นฉบับ) หรือ None"""
    a, b, m = float(c["start"]), float(c["end"]), c.get("mark")
    if (c.get("label") or "") in P.SLOW_LABELS and m is not None and not c.get("plain") and not c.get("hook") and a + 1.6 < float(m) < b - 0.6:
        return float(m) - P.SLOW_BEFORE, float(m) + P.SLOW_AFTER
    return None


def _capcut_source(src: Path) -> Path:
    """ไฟล์ต้นฉบับให้ CapCut เปิดได้แน่: .mkv/.webm → เปลี่ยนกล่องเป็น .mp4 (ไม่เข้ารหัสใหม่ เร็ว ภาพเท่าเดิม)"""
    if src.suffix.lower() in (".mp4", ".mov", ".m4v"):
        return src
    out = src.with_name(src.stem + "_capcut.mp4")
    if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
        try:
            P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-map", "0:v:0", "-map", "0:a?",
                   "-c", "copy", "-movflags", "+faststart", str(out)])
        except RuntimeError:  # เสียงบางแบบใส่ mp4 ไม่ได้ → เข้ารหัสเฉพาะเสียง
            P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-map", "0:v:0", "-map", "0:a?",
                   "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)])
    return out


def _capcut_game(jid: str, out_dir: Path, work: Path, prog) -> None:
    """🎮 เกม → CapCut: คลิปดิบทีละช็อต เฟรมเรตเดิม (60fps) ไม่ตัดต่อ ไม่สโลว์ ไม่ใส่เอฟเฟกต์
    + เสียงพากย์แยกไฟล์ (ถ้าพากย์) + สร้างโปรเจกต์ CapCut ให้เลย ถ้าเครื่องนี้มี CapCut"""
    import capcut_draft as CC
    d, j = job_dir(jid), jobs[jid]
    r = j["render_opts"]
    work.mkdir(parents=True, exist_ok=True)
    clips = _game_clips(j)
    texts = [P.clean_text(c.get("narration", "")) for c in clips]
    voices = P.tts_all(texts, work, r["voice"], r["rate"], r.get("tone", "natural"),
                       lambda pct, m: prog(round(pct * 0.2), m), total=100) if any(texts) else [None] * len(clips)
    if BR.on(jid, r["voice"]) and {u for u in P.LAST_TTS_USED if u} <= {r["voice"]}:
        voices = BR.clean_all(voices)
    names, items = [], []
    for i, c in enumerate(clips, 1):
        src = _resolve(c["src"]) if c.get("src") else (_resolve(j["source"]) if j.get("multi") else d / j["source"])
        fps = P.game_fps(P.probe(src))
        tag = re.sub(r"[^A-Za-z0-9]+", "_", c.get("label") or "").strip("_")
        name = f"{i:02}_ช็อต{i}{'_' + tag if tag else ''}.mp4"
        prog(20 + round(60 * (i - 1) / len(clips)), f"ตัดคลิปดิบ {i}/{len(clips)} ({fps}fps)")
        a, b = float(c["start"]), float(c["end"])
        v = voices[i - 1] if voices else None
        mix = []
        if v and Path(v).exists() and P.probe(src)["has_audio"]:  # พากย์ฝังในคลิปเลย (เสียงเกมเบาลงใต้เสียงพากย์)
            ov = float(r.get("orig_volume", 0.3) or 0.3)
            mix = ["-i", str(v), "-filter_complex",
                   f"[0:a]volume={ov}[g];[1:a]adelay=250|250,aresample=48000[n];[g][n]amix=inputs=2:normalize=0:duration=first[a]",
                   "-map", "0:v:0", "-map", "[a]"]
        P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{a:.3f}", "-i", str(src),
               *(mix[:2]), "-t", f"{b - a:.3f}", *(mix[2:] or ["-map", "0:v:0", "-map", "0:a:0?"]), "-r", str(fps),
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(out_dir / name)])
        names.append(name)
        if v and Path(v).exists():
            vn = f"{i:02}_เสียงพากย์{i}{Path(v).suffix}"
            shutil.copy(v, out_dir / vn)
            names.append(vn)
        mark = c.get("mark")
        items.append({"file": out_dir / name, "label": c.get("label") or "",
                      "mark": (float(mark) - a) if mark is not None and a <= float(mark) <= b else None,
                      "narrated": bool(texts[i - 1])})
    rows, off = [], 0.0  # ซับ/ข้อความในช็อต → เวลาบนไทม์ไลน์ CapCut (คลิปต่อกันตามลำดับ · ท่อนสโลว์ยืดเวลา)
    for it, c in zip(items, clips):
        a, b = float(c["start"]), float(c["end"])
        dur = (b - a) if not any(texts) else (P.probe(it["file"])["duration"] or (b - a))
        sl = _slow_split(c) if not any(texts) else None

        def tl(r, a=a, sl=sl):
            if not sl:
                return r
            p1, p2 = sl[0] - a, sl[1] - a
            return r if r <= p1 else (p1 + (r - p1) / P.SLOW if r <= p2 else r + (p2 - p1) * (1 / P.SLOW - 1))
        for c0, c1, tx in c.get("cues") or []:
            rows.append((off + tl(float(c0)), off + tl(min(dur, float(c1))), str(tx)))
        off += tl(dur)
    if rows:
        def ts(t):
            ms = int(round(t * 1000))
            return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
        if True:
            (out_dir / "00_ซับคำพูด.srt").write_text("\n".join(f"{k}\n{ts(t0)} --> {ts(t1)}\n{tx}\n" for k, (t0, t1, tx)
                                                            in enumerate(rows, 1)), encoding="utf-8")
            names.insert(0, "00_ซับคำพูด.srt")
    draft, note = None, ""
    root = CC.drafts_root()
    tpl = CC.template_v9(root, ASSETS / "capcut9_tpl.json") if root else None
    if root and tpl:
        prog(85, "สร้างโปรเจกต์ใน CapCut")
        try:
            if any(texts):  # มีเสียงพากย์ฝังในคลิปดิบ → ใช้คลิปที่ตัดแล้ว
                parts = [it["file"] for it in items]
            else:  # ไม่มีพากย์ → อ้างอิงไฟล์ต้นฉบับทั้งเกม: ใน CapCut ลากขอบคลิปยืดออกได้ ฟุตเทจไม่ขาด
                parts = []
                for c in clips:
                    src = _resolve(c["src"]) if c.get("src") else (_resolve(j["source"]) if j.get("multi") else d / j["source"])
                    f, a, b = _capcut_source(src), float(c["start"]), float(c["end"])
                    sl = _slow_split(c)
                    if sl:  # ช็อตเก็บหลายคิล: แบ่ง 3 ท่อน ปกติ → สโลว์ 0.5x รอบจังหวะคิล → ปกติ
                        sa, sb = sl
                        parts += [{"file": f, "start": a, "dur": sa - a, "copy": False},
                                  {"file": f, "start": sa, "dur": sb - sa, "copy": False, "speed": P.SLOW},
                                  {"file": f, "start": sb, "dur": b - sb, "copy": False}]
                    else:
                        parts.append({"file": f, "start": a, "dur": b - a, "copy": False})
            caps = [x for t0, t1, tx in rows for x in P.sub_chunks(tx, t0, max(0.4, t1 - t0), 24)] if not any(texts) else []
            draft = CC.build_v9(tpl, parts,
                                j["plan"].get("title") or Path(j.get("name", "")).stem, root, texts=caps,
                                fps=max(P.game_fps(P.probe(it["file"])) for it in items[:1]),
                                vertical=str(r.get("layout", "")).startswith("vertical"), progress=prog)
        except Exception as e:
            traceback.print_exc()
            note = f"สร้างโปรเจกต์ CapCut ไม่สำเร็จ ({P.error_text(e)}) — ลากไฟล์เข้า CapCut เองแทน"
    if not draft and not note:
        note = (("ยังไม่มีโปรเจกต์ CapCut ในเครื่องให้ใช้เป็นแบบ — เปิด CapCut สร้างโปรเจกต์ใส่คลิปสัก 1 คลิปก่อน แล้วกดส่งออกใหม่ · "
                 if root else "") +
                f"ไฟล์อยู่ในโฟลเดอร์ {out_dir} — เปิด CapCut → โปรเจกต์ใหม่ → ลากไฟล์ทั้งหมดเข้าไป (เรียงตามเลขให้เอง)")
    shutil.rmtree(work, ignore_errors=True)
    save(jid, capcut={"status": "done", "progress": 100, "files": names, "game": True,
                      "draft": draft.name if draft else "",
                      "message": (f"สร้างโปรเจกต์ \"{draft.name}\" ใน CapCut แล้ว — เปิด CapCut จะเจอในหน้าแรก"
                                  + ("" if any(texts) else " · ลากขอบคลิปยืดออกได้ (ใช้ไฟล์เกมเต็ม) — อย่าเพิ่งลบงานนี้ในโปรแกรมจนกว่าจะตัดใน CapCut เสร็จ")
                                  if draft else note)})


def do_capcut(jid: str) -> None:
    """ส่งออกสำหรับ CapCut: วิดีโอเต็มไม่มีซับ + ไฟล์แยกทีละช็อต"""
    d, j = job_dir(jid), jobs[jid]
    out_dir = d / "capcut"

    def prog(pct, msg):
        save(jid, capcut={"status": "working", "progress": pct, "message": msg})
    try:
        shutil.rmtree(out_dir, ignore_errors=True)
        (d / "capcut.zip").unlink(missing_ok=True)
        work = _work(d, "work_capcut")
        shutil.rmtree(work, ignore_errors=True)
        r = j["render_opts"]
        out_dir.mkdir(parents=True)
        if j["opts"].get("mode") == "game":
            return _capcut_game(jid, out_dir, work, prog)
        full = out_dir / "00_ทั้งคลิป_ไม่มีซับ.mp4"
        if j["opts"].get("mode") == "story":
            parts = ST.render_story(j["plan"], d / "scenes", work, full, voice=r["voice"], tone=r.get("tone", "natural"), rate=r["rate"],
                                    layout="original" if r.get("layout") == "original" else "vertical_crop",
                                    subtitles=False, progress=prog, clean=True, frame=r.get("frame", "full"))
            prefix, labels = "ฉาก", ["" for _ in parts]
        else:
            src = _nosub(jid, _resolve(j["source"]) if j.get("multi") else d / j["source"], j["plan"]["clips"])
            parts = P.render(src, j["plan"]["clips"], work, full,
                             voice=r["voice"], tone=r.get("tone", "natural"), rate=r["rate"], orig_volume=r["orig_volume"], orig_mode=r.get("orig_mode", "all"),
                             subtitles=False, layout=_song_layout(j, r.get("layout", "original")),
                             progress=prog, clean=True, src_resolver=_resolve, fps=_out_fps(j, src))
            prefix, labels = "ช็อต", [c.get("label") or "" for c in j["plan"]["clips"]]
        names = [full.name]
        for i, (f, lb) in enumerate(zip(parts, labels), 1):
            tag = re.sub(r"[^A-Za-z0-9]+", "_", lb).strip("_")
            name = f"{i:02}_{prefix}{i}{'_' + tag if tag else ''}.mp4"
            shutil.move(str(f), out_dir / name)
            names.append(name)
        shutil.rmtree(work, ignore_errors=True)
        save(jid, capcut={"status": "done", "progress": 100, "message": "พร้อมแล้ว",
                          "files": names})
    except Exception as e:
        traceback.print_exc()
        save(jid, capcut={"status": "error", "progress": 0, "message": P.error_text(e)})


# ───────────────────────── API ─────────────────────────

def public(j: dict) -> dict:
    keep = ("id", "name", "url", "detail", "capcut", "fb", "preview_progress", "status", "step", "progress", "message", "duration",
            "plan", "opts", "render_opts", "output_duration", "created", "post", "warn", "covers", "cover_pick", "cover_used",
            "shots", "shots_info", "ccd", "cutcc", "retime", "sfoot", "simg", "review", "cut", "scut", "foot", "foot_found", "gpack", "gshorts", "source_deleted", "music_ver", "music_credit", "pic_credit", "vis", "imgchk", "timeline", "qc",
            "cut_opts", "overlays", "ovl", "edl", "edl_applied", "edlw", "gfx_auto", "ep")
    out = {k: j.get(k) for k in keep}
    out["segments"] = len(j.get("transcript") or [])
    try:
        out["timing"] = timing(j)
    except Exception:
        out["timing"] = []
    out["weak"] = [{"i": k, "why": (j["plan"]["scenes"][k].get("unsure") or "คะแนนภาพกับประโยคต่ำ")}
                   for k in ST.weak_scenes((j.get("plan") or {}).get("scenes") or [])] if (j.get("plan") or {}).get("scenes") else []
    out["thumb"] = (job_dir(j["id"]) / "thumb.jpg").exists()
    out["multi"] = bool(j.get("multi"))
    out["batch"] = j.get("batch") or ""
    return out


async def index(_: Request):
    return FileResponse(BASE / "static" / "index.html")


_ICONS = {"icon.svg": "image/svg+xml", "favicon.ico": "image/x-icon", "icon-180.png": "image/png"}


async def nx_file(request: Request):
    """หน้าจอแบบใหม่ (static/nx/*.css|js) — แยกไฟล์ ไม่ปนกับหน้าเดิม"""
    f = BASE / "static" / "nx" / request.path_params["name"]
    if not re.fullmatch(r"[a-z]{2,12}\.(css|js)", request.path_params["name"]) or not f.is_file():
        return Response(status_code=404)
    return FileResponse(f, media_type="text/css" if f.suffix == ".css" else "text/javascript", headers={"Cache-Control": "no-cache"})


async def site_icon(request: Request):
    """🟧 ไอคอนแท็บเว็บ/หน้าจอมือถือ (เปิดได้ก่อนใส่ PIN — เป็นแค่รูป ไม่มีข้อมูลลับ)"""
    name = request.url.path.lstrip("/")
    f = BASE / "static" / name
    if name not in _ICONS or not f.exists():
        return Response(status_code=404)
    return FileResponse(f, media_type=_ICONS[name], headers={"Cache-Control": "public, max-age=86400"})


async def gfx_preview(request: Request):
    """ภาพตัวอย่างสไตล์กราฟิก (static/gfx/<style>.jpg) สำหรับช่องเลือกสไตล์"""
    name = request.path_params["name"]
    f = BASE / "static" / "gfx" / f"{name}.jpg"
    if not re.fullmatch(r"[a-z_]{2,20}", name) or not f.exists():
        return JSONResponse({"error": "ไม่มีภาพ"}, status_code=404)
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


def _safe(name: str, fn, default):
    """ค่าหนึ่งพัง (เช่น โหลดโมเดล/อ่านโฟลเดอร์ไม่ได้) → ใช้ค่าสำรอง ไม่ให้หน้าเว็บว่างทั้งหน้า"""
    try:
        return fn()
    except Exception as e:
        print(f"  ⚠️ โหลดการตั้งค่า {name} ไม่ได้: {e}")
        traceback.print_exc()
        return default


async def config(_: Request):
    return JSONResponse(await asyncio.to_thread(lambda: {
        "voices": _safe("voices", P.voice_list, []),
        "tones": _safe("tones", lambda: {k: v[0] for k, v in V.TONES.items()}, {}),
        "gemini_tts": _safe("gemini_tts", V.gemini_ready, False),
        "clone_ok": _safe("clone_ok", lambda: P.has_gpu() or bool(os.environ.get("CLONE_CPU")), False),
        "ref_sentence": V.REF_SENTENCE,
        "layouts": P.LAYOUTS,
        "styles": {k: v[0] for k, v in imagegen.STYLES.items()},
        "imagegen": _safe("imagegen", imagegen.available, False),
        "pexels": True,  # ภาพถ่ายจริงใช้ได้เสมอ (Openverse ไม่ต้องมีคีย์)
        "photo_source": _safe("photo_source", imagegen.photo_source, ""),
        "providers": {p: _safe(f"provider {p}", lambda p=p: provider_available(p), p == "none")
                      for p in ("claude", "gemini", "ollama", "none")},
        "claude_model": P.DEFAULT_CLAUDE_MODEL,
        "ollama_model": P.DEFAULT_OLLAMA_MODEL,
        "gpu": _safe("gpu", P.has_gpu, False),
        "vision": _safe("vision", ST.vision_ready, False),
        "videos": _safe("videos", imagegen.videos_available, False),
        "boss_since": OPN.SINCE,
        "motion_effects": MO.EFFECTS,
        "motion_aspects": MO.ASPECTS,
        "motion_ai": _safe("motion_ai", MO.ai_available, False),
        "moods": ST.MOODS,
        "amb": {k: v[0] for k, v in G2.AMB.items()},
        "fx_names": G2.FX_NAMES,
        "sfxlib": _safe("sfxlib", SL.library, {"fx": {}, "amb": {}}),
        "motion_ai_status": _safe("motion_ai_status", MO.ai_status, ""),
    }))


UPLOADS = JOBS_DIR / "_uploads"


async def start_upload(_: Request):
    """อัปโหลดแบบแบ่งท่อน: ผ่านข้อจำกัดขนาดไฟล์ของลิงก์สาธารณะ และทนเน็ตมือถือหลุด"""
    UPLOADS.mkdir(parents=True, exist_ok=True)
    uid = uuid.uuid4().hex
    (UPLOADS / uid).write_bytes(b"")
    return JSONResponse({"upload_id": uid})


async def put_chunk(req: Request):
    uid = req.path_params["uid"]
    f = UPLOADS / uid
    if not uid.isalnum() or not f.exists():
        return JSONResponse({"error": "ไม่พบการอัปโหลดนี้"}, status_code=404)
    offset = int(req.query_params.get("offset", -1))
    size = f.stat().st_size
    if offset != size:  # ท่อนนี้เคยส่งสำเร็จแล้ว หรือส่งข้ามลำดับ → บอกตำแหน่งที่ถูกต้อง
        return JSONResponse({"size": size}, status_code=409)
    data = await req.body()
    with open(f, "ab") as out:
        out.write(data)
    return JSONResponse({"size": size + len(data)})


def job_opts(form) -> dict:
    opts = {
        "whisper_model": str(form.get("whisper_model") or "small"),
        "provider": str(form.get("provider") or "claude"),
        "target_seconds": max(15, min(1200, int(_num(form.get("target_seconds"), 60)))),
        "auto": str(form.get("auto") or "") in ("1", "true", "on"),
        "mode": "game" if form.get("mode") == "game" else "talk",
        "note": str(form.get("note") or "")[:600],
        "talk_style": str(form.get("talk_style")) if str(form.get("talk_style") or "") in ("song", "fun", "critic") else "",
    }
    if form.get("mode") == "product":  # 🛒 โหมดสินค้า = งานแบบข้อความ→คลิป ที่ใช้บทป้ายยา
        opts["mode"] = "story"
        opts["product_info"] = {k: str(form.get(f"p_{k}") or "")[:3000]
                                for k in ("name", "price", "full", "points", "cta", "visual", "use_img", "img_style")}
        opts["graphics"] = _bool(form.get("graphics"), True)
        opts["image_source"], opts["videos"], opts["script_mode"] = "photo", False, "rewrite"
        opts["text"] = opts["product_info"]["name"]
    if form.get("mode") == "story":
        opts["mode"] = "story"
        opts["text"] = str(form.get("text") or "")[:50000]
        # 🎬 ลิงก์คลิป (ช่องลิงก์คลิปต้นฉบับ + ลิงก์ YouTube/TikTok ที่วางปนในบท) = ฟุตเทจประกอบ ไม่ใช่บทความให้อ่าน
        foot = _urls(str(form.get("foot_urls") or ""))
        vid_re = r"https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be|tiktok\.com|vt\.tiktok\.com|vimeo\.com|dailymotion\.com|bilibili\.com|(?:facebook\.com|fb\.watch)/\S*(?:watch|reel|videos)|instagram\.com/(?:reel|p)/)\S*"
        if re.search(r"https?://|youtu\.?be|tiktok\.com", opts["text"]):
            opts["text"] = SRC.unglue(opts["text"])  # ลิงก์ที่วางติดกันในบท → แยกเป็นคนละลิงก์
        in_text = SRC.links("\n".join(re.findall(vid_re, opts["text"])))
        rest = re.sub(vid_re, " ", opts["text"]).strip()
        if in_text and len(rest) >= 10:
            foot += [u for u in in_text if u not in foot]
            opts["text"] = rest
        if foot:
            opts["foot_urls"] = foot[:5]
        if _bool(form.get("foot_auto"), False):
            opts["foot_auto"] = True
        if _bool(form.get("foot_loose"), False):
            opts["foot_loose"] = True
        src_url = SRC.find_url(opts["text"])
        if src_url:  # วางลิงก์โพสต์/ข่าว → อ่าน แปล เรียบเรียงเป็นคลิปไทย (ข้อความอื่นที่พิมพ์มา = คำสั่งเพิ่ม)
            opts["source_url"] = src_url
            opts["source_note"] = re.sub(r"https?://\S+", " ", opts["text"]).strip()[:500]
        opts["style"] = str(form.get("style") or "") if form.get("style") in imagegen.STYLES else "cinematic"
        opts["script_mode"] = "rewrite" if form.get("script_mode") == "rewrite" or opts.get("source_url") \
            else "verbatim"
        opts["image_source"] = ("mixed" if form.get("image_source") == "mixed" else "web" if form.get("image_source") == "web" else
                                "photo" if form.get("image_source") in ("photo", "editorial", "cartoon") else "ai")
        if form.get("image_source") == "cartoon" or form.get("clip_style") == "cartoon" or _bool(form.get("cartoon"), False):
            opts["cartoon"] = True
        elif form.get("clip_style") == "hybrid":
            opts["hybrid"] = True
        if form.get("image_source") == "editorial":
            opts["editorial"] = True
        opts["graphics"] = _bool(form.get("graphics"), True)
        opts["videos"] = _bool(form.get("videos"), False) and imagegen.videos_available()
        opts["verify"] = _bool(form.get("verify"), True)  # 🧠 ตรวจภาพทุกฉาก (ใช้โควตา Gemini เพิ่มฉากละ 1-3 ครั้ง)
        if _bool(form.get("longform"), False):  # 📺 คลิปยาวแนวนอน แบ่งบท
            opts["longform"] = True  # script_mode ตามที่เลือก: พากย์ตามบทของบอสทุกคำ หรือให้ AI เรียบเรียง
            opts["verify"] = False  # หลายสิบฉาก ตรวจทุกฉากโควตาไม่พอ (กด 🧠 เองเฉพาะฉากที่ไม่ตรง)
            opts["target_seconds"] = max(180, opts["target_seconds"])
            if _bool(form.get("quick"), False):  # ⚡ ทำเร็ว: หาภาพรอบเดียว ฉากที่ไม่เจอเว้นไว้ใส่เองใน CapCut
                opts["quick"] = True
                opts["videos"] = False
        if _bool(form.get("research"), False) and not opts.get("source_url"):  # 🔎 พิมพ์แค่หัวข้อ → ค้นข้อมูลเอง
            opts["research"] = opts["text"].strip()[:200]
            opts["script_mode"] = "rewrite"
    opts["render"] = _render_opts(form, opts["mode"])
    if opts.get("editorial"):
        opts["render"]["frame"] = "editorial"
    if opts.get("cartoon"):  # 🧸 การ์ตูนซีรีส์ (เลือกจากหน้าแรก — ใช้กับ "ทำให้เสร็จอัตโนมัติ" ได้)
        opts["render"]["frame"] = "cartoon"
    elif opts.get("hybrid"):  # 🧩 แบบผสม
        opts["render"]["frame"] = "hybrid"
    if opts.get("longform"):
        opts["render"]["layout"] = "original"  # 16:9
    if opts["mode"] == "story" and not opts.get("product_info") and opts["render"]["layout"] != "original":
        opts["render"]["punchy"] = _bool(form.get("punchy"), True)  # ⚡ บท → Shorts: ภาพเปลี่ยนทุก ~3 วิ + ฮุก (shortfx.py)
    if opts["mode"] == "game":
        opts["narrate"] = _bool(form.get("narrate"), True)
        opts["game"] = form.get("game") if form.get("game") in G.GAMES else "mlbb"
        opts["talk"] = str(form.get("series") or "") == "2"  # 🎙️ เกมเพลย์ + เสียงพูดของฉัน
        opts["hook"] = _bool(form.get("hook"), str(form.get("series") or "0") != "0")  # 🎣 ฮุกเปิดคลิป
        opts["aicap"] = _bool(form.get("aicap"), False)  # 💬 AI เขียนข้อความในใจ
        opts["series"] = opts["talk"] or _bool(form.get("series"), False)
        if opts["talk"]:  # เสียงเกม+ไมค์เต็ม ไม่พากย์ ซับจากคำพูดจริง ไม่สโลว์/ไม่มีป้าย
            opts["narrate"] = False
            opts["render"].update(orig_volume=1.0, subtitles=True, fx=False)
        if opts["series"]:
            opts["ep"] = re.sub(r"[^0-9]", "", str(form.get("ep") or ""))[:4]
            opts["rank"] = str(form.get("rank") or "").strip()[:30]
            if not opts["render"].get("toptext"):  # ป้ายบนจอตลอดคลิป 2 บรรทัด: ไต่แรงก์ EP.3 / Gold IV
                opts["render"]["toptext"] = "|".join(x for x in (
                    "ไต่แรงก์" + (f" EP.{opts['ep']}" if opts["ep"] else ""), opts["rank"]) if x)
        if not opts["narrate"]:  # ไม่พากย์: เสียงเกมเต็ม + เอฟเฟกต์ ไม่มีซับบทพากย์
            opts["render"].update(orig_volume=1.0, subtitles=False, fx=True)
    if opts.get("product_info"):
        if not form.get("tone"):
            opts["render"]["tone"] = "bright"  # ป้ายยา = เสียงสดใส
        if str(opts["render"]["voice"]).startswith("clone:"):  # โคลนเสียงห้ามใช้เชิงพาณิชย์
            opts["render"]["voice"] = "gemini:Leda" if V.gemini_ready() else P.THAI_VOICES[0]["id"]
    return opts


async def retry_job(req: Request):
    """งานพังตอนวิเคราะห์ (เช่น AI ไม่ตอบ/เน็ตหลุด) → ลองใหม่ต่อจากเดิม (ไฟล์ที่โหลดแล้ว/คำถอดเสียงเดิมใช้ต่อ)"""
    jid = req.path_params["jid"]
    j = jobs.get(jid)
    if not j:
        return JSONResponse({"error": "ไม่พบงานนี้"}, status_code=404)
    if j.get("status") != "error":
        return JSONResponse({"error": "งานนี้ไม่ได้ผิดพลาด"}, status_code=400)
    try:
        body = await req.json()
    except Exception:
        body = {}
    if body.get("provider") in ("claude", "gemini", "ollama"):
        j["opts"]["provider"] = body["provider"]
    save(jid, status="queued", step="queued", progress=0, message="ลองใหม่ — รอคิว", detail="")
    executor.submit(do_analyze, jid)
    return JSONResponse({"ok": True})


def new_job(name: str, url: str, part: Path | None, opts: dict, batch: str = "") -> str:
    jid = uuid.uuid4().hex[:10]
    d = job_dir(jid)
    d.mkdir(parents=True)
    ext = Path(name).suffix.lower() or ".mp4"
    if part is not None:
        shutil.move(str(part), d / f"source{ext}")
    jobs[jid] = {"id": jid, "name": name, "source": "" if url or (part is None and opts.get("mode") == "shots") else f"source{ext}",
                 "url": url, "opts": opts, "batch": batch, "created": time.time()}
    save(jid, status="queued", step="queued", progress=0, message="รอคิว")
    executor.submit(do_analyze, jid)
    return jid


def _is_video_file(p: Path) -> bool:
    try:
        with open(p, "rb") as f:
            head = f.read(64)
    except Exception:
        return False
    return (head[4:8] in (b"ftyp", b"moov", b"mdat", b"free", b"wide") or head[:4] == b"\x1a\x45\xdf\xa3"
            or head[:4] == b"RIFF" and head[8:12] == b"AVI ")


def _split_ref_video(src: Path, ref_dir: Path, start_k: int, seg: float = 8.0, most: int = 8) -> list[Path]:
    """คลิปประกอบของบอส → ช่วงละ ~8 วิ (ref_XX.mp4 + ภาพตัวอย่าง .png) สูงสุด 8 ช่วงต่อคลิป
    คลิปยาวมาก → เลือกช่วงกระจายทั่วทั้งคลิป"""
    try:
        dur = float(P.probe(src).get("duration") or 0)
    except Exception:
        dur = 0
    if dur <= 0:
        dur = seg
    n = max(1, min(most, int(dur // seg) or 1))
    step = dur / n
    out = []
    for j in range(n):
        st = j * step + (0.3 if j == 0 and dur > seg else 0)
        name = ref_dir / f"ref_{start_k + len(out) + 1:02}.mp4"
        tmp = ref_dir / f"cut_{j}.mp4"
        try:
            P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{st:.2f}", "-i", str(src),
                   "-t", f"{min(seg, dur - st):.2f}", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                   str(tmp)])
            imagegen.normalize_video(tmp, name)
            out.append(name)
        except Exception as e:
            print("ตัดคลิปประกอบไม่ได้:", str(e)[-200:])
        finally:
            tmp.unlink(missing_ok=True)
    return out


def _upload_part(uid: str) -> Path | None:
    part = UPLOADS / uid
    if not uid.isalnum() or not part.exists() or part.stat().st_size == 0:
        return None
    return part


async def create_job(req: Request):
    form = await req.form(max_part_size=20 * 1024 ** 3)
    up = form.get("file")
    uid = str(form.get("upload_id") or "")
    url = str(form.get("url") or "").strip()
    part = None
    if form.get("mode") == "product":
        opts = job_opts(form)
        info = opts["product_info"]
        ids = [u for u in str(form.get("media_ids") or "").split(",") if u]
        sids = [u for u in str(form.get("shot_ids") or "").split(",") if u]
        names = str(form.get("media_names") or "").split("\n")
        if not info["name"].strip() and not info["points"].strip() and not sids:
            return JSONResponse({"error": "ใส่ชื่อสินค้า หรือรายละเอียด/ภาพหน้าจอสินค้าอย่างน้อย 1 อย่าง"}, status_code=400)
        up_dir = UPLOADS / f"prod_{uuid.uuid4().hex}"
        up_dir.mkdir(parents=True, exist_ok=True)
        for k, uid in enumerate(ids[:12]):
            part = _upload_part(uid)
            if part:
                ext = Path(names[k] if k < len(names) else "").suffix.lower()[:6] or ".jpg"
                shutil.move(str(part), up_dir / f"media_{k + 1:02}{ext}")
        pid = str(form.get("pimg_id") or "")
        if pid and _upload_part(pid):
            shutil.move(str(_upload_part(pid)), up_dir / "pimg_01.jpg")
        for k, uid in enumerate(sids[:4]):
            part = _upload_part(uid)
            if part:
                shutil.move(str(part), up_dir / f"shot_{k + 1:02}.jpg")
        opts["upload_dir"] = str(up_dir)
        return JSONResponse({"id": new_job("🛒 " + (info["name"].strip()[:40] or "สินค้า"), "", None, opts)})
    if form.get("mode") == "shots":  # 📋 คลิปยาว: บทพูด + ไฟล์เสียง → ช็อตลิสต์ + ซับ + วิดีโอไกด์
        text = str(form.get("text") or "").strip()[:60000]
        part = _upload_part(uid) if uid else None
        lv = str(form.get("voice") or "").strip()[:120] if part is None else ""
        if len(text) < 20 or (part is None and not lv):
            return JSONResponse({"error": "ใส่บทพูด แล้วเลือกเสียงพากย์ หรือไฟล์เสียงของบทนั้น"}, status_code=400)
        ext = Path(str(form.get("filename") or "voice.mp3")).suffix.lower()[:6] or ".mp3"
        title = str(form.get("title") or "").strip()[:80] or _short(re.sub(r"^#+\s*", "", text))
        opts = {"mode": "shots", "text": text, "title": title,
                "provider": str(form.get("provider") or "gemini") if form.get("provider") in ("gemini", "claude", "ollama", "none") else "gemini"}
        if lv:  # 🗣 พากย์ในโปรแกรม
            opts.update(voice=lv, rate=int(max(-50, min(50, _num(form.get("rate"), 0)))), tone=str(form.get("tone") or "natural")[:40])
        opts["foot_urls"] = _urls(str(form.get("foot_urls") or ""), 5)  # 🎬 ลิงก์วิดีโอประกอบ
        opts["foot_auto"] = _bool(form.get("foot_auto"), False)
        if _bool(form.get("auto_cut"), False):  # ▶ ทำคลิปเลย: แบ่งช็อตเสร็จแล้วตัดต่อต่อให้จนจบ ไม่ต้องกลับมากด
            fl = str(form.get("cut_fill") or "")
            opts["auto_cut"] = {"fill": fl if fl in ("photos", "mixed", "web") else "reuse", "subtitles": True, "sfx": _bool(form.get("cut_sfx"), True),
                                "music": str(form.get("cut_music") or "__auto__")[:120] if form.get("cut_music") != "off" else "", "music_volume": 0.2,
                                "motion": True, "endscreen": False, "fresh": False, "gfx_style": "neon", "live": _bool(form.get("cut_live"), True), "boss": _bool(form.get("cut_boss"), True)}
        rids = [u for u in str(form.get("ref_ids") or "").split(",") if u][:80]
        if rids:  # 🖼 รูป/คลิปประกอบของบอส → AI จับคู่กับประโยค (ไม่ตัดคลิป ใช้ทั้งไฟล์)
            ref_dir = UPLOADS / f"refs_{uuid.uuid4().hex}"
            ref_dir.mkdir(parents=True, exist_ok=True)
            names = str(form.get("ref_names") or "").split("\n")
            for k, rid in enumerate(rids):
                rp = _upload_part(rid)
                if rp:
                    nm = names[k] if k < len(names) else ""
                    await asyncio.to_thread(_save_own, rp, ref_dir, f"{k + 1:03}_" + re.sub(r"[^\w.-]", "_", Path(nm).stem)[:40])
            opts["ref_dir"] = str(ref_dir)
        jid = new_job("📋 " + title + ext, "", part, opts)
        return JSONResponse({"id": jid})
    if form.get("mode") == "story":
        text = str(form.get("text") or "").strip()
        if _bool(form.get("research"), False) and not SRC.find_url(text):  # 🔎 พิมพ์แค่หัวข้อ
            topics = [t.strip(" -•*0123456789.)") for t in text.splitlines()]
            topics = [t for t in topics if len(t) >= 2][:10]
            if not topics:
                return JSONResponse({"error": "พิมพ์หัวข้อที่อยากทำคลิป (บรรทัดละเรื่อง)"}, status_code=400)
            if len(topics) > 1:
                return JSONResponse({"batch": _topic_batch(form, topics)})
            o = job_opts(form)
            o["text"] = o["research"] = topics[0][:200]
            return JSONResponse({"id": new_job("🔎 " + topics[0].partition(" | ")[0][:58], "", None, o)})
        if len(text) < 10:
            return JSONResponse({"error": "ใส่ข้อความอย่างน้อย 1-2 ประโยค"}, status_code=400)
        name = _short(text) + ("…" if len(text) > 40 else "")
        opts = job_opts(form)
        if opts.get("source_url"):
            name = "🔗 " + urllib.parse.urlparse(opts["source_url"]).netloc.replace("www.", "")
        rids = [u for u in str(form.get("ref_ids") or "").split(",") if u][:30]
        if rids:  # 🎯 รูป/คลิปประกอบที่ส่งมาพร้อมบท
            ref_dir = UPLOADS / f"refs_{uuid.uuid4().hex}"
            ref_dir.mkdir(parents=True, exist_ok=True)
            k = 0
            for rid in rids:
                part = _upload_part(rid)
                if not part:
                    continue
                if _is_video_file(part):  # คลิปของบอส → ตัดเป็นช่วงละ ~8 วิ ไว้วางหลายฉาก
                    for piece in await asyncio.to_thread(_split_ref_video, part, ref_dir, k):
                        k += 1
                    part.unlink(missing_ok=True)
                else:
                    k += 1
                    shutil.move(str(part), ref_dir / f"ref_{k:02}.jpg")
            opts["ref_dir"] = str(ref_dir)
            opts["ref_use"] = "similar" if form.get("ref_use") == "similar" else "direct"
            opts["ref_only"] = opts["ref_use"] == "direct" and _bool(form.get("ref_only"), False)
        return JSONResponse({"id": new_job(name, "", None, opts)})
    if url:
        got_ = _urls(url, 1)  # รองรับข้อความที่แชร์มาแล้วมีลิงก์ปนอยู่
        if not got_:
            return JSONResponse({"error": "ลิงก์ไม่ถูกต้อง ต้องขึ้นต้นด้วย https://"}, status_code=400)
        url, name = got_[0], "กำลังดาวน์โหลด…"
    elif uid:
        name = str(form.get("filename") or "video.mp4")
        part = _upload_part(uid)
        if part is None:
            return JSONResponse({"error": "อัปโหลดไม่ครบ ลองใหม่อีกครั้ง"}, status_code=400)
    elif up is not None and getattr(up, "filename", ""):
        name = up.filename
        UPLOADS.mkdir(parents=True, exist_ok=True)
        part = UPLOADS / uuid.uuid4().hex
        with open(part, "wb") as f:
            shutil.copyfileobj(up.file, f, 1024 * 1024)
    else:
        return JSONResponse({"error": "กรุณาเลือกไฟล์วิดีโอ"}, status_code=400)
    return JSONResponse({"id": new_job(name, url, part, job_opts(form))})


# ───────────────────────── หลายเกมรวดเดียว ─────────────────────────

BATCH_DIR = JOBS_DIR / "_batches"
batches: dict[str, dict] = {}


def save_batch(b: dict) -> None:
    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    (BATCH_DIR / f"{b['id']}.json").write_text(json.dumps(b, ensure_ascii=False), encoding="utf-8")


def _topic_batch(form, topics: list[str]) -> str:
    """🔎 หลายหัวข้อ (บรรทัดละเรื่อง) → ชุดงาน 1 คลิปต่อหัวข้อ"""
    opts = job_opts(form)
    bid = "b" + uuid.uuid4().hex[:9]
    b = {"id": bid, "compile": False, "jobs": [], "compile_job": "", "created": time.time(), "opts": opts}
    batches[bid] = b
    for t in topics:
        o = json.loads(json.dumps(opts))
        o["text"] = o["research"] = t[:200]
        b["jobs"].append(new_job("🔎 " + t.partition(" | ")[0][:58], "", None, o, batch=bid))
    save_batch(b)
    return bid


async def create_batch(req: Request):
    form = await req.form()
    urls = _urls(str(form.get("urls") or ""), 40)
    uids = [u for u in str(form.get("upload_ids") or "").split(",") if u]
    names = str(form.get("filenames") or "").split("\n")
    items = [(u, None, "กำลังดาวน์โหลด…") for u in urls]
    for i, uid in enumerate(uids):
        part = _upload_part(uid)
        if part is None:
            return JSONResponse({"error": "อัปโหลดไม่ครบ ลองใหม่อีกครั้ง"}, status_code=400)
        items.append(("", part, names[i] if i < len(names) and names[i] else f"เกม{i + 1}.mp4"))
    if not items:
        return JSONResponse({"error": "ไม่พบลิงก์หรือไฟล์"}, status_code=400)
    if len(items) > 20:
        return JSONResponse({"error": "ทำได้ครั้งละไม่เกิน 20 คลิป"}, status_code=400)
    opts = job_opts(form)
    compile_ = str(form.get("compile") or "") == "1" and opts["mode"] == "game"
    bid = "b" + uuid.uuid4().hex[:9]
    b = {"id": bid, "compile": compile_, "jobs": [], "compile_job": "", "created": time.time(),
         "opts": opts}
    batches[bid] = b
    save_batch(b)
    for url, part, name in items:
        o = json.loads(json.dumps(opts))
        if compile_:
            o["auto"] = False  # วิเคราะห์อย่างเดียว แล้วเอาช็อตเด็ดทุกเกมมารวมทีเดียว
            o["batch_hold"] = True
        b["jobs"].append(new_job(name, url, part, o, batch=bid))
    save_batch(b)
    return JSONResponse({"id": bid})


async def get_batch(req: Request):
    b = batches.get(req.path_params["bid"])
    if not b:
        return JSONResponse({"error": "ไม่พบชุดงานนี้"}, status_code=404)

    def row(jid):
        j = jobs.get(jid) or {}
        return {k: j.get(k) for k in ("id", "name", "status", "progress", "message", "step")}
    return JSONResponse({"id": b["id"], "compile": b["compile"], "jobs": [row(x) for x in b["jobs"]],
                         "compile_job": row(b["compile_job"]) if b.get("compile_job") else None})


def check_batch(bid: str) -> None:
    """ทุกเกมในชุดวิเคราะห์เสร็จแล้ว → สร้างคลิปรวมช็อตเด็ด"""
    b = batches.get(bid)
    if not b or not b["compile"] or b.get("compile_job"):
        return
    members = [jobs[x] for x in b["jobs"] if x in jobs]
    if len(members) < len(b["jobs"]) or \
            any(m.get("status") not in ("review", "done", "error", "cancelled") for m in members):
        return
    ok = [m for m in members if m.get("status") in ("review", "done") and (m.get("plan") or {}).get("clips")]
    opts = json.loads(json.dumps(b["opts"]))
    opts["auto"] = True
    cid = uuid.uuid4().hex[:10]
    job_dir(cid).mkdir(parents=True)
    jobs[cid] = {"id": cid, "name": f"รวมช็อตเด็ด {len(ok)} เกม", "opts": opts, "batch": bid,
                 "multi": True, "created": time.time(), "url": "", "source": ""}
    b["compile_job"] = cid
    save_batch(b)
    if not ok:
        save(cid, status="error", message="ไม่มีเกมไหนวิเคราะห์สำเร็จ ดูสาเหตุในแต่ละเกม")
        return
    cands = []
    for gi, m in enumerate(ok):
        for c in m["plan"]["clips"]:
            cands.append({**c, "src": f"{m['id']}/{m['source']}", "game": gi + 1,
                          "score": float(c.get("score") or 1)})
    chosen, total = [], 0.0
    for c in sorted(cands, key=lambda c: -c["score"]):
        if total >= opts["target_seconds"]:
            break
        chosen.append(c)
        total += c["end"] - c["start"]
    chosen.sort(key=lambda c: (c["game"], c["start"]))
    for c in chosen:
        c["events"] = c.get("events") or ([c["label"]] if c.get("label") else [])
        c["narration"] = ""
    note = (opts.get("note") or "") + f" (คลิปนี้รวมช็อตเด็ดจาก {len(ok)} เกม)"
    save(cid, status="analyzing", step="plan", progress=50,
         message=f"รวมช็อตเด็ดจาก {len(ok)} เกม — กำลังเขียนบทพากย์")
    try:
        plan = G.make_game_plan(chosen, opts["provider"] if opts.get("narrate", True) else "none", note,
                                opts.get("game", "mlbb"))
        if not opts.get("narrate", True):
            for c in plan["clips"]:
                c["narration"] = ""
        if plan["title"].startswith(tuple(lb.title() for _, lb, _ in (G.EVENTS + G.LOL_EVENTS))) or plan["title"].startswith("ไฮไลต์"):
            plan["title"] = f"รวมช็อตเด็ด {len(ok)} เกม 🔥"
    except Exception as e:
        fail_job(cid, e)
        return
    save(cid, plan=plan, source=chosen[0]["src"], render_opts=opts["render"],
         status="rendering", step="render", progress=0, message="เริ่มตัดต่อคลิปรวม")
    do_render(cid)


def _num(v, default: float) -> float:
    try:
        return float(v) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _render_opts(body, mode: str = "talk") -> dict:
    voice = str(body.get("voice") or "")
    tone = body.get("tone")
    layout = body.get("layout")
    game = mode == "game"
    return {
        "voice": voice if P.valid_voice(voice) else P.THAI_VOICES[0]["id"],
        "tone": tone if tone in V.TONES else ("caster" if game else "story" if mode == "story" else "natural"),
        "rate": max(-50, min(50, int(_num(body.get("rate"), 15 if game else 5)))),
        # โหมดเกม: เสียงเกมดังกว่า (ระบบลดลงให้เองตอนมีเสียงพากย์)
        "orig_volume": max(0.0, min(1.0, _num(body.get("orig_volume"), 0.7 if game else 0.15))),
        "orig_mode": body.get("orig_mode") if body.get("orig_mode") in ("key", "all", "none") else ("all" if game else "key"),
        "layout": layout if layout in P.LAYOUTS else ("vertical_blur" if game else "vertical_crop" if mode == "story" else "original"),
        "subtitles": _bool(body.get("subtitles"), True),
        "sub_style": body.get("sub_style") if body.get("sub_style") in ("pop", "classic")
        else ("classic" if mode == "talk" and layout == "original" else "pop"),
        "fx": _bool(body.get("fx"), game),
        "gfx_sfx": _bool(body.get("gfx_sfx"), True),
        "ambience": _bool(body.get("ambience"), True),
        "amb_bed": _bool(body.get("amb_bed"), False),
        "real_auto": mode == "story" and _bool(body.get("real_auto"), True) and _bool(body.get("ambience"), True),  # 🔊 หาเสียงจริงของเรื่องมาแทรกให้เอง (คลิปสั้น)
        "scene_fx": _bool(body.get("scene_fx"), True),  # 🔊 เสียงฉากจริงใต้เสียงพากย์ (โหมดสรุปคลิป)
        "sfx_lib": _bool(body.get("sfx_lib"), True),
        "sfx_calm": _bool(body.get("sfx_calm"), True),
        "ai_motion": _bool(body.get("ai_motion"), False),
        "frame": body.get("frame") if body.get("frame") in ("square", "card", "editorial", "cartoon", "hybrid") else "full",
        "less_text": _bool(body.get("less_text"), True),
        "cover": _bool(body.get("cover"), True),
        "music": str(body.get("music") or "") if asset_path("music", str(body.get("music") or "")) else "",
        "music_volume": max(0.0, min(1.0, _num(body.get("music_volume"), 0.25))),
        "channel": str(body.get("channel") or "").strip()[:40],
        "toptext": str(body.get("toptext") or "").strip()[:100],
        "cover_text": str(body.get("cover_text") or "").strip()[:60],
        "logo": str(body.get("logo") or "") if asset_path("logo", str(body.get("logo") or "")) else "",
        "mascot": str(body.get("mascot") or "") if asset_path("mascot", str(body.get("mascot") or "")) else "",
        "mascot_pos": body.get("mascot_pos") if body.get("mascot_pos") in MS.POSITIONS else "top_right",
        "mascot_end": (body.get("mascot_show") == "end") if body.get("mascot_show") in ("all", "view", "end") else _bool(body.get("mascot_end"), False),
        "mascot_show": body.get("mascot_show") if body.get("mascot_show") in ("all", "view", "end") else "end" if _bool(body.get("mascot_end"), False) else "all",
        "endscreen": _bool(body.get("endscreen"), False),
        "punchy": mode == "story" and _bool(body.get("punchy"), False),  # ⚡ คลิปสั้นจังหวะเร็ว (งานเก่าที่ไม่มีค่านี้ = หน้าตาเดิม)
        "gfx_style": str(body.get("gfx_style") or "neon") if str(body.get("gfx_style") or "neon") in G2.STYLES else "neon",
    }


RENDER_KEYS = ("voice", "tone", "rate", "orig_volume", "orig_mode", "layout", "subtitles", "sub_style", "gfx_sfx", "ambience", "amb_bed", "real_auto", "scene_fx", "ai_motion", "frame", "less_text", "fx", "cover", "music",
               "music_volume", "channel", "logo", "toptext", "cover_text", "mascot", "mascot_pos", "mascot_end", "mascot_show", "endscreen", "gfx_style", "punchy")


def _subs(r: dict):
    """False = ไม่มีซับ · True = ซับปกติ · "pop" = ซับเด้งทีละคำ"""
    return ("pop" if r.get("sub_style") == "pop" else True) if r.get("subtitles") else False


def _make_post(jid: str, quiet: bool = False) -> None:
    j = jobs[jid]
    try:
        if not quiet:
            save(jid, progress=99, message="เขียนแคปชัน + แฮชแท็ก")
        o, plan, note = j["opts"], dict(j.get("plan") or {}), j["opts"].get("note", "")
        if o.get("mode") == "game":
            note = f"เกม {G.game_info(o.get('game'))['name']}" + (f" · {note}" if note else "")
            if o.get("series"):
                plan["longform"] = True  # คลิปยาวลง YouTube ไม่ใช่ Shorts
        with P.gemini_deadline(20):  # ⏱ แคปชันเป็นขั้นสุดท้าย: Gemini ยุ่งเกิน 20 วิ → ให้ Ollama ในเครื่องเขียนแทน ไม่ให้รอนานก่อนขึ้น "เสร็จ"
            post = P.make_post(plan, o.get("mode", "talk"), o.get("provider", "none"), note)
        import thname as TN
        body = "\n".join(str(x.get("narration") or "") for x in plan.get("scenes") or plan.get("clips") or [])
        try:
            post = TN.post(post, body, f"{plan.get('title') or ''} {plan.get('summary') or ''}")
        except Exception as e:
            print("🔤 ตรวจชื่อในแคปชันไม่ได้ (ใช้แบบเดิม):", str(e)[-100:])
        save(jid, post=post)
    except Exception as e:
        print("ทำแคปชันไม่ได้:", e)


async def regen_post(req: Request):
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    await asyncio.to_thread(_make_post, j["id"], True)
    return JSONResponse({"post": jobs[j["id"]].get("post")})


def _bool(v, default: bool) -> bool:
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    return str(v).lower() not in ("", "0", "false", "off", "no")


def _get(jid: str):
    j = jobs.get(jid)
    if not j:
        return None, JSONResponse({"error": "ไม่พบงานนี้"}, status_code=404)
    return j, None


async def get_job(req: Request):
    j, err = _get(req.path_params["jid"])
    return err or JSONResponse(public(j))


async def list_jobs(_: Request):
    items = sorted(jobs.values(), key=lambda j: j.get("created", 0), reverse=True)
    def row(j):
        o, d = j.get("opts") or {}, job_dir(j["id"])
        cut = (j.get("cut") or {}).get("status")
        return {**{k: j.get(k) for k in ("id", "name", "status", "created", "step", "progress", "message")},
                "mode": o.get("mode", ""), "title": (j.get("plan") or {}).get("title") or o.get("title") or "", "cut": cut,
                "dur": j.get("output_duration"), "thumb": (d / "thumb.jpg").exists(),
                "weak": len(ST.weak_scenes((j.get("plan") or {}).get("scenes") or [])) if j.get("status") == "done" and o.get("mode") == "story" else 0}
    return JSONResponse([row(j) for j in items[:40]])


async def scenes_checked(req: Request):
    """✅ บอสดูแล้วว่าภาพใช้ได้ → ไม่ต้องทักฉากนั้นอีก (ไม่ทำวิดีโอใหม่)"""
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    body = await req.json()
    plan = j.get("plan") or {}
    for i in body.get("ids") or []:
        if isinstance(i, int) and 0 <= i < len(plan.get("scenes") or []):
            plan["scenes"][i]["checked"] = True
            plan["scenes"][i].pop("unsure", None)
    plan["match_weak"] = [k + 1 for k in ST.weak_scenes(plan.get("scenes") or [])]
    save(j["id"], plan=plan)
    return JSONResponse({"ok": True, "left": plan["match_weak"]})


async def render_job(req: Request):
    import gfx3d as GX
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if j["status"] in ("queued", "analyzing", "rendering"):
        return JSONResponse({"error": "งานนี้กำลังทำอยู่"}, status_code=409)
    if j.get("source_deleted"):
        return JSONResponse({"error": "ไฟล์ต้นฉบับของงานนี้ถูกลบไปแล้ว (จัดการพื้นที่) — ทำใหม่ไม่ได้ ต้องอัปคลิปใหม่"}, status_code=409)
    body = await req.json()
    if j["opts"].get("mode") == "story":
        scenes = []
        for s in body.get("scenes", []):
            img = str(s.get("img") or "")
            if not re.fullmatch(SCENE_FILE, img) or not (job_dir(jid) / "scenes" / img).exists():
                img = ""
            narr = str(s.get("narration") or "").strip()
            opts_ = [o for o in (s.get("options") or [])[:24]
                     if isinstance(o, str) and re.fullmatch(SCENE_FILE, o)
                     and (job_dir(jid) / "scenes" / o).exists()]
            if narr or img:
                scenes.append({"narration": narr[:300], "headline": str(s.get("headline") or "")[:40],
                               "image": str(s.get("image") or "")[:300], "img": img,
                               "search": str(s.get("search") or "")[:60], "options": opts_,
                               "mood": s.get("mood") if s.get("mood") in ST.MOODS else "",
                               "badge": str(s.get("badge") or "")[:36], "quote": str(s.get("quote") or "")[:40],
                               "real": bool(s.get("real")),
                               # เสียงประกอบ / จังหวะคลิปยาว / บท — เดิมหายตอนกดสร้างจากหน้าตรวจบท
                               "amb": (lambda a: a if a in G2.AMB or (a.startswith("file:") and "/" not in a)
                                       or (a.startswith("lib:amb/") and SL.path(a)) else "")(str(s.get("amb") or "")[:200]),
                               "fx": (lambda f: f if f in G2.FX_NAMES or (f.startswith("lib:fx/") and SL.path(f)) else "")(
                                   str(s.get("fx") or "")[:200]),
                               "amb_user": bool(s.get("amb_user")), "fx_user": bool(s.get("fx_user")),
                               **({"pause": max(0.0, min(3.0, _num(s.get("pause"), 0)))} if s.get("pause") else {}),
                               **({"chapter": str(s["chapter"])[:60], "chapter_no": int(_num(s.get("chapter_no"), 0))}
                                  if s.get("chapter") else {}),
                               **({k_: True for k_ in ("img_locked", "own_video", "ref_direct", "ref_reuse", "footage", "checked")
                                   if s.get(k_)}),
                               **({"cam": s["cam"]} if s.get("cam") in ST.CAMS + ("still", "punch") else {}),
                               **({"_focus": [round(min(1.0, max(0.0, float(v))), 3) for v in s["_focus"]][:2]}
                                  if isinstance(s.get("_focus"), list) and len(s["_focus"]) == 2 else {}),
                               **({"tr": s["tr"]} if s.get("tr") in ST.XF_TYPES and s.get("tr") != "fade" else {}),
                               **({"trd": 0.25} if _num(s.get("trd"), 0.35) < 0.3 else {}),
                               **({"gfx": GX.clean(s["gfx"])} if isinstance(s.get("gfx"), dict) and GX.clean(s["gfx"]) else {}),
                               "graphic": G2.clean(s.get("graphic"), "", strict=False) if isinstance(s.get("graphic"), dict)
                               and not s["graphic"].get("off") else None})
        if not scenes:
            return JSONResponse({"error": "ต้องมีอย่างน้อย 1 ฉาก"}, status_code=400)
        plan = {**(j.get("plan") or {}), "scenes": scenes,
                "title": body.get("title", ""), "summary": body.get("summary", "")}
        prev = j.get("render_opts") or j.get("opts", {}).get("render") or {}
        r = _render_opts({"real_auto": False, **prev, **{k: body[k] for k in RENDER_KEYS if k in body}}, "story")
        (job_dir(jid) / "output.mp4").unlink(missing_ok=True)
        shutil.rmtree(job_dir(jid) / "capcut", ignore_errors=True)
        (job_dir(jid) / "capcut.zip").unlink(missing_ok=True)
        (job_dir(jid) / "facebook.mp4").unlink(missing_ok=True)
        j.pop("capcut", None)
        j.pop("fb", None)
        save(jid, plan=plan, render_opts=r, status="rendering", step="render", progress=0, message="เริ่มตัดต่อ",
             cancel=False, quick=bool(body.get("quick")) and (job_dir(jid) / "thumb.jpg").exists())
        executor.submit(do_render, jid)
        return JSONResponse({"ok": True})
    clips = []
    dur = j.get("duration") or 0
    for c in body.get("clips", []):
        s, e = float(c.get("start", 0)), float(c.get("end", 0))
        src = str(c.get("src") or "")
        if src and not re.fullmatch(r"[0-9a-f]{10}/(?:source\.\w+|song_\d\d\.mp4)", src):
            src = ""
        if not src:
            s, e = max(0, min(s, dur)), max(0, min(e, dur))
        if e - s >= 0.5:
            clips.append({"start": s, "end": e, "narration": str(c.get("narration", "")),
                          "label": str(c.get("label") or "")[:20],
                          "mark": _num(c.get("mark"), s), "score": _num(c.get("score"), 0),
                          "desc": str(c.get("desc") or "")[:100],
                          **({"keep_audio": True} if c.get("keep_audio") else {}),
                          **({"orig_vol": max(0.0, min(1.0, _num(c.get("orig_vol"), 0)))} if c.get("orig_vol") is not None else {}),
                          **({"song": str(c.get("song"))[:8]} if c.get("song") else {}),
                          **({"fun": str(c.get("fun"))[:8]} if c.get("fun") else {}),
                          **({"stop": _num(c.get("stop"), e)} if c.get("stop") else {}),
                          **({"peak": True} if c.get("peak") else {}),
                          **({"where": [min(1.0, max(0.0, _num(v, .5))) for v in c["where"][:2]]} if isinstance(c.get("where"), list) and len(c["where"]) > 1 else {}),
                          **({"fit": True} if c.get("fit") else {}),
                          **({"bed": True} if c.get("bed") else {}),
                          **({"lead": {"t": _num((c.get("lead") or {}).get("t"), 0), "d": max(0.5, min(6.0, _num((c.get("lead") or {}).get("d"), 3)))}} if isinstance(c.get("lead"), dict) else {}),
                          **({"fade_out": max(0.0, min(3.0, _num(c.get("fade_out"), 0)))} if c.get("fade_out") else {}),
                          **({"see": str(c.get("see"))[:120]} if c.get("see") else {}),
                          **({"role": str(c.get("role"))[:12]} if c.get("role") else {}),
                          **({"show": sw} if (sw := SH.valid(c.get("show"), dur) if c.get("show") else None) else {}),  # 🎬 ภาพจากจุดอื่นของต้นฉบับ
                          **({"src": src} if src else {})})
    if not clips:
        return JSONResponse({"error": "ต้องมีอย่างน้อย 1 ช่วงที่ยาวกว่า 0.5 วินาที"},
                            status_code=400)
    if not j.get("multi") and (j.get("opts") or {}).get("talk_style") != "song" and not any(c.get("fun") for c in clips):  # 🎵 วิเคราะห์เพลง: ฮุคเปิดคลิปอยู่ก่อน ห้ามเรียงตามเวลา
        clips.sort(key=lambda c: c["start"])
    if (j.get("opts") or {}).get("talk"):  # 🎙️ ซับคำพูดของบอส: คิดใหม่ตามช่วงที่แก้ (เลื่อนเวลา/ลบช็อตได้)
        segs = [x for x in (j.get("transcript") or []) if (x.get("text") or "").strip()]
        for c in clips:
            c["plain"] = True
            c["cues"] = [[round(max(0.0, x["start"] - c["start"]), 2), round(min(c["end"], x["end"]) - c["start"], 2),
                          x["text"].strip()] for x in segs if x["end"] > c["start"] + 0.2 and x["start"] < c["end"] - 0.2]
    plan = {**(j.get("plan") or {}), "clips": clips,
            "title": body.get("title", ""), "summary": body.get("summary", "")}
    prev = j.get("render_opts") or j.get("opts", {}).get("render") or {}
    r = _render_opts({**prev, **{k: body[k] for k in RENDER_KEYS if k in body}},
                     j.get("opts", {}).get("mode", "talk"))
    (job_dir(jid) / "output.mp4").unlink(missing_ok=True)
    shutil.rmtree(job_dir(jid) / "capcut", ignore_errors=True)
    (job_dir(jid) / "capcut.zip").unlink(missing_ok=True)
    j.pop("capcut", None)
    save(jid, plan=plan, render_opts=r, status="rendering", step="render",
         progress=0, message="เริ่มตัดต่อ", cancel=False)
    executor.submit(do_render, jid)
    return JSONResponse({"ok": True})


async def source_video(req: Request):
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    prev = job_dir(j["id"]) / "preview.mp4"
    if not j.get("source"):
        return JSONResponse({"error": "ยังดาวน์โหลดไม่เสร็จ"}, status_code=404)
    f = _resolve(j["source"]) if j.get("multi") else prev if prev.exists() else job_dir(j["id"]) / j["source"]
    return FileResponse(f) if f.is_file() else JSONResponse({"error": "ไฟล์ต้นฉบับถูกล้างไปแล้ว"}, status_code=404)  # ล้างไฟล์เก่าอัตโนมัติ


async def output_video(req: Request):
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    f = job_dir(j["id"]) / "output.mp4"
    if not f.exists():
        return JSONResponse({"error": "ยังไม่มีวิดีโอผลลัพธ์"}, status_code=404)
    name = Path(j["name"]).stem + "_สรุป.mp4"
    dl = req.query_params.get("download")
    return FileResponse(f, filename=name if dl else None,
                        content_disposition_type="attachment" if dl else "inline")


async def capcut_export(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if j["status"] != "done":
        return JSONResponse({"error": "สร้างวิดีโอให้เสร็จก่อน"}, status_code=409)
    if j.get("source_deleted"):
        return JSONResponse({"error": "ไฟล์ต้นฉบับของงานนี้ถูกลบไปแล้ว (จัดการพื้นที่) — ทำใหม่ไม่ได้ ต้องอัปคลิปใหม่"}, status_code=409)
    if (j.get("capcut") or {}).get("status") == "working":
        return JSONResponse({"ok": True})
    save(jid, capcut={"status": "working", "progress": 0, "message": "รอคิว"})
    executor.submit(do_capcut, jid)
    return JSONResponse({"ok": True})


async def capcut_file(req: Request):
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    name = req.path_params["name"]
    if name not in ((j.get("capcut") or {}).get("files") or []):
        return JSONResponse({"error": "ไม่พบไฟล์"}, status_code=404)
    dl = req.query_params.get("download")
    return FileResponse(job_dir(j["id"]) / "capcut" / name, filename=name if dl else None,
                        content_disposition_type="attachment" if dl else "inline")


async def capcut_zip(req: Request):
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    files = (j.get("capcut") or {}).get("files") or []
    if not files:
        return JSONResponse({"error": "ยังไม่ได้ส่งออก"}, status_code=404)
    z = job_dir(j["id"]) / "capcut.zip"
    if not z.exists():
        with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:
            for n in files:
                zf.write(job_dir(j["id"]) / "capcut" / n, n)
    return FileResponse(z, filename=Path(j["name"]).stem + "_CapCut.zip")


ASSETS = JOBS_DIR / "_assets"
import overlays as _ovl_mod
_ovl_mod.SFX_DIR = ASSETS / "scene_sfx"  # 🔊 เสียงฉากที่โปรแกรมโหลดมา (CC0)
# ชื่อไฟล์ภาพ/คลิปของฉากที่ยอมรับ: ภาพที่โปรแกรมทำ (scene_) + คลิปจากลิงก์ (foot_) — เดิมรับแค่ scene_
# ทำให้กด "แก้บทแล้วสร้างใหม่" แล้วคลิปจากลิงก์หาย โปรแกรมหาภาพใหม่มาแทน (ภาพเพี้ยน)
SCENE_FILE = r"(?:scene_\d+(?:_v\d+)?|foot_\d+|mine_\d+|spare_\d+)\.(?:png|mp4)"
P.VOICE_DIR = ASSETS / "voice"
import sfxlib as SL  # noqa: E402
SL.ROOT = ASSETS / "sfxlib"
SFX_IMPORT: dict = {}
ASSET_EXT = {"music": {".mp3", ".m4a", ".aac", ".wav", ".ogg", ".opus"},
             "logo": {".png", ".jpg", ".jpeg", ".webp"},
             "mascot": {".png", ".jpg", ".jpeg", ".webp", ".zip"},
             "sfx": {".mp3", ".m4a", ".aac", ".wav", ".ogg", ".opus"}}  # เสียงบรรยากาศที่ผู้ใช้อัปเอง


def asset_path(kind: str, name: str) -> Path | None:
    if kind not in ASSET_EXT or not name or "/" in name or "\\" in name or name.startswith("."):
        return None
    f = ASSETS / kind / name
    return f if f.is_file() or (kind == "mascot" and f.is_dir()) else None


def _sfx_import(part: Path) -> None:
    def prog(pct, msg):
        SFX_IMPORT.update(status="working", progress=round(pct), message=msg)
    try:
        r = SL.import_zip(part, prog)
        SFX_IMPORT.update(status="done", progress=100, result=r, message="เสร็จแล้ว")
    except Exception as e:
        traceback.print_exc()
        SFX_IMPORT.update(status="error", message=P.error_text(e))
    finally:
        part.unlink(missing_ok=True)


async def sfxlib_api(req: Request):
    """🔊 คลังเสียงประกอบ: GET = รายการ+สถานะนำเข้า · POST {upload_id} = นำเข้า .zip · DELETE = ล้างคลัง"""
    if req.method == "POST":
        body = await req.json()
        part = _upload_part(str(body.get("upload_id") or ""))
        if not part:
            return JSONResponse({"error": "ไม่พบไฟล์ที่อัปโหลด"}, status_code=400)
        if SFX_IMPORT.get("status") == "working":
            return JSONResponse({"error": "กำลังนำเข้าชุดก่อนหน้าอยู่"}, status_code=409)
        SFX_IMPORT.clear()
        SFX_IMPORT.update(status="working", progress=0, message="เริ่มแตกไฟล์")
        threading.Thread(target=_sfx_import, args=(part,), daemon=True).start()
        return JSONResponse({"ok": True})
    if req.method == "DELETE":
        SL.clear()
        return JSONResponse({"ok": True, "library": SL.library()})
    return JSONResponse({"library": SL.library(), "import": SFX_IMPORT})


async def sound_preview(req: Request):
    """▶ ฟังตัวอย่างเสียงในหน้าตรวจบท: เสียงในตัวโปรแกรม (สังเคราะห์) · บรรยากาศ · ไฟล์ที่อัปเอง · ชุดเสียงของฉัน"""
    ref = req.query_params.get("ref", "")
    if ref.startswith("lib:"):
        f = SL.path(ref)
    elif ref.startswith("file:"):
        name = ref[5:]
        f = ASSETS / "sfx" / name if name and "/" not in name and "\\" not in name and not name.startswith(".") else None
    else:
        prev = ASSETS / "_preview"
        prev.mkdir(parents=True, exist_ok=True)
        try:
            if ref in G2.SFX:
                f = (await asyncio.to_thread(G2.make_sfx, prev))[ref][0]
            elif ref in G2.AMB:
                f = await asyncio.to_thread(G2.make_amb, prev, ref)
            else:
                f = None
        except Exception as e:
            return JSONResponse({"error": f"สร้างเสียงตัวอย่างไม่ได้: {e}"[:200]}, status_code=500)
    if not f or not Path(f).is_file():
        return JSONResponse({"error": "ไม่พบเสียงนี้"}, status_code=404)
    return FileResponse(f)


async def sfxlib_file(req: Request):
    f = SL.path(req.query_params.get("ref", ""))
    if not f:
        return JSONResponse({"error": "ไม่พบเสียง"}, status_code=404)
    return FileResponse(f, media_type="audio/mp4")


def SS_credit(name: str) -> str:
    """เครดิตของเพลงในคลัง ("" = เพลงของบอสเอง/ไม่ต้องให้เครดิต)"""
    import soundscape as SS
    return SS.credits([{"name": str(name)}], ASSETS / "music")


async def musiclib_api(req: Request):
    """🎼 คลังเพลงฟรี: GET = มีกี่เพลง/โหลดถึงไหน · POST = โหลดชุดตั้งต้น (เฉพาะที่ขาด)"""
    if req.method == "POST":
        ML.starter(ASSETS / "music")
    return JSONResponse(ML.status(ASSETS / "music"))


async def list_assets(_: Request):
    return JSONResponse({k: sorted(p.name for p in (ASSETS / k).glob("*") if (p.is_file() and p.suffix.lower() in ASSET_EXT[k]) or (k == "mascot" and p.is_dir()))
                         if (ASSETS / k).exists() else [] for k in ASSET_EXT}
                        | {"puppet": [p.name for p in (ASSETS / "mascot").glob("*") if PUP.is_puppet(p)]})


async def upload_asset(req: Request):
    form = await req.form(max_part_size=60 * 1024 ** 2)
    kind, up = str(form.get("kind") or ""), form.get("file")
    if kind not in ASSET_EXT or up is None or not getattr(up, "filename", ""):
        return JSONResponse({"error": "ไฟล์ไม่ถูกต้อง"}, status_code=400)
    ext = Path(up.filename).suffix.lower()
    if ext not in ASSET_EXT[kind]:
        return JSONResponse({"error": f"รองรับเฉพาะ {', '.join(sorted(ASSET_EXT[kind]))}"}, status_code=400)
    stem = re.sub(r"[^\w\-ก-๙ ]+", "", Path(up.filename).stem).strip()[:40] or kind
    (ASSETS / kind).mkdir(parents=True, exist_ok=True)
    name = f"{stem}{ext}"
    i = 2
    while (ASSETS / kind / name).exists() or (ASSETS / kind / f"{Path(name).stem}.png").exists():
        name = f"{stem}_{i}{ext}"
        i += 1
    with open(ASSETS / kind / name, "wb") as f:
        shutil.copyfileobj(up.file, f, 1024 * 1024)
    if kind == "mascot" and ext == ".zip":  # ชุดมาสคอตหลายท่า → โฟลเดอร์ (ชื่อไฟล์ขึ้นต้นด้วยอารมณ์)
        orig = ASSETS / kind / name
        folder = ASSETS / kind / Path(name).stem
        try:
            folder.mkdir(parents=True, exist_ok=False)
            with zipfile.ZipFile(orig) as zf:
                pup = any(Path(x).name == "puppet.json" for x in zf.namelist())  # 🐷 ชุดมาสคอตขยับได้: เก็บไฟล์ตามเดิม ห้ามตัดขอบ
                for zi in zf.infolist():
                    base = Path(zi.filename).name
                    if pup:
                        if not zi.is_dir() and re.fullmatch(r"[a-z0-9_]+\.(png|json)", base) and zi.file_size < 60 * 1024 ** 2:
                            with zf.open(zi) as fsrc, open(folder / base, "wb") as fdst:
                                shutil.copyfileobj(fsrc, fdst, 1024 * 1024)
                        continue
                    if zi.is_dir() or not re.fullmatch(r"[\w\-ก-๙ ]+\.(png|jpe?g|webp)", base, re.I):
                        continue
                    tmp = folder / ("_" + base)
                    with zf.open(zi) as fsrc, open(tmp, "wb") as fdst:
                        shutil.copyfileobj(fsrc, fdst, 1024 * 1024)
                    MS.prepare(tmp, folder / (Path(base).stem + ".png"))
                    tmp.unlink(missing_ok=True)
                if pup:
                    PUP.check(folder)
                    await asyncio.to_thread(PUP.poster, folder)  # ลองเปิดจริง 1 ภาพ (ครั้งแรกติดตั้งตัวช่วยให้เอง)
        except Exception as e:
            shutil.rmtree(folder, ignore_errors=True)
            return JSONResponse({"error": f"เปิดไฟล์ชุดมาสคอตไม่ได้: {e}"}, status_code=400)
        finally:
            orig.unlink(missing_ok=True)
        if not any(folder.glob("*.png")):
            shutil.rmtree(folder, ignore_errors=True)
            return JSONResponse({"error": "ในไฟล์ zip ไม่มีรูปมาสคอต"}, status_code=400)
        return JSONResponse({"name": folder.name})
    if kind == "mascot":  # ลบพื้นหลัง + ตัดขอบ → PNG พื้นใส
        orig = ASSETS / kind / name
        png = orig.with_name(Path(name).stem + "_m.png")
        try:
            MS.prepare(orig, png, str(form.get("main_only") or "") == "1")
        except Exception as e:
            orig.unlink(missing_ok=True)
            return JSONResponse({"error": f"เปิดรูปไม่ได้: {e}"}, status_code=400)
        orig.unlink(missing_ok=True)
        final = orig.with_suffix(".png")
        png.replace(final)
        return JSONResponse({"name": final.name})
    if kind == "logo" and ext != ".png":  # แปลงเป็น PNG ให้ ffmpeg ใช้ได้แน่นอน
        orig = ASSETS / kind / name
        png = orig.with_suffix(".png")
        try:
            P.run(["ffmpeg", "-y", "-hide_banner", "-i", str(orig), str(png)])
        except Exception as e:
            orig.unlink(missing_ok=True)
            return JSONResponse({"error": f"เปิดรูปไม่ได้: {e}"}, status_code=400)
        orig.unlink(missing_ok=True)
        name = png.name
    return JSONResponse({"name": name})


def _ref_text(wav24: Path) -> str:
    """ถอดข้อความจากเสียงตัวอย่าง (โมเดลโคลนต้องรู้ว่าในตัวอย่างพูดว่าอะไร)"""
    w16 = wav24.with_suffix(".16k.wav")
    try:
        P.extract_audio(wav24, w16)
        segs = P.transcribe(w16, "small", P.probe(wav24)["duration"], lambda *_: None)
        return " ".join(x.get("text", "").strip() for x in segs).strip()
    finally:
        w16.unlink(missing_ok=True)


async def upload_voice(req: Request):
    form = await req.form(max_part_size=30 * 1024 ** 2)
    up = form.get("file")
    if up is None or not getattr(up, "filename", ""):
        return JSONResponse({"error": "ไม่มีไฟล์เสียง"}, status_code=400)
    name = re.sub(r"[^\w\-ก-๙ ]+", "", str(form.get("name") or "")).strip()[:30] or "เสียงของฉัน"
    vd = ASSETS / "voice"
    vd.mkdir(parents=True, exist_ok=True)
    raw = vd / f"_{uuid.uuid4().hex}{Path(up.filename).suffix.lower()[:6] or '.webm'}"
    with open(raw, "wb") as f:
        shutil.copyfileobj(up.file, f, 1024 * 1024)
    wav = vd / f"{name}.wav"
    try:
        dur = await asyncio.to_thread(V.prepare_reference, raw, wav)
    except Exception as e:
        wav.unlink(missing_ok=True)
        return JSONResponse({"error": f"เปิดไฟล์เสียงไม่ได้: {P.error_text(e)}"}, status_code=400)
    finally:
        raw.unlink(missing_ok=True)
    if dur < 3:
        wav.unlink(missing_ok=True)
        return JSONResponse({"error": "เสียงสั้นเกินไป (ต้องพูดอย่างน้อย 5 วินาที)"}, status_code=400)
    text = str(form.get("ref_text") or "").strip()
    if not text:
        try:
            text = await asyncio.to_thread(_ref_text, wav)
        except Exception as e:
            print("ถอดข้อความเสียงตัวอย่างไม่ได้:", e)
    wav.with_suffix(".txt").write_text(text, "utf-8")
    return JSONResponse({"id": f"clone:{name}", "name": name, "duration": round(dur, 1), "text": text,
                         "voices": P.voice_list()})


async def delete_voice(req: Request):
    name = req.path_params["name"]
    if name not in P.clone_voices():
        return JSONResponse({"error": "ไม่พบเสียงนี้"}, status_code=404)
    for ext in (".wav", ".txt"):
        (ASSETS / "voice" / f"{name}{ext}").unlink(missing_ok=True)
    return JSONResponse({"voices": P.voice_list()})


async def voice_sample(req: Request):
    name = req.path_params["name"]
    f = ASSETS / "voice" / f"{name}.wav"
    return FileResponse(f) if name in P.clone_voices() else JSONResponse({"error": "ไม่พบเสียง"}, status_code=404)


async def preview_voice(req: Request):
    """ฟังตัวอย่างเสียงก่อนเลือก"""
    body = await req.json()
    voice, tone = str(body.get("voice") or ""), str(body.get("tone") or "natural")
    if not P.valid_voice(voice):
        return JSONResponse({"error": "ไม่รู้จักเสียงนี้"}, status_code=400)
    text = P.clean_text(str(body.get("text") or "")) or "สวัสดีครับ นี่คือตัวอย่างเสียงพากย์ของคลิปนี้"
    out = ASSETS / "_preview" / f"{uuid.uuid4().hex}.mp3"
    out.parent.mkdir(parents=True, exist_ok=True)
    for old in out.parent.glob("*.mp3"):
        if time.time() - old.stat().st_mtime > 600:
            old.unlink(missing_ok=True)
    had = list(P.TTS_NOTES)
    if not _busy():
        P.TTS_NOTES.clear()
        had = []
    if not any((x.get("status") not in ("done", "error")) for x in list(jobs.values())):
        V.reset()  # ลองเสียงที่เคยหมดเครดิตใหม่ (ไม่ทำระหว่างมีงาน กันเสียงสลับกลางคลิป)
    try:
        await asyncio.to_thread(P.tts, text[:200], out, voice, int(_num(body.get("rate"), 0)), tone)
    except Exception as e:
        return JSONResponse({"error": P.error_text(e)}, status_code=500)
    new = [x for x in P.TTS_NOTES if x not in had]  # มีคลิปกำลังทำอยู่: หมายเหตุของคลิปนั้นต้องไม่หาย/ไม่ปนมาที่นี่
    return JSONResponse({"url": f"/api/voice-preview/{out.name}", "warn": " • ".join(new)})


async def voice_preview_file(req: Request):
    name = req.path_params["name"]
    f = ASSETS / "_preview" / name
    return FileResponse(f) if re.fullmatch(r"[0-9a-f]{32}\.mp3", name) and f.exists() \
        else JSONResponse({"error": "หมดอายุ"}, status_code=404)


async def get_asset(req: Request):
    f = asset_path(req.path_params["kind"], req.path_params["name"])
    return FileResponse(f) if f else JSONResponse({"error": "ไม่พบไฟล์"}, status_code=404)


async def cover_image(req: Request):
    j = jobs.get(req.path_params["jid"])
    n = req.path_params["n"]
    f = job_dir(j["id"]) / f"cover_{n}.jpg" if j and n.isdigit() else None
    if not f or not f.exists():
        return JSONResponse({"error": "ไม่พบภาพปก"}, status_code=404)
    return FileResponse(f, headers={"Cache-Control": "no-store"})


async def pick_cover(req: Request):
    j = jobs.get(req.path_params["jid"])
    if not j:
        return JSONResponse({"error": "ไม่พบงานนี้"}, status_code=404)
    body = await req.json()
    n = str(body.get("n") or "")
    if not (n.isdigit() and CV.choose(job_dir(j["id"]), int(n))):
        return JSONResponse({"error": "ไม่พบภาพปกแบบนี้"}, status_code=404)
    save(j["id"], cover_pick=f"cover_{n}.jpg")
    return JSONResponse({"ok": True})


async def thumb_image(req: Request):
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    f = job_dir(j["id"]) / "thumb.jpg"
    if not f.exists():
        return JSONResponse({"error": "ไม่มีภาพปก"}, status_code=404)
    dl = req.query_params.get("download")
    return FileResponse(f, filename=Path(j["name"]).stem + "_ปก.jpg" if dl else None,
                        content_disposition_type="attachment" if dl else "inline")


async def scene_image(req: Request):
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    name = req.path_params["name"]
    f = job_dir(j["id"]) / "scenes" / name
    if not re.fullmatch(SCENE_FILE, name) or not f.exists():
        return JSONResponse({"error": "ไม่พบภาพ"}, status_code=404)
    return FileResponse(f)


async def regen_scene(req: Request):
    """AI วาดภาพฉากใหม่ 3 แบบให้เลือก (ใช้คำบรรยายภาพที่แก้แล้วได้)"""
    from starlette.concurrency import run_in_threadpool
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    body = await req.json()
    prompt = str(body.get("prompt") or "").strip()[:300] or ST.GENERIC_IMAGES[0]
    n = max(1, min(4, int(_num(body.get("n"), 3))))
    i = int(_num(req.path_params["i"], 0))
    d = job_dir(j["id"]) / "scenes"
    d.mkdir(parents=True, exist_ok=True)
    lay = (j.get("render_opts") or j["opts"].get("render") or {}).get("layout", "vertical_crop")
    names, ai = await run_in_threadpool(ST.ai_variants, {"image": prompt}, i, d,
                                        j["opts"].get("style", "cinematic"), n, None, lay != "original")
    return JSONResponse({"imgs": names, "ai": ai})


async def photo_scene(req: Request):
    """ค้นภาพถ่ายจริงจากคลังภาพฟรี 4 ภาพให้เลือก"""
    from starlette.concurrency import run_in_threadpool
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    body = await req.json()
    query = str(body.get("query") or "").strip()[:80]
    i = int(_num(req.path_params["i"], 0))
    d = job_dir(j["id"]) / "scenes"
    d.mkdir(parents=True, exist_ok=True)
    try:
        scenes = (j.get("plan") or {}).get("scenes") or []
        scene = dict(scenes[i]) if 0 <= i < len(scenes) else {}
        if body.get("narration"):
            scene["narration"] = str(body["narration"])
        if body.get("prompt") and not scene.get("generic"):
            scene["image"] = str(body["prompt"])
        rank = _bool(body.get("rank"), True) and ST.vision_ready()
        names = []
        tx = "\n".join([(j.get("opts") or {}).get("text") or "", *[str(x.get("narration") or "") for x in scenes]])
        rf_ = (j.get("plan") or {}).get("srefs")
        try:
            srs = {} if (j.get("opts") or {}).get("cartoon") else await run_in_threadpool(SR.by_refs, rf_) if rf_ else await run_in_threadpool(SR.find, tx)
        except Exception as e:
            print("ดึงข้อมูลเรื่องไม่ได้ (ค้นคลังภาพแบบเดิม):", str(e)[-120:])
            srs = {}
        if srs and SR.is_main(srs, scenes):  # 🎌 คลิปอนิเมะ → ภาพอื่นของเรื่องนั้น
            sc_ = {**scene, "search": query or scene.get("search") or ""}
            names = await run_in_threadpool(SR.more, sc_, srs, d, lambda _i, n_: ST.next_names(d, i, n_), f"{j['id']}:{i}")
        if names:
            return JSONResponse({"imgs": names, "weak": False})
        names = await run_in_threadpool(ST.photo_options, scene, i, d, 6 if rank else 4, query)
    except Exception as e:
        return JSONResponse({"error": P.error_text(e)}, status_code=400)
    if not names:
        return JSONResponse({"error": "ไม่เจอภาพที่ตรงคำค้น ลองพิมพ์คำค้นใหม่ (ไทยหรืออังกฤษก็ได้)"}, status_code=404)
    weak = False
    if rank and len(names) > 1:  # ให้ AI ดูแล้วเรียงภาพที่ตรงบทที่สุดขึ้นก่อน
        sc = {"narration": scene.get("narration", ""), "options": list(names)}
        if await run_in_threadpool(ST.rank_photos, [sc], d, (j.get("plan") or {}).get("title", "")):
            names, weak = sc["options"], sc.get("weak_photo", False)
    return JSONResponse({"imgs": names, "weak": weak})


async def video_scene(req: Request):
    """ค้นวิดีโอฟรีให้ฉากนี้ (Pixabay/Pexels) แล้วให้ AI เลือกตัวที่ตรงบทขึ้นก่อน"""
    from starlette.concurrency import run_in_threadpool
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    body = await req.json()
    i = int(_num(req.path_params["i"], 0))
    d = job_dir(j["id"]) / "scenes"
    d.mkdir(parents=True, exist_ok=True)
    scenes = (j.get("plan") or {}).get("scenes") or []
    scene = dict(scenes[i]) if 0 <= i < len(scenes) else {}
    if body.get("narration"):
        scene["narration"] = str(body["narration"])
    if body.get("prompt") and not scene.get("generic"):
        scene["image"] = str(body["prompt"])
    try:
        names = await run_in_threadpool(ST.video_options, scene, i, d, 4, str(body.get("query") or "").strip()[:80])
    except Exception as e:
        return JSONResponse({"error": P.error_text(e)}, status_code=400)
    if not names:
        return JSONResponse({"error": "ไม่เจอวิดีโอที่ตรงคำค้น ลองพิมพ์คำค้นใหม่"}, status_code=404)
    if len(names) > 1 and ST.vision_ready():
        sc = {"narration": scene.get("narration", ""), "options": list(names)}
        if await run_in_threadpool(ST.rank_photos, [sc], d, (j.get("plan") or {}).get("title", "")):
            names = sc["options"]
    return JSONResponse({"imgs": names})


async def ref_scene(req: Request):
    """🎯 อัปรูปตัวอย่าง "อยากได้ประมาณนี้" → AI หาภาพถ่าย/วิดีโอ/วาดภาพใหม่ให้คล้ายรูปตัวอย่าง + ตรงบท"""
    from starlette.concurrency import run_in_threadpool
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    if not ST.vision_ready():
        return JSONResponse({"error": "ต้องใส่คีย์ Gemini ก่อน AI ถึงจะดูรูปตัวอย่างได้"}, status_code=400)
    form = await req.form(max_part_size=40 * 1024 ** 2)
    up = form.get("file")
    if up is None or not getattr(up, "filename", ""):
        return JSONResponse({"error": "เลือกรูปตัวอย่างก่อน"}, status_code=400)
    i = int(_num(req.path_params["i"], 0))
    d = job_dir(j["id"]) / "scenes"
    d.mkdir(parents=True, exist_ok=True)
    ref = ST.next_names(d, i, 1)[0]  # รูปตัวอย่างเก็บเป็นตัวเลือกของฉากด้วย (เลือกใช้ตรงๆ ได้)
    raw = d / f"upload_{uuid.uuid4().hex}{Path(up.filename).suffix.lower()[:6]}"
    with open(raw, "wb") as f:
        shutil.copyfileobj(up.file, f, 1024 * 1024)
    try:
        P.run(["ffmpeg", "-y", "-hide_banner", "-i", str(raw), "-frames:v", "1", "-vf", "scale='min(2048,iw)':-2", str(ref)])
    except Exception:
        return JSONResponse({"error": "เปิดรูปนี้ไม่ได้ ลองใช้ไฟล์ JPG หรือ PNG"}, status_code=400)
    finally:
        raw.unlink(missing_ok=True)
    scenes = (j.get("plan") or {}).get("scenes") or []
    scene = dict(scenes[i]) if 0 <= i < len(scenes) else {}
    for key in ("narration", "image", "search"):
        if form.get(key):
            scene[key] = str(form.get(key))[:300]
    lay = (j.get("render_opts") or j["opts"].get("render") or {}).get("layout", "vertical_crop")
    try:
        names = await run_in_threadpool(ST.from_reference, scene, i, d, ref, lay, j["opts"].get("style", "cinematic"),
                                        (j.get("plan") or {}).get("title", ""), str(form.get("video") or "1") == "1")
    except Exception as e:
        return JSONResponse({"error": f"AI ดูรูปตัวอย่างไม่ได้: {P.error_text(e)}"}, status_code=400)
    names = [n for n in names if n != ref.name] + [ref.name]  # รูปตัวอย่างเองไว้ท้ายสุด (เลือกใช้ตรงๆ ได้)
    return JSONResponse({"imgs": names, "image": scene.get("image", ""), "search": scene.get("search", ""),
                         "fit": scene.get("fit")})


async def smart_scene(req: Request):
    """🧠 หาภาพที่ตรงบทที่สุดให้ฉากนี้: AI เขียนคำสั่งวาดใหม่ + หาภาพถ่ายจริง แล้วให้ AI ดูเลือกตัวที่ตรงที่สุด"""
    from starlette.concurrency import run_in_threadpool
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    if not ST.vision_ready():
        return JSONResponse({"error": "ต้องใส่คีย์ Gemini ก่อน AI ถึงจะช่วยดูภาพได้"}, status_code=400)
    body = await req.json()
    i = int(_num(req.path_params["i"], 0))
    d = job_dir(j["id"]) / "scenes"
    scenes = (j.get("plan") or {}).get("scenes") or []
    scene = dict(scenes[i]) if 0 <= i < len(scenes) else {}
    for k in ("narration", "image", "search", "img"):
        if body.get(k):
            scene[k] = str(body[k])[:300]
    scene["options"] = [str(o) for o in body.get("options") or [] if re.fullmatch(r"[\w.\-]+", str(o))]
    plan = {"title": (j.get("plan") or {}).get("title", ""), "scenes": [scene]}
    lay = (j.get("render_opts") or j["opts"].get("render") or {}).get("layout", "vertical_crop")
    # ใช้ลำดับฉากจริง (ชื่อไฟล์ภาพใหม่จะเป็นของฉากนี้)
    plan["scenes"] = [{}] * i + [scene]
    await run_in_threadpool(ST.verify_images, plan, d, lay, j["opts"].get("style", "cinematic"),
                            lambda *_: None, [i], True)
    return JSONResponse({"img": scene.get("img"), "options": scene.get("options", []), "image": scene.get("image", ""),
                         "search": scene.get("search", ""), "fit": scene.get("fit")})


async def rank_scenes(req: Request):
    """ให้ AI เลือกภาพที่ตรงบทที่สุดของหลายฉากพร้อมกัน (ใช้หลังกดเปลี่ยนเป็นภาพถ่ายทุกฉาก)"""
    from starlette.concurrency import run_in_threadpool
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    body = await req.json()
    d = job_dir(j["id"]) / "scenes"
    scenes = [{"narration": str(x.get("narration") or ""),
               "options": [str(o) for o in x.get("options") or [] if re.fullmatch(r"[\w.\-]+", str(o))]}
              for x in (body.get("scenes") or [])[:40]]
    if not ST.vision_ready():
        return JSONResponse({"error": "ต้องใส่คีย์ Gemini ก่อน AI ถึงจะช่วยเลือกภาพได้"}, status_code=400)
    n = await run_in_threadpool(ST.rank_photos, scenes, d, (j.get("plan") or {}).get("title", ""))
    return JSONResponse({"ranked": n, "scenes": [{"options": s["options"], "img": s.get("img"),
                                                  "weak": s.get("weak_photo", False)} for s in scenes]})


async def upload_scene(req: Request):
    """ใช้ภาพของตัวเองแทนภาพที่ AI วาด"""
    j, err = _get(req.path_params["jid"])
    if err:
        return err
    form = await req.form(max_part_size=300 * 1024 ** 2)
    up = form.get("file")
    if up is None or not getattr(up, "filename", ""):
        return JSONResponse({"error": "เลือกรูปก่อน"}, status_code=400)
    i = int(_num(req.path_params["i"], 0))
    d = job_dir(j["id"]) / "scenes"
    d.mkdir(parents=True, exist_ok=True)
    v = 2
    while (d / f"scene_{i + 1:02}_v{v}.png").exists() or (d / f"scene_{i + 1:02}_v{v}.mp4").exists():
        v += 1
    name = f"scene_{i + 1:02}_v{v}.png"
    ext = Path(up.filename).suffix.lower()[:6]
    raw = d / f"upload_{uuid.uuid4().hex}{ext}"
    with open(raw, "wb") as f:
        shutil.copyfileobj(up.file, f, 1024 * 1024)
    is_vid = ext in (".mp4", ".mov", ".webm", ".m4v", ".3gp", ".mkv") or \
        str(getattr(up, "content_type", "") or "").startswith("video/")
    if is_vid:  # วิดีโอของตัวเอง → แปลงเป็นคลิปแทรกฉาก (ไม่เกิน 20 วิแรก)
        from starlette.concurrency import run_in_threadpool
        vname = name[:-4] + ".mp4"
        try:
            await run_in_threadpool(imagegen.normalize_video, raw, d / vname)
        except Exception:
            return JSONResponse({"error": "เปิดวิดีโอนี้ไม่ได้ ลองไฟล์ MP4"}, status_code=400)
        finally:
            raw.unlink(missing_ok=True)
        return JSONResponse({"img": vname})
    try:  # ย่อให้ด้านยาวไม่เกิน 2048 + แปลงเป็น PNG
        P.run(["ffmpeg", "-y", "-hide_banner", "-i", str(raw), "-frames:v", "1",
               "-vf", "scale='min(2048,iw)':-2", str(d / name)])
    except Exception:
        return JSONResponse({"error": "เปิดรูปนี้ไม่ได้ ลองใช้ไฟล์ JPG หรือ PNG"}, status_code=400)
    finally:
        raw.unlink(missing_ok=True)
    return JSONResponse({"img": name})


async def delete_job(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if j["status"] in ("analyzing", "rendering"):
        return JSONResponse({"error": "งานนี้กำลังทำอยู่"}, status_code=409)
    jobs.pop(jid, None)
    shutil.rmtree(job_dir(jid), ignore_errors=True)
    return JSONResponse({"ok": True})


LOGIN_HTML = """<!doctype html><html lang="th"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>สรุปคลิป</title>
<link rel="icon" href="/icon.svg?v=2" type="image/svg+xml"><link rel="icon" href="/favicon.ico?v=2" sizes="32x32"><link rel="apple-touch-icon" href="/icon-180.png?v=2"><meta name="theme-color" content="#ff5a36">
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f4f1ea;color:#1d1b17;
font:16px/1.6 system-ui,sans-serif}@media(prefers-color-scheme:dark){body{background:#161512;color:#efe9dd}}
form{width:min(340px,90vw);text-align:center}h1{font-size:28px;margin:0 0 4px}h1 span{color:#d9480f}
input{width:100%;box-sizing:border-box;font:600 28px monospace;letter-spacing:.4em;text-align:center;padding:14px;
border-radius:12px;border:1px solid #c9c1b1;margin:18px 0 12px;background:transparent;color:inherit}
button{width:100%;padding:14px;border:0;border-radius:12px;background:#d9480f;color:#fff;font:600 17px system-ui}
.e{color:#c92a2a;min-height:1.6em}</style></head><body><form method="post" action="login">
<h1>สรุป<span>คลิป</span></h1><div>แตะลิงก์ล่าสุดใน ntfy เพื่อเข้าได้เลย<br>หรือใส่รหัส PIN</div>
<input name="pin" inputmode="numeric" autocomplete="one-time-code" maxlength="12" autofocus required>
<div class="e">__ERR__</div><button>เข้าใช้งาน</button></form></body></html>"""


# 🔑 ลิงก์จาก ntfy: …/go#k=<กุญแจ>&j=<งาน> — ส่วนหลัง # เบราว์เซอร์ไม่ส่งไปที่ไหน หน้านี้อ่านเองแล้วแลกเป็นบัตรผ่าน
GO_HTML = """<!doctype html><html lang="th"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>สรุปคลิป</title><link rel="icon" href="/icon.svg?v=2" type="image/svg+xml">
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f4f4f6;color:#17181c;font:17px/1.6 system-ui,sans-serif;text-align:center}
a{color:#b3202a;display:inline-block;padding:12px}</style></head><body><div id="m">กำลังเปิด…</div><script>
(async () => {
  const h = new URLSearchParams(location.hash.slice(1)), j = h.get("j") || "";
  history.replaceState(null, "", "/go");
  let ok = false, net = false;
  try { ok = (await fetch("/login", {method: "POST", headers: {"X-Go": "1"}, body: new URLSearchParams({key: h.get("k") || ""})})).ok; } catch (e) { net = true; }
  if (ok) return location.replace(/^[0-9a-z]{6,20}$/.test(j) ? "/#" + j : "/");
  document.getElementById("m").innerHTML = net ? "ต่อคอมไม่ได้ ลองแตะลิงก์อีกครั้ง" : 'ลิงก์นี้เก่าแล้ว<br>แตะลิงก์ล่าสุดใน ntfy<br><a href="/">หรือใส่รหัส PIN</a>';
})();
</script></body></html>"""
_BAD_PIN = asyncio.Lock()


def _phone_link(url: str, jid: str = "") -> str:
    """ลิงก์ที่แตะแล้วเข้าได้เลย (ส่งเข้า ntfy ของบอสเท่านั้น ห้ามพิมพ์ลง log)"""
    return f"{url.rstrip('/')}/go#k={PHONE_KEY}" + (f"&j={jid}" if jid else "")


async def go_page(_: Request):
    return HTMLResponse(GO_HTML, headers={"Cache-Control": "no-store"})


async def login(req: Request):
    if req.method == "GET":
        return HTMLResponse(LOGIN_HTML.replace("__ERR__", ""))
    form = await req.form()
    key = str(form.get("key") or "")
    if key and hmac.compare_digest(key.encode(), PHONE_KEY.encode()):
        r = JSONResponse({"ok": True})
        r.set_cookie("sc_pin", PIN_TOKEN, max_age=30 * 86400, httponly=True, samesite="lax")
        return r
    if APP_PIN and hmac.compare_digest(str(form.get("pin") or "").strip().encode(), APP_PIN.encode()):
        r = RedirectResponse("./", status_code=303)
        r.set_cookie("sc_pin", PIN_TOKEN, max_age=30 * 86400, httponly=True, samesite="lax")
        return r
    async with _BAD_PIN:  # กันการเดารหัสรัวๆ (ยิงพร้อมกันหลายอันก็ต้องต่อคิว)
        await asyncio.sleep(1.5)
    return HTMLResponse(LOGIN_HTML.replace("__ERR__", "รหัสไม่ถูกต้อง"), status_code=401)


LAST_ACTIVITY = [time.time()]  # ครั้งล่าสุดที่มีคนเปิดใช้โปรแกรม (ไว้ปิด Colab อัตโนมัติเมื่อไม่มีใครใช้)


async def idle_status(_: Request):
    busy = any(j.get("status") in ("queued", "analyzing", "rendering")
               or "working" in ((j.get("capcut") or {}).get("status"), (j.get("fb") or {}).get("status"))
               for j in jobs.values())
    if busy:
        LAST_ACTIVITY[0] = time.time()  # งานที่กำลังทำอยู่ = ยังใช้งานอยู่
    return JSONResponse({"idle_seconds": int(time.time() - LAST_ACTIVITY[0]), "busy": busy})


async def alive(_: Request):
    """หน้าเว็บส่งมาเป็นระยะตอนผู้ใช้กำลังแก้บท/เลือกภาพ (ไม่มีคำขออื่น) → นับว่ายังใช้งานอยู่ ไม่ปิดเครื่อง"""
    return JSONResponse({"ok": True})


LOCAL_FREE = [False]  # คอมของบอสเอง: เปิดจากเครื่องนี้ไม่ต้องใส่ PIN (ใส่เฉพาะตอนเข้าจากมือถือผ่านลิงก์)
PHONE = {"url": "", "status": ""}


def _is_local(scope) -> bool:
    if not LOCAL_FREE[0] or (scope.get("client") or ("",))[0] not in ("127.0.0.1", "::1"):
        return False
    return not any(k in (b"cf-connecting-ip", b"x-forwarded-for", b"cf-ray") for k, _ in scope.get("headers", []))


def _phone_topic() -> str:
    """ช่องแจ้งลิงก์ประจำตัว (ntfy.sh) — สุ่มครั้งเดียวแล้วจำใน settings.txt · หน้า ntfy.sh/<ช่อง> = ที่ดูลิงก์ล่าสุดเสมอ"""
    t = (os.environ.get("PHONE_TOPIC") or "").strip()
    if t:
        return t
    import secrets
    t = "sarupclip-" + secrets.token_hex(8)
    os.environ["PHONE_TOPIC"] = t
    try:
        st = BASE / "settings.txt"
        txt = st.read_text(encoding="utf-8-sig") if st.exists() else ""
        txt = re.sub(r"(?m)^PHONE_TOPIC=.*$", f"PHONE_TOPIC={t}", txt) if re.search(r"(?m)^PHONE_TOPIC=", txt) \
            else txt.rstrip("\n") + f"\nPHONE_TOPIC={t}\n"
        st.write_text(txt, encoding="utf-8")
    except Exception:
        pass
    return t


def _notify_phone(url: str) -> None:
    """ส่งลิงก์ใหม่ไปที่หน้า ntfy.sh/<ช่อง> (บุ๊กมาร์กไว้ในมือถือ) — คอมรีสตาร์ต/ลิงก์เปลี่ยนตอนไม่อยู่บ้านก็รู้ลิงก์ใหม่"""
    import urllib.request
    link = _phone_link(url)
    try:
        req = urllib.request.Request(f"https://ntfy.sh/{_phone_topic()}", data=f"แตะเพื่อเปิดโปรแกรมสรุปคลิป (ไม่ต้องใส่รหัส): {link}".encode(),
                                     headers={"Title": "Sarup Clip link", "Click": link, "Tags": "iphone"})
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as e:
        print("  (ส่งลิงก์ไปหน้าแจ้งเตือนไม่ได้:", str(e)[:80], ")")


def _start_phone_link(port: int) -> None:
    """📱 ลิงก์เปิดโปรแกรมจากมือถือ (ที่ไหนก็ได้ ผ่าน Cloudflare) — หลุด/ดับ → เปิดใหม่ให้เอง"""
    import platform
    import subprocess
    import urllib.request
    tools = BASE / ".tools"
    tools.mkdir(exist_ok=True)
    win = os.name == "nt"
    exe = tools / ("cloudflared.exe" if win else "cloudflared")
    if not exe.exists():
        PHONE["status"] = "กำลังโหลดตัวทำลิงก์มือถือ (ครั้งแรกครั้งเดียว ~30MB)"
        arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "amd64"
        name = f"cloudflared-windows-{arch}.exe" if win else f"cloudflared-linux-{arch}"
        try:
            urllib.request.urlretrieve(f"https://github.com/cloudflare/cloudflared/releases/latest/download/{name}", exe)
            if not win:
                os.chmod(exe, 0o755)
        except Exception as e:
            exe.unlink(missing_ok=True)
            PHONE["status"] = f"โหลดตัวทำลิงก์มือถือไม่ได้: {str(e)[:100]}"
            print("  📱 " + PHONE["status"])
            return
    import phonelink as PL

    def on_url(url, new):
        PHONE["url"] = url
        if new:  # ลิงก์เดิมยังใช้ได้ (อัปเดต/เปิดโปรแกรมใหม่) → ไม่ต้องแจ้งซ้ำ
            _notify_phone(url)
        print(f"\n  📱 เปิดในมือถือ: {url}   (PIN {APP_PIN})\n     ลิงก์ล่าสุดดูได้เสมอที่ https://ntfy.sh/{_phone_topic()}\n")

    def on_status(t):
        PHONE["status"] = t
        if t != "พร้อม":
            PHONE["url"] = ""
    PL.run(exe, port, _TUNNEL, {"key": PHONE_KEY, "tok": PIN_TOKEN, "pin": _pin_sig(PIN_TOKEN)}, on_url, on_status)


def _startup_file() -> Path | None:
    appdata = os.environ.get("APPDATA")
    return Path(appdata) / "Microsoft/Windows/Start Menu/Programs/Startup/SarupClip.bat" if os.name == "nt" and appdata else None


def _write_startup(f: Path) -> None:
    bat = f'@echo off\r\ncd /d "{BASE}"\r\nstart "Sarup Clip" /min cmd /c run.bat\r\n'
    f.write_text(bat, encoding="ascii" if bat.isascii() else "mbcs")  # path ภาษาไทย → รหัสภาษาของ Windows (cmd อ่านได้)


def _fix_startup() -> None:
    """ย้ายโฟลเดอร์โปรแกรม (เช่น C: → D:) → ไฟล์เปิดเองตอนเปิดคอมยังชี้ที่เดิม: แก้ให้ชี้ที่อยู่ใหม่เอง"""
    f = _startup_file()
    try:
        if f and f.exists():
            old = f.read_bytes().decode("mbcs" if os.name == "nt" else "utf-8", errors="replace")
            if str(BASE) not in old:
                _write_startup(f)
                print(f"  ✓ อัปเดตการเปิดโปรแกรมเองตอนเปิดคอม → {BASE}")
    except Exception as e:
        print("  แก้ไฟล์เปิดเองตอนเปิดคอมไม่ได้:", e)


async def autostart(req: Request):
    """เปิดโปรแกรมเองทุกครั้งที่เปิดคอม/คอมรีสตาร์ต (ไฟล์ในโฟลเดอร์ Startup ของ Windows) — กดปิดได้"""
    f = _startup_file()
    if not f:
        return JSONResponse({"ok": False, "on": False, "error": "ใช้ได้เฉพาะคอม Windows"})
    if req.method == "POST":
        on = bool((await req.json()).get("on"))
        try:
            if on:
                _write_startup(f)
            else:
                f.unlink(missing_ok=True)
        except Exception as e:
            return JSONResponse({"ok": False, "on": f.exists(), "error": str(e)[:200]})
    return JSONResponse({"ok": True, "on": f.exists()})


POWER = {"pending": ""}  # "" | "after_jobs" | "now"


_SUBTASKS = ("capcut", "fb", "ccd", "cutcc", "retime", "sfoot", "simg", "review", "cut", "scut", "gshorts", "foot", "realst")


def _busy() -> bool:
    # รวมงานย่อย (ตัดต่อจากกระดานช็อต/Shorts/ฟุตเทจ ฯลฯ) — เดิมเช็กแค่ 2 อย่าง กด 🔄 ระหว่างตัดต่อ = งานหายเงียบ
    return any(j.get("status") in ("queued", "analyzing", "rendering")
               or any((j.get(k) or {}).get("status") == "working" for k in _SUBTASKS)
               for j in list(jobs.values()))


def _shutdown_now() -> None:
    import subprocess
    print("\n  ⏻ สั่งปิดคอมจากหน้าโปรแกรม — คอมจะปิดใน 60 วินาที (ยกเลิก: shutdown /a)\n")
    subprocess.run(["shutdown", "/s", "/t", "60", "/c", "Sarup Clip: shutting down in 60 seconds"], check=False)


def _shutdown_after_jobs() -> None:
    while POWER["pending"] == "after_jobs":
        if not _busy():
            time.sleep(20)  # เผื่องานถัดไปในคิวกำลังเริ่ม
            if not _busy() and POWER["pending"] == "after_jobs":
                POWER["pending"] = "now"
                _shutdown_now()
                return
        time.sleep(15)


def _self_update() -> dict:
    """ดึงเวอร์ชันใหม่จาก GitHub (update.py) → ลงไลบรารีใหม่ถ้ามี → เปิดโปรแกรมใหม่ในหน้าต่างใหม่ แล้วปิดตัวเดิม"""
    import subprocess
    import sys
    r = subprocess.run([sys.executable, str(BASE / "update.py")], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300, cwd=str(BASE))
    out = (r.stdout or "") + (r.stderr or "")
    print(out)
    if "อัปเดตแล้ว" not in out:
        msg = "เป็นเวอร์ชันล่าสุดแล้ว ✓" if "ล่าสุดแล้ว" in out else ("อัปเดตไม่ได้: " + out.strip()[-200:])
        return {"ok": True, "updated": False, "message": msg}
    if not (BASE / ".venv" / "installed.ok").exists():  # มีไลบรารีใหม่
        pip = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(BASE / "requirements.txt")],
                             capture_output=True, text=True, timeout=1500, cwd=str(BASE))
        if pip.returncode == 0 and (BASE / ".venv").is_dir():
            (BASE / ".venv" / "installed.ok").write_text("ok")

    def relaunch():
        time.sleep(1.5)  # ให้คำตอบส่งถึงมือถือก่อน
        # ตัวทำลิงก์มือถือทำงานต่อ → เปิดโปรแกรมใหม่แล้วใช้ลิงก์เดิม (phonelink.py)
        log = JOBS_DIR / "_relaunch.log"
        try:
            if os.name == "nt":
                # ไฟล์ .bat (ASCII ล้วน ใช้ path แบบสัมพัทธ์ ไม่มีภาษาไทย/เครื่องหมายคำพูดซ้อน) เปิดในหน้าต่างใหม่ที่ไม่ผูกกับตัวเดิม
                venv_py = BASE / ".venv" / "Scripts" / "python.exe"
                run = '"%~dp0.venv\\Scripts\\python.exe" app.py' if venv_py.exists() else "py -3 app.py"
                bat = BASE / "relaunch.bat"
                bat.write_bytes("\r\n".join(["@echo off", 'cd /d "%~dp0"', "title Sarup Clip", "echo Restarting Sarup Clip...",
                                              "timeout /t 4 /nobreak >nul", run, "pause", ""]).encode("ascii"))
                try:
                    os.startfile(str(bat))  # type: ignore[attr-defined]
                except Exception:
                    subprocess.Popen(["cmd.exe", "/c", "start", "Sarup Clip", str(bat)], cwd=str(BASE))
                try:  # ปิดหน้าต่างดำเดิม (run.bat) ไม่ให้ค้าง "Press any key" — เฉพาะถ้าตัวแม่เป็น cmd/python จริงๆ
                    name = subprocess.run(["tasklist", "/FI", f"PID eq {os.getppid()}", "/FO", "CSV", "/NH"],
                                          capture_output=True, text=True, timeout=10).stdout.lower()
                    if any(x in name for x in ('"cmd.exe"', '"python.exe"', '"py.exe"')):
                        subprocess.run(["taskkill", "/PID", str(os.getppid()), "/F"], capture_output=True, timeout=10)
                except Exception:
                    pass
            else:
                subprocess.Popen([sys.executable, "app.py"], cwd=str(BASE), start_new_session=True)
            log.write_text(time.strftime("%Y-%m-%d %H:%M:%S") + " relaunch ok\n", encoding="utf-8")
        except Exception as e:
            try:
                log.write_text(time.strftime("%Y-%m-%d %H:%M:%S") + f" relaunch FAILED: {e}\n", encoding="utf-8")
            except Exception:
                pass
            return  # เปิดตัวใหม่ไม่ได้ → ไม่ปิดตัวเดิม (ยังใช้งานต่อได้ ไม่หลุด)
        os._exit(0)
    threading.Thread(target=relaunch, daemon=True).start()
    return {"ok": True, "updated": True, "message": "อัปเดตแล้ว — กำลังเปิดโปรแกรมใหม่"}


async def power(req: Request):
    """⏻ ปิดคอมจากมือถือ (ก่อนกดปิดปลั๊กอัจฉริยะ) — ปิดเลย / ปิดเมื่องานเสร็จ / ยกเลิก"""
    if os.name != "nt":
        return JSONResponse({"ok": False, "pending": "", "error": "ปิดเครื่องได้เฉพาะคอม Windows"})
    if req.method == "POST":
        act = str((await req.json()).get("action") or "")
        if act == "cancel":
            import subprocess
            POWER["pending"] = ""
            subprocess.run(["shutdown", "/a"], check=False)
        elif act == "now":
            POWER["pending"] = "now"
            _shutdown_now()
        elif act == "restart":  # 🔄 รีสตาร์ทคอม → เปิดโปรแกรมเอง + อัปเดตจาก GitHub (ต้องติ๊ก "เปิดโปรแกรมเองทุกครั้งที่เปิดคอม")
            import subprocess
            POWER["pending"] = "restart"
            print("\n  🔄 สั่งรีสตาร์ทคอมจากหน้าโปรแกรม — รีสตาร์ทใน 15 วินาที (ยกเลิก: shutdown /a)\n")
            subprocess.run(["shutdown", "/r", "/t", "15", "/c", "Sarup Clip: restarting to update"], check=False)
        elif act == "update":  # 🔄 อัปเดตโปรแกรมเอง ไม่ต้องรีสตาร์ทคอม
            if _busy():
                return JSONResponse({"ok": False, "error": "มีงานกำลังทำอยู่ — รอให้เสร็จก่อนค่อยกดอัปเดต"})
            return JSONResponse(await asyncio.to_thread(_self_update))
        elif act == "after_jobs":
            if POWER["pending"] != "after_jobs":
                POWER["pending"] = "after_jobs"
                threading.Thread(target=_shutdown_after_jobs, daemon=True).start()
    return JSONResponse({"ok": True, "pending": POWER["pending"], "busy": _busy()})


async def phone_info(req: Request):
    if not PHONE["url"]:
        return JSONResponse({"url": "", "status": PHONE["status"] or "ปิดอยู่ (เปิดได้ใน settings.txt: PHONE_LINK=1)"})
    qr = ""
    try:
        import segno
        qr = segno.make(PHONE["url"], error="m").png_data_uri(scale=7, border=2)
    except Exception:
        pass
    inbox = f"https://ntfy.sh/{_phone_topic()}"
    try:
        import segno
        qr_inbox = segno.make(inbox, error="m").png_data_uri(scale=7, border=2)
    except Exception:
        qr_inbox = ""
    return JSONResponse({"url": PHONE["url"], "pin": APP_PIN, "qr": qr, "status": PHONE["status"],
                         "inbox": inbox, "qr_inbox": qr_inbox})


class PinGate:
    """ต้องใส่ PIN ก่อนใช้งาน (กันคนอื่นที่ได้ลิงก์ไป) + จดเวลาที่มีคนใช้งานล่าสุด"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/api/idle":
            return await self.app(scope, receive, send)  # ให้ตัวเฝ้าใน Colab ถามได้ (ไม่มีข้อมูลลับ)
        if scope["type"] == "http":
            LAST_ACTIVITY[0] = time.time()
        if scope["type"] != "http" or not APP_PIN or scope["path"] in ("/login", "/go", "/icon.svg", "/favicon.ico", "/icon-180.png") \
                or _is_local(scope):
            return await self.app(scope, receive, send)
        cookie = ""
        for k, v in scope.get("headers", []):
            if k == b"cookie":
                for part in v.decode("latin-1").split(";"):
                    name, _, val = part.strip().partition("=")
                    if name == "sc_pin":
                        cookie = val
        if cookie and hmac.compare_digest(cookie, PIN_TOKEN):
            return await self.app(scope, receive, send)
        if scope["path"].startswith("/api/"):
            resp = JSONResponse({"error": "ต้องใส่รหัส PIN ก่อน — รีเฟรชหน้าเว็บ"}, status_code=401)
        else:
            resp = HTMLResponse(LOGIN_HTML.replace("__ERR__", ""))
        await resp(scope, receive, send)


async def cancel_job(req: Request):
    jid = req.path_params["jid"]
    j, err = _get(jid)
    if err:
        return err
    if j.get("status") == "queued":
        save(jid, status="cancelled", message="ยกเลิกแล้ว", cancel=False)
    elif j.get("status") in ("analyzing", "rendering"):
        save(jid, cancel=True, message="กำลังยกเลิก…")
    return JSONResponse({"ok": True})


# ───────────────────────── 🎞️ ภาพนิ่ง → ภาพเคลื่อนไหว ─────────────────────────
MOTION_DIR = JOBS_DIR / "_motion"
motion_jobs: dict[str, dict] = {}
motion_exec = ThreadPoolExecutor(max_workers=1)  # เอฟเฟกต์กล้อง (CPU) ไม่ต้องรอคิวงานตัดต่อ
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".heic", ".heif", ".avif"}


def _motion_save(mid: str) -> None:
    m = motion_jobs[mid]
    (MOTION_DIR / mid / "job.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")


def do_motion(mid: str) -> None:
    m = motion_jobs[mid]
    d = MOTION_DIR / mid
    o = m["opts"]
    m["status"] = "working"
    for k, it in enumerate(m["items"]):
        def prog(msg, k=k):
            m["message"] = f"ภาพ {k + 1}/{len(m['items'])}: {msg}"
        it["status"] = "working"
        prog("เริ่ม")
        try:
            out = d / f"{Path(it['src']).stem}.mp4"
            r = MO.animate(d / it["src"], out, o["effect"], o["seconds"], o["aspect"], o["strength"],
                           o["loop"], o["gif"], prog)
            it.update(status="done", video=out.name, gif=out.with_suffix(".gif").name if o["gif"] else "",
                      effect=MO.EFFECTS.get(r["effect"], r["effect"]), note=r["note"], size=f"{r['width']}×{r['height']}")
        except Exception as e:
            traceback.print_exc()
            it.update(status="error", note=f"ทำไม่สำเร็จ: {str(e)[-300:]}")
        _motion_save(mid)
    if o["effect"] == "ai":
        MO.release_ai()  # คืนการ์ดจอให้งานวาดภาพ/ตัดต่อ
    m.update(status="done", message="")
    _motion_save(mid)


async def create_motion(req: Request):
    form = await req.form(max_files=30, max_part_size=40 * 1024 ** 2)
    ups = [u for u in form.getlist("images") if getattr(u, "filename", "")]
    if not ups:
        return JSONResponse({"error": "เลือกรูปก่อน"}, status_code=400)
    if len(ups) > 20:
        return JSONResponse({"error": "ทำได้ครั้งละไม่เกิน 20 รูป"}, status_code=400)
    effect = str(form.get("effect") or "auto")
    if effect not in MO.EFFECTS:
        effect = "auto"
    aspect = str(form.get("aspect") or "original")
    opts = {"effect": effect, "seconds": min(6.0, max(1.0, _num(form.get("seconds"), 2))),
            "aspect": aspect if aspect in MO.ASPECTS else "original",
            "strength": str(form.get("strength") or "normal") if form.get("strength") in MO.STRENGTH else "normal",
            "loop": _bool(form.get("loop"), False), "gif": _bool(form.get("gif"), False)}
    mid = uuid.uuid4().hex[:10]
    d = MOTION_DIR / mid
    d.mkdir(parents=True, exist_ok=True)
    items = []
    for i, up in enumerate(ups):
        ext = Path(up.filename).suffix.lower()
        if ext not in IMG_EXT:
            continue
        name = f"img{i + 1:02}{ext}"
        with open(d / name, "wb") as f:
            shutil.copyfileobj(up.file, f, 1024 * 1024)
        if ext in (".heic", ".heif", ".avif", ".gif", ".webp", ".bmp"):  # แปลงเป็น PNG ให้ PIL เปิดได้แน่นอน
            try:
                P.run(["ffmpeg", "-y", "-hide_banner", "-i", str(d / name), "-frames:v", "1", str(d / f"img{i + 1:02}.png")])
                (d / name).unlink(missing_ok=True)
                name = f"img{i + 1:02}.png"
            except Exception:
                pass
        items.append({"src": name, "title": Path(up.filename).stem[:60], "status": "queued"})
    if not items:
        return JSONResponse({"error": "ไฟล์ต้องเป็นรูปภาพ (JPG, PNG, WEBP …)"}, status_code=400)
    motion_jobs[mid] = {"id": mid, "status": "queued", "message": "รอคิว…", "opts": opts, "items": items,
                        "created": time.time()}
    _motion_save(mid)
    # AI ใช้การ์ดจอ → เข้าคิวเดียวกับงานตัดต่อ (ไม่แย่งการ์ดจอกัน) · เอฟเฟกต์กล้องทำได้ทันที
    (executor if effect == "ai" else motion_exec).submit(do_motion, mid)
    return JSONResponse({"id": mid})


async def get_motion(req: Request):
    m = motion_jobs.get(req.path_params["mid"])
    if not m:
        return JSONResponse({"error": "ไม่พบงานนี้"}, status_code=404)
    return JSONResponse(m)


async def motion_file(req: Request):
    mid, name = req.path_params["mid"], req.path_params["name"]
    if mid not in motion_jobs or not re.fullmatch(r"[\w\-]+\.(mp4|gif|png|jpe?g|webp|bmp)", name):
        return JSONResponse({"error": "ไม่พบไฟล์"}, status_code=404)
    f = MOTION_DIR / mid / name
    if not f.exists():
        return JSONResponse({"error": "ไม่พบไฟล์"}, status_code=404)
    dl = req.query_params.get("dl")
    return FileResponse(f, filename=f"motion_{name}" if dl else None)


def load_motion() -> None:
    for f in MOTION_DIR.glob("*/job.json") if MOTION_DIR.exists() else []:
        try:
            m = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if m.get("status") in ("queued", "working"):
            m.update(status="done", message="")
            for it in m["items"]:
                if it.get("status") in ("queued", "working"):
                    it.update(status="error", note="ถูกหยุดเพราะปิดโปรแกรมระหว่างทำ")
        motion_jobs[m["id"]] = m


load_motion()


load_existing()


def _keep_awake() -> None:
    """Windows: ระหว่างมีงานทำอยู่ ห้ามคอมเข้าโหมดพัก (Sleep) — ปิดแท็บ/ปิดจอไปได้ งานยังทำต่อ
    (จอดับได้ตามปกติ แต่เครื่องไม่หลับ) งานเสร็จหมดแล้วคืนค่าให้พักได้ตามปกติ"""
    if os.name != "nt":
        return
    import ctypes
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
    awake = False
    while True:
        try:
            busy = _busy() or \
                any(m.get("status") in ("queued", "working") for m in list(motion_jobs.values()))
            if busy != awake:
                ctypes.windll.kernel32.SetThreadExecutionState(
                    ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if busy else 0))
                awake = busy
                print("มีงานกำลังทำ — กันคอมเข้าโหมดพัก" if busy else "งานเสร็จหมดแล้ว — คอมพักได้ตามปกติ")
        except Exception:
            pass
        time.sleep(20)


threading.Thread(target=_keep_awake, daemon=True).start()
for _f in BATCH_DIR.glob("*.json") if BATCH_DIR.exists() else []:
    try:
        _b = json.loads(_f.read_text(encoding="utf-8"))
        batches[_b["id"]] = _b
    except Exception:
        pass
async def eleven_key(req: Request):
    """🎤 ใส่/ลบคีย์ ElevenLabs จากหน้าโปรแกรม → ทดสอบคีย์ + บอกเครดิตที่เหลือ"""
    body = await req.json()
    key = "".join(str(body.get("key") or "").split()).strip("\"'")
    keys = {}
    try:
        keys = json.loads(KEYS_FILE.read_text("utf-8"))
    except Exception:
        pass
    if not key:
        os.environ.pop("ELEVENLABS_API_KEY", None)
        keys.pop("ELEVENLABS_API_KEY", None)
        KEYS_FILE.write_text(json.dumps(keys), "utf-8")
        return JSONResponse({"ok": True, "voices": P.voice_list()})
    old = os.environ.get("ELEVENLABS_API_KEY")
    os.environ["ELEVENLABS_API_KEY"] = key
    V._eleven_cache.clear()
    V.reset()
    try:
        try:
            sub = json.loads(await asyncio.to_thread(V._eleven, "/user/subscription", None, 20))
        except Exception as e1:  # คีย์จำกัดสิทธิ์ (ไม่ได้เปิด User) → ลองดึงรายชื่อเสียงแทน
            if getattr(e1, "code", 0) not in (401, 403):
                raise
            await asyncio.to_thread(V._eleven, "/voices", None, 20)
            sub = {}
    except Exception as e:
        if old:
            os.environ["ELEVENLABS_API_KEY"] = old
        else:
            os.environ.pop("ELEVENLABS_API_KEY", None)
        return JSONResponse({"error": f"คีย์ใช้ไม่ได้: {str(e)[:200]}"}, status_code=400)
    keys["ELEVENLABS_API_KEY"] = key
    KEYS_FILE.write_text(json.dumps(keys), "utf-8")
    left = int(sub.get("character_limit") or 0) - int(sub.get("character_count") or 0) if sub else None
    voices = await asyncio.to_thread(P.voice_list)
    return JSONResponse({"ok": True, "tier": sub.get("tier", ""), "left": left, "voices": voices})


async def eleven_info(req: Request):
    if not V.eleven_ready():
        return JSONResponse({"ready": False})
    try:
        sub = json.loads(await asyncio.to_thread(V._eleven, "/user/subscription", None, 20))
        return JSONResponse({"ready": True, "tier": sub.get("tier", ""),
                             "left": int(sub.get("character_limit") or 0) - int(sub.get("character_count") or 0)})
    except Exception as e:
        return JSONResponse({"ready": True, "error": str(e)[:200]})


async def paxa_key(req: Request):
    """🇹🇭 ใส่/ลบคีย์ Paxa Labs จากหน้าโปรแกรม → ทดสอบด้วยเสียงสั้นๆ (ใช้เครดิตราว 0.1)"""
    body = await req.json()
    key = "".join(str(body.get("key") or "").split()).strip("\"'")
    keys = {}
    try:
        keys = json.loads(KEYS_FILE.read_text("utf-8"))
    except Exception:
        pass
    if not key:
        os.environ.pop("PAXA_API_KEY", None)
        keys.pop("PAXA_API_KEY", None)
        KEYS_FILE.write_text(json.dumps(keys), "utf-8")
        return JSONResponse({"ok": True, "voices": P.voice_list()})
    old = os.environ.get("PAXA_API_KEY")
    os.environ["PAXA_API_KEY"] = key
    V.reset()
    try:
        await asyncio.to_thread(V._paxa, {"text": "ทดสอบ", "voice": V.PAXA_VOICES[0][0], "model": V.PAXA_MODEL}, 30)
    except Exception as e:
        if old:
            os.environ["PAXA_API_KEY"] = old
        else:
            os.environ.pop("PAXA_API_KEY", None)
        code = getattr(e, "code", 0)
        why = ("เครดิตหมด" if code == 402 else "คีย์ไม่ถูกต้อง" if code == 401 else str(e)[:200])
        return JSONResponse({"error": f"คีย์ Paxa ใช้ไม่ได้: {why}"}, status_code=400)
    keys["PAXA_API_KEY"] = key
    KEYS_FILE.write_text(json.dumps(keys), "utf-8")
    return JSONResponse({"ok": True, "voices": await asyncio.to_thread(P.voice_list)})


async def tmdb_key(req: Request):
    """🎬 ใส่/ลบคีย์ TMDB (ภาพจากหนัง/ซีรีส์) · GET = ใส่แล้วหรือยัง (ไม่ส่งคีย์กลับ)"""
    if req.method == "GET":
        return JSONResponse({"ready": bool(SR.tmdb_key()), "notice": SR.TM_NOTICE})
    key = "".join(str((await req.json()).get("key") or "").split()).strip("\"'")
    try:
        keys = json.loads(KEYS_FILE.read_text("utf-8"))
    except Exception:
        keys = {}
    if key:
        try:
            await asyncio.to_thread(SR.tmdb_check, key)
        except Exception as e:
            why = "คีย์นี้ใช้ไม่ได้ ลองก๊อปใหม่ทั้งบรรทัด" if getattr(e, "code", 0) == 401 else "ต่อ TMDB ไม่ได้ตอนนี้ ลองใหม่อีกครั้ง"
            return JSONResponse({"error": why}, status_code=400)
        os.environ["TMDB_API_KEY"] = keys["TMDB_API_KEY"] = key
    else:
        os.environ.pop("TMDB_API_KEY", None)
        keys.pop("TMDB_API_KEY", None)
    KEYS_FILE.write_text(json.dumps(keys), "utf-8")
    return JSONResponse({"ok": True, "ready": bool(key)})


async def paxa_info(req: Request):
    return JSONResponse({"ready": V.paxa_ready()})


IDEA_CATS = {"random": "สุ่มหลากหลายแนว", "mystery": "ปริศนา/เรื่องลึกลับที่ยังไม่มีคำตอบ",
             "history": "ประวัติศาสตร์/เหตุการณ์จริงที่คนไม่ค่อยรู้", "science": "วิทยาศาสตร์/ร่างกายมนุษย์ที่น่าทึ่ง",
             "space": "อวกาศ/จักรวาล", "animal": "สัตว์และธรรมชาติแปลกๆ", "tech": "สิ่งประดิษฐ์/เทคโนโลยี/ที่มาของสิ่งของ",
             "people": "บุคคลจริงที่มีชีวิตเหลือเชื่อ", "disaster": "ภัยพิบัติ/อุบัติเหตุครั้งประวัติศาสตร์"}

IDEA_PROMPT = """คุณเป็นทีมคิดคอนเทนต์ของช่อง YouTube ไทยชื่อ "Wait What!" (แนว: เรื่องจริงที่น่าทึ่ง ปริศนา ประวัติศาสตร์
วิทยาศาสตร์ — ดูแล้วต้องร้อง "เดี๋ยวนะ อะไรนะ!") คิดหัวข้อคลิปใหม่ {n} เรื่อง หมวด: {cat}
รูปแบบคลิป: {fmt}

เงื่อนไข:
- เป็นเรื่องจริง ตรวจสอบได้ และมีบทความใน Wikipedia ภาษาอังกฤษ (ต้องให้ชื่อบทความที่มีอยู่จริง)
- คนไทยทั่วไปไม่ค่อยรู้ แต่ฟังชื่อแล้วอยากรู้ทันที มีจุดหักมุมหรือรายละเอียดที่น่าทึ่ง
- หลากหลาย ไม่ซ้ำแนวกันเอง และห้ามซ้ำ/คล้ายหัวข้อที่ช่องทำไปแล้วด้านล่าง
- หลีกเลี่ยง: การเมืองปัจจุบัน ศาสนา เรื่องเศร้าที่เพิ่งเกิด เนื้อหารุนแรงโจ่งแจ้ง ตัวละครหนัง/การ์ตูนที่มีลิขสิทธิ์
หัวข้อที่ทำไปแล้ว (ห้ามซ้ำ): {done}

ตอบ JSON อย่างเดียว: {{"ideas": [{{"topic": "หัวข้อภาษาไทยสั้นๆ น่าคลิก", "wiki": "ชื่อบทความ Wikipedia ภาษาอังกฤษ",
 "hook": "ประโยคเปิดคลิปที่ทำให้คนหยุดดู"}}]}}"""


async def ideas(req: Request):
    """🎲 AI คิดหัวข้อคลิปให้ (ไม่ซ้ำกับที่เคยทำ) → ใช้กับ 🔎 พิมพ์แค่หัวข้อ ทำคลิปต่อได้ทันที"""
    body = await req.json()
    prov = str(body.get("provider") or "gemini")
    if prov == "none" or not provider_available(prov):
        return JSONResponse({"error": "ให้ AI คิดหัวข้อต้องใช้ Gemini (ฟรี) หรือ Claude — เลือกที่ \"ใช้อะไรสรุปเนื้อหา\""},
                            status_code=400)
    n = max(1, min(10, int(_num(body.get("count"), 3))))
    cat = IDEA_CATS.get(str(body.get("category") or "random"), IDEA_CATS["random"])
    fmt = "คลิปยาว 5-15 นาที (เรื่องต้องมีรายละเอียดพอเล่ายาว)" if body.get("longform") else "Shorts 30-60 วินาที"
    done = [re.sub(r"^[🔎📺\s]+", "", str(j.get("name") or "")) for j in sorted(jobs.values(), key=lambda j: -j.get("created", 0))]
    done = ", ".join(dict.fromkeys(d[:50] for d in done if d))[:2500] or "(ยังไม่มี)"
    try:
        raw = await asyncio.to_thread(P.ask_ai, prov, IDEA_PROMPT.format(n=n, cat=cat, fmt=fmt, done=done))
        got = P._parse_json(raw).get("ideas") or []
    except Exception as e:
        return JSONResponse({"error": f"AI คิดหัวข้อไม่สำเร็จ: {str(e)[:200]}"}, status_code=500)
    out = []
    for it in got[:n]:
        t = P.clean_text(str((it or {}).get("topic") or ""))[:80]
        w = str((it or {}).get("wiki") or "").strip()[:80]
        if t:
            out.append({"topic": t, "wiki": w, "hook": P.clean_text(str(it.get("hook") or ""))[:140]})
    if not out:
        return JSONResponse({"error": "AI ไม่ได้ส่งหัวข้อกลับมา ลองอีกครั้ง"}, status_code=500)
    return JSONResponse({"ideas": out})


def _quiet_resets() -> None:
    """มือถือตัดการเชื่อมต่อกลางคัน (ปิดแอป/สลับเน็ต) → Windows พ่น ConnectionResetError ยาวเหยียดใน log ทุกครั้ง
    ไม่กระทบงาน → ไม่ต้องพิมพ์ (เดิมปนรายงาน 📋 จนหา error จริงยาก)"""
    import asyncio
    loop = asyncio.get_running_loop()
    default = loop.get_exception_handler()

    def handler(lp, ctx):
        if isinstance(ctx.get("exception"), (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        if default:
            default(lp, ctx)
        else:
            lp.default_exception_handler(ctx)
    loop.set_exception_handler(handler)


from contextlib import asynccontextmanager


def _get_depth() -> None:
    """🧊 โหลดตัวเสริมภาพมีมิติครั้งเดียว (~100 MB) เบื้องหลัง · มีแล้ว/ปิดไว้/ไม่มีการ์ดจอ = ไม่โหลด"""
    time.sleep(25)
    try:
        import smart as SM
        if not AT.have("depth") and _prefs().get("depth", True) and SM.status()["ready"]:
            AT.install(["depth"])
    except Exception as e:
        print("โหลดตัวเสริมภาพมีมิติไม่ได้:", str(e)[-120:])


@asynccontextmanager
async def _lifespan(_app):
    try:
        _quiet_resets()
    except Exception:
        pass
    threading.Thread(target=_get_depth, daemon=True).start()
    yield


app = Starlette(routes=[
    Route("/login", login, methods=["GET", "POST"]),
    Route("/go", go_page, methods=["GET"]),
    Route("/api/idle", idle_status),
    Route("/api/alive", alive),
    Route("/api/jobs/{jid}/cancel", cancel_job, methods=["POST"]),
    Route("/", index),
    Route("/icon.svg", site_icon),
    Route("/favicon.ico", site_icon),
    Route("/icon-180.png", site_icon),
    Route("/gfx/{name}.jpg", gfx_preview),
    Route("/nx/{name}", nx_file),
    Route("/api/config", config),
    Route("/api/jobs", list_jobs, methods=["GET"]),
    Route("/api/jobs", create_job, methods=["POST"]),
    Route("/api/ideas", ideas, methods=["POST"]),
    Route("/api/eleven", eleven_key, methods=["POST"]),
    Route("/api/eleven", eleven_info, methods=["GET"]),
    Route("/api/paxa", paxa_key, methods=["POST"]),
    Route("/api/tmdb", tmdb_key, methods=["GET", "POST"]),
    Route("/api/paxa", paxa_info, methods=["GET"]),
    Route("/api/sfxlib/file", sfxlib_file, methods=["GET"]),
    Route("/api/sound/preview", sound_preview, methods=["GET"]),
    Route("/api/sfxlib", sfxlib_api, methods=["GET", "POST", "DELETE"]),
    Route("/api/uploads", start_upload, methods=["POST"]),
    Route("/api/uploads/{uid}", put_chunk, methods=["PUT"]),
    Route("/api/jobs/{jid}", get_job, methods=["GET"]),
    Route("/api/jobs/{jid}", delete_job, methods=["DELETE"]),
    Route("/api/jobs/{jid}/render", render_job, methods=["POST"]),
    Route("/api/jobs/{jid}/checked", scenes_checked, methods=["POST"]),
    Route("/api/jobs/{jid}/post", regen_post, methods=["POST"]),
    Route("/api/jobs/{jid}/source", source_video),
    Route("/api/jobs/{jid}/output", output_video),
    Route("/api/jobs/{jid}/thumb.jpg", thumb_image),
    Route("/api/jobs/{jid}/cover_{n}.jpg", cover_image),
    Route("/api/jobs/{jid}/cover", pick_cover, methods=["POST"]),
    Route("/api/jobs/{jid}/cover_custom", cover_custom, methods=["POST"]),
    Route("/api/jobs/{jid}/scenes/{name}", scene_image),
    Route("/api/jobs/{jid}/scenes/{i}/regen", regen_scene, methods=["POST"]),
    Route("/api/jobs/{jid}/scenes/{i}/upload", upload_scene, methods=["POST"]),
    Route("/api/jobs/{jid}/scenes/{i}/photos", photo_scene, methods=["POST"]),
    Route("/api/jobs/{jid}/scenes-rank", rank_scenes, methods=["POST"]),
    Route("/api/jobs/{jid}/scenes/{i}/smart", smart_scene, methods=["POST"]),
    Route("/api/jobs/{jid}/scenes/{i}/ref", ref_scene, methods=["POST"]),
    Route("/api/jobs/{jid}/scenes/{i}/videos", video_scene, methods=["POST"]),
    Route("/api/assets", list_assets, methods=["GET"]),
    Route("/api/musicuse", music_use_api),
    Route("/api/musiclib", musiclib_api, methods=["GET", "POST"]),
    Route("/api/motion", create_motion, methods=["POST"]),
    Route("/api/jobs/{jid}/retry", retry_job, methods=["POST"]),
    Route("/api/motion/{mid}", get_motion),
    Route("/api/motion/{mid}/{name}", motion_file),
    Route("/api/voices", upload_voice, methods=["POST"]),
    Route("/api/voices/{name}", delete_voice, methods=["DELETE"]),
    Route("/api/voices/{name}/sample", voice_sample),
    Route("/api/voice-preview", preview_voice, methods=["POST"]),
    Route("/api/voice-preview/{name}", voice_preview_file),
    Route("/api/assets", upload_asset, methods=["POST"]),
    Route("/api/assets/{kind}/{name}", get_asset),
    Route("/api/batches", create_batch, methods=["POST"]),
    Route("/api/batches/{bid}", get_batch),
    Route("/api/jobs/{jid}/capcut", capcut_export, methods=["POST"]),
    Route("/api/jobs/{jid}/facebook", facebook_export, methods=["POST"]),
    Route("/api/jobs/{jid}/files/{name}", shot_file),
    Route("/api/jobs/{jid}/ccdraft", ccdraft_export, methods=["POST"]),
    Route("/api/jobs/{jid}/cutcc", cutcc_export, methods=["POST"]),
    Route("/api/jobs/{jid}/retime", retime_shots, methods=["POST"]),
    Route("/api/smart", smart_status, methods=["GET", "POST"]),
    Route("/api/eyes", eyes_api, methods=["GET", "POST"]),
    Route("/api/pron", pron_api, methods=["GET", "POST"]),
    Route("/api/jobs/{jid}/revoice", revoice_api, methods=["POST"]),
    Route("/api/jobs/{jid}/rep/{name}", rep_file_api),
    Route("/api/speakable", speakable_api, methods=["POST"]),
    Route("/api/post/ideas", post_ideas, methods=["POST"]),
    Route("/api/post/write", post_write, methods=["POST"]),
    Route("/api/post/evergreen", post_evergreen, methods=["POST"]),
    Route("/api/post/images", post_images, methods=["POST"]),
    Route("/api/post/poster", post_poster, methods=["POST"]),
    Route("/api/post/img/{d}/{name}", post_img),
    Route("/api/jobs/{jid}/autocut", autocut_export, methods=["POST"]),
    Route("/api/jobs/{jid}/autoshorts", autoshorts_export, methods=["POST"]),
    Route("/api/jobs/{jid}/gshorts", game_shorts_export, methods=["POST"]),
    Route("/api/storage", storage_api, methods=["GET", "POST"]),
    Route("/api/jobs/{jid}/music", music_api, methods=["POST"]),
    Route("/api/jobs/{jid}/shots/{idx}/look", shot_look, methods=["POST"]),
    Route("/api/jobs/{jid}/overlays", overlays_api, methods=["GET", "POST"]),
    Route("/api/jobs/{jid}/shotsback", shots_back_api, methods=["POST"]),
    Route("/api/jobs/{jid}/imgchk", imgchk_api, methods=["POST"]),
    Route("/api/jobs/{jid}/pics", pics_api, methods=["GET", "POST"]),
    Route("/api/jobs/{jid}/real", real_api, methods=["GET", "POST"]),
    Route("/api/jobs/{jid}/real/prev.mp4", real_prev),
    Route("/api/jobs/{jid}/alts/{name}", alt_file),
    Route("/api/jobs/{jid}/live", live_api),
    Route("/api/jobs/{jid}/live/{lid}.mp4", live_prev),
    Route("/api/scenesound/{code}", scene_sound_api, methods=["POST"]),
    Route("/api/jobs/{jid}/edl", edl_api, methods=["GET", "POST"]),
    Route("/api/gfx3d/preview", gfx_preview_api, methods=["POST"]),
    Route("/api/sfx/{name}", sfx_preview, methods=["GET"]),
    Route("/emoji/{name}.png", emoji_png, methods=["GET"]),
    Route("/api/jobs/{jid}/musicfind", musicfind_api, methods=["POST"]),
    Route("/api/jobs/{jid}/report", report_api),
    Route("/api/aitools", aitools_api, methods=["GET", "POST"]),
    Route("/api/selftest", selftest_api, methods=["POST"]),
    Route("/api/ytmusic", ytmusic_api, methods=["GET", "POST"]),
    Route("/api/prefs", prefs_api, methods=["GET", "POST"]),
    Route("/api/assets/{kind}/{name}", delete_asset, methods=["DELETE"]),
    Route("/api/jobs/{jid}/footage", footage_export, methods=["POST"]),
    Route("/api/jobs/{jid}/storyfoot", story_foot_api, methods=["POST"]),
    Route("/api/jobs/{jid}/storyimgfix", story_imgfix_api, methods=["POST"]),
    Route("/api/jobs/{jid}/review", review_api, methods=["POST"]),
    Route("/api/jobs/{jid}/review/fix", review_fix, methods=["POST"]),
    Route("/api/jobs/{jid}/review/rerender", review_rerender, methods=["POST"]),
    Route("/api/yt", yt_api, methods=["GET", "POST"]),
    Route("/api/thumb/idea", thumb_idea, methods=["POST"]),
    Route("/api/thumb/three", thumb_three, methods=["GET", "POST"]),
    Route("/api/scriptcheck", scriptcheck_api, methods=["GET", "POST"]),
    Route("/api/thumb/upload", thumb_upload, methods=["POST"]),
    Route("/api/thumb/tprompt", thumb_tprompt, methods=["POST"]),
    Route("/api/thumb/make", thumb_make, methods=["POST"]),
    Route("/api/thumb/img/{name}", thumb_img),
    Route("/api/yt/connect", yt_connect),
    Route("/api/yt/callback", yt_callback),
    Route("/api/jobs/{jid}/shots/{idx:int}/own", shot_own, methods=["POST", "DELETE"]),
    Route("/api/jobs/{jid}/ownpool", own_pool),
    Route("/api/jobs/{jid}/visall", visall_api, methods=["POST"]),
    Route("/api/jobs/{jid}/redo", redo_long, methods=["POST"]),
    Route("/api/jobs/{jid}/ownmatch", own_rematch, methods=["POST"]),
    Route("/api/jobs/{jid}/own/{name}", own_file),
    Route("/api/phone", phone_info),
    Route("/api/autostart", autostart, methods=["GET", "POST"]),
    Route("/api/power", power, methods=["GET", "POST"]),
    Route("/api/jobs/{jid}/facebook.mp4", facebook_file),
    Route("/api/jobs/{jid}/capcut.zip", capcut_zip),
    Route("/api/jobs/{jid}/capcut/{name}", capcut_file),
], lifespan=_lifespan)
app = PinGate(app)

def _fetch_fonts() -> None:
    """ฟอนต์ไทย Kanit สำหรับซับ/หัวข้อ (โหลดครั้งแรกครั้งเดียว ~400KB) — โหลดไม่ได้ก็ใช้ฟอนต์ในเครื่องแทน"""
    import urllib.request
    fd = P.FONT_DIR
    fd.mkdir(parents=True, exist_ok=True)
    for w in ("Bold", "SemiBold", "Regular", "Black"):  # Black = ตัวหนาพิเศษสำหรับข้อความบนปก
        f = fd / f"Kanit-{w}.ttf"
        if not f.exists():
            try:
                urllib.request.urlretrieve(f"https://github.com/google/fonts/raw/main/ofl/kanit/Kanit-{w}.ttf", f)
            except Exception as e:
                print(f"  (โหลดฟอนต์ Kanit ไม่ได้: {e} — ใช้ฟอนต์ไทยในเครื่องแทน)")
                f.unlink(missing_ok=True)
                return


def _no_quickedit() -> None:
    """Windows: ปิดโหมด "Select" ของหน้าต่างดำ — เผลอคลิกในหน้าต่างแล้วโปรแกรมหยุดทำงานทั้งหมดจนกว่าจะกด Esc"""
    if os.name != "nt":
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-10)  # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            k.SetConsoleMode(h, (mode.value & ~0x0040) | 0x0080)  # ปิด QUICK_EDIT · เปิด EXTENDED_FLAGS
    except Exception:
        pass


class _LogTee:
    """📝 ข้อความในหน้าต่างดำ → เก็บลง jobs/_log.txt ด้วย (มีเวลาทุกบรรทัด · ปิดบังคีย์/PIN · เกิน 2 MB เก็บไฟล์เก่าไว้ 1 ไฟล์)
    ให้ Claude อ่านสาเหตุ error/ความช้าจริงได้เอง ไม่ต้องเดา"""
    MAX = 2_000_000

    def __init__(self, orig, path: Path, lock: threading.Lock):
        self.orig, self.path, self.lock, self.bol = orig, path, lock, True

    @staticmethod
    def _mask(s: str) -> str:
        for k, v in os.environ.items():
            if v and len(v) >= 4 and re.search(r"KEY|TOKEN|SECRET|PIN|PASS|TOPIC", k):
                s = s.replace(v, "•••")
        return re.sub(r"AIza[0-9A-Za-z_\-]{20,}|sk-[A-Za-z0-9_\-]{16,}", "•••", s)

    def write(self, s):
        try:
            n = self.orig.write(s) if self.orig else len(s)
        except Exception:
            n = len(s)
        try:
            with self.lock:
                out = []
                for part in self._mask(str(s)).splitlines(keepends=True):
                    if self.bol and part.strip():
                        out.append(time.strftime("%H:%M:%S ") + part)
                    else:
                        out.append(part)
                    self.bol = part.endswith("\n")
                if out:
                    if self.path.exists() and self.path.stat().st_size > self.MAX:
                        self.path.replace(self.path.with_name("_log_old.txt"))
                    with open(self.path, "a", encoding="utf-8", errors="replace") as f:
                        f.write("".join(out))
        except Exception:
            pass
        return n

    def flush(self):
        try:
            if self.orig:
                self.orig.flush()
        except Exception:
            pass

    def __getattr__(self, name):
        return getattr(self.orig, name)


def _start_log() -> None:
    import sys
    try:
        p = JOBS_DIR / "_log.txt"
        lock = threading.Lock()
        sys.stdout = _LogTee(sys.stdout, p, lock)
        sys.stderr = _LogTee(sys.stderr, p, lock)
        print(f"\n===== เปิดโปรแกรม {time.strftime('%Y-%m-%d')} · เวอร์ชัน "
              f"{(BASE / '.version').read_text().strip()[:7] if (BASE / '.version').exists() else '?'} =====")
    except Exception as e:
        print("เปิดไฟล์ log ไม่ได้:", e)


if __name__ == "__main__":
    import uvicorn
    _start_log()
    _no_quickedit()
    _fix_startup()
    _fetch_fonts()

    def _auto_clean_loop():  # 💾 ลบไฟล์ต้นฉบับงานเก่าอัตโนมัติ (ถ้าเปิดไว้) ตอนเปิดโปรแกรม + ทุก 6 ชม.
        while True:
            try:
                auto_clean()
            except Exception as e:
                print("ล้างไฟล์เก่าไม่ได้:", e)
            for f in (ASSETS / "_yt").glob("*") if (ASSETS / "_yt").is_dir() else []:  # เพลงที่โหลดมาเลือกท่อน (ชั่วคราว)
                if time.time() - f.stat().st_mtime > 86400:
                    f.unlink(missing_ok=True)
            time.sleep(6 * 3600)
    threading.Thread(target=_auto_clean_loop, daemon=True).start()
    ok = [n for n, k in (("Gemini", "GEMINI_API_KEY"), ("Claude", "ANTHROPIC_API_KEY"), ("ElevenLabs", "ELEVENLABS_API_KEY"), ("Paxa", "PAXA_API_KEY"),
                         ("ภาพฟรี Pixabay/Pexels", "PEXELS_API_KEY")) if os.environ.get(k)]
    print("  คีย์ที่ใส่ไว้: " + (", ".join(ok) if ok else "ยังไม่มี (แก้ได้ในไฟล์ settings.txt)"))
    print("  การ์ดจอ: " + ("มี ✓" if P.has_gpu() else "ไม่มี (AI วาดภาพ/โคลนเสียงใช้ไม่ได้ ที่เหลือใช้ได้ปกติ)"))
    port = int(os.environ.get("PORT") or 8000)
    if not Path("/content").exists():  # คอมของบอส (ไม่ใช่ Colab)
        LOCAL_FREE[0] = True
        if (os.environ.get("PHONE_LINK") or "1").strip() not in ("0", "no", "off"):  # 📱 ใช้จากมือถือได้ทุกที่
            if not APP_PIN:  # ลิงก์มือถือต้องมี PIN กันคนอื่นเข้า → สุ่มให้แล้วจำไว้ใน settings.txt
                import secrets
                APP_PIN = f"{secrets.randbelow(9000) + 1000}"
                try:
                    st = BASE / "settings.txt"
                    txt = st.read_text(encoding="utf-8-sig") if st.exists() else ""
                    txt = re.sub(r"(?m)^APP_PIN=.*$", f"APP_PIN={APP_PIN}", txt) if re.search(r"(?m)^APP_PIN=", txt) \
                        else txt.rstrip("\n") + f"\nAPP_PIN={APP_PIN}\n"
                    st.write_text(txt, encoding="utf-8")
                except Exception:
                    pass
            threading.Thread(target=_start_phone_link, args=(port,), daemon=True).start()
    print(f"\n  เปิดเบราว์เซอร์ไปที่  http://localhost:{port}\n")
    uvicorn.run(app, host=os.environ.get("HOST") or "127.0.0.1", port=port, log_level="warning")
