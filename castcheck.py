"""🎭 ตัวละครต้องถูกคน (คลิปยาวเรื่องอนิเมะ/มังงะ · ธ.ค. 2026)
เคยเอารูปซันซัสไปใส่ตอนพูดถึงฮิบาริ และพูดถึงแรมโบ้แต่ไม่มีแรมโบ้ในภาพ เพราะ AI เดาหน้าจากความจำ
1. named(): ประโยคไหนเอ่ยชื่อใคร — เทียบชื่อในบทกับรายชื่อตัวละครจริงของเรื่อง (AI ช่วยเฉพาะชื่อที่สะกดต่างไป และต้องชี้คำในบทได้จริง)
2. refs(): ภาพหน้าตัวละครทางการ → ภาพอ้างอิงให้ AI เทียบหน้า แทนการเดา
3. gate(): ด่านสุดท้ายก่อนตัดต่อ — ประโยคที่เอ่ยชื่อใคร ภาพต้องมีคนนั้น · ผิด = สลับเป็นภาพที่มีคนนั้น → ภาพทางการของตัวละคร
ไม่แตะ: ช็อตที่ปักหมุด · ช็อตกราฟิก · ประโยคที่ไม่ได้เอ่ยชื่อ
⏱ ราว 30–90 วิ เพดาน 3 นาที ครั้งเดียวต่องาน · AI ใช้ไม่ได้ = ใช้ของเดิม"""
from __future__ import annotations

import hashlib
import re
import shutil
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pipeline as P

SINCE = 1798269600  # งานที่สร้างก่อนมีฟีเจอร์นี้ไม่แตะ
FAR = 45.0          # ภาพเดิมกลับมาได้ถ้าห่างเกินนี้ (วินาที)
VID = (".mp4", ".mov", ".m4v", ".webm", ".mkv")

ALIAS = """A Thai narration about "{title}". Characters of the story:
{chars}
Narration lines:
{lines}

Thai spellings of foreign names vary a lot. List every Thai (or Latin) word in the lines that is the NAME of one of the characters above.
Copy "word" exactly as written in the line. Names only: no titles, organisations, places, attacks, and not the title of the show.
Also "looks": for every character named in the lines, how he or she looks in the TV anime for most of the story: age group first (baby, small child, teenager, adult), hair, clothes, props; max 14 words, only if you really know.
Reply JSON only: {{"names": [{{"word": "...", "id": 3}}], "looks": {{"3": "..."}}}}"""

WHO = """You check the pictures of a finished video about "{title}".
The first sheets hold R tiles: official pictures of each character (two pictures side by side when available), they are proof of who is who:
{refs}
The other sheets hold T tiles (code in the yellow label, top left of each tile): pictures from the video.
Work tile by tile, never mix up the codes. For every T tile:
"see": what is really in THIS tile: hair colour and style, age, clothes, hat, weapon, scars (max 12 words);
"who": ids of the characters whose hair, eyes, scars, clothes and props in "see" match an R tile, most prominent first; large enough for a viewer to notice.
Dark-haired men are easily confused: check scars on the face, feathers, guns, hair length, uniform before naming one. Not sure = leave the id out.
"group": true when more than 4 characters share the picture about equally.
Do not report R tiles.
Reply JSON only: {{"tiles": {{"T1": {{"see": "...", "who": ["A3"], "group": false}}}}}}"""

PAIR = """Identity check for a video about "{title}". Every tile has a yellow code and TWO halves:
LEFT = official picture(s) of one character, RIGHT = a picture from the video.
{names}
For every code: "right" = who or what is in the right half (hair, scars, clothes, hat, weapon, age; max 12 words);
"same" = true only when the character of the LEFT half is clearly visible in the RIGHT half. Different hair colour, missing scars or another outfit AND another face = false.
The same character as a child or an adult counts. A tiny figure in the background does not count.
Reply JSON only: {{"tiles": {{"Q1": {{"right": "...", "same": false}}}}}}"""


_LOC = threading.Lock()


def _pic(f: Path) -> Path:
    return f.with_suffix(".png") if f.suffix.lower() in VID else f


