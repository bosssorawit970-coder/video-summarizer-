"""🎨 ปกคลิปยาว (YouTube 1280×720) แบบภาพวาด AI + ตัวหนังสือไทยที่โปรแกรมใส่เอง

ขั้นตอน: idea() เขียน prompt ภาพ (ไม่มีตัวหนังสือ) ให้บอสก๊อปไปวาดใน ChatGPT / Gemini
→ บอสอัปภาพกลับมา → compose() ใส่ข้อความ 3 ชั้นสไตล์ปกช่องเล่าเรื่อง:
   บรรทัดเล็กเอียง ("กว่าจะมาเป็น") · หัวข้อยักษ์ขอบดำ (คำเด่นสีเหลือง) · แถบเหลืองเอียง + ตัวเลขแดงตัวใหญ่
ตัวหนังสือวาดด้วย libass (ฟอนต์ Kanit) → สระ/วรรณยุกต์ไทยถูกต้อง 100% ต่างจาก AI วาดภาพที่มักสะกดผิด"""
from __future__ import annotations

import os
import re
from pathlib import Path

import cover as CV
import pipeline as P

W, H = 1280, 720
YELLOW, RED, WHITE, BLACK = "FFD400", "E81515", "FFFFFF", "000000"
ACCENTS = {"yellow": "FFD400", "pink": "FF4FA3", "cyan": "34E1FF", "orange": "FF8A00", "red": "FF2D2D"}

IDEA_PROMPT = """You design YouTube thumbnails for a Thai storytelling channel "{page}" (history, games, pop culture, "wait, what?" facts).
Video title: {title}
Video summary: {summary}

Return JSON only:
{{"prompt": "<English prompt for an AI image generator (ChatGPT / Gemini) to paint ONLY the background art of a 16:9 YouTube thumbnail>",
 "top": "<Thai, 2-5 words, small slanted line above the headline, sets up curiosity, e.g. 'กว่าจะมาเป็น'>",
 "main": "<the BIG headline, 1-3 short words, the subject people recognize instantly (names/English allowed), e.g. 'GTA VI'>",
 "accent": "<part of main to color (usually the last word), or ''>",
 "banner": "<Thai, short punchline on a yellow strip — prefer a curiosity hook with a real number from the title/summary, e.g. 'กับการรอคอยกว่า 13 ปี!'>",
 "num": "<the number or key word inside banner to make huge & red, or ''>",
 "side": "left" or "right"  (where the text goes; the main subject of the art goes on the OTHER side)}}

Rules for "prompt":
- Cinematic, ultra-detailed digital painting, dramatic lighting, vivid saturated colors, high contrast, sharp focus, 16:9 (1280x720).
- Packed composition, NO empty areas: main subject(s) HUGE and close-up (faces/expressions clearly visible), leaning toward the {subject_side} side but filling most of the frame; rich detailed background everywhere.
- Tell the story visually (e.g. a timeline of panels, before/after, the key object or event), not just characters standing.
- Only a slightly darker band toward the {text_side} edge (about 25%) so overlaid text stays readable — the art must still continue there.
- ABSOLUTELY NO text, letters, numbers, logos, watermarks, captions or UI in the image.
- Describe what to paint concretely (people, place, era, objects, mood, color palette). 60-110 words.
Rules for the Thai text: punchy, natural Thai, no emoji, do not invent facts that are not in the title/summary."""


def idea(title: str, summary: str = "", page: str = "Wait What!") -> dict:
    """คิด prompt ภาพ + ข้อความบนปก (Gemini) · ไม่มีคีย์ → แม่แบบจากชื่อคลิป"""
    title = (title or "").strip()
    out = fallback(title, page)
    if os.environ.get("GEMINI_API_KEY") and title:
        try:
            r = P._parse_json(P.ask_ai("gemini", IDEA_PROMPT.format(
                page=page or "Wait What!", title=title[:200], summary=(summary or "")[:900],
                subject_side="right", text_side="left")))
            for k in ("prompt", "top", "main", "accent", "banner", "num"):
                if str(r.get(k) or "").strip():
                    out[k] = str(r[k]).strip()[:600 if k == "prompt" else 60]
            if r.get("side") in ("left", "right"):
                out["side"] = r["side"]
            out["ai"] = True
        except Exception as e:
            print("คิดปกด้วย Gemini ไม่ได้ ใช้แม่แบบ:", str(e)[-200:])
    if out.get("side") == "right":
        out["prompt"] = out["prompt"].replace("on the right", "on the left").replace("toward the left edge", "toward the right edge")
    out["prompt"] = out["prompt"].rstrip(". ") + ". No text, no letters, no logos, no watermark. Aspect ratio 16:9."
    return out


