"""✨ หาเพลงประกอบให้อัตโนมัติ — ดูอารมณ์ของคลิป → ค้นเพลงที่ใช้ได้ฟรี (Openverse: Jamendo/Freesound/ccMixter/Wikimedia)
ไม่ต้องมีคีย์ · เลือกเฉพาะสัญญาอนุญาตที่ใช้ในคลิปที่มีรายได้ได้ (CC0 / Public Domain / CC BY) · เก็บเครดิตไว้ใส่คำอธิบายคลิป
หมายเหตุ: เพลง CC บางเพลงผู้แต่งเอาไปลง Content ID ด้วย → ยังมีโอกาสโดนเคลมได้ (น้อย) — โปรแกรมเลือก CC0 ก่อนเสมอ"""
from __future__ import annotations

import json
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

import pipeline as P

UA = {"User-Agent": "sarupclip/1.0 (video summarizer; music search)"}
API = "https://api.openverse.org/v1/audio/?"
OK_LICENSES = ("cc0", "pdm", "by")  # ใช้ได้แม้ช่องเปิดรายได้
NC_LICENSES = ("by-sa", "by-nc", "by-nc-sa")  # 🆓 ช่องยังไม่เปิดรายได้: ห้ามใช้เชิงพาณิชย์ก็ใช้ได้ (ไม่เอา ND = ห้ามดัดแปลง)

# อารมณ์ → คำค้นภาษาอังกฤษ (ใช้เมื่อไม่มี Gemini)
MOODS = [
    (r"เสียชีวิต|จากไป|เศร้า|อาลัย|สูญเสีย|ร้องไห้|คิดถึง|โศก", ["sad piano", "emotional ambient", "melancholy strings"]),
    (r"ผี|หลอน|สยอง|ลึกลับ|ปริศนา|พญานาค|คำสาป|ตำนาน|ไสยศาสตร์|ฆาตกรรม|หายตัว", ["mystery ambient", "dark cinematic", "suspense"]),
    (r"สงคราม|ต่อสู้|ปะทะ|ศึก|vs|VS|ฮีโร่|ทรราช|กองทัพ|ระเบิด", ["epic cinematic", "action trailer", "battle drums"]),
    (r"ฟุตบอล|กีฬา|แชมป์|นักเตะ|ประตู|ชนะ|ทีม", ["energetic sport", "upbeat rock", "motivational"]),
    (r"น่ารัก|ลูก|ตุ๊กตา|สัตว์|ลิง|แมว|หมา|อบอุ่น", ["warm acoustic", "gentle piano", "cute ukulele"]),
    (r"วิทยาศาสตร์|อวกาศ|เทคโนโลยี|AI|หุ่นยนต์|อนาคต|ดาว", ["space ambient", "electronic documentary", "technology"]),
    (r"ประวัติศาสตร์|โบราณ|ปี \d{3,4}|สมัย|กษัตริย์|อาณาจักร", ["documentary orchestral", "historical cinematic", "ancient ambient"]),
    (r"ตลก|ฮา|แปลก|เพี้ยน|งง", ["quirky comedy", "playful pizzicato", "funny"]),
]
DEFAULT_Q = ["documentary background", "cinematic ambient", "calm piano"]

MOOD_PROMPT = """You pick background music for a Thai narrated video (YouTube/Facebook, documentary storytelling).
Title: {title}
Summary: {summary}
Give 3 short English search queries (2-3 words each) for instrumental background music that fits the mood,
from most to least fitting. Examples: "sad piano", "mystery ambient", "epic cinematic", "upbeat acoustic".
Reply JSON only: {{"mood": "one Thai word describing the mood", "queries": ["...", "...", "..."]}}"""


def mood_queries(title: str, summary: str = "") -> tuple[str, list[str]]:
    """อารมณ์ของคลิป → คำค้นเพลง 3 แบบ (Gemini ถ้ามี ไม่งั้นเดาจากคำในชื่อเรื่อง/สรุป)"""
    text = f"{title} {summary}"
    try:
        import os
        if (os.environ.get("GEMINI_API_KEY") or "").strip():
            with P.gemini_quick():
                d = P._parse_json(P._ask_gemini(MOOD_PROMPT.format(title=title[:200], summary=summary[:600]),
                                                lite_first=True))
            qs = [str(q).strip()[:40] for q in d.get("queries") or [] if str(q).strip()]
            if qs:
                return str(d.get("mood") or "")[:20], qs[:3]
    except Exception as e:
        print("ให้ AI ดูอารมณ์เพลงไม่ได้ (ใช้คำจากชื่อเรื่องแทน):", str(e)[:120])
    for pat, qs in MOODS:
        if re.search(pat, text):
            return "", qs
    return "", DEFAULT_Q


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return json.loads(r.read())


def search(query: str, n: int = 6, nc: bool = False) -> list[dict]:
    """ค้นเพลงบรรเลงฟรีใน Openverse → [{title, creator, license, url, link, duration}] (ยาว ≥ 45 วิ)
    nc=True: รวมเพลง "ห้ามใช้เชิงพาณิชย์" (ช่องที่ยังไม่เปิดรายได้)"""
    lics = OK_LICENSES + (NC_LICENSES if nc else ())
    params = {"q": query, "license": ",".join(lics), "category": "music", "page_size": max(10, n * 3),
              "mature": "false"}
    res = _get_json(API + urllib.parse.urlencode(params)).get("results") or []
    out = []
    for r in res:
        dur = (r.get("duration") or 0) / 1000
        lic = str(r.get("license") or "").lower()
        if not r.get("url") or lic not in lics or (dur and dur < 45):
            continue
        out.append({"title": str(r.get("title") or "untitled")[:80], "creator": str(r.get("creator") or "")[:60],
                    "license": lic, "license_version": r.get("license_version") or "", "url": r["url"],
                    "link": r.get("foreign_landing_url") or "", "duration": round(dur), "source": r.get("source") or ""})
    out.sort(key=lambda t: lics.index(t["license"]))  # CC0/PD ก่อน (ไม่ต้องให้เครดิต) → BY → NC
    return out[:n]


