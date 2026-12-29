"""
มาสคอตประจำช่อง: ตัวการ์ตูนของผู้ใช้ ลอยอยู่มุมจอตลอดคลิป + ติดบนภาพปก (ให้คนจำช่องได้)
  • อัปรูปพื้นขาว/พื้นเรียบได้ — ลบพื้นหลังที่ต่อกับขอบภาพให้เอง (สีขาวด้านในตัวการ์ตูนไม่หาย)
  • ในคลิป: เลื่อนเข้ามาตอนต้นคลิป แล้วโยกขึ้นลงเบาๆ ตลอด (ไม่บังเนื้อหา)
"""
from __future__ import annotations

import re
from pathlib import Path

import pipeline as P
import puppet as PU

# ชุดมาสคอตหลายท่า (โฟลเดอร์/ไฟล์ .zip): ตั้งชื่อไฟล์ขึ้นต้นด้วยอารมณ์ เช่น shock_scared.png, happy_party.png
# อารมณ์ตรงกับอารมณ์ฉาก: hook calm info exciting shock sad happy (อื่นๆ = other)
MOODS = ("hook", "calm", "info", "exciting", "shock", "sad", "happy")
FALLBACK = {"hook": ["shock", "exciting", "happy"], "calm": ["info", "happy"], "info": ["calm"],
            "exciting": ["happy", "hook"], "shock": ["hook", "sad"], "sad": ["calm"], "happy": ["exciting", "calm"]}

POSITIONS = {"top_right": "มุมขวาบน", "bottom_left": "มุมซ้ายล่าง", "bottom_right": "มุมขวาล่าง",
             "stand": "ยืนบนเงาซับ (ซ้ายล่าง)", "big": "ตัวใหญ่ครึ่งล่าง"}