def fallback(title: str, page: str = "") -> dict:
    t = re.sub(r"[#\[\]【】|]+", " ", title or "").strip()
    head = re.split(r"[…?!:|–]|\.\.\.", t)[0].strip() or t
    words = head.split()
    k = 2 if len(words) > 2 else 1
    main = " ".join(words[:k])[:18] if words else head[:18]
    banner = " ".join(words[k:])[:34]
    num = (re.findall(r"\d[\d,.]*", banner) or [""])[0]
    return {"prompt": (f"Cinematic ultra-detailed digital painting for a YouTube thumbnail about: {t}. "
                       "Packed composition with no empty areas: huge close-up main subject on the right, emotional expression, "
                       "visual storytelling details filling the frame, vivid saturated colors, golden-hour or neon lighting, "
                       "high contrast. Only a slightly darker band toward the left edge so overlaid text stays readable"),
            "top": "", "main": main, "accent": words[k - 1] if k > 1 and words else "",
            "banner": banner, "num": num, "side": "left", "ai": False}


def _fit(src: Path, side: str):
    from PIL import Image, ImageOps
    im = Image.open(src)
    im = ImageOps.exif_transpose(im).convert("RGB")
    # ภาพแนวตั้ง/จัตุรัส: ให้ตัวเด่นไปฝั่งตรงข้ามข้อความ
    cx = 0.5 if im.width / im.height >= 1.6 else (0.62 if side == "left" else 0.38)
    return ImageOps.fit(im, (W, H), Image.LANCZOS, centering=(cx, 0.4))


def _side_shade(im, side: str, strength: int = 150):
    """เงาไล่จากฝั่งข้อความ + ด้านล่าง ให้ตัวหนังสืออ่านง่ายบนทุกภาพ"""
    import numpy as np
    from PIL import Image
    x = np.linspace(0, 1, W)[None, :]
    if side == "right":
        x = 1 - x
    y = np.linspace(0, 1, H)[:, None]
    a = np.clip(1 - x / 0.55, 0, 1) ** 1.8 * 0.75 + np.clip((y - 0.55) / 0.45, 0, 1) ** 1.6
    if side == "center":
        a = np.clip((y - 0.4) / 0.6, 0, 1) ** 1.5 + 0 * x
    mask = Image.fromarray((np.clip(a, 0, 1) * strength).astype("uint8"), "L")
    return Image.composite(Image.new("RGB", im.size, (0, 0, 0)), im, mask)


def _vlen(s: str) -> float:
    """ความกว้างโดยประมาณ (ตัวอังกฤษพิมพ์ใหญ่กว้างกว่าไทย)"""
    v = 0.0
    for ch in s:
        if re.match(r"[ัิ-ฺ็-๎]", ch):
            continue
        v += 0.68 if ch.isupper() or ch.isdigit() else 0.32 if ch == " " else 0.5
    return max(v, 1)


def _accent(text: str, word: str, color: str, back: str) -> str:
    t = P.ass_text(text)
    if word and word in text:
        w = P.ass_text(word)
        i = t.rfind(w)
        t = t[:i] + "{\\c" + P._ass_color(color) + "&}" + w + "{\\c" + P._ass_color(back) + "&}" + t[i + len(w):]
    return t


ASS_EM = 0.68  # Kanit: ขนาด \\fs ของ libass = ความสูงบรรทัด → ตัวอักษรแคบกว่าขนาด PIL เดียวกัน


def _measurer():
    """ความกว้างข้อความ (หน่วย em) จากฟอนต์จริง Kanit Black Italic — ไม่มีฟอนต์ → ประมาณ"""
    f = next((P.FONT_DIR / n for n in ("Kanit-BlackItalic.ttf", "Kanit-Black.ttf", "Kanit-Bold.ttf")
              if (P.FONT_DIR / n).exists()), None)
    if f is None:
        return lambda t: _vlen(t) * 1.12
    from PIL import ImageFont
    font = ImageFont.truetype(str(f), 100)
    return lambda t: max(0.5, font.getlength(t or " ") / 100 * ASS_EM)  # libass \\fs เล็กกว่าขนาด PIL


