"""⚡ คลิปสั้นจังหวะเร็ว (ธ.ค. 2026): ภาพเปลี่ยนทุก 2-4 วิ · เปิดด้วยภาพเด็ด+ประโยคฮุก · ภาพเต็มจอไม่ตัดตัวเอก
ตัวเลขเด้งตอนพูดถึง · ท้ายคลิปวนกลับภาพเปิด — ใช้เฉพาะโหมดบท → Shorts แนวตั้ง"""
from __future__ import annotations

import re
import time
from pathlib import Path

import graphics as G
import pipeline as P

SHOT = 3.0        # ความยาวช็อตเป้าหมาย (วิ)
SHOT_MIN = 1.5
SHOT_MAX = 4.2
HOOK_T = 2.4      # ประโยคฮุกบนจอ (วิ)
LOOK_CAP = 25.0   # เพดานเวลาถาม AI (ครั้งเดียวต่อคลิป)
UP_MAX = 3.2      # ขยายภาพได้ไม่เกินกี่เท่า (เกินนี้ภาพแตก)
CTA = re.compile(r"(ถ้า(?:ใคร)?(?:อยาก|ชอบ)|ฝาก(?:กด)?ติดตาม|กดติดตาม|อย่าลืม|ติดตาม)")

LOOK_PROMPT = """You edit a Thai vertical short video (9:16). Below are its scenes (Thai narration) and its photos (name before each photo).
1) For EVERY photo: "box_2d" = tight box [ymin,xmin,ymax,xmax] in 0-1000 around the KEY PART that must stay visible
   (the faces / the action the story is about - not the whole body or background);
   "info" = true only if it is a map, chart, document, logo or screenshot that is unreadable when cropped.
2) "hook": the ONE photo most likely to stop a scrolling viewer and that shows the core of the story (never a map/chart/text),
   plus "l1" and "l2": two very short Thai lines (each 4-14 characters, together one curiosity-raising phrase or question),
   "photo2" = the second best photo for the same moment (also not a map/chart),
   and "hi" = one word copied exactly from l1 or l2 to highlight. Use only facts in the narration. No emoji, no "Wait What".
3) "names": every foreign or special name/term written in THAI letters in the narration that a word splitter may break
   (people, species, places, brands), copied exactly as written, without spaces.
4) "spare": for each photo marked SPARE, the scene number it illustrates best, or 0 if none.
Reply JSON only: {{"photos": {{"<name>": {{"box_2d": [0,0,1000,1000], "info": false}}}}, "hook": {{"photo": "<name>", "photo2": "<name>", "l1": "", "l2": "", "hi": ""}}, "names": [], "spare": {{"<name>": 0}}}}

Scenes:
{scenes}"""


def _still(scene_dir: Path, nm: str) -> Path | None:
    p = scene_dir / (nm or "")
    if nm and p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and not nm.startswith("anim_"):
        return p
    return None


def is_info(img: Path) -> bool:
    """แผนที่/กราฟ/เอกสาร: สีพื้นเรียบสีเดียวกินพื้นที่มาก → ห้ามครอป"""
    try:
        import numpy as np
        from PIL import Image
        with Image.open(img) as im:
            a = np.asarray(im.convert("RGB").resize((160, 160)), np.int32) // 12
        k = a[..., 0] * 10000 + a[..., 1] * 100 + a[..., 2]
        c = np.unique(k, return_counts=True)[1]
        return float(np.sort(c)[-2:].sum()) / k.size > 0.5
    except Exception:
        return False


def _sig(p: Path) -> str:
    """ลายนิ้วมือของภาพ (ภาพที่ทำให้คมแล้ว นับเป็นภาพเดียวกับต้นฉบับ)"""
    import story as ST
    import upscale as UP
    return ST._file_sig(UP.original(p))


