"""🗺 ฉากแผนที่เคลื่อนไหว: บทพูดถึงสถานที่จริง → ลูกโลกซูมไปที่นั่น หรือลากเส้นระหว่าง 2-4 ที่ (วาดด้วย MapLibre ในเบราว์เซอร์ซ่อน ผ่าน gfx3d)
แผนที่/พรมแดน/เมือง = Natural Earth (สาธารณสมบัติ ไม่บังคับเครดิต) เก็บในโปรแกรม ไม่ต้องต่อเน็ตตอนวาด
🛡 AI บอกได้แค่ชื่อสถานที่ที่ "เขียนอยู่ในประโยคจริง" · พิกัดมาจากฐานข้อมูล/Wikipedia เท่านั้น หาไม่เจอ = ไม่ทำแผนที่"""
from __future__ import annotations

import functools
import json
import math
import os
import re
import threading
import unicodedata
from pathlib import Path

import pipeline as P

ROOT = Path(__file__).resolve().parent / "gfx3d" / "map"
CAP = float(os.environ.get("GFX_MAP_CAP") or 30)  # เพดานเวลาวาดแผนที่รวมต่อคลิป (วิ) เกิน = ใช้รูปเดิม
ALIAS = {"usa": "united states of america", "us": "united states of america", "america": "united states of america", "united states": "united states of america",
         "uk": "united kingdom", "great britain": "united kingdom", "britain": "united kingdom", "burma": "myanmar", "constantinople": "istanbul",
         "south korea": "republic of korea", "north korea": "dem rep korea", "holland": "netherlands", "czechia": "czech republic", "persia": "iran", "siam": "thailand",
         "washington": "washington dc", "new york": "new york city", "saigon": "ho chi minh city", "peking": "beijing", "bombay": "mumbai", "leningrad": "saint petersburg",
         "st petersburg": "saint petersburg", "soviet union": "russia", "ussr": "russia"}
TH = {"Thailand": "ไทย", "Myanmar": "เมียนมา", "Laos": "ลาว", "Cambodia": "กัมพูชา", "Vietnam": "เวียดนาม", "Malaysia": "มาเลเซีย", "Singapore": "สิงคโปร์", "Indonesia": "อินโดนีเซีย",
      "Philippines": "ฟิลิปปินส์", "China": "จีน", "Japan": "ญี่ปุ่น", "South Korea": "เกาหลีใต้", "North Korea": "เกาหลีเหนือ", "Taiwan": "ไต้หวัน", "India": "อินเดีย", "Nepal": "เนปาล",
      "Pakistan": "ปากีสถาน", "Bangladesh": "บังกลาเทศ", "Sri Lanka": "ศรีลังกา", "Mongolia": "มองโกเลีย", "Russia": "รัสเซีย", "Ukraine": "ยูเครน", "Kazakhstan": "คาซัคสถาน",
      "Turkey": "ตุรกี", "Iran": "อิหร่าน", "Iraq": "อิรัก", "Israel": "อิสราเอล", "Saudi Arabia": "ซาอุดีอาระเบีย", "United Arab Emirates": "สหรัฐอาหรับเอมิเรตส์", "Jordan": "จอร์แดน", "Egypt": "อียิปต์",
      "South Africa": "แอฟริกาใต้", "Kenya": "เคนยา", "Ethiopia": "เอธิโอเปีย", "Nigeria": "ไนจีเรีย", "Morocco": "โมร็อกโก", "Madagascar": "มาดากัสการ์", "Tanzania": "แทนซาเนีย",
      "United Kingdom": "สหราชอาณาจักร", "Ireland": "ไอร์แลนด์", "France": "ฝรั่งเศส", "Germany": "เยอรมนี", "Italy": "อิตาลี", "Spain": "สเปน", "Portugal": "โปรตุเกส", "Netherlands": "เนเธอร์แลนด์",
      "Belgium": "เบลเยียม", "Switzerland": "สวิตเซอร์แลนด์", "Austria": "ออสเตรีย", "Poland": "โปแลนด์", "Czech Republic": "เช็ก", "Czechia": "เช็ก", "Hungary": "ฮังการี", "Romania": "โรมาเนีย", "Greece": "กรีซ",
      "Sweden": "สวีเดน", "Norway": "นอร์เวย์", "Denmark": "เดนมาร์ก", "Finland": "ฟินแลนด์", "Iceland": "ไอซ์แลนด์", "United States of America": "สหรัฐอเมริกา", "Canada": "แคนาดา", "Mexico": "เม็กซิโก",
      "Panama": "ปานามา", "Cuba": "คิวบา", "Brazil": "บราซิล", "Argentina": "อาร์เจนตินา", "Chile": "ชิลี", "Peru": "เปรู", "Colombia": "โคลอมเบีย", "Venezuela": "เวเนซุเอลา", "Ecuador": "เอกวาดอร์",
      "Australia": "ออสเตรเลีย", "New Zealand": "นิวซีแลนด์", "Papua New Guinea": "ปาปัวนิวกินี", "Fiji": "ฟีจี"}


