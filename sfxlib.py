"""🔊 คลังเสียงประกอบของบอส (นำเข้าจาก .zip) — เก็บในเครื่อง ไม่ขึ้น GitHub (บางไฟล์มีลิขสิทธิ์ของเกม/มีม)
โครง: <root>/fx/<หมวด>/<ชื่อ>.m4a (เอฟเฟกต์สั้น ≤8 วิ) · <root>/amb/<หมวด>/<ชื่อ>.m4a (บรรยากาศ 8-60 วิ วนได้)
ทุกไฟล์: ตัดความเงียบหัว · ปรับความดังให้เท่ากัน · เฟดท้าย → ใส่คลิปแล้วไม่ดังกระแทกหู
ใช้ 2 ทาง: (1) เลือกเองรายฉากในหน้าตรวจบท (2) อัตโนมัติ: เสียงที่โปรแกรม/AI เลือก (ฟิ้ว ตึ้ง ป๊อป ติ๊ง…) ใช้ไฟล์จริงจากคลังแทนเสียงสังเคราะห์"""
from __future__ import annotations

import hashlib
import json
import random
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT: Path = Path("sfxlib")  # app.py ตั้งเป็น _assets/sfxlib
AUDIO = (".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac")
FX_MAX, AMB_MAX = 8.0, 60.0
# เสียงในตัวโปรแกรม → คำในชื่อไฟล์/หมวดของคลังที่ใช้แทนได้
MAP = {  # จับจาก "ชื่อไฟล์" เท่านั้น (ชื่อหมวดกว้างเกิน เช่น transition มีทั้งฟิ้วและตึ้ง)
    "whoosh": ["whoosh", "swoosh", "swish"],
    "hit": ["impact-hit", "punch", "hit-", "thud", "slap"],
    "boom": ["impact-boom", "boom", "sub-drop", "explosion"],
    "riser": ["riser-short", "riser", "reverse-swell", "swell"],
    "ding": ["ding", "chime", "bell", "notification"],
    "glitch": ["glitch"],
    "shutter": ["shutter", "camera"],
    "beep": ["beep", "blip"],
    "heart": ["heartbeat", "heart-beat", "heart"],
}
# 🚫 เสียงที่ไม่หยิบไปใช้อัตโนมัติ (คำในชื่อไฟล์) — trailer-hit ดังกระแทก น่ารำคาญ (บอสขอเอาออก)
# เพิ่มเองได้ที่ <คลังเสียง>/_blocked.txt บรรทัดละคำ · ยังเลือกเองรายฉากได้ถ้าอยากใช้
BLOCK_DEFAULT = ("trailer",)


def blocked() -> tuple[str, ...]:
    extra = ()
    try:
        extra = tuple(w.strip().lower() for w in (ROOT / "_blocked.txt").read_text(encoding="utf-8").splitlines() if w.strip())
    except Exception:
        pass
    return BLOCK_DEFAULT + extra


def _ok_auto(f: Path) -> bool:
    n = f.stem.lower()
    return not any(b in n for b in blocked())


# หมวดที่บอสเลือกเองเท่านั้น — ไม่หยิบไปใช้อัตโนมัติ (มีเสียงมีม/เกมที่อาจโดนลิขสิทธิ์)
MANUAL_ONLY = {"ปรับแต่ง", "เสียงของฉัน", "game", "fight", "weapons", "horror"}


def _dur(p: Path) -> float:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                           capture_output=True, text=True, timeout=30)
        return float(r.stdout.strip() or 0)
    except Exception:
        return 0.0


def _clean(s: str) -> str:
    s = re.sub(r"(_mp3)?_[0-9a-z]{5,8}$", "", s)  # ท้ายชื่อแบบ _mp3_1hu6iry จากเว็บแปลงไฟล์
    s = re.sub(r"\s*\(\d+\)|__\d+__", "", s)
    s = re.sub(r"[^\w\-ก-๙ ]+", "_", s).strip(" _-")
    return s[:48] or "sound"


def _cat(folder: str) -> str:
    c = _clean(folder.lower().removeprefix("cc0-"))
    return c or "อื่นๆ"


def library() -> dict:
    """{"fx": {หมวด: [ชื่อไฟล์]}, "amb": {...}} — ไว้ให้หน้าเว็บสร้างตัวเลือก"""
    out = {"fx": {}, "amb": {}}
    for kind in out:
        base = ROOT / kind
        if not base.is_dir():
            continue
        for d in sorted(p for p in base.iterdir() if p.is_dir()):
            names = sorted(f.name for f in d.glob("*.m4a"))
            if names:
                out[kind][d.name] = names
    return out


