"""🎬 ฟุตเทจจากคลิปต้นฉบับที่บอสเลือก: วางลิงก์ (ตัวอย่างหนัง คลิปเกม ฯลฯ) → AI หาช่วงที่ตรงกับแต่ละประโยค → ตัดเป็นคลิปสั้น
วิธีทำ: ดึงภาพจากคลิปทุก 1-2 วิ → เรียงเป็นแผ่นรวมภาพ (มีรหัสกำกับทุกช่อง) → Gemini ดูแล้วบอกว่าประโยคไหนตรงกับภาพไหน
(ไม่ต้องอัปโหลดวิดีโอทั้งไฟล์ ใช้คีย์ Gemini เดิม) → ตัดคลิป 2-6 วิรอบจุดนั้น ไม่มีเสียง"""
from __future__ import annotations

import base64
import io
import shutil
from pathlib import Path

import pipeline as P

MAX_FRAMES = 140          # ต่อคลิป — คลิปยาวขึ้นจะห่างขึ้น
COLS, ROWS = 4, 3         # แผ่นรวมภาพละ 12 ช่อง
TILE_W = 320
MIN_SCORE = 6

MATCH_PROMPT = """You are a video editor. The creator wrote a Thai script and gave source footage.
Below are numbered script lines, then contact sheets of frames from the footage. Every frame has a code like "A17" printed on it.
For each line, pick the ONE frame whose moment best SHOWS what the line is about (same character/object/action/place).
Rules:
- Only match when the frame really depicts the line. If nothing fits, skip that line (do not guess).
- Prefer frames with clear action or a clear view of the subject; avoid title cards, black frames, logos, subtitles-only frames.
- Do not use the same frame code twice, and avoid frames within 2 codes of each other for different lines when possible.
- score 0-10 = how well it matches (8+ = clearly the same thing).
Reply JSON only: {{"matches": [{{"line": <line number>, "frame": "<code>", "score": <0-10>}}]}}

Topic: {topic}
Script lines:
{lines}"""


def fetch(urls: list[str], outdir: Path, progress=lambda p, m: None) -> list[Path]:
    """ดาวน์โหลดลิงก์ทั้งหมด (≤720p) → ไฟล์ src_1.mp4, src_2.mp4 …"""
    outdir.mkdir(parents=True, exist_ok=True)
    got = []
    for k, u in enumerate(urls, 1):
        dst = outdir / f"src_{k}.mp4"
        if dst.exists() and dst.stat().st_size > 0:
            got.append(dst)
            continue
        tmp = outdir / f"dl_{k}"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        try:
            f, _title = P.download_url(u, tmp, lambda p, m, k=k: progress((k - 1 + p / 100) / len(urls) * 100,
                                                                          f"โหลดคลิปที่ {k}/{len(urls)}: {m}"))
            shutil.move(str(f), dst)
            got.append(dst)
        except Exception as e:
            print(f"โหลดลิงก์ที่ {k} ไม่ได้:", str(e)[:200])
            P.TTS_NOTES.append(f"โหลดลิงก์คลิปที่ {k} ไม่ได้: {str(e)[:120]}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return got


def _frames(videos: list[Path], work: Path) -> list[dict]:
    """ภาพจากทุกคลิป → [{"code","video","t","img"}]"""
    from PIL import Image
    out = []
    letters = "ABCDEFGHIJ"
    for vi, v in enumerate(videos[:len(letters)]):
        dur = P.probe(v)["duration"]
        if dur <= 0:
            continue
        step = max(1.0, dur / MAX_FRAMES)
        d = work / f"fr_{vi}"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        P.run(["ffmpeg", "-y", "-v", "error", "-i", str(v), "-vf", f"fps=1/{step:.3f},scale={TILE_W}:-2",
               "-q:v", "5", str(d / "f_%04d.jpg")])
        for k, f in enumerate(sorted(d.glob("f_*.jpg"))):
            t = min(dur - 0.5, (k + 0.5) * step)
            try:
                with Image.open(f) as im:  # ข้ามเฟรมดำ/ขาวล้วน
                    lo, hi = im.convert("L").getextrema()
                if hi - lo < 25:
                    continue
            except Exception:
                continue
            out.append({"code": f"{letters[vi]}{k + 1}", "video": v, "t": t, "img": f})
    return out


def _sheets(frames: list[dict]) -> list[dict]:
    """แผ่นรวมภาพ 4×3 พร้อมรหัสตัวใหญ่ทุกช่อง → inline_data ส่งให้ Gemini"""
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 26)
    except Exception:
        font = ImageFont.load_default()
    parts = []
    per = COLS * ROWS
    for g in range(0, len(frames), per):
        grp = frames[g:g + per]
        th = 180
        sheet = Image.new("RGB", (COLS * TILE_W, ROWS * th), "black")
        dr = ImageDraw.Draw(sheet)
        for k, fr in enumerate(grp):
            with Image.open(fr["img"]) as im:
                im = im.convert("RGB")
                im.thumbnail((TILE_W, th))
                x, y = (k % COLS) * TILE_W, (k // COLS) * th
                sheet.paste(im, (x + (TILE_W - im.width) // 2, y + (th - im.height) // 2))
            dr.rectangle((x, y, x + 74, y + 34), fill=(255, 230, 0))
            dr.text((x + 6, y + 3), fr["code"], fill="black", font=font)
            dr.rectangle((x, y, x + TILE_W - 1, y + th - 1), outline=(60, 60, 60))
        buf = io.BytesIO()
        sheet.save(buf, "JPEG", quality=72)
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}})
    return parts