def look(plan: dict, scene_dir: Path, spare: list[str], ai: bool = True) -> dict:
    """ดูภาพทั้งคลิปครั้งเดียว: กรอบตัวเอก · ภาพเปิด+ประโยคฮุก · ชื่อเฉพาะ (ซับไม่ตัดกลางชื่อ) · รูปที่เหลือควรอยู่ฉากไหน
    จำผลไว้ใน plan["look"] (ภาพ/บทไม่เปลี่ยน = ไม่ถามซ้ำ) · ถาม AI ไม่ได้ → ใช้การวิเคราะห์ภาพในเครื่อง"""
    import story as ST
    scenes = plan["scenes"]
    names = list(dict.fromkeys([s["img"] for s in scenes if _still(scene_dir, s.get("img") or "")] + spare))[:20]
    sig = ST._sha("v2", [(n, _sig(scene_dir / n)) for n in names], [s.get("narration") for s in scenes])
    old = plan.get("look") or {}
    if old.get("sig") == sig and (old.get("ai") or not (ai and ST.vision_ready())):
        return old
    sigs = {n: _sig(scene_dir / n) for n in names}
    tsig = ST._sha([s.get("narration") for s in scenes])
    res: dict = {"sig": sig, "sigs": sigs, "tsig": tsig, "imgs": {}, "names": [], "spare": {}, "hook": {}, "ai": False}
    for n in names:
        res["imgs"][n] = {"box": None, "info": is_info(scene_dir / n)}
    # บอสเปลี่ยนแค่บางภาพ → ภาพเดิมใช้ผลเดิม (ฉากอื่นไม่ต้องทำใหม่) · ภาพที่เคยดูแล้วทั้งหมด → ไม่ต้องถาม AI ซ้ำ
    seen = {}
    if old.get("ai"):
        seen = {h: old["imgs"][n] for n, h in (old.get("sigs") or {}).items() if n in (old.get("imgs") or {})}
        seen.update(old.get("seen") or {})
    known = {n: seen[h] for n, h in sigs.items() if h in seen}
    keep = None
    if known and old.get("tsig") == tsig:
        back = {}
        for n, h in sigs.items():
            back.setdefault(h, n)
        now = lambda n: n if n in sigs and sigs[n] == old["sigs"].get(n) else back.get(old["sigs"].get(n) or "-")
        hk = dict(old.get("hook") or {})
        if hk.get("img") and now(hk["img"]):
            hk["img"] = now(hk["img"])
            if hk.get("img2") and not (now(hk["img2"]) and now(hk["img2"]) != hk["img"]):
                hk.pop("img2")
            elif hk.get("img2"):
                hk["img2"] = now(hk["img2"])
            keep = {"hook": hk, "names": old.get("names") or []}
            if len(known) == len(names):
                osp = {old["sigs"].get(n): k for n, k in (old.get("spare") or {}).items()}
                res.update(keep, imgs=known, spare={n: osp[sigs[n]] for n in spare if sigs.get(n) in osp}, ai=True, seen=seen)
                plan["look"] = res
                return res
    if ai and ST.vision_ready() and names:
        t = time.time()
        try:
            parts = []
            for n in names:
                im = ST._thumb_part(scene_dir / n)
                if im:
                    parts += [{"text": f"{'SPARE ' if n in spare else ''}photo {n}:"}, im]
            body = "\n".join(f"{k + 1}. {s.get('narration', '')}" for k, s in enumerate(scenes))
            d = P._parse_json(P.run_cap(LOOK_CAP, P._ask_gemini_core, LOOK_PROMPT.format(scenes=body), parts, True))
            _merge(res, d, names, spare, len(scenes), " ".join(s.get("narration") or "" for s in scenes))
            res["ai"] = True
            res["imgs"].update(known)
            if keep:
                res.update(keep)
        except Exception as e:
            print("⚡ AI ดูภาพทั้งคลิปไม่ได้ ใช้การวิเคราะห์ในเครื่อง:", (str(e) or type(e).__name__)[-160:])
        print(f"⏱ ⚡ ดูภาพทั้งคลิป {time.time() - t:.1f} วิ ({'AI' if res['ai'] else 'ในเครื่อง'})")
    if not res["hook"].get("img"):
        good = [s for s in scenes if s.get("img") in res["imgs"] and not res["imgs"][s["img"]]["info"]]
        if good:  # ไม่มี AI: ภาพฉากแรกถ้าไม่ใช่แผนที่/กราฟ ไม่งั้นภาพที่คะแนนตรงบทสูงสุด
            best = scenes[0] if scenes[0] in good else max(good, key=lambda s: float((s.get("opt_match") or {}).get(s["img"]) or 0))
            l1, l2 = _two_lines(scenes[0].get("headline") or "")
            res["hook"] = {"img": best["img"], "l1": l1, "l2": l2, "hi": ""}
    if not res["ai"]:
        res["imgs"].update(known)
    if seen:
        res["seen"] = seen
    plan["look"] = res
    return res