def credit_line(t: dict) -> str:
    if t["license"] in ("cc0", "pdm"):
        return f'🎵 "{t["title"]}" โดย {t["creator"] or "ไม่ระบุ"} (สาธารณสมบัติ / CC0)'
    return (f'🎵 "{t["title"]}" โดย {t["creator"] or "ไม่ระบุ"} · CC {t["license"].upper()} {t["license_version"]}'.strip()
            + (f" · {t['link']}" if t.get("link") else ""))


def _safe(s: str) -> str:
    s = re.sub(r"[^\w฀-๿ .\-]+", " ", s)
    return re.sub(r"\s+", " ", s).strip(" .-")[:40] or "track"


def skipped(music_dir: Path, add: str = "") -> list[str]:
    """รายชื่อเพลง ✨ ที่บอสลบทิ้ง (เก็บนอกโฟลเดอร์เพลง จะได้ไม่โผล่ในรายการ)"""
    f = Path(music_dir).parent / "music_skip.json"
    try:
        got = [str(x) for x in json.loads(f.read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError):
        got = []
    if add and add not in got:
        got = (got + [add])[-500:]
        f.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
    return got


def download(t: dict, dest: Path, max_sec: int = 420) -> Path | None:
    """โหลดเพลง → แปลงเป็น mp3 (ตัดไม่เกิน 7 นาที) + ไฟล์เครดิต .credit.json คืน path หรือ None ถ้าเสีย"""
    dest.mkdir(parents=True, exist_ok=True)
    name = f"✨ {_safe(t['title'])}" + (f" - {_safe(t['creator'])[:20]}" if t.get("creator") else "") + ".mp3"
    out = dest / name
    if out.exists():
        return out
    if name in skipped(dest):  # 🗑 เพลงที่บอสลบทิ้งแล้ว ไม่หยิบกลับมาอีก
        return None
    raw = dest / f".dl_{abs(hash(t['url'])) % 10**8}"
    try:
        req = urllib.request.Request(t["url"], headers=UA)
        with urllib.request.urlopen(req, timeout=40) as r, open(raw, "wb") as f:
            got = 0
            while chunk := r.read(1 << 16):
                got += len(chunk)
                if got > 40 * 1024 * 1024:
                    raise RuntimeError("ไฟล์ใหญ่เกิน")
                f.write(chunk)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-vn", "-t", str(max_sec),
                        "-c:a", "libmp3lame", "-b:a", "192k", str(out)], check=True, timeout=120)
        out.with_name(out.name + ".credit.json").write_text(
            json.dumps({**t, "credit": credit_line(t)}, ensure_ascii=False), encoding="utf-8")
        return out
    except Exception as e:
        print("โหลดเพลงไม่ได้:", t.get("title"), str(e)[:120])
        out.unlink(missing_ok=True)
        return None
    finally:
        raw.unlink(missing_ok=True)


def find_music(title: str, summary: str, dest: Path, n: int = 4, progress=None, nc: bool = False) -> dict:
    """✨ หาเพลงให้คลิป: คิดอารมณ์ → ค้น → โหลดมาให้กดฟัง n เพลง (ไม่ซ้ำกัน)
    คืน {"mood", "queries", "tracks": [{name, title, creator, license, credit, duration, link}]}"""
    say = progress or (lambda m: None)
    say("กำลังดูอารมณ์ของคลิป")
    mood, queries = mood_queries(title, summary)
    found, seen, err = [], set(), None
    for q in queries:
        say(f"ค้นเพลง: {q}")
        try:
            for t in search(q, n, nc):
                # เพลงเดียวกันคนละเวอร์ชัน ("… - Edit", "(Short)", "Remix") ของคนเดียวกัน = ซ้ำ → เอาอันเดียว
                base = re.sub(r"\s*[-–(\[].*$", "", str(t.get("title") or "")).strip().lower()
                key = f"{base}|{str(t.get('creator') or '').strip().lower()}"
                if t["url"] not in seen and key not in seen:
                    seen.update((t["url"], key))
                    t["query"] = q
                    found.append(t)
        except Exception as e:
            err = P.error_text(e) if hasattr(P, "error_text") else str(e)
            print("ค้นเพลงไม่ได้:", q, str(e)[:120])
        if len(found) >= n * 2:
            break
    # สลับให้ได้เพลงจากหลายคำค้น (คำค้นแรกตรงอารมณ์ที่สุด ได้ก่อน)
    by_q: dict[str, list[dict]] = {}
    for t in found:
        by_q.setdefault(t["query"], []).append(t)
    order = []
    while any(by_q.values()) and len(order) < n * 2:
        for q in queries:
            if by_q.get(q):
                order.append(by_q[q].pop(0))
    tracks = []
    for t in order:
        if len(tracks) >= n:
            break
        say(f"โหลดเพลง {len(tracks) + 1}/{n}: {t['title'][:30]}")
        f = download(t, dest)
        if f:
            tracks.append({"name": f.name, "title": t["title"], "creator": t["creator"], "license": t["license"],
                           "credit": credit_line(t), "duration": t["duration"], "link": t["link"], "query": t["query"]})
    if not tracks and err:
        raise RuntimeError(f"ค้นเพลงไม่ได้ ({err})")
    return {"mood": mood, "queries": queries, "tracks": tracks}
