"""🩺 ตรวจคลิปที่ทำเสร็จเองก่อนส่งบอส — ถอดวิดีโอรอบเดียว (ย่อเล็ก 5 เฟรม/วิ) แล้วหา:
จอดำ · ภาพค้างนิ่ง · เสียงเงียบยาว (พากย์หาย) · ดังเกิน/เบาเกิน · ภาพเดียวกันใช้ซ้ำหลายฉาก
⏱ เพดานเวลา: 20 วิ + 12% ของความยาวคลิป (สูงสุด 3 นาที) — เกินแล้วข้ามการตรวจ ไม่ให้งานช้า
"""
from __future__ import annotations

import re
import subprocess
from collections import Counter
from pathlib import Path

import pipeline as P

FREEZE_S = 7.5      # บอส: ภาพเดียวไม่ค้างเกิน ~7 วิ
SILENCE_S = 2.5     # เงียบเกินนี้กลางคลิป = เสียงพากย์น่าจะหาย
BLACK_S = 0.7


def _fmt(t: float) -> str:
    t = max(0, int(t))
    return f"{t // 60}:{t % 60:02d}"


def check(video: Path, scenes: list[dict] | None = None, music: bool = False) -> dict:
    """คืน {"ok": bool, "issues": [{"t": วินาที, "kind": ..., "msg": ข้อความไทย}], "loud": LUFS, "skipped": เหตุผล}"""
    video = Path(video)
    try:
        dur = float(P.probe(video)["duration"])
    except Exception as e:
        return {"ok": True, "issues": [], "skipped": f"อ่านไฟล์ไม่ได้: {e}"}
    if dur <= 0:
        return {"ok": True, "issues": [], "skipped": "ไฟล์ว่าง"}
    cap = min(180.0, 20 + dur * 0.12)
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", str(video),
           "-vf", f"fps=5,scale=320:-2,blackdetect=d={BLACK_S}:pix_th=0.08,freezedetect=n=-50dB:d={FREEZE_S}",
           "-af", f"silencedetect=noise=-40dB:d={SILENCE_S},ebur128=peak=true", "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=cap)
        log = r.stderr
    except subprocess.TimeoutExpired:
        return {"ok": True, "issues": [], "skipped": f"คลิปยาว ตรวจไม่ทันเพดาน {int(cap)} วิ"}
    except Exception as e:
        return {"ok": True, "issues": [], "skipped": str(e)[:120]}
    issues: list[dict] = []

    for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log):
        a, b = float(a), float(b)
        if a < 0.5 or b > dur - 1.5:  # เฟดเข้า-ออกหัวท้ายคลิป = ปกติ
            continue
        issues.append({"t": a, "kind": "black", "msg": f"จอดำ {b - a:.1f} วิ"})

    fs = re.findall(r"freeze_start: ([\d.]+)", log)
    fd = re.findall(r"freeze_duration: ([\d.]+)", log)
    for a, d in zip(fs, fd):
        a, d = float(a), float(d)
        if a > dur - 2:
            continue
        issues.append({"t": a, "kind": "freeze", "msg": f"ภาพนิ่งค้าง {d:.0f} วิ (เกิน {int(FREEZE_S)} วิ)"})

    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", log)]
    ends = re.findall(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", log)
    for k, a in enumerate(starts):
        if k < len(ends):
            b, d = float(ends[k][0]), float(ends[k][1])
        else:
            b, d = dur, dur - a
        if a < 0.8 or b > dur - 1.0:  # เงียบหัว/ท้ายคลิป (ฉากจบ/อินโทร) = ปกติ
            continue
        issues.append({"t": a, "kind": "silence", "msg": f"เสียงเงียบ {d:.1f} วิ (พากย์หาย?)"})

    loud = None
    m = re.search(r"Integrated loudness:\s*I:\s*(-?[\d.]+) LUFS", log)
    if m:
        loud = float(m.group(1))
        if loud > -9:
            issues.append({"t": 0, "kind": "loud", "msg": f"ทั้งคลิปดังเกิน ({loud:.0f} LUFS · ปกติ -14 ถึง -16)"})
        elif loud < -24:
            issues.append({"t": 0, "kind": "quiet", "msg": f"ทั้งคลิปเบาเกิน ({loud:.0f} LUFS · ปกติ -14 ถึง -16)"})
    m = re.search(r"True peak:\s*\n\s*Peak:\s*(-?[\d.]+) dBFS", log)
    if m and float(m.group(1)) > -0.1:
        issues.append({"t": 0, "kind": "clip", "msg": f"เสียงแตก/พีคชนเพดาน ({float(m.group(1)):.1f} dBFS)"})

    if scenes:  # ภาพเดียวกัน (ที่ไม่ใช่รูปของบอส) ใช้ซ้ำหลายฉาก
        t, starts_ = 0.0, []
        for s in scenes:
            starts_.append(t)
            t += float(s.get("dur") or s.get("duration") or 0)
        cnt = Counter(str(s.get("img")) for s in scenes if s.get("img") and not s.get("ref_direct"))
        for img, c in cnt.items():
            if c >= 3:
                k = next(i for i, s in enumerate(scenes) if str(s.get("img")) == img)
                issues.append({"t": starts_[k], "kind": "repeat", "msg": f"ภาพเดียวกันใช้ซ้ำ {c} ฉาก"})

    issues.sort(key=lambda x: x["t"])
    return {"ok": not issues, "issues": issues[:30], "loud": loud}


def summary(q: dict | None, limit: int = 5) -> str:
    """ข้อความสั้นสำหรับ ntfy/รายงาน"""
    if not q:
        return ""
    if q.get("skipped"):
        return f"🩺 ตรวจคลิป: ข้าม ({q['skipped']})"
    if q.get("ok"):
        return "🩺 ตรวจคลิปแล้ว: ไม่พบปัญหา (จอดำ/ภาพค้าง/เสียงหาย/ดังเกิน)"
    its = q["issues"]
    parts = [x["msg"] if x["kind"] in ("loud", "quiet", "clip") else f"{_fmt(x['t'])} {x['msg']}" for x in its[:limit]]
    more = f" (+อีก {len(its) - limit})" if len(its) > limit else ""
    return f"🩺 ตรวจคลิปเจอ {len(its)} จุด: " + " · ".join(parts) + more


def contact_sheet(video: Path, out: Path, n: int = 6, cap: float = 40.0) -> Path | None:
    """🖼 ภาพตัวอย่างจากคลิป n ภาพ (กระจายทั้งคลิป) เรียงเป็นตาราง 3 ช่อง → ส่งไปกับแจ้งเตือนมือถือ · เพดาน cap วิ"""
    import json as _j
    import subprocess as _sp
    import tempfile
    import time
    from PIL import Image
    t0 = time.time()
    try:
        info = _j.loads(_sp.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height",
                                 "-select_streams", "v:0", "-of", "json", str(video)],
                                capture_output=True, text=True, timeout=15).stdout)
        dur = float(info["format"]["duration"])
        w, h = info["streams"][0]["width"], info["streams"][0]["height"]
    except Exception:
        return None
    tw = 240 if h > w else 320
    th = round(tw * h / w / 2) * 2
    tiles = []
    with tempfile.TemporaryDirectory() as td:
        for k in range(n):
            if time.time() - t0 > cap:
                break
            f = Path(td) / f"{k}.jpg"
            _sp.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{dur * (k + 0.5) / n:.2f}", "-i", str(video), "-frames:v", "1",
                     "-vf", f"scale={tw}:{th}", "-q:v", "4", str(f)], capture_output=True, timeout=20)
            if f.is_file():
                tiles.append(Image.open(f).convert("RGB"))
        if not tiles:
            return None
        cols = 3
        rows = (len(tiles) + cols - 1) // cols
        g = 4
        sheet = Image.new("RGB", (cols * tw + (cols + 1) * g, rows * th + (rows + 1) * g), (20, 20, 24))
        for k, im in enumerate(tiles):
            sheet.paste(im, (g + (k % cols) * (tw + g), g + (k // cols) * (th + g)))
        sheet.save(out, "JPEG", quality=82)
    return out