def path(ref: str) -> Path | None:
    """"lib:fx/<หมวด>/<ไฟล์>" → Path (ไม่ยอมให้หลุดออกนอกคลัง)"""
    if not ref.startswith("lib:"):
        return None
    parts = ref[4:].split("/")
    if len(parts) != 3 or parts[0] not in ("fx", "amb") or any(not x or x.startswith(".") or "\\" in x for x in parts):
        return None
    f = ROOT / parts[0] / parts[1] / parts[2]
    return f if f.is_file() else None


def label(ref: str) -> str:
    p = ref[4:].split("/") if ref.startswith("lib:") else []
    return f"{p[1]} · {Path(p[2]).stem}" if len(p) == 3 else ref


def substitute(name: str, seed: int = 0) -> Path | None:
    """เสียงในตัวโปรแกรม (whoosh/boom/…) → ไฟล์จริงจากคลังที่ชื่อเข้ากัน (สุ่มแบบคงที่ตามฉาก ไม่ซ้ำติดกัน)"""
    keys = MAP.get(name)
    base = ROOT / "fx"
    if not keys or not base.is_dir():
        return None
    hits = []
    for rank, k in enumerate(keys):  # คำแรกในรายการ = ตรงที่สุด
        hits = [f for f in sorted(base.glob("*/*.m4a")) if f.parent.name not in MANUAL_ONLY and k in f.stem.lower() and _ok_auto(f)]
        if hits:
            break
    if not hits:
        return None
    return hits[(seed * 7 + len(name)) % len(hits)]


def _convert(src: Path, dst: Path, fx: bool) -> bool:
    dst.parent.mkdir(parents=True, exist_ok=True)
    af = ("silenceremove=start_periods=1:start_threshold=-50dB,"
          + ("loudnorm=I=-16:TP=-2:LRA=11," if fx else "loudnorm=I=-24:TP=-3:LRA=11,")
          + "aresample=44100")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-af", af, "-ac", "2"]
    if fx:
        cmd += ["-t", f"{FX_MAX:.0f}"]
    cmd += ["-c:a", "aac", "-b:a", "128k", str(dst)]
    try:
        subprocess.run(cmd, capture_output=True, timeout=180, check=True)
        if fx:  # เฟดท้าย 0.12 วิ กันเสียงขาดดังป๊อก
            d = _dur(dst)
            if d > 0.3:
                tmp = dst.with_suffix(".tmp.m4a")
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(dst), "-af",
                                f"afade=t=out:st={max(0, d - 0.12):.3f}:d=0.12", "-c:a", "aac", "-b:a", "128k", str(tmp)],
                               capture_output=True, timeout=60, check=True)
                tmp.replace(dst)
        return dst.exists() and dst.stat().st_size > 0
    except Exception:
        dst.unlink(missing_ok=True)
        return False


