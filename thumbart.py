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
YELLOW, RED, WHITE, BLACK = "FFD400", "FF2D2D", "FFFFFF", "000000"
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


def compose(img: Path, out: Path, top: str = "", main: str = "", accent: str = "", banner: str = "",
            num: str = "", side: str = "left", brand: str = "", accent_color: str = "yellow",
            workdir: Path | None = None) -> Path:
    workdir = Path(workdir or out.parent)
    workdir.mkdir(parents=True, exist_ok=True)
    side = side if side in ("left", "right", "center") else "left"
    bg = _side_shade(CV._punch(_fit(img, side)), side)
    base = workdir / (out.stem + "_base.png")
    bg.save(base)
    acc = ACCENTS.get(accent_color, YELLOW)
    if side == "center":
        cx, an, maxw = W // 2, 5, W * 0.9
    else:
        cx, an, maxw = (int(W * 0.035) if side == "left" else int(W * 0.965)), (4 if side == "left" else 6), W * 0.6
    tilt = "\\frz4" if side != "right" else "\\frz-4"
    ev = []
    heavy = CV._heavy()
    # ขนาดตัวอักษร: หัวข้อยักษ์ใหญ่สุดที่พอดีความกว้าง
    ms = int(min(H * 0.34, maxw / (_vlen(main) * 0.92))) if main else 0
    ts = int(min(H * 0.105, maxw / (_vlen(top) * 0.95))) if top else 0
    bs = int(min(H * 0.085, maxw / ((_vlen(banner) + (_vlen(num) * 0.5 if num else 0)) * 0.95))) if banner else 0
    y = H - int(H * 0.06)
    if banner:  # แถบเหลือง เอียง · ตัวเลขแดงตัวใหญ่
        b = P.ass_text(banner)
        if num and num in banner:
            n = P.ass_text(num)
            i = b.find(n)
            b = (b[:i] + "{\\c" + P._ass_color(RED) + "&\\fs" + str(int(bs * 1.55)) + "}" + n
                 + "{\\c" + P._ass_color(BLACK) + "&\\fs" + str(bs) + "}" + b[i + len(n):])
        yb = y - int(bs * 0.75)
        ev.append(CV._ev("Box", b, f"\\an{an}\\pos({cx + (14 if side == 'left' else -14 if side == 'right' else 0)},{yb})"
                                   f"\\fs{bs}{heavy}{tilt}\\i1\\bord{int(bs * 0.28)}\\c&H000000&", layer=2))
        y = yb - int(bs * (1.0 if not num else 1.25))
    if main:
        ym = y - int(ms * 0.45)
        ev.append(CV._ev("Hook", _accent(main, accent, acc, WHITE),
                         f"\\an{an}\\pos({cx},{ym})\\fs{ms}{heavy}{tilt}\\i1\\bord{max(8, int(ms * 0.09))}"
                         f"\\shad{max(5, int(ms * 0.07))}\\4c&H000000&", layer=3))
        y = ym - int(ms * 0.55)
    if top:
        yt = max(int(ts * 0.7), y - int(ts * 0.45))
        ev.append(CV._ev("Hook", P.ass_text(top),
                         f"\\an{an}\\pos({cx + (10 if side == 'left' else -10 if side == 'right' else 0)},{yt})"
                         f"\\fs{ts}{heavy}{tilt}\\i1\\bord{max(5, int(ts * 0.1))}\\shad{max(3, int(ts * 0.06))}", layer=3))
    if brand:  # ชื่อช่องตัวเล็กมุมบน (ฝั่งข้อความ)
        bsz = int(H * 0.042)
        ev.append(CV._ev("Brand", P.ass_text(brand),
                         f"\\an{7 if side != 'right' else 9}\\pos({int(W * 0.03) if side != 'right' else int(W * 0.97)},{int(H * 0.035)})\\fs{bsz}"))
    ass = workdir / (out.stem + ".ass")
    CV._ass(W, H, ev, ass)
    try:
        P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", base.name, "-vf", P.ass_filter(ass.name),
               "-frames:v", "1", "-q:v", "2", str(out.resolve())], cwd=workdir)
    finally:
        base.unlink(missing_ok=True)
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
                     + (f', where "{num}" is much bigger in red with a white outline' if num else ""))
    if brand:
        lines.append(f'4) tiny channel name "{brand}" in a top corner, small and subtle')
    return (f"{base} Composition: main characters large on the {'right' if side == 'left' else 'left' if side == 'right' else 'upper'} "
            f"part, text block on the {where}.\n"
            "Add this EXACT text, typography like a viral Thai YouTube thumbnail (Kanit-style heavy Thai font):\n"
            + "\n".join(lines) +
            "\nSpell the Thai text exactly as written, character by character — do not change, translate or add any words. "
            "No other text, no logos, no watermark. 16:9, 1280x720.")