def _n(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s)).strip()


@functools.lru_cache(1)
def _index() -> dict[str, list]:
    d: dict[str, list] = {}
    for r in json.loads((ROOT / "places.json").read_text(encoding="utf-8")):
        for a in {_n(x) for x in r[0]}:
            if a:
                d.setdefault(a, []).append(r)
    return d


def _same_country(a: str, b: str) -> bool:
    a, b = _n(a), _n(b)
    a, b = ALIAS.get(a, a), ALIAS.get(b, b)
    if a == b:
        return True
    X = {id(r) for r in _index().get(a, []) if r[6] == "country"}
    return any(id(r) in X for r in _index().get(b, []) if r[6] == "country")


def find(name: str, country: str = "") -> dict | None:
    """ชื่ออังกฤษ (+ประเทศ) → พิกัดจากฐานข้อมูล · ซ้ำหลายที่: ตรงประเทศก่อน แล้วที่ใหญ่สุด · ซ้ำกันแบบเลือกไม่ได้ = None"""
    q = re.sub(r"^the ", "", _n(name))
    rows = _index().get(ALIAS.get(q, q)) or _index().get(q) or []
    if not rows and re.search(r" (city|island|islands|province|state)$", q):
        rows = _index().get(re.sub(r" (city|island|islands|province|state)$", "", q)) or []
        if re.search(r" islands?$", q):
            rows = [r for r in rows if r[6] != "city"]  # Roanoke Island ≠ เมือง Roanoke
    if country and not _same_country(name, country):
        hit = [r for r in rows if not r[1] or _same_country(r[1], country)]
        if rows and not hit:
            return None
        rows = hit
    if not rows:
        return None
    r = max(rows, key=lambda r: r[5])
    if not country and r[6] == "city" and any(x is not r and x[6] == "city" and x[5] * 5 > r[5] and (abs(x[2] - r[2]) > 1 or abs(x[3] - r[3]) > 1) for x in rows):
        return None  # ชื่อซ้ำหลายเมืองขนาดใกล้กัน ไม่เดา
    if r[6] == "city" and r[5] < 60000 and not country:  # เมืองเล็กชื่อซ้ำง่าย ต้องรู้ประเทศ
        return None
    return {"lat": r[2], "lon": r[3], "span": r[4], "type": r[6], "iso": r[7] if r[6] == "country" else "", "country": r[1]}


def wiki(title: str) -> dict | None:
    """ไม่อยู่ในฐานข้อมูล (เกาะเล็ก โบราณสถาน) → พิกัดจากบทความ Wikipedia ชื่อตรงกัน · เพดาน 6 วิ"""
    import urllib.parse
    import urllib.request
    try:
        u = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({"action": "query", "prop": "coordinates", "titles": title[:100], "redirects": 1, "format": "json"})
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "clip-app/1.0 (map scene)"}), timeout=6) as r:
            pg = next(iter(json.loads(r.read())["query"]["pages"].values()))
        c = pg["coordinates"][0]
        if c.get("globe", "earth") != "earth":
            return None
        return {"lat": round(float(c["lat"]), 3), "lon": round(float(c["lon"]), 3), "span": 0, "type": "spot", "iso": "", "country": ""}
    except Exception:
        return None