def _two_lines(t: str) -> tuple[str, str]:
    """หัวข้อสั้น → 2 บรรทัด ไม่ตัดกลางคำ"""
    t = P.clean_text(t).strip()
    if _vis(t) <= 14 or _vis(t) > 34:
        return (t, "") if _vis(t) <= 14 else ("", "")
    ws = [x for w in P._words(t) for x in ((" " + w).split("\u200b"))]
    best, cut = 1e9, 1
    for k in range(1, len(ws)):
        a, b = "".join(ws[:k]).strip(), "".join(ws[k:])
        cost = abs(_vis(a) - _vis(b.strip())) - (4 if b.startswith(" ") else 0) + (20 if a[-1:].isdigit() else 0)
        if cost < best:
            best, cut = cost, k
    return "".join(ws[:cut]).strip(), "".join(ws[cut:]).strip()


def _vis(t: str) -> int:
    """จำนวนตัวอักษรที่กินที่จริง (ไม่นับสระบน/ล่าง วรรณยุกต์)"""
    return len(re.sub(r"[\u0E31\u0E34-\u0E3A\u0E47-\u0E4E]", "", t))


def _hook_lines(l1: str, l2: str) -> tuple[str, str]:
    """ฮุกยาวเกิน → แบ่งบรรทัดแรกเป็น 2 บรรทัด/ทิ้งบรรทัดที่สอง — ไม่ตัดกลางคำ"""
    if _vis(l1) > 14:
        return _two_lines(l1)
    return l1, (l2 if _vis(l2) <= 18 else "")


def _merge(res: dict, d: dict, names: list[str], spare: list[str], n: int, text: str) -> None:
    for nm, v in (d.get("photos") or {}).items():
        if nm not in res["imgs"] or not isinstance(v, dict):
            continue
        try:
            b = [min(1.0, max(0.0, float(x) / 1000)) for x in v.get("box_2d") or []]
            if len(b) == 4:
                b = [b[1], b[0], b[3], b[2]]  # Gemini ตอบแกนตั้งก่อนเสมอ (ymin,xmin,ymax,xmax) → x0,y0,x1,y1
            if len(b) == 4 and b[2] - b[0] > 0.04 and b[3] - b[1] > 0.04:
                res["imgs"][nm]["box"] = [round(x, 3) for x in b]
        except (TypeError, ValueError):
            pass
        res["imgs"][nm]["info"] = bool(v.get("info"))
    h = d.get("hook") or {}
    if h.get("photo") in res["imgs"] and not res["imgs"][h["photo"]]["info"]:
        l1, l2 = _hook_lines(*(P.clean_text(str(h.get(k) or "")).strip() for k in ("l1", "l2")))
        hi = str(h.get("hi") or "")
        res["hook"] = {"img": h["photo"], "l1": l1, "l2": l2, "hi": hi if hi and (hi in l1 or hi in l2) else ""}
        p2 = h.get("photo2")
        if p2 in res["imgs"] and p2 != h["photo"] and not res["imgs"][p2]["info"]:
            res["hook"]["img2"] = p2
    res["names"] = [x for x in dict.fromkeys(str(x).strip() for x in d.get("names") or [])
                    if 3 <= len(x) <= 24 and " " not in x and re.fullmatch(r"[ก-๙]+", x) and x in text][:40]
    for nm, k in (d.get("spare") or {}).items():
        try:
            if nm in spare and 1 <= int(k) <= n:
                res["spare"][nm] = int(k) - 1
        except (TypeError, ValueError):
            pass