def _strip(im, x0: float, x1: float, yc: float, h: float, slope: float, seed: int = 7):
    """แถบพู่กันเหลืองเอียง ขอบหยัก (แบบปกช่องไทยที่แมส) — วาดลงภาพก่อนใส่ตัวหนังสือ"""
    import random
    from PIL import ImageDraw
    rnd = random.Random(seed)
    yat = lambda x: yc - (x - (x0 + x1) / 2) * slope
    top = [(x, yat(x) - h / 2 + rnd.uniform(-h * 0.06, h * 0.06)) for x in range(int(x0), int(x1), 22)]
    bot = [(x, yat(x) + h / 2 + rnd.uniform(-h * 0.06, h * 0.06)) for x in range(int(x1), int(x0), -22)]
    # ปลายพู่กันแตกเป็นเส้นๆ
    tail = [(x1 + rnd.uniform(0, h * 0.35), yat(x1) + h * (k / 6 - 0.5)) for k in range(7)]
    head = [(x0 - rnd.uniform(0, h * 0.25), yat(x0) + h * (0.5 - k / 6)) for k in range(7)]
    ImageDraw.Draw(im).polygon(top + tail + bot + head, fill=(255, 232, 0))


def compose(img: Path, out: Path, top: str = "", main: str = "", accent: str = "", banner: str = "",
            num: str = "", side: str = "left", brand: str = "", accent_color: str = "yellow",
            workdir: Path | None = None) -> Path:
    """ตัวหนังสือสไตล์ปกที่แมส (เรียนจากปกที่ ChatGPT ทำ):
    ตัวหนาเอียง "บีบแคบแต่สูง" · 3 ชั้นเรียงชิดกัน กว้างเท่ากัน · ทุกบรรทัดเอียงขึ้นเท่ากัน
    แถบพู่กันเหลืองขอบหยัก ตัวหนังสือเต็มความสูงแถบ · คำเด่นในแถบ = แดงขอบขาว+ขอบดำ ขนาดเท่าคำอื่น"""
    workdir = Path(workdir or out.parent)
    workdir.mkdir(parents=True, exist_ok=True)
    side = side if side in ("left", "right", "center") else "left"
    bg = _side_shade(CV._punch(_fit(img, side)), side)
    acc = ACCENTS.get(accent_color, YELLOW)
    cx_ = 0.82                                   # บีบแนวนอน → ตัวสูงขึ้นในความกว้างเท่าเดิม
    maxw = W * (0.92 if side == "center" else 0.7)
    x0 = W * 0.03 if side != "right" else W * 0.97 - maxw
    if side == "center":
        x0 = (W - maxw) / 2
    an = 4 if side != "right" else 6
    ax = x0 if side != "right" else x0 + maxw
    if side == "center":
        an, ax = 5, W / 2
    rot = 4
    slope = 0.07                                  # tan(4°)
    em = _measurer()
    wid = lambda t, fs: em(t) * fs * cx_
    ms = int(min(H * 0.4, maxw / (em(main) * cx_))) if main else 0
    ts = int(min(H * 0.26, maxw * 0.96 / (em(top) * cx_), ms * 0.75 if ms else H)) if top else 0
    bs = int(min(H * 0.22, maxw * 0.98 / (em(banner) * cx_))) if banner else 0
    heavy = CV._heavy()
    ev = []
    y = H * 0.93
    if banner:  # แถบเหลือง + ตัวหนังสือเต็มแถบ
        h = bs * 0.98
        yc = y - h / 2
        tw = wid(banner, bs)
        sx0 = ax - 18 if an == 4 else ax - tw - 18 if an == 6 else ax - tw / 2 - 18
        _strip(bg, max(-30, sx0), sx0 + tw + 46, yc, h, slope)
        b = P.ass_text(banner)
        red = P._ass_color(RED)
        base = f"\\an{an}\\pos({int(ax)},{int(yc)})\\fs{bs}{heavy}\\i1\\frz{rot}\\fscx{int(cx_ * 100)}\\shad0"
        if num and num in banner:  # คำเด่น: แดง ขอบขาวด้านใน + ขอบดำด้านนอก (2 ชั้น)
            n = P.ass_text(num)
            i = b.find(n)
            hide = "{\\alpha&HFF&}"
            show = "{\\alpha&H00&}"
            outer = hide + b[:i] + show + n + hide + b[i + len(n):]
            ev.append(CV._ev("Hook", outer, base + f"\\c{red}&\\3c&H000000&\\bord{max(6, int(bs * 0.13))}", layer=2))
            ev.append(CV._ev("Hook", outer, base + f"\\c{red}&\\3c&HFFFFFF&\\bord{max(3, int(bs * 0.055))}", layer=3))
            rest = b[:i] + hide + n + show + b[i + len(n):]
            ev.append(CV._ev("Hook", rest, base + "\\c&H000000&\\bord0", layer=3))
        else:
            ev.append(CV._ev("Hook", b, base + "\\c&H000000&\\bord0", layer=3))
        y = yc - h / 2 + bs * 0.12              # หัวข้อเกยแถบนิดๆ แบบปกจริง
    if main:
        yc = y - ms * 0.36
        ev.append(CV._ev("Hook", _accent(main, accent, acc, WHITE),
                         f"\\an{an}\\pos({int(ax)},{int(yc)})\\fs{ms}{heavy}\\i1\\frz{rot}\\fscx{int(cx_ * 100)}"
                         f"\\bord{max(8, int(ms * 0.085))}\\shad{max(5, int(ms * 0.06))}\\4c&H000000&", layer=4))
        y = yc - ms * 0.36
    if top:
        yc = max(ts * 0.6, y - ts * 0.38)
        ev.append(CV._ev("Hook", P.ass_text(top),
                         f"\\an{an}\\pos({int(ax)},{int(yc)})\\fs{ts}{heavy}\\i1\\frz{rot}\\fscx{int(cx_ * 100)}"
                         f"\\bord{max(6, int(ts * 0.1))}\\shad{max(4, int(ts * 0.07))}\\4c&H000000&", layer=4))
    if brand:  # ชื่อช่องตัวเล็กมุมบน
        bsz = int(H * 0.042)
        ev.append(CV._ev("Hook", P.ass_text(brand),
                         f"\\an{7 if side != 'right' else 9}\\pos({int(W * 0.02) if side != 'right' else int(W * 0.98)},{int(H * 0.025)})"
                         f"\\fs{bsz}{heavy}\\i1\\bord3\\shad2"))
    base_png = workdir / (out.stem + "_base.png")
    bg.save(base_png)
    ass = workdir / (out.stem + ".ass")
    CV._ass(W, H, ev, ass)
    try:
        P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", base_png.name, "-vf", P.ass_filter(ass.name),
               "-frames:v", "1", "-q:v", "2", str(out.resolve())], cwd=workdir)
    finally:
        base_png.unlink(missing_ok=True)
        ass.unlink(missing_ok=True)
    return out