def km(a: dict, b: dict) -> float:
    r = math.radians
    d = math.sin(r(a["lat"])) * math.sin(r(b["lat"])) + math.cos(r(a["lat"])) * math.cos(r(b["lat"])) * math.cos(r(a["lon"] - b["lon"]))
    return 6371 * math.acos(max(-1.0, min(1.0, d)))


def clean(g: dict) -> dict | None:
    """ข้อมูลฉากแผนที่ → รูปแบบปลอดภัย · ที่ไหนไม่มีพิกัด ค้นจากฐานข้อมูลด้วยชื่ออังกฤษ (หน้าตัดต่อพิมพ์เองได้)"""
    out = []
    for p in (g.get("places") or [])[:4]:
        if not isinstance(p, dict):
            continue
        name, en = str(p.get("name") or "").strip()[:28], str(p.get("en") or "").strip()[:60]
        try:
            lat, lon = float(p["lat"]), float(p["lon"])
            if not (-85 <= lat <= 85 and -180 <= lon <= 180):
                continue
            c = {"lat": lat, "lon": lon, "span": min(90.0, max(0.0, float(p.get("span") or 0))), "type": str(p.get("type") or "spot")[:8], "iso": re.sub(r"[^A-Z0-9]", "", str(p.get("iso") or ""))[:3]}
            sub = str(p.get("sub") or "").strip()[:28]
            if p.get("_en") and p["_en"] != en:  # แก้ชื่ออังกฤษในหน้าตัดต่อ → ค้นพิกัดใหม่
                raise KeyError
        except (KeyError, TypeError, ValueError):
            if not (en or name):
                continue
            c = find(en or name, str(p.get("country") or "")) or (wiki(en) if en else None)
            if not c:
                return None  # หาไม่ครบทุกที่ = ไม่ทำแผนที่ (เส้นทางขาดจุดจะสื่อผิด)
            ct = c.pop("country", "")
            sub = ("" if p.get("_en") else str(p.get("sub") or "").strip()[:28]) or ("" if c["type"] in ("country", "sea") else TH.get(ct, ""))
        if name or en:
            out.append({"name": name or en, "en": en, "_en": en, "sub": "" if sub == name else sub, **c})
    if not out:
        return None
    return {"kind": "map", "places": out, "tag": str(g.get("tag") or "").strip()[:20]}


_PROMPT = """บทคลิปภาษาไทย (ลำดับ: ประโยค)
{lines}

เลือกประโยคที่ "แผนที่" ช่วยให้คนดูเข้าใจ ไม่เกิน {n} ประโยค ไม่เลือกประโยค 0
- เลือกเมื่อประโยคบอกว่าเรื่องเกิดที่ไหน หรือมีการเดินทาง/เคลื่อนย้ายจากที่หนึ่งไปอีกที่ และเป็นสถานที่จริงบนโลก
- ไม่เลือก: ชื่อประเทศที่พูดผ่านๆ (คนไทย, ทีมอังกฤษ, ของญี่ปุ่น) สถานที่ในเกม/การ์ตูน/นิยาย ชื่อเล็กระดับถนนหรืออาคารในเมือง
- places เรียงตามลำดับการเดินทาง 1 ที่ = ซูมไปที่นั่น · 2-4 ที่ = ลากเส้น เฉพาะเมื่อประโยคพูดถึงการไปจริงๆ
- th = คำที่เขียนอยู่ในประโยคนั้นตรงตัว · en = ชื่อบทความ Wikipedia ภาษาอังกฤษของที่นั้น · country = ประเทศภาษาอังกฤษ (ทะเล/ทวีปเว้นว่าง)
- เลือกที่เฉพาะเจาะจงที่สุดในประโยค · ไม่มีประโยคไหนเข้าเกณฑ์ตอบ maps ว่าง
ตอบ JSON อย่างเดียว: {{"maps":[{{"i":3,"places":[{{"th":"ปานามา","en":"Panama","country":"Panama"}}]}}]}}"""


def _tag(t: str) -> str:
    m = re.search(r"((?:เมื่อ)?ปี\s*(?:ค\.ศ\.|พ\.ศ\.|คศ|พศ)?|ค\.ศ\.|พ\.ศ\.)\s*(\d{3,4})(?!\d)", t)
    return re.sub(r"\s+", " ", f"{m.group(1).replace('เมื่อ', '')} {m.group(2)}").strip() if m else ""