# ───────── ภาพ: ครอปเต็มจอโดยไม่ตัดตัวเอก ─────────
def _trim(im):
    """ตัดแถบดำบน/ล่างของกล้องดักถ่าย/ภาพแคปหนัง (ไม่เกิน 12% ต่อด้าน)"""
    import numpy as np
    a = np.asarray(im.convert("L"), np.float32)
    h = a.shape[0]
    dark = np.median(a, axis=1) < 14
    lim = int(h * 0.12)
    t = 0
    while t < lim and dark[t]:
        t += 1
    b = 0
    while b < lim and dark[h - 1 - b]:
        b += 1
    if (t >= lim or b >= lim) and dark.mean() > 0.4:  # ภาพมืดทั้งภาพ ไม่ใช่แถบดำ
        return im, 0.0, 1.0
    t, b = (t + 3 if t > 3 else 0), (b + 3 if b > 3 else 0)
    return im.crop((0, t, im.width, h - b)), t / h, (h - t - b) / h


RECT: dict = {}  # ไฟล์เฟรม → บริเวณรูปจริงในเฟรม (นอกนั้นเป็นขอบเบลอ) ใช้ตอนทำภาพมีมิติ


def compose(src: Path, out: Path, W: int, H: int, kind: str, box, info: bool) -> Path:
    """kind: full = เต็มจอทั้งความสูง · close = เข้าใกล้ตัวเอก (ตัวเอกกว้างกว่าจอ → left/right = เต็มจอทีละฝั่ง) · info = เห็นทั้งภาพบนพื้นเบลอ (part1/part2 = ขยายทีละฝั่ง)"""
    from PIL import Image, ImageEnhance, ImageFilter
    import story as ST
    with Image.open(src) as im0:
        im, oy, sh = _trim(im0.convert("RGB"))
    w, h = im.size
    if box:
        x0, y0, x1, y1 = box[0] * w, (box[1] - oy) / sh * h, box[2] * w, (box[3] - oy) / sh * h
        y0, y1 = max(0.0, y0), min(float(h), y1)
    else:
        fx, fy = ST.focus_of(src)
        x0 = x1 = fx * w
        y0 = y1 = min(1.0, max(0.0, (fy - oy) / sh)) * h
    bw = x1 - x0
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    cw, ch = (h * W / H, float(h)) if h * W / H <= w else (float(w), w * H / W)
    wide = info
    if not wide and bw > cw * 1.04 and kind in ("close", "left", "right"):  # ตัวเอกกว้าง/หลายตัว: เต็มจอทีละฝั่ง ไม่ผ่ากลาง
        cx = x1 - bw * 0.04 - cw / 2 + bw * 0.08 if kind == "right" else x0 + cw / 2 - bw * 0.04
        kind = "side"
    if not wide and not box and w > cw * 1.1:  # AI ไม่ได้บอกว่าตัวเอกอยู่ไหน → ไม่เสี่ยงครอปแคบ ใช้ภาพจัตุรัสกลางจอแบบเดิม (สลับใกล้/ไกล)
        cw = ch = min(w, h) / (1.25 if kind == "close" else 1.0)
        kind = "tall"
    elif not wide and kind == "close":
        z = 1.45 if not box else min(1.7, max(1.12, cw / max(1.0, bw * 1.12)))
        z = min(z, max(1.0, UP_MAX / (H / ch)))
        if box:
            cy = y0 + 0.42 * (y1 - y0)
        cw, ch = cw / z, ch / z
    elif not wide and kind != "side" and (bw > cw * 1.12 or H / ch > UP_MAX):  # ตัวเอกกว้างกว่าจอ/ภาพเล็กไป → ขยายเท่าที่ตัวเอกไม่ขาด ที่เหลือพื้นเบลอ
        need = min(float(w), max(cw, bw * 1.06, h * 0.75 if H / ch > UP_MAX else 0))
        cw, ch, kind = need, float(h), "tall"
    if wide:
        cw, ch, cx, cy = float(w), float(h), w / 2, h / 2
        if kind in ("part1", "part2"):  # แผนภาพ/แผนที่โชว์นาน: ขยายให้เห็นชัดทีละฝั่ง (ภาพกว้าง) หรือเข้าใกล้ (ภาพจัตุรัส/สูง)
            if w > h * 1.15:
                cw = min(w * 0.62, max(w * 0.5, h * 0.9))
                cx = cw / 2 if kind == "part1" else w - cw / 2
            else:
                cw, ch = w / 1.3, h / 1.3
                cy = ch / 2 if kind == "part1" else h - ch / 2
    L = min(max(cx - cw / 2, 0), w - cw)
    T = min(max(cy - ch / 2, 0), h - ch)
    crop = im.crop((round(L), round(T), round(L + cw), round(T + ch)))
    if wide or kind == "tall":
        sc = min(W / crop.width, H / crop.height)
        fg = crop.resize((max(2, round(crop.width * sc)), max(2, round(crop.height * sc))), Image.LANCZOS)
        k = max(W / w, H / h) / 6
        bg = im.resize((max(1, round(w * k)), max(1, round(h * k))))
        l_, t_ = (bg.width - W // 6) // 2, (bg.height - H // 6) // 2
        bg = bg.crop((l_, t_, l_ + W // 6, t_ + H // 6)).filter(ImageFilter.GaussianBlur(7)).resize((W, H), Image.BICUBIC)
        bg = ImageEnhance.Brightness(bg).enhance(0.62)
        at = ((W - fg.width) // 2, max(0, (H - fg.height) // 2 - 60 if fg.height < H - 200 else (H - fg.height) // 2))
        bg.paste(fg, at)
        RECT[str(out.resolve())] = (max(0, at[0]), at[1], min(W, fg.width), min(H - at[1], fg.height))
        res = bg
    else:
        RECT[str(out.resolve())] = (0, 0, W, H)
        res = crop.resize((W, H), Image.LANCZOS)
        if H / max(1, ch) > 1.6:
            res = res.filter(ImageFilter.UnsharpMask(2.2, 70, 2))
    res.save(out, compress_level=1)
    return out


# ───────── จังหวะ: ตัดภาพตรงรอยวรรคของคำพูด ─────────
def phrase_times(text: str, start: float, dur: float) -> list[tuple[int, float]]:
    """[(ตำแหน่งตัวอักษร, เวลา)] ของต้นวรรคแต่ละวรรค — คิดเวลาแบบเดียวกับซับ"""
    out, pos = [], 0
    for ch in P.pop_chunks(text, start, dur, 13):
        for tok, a, _ in ch:
            t = tok.strip()
            k = text.find(t, pos)
            if k < 0:
                continue
            if k == 0 or text[k - 1].isspace():
                out.append((k, a))
            pos = k + len(t)
    return out


def char_time(text: str, at: int, start: float, dur: float) -> float:
    a = P._speak_len(text[:at]) - 0.6
    b = P._speak_len(text) - 0.6
    return start + dur * max(0.0, a) / max(0.1, b)


def cuts(D: float, marks: list[float], first: float = 0.0) -> list[float]:
    """แบ่งฉากยาว D วิ → จุดตัด · {first} = ความยาวช็อตแรกที่บังคับ (ฉากเปิด)"""
    res = []
    if first and D > first + SHOT_MIN:
        res.append(first)
    t0 = res[-1] if res else 0.0
    m = max(1, round((D - t0) / SHOT))
    while (D - t0) / m > SHOT_MAX:
        m += 1
    for k in range(1, m):
        left = m - k
        want = t0 + (D - t0) / (left + 1)
        lo, hi = max(t0 + SHOT_MIN, want - 0.9), min(t0 + SHOT_MAX, want + 0.9, D - SHOT_MIN * left)
        near = [x for x in marks if lo <= x <= hi]
        t0 = min(near, key=lambda x: abs(x - want)) if near else min(max(want, lo), max(lo, hi))
        res.append(t0)
    return res


NUM = re.compile(r"(?<![\d,.])(\d[\d,]*(?:\.\d+)?)\s*([ก-๙%]*)")


def _year(num: str) -> bool:
    return bool(re.fullmatch(r"1\d{3}|2[0-5]\d\d", num))


def numbers(text: str, start: float, dur: float, D: float, after: float = 0.0) -> list[list]:
    """🔢 ตัวเลขในบท → [[เลข, หน่วย, เริ่ม, จบ]] เด้งตอนพูดถึง (ไม่เกิน 4 ตัว)"""
    out = []
    for m in NUM.finditer(text):
        unit = ""
        if m.group(2):
            unit = (P._words(m.group(2)) or [""])[0].split("\u200b")[0]
        if unit in G.NO_UNIT:  # "2010 แต่ตอนนี้..." → "แต่" ไม่ใช่หน่วย
            unit = ""
        if _year(m.group(1)) and re.search(r"(ปี|ค\.ศ\.|พ\.ศ\.|ศักราช)\s*$", text[:m.start()]):
            unit = ""
        t = max(after, char_time(text, m.start(), start, dur) - 0.1)
        if t < D - 0.9 and len(unit) <= 10:
            out.append([m.group(1), unit, t, 0.0])
    out = out[:4]
    for k, x in enumerate(out):
        x[3] = min(D - 0.1, x[2] + 2.4, out[k + 1][2] - 0.05 if k + 1 < len(out) else 1e9)
    return [[a, b, round(c, 2), round(d, 2)] for a, b, c, d in out if d - c > 0.7]


def _broad(img: Path, box) -> bool:
    """ตัวเอกกว้างกว่าหน้าต่าง 9:16 ของภาพนี้ไหม"""
    try:
        from PIL import Image
        with Image.open(img) as im:
            return bool(box) and (box[2] - box[0]) * im.width > im.height * 9 / 16 * 1.04
    except Exception:
        return False


def plan_shots(plan: dict, texts: list[str], nds: list[float], Ds: list[float], lead: float, scene_dir: Path,
               over: list[dict], ai: bool = True) -> int:
    """ใส่ over[k]["_fast"] = [{img, dur, kind, box, info, cam}] · คืนจำนวนช็อตรวม"""
    scenes = plan["scenes"]
    spare = [n for n in plan.get("spare") or [] if _still(scene_dir, n)]
    lk = look(plan, scene_dir, spare, ai)
    P.set_sub_names(lk["names"])
    hook = lk["hook"].get("img")
    extra: dict[int, list[str]] = {}
    for n, k in lk["spare"].items():
        extra.setdefault(k, []).append(n)
    info = lambda n: lk["imgs"].get(n) or {"box": None, "info": is_info(scene_dir / n)}
    sg = lambda n: (lk.get("sigs") or {}).get(n) or _sig(scene_dir / n)
    cams = ("zoom_in", "zoom_out", "pan_right", "pan_left")
    total, c = 0, 0
    last = len(scenes) - 1
    while last > 0 and len(texts[last]) < 25:
        last -= 1  # ฉากปิดท้ายสั้นๆ ("ด้วยนะครับ") นับรวมกับฉากก่อนหน้า
    for k, s in enumerate(scenes):
        main = s.get("img") or ""
        if not _still(scene_dir, main) or s.get("_focus") or s.get("need_own"):
            continue
        D, text = Ds[k], texts[k]
        marks = phrase_times(text, lead, nds[k]) if text and nds[k] else []
        mt = [t for _, t in marks if t > 0.3]
        first = 0.0
        if k == 0 and hook:
            first = min((t for t in mt if 1.6 <= t <= 2.6), default=2.0)
        cta = None
        if k == last and hook:
            m = CTA.search(text)
            if m:
                cta = 0.0 if m.start() < 8 else char_time(text, m.start(), lead, nds[k])
        if k > last and hook:
            cta = 0.0
        if cta is not None and 0 < cta < SHOT_MIN:
            cta = 0.0
        if cta and D - cta >= SHOT_MIN:
            cs = cuts(cta, mt) + [cta] + [cta + x for x in cuts(D - cta, [t - cta for t in mt if t > cta])]
        else:
            cs = cuts(D, mt, first)
        edges = [0.0] + cs + [D]
        alts = [x[0] for x in (over[k].get("_shots") or [])[1:] if x[0] != main] + extra.get(k, [])
        pool, had = [main], {sg(main)}
        for a in dict.fromkeys(alts):  # ภาพเดียวกันคนละชื่อไฟล์ = ภาพซ้ำ ไม่นับเป็นภาพใหม่
            if a != main and _still(scene_dir, a) and sg(a) not in had:
                pool.append(a)
                had.add(sg(a))
        seen: dict[str, int] = {}
        shots = []
        for q, (a, b) in enumerate(zip(edges, edges[1:])):
            if (k == 0 and q == 0 and hook) or (cta is not None and a >= cta - 0.01):
                im = hook
            else:
                rest = q - (1 if k == 0 and hook else 0)
                im = pool[rest % len(pool)]
                if k == 0 and hook and (info(im)["info"] and seen.get(im) or im == hook and rest > 0):  # แผนที่โชว์ครั้งเดียวพอ
                    im = lk["hook"].get("img2") or hook
            v = info(im)
            n = seen.get(im, 0)
            seen[im] = n + 1
            kind = ("wide", "part1", "part2")[n % 3] if v["info"] else ("full", "close", "right" if _broad(scene_dir / im, v["box"]) else "full")[n % 3]
            if k > last:
                kind = "full"
            shots.append({"img": im, "dur": round(b - a, 3), "kind": kind, "box": v["box"], "info": v["info"],
                          "cam": "zoom_in" if v["info"] else cams[c % len(cams)]})
            c += 1
        over[k].pop("_shots", None)
        over[k]["_fast"] = shots
        total += len(shots)
        if k == 0 and (lk["hook"].get("l1") or lk["hook"].get("l2")):
            over[k]["_hooktext"] = [lk["hook"].get("l1") or "", lk["hook"].get("l2") or "", lk["hook"].get("hi") or ""]
        g = s.get("gfx")
        if isinstance(g, dict) and g.get("auto") and g.get("kind") == "bignum":
            over[k]["_nums"] = numbers(text, lead, nds[k], D, HOOK_T + 0.2 if k == 0 else 0.0)
        else:  # การ์ดสถิติ (บังภาพทั้งฉาก) → เลขเด้งเฉพาะตอนพูดถึง
            gr = s.get("graphic")
            if isinstance(gr, dict) and gr.get("type") == "stat" and not gr.get("off") and not g:
                nn = [x for x in numbers(text, lead, nds[k], D, HOOK_T + 0.2 if k == 0 else 0.0) if x[0] == str(gr.get("value")).strip()]
                if nn:
                    over[k]["_nums"] = nn[:1]
    return total


# ───────── ตัวหนังสือ ─────────
_FONT: dict = {}


def _width(text: str, fs: float) -> float:
    """ความกว้างข้อความ (px) เมื่อ libass ใช้ขนาด fs"""
    try:
        if "f" not in _FONT:
            from PIL import ImageFont
            f = next(p for p in sorted(P.FONT_DIR.glob("Kanit-Bold.ttf")) + [Path(P.thai_font_file() or "")] if p.is_file())
            _FONT["f"] = ImageFont.truetype(str(f), 100)
        f = _FONT["f"]
        return f.getlength(text) * fs / sum(f.getmetrics())
    except Exception:
        return len(re.sub(r"[\u0E31\u0E34-\u0E3A\u0E47-\u0E4E]", "", text)) * fs * 0.4


def hook_text(ass, l1: str, l2: str, hi: str, W: int, H: int, D: float) -> None:
    """ประโยคฮุกบนจอช่วงเปิด: ตัวหนาขาวขอบดำ เอียงขึ้น 4° ไฮไลต์ชมพูคำเดียว (สูตรเดียวกับปกของบอส)"""
    lines = [x for x in (l1, l2) if x]
    if not lines:
        return
    pink = P._ass_color("FF3D8B")
    fs = min(230.0, *(230.0 * W * 0.84 / max(1.0, _width(x, 230)) for x in lines))
    t1 = min(HOOK_T, D - 0.2)
    for n, x in enumerate(lines):
        body = P.ass_text(x)
        h_ = P.ass_text(hi) if hi else ""
        if h_ and h_ in body:
            body = body.replace(h_, "{\\c" + pink + "}" + h_ + "{\\c" + P._ass_color("FFFFFF") + "}", 1)
        y = int(H * 0.15 + n * fs * 0.80)
        ass.events.append(f"Dialogue: 3,{P._ass_time(0.05)},{P._ass_time(t1)},Pop,,0,0,0,,"
                          f"{{\\an5\\pos({W // 2},{y})\\org({W // 2},{int(H * 0.17)})\\frz4\\i1\\fs{fs:.0f}\\bord12\\shad6\\blur0.6"
                          f"\\fscx80\\fscy80\\t(0,140,\\fscx104\\fscy104)\\t(140,240,\\fscx100\\fscy100)\\fad(0,160)}}{body}")


def number_pop(ass, num: str, unit: str, t0: float, t1: float, W: int, H: int) -> None:
    """🔢 เลขเหลืองใหญ่นับขึ้นเร็วๆ + ป้ายหน่วยชมพู มุมซ้ายบน"""
    yel, pink = P._ass_color("FFD400"), P._ass_color("FF3D8B")
    fs = min(400.0, 400.0 * W * 0.8 / max(1.0, _width(num, 400)))
    x, y = 70, int(H * 0.115)
    try:
        v, dec = float(num.replace(",", "")), len((num.split(".") + [""])[1])
    except ValueError:
        v, dec = 0.0, 0
    steps = 8 if v >= 8 and t1 - t0 > 1.2 and (unit or not _year(num)) else 0  # ปี ค.ศ./พ.ศ. ขึ้นทีเดียว ไม่นับ (เคยเห็น 1117 ก่อนถึง 2010)
    for q in range(steps):
        s = f"{v * (q + 1) / (steps + 1):,.{dec}f}"
        s = s if "," in num else s.replace(",", "")
        ass.events.append(f"Dialogue: 2,{P._ass_time(t0 + q * 0.05)},{P._ass_time(t0 + (q + 1) * 0.05)},Pop,,0,0,0,,"
                          f"{{\\an7\\pos({x},{y})\\fs{fs:.0f}\\c{yel}\\bord14\\shad6}}{s}")
    a = t0 + steps * 0.05
    ass.events.append(f"Dialogue: 2,{P._ass_time(a)},{P._ass_time(t1)},Pop,,0,0,0,,"
                      f"{{\\an7\\pos({x},{y})\\fs{fs:.0f}\\c{yel}\\bord14\\shad6\\fscx112\\fscy112\\t(0,160,\\fscx100\\fscy100)\\fad(0,120)}}{P.ass_text(num)}")
    if unit:
        ass.events.append(f"Dialogue: 2,{P._ass_time(t0 + 0.15)},{P._ass_time(t1)},Pop,,0,0,0,,"
                          f"{{\\an7\\pos({x + 24},{int(y + fs * 0.86)})\\fs130\\3c{pink}\\bord18\\shad0\\fad(120,120)}}{P.ass_text(unit)}")
