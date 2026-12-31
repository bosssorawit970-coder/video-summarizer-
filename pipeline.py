"""
แกนประมวลผลของโปรแกรมสรุปคลิป
  1) ถอดเสียง   : faster-whisper
  2) สรุป/เลือกไฮไลต์ + เขียนบทพากย์ : Claude API / Ollama (ฟรี, ในเครื่อง) / ไม่ใช้ AI
  3) สร้างเสียงพากย์ : edge-tts (เสียงไทยของ Microsoft, ฟรี)
  4) ตัดต่อ     : ffmpeg (ตัดช่วง, ลดเสียงต้นฉบับ, ใส่เสียงพากย์, ซับไตเติล, เฟด, ต่อคลิป)
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Callable

Progress = Callable[[float, str], None]  # (0-100, ข้อความ)

THAI_VOICES = [
    {"id": "th-TH-PremwadeeNeural", "name": "เปรมวดี (หญิง)"},
    {"id": "th-TH-NiwatNeural", "name": "นิวัฒน์ (ชาย)"},
    {"id": "th-TH-AcharaNeural", "name": "อัจฉรา (หญิง)"},
]

DEFAULT_CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL") or "claude-sonnet-5-5"
DEFAULT_OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL") or "qwen2.5:7b"
AI_DIR = Path(os.environ.get("AI_DIR") or Path(os.environ.get("JOBS_DIR") or Path(__file__).resolve().parent / "jobs") / "_assets" / "_ai")  # โมเดลเสริมที่โหลดมา
OLLAMA_URL = os.environ.get("OLLAMA_URL") or "http://localhost:11434"


# ───────────────────────── ffmpeg helpers ─────────────────────────

def _to_nvenc(cmd: list[str]) -> list[str] | None:
    """แปลงคำสั่ง libx264 → h264_nvenc (การ์ดจอ NVIDIA เข้ารหัสเร็วกว่า CPU หลายเท่า)"""
    if "libx264" not in cmd or not _has_nvenc():
        return None
    out, crf, skip = [], 21, False
    for k, a in enumerate(cmd):
        if skip:
            skip = False
            continue
        if a in ("-preset", "-tune", "-crf") and k + 1 < len(cmd):
            if a == "-crf":
                try:
                    crf = int(float(cmd[k + 1]))
                except ValueError:
                    pass
            skip = True
            continue
        if a == "libx264":
            out[-1:] = ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "__CQ__", "-b:v", "0"]
            continue
        out.append(a)
    return [str(crf + 1) if a == "__CQ__" else a for a in out]


_nvenc_fail = 0


def run(cmd: list[str], cwd: str | Path | None = None, timeout: float | None = None) -> str:
    """timeout = เพดานเวลา (วินาที) เกินแล้วหยุดและแจ้งผิดพลาด (ไม่ค้างเป็นชั่วโมง)"""
    global _nvenc_fail
    nv, gone = _to_nvenc(cmd) if _nvenc_fail < 3 else None, False
    try:
        if nv:
            p = subprocess.run(nv, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
            if p.returncode == 0:
                _nvenc_fail = 0
                return p.stdout
            gone = True  # การ์ดจอเข้ารหัสไม่ได้ → ใช้ CPU
            print("เข้ารหัสด้วยการ์ดจอไม่ได้ ใช้ CPU แทน:", p.stderr.strip().splitlines()[-1:] if p.stderr else "")
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"ใช้เวลานานเกินเพดาน {int(timeout or 0) // 60} นาที — หยุดไว้ก่อน (ลองใหม่อีกครั้ง หรือส่งรายงานให้ Claude)")
    if gone and p.returncode == 0:  # CPU ทำได้แต่การ์ดจอทำไม่ได้ = ปัญหาที่การ์ดจอจริง · พลาด 3 ครั้งติดเลิกใช้ (เดิมไฟล์/โฟลเดอร์หายก็นับ → ทั้งวันทำด้วย CPU ช้าลง)
        _nvenc_fail += 1
    if p.returncode != 0:
        tail = "\n".join(p.stderr.strip().splitlines()[-15:])
        raise RuntimeError(f"คำสั่ง {cmd[0]} ล้มเหลว:\n{tail}")
    return p.stdout


_FF_MAJOR: int | None = None


def ffmpeg_major() -> int:
    global _FF_MAJOR
    if _FF_MAJOR is None:
        try:
            m = re.search(r"ffmpeg version \D*(\d+)", run(["ffmpeg", "-hide_banner", "-version"]))
            _FF_MAJOR = int(m.group(1)) if m else 0
        except Exception:
            _FF_MAJOR = 0
    return _FF_MAJOR


def filter_script_args(script: Path) -> list[str]:
    """ffmpeg 7+ ใช้ -/filter_complex <ไฟล์> (ffmpeg 8 ตัด -filter_complex_script ทิ้งแล้ว) · รุ่นเก่าใช้แบบเดิม"""
    return ["-/filter_complex", str(script)] if ffmpeg_major() >= 7 else ["-filter_complex_script", str(script)]


def _rate(r) -> float:
    try:
        a, b = str(r).split("/")
        return round(float(a) / float(b), 2) if float(b) else 0.0
    except (ValueError, TypeError):
        return 0.0


def game_fps(info: dict) -> int:
    """คลิปเกม: คงเฟรมเรตต้นฉบับ (สูงสุด 60) — 30fps ทำให้เกมเพลย์ดูกระตุก"""
    f = float(info.get("fps") or 0)
    return 60 if f >= 50 else 30


def free_file(f) -> None:
    """ลบไฟล์ชั่วคราว (Windows ยังล็อกอยู่ → ลองซ้ำ ลบไม่ได้ก็ไม่ล้มทั้งงาน)"""
    import time
    for _ in range(6):
        try:
            Path(f).unlink(missing_ok=True)
            return
        except OSError:
            time.sleep(0.4)
    print("ลบไฟล์ชั่วคราวไม่ได้:", Path(f).name)


def probe(path: str | Path) -> dict:
    out = run(["ffprobe", "-v", "error", "-show_entries",
               "format=duration:stream=codec_type,codec_name,width,height,pix_fmt,avg_frame_rate,r_frame_rate",
               "-of", "json", str(path)])
    data = json.loads(out)
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    return {
        "duration": float(data.get("format", {}).get("duration") or 0),
        "has_video": v is not None,
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "width": (v or {}).get("width"),
        "height": (v or {}).get("height"),
        "vcodec": (v or {}).get("codec_name"),
        "pix_fmt": (v or {}).get("pix_fmt"),
        "fps": _rate((v or {}).get("avg_frame_rate")) or _rate((v or {}).get("r_frame_rate")),
        "acodec": next((x.get("codec_name") for x in streams if x.get("codec_type") == "audio"), None),
    }


def download_url(url: str, outdir: Path, progress: Progress) -> tuple[Path, str]:
    """ดาวน์โหลดวิดีโอจากลิงก์ (YouTube, TikTok, Facebook, IG, X ฯลฯ) ด้วย yt-dlp"""
    import yt_dlp

    def hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            if total:
                progress(min(99, done / total * 100),
                         f"กำลังดาวน์โหลดวิดีโอ {done / 1048576:.0f}/{total / 1048576:.0f} MB")
        elif d.get("status") == "finished":
            progress(99, "ดาวน์โหลดเสร็จ กำลังรวมไฟล์")

    opts = {
        "outtmpl": str(outdir / "source.%(ext)s"),
        # ไม่เกิน 720p พอสำหรับคลิปสรุป และโหลดเร็ว
        "format": "bv*+ba/b",
        "format_sort": ["res:720"],  # นับด้านสั้น: คลิปแนวตั้งได้ 720x1280 (เดิมจำกัด "ความสูง" 720 → คลิปตั้งได้แค่ 360x640 ภาพแตก)
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True, "no_warnings": True, "noprogress": True,
        "progress_hooks": [hook],
        "retries": 5, "fragment_retries": 5,
        "http_chunk_size": 10 * 1024 * 1024,  # โหลดทีละ 10 MB — ไม่งั้น YouTube บีบความเร็ว (ตอนเต็ม 60 MB เคยใช้ 8 นาทีครึ่ง)
        # YouTube ต้องใช้ตัวรัน JavaScript (deno หรือ node) — yt-dlp ข้ามเองถ้าไม่มี
        "js_runtimes": {"deno": {}, "node": {}},
    }
    cookies = os.environ.get("YTDLP_COOKIES")
    if cookies and Path(cookies).exists():
        opts["cookiefile"] = cookies
    progress(0, "กำลังอ่านข้อมูลจากลิงก์")

    def _go(o: dict):
        with yt_dlp.YoutubeDL(o) as ydl:
            info = ydl.extract_info(url, download=False)
            if info.get("_type") == "playlist":
                entries = [x for x in (info.get("entries") or []) if x]
                if not entries:
                    raise RuntimeError("ลิงก์นี้เป็นเพลย์ลิสต์ที่ไม่มีคลิปให้ดาวน์โหลด")
                info = ydl.extract_info(entries[0].get("webpage_url") or entries[0]["url"],
                                        download=False)
            if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
                raise RuntimeError("ลิงก์นี้เป็นไลฟ์สดที่ยังไม่จบ — รอให้ไลฟ์จบแล้วใช้ลิงก์ย้อนหลัง "
                                   "(หรือตัดเฉพาะช่วงที่ต้องการแล้วอัปโหลดไฟล์)")
            dur = float(info.get("duration") or 0)
            if dur > MAX_SECONDS:
                raise RuntimeError(f"คลิปยาว {fmt_time(dur)} — เกินที่รองรับ "
                                   f"({MAX_SECONDS // 3600} ชั่วโมง) ใช้คลิปที่สั้นลง")
            if dur:
                progress(1, f"พบคลิปยาว {fmt_time(dur)} — เริ่มดาวน์โหลด")
            return ydl.process_ie_result(info, download=True)

    try:
        info = _go(opts)
    except RuntimeError:
        raise
    except Exception as e:
        msg = error_text(e)
        if "403" in msg and not _needs_login(msg):
            # 🔄 YouTube เปลี่ยนระบบบ่อย yt-dlp เก่า = โหลดไม่ได้ (HTTP 403) → อัปเดต yt-dlp แล้วโหลดใหม่ด้วยตัวใหม่ทันที (เพดาน ~4 นาที)
            got = _ytdlp_fresh(url, outdir, progress)
            if got:
                return got
            raise RuntimeError(_explain_download_error(msg)) from e
        if not _needs_login(msg) or opts.get("cookiefile"):
            raise RuntimeError(_explain_download_error(msg)) from e
        # 🔑 เว็บบังคับล็อกอิน (Reddit/คลิปจำกัดอายุ) → ลองใช้การล็อกอินในเบราว์เซอร์บนคอม (Firefox ก่อน) · ไม่แตะรหัสผ่าน
        info, notes = None, []
        for br in BROWSERS:
            progress(0, f"🔑 ลิงก์นี้ต้องล็อกอิน — ลองใช้การล็อกอินใน {br.title()}")
            try:
                info = _go({**opts, "cookiesfrombrowser": (br,)})
                print(f"🔑 โหลดลิงก์ที่ต้องล็อกอินได้ด้วยการล็อกอินใน {br.title()}")
                break
            except RuntimeError:
                raise
            except Exception as e2:
                t = error_text(e2)
                notes.append(f"{br}: {t[:160]}")
                print(f"🔑 ใช้การล็อกอินใน {br.title()} ไม่ได้:", t[:200])
        if info is None:
            # ล็อกอินผ่านแล้วแต่เว็บไม่ให้ไฟล์ (คนละเรื่องกับยังไม่ล็อกอิน) → บอกให้ตรง
            passed = [n for n in notes if "format is not available" in n.lower() or "403" in n]
            raise RuntimeError(
                ("ล็อกอินผ่านแล้ว แต่ YouTube ยังไม่ให้ไฟล์วิดีโอของคลิปนี้ — ลองใหม่อีกครั้ง " if passed else
                 "คลิปนี้ต้องล็อกอินก่อนดู — ล็อกอินเว็บนี้ใน Firefox บนคอมไว้ครั้งเดียว แล้วกดลองใหม่ ")
                + "หรือดาวน์โหลดคลิปลงมือถือแล้วอัปโหลดไฟล์แทน"
                + "\n(รายละเอียด: " + re.sub(r"\x1b\[[0-9;]*m", "", passed[0] if passed else msg)[:200] + ")") from e
    files = sorted(outdir.glob("source.*"), key=lambda f: f.stat().st_size, reverse=True)
    files = [f for f in files if f.suffix not in (".part", ".ytdl", ".json")]
    if not files:
        raise RuntimeError("ดาวน์โหลดไม่สำเร็จ ไม่พบไฟล์วิดีโอ")
    return files[0], str(info.get("title") or "วิดีโอจากลิงก์")


MAX_SECONDS = int(os.environ.get("MAX_SECONDS") or 3 * 3600)
BROWSERS = ("firefox", "brave", "chrome", "edge")  # 🔑 เบราว์เซอร์ที่ลองใช้การล็อกอิน (Firefox ก่อน: อ่านได้แม้เปิดค้างไว้)


def _ytdlp_fresh(url: str, outdir: Path, progress) -> tuple[Path, str] | None:
    """อัปเดต yt-dlp (pip เพดาน 90 วิ) แล้วโหลดด้วยโปรเซสใหม่ (ได้โค้ดตัวใหม่ทันที ไม่ต้องปิดโปรแกรม) เพดาน 150 วิ"""
    import time as _t
    t0 = _t.time()
    progress(0, "🔄 YouTube ไม่ให้โหลด (403) — กำลังอัปเดตตัวโหลดคลิปแล้วลองใหม่")
    try:
        p = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--upgrade", "yt-dlp[default]", "deno"],
                           capture_output=True, text=True, timeout=90)
        print("🔄 อัปเดต yt-dlp:", "สำเร็จ" if p.returncode == 0 else (p.stderr or "")[-200:])
        try:
            (Path(sys.executable).parent.parent / "ytdlp.ok").write_text("ok")
        except Exception:
            pass
    except Exception as e:
        print("🔄 อัปเดต yt-dlp ไม่ได้:", str(e)[:120])
    for f in outdir.glob("source.*"):
        f.unlink(missing_ok=True)
    progress(1, "🔄 ลองโหลดคลิปใหม่ด้วยตัวโหลดเวอร์ชันล่าสุด")
    try:
        p = subprocess.run([sys.executable, "-m", "yt_dlp", "--no-playlist", "--no-warnings", "-q",
                            "-f", "bv*+ba/b", "-S", "res:720", "--merge-output-format", "mp4",
                            "--retries", "5", "-o", str(outdir / "source.%(ext)s"), "--print", "after_move:title", url],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=150)
    except Exception as e:
        print("🔄 โหลดด้วยตัวใหม่ไม่ได้:", str(e)[:120])
        return None
    files = [f for f in sorted(outdir.glob("source.*"), key=lambda f: f.stat().st_size, reverse=True)
             if f.suffix not in (".part", ".ytdl", ".json")]
    if p.returncode != 0 or not files:
        print("🔄 โหลดด้วยตัวใหม่ก็ยังไม่ได้:", (p.stderr or "")[-200:])
        return None
    title = (p.stdout or "").strip().splitlines()[-1:] or ["วิดีโอจากลิงก์"]
    print(f"🔄 อัปเดต yt-dlp แล้วโหลดได้ ใน {_t.time() - t0:.0f} วิ")
    return files[0], title[0]


def _needs_login(msg: str) -> bool:
    m = msg.lower()
    return any(k in m for k in ("authentication is required", "login required", "log in", "sign in", "--cookies",
                                "age-restricted", "confirm your age", "nsfw", "over18"))


def error_text(e: BaseException) -> str:
    """ข้อความ error ที่ไม่ว่างเปล่าเสมอ"""
    msg = str(e).strip()
    return msg if msg else f"{type(e).__name__} (ไม่มีข้อความจากระบบ)"


def _explain_download_error(msg: str) -> str:
    m = msg.lower()
    if "sign in to confirm" in m or "not a bot" in m:
        why = "YouTube บล็อกการดาวน์โหลดจากเซิร์ฟเวอร์นี้ชั่วคราว ลองใหม่ภายหลัง หรือดาวน์โหลดคลิปลงมือถือแล้วอัปโหลดไฟล์แทน"
    elif "private" in m or "login" in m or "log in" in m or "cookies" in m:
        why = "คลิปนี้ต้องล็อกอินหรือเป็นคลิปส่วนตัว ใช้ได้เฉพาะคลิปสาธารณะ"
    elif "unsupported url" in m:
        why = "ยังไม่รองรับลิงก์จากเว็บนี้ ตรวจว่าคัดลอกลิงก์ของคลิปมาครบ"
    elif "unavailable" in m or "removed" in m or "not available" in m:
        why = "คลิปนี้ถูกลบ ไม่เปิดให้ดูในประเทศนี้ หรือเปิดไม่ได้"
    elif "ffmpeg" in m:
        why = "ต้องติดตั้ง ffmpeg ก่อน"
    else:
        why = "ดาวน์โหลดไม่สำเร็จ ลองใหม่ หรือดาวน์โหลดคลิปลงเครื่องแล้วอัปโหลดไฟล์แทน"
    detail = re.sub(r"\x1b\[[0-9;]*m", "", msg).replace("ERROR: ", "")[:300]
    return f"{why}\n(รายละเอียด: {detail})"


def needs_preview(info: dict) -> bool:
    """ไฟล์ H.264 ขนาดไม่ใหญ่ เบราว์เซอร์มือถือเปิดได้เลย ไม่ต้องแปลง"""
    small = (info.get("height") or 9999) <= 1080 and (info.get("width") or 9999) <= 1920
    ok_audio = info.get("acodec") in (None, "aac", "mp3")
    return not (info.get("vcodec") == "h264" and info.get("pix_fmt") == "yuv420p"
                and small and ok_audio)


_nvenc: bool | None = None


def _has_nvenc() -> bool:
    global _nvenc
    if _nvenc is None:
        try:
            enc = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"],
                                 capture_output=True, text=True).stdout
            # ลองเข้ารหัสจริงสั้นๆ (ffmpeg มี nvenc แต่ไม่มีการ์ด/ไดรเวอร์เก่า = ใช้ไม่ได้)
            _nvenc = "h264_nvenc" in enc and subprocess.run(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.2",
                 "-c:v", "h264_nvenc", "-pix_fmt", "yuv420p", "-f", "null", "-"],
                capture_output=True, timeout=60).returncode == 0
            print("เข้ารหัสวิดีโอด้วยการ์ดจอ (NVENC):", "ใช้ได้ ⚡" if _nvenc else "ไม่มี ใช้ CPU")
        except Exception:
            _nvenc = False
    return _nvenc


def ffmpeg_progress(cmd: list[str], duration: float, progress: Progress | None) -> None:
    """รัน ffmpeg พร้อมรายงานความคืบหน้า (%)"""
    p = subprocess.Popen(cmd[:1] + ["-progress", "pipe:1", "-nostats"] + cmd[1:],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         encoding="utf-8", errors="replace")
    last = 0.0
    for line in p.stdout:
        if line.startswith("out_time_us=") and duration > 0 and progress:
            try:
                t = int(line.split("=", 1)[1]) / 1e6
            except ValueError:
                continue
            if t - last >= 2:
                last = t
                progress(min(99, t / duration * 100), "")
    err = p.stderr.read()
    if p.wait() != 0:
        tail = "\n".join(err.strip().splitlines()[-15:])
        raise RuntimeError(f"คำสั่ง ffmpeg ล้มเหลว:\n{tail}")


def make_preview(video: Path, out: Path, duration: float = 0,
                 progress: Progress | None = None) -> None:
    """วิดีโอตัวอย่างขนาดเล็ก (H.264 360p) ให้เปิดดูบนมือถือได้ทุกรุ่นและโหลดเร็ว"""
    vf = "scale=-2:'min(360,ih)':force_divisible_by=2,fps=24,format=yuv420p"
    tail = ["-c:a", "aac", "-b:a", "64k", "-ac", "2", "-movflags", "+faststart", str(out)]
    if _has_nvenc():  # การ์ดจอ Colab แปลงวิดีโอได้เร็วกว่า CPU หลายเท่า
        try:
            ffmpeg_progress(["ffmpeg", "-y", "-hide_banner", "-hwaccel", "cuda", "-i", str(video), "-vf", vf,
                             "-c:v", "h264_nvenc", "-preset", "p1", "-cq", "32", *tail],
                            duration, progress)
            return
        except RuntimeError as e:
            print("แปลงด้วยการ์ดจอไม่ได้ ใช้ CPU แทน:", e)
    ffmpeg_progress(["ffmpeg", "-y", "-hide_banner", "-threads", "0", "-i", str(video),
                     "-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-tune", "fastdecode",
                     "-crf", "32", *tail], duration, progress)


def load_wav(wav: Path):
    """อ่าน WAV 16kHz mono 16-bit (ที่ extract_audio สร้าง) เป็น float32 array"""
    import wave
    import numpy as np
    with wave.open(str(wav), "rb") as w:
        data = w.readframes(w.getnframes())
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0


def extract_audio(video: Path, wav: Path) -> None:
    run(["ffmpeg", "-y", "-hide_banner", "-i", str(video), "-vn",
         "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])


# ───────────────────────── 1) ถอดเสียง ─────────────────────────

_whisper_cache: dict = {}


def _win_cuda_dlls() -> None:
    """Windows: ไลบรารี CUDA ที่ติดตั้งผ่าน pip (nvidia-cublas-cu12, nvidia-cudnn-cu12) อยู่ใน site-packages/nvidia/*/bin
    ต้องบอก Windows ให้หาเจอ ไม่งั้นถอดเสียงด้วยการ์ดจอไม่ได้"""
    if os.name != "nt":
        return
    import site
    for sp in {*site.getsitepackages(), site.getusersitepackages()}:
        for b in Path(sp).glob("nvidia/*/bin"):
            try:
                os.add_dll_directory(str(b))
            except Exception:
                pass
            os.environ["PATH"] = str(b) + os.pathsep + os.environ.get("PATH", "")


_win_cuda_dlls()
_whisper_gpu_bad = False


def has_gpu() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def free_whisper_gpu() -> bool:
    """คืนการ์ดจอจากโมเดลฟังเสียง (large-v3-turbo กิน ~2-3 GB และค้างไว้ตลอด)
    ก่อนวาดภาพต้องคืน ไม่งั้นการ์ด 8 GB ล้นไป RAM → วาดภาพละ 85 วิ แทน 4.5 วิ (วัดจริงบนเครื่องบอส)
    ถ้าต้องฟังเสียงอีก จะโหลดใหม่เอง (~5-10 วิ)"""
    gone = [k for k in _whisper_cache if not k[1]]
    for k in gone:
        _whisper_cache.pop(k, None)
    if gone:
        import gc
        gc.collect()
        print("คืนการ์ดจอจากโมเดลฟังเสียงก่อนวาดภาพ")
    return bool(gone)


def _load_whisper(name: str, force_cpu: bool = False):
    key = (name, force_cpu)
    if key in _whisper_cache:
        return _whisper_cache[key]
    from faster_whisper import WhisperModel
    if has_gpu() and not force_cpu and not _whisper_gpu_bad:
        model = WhisperModel(name, device="cuda", compute_type="float16")
    else:  # ใช้ CPU ทุกคอร์ (ค่าเริ่มต้นใช้แค่ 4)
        model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=max(4, os.cpu_count() or 4))
    _whisper_cache[key] = model
    return model


def transcribe(wav: Path, model_name: str, duration: float,
               progress: Progress) -> list[dict]:
    global _whisper_gpu_bad
    progress(0, f"กำลังโหลดโมเดลถอดเสียง ({model_name}) — ครั้งแรกจะดาวน์โหลดนานหน่อย")
    try:
        return _transcribe(_load_whisper(model_name), wav, duration, progress)
    except Exception as e:
        if not has_gpu() or _whisper_gpu_bad or type(e).__name__ == "JobCancelled":  # กดยกเลิก ≠ การ์ดจอเสีย
            raise
        # ไลบรารี CUDA/cuDNN ไม่ตรงรุ่น → ถอดเสียงด้วย CPU แทน (ช้ากว่าแต่ใช้ได้) และจำไว้ งานถัดไปไม่ต้องลองการ์ดจออีก
        _whisper_gpu_bad = True
        print("GPU ใช้ไม่ได้ เปลี่ยนเป็น CPU:", e)
        progress(0, "การ์ดจอใช้ไม่ได้ กำลังถอดเสียงด้วย CPU (ช้ากว่า)")
        return _transcribe(_load_whisper(model_name, force_cpu=True), wav, duration, progress)