def _ask(pr: str, parts: list, cap: float) -> dict:
    """Gemini → AI รุ่นใหญ่ในคอม"""
    t0 = time.time()
    try:
        import contextlib
        with contextlib.nullcontext() if parts else P.picture_words(), P.gemini_deadline(cap * 0.6 if parts else cap):
            d = P._parse_json(P._ask_gemini(pr, parts, lite_first=True))  # รุ่นเล็กว่างกว่า (รุ่นใหญ่ติด 503 แล้วกินเวลาจนหมด)
    except Exception as e:
        print("🎭 Gemini ไม่ว่าง:", str(e)[:100])
        import eyes as EY
        if not EY.ready() or len(parts) > 12:
            raise
        with _LOC:  # การ์ดจอทำทีละงาน
            if time.time() - t0 > 2 * cap:
                raise RuntimeError("รอคิว AI ในคอมนานเกิน")
            d = P._parse_json(EY.ask(pr, parts, timeout=max(45, cap)))
    if not isinstance(d, dict):
        raise RuntimeError("AI ตอบผิดรูปแบบ")
    return d


def work_of(series: dict | None) -> dict | None:
    """เรื่องหลักของคลิป (เฉพาะอนิเมะ/มังงะที่มีภาพตัวละคร)"""
    ws = [w for w in (series or {}).get("works") or [] if not w.get("film") and any(c.get("pic") for c in w.get("chars") or [])]
    return ws[0] if len(ws) == 1 and len((series or {}).get("works") or []) == 1 else None


_CON = str.maketrans({**dict.fromkeys("กขคฆ", "k"), **dict.fromkeys("จฉชฌ", "c"), **dict.fromkeys("ซศษส", "s"), **dict.fromkeys("ดฎตฏถฐทธฑฒ", "t"), **dict.fromkeys("บปผพภ", "b"),
                      **dict.fromkeys("ฝฟ", "f"), **dict.fromkeys("นณ", "n"), **dict.fromkeys("รลฬ", "l"), "ม": "m", "ย": "y", "ญ": "y", "ว": "w", "ห": "h", "ฮ": "h", "ง": "n"})


def _alike(word: str, c: dict, least: float = 0.65, lo: int = 1) -> bool:
    """คำไทยที่ AI ชี้ ออกเสียงใกล้ชื่อตัวละครจริงไหม (แรมโบ้~Lambo · ซันซัส~Xanxus · วองโกเล่≠Reborn)"""
    from difflib import SequenceMatcher
    a = re.sub(r"[^a-z]", "", re.sub(r".์", "", word).translate(_CON))
    for n in [c["name"], *c["name"].split(), *[x for x in c.get("alt") or [] if x.isascii()]]:
        b = re.sub(r"[aeiou]", "", re.sub(r"(.)\1", r"\1", n.lower().replace("ts", "s").replace("ch", "c").replace("sh", "s").replace("ph", "f").replace("th", "t").replace("ng", "n")))
        b = re.sub(r"[^a-z]", "", b).translate(str.maketrans({"x": "s", "z": "s", "j": "c", "g": "k", "q": "k", "d": "t", "p": "b", "v": "w", "r": "l"}))
        if len(a) >= lo and b and SequenceMatcher(None, a, b).ratio() >= least:
            return True
    return False


