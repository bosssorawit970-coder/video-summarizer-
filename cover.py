"""
ภาพปกคลิปแบบดึงสายตา (สไตล์ปก YouTube/TikTok)
  • ข้อความสั้นกระแทก 2-6 คำ (AI คิดจากชื่อ/สรุป หรือผู้ใช้พิมพ์เอง) ตัวใหญ่ ขอบดำหนา คำเด่นสีเหลือง
  • แบบ "ป๊อป": ตัดตัวเด่นออกมาใส่ขอบขาว ลอยเหนือฉากหลังที่มืด/เบลอลง
  • แบบ "ตัวหนา": ภาพเต็ม สีจัด + แถบไล่เงาให้อ่านง่าย · แบบ "แถบสี": ข้อความบนแถบสีเอียง
  • ทำ 3 แบบจากคนละเฟรม ให้ผู้ใช้เลือก
ภาพประกอบด้วย PIL · ตัวหนังสือไทยวาดด้วย libass (จัดสระ/วรรณยุกต์ไทยถูกต้องทุกเครื่อง)
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import pipeline as P

COVER_PROMPT = """คุณเป็นนักออกแบบปกคลิปสั้น (YouTube Shorts / TikTok) ที่ทำให้คนหยุดเลื่อนแล้วกดดู
ชื่อคลิป: {title}
เนื้อหาโดยย่อ: {summary}

เขียน "ข้อความบนปก" ภาษาไทย 2-6 คำ (ไม่เกิน 22 ตัวอักษร) ที่สั้น กระแทก ชวนสงสัย
ไม่ต้องซ้ำชื่อคลิปทั้งหมด (เช่น "แฝดแต่ลายนิ้วมือไม่เหมือน?!", "ภารกิจสุดป่วน!", "ตัวใหญ่ผิดปกติ!")
และเลือก "คำเด่น" 1 คำจากข้อความนั้น (คำที่สำคัญที่สุด จะเป็นสีเหลือง)
ห้ามใส่อีโมจิ ห้ามโกหกหรือเกินจริงจากเนื้อหา
ต้องเป็นวลีภาษาไทยที่คนอ่านแล้วเข้าใจทันทีและถูกไวยากรณ์ ห้ามเอาคำมาต่อกันจนความหมายเพี้ยน
(ผิด: "เลือดยักษ์สีฟ้า" → ถูก: "เลือดเป็นสีฟ้า?!" หรือ "หัวใจ 3 ดวง!") ถ้าเนื้อหามีตัวเลขเด่น ให้ใส่ตัวเลขในข้อความ

แล้วแบ่งข้อความเดียวกันนั้นเป็น "lines" 2-3 บรรทัดสั้นๆ (บรรทัดละไม่เกิน 11 ตัวอักษร ไม่ผ่ากลางคำหรือกลางชื่อ)
บรรทัดสุดท้าย = จุดที่คนตกใจ/อยากรู้ที่สุด ต้องสั้นที่สุด เช่น ["ท่าแปลงร่าง", "เกิดเพราะ", "ขาหัก!"]