def _spoken(model, audio) -> str:
    """ภาษาที่พูดในคลิป · เดิมบังคับไทยทุกคลิป → คลิปอังกฤษบางคลิปถอดได้แต่คำมั่ว AI เลยเขียนบทจากอะไรก็ไม่รู้
    ฟัง 3 ช่วง (~1 วิ) · ยังเอนไปทางไทยไว้ก่อน (เสียงบอส/คลิปไทยปนคำอังกฤษ) · ไม่แน่ใจ = ไทยแบบเดิม"""
    try:
        import numpy as np
        n, w = len(audio), 30 * 16000
        at = [0] if n <= w else sorted({0, max(0, n // 2 - w // 2), max(0, int(n * .8) - w // 2)})
        tot: dict[str, float] = {}
        for a in at:
            x = audio[a:a + w]
            if float(np.abs(x).mean()) < 1e-4:
                continue
            for k, v in model.detect_language(x)[2]:
                tot[k] = tot.get(k, 0.0) + float(v) / len(at)
        best = max(tot, key=tot.get)
        if best != "th" and tot[best] >= 0.5 and tot.get("th", 0) < 0.2:
            print(f"👂 คลิปพูดภาษา {best} ({tot[best] * 100:.0f}%)")
            return best
    except Exception as e:
        print("👂 เดาภาษาไม่ได้ (ใช้ไทย):", str(e)[:100])
    return "th"


def _transcribe(model, wav: Path, duration: float, progress: Progress) -> list[dict]:
    # ส่งเสียงเป็น array เอง ไม่ให้ faster-whisper ถอดไฟล์ผ่าน PyAV
    # (PyAV รุ่นใหม่ไม่รองรับ metadata_errors จนเกิด error)
    audio = load_wav(wav)
    lang = _spoken(model, audio)
    segments, _ = model.transcribe(audio, language=lang, vad_filter=True, beam_size=5)
    out = []
    for s in segments:
        text = s.text.strip()
        if text:
            out.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": text})
        if duration > 0:
            progress(min(99, s.end / duration * 100),
                     f"ถอดเสียงแล้ว {fmt_time(s.end)} / {fmt_time(duration)}")
    return out


# ───────────────────────── 2) สรุป + เลือกไฮไลต์ ─────────────────────────

PLAN_PROMPT = """คุณเป็นบรรณาธิการวิดีโอมืออาชีพ ด้านล่างคือคำถอดเสียงของคลิปวิดีโอภาษาไทย แบ่งเป็นท่อน มีหมายเลขและเวลา (วินาที)

งานของคุณ:
1. ตั้งชื่อเรื่องสั้นๆ และเขียนสรุปเนื้อหาทั้งคลิป 3-5 ประโยค
2. เลือกช่วงไฮไลต์ที่สำคัญที่สุด เรียงตามเวลา ไม่ทับกัน รวมความยาวประมาณ {target} วินาที (แต่ละช่วงยาว 5-20 วินาที)
3. เขียนบทพากย์ภาษาไทยสำหรับแต่ละช่วง เป็นภาษาพูดที่เป็นธรรมชาติ เล่าเรื่องต่อเนื่องกันเมื่ออ่านเรียงกัน
   ความยาวบทพากย์ต้องอ่านจบทันในช่วงนั้น (ประมาณ 10-12 ตัวอักษรต่อวินาที) ห้ามใส่อีโมจิหรือสัญลักษณ์
   บทต้อง "เต็มช่วง" ด้วย: ช่วง 10 วินาทีควรมีบทราว 100-120 ตัวอักษร ห้ามเขียนสั้นๆ ไม่กี่คำแล้วปล่อยภาพเงียบ
   เล่าเหมือนคนสรุปเรื่องให้เพื่อนฟัง: ใครเป็นใคร เกิดอะไรขึ้น ทำไมสำคัญ เกิดผลอะไร ต่อเนื่องจนจบเรื่อง
4. คลิปสรุปจะพากย์ทับเป็นหลัก และเปิดเสียงต้นฉบับเฉพาะ "ฉากสำคัญ" 1-3 ฉากเท่านั้น
   เช่น ประโยคเด็ด/ประโยคดัง จุดไคลแมกซ์ ฉากซึ้ง ฉากหักมุม ที่ต้องได้ยินเสียงจริงถึงจะอิน
   ช่วงแบบนี้ให้ใส่ "keep_audio": true และ narration เป็น "" (ว่าง) ยาวช่วงละ 3-8 วินาที
   และช่วงที่เปิดเสียงต้นฉบับรวมกันต้องไม่เกิน 20% ของความยาวทั้งหมด ช่วงอื่นทั้งหมดต้องมีบทพากย์
5. บทพากย์ต้องเป็น "ผู้บรรยายเล่าเรื่อง" (บุรุษที่ 3: "เอ็นโด้ตัดสินใจ...", "ผู้อำนวยการสั่งว่า...")
   ห้ามคัดลอกบทพูดของตัวละครมาเป็นบท และคำถอดเสียงอาจสะกดผิด ให้เขียนชื่อ/คำให้ถูกต้องตามความหมาย
6. ห้ามเลือกช่วงเพลงเปิด/เพลงปิด เครดิต และ "ตัวอย่างตอนหน้า" (มักอยู่ท้ายคลิป มีผู้บรรยายพูดถึงตอนต่อไป)
   ช่วงสุดท้ายของคลิปสรุปต้องเป็นตอนจบของเนื้อเรื่องในตอนนี้
7. ห้ามแค่แปล/เล่าตามสิ่งที่คลิปพูด — บทต้องมี "มุมมองของช่อง" แทรกอยู่ราว 1 ใน 3 ของบททั้งหมด:
   - อธิบายเพิ่มว่าทำไมถึงเกิดแบบนั้น/เบื้องหลัง/หลักวิทยาศาสตร์หรือข้อมูลที่คลิปไม่ได้บอก (เฉพาะความรู้ที่แน่ใจว่าถูก)
   - ความเห็นหรือปฏิกิริยาของผู้เล่า เช่น "ตรงนี้แหละที่น่าสนใจ..." "ถ้าเป็นเราคงไม่กล้า..." "เดี๋ยวนะ แบบนี้ก็ได้เหรอ"
   - ช่วงสุดท้ายปิดด้วยข้อคิดหรือคำถามชวนคนดูคอมเมนต์
   ความเห็นต้องเป็นน้ำเสียงผู้เล่าที่เป็นกันเอง ไม่ใช้คำว่า ผม/ฉัน/ดิฉัน (ใช้ "เรา" แทน) และห้ามแต่งข้อเท็จจริงที่ไม่แน่ใจ

ตอบเป็น JSON อย่างเดียว ไม่ต้องมีคำอธิบายอื่น ตามรูปแบบ:
{{"title": "...", "summary": "...", "clips": [{{"start_seg": 3, "end_seg": 5, "narration": "...", "see": "..."}}, {{"start_seg": 6, "end_seg": 6, "narration": "", "keep_audio": true}}]}}
start_seg และ end_seg คือหมายเลขท่อนแรกและท่อนสุดท้ายของช่วงนั้น (รวมทั้งสองท่อน)
see = ภาพที่คนดูควรเห็นตอนพากย์ช่วงนั้น เป็นภาษาอังกฤษไม่เกิน 12 คำ บอกสิ่งที่เห็นได้จริงในคลิป (ใคร/ตัวอะไร กำลังทำอะไร ที่ไหน) ไม่ใช่คนนั่งพูดหน้ากล้อง ยกเว้นคลิปนั้นมีแต่คนพูด

คำถอดเสียง:
{transcript}"""


def _transcript_block(segs: list[dict]) -> str:
    return "\n".join(f"[{i}] {s['start']:.1f}-{s['end']:.1f}: {s['text']}"
                     for i, s in enumerate(segs))


def merge_segments(segs: list[dict], limit: int) -> list[dict]:
    """คลิปยาวมีท่อนเยอะเกินที่ AI รับไหว → รวมท่อนที่ติดกันให้เหลือไม่เกิน limit"""
    if len(segs) <= limit:
        return segs
    size = -(-len(segs) // limit)  # ปัดขึ้น
    out = []
    for i in range(0, len(segs), size):
        g = segs[i:i + size]
        text = " ".join(x["text"] for x in g)
        out.append({"start": g[0]["start"], "end": g[-1]["end"], "text": text[:300]})
    return out


def _mend_json(t: str) -> str:
    """ซ่อม JSON ที่ AI ตอบพลาดเล็กน้อย: ลืมปิดวงเล็บ/ปิดผิดชนิด · ลืมคอมมาระหว่างรายการ · คอมมาเกิน · ตอบขาดท้าย"""
    out, st, q, esc = [], [], False, False
    for k, ch in enumerate(t):
        if q:
            out.append(ch)
            q, esc = (True, False) if esc else (ch != '"', ch == "\\")
            continue
        if ch == '"':
            q = True
        elif ch in "{[":
            st.append("}" if ch == "{" else "]")
        elif ch in "}]":
            if ch not in st:
                continue
            if st[-1] != ch and len(st) == 2 and re.match(r'\s*,\s*"[^"]{1,30}"\s*:', t[k + 1:k + 60]):
                ch = st[-1]  # ยังมีช่องถัดไปในก้อนเดิม = แค่ปิดผิดชนิด
            while st and st[-1] != ch:
                out.append(st.pop())
            st.pop()
        out.append(ch)
        if ch in "}]" and not st:
            break
    s = "".join(out) + ('"' if q else "")
    s = re.sub(r"[,:]\s*$", "", s) + "".join(reversed(st))
    s = re.sub(r"([}\]])(\s*)(?=[{\[])", r"\1,\2", s)
    return re.sub(r",(\s*[}\]])", r"\1", s)


def _parse_json(text: str) -> dict:
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < 0:
        raise ValueError("AI ไม่ได้ตอบกลับเป็น JSON")
    try:
        return json.loads(text[a:b + 1])
    except ValueError:
        pass
    # 🛡 มีข้อความ/JSON อื่นปน (เช่น {"reasoning": …} ก่อนคำตอบ หรือคำอธิบายท้าย) → หยิบ JSON ก้อนที่อ่านได้และใหญ่ที่สุด
    dec, best = json.JSONDecoder(), None
    for i, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            obj, end = dec.raw_decode(text, i)
        except ValueError:
            continue
        if isinstance(obj, dict) and (best is None or end - i > best[0]):
            best = (end - i, obj)
    try:  # วงเล็บตกหล่นนิดเดียว → ซ่อมทั้งก้อน (เดิมหยิบได้แค่ชิ้นย่อย: แผนภาพ 16 ประโยคเหลือประโยคเดียว)
        d = json.loads(_mend_json(text[a:]), strict=False)
        if isinstance(d, dict) and d and (best is None or len(json.dumps(d, ensure_ascii=False)) > len(json.dumps(best[1], ensure_ascii=False)) * 1.05) and "reasoning" not in d:
            return d
    except ValueError:
        pass
    if best is None:
        raise ValueError("AI ตอบ JSON ไม่สมบูรณ์")
    return best[1]


# รุ่นสำรอง (ถ้าถามรายชื่อรุ่นจาก Google ไม่ได้) — รุ่น 2.5 ถูกปิดไปแล้ว (16 ต.ค. 2026)
GEMINI_FALLBACK = ["gemini-3-flash", "gemini-3-flash-preview", "gemini-3.1-flash", "gemini-3.1-flash-lite",
                   "gemini-flash-latest", "gemini-flash-lite-latest", "gemini-2.5-flash", "gemini-2.5-flash-lite"]
_gemini_list: list[dict] | None = None
_gemini_dead: set[str] = set()  # รุ่นที่ตอบ 404 แล้ว ไม่ต้องลองซ้ำ
_gemini_busy: dict[str, float] = {}  # รุ่น → เวลาที่ตอบ "คนใช้เยอะ" ล่าสุด


def gemini_model_list() -> list[dict]:
    """รายชื่อรุ่น Gemini ที่คีย์นี้ใช้ได้จริง (ถาม Google ครั้งเดียวแล้วจำไว้)"""
    global _gemini_list
    if _gemini_list is not None:
        return _gemini_list
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    out, token = [], ""
    try:
        for _ in range(5):
            url = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=200" + \
                  (f"&pageToken={token}" if token else "")
            req = urllib.request.Request(url, headers={"x-goog-api-key": key})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read())
            out += data.get("models") or []
            token = data.get("nextPageToken") or ""
            if not token:
                break
    except Exception as e:
        print("ถามรายชื่อรุ่น Gemini ไม่ได้ (ใช้รายชื่อสำรอง):", e)
        return []  # ไม่จำ → ครั้งหน้าลองถามใหม่
    _gemini_list = out
    return out


def _gem_version(name: str) -> float:
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
    return float(m.group(1)) if m else 0.0


def gemini_models(kind: str = "text") -> list[str]:
    """เรียงรุ่นที่ควรลอง: kind="text" = flash รุ่นใหม่สุด (เสถียรก่อน preview) แล้วค่อย flash-lite · "tts" = รุ่นพากย์เสียง"""
    names = []
    for m in gemini_model_list():
        name = str(m.get("name", "")).split("/")[-1]
        if "generateContent" not in (m.get("supportedGenerationMethods") or []):
            continue
        if kind == "tts":
            if "tts" in name:
                names.append(name)
        elif kind == "image":
            if "image" in name and "flash" in name:
                names.append(name)
        elif "flash" in name and not re.search(r"tts|image|live|audio|embed|thinking|exp|robotics|computer", name):
            names.append(name)
    if kind == "image":
        names.sort(key=lambda n: (-_gem_version(n), "preview" in n, n))
        return [m for m in dict.fromkeys(([os.environ["GEMINI_IMAGE_MODEL"]] if os.environ.get("GEMINI_IMAGE_MODEL")
                                          else []) + names[:3]) if m not in _gemini_dead]
    if kind == "tts":
        names.sort(key=lambda n: (-_gem_version(n), "preview" in n, n))
        env = os.environ.get("GEMINI_TTS_MODEL")
        fallback = ["gemini-3.8-flash-tts", "gemini-3.1-flash-tts", "gemini-3-flash-tts", "gemini-2.5-flash-preview-tts"]
    else:
        names.sort(key=lambda n: ("lite" in n, -_gem_version(n), "preview" in n, bool(re.search(r"-\d{2,3}$", n)), n))
        env = os.environ.get("GEMINI_MODEL")
        fallback = GEMINI_FALLBACK
    if kind == "text":  # รุ่น lite โควตาฟรีต่อวันเยอะกว่ามาก — ต้องอยู่ในรายการเสมอ ไว้ใช้ตอนรุ่นหลักหมดโควตา
        full = [n for n in names if "lite" not in n][:4] + [n for n in names if "lite" in n][:3]
    else:
        full = names[:5]
    order = ([env] if env else []) + full + ([] if names else fallback)
    return [m for m in dict.fromkeys(order) if m not in _gemini_dead and _gemini_spent.get(m) != _pt_today()]


LAST_GEMINI_MODEL = [""]  # รุ่นที่ตอบล่าสุด (ไว้เตือนเมื่อบทถูกเขียนด้วยรุ่นเล็ก)
_gemini_spent: dict[str, str] = {}  # รุ่นที่โควตาฟรี "ต่อวัน" หมดแล้ว {รุ่น: วันที่แปซิฟิก} — ไม่ต้องลองซ้ำจนรีเซ็ต


def _pt_today() -> str:
    import datetime as _dt
    return (_dt.datetime.utcnow() - _dt.timedelta(hours=8)).date().isoformat()


def __getattr__(name):  # โค้ดเก่าที่อ้าง P.GEMINI_MODELS
    if name == "GEMINI_MODELS":
        return gemini_models()
    raise AttributeError(name)


import threading as _threading
from contextlib import contextmanager as _ctx

_GQ = _threading.local()


@_ctx
def gemini_quick():
    """⚡ ช่วงหาภาพ: เรียก Gemini แบบไม่รอ — เน็ตช้า/คนใช้เยอะ/โควตาเต็ม → ข้ามทันที ไม่รอเป็นนาทีๆ
    (เดิมฉากละหลายคำถาม × รอ 5+12+25 วิ × หลายรุ่น → คลิป 50 วิ ใช้เวลาเป็นชั่วโมง)"""
    old = getattr(_GQ, "on", False)
    _GQ.on = True
    try:
        yield
    finally:
        _GQ.on = old


def run_cap(seconds: float, fn, *a):
    """⏱ เรียก fn โดยไม่รอเกินเพดานจริงๆ (with ThreadPoolExecutor จะรอจนงานจบแม้หมดเวลา — เคยค้าง 6 นาทีตอน Gemini ล่ม)"""
    import threading
    box: dict = {}

    def go():
        try:
            box["v"] = fn(*a)
        except BaseException as e:
            box["e"] = e
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        raise TimeoutError(f"เกินเพดาน {seconds:.0f} วิ")
    if "e" in box:
        raise box["e"]
    return box["v"]


def _quick() -> bool:
    return bool(getattr(_GQ, "on", False))


@_ctx
def gemini_deadline(seconds: float | None):
    """⏱ เพดานเวลารวมของ Gemini ในช่วงนี้ (เช่น ขั้นแบ่งฉาก 60 วิ) — เลยเวลา/คนใช้เยอะ → ไม่รอซ้ำ ไปใช้ Ollama ในเครื่องแทน
    (เคยวัดได้: บท 4 ฉาก Gemini ตอบ 503 วนรอซ้ำจนขั้นแบ่งฉากใช้ 2:19)"""
    import time as _t
    old = getattr(_GQ, "deadline", None)
    _GQ.deadline = (_t.time() + seconds) if seconds else None
    try:
        yield
    finally:
        _GQ.deadline = old


def _time_left() -> float | None:
    import time as _t
    d = getattr(_GQ, "deadline", None)
    return None if d is None else d - _t.time()


_OLL = {"t": 0.0, "model": None}
OLLAMA_SMALL_TIMEOUT = 60   # ⏱ งานเล็กให้ Ollama ตอบไม่เกินนี้ ไม่งั้นข้ามไป Gemini


def ollama_model() -> str | None:
    """Ollama เปิดอยู่ไหม + ใช้รุ่นไหน (ตั้ง OLLAMA_MODEL เองได้ · ไม่ตั้ง = เลือก Typhoon ก่อน เพราะเก่งภาษาไทยที่สุด)
    เช็คทุก 60 วิ (เรียกเร็ว ไม่ถ่วงงาน)"""
    import time as _t
    if _t.time() - _OLL["t"] < 60:
        return _OLL["model"]
    _OLL["t"], _OLL["model"] = _t.time(), None
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=2) as r:
            names = [m.get("name", "") for m in json.loads(r.read()).get("models", [])]
    except Exception:
        return None
    want = os.environ.get("OLLAMA_MODEL")
    pick = (want if want and any(n == want or n.split(":")[0] == want.split(":")[0] for n in names) else None) \
        or next((n for n in sorted(names, key=lambda n: "4b" not in n.lower()) if "typhoon" in n.lower()), None) \
        or (DEFAULT_OLLAMA_MODEL if DEFAULT_OLLAMA_MODEL in names else None) \
        or next((n for n in names if "embed" not in n.lower()), None)
    _OLL["model"] = pick
    return pick


def _gpu_busy_painting() -> bool:
    """การ์ดจอกำลังถือโมเดลวาดภาพอยู่ → Ollama จะช้ามาก (หน่วยความจำ 8GB ไม่พอทั้งคู่) อย่าให้งานเล็กไปรอ"""
    try:
        import imagegen
        if imagegen._pipe is None:
            return False
        # การ์ดจอ 8 GB: โมเดลวาดภาพกินการ์ดจอเฉพาะตอนกำลังวาด (เดิมวาดไป 1 ครั้ง = AI ในคอมถูกข้ามจนกว่าจะเปิดโปรแกรมใหม่)
        return not imagegen._offload or imagegen._lock.locked()
    except Exception:
        return False


@_ctx
def picture_words():
    """🔎 งานคิดคำค้น/คำบรรยายภาพ: Gemini ก่อนเสมอ · ช้า/ล่ม → รุ่นใหญ่ในคอม (ตาสำรอง 9B) ก่อน แล้วค่อยรุ่นเล็ก
    (เดิมตกไปที่รุ่นเล็ก 4B ซึ่งแปลบทไทยผิดบ่อย: กีวี → "แอปเปิล/ตลาดในไทย" ภาพเลยไม่ตรงทั้งคลิป)"""
    old = getattr(_GQ, "strong", False)
    _GQ.strong = True
    try:
        yield
    finally:
        _GQ.strong = old


def answered_by() -> str:
    """ใครตอบคำถามล่าสุดในเธรดนี้: gemini / big (รุ่นใหญ่ในคอม) / small (รุ่นเล็กในคอม) / claude"""
    return getattr(_GQ, "by", "")


def _ask_local(prompt: str, timeout: float) -> str:
    """AI ในคอม: งานคิดคำค้นภาพ → รุ่นใหญ่ก่อน (ไม่มี/ไม่ทัน/ตอบเพี้ยน → รุ่นเล็กเหมือนเดิม)"""
    import time as _t
    t0 = _t.time()
    if getattr(_GQ, "strong", False):
        try:
            import eyes as EY
            if EY.ready():
                out = EY.ask(prompt, None, timeout=max(30, min(timeout, 150)))
                _parse_json(out)
                _GQ.by = "big"
                return out
        except Exception as e:
            print("👀 รุ่นใหญ่ในคอมคิดคำค้นไม่ได้ → ใช้รุ่นเล็ก:", str(e)[:120])
        timeout = max(30, timeout - (_t.time() - t0))  # ⏱ สองรุ่นรวมกันไม่เกินเพดานเดิม (+30 วิ)
    out = _ask_ollama(prompt, timeout=timeout)
    _GQ.by = "small"
    return out


def _ask_gemini(prompt: str, extra_parts: list | None = None, lite_first: bool = False) -> str:
    """🦙 Gemini + Ollama ช่วยกัน:
    · งานเล็ก (lite_first) ที่เป็นข้อความล้วน → Ollama ในเครื่องก่อน (ประหยัดโควตา Gemini) · ช้า/ตอบเพี้ยน → Gemini
    · งานใหญ่ (เขียนบท) → Gemini ก่อน · Gemini ล่ม/โควตาเต็ม/เน็ตสะดุด → Ollama สำรอง งานไม่พังกลางทาง
    · งานที่ต้องดูภาพ → Gemini เท่านั้น (Ollama รุ่นข้อความดูภาพไม่ได้)"""
    text_only = not extra_parts
    if text_only and lite_first and not getattr(_GQ, "strong", False) and not _gpu_busy_painting() and ollama_model():
        try:
            out = _ask_ollama(prompt, timeout=OLLAMA_SMALL_TIMEOUT)
            _parse_json(out)  # ตอบ JSON เพี้ยน → ไป Gemini
            _GQ.by = "small"
            return out
        except Exception as e:
            print("🦙 Ollama ตอบงานเล็กไม่ได้ ใช้ Gemini แทน:", str(e)[:120])
    try:
        left = _time_left()
        if left is not None and left <= 3:
            raise RuntimeError("เกินเพดานเวลาที่ให้ Gemini แล้ว")
        if extra_parts and lite_first and gemini_down():
            raise RuntimeError("Gemini เพิ่งล่ม — ข้ามไปใช้ตัวสำรองในคอม")
        if text_only and getattr(_GQ, "strong", False) and lite_first and gemini_down():
            raise RuntimeError("Gemini เพิ่งล่ม — ข้ามไปใช้ AI ในคอม")
        out = _ask_gemini_core(prompt, extra_parts, lite_first)
        _GQ.by = "gemini"
        return out
    except Exception as e:
        if text_only and ollama_model():
            print("🦙 Gemini ใช้ไม่ได้ตอนนี้ → ใช้ Ollama ในเครื่องแทน:", str(e)[:150])
            try:
                return _ask_local(prompt, 45 if _quick() else 90 if _time_left() is not None else 600)
            except Exception as e2:
                print("🦙 Ollama ก็ใช้ไม่ได้:", str(e2)[:120])
        raise


def _ask_gemini_core(prompt: str, extra_parts: list | None = None, lite_first: bool = False) -> str:
    """Google Gemini (มีโควตาฟรี) — ขอคีย์ได้ที่ aistudio.google.com
    extra_parts: ส่วนเพิ่ม เช่น รูปภาพ {"inline_data": {"mime_type": "image/jpeg", "data": base64}}
    lite_first: งานเล็ก (ให้คะแนนภาพ/ตรวจภาพ) ใช้รุ่น lite ก่อน — เก็บโควตารุ่นหลักไว้เขียนบท
    โควตาเต็มแบบ "ต่อนาที" → รอแล้วลองใหม่เอง · "ต่อวัน" → จำไว้ ไม่ลองรุ่นนั้นอีกจนรีเซ็ต (บ่าย 3 โมงเวลาไทย)"""
    import time as _t
    for attempt in range(3):
        try:
            return _ask_gemini_once(prompt, extra_parts, lite_first)
        except _GeminiMinuteLimit as e:
            wait = min(65, max(10, e.wait))
            left = _time_left()
            if attempt == 2 or lite_first or _quick() or (left is not None and left < wait + 10):
                raise RuntimeError(str(e)) from None  # งานเล็ก/เลยเพดานเวลา ไม่รอ — ข้ามไปเลย ไม่ให้งานค้างเป็นชั่วโมง
            print(f"Gemini โควตาต่อนาทีเต็ม รอ {wait:.0f} วิแล้วลองใหม่")
            _t.sleep(wait)


class _GeminiMinuteLimit(RuntimeError):
    def __init__(self, msg: str, wait: float):
        super().__init__(msg)
        self.wait = wait


_GDOWN = [0.0]  # เวลาที่ Gemini ล่ม/ไม่ตอบครบทุกรุ่นครั้งล่าสุด


def gemini_down(within: float = 90) -> bool:
    """⚡ Gemini เพิ่งล่มทุกรุ่นเมื่อกี้ → งานที่มีตัวสำรองในคอม (ดู/เลือกภาพ) ข้ามไปใช้ตัวสำรองเลย ไม่ต้องรอซ้ำขั้นละ 45 วิ"""
    import time as _t
    return _t.time() - _GDOWN[0] < within


def _ask_gemini_once(prompt: str, extra_parts: list | None, lite_first: bool) -> str:
    import urllib.error
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    body = json.dumps({"contents": [{"role": "user", "parts": [{"text": prompt}, *(extra_parts or [])]}],
                       "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"}}).encode()
    last, tried = None, []
    models = gemini_models() or GEMINI_FALLBACK
    if lite_first:
        models = [m for m in models if "lite" in m] + [m for m in models if "lite" not in m]
    import time as _tb
    # รุ่นที่เพิ่งตอบ "คนใช้เยอะ" ใน 5 นาที → ไว้ท้ายสุด (เดิมทุกคำถามไปรอรุ่นเดิม 5+12+25 วิ ซ้ำๆ)
    models = sorted(models, key=lambda m: _tb.time() - _gemini_busy.get(m, 0) < 300)
    if _quick():  # ช่วงหาภาพ: ลองแค่ 2 รุ่น ไม่ไล่ทุกรุ่น (รุ่นละ ~45 วิ ถ้าค้าง)
        models = models[:2]
    minute_wait = 0.0
    if not models:
        raise RuntimeError("โควตา Gemini ฟรีของวันนี้หมดทุกรุ่นแล้ว — รีเซ็ตราวบ่าย 3 โมงเวลาไทย")
    for model in models:
        left = _time_left()
        if left is not None and left <= 3:
            last = last or "Gemini ตอบไม่ทันเพดานเวลา"
            break
        try:
            data = _gemini_post(model, body, key)
        except GeminiNetError as e:  # รุ่นนี้ตอบช้าเกิน/เน็ตหลุด → ลองรุ่นถัดไป (รุ่นเล็กมักเร็วกว่า)
            tried.append(str(e)[:80])
            last = ("Gemini ไม่ตอบภายในเวลา (เน็ตช้า/หลุด หรือเซิร์ฟเวอร์ช้า) — กดลองใหม่อีกครั้ง ("
                    + "; ".join(tried[-2:]) + ")")
            continue
        except urllib.error.HTTPError as e:
            msg = getattr(e, "_msg_text", "") or e.read().decode("utf-8", "replace")[:300]
            if e.code in (500, 502, 503, 504):  # เซิร์ฟเวอร์ Google คนใช้เยอะชั่วคราว (ลองซ้ำแล้ว) → ลองรุ่นถัดไป
                _gemini_busy[model] = _tb.time()
                tried.append(f"{model}: คนใช้เยอะ")
                last = "เซิร์ฟเวอร์ Gemini คนใช้เยอะชั่วคราว ลองใหม่อีกสักครู่ (" + ", ".join(tried[-3:]) + ")"
                continue
            if e.code == 404:  # รุ่นนี้ไม่มี/เลิกใช้ → ลองรุ่นถัดไป
                _gemini_dead.add(model)
                tried.append(f"{model}: ไม่มีรุ่นนี้แล้ว")
                last = "ไม่พบรุ่น Gemini ที่ใช้ได้ (" + "; ".join(tried[-3:]) + ")"
                continue
            if e.code == 429:
                raw = getattr(e, "_raw", "") + msg
                if "PerDay" in raw or "per_day" in raw.lower():
                    _gemini_spent[model] = _pt_today()
                    tried.append(f"{model}: โควตาวันนี้หมด")
                else:
                    m = re.search(r"retry in ([\d.]+)s|\"retryDelay\":\s*\"(\d+)", raw)
                    minute_wait = max(minute_wait, float((m.group(1) or m.group(2)) if m else 30))
                    tried.append(f"{model}: โควตาต่อนาทีเต็ม")
                last = "โควตา Gemini ฟรีเต็มแล้ว ลองใหม่ภายหลัง (" + ", ".join(tried[-4:]) + ")"
                continue  # รุ่นอื่นมีโควตาแยกของตัวเอง
            if e.code in (400, 401, 403) and ("API key" in msg or "API_KEY" in msg or e.code != 400):
                raise RuntimeError("คีย์ Gemini ไม่ถูกต้อง หรือยังใช้ในพื้นที่นี้ไม่ได้") from e
            raise RuntimeError(f"Gemini ตอบกลับผิดพลาด ({e.code}): {msg}") from e
        parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts)
        if text:
            LAST_GEMINI_MODEL[0] = model
            _GDOWN[0] = 0.0
            return text
        last = "Gemini ไม่ตอบ (อาจถูกระบบกรองเนื้อหา)"
        tried.append(f"{model}: ไม่ตอบ")
    if minute_wait:  # บางรุ่นแค่เต็ม "ต่อนาที" → รอแป๊บเดียวก็ใช้ได้
        raise _GeminiMinuteLimit(last or "โควตา Gemini ต่อนาทีเต็ม", minute_wait)
    if tried and all("โควตาวันนี้หมด" in t for t in tried):
        last = ("โควตา Gemini ฟรีของวันนี้หมดทุกรุ่นแล้ว — รีเซ็ตราวบ่าย 3 โมงเวลาไทย แล้วกด 🔁 ลองใหม่ ("
                + ", ".join(tried[-4:]) + ")")
    if any("คนใช้เยอะ" in t or "เน็ต" in t for t in tried):
        _GDOWN[0] = _tb.time()
    raise RuntimeError(last or "เรียก Gemini ไม่สำเร็จ")


