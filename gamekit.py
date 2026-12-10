"""🎮 แพ็กลงคลิปเกม: ภาพเฟรมคมๆ ไว้ทำปก + ไอเดียข้อความปก + ชื่อ/คำอธิบาย/แท็ก/บทในคลิป YouTube
+ เลือกช่วงทำ Shorts แนวตั้งจากเกมเดียวกัน"""
from __future__ import annotations

import json
import re
from pathlib import Path

import game as G
import pipeline as P

MULTI = {"DOUBLE KILL", "TRIPLE KILL", "QUADRA KILL", "PENTA KILL", "MANIAC", "SAVAGE", "ACE", "WIPED OUT",
         "SHUTDOWN", "OUTPLAY", "CLUTCH", "LEGENDARY", "KILLING SPREE", "BARON", "LORD", "VICTORY"}


def _score(c: dict) -> float:
    return G.LABEL_SCORE.get(c.get("label") or "", 0) + float(c.get("score") or 0) * 0.1


# ───────── ภาพเฟรมคมๆ จากช็อตเด็ด (ไว้ทำปกเองใน Photoshop) ─────────
def _sharpness(img: Path) -> float:
    try:
        import numpy as np
        from PIL import Image
        a = np.asarray(Image.open(img).convert("L").resize((480, 270)), dtype=float)
        lap = a[1:-1, 1:-1] * 4 - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:]
        return float(lap.var())
    except Exception:
        return 0.0


def sharp_frames(src_of, clips: list[dict], outdir: Path, n: int = 4) -> list[Path]:
    """ช็อตคะแนนสูงสุด n ช็อต → ช็อตละ 1 เฟรมที่คมที่สุดรอบจังหวะเด็ด (ภาพเต็ม ไม่มีตัวหนังสือ)"""
    outdir.mkdir(parents=True, exist_ok=True)
    for f in outdir.glob("frame_*.jpg"):
        f.unlink(missing_ok=True)
    picks = sorted([c for c in clips if not c.get("hook")], key=_score, reverse=True)
    chosen: list[dict] = []
    for c in picks:  # ไม่เอาช็อตที่อยู่ใกล้กันเกินไป (ภาพจะซ้ำ)
        if all(abs(float(c["start"]) - float(x["start"])) > 20 for x in chosen):
            chosen.append(c)
        if len(chosen) >= n:
            break
    out = []
    for k, c in enumerate(chosen, 1):
        a, b = float(c["start"]), float(c["end"])
        m = float(c["mark"]) if c.get("mark") is not None else (a + b) / 2
        tries = []
        for dt in (-0.8, -0.4, 0.0, 0.4, 0.9, 1.5):
            t = min(max(a, m + dt), b - 0.05)
            f = outdir / f"_try_{k}_{dt}.jpg"
            try:
                P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(src_of(c)),
                       "-frames:v", "1", "-q:v", "2", str(f)])
                tries.append((f, _sharpness(f)))
            except Exception:
                continue
        best = None
        if tries:
            sh = [s for _, s in tries]
            z = [(s - min(sh)) / max(1e-6, max(sh) - min(sh)) for s in sh]   # ความคม 0..1
            try:  # 🧠 การ์ดจอ: เฟรมไหน "เด็ด" น่าทำปกกว่า (ไม่ใช่แค่คม)
                import smart as SM
                cs = SM.cover_scores([f for f, _ in tries])
            except Exception:
                cs = None
            if cs:
                cz = [(x - min(cs)) / max(1e-6, max(cs) - min(cs)) for x in cs]
                z = [0.4 * a_ + 0.6 * b_ for a_, b_ in zip(z, cz)]
            best = tries[max(range(len(tries)), key=lambda q: z[q])][0]
            for f, _ in tries:
                if f != best:
                    f.unlink(missing_ok=True)
        if best:
            dst = outdir / f"frame_{k}.jpg"
            best.replace(dst)
            out.append(dst)
    for f in outdir.glob("_try_*.jpg"):
        f.unlink(missing_ok=True)
    return out