def match(lines: list[str], videos: list[Path], work: Path, topic: str = "", progress=lambda p, m: None,
          per_call: int = 30) -> dict[int, dict]:
    """ประโยค (index) → {"video", "t", "score", "code"} เฉพาะที่ AI มั่นใจ"""
    import story as ST
    if not ST.vision_ready():
        raise RuntimeError("ต้องตั้งค่าคีย์ Gemini ก่อน (AI ต้องดูภาพในคลิป)")
    progress(5, "ดึงภาพจากคลิปต้นฉบับ")
    frames = _frames(videos, work)
    if not frames:
        raise RuntimeError("ดึงภาพจากคลิปไม่ได้")
    by_code = {f["code"]: f for f in frames}
    sheets = _sheets(frames)
    res: dict[int, dict] = {}
    used: set[str] = set()
    idx = [i for i, t in enumerate(lines) if (t or "").strip()]
    for g in range(0, len(idx), per_call):
        grp = idx[g:g + per_call]
        progress(10 + 85 * g / max(1, len(idx)), f"AI หาช่วงที่ตรงกับบท ({g + 1}-{g + len(grp)}/{len(idx)})")
        text = "\n".join(f"{k + 1}. {lines[i][:200]}" for k, i in enumerate(grp))
        note = f"\nAlready used frames (do not reuse): {', '.join(sorted(used))[:1500]}" if used else ""
        try:
            data = P._parse_json(P._ask_gemini(MATCH_PROMPT.format(topic=topic[:300] or "-", lines=text) + note, sheets))
        except Exception as e:
            print("AI หาช่วงในคลิปไม่สำเร็จ:", str(e)[:300])
            if not res:
                raise
            break
        for m in data.get("matches") or []:
            try:
                k, code, sc = int(m.get("line")) - 1, str(m.get("frame") or "").strip().upper(), float(m.get("score") or 0)
            except (TypeError, ValueError):
                continue
            if 0 <= k < len(grp) and code in by_code and code not in used and sc >= MIN_SCORE:
                f = by_code[code]
                res[grp[k]] = {"video": f["video"], "t": f["t"], "score": sc, "code": code}
                used.add(code)
    progress(100, f"เจอช่วงที่ตรง {len(res)}/{len(idx)} ประโยค")
    return res


def cut(video: Path, t: float, length: float, out: Path) -> Path:
    """ตัดคลิปรอบจุดที่ AI เลือก (เริ่มก่อน 1 วิ) ไม่มีเสียง + ภาพตัวอย่าง .png"""
    dur = P.probe(video)["duration"]
    length = max(2.0, min(length, 8.0, dur))
    s = max(0.0, min(t - 1.0, dur - length))
    P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.2f}", "-i", str(video), "-t", f"{length:.2f}", "-an",
           "-vf", "scale='min(1280,iw)':-2,fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           str(out)])
    P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{min(1.0, length / 2):.2f}", "-i", str(out), "-frames:v", "1",
           "-vf", "scale=640:-2", str(out.with_suffix(".png"))])
    return out


# ---------------- 🤖 ให้ AI หาคลิปจาก YouTube เอง ----------------
QUERY_PROMPT = """A Thai creator needs real source footage (movie/trailer/game/documentary clips) for a video.
Write {n} different YouTube search queries (mostly English, the words people use in video titles) that would find videos
SHOWING the things in this script: the exact characters, scenes, events or places (e.g. "Hulk vs Doomsday animated fight",
"Bruce Banner gamma transformation scene"). Prefer queries for clip compilations, trailers, official scenes or gameplay.
Reply JSON only: {{"queries": ["...", "..."]}}

Title: {title}
Script:
{script}"""


def _search(query: str, n: int = 6) -> list[dict]:
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{n}:{query}", download=False)
    out = []
    for e in (info or {}).get("entries") or []:
        url = e.get("url") or e.get("webpage_url") or ""
        if url and not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={e.get('id') or url}"
        out.append({"url": url, "title": e.get("title") or "", "duration": float(e.get("duration") or 0)})
    return out


def auto_urls(lines: list[str], title: str = "", provider: str = "gemini", n_videos: int = 4,
              progress=lambda p, m: None) -> list[str]:
    """ให้ AI คิดคำค้น → ค้น YouTube → เลือกคลิปยาว 1-15 นาที ไม่ซ้ำกัน (ไม่เอา Shorts/ไลฟ์/คลิปยาวเป็นชั่วโมง)"""
    script = "\n".join(x[:160] for x in lines if x)[:3500]
    queries: list[str] = []
    try:
        progress(2, "AI คิดคำค้นหาคลิป")
        data = P._parse_json(P.ask_ai(provider, QUERY_PROMPT.format(n=3, title=title or "-", script=script)))
        queries = [str(q).strip()[:100] for q in data.get("queries") or [] if str(q).strip()][:3]
    except Exception as e:
        print("AI คิดคำค้นไม่ได้ ใช้ชื่อเรื่องแทน:", str(e)[:200])
    if not queries and title:
        queries = [title]
    if not queries:
        raise RuntimeError("ไม่มีข้อมูลพอให้ค้นหาคลิป — ใส่ชื่อเรื่อง หรือวางลิงก์เอง")
    picked: list[str] = []
    per = max(1, -(-n_videos // len(queries)))  # ปัดขึ้น
    for k, q in enumerate(queries):
        progress(5 + 20 * k / len(queries), f"ค้น YouTube: {q}")
        try:
            res = _search(q)
        except Exception as e:
            print("ค้น YouTube ไม่ได้:", str(e)[:200])
            continue
        good = [r for r in res if 45 <= r["duration"] <= 900 and r["url"] not in picked
                and "/shorts/" not in r["url"]]
        picked += [r["url"] for r in good[:per]]
    if not picked:
        raise RuntimeError("ค้น YouTube ไม่เจอคลิปที่เหมาะ — ลองวางลิงก์เอง")
    return picked[:n_videos]