class GeminiNetError(RuntimeError):
    pass


def _gemini_post(model: str, body: bytes, key: str) -> dict:
    """เรียก Gemini 1 รุ่น — ถ้าเซิร์ฟเวอร์ยุ่ง (503/500) รอแล้วลองซ้ำ 3 ครั้ง (5, 12, 25 วิ)"""
    import time as _t
    import urllib.error
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    net_fail = 0
    recent_busy = _t.time() - _gemini_busy.get(model, 0) < 300
    for wait in ((None,) if _quick() or recent_busy else (5, 12, 25, None)):
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json",
                                                              "x-goog-api-key": key})
        left = _time_left()
        if wait and left is not None and left < wait + 15:
            wait = None  # เหลือเวลาไม่พอรอแล้วลองซ้ำ → ลองครั้งนี้ครั้งเดียว
        try:
            # งานใหญ่ (สรุปคลิปยาว = ข้อความถอดเสียงยาว) รุ่นหลักต้องคิดนาน → ให้เวลามากขึ้นตามขนาดงาน
            # (เดิมตัดที่ 2.5 นาทีเท่ากันหมด → รุ่นหลักโดนตัดทิ้ง ตกไปใช้รุ่น lite สรุปห่วยลง)
            tmo = 45 if _quick() else min(330, 120 + len(body) // 2000)
            if left is not None:
                tmo = max(5, min(tmo, left))
            t0 = _t.time()
            with urllib.request.urlopen(req, timeout=tmo) as r:
                data = json.loads(r.read())
            if _t.time() - t0 > 8:
                print(f"⏱ Gemini {model} ตอบช้า {_t.time() - t0:.0f} วิ")
            return data
        except urllib.error.HTTPError as e:
            if e.code in (500, 502, 503, 504):
                _gemini_busy[model] = _t.time()
            if e.code in (500, 502, 503, 504) and wait:
                print(f"Gemini {model} ยุ่ง ({e.code}) รอ {wait} วิแล้วลองใหม่")
                _t.sleep(wait)
                continue
            text = e.read().decode("utf-8", "replace")
            e._raw = text[:3000]
            try:
                text = json.loads(text)["error"]["message"]
            except Exception:
                pass
            e._msg_text = text[:300]
            raise
        except (TimeoutError, OSError, ValueError) as e:
            # เน็ตสะดุด → ลองซ้ำ 1 ครั้ง · รอคำตอบนานเกิน (timed out = รุ่นนี้ค้าง) → ข้ามไปรุ่นอื่นเลย ไม่รอซ้ำอีก 2-4 นาที
            net_fail += 1
            print(f"Gemini {model} ไม่ตอบ/เน็ตสะดุด ({e}) ครั้งที่ {net_fail}")
            if net_fail < 2 and wait and "timed out" not in str(e).lower():
                _t.sleep(wait)
                continue
            raise GeminiNetError(f"{model}: รอนานเกิน/เน็ตสะดุด ({e})") from e
    raise RuntimeError("unreachable")


def ask_ai(provider: str, prompt: str) -> str:
    """ส่งคำสั่งให้ AI ที่เลือก: claude / gemini / ollama"""
    if provider == "claude":
        _GQ.by = "claude"
        return _ask_claude(prompt)
    if provider == "gemini":
        return _ask_gemini(prompt)
    return _ask_local(prompt, 900)


POST_TAGS = {
    "game": ["#MLBB", "#MobileLegends", "#ไฮไลต์เกม", "#เกมมือถือ", "#fyp"],
    "story": ["#เรื่องเล่า", "#fyp", "#tiktokไทย"],
    "talk": ["#สรุปให้", "#สาระ", "#fyp", "#tiktokไทย"],
    "product": ["#ShopeeAffiliate", "#ของดีบอกต่อ", "#ป้ายยา", "#fyp"],
}


def make_post(plan: dict, mode: str, provider: str, note: str = "") -> dict:
    """แคปชัน + แฮชแท็กสำหรับโพสต์ TikTok/Reels"""
    prod = plan.get("product")
    post = _make_post(plan, "product" if prod else mode, provider, note)
    if prod:  # เปิดเผยว่าเป็นลิงก์ affiliate (กฎของแพลตฟอร์ม + ความน่าเชื่อถือ)
        cta = {"cart": "กดตะกร้าเหลือง 🛒", "profile": "ลิงก์ในโปรไฟล์ 🛒", "comment": "ลิงก์ในคอมเมนต์ 🛒",
               "desc": "ลิงก์ใต้คลิป 🛒"}.get(prod.get("cta"), "ลิงก์ในโปรไฟล์ 🛒")
        post["caption"] = post["caption"].rstrip() + f"\n{cta}\n(ลิงก์ affiliate — ได้ค่าคอมเล็กน้อยเมื่อซื้อผ่านลิงก์)"
        if not any(h.lower() == "#shopeeaffiliate" for h in post["hashtags"]):
            post["hashtags"] = ["#ShopeeAffiliate"] + post["hashtags"][:7]
        if post.get("youtube"):
            yt = post["youtube"]
            body, _, tags = yt["description"].rpartition("\n\n")
            yt["description"] = (body or yt["description"]) + "\n🛒 ลิงก์สินค้า: (วางลิงก์ affiliate ตรงนี้)" + \
                "\nลิงก์ affiliate — ได้ค่าคอมเล็กน้อยเมื่อซื้อผ่านลิงก์" + (f"\n\n{tags}" if body else "")
    src = plan.get("source") or {}
    if src.get("site"):  # ให้เครดิตต้นทาง (เนื้อหาแปล/เรียบเรียงจากโพสต์/ข่าว)
        post["caption"] = post["caption"].rstrip() + f"\n📌 ที่มา: {src['site']}"
        if post.get("youtube"):
            yt = post["youtube"]
            body, _, tags = yt["description"].rpartition("\n\n")
            yt["description"] = f"{body or yt['description']}\n📌 ที่มา: {src['site']} {src.get('url', '')}".strip() + \
                (f"\n\n{tags}" if body else "")
    if plan.get("longform"):  # คลิปยาว ไม่ใช่ Shorts
        for k in ("caption",):
            post[k] = re.sub(r"\s*#Shorts\b", "", post.get(k) or "", flags=re.I)
        if post.get("youtube"):
            for k in ("title", "description"):
                post["youtube"][k] = re.sub(r"\s*#Shorts\b", "", post["youtube"].get(k) or "", flags=re.I)
    chaps = [(s_.get("t"), s_["chapter"]) for s_ in plan.get("scenes") or [] if s_.get("chapter") and s_.get("t") is not None]
    if plan.get("longform") and len(chaps) >= 3 and post.get("youtube"):  # 📺 ไทม์สแตมป์บท (YouTube ทำเป็น "บท" ในแถบเวลาให้)
        lines = []
        for k, (t, name) in enumerate(chaps):
            t = 0 if k == 0 else int(t)
            lines.append(f"{t // 60}:{t % 60:02d} {name}")
        yt = post["youtube"]
        body, _, tags = yt["description"].rpartition("\n\n")
        yt["description"] = f"{body or yt['description']}\n\n📖 บทในคลิป\n" + "\n".join(lines) + \
            (f"\n\n{tags}" if body else "")
    credits = plan.get("credits") or []
    mus_ = [c for c in credits if c.startswith("🎵")]
    if mus_:
        post["caption"] = post["caption"].rstrip() + "\n" + " ".join(re.sub(r" · Licensed.*$", " CC BY 4.0", c) for c in mus_[:2])
        if post.get("youtube"):
            yt = post["youtube"]
            body, _, tags = yt["description"].rpartition("\n\n")
            yt["description"] = f"{body or yt['description']}\n\n" + "\n".join(mus_) + (f"\n\n{tags}" if body else "")
        credits = [c for c in credits if c not in mus_]
    own_ = [c for c in credits if c.startswith("ภาพจาก ")]  # 🎌 ภาพจากอนิเมะ/มังงะ: เจ้าของคือผู้สร้าง ไม่ใช่ภาพสัญญาอนุญาตเสรี
    if own_:
        post["caption"] = post["caption"].rstrip() + "\n📷 " + " · ".join(re.sub(r" · https?://\S+", "", c) for c in own_[:3])
        if post.get("youtube"):
            yt = post["youtube"]
            body, _, tags = yt["description"].rpartition("\n\n")
            yt["description"] = f"{body or yt['description']}\n\n📷 " + "\n".join(own_) + (f"\n\n{tags}" if body else "")
        credits = [c for c in credits if c not in own_]
    if credits:  # ภาพ Wikimedia Commons ต้องให้เครดิตผู้ถ่าย + สัญญาอนุญาต
        post["caption"] = post["caption"].rstrip() + "\n📷 ภาพบางส่วน: Wikimedia Commons (เครดิตเต็มในคำอธิบาย YouTube)"
        if post.get("youtube"):
            yt = post["youtube"]
            body, _, tags = yt["description"].rpartition("\n\n")
            lines = "\n".join(f"- {c}" for c in credits[:15])
            yt["description"] = f"{body or yt['description']}\n\n📷 ภาพประกอบ (Wikimedia Commons):\n{lines}" + \
                (f"\n\n{tags}" if body else "")
    return post


def _make_post(plan: dict, mode: str, provider: str, note: str = "") -> dict:
    title = (plan.get("title") or "").strip()
    summary = (plan.get("summary") or "").strip()
    items = plan.get("clips") or plan.get("scenes") or []
    lines = "\n".join(f"- {(c.get('label') or c.get('headline') or '')} {c.get('narration', '')}".strip()
                      for c in items[:12])[:2500]
    if provider != "none":
        kind = {"game": "คลิปเกม (ชื่อเกมอยู่ในข้อมูลเพิ่ม)", "story": "คลิปสั้นเล่าเรื่อง",
                "talk": "คลิปสรุปเนื้อหา",
                "product": "คลิปป้ายยาสินค้า (affiliate) — ห้ามแต่งรีวิวหรือประสบการณ์ใช้จริง"}.get(mode, "คลิปสั้น")
        prompt = f"""เขียนแคปชันโพสต์ TikTok ภาษาไทยสำหรับ{kind}นี้
ชื่อคลิป: {title}
สรุป: {summary}
{('ข้อมูลเพิ่ม: ' + note) if note else ''}
บทพากย์:
{lines}

กติกา:
- caption: 1-2 ประโยคสั้น เปิดด้วยฮุกที่ทำให้อยากดูจนจบ (คำถาม/ประโยคเร้าใจ) ใส่อีโมจิได้ 1-3 ตัว แล้วปิดด้วยชวนคอมเมนต์หรือกดติดตาม ไม่เกิน 150 ตัวอักษร ห้ามใส่แฮชแท็กในนี้
- hashtags: 5-8 อัน ผสมแท็กกว้าง (#fyp #tiktokไทย) กับแท็กเฉพาะเรื่อง ภาษาไทยหรืออังกฤษ ขึ้นต้นด้วย # ไม่มีช่องว่าง
- อย่าแต่งข้อมูลที่ไม่มีในบท

และเขียนสำหรับ YouTube Shorts ด้วย (คนดูค้นหาเจอจากชื่อ ต่างจาก TikTok):
- yt_title: ชื่อคลิปภาษาไทย ไม่เกิน 70 ตัวอักษร คำสำคัญที่คนจะค้นหาอยู่ต้นชื่อ ชวนสงสัยแต่ไม่หลอก อีโมจิได้ 1 ตัว ไม่ใส่แฮชแท็ก
- yt_description: 2-3 บรรทัด บรรทัดแรกสรุปว่าคลิปนี้เกี่ยวกับอะไร (มีคำค้นหาสำคัญ) บรรทัดถัดไปชวนกดไลก์/ติดตาม/คอมเมนต์ ห้ามใส่แฮชแท็กในนี้
- yt_hashtags: 3-5 อัน อันแรกเป็น #Shorts ที่เหลือเป็นแท็กเฉพาะเรื่อง
- yt_tags: คำค้นหา 8-15 คำ/วลี (ไทยและอังกฤษ) สำหรับช่อง "แท็ก" ใน YouTube Studio ไม่มี #
ตอบเป็น JSON เท่านั้น: {{"caption": "...", "hashtags": ["#...", "#..."],
 "yt_title": "...", "yt_description": "...", "yt_hashtags": ["#Shorts", "#..."], "yt_tags": ["...", "..."]}}"""
        try:
            data = _parse_json(ask_ai(provider, prompt))
            cap = clean_post(str(data.get("caption") or ""))
            tags = _tags(data.get("hashtags") or [])
            if cap:
                return {"caption": cap, "hashtags": tags or POST_TAGS.get(mode, POST_TAGS["talk"]), "ai": True,
                        "youtube": _youtube_post(data, title, summary, mode, tags)}
        except Exception as e:
            print("เขียนแคปชันด้วย AI ไม่ได้:", e)
    # ไม่มี AI: ใช้ชื่อ + ประโยคแรกของสรุป
    first = re.split(r"(?<=[.!?])\s|\n", re.sub(r"#\S+", "", summary).strip())[0][:120]
    cap = " ".join(x for x in [title, first if first != title else ""] if x) or "ดูให้จบ แล้วมาคุยกันในคอมเมนต์ 👇"
    found = re.findall(r"#[^\s#]+", summary)
    tags = _tags(found + POST_TAGS.get(mode, POST_TAGS["talk"]))
    return {"caption": cap + " 👇 ชอบกดติดตามด้วยนะ", "ai": False, "hashtags": tags,
            "youtube": _youtube_post({}, title, summary, mode, tags)}


YT_TAGS = {"product": ["รีวิวสินค้า", "ของดีบอกต่อ", "Shopee", "ป้ายยา"],
           "game": ["ไฮไลต์เกม", "เกมเพลย์", "เกมไทย"],
           "story": ["เรื่องเล่า", "เรื่องน่ารู้", "สาระ"], "talk": ["สรุป", "สาระ", "ความรู้"]}


def _youtube_post(data: dict, title: str, summary: str, mode: str, tk_tags: list[str]) -> dict:
    """ชื่อ + คำอธิบาย + แฮชแท็ก + แท็ก สำหรับ YouTube Shorts (ตรวจความยาวตามข้อจำกัดของ YouTube)"""
    yt_title = clean_post(str(data.get("yt_title") or "")) or clean_post(title) or "คลิปสั้นน่าดู"
    yt_title = re.sub(r"\s+", " ", yt_title).strip()[:95]  # YouTube รับไม่เกิน 100 ตัวอักษร
    desc = clean_post(str(data.get("yt_description") or "")).strip()
    if not desc:
        first = re.split(r"(?<=[.!?])\s|\n", re.sub(r"#\S+", "", summary).strip())[0][:150]
        desc = "\n".join(x for x in [first or yt_title, "ถ้าชอบ ฝากกดไลก์ กดติดตาม และคอมเมนต์บอกกันได้เลย 🙏"] if x)
    hashtags = _tags(data.get("yt_hashtags") or [])
    if not any(h.lower() == "#shorts" for h in hashtags):
        hashtags.insert(0, "#Shorts")
    for h in tk_tags:  # เติมแท็กเฉพาะเรื่องจาก TikTok (ข้ามแท็กเฉพาะ TikTok)
        if len(hashtags) >= 5:
            break
        if h.lower() not in {x.lower() for x in hashtags} and h.lower() not in ("#fyp", "#tiktokไทย", "#foryou"):
            hashtags.append(h)
    hashtags = hashtags[:5]
    raw = data.get("yt_tags") or []
    tags = [re.sub(r"[#<>,]", "", str(t)).strip() for t in (raw if isinstance(raw, list) else str(raw).split(","))]
    tags += [h.lstrip("#") for h in hashtags if h.lower() != "#shorts"] + YT_TAGS.get(mode, [])
    out, total = [], 0
    for t in dict.fromkeys(t for t in tags if t):
        if total + len(t) + 1 > 480:  # ช่องแท็กรวมไม่เกิน 500 ตัวอักษร
            break
        out.append(t[:60])
        total += len(t) + 1
    return {"title": yt_title, "description": desc + "\n\n" + " ".join(hashtags), "tags": out}


def clean_post(t: str) -> str:
    return re.sub(r"\s*#[^\s#]+", "", t).strip()


def _tags(tags) -> list[str]:
    out = []
    for t in tags if isinstance(tags, list) else str(tags).split():
        t = "#" + re.sub(r"[^0-9A-Za-z_\u00C0-\u024F\u0E00-\u0E7F\u3040-\u30FF\u3400-\u9FFF\uAC00-\uD7AF]+", "", str(t))  # จุด/ขีดในแท็ก = แท็กขาด (#.Deadpool)
        if len(t) > 1 and t.lower() not in {x.lower() for x in out}:
            out.append(t[:40])
    return out[:10]


def _ask_claude(prompt: str) -> str:
    import anthropic
    client = anthropic.Anthropic()  # อ่าน ANTHROPIC_API_KEY จาก environment
    msg = client.messages.create(model=DEFAULT_CLAUDE_MODEL, max_tokens=4000,
                                 messages=[{"role": "user", "content": prompt}])
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


_OLL_NOFMT: set[str] = set()  # รุ่นที่สั่ง format=json แล้วพัง → ไม่สั่งอีก (ขอ JSON ในคำสั่งแทน)


def _ask_ollama(prompt: str, timeout: float = 900) -> str:
    # context พอดีกับความยาวคำสั่ง (ภาษาไทย ~1 token ต่อ 1-2 ตัวอักษร) — ใหญ่เกินจะช้าและกินการ์ดจอ
    # keep_alive 0 = ตอบเสร็จคืนการ์ดจอทันที (ไม่แย่งกับงานวาดภาพ)
    import time as _t
    import urllib.error
    import thname as TN
    prompt += TN.glossary(prompt)  # 🔤 รุ่นเล็กชอบสะกดชื่ออังกฤษเป็นไทยมั่ว
    ctx = min(32768, max(4096, 1 << (len(prompt) + 3000).bit_length()))
    model = ollama_model() or DEFAULT_OLLAMA_MODEL
    t0 = _t.time()

    wants_json = "json" in prompt.lower()

    def call(fmt: bool, text: str = prompt) -> str:
        # (ลองเริ่มคำตอบด้วย "{" แล้วบนคอมบอส — Typhoon กลับใส่ {"reasoning": …} ก่อน แย่กว่าเดิม จึงไม่ใช้)
        d = {"model": model, "stream": False, "options": {"num_ctx": ctx, "temperature": 0.3}, "keep_alive": 0,
             "messages": [{"role": "user", "content": text}]}
        if fmt:
            d["format"] = "json"
        req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", data=json.dumps(d).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=max(5, timeout - (_t.time() - t0))) as r:
            return json.loads(r.read())["message"]["content"]
    try:
        out = call(model not in _OLL_NOFMT)
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", "replace")[:200]
        # Typhoon 2.1 (gemma3) บน Ollama: format=json/schema → 400 "Failed to initialize samplers" (ทดสอบแล้วบน 0.40.22 ทุกแบบ)
        if e.code != 400 or model in _OLL_NOFMT:
            raise RuntimeError(f"Ollama ตอบผิดพลาด ({e.code}): {msg}") from None
        print(f"🦙 {model} ใช้โหมดบังคับ JSON ไม่ได้ ({msg[:80]}) → ถามแบบปกติ แล้วอ่าน/ซ่อม JSON เอง")
        _OLL_NOFMT.add(model)
        out = call(False)
    print(f"⏱ Ollama ตอบใน {_t.time() - t0:.0f} วิ")
    if wants_json:  # 🛡 JSON เพี้ยน (ขาดวงเล็บ/จุลภาค) → ให้ซ่อมเองอีกรอบ (เฉพาะถ้าเหลือเวลา ≥ 25 วิ)
        try:
            _parse_json(_ollama_clean(out))
        except Exception:
            left = timeout - (_t.time() - t0)
            if left >= 25:
                try:
                    t1 = _t.time()
                    fix = call(False, "Fix this into ONE valid JSON object. Keep all content, same keys, same language. "
                                      "Reply with the JSON only.\n\n" + _ollama_clean(out)[:12000])
                    _parse_json(_ollama_clean(fix))
                    out = fix
                    print(f"🛡 Ollama ตอบ JSON เพี้ยน → ซ่อมแล้ว ({_t.time() - t1:.0f} วิ)")
                except Exception as e:
                    print("🛡 ซ่อม JSON จาก Ollama ไม่ได้:", str(e)[:80])
    return _ollama_clean(out)


def _ollama_clean(out: str) -> str:
    # Typhoon บางรุ่น "คิดออกเสียง" เป็นภาษาอังกฤษก่อนตอบ (…</think>) + แท็กเกิน </response> → ตัดทิ้ง
    out = re.sub(r"(?s)^.*?</think>", "", out) if "</think>" in out else out
    out = re.sub(r"</?(response|answer)>", "", out).strip()
    return re.sub(r"^```(?:json)?\s*|\s*```$", "", out).strip()


def _plan_without_ai(segs: list[dict], target: float) -> dict:
    """ไม่มี AI: เลือกท่อนกระจายทั่วคลิป แล้วใช้คำพูดจริงเป็นบทพากย์ตั้งต้น (ผู้ใช้แก้ได้)"""
    total = segs[-1]["end"] if segs else 0
    n = max(1, round(target / 10))
    clips, last = [], -1  # last = หมายเลขท่อนสุดท้ายที่ใช้ไปแล้ว
    for k in range(n):
        t = total * (k + 0.5) / n
        free = [j for j in range(last + 1, len(segs))]
        if not free:
            break
        i = min(free, key=lambda j: abs(segs[j]["start"] - t))
        j = i
        while j + 1 < len(segs) and segs[j + 1]["end"] - segs[i]["start"] <= 12:
            j += 1
        last = j
        text = " ".join(s["text"] for s in segs[i:j + 1])
        clips.append({"start": segs[i]["start"], "end": segs[j]["end"], "narration": text[:150]})
    clips.sort(key=lambda c: c["start"])
    return {"title": "", "summary": "(โหมดไม่ใช้ AI — แก้บทพากย์ด้านล่างได้เลย)", "clips": clips}


KEEP_MAX_SHARE = 0.22   # เสียงต้นฉบับรวมไม่เกินราว 1 ใน 5 ของคลิป (ที่เหลือพากย์ทับ)
KEEP_MAX_LEN = 9.0


def limit_original_audio(clips: list[dict]) -> None:
    """ฉากเปิดเสียงต้นฉบับ: ยาวไม่เกิน KEEP_MAX_LEN วิ และรวมไม่เกิน KEEP_MAX_SHARE ของคลิป
    (เกิน → ตัดฉากที่ยาวสุดทิ้ง) — ใช้เสียงจากต้นฉบับน้อยลง = คลิปเป็นงานสรุป/เล่าใหม่ของเราเองมากขึ้น"""
    for c in clips:
        if c.get("keep_audio") and c["end"] - c["start"] > KEEP_MAX_LEN:
            c["end"] = c["start"] + KEEP_MAX_LEN
    total = sum(c["end"] - c["start"] for c in clips) or 1
    keep = sorted([c for c in clips if c.get("keep_audio")], key=lambda c: c["end"] - c["start"])
    used = 0.0
    for c in keep:
        d = c["end"] - c["start"]
        if used + d > total * KEEP_MAX_SHARE:
            clips.remove(c)
        else:
            used += d


def keeps_original(clip: dict) -> bool:
    """ช่วงนี้เปิดเสียงต้นฉบับเต็มๆ ไหม (ติ๊ก 🔊 ไว้ หรือไม่มีบทพากย์)"""
    return bool(clip.get("keep_audio")) or not clean_text(clip.get("narration", ""))


PLAN_CONTEXT = """ข้อมูลประกอบ (สำคัญ):
- ชื่อคลิปต้นฉบับ/แฮชแท็ก: {title}
{seen}- บทต้องเล่าเรื่องที่เกิดขึ้นจริงในคลิปนี้ ให้ตรงกับชื่อคลิปและสิ่งที่เห็นในภาพ
- ถ้าคำถอดเสียงมีแต่เสียงหัวเราะ เสียงอุทาน หรือคำพูดสั้นๆ ให้เล่าจากภาพและชื่อคลิปแทน ห้ามแต่งเหตุการณ์ที่ไม่มีในคลิป

"""


def clip_frames(src: Path, duration: float, out_dir: Path, n: int = 6) -> list[Path]:
    """ภาพจากคลิปต้นฉบับ n ภาพ (กว้าง 384px) ให้ AI ดูตอนเขียนบท · เพดาน 20 วิ"""
    out = []
    for k in range(n):
        f = out_dir / f"_plan_{k}.jpg"
        try:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{duration * (k + 0.5) / n:.2f}", "-i", str(src),
                            "-frames:v", "1", "-vf", "scale=384:-2", "-q:v", "5", str(f)],
                           capture_output=True, timeout=20 / n)
            if f.exists() and f.stat().st_size:
                out.append(f)
        except Exception:
            pass
    return out


def plan_video(src: Path, duration: float, out_dir: Path) -> Path | None:
    """🎬 คลิปย่อส่งให้ Gemini ดูทั้งคลิป (ภาพเคลื่อนไหว+เสียง) — เฉพาะคลิปไม่เกิน 3 นาที · 360p เล็กพอส่งในคำขอเดียว
    เพดานย่อ 40 วิ · ใหญ่เกิน 14 MB = ไม่ใช้ (กลับไปใช้ภาพนิ่ง)"""
    if not duration or duration > 180:
        return None
    f = out_dir / "_plan.mp4"
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-t", "180",
                        "-vf", "scale=-2:360,fps=4", "-c:v", "libx264", "-preset", "veryfast", "-crf", "32",
                        "-c:a", "aac", "-b:a", "48k", "-ac", "1", "-movflags", "+faststart", str(f)],
                       capture_output=True, timeout=40)
        if f.exists() and 0 < f.stat().st_size <= 14 * 1024 * 1024:
            return f
    except Exception as e:
        print("ย่อคลิปให้ AI ดูไม่ได้ (ใช้ภาพนิ่งแทน):", str(e)[:120])
    f.unlink(missing_ok=True)
    return None