def import_zip(zp: Path, progress=lambda pct, msg: None) -> dict:
    """แตก zip → แปลง/จัดหมวดลงคลัง · ข้ามไฟล์ซ้ำ (เนื้อเสียงเดียวกันชื่อต่างกัน) และเพลงยาว (>60 วิ ใช้เป็นเพลงประกอบแทน)"""
    work = ROOT / "_import"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    added, skipped_long, dup, bad = 0, [], 0, 0
    seen = set()
    idx = ROOT / "_hashes.json"
    try:
        seen = set(json.loads(idx.read_text()))
    except Exception:
        pass
    try:
        with zipfile.ZipFile(zp) as z:
            items = [i for i in z.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in AUDIO
                     and not Path(i.filename).name.startswith("._") and "__MACOSX" not in i.filename]
            for n, it in enumerate(items):
                progress(100 * n / max(1, len(items)), f"แปลงเสียง {n + 1}/{len(items)}")
                parts = Path(it.filename).parts
                cat = _cat(parts[-2]) if len(parts) > 1 else "ทั่วไป"
                raw = work / f"in{n}{Path(it.filename).suffix.lower()}"
                with z.open(it) as srcf, open(raw, "wb") as out:
                    shutil.copyfileobj(srcf, out, 1024 * 1024)
                h = hashlib.md5(raw.read_bytes()[:2_000_000]).hexdigest() + str(it.file_size // 50_000)
                d = _dur(raw)
                if h in seen:
                    dup += 1
                elif d <= 0:
                    bad += 1
                elif d > AMB_MAX:
                    skipped_long.append(Path(it.filename).name)
                else:
                    fx = d <= FX_MAX
                    name = _clean(Path(it.filename).stem)
                    dst = ROOT / ("fx" if fx else "amb") / cat / f"{name}.m4a"
                    k = 2
                    while dst.exists():
                        dst = dst.with_name(f"{name}_{k}.m4a"); k += 1
                    if _convert(raw, dst, fx):
                        added += 1
                        seen.add(h)
                    else:
                        bad += 1
                raw.unlink(missing_ok=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        idx.parent.mkdir(parents=True, exist_ok=True)
        idx.write_text(json.dumps(sorted(seen)))
    progress(100, "เสร็จแล้ว")
    return {"added": added, "duplicates": dup, "failed": bad, "long": skipped_long}


def clear() -> None:
    shutil.rmtree(ROOT, ignore_errors=True)


def pick_random(kind: str = "fx", seed: int = 0) -> Path | None:
    files = [f for f in sorted((ROOT / kind).glob("*/*.m4a")) if _ok_auto(f) and f.parent.name not in MANUAL_ONLY]
    return random.Random(seed).choice(files) if files else None


# ---- ให้ AI/โปรแกรมเลือกหมวดเสียงจากคลังของบอสตามเนื้อหา ----
HINTS = {  # คำอธิบายหมวดให้ AI เข้าใจ (หมวดที่ไม่อยู่ในนี้ส่งแค่ชื่อ)
    "money": "money, prices, buying, profit, rich", "cartoon": "funny, silly, comedic moment",
    "typing": "typing, chat, messages", "keyboard": "computer, hacking, coding", "glitch": "error, hack, system failure",
    "medical": "hospital, doctor, heartbeat monitor", "footsteps": "walking, sneaking", "paper": "letters, documents",
    "stationery": "writing, school work", "pop": "cute pop-in, small surprise", "ui": "app, phone, notification",
    "infographic": "numbers, stats, charts", "text": "text appearing, titles", "sting": "short dramatic sting",
    "cinematic": "epic cinematic hit", "impacts": "hard hit, impact", "transition": "big scene change",
    "whoosh": "fast movement", "instruments": "music, instruments", "market": "market, shop", "money_": "",
    "human": "people reacting (gasp, laugh)", "street": "city street", "unboxing": "opening a box/package",
    "cafe": "cafe, coffee shop", "school": "school, classroom", "alarm": "alarm, siren, warning", "ambience": "general room tone",
}
KEYWORDS = {  # ไม่มี AI / AI ไม่ได้เลือก → เดาจากคำในบท (ตัวแรกที่เจอชนะ)
    "fx": [("glitch", r"แฮ็?ก|ระบบล่ม|ผิดพลาด|ไวรัส|บั๊ก|error"),
           ("keyboard", r"คอมพิวเตอร์|เขียนโค้ด|โปรแกรมเมอร์"),
           ("typing", r"พิมพ์|แชท|ส่งข้อความ|ทวีต|โพสต์"),
           ("money", r"เงิน|บาท|ดอลลาร์|ล้าน|รวย|ราคา|กำไร|ขาดทุน|หุ้น|ร่ำรวย|จ่าย"),
           ("medical", r"โรงพยาบาล|หมอ|ผ่าตัด|คนไข้|ชีพจร"),
           ("unboxing", r"แกะกล่อง|พัสดุ|เปิดกล่อง"),
           ("paper", r"จดหมาย|เอกสาร|สัญญา|กระดาษ"),
           ("footsteps", r"เดินย่อง|ย่อง|ฝีเท้า|เสียงเดิน"),
           ("cartoon", r"ตลก|ฮา|ขำ|เปิ่น|ป่วง")],
    "amb": [("cafe", r"ร้านกาแฟ|คาเฟ่"), ("school", r"โรงเรียน|ห้องเรียน|นักเรียน"),
            ("street", r"ถนน|รถติด|กลางเมือง|ในเมือง"), ("alarm", r"ไซเรน|สัญญาณเตือนภัย")],
}


AMB_AUTO = {"cafe", "school", "street", "market", "ambience"}  # บรรยากาศที่คลอทั้งฉากได้ไม่รำคาญ (ไซเรน/เสียงแอปไม่เอา)


def auto_categories(kind: str = "fx") -> list[str]:
    base = ROOT / kind
    if not base.is_dir():
        return []
    ok = lambda n: n not in MANUAL_ONLY and (kind != "amb" or n in AMB_AUTO)
    return sorted(d.name for d in base.iterdir() if d.is_dir() and ok(d.name) and any(_ok_auto(f) for f in d.glob("*.m4a")))


def ai_rules() -> str:
    """ต่อท้าย prompt แบ่งฉาก — ส่งเฉพาะชื่อหมวด (ไม่กี่สิบคำ ไม่เพิ่มค่า API แทบเลย)"""
    fx, amb = auto_categories("fx"), auto_categories("amb")
    if not fx and not amb:
        return ""
    desc = lambda cs: ", ".join(f'"{c}"' + (f" ({HINTS[c]})" if HINTS.get(c) else "") for c in cs)
    out = []
    if fx:
        out.append(f'- "sfx": the creator\'s OWN sound library. When a scene clearly matches one of these categories, give its name '
                   f'(it plays once at the scene start and replaces "fx"), else "": {desc(fx)}. '
                   'Match the actual content (talk about money → "money", a joke → "cartoon"). At most a third of the scenes, never two in a row.')
    if amb:
        out.append(f'- "sfx_amb": background sound from the same library when the scene happens in such a place, else "": {desc(amb)}.')
    return "\n" + "\n".join(out)


def guess(kind: str, text: str) -> str:
    cats = set(auto_categories(kind))
    for c, pat in KEYWORDS.get(kind, []):
        if c in cats and re.search(pat, text or "", re.I):
            return c
    return ""


def funny(text: str) -> bool:
    return bool(re.search(next(p for c, p in KEYWORDS["fx"] if c == "cartoon"), text or ""))


def resolve(kind: str, cat: str, used: dict) -> str:
    """หมวด → "lib:<kind>/<หมวด>/<ไฟล์>" สลับไฟล์ไม่ให้ซ้ำในคลิปเดียว"""
    if cat not in auto_categories(kind):
        return ""
    files = sorted(f.name for f in (ROOT / kind / cat).glob("*.m4a") if _ok_auto(f))
    if not files:
        return ""
    k = used.get((kind, cat), 0)
    used[(kind, cat)] = k + 1
    start = int(hashlib.md5(cat.encode()).hexdigest(), 16)
    return f"lib:{kind}/{cat}/{files[(start + k) % len(files)]}"


# ---------------- 🧠 เลือกไฟล์เสียงด้วยการ์ดจอ (CLAP ฟังเสียงจริง เทียบกับคำบรรยายฉาก) ----------------
def _clap_cache(kind: str) -> tuple[dict, Path]:
    f = ROOT / f"_clap_{kind}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")), f
    except Exception:
        return {}, f