def _main_only(im):
    """เก็บเฉพาะชิ้นที่ใหญ่ที่สุด (ตัวการ์ตูน) — ลบของประกอบที่ลอยแยกอยู่รอบๆ เช่น หลอดไฟ เครื่องหมาย ! ?"""
    import numpy as np
    from PIL import Image
    a = np.asarray(im.getchannel("A")) > 40
    k = max(1, max(a.shape) // 320)  # วิเคราะห์บนภาพย่อ (เร็ว ไม่ต้องใช้ไลบรารีเพิ่ม)
    small = a[::k, ::k]
    h, w = small.shape
    lab = np.zeros((h, w), np.int32)
    sizes, n = {}, 0
    for y0 in range(h):
        for x0 in range(w):
            if small[y0, x0] and not lab[y0, x0]:
                n += 1
                stack, cnt = [(y0, x0)], 0
                lab[y0, x0] = n
                while stack:
                    y, x = stack.pop()
                    cnt += 1
                    for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                        if 0 <= yy < h and 0 <= xx < w and small[yy, xx] and not lab[yy, xx]:
                            lab[yy, xx] = n
                            stack.append((yy, xx))
                sizes[n] = cnt
    if len(sizes) < 2:
        return im
    keep = max(sizes, key=sizes.get)
    mask = Image.fromarray(((lab == keep) * 255).astype("uint8"), "L")
    from PIL import ImageFilter
    mask = mask.resize((mask.width * k, mask.height * k), Image.NEAREST).crop((0, 0, im.width, im.height))
    full = Image.new("L", im.size, 0)
    full.paste(mask, (0, 0))
    full = full.filter(ImageFilter.MaxFilter(2 * k + 1))  # กันขอบตัวโดนกินจากการย่อ
    alpha = Image.fromarray(np.minimum(np.asarray(im.getchannel("A")), np.asarray(full)).astype("uint8"), "L")
    im = im.copy()
    im.putalpha(alpha)
    return im


def prepare(src: Path, out: Path, main_only: bool = False) -> Path:
    """รูปมาสคอต → PNG พื้นใส ตัดขอบว่าง (ถ้ารูปมีพื้นใสอยู่แล้วใช้ตามเดิม)
    main_only: ลบของประกอบที่ลอยแยกจากตัว (หลอดไฟ เครื่องหมาย ฯลฯ)"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGBA")
    im.thumbnail((1200, 1200))
    a = np.asarray(im.getchannel("A"))
    if (a < 250).mean() < 0.02:  # ไม่มีพื้นใส → เทสีจากขอบภาพ หาพื้นหลังที่ต่อกับขอบ
        rgb = im.convert("RGB")
        mark = (255, 0, 255)
        w, h = rgb.size
        seeds = [(x, y) for x in range(0, w, max(1, w // 16)) for y in (0, h - 1)] + \
                [(x, y) for y in range(0, h, max(1, h // 16)) for x in (0, w - 1)]
        # สีพื้นหลัง = สีที่มุมภาพ · เทสีเฉพาะจุดบนขอบที่เป็นสีพื้น (ตัวการ์ตูนชนขอบภาพ เช่น ฮู้ดดำชนขอบล่าง
        # → ห้ามเริ่มเทจากตรงนั้น ไม่งั้นทั้งฮู้ดกลายเป็นพื้นใส)
        corners = [rgb.getpixel(c) for c in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
        bgc = tuple(sorted(c[k] for c in corners)[1] for k in range(3))
        for sx, sy in seeds:
            px = rgb.getpixel((sx, sy))
            if px != mark and max(abs(px[k] - bgc[k]) for k in range(3)) <= 40:
                ImageDraw.floodfill(rgb, (sx, sy), mark, thresh=40)
        arr = np.asarray(rgb)
        bg = (arr[..., 0] == 255) & (arr[..., 1] == 0) & (arr[..., 2] == 255)
        alpha = Image.fromarray(np.where(bg, 0, 255).astype("uint8"), "L")
        alpha = alpha.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.8))
        im.putalpha(alpha)
    if main_only:
        im = _main_only(im)
    bb = im.getchannel("A").point(lambda v: 255 if v > 20 else 0).getbbox()
    if bb:
        im = im.crop(bb)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
    return out


def load_pack(path: Path | None) -> dict[str, list[Path]]:
    """มาสคอต 1 ไฟล์ → {"*": [ไฟล์]} · โฟลเดอร์ชุดท่า → {อารมณ์: [ไฟล์...]}"""
    if not path:
        return {}
    path = Path(path)
    if path.is_file():
        return {"*": [path]}
    if PU.is_puppet(path):  # 🐷 มาสคอตขยับได้ (หุ่นเชิด): วางทั้งคลิปทีเดียวตอนท้าย · จุดที่ต้องการรูปเดียวใช้ภาพนิ่ง
        try:
            return {"*": [PU.poster(path)]}
        except Exception as e:
            print("🐷 เปิดชุดมาสคอตขยับไม่ได้:", str(e)[-200:])
            return {}
    pack: dict[str, list[Path]] = {}
    for f in sorted(path.glob("*.png")):
        if re.search(r"_(talk|blink|talk_blink)$", f.stem, re.I):  # ภาพปากเปิด/หลับตา = ส่วนของท่าหลัก ไม่ใช่ท่าใหม่
            continue
        mood = f.stem.split("_")[0].lower()
        pack.setdefault(mood if mood in MOODS else "other", []).append(f)
    return pack


def pick(pack: dict, mood: str, i: int = 0) -> Path | None:
    """ท่าที่ตรงอารมณ์ฉาก (หลายท่า → วนใช้ตามลำดับฉาก ไม่ซ้ำติดกัน)"""
    if not pack:
        return None
    if "*" in pack:
        return pack["*"][0]
    for m in [mood] + FALLBACK.get(mood, []):
        if pack.get(m):
            return pack[m][i % len(pack[m])]
    allf = [f for v in pack.values() for f in v]
    return allf[i % len(allf)] if allf else None


def is_pack(path: Path | None) -> bool:
    return bool(path) and Path(path).is_dir() and not PU.is_puppet(path)


# ประโยคที่เป็นความเห็นของเรา (ใช้ "โผล่เฉพาะตอนให้ความเห็น")
VIEW = re.compile(
    r"(?<!ที่)(?<!ให้)(?<!ทำ)(?:ผม|เรา|บอส|ฉัน)(?:แอบ|ก็|เอง|เลย|กลับ)?(?:คิด|มอง|รู้สึก|เชื่อ|เดา|ขอบอก)(?:ส่วนตัว)?ว่า"
    r"|(?:^|[\s\"“,(])(?:ผม|เรา|บอส|ฉัน)ว่า(?![งย])"
    r"|ส่วนตัว(?:แล้ว)?\s*(?:ผม|เรา|บอส|ฉัน|คิดว่า|มองว่า|ชอบ|รู้สึก)"
    r"|(?:ความเห็น|มุมมอง|ความคิด|ความรู้สึก)(?:ส่วนตัว)?ของ(?:ผม|เรา|บอส|ช่อง)"
    r"|(?:ถ้าเป็น|สำหรับ|ถ้าให้)(?:ผม|เรา|บอส|ฉัน)(?=\s|แล้ว|เลือก|เดา|นะ|คง|จะ|ก็|เอง|ไม่|พูด)"
    r"|(?:^|\s)(?:ผม|เรา|บอส)(?:ไม่ค่อย|ไม่|โคตร)?(?:ชอบ|เห็นด้วย|ประทับใจ|เสียดาย)")


def show(brand: dict | None) -> str:
    """มาสคอตโผล่ช่วงไหน: all ทั้งคลิป · view เฉพาะตอนให้ความเห็น · end เฉพาะท้ายคลิป"""
    b = brand or {}
    return "end" if b.get("mascot_end") else b.get("mascot_show") or "all"


def views(texts: list[str], brand: dict | None, roles: list | None = None) -> list[bool]:
    """ฉากไหนเป็นความเห็นของเรา: ช่องที่ AI เขียนเป็นความเห็น · ความเห็นที่บอสพิมพ์มากับลิงก์ · ประโยคแบบ "ผมว่า/ส่วนตัวเรามองว่า/ถ้าเป็นเรา"
    ไม่เจอเลย → ฉากสุดท้าย (ไม่ให้เลือกมาสคอตแล้วหายไปทั้งคลิป)"""
    want = str((brand or {}).get("want") or "").strip()
    r = [bool(t) and (bool(VIEW.search(t)) or (roles or [""] * len(texts))[i] == "opinion") for i, t in enumerate(texts)]
    if want and VIEW.search(" " + want):  # ความเห็นที่พิมพ์มาเอง (คำสั่งอย่าง "ทำให้ตลก" ไม่นับ) → หาฉากที่พูดเรื่องนั้น
        r = [a or (bool(t) and P.has_opinion([{"narration": t}], want)) for a, t in zip(r, texts)]
    if texts and not any(r):
        r[-1] = True
        P.TTS_NOTES.append("🐷 บทนี้ไม่มีประโยคความเห็น มาสคอตเลยโผล่ฉากสุดท้ายแทน (เติมประโยคอย่าง \"ผมว่า…\" หรือ \"ถ้าเป็นเรา…\" แล้วจะโผล่ตรงนั้น)")
    return r


def big(brand: dict | None, vertical: bool, scene: dict | None = None) -> bool:
    """🐷 ฉากนี้มีมาสคอตตัวใหญ่ครึ่งล่างไหม (เฉพาะมาสคอตขยับได้ + คลิปแนวตั้ง · แบบโผล่ท้ายคลิป = ฉากสุดท้ายเท่านั้น) → ซับต้องขยับขึ้นไปอยู่เหนือหัว"""
    b = brand or {}
    return bool(vertical and b.get("mascot_pos") == "big" and here(b, scene) and PU.is_puppet(b.get("mascot")))


def here(brand: dict | None, scene: dict | None) -> bool:
    """ฉากนี้มีมาสคอตไหม"""
    s, sc = show(brand), scene or {}
    return s == "all" or bool(sc.get("_last") if s == "end" else sc.get("_mc"))


def lift_subs(ass, H: int) -> None:
    """ซับ (Pop/Sub) ขึ้นไปอยู่เหนือหัวมาสคอตตัวใหญ่"""
    ass.styles = [re.sub(r"^(Style: (?:Pop|Sub),(?:[^,]*,){20})\d+,", lambda m: m.group(1) + f"{int(H * 0.442)},", s) for s in ass.styles]


def floor(ass, W: int, H: int, D: float) -> None:
    """พื้นกรมท่าไล่จางครึ่งล่างให้มาสคอตตัวใหญ่ยืน (อยู่ใต้ซับ)"""
    y = int(H * 0.60)
    ass.events.insert(0, f"Dialogue: 0,{P._ass_time(0)},{P._ass_time(D)},Sub,,0,0,0,,{{\\an7\\pos(0,{y})\\bord0\\shad0\\blur70\\1c&H280E0A&\\p1}}"
                         f"m -300 0 l {W + 300} 0 l {W + 300} {H} l -300 {H}{{\\p0}}")


def save_voice(brand: dict | None, out: Path, items: list, scenes: list) -> None:
    """จดเวลา+ไฟล์เสียงพากย์ล้วนของคลิป (มาสคอตขยับปากตามคำพูดจริง ไม่ใช่ตามเพลง/เอฟเฟกต์) + เวลา/อารมณ์/บทของแต่ละฉาก (เลือกท่า)"""
    if (brand or {}).get("mascot") and (PU.is_puppet(brand["mascot"]) or show(brand) == "view"):
        import json
        Path(out).with_name("mc_voice.json").write_text(json.dumps({"voice": [[round(float(t), 3), str(f)] for t, f in items if f], "scenes": scenes}, ensure_ascii=False), encoding="utf-8")


def put(out: Path, tmp: Path, brand: dict, frame: str = "", progress=None) -> None:
    """ใส่มาสคอตลงคลิปที่ตัดเสร็จ: ขยับได้ → หุ่นเชิดพูดตามเสียง · รูปเดียว → ลอยมุมจอแบบเดิม"""
    if PU.is_puppet(brand["mascot"]):
        if frame == "cartoon" or frame == "hybrid" and not (brand.get("mascot_pos") == "big" and P.probe(out)["height"] > P.probe(out)["width"]):
            return  # สองแบบนี้วาดมาสคอตรายฉากไปแล้ว
        import json
        vf = Path(out).with_name("mc_voice.json")
        m = json.loads(vf.read_text(encoding="utf-8")) if vf.exists() else {"voice": [[0.0, str(out)]], "scenes": []}
        vf.unlink(missing_ok=True)
        PU.overlay(out, tmp, Path(brand["mascot"]), brand.get("mascot_pos", "top_right"), m["voice"], m["scenes"],
                   show=show(brand), progress=progress)
    else:
        win = []
        if show(brand) == "view":
            import json
            vf = Path(out).with_name("mc_voice.json")
            win = PU.windows(json.loads(vf.read_text(encoding="utf-8"))["scenes"], 1e9) if vf.exists() else []
            vf.unlink(missing_ok=True)
        overlay(out, pick(brand["mascot_pack"], "info"), tmp, brand.get("mascot_pos", "top_right"), end_only=brand.get("mascot_end", False), win=win)
    tmp.replace(out)


def scene_overlay(mascot: Path, W: int, H: int, pos: str, i: int) -> tuple[str, str]:
    """ท่ามาสคอตประจำฉาก (ในตัดต่อฉาก): เด้งเข้ามาตอนต้นฉาก + โยกเบาๆ
    คืน (filter สำหรับ input มาสคอต → [msc], นิพจน์ x:y สำหรับ overlay)"""
    mh, x, y = _box(W, H, pos)
    m = int(W * 0.03)
    p = "min(max((t-0.15)/0.25,0),1)"
    pop = f"(1-{p})*(1-{p})*(h+{m}+40)"  # โผล่ขึ้นจากด้านล่างของตำแหน่ง
    xs = f"W-w-{m}" if x < 0 else f"{x}"
    ys = f"{y}+{pop}+5*sin(t*2.6+{i})"
    return f"scale=-2:{mh},format=rgba", f"x='{xs}':y='{ys}'"


def _box(W: int, H: int, pos: str) -> tuple[int, int, int]:
    """(ความสูงมาสคอต, x, y) — หลบปุ่ม/ข้อความของแอปที่ทับขอบจอ Shorts/TikTok"""
    vertical = H > W
    mh = int(H * (0.12 if vertical else 0.2)) // 2 * 2
    m = int(W * 0.03)
    if pos == "bottom_left":
        return mh, m, int(H * (0.80 if vertical else 0.95)) - mh
    if pos == "bottom_right":
        return mh, -1, int(H * (0.80 if vertical else 0.95)) - mh
    return mh, -1, int(H * (0.12 if vertical else 0.05))  # top_right


def overlay(video: Path, mascot: Path, out: Path, pos: str = "top_right", end_only: bool = False, win: list | None = None) -> None:
    """ใส่มาสคอตทั้งคลิป: เลื่อนเข้ามาตอน 0.5 วิ แล้วโยกเบาๆ (เสียงไม่แปลงใหม่)
    end_only = โผล่เฉพาะ 3 วิสุดท้ายของคลิป"""
    info = P.probe(video)
    t0 = max(0.5, float(info["duration"]) - 3.0) if end_only else 0.5
    W, H = int(info["width"]), int(info["height"])
    mh, x, y = _box(W, H, pos)
    m = int(W * 0.03)
    right = x < 0
    # เลื่อนเข้าจากขอบ 0.5→0.8 วิ (ช้า-เร็ว-ช้า) · โยกขึ้นลง + ส่ายซ้ายขวานิดๆ
    p = f"min(max((t-{t0:.2f})/0.3,0),1)"
    slide = f"(1-{p})*(1-{p})*(w+{m})"
    xs = f"W-w-{m}+{slide}" if right else f"{x}-{slide}"
    ys = f"{y}+6*sin(t*2.4)"
    fc = (f"[1:v]scale=-2:{mh},format=rgba[mc];"
          f"[0:v][mc]overlay=x='{xs}':y='{ys}':shortest=1:format=auto" + (":enable='" + "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in win) + "'" if win else "") + ",format=yuv420p[v]")
    P.run(["ffmpeg", "-y", "-hide_banner", "-i", str(video), "-loop", "1", "-i", str(mascot),
           "-filter_complex", fc, "-map", "[v]", "-map", "0:a?", *P._final_video_args(P._has_nvenc()),
           "-r", "30", "-c:a", "copy", "-movflags", "+faststart", "-t", f"{info['duration']:.3f}", str(out)])


def sticker_layer(mascot: Path, W: int, H: int, vertical: bool):
    """มาสคอตสำหรับภาพปก: ใหญ่ขึ้น ขอบขาว มีเงา วางมุมล่าง (คืนเลเยอร์ RGBA ขนาด W×H)"""
    from PIL import Image, ImageFilter
    im = Image.open(mascot).convert("RGBA")
    th = int(H * (0.24 if vertical else 0.34))
    im = im.resize((max(1, int(im.width * th / im.height)), th), Image.LANCZOS)
    # ขอบขาวบางๆ (สติกเกอร์ส่วนใหญ่มีขอบขาวของมันอยู่แล้ว ขอบหนาซ้อนอีกชั้นจะดูบวม)
    pad = max(4, int(th * 0.03))
    stroke = max(2, int(th * 0.008))
    a = im.getchannel("A")
    big = Image.new("L", (im.width + pad * 4, im.height + pad * 4), 0)
    big.paste(a, (pad * 2, pad * 2))
    outline = big.filter(ImageFilter.MaxFilter(stroke * 2 + 1)).filter(ImageFilter.GaussianBlur(0.8))
    shadow = big.filter(ImageFilter.GaussianBlur(pad * 0.9))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    x = int(W * 0.03) if vertical else W - big.width - int(W * 0.02)
    y = H - big.height - int(H * 0.03) if vertical else int(H * 0.03)  # แนวนอน: มุมขวาบน (ซ้ายเป็นข้อความ)
    layer.paste(Image.new("RGBA", big.size, (0, 0, 0, 110)), (x + stroke, y + stroke * 2), shadow)
    layer.paste(Image.new("RGBA", big.size, (255, 255, 255, 255)), (x, y), outline)
    layer.paste(im, (x + pad * 2, y + pad * 2), im)
    return layer
