"""👀 ตรวจคลิปก่อนอัป — หาจุดที่น่าจะทำให้คนเลื่อนหนี แล้วเสนอวิธีแก้ (กดแก้ให้ได้)

เช็กเฉพาะสิ่งที่วัดได้จริง:
- ภาพไม่ตรงบท (🧠 การ์ดจอเทียบภาพกับคำบรรยายฉาก)  - ฉากภาพนิ่งยืด
- ช่วงเงียบ / เปิดคลิปเงียบ                          - 3 วิแรก (ฉากเปิดยาวไป / ไม่มีคำถาม-ตัวเลข)
- ความดังรวม / เพลงกลบเสียงพากย์                     - ความยาวคลิป
เกณฑ์ปรับตามสถิติช่องจริง (ytstats.rules) ถ้าเชื่อม YouTube แล้ว"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pipeline as P

HOOK_RE = re.compile(r"\?|？|ไหม|มั้ย|ทำไม|อะไร|ใคร|ยังไง|อย่างไร|เท่าไหร่|เท่าไร|หรือเปล่า|รึเปล่า|เชื่อไหม|รู้ไหม|"
                     r"\d|ความลับ|ไม่มีใครรู้|ไม่เคยรู้|จริงๆ แล้ว|จริงๆแล้ว|ที่สุด|ครั้งแรก")
SEV = {3: "🔴", 2: "🟠", 1: "🟡"}


def _run(cmd: list[str]) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
    return (r.stderr or "") + (r.stdout or "")


def loudness(path: Path) -> float | None:
    """ความดังรวม (LUFS)"""
    out = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "ebur128", "-f", "null", "-"])
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", out)
    return float(m[-1]) if m else None


def silences(path: Path, db: float = -38, mind: float = 0.9) -> list[tuple[float, float]]:
    out = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn",
                "-af", f"silencedetect=noise={db}dB:d={mind}", "-f", "null", "-"])
    st = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", out)]
    en = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", out)]
    return [(max(0.0, a), b) for a, b in zip(st, en)]


def timeline(plan: dict, total: float) -> list[tuple[float, float]]:
    """(เริ่ม, ยาว) ของแต่ละฉากในคลิปจริง (บวกเวลาภาพปกต้นคลิป)"""
    sc = plan.get("scenes") or []
    t0 = float(plan.get("t0") or 0)
    starts = [t0 + float(s.get("t") or 0) for s in sc]
    out = []
    for k, a in enumerate(starts):
        b = starts[k + 1] if k + 1 < len(starts) else total
        out.append((a, max(0.0, b - a)))
    return out


def _fmt(t: float) -> str:
    t = max(0, int(round(t)))
    return f"{t // 60}:{t % 60:02d}"


def _frame(scene_dir: Path, name: str, work: Path) -> Path | None:
    """ภาพตัวแทนของฉาก (วิดีโอ → ภาพตัวอย่าง/ดึงเฟรมกลาง)"""
    p = scene_dir / name
    if not p.exists():
        return None
    if not name.lower().endswith(".mp4"):
        return p
    png = scene_dir / (name[:-4] + ".png")
    if png.exists():
        return png
    work.mkdir(parents=True, exist_ok=True)
    out = work / (name[:-4] + ".jpg")
    try:
        dur = float(P.probe(p).get("duration") or 2)
        P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{dur / 2:.2f}", "-i", str(p),
               "-frames:v", "1", "-vf", "scale=448:-2", str(out)])
        return out if out.exists() else None
    except Exception:
        return None


def _desc(s: dict) -> str:
    return (s.get("search") or s.get("image") or "").strip()


def check_images(plan: dict, scene_dir: Path, work: Path, emb=None) -> list[dict]:
    """🧠 ภาพไม่ตรงบท: คะแนน CLIP ภาพ↔คำบรรยายฉาก ต่ำผิดปกติ + มีภาพตัวเลือกที่ตรงกว่า → เสนอสลับ"""
    import numpy as np
    if emb is None:
        import smart as SM
        if not SM.ready():
            return []
        emb = (SM.text_emb, SM.image_emb)
    te, ie = emb
    sc = plan.get("scenes") or []
    idx = [k for k, s in enumerate(sc) if s.get("img") and _desc(s)]
    if not idx:
        return []
    T = te([_desc(sc[k]) for k in idx])
    # ภาพปัจจุบัน + ตัวเลือกอื่นของแต่ละฉาก
    names, owner = [], []
    used = {s.get("img") for s in sc}
    for j, k in enumerate(idx):
        opts = [sc[k]["img"]] + [o for o in (sc[k].get("options") or []) if o not in used][:6]  # ไม่สลับไปซ้ำภาพฉากอื่น
        for o in opts:
            f = _frame(scene_dir, o, work)
            if f is not None:
                names.append((o, f))
                owner.append(j)
    if not names:
        return []
    E = ie([f for _, f in names])
    owner = np.array(owner)
    cur = {}
    best = {}
    for r, (o, _) in enumerate(names):
        j = owner[r]
        s = float(E[r] @ T[j])
        if o == sc[idx[j]]["img"]:
            cur[j] = s
        if j not in best or s > best[j][1]:
            best[j] = (o, s)
    if not cur:
        return []
    vals = np.array(list(cur.values()))
    med, mad = float(np.median(vals)), float(np.median(np.abs(vals - np.median(vals)))) + 1e-3
    out = []
    for j, s in cur.items():
        k = idx[j]
        x = sc[k]
        if x.get("ref_direct") and not x.get("footage"):
            continue  # รูปของบอสเอง ไม่ยุ่ง
        low = s < 0.2 or (s - med) / mad < -2.2
        b, bs = best.get(j, (None, s))
        if not low:
            continue
        better = b and b != x["img"] and bs - s >= 0.025
        out.append({"kind": "img", "sev": 2 if better else 1, "scene": k,
                    "msg": "ภาพอาจไม่ตรงกับที่พูด" + (" — มีภาพตัวเลือกที่ตรงกว่า" if better else
                                                     " — ลองเปลี่ยนภาพ/แทรกวิดีโอในหน้าแก้บท"),
                    "score": round(s, 3),
                    "fix": {"type": "swap_img", "img": b, "label": "สลับเป็นภาพที่ตรงกว่า"} if better else None})
    return out


CONJ = re.compile(r"(?<!แม้)(?<!ตั้ง)(?<!เพียง)(?<!แล้ว)(?<!ยาก)(?<!เลิก)(?<!เสร็จ)(?<!ไม่)(?<!หรือ)"
                  r"(?=แล้ว|จนกระทั่ง|จน|แต่|เพราะ|และ|ก่อนที่|หลังจาก|ทำให้|ซึ่ง|จึง|ตั้งแต่|ทั้งที่|ถึงแม้|เมื่อ)")


def _split_text(t: str) -> tuple[str, str] | None:
    """แบ่งบทฉากยาวเป็น 2 ท่อน ไม่ผ่ากลางคำ: ช่องว่าง → คำเชื่อม (แล้ว/จน/แต่/เพราะ…) → ตัวตัดคำ pythainlp
    ตำแหน่งต้องอยู่ช่วง 25-75% ของบท · หาไม่ได้ → None (ไม่เสนอแบ่ง)"""
    t = t.strip()
    n = len(t)
    ok = lambda i: 0.25 * n <= i <= 0.75 * n
    cands = [m.start() for m in re.finditer(r"\s+", t) if ok(m.start())]
    if not cands:
        cands = [m.start() for m in CONJ.finditer(t) if ok(m.start())]
    if not cands:
        try:
            from pythainlp.tokenize import word_tokenize
            pos, cands = 0, []
            for w in word_tokenize(t, engine="newmm"):
                pos += len(w)
                if ok(pos):
                    cands.append(pos)
        except Exception:
            return None
    if not cands:
        return None
    c = min(cands, key=lambda i: abs(i - n / 2))
    a, b = t[:c].strip(), t[c:].strip()
    if min(len(a), len(b)) < 8:
        return None
    return a, b


def hook_options(plan: dict, n: int = 3) -> list[str]:
    """✨ เขียนประโยคเปิดใหม่ 3 แบบ (Gemini) — ไม่มีคีย์ → []"""
    if not os.environ.get("GEMINI_API_KEY"):
        return []
    sc = plan.get("scenes") or []
    story = " ".join(s.get("narration", "") for s in sc[:5])[:900]
    prompt = f"""บทคลิปสั้นภาษาไทยเรื่อง "{plan.get('title', '')}" เนื้อเรื่องช่วงต้น: {story}