def _clap_embs(kind: str, cat: str, files: list[str], emb=None) -> dict:
    """ฝังเสียงทุกไฟล์ในหมวด (ครั้งเดียว เก็บไว้ใช้ซ้ำ — คีย์ = ชื่อไฟล์ + ขนาด)"""
    import smart as SM
    ae = (emb or (None, SM.audio_emb))[1]
    cache, cf = _clap_cache(kind)
    want = []
    for fn in files:
        p = ROOT / kind / cat / fn
        key = f"{cat}/{fn}:{p.stat().st_size if p.exists() else 0}"
        if key not in cache:
            want.append((key, p))
    if want:
        E = ae([p for _, p in want])
        for (key, _), e in zip(want, E):
            cache[key] = [round(float(v), 5) for v in e]
        cf.write_text(json.dumps(cache), encoding="utf-8")
    return {fn: cache[f"{cat}/{fn}:{(ROOT / kind / cat / fn).stat().st_size}"] for fn in files
            if f"{cat}/{fn}:{(ROOT / kind / cat / fn).stat().st_size}" in cache}


def resolve_smart(kind: str, cat: str, used: dict, text: str, emb=None) -> str:
    """หมวด → ไฟล์ที่เสียงตรงกับฉากที่สุด (ภาษาอังกฤษของฉาก เช่น "Godzilla atomic breath") — ไม่ซ้ำไฟล์เดิมในคลิป
    การ์ดจอไม่พร้อม/ไม่มีคำบรรยาย → สลับไฟล์ตามลำดับแบบเดิม"""
    import numpy as np
    import smart as SM
    if not text or cat not in auto_categories(kind) or not (emb or SM.ready()):
        return resolve(kind, cat, used)
    files = sorted(f.name for f in (ROOT / kind / cat).glob("*.m4a") if _ok_auto(f))
    if len(files) < 2:
        return resolve(kind, cat, used)
    try:
        te = (emb or (SM.audio_text_emb, None))[0]
        E = _clap_embs(kind, cat, files, emb)
        q = te([text])[0]
        seen = used.setdefault(("_files", kind), {})
        best = max(E, key=lambda fn: float(np.dot(E[fn], q)) - 0.15 * seen.get(f"{cat}/{fn}", 0))
        seen[f"{cat}/{best}"] = seen.get(f"{cat}/{best}", 0) + 1
        return f"lib:{kind}/{cat}/{best}"
    except Exception as e:
        print("การ์ดจอเลือกเสียงไม่ได้ ใช้แบบเดิม:", str(e)[-200:])
        return resolve(kind, cat, used)