# ───────── ข้อความปก + ชื่อ/คำอธิบาย/แท็ก/บท YouTube ─────────
PACK_PROMPT = """คุณเป็นแอดมินช่อง YouTube เกม {game} ภาษาไทย ช่วยทำ "แพ็กลงคลิป" สำหรับคลิปนี้
ข้อมูลคลิป: {title}
{note}
ความยาว: {dur}
ช็อตในคลิป (เวลาในคลิป — เหตุการณ์ — รายละเอียด):
{shots}

ตอบ JSON เท่านั้น:
{{"cover_texts": ["...", "...", "..."],
 "titles": ["...", "...", "..."],
 "description": "...",
 "tags": ["...", "..."],
 "chapters": [{{"t": "0:00", "name": "..."}}]}}

กติกา:
- cover_texts: ข้อความบนปก 3 แบบ แบบละ 2-4 คำ อ่านจบใน 1 วินาที ชวนสงสัย/กวน เช่น "แค่กด R", "1 รุม 2", "ตู้มเดียว 3 ศพ"
  ห้ามซ้ำกับชื่อคลิป ห้ามอีโมจิ ห้ามเดาเหตุการณ์ที่ไม่มีในข้อมูล
- titles: ชื่อคลิป YouTube 3 แบบ ไม่เกิน 70 ตัวอักษร คำค้นหาสำคัญ (ชื่อเกม/ตัวละคร/เหตุการณ์เด็ด) อยู่ต้นชื่อ
  ถ้าเป็นซีรีส์ (มี EP) ให้ขึ้นต้นด้วย "ไต่แรงก์ EP.x |" อีโมจิได้ไม่เกิน 1 ตัว ไม่ใส่แฮชแท็ก
- description: 3-4 บรรทัด บรรทัดแรกสรุปคลิป (มีคำค้นหา) แล้วชวนกดไลก์/ติดตาม/คอมเมนต์ ห้ามใส่แฮชแท็กและบทในนี้
- tags: คำค้นหา 10-15 คำ (ไทย+อังกฤษ) สำหรับช่องแท็กใน YouTube Studio ไม่มี #
- chapters: บทในคลิป 4-8 บท เริ่ม "0:00" เสมอ ห่างกันอย่างน้อย 10 วินาที ใช้เวลาจากรายการช็อต
  ชื่อบทสั้นๆ เช่น "เลือกตัว", "ต้นเกม", "ไฟต์มังกร", "Penta Kill!", "จบเกม" """


def _fmt(t: float) -> str:
    t = int(max(0, t))
    return f"{t // 3600}:{t // 60 % 60:02}:{t % 60:02}" if t >= 3600 else f"{t // 60}:{t % 60:02}"


def _sec(s: str) -> float:
    try:
        parts = [float(x) for x in str(s).strip().split(":")]
    except ValueError:
        return -1
    v = 0.0
    for x in parts:
        v = v * 60 + x
    return v


def timeline(clips: list[dict], durs: list[float]) -> list[dict]:
    """ช็อต → เวลาในคลิปที่ตัดเสร็จ"""
    out, t = [], 0.0
    for c, d in zip(clips, durs):
        out.append({"t": t, "label": c.get("label") or "", "desc": c.get("desc") or "",
                    "hook": bool(c.get("hook"))})
        t += d
    return out


def _chapters_fallback(tl: list[dict], total: float) -> list[dict]:
    names = {"เลือกตัว": "เลือกตัว", "จบเกม": "จบเกม", "ฮุก": "ช็อตเด็ดเปิดคลิป"}
    out = [{"t": 0.0, "name": "เริ่มเกม" if not tl or not tl[0]["hook"] else "ช็อตเด็ดเปิดคลิป"}]
    for x in tl:
        name = names.get(x["desc"]) or (x["label"].title() if x["label"] else "")
        if name and x["t"] - out[-1]["t"] >= 10 and name != out[-1]["name"]:
            out.append({"t": x["t"], "name": name})
    return out[:10]