def named(lines: list[str], w: dict, cap: float = 25, ask=None) -> list[list[int]]:
    """แต่ละประโยค → เลขตัวละครที่ถูกเอ่ยชื่อ เรียงตามที่พูด (ชื่อเรื่องที่ซ้ำกับชื่อตัวละคร เช่น REBORN! ไม่นับ)"""
    import series as SR
    tw = {x for t in w["names"] for x in re.findall(r"[a-z]{4,}", t.lower())}
    fam = Counter(x for c in w["chars"] for x in set(re.findall(r"[a-z]{4,}", c["name"].lower())))
    rx: list[tuple[int, re.Pattern]] = []
    for k, c in enumerate(w["chars"]):
        solo = {**c, "name": " ".join(x for x in c["name"].split() if fam[x.lower()] < 2) or c["name"]}  # นามสกุลที่ใช้ร่วมกันไม่ชี้ตัว
        rx += [(k, r) for r in SR._char_re(solo, tw)]
        rx += [(k, re.compile(rf"\b{x}\b", re.I)) for x in re.findall(r"[a-z]{4,}", solo["name"].lower()) if x not in tw and x not in SR._COMMON]
    flat = [SR._TONE.sub("", t) for t in lines]
    try:
        d = (ask or (lambda p: _ask(p, [], cap)))(ALIAS.format(
            title=w["title"], chars="\n".join(f"{k}: {c['name']}" + (f" ({', '.join(c['alt'][:3])})" if c.get("alt") else "") for k, c in enumerate(w["chars"])),
            lines="\n".join(f"- {t[:220]}" for t in lines)))
        for k, v in (d.get("looks") if isinstance(d.get("looks"), dict) else {}).items():
            if str(k).isdigit() and int(k) < len(w["chars"]) and str(v).strip():
                w["chars"][int(k)]["look"] = str(v).strip()[:120]
        al: dict[str, set] = {}
        for x in d.get("names") or []:
            t = SR._TONE.sub("", str(x.get("word") or "").strip())
            k = int(x.get("id")) if str(x.get("id")).isdigit() else -1
            if 0 <= k < len(w["chars"]) and len(t) >= 3 and any(t in f for f in flat) and not re.fullmatch(r"[\x00-\x7f]+", t) and _alike(t, w["chars"][k]):
                al.setdefault(t, set()).add(k)
        for t, ks in al.items():
            if len(ks) == 1 and not any(r.search(t) for _, r in rx):  # คำที่รายชื่อจริงจับได้แล้ว เชื่อรายชื่อก่อน
                rx.append((next(iter(ks)), re.compile(re.escape(t))))
    except Exception as e:
        print("🎭 AI ช่วยอ่านชื่อไม่ได้ (เทียบเสียงพยัญชนะเอง):", str(e)[:100])
        for f in flat:  # แรมโบ้ = Lambo · ซันซัส = Xanxus: พยัญชนะตรงทุกตัว และเป็นคำที่เว้นวรรคแยกไว้หลังคำอย่าง คือ/ชื่อ/ถึง
            ws = f.split()
            for a, t in zip(["", *ws], ws):
                near = bool(re.search(r"(คือ|ชือ|ถึง|กับ|มี|และ|อย่าง|อยาง)$", a))
                if near and re.fullmatch(r"[ก-๙]{4,14}", t) and not any(x.search(t) for _, x in rx):
                    ks = [k for k, c in enumerate(w["chars"]) if _alike(t, c, 1.0, 3)]
                    if len(ks) == 1:
                        rx.append((ks[0], re.compile(re.escape(t))))
    out = []
    for f in flat:
        at: dict[int, int] = {}
        for k, r in rx:
            if m := r.search(f):
                at[k] = min(at.get(k, 9999), m.start())
        out.append([k for k, _ in sorted(at.items(), key=lambda v: v[1])])
    return out


def _face2(c: dict):
    """ภาพตัวละครจาก Kitsu (ภาพจากอนิเมะจริง ชัดกว่าภาพวาดมังงะ) · ไม่เจอชื่อเดียวกันเป๊ะ = None"""
    import json
    import urllib.parse
    import urllib.request
    import series as SR
    if "_pic2" not in c:
        c["_pic2"] = ""
        q = urllib.parse.urlencode({"filter[name]": c["name"], "page[limit]": 5})
        with urllib.request.urlopen(urllib.request.Request("https://kitsu.io/api/edge/characters?" + q, headers={**SR.UA, "Accept": "application/vnd.api+json"}), timeout=8) as r:
            for x in json.loads(r.read()).get("data") or []:
                a = x.get("attributes") or {}
                if _key(a.get("canonicalName") or "") == _key(c["name"]) and (a.get("image") or {}).get("original"):
                    c["_pic2"] = a["image"]["original"]
                    break
    return SR._get(c["_pic2"], 8) if c["_pic2"] else None