_SHORT = {"อเมริกา": "United States of America", "สหรัฐ": "United States of America", "อังกฤษ": "United Kingdom"}


def plain(texts: list[str], max_n: int = 2) -> dict[int, dict]:
    """AI ล่ม/ช้า → เลือกจากชื่อประเทศที่เขียนชัดๆ ในประโยคเท่านั้น (จากประเทศจีน...ที่นิวซีแลนด์) ไม่เดาชื่ออื่น"""
    names = {**{th: en for en, th in TH.items()}, **_SHORT}
    rx = re.compile(r"(ประเทศ|จาก|ที่|ใน|ไป|ถึง|สู่|กับ)\s*(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True)) + r")(?=$|[\s,.!?]|ใน|เมื่อ|เพื่อ|และ|กับ|ไป|มา)")
    out: dict[int, dict] = {}
    for want in (2, 1):  # มีการเดินทางระหว่างประเทศ (2 ที่) มาก่อน
        for i, t in enumerate(texts):
            if i == 0 or i in out or len(out) >= max_n or any(abs(i - j) < 2 for j in out):
                continue
            ps, sure = [], False
            for m in rx.finditer(str(t)):
                c = find(names[m.group(2)], names[m.group(2)])
                if c and all(km(p, c) > 120 for p in ps):
                    c.pop("country", None)
                    ps.append({"name": m.group(2), "en": names[m.group(2)], "sub": "", **c})
                sure = sure or m.group(1) == "ประเทศ"
            if (want == 2 and 2 <= len(ps) <= 4 and re.search(r"จาก.*(ไป|ถึง|สู่|มา)", str(t))) or (want == 1 and len(ps) == 1 and sure):
                g = clean({"places": ps, "tag": _tag(str(t))})
                if g:
                    out[i] = {**g, "auto": 1}
    if out:
        print("🗺 AI ไม่ตอบ ใช้ชื่อประเทศในบทแทน:", ", ".join(f"{i + 1} ({' → '.join(p['name'] for p in g['places'])})" for i, g in sorted(out.items())))
    return out


def pick(texts: list[str], provider: str = "gemini", max_n: int = 2) -> dict[int, dict]:
    """{ลำดับประโยค: ข้อมูลแผนที่} · ชื่อต้องอยู่ในประโยคจริง + หาพิกัดได้ครบทุกที่ · เพดาน 25 วิ"""
    if provider != "gemini" or len(texts) < 3 or max_n <= 0:
        return {}
    if P.gemini_down():
        return plain(texts, max_n)
    lines = "\n".join(f"{i}: {str(t)[:220]}" for i, t in enumerate(texts))
    try:
        r = P._parse_json(P.run_cap(25, P.ask_ai, provider, _PROMPT.format(lines=lines, n=max_n)))
    except Exception as e:
        print("🗺 AI หาฉากแผนที่ไม่ได้:", str(e)[-120:])
        return plain(texts, max_n)
    out: dict[int, dict] = {}
    looked = 0
    for m in [m for m in (r.get("maps") or []) if isinstance(m, dict)][:6]:
        try:
            i = int(m.get("i"))
        except (TypeError, ValueError):
            continue
        if not 0 < i < len(texts) or len(out) >= max_n or any(abs(i - j) < 2 for j in out):
            continue
        t, ps, bad = re.sub(r"\s+", "", str(texts[i])), [], ""
        for p in [p for p in (m.get("places") or []) if isinstance(p, dict)][:4]:
            th, en = str(p.get("th") or "").strip(), str(p.get("en") or "").strip()
            if len(th) < 2 or re.sub(r"\s+", "", th) not in t:
                bad = f"{th} ไม่อยู่ในประโยค"
                break
            c = find(en, str(p.get("country") or ""))
            if not c and looked < 3:
                looked += 1
                c = wiki(en)
            if not c:
                bad = f"หาพิกัด {en} ไม่เจอ"
                break
            ct = c.pop("country", "") or next((r_[1] for r_ in _index().get(ALIAS.get(_n(p.get("country")), _n(p.get("country"))), []) if r_[6] == "country"), "")
            sub = "" if c["type"] in ("country", "sea") else TH.get(ct, "")
            if not ps or km(ps[-1], c) > 120:
                ps.append({"name": th, "en": en, "sub": "" if sub and sub in th else sub, **c})
        if bad or not ps:
            print(f"🗺 ข้ามแผนที่ประโยค {i + 1}: {bad or 'ไม่มีสถานที่'}")
            continue
        g = clean({"places": ps, "tag": _tag(str(texts[i]))})
        if g:
            out[i] = {**g, "auto": 1}
    if out:
        print("🗺 ฉากแผนที่:", ", ".join(f"{i + 1} ({' → '.join(p['name'] for p in g['places'])})" for i, g in sorted(out.items())))
    return out