RELEVANT_PROMPT = """ชื่อคลิปต้นฉบับ: {title}
บทสรุปที่ AI เขียน: {story}

บทสรุปนี้เล่าเรื่องเดียวกับคลิปตามชื่อหรือไม่
- ถ้าชื่อคลิปไม่บอกว่าเป็นเรื่องอะไร (เช่น "Part 2", ชื่อคน, อีโมจิ) ให้ตอบ ok: true
- ตอบ ok: false เฉพาะเมื่อบทเล่าคนละเรื่องกับชื่อคลิปชัดเจน
ตอบ JSON อย่างเดียว: {{"ok": true, "why": "สั้นๆ"}}"""


def check_relevant(plan: dict, title: str, provider: str) -> str:
    """🧐 บทตรงกับคลิปไหม (เคยได้ "ความวุ่นวายในสวน" กับคลิปทดลองน้ำแข็งแห้ง ตอน Gemini รุ่นหลักไม่ว่าง)
    คืนเหตุผลถ้าไม่ตรง · "" = ตรง/ตรวจไม่ได้ · เพดาน ~20 วิ (Ollama ในเครื่องก่อน)"""
    story = (plan.get("title", "") + " — " + plan.get("summary", "") + " " +
             " ".join(c.get("narration", "") for c in plan.get("clips", [])))[:1500]
    if provider == "none" or len(re.sub(r"[#@\W_\d]", "", title)) < 6 or not story.strip(" —"):
        return ""
    prompt = RELEVANT_PROMPT.format(title=title[:300], story=story)
    import concurrent.futures as cf
    ex = cf.ThreadPoolExecutor(1)
    try:
        fut = ex.submit(_ask_gemini, prompt, None, True) if provider == "gemini" else ex.submit(ask_ai, provider, prompt)
        d = _parse_json(fut.result(timeout=25))  # เพดาน 25 วิ — ตอบไม่ทัน = ข้ามการตรวจ ไม่ให้งานค้าง
        return "" if d.get("ok", True) is not False else (str(d.get("why") or "เล่าคนละเรื่องกับชื่อคลิป"))[:200]
    except Exception as e:
        print("ตรวจว่าบทตรงกับคลิปไม่ได้ (ข้าม):", str(e)[:120] or type(e).__name__)
        return ""
    finally:
        ex.shutdown(wait=False)


OPINION_PROMPT = """บทพากย์คลิปสรุปด้านล่างยังไม่มีความเห็นของเจ้าของช่อง
ความเห็น: {want}

เลือก 1 ช่วงที่เนื้อหาเข้ากับความเห็นนี้ที่สุด แล้วเขียนบทช่วงนั้นใหม่ให้มีความเห็นนี้อยู่ด้วย พูดเป็นธรรมชาติ ใช้คำว่า "เรา" (ห้ามใช้ ผม/ฉัน/บอส)
เก็บข้อเท็จจริงเดิมของช่วงไว้ ยาวกว่าเดิมได้ไม่เกิน 60 ตัวอักษร ห้ามอีโมจิ
ถ้าสิ่งที่ฝากมาเป็นคำสั่ง (เช่น ทำให้ตลก/สั้นลง) ไม่ใช่ความเห็น ให้ตอบ k เป็น 0

{clips}

ตอบ JSON อย่างเดียว: {{"k": 2, "narration": "..."}}"""


def _key_words(t: str) -> set[str]:
    """คำสำคัญในประโยค (ไว้เทียบว่าพูดเรื่องเดียวกันไหม)"""
    skip = {"คิดว่า", "มองว่า", "เห็นว่า", "บอส", "พวกนี้", "เพราะ", "แค่", "ไม่ได้", "ไม่มี", "น่าจะ", "ความเห็น", "ส่วนตัว", "แบบนี้", "มากกว่า"}
    try:
        from pythainlp.corpus import thai_stopwords
        from pythainlp.tokenize import word_tokenize
        w = word_tokenize(t, keep_whitespace=False)
        skip |= set(thai_stopwords()) | {"คิด", "ว่า", "พวก", "ได้", "ไม่"}
    except Exception:
        w = re.findall(r"[A-Za-z0-9]+|[ก-๙]{3,}", t)
    return {x for x in w if len(x) >= 3 and x not in skip and re.search(r"[A-Za-z0-9ก-๙]", x)}


def _as_channel(t: str) -> str:
    """บอสพิมพ์ "บอสคิดว่า…" → คนดูต้องได้ยิน "เราคิดว่า…" (คนดูไม่รู้จัก "บอส")"""
    return re.sub(r"(?<![ก-๙])(?:บอส|ผม)(?=\s*(?:ก็|ว่า|คิด|มอง|เห็น|รู้สึก|ชอบ|ไม่ชอบ|อยาก|เชื่อ|เดา|สงสัย|งง))", "เรา", t or "")


def has_opinion(clips: list[dict], want: str) -> bool:
    w = _key_words(want)
    said = re.sub(r"\s+", "", " ".join(c.get("narration") or "" for c in clips))
    return not w or sum(x in said for x in w) >= max(1, 0.5 * len(w))


def put_opinion(clips: list[dict], want: str, provider: str) -> bool:
    """✍️ ความเห็นที่บอสพิมพ์มากับลิงก์ต้องอยู่ในเสียงพากย์จริง (AI ชอบเอาไปใส่แค่ในสรุป) · ขาด → เขียนช่วงหนึ่งใหม่ (เพดาน 30 วิ) · ไม่ได้ → ต่อประโยคของบอสเข้าไปตรงๆ"""
    talk = [c for c in clips if not c.get("keep_audio") and (c.get("narration") or "").strip()]
    if not talk or has_opinion(talk, want):
        return False
    try:
        d = _parse_json(run_cap(30, ask_ai, provider, OPINION_PROMPT.format(
            want=want.strip()[:400], clips="\n".join(f"ช่วงที่ {k}: {c['narration']}" for k, c in enumerate(talk, 1)))))
        k, t = int(d.get("k") or 0), clean_text(str(d.get("narration") or ""))
        if k == 0:
            return False
        if 1 <= k <= len(talk) and len(t) >= 0.6 * len(talk[k - 1]["narration"]) and has_opinion([{"narration": t}], want):
            talk[k - 1]["narration"] = t
            print(f"✍️ ใส่ความเห็นของบอสในบทช่วงที่ {k}")
            return True
    except Exception as e:
        print("✍️ ให้ AI ใส่ความเห็นไม่ได้:", str(e)[-120:] or type(e).__name__)
    m = re.match(r"^\s*(?:บอส|ผม|เรา|ฉัน|ส่วนตัว)*\s*(?:คิด|มอง|เห็น|รู้สึก)?\s*ว่า\s*(.{8,240})", want.strip(), re.S)
    if m:  # เป็นความเห็นชัดๆ → พูดตามที่บอสพิมพ์ ก่อนประโยคปิดท้าย
        talk[-1]["narration"] = "ส่วนตัวเรามองว่า " + clean_text(m.group(1)).strip() + " " + talk[-1]["narration"]
        print("✍️ ใส่ความเห็นของบอสตามที่พิมพ์ ในช่วงสุดท้าย")
        return True
    return False