def refs(w: dict, ks: list[int], folder: Path, n0: int = 0) -> list[dict]:
    """ภาพทางการของตัวละครที่บทเอ่ยถึง → [{code, img (สองภาพข้างกัน ไว้เทียบหน้า), one (ภาพเดี่ยว ไว้ขึ้นคลิป), k}]"""
    import series as SR
    from PIL import Image
    folder.mkdir(parents=True, exist_ok=True)

    def one(k):
        c, ims = w["chars"][k], []
        for get in (lambda: _face2(c), lambda: SR._get(c["pic"], 8)):
            try:
                im = get()
                if im is not None:
                    ims.append(im)
            except Exception:
                pass
        if not ims:
            return None
        f, g = folder / f"ref_{k}.jpg", [folder / f"face_{k}_{q}.jpg" for q in range(len(ims))]
        for im, q in zip(ims, g):
            im.save(q, quality=92)
        h = 400
        ims = [im.resize((max(1, round(im.width * h / im.height)), h)) for im in ims]
        sh = Image.new("RGB", (sum(im.width for im in ims) + 6 * (len(ims) - 1), h), "white")
        x = 0
        for im in ims:
            sh.paste(im, (x, 0))
            x += im.width + 6
        sh.save(f, quality=90)
        return {"k": k, "img": f, "one": g}
    with ThreadPoolExecutor(6) as ex:
        got = [x for x in ex.map(one, [k for k in ks if w["chars"][k].get("pic")][:16]) if x]
    return [{**x, "code": f"R{n0 + i + 1}"} for i, x in enumerate(got)]


def eye(files: list[Path], w: dict, folder: Path) -> dict[tuple[int, str], tuple[float, float]]:
    """👁 การ์ดจอเทียบภาพกับหน้าทางการของตัวละครทุกคนในเรื่อง → {(ตัวละคร, ไฟล์): (เหมือนแค่ไหน, ห่างจากคนอื่นที่เหมือนสุดเท่าไร)}
    ไม่ใช้โควตา · ราว 5-15 วิ · การ์ดจอ/โมเดลไม่พร้อม = {}"""
    try:
        import numpy as np
        import smart as SM
        if not files or not SM.ready() or not SM._eye():
            return {}
        rf, im = [], []
        chars = [k for k, c in enumerate(w["chars"]) if c.get("pic")]
        for g in range(0, len(chars), 16):
            for x in refs(w, chars[g:g + 16], folder):
                rf += [x["k"]] * len(x["one"])
                im += x["one"]
        if len(set(rf)) < 3:
            return {}
        S = SM.eye_image([_pic(f) for f in files]) @ SM.eye_image(im).T
        own, out = np.array(rf), {}
        ks = sorted(set(rf))
        B = np.stack([S[:, own == k].max(1) for k in ks], 1)
        for i, f in enumerate(files):
            for j, k in enumerate(ks):
                out[k, f.name] = (float(B[i, j]), float(B[i, j] - np.delete(B[i], j).max()))
        return out
    except Exception as e:
        print("👁 การ์ดจอเทียบหน้าไม่ได้:", str(e)[:120])
        return {}


def verdict(v: tuple[float, float] | None, main: bool = False) -> bool | None:
    """วัดจริงกับ REBORN!: ภาพถูกคน ห่าง ≥ -.012 · คนละคน ≤ -.02 (ฮิบาริ/ซันซัส −.06) · ชัดมากคนเดียว ≥ +.035
    True = ใช่แน่ · False = ไม่ใช่ · None = ให้ AI ที่ดูภาพตัดสิน (ตัวเอกอยู่ในฉากรวมบ่อย → ปล่อยกว้างกว่า)"""
    if not v:
        return None
    s, d = v
    return True if s >= 0.8 and d >= 0.035 else False if d <= (-0.06 if main else -0.02) else None


def _key(name: str) -> set:
    """Kyouya Hibari = Hibari Kyoya"""
    return {re.sub(r"(.)\1", r"\1", x.replace("ou", "o")) for x in re.findall(r"[a-z]{3,}", name.lower())}