def text_prompt(base: str, top: str = "", main: str = "", accent: str = "", banner: str = "", num: str = "",
                side: str = "left", brand: str = "") -> str:
    """🖋 prompt แบบให้ AI วาดตัวหนังสือในภาพเลย (รอบเดียวจบ · ChatGPT สะกดไทยแม่นกว่า Gemini)"""
    base = re.sub(r"\s*No text, no letters[^.]*\.?", "", base or "").strip()
    base = re.sub(r"Keep the (left|right) 4\d% [^.]*\.", "", base)
    base = re.sub(r"Only a slightly darker band[^.]*\.?", "", base).strip()
    where = {"left": "left side", "right": "right side", "center": "bottom center"}.get(side, "left side")
    lines = []
    if top:
        lines.append(f'1) small slanted line on top: "{top}" — bold white italic Thai letters with thick black outline')
    if main:
        lines.append(f'2) huge headline: "{main}" — massive bold italic white letters with a very thick black outline and '
                     f'drop shadow, slightly tilted' + (f', the word "{accent}" filled with a glowing colorful gradient' if accent else ""))
    if banner:
        lines.append(f'3) a tilted bright-yellow banner strip with black bold Thai text: "{banner}"'
                     + (f', where "{num}" is red with a white inner outline and black outer outline' if num else ""))
    if brand:
        lines.append(f'4) tiny channel name "{brand}" in a top corner, small and subtle')
    return (f"{base} Composition: main characters large on the {'right' if side == 'left' else 'left' if side == 'right' else 'upper'} "
            f"part, text block on the {where}.\n"
            "Add this EXACT text, typography like a viral Thai YouTube thumbnail: heavy bold italic condensed letters "
            "(tall and narrow, Kanit Black style), all lines tilted up ~4 degrees, stacked tightly with no gaps and about "
            "the same width, the yellow banner is a rough brush stroke and its text fills the banner height:\n"
            + "\n".join(lines) +
            "\nSpell the Thai text exactly as written, character by character — do not change, translate or add any words. "
            "No other text, no logos, no watermark. 16:9, 1280x720.")