ตอบเป็น JSON อย่างเดียว: {{"text": "...", "accent": "...", "lines": ["...", "..."]}}"""

YELLOW, RED, WHITE = "FFD400", "FF3B30", "FFFFFF"
LINES: dict = {}   # {ข้อความปกล่าสุด: [บรรทัดที่ AI แบ่งให้]}


# ───────────────────────── ข้อความบนปก ─────────────────────────

def cover_text(title: str, summary: str = "", provider: str = "gemini", script: str = "") -> tuple[str, str]:
    """(ข้อความบนปก, คำเด่น) — AI ใช้ไม่ได้/เขียนคนละเรื่องกับบท → ประโยคแรกของบท หรือตัดจากชื่อคลิป"""
    import thname as TN
    title = P.clean_text(title or "")
    body = f"{title}\n{summary}\n{script}"
    if provider and provider != "none":
        try:
            d = P._parse_json(P.ask_ai(provider, COVER_PROMPT.format(title=title, summary=P.clean_text(summary or "")[:500])))
            t = P.clean_text(str(d.get("text") or ""))
            t = TN.right(t, script or body)
            if 2 <= len(t) <= 40 and (TN.copied(t, COVER_PROMPT, body) or not TN.related(t, body)):
                print(f"ข้อความปก \"{t}\" ไม่เกี่ยวกับบท → ใช้ประโยคแรกของบทแทน")
            elif 2 <= len(t) <= 40:
                a = P.clean_text(str(d.get("accent") or ""))
                LINES.clear()
                LINES.update({t: [P.clean_text(str(x)) for x in d.get("lines") or [] if str(x).strip()][:4]})
                return t, (a if a and a in t else "")
        except Exception as e:
            print("AI คิดข้อความปกไม่ได้ ใช้ชื่อคลิปแทน:", e)
    # ไม่มี AI: เอาท่อนแรกของชื่อ (ตัดที่เครื่องหมาย/เว้นวรรค) ไม่เกิน ~22 ตัว
    first = P.clean_text(re.split(r"\n|(?<=[!?！？…])", (script or "").strip())[0]).strip(" .…")
    if 6 <= len(first) <= 38:
        return first, ""
    part = re.split(r"[!?！？:|—–\-,]| {2,}", title)[0].strip() or title
    if len(part) > 24:
        words, out = part.split(" "), ""
        for w in words:
            if len(out) + len(w) > 22:
                break
            out = (out + " " + w).strip()
        part = out or part[:22]
    return part, ""


def tag_from_top(top: str) -> str:
    """ข้อความหัวเรื่อง "Soul Eater | ตอนที่ 3" → ป้ายเล็ก "Soul Eater ตอนที่ 3" """
    return " ".join(x.strip() for x in re.split(r"\s*\|\s*", top or "") if x.strip())[:40]


def _tokens(text: str) -> list[str]:
    try:
        from pythainlp.tokenize import word_tokenize
        try:  # ชื่อเฉพาะที่พจนานุกรมไม่รู้จัก ("ก็อตซิลล่า") ต้องไม่ถูกผ่ากลางคำ
            trie, known = P._sub_dict()
            return [t for t in P._join_broken(word_tokenize(text, engine="newmm", keep_whitespace=True, custom_dict=trie), known) if t]
        except Exception:
            return [t for t in word_tokenize(text, keep_whitespace=True) if t]
    except Exception:  # ไม่มีตัวตัดคำ: แยกทีละพยางค์คร่าวๆ โดยไม่ผ่ากลางสระ/วรรณยุกต์ · คำอังกฤษ/ตัวเลขไม่ผ่ากลาง
        if re.search(r"[A-Za-z0-9]", text):
            parts = re.findall(r"[A-Za-z0-9][A-Za-z0-9.,:!?'’\-]*|\s+|[^A-Za-z0-9\s]+", text)
            res = []
            for prt in parts:
                res += [prt] if re.match(r"[A-Za-z0-9]|\s", prt) else _tokens_th(prt)
            return res
        return _tokens_th(text)


def _tokens_th(text: str) -> list[str]:
    if True:
        out = []
        for ch in text:
            if out and (re.match(r"[\u0E31\u0E33-\u0E3A\u0E45\u0E46\u0E47-\u0E4E]", ch)
                        or re.match(r"[\u0E40-\u0E44]$", out[-1])):
                out[-1] += ch
            elif out and ch in "\u0E30\u0E32":  # ะ า ไม่ขึ้นต้นพยางค์ → ติดตัวหน้า
                out[-1] += ch
            else:
                out.append(ch)
        merged = []  # ตัวสะกด (ด ใน ยึด, ก ใน มาก) ติดพยางค์หน้า ไม่ให้ขึ้นบรรทัดใหม่แยก
        for k, t in enumerate(out):
            nxt = out[k + 1] if k + 1 < len(out) else ""
            if (merged and re.fullmatch(r"[\u0E01-\u0E2E]", t)
                    and re.search(r"[\u0E30-\u0E3A\u0E47-\u0E4E]$", merged[-1])
                    and not nxt.startswith(("\u0E30", "\u0E32", "\u0E33"))):
                merged[-1] += t
            else:
                merged.append(t)
        return merged


def _lines(text: str, per_line: int, accent: str = "", space: bool = True) -> list[str]:
    """ตัดบรรทัดตามคำ ไม่ตัดกลางคำเด่น · บรรทัดยาวพอๆ กัน"""
    part = text.split()
    if space and 2 <= len(part) <= 3 and max(map(_vis_len, part)) <= per_line * 1.9 and (" " not in accent.strip()):  # มีเว้นวรรคอยู่แล้ว → ขึ้นบรรทัดตรงวรรค ไม่ผ่ากลางชื่อ
        k = next((q for q, x in enumerate(part) if accent and x.find(accent) > 0), -1)
        if len(part) == 2 and k >= 0:  # คำเด่นขึ้นบรรทัดของตัวเอง
            a = part[k].index(accent)
            part[k:k + 1] = [part[k][:a], part[k][a:]]
        return part
    if accent and accent in text:
        a = text.index(accent)
        toks = _tokens(text[:a]) + [accent] + _tokens(text[a + len(accent):])
    else:
        toks = _tokens(text)
    total = _vis_len(text)
    n = max(1, min(3, -(-total // per_line)))
    target = total / n
    lines, cur = [], ""
    for t in toks:
        if cur and _vis_len(cur + t) > target * 1.15 and len(lines) < n - 1:
            lines.append(cur.strip())
            cur = t.lstrip()
        else:
            cur += t
    if cur.strip():
        lines.append(cur.strip())
    return lines[:3]


def _vis_len(s: str) -> int:
    return len(re.sub(r"[ัิ-ฺ็-๎]", "", s))


def stack_lines(text: str, accent: str = "", lines: list | None = None) -> list[str]:
    """ปกแบบบล็อกเอียง: 1-3 บรรทัด บรรทัดสุดท้าย = คำกระแทก (เหลือง ตัวใหญ่สุด)"""
    flat = lambda s: re.sub(r"\s+", "", s)
    ls = [x.strip() for x in lines or [] if x and x.strip()]
    if 2 <= len(ls) <= 3 and flat("".join(ls)) == flat(text) and max(map(_vis_len, ls)) <= 14:
        return ls
    t = text.strip()
    a = t.rfind(accent) if accent else -1
    if a > 0 and not re.sub(r"[\s!?！？.…]", "", t[a + len(accent):]):  # คำเด่นอยู่ท้ายอยู่แล้ว
        head, last = t[:a].strip(), t[a:].strip()
        n = _vis_len(head)
        return ([head] if n <= 11 else _lines(head, max(7, -(-n // 2)), "")[:2]) + [last]
    ls = _lines(t, max(6, -(-_vis_len(t) // 3)), accent)
    if len(ls) > 2 and _vis_len(ls[0]) <= 3 and _vis_len(ls[0] + ls[1]) <= 15:  # "26" ไม่ลอยอยู่บรรทัดเดียว
        ls = [ls[0] + (" " if f"{ls[0]} {ls[1]}" in t else "") + ls[1]] + ls[2:]
    return ls if ls else [t]


# ───────────────────────── ภาพ ─────────────────────────

def grab_frame(src: Path, t: float, out: Path) -> Path:
    P.run(["ffmpeg", "-y", "-hide_banner", "-ss", f"{max(0.0, t):.3f}", "-i", str(src), "-frames:v", "1", str(out)])
    return out


def _cover_fit(im, W: int, H: int):
    from PIL import Image, ImageOps
    return ImageOps.fit(im.convert("RGB"), (W, H), Image.LANCZOS, centering=(0.5, 0.42))


def _stack_bg(img_path: Path, W: int, H: int, box: list | None = None):
    """ตัวเด่นอยู่ครึ่งบน ข้อความอยู่ครึ่งล่างบนพื้นไล่ดำ"""
    import numpy as np
    from PIL import Image, ImageEnhance, ImageOps
    try:
        if box and len(box) == 4 and box[2] > box[0] and box[3] > box[1]:  # กรอบตัวเด่นที่ AI ดูภาพไว้แล้ว · เล็งช่วงหัว
            fx, fy = (box[0] + box[2]) / 2, box[1] + min(.3, (box[3] - box[1]) * .3)
        else:
            import story as ST
            fx, fy = ST.focus_of(img_path)
    except Exception:
        fx, fy = .5, .42
    im = Image.open(img_path).convert("RGB")
    w, h = im.size
    cw, ch = min(w, h * W / H), min(h, w * H / W)
    at = lambda f, full, cut: 0.5 if full - cut < 1 else min(1.0, max(0.0, (f * full - cut / 2) / (full - cut)))
    cx, cy = at(fx, w, cw), at(fy, h, ch)
    im = ImageOps.fit(im, (W, H), Image.LANCZOS, centering=(cx, cy))
    y = (fy * h - (h - ch) * cy) / ch                     # จุดเด่นอยู่ตรงไหนของปกแล้ว
    up = int(max(0.0, min(.18, y - .33)) * H)             # ต่ำไป → เลื่อนภาพขึ้น (ที่ว่างล่างมืดอยู่แล้ว)
    a = np.asarray(ImageEnhance.Color(ImageEnhance.Contrast(im).enhance(1.1)).enhance(1.08), np.float32)
    if up:  # ห้ามเลื่อนจนหัวขาด: ตัดได้เฉพาะแถบบนที่โล่ง (ท้องฟ้า/ผนัง)
        small = np.asarray(im.convert("L").resize((90, 160)), np.float32)
        e = np.abs(np.diff(small, axis=1)).mean(1)
        bare = next((q for q in range(160) if e[q] > max(3.0, e.mean() * .45)), 160)
        up = min(up, max(0, int((bare / 160 - .03) * H)))
    if up:
        a = np.vstack([a[up:], a[-up:][::-1]])
    g = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    a = a * (1 - .62 * np.clip((g - .44) / .22, 0, 1)) * (1 - np.clip((g - .80) / .09, 0, 1))
    return Image.fromarray(a.clip(0, 255).astype("uint8"))


def _punch(im):
    """สีจัด คมขึ้น (ปกที่ดึงสายตามักสีสดกว่าภาพจริง)"""
    from PIL import ImageEnhance, ImageFilter
    im = ImageEnhance.Contrast(im).enhance(1.15)
    im = ImageEnhance.Color(im).enhance(1.3)
    return im.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=3))


def _shade(im, top: float, bottom: float, strength: int = 200):
    """ไล่เงาดำจากขอบบน/ล่าง ให้ตัวหนังสืออ่านง่ายบนทุกภาพ"""
    import numpy as np
    from PIL import Image
    W, H = im.size
    y = np.linspace(0, 1, H)[:, None]
    a = np.zeros((H, 1))
    if top:
        a = np.maximum(a, np.clip(1 - y / top, 0, 1) ** 1.6)
    if bottom:
        a = np.maximum(a, np.clip((y - (1 - bottom)) / bottom, 0, 1) ** 1.6)
    mask = Image.fromarray((np.repeat(a, W, axis=1) * strength).astype("uint8"), "L")
    return Image.composite(Image.new("RGB", im.size, (0, 0, 0)), im, mask)


def _vignette(im, strength: int = 120):
    import numpy as np
    from PIL import Image
    W, H = im.size
    yy, xx = np.mgrid[0:H, 0:W]
    d = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    mask = Image.fromarray((np.clip(d - 0.65, 0, 1) / 0.6 * strength).clip(0, 255).astype("uint8"), "L")
    return Image.composite(Image.new("RGB", im.size, (0, 0, 0)), im, mask)


def _subject(img):
    """ตัดตัวเด่น (คน/ตัวละคร/สัตว์/ของ) ด้วย rembg → RGBA หรือ None"""
    try:
        import motion as MO
        fg, _ = MO._subject(img)
        return fg
    except Exception as e:
        print("ตัดตัวเด่นสำหรับปกไม่ได้:", e)
        return None


def _sticker(fg, W: int, H: int, vertical: bool):
    """ตัวเด่น + เงานุ่มเข้ม (ไม่มีขอบขาวแล้ว — บอสไม่ชอบ) → (RGBA ขนาด W×H)
    ตัดออกมาเป็นสี่เหลี่ยมทั้งแผ่น (ไม่ใช่ตัวคน) → None ใช้ปกแบบไม่ไดคัทแทน"""
    from PIL import Image, ImageFilter
    a = fg.getchannel("A")
    solid = a.point(lambda v: 255 if v > 100 else 0)
    bb = solid.getbbox()
    if not bb:
        return None
    area = sum(solid.crop(bb).point(lambda v: 1 if v else 0).getdata())
    if area / max(1, (bb[2] - bb[0]) * (bb[3] - bb[1])) > 0.86:  # เต็มกรอบเกือบหมด = ภาพสี่เหลี่ยม ไม่ใช่ตัวคน
        print("ไดคัทออกมาเป็นสี่เหลี่ยมทั้งแผ่น — ไม่ใช้ไดคัทบนปก")
        return None
    sub = fg.crop(bb)
    # ขยายให้ตัวเด่นใหญ่ (ปกที่ดีมีตัวเด่นใหญ่ชัด) — แนวตั้งสูง ~58% ของจอ, แนวนอนสูง ~85%
    tgt_h = H * (0.58 if vertical else 0.85)
    k = min(tgt_h / sub.height, W * (0.95 if vertical else 0.55) / sub.width)
    sub = sub.resize((max(1, int(sub.width * k)), max(1, int(sub.height * k))), Image.LANCZOS)
    pad = max(10, int(min(W, H) * 0.012))
    al = sub.getchannel("A").point(lambda v: 255 if v > 90 else 0)
    big = Image.new("L", (sub.width + pad * 4, sub.height + pad * 4), 0)
    big.paste(al, (pad * 2, pad * 2))
    outline = big.filter(ImageFilter.MaxFilter(pad * 2 + 1)).filter(ImageFilter.GaussianBlur(1.2))
    shadow = big.filter(ImageFilter.MaxFilter(pad * 2 + 1)).filter(ImageFilter.GaussianBlur(pad * 1.5))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    x = (W - big.width) // 2 if vertical else int(W * 0.98 - big.width)
    y = H - big.height + pad * 2  # ชิดขอบล่าง (ตัดช่วงล่างของตัวละครได้ ดูเป็นธรรมชาติ)
    layer.paste(Image.new("RGBA", big.size, (0, 0, 0, 190)), (x, y + pad), shadow)  # เงาเข้มนุ่มรอบตัว ให้เด้งจากฉากหลัง
    layer.paste(sub, (x + pad * 2, y + pad * 2), sub)
    return layer


# ───────────────────────── ตัวหนังสือ (libass) ─────────────────────────

def _ass(W: int, H: int, events: list[str], path: Path) -> None:
    font = P.thai_font()
    # ใช้ชื่อตระกูลฟอนต์เดียวกับซับ ("Kanit") แล้วขอความหนาด้วย \\b900 — ถ้าเรียก "Kanit Black" ตรงๆ
    # บางเครื่องหาไม่เจอ → libass ไปยืมฟอนต์อื่นทีละตัวอักษร ทำให้สระ/วรรณยุกต์จมหรือหาย
    big = font
    path.write_text(
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\n"
        f"PlayResX: {W}\nPlayResY: {H}\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Hook,{big},80,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,1,10,6,5,20,20,20,1\n"
        f"Style: Box,{big},80,&H00000000,&H00000000,{P._ass_color(YELLOW)},{P._ass_color(YELLOW)},1,0,0,0,100,100,0,0,3,18,0,5,20,20,20,1\n"
        f"Style: Tag,{font},40,&H00FFFFFF,&H00FFFFFF,{P._ass_color(RED)},{P._ass_color(RED)},1,0,0,0,100,100,0,0,3,14,0,5,20,20,20,1\n"
        f"Style: Brand,{font},34,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,3,2,5,20,20,20,1\n"
        "\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + "\n".join(events) + "\n", encoding="utf-8")


def _heavy() -> str:
    """ตัวหนาพิเศษถ้ามีไฟล์ Kanit Black (ไม่มี = ตัวหนาปกติ)"""
    return "\\b900" if (P.FONT_DIR / "Kanit-Black.ttf").exists() else ""


def _ev(style: str, text: str, tags: str, layer: int = 1) -> str:
    return f"Dialogue: {layer},0:00:00.00,0:00:05.00,{style},,0,0,0,,{{{tags}}}{text}"


def _hook_events(text: str, accent: str, W: int, H: int, style: str, cx: int, cy: int,
                 vertical: bool, max_w: float, accent_color: str) -> list[str]:
    """ข้อความหลัก 1-3 บรรทัด ตัวใหญ่สุดที่พอดีความกว้าง · คำเด่นเปลี่ยนสี"""
    per = 8 if vertical else 9
    lines = _lines(text, per, accent)
    longest = max(_vis_len(x) for x in lines) or 1
    was = max(_vis_len(x) for x in _lines(text, per, accent, False)) or 1
    longest = max(min(longest, was), longest / 1.4)  # ขึ้นบรรทัดตรงวรรค ตัวหนังสือไม่เล็กลงกว่าเดิม (ยังไม่ล้นขอบ)
    size = int(min(H * (0.11 if vertical else 0.21), max_w / (longest * 0.58)))
    size = max(int(H * 0.04), size)
    step = size * 1.12
    y0 = cy - step * (len(lines) - 1) / 2
    y0 = max(size * .7, min(y0, H * .97 - size * .6 - step * (len(lines) - 1)))  # สามบรรทัดบนปกแนวนอนเคยล้นขอบล่าง
    ev = []
    acc = P._ass_color(accent_color)
    for k, ln in enumerate(lines):
        t = P.ass_text(ln)
        if accent and accent in ln:
            t = t.replace(P.ass_text(accent), "{\\c" + acc + "&}" + P.ass_text(accent) + "{\\c&H00FFFFFF&}", 1)
        y = int(y0 + k * step)
        if style == "band":  # ตัวดำบนแถบเหลือง เอียงนิดๆ
            t = t.replace("{\\c" + acc + "&}", "{\\c" + P._ass_color(RED) + "&}").replace("{\\c&H00FFFFFF&}", "{\\c&H000000&}")
            ev.append(_ev("Box", t, f"\\an5\\pos({cx},{y})\\fs{size}{_heavy()}\\frz3\\bord{int(size * 0.22)}"))
        else:
            ev.append(_ev("Hook", t, f"\\an5\\pos({cx},{y})\\fs{size}{_heavy()}\\bord{max(6, int(size * 0.11))}"
                                     f"\\shad{max(3, int(size * 0.06))}" + ("\\frz2" if style == "bold" else "")))
    return ev, int(y0 - size * 0.6), int(y0 + step * (len(lines) - 1) + size * 0.6)


def _italic() -> Path | None:
    """Kanit Black Italic ตัวจริง (แยกโฟลเดอร์ ไม่ให้ซับ/ปกแบบอื่นหยิบไปใช้) · โหลดครั้งแรกครั้งเดียว ~190KB"""
    f = P.FONT_DIR / "cover" / "Kanit-BlackItalic.ttf"
    if f.exists():
        return f
    try:
        import urllib.request
        f.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen("https://github.com/google/fonts/raw/main/ofl/kanit/Kanit-BlackItalic.ttf", timeout=12) as r:
            b = r.read()
        if len(b) > 50000:
            tmp = f.with_suffix(".tmp")
            tmp.write_bytes(b)
            tmp.replace(f)
            return f
    except Exception as e:
        print("โหลดฟอนต์ตัวเอียงสำหรับปกไม่ได้ ใช้ตัวหนาเอียงจำลองแทน:", str(e)[-100:])
    return None


def _stack_events(lines: list[str], W: int, H: int, font: Path | None) -> tuple[list[str], int]:
    """ข้อความบล็อกเอียงขึ้น 4° : บรรทัดบนขาว บรรทัดสุดท้ายเหลืองใหญ่สุด ขอบดำหนา (แบบปกไรเดอร์ที่บอสเลือก 2 ม.ค. 70)"""
    from PIL import ImageFont
    ff = font or P.FONT_DIR / "Kanit-Black.ttf"
    try:
        F = ImageFont.truetype(str(ff), 200)
        up, dn = F.getmetrics()
        em = (up + dn) / 200                               # libass นับขนาดฟอนต์เป็นความสูงบรรทัด
        wid = lambda s: max(F.getlength(re.sub(r"[ัิ-ฺ็-๎]", "", s)) / 200, .5)
    except Exception:
        em, wid = 1.495, lambda s: max(_vis_len(s) * .62, .5)
    room = W * .875                                       # เผื่อขอบดำ + ตัวเอียง ไม่ล้นจอ
    k = H / 1920
    top = min([182 * k] + [room / wid(x) for x in lines[:-1]])
    last = min(238 * k, room / wid(lines[-1]))
    if len(lines) > 1:
        last = max(min(last, top * 1.32), min(last, top)) # ใหญ่กว่าบรรทัดบน แต่ไม่โดดจนเสียทรง
    size = [top] * (len(lines) - 1) + [last]
    ys = [1490 * k if len(lines) > 1 else 1330 * k]
    for q in range(len(lines) - 2, -1, -1):
        tall = bool(re.search(r"[ัิ-ื][่-๋]|[่-๋]ำ|[ปฝฟ][ิ-ื]?[่-๋]", lines[q + 1]))   # วรรณยุกต์ซ้อนสองชั้น (น้ำ ที่ นี้) → เผื่อที่ ไม่ชนบรรทัดบน
        low = bool(re.search(r"[ุูฐญฏฎ]", lines[q]))
        ys.insert(0, ys[0] - .56 * (size[q] + size[q + 1]) - (.15 * size[q + 1] if tall else 0) - (.08 * size[q] if low else 0))
    ev, red = [], P._ass_color("FF0000") + "&"
    for t, s, y, col in zip(lines, size, ys, ["00FF00"] * (len(lines) - 1) + ["0000FF"]):   # สีรหัส: แดง = ขอบดำ · เขียว = ขาว · น้ำเงิน = เหลือง (ลงสีจริงใน _stack_paint)
        tag = f"\\an5\\pos({W // 2},{int(y)})\\fs{s * em:.0f}\\frz4" + ("\\b900\\i1" if font else f"{_heavy()}\\i1")
        b = max(6, int(s * .143))
        ev.append(_ev("Hook", P.ass_text(t), f"{tag}\\bord{b}\\shad{max(3, int(s * .05))}\\4a&H40&\\1c{red}\\3c{red}\\4c{red}", 1))   # ขอบดำอยู่ชั้นล่างทุกบรรทัด ไม่ทับตัวหนังสือบรรทัดข้างๆ
        ev.append(_ev("Hook", P.ass_text(t), f"{tag}\\bord0\\shad0\\1c{P._ass_color(col)}&", 2))
    return ev, int(ys[0] - size[0] * .75)


def _stack_paint(bg, ev: list[str], W: int, H: int, font: Path | None, stem: Path):
    """libass วาดแค่รูปทรงบนพื้นดำ → ลงสีเองด้วย numpy (ffmpeg บางรุ่นบีบช่วงสีของตัวหนังสือ เหลืองหม่น ขอบดำเป็นเทา)"""
    import numpy as np
    from PIL import Image
    ass, png, blk = stem.with_suffix(".ass"), stem.with_suffix(".png"), stem.with_name(stem.name + "0.png")
    _ass(W, H, ev, ass)
    Image.new("RGB", (W, H)).save(blk)
    vf = f"ass=filename={ass.name}:shaping=complex:fontsdir={P._ff_path(font.parent)}" if font else P.ass_filter(ass.name)
    P.run(["ffmpeg", "-y", "-hide_banner", "-i", blk.name, "-vf", "format=rgb24," + vf + ",format=rgb24", "-frames:v", "1", png.name], cwd=stem.parent)
    m = np.asarray(Image.open(png).convert("RGB"), np.float32)
    k = []
    for c in range(3):                                     # ช่วงสีถูกบีบเป็น 16-235 → ยืดกลับ
        x, other = m[..., c], m[..., (c + 1) % 3] if c == 2 else m[..., 2 if c == 0 else 0]
        hi = float(x.max())
        full = other >= max(60.0, float(other.max()) * .97)
        lo = float(np.median(x[full])) if full.any() else 0.0
        k.append(np.clip((x - lo) / (hi - lo), 0, 1) if hi - lo > 60 else np.zeros_like(x))
    if max(float(q.max()) for q in k) < .5:
        raise RuntimeError("ไม่มีตัวหนังสือออกมา")
    r, g, b = (q[..., None] for q in k)
    a = np.asarray(bg.convert("RGB"), np.float32) * np.clip(1 - r - g - b, 0, 1) + 255 * g + np.array([255, 225, 74], np.float32) * b
    return Image.fromarray(a.clip(0, 255).astype("uint8"))


def compose(img_path: Path, out: Path, W: int, H: int, text: str, accent: str = "", tag: str = "",
            brand: str = "", style: str = "bold", accent_color: str = YELLOW, workdir: Path | None = None,
            mascot: Path | None = None, lines: list | None = None, box: list | None = None) -> str:
    """ทำปก 1 ภาพ คืนแบบที่ใช้จริง (pop ตัดตัวเด่นไม่ได้ → bold)"""
    from PIL import Image, ImageFilter
    workdir = Path(workdir or out.parent)
    vertical = H > W
    if style == "stack":
        bg, layer = _stack_bg(img_path, W, H, box), None
    else:
        src = Image.open(img_path).convert("RGB")
        bg = _punch(_cover_fit(src, W, H))
    layer = None
    if style == "pop":
        fg = _subject(_cover_fit(src, W, H))
        layer = _sticker(fg, W, H, vertical) if fg is not None else None
        if layer is None:
            style = "bold"
        else:  # ฉากหลังมืด+เบลอลง ให้ตัวเด่นเด้งออกมา
            from PIL import ImageEnhance
            bg = ImageEnhance.Brightness(bg.filter(ImageFilter.GaussianBlur(6))).enhance(0.6)
    if style != "stack":
        if vertical:
            bg = _shade(bg, 0.5, 0.18, 210)
        else:
            bg = _shade(bg, 0, 0.55, 220) if style != "pop" else bg
        bg = _vignette(bg)
    if layer is not None:
        bg = bg.convert("RGBA")
        bg.alpha_composite(layer)
        bg = bg.convert("RGB")
    if mascot:  # มาสคอตประจำช่อง ติดมุมปก
        try:
            import mascot as MS
            bg = bg.convert("RGBA")
            bg.alpha_composite(MS.sticker_layer(mascot, W, H, vertical))
            bg = bg.convert("RGB")
        except Exception as e:
            print("ใส่มาสคอตบนปกไม่ได้:", e)
    base = workdir / (out.stem + "_base.png")
    bg.save(base)
    # ตำแหน่งข้อความ: แนวตั้ง = ช่วงบน (ตัวเด่นอยู่ล่าง) · แนวนอน = ครึ่งซ้าย (ตัวเด่นขวา) หรือด้านล่าง
    if vertical:
        cx, cy, max_w = W // 2, int(H * 0.21), W * 0.92
    elif style == "pop":
        cx, cy, max_w = int(W * 0.29), int(H * 0.52), W * 0.56
    else:
        cx, cy, max_w = W // 2, int(H * 0.7), W * 0.94
    if style == "stack":
        ev, top_y = _stack_events(stack_lines(text, accent, lines), W, H, font := _italic())
        try:
            bg = _stack_paint(bg, ev, W, H, font, workdir / (out.stem + "_t"))
        except Exception as e:
            print("ปกแบบบล็อกเอียงลงตัวหนังสือไม่ได้ ใช้แบบตัวหนาแทน:", str(e)[-200:])
            return compose(img_path, out, W, H, text, accent, tag, brand, "bold", accent_color, workdir, mascot)
        ev = []
        bg.save(base)
        if not tag and not brand:
            bg.save(out, quality=93, subsampling=0)
            return style
    else:
        ev, top_y, bot_y = _hook_events(text, accent, W, H, style, cx, cy, vertical, max_w, accent_color)
    if tag:  # ป้ายแดงเล็กเหนือข้อความหลัก (เช่น ชื่อเรื่อง/ตอน)
        ts = int(H * (0.03 if vertical else 0.065))
        ev.append(_ev("Tag", P.ass_text(tag), f"\\an2\\pos({cx},{max(ts + 20, top_y - int(ts * 0.6))})\\fs{ts}\\bord{int(ts * 0.35)}"))
    if brand:
        bs = int(H * (0.022 if vertical else 0.04))
        ev.append(_ev("Brand", P.ass_text(brand), f"\\an2\\pos({W // 2},{int(H * 0.97)})\\fs{bs}"))
    ass = workdir / (out.stem + ".ass")
    _ass(W, H, ev, ass)
    vf = P.ass_filter(ass.name)
    try:
        P.run(["ffmpeg", "-y", "-hide_banner", "-i", base.name, "-vf", vf,
               "-frames:v", "1", "-q:v", "2", str(out.resolve())], cwd=workdir)
    except RuntimeError:  # ไม่มี libass → ปกไม่มีตัวหนังสือ ก็ยังดีกว่าไม่มี
        bg.save(out, quality=92)
    return style


def parse_user_text(s: str) -> tuple[str, str]:
    """ข้อความปกที่ผู้ใช้พิมพ์: ครอบคำเด่นด้วย *ดอกจัน* เช่น "ภารกิจ*สุดป่วน*!" """
    s = (s or "").strip()
    m = re.search(r"\*([^*]+)\*", s)
    return P.clean_text(s.replace("*", "")), (P.clean_text(m.group(1)) if m else "")


def make_covers(images: list[Path], outs: list[Path], W: int, H: int, text: str, accent: str,
                tag: str, brand: str, workdir: Path, mascot: Path | None = None, lines: list | None = None, boxes: dict | None = None) -> list[Path]:
    """ทำปก 3 แบบ (คนละเฟรม/คนละสไตล์) — อย่างน้อย 1 แบบสำเร็จก็พอ"""
    # ไม่ใช้แบบไดคัท (pop) บนปกแล้ว — ภาพวาด/การ์ตูนตัดออกมาลอยๆ ไม่สวย บอสขอเอาออก · ใช้ภาพเต็ม 3 แบบแทน
    styles = [("bold", YELLOW), ("band", YELLOW), ("bold", "FF5A36")]
    if H > W:  # คลิปสั้น: แบบแรก = บล็อกเอียงแบบปกไรเดอร์ (บอสเลือก 2 ม.ค. 70) · ปกแนวนอนคงเดิม
        styles = [("stack", YELLOW)] + styles[:2]
    made = []
    for k, (img, out) in enumerate(zip(images, outs)):
        st, col = styles[k % len(styles)]
        try:
            compose(img, out, W, H, text, accent, tag, brand, st, col, workdir, mascot, lines, (boxes or {}).get(Path(img).name))
            made.append(out)
        except Exception as e:
            print(f"ทำปกแบบที่ {k + 1} ไม่ได้:", str(e)[-300:])
    return made


def choose(job_dir: Path, n: int) -> bool:
    """ผู้ใช้เลือกปกแบบที่ n → เป็น thumb.jpg"""
    f = job_dir / f"cover_{n}.jpg"
    if not f.exists():
        return False
    shutil.copyfile(f, job_dir / "thumb.jpg")
    return True