def merge(cast: dict, who: dict, texts: list[str], w: dict, folder: Path, n0: int = 0) -> list[dict]:
    """เติมรายชื่อที่ Gemini ทำไว้ด้วยตัวละครจริงของเรื่อง (แก้ cast/who ในตัว) → ภาพอ้างอิงแบบเดียวกับ visionmatch.names"""
    nm = named(texts, w)
    ks = [k for k, _ in Counter(k for q in nm for k in q).most_common()]
    ident: dict[int, str] = {}
    for k in ks:
        a = _key(w["chars"][k]["name"])
        best = max(cast, key=lambda c: (len(a & _key(cast[c]["name"])), -len(_key(cast[c]["name"]))), default=None)
        fam = [q for q in range(len(w["chars"])) if q != k and best and a & _key(cast[best]["name"]) & _key(w["chars"][q]["name"])]
        hit = len(a & _key(cast[best]["name"])) if best else 0
        if hit and (hit >= 2 or not fam) and best not in ident.values():
            ident[k] = best
            cast[best]["k"] = k
        else:
            ident[k] = f"A{k}"
            cast[ident[k]] = {"name": w["chars"][k]["name"], "look": w["chars"][k].get("look") or "see the R portrait", "same": set(), "k": k}
    for i, q in enumerate(nm):
        if q:
            mine = [ident[k] for k in q]
            who[i] = mine[:3]
    out = [{"code": x["code"], "img": x["img"], "who": ident[x["k"]]} for x in refs(w, ks, folder, n0)]
    print(f"🎭 บทเอ่ยชื่อตัวละคร {len(ks)} คน ใน {sum(map(bool, nm))} ประโยค · ภาพอ้างอิงทางการ {len(out)}")
    return out


def identify(files: list[Path], w: dict, rf: list[dict], cap: float = 60, ask=None) -> dict[str, dict]:
    """ภาพในคลิป → {ชื่อไฟล์: {"who": [เลขตัวละคร], "group"}} เทียบกับภาพทางการ"""
    import footage as FT
    ask = ask or _ask
    rl = "\n".join(f"{x['code']} = A{x['k']} {w['chars'][x['k']]['name']}" + (f" (in the show: {w['chars'][x['k']]['look']})" if w["chars"][x["k"]].get("look") else "") for x in rf)
    rt = [{"code": x["code"], "img": x["img"]} for x in rf]
    bl = [files[i:i + 18] for i in range(0, len(files), 18)]

    def one(b):
        try:
            tiles = [{"code": f"T{i + 1}", "img": _pic(f)} for i, f in enumerate(b)]
            d = ask(WHO.format(title=w["title"], refs=rl), FT._sheets(rt, 3, 480) + FT._sheets(tiles, 3, 480), cap).get("tiles") or {}
        except Exception as e:
            print("🎭 ดูหน้าตัวละครไม่ได้หนึ่งชุด:", str(e)[:100])
            return {}
        got = {}
        for c, v in d.items():
            m = re.fullmatch(r"T(\d+)", str(c).strip().upper())
            if not m or not 1 <= int(m[1]) <= len(b) or not isinstance(v, dict):
                continue
            ids = [int(q[1:]) for q in (str(x).strip().upper() for x in v.get("who") or []) if re.fullmatch(r"A\d+", q)]
            got[b[int(m[1]) - 1].name] = {"who": [k for k in dict.fromkeys(ids) if any(x["k"] == k for x in rf)],
                                          "group": v.get("group") is True}
        return got
    out: dict = {}
    with ThreadPoolExecutor(4) as ex:
        for g in ex.map(one, bl):
            out.update(g)
    return out