# ───────── 🅰🅱 ชื่อคลิป + ปก 3 แบบ (ไว้ทดสอบใน YouTube Studio) ─────────
ANGLES = [("ask", "คำถามค้างคา"), ("fact", "ตัวเลขหรือเรื่องจริงที่น่าทึ่ง"), ("scene", "คนกับอารมณ์ในเหตุการณ์")]
THREE_PROMPT = """You package videos for a Thai YouTube storytelling channel. Make 3 title+thumbnail packages for ONE video, to be A/B tested against each other.
Video title / topic: {title}
What the video says: {summary}

Return JSON only: {{"packs": [
 {{"angle": "ask", "title": "...", "l1": "...", "l2": "...", "accent": "...", "banner": "...", "num": "...", "art": "...", "why": "..."}},
 {{"angle": "fact", ...}}, {{"angle": "scene", ...}}]}}
- angle "ask" = an open question the viewer must get answered · "fact" = the most surprising real number/fact in the material · "scene" = a person and their emotion at the turning point.
- The 3 must be REALLY different: different main subject or moment, different shot, different color mood, different words. Similar ones cannot be compared.
- title: natural Thai YouTube title, 30-70 characters, no emoji, no ALL-CAPS clickbait. Must not repeat the thumbnail text; the two complete each other.
- l1, l2: the headline on the thumbnail as ONE intriguing Thai sentence split into two lines, each 4-16 characters.
- accent: exactly one word copied from l1 or l2 (this word is pink).
- banner: Thai punchline on a yellow strip, up to 26 characters, contains num when a real number exists.
- num: the number (or key word) copied from banner, or "".
- art: English, 45-80 words, concrete scene for an image generator: who/what, expression, action, place, era, light, color palette. The hero is on the RIGHT, face fully visible.
- why: Thai, under 60 characters, why a viewer would click this one.
- Use only facts from the material above. Never invent numbers, quotes or events. Never write "Wait What!" or "WHAT IF"."""


def cover_prompt(p: dict) -> str:
    """prompt ปกตามสูตรช่อง (ภาพรวมตัวหนังสือ รอบเดียวจบ)"""
    acc = f', only the word "{p["accent"]}" is bright pink' if p.get("accent") else ""
    lines = [f'Headline, two lines stacked tightly: "{p["l1"]}" / "{p["l2"]}" — heavy bold italic condensed Thai letters, white, very thick black outline, drop shadow{acc}.']
    if p.get("banner"):
        num = f' Inside it "{p["num"]}" is red with a white outline and clearly bigger than the other words.' if p.get("num") else ""
        lines.append(f'Right under the headline: a yellow rough brush-stroke strip with black bold Thai text "{p["banner"]}".{num}')
    return (f"YouTube thumbnail, 16:9, 1280x720. {p['art'].rstrip('. ')}. Cinematic, photorealistic, dramatic light, high contrast, sharp focus. "
            "The hero is large on the right side and the face is never covered by text.\n"
            "Text: one single block aligned to the left, about 60% of the image width, every line tilted up about 4 degrees.\n"
            + "\n".join(lines) +
            "\nSpell the Thai text exactly as written, character by character. No other text, no logos, no watermark, no channel name. "
            "Keep the bottom-right corner empty (the video time label goes there).")


def three(title: str, summary: str = "") -> list[dict]:
    """ชื่อ+ปก 3 มุมที่ต่างกันจริง → [{angle, label, title, l1, l2, accent, banner, num, why, prompt}] (อย่างน้อย 2 แบบ ไม่งั้น error)"""
    with P.gemini_deadline(50):
        r = P._parse_json(P.ask_ai("gemini", THREE_PROMPT.format(title=title[:200], summary=(summary or "-")[:4000])))
    out, seen = [], set()
    label = dict(ANGLES)
    for p in [x for x in (r.get("packs") or []) if isinstance(x, dict)]:
        g = {k: re.sub(r"\s+", " ", str(p.get(k) or "")).strip().strip('"“”')[:n]
             for k, n in (("angle", 10), ("title", 100), ("l1", 26), ("l2", 26), ("accent", 20), ("banner", 40), ("num", 14), ("art", 900), ("why", 90))}
        if g["angle"] not in label or g["angle"] in seen or not (g["title"] and g["l1"] and g["l2"] and len(g["art"]) > 40):
            continue
        if re.search(r"wait\s*,?\s*what|what\s+if", " ".join((g["l1"], g["l2"], g["banner"])), re.I):
            continue
        if g["accent"] not in g["l1"] and g["accent"] not in g["l2"]:
            g["accent"] = ""
        if g["num"] not in g["banner"]:
            g["num"] = ""
        seen.add(g["angle"])
        out.append({**{k: v for k, v in g.items() if k != "art"}, "label": label[g["angle"]], "prompt": cover_prompt(g)})
    if len(out) < 2:
        raise RuntimeError("AI คิดปกไม่ครบ ลองกดใหม่อีกครั้ง")
    return sorted(out, key=lambda x: [a for a, _ in ANGLES].index(x["angle"]))