def make_plan(segs: list[dict], provider: str, target: float,
              video_duration: float, title: str = "", frames: list[Path] | None = None,
              video: Path | None = None, want: str = "") -> dict:
    if not segs:
        raise RuntimeError("ไม่พบเสียงพูดในคลิป จึงสรุปไม่ได้")
    if provider == "none":
        return _plan_without_ai(segs, target)

    want = _as_channel(want)
    segs = merge_segments(segs, 350)
    prompt = PLAN_PROMPT.format(target=int(target), transcript=_transcript_block(segs))
    frames, seen = frames or [], ""
    if title or frames:
        seen = "- แนบภาพจากคลิปเรียงตามเวลามาด้วย ใช้ดูว่าในคลิปเกิดอะไรขึ้นจริง\n" if frames and provider == "gemini" else ""
        prompt = PLAN_CONTEXT.format(title=title[:300] or "-", seen=seen) + prompt
    if want.strip():  # ✍️ ความเห็น/คำสั่งที่บอสพิมพ์มาพร้อมลิงก์
        prompt = ("เจ้าของช่องฝากไว้ (ถ้าเป็นความเห็น ต้องมีอยู่ในช่อง narration จริงๆ 1 ช่วง พูดเป็นธรรมชาติ ใช้คำว่า เรา ไม่ใช่ใส่แค่ใน summary · ถ้าเป็นคำสั่งให้ทำตาม "
                  "ยกเว้นขัดกับสิ่งที่เกิดขึ้นจริงในคลิป): " + want.strip()[:600] + "\n\n" + prompt)
    raw = None
    if video and provider == "gemini":  # 🎬 ให้ Gemini ดูทั้งคลิป (เพดาน 90 วิ ไม่ทัน/ไม่ได้ → ภาพนิ่งแบบเดิม)
        import base64
        import concurrent.futures as cf
        vprompt = prompt.replace(seen, "") if seen else prompt
        vline = ("- แนบวิดีโอคลิปนี้ทั้งคลิป (ภาพ+เสียง) ดูให้จบว่าแต่ละช่วงเวลาเกิดอะไรขึ้นจริง "
                 "แล้วเล่าให้ตรงกับภาพในช่วงนั้น\n")
        vprompt = vprompt.replace("- บทต้องเล่า", vline + "- บทต้องเล่า", 1) if "- บทต้องเล่า" in vprompt \
            else vline + "\n" + vprompt
        part = [{"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(video.read_bytes()).decode()}}]
        ex = cf.ThreadPoolExecutor(1)
        try:
            import time as _tv
            t0 = _tv.time()
            raw = ex.submit(_ask_gemini, vprompt, part).result(timeout=90)
            _parse_json(raw)
            print(f"⏱ 🎬 Gemini ดูทั้งคลิปแล้วเขียนบทใน {_tv.time() - t0:.0f} วิ")
        except Exception as e:
            raw = None
            print("🎬 Gemini ดูทั้งคลิปไม่ได้/ไม่ทัน 90 วิ → ใช้ภาพนิ่งแทน:", str(e)[:150] or type(e).__name__)
        finally:
            ex.shutdown(wait=False)
    if raw is not None:
        pass
    elif frames and provider == "gemini":
        import base64
        parts = [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(f.read_bytes()).decode()}}
                 for f in frames]
        try:
            raw = _ask_gemini(prompt, extra_parts=parts)
        except Exception as e:
            if not ollama_model():
                raise
            print("🦙 Gemini ดูภาพเขียนบทไม่ได้ → Ollama เขียนจากคำถอดเสียง+ชื่อคลิป:", str(e)[:150])
            looked = ""
            try:  # 👀 ตาสำรองในคอมดูภาพแทน แล้วเล่าให้ตัวเขียนบทฟัง (เพดาน 45 วิ)
                import matcher as MT
                pick = frames[::max(1, -(-len(frames) // 12))]
                caps = MT.captions(pick, title, 45)
                looked = "\n".join(f"- วินาทีที่ {video_duration * (frames.index(f) + 0.5) / len(frames):.0f}: {c}" for f, c in zip(pick, caps) if c)
            except Exception as e2:
                print("👀 ตาสำรองดูคลิปไม่ได้:", str(e2)[:120])
            raw = _ask_ollama((f"สิ่งที่เห็นในคลิปจริง เรียงตามเวลา (ใช้ให้ตรง ห้ามเล่าขัดกับภาพ):\n{looked}\n\n" if looked else "")
                              + prompt.replace(seen, ""), timeout=600)
    else:
        raw = ask_ai(provider, prompt)
    data = _parse_json(raw)

    clips = []
    for c in data.get("clips", []):
        try:
            a = max(0, min(int(c["start_seg"]), len(segs) - 1))
            b = max(a, min(int(c.get("end_seg", a)), len(segs) - 1))
        except (KeyError, ValueError, TypeError):
            continue
        keep = bool(c.get("keep_audio"))
        clips.append({"start": segs[a]["start"],
                      "end": min(segs[b]["end"] + 0.3, video_duration),
                      "narration": "" if keep else clean_text(str(c.get("narration", ""))),
                      "_src": " ".join(sg["text"] for sg in segs[a:b + 1])[:600],
                      **({"see": str(c.get("see"))[:120]} if c.get("see") and not keep else {}),
                      **({"keep_audio": True} if keep else {})})
    clips.sort(key=lambda c: c["start"])
    # กันช่วงทับกัน
    for prev, cur in zip(clips, clips[1:]):
        if cur["start"] < prev["end"]:
            prev["end"] = cur["start"]
    clips = [c for c in clips if c["end"] - c["start"] >= 1]
    for _ in range(2):  # AI มักเลือกช่วง/เขียนบทน้อยกว่าเวลาที่ตั้ง (ตั้ง 3 นาที ได้ 1 นาที) → ขอเพิ่มช่วงที่ยังไม่ได้ใช้
        try:
            if not top_up_clips(clips, segs, provider, target, video_duration, data.get("title", "")):
                break
        except Exception as e:
            print("เพิ่มช่วงให้ครบเวลาไม่ได้:", e)
            break
    main_model = LAST_GEMINI_MODEL[0] or ""  # รุ่นที่เขียนบทหลัก (ก่อนขั้นขยายบทเรียกรุ่นอื่นทับ)
    try:  # บทสั้นกว่าเวลาภาพมาก → ให้ AI เขียนบทแต่ละช่วงให้ยาวเต็มเวลา (คลิปได้ความยาวตามที่ตั้ง)
        expand_narration(clips, provider, data.get("title", ""))
    except Exception as e:
        print("ขยายบทพากย์ไม่ได้:", e)
    if want.strip():
        put_opinion(clips, want, provider)
        for c in clips:
            c["narration"] = _as_channel(c.get("narration") or "")
    fit_clips_to_narration(clips)
    for c in clips:
        c.pop("_src", None)
    limit_original_audio(clips)
    if not clips:
        raise RuntimeError("AI ไม่ได้เลือกช่วงไฮไลต์ที่ใช้ได้ ลองใหม่อีกครั้ง")
    plan = {"title": str(data.get("title", "")), "summary": str(data.get("summary", "")), "clips": clips}
    why = check_relevant(plan, title, provider)
    if why:
        raise RuntimeError(f"🧐 บทที่ AI เขียนไม่ตรงกับคลิป ({why}) — หยุดไว้ก่อนไม่ตัดต่อคลิปมั่ว "
                           "มักเกิดตอน Gemini รุ่นหลักไม่ว่าง กด 🔁 ลองใหม่ภายหลัง (บ่าย-หัวค่ำ Gemini ว่างกว่า)")
    if provider == "gemini" and ("lite" in main_model or "lite" in (LAST_GEMINI_MODEL[0] or "")):
        plan["note"] = ("⚠️ บทนี้เขียนด้วย Gemini รุ่นเล็ก (lite) เพราะรุ่นหลักไม่ว่าง/โควตาหมด — สรุปอาจไม่ดีเท่าปกติ "
                        "ถ้าไม่พอใจ กด 🔁 ลองใหม่ ตอนบ่าย-หัวค่ำ (Gemini ว่างกว่า และโควตารีเซ็ตบ่าย 3 โมง)")
    return plan


def est_seconds(clips: list[dict]) -> float:
    """ความยาวคลิปสรุปโดยประมาณ (ช่วงพากย์ = ยาวเท่าบท ~11 ตัวอักษร/วิ, ช่วงเสียงต้นฉบับ = ยาวเท่าช่วง)"""
    t = 0.0
    for c in clips:
        n = len(re.sub(r"\s", "", c.get("narration", "")))
        t += (c["end"] - c["start"]) if c.get("keep_audio") or not n else max(2.0, n / 11.0 + 0.75)
    return t


TOPUP_PROMPT = """คุณเป็นบรรณาธิการคลิปสรุปเรื่อง คลิปสรุปตอนนี้สั้นเกินไป: ได้ประมาณ {have} วินาที แต่ต้องการ {target} วินาที
ต้องเพิ่มอีกประมาณ {need} วินาที โดยเลือก "ท่อนที่ยังไม่ได้ใช้" จากคำถอดเสียงด้านล่าง (ท่อนที่มี * ใช้ไปแล้ว ห้ามเลือกซ้ำ)
เลือกเหตุการณ์ที่ช่วยให้เรื่องเข้าใจครบขึ้น เช่นที่มาของเรื่อง เหตุการณ์ระหว่างทาง ปมขัดแย้ง ตอนคลี่คลาย
ห้ามเลือกเพลงเปิด/ปิด เครดิต และตัวอย่างตอนหน้า
บทพากย์: ผู้บรรยายเล่าเรื่องแบบบุรุษที่ 3 ต่อเนื่องกับบทเดิม ยาวประมาณ 11 ตัวอักษรต่อวินาทีของช่วง ห้ามคัดลอกบทพูดตัวละคร ห้ามอีโมจิ
เรื่อง: {title}
บทที่มีอยู่แล้ว (เรียงตามเวลา):
{story}

ตอบ JSON อย่างเดียว: {{"clips": [{{"start_seg": 10, "end_seg": 12, "narration": "..."}}]}}

คำถอดเสียง:
{transcript}"""


def top_up_clips(clips: list[dict], segs: list[dict], provider: str, target: float,
                 video_duration: float, title: str = "") -> bool:
    """คลิปสรุปสั้นกว่าเวลาที่ตั้งมาก → ให้ AI เลือกช่วงที่ยังไม่ได้ใช้เพิ่ม (เรียก AI เพิ่ม 1 ครั้ง) คืน True ถ้าเพิ่มได้"""
    have = est_seconds(clips)
    if provider == "none" or have >= target * 0.85:
        return False
    used = [(c["start"], c["end"]) for c in clips]
    def is_used(sg):
        return any(sg["start"] < b and sg["end"] > a for a, b in used)
    free = [sg for sg in segs if not is_used(sg)]
    if sum(sg["end"] - sg["start"] for sg in free) < 5:
        return False  # ใช้ต้นฉบับเกือบหมดแล้ว (ต้นฉบับสั้นกว่าที่ตั้ง)
    lines = "\n".join(f"[{i}]{'*' if is_used(sg) else ''} {sg['start']:.1f}-{sg['end']:.1f}: {sg['text']}"
                      for i, sg in enumerate(segs))
    story = "\n".join(f"- {P_fmt(c['start'])}: {c.get('narration') or '(เสียงต้นฉบับ)'}" for c in clips)
    raw = ask_ai(provider, TOPUP_PROMPT.format(have=int(have), target=int(target), need=int(target - have),
                                               title=title, story=story, transcript=lines))
    added = 0
    for c in _parse_json(raw).get("clips", []):
        try:
            a = max(0, min(int(c["start_seg"]), len(segs) - 1))
            b = max(a, min(int(c.get("end_seg", a)), len(segs) - 1))
        except (KeyError, ValueError, TypeError):
            continue
        st, en = segs[a]["start"], min(segs[b]["end"] + 0.3, video_duration)
        narr = clean_text(str(c.get("narration", "")))
        if en - st < 1 or not narr or any(st < y and en > x for x, y in used):
            continue
        clips.append({"start": st, "end": en, "narration": narr,
                      "_src": " ".join(sg["text"] for sg in segs[a:b + 1])[:600]})
        used.append((st, en))
        added += 1
    clips.sort(key=lambda c: c["start"])
    for prev, cur in zip(clips, clips[1:]):
        if cur["start"] < prev["end"]:
            prev["end"] = cur["start"]
    clips[:] = [c for c in clips if c["end"] - c["start"] >= 1]
    print(f"คลิปสั้นไป ({have:.0f}/{target:.0f} วิ) → เพิ่มอีก {added} ช่วง ได้ ~{est_seconds(clips):.0f} วิ")
    return added > 0


def P_fmt(t: float) -> str:
    return f"{int(t) // 60}:{int(t) % 60:02}"


EXPAND_PROMPT = """คุณเป็นนักพากย์สรุปเรื่อง (เช่น สรุปอนิเมะ/หนัง) ด้านล่างคือช่วงคลิปที่เลือกไว้แล้ว เรียงตามเวลา
แต่ละช่วงมี: ความยาว (วินาที), จำนวนตัวอักษรที่ต้องการ, คำพูดในต้นฉบับช่วงนั้น, และบทพากย์เดิม (สั้นเกินไป)
เรื่อง: {title}

งาน: เขียนบทพากย์ภาษาไทยใหม่ทุกช่วง ให้ยาว "ประมาณจำนวนตัวอักษรที่ต้องการ" (ขาด/เกินได้ไม่เกิน 15%)
- เล่าสรุปเรื่องต่อเนื่องทุกช่วงเหมือนเล่าให้เพื่อนฟัง: ใครเป็นใคร เกิดอะไรขึ้น ทำไมสำคัญ ผลเป็นยังไง
- อิงจากคำพูดในต้นฉบับ ห้ามแต่งเหตุการณ์ที่ไม่มี ภาษาพูดเป็นธรรมชาติ ห้ามอีโมจิ/สัญลักษณ์
- เล่าแบบผู้บรรยาย (บุรุษที่ 3) ห้ามคัดลอกบทพูดของตัวละครมาตรงๆ คำถอดเสียงอาจสะกดผิด ให้เขียนให้ถูก
- ห้ามแค่แปลตามคลิป: แทรกคำอธิบายว่าทำไม/เบื้องหลัง และความเห็นของผู้เล่า (ใช้ "เรา") ราว 1 ใน 3 ของบท
  เก็บส่วนที่เป็นความเห็น/คำอธิบายในบทเดิมไว้ ช่วงสุดท้ายปิดด้วยข้อคิดหรือคำถามชวนคอมเมนต์ ห้ามแต่งข้อเท็จจริงที่ไม่แน่ใจ
ตอบ JSON อย่างเดียว: {{"narrations": ["บทช่วงที่ 1", "บทช่วงที่ 2", ...]}} จำนวนเท่ากับจำนวนช่วง ({n})

{clips}"""


def expand_narration(clips: list[dict], provider: str, title: str = "") -> bool:
    """บทพากย์รวมสั้นกว่าเวลาภาพมาก (AI เขียนห้วนๆ) → ขอให้เขียนใหม่ให้เต็มเวลาแต่ละช่วง (เรียก AI เพิ่ม 1 ครั้ง)"""
    talk = [c for c in clips if not c.get("keep_audio")]
    if provider == "none" or not talk:
        return False
    secs = sum(c["end"] - c["start"] for c in talk)
    chars = sum(len(re.sub(r"\s", "", c.get("narration", ""))) for c in talk)
    if chars >= secs * 11 * 0.65:
        return False  # บทยาวพอแล้ว
    lines = []
    for k, c in enumerate(talk, 1):
        d = c["end"] - c["start"]
        lines.append(f"ช่วงที่ {k} | ยาว {d:.0f} วิ | ต้องการ ~{int(d * 10.5)} ตัวอักษร\n"
                     f"ต้นฉบับ: {c.get('_src', '')}\nบทเดิม: {c.get('narration', '')}")
    raw = ask_ai(provider, EXPAND_PROMPT.format(title=title, n=len(talk), clips="\n\n".join(lines)))
    new = _parse_json(raw).get("narrations") or []
    if len(new) != len(talk):
        return False
    for c, t in zip(talk, new):
        t = clean_text(str(t or ""))
        if len(t) > len(c.get("narration", "")):
            c["narration"] = t
    return True


def fit_clips_to_narration(clips: list[dict]) -> None:
    """ช่วงที่บทพากย์สั้นแต่ภาพยาว → พากย์จบแล้วเหลือแต่ภาพเงียบๆ (คนดูรู้สึกไม่ใช่การสรุป)
    ตัดภาพให้ยาวพอดีบท (อ่านไทย ~11 ตัวอักษร/วิ) — คลิปกระชับ พากย์เล่าตลอด"""
    for c in clips:
        if c.get("keep_audio"):
            continue
        n = len(re.sub(r"\s", "", c.get("narration", "")))
        if not n:
            continue
        want = n / 11.0 + 1.2
        if c["end"] - c["start"] > want * 1.5:
            c["end"] = c["start"] + max(3.0, want * 1.2)


_TONE = "\u0E48-\u0E4B"  # ่ ้ ๊ ๋


def thai_fix(t: str) -> str:
    """แก้ลำดับสระ/วรรณยุกต์ไทยที่พิมพ์ผิดลำดับ (ตัวหนังสือดูเหมือนถูกแต่วาดแล้ว "สระจม/วรรณยุกต์หาย")
    เช่น น+ำ+้ → น+้+ำ ("น้ำ"), นิคหิต+สระอา แยกกัน → สระอำ, วรรณยุกต์ซ้ำ → ตัวเดียว"""
    t = re.sub(f"\u0E4D([{_TONE}])\u0E32", "\\1\u0E33", t)      # ํ ้ า → ้ ำ
    t = re.sub(f"([{_TONE}])\u0E4D\u0E32", "\\1\u0E33", t)      # ้ ํ า → ้ ำ
    t = t.replace("\u0E4D\u0E32", "\u0E33")                       # ํ า → ำ
    t = re.sub(f"\u0E33([{_TONE}])", "\\1\u0E33", t)             # ำ ้ → ้ ำ
    t = re.sub(f"([\u0E31\u0E34-\u0E37])([{_TONE}])\\2+", r"\1\2", t)
    return re.sub(f"([{_TONE}])\\1+", r"\1", t)


_TC = r"\d{1,2}:\d{2}(?::\d{2})?"
_TC_HEAD = re.compile(rf"^\s*(?:[\[(【]\s*{_TC}(?:\s*(?:-|–|—|~|to|ถึง)\s*{_TC})?\s*[\])】]"
                      rf"|{_TC}\s*(?:-|–|—|~|to|ถึง)\s*{_TC})\s*[:：\-–—|.]?\s*(.*)$", re.I)  # [เวลา] หรือ ช่วงเวลา a-b (เวลาเดี่ยวไม่มีวงเล็บ เช่น "12:30 น." = คำพากย์)
_BR_HEAD = re.compile(r"^\s*[\[【]\s*([^\]】]{1,40}?)\s*[\]】]\s*$")


def script_heading(line: str) -> tuple[str | None, str]:
    """บรรทัดในบทที่เป็นหัวข้อ/เวลา ไม่ใช่คำพากย์ เช่น "[00:00-00:50] เปิดเรื่อง" "(1:20) ช่วงที่ 2" "[เปิดเรื่อง]"
    คืน (ชื่อหัวข้อ หรือ None ถ้าไม่ใช่หัวข้อ, คำพากย์ที่เหลือในบรรทัดนั้น)
    · มีแต่เวลา → ("", "") · เวลา + ประโยคยาว → (None, ประโยค) (ตัดเวลาทิ้ง พากย์ส่วนที่เหลือ)"""
    t = (line or "").strip()
    if not t:
        return None, ""
    m = _TC_HEAD.match(t)
    if m:
        rest = m.group(1).strip()
        if not rest:
            return "", ""
        if len(rest) <= 40 and not re.search(r"[.!?…]\s*$", rest):
            return rest.strip("[]()【】#*-–: ").strip(), ""
        return None, rest
    m = _BR_HEAD.match(t)
    if m:
        return m.group(1).strip(), ""
    return None, line


def cut_words(text: str, n: int) -> str:
    """ย่อข้อความให้ไม่เกิน n ตัวที่กินความกว้างจริง (ไม่นับสระบน-ล่าง/วรรณยุกต์) โดยไม่ตัดกลางคำ (เคยขึ้น "แก้ปัญหาได้จริ")"""
    wide = lambda s: len(re.sub(r"[ัิ-ฺ็-๎]", "", s))
    text = str(text or "").strip()
    if wide(text) <= n:
        return text
    try:
        from pythainlp.tokenize import word_tokenize
        toks = word_tokenize(text, engine="newmm", keep_whitespace=True)
    except Exception:
        toks = re.findall(r"\s+|\S+", text)
    out = ""
    for t in toks:
        if wide(out + t) > n:
            break
        out += t
    return out.strip() or text[:n]


def clean_text(t: str) -> str:
    t = re.sub(r"[\U0001F000-\U0001FAFF☀-➿*#_`~]", "", t)
    return thai_fix(re.sub(r"\s+", " ", t).strip())


# ───────────────────────── 3) เสียงพากย์ ─────────────────────────

VOICE_DIR: Path | None = None   # โฟลเดอร์เสียงตัวอย่างสำหรับโคลน (app.py ตั้งให้)
TTS_NOTES: list[str] = []      # เหตุที่ต้องถอยไปใช้เสียงสำรอง (แจ้งผู้ใช้ตอนจบ)


def clone_voices() -> list[str]:
    if not VOICE_DIR or not VOICE_DIR.exists():
        return []
    return sorted(f.stem for f in VOICE_DIR.glob("*.wav"))


def voice_list() -> list[dict]:
    import voice as V
    out = [{**v, "group": "edge"} for v in THAI_VOICES]
    out += [{"id": f"gemini:{n}", "name": f"✨ Gemini {n} ({d})", "group": "gemini"} for n, d in V.GEMINI_VOICES]
    out += [{"id": f"clone:{n}", "name": f"🎙️ เสียงฉัน: {n}", "group": "clone"} for n in clone_voices()]
    if V.eleven_ready():
        out += [{"id": f"eleven:{v['id']}", "name": f"🎤 ElevenLabs {v['name']}" + (f" ({v['desc']})" if v["desc"] else "")
                 + (" · ต้องแพ็กเสียเงิน" if v.get("library") else ""),
                 "group": "eleven"} for v in V.eleven_voices()[:60]]
    if V.paxa_ready():
        out += [{"id": f"paxa:{i}", "name": f"🇹🇭 Paxa {i} ({d})", "group": "paxa"} for i, _, d in V.PAXA_VOICES]
    return out


def valid_voice(v: str) -> bool:
    if not v:
        return False
    if v.startswith("gemini:"):
        import voice as V
        return v[7:] in {n for n, _ in V.GEMINI_VOICES}
    if v.startswith("clone:"):
        return v[6:] in clone_voices()
    if v.startswith("eleven:"):
        import voice as V
        return V.eleven_ready() and len(v) > 10
    if v.startswith("paxa:"):
        import voice as V
        return V.paxa_ready() and v[5:] in {i for i, _, _ in V.PAXA_VOICES}
    return v in {x["id"] for x in THAI_VOICES}


def _note(msg: str) -> None:
    if msg not in TTS_NOTES:
        TTS_NOTES.append(msg)
        print("เสียงพากย์:", msg)


def _speakable(text: str) -> str:
    """ล้างอักขระที่ Edge TTS อ่านไม่ได้ (อีโมจิ, markdown, สัญลักษณ์แปลกๆ) — ข้อความที่มีแต่พวกนี้ทำให้ได้ error 'No audio was received'"""
    t = re.sub(r"[*_#`~|<>\[\]{}^\\]", " ", text or "")
    t = "".join(ch for ch in t if ch.isalnum() or ch.isspace() or ch in ".,!?;:'\"-()%/+&@฿$…–—“”‘’ๆฯ"
                or 0x0E00 <= ord(ch) <= 0x0E7F)
    return re.sub(r"\s+", " ", t).strip()


def _silence(out_mp3: Path, sec: float) -> None:
    run(["ffmpeg", "-y", "-hide_banner", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{sec:.2f}",
         "-c:a", "libmp3lame", "-q:a", "4", str(out_mp3)])


GENDER = {"th-TH-PremwadeeNeural": "f", "th-TH-AcharaNeural": "f", "th-TH-NiwatNeural": "m"}


def _edge_order(voice: str) -> list[str]:
    """เสียงสำรอง: เพศเดียวกันก่อน (หญิง→หญิง) จะได้ไม่เปลี่ยนจากเสียงผู้หญิงเป็นผู้ชาย"""
    rest = [x["id"] for x in THAI_VOICES if x["id"] != voice]
    return [voice] + sorted(rest, key=lambda v: GENDER.get(v) != GENDER.get(voice))


def _edge_tts(text: str, out_mp3: Path, voice: str, rate: int, switch: bool = True) -> str | None:
    """Edge TTS + กันพัง: ล้างข้อความ → ลองซ้ำเสียงเดิม (เซิร์ฟเวอร์ Microsoft สะดุดบ่อย)
    switch=True: ยังไม่ได้ → ลองเสียงไทยตัวอื่น → สุดท้ายใส่ช่วงเงียบ   switch=False: ไม่ได้ → คืน None
    คืนชื่อเสียงที่ใช้จริง"""
    import time
    import edge_tts

    clean = _speakable(text)
    if not re.search(r"[0-9A-Za-z\u0E01-\u0E4E]", clean):
        _silence(out_mp3, 1.0)
        return voice

    async def go(v: str, r: int):
        comm = edge_tts.Communicate(clean, v, rate=f"{r:+d}%")
        await comm.save(str(out_mp3))

    voices = _edge_order(voice)
    tries = [(voice, rate)] * 3 + [(voice, 0)] + ([(x, 0) for x in voices[1:]] if switch else [])
    last = None
    t0 = time.time()
    for attempt, (v, r) in enumerate(tries):
        try:
            out_mp3.unlink(missing_ok=True)
            asyncio.run(go(v, r))
            if out_mp3.exists() and out_mp3.stat().st_size > 800:
                if time.time() - t0 > 4:
                    print(f"⏱ Edge TTS ช้า {time.time() - t0:.0f} วิ (ลอง {attempt + 1} ครั้ง)")
                return v
            print(f"Edge TTS ลองครั้งที่ {attempt + 1} ได้ไฟล์ว่าง ({v})")
        except Exception as e:
            last = e
            print(f"Edge TTS ลองครั้งที่ {attempt + 1} ไม่ได้ ({v}): {e}")
        time.sleep(min(8, 2.0 * (attempt + 1)))
    if not switch:
        return None
    # ใช้ไม่ได้เลย (เน็ตหลุด/Microsoft บล็อกชั่วคราว) → ใส่เงียบตามความยาวประมาณ ไม่ให้คลิปพัง
    _note(f"สร้างเสียงพากย์บางท่อนไม่ได้ ({last}) — ใส่ช่วงเงียบแทน ลองกดทำใหม่อีกครั้งภายหลัง "
          "หรือถ้าเป็นทุกท่อน ให้อัปเดต edge-tts: .venv\\Scripts\\python -m pip install -U edge-tts")
    _silence(out_mp3, max(1.5, len(clean) / 11.5))
    return voice


def tts(text: str, out_mp3: Path, voice: str, rate: int, tone: str = "natural",
        note: Callable[[str], None] | None = None, switch: bool = True) -> str | None:
    """สร้างเสียงพากย์ 1 ท่อน คืนชื่อเสียงที่ใช้จริง (อาจเป็นเสียงสำรอง) — switch=False แล้วทำไม่ได้ คืน None"""
    try:
        import voice as V
        text = V.speakable_all([text])[0]
    except Exception:
        pass
    used = _tts_raw(text, out_mp3, voice, rate, tone, note, switch)
    if used is None:
        return None
    _tidy_voice(out_mp3)
    return used


VOICE_NAMES = {"th-TH-PremwadeeNeural": "เปรมวดี", "th-TH-NiwatNeural": "นิวัฒน์", "th-TH-AcharaNeural": "อัจฉรา"}


GEMINI_BATCH = True   # รวดเดียว + เทียบคำด้วย Whisper (ไม่แน่ใจ → ทีละท่อนเอง)


LAST_TTS_USED: list[str] = []  # เสียงที่ใช้จริงของแต่ละท่อนในรอบล่าสุด (ไว้เก็บแคชเฉพาะท่อนที่ได้เสียงที่เลือก)


def tts_all(texts: list[str], workdir: Path, voice: str, rate: int, tone: str,
            progress: Progress, total: float = 100) -> list[Path | None]:
    """สร้างเสียงพากย์ทุกท่อนก่อนตัดต่อ — ทั้งคลิปต้องเป็นเสียงเดียวกันเสมอ:
    ท่อนไหนสร้างไม่ได้ → ข้ามไปก่อน แล้ววนกลับมาลองเสียงเดิมอีกรอบ (เซิร์ฟเวอร์มักหายสะดุดเอง)
    ยังไม่ได้จริงๆ → เปลี่ยนเป็นเสียงสำรองทั้งคลิป (ทำทุกท่อนใหม่) ไม่สลับเสียงไปมากลางคลิป"""
    import time
    try:  # 🗣 คำอังกฤษ → คำอ่านไทย (เสียงพากย์ไม่เพี้ยนเป็นภาษาอื่น/ไม่สะกดทีละตัว) — ซับยังใช้บทเดิม
        import voice as V
        texts = V.speakable_all(list(texts))
    except Exception as e:
        print("แปลงคำอ่านคำอังกฤษไม่ได้:", str(e)[-200:])
    n = max(1, len(texts))
    outs: list[Path | None] = [None] * len(texts)
    used: list[str] = [""] * len(texts)
    failed: list[int] = []
    cur = voice
    # สร้างเสียง Gemini รวดเดียว (ประหยัดโควตา) แล้วตัดแบ่งตามคำที่ถอดเสียงได้จริง ตรวจแล้วไม่แน่ใจ → ทำทีละท่อนแบบเดิม
    if GEMINI_BATCH and voice.startswith("gemini:") and sum(1 for t in texts if t) > 1:
        import voice as V
        idx = [i for i, t in enumerate(texts) if t]
        files = [workdir / f"narr_{i:03}.mp3" for i in idx]
        try:  # ทั้งบทในคำขอเดียว (ประหยัดโควตาฟรี + น้ำเสียงต่อเนื่อง)
            V.gemini_tts_batch([texts[i] for i in idx], files, voice[7:], tone, rate,
                               lambda m: progress(total * 0.3, m))
            for i, f in zip(idx, files):
                _tidy_voice(f)
                outs[i] = f
            LAST_TTS_USED[:] = [voice if t else "" for t in texts]
            return outs
        except Exception as e:
            print("สร้างเสียง Gemini รวดเดียวไม่ได้ → ทำทีละท่อน:", e)
    for i, text in enumerate(texts):
        if not text:
            continue
        progress(i / n * total, f"สร้างเสียงพากย์ท่อนที่ {i + 1}/{n}")
        outs[i] = workdir / f"narr_{i:03}.mp3"
        u = tts(text, outs[i], cur, rate, tone, note=lambda m, i=i: progress(i / n * total, m), switch=False)
        if u is None:
            failed.append(i)
            if len(failed) >= 2 and _edge_voice(cur):
                g = _edge_to_gemini(texts, outs, cur, rate, tone, workdir, lambda m: progress(i / n * total, m))
                if g:
                    return g
        else:
            used[i] = u
            if u != cur:  # เสียง Gemini/โคลนใช้ไม่ได้ ถอยไปเสียงสำรองแล้ว → ใช้เสียงสำรองนั้นต่อทั้งคลิป
                cur = u
    if voice.startswith("gemini:") and failed:
        import voice as V
        while V.switch_model():  # รุ่นเสียงที่ใช้อยู่โควตาวันนี้หมด → ทำใหม่ทั้งคลิปด้วยรุ่นอื่นที่ยังมีโควตา
            progress(total, "โควตาเสียง Gemini รุ่นนี้หมด — สร้างเสียงใหม่ทั้งคลิปด้วยอีกรุ่น (เสียงไม่สลับกลางคลิป)")
            failed = []
            for i, text in enumerate(texts):
                if text:
                    progress(total, f"สร้างเสียงท่อนที่ {i + 1}/{n} ด้วยอีกรุ่น")
                    u = tts(text, outs[i], voice, rate, tone, switch=False)
                    used[i] = u or ""
                    if u is None:
                        failed.append(i)
            if not failed:
                break
    for rnd in range(2):  # วนกลับมาลองท่อนที่พลาดด้วยเสียงเดิม
        if not failed:
            break
        progress(total, f"บางท่อนสร้างเสียงไม่ได้ — รอแล้วลองใหม่ด้วยเสียงเดิม ({len(failed)} ท่อน)")
        time.sleep(10 * (rnd + 1))
        again = []
        for k_, i in enumerate(failed):
            progress(total, f"ลองสร้างเสียงท่อนที่ {i + 1} ใหม่ ({k_ + 1}/{len(failed)})")  # จุดเช็กปุ่มยกเลิกด้วย
            u = tts(texts[i], outs[i], cur, rate, tone, switch=False)
            if u is None:
                again.append(i)
            else:
                used[i] = u
        failed = again
    if failed:  # เสียงนี้ใช้ไม่ได้จริงๆ → หาเสียงสำรองที่ใช้ได้ แล้วใช้ทั้งคลิป
        i0 = failed[0]
        backup = tts(texts[i0], outs[i0], cur, rate, tone, switch=True) or cur
        used[i0] = backup
        failed = failed[1:]
    else:
        backup = None
    want = backup or cur
    redo = [k for k, u in enumerate(used) if texts[k] and (u != want or k in failed)]
    for j, k in enumerate(redo):
        progress(total, f"ทำเสียงท่อนอื่นใหม่ให้เป็นเสียงเดียวกันทั้งคลิป ({j + 1}/{len(redo)})")
        used[k] = tts(texts[k], outs[k], want, rate, tone, switch=True) or want
    if want != voice:
        _note(f"ทั้งคลิปใช้เสียง{VOICE_NAMES.get(want, want)}แทน{VOICE_NAMES.get(voice, '')} "
              "เพราะเสียงที่เลือกสร้างไม่ได้ช่วงนี้ — เสียงไม่สลับกลางคลิป")
    LAST_TTS_USED[:] = [u if outs[k] and Path(outs[k]).exists() else "" for k, u in enumerate(used)]
    return outs


def _edge_voice(v: str) -> bool:
    return v.startswith("th-TH-") or v.endswith("Neural")


def _edge_to_gemini(texts: list[str], outs: list, voice: str, rate: int, tone: str, workdir: Path,
                    note) -> list | None:
    """🗣 Edge (Microsoft) ล่ม/ตัดการเชื่อมต่อ 2 ท่อนแล้ว → ทำเสียงทั้งคลิปด้วย Gemini แทน (เพศเดียวกัน · ทั้งคลิปเสียงเดียว)
    (เคยรอ Edge ลองซ้ำจนพากย์ 12 ท่อนใช้ 9 นาที) · ไม่มีคีย์/โควตาหมด → None ทำแบบเดิมต่อ · ไม่แตะ Paxa (เสียเครดิต)"""
    if not os.environ.get("GEMINI_API_KEY"):
        return None
    import voice as V
    gv = "Charon" if "Niwat" in voice else "Kore"
    idx = [i for i, t in enumerate(texts) if t]
    files = [workdir / f"narr_{i:03}.mp3" for i in idx]
    note("เสียง Microsoft ล่มช่วงนี้ — เปลี่ยนเป็นเสียง Gemini ทั้งคลิป")
    try:
        V.gemini_tts_batch([texts[i] for i in idx], files, gv, tone, rate, note)
    except Exception as e:
        print("เสียงสำรอง Gemini ใช้ไม่ได้ (ลอง Edge ต่อแบบเดิม):", str(e)[-200:])
        return None
    for i, f in zip(idx, files):
        _tidy_voice(f)
        outs[i] = f
    LAST_TTS_USED[:] = [f"gemini:{gv}" if t else "" for t in texts]
    _note(f"ทั้งคลิปใช้เสียง Gemini {gv} แทน{VOICE_NAMES.get(voice, voice)} เพราะเสียง Microsoft ล่มช่วงนี้ — เสียงไม่สลับกลางคลิป")
    return outs


def _tidy_voice(f: Path) -> None:
    """ตัดช่วงเงียบหัว-ท้ายที่ระบบเสียงแถมมา (ไม่งั้นรอยต่อฉากเงียบนาน ฟังสะดุด)
    + ปรับความดังให้เท่ากันทุกฉาก (เสียง AI แต่ละเจ้า/แต่ละท่อนดังไม่เท่ากัน)"""
    tmp = f.with_name(f.stem + "_tidy.mp3")
    try:
        run(["ffmpeg", "-y", "-hide_banner", "-i", str(f), "-af",
             "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,areverse,"
             "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.12,areverse,"
             "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "44100", "-c:a", "libmp3lame", "-q:a", "2", str(tmp)])
        if probe(tmp)["duration"] > 0.3:
            tmp.replace(f)
    except Exception as e:
        print("ปรับเสียงพากย์ไม่ได้ (ใช้เสียงเดิม):", str(e)[-150:])
    finally:
        tmp.unlink(missing_ok=True)


def _tts_raw(text: str, out_mp3: Path, voice: str, rate: int, tone: str = "natural",
             note: Callable[[str], None] | None = None, switch: bool = True) -> str | None:
    """voice: th-TH-…Neural (Edge) | gemini:<ชื่อ> | clone:<ชื่อเสียงตัวอย่าง>
    ถ้าเสียง Gemini/โคลนใช้ไม่ได้ จะถอยไปใช้ Edge TTS ให้อัตโนมัติ (งานไม่พัง)"""
    import voice as V
    fallback = THAI_VOICES[0]["id"]
    if voice.startswith("gemini:"):
        name = voice[7:]
        if name in ("Puck", "Charon", "Fenrir"):
            fallback = "th-TH-NiwatNeural"
        try:
            V.gemini_tts(text, out_mp3, name, tone, rate)
            return voice
        except Exception as e:
            if not switch and not V.gemini_off():
                return None  # สะดุดชั่วคราว → ให้ tts_all วนกลับมาลองเสียง Gemini เดิมอีกรอบ
            _note(f"ใช้เสียง Gemini ไม่ได้ ({e}) — ใช้เสียงเปรมวดี/นิวัฒน์แทน")
    elif voice.startswith("eleven:"):
        try:
            V.eleven_tts(text, out_mp3, voice[7:], rate)
            return voice
        except Exception as e:
            if not switch and not V.eleven_off():
                return None  # สะดุดชั่วคราว → วนกลับมาลองเสียงเดิม
            _note(f"ใช้เสียง ElevenLabs ไม่ได้ ({e}) — ใช้เสียงเปรมวดีแทนทั้งคลิป")
    elif voice.startswith("paxa:"):
        if dict((i, g) for i, g, _ in V.PAXA_VOICES).get(voice[5:]) == "m":
            fallback = "th-TH-NiwatNeural"
        try:
            V.paxa_tts(text, out_mp3, voice[5:], rate)
            return voice
        except Exception as e:
            if not switch and not V.paxa_off():
                return None  # สะดุดชั่วคราว → วนกลับมาลองเสียงเดิม
            _note(f"ใช้เสียง Paxa ไม่ได้ ({e}) — ใช้เสียงมาตรฐานแทนทั้งคลิป")
    elif voice.startswith("clone:"):
        fallback = "th-TH-NiwatNeural"
        name = voice[6:]
        ref = VOICE_DIR / f"{name}.wav" if VOICE_DIR else None
        try:
            if not ref or not ref.exists():
                raise RuntimeError("ไม่พบเสียงตัวอย่าง")
            txt = ref.with_suffix(".txt")
            V.clone_tts(text, out_mp3, ref, txt.read_text("utf-8").strip() if txt.exists() else "", rate,
                        progress=note)
            return voice
        except Exception as e:
            if not switch:
                return None
            _note(f"โคลนเสียงไม่ได้ ({str(e)[:150]}) — ใช้เสียงนิวัฒน์แทน")
    elif voice not in {v["id"] for v in THAI_VOICES}:
        voice = fallback
    else:
        fallback = voice
    return _edge_tts(text, out_mp3, fallback, rate, switch)


# ───────────────────────── 4) ตัดต่อ ─────────────────────────

FONT_DIR = Path(os.environ.get("FONT_DIR") or Path(__file__).resolve().parent / "fonts")


def thai_font() -> str:
    """ชื่อฟอนต์ไทยสำหรับซับ/ข้อความ (Kanit ถ้าดาวน์โหลดไว้ ไม่งั้นใช้ฟอนต์ในเครื่อง)"""
    if os.environ.get("SUB_FONT"):
        return os.environ["SUB_FONT"]
    if (FONT_DIR / "Kanit-Bold.ttf").exists() or (FONT_DIR / "Kanit-SemiBold.ttf").exists():
        return "Kanit"
    if sys.platform.startswith("win"):
        return "Tahoma"
    if sys.platform == "darwin":
        return "Thonburi"
    return "Loma"


# ───── ข้อความไทยทั้งหมดวาดด้วย libass (ไฟล์ .ass) ─────
# drawtext ของ ffmpeg รุ่นเก่า (เช่น 4.4 บน Colab) จัดวางสระ/วรรณยุกต์ไทยไม่ได้ → ตัวอักษรเพี้ยน
# libass จัดวางภาษาไทยได้ถูกต้อง และทำแอนิเมชัน (เลื่อน/จาง) ได้

def _ff_path(p: Path) -> str:
    """path สำหรับใส่ใน filter ของ ffmpeg (รองรับ Windows C:\\...)"""
    return "'" + str(p).replace("\\", "/").replace(":", "\\:").replace("'", "") + "'"


def ass_filter(name: str) -> str:
    # ใช้ฟิลเตอร์ ass + shaping=complex (HarfBuzz) — ฟิลเตอร์ subtitles ใช้การจัดวางแบบง่าย
    # ทำให้วรรณยุกต์ที่ซ้อนบนสระบน (นี้ ที่ น้ำ) ไปทับสระจน "จม/หาย" กับฟอนต์อย่าง Kanit
    f = f"ass=filename={name}:shaping=complex"
    if FONT_DIR.exists():
        f += f":fontsdir={_ff_path(FONT_DIR)}"
    return f


def _ass_color(hex_rgb: str, alpha: int = 0) -> str:
    h = hex_rgb.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _ass_time(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def ass_text(text: str) -> str:
    text = thai_fix(text)
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", "\\N")


class Ass:
    """สร้างไฟล์ซับ .ass: หน่วยเป็นพิกเซลของวิดีโอจริง (PlayRes = ขนาดวิดีโอ)"""

    def __init__(self, W: int, H: int):
        self.W, self.H = W, H
        self.styles: list[str] = []
        self.events: list[str] = []
        vertical = H > W
        f = thai_font()
        u = H if vertical else H * 1.75        # หน่วยอ้างอิงขนาดตัวอักษร (แนวนอน: ตัวใหญ่พอให้อ่านบนมือถือ/ทีวี)
        white, black = _ass_color("FFFFFF"), _ass_color("000000")
        # Name,Font,Size,Primary,Secondary,Outline,Back,Bold,Italic,Underline,Strike,ScaleX,ScaleY,
        # Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
        self.style("Sub", f, u * 0.034, white, black, _ass_color("000000", 0x60), 1, 1, 4.5, 1, 2,
                   40, 40, int(H * (0.14 if vertical else 0.06)))
        self.style("Head", f, u * 0.040, white, _ass_color("0B1020", 0x30), _ass_color("0B1020", 0x30), 1, 3, 20, 0, 8,
                   60, 60, 0)
        self.style("Brand", f, u * 0.024, _ass_color("FFFFFF", 0x14), black, black, 1, 1, 3, 0, 7,
                   40, 40, int(H * (0.065 if vertical else 0.035)))
        self.style("Pop", f, u * (0.052 if vertical else 0.046), white, black, _ass_color("000000", 0x60), 1, 1, 7, 3, 2,
                   50, 50, int(H * (0.24 if vertical else 0.09)))
        # กล่องสีพอดีข้อความ (BorderStyle 3) สำหรับโมชันกราฟิก "คำสำคัญ"
        self.style("GBox", f, u * 0.04, _ass_color("1A1A1A"), _ass_color("FFD43B"), _ass_color("FFD43B"), 1, 3, 18, 0, 5,
                   40, 40, 0)
        self.style("Top", f, u * 0.05, white, black, _ass_color("000000", 0x50), 1, 1, 6, 3, 8, 30, 30, 0)
        self.style("TopBox", f, u * 0.05, white, _ass_color("000000", 0x40), _ass_color("000000", 0x40),
                   1, 3, 14, 0, 8, 30, 30, 0)
        # ซับเสียงพูดของบอส (เกมเพลย์): ตัวขาวหนา ขอบดำหนา กลางล่าง เหนือแถบสกิลในเกม
        self.style("Talk", f, u * (0.065 if vertical else 0.07), white, black, _ass_color("000000", 0x60), 1, 1, 8, 2, 2,
                   40, 40, int(H * (0.2 if vertical else 0.17)))
        self.style("Title", f, u * 0.05, white, black, _ass_color("000000", 0x70), 1, 3, 22, 0, 2,
                   50, 50, int(H * (0.2 if vertical else 0.12)))

    def style(self, name, font, size, primary, outline, back, bold, border_style, outline_w, shadow,
              align, ml, mr, mv):
        self.styles.append(
            f"Style: {name},{font},{int(size)},{primary},{primary},{outline},{back},{-1 if bold else 0},"
            f"0,0,0,100,100,0,0,{border_style},{outline_w},{shadow},{align},{ml},{mr},{mv},1")

    def add(self, style: str, t0: float, t1: float, text: str, tags: str = "") -> None:
        if not text.strip() or t1 <= t0:
            return
        self.events.append(f"Dialogue: 0,{_ass_time(t0)},{_ass_time(t1)},{style},,0,0,0,,"
                           f"{('{' + tags + '}') if tags else ''}{ass_text(text)}")

    def subs(self, narration: str, start: float, dur: float, max_chars: int, pop: bool = False) -> None:
        if pop:
            return self.pop_subs(narration, start, dur, max_chars)
        for t0, t1, chunk in sub_chunks(narration, start, dur, max_chars):
            self.add("Sub", t0, t1, chunk)

    def pop_subs(self, narration: str, start: float, dur: float, max_chars: int) -> None:
        """ซับเด้งทีละคำแบบคลิปไวรัล: ตัวใหญ่ทีละท่อนสั้นๆ คำที่กำลังพูดเป็นสีเหลือง + เด้งขยาย"""
        hi = _ass_color("FFD43B")
        limit = max(8, int(max_chars * 0.6))
        for chunk in pop_chunks(narration, start, dur, limit):
            c0 = chunk[0][1]
            for k, (_, t0, t1) in enumerate(chunk):
                t1 = chunk[k + 1][1] if k + 1 < len(chunk) else t1
                body = ""
                for m, (tok, _, _) in enumerate(chunk):
                    sep = " " if tok.startswith(" ") and m else ""
                    word = ass_text(tok.strip())
                    if m == k:
                        body += (sep + "{\\c" + hi + "&\\fscx112\\fscy112\\t(0,90,\\fscx122\\fscy122)"
                                 "\\t(90,200,\\fscx112\\fscy112)}" + word + "{\\r}")
                    else:
                        body += sep + word
                intro = "\\fscx70\\fscy70\\t(0,120,\\fscx100\\fscy100)" if t0 == c0 else ""
                if t1 > t0:
                    self.events.append(f"Dialogue: 0,{_ass_time(t0)},{_ass_time(t1)},Pop,,0,0,0,,"
                                       f"{{{intro}}}{body}" if intro else
                                       f"Dialogue: 0,{_ass_time(t0)},{_ass_time(t1)},Pop,,0,0,0,,{body}")

    def headline(self, text: str, t0: float, t1: float, y: int) -> None:
        """หัวข้อกล่องสี เลื่อนขึ้น + จางเข้า"""
        x = self.W // 2
        self.add("Head", t0, t1, text, f"\\an8\\move({x},{y + 70},{x},{y},0,450)\\fad(350,200)")

    def toptext(self, text: str, t1: float, x: int, y: int, align: int = 8, box: bool = False) -> None:
        """ข้อความหัวเรื่องกลางจอด้านบน (เช่น "Soul Eater | ตอนที่ 2") — | หรือขึ้นบรรทัด = บรรทัดใหม่ บรรทัดที่ 2 สีเหลือง"""
        lines = [ln.strip() for ln in re.split(r"\s*(?:\||\n)\s*", text) if ln.strip()][:3]
        if not lines:
            return
        vertical = self.H > self.W
        base = (self.H if vertical else self.H * 1.25) * 0.05
        # ตัวไทยมีสระ/วรรณยุกต์ที่ไม่กินที่แนวนอน → ไม่นับ
        vis = max(len(re.sub(r"[\u0E31\u0E34-\u0E3A\u0E47-\u0E4E]", "", ln)) for ln in lines)
        size = int(max(self.H * 0.022, min(base, self.W * 0.9 / max(1, vis * 0.56))))
        yellow = _ass_color("FFD43B")
        body = "\\N".join(ass_text(ln) if k == 0 else "{\\c" + yellow + "&}" + ass_text(ln) + "{\\r}"
                           for k, ln in enumerate(lines))
        bs = "\\bord6\\shad3" if not box else "\\bord14\\shad0"
        # ไม่ใส่เฟด — ขึ้นค้างตลอดทุกช่วง (เฟดทุกช่วงจะดูกะพริบตอนต่อคลิป)
        self.events.append(f"Dialogue: 1,{_ass_time(0)},{_ass_time(t1)},{'TopBox' if box else 'Top'},,0,0,0,,"
                           f"{{\\an{align}\\pos({x},{y})\\fs{size}{bs}}}{body}")

    def brand(self, text: str, t1: float, x: int = 40) -> None:
        self.add("Brand", 0, t1, text, f"\\an7\\pos({x},{int(self.H * (0.065 if self.H > self.W else 0.035))})")

    def write(self, path: Path) -> bool:
        if not self.events:
            return False
        path.write_text(
            "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\n"
            f"PlayResX: {self.W}\nPlayResY: {self.H}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
            "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n" + "\n".join(self.styles) +
            "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n" +
            "\n".join(self.events) + "\n", encoding="utf-8")
        return True


def _srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


# สระ/วรรณยุกต์ที่ต้องติดกับพยัญชนะข้างหน้า และสระที่ต้องติดกับพยัญชนะข้างหลัง
_TH_AFTER = set("ะัาำิีึืฺุู็่้๊๋์ํๅ")
_TH_BEFORE = set("เแโใไ")
_TH_MID = set("ัิีึืฺุู็่้๊๋")  # สระบน/ล่าง/วรรณยุกต์ — มักมีตัวสะกดตามหลัง อย่าตัดต่อจากตัวนี้


def _thai_cut(w: str, n: int) -> int:
    """หาจุดตัดคำไทยยาวที่ไม่ผ่ากลางสระ/วรรณยุกต์ (ถอยหลังไม่เกิน 8 ตัว)"""
    for k in range(n, max(n - 8, 1), -1):
        if w[k] not in _TH_AFTER and w[k - 1] not in _TH_BEFORE and w[k - 1] not in _TH_MID:
            return k
    return n


_SUB_NAMES: set[str] = set()   # ชื่อเฉพาะของคลิปนี้ (AI บอก) — ซับไม่ตัดกลางชื่อ
_SUB_BASE = {"บอกว่า", "เนื้อเยื่อ", "แมมมอธ"}  # คำที่ตัวตัดคำแบ่งผิดบ่อย
_SUB_TRIE: dict = {}


def set_sub_names(names) -> None:
    _SUB_NAMES.clear()
    _SUB_NAMES.update(n for n in names or [] if n)


def _sub_dict():
    """พจนานุกรมตัดคำ + ชื่อเฉพาะ (สร้างครั้งเดียวต่อชุดชื่อ ~0.3 วิ)"""
    key = tuple(sorted(_SUB_NAMES))
    if _SUB_TRIE.get("k") != key:
        from pythainlp.corpus import thai_words
        from pythainlp.util import dict_trie
        base = set(thai_words()) | _SUB_BASE
        _SUB_TRIE.update(k=key, t=dict_trie(base | _SUB_NAMES), w=base | _SUB_NAMES)
    return _SUB_TRIE["t"], _SUB_TRIE["w"]


def _join_broken(toks: list[str], known: set) -> list[str]:
    """เศษคำที่ไม่ใช่คำจริง ("ฮา|วเลอร์" "มอ|ส" "เท|น") → ติดกับชิ้นข้างๆ ไม่ให้ซับไฮไลต์ครึ่งคำ"""
    out: list[str] = []
    glue = False
    for t in toks:
        th = bool(re.fullmatch(r"[ก-๙]+", t))
        bad = th and t not in known and t not in ("ๆ",)
        prev = bool(out and re.fullmatch(r"[ก-๙]+", out[-1]))
        if prev and th and (glue or bad) and len(out[-1]) + len(t) <= 14:
            out[-1] += t
            glue = False
        else:
            out.append(t)
            glue = bad and len(t) <= 4  # เศษสั้นขึ้นต้นคำ → รอติดกับชิ้นถัดไป
    return out


def _words(text: str) -> list[str]:
    """แยกคำ: ใช้ pythainlp ถ้ามี (ตัดคำไทยได้ถูก) ไม่งั้นแยกตามช่องว่าง"""
    try:
        from pythainlp.tokenize import word_tokenize
        trie, known = _sub_dict()
        toks = _join_broken(word_tokenize(text, engine="newmm", keep_whitespace=True, custom_dict=trie), known)
        out, cur = [], ""
        for t in toks:  # รวมเป็น "คำ" ที่ไม่มีช่องว่าง แต่เก็บจุดตัดคำไทยไว้ด้วย \u200b
            if t.isspace():
                if cur:
                    out.append(cur)
                cur = ""
            else:
                cur += ("\u200b" if cur else "") + t
        if cur:
            out.append(cur)
        return _glue_marks(out)
    except Exception:
        return _glue_marks(text.split())


_GLUE = set("ๆฯ!?.,…)]”\"'") | _TH_AFTER


def glue_mai_yamok(t: str) -> str:
    """ "ต่าง ๆ" → "ต่างๆ" กันซับ/ช็อตขึ้นต้นด้วย ๆ"""
    return re.sub(r"(?<=\S)[ \t\u00a0]+(?=[ๆฯ])", "", t or "")


def _glue_marks(ws: list[str]) -> list[str]:
    """ไม้ยมก/ฯ/เครื่องหมายวรรคตอน/สระตามหลัง ห้ามขึ้นต้นบรรทัดซับ → ติดกับคำก่อนหน้า ("ต่าง ๆ" → "ต่างๆ")"""
    out: list[str] = []
    for w in ws:
        p = w.replace("\u200b", "")
        if out and p and p[0] in _GLUE:
            out[-1] = out[-1] + w
        else:
            out.append(w)
    return out


_TH_SILENT = set("ัิีึืฺุู็่้๊๋์ํ")  # สระบน/ล่าง/วรรณยุกต์ ไม่กินเวลาพูดเพิ่ม


def _speak_len(t: str) -> float:
    return sum(0 if ch in _TH_SILENT else 0.3 if ch in " ,." else 1 for ch in t) + 0.6


def pop_chunks(text: str, start: float, dur: float, limit: int = 13) -> list[list[tuple[str, float, float]]]:
    """แบ่งเป็นท่อนสั้น (≤ limit ตัวอักษร) แต่ละคำมีเวลาของตัวเอง [(คำ, เริ่ม, จบ)]
    คำที่ขึ้นต้นด้วยช่องว่าง = ต้นฉบับเว้นวรรคไว้ (หยุดหายใจ → ให้เวลาเพิ่มนิดนึง)"""
    toks: list[str] = []
    for w in _words(text):
        for k, part in enumerate(p for p in w.split("\u200b") if p):
            if len(part) > limit + 4:  # คำยาวผิดปกติ → หั่นไม่ให้ล้นจอ
                while len(part) > limit + 4:
                    c = _thai_cut(part, limit)
                    toks.append(("" if k or not toks else " ") + part[:c])
                    part, k = part[c:], 1
            toks.append(("" if k or not toks else " ") + part)
    if not toks:
        return []
    weights = [_speak_len(t) + (1.2 if t.startswith(" ") else 0) for t in toks]
    total = sum(weights)
    t, timed = start, []
    for tok, w in zip(toks, weights):
        d = dur * w / total
        timed.append((tok, t, t + d))
        t += d
    chunks, cur, n = [], [], 0
    for tok, a, b in timed:
        ln = len(tok.strip())
        # ขึ้นท่อนใหม่เมื่อยาวเกิน หรือเจอช่องว่าง (ช่วงหายใจ) และท่อนเดิมยาวพอแล้ว
        if cur and (n + ln > limit or (tok.startswith(" ") and n >= limit * 0.35)):
            chunks.append(cur)
            cur, n = [], 0
        cur.append((tok if cur else tok.lstrip(), a, b))
        n += ln
    if cur:
        chunks.append(cur)
    return chunks


def write_srt(text: str, start: float, dur: float, path: Path, max_chars: int = 42) -> None:
    lines = [f"{i}\n{_srt_time(a)} --> {_srt_time(b)}\n{c}\n"
             for i, (a, b, c) in enumerate(sub_chunks(text, start, dur, max_chars), 1)]
    path.write_text("\n".join(lines), encoding="utf-8")


def sub_chunks(text: str, start: float, dur: float, max_chars: int = 42) -> list[tuple[float, float, str]]:
    """แบ่งบทพากย์เป็นท่อนสั้นๆ (ไม่ตัดกลางคำ) แล้วกระจายเวลาตามจำนวนตัวอักษร"""
    chunks, cur = [], ""

    def flush():
        nonlocal cur
        if cur:
            chunks.append(cur.replace("\u200b", ""))
        cur = ""

    for w in _words(text):
        plain = w.replace("\u200b", "")
        if cur and len(cur.replace("\u200b", "")) + 1 + len(plain) <= max_chars:
            cur = f"{cur} {w}"
            continue
        flush()
        # คำ (หรือวลีไทยไม่เว้นวรรค) ยาวเกินบรรทัด → ตัดที่จุดตัดคำ หรือจุดที่ไม่ผ่ากลางสระ
        while len(w.replace("\u200b", "")) > max_chars + 6:  # ยาวเกินนิดหน่อยไม่ตัด (กันเศษคำ)
            parts = w.split("\u200b")
            if len(parts) > 1:
                acc = ""
                for k, part in enumerate(parts):
                    if acc and len(acc) + len(part) > max_chars:
                        break
                    acc += part
                k = max(k, 1)
                chunks.append("".join(parts[:k]))
                w = "\u200b".join(parts[k:])
            else:
                c = _thai_cut(w, max_chars)
                chunks.append(w[:c])
                w = w[c:]
        cur = w
    flush()
    chunks = [c.strip() for c in chunks if c.strip()]
    total = sum(len(c) for c in chunks) or 1
    t, out = start, []
    for c in chunks:
        d = dur * len(c) / total
        out.append((t, t + d, c))
        t += d
    return out



FADE = 0.3
LEAD_IN = 0.25  # เว้นช่วงก่อนเริ่มพากย์
SONG_IN = 2.0   # 🎵 วิเคราะห์เพลง: เพลงเฟดเข้ามาก่อนกี่วิ แล้วค่อยเริ่มพากย์ (บอส)

LAYOUTS = {
    "original": "ตามต้นฉบับ",
    "vertical_blur": "แนวตั้ง 9:16 — ภาพกลางจอ + พื้นหลังเบลอ",
    "vertical_crop": "แนวตั้ง 9:16 — ครอปเต็มจอ (ซูมเข้าตรงกลาง)",
}

def _label_font() -> str | None:
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "C:/Windows/Fonts/arialbd.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
              "/Library/Fonts/Arial Bold.ttf"):
        if Path(f).exists():
            return f
    try:
        out = subprocess.run(["fc-match", "sans:bold", "-f", "%{file}"],
                             capture_output=True, text=True).stdout.strip()
        return out or None
    except Exception:
        return None


def thai_font_file(bold: bool = True) -> str | None:
    """ไฟล์ฟอนต์ที่มีตัวอักษรไทย (สำหรับ drawtext: ชื่อช่อง, ภาพปก)"""
    if os.environ.get("THAI_FONT_FILE") and Path(os.environ["THAI_FONT_FILE"]).exists():
        return os.environ["THAI_FONT_FILE"]
    for f in ("C:/Windows/Fonts/tahomabd.ttf", "C:/Windows/Fonts/tahoma.ttf",
              "/System/Library/Fonts/Supplemental/Thonburi.ttc", "/System/Library/Fonts/Thonburi.ttc"):
        if Path(f).exists():
            return f
    try:
        out = subprocess.run(["fc-match", f":lang=th{':style=Bold' if bold else ''}", "-f",
                              "%{file}\\n%{lang}"], capture_output=True, text=True).stdout
        path, langs = (out.split("\n") + [""])[:2]
        if path and "th" in langs.split("|"):
            return path
    except Exception:
        pass
    return None


def _layout_filter(layout: str, src: str = "[0:v]") -> tuple[str, int]:
    """คืน (filter ที่เปลี่ยน src → [base], ความสูงวิดีโอ)"""
    if layout == "vertical_crop":
        return (f"{src}scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920,setsar=1[base]"), 1920
    if layout == "vertical_blur":
        return (f"{src}split[s1][s2];"
                "[s1]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
                "boxblur=8:2,eq=brightness=-0.12,scale=1080:1920,setsar=1[bg];"
                # ภาพหลัก: ตัดกลางจอเกือบเป็นสี่เหลี่ยมจัตุรัส (เห็นฮีโร่ใหญ่ขึ้น แต่ยังเห็นรอบตัว)
                "[s2]crop='min(iw,ih*1.15)':ih,scale=1080:-2,setsar=1[fg];"
                "[bg][fg]overlay=(W-w)/2:(H-h)/2-80[base]"), 1920
    return f"{src}scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1[base]", 0


SLOW = 0.5          # ความเร็วช่วงสโลว์ (0.5 = ช้าลงครึ่งหนึ่ง)
SLOW_BEFORE, SLOW_AFTER = 1.4, 0.5   # ช่วงสโลว์รอบจังหวะเก็บคิล
FREEZE = 0.35       # หยุดภาพค้างตรงจังหวะเก็บคิล (วินาที)
SLOW_LABELS = {"DOUBLE KILL", "TRIPLE KILL", "QUADRA KILL", "PENTA KILL", "MANIAC", "SAVAGE",
               "ACE", "WIPED OUT", "SHUTDOWN", "OUTPLAY", "CLUTCH"}


def make_sfx(workdir: Path) -> tuple[Path, Path]:
    """สร้างเสียงเอฟเฟกต์ด้วย ffmpeg (ไม่ต้องโหลดไฟล์): วูบ (ก่อนคิล) + ตูม (ตอนคิล)"""
    whoosh, boom = workdir / "sfx_whoosh.wav", workdir / "sfx_boom.wav"
    if not whoosh.exists():
        run(["ffmpeg", "-y", "-hide_banner", "-f", "lavfi", "-i", "anoisesrc=d=0.55:c=pink:a=0.9:r=44100",
             "-af", "highpass=f=500,lowpass=f=5000,afade=t=in:st=0:d=0.42:curve=exp,"
                    "afade=t=out:st=0.43:d=0.12,volume=1.6", "-ac", "2", str(whoosh)])
    if not boom.exists():
        run(["ffmpeg", "-y", "-hide_banner",
             "-f", "lavfi", "-i", "aevalsrc='0.95*sin(2*PI*(95*t-45*t*t))*exp(-4.5*t)':d=0.9:s=44100",
             "-f", "lavfi", "-i", "anoisesrc=d=0.18:c=brown:a=0.8:r=44100",
             "-filter_complex", "[1]lowpass=f=900,afade=t=out:st=0:d=0.18[n];"
                                "[0][n]amix=inputs=2:duration=longest,volume=2.2", "-ac", "2", str(boom)])
    return whoosh, boom


def render_clip(src: Path, info: dict, clip: dict, narr: Path | None, out: Path,
                orig_volume: float, subtitles: bool, workdir: Path,
                layout: str = "original", extras: bool = True, fades: bool = True,
                fx: bool = False, brand: dict | None = None) -> None:
    """ตัดต่อ 1 ช็อต: ตัดช่วง → (สโลว์) → จัดภาพ → (ซูม/สั่น/แฟลช) → ป้าย/โลโก้/ซับ → ผสมเสียง"""
    configs = [(extras, fx)]
    if extras:
        configs.append((False, fx))
    if fx:
        configs.append((False, False))
    err = None
    for ex, f in configs:  # ถ้าล้ม (เช่นเครื่องไม่มีฟอนต์/libass) ลดลูกเล่นลงทีละขั้น
        try:
            _render_clip(src, info, clip, narr, out, orig_volume, subtitles, workdir,
                         layout, ex, fades, f, brand)
            return
        except RuntimeError as e:
            err = e
            print("ตัดต่อแบบเต็มไม่สำเร็จ ลองแบบลดลูกเล่น:", str(e)[-300:])
    raise err


def _render_clip(src, info, clip, narr, out, orig_volume, subtitles, workdir,
                 layout, extras, fades, fx, brand) -> None:
    start = float(clip["start"])
    want = float(clip["end"]) - start
    avail = max(0.1, min(info["duration"] - start, float(clip.get("_max") or 1e9)))  # _max = 🤣 ห้ามกินภาพเกินนี้ (จังหวะพีค)
    narr_dur = probe(narr)["duration"] if narr else 0.0
    lead_in = float(clip.get("_lead_in") or LEAD_IN)
    vertical = layout.startswith("vertical")
    mark_rel = float(clip.get("mark") or start) - start if clip.get("mark") is not None else None

    src_len = max(0.1, min(want, avail))
    if narr and (orig_volume <= 0 or clip.get("fit")) and not clip.get("keep_audio"):  # fit = 🎵 วิเคราะห์เพลง (ไม่ปล่อยเพลงเบาๆ ค้างหลังพากย์จบ)
        # ปิดเสียงต้นฉบับ + บทพากย์จบก่อนภาพ → เหลือภาพเงียบสนิทหลายวินาที (คนดูนึกว่าคลิปเสีย)
        # ตัดภาพให้จบพร้อมเสียงพากย์ (เผื่อหายใจนิดเดียว)
        src_len = min(src_len, max(2.0, narr_dur + lead_in + 0.5))
    # ช่วงสโลว์โมชันรอบจังหวะเก็บคิล
    FPS = int(clip.get("_fps") or 30)
    slow = None
    # สโลว์/ภาพค้างเฉพาะช็อตเก็บหลายคิลจริงๆ — ช่วงไฟต์/ฟาร์มทั่วไปห้ามสโลว์ (เดิมสโลว์มั่ว ไม่ตรงจังหวะ)
    if fx and mark_rel is not None and (clip.get("label") or "") in SLOW_LABELS and not clip.get("hook") \
            and not clip.get("plain"):
        sa = max(0.25, mark_rel - SLOW_BEFORE)
        sb = min(src_len - 0.15, mark_rel + SLOW_AFTER)
        if sb - sa >= 0.5:
            slow = (sa, sb)
    # หยุดภาพค้างตรงจังหวะคิล (อยู่ในช่วงสโลว์เสมอ)
    freeze = FREEZE if slow and fx and slow[0] < mark_rel < slow[1] else 0.0
    extra_slow = (slow[1] - slow[0]) * (1 / SLOW - 1) + freeze if slow else 0.0
    eff = src_len + extra_slow
    need = narr_dur + lead_in + 0.4 if narr else 0.0
    if need > eff:  # บทพากย์ยาว → ใช้ภาพต้นฉบับต่ออีก ถ้าไม่มีก็หยุดภาพค้าง
        add = min(avail - src_len, need - eff)
        src_len += max(0.0, add)
        eff += max(0.0, add)
    length = max(eff, need)
    pad = max(0.0, length - eff)

    def out_t(t_rel: float) -> float:  # เวลาในต้นฉบับ → เวลาในคลิปที่สโลว์แล้ว
        if not slow or t_rel <= slow[0]:
            return t_rel
        if freeze and t_rel <= mark_rel:
            return slow[0] + (t_rel - slow[0]) / SLOW
        if t_rel <= slow[1]:
            return slow[0] + (t_rel - slow[0]) / SLOW + freeze
        return t_rel + extra_slow
    mark_out = out_t(mark_rel) if mark_rel is not None else None
    if freeze:  # จังหวะคิล = ตอนเริ่มภาพค้าง
        mark_out = slow[0] + (mark_rel - slow[0]) / SLOW
    if not (clip.get("label") or "").strip() or clip.get("plain"):
        mark_out = None  # ช่วงไฟต์/ฟาร์มที่ไม่มีเหตุการณ์จริง → ไม่แฟลช ไม่กลิตช์ ไม่ใส่เสียงตูม (เดิมโผล่มั่ว)

    norm = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    has_a = info["has_audio"] and orig_volume > 0
    parts = []
    # ── สโลว์โมชัน: แบ่ง 3 ท่อน ก่อน/ระหว่าง/หลัง แล้วต่อกัน (ภาพและเสียงตรงกัน) ──
    if slow and freeze:
        # ก่อน / สโลว์ถึงจังหวะคิล / ภาพค้าง / สโลว์ต่อ / หลัง
        sa, sb, m = slow[0], slow[1], mark_rel
        nf = max(1, round(freeze * FPS))
        parts.append(f"[0:v]setpts=PTS-STARTPTS,fps={FPS},split=5[v1][v2][vf][v4][v3]")
        parts.append(f"[v1]trim=0:{sa:.3f},setpts=PTS-STARTPTS[p1]")
        parts.append(f"[v2]trim={sa:.3f}:{m:.3f},setpts=(PTS-STARTPTS)/{SLOW}[p2]")
        parts.append(f"[vf]trim={m:.3f}:{m + 0.034:.3f},setpts=PTS-STARTPTS,loop=loop={nf}:size=1:start=0,"
                     f"setpts=N/{FPS}/TB,trim=end_frame={nf}[pf]")
        parts.append(f"[v4]trim={m:.3f}:{sb:.3f},setpts=(PTS-STARTPTS)/{SLOW}[p4]")
        parts.append(f"[v3]trim={sb:.3f},setpts=PTS-STARTPTS[p3]")
        if has_a:
            parts.append(f"[0:a]asetpts=PTS-STARTPTS,{norm},asplit=4[x1][x2][x4][x3]")
            parts.append(f"[x1]atrim=0:{sa:.3f},asetpts=PTS-STARTPTS[q1]")
            parts.append(f"[x2]atrim={sa:.3f}:{m:.3f},asetpts=PTS-STARTPTS,atempo={SLOW}[q2]")
            parts.append(f"aevalsrc=0|0:d={nf / 30:.4f}:s=44100,{norm}[qf]")
            parts.append(f"[x4]atrim={m:.3f}:{sb:.3f},asetpts=PTS-STARTPTS,atempo={SLOW}[q4]")
            parts.append(f"[x3]atrim={sb:.3f},asetpts=PTS-STARTPTS[q3]")
            parts.append("[p1][q1][p2][q2][pf][qf][p4][q4][p3][q3]concat=n=5:v=1:a=1[vs][as]")
        else:
            parts.append("[p1][p2][pf][p4][p3]concat=n=5:v=1:a=0[vs]")
        vsrc, asrc = "[vs]", "[as]"
    elif slow:
        sa, sb = slow
        parts.append("[0:v]setpts=PTS-STARTPTS,split=3[v1][v2][v3]")
        parts.append(f"[v1]trim=0:{sa:.3f},setpts=PTS-STARTPTS[p1]")
        parts.append(f"[v2]trim={sa:.3f}:{sb:.3f},setpts=(PTS-STARTPTS)/{SLOW}[p2]")
        parts.append(f"[v3]trim={sb:.3f},setpts=PTS-STARTPTS[p3]")
        if has_a:
            parts.append(f"[0:a]asetpts=PTS-STARTPTS,{norm},asplit=3[x1][x2][x3]")
            parts.append(f"[x1]atrim=0:{sa:.3f},asetpts=PTS-STARTPTS[q1]")
            parts.append(f"[x2]atrim={sa:.3f}:{sb:.3f},asetpts=PTS-STARTPTS,atempo={SLOW}[q2]")
            parts.append(f"[x3]atrim={sb:.3f},asetpts=PTS-STARTPTS[q3]")
            parts.append("[p1][q1][p2][q2][p3][q3]concat=n=3:v=1:a=1[vs][as]")
        else:
            parts.append("[p1][p2][p3]concat=n=3:v=1:a=0[vs]")
        vsrc, asrc = "[vs]", "[as]"
    else:
        vsrc, asrc = "[0:v]", f"[0:a]"

    base, _ = _layout_filter(layout, vsrc)
    parts.append(base)
    cur = "[base]"
    # ── ซูมเข้า + สั่นจอ ช่วงสโลว์ ──
    if slow:
        a0, b0 = slow[0], slow[0] + (slow[1] - slow[0]) / SLOW + freeze
        parts.append(f"{cur}split[b1][b2]")
        if mark_out is not None:  # สั่นจอตอนเก็บคิล
            shake = (f"x='(iw-ow)/2+if(between(t,{mark_out:.2f},{mark_out + 0.45:.2f}),14*sin(t*97),0)':"
                     f"y='(ih-oh)/2+if(between(t,{mark_out:.2f},{mark_out + 0.45:.2f}),14*cos(t*83),0)'")
        else:  # ช็อตที่ไม่มีเหตุการณ์ (ไม่มีป้าย) → ซูมเฉยๆ ไม่สั่น (เดิมพังทั้งงาน: mark_out = None)
            shake = "x='(iw-ow)/2':y='(ih-oh)/2'"
        parts.append("[b2]scale=iw*1.12:-2,"
                     f"crop=iw/1.12:ih/1.12:{shake}[bz]")
        parts.append(f"[b1][bz]overlay=(W-w)/2:(H-h)/2:enable='between(t,{a0:.2f},{b0:.2f})'[base2]")
        cur = "[base2]"

    vf = []
    if pad > 0.01:
        vf.append(f"tpad=stop_mode=clone:stop_duration={pad:.3f}")
    if fx and mark_out is not None:  # แฟลชขาว + ภาพแยกสี (glitch) ตอนเก็บคิล
        vf.append(f"eq=brightness=0.35:enable='between(t,{mark_out:.2f},{mark_out + 0.1:.2f})'")
        vf.append(f"rgbashift=rh=-16:bh=16:enable='between(t,{mark_out:.2f},{mark_out + max(0.25, freeze):.2f})'")
    # 🎵 วิเคราะห์เพลง: ช่วงพากย์ที่มีเพลงคลอเข้าฮุค → ตัดตรงเข้าฮุค ไม่จางดำ/เสียงไม่หาย (เคยวูบดำ+เงียบแว๊บก่อนฮุค)
    no_in, no_out = clip.get("song") == "hook" or bool(clip.get("_join")), bool(clip.get("lead") or clip.get("_hard"))
    if fades:
        if not clip.get("_first") and not no_in:  # ช็อตแรกไม่จางจากดำ: เฟรมแรกต้องเห็นภาพเลย
            vf.append(f"fade=t=in:st=0:d={FADE}")
        if not no_out:
            vf.append(f"fade=t=out:st={length - FADE:.3f}:d={FADE}")

    # ป้ายเหตุการณ์ เช่น SAVAGE / MANIAC ตอนจังหวะนั้นพอดี
    label, font = str(clip.get("label") or ""), _label_font()
    if extras and label and font and re.fullmatch(r"[A-Z ]+", label) and not clip.get("plain"):
        at = (mark_out if mark_out is not None else 0.0)
        at = min(max(at - 0.3, 0.0), max(0.0, length - 2.2))
        size = "h*0.065" if vertical else "h*0.09"
        y = "h*0.16" if vertical else "h*0.12"
        vf.append(f"drawtext=fontfile='{font}':text='{label}!':fontsize={size}:"
                  f"fontcolor=#FFD43B:borderw=7:bordercolor=black:"
                  f"x=(w-text_w)/2:y={y}:enable='between(t,{at:.2f},{at + 2.0:.2f})'")

    # ข้อความไทย (ชื่อช่อง + ซับ) วาดด้วย libass ให้สระ/วรรณยุกต์ถูกตำแหน่ง
    brand = brand or {}
    logo = brand.get("logo") if extras else None
    text = (brand.get("text") or "").strip() if extras else ""
    logo_h = 96 if vertical else max(40, int((info.get("height") or 1080) * 0.08) // 2 * 2)
    W = 1080 if vertical else int(info.get("width") or 1920) // 2 * 2
    H = 1920 if vertical else int(info.get("height") or 1080) // 2 * 2
    ass = Ass(W, H)
    if text:
        ass.brand(text, length, x=(40 + logo_h + 18) if logo else 40)
    top = (brand.get("top") or "").strip() if extras else ""
    if top:
        if layout == "vertical_blur":  # วางชิดเหนือภาพหลัก (ในพื้นที่เบลอด้านบน)
            sw, sh = float(info.get("width") or 1920), float(info.get("height") or 1080)
            fh = 1080 * sh / max(1.0, min(sw, sh * 1.15))
            y0 = (1920 - fh) / 2 - 80
            if y0 > 260:
                ass.toptext(top, length, W // 2, int(y0 - 28), align=2)
            else:
                ass.toptext(top, length, W // 2, int(H * 0.1), align=8, box=True)
        elif vertical:  # ครอปเต็มจอ → กล่องดำโปร่งให้อ่านง่าย
            ass.toptext(top, length, W // 2, int(H * 0.1), align=8, box=True)
        else:
            ass.toptext(top, length, W // 2, int(H * 0.04), align=8)
    if extras and H > W and brand.get("mascot_pos") == "big":  # 🐷 มาสคอตตัวใหญ่ครึ่งล่าง → ซับอยู่เหนือหัว + พื้นไล่เข้ม
        import mascot as MS
        if MS.big(brand, True, clip):
            MS.lift_subs(ass, H)
            MS.floor(ass, W, H, length)
            up_ = int(H * (0.06 if layout == "vertical_crop" or not vertical else 0.15)) // 2 * 2  # เลื่อนภาพขึ้นไปกลางส่วนที่มองเห็น
            vf.append(f"crop={W}:{H - up_}:0:{up_},pad={W}:{H}:0:0,setsar=1")
    if extras and subtitles and narr:
        ass.subs(clip["narration"], lead_in, narr_dur, 22 if vertical else 40, pop=subtitles == "pop")
    if extras and subtitles and clip.get("cues"):  # ซับคำพูดจริงในคลิป (เสียงไมค์ของบอส)
        for c0, c1, txt in clip["cues"]:
            for t0, t1, chunk in sub_chunks(str(txt), float(c0), max(0.4, float(c1) - float(c0)), 14 if vertical else 24):
                if t0 < length:
                    ass.add("Talk", t0, min(t1, length), chunk)
    if ass.write(workdir / "text.ass"):
        vf.append(ass_filter("text.ass"))

    inputs = ["-ss", f"{start:.3f}", "-t", f"{src_len:.3f}", "-i", str(src)]
    n_in = 1
    idx_narr = idx_logo = idx_null = None
    if narr:
        inputs += ["-i", str(narr)]; idx_narr = n_in; n_in += 1
    if logo:
        inputs += ["-loop", "1", "-i", str(logo)]; idx_logo = n_in; n_in += 1
    idx_sfx = None
    if fx and mark_out is not None and extras:
        try:
            whoosh, boom = make_sfx(workdir)
            inputs += ["-i", str(whoosh), "-i", str(boom)]; idx_sfx = n_in; n_in += 2
        except Exception as e:
            print("ทำเสียงเอฟเฟกต์ไม่ได้:", e)

    if logo:
        parts.append(f"{cur}{','.join(vf) or 'null'}[pre]")
        ly = "h*0.075-20" if vertical else "40"
        parts.append(f"[{idx_logo}:v]scale=-2:{logo_h},format=rgba[lg]")
        parts.append(f"[pre][lg]overlay=40:{ly.replace('h', 'H')}:shortest=1,format=yuv420p[v]")
    else:
        vf.append("format=yuv420p")
        parts.append(f"{cur}{','.join(vf)}[v]")

    if narr:
        d = int(lead_in * 1000)
        parts.append(f"[{idx_narr}:a]{norm},adelay={d}|{d},apad" + (",asplit=2[nar][key]" if has_a else "[nar]"))
    if has_a:
        a_in = asrc if slow else f"{asrc}"
        pre = "" if slow else f"{norm},"
        parts.append(f"{a_in}{pre}volume={orig_volume:.3f},apad[bg0]")
        if narr:
            # ลดเสียงเกม/ต้นฉบับลงอัตโนมัติเฉพาะตอนมีเสียงพากย์
            parts.append("[bg0][key]sidechaincompress=threshold=0.015:ratio=10:"
                         "attack=15:release=350[bg]")
            parts.append("[bg][nar]amix=inputs=2:duration=longest:dropout_transition=0,"
                         "volume=2[mx]")
        else:
            parts.append("[bg0]anull[mx]")
    elif narr and clip.get("_bed") and Path(clip["_bed"]).is_file():  # 🔊 เสียงฉากจริง (ตัดเสียงคนพูดออกแล้ว) เบาอยู่ใต้เสียงพากย์
        inputs += ["-i", clip["_bed"]]; ib = n_in; n_in += 1
        parts[-1] = parts[-1].replace("apad[nar]", "apad,asplit=2[nar][key]")
        parts.append(f"[{ib}:a]{norm},apad[bd0]")
        parts.append("[bd0][key]sidechaincompress=threshold=0.03:ratio=2.5:attack=25:release=300[bd]")
        parts.append("[bd][nar]amix=inputs=2:duration=longest:dropout_transition=0,volume=2[mx]")
    elif narr:
        parts.append("[nar]anull[mx]")
    else:
        inputs += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]; idx_null = n_in; n_in += 1
        parts.append(f"[{idx_null}:a]{norm}[mx]")
    if idx_sfx is not None:  # วูบก่อนคิล + ตูมตอนคิล
        dw, db = int(max(0.0, mark_out - 0.45) * 1000), int(mark_out * 1000)
        parts.append(f"[{idx_sfx}:a]{norm},volume=1.0,adelay={dw}|{dw}[sw]")
        parts.append(f"[{idx_sfx + 1}:a]{norm},volume=0.8,adelay={db}|{db}[sb]")
        parts.append("[sw][sb]amix=inputs=2:duration=longest:dropout_transition=0,volume=2,apad[sfx]")
        parts.append("[mx]apad[mx0]")
        parts.append("[mx0][sfx]amix=inputs=2:duration=shortest:dropout_transition=0,volume=2[mx2]")
        mx = "[mx2]"
    else:
        mx = "[mx]"
    ld = clip.get("lead") if clip.get("_lead_src") else None
    if ld:  # 🎵 วิเคราะห์เพลง: เพลงช่วงก่อนฮุคค่อยๆ ดังขึ้นตอนพากย์ใกล้จบ แล้วต่อเข้าฮุคพอดี (ช่วงพากย์ไม่มีเพลงคลอ)
        ldd = min(float(ld.get("d") or 3.0), length) if "v0" in ld else min(float(ld.get("d") or 3.0), length - 0.2)
        if ldd > 0.5:
            inputs += ["-ss", f"{max(0.0, float(ld['t']) - ldd):.3f}", "-t", f"{ldd:.3f}", "-i", clip["_lead_src"]]
            il = n_in; n_in += 1
            dl = int((length - ldd) * 1000)
            if "v0" in ld:  # เพลงคลอทั้งช่วง: ความดังไล่จาก v0 → v1 ต่อเนื่องข้ามช่วงพากย์ (เปิดคลิปเฟดเข้า 1 วิ)
                v0, v1 = float(ld["v0"]), float(ld["v1"])
                fin = ",afade=t=in:st=0:d=1.0" if ld.get("first") else ""
                parts.append(f"[{il}:a]{norm}{fin},volume='{v0:.3f}+({v1 - v0:.3f})*t/{ldd:.3f}':eval=frame,"
                             f"adelay={dl}|{dl},apad[ld]")
            else:
                # เริ่มเบามากแล้วค่อยๆ ขึ้น (curve=qua) สูงสุดแค่คลอใต้เสียงพากย์ → ตัดเข้าฮุคเสียงเต็ม
                parts.append(f"[{il}:a]{norm},afade=t=in:st=0:d={ldd:.2f}:curve=qua,volume=0.45,adelay={dl}|{dl},apad[ld]")
            parts.append(f"{mx}[ld]amix=inputs=2:duration=first:dropout_transition=0,volume=2[mxl]")
            mx = "[mxl]"
    af = 0.05 if not fades else FADE  # ไม่เฟดภาพ แต่เฟดเสียงสั้นๆ กันเสียงคลิก
    afo = min(length / 2, float(clip.get("fade_out") or af))  # 🎵 ฮุคปิดคลิป: เพลงค่อยๆ เบาลงตอนจบ ไม่ตัดกึก
    afi = 0.02 if no_in else af
    if ld and "v0" in ld and not ld.get("first"):
        afi = 0.02
    afo = 0.02 if no_out else afo  # ต่อเพลงเข้าฮุคไม่ให้มีช่วงเงียบ (เฟดแค่ 20 มิลลิวิ กันเสียงคลิก)
    parts.append(f"{mx}apad,atrim=0:{length:.3f},afade=t=in:st=0:d={afi},"
                 f"afade=t=out:st={length - afo:.3f}:d={afo:.2f}[a]")

    cmd = ["ffmpeg", "-y", "-hide_banner", *inputs,
           "-filter_complex", ";".join(parts), "-map", "[v]", "-map", "[a]",
           "-t", f"{length:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
           "-r", "30", "-video_track_timescale", "90000",
           "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", out.name]
    run(cmd, cwd=workdir)


# ───────────────────────── ภาพปก / เพลง ─────────────────────────

def _wrap(text: str, width: int) -> str:
    """ตัดบรรทัดโดยไม่ผ่ากลางคำไทย (ใช้วิธีเดียวกับซับ) สูงสุด 3 บรรทัด"""
    lines = [c for _, _, c in sub_chunks(text, 0, 1, width)]
    return "\n".join(lines[:3])

def _fit_lines(text: str, width: int, max_lines: int = 4) -> tuple[str, float]:
    """ตัดบรรทัดให้ข้อความครบทั้งหมด (ไม่ตัดทิ้ง): ยาวเกิน → บรรทัดยาวขึ้น + ตัวอักษรเล็กลง คืน (ข้อความ, อัตราย่อ)"""
    for w in range(width, width * 3):
        lines = [c for _, _, c in sub_chunks(text, 0, 1, w)]
        if len(lines) <= max_lines:
            return "\n".join(lines), width / w
    return "\n".join(lines), width / (width * 3)


def make_thumbnail(src: Path, t: float, layout: str, title: str, label: str,
                   out: Path, workdir: Path, brand: dict | None = None) -> None:
    """ภาพปกคลิป: เฟรมจังหวะเด็ด + ตัวหนังสือใหญ่"""
    src, out, workdir = Path(src).resolve(), Path(out).resolve(), Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    vertical = layout.startswith("vertical")
    base, _ = _layout_filter(layout)
    vf = ["eq=brightness=-0.05:saturation=1.25"]
    lf = _label_font()
    if label and lf and re.fullmatch(r"[A-Z ]+", label):
        vf.append(f"drawtext=fontfile='{lf}':text='{label}!':fontsize=h*{0.085 if vertical else 0.13}:"
                  f"fontcolor=#FFD43B:borderw=10:bordercolor=black:x=(w-text_w)/2:y=h*{0.2 if vertical else 0.12}")
    if vertical:
        W, H = 1080, 1920
    else:
        i_ = probe(src)
        W, H = int(i_.get("width") or 1920) // 2 * 2, int(i_.get("height") or 1080) // 2 * 2
    ass = Ass(W, H)
    title = clean_text(title)
    if title:
        txt, k = _fit_lines(title, 13 if vertical else 24)
        ass.add("Title", 0, 10, txt, f"\\fs{int((H if vertical else H * 1.25) * 0.05 * k)}" if k < 1 else "")
    text = ((brand or {}).get("text") or "").strip()
    if text:
        ass.add("Brand", 0, 10, text, f"\\an2\\pos({W // 2},{int(H * 0.95)})")
    if ass.write(workdir / "thumb.ass"):
        vf.append(ass_filter("thumb.ass"))
    cmd = ["ffmpeg", "-y", "-hide_banner", "-ss", f"{max(0.0, t):.3f}", "-i", str(src),
           "-filter_complex", f"{base};[base]{','.join(vf)}[v]", "-map", "[v]",
           "-frames:v", "1", "-q:v", "3", str(out.resolve())]
    try:
        run(cmd, cwd=workdir)
    except RuntimeError:  # ไม่มีฟอนต์/drawtext → ภาพเปล่าๆ ก็ยังดี
        run(["ffmpeg", "-y", "-hide_banner", "-ss", f"{max(0.0, t):.3f}", "-i", str(src),
             "-filter_complex", f"{base}", "-map", "[base]", "-frames:v", "1", "-q:v", "3",
             str(out.resolve())], cwd=workdir)


def make_cover_clip(img: Path, like: Path, out: Path, seconds: float = 0.4) -> None:
    """ภาพปกเป็นวิดีโอสั้นๆ ไว้ต้นคลิป (TikTok เลือกเป็นปกได้ง่าย) — ต้องตรงสเปกกับคลิปอื่น"""
    i = probe(like)
    run(["ffmpeg", "-y", "-hide_banner", "-loop", "1", "-t", f"{seconds}", "-i", str(img),
         "-f", "lavfi", "-t", f"{seconds}", "-i", "anullsrc=r=44100:cl=stereo",
         "-vf", f"scale={i['width']}:{i['height']}:force_original_aspect_ratio=increase,"
                f"crop={i['width']}:{i['height']},setsar=1,format=yuv420p",
         "-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
         "-video_track_timescale", "90000", "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
         "-ac", "2", "-shortest", str(out)])


def _music_bed(music: Path, dur: float, out: Path) -> Path:
    """เพลงสั้นกว่าคลิป → ต่อตัวเองแบบจางซ้อน (crossfade) ให้รอยต่อเนียน ไม่สะดุดตอนวนรอบ
    คืน music เดิมถ้ายาวพอ"""
    try:
        L = float(probe(music)["duration"])
    except Exception:
        return music
    if L <= 0 or L >= dur + 0.5:
        return music
    X = max(0.8, min(4.0, L * 0.2))        # ช่วงจางซ้อน
    n = int((dur - X) / max(0.5, L - X)) + 2
    n = max(2, min(n, 80))
    args, parts, last = [], [], "[0:a]"
    norm = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    for _ in range(n):
        args += ["-i", str(music)]
    parts.append(f"[0:a]{norm}[b0]")
    last = "[b0]"
    for k in range(1, n):
        parts.append(f"[{k}:a]{norm}[x{k}]")
        parts.append(f"{last}[x{k}]acrossfade=d={X:.2f}:c1=qsin:c2=qsin[b{k}]")
        last = f"[b{k}]"
    run(["ffmpeg", "-y", "-hide_banner", *args, "-filter_complex", ";".join(parts), "-map", last,
         "-t", f"{dur + 1:.2f}", "-c:a", "aac", "-b:a", "192k", str(out)])
    return out


def add_music(video: Path, music: Path, volume: float, out: Path) -> None:
    """ใส่เพลงประกอบทั้งคลิป — เนี้ยบแบบคลิปสารคดี:
    · เพลงสั้นกว่าคลิป → ต่อวนแบบจางซ้อน (ไม่มีรอยต่อ) · เพลงแต่ละไฟล์ปรับให้ดังเท่ากันก่อน
    · เว้นช่องให้เสียงพูด: ตัดความถี่เสียงคนในเพลงเล็กน้อย + เบาลงนุ่มๆ ตอนมีเสียงพากย์ แล้วค่อยๆ ดังคืนตอนเว้นช่วง (ไม่กระตุก)
    · เฟดเข้า 2 วิ / เฟดออกยาวตามความยาวคลิป · ภาพไม่ต้องแปลงใหม่"""
    dur = probe(video)["duration"]
    norm = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    bed = Path(out).with_name(Path(out).stem + "_bed.m4a")
    try:
        src = _music_bed(Path(music), dur, bed)
        loop = []  # สั้นกว่าคลิปและต่อไม่ได้ → วนแบบเดิม
        if src == Path(music) and float(probe(src).get("duration") or 0) < dur - 0.5:
            loop = ["-stream_loop", "-1"]
        fo = 1.5 if dur < 90 else min(5.0, 1.5 + dur / 120)
        fc = (f"[1:a]{norm},loudnorm=I=-20:TP=-2,{norm},"
              f"equalizer=f=2200:t=q:w=0.8:g=-3,volume={volume * 1.6:.3f},atrim=0:{dur:.3f},"
              f"afade=t=in:st=0:d=2,afade=t=out:st={max(0.0, dur - fo):.3f}:d={fo:.2f}[m0];"
              f"[0:a]{norm},asplit=2[g][key];"
              f"[m0][key]sidechaincompress=threshold=0.02:ratio=5:attack=60:release=900:makeup=1[m];"
              f"[g][m]amix=inputs=2:duration=first:dropout_transition=0,volume=2,"
              f"alimiter=limit=0.95[a]")
        run(["ffmpeg", "-y", "-hide_banner", "-i", str(video), *loop, "-i", str(src),
             "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
             "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", f"{dur:.3f}", str(out)])
    finally:
        bed.unlink(missing_ok=True)


EDIT_CAP = 600  # ✂️ เพดานตัดช่วง/ปรับเสียง 10 นาที (คลิป 15 นาทีบนการ์ดจอใช้ ~1-2 นาที)
MUSIC_CAP = 300  # 🎵 เพดานใส่เพลงหลายช่วง 5 นาที (ปกติ ~20-40 วิ)


def _cut_expr(cuts: list) -> str:
    return "not(" + "+".join(f"between(t,{float(a):.3f},{float(b):.3f})" for a, b in cuts) + ")"


def _gain_expr(vol: list) -> str:
    return "*".join(f"if(between(t,{float(a):.3f},{float(b):.3f}),{max(0.0, min(2.0, float(g))):.3f},1)" for a, b, g in vol)


def voice_replace(src: Path, reps: list, out: Path, mono: bool = False) -> None:
    """🗣 เสียงพากย์: แทนท่อน [a,b] ด้วยเสียงประโยคใหม่ (ยืด/หดให้พอดีช่วงเดิม ±20% · เกินนั้นตัด/เติมเงียบ) · เฟดสั้นๆ กันเสียงคลิก
    เวลาในคลิปไม่เปลี่ยน → ภาพ ซับ ตัวหนังสือ ยังตรงที่เดิม"""
    norm = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    vin = "pan=stereo|c0=c0|c1=c0," if mono else ""
    mute = "".join(f",volume=enable='between(t,{r['a']:.3f},{r['b']:.3f})':volume=0" for r in reps)
    inp, fc, labs = ["-i", str(src)], f"[0:a]{vin}{norm}{mute}[v0];", ["[v0]"]
    for k, r in enumerate(reps, 1):
        seg = float(r["b"]) - float(r["a"])
        try:
            nd = float(probe(Path(r["path"]))["duration"])
        except Exception:
            continue
        ratio = max(0.8, min(1.25, nd / max(0.2, seg)))  # เสียงใหม่ยาว/สั้นกว่าเดิม → ปรับความเร็วไม่เกิน 20% (ไม่ให้เสียงแปลก)
        inp += ["-i", str(r["path"])]
        fc += (f"[{k}:a]{norm},atempo={ratio:.4f},apad,atrim=0:{seg:.3f},afade=t=in:d=0.03,"
               f"afade=t=out:st={max(0.0, seg - 0.06):.3f}:d=0.06,adelay={int(float(r['a']) * 1000)}|{int(float(r['a']) * 1000)}[r{k}];")
        labs.append(f"[r{k}]")
    fc += "".join(labs) + f"amix=inputs={len(labs)}:duration=first:dropout_transition=0:normalize=0[a]"
    run(["ffmpeg", "-y", "-hide_banner", *inp, "-filter_complex", fc, "-map", "[a]", "-c:a", "pcm_s16le", str(out)], timeout=EDIT_CAP)


def edit_cut(base: Path, cuts: list, vol: list, out: Path, voice: Path | None = None, sfx: Path | None = None,
             mono: bool = False, stems: bool = False) -> None:
    """✂️ หน้าตัดต่อ: ตัดช่วงที่บอสลบออก (ภาพ+เสียงพร้อมกัน ฉากหลังจากนั้นเลื่อนขึ้นมา) + ปรับความดังเสียงพากย์บางช่วง
    cuts = [[เริ่ม, จบ]] เวลาบนคลิปที่ตัดจากโปรแกรม · vol = [[เริ่ม, จบ, เท่า]] เวลาหลังตัดแล้ว (0 = ปิดเสียง)
    มีเสียงพากย์/เอฟเฟกต์แยก → ปรับเฉพาะเสียงพากย์ · ไม่มี (คลิปตัดก่อนอัปเดต) → ปรับทั้งเสียงช่วงนั้น
    ไม่ได้ตัดช่วงไหน = ภาพไม่ต้องแปลงใหม่ (เร็ว)"""
    norm = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    bdur = float(probe(base)["duration"])
    sel_a = f"aselect='{_cut_expr(cuts)}',asetpts=N/SR/TB" if cuts else "anull"
    gain = f",volume='{_gain_expr(vol)}':eval=frame" if vol else ""
    stems = bool((vol or stems) and voice and sfx and Path(voice).is_file() and Path(sfx).is_file())
    inp = ["-i", str(base)]
    if stems:
        inp += ["-i", str(voice), "-i", str(sfx)]
        vin = "pan=stereo|c0=c0|c1=c0," if mono else ""
        fa = (f"[1:a]{vin}{norm},apad,atrim=0:{bdur:.3f},{sel_a}{gain}[v];"
              f"[2:a]{norm},apad,atrim=0:{bdur:.3f},{sel_a}[e];"
              f"[v][e]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
              f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    else:
        fa = f"[0:a]{norm},{sel_a}{gain}[a]"
    if cuts:
        fc = f"[0:v]select='{_cut_expr(cuts)}',setpts=N/FRAME_RATE/TB,format=yuv420p,setsar=1[vo];{fa}"
        vmap = ["-map", "[vo]", "-r", "30"]
        venc = None
    else:
        fc, vmap, venc = fa, ["-map", "0:v"], ["-c:v", "copy"]
    cmd = ["ffmpeg", "-y", "-hide_banner", *inp, "-filter_complex", fc, *vmap, "-map", "[a]"]
    tail = [*FINAL_AUDIO, "-movflags", "+faststart", str(out)]
    if venc:
        run(cmd + venc + tail, timeout=EDIT_CAP)
        return
    if _has_nvenc():
        try:
            run(cmd + _final_video_args(True) + tail, timeout=EDIT_CAP)
            return
        except RuntimeError as e:
            if "เพดาน" in str(e):
                raise
            print("เข้ารหัสด้วยการ์ดจอไม่ได้ ใช้ CPU แทน:", str(e)[-200:])
    run(cmd + _final_video_args(False) + tail, timeout=EDIT_CAP)


def add_music_clips(video: Path, clips: list[dict], out: Path, under: bool = False, dips: list | None = None) -> None:
    """🎵 เพลงหลายช่วง (หน้าตัดต่อ): แต่ละเพลงมี at/dur (วินาทีบนคลิป) off (เริ่มที่วินาทีไหนของเพลง)
    vol (เท่าแบบเดียวกับเพลงทั้งคลิป) fin/fout (เฟดเข้า/ออก) duck (เบาลงตอนพูด) · path = ไฟล์เพลง
    เพลงสั้นกว่าช่วง → วนเพลง · ภาพไม่ต้องแปลงใหม่
    under=True (คลิปยาว): พากย์พูดเกือบตลอด ตัวลดเสียงเดิมกดเพลงเหลือ ~30 dB ใต้เสียงพากย์ แทบไม่ได้ยิน → กดน้อยลง ให้อยู่ราว 16-17 dB (วัดจริง: เดิม 30)"""
    dur = float(probe(video)["duration"])
    gain, squash = (2.3, "threshold=0.05:ratio=2:attack=80:release=900") if under else (1.6, "threshold=0.02:ratio=5:attack=60:release=900")
    norm = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    inp, fc, duck, flat = ["-i", str(video)], "", [], []
    for c in clips:
        at = max(0.0, float(c.get("at") or 0))
        if at >= dur - 0.2:
            continue
        cd = min(dur - at, max(0.5, float(c.get("dur") or dur)))
        off = max(0.0, float(c.get("off") or 0))
        try:
            ln = float(probe(Path(c["path"])).get("duration") or 0)
        except Exception:
            ln = 0.0
        if ln and off >= ln - 0.5:
            off = 0.0
        k = len(duck) + len(flat) + 1
        inp += (["-stream_loop", "-1"] if ln and ln - off < cd - 0.1 else []) + ["-i", str(c["path"])]
        fi = max(0.0, min(float(c.get("fin") if c.get("fin") is not None else 1.0), cd / 2))
        fo = max(0.0, min(float(c.get("fout") if c.get("fout") is not None else 2.0), cd / 2))
        ms = int(round(at * 1000))
        fc += (f"[{k}:a]{norm},loudnorm=I=-20:TP=-2,{norm},equalizer=f=2200:t=q:w=0.8:g=-3,"
               f"volume={max(0.0, min(1.5, float(c.get('vol') if c.get('vol') is not None else 0.2))) * gain:.3f},"
               f"atrim={off:.3f}:{off + cd:.3f},asetpts=PTS-STARTPTS"
               + (f",afade=t=in:st=0:d={fi:.2f}" if fi > 0 else "")
               + (f",afade=t=out:st={max(0.0, cd - fo):.3f}:d={fo:.2f}" if fo > 0 else "")
               + f",adelay={ms}|{ms}[c{k}];")
        (duck if c.get("duck", True) else flat).append(f"[c{k}]")
    if not duck and not flat:
        import shutil
        shutil.copy(video, out)
        return
    fc += f"[0:a]{norm},asplit=2[g][key];"
    mix = ["[g]"]
    # 🔊 ช่วงที่ปล่อยเสียงจริงจากคลิป: เพลงถอยเหลือ ~20% ให้เสียงในคลิปเด่น
    dip = "".join(f",volume='1-0.8*clip(min((t-{a - .45:.2f})/0.45,({b + .5:.2f}-t)/0.5),0,1)':eval=frame" for a, b in dips or [])
    if duck:
        fc += (f"{''.join(duck)}amix=inputs={len(duck)}:duration=longest:dropout_transition=0:normalize=0{dip}[db];"
               f"[db][key]sidechaincompress={squash}:makeup=1[dd];")
        mix.append("[dd]")
    else:
        fc += "[key]anullsink;"
    if flat:
        fc += f"{''.join(flat)}amix=inputs={len(flat)}:duration=longest:dropout_transition=0:normalize=0[fb];"
        mix.append("[fb]")
    fc += f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:dropout_transition=0:normalize=0,alimiter=limit={'0.84:level=disabled' if under else '0.95'}[a]"
    run(["ffmpeg", "-y", "-hide_banner", *inp, "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", f"{dur:.3f}", str(out)], timeout=MUSIC_CAP)


# สเปกไฟล์สุดท้าย: H.264 High 4.1 / yuv420p / 30fps คงที่ / AAC 44.1kHz — มือถือทุกรุ่นเล่นได้
FINAL_AUDIO = ["-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2"]


# 📱 ให้ CapCut มือถือตัด/ลากได้ลื่น: ภาพเต็มเฟรมทุก 1 วิ (เดิม ~8 วิ → ลากแล้วภาพ/เสียงค้าง) · ติดป้ายสีแบบวิดีโอ (เดิมบางไฟล์เป็นแบบภาพถ่าย)
EDIT_FRIENDLY = ["-g", "30", "-keyint_min", "30", "-color_range", "tv", "-colorspace", "bt709",
                 "-color_primaries", "bt709", "-color_trc", "bt709"]


def _final_video_args(nvenc: bool) -> list[str]:
    if nvenc:
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "22", "-b:v", "0",
                "-profile:v", "high", "-pix_fmt", "yuv420p", *EDIT_FRIENDLY]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-profile:v", "high",
            "-level:v", "4.1", "-pix_fmt", "yuv420p", *EDIT_FRIENDLY]


def concat_copy(clips: list[Path], out: Path, workdir: Path) -> bool:
    """⚡ ต่อชุดฉากของคลิปยาว: ภาพต่อตรงๆ ไม่แปลงใหม่ (ทุกชุดเข้ารหัสแบบเดียวกัน) · เสียงต่อ + ปรับความดังแบบเดียวกับ concat()
    คืน False ถ้าต่อแบบนี้ไม่ได้ (ความยาวไม่ตรง) → ให้ใช้ concat() แบบแปลงใหม่ทั้งไฟล์"""
    clips = [Path(c).resolve() for c in clips]
    try:
        info = [probe(c) for c in clips]
        if len({(i.get("width"), i.get("height"), i.get("vcodec") or i.get("codec")) for i in info}) > 1:
            return False
        want = sum(float(i["duration"]) for i in info)
        lst = workdir / "groups.txt"
        lst.write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
        ins = []
        for c in clips:
            ins += ["-i", str(c)]
        fa = "".join(f"[{k + 1}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS[a{k}];"
                     for k in range(len(clips)))
        fa += "".join(f"[a{k}]" for k in range(len(clips))) + f"concat=n={len(clips)}:v=0:a=1[a0];[a0]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]"
        run(["ffmpeg", "-y", "-hide_banner", "-f", "concat", "-safe", "0", "-i", str(lst.resolve()), *ins,
             "-filter_complex", fa, "-map", "0:v", "-map", "[a]", "-c:v", "copy", *FINAL_AUDIO,
             "-movflags", "+faststart", str(out.resolve())], timeout=600)
        got = float(probe(out)["duration"])
        if abs(got - want) > 0.5:
            print(f"ต่อชุดฉากแบบเร็วได้ความยาวไม่ตรง ({got:.2f} / {want:.2f} วิ) ใช้แบบแปลงใหม่แทน")
            return False
        return True
    except Exception as e:
        print("ต่อชุดฉากแบบเร็วไม่ได้ ใช้แบบแปลงใหม่แทน:", str(e)[-200:])
        return False


def concat(clips: list[Path], out: Path, workdir: Path, fps: int = 30, loud: bool = True) -> None:
    """ต่อคลิปแล้วเข้ารหัสใหม่ทั้งไฟล์เป็นมาตรฐานเดียว
    ใช้ concat filter (ไม่ใช่ concat demuxer) — ไฟล์ที่ timebase ต่างกัน (เช่น ภาพปก + เนื้อคลิป)
    ต่อด้วย demuxer แล้วภาพจะสั้นกว่าเสียง/ค้าง · และให้ไฟล์มาตรฐานที่มือถือทุกรุ่นเล่นได้"""
    clips = [Path(c).resolve() for c in clips]
    W = H = None
    try:
        i0 = probe(clips[0])
        W, H = int(i0.get("width") or 0) // 2 * 2, int(i0.get("height") or 0) // 2 * 2
    except Exception:
        pass
    inputs, parts, joins = [], [], ""
    for k, c in enumerate(clips):
        inputs += ["-i", str(c)]
        size = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2," if W and H else ""
        parts.append(f"[{k}:v]{size}fps={fps},format=yuv420p,setsar=1,setpts=PTS-STARTPTS[v{k}]")
        parts.append(f"[{k}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS[a{k}]")
        joins += f"[v{k}][a{k}]"
    # ความดังมาตรฐาน TikTok/Reels (~-14 LUFS) — เดิมเบาไป ต้องเร่งเสียงมือถือ
    parts.append(f"{joins}concat=n={len(clips)}:v=1:a=1[v][a0]")
    # loud=False: แทร็กมีแต่เอฟเฟกต์ (คลิปยาวยังไม่รวมเสียงพากย์) → ห้ามเร่ง ไม่งั้นเอฟเฟกต์เบาๆ ดังขึ้น ~20 dB
    parts.append("[a0]" + ("loudnorm=I=-14:TP=-1.5:LRA=11," if loud else "") + "aresample=44100[a]")
    script = workdir / "concat_filter.txt"
    script.write_text(";\n".join(parts), encoding="utf-8")
    base = ["ffmpeg", "-y", "-hide_banner", *inputs, *filter_script_args(script.resolve()),
            "-map", "[v]", "-map", "[a]", "-r", str(fps)]
    tail = [*FINAL_AUDIO, "-movflags", "+faststart", str(out.resolve())]
    if _has_nvenc():
        try:
            run(base + _final_video_args(True) + tail, cwd=workdir)
            return
        except RuntimeError as e:
            print("เข้ารหัสด้วยการ์ดจอไม่ได้ ใช้ CPU แทน:", str(e)[-200:])
    va = _final_video_args(False)
    if fps > 30:  # 1080p60 ต้อง level 4.2
        va[va.index("4.1")] = "4.2"
    run(base + va + tail, cwd=workdir)


def _song_bed(clips: list[dict], narrs: list, tall: bool = False) -> list[dict]:
    """🎵 วิเคราะห์เพลง (บอส): เพลงคลอเบาๆ ตั้งแต่ต้นคลิป ต่อเนื่องทุกช่วงพากย์ แล้วค่อยๆ ดังขึ้นจนตัดเข้าฮุค
    ช่วงพากย์ที่ติด "bed" ได้เพลงช่วงก่อนฮุคต่อกันพอดี (คำนวณความยาวจริงจากเสียงพากย์ที่สร้างแล้ว)"""
    hk = next((k for k, c in enumerate(clips) if c.get("song") == "hook"), None)
    if hk is None or not any(c.get("bed") for c in clips[:hk]):
        return clips
    beds = [k for k in range(hk) if clips[k].get("bed") and narrs[k]]
    lens = {}
    for k in beds:
        try:
            nd = float(probe(Path(narrs[k])).get("duration") or 0)
        except Exception:
            nd = 0.0
        lens[k] = max(2.0, nd + (SONG_IN if k == beds[0] else LEAD_IN) + 0.5)
    total = sum(lens.values()) or 1.0
    t_end, done = float(clips[hk]["start"]), 0.0
    vol = lambda x: 0.10 + 0.40 * x * x  # คลอเบาตลอด แล้วค่อยๆ ดังขึ้นช่วงท้าย (โค้ง) → ฮุคเสียงเต็ม
    out = [dict(c) for c in clips]
    if tall:  # Shorts ที่ใช้เพลงแล้วโดนเคลม ถ้ายาวเกิน 1 นาที YouTube บล็อก → คุมทั้งคลิปไม่เกิน 59 วิ
        h0, h1 = float(out[hk]["start"]), float(out[hk]["end"])
        if total + h1 - h0 > 58.6:  # เผื่อภาพปกต้นคลิป 0.4 วิ
            out[hk]["end"] = max(h0 + 15.0, h0 + 58.6 - total)
            print(f"🎵 คลิปแนวตั้งเกิน 1 นาที → ฮุคเหลือ {out[hk]['end'] - h0:.0f} วิ")
    if beds:
        out[beds[0]]["_lead_in"] = SONG_IN
    after = total
    for k in beds:
        L = lens[k]
        after -= L
        out[k]["lead"] = {"t": round(t_end - after, 3), "d": round(L, 3),
                          "v0": round(vol(done / total), 3), "v1": round(vol((done + L) / total), 3),
                          "first": k == beds[0]}
        out[k]["_join"] = True  # ช่วงแรกก็ไม่จางจากดำ (เดิมวูบดำหลังภาพปก) · ช่วงพากย์ต่อกันแบบตัดตรง ไม่จางดำ (เพลงไม่สะดุด)
        done += L
    return out


def _lufs(f: Path, a: float = 0.0, d: float | None = None) -> float | None:
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{a:.2f}", *(["-t", f"{d:.2f}"] if d else []), "-i", str(f),
                            "-vn", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
        v = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)[-1])
        return v if v > -60 else None
    except Exception:
        return None


def song_mix(video: Path, src: Path, join: float, h0: float, workdir: Path, voice_at: float = 0.0) -> None:
    """🎵 วิเคราะห์เพลง: วางเพลงเป็น "เส้นเดียว" ต่อเนื่องทั้งคลิป (เดิมเพลงคลอกับฮุคเป็นคนละไฟล์มาต่อกัน → กระตุก/เสียงหายตรงรอยต่อ)
    เฟดเข้ามาก่อนพากย์ (ถึง voice_at) → พอพากย์เริ่ม หรี่ลงเป็นคลอเบา → ค่อยๆ ดังแบบโค้งนุ่ม 3 วิคร่อมจุดเข้าฮุค → เต็มเสียง (เบากว่าเสียงพากย์นิดเดียว ไม่กระแทก) · เสียงอย่างเดียว ภาพไม่แปลงใหม่"""
    T = float(probe(video)["duration"])
    lv, lh = _lufs(video, 0, join), _lufs(src, h0, T - join)
    gv = min(4.0, max(0.25, 10 ** ((-14.5 - lv) / 20))) if lv is not None else 1.0
    gh = min(4.0, max(0.1, 10 ** ((-16.0 - lh) / 20))) if lh is not None else 0.6
    s0 = h0 - join  # เวลาในเพลงที่ตรงกับวินาทีที่ 0 ของคลิป → ถึงจุดเข้าฮุคพอดีโดยไม่มีรอยต่อ
    dl = int(round(max(0.0, -s0) * 1000))
    r0, r1 = max(0.5, join - 2.2), join + 0.8
    x = f"clip((t-{r0:.3f})/{r1 - r0:.3f},0,1)"
    fin, y = max(1.0, voice_at - 0.2), f"clip((t-{max(0.0, voice_at - 0.35):.3f})/0.9,0,1)"
    duck = f"+15*(1-({y})*({y})*(3-2*({y})))" if voice_at > 1 else ""  # ก่อนพากย์ดังชัด → หรี่ลงนุ่มๆ ตอนเริ่มพูด
    db = f"(-17{duck}+4*clip(t/{r0:.3f},0,1)+13*({x})*({x})*(3-2*({x})))"
    norm = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    tmp = workdir / "song_mix.mp4"
    fc = (f"[0:a]{norm},volume={gv:.3f},apad,atrim=0:{T:.3f}[v];"
          f"[1:a]{norm},adelay={dl}|{dl},volume='{gh:.4f}*pow(10,{db}/20)':eval=frame,apad,atrim=0:{T:.3f},"
          f"afade=t=in:st=0:d={fin:.2f}:curve=qsin,afade=t=out:st={max(0.0, T - 1.8):.3f}:d=1.7[m];"
          f"[v][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.84:level=disabled[a]")
    run(["ffmpeg", "-y", "-hide_banner", "-i", str(video), "-ss", f"{max(0.0, s0):.4f}", "-t", f"{T + 1:.2f}", "-i", str(src),
         "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy", *FINAL_AUDIO,
         "-movflags", "+faststart", str(tmp)], timeout=120)
    tmp.replace(video)


def render(src: Path, plan_clips: list[dict], workdir: Path, out: Path, *,
           voice: str, rate: int, orig_volume: float, subtitles: bool,
           progress: Progress, layout: str = "original", clean: bool = False,
           fx: bool = False, brand: dict | None = None, cover: Path | None = None,
           src_resolver=None, tone: str = "natural", orig_mode: str = "all", fps: int = 30, scene_fx: bool = False) -> list[Path]:
    """clean=True: สำหรับ CapCut — ไม่มีซับ ไม่มีป้าย/โลโก้ ไม่เฟดภาพ (ไปแต่งใน CapCut เอง)
    ช็อตที่มี "src" ใช้ต้นฉบับคนละไฟล์ได้ (คลิปรวมหลายเกม) — src_resolver แปลงเป็น path"""
    src, workdir, out = src.resolve(), workdir.resolve(), out.resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    infos: dict[Path, dict] = {}
    clips = [c for c in plan_clips if float(c["end"]) > float(c["start"])]
    if not clips:
        raise RuntimeError("ไม่มีช่วงคลิปให้ตัดต่อ")
    n, files = len(clips), []
    texts = [clean_text(c.get("narration", "")) for c in clips]
    try:  # 💰 แก้ช่วงเดียว = พากย์ใหม่ช่วงเดียว (เดิมพากย์ใหม่ทั้งคลิป เสียเครดิต Paxa ซ้ำ)
        import story as ST
        narrs = ST._tts_cached(texts, workdir, workdir.parent / "cache", voice, rate, tone, progress)
    except ImportError:
        narrs = tts_all(texts, workdir, voice, rate, tone, progress, total=30)
    _i0 = infos.get(src) or probe(src)
    clips = _song_bed(clips, narrs, layout.startswith("vertical") or
                      (layout == "original" and int(_i0.get("height") or 0) >= int(_i0.get("width") or 1)))
    hk = next((k for k, c in enumerate(clips) if c.get("song") == "hook"), None)
    one_song = not clean and orig_mode != "none" and hk is not None and any(c.get("lead") for c in clips[:hk])
    fun = any(c.get("fun") for c in clips)
    if fun:  # 🤣 แบบปั่น: ต่อจุดตัดให้พอดีเสียงพากย์จริง ไม่จางดำระหว่างช่วง
        import funny as FN
        clips, narrs = FN.flow(clips, narrs, clips[0].get("th"))
        n, texts = len(clips), [clean_text(c.get("narration", "")) for c in clips]
    mcv: list = []
    if (brand or {}).get("mascot_show") == "view" and not clean:  # 🐷 มาสคอตโผล่เฉพาะช่วงที่ให้ความเห็น
        import mascot as MS
        mcv = MS.views(texts, brand, [c.get("role") or "" for c in clips])
    bed = _scene_beds(clips, narrs, src, workdir, src_resolver, progress) if scene_fx and orig_mode == "key" and not one_song and not fun else {}
    for i, c in enumerate(clips):
        s_path = Path(src_resolver(c["src"])).resolve() if c.get("src") and src_resolver else src
        if s_path not in infos:
            infos[s_path] = probe(s_path)
        text, narr = texts[i], narrs[i]
        progress(30 + (i + 0.5) / n * 69, f"ตัดต่อช่วงที่ {i + 1}/{n}" + (" (สโลว์+เอฟเฟกต์)" if fx and not clean else ""))
        f = workdir / f"clip_{i:03}.mp4"
        # orig_mode: "key" = เสียงต้นฉบับเฉพาะฉากสำคัญ (ฉากอื่นพากย์อย่างเดียว) · "all" = เบาๆ ทั้งคลิป · "none" = ปิด
        vol = (1.0 if keeps_original(c) else 0.0) if orig_mode == "key" else (0.0 if orig_mode == "none" else orig_volume)
        if c.get("orig_vol") is not None and (orig_mode != "none" or fun):  # 🎵 วิเคราะห์เพลง: ฮุคดังเต็ม · ใต้เสียงพากย์เบาๆ
            vol = float(c["orig_vol"])
        if one_song and c.get("song") == "hook":
            vol = 0.0  # เพลงวางทีเดียวทั้งคลิปตอนท้าย (song_mix)
        info_ = infos[s_path]
        if c.get("fun") == "replay":
            try:
                sf = FN.replay(s_path, c, info_, workdir / f"replay_{i:03}.mp4", (probe(narr)["duration"] + LEAD_IN + 0.3) if narr else 0.1, fps)
                info_ = probe(sf)
                c, s_path = {**c, "start": 0.0, "end": float(info_["duration"]), "mark": None}, sf
            except Exception as e:
                print("🤣 ทำภาพย้ำมุกไม่ได้ ใช้ความเร็วปกติ:", str(e)[-160:])
        if c.get("show") and narr and vol <= 0 and not c.get("song"):  # 🎬 ภาพของช่วงนี้มาจากจุดอื่นของต้นฉบับ (ตรงบทกว่า/ไม่ใช่คนนั่งพูด)
            try:
                import showmatch as SH
                sf = SH.build(s_path, c["show"], workdir / f"show_{i:03}.mp4", probe(narr)["duration"] + LEAD_IN + 0.5, fps)
                info_ = probe(sf)
                c, s_path = {**c, "start": 0.0, "end": float(info_["duration"]), "mark": None}, sf
            except Exception as e:
                print("🎬 ต่อภาพของช่วงไม่ได้ ใช้ช่วงเดิม:", str(e)[-160:])
        render_clip(s_path, info_, {**c, "narration": text, "_fps": fps, "_bed": str(bed[i]) if bed.get(i) else "", "_first": i == 0 and not (cover and not clean), "_last": i == n - 1, "_mc": bool(mcv and mcv[i]),
                                            **({"_lead_src": str(src)} if c.get("lead") and not one_song else {})}, narr, f,
                    vol, (subtitles if not clean else False), workdir, layout=layout,
                    extras=not clean, fades=not clean, fx=fx and not clean,
                    brand=None if clean else brand)
        files.append(f)
    progress(99, "รวมคลิปเป็นวิดีโอเดียว")
    seq = list(files)
    if cover and not clean and Path(cover).exists():
        cv = workdir / "cover.mp4"
        try:
            make_cover_clip(Path(cover), files[0], cv)
            seq.insert(0, cv)
        except RuntimeError as e:
            print("ใส่ภาพปกต้นคลิปไม่ได้:", e)
    concat(seq, out, workdir, fps=fps)
    if one_song:
        before = seq[:seq.index(files[hk])]
        cov = float(probe(seq[0])["duration"]) if len(seq) > len(files) else 0.0
        song_mix(out, src, sum(float(probe(x)["duration"]) for x in before), float(clips[hk]["start"]), workdir,
                 voice_at=cov + SONG_IN if clips[0].get("_lead_in") else 0.0)
    if (brand or {}).get("mascot") and not clean:  # 🐷 มาสคอตขยับได้: เวลาเสียงพากย์ + ฉากในคลิปจริง
        import mascot as MS
        t_, vt, sc_ = sum(float(probe(x)["duration"]) for x in seq[:len(seq) - len(files)]), [], []
        for k, f in enumerate(files):
            du = float(probe(f)["duration"])
            if narrs[k]:
                vt.append((t_ + float(clips[k].get("_lead_in") or LEAD_IN), narrs[k]))
            sc_.append([round(t_, 2), round(t_ + du, 2), clips[k].get("mood") or ("hook" if k == 0 else "info"), texts[k], int(bool(mcv and mcv[k]))])
            t_ += du
        MS.save_voice(brand, out, vt, sc_)
    return files


def _scene_beds(clips: list[dict], narrs: list, src: Path, workdir: Path, resolver, progress) -> dict[int, Path]:
    """🔊 เสียงฉากจริงใต้เสียงพากย์: ช่วงที่พากย์ทับ เอาเสียงต้นฉบับของภาพชุดเดียวกันมาตัดเสียงคนพูด/เพลงออก"""
    try:
        import showmatch as SH
        import stems as ST2
        if not ST2.ready():
            return {}
        todo, idx = [], []
        for i, c in enumerate(clips):
            if not narrs[i] or c.get("keep_audio") or c.get("song"):
                continue
            f = Path(resolver(c["src"])).resolve() if c.get("src") and resolver else src
            info = probe(f)
            if not info["has_audio"]:
                continue
            need = probe(narrs[i])["duration"] + LEAD_IN + 0.5
            if c.get("show"):
                p, slow = SH.fit(c["show"], need)
                parts = [(f, x[0], x[1] - x[0], slow) for x in p]
            else:
                a = float(c["start"])
                parts = [(f, a, max(0.5, min(need, info["duration"] - a)), 1.0)]
            todo.append((parts, workdir / f"bed_{i:03}.wav"))
            idx.append(i)
        if not todo:
            return {}
        progress(30, f"🔊 แยกเสียงคนออกจากเสียงฉาก (ไม่เกิน {ST2.CAP:.0f} วิ)")
        return {i: f for i, f in zip(idx, ST2.beds(todo)) if f}
    except Exception as e:
        print("🔊 เตรียมเสียงฉากไม่ได้:", str(e)[-150:])
        return {}


def fmt_time(t: float) -> str:
    t = int(t)
    if t >= 3600:
        return f"{t // 3600}:{t % 3600 // 60:02}:{t % 60:02}"
    return f"{t // 60}:{t % 60:02}"


# ───────── 🎬 ฉากจบ 20 วิ (End screen ของ YouTube) ─────────
END_SECONDS = 20.0


def end_screen(video: Path, out: Path, workdir: Path, channel: str = "", seconds: float = END_SECONDS) -> None:
    """ต่อท้ายคลิปแนวนอนด้วยฉากจบ: ภาพสุดท้ายเบลอมืด + กรอบว่างไว้วาง "วิดีโอถัดไป" (ซ้าย) และ "ปุ่มติดตาม" (ขวา)
    ตรงตำแหน่งที่ YouTube Studio → หน้าจอตอนจบ วางให้ · เสียงเงียบ (เพลงประกอบใส่ทับทีหลังได้)"""
    info = probe(video)
    W, H = int(info["width"]), int(info["height"])
    fps = 60 if float(info.get("fps") or 30) >= 50 else 30
    workdir.mkdir(parents=True, exist_ok=True)
    last = workdir / "end_last.png"
    run(["ffmpeg", "-y", "-v", "error", "-sseof", "-0.6", "-i", str(video), "-frames:v", "1", "-update", "1", str(last)])
    # กรอบวิดีโอแนะนำ (16:9) ซ้าย + วงกลมปุ่มติดตาม ขวา (ตำแหน่งใกล้แม่แบบ "1 วิดีโอ 1 ติดตาม" ของ YouTube)
    vw = int(W * 0.40)
    vh = int(vw * 9 / 16)
    vx, vy = int(W * 0.08), int(H * 0.30)
    r = int(H * 0.14)
    cx, cy = int(W * 0.73), vy + vh // 2
    ass = Ass(W, H)
    f = thai_font()
    u = H * 1.75
    ass.style("EndT", f, u * 0.045, _ass_color("FFFFFF"), _ass_color("000000"), _ass_color("000000", 0x60),
              1, 1, 5, 2, 8, 40, 40, int(H * 0.08))
    ass.style("EndS", f, u * 0.026, _ass_color("FFFFFF"), _ass_color("000000"), _ass_color("000000", 0x60),
              1, 1, 3, 1, 5, 0, 0, 0)
    ass.style("EndBox", f, 10, _ass_color("FFFFFF", 0xC8), _ass_color("FFFFFF", 0x30), _ass_color("000000", 0xFF),
              0, 1, 4, 0, 7, 0, 0, 0)
    ass.add("EndT", 0.2, seconds, "ขอบคุณที่ดูจนจบ", r"\fad(400,0)")
    box = f"m 0 0 l {vw} 0 l {vw} {vh} l 0 {vh}"
    def shape(x, y, d):
        ass.events.append(f"Dialogue: 0,{_ass_time(0.3)},{_ass_time(seconds)},EndBox,,0,0,0,,"
                          + "{\\fad(400,0)\\pos(" + f"{x},{y}" + ")\\p1}" + d)
    shape(vx, vy, box)
    k = 0.5523 * r  # วงกลมด้วยเส้นโค้งเบซิเยร์ 4 ส่วน
    circ = (f"m {r} 0 b {r + k} 0 {2 * r} {r - k} {2 * r} {r} b {2 * r} {r + k} {r + k} {2 * r} {r} {2 * r} "
            f"b {r - k} {2 * r} 0 {r + k} 0 {r} b 0 {r - k} {r - k} 0 {r} 0")
    shape(cx - r, cy - r, circ)
    ass.add("EndS", 0.5, seconds, "ดูคลิปต่อ", rf"\fad(400,0)\an5\pos({vx + vw // 2},{vy + vh + int(H * 0.06)})")
    ass.add("EndS", 0.5, seconds, "กดติดตามเลย", rf"\fad(400,0)\an5\pos({cx},{cy + r + int(H * 0.06)})")
    if channel.strip():
        ass.add("EndS", 0.5, seconds, channel.strip()[:40], rf"\fad(400,0)\an5\pos({cx},{cy})")
    sub = workdir / "end.ass"
    ass.write(sub)
    end = workdir / "end_clip.mp4"
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=24:2,eq=brightness=-0.22:saturation=0.8,"
          f"fps={fps},format=yuv420p,fade=t=in:st=0:d=0.4,{ass_filter(sub.name)}")
    va = _final_video_args(False)
    if fps > 30:
        va[va.index("4.1")] = "4.2"
    run(["ffmpeg", "-y", "-hide_banner", "-loop", "1", "-framerate", str(fps), "-i", str(last),
         "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{seconds:.2f}", "-vf", vf,
         "-map", "0:v", "-map", "1:a", *va, "-r", str(fps), *FINAL_AUDIO, "-shortest", str(end)], cwd=workdir)
    lst = workdir / "end_list.txt"
    lst.write_text(f"file '{Path(video).resolve().as_posix()}'\nfile '{end.resolve().as_posix()}'\n", encoding="utf-8")
    tmp = out.with_name(out.stem + "_end.mp4")
    try:
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
             "-movflags", "+faststart", str(tmp)])
        if abs(probe(tmp)["duration"] - (probe(video)["duration"] + seconds)) > 1.0:
            raise RuntimeError("ความยาวไม่ตรง")
    except Exception as e:
        print("ต่อฉากจบแบบเร็วไม่ได้ ต่อแบบเข้ารหัสใหม่:", str(e)[-160:])
        concat([Path(video), end], tmp, workdir, fps=fps)
    tmp.replace(out)