ประโยคเปิด (ฉากแรก) ตอนนี้: "{sc[0].get('narration', '') if sc else ''}"
เขียนประโยคเปิดใหม่ {n} แบบ ให้คนหยุดเลื่อนใน 3 วินาทีแรก — ตั้งคำถามที่อยากรู้คำตอบ หรือข้อเท็จจริงน่าทึ่ง (มีตัวเลขถ้ามีในเนื้อเรื่อง)
- ยาวไม่เกินประโยคเดิมมาก (ไม่เกิน {max(40, len(sc[0].get('narration', '')) + 10) if sc else 60} ตัวอักษร) ภาษาพูดเป็นกันเอง ไม่โอเวอร์ ไม่ใช้ ! ไม่มีอีโมจิ
- ห้ามแต่งข้อเท็จจริงที่ไม่มีในเนื้อเรื่อง และต้องต่อกับฉากถัดไปได้ลื่น
ตอบ JSON อย่างเดียว: {{"hooks": ["...", "...", "..."]}}"""
    try:
        r = P._parse_json(P.ask_ai("gemini", prompt))
        return [str(h).strip()[:160] for h in (r.get("hooks") or []) if str(h).strip()][:n]
    except Exception as e:
        print("เขียนประโยคเปิดใหม่ไม่ได้:", str(e)[-200:])
        return []


def run(plan: dict, video: Path, scene_dir: Path, work: Path, render_opts: dict | None = None,
        nomusic: Path | None = None, rules: dict | None = None, emb=None, hooks=hook_options,
        progress=lambda p, m: None) -> dict:
    """คืน {"score", "issues":[{id, kind, sev, scene, t, msg, fix}], "notes":[...]}"""
    r = render_opts or {}
    rules = rules or {}
    notes = []
    progress(5, "วัดความยาว/เสียง")
    total = float(P.probe(video).get("duration") or 0)
    sc = plan.get("scenes") or []
    tl = timeline(plan, total) if sc else []
    vertical = str(r.get("layout", "vertical")).startswith("vertical")
    issues: list[dict] = []
    tag = " (จากสถิติช่อง)"

    # ── ภาพไม่ตรงบท ──
    if sc:
        progress(15, "🧠 การ์ดจอเทียบภาพกับบท")
        try:
            issues += check_images(plan, scene_dir, work / "frames", emb)
        except Exception as e:
            print("เทียบภาพกับบทไม่ได้:", str(e)[-300:])
        if emb is None:
            import smart as SM
            if not SM.ready():
                notes.append("ยังไม่ได้ติดตั้ง 🧠 สมองการ์ดจอ — ข้ามการเช็กภาพตรงบท")

    # ── ฉากภาพนิ่งยืด ──
    lim = float(rules.get("scene_max") or (5.5 if vertical else 8.0))
    for k, (a, dd) in enumerate(tl):
        x = sc[k]
        if dd <= lim or str(x.get("img", "")).lower().endswith(".mp4"):
            continue
        used = {s.get("img") for s in sc}
        alt = [o for o in (x.get("options") or []) if o not in used]
        sp = _split_text(x.get("narration", ""))
        fix = {"type": "split", "img": alt[0], "label": "แบ่งเป็น 2 ฉาก (ใช้อีกภาพครึ่งหลัง)"} if alt and sp else None
        issues.append({"kind": "long", "sev": 2 if dd > lim * 1.4 else 1, "scene": k,
                       "msg": f"ภาพนิ่งค้าง {dd:.1f} วิ (เกิน {lim:g} วิ{tag if rules.get('scene_max') else ''}) — คนดูมักเลื่อนหนีตรงนี้"
                              + ("" if fix else " · แทรกวิดีโอ/เพิ่มภาพในหน้าแก้บท"), "fix": fix})

    # ── 3 วิแรก ──
    if sc and tl:
        first = sc[0].get("narration", "")
        if tl[0][1] > (4.5 if vertical else 7):
            issues.append({"kind": "hook", "sev": 2, "scene": 0,
                           "msg": f"ฉากเปิดยาว {tl[0][1]:.1f} วิ — 3 วิแรกควรเปลี่ยนภาพ/เข้าเรื่องเร็วกว่านี้", "fix": None})
        want = rules.get("hook")  # "question" / "number" จากสถิติช่อง
        weak = not HOOK_RE.search(first)
        if want == "question" and not re.search(r"\?|ไหม|มั้ย|ทำไม|อะไร|ใคร|ยังไง|เท่าไ", first):
            weak = True
        if weak:
            progress(35, "✨ คิดประโยคเปิดใหม่")
            opts = hooks(plan) if hooks else []
            why = "ช่องบอสคลิปที่เปิดด้วยคำถามคนดูอยู่นานกว่า" if want == "question" else "ไม่มีคำถาม/ตัวเลข/เรื่องน่าทึ่ง"
            issues.append({"kind": "hook", "sev": 2, "scene": 0,
                           "msg": f"ประโยคเปิดยังไม่ดึง ({why}) — คนตัดสินใจเลื่อนหนีใน 3 วิแรก",
                           "fix": {"type": "hook", "choices": opts, "label": "ใช้ประโยคนี้"} if opts else None})

    # ── ช่วงเงียบ ──
    progress(50, "หาช่วงเงียบ")
    try:
        t0 = float(plan.get("t0") or 0)
        for a, b in silences(video):
            if b > total - 1.2:
                continue  # ท้ายคลิป
            k = next((i for i, (s0, d0) in enumerate(tl) if s0 <= a < s0 + d0), None)
            if a <= t0 + 0.3:
                issues.append({"kind": "silence", "sev": 2, "scene": 0,
                               "msg": f"เปิดคลิปเงียบ {b - a:.1f} วิ — ควรมีเสียงตั้งแต่วินาทีแรก", "fix": None})
                continue
            pause = k is not None and float(sc[k].get("pause") or 0) > 0
            issues.append({"kind": "silence", "sev": 1 if b - a < 1.5 else 2, "scene": k, "t": a,
                           "msg": f"เงียบ {b - a:.1f} วิ ที่ {_fmt(a)}",
                           "fix": {"type": "pause0", "label": "ตัดช่วงหยุดของฉากนี้"} if pause else None})
    except Exception as e:
        print("หาช่วงเงียบไม่ได้:", str(e)[-200:])

    # ── เสียง ──
    progress(65, "วัดความดังเสียง")
    try:
        L = loudness(video)
        if L is not None:
            if L < -20:
                issues.append({"kind": "audio", "sev": 2, "scene": None, "msg": f"เสียงรวมเบา ({L:.0f} LUFS) — มือถือเปิดแล้วได้ยินไม่ชัด", "fix": None})
            elif L > -9:
                issues.append({"kind": "audio", "sev": 1, "scene": None, "msg": f"เสียงรวมดังเกิน ({L:.0f} LUFS) อาจแตก", "fix": None})
        if nomusic and nomusic.exists() and r.get("music"):
            Ln = loudness(nomusic)
            if L is not None and Ln is not None and L - Ln > 1.8:
                issues.append({"kind": "audio", "sev": 2, "scene": None,
                               "msg": f"เพลงดังจนอาจกลบเสียงพากย์ (เพลงเพิ่มความดัง +{L - Ln:.1f} dB) — ลดความดังเพลงในกล่อง 🎵 ด้านบน",
                               "fix": {"type": "music", "vol": max(0.08, round(float(r.get('music_volume') or 0.25) * 0.6, 2)),
                                       "label": "ลดเพลงลง 40%"}})
    except Exception as e:
        print("วัดเสียงไม่ได้:", str(e)[-200:])

    # ── ความยาว ──
    lo, hi = rules.get("len_best") or ([0, 60] if vertical else [0, 0])
    if vertical and hi and total > hi + 5:
        issues.append({"kind": "length", "sev": 1, "scene": None,
                       "msg": f"คลิปยาว {total:.0f} วิ — " + (f"คลิปช่องบอสที่คนดูจบเยอะยาวประมาณ {lo:.0f}-{hi:.0f} วิ{tag}"
                                                          if rules.get("len_best") else "Shorts ที่เกิน 60 วิ คนดูจบน้อยลง")
                              + " · ลองตัดฉากที่ไม่จำเป็น", "fix": None})

    # ── สรุป ──
    for n_, x in enumerate(sorted(issues, key=lambda x: (-x["sev"], x["scene"] if x["scene"] is not None else 999))):
        x["id"] = n_
        if x.get("t") is None:
            x["t"] = round(tl[x["scene"]][0], 1) if x.get("scene") is not None and x["scene"] < len(tl) else None
        x["at"] = _fmt(x["t"]) if x.get("t") is not None else ""
        x["icon"] = SEV[x["sev"]]
    issues.sort(key=lambda x: x["id"])
    score = max(0, 100 - sum({3: 15, 2: 9, 1: 4}[x["sev"]] for x in issues))
    progress(100, "ตรวจเสร็จ")
    return {"score": score, "issues": issues, "notes": notes, "duration": round(total, 1), "rules": bool(rules)}


def apply_fix(plan: dict, rv: dict, iid: int, choice: int = 0) -> str:
    """แก้ตามที่เสนอ → แก้ plan ในที่ · คืนข้อความ (เรนเดอร์ใหม่จะทำเฉพาะฉากที่เปลี่ยน)"""
    x = next((i for i in rv.get("issues", []) if i.get("id") == iid), None)
    if not x or not x.get("fix") or x.get("done"):
        raise ValueError("ไม่มีวิธีแก้อัตโนมัติสำหรับข้อนี้ (หรือแก้ไปแล้ว)")
    f, k = x["fix"], x.get("scene")
    sc = plan["scenes"]
    if f["type"] == "swap_img":
        s = sc[k]
        opts = [o for o in (s.get("options") or []) if o != f["img"]]
        s.update(img=f["img"], options=[f["img"]] + opts, img_locked=True)
        msg = f"ฉาก {k + 1}: เปลี่ยนภาพแล้ว"
    elif f["type"] == "split":
        s = sc[k]
        a, b = _split_text(s.get("narration", "")) or (None, None)
        if not a:
            raise ValueError("แบ่งบทฉากนี้ไม่ได้")
        s2 = {kk: vv for kk, vv in s.items() if kk not in ("t", "headline", "graphic", "badge", "quote", "fx", "fx_user")}
        s["narration"] = a
        s2.update(narration=b, img=f["img"], options=[f["img"]] + [o for o in (s.get("options") or []) if o != f["img"]],
                  img_locked=True)
        sc.insert(k + 1, s2)
        for y in rv.get("issues", []):  # ฉากหลังจากนี้เลื่อนไป 1
            if y is not x and y.get("scene") is not None and y["scene"] > k:
                y["scene"] += 1
        msg = f"ฉาก {k + 1}: แบ่งเป็น 2 ฉากแล้ว"
    elif f["type"] == "hook":
        ch = f.get("choices") or []
        if not (0 <= choice < len(ch)):
            raise ValueError("เลือกประโยคไม่ถูก")
        sc[0]["narration"] = ch[choice]
        msg = "เปลี่ยนประโยคเปิดแล้ว"
    elif f["type"] == "pause0":
        sc[k]["pause"] = 0
        msg = f"ฉาก {k + 1}: ตัดช่วงหยุดแล้ว"
    elif f["type"] == "music":
        msg = "music"
    else:
        raise ValueError("ไม่รู้จักวิธีแก้นี้")
    x["done"] = True
    rv["dirty"] = rv.get("dirty") or f["type"] != "music"
    return msg