def pack(plan: dict, opts: dict, clips: list[dict], durs: list[float], provider: str) -> dict:
    """ข้อความปก 3 แบบ + ชื่อ 3 แบบ + คำอธิบาย (มีบทในคลิป) + แท็ก — มี AI ใช้ AI ไม่มีก็ทำแบบพื้นฐาน"""
    gi = G.game_info(opts.get("game"))
    tl = timeline(clips, durs)
    total = sum(durs)
    note = " · ".join(x for x in (
        f"ซีรีส์ไต่แรงก์ EP.{opts['ep']}" if opts.get("series") and opts.get("ep") else
        ("ซีรีส์ไต่แรงก์" if opts.get("series") else ""),
        f"แรงก์ {opts['rank']}" if opts.get("rank") else "", opts.get("note") or "") if x)
    data: dict = {}
    if provider != "none":
        shots = "\n".join(f"{_fmt(x['t'])} — {x['label'] or '-'} — {x['desc'] or ''}" for x in tl)[:5000]
        try:
            data = P._parse_json(P.ask_ai(provider, PACK_PROMPT.format(
                game=gi["name"], title=plan.get("title") or "", note=note, dur=_fmt(total), shots=shots)))
        except Exception as e:
            print("ทำแพ็กลงคลิปด้วย AI ไม่ได้:", e)
    covers = [P.clean_text(str(x))[:24] for x in data.get("cover_texts") or [] if str(x).strip()][:3]
    best = max(clips, key=_score) if clips else {}
    if not covers:
        lb = (best.get("label") or "").title()
        covers = [x for x in (lb, f"{gi['short']} โคตรมันส์", "ดูจบแล้วจะรู้") if x][:3]
    titles = [P.clean_text(str(x))[:90] for x in data.get("titles") or [] if str(x).strip()][:3] or \
        [plan.get("title") or f"ไฮไลต์เกม {gi['short']}"]
    chaps = []
    for c in data.get("chapters") or []:
        t = _sec(c.get("t", ""))
        name = P.clean_text(str(c.get("name") or ""))[:40]
        if t >= 0 and name and t < total and (not chaps or t - chaps[-1]["t"] >= 10):
            chaps.append({"t": t, "name": name})
    if not chaps or chaps[0]["t"] != 0:
        chaps = _chapters_fallback(tl, total)
    if len(chaps) < 3:  # YouTube ทำบทให้ต่อเมื่อมีอย่างน้อย 3 บท
        chaps = []
    desc = P.clean_post(str(data.get("description") or "")) or \
        f"{titles[0]}\nกดไลก์ กดติดตาม แล้วคอมเมนต์บอกกันหน่อยว่าช็อตไหนเด็ดสุด 👇"
    tags = [re.sub(r"^#", "", str(x)).strip()[:40] for x in data.get("tags") or [] if str(x).strip()][:15] or \
        [gi["short"], gi["name"], "ไฮไลต์เกม", "เกมเพลย์"] + (["ไต่แรงก์"] if opts.get("series") else [])
    hashtags = " ".join(gi["tags"].split()[:3])
    full = desc.strip()
    if chaps:
        full += "\n\n📖 บทในคลิป\n" + "\n".join(f"{_fmt(c['t'])} {c['name']}" for c in chaps)
    full += f"\n\n{hashtags}"
    return {"cover_texts": covers, "titles": titles, "description": full, "tags": tags,
            "chapters": chaps, "ai": bool(data)}


# ───────── Shorts แนวตั้งจากเกมเดียวกัน ─────────
def pick_shorts(clips: list[dict], n: int = 3, length: float = 30.0) -> list[dict]:
    """ช็อตเด็ดสุด n ช็อต (ไม่ซ้ำกัน) → ช่วงละ ~length วิ รอบจังหวะเด็ด (เริ่มก่อนนิดหน่อยให้รู้เรื่อง)"""
    cands = sorted([c for c in clips if not c.get("hook") and (c.get("label") or c.get("cues"))],
                   key=_score, reverse=True)
    if not cands:
        cands = sorted([c for c in clips if not c.get("hook")], key=lambda c: float(c["end"]) - float(c["start"]),
                       reverse=True)
    out: list[dict] = []
    for c in cands:
        m = float(c["mark"]) if c.get("mark") is not None else (float(c["start"]) + float(c["end"])) / 2
        a = max(0.0, m - length * 0.6)
        b = a + length
        if any(a < x["end"] and b > x["start"] for x in out):
            continue
        s = {"start": round(a, 2), "end": round(b, 2), "label": c.get("label") or "", "mark": round(m, 2),
             "events": c.get("events") or [], "desc": c.get("desc") or "", "narration": "",
             "plain": bool(c.get("plain"))}
        if c.get("src"):
            s["src"] = c["src"]
        out.append(s)
        if len(out) >= n:
            break
    return out


SHORT_CTA = "ดูเต็มในช่อง"