def scene(g: dict, D: float, out: Path, cache: Path, w: int, h: int, soft: float, img: Path | None, sc: dict, i: int, wd: Path, layout: str) -> Path:
    """วาดฉากแผนที่ยาวเท่าฉาก · ประโยคยาว → แผนที่ 5-7 วิ แล้วเปลี่ยนเป็นภาพของฉากนั้น (ไม่ปล่อยแผนที่ค้าง)"""
    import gfx3d as GX
    T = {1: 5.0, 2: 6.0}.get(len(g["places"]), 6.8)
    if D - T < 1.8 or not (img and Path(img).is_file()):
        return GX.render(g, D, out, cache, w, h, soft=soft)
    import story as ST
    a, b = wd / f"mapa_{i:03}.mp4", wd / f"mapb_{i:03}.mp4"
    GX.render(g, T, a, cache, w, h, soft=soft)
    try:
        ST.render_scene(Path(img), {"narration": "", "img": Path(img).name, "_D": round(D - T + 0.4, 2), "_novoice": 1,
                                    **{k: sc[k] for k in ("_focus", "mood", "footage", "own_video") if sc.get(k)}},
                        i, None, b, wd, layout, False, False, None, sfx=False, ambience=False)
        P.run(["ffmpeg", "-y", "-v", "error", "-i", str(a), "-i", str(b), "-filter_complex",
               f"[0:v]fps=30,settb=AVTB,setsar=1,format=yuv420p[a];[1:v]scale={w}:{h},fps=30,settb=AVTB,setsar=1,format=yuv420p[b];[a][b]xfade=duration=0.3:offset={T - 0.35:.2f}[v]",
               "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", str(out)], timeout=120)
    except Exception as e:
        print("ต่อภาพหลังแผนที่ไม่ได้ ใช้แผนที่ทั้งฉาก:", str(e)[-150:])
        return GX.render(g, D, out, cache, w, h, soft=soft)
    return out


def tile(z: int, x: int, y: int) -> Path:
    """ภาพแผนที่เป็นช่องๆ (ตัดจาก world.jpg ครั้งแรกครั้งเดียว ~3-6 วิ เก็บใน jobs/_assets/_map)"""
    with _lock:
        d = _tiles()
    return d / str(z) / str(x) / f"{y}.jpg"


_lock = threading.Lock()  # เบราว์เซอร์ขอหลายช่องพร้อมกัน → ตัดภาพครั้งเดียว


@functools.lru_cache(1)
def _tiles() -> Path:
    import shutil
    from PIL import Image
    src = ROOT / "world.jpg"
    d = Path(P.AI_DIR).parent / "_map" / f"t{src.stat().st_size}"
    if (d / "ok").is_file():
        return d
    old = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = 80_000_000
    try:
        im = Image.open(src).convert("RGB")
    finally:
        Image.MAX_IMAGE_PIXELS = old
    shutil.rmtree(d, ignore_errors=True)
    for z in range(5, -1, -1):
        for x in range(2 ** z):
            (d / str(z) / str(x)).mkdir(parents=True, exist_ok=True)
            for y in range(2 ** z):
                im.crop((x * 256, y * 256, x * 256 + 256, y * 256 + 256)).save(d / str(z) / str(x) / f"{y}.jpg", quality=88)
        im = im.resize((max(1, im.width // 2), max(1, im.height // 2)), Image.BOX)
    (d / "ok").write_text("1")
    return d