def pairs(todo: list[tuple[int, Path]], w: dict, rf: list[dict], wd: Path, cap: float = 40, ask=None) -> dict[tuple[int, str], bool]:
    """🔍 เทียบทีละคู่ภาพใหญ่: ภาพทางการ | ภาพในคลิป → คนเดียวกันไหม (อ่านรหัสสลับกันยากกว่าดูทีเดียวหลายสิบภาพ)"""
    import footage as FT
    from PIL import Image
    wd.mkdir(parents=True, exist_ok=True)
    ask, face, out = ask or _ask, {x["k"]: x["img"] for x in rf}, {}
    todo = [q for q in dict.fromkeys(todo) if q[0] in face]

    def one(b):
        tiles, nm = [], []
        for i, (k, f) in enumerate(b):
            try:
                with Image.open(face[k]) as a, Image.open(_pic(f)) as c:
                    a, c = a.convert("RGB"), c.convert("RGB")
                    im = Image.new("RGB", (960, 540), (40, 40, 40))
                    for h, x0, bw in ((a, 5, 380), (c, 400, 555)):
                        z = min(bw / h.width, 485 / h.height)
                        h = h.resize((max(1, round(h.width * z)), max(1, round(h.height * z))))
                        im.paste(h, (x0 + (bw - h.width) // 2, 48 + (485 - h.height) // 2))
                    g = wd / f"q_{k}_{f.stem}.jpg"
                    im.save(g, quality=88)
            except Exception:
                continue
            tiles.append({"code": f"Q{len(tiles) + 1}", "img": g, "key": (k, f.name)})
            nm.append(f"Q{len(tiles)}: LEFT = {w['chars'][k]['name']}" + (f" ({w['chars'][k]['look']})" if w["chars"][k].get("look") else ""))
        if not tiles:
            return {}
        try:
            d = ask(PAIR.format(title=w["title"], names="\n".join(nm)), FT._sheets(tiles, 2, 768), cap).get("tiles") or {}
        except Exception as e:
            print("🎭 เทียบคู่ภาพไม่ได้หนึ่งชุด:", str(e)[:100])
            return {}
        d = {str(c).strip().upper(): v for c, v in d.items() if isinstance(v, dict)}
        return {t["key"]: d[t["code"]].get("same") is True for t in tiles if t["code"] in d}
    with ThreadPoolExecutor(4) as ex:
        for g in ex.map(one, [todo[i:i + 6] for i in range(0, len(todo), 6)]):
            out.update(g)
    return out


def needs(nm: list[list[int]]) -> list[tuple[list[int], list[int]]]:
    """แต่ละประโยค → (ตัวที่ต้องเห็น, ตัวที่ยอมรับได้) · ตัวเอกที่พูดถึงทั้งเรื่องยอมให้ภาพเป็นคนที่ประโยคก่อนเพิ่งพูดถึง
    ("โกคุเดระ…" → "…เป็นมือขวาของสึนะ" ภาพโกคุเดระยังถูก)"""
    cnt = Counter(k for q in nm for k in set(q))
    main = {k for k, n in cnt.most_common(2) if n >= 5}
    out, prev = [], []
    for q in nm:
        new = [k for k in q if k not in main and k not in prev]
        out.append(((new or q), [] if new or not q else [k for k in prev if k not in q]))
        prev = q
    return out


def gate(shots: list[dict], own: Path, wd: Path, series: dict | None, say=lambda m: None, cap: float = 180, ask=None, alias=None) -> dict:
    """แก้ shots ในตัว · คืน {"named","wrong","fixed","left","sec"}"""
    import series as SR
    t0, st = time.time(), {"named": 0, "wrong": 0, "fixed": 0, "left": 0, "sec": 0}
    w = work_of(series)
    body = [x for x in shots if not x.get("head") and (x.get("text") or "").strip()]
    if not w or not body:
        return st
    say("ตรวจว่าตัวละครในภาพถูกคนไหม")
    nm = named([x["text"] for x in body], w, 25, alias)
    nd = needs(nm)
    cur = [str(x.get("own") or x.get("auto") or "") for x in body]
    t = [float(x.get("start") or 0) for x in body]
    st["named"] = sum(map(bool, nm))
    ks = [k for k, _ in Counter(k for q in nm for k in q).most_common()]
    rf = refs(w, ks, wd / "refs")
    have = {x["k"]: x["one"] for x in rf}
    if not rf:
        return st
    main = {k for k, n in Counter(k for q in nm for k in set(q)).most_common(2) if n >= 5}
    soft: dict[int, list[int]] = {}  # ประโยคถัดไปที่เล่าต่อโดยไม่เอ่ยชื่อ ("ยังมีฮิบาริ…" → "เขาคือ…") → ห้ามเป็นตัวประกอบคนอื่น
    for i in range(1, len(nm)):
        src = nm[i - 1] or (soft.get(i - 1, []) if i > 1 and nm[i - 2] else [])  # ต่อได้ไม่เกิน 2 ประโยค
        q = [k for k in src if k not in main]
        if not nm[i] and 1 <= len(q) <= 2 and re.match(r"\s*(แต่|และ|เขา|เธอ|ซึ่ง|โดย|จน|แถม|ทั้งยัง|คน[นี]|ชายคน|เด็กคน)", body[i]["text"]):
            soft[i] = q
            nd[i] = (q, list(main))
    todo = [i for i, q in enumerate(nm) if (q or i in soft) and not body[i].get("pin") and not (isinstance(body[i].get("gfx"), dict) and body[i]["gfx"].get("kind") and not body[i]["gfx"].get("auto"))]
    pool = sorted({f for f in own.iterdir() if f.suffix.lower() in (*VID, ".jpg", ".jpeg", ".png", ".webp") and _pic(f).is_file()
                   and not (f.suffix.lower() == ".png" and any(f.with_suffix(v).is_file() for v in VID))
                   and (not f.name.startswith("auto_") or f.name in cur)}, key=lambda f: (f.name not in cur, f.name))[:168]
    seen = identify(pool, w, rf, max(30, cap * 0.4), ask)
    img = {f.name: f for f in pool}
    look = eye(pool, w, wd / "refs")
    if look:  # Gemini ไม่ตอบบางภาพ → ใช้ผลจากการ์ดจอแทน (เฉพาะที่เหมือนคนนั้นที่สุดชัดๆ)
        for n in img:
            if n not in seen:
                seen[n] = {"who": [k for k in have if (v := look.get((k, n))) and v[0] >= 0.76 and v[1] >= 0.01], "group": False, "blind": True}
    if len(seen) < 0.4 * len(pool):
        print("🎭 ดูหน้าตัวละครได้ไม่ครบ — ใช้ภาพเดิม")
        st["sec"] = round(time.time() - t0)
        return st
    left = lambda: cap - (time.time() - t0)
    sure: dict[tuple[int, str], bool] = {}

    def has(k: int, n: str) -> bool:
        """คนนี้อยู่ในภาพนี้ไหม: ผลเทียบทีละคู่ชนะผลที่ดูรวม"""
        e = verdict(look.get((k, n)), k in main)
        if e is not None:
            return e if not e or k not in main else sure.get((k, n), True)
        if (k, n) in sure:
            return sure[k, n]
        return k in (seen.get(n) or {}).get("who", [])

    def ok(n: str, i: int) -> bool:
        if not n:
            return False
        if n in face:
            return face[n] in nd[i][0] + nd[i][1]
        if i in soft and not (set((seen.get(n) or {}).get("who", [])) - main):
            return True  # ประโยคเล่าต่อ: ภาพบรรยากาศ/ตัวเอก ใช้ได้
        if n not in seen and not any((k, n) in sure or (k, n) in look for k in nd[i][0]):
            return True  # ไม่ได้คำตอบ = ไม่ตัดสิน
        if (seen.get(n) or {}).get("blind") and any(verdict(look.get((k, n)), k in main) is None and (k, n) not in sure for k in nd[i][0] + nd[i][1]):
            return True  # AI ไม่ได้ดู และการ์ดจอไม่แน่ใจ → ไม่ตัดสิน
        if (seen.get(n) or {}).get("group") and not any(sure.get((k, n)) and has(k, n) for k in nd[i][0]):
            return len(nm[i]) >= 3
        return any(has(k, n) for k in nd[i][0] + nd[i][1])
    dur = [float(x.get("end") or 0) - float(x.get("start") or 0) for x in body]
    todo = [i for i in todo if dur[i] >= 1.0]
    face: dict[str, int] = {}
    old = list(cur)
    use = Counter(cur)

    def options(k: int, i: int) -> list[str]:
        near = {cur[q] for q in range(len(body)) if q != i and abs(t[q] - t[i]) < FAR}
        c = [n for n, v in seen.items() if has(k, n) and (not v["group"] or sure.get((k, n)) or verdict(look.get((k, n)))) and n not in near and use[n] < 3]
        return sorted(c, key=lambda n: (not (sure.get((k, n)) or verdict(look.get((k, n)))), use[n], v0(n) != k, len(seen[n]["who"]), not n.startswith("foot_"), n))

    def v0(n: str) -> int:
        return (seen[n]["who"] or [-1])[0]
    for turn in range(3):  # เทียบทีละคู่ → สลับ → เทียบภาพที่สลับมาใหม่อีกรอบ
        ask_ = []
        for i in todo:
            for k in nd[i][0]:
                if (i in soft or k in main and len(nd[i][0]) == 1 and turn == 0) and ok(cur[i], i):
                    continue  # ตัวเอกที่ดูรวมแล้วตรง ไม่ต้องเทียบซ้ำ
                ask_ += [(k, img[n]) for n in [cur[i], *(options(k, i)[:3] if not ok(cur[i], i) or k not in main else [])] if n in img and (k, n) not in sure and verdict(look.get((k, n)), k in main) is None]
        if turn < 2:  # 🖼 ตัวประกอบที่ยังไม่มีภาพ → ลองรูปของบอสที่ดูรวมแล้วไม่ชัดว่าเป็นใคร
            for k in dict.fromkeys(k for i in todo if not ok(cur[i], i) for k in nd[i][0] if k not in main and not options(k, i)):
                ask_ += [(k, f) for n, f in img.items() if not n.startswith(("foot_", "auto_")) and (k, n) not in sure and verdict(look.get((k, n))) is None and not (seen.get(n) or {}).get("group")
                         and not set((seen.get(n) or {}).get("who", [])) & main and not any(v and q[1] == n for q, v in sure.items())][:9]
        ask_ = sorted(dict.fromkeys(ask_), key=lambda q: q[0] in main)[:66 if not turn else 42]  # ตัวประกอบก่อน (ผิดคนแล้วเห็นชัด)
        if ask_ and left() > 12:
            sure.update(pairs(ask_, w, rf, wd / "pair", min(40, left()), ask))
        bad = [i for i in todo if not ok(cur[i], i)]
        if not turn:
            st["wrong"] = len(bad)
        if not bad and not ask_:
            break
        for i in bad:
            hit = ""
            for k in nd[i][0]:
                c = options(k, i)
                c = [n for n in c if sure.get((k, n)) or verdict(look.get((k, n)))] or (c if turn < 2 and k in main else [])
                if c:
                    hit = c[0]
                elif turn and k in have:  # ภาพทางการของตัวละคร (รอบแรกลองหาในรูปของบอส/ฟุตเทจก่อน)
                    for f in have[k]:
                        a = f"auto_{hashlib.sha1(f.read_bytes()).hexdigest()[:10]}.jpg"
                        if use[a] < 3 and not any(cur[q] == a and abs(t[q] - t[i]) < FAR for q in range(len(body)) if q != i):
                            if not (own / a).is_file():
                                shutil.copy(f, own / a)
                                (own / a).with_suffix(".credit").write_text(SR._cr(w), encoding="utf-8")
                            face[a] = k
                            hit = a
                            break
                if hit:
                    break
            if hit:
                use[cur[i]] -= 1
                use[hit] += 1
                cur[i] = hit
    for i in todo:
        x = body[i]
        if cur[i] != old[i]:
            for key in ("own", "auto", "hold", "auto_alts", "srs"):
                x.pop(key, None)
            x["auto" if cur[i].startswith("auto_") else "own"], x["doubt"] = cur[i], False
            st["fixed"] += 1
            print(f"🎭 ช็อต {i + 1} พูดถึง {', '.join(w['chars'][k]['name'] for k in nd[i][0])}: {old[i] or '-'} → {cur[i]}")
        elif not ok(cur[i], i):
            x["doubt"] = True
            st["left"] += 1
    st["sec"] = round(time.time() - t0)
    print(f"⏱ 🎭 ประโยคที่เอ่ยชื่อ {st['named']} · ภาพผิดคน {st['wrong']} · เปลี่ยน {st['fixed']} · ไม่มีภาพ {st['left']} · เทียบคู่ {len(sure)} · {st['sec']} วิ")
    return st
