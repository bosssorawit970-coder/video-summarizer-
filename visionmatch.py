"""🎯 Gemini ดูรูปของบอส + ฉากจากคลิปต้นฉบับ พร้อมบททั้งเรื่อง แล้วเลือกภาพให้ทุกช็อต
ทำไมไม่ใช้การ์ดจอ (CLIP): CLIP ไม่รู้จักชื่อตัวละคร (เคยใส่รูปชนเผ่าใส่หน้ากากแทน KickHopper, เอาคนอื่นแทนตัวที่พูดถึง)
⏱ ระบุภาพ+จับคู่ ~40-90 วิ (เพดาน 150) + ตรวจซ้ำทุกช็อต ~20-60 วิ (เพดาน 90) 
+ 🏷 อ่านป้ายชื่อ/ซับว่าใครเป็นใคร (เพดาน 45) + 🔍 ระบุตัวซ้ำในภาพที่ใช้จริง (เพดาน 60) · Gemini ไม่ว่าง → 👀 ตาสำรองในคอม (เพดาน 180) → เรียงตามลำดับรูปที่บอสอัป"""
from __future__ import annotations

import hashlib
import time
from collections import Counter
from pathlib import Path

import pipeline as P

VID = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
BLOCK = 46  # จับคู่ทีละกี่ช็อต (ถามทีเดียวทั้งเรื่อง รุ่นเล็กตอบภาพเดิมวนๆ)
CAST = """You know pop culture, films, TV, sports and history very well. Below is the numbered narration of a Thai documentary. Title: {title}
{lines}

1) "cast": every person, character, form/costume, creature, group and important object the narration talks about (max 24). Give each a short id C1, C2, ...
   "name" = common English name; "look" = how to recognise it in a picture (max 14 words: hair, clothes, colours, shape);
   "same" = ids that are the same person in another form (e.g. a hero in and out of costume).
2) "lines": for EVERY line the ids it is about, most important first, max 3 (resolve pronouns; a thoughtful line belongs to the person it is about;
   a line about a form/object lists that form/object first). [] only for greetings or lines about nobody.
3) "main": id of the main character.
Reply JSON only: {{"main": "C1", "cast": [{{"id": "C1", "name": "...", "look": "...", "same": ["C2"]}}], "lines": [{{"id": 1, "who": ["C1"]}}]}}"""

IDENT = """You know pop culture, films, TV, sports and history very well. Contact sheets follow; every tile has a yellow code.
P-codes = the editor's own photos (uploaded roughly in story order). V-codes = scenes cut from source footage.
Documentary title: {title}
Cast to look for:
{cast}

For EVERY tile: "is" = what it really shows, max 9 words, with action or mood;
"who" = cast ids that are clearly visible as the main subject, [] when none of them is (extras, other people, cars, food, rooms, weddings, landscapes, blur).
Be strict: a dark-haired man in a suit is not automatically the main character. Compare with the P photos and the "look" column. If unsure, leave him out.
"text" = true if burned-in subtitles, credits, a title card or a channel logo is visible.
"host" = true if a YouTuber, streamer or presenter who is not part of the story is visible: talking to the camera, in a bedroom/studio,
or as a small face-cam bubble or box over other pictures.
Reply JSON only: {{"tiles": {{"P1": {{"is": "...", "who": ["C1"], "text": false, "host": false}}}}}}"""

NAMES = """You identify who is who in source footage by EVIDENCE, not by guessing from looks. Documentary title: {title}
Cast:
{cast}
{titles}
Every tile (yellow code) is a frame where text is on screen: subtitles in any language, name labels, transformation/move calls, episode titles.
1) Read the text. It can prove identity: a label next to a person, a transformation or move call of a known form, a caption that describes the picture.
   Careful: a name spoken in a subtitle is usually the person being talked TO or ABOUT, not the speaker. Use the conversation around it.
2) "proof": tiles where you are sure who a visible person/character is, because of text + picture.
   "who" = cast id, "solo" = true only when that one is clearly the only main subject, "why" = the text that proves it (max 12 words).
3) "looks": for each proven cast id, how to recognise that one in this footage (max 22 words: face, hair, glasses, clothes, colours, jewellery).
   When two people are easily mixed up, say what tells them apart.
Leave out everything you are not sure about. Empty lists are fine.
Reply JSON only: {{"proof": [{{"tile": "L3", "who": "C2", "solo": true, "why": "..."}}], "looks": {{"C2": "..."}}}}"""

CONFIRM = """Independent identity check. Pictures from a finished edit follow, every tile has a yellow code T1, T2, ...
R tiles are proven references: {refs}
Cast:
{cast}
For every T tile list "who": cast ids clearly visible as main subject. Compare face, hair, glasses, clothes and armour colours with the references and the descriptions.
Similar looking people are different people. [] = none of the cast. Use ["?"] when you cannot tell.
Reply JSON only: {{"tiles": {{"T1": ["C1"], "T2": ["?"]}}}}"""

TEXTCHK = """Every tile is one frame of a video clip, with a yellow code. List the codes of tiles where text was burned into the video:
subtitles in any language, credits, titles, channel names or logos. Text that is part of the filmed scene (signs, screens, clothes) does not count.
Also list tiles where a YouTuber, streamer or presenter talks to the camera or sits in a small face-cam bubble.
Reply JSON only: {{"text": ["T3"]}}"""

PROMPT = """You edit a Thai YouTube documentary and you know pop culture, history, sports, films and TV very well.
Title: {title}

Contact sheets are attached, every tile has a yellow code. Identified tiles:
{tiles}

Full narration, numbered:
{lines}

For each line listed at the end choose up to 6 tiles, best first, that honestly show what that line talks about:
- the line's subject must be the subject of the tile (resolve pronouns from the lines before it);
- line about an object/weapon/device -> a tile of that object; about a fight move -> a tile of that move; about two people -> a tile with both;
- a thoughtful line about a person -> that person (face or out of costume before in-costume), in a matching mood;
- never choose a tile whose main subject is a different person/character than the line's subject;
- use MANY different tiles: neighbouring lines get different tiles, do not keep repeating one favourite tile;
- if no tile honestly fits, use [].
Reply JSON only: {{"lines": [{{"id": 1, "pick": ["P3", "V12"]}}]}}
Line ids to answer: {ids}"""


def fits(h: set, w: list, cast: dict, mine: bool = False) -> int:
    """ภาพที่มี h ใช้กับประโยคที่พูดถึง w ได้ไหม: 0 = ตัวเดียวกัน · 1 = คนเดียวกันอีกร่าง/ตัวรองของประโยค · 9 = คนละตัว"""
    if not cast or not w or w[0] in h:
        return 0
    if not h:
        return 1 if mine else 9  # รูปของบอสที่ระบุไม่ได้ → เชื่อ Gemini ได้ถ้าเลือกเอง
    return 1 if h & (cast[w[0]]["same"] | set(w[1:])) else 9


def _castlist(cast: dict) -> str:
    return "\n".join(f"{c}: {v['name']} — {v['look']}" + (f" · PROVEN in this footage: {v['proof']}" if v.get("proof") else "") for c, v in cast.items()) or "-"


def names(cast: dict, title: str, videos: list[Path], work: Path, cap: float = 45, say=lambda m: None) -> list[dict]:
    """🏷 อ่านป้ายชื่อ/ซับ/ชื่อท่าบนจอ → รู้ว่าใครเป็นใครจากหลักฐาน (เติมลง cast[..]["proof"]) + ภาพอ้างอิงที่ยืนยันแล้ว [{code, img, who}]
    เคยเอาคาเงยามะกับยากุรุมะสลับกันทั้งเรื่อง ทั้งที่ในคลิปมีป้าย PUNCH/KICK บอกอยู่ · เพดาน 45 วิ · อ่านไม่ได้ = ทำต่อแบบเดิม"""
    import footage as FT
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.time()
    fr = FT.label_frames(videos, 48)
    if not cast or not fr:
        return []
    say(f"อ่านป้ายชื่อ/ซับในคลิป {len(fr)} จังหวะ ว่าใครเป็นใคร")
    work.mkdir(parents=True, exist_ok=True)

    def grab(x):
        k, (v, s) = x
        g = work / f"L{k + 1}.jpg"
        try:
            P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.2f}", "-i", str(v), "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", str(g)], timeout=15)
        except Exception:
            return None
        return {"code": f"L{k + 1}", "img": g} if g.is_file() else None
    try:
        with ThreadPoolExecutor(4) as ex:
            tiles = [x for x in ex.map(grab, enumerate(fr)) if x]
        ti = FT.titles(videos)
        tt = "\n".join(f"Tiles {', '.join('L' + str(k + 1) for k, (v, _) in enumerate(fr) if v == q)} come from a video titled: {n}" for q, n in ti.items())
        d = _call(NAMES.format(title=(title or "-")[:200], cast=_castlist(cast), titles=tt), FT._sheets(tiles, 3, 480), max(15, cap - (time.time() - t0)))
    except Exception as e:
        print("🏷 อ่านชื่อจากคลิปไม่ได้ (ทำต่อแบบเดิม):", str(e)[:140])
        return []
    im, refs = {x["code"]: x["img"] for x in tiles}, []
    seen: Counter = Counter()
    proven = set()
    for x in d.get("proof") or []:
        if not isinstance(x, dict):
            continue
        c, w = str(x.get("tile") or "").strip().upper(), str(x.get("who") or "").strip().upper()
        if c not in im or w not in cast:
            continue
        proven.add(w)
        if x.get("solo") is True and seen[w] < 2 and len(refs) < 12 and all(r["img"] != im[c] for r in refs):
            seen[w] += 1
            refs.append({"code": f"R{len(refs) + 1}", "img": im[c], "who": w})
    lk = d.get("looks") if isinstance(d.get("looks"), dict) else {}
    for w, s in lk.items():
        w = str(w).strip().upper()
        if w in proven and str(s).strip():  # ต้องมีหลักฐานเป็นภาพด้วย ไม่ใช่คำบรรยายลอยๆ
            cast[w]["proof"] = str(s).strip()[:180]
    print(f"🏷 อ่านป้าย/ซับ {len(tiles)} จังหวะ → ยืนยันตัวได้ {len(proven)}: {', '.join(cast[w]['name'] for w in sorted(proven)) or '-'} · ภาพอ้างอิง {len(refs)} · {time.time() - t0:.0f} วิ")
    return refs


def confirm(files: list[Path], r: dict, work: Path, cap: float = 60) -> dict[str, set]:
    """🔍 ด่านสุดท้าย: ให้ Gemini ระบุตัวในภาพที่จะขึ้นคลิปจริงใหม่อีกรอบ โดยไม่บอกคำตอบรอบแรก (กันมันเชื่อคำตอบตัวเอง)
    → {ชื่อไฟล์: {id ตัวละคร}} เฉพาะภาพที่มันแน่ใจ"""
    import footage as FT
    cast, refs = r.get("cast") or {}, r.get("refs") or []
    if not cast or not files:
        return {}
    work.mkdir(parents=True, exist_ok=True)
    tiles, own = [], {}
    for f in files:
        try:
            if f.suffix.lower() in VID:
                d = float(P.probe(f)["duration"])
                g = work / f"c_{f.stem}.jpg"
                P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{d * 0.4:.2f}", "-i", str(f), "-frames:v", "1", "-vf", "scale=480:-2", str(g)], timeout=20)
            else:
                g = f
        except Exception:
            continue
        if g.is_file():
            tiles.append({"code": f"T{len(tiles) + 1}", "img": g})
            own[tiles[-1]["code"]] = f.name
    if not tiles:
        return {}
    try:
        d = _call(CONFIRM.format(refs=", ".join(f"{x['code']} = {x['who']} {cast[x['who']]['name']}" for x in refs) or "none", cast=_castlist(cast)),
                  FT._sheets(refs + tiles, 3, 480), cap)
        out = {}
        for c, w in (d.get("tiles") or {}).items():
            c = str(c).strip().upper()
            w = [str(q).strip().upper() for q in (w if isinstance(w, list) else [w])]
            if c in own and w and "?" not in w:
                out[own[c]] = {q for q in w if q in cast}
    except Exception as e:
        print("🔍 ระบุตัวซ้ำไม่ได้ (ใช้ผลรอบแรก):", str(e)[:140])
        return {}
    print(f"🔍 ระบุตัวซ้ำแบบไม่บอกคำตอบ {len(out)}/{len(tiles)} ภาพ")
    return out


def _pic(f: Path) -> Path:
    return f.with_suffix(".png") if f.suffix.lower() in VID else f


def _same(files: list[Path]) -> list[str]:
    """รูปเดียวกันที่อัปซ้ำ (คนละชื่อ) → กุญแจเดียวกัน จะได้ไม่ขึ้นซ้ำติดๆ กัน"""
    from PIL import Image
    out = []
    for f in files:
        try:
            with Image.open(f) as im:
                g = im.convert("L").resize((12, 12))
                px = list(g.getdata())
                m = sum(px) / len(px)
                out.append(hashlib.sha1(bytes(int(v > m) for v in px)).hexdigest()[:12])
        except Exception:
            out.append(str(f))
    return out


def _call(pr: str, parts: list, cap: float) -> dict:
    with P.gemini_deadline(cap):
        d = P._parse_json(P._ask_gemini_core(pr, parts))
    if not isinstance(d, dict):
        raise RuntimeError("Gemini ตอบผิดรูปแบบ")
    return d


def _blocks(ids: list[int], fn, cap: float) -> list:
    """ถามพร้อมกัน 3 ช่วง · fn(ช่วง, เวลาที่เหลือ) → ผล · ช่วงที่พลาดลองอีกครั้ง · ยังพลาด = None"""
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.time()

    def one(b):
        for k in range(2):
            left = cap - (time.time() - t0)
            if left < 15:
                return None
            try:
                return fn(b, left)
            except Exception as e:
                print("🎯 Gemini พลาดช่วงหนึ่ง:", str(e)[:160])
                if not k and left > 30:
                    time.sleep(6)
        return None
    bl = [ids[i:i + BLOCK] for i in range(0, len(ids), BLOCK)]
    if len(bl) > 1 and len(bl[-1]) < 12:
        x = bl.pop()  # ห้ามเขียน bl[-2] += bl.pop() (ไพธอนเขียนทับช่วงแรก)
        bl[-1] += x
    with ThreadPoolExecutor(3) as ex:
        return list(ex.map(one, bl))


def ask(texts: list[str], tiles: list[dict], title: str, cap: float = 150, say=lambda m: None, only: set[int] | None = None,
        videos: list[Path] | None = None, work: Path | None = None, known: dict | None = None, anime: dict | None = None) -> dict | None:
    """tiles = [{code, img}] → {"tiles": {code: คำบรรยาย}, "lines": {i: [code, …]}, "soft": {i: [code, …]}} · ใช้ไม่ได้ = None
    lines = Gemini เลือก และผ่านด่าน "ภาพต้องมีตัวละคร/ของเดียวกับที่ประโยคพูดถึง" (ตรวจด้วยโค้ด) · soft = ตัวเดียวกันแต่ Gemini ไม่ได้เลือก"""
    import footage as FT
    parts, codes, t0 = FT._sheets(tiles), {t["code"] for t in tiles}, time.time()
    order = [t["code"] for t in tiles]
    say("Gemini ทำรายชื่อตัวละครในเรื่อง")
    cast, who, main, refs = {}, {}, "", []
    if known and known.get("cast"):  # รอบหาเพิ่ม: ใช้รายชื่อ+หลักฐานชุดเดิม
        cast, who, main, refs = known["cast"], dict(known["who"]), known["main"], known["refs"]
    try:
        if cast:
            raise StopIteration
        d = _call(CAST.format(title=(title or "-")[:200], lines="\n".join(f"{i + 1}. {t[:220]}" for i, t in enumerate(texts))), [], cap * 0.3)
        for x in (d.get("cast") or [])[:24]:
            cast[str(x.get("id")).upper()] = {"name": str(x.get("name") or "")[:50], "look": str(x.get("look") or "")[:120],
                                              "same": {str(v).upper() for v in x.get("same") or []}}
        for c, v in cast.items():  # ร่างเดียวกัน = สองทาง
            v["same"] = {q for q in v["same"] if q in cast and q != c}
        for c, v in list(cast.items()):
            for q in v["same"]:
                cast[q]["same"].add(c)
        main = str(d.get("main") or "").upper()
        for x in d.get("lines") or []:
            who[int(x.get("id")) - 1] = [c for c in (str(v).upper() for v in x.get("who") or []) if c in cast][:3]
    except StopIteration:
        pass
    except Exception as e:
        print("🎯 ทำรายชื่อตัวละครไม่ได้ (จับคู่แบบไม่มีด่าน):", str(e)[:160])
        cast, who = {}, {}
    if len(who) < 0.6 * len(texts):
        cast, who = {}, {}
    if cast and not refs and (anime or (videos and work)):
        tn, port = time.time(), []
        if anime and work:  # 🎭 อนิเมะ: ภาพหน้าตัวละครทางการ = หลักฐานว่าใครเป็นใคร (เคยเอาซันซัสไปเป็นฮิบาริ)
            try:
                import castcheck as CC
                say("เทียบหน้าตัวละครกับภาพทางการ")
                port = CC.merge(cast, who, texts, anime, work / "refs")
            except Exception as e:
                print("🎭 ภาพอ้างอิงตัวละครใช้ไม่ได้:", str(e)[:120])
        refs = names(cast, title, videos, work, 45, say) if videos and work else []
        refs = port + [{**x, "code": f"R{len(port) + i + 1}"} for i, x in enumerate(refs)]
        t0 += time.time() - tn  # เวลาอ่านป้ายแยกเพดานของตัวเอง ไม่กินเวลาจับคู่
    refs = refs if cast else []
    say(f"Gemini ดูว่าภาพ {len(tiles)} ใบคือใคร/อะไร")
    seen, has, bad, texty = {}, {}, set(), set()
    anime = anime or (known or {}).get("anime")
    try:
        d = _call(IDENT.format(title=(title or "-")[:200], cast=_castlist(cast)) + ("\nThe first sheets hold PROVEN references (R codes), trust them over your own memory, compare face, hair and scars, the art style may differ (do not report R tiles): "
                  + ", ".join(f"{x['code']} = {x['who']} {cast[x['who']]['name']}" for x in refs) if refs else ""),
                  FT._sheets(refs) + parts, max(20, cap * 0.5 - (time.time() - t0)))
        for c, v in (d.get("tiles") or {}).items():
            c = str(c).strip().upper()
            v = v if isinstance(v, dict) else {"is": v}
            if c in codes:
                seen[c] = str(v.get("is") or "")[:90]
                has[c] = {q for q in (str(w).upper() for w in v.get("who") or []) if q in cast}
                if v.get("text") is True or v.get("host") is True:
                    texty.add(c)
                if c[0] == "V" and (v.get("text") is True or v.get("host") is True or (cast and not has[c])):  # ฉากที่ไม่มีใครในเรื่องเลย/มีตัวหนังสือฝัง → ทิ้ง (รูปที่บอสให้มาไม่ทิ้ง)
                    bad.add(c)
        if anime and cast:  # 👁 การ์ดจอเทียบหน้ากับภาพทางการอีกแรง (AI เคยเห็นซันซัสเป็นฮิบาริ)
            import castcheck as CC
            img = {t["code"]: Path(t["img"]) for t in tiles if t["code"] in has}
            kid = {v["k"]: c for c, v in cast.items() if "k" in v}
            ev = CC.eye(list(img.values()), anime, (work or next(iter(img.values())).parent) / "refs")
            fix = 0
            for c, f in img.items():
                for k, q in kid.items():
                    e = CC.verdict(ev.get((k, f.name)), q == main or sum(q in v for v in who.values()) >= 5)
                    if e is False and q in has[c] or e and q not in has[c]:
                        (has[c].discard if e is False else has[c].add)(q)
                        fix += 1
                if c[0] == "V" and has[c] and c in bad and c not in texty:
                    bad.discard(c)
                elif c[0] == "V" and not has[c]:
                    bad.add(c)
            print(f"👁 การ์ดจอเทียบหน้า {len(img)} ภาพ · แก้ชื่อ {fix} จุด")
    except Exception as e:
        print("🎯 Gemini ระบุภาพไม่ได้ (จับคู่ต่อเลย):", str(e)[:160])
        cast = {}
    if cast and seen:  # ฉากที่ Gemini ไม่ได้ตอบ = ไม่รู้ว่าใคร ไม่ใช้
        bad |= {c for c in codes if c[0] == "V" and c not in seen}
    good = codes - bad
    nm = lambda c: ", ".join(cast[q]["name"] for q in sorted(has.get(c) or ()) if q in cast)

    def need(i: int) -> list:
        return who.get(i) or ([main] if main in cast else [])

    sure = {x["who"] for x in refs}

    def fit(c: str, i: int) -> int:  # รูปของบอสที่ระบุตัวไม่ได้ ใช้ได้ถ้าคนที่ประโยคพูดถึงไม่มีภาพอ้างอิงให้เทียบ
        return fits(has.get(c) or set(), need(i), cast, c[0] == "P" and not (i in who and who[i] and who[i][0] in sure))
    lines = "\n".join(f"{i + 1}. {t[:220]}" for i, t in enumerate(texts))
    desc = "\n".join(f"{c}: {seen[c]}" + (f" [{nm(c)}]" if has.get(c) else "") for c in order if c in seen and c in good) or "-"
    want = sorted(only) if only is not None else list(range(len(texts)))
    say(f"Gemini จับคู่ {len(good)} ภาพ กับ {len(want)} ช็อต")

    def one(b, left):
        d = _call(PROMPT.format(title=(title or "-")[:200], tiles=desc, lines=lines, ids=", ".join(str(i + 1) for i in b)), parts, left)
        got = {}
        for x in d.get("lines") or []:
            try:
                i = int(x.get("id")) - 1
            except (TypeError, ValueError, AttributeError):
                continue
            if i in b:
                got[i] = [c for c in dict.fromkeys(str(v).strip().upper() for v in x.get("pick") or []) if c in good and fit(c, i) < 9][:6]
                got[i].sort(key=lambda c: fit(c, i))
        if len(got) < 0.6 * len(b):
            raise RuntimeError(f"ตอบไม่ครบ {len(got)}/{len(b)}")
        return got
    got: dict[int, list[str]] = {}
    for g in _blocks(want, one, cap - (time.time() - t0)):
        got.update(g or {})
    print(f"🎯 Gemini ({P.LAST_GEMINI_MODEL[0]}) ระบุ {len(seen)} ภาพ · ตัวละคร {len(cast)} · ทิ้งที่ไม่เกี่ยว {len(bad)} · จับคู่ {len(got)}/{len(want)} ช็อต · {time.time() - t0:.0f} วิ")
    if only is None and (len(got) < 0.7 * len(texts) or sum(1 for v in got.values() if v) < 0.3 * len(texts)):
        return None
    soft = {}
    if cast:
        for i in want:
            soft[i] = [c for c in sorted((c for c in order if c in good and has.get(c) and c not in got.get(i, [])), key=lambda c: (fit(c, i), c[0] == "V")) if fit(c, i) < 9]
    return {"tiles": {c: v + (f" [{nm(c)}]" if has.get(c) else "") for c, v in seen.items() if c in good}, "lines": got, "soft": soft,
            "fit": fit, "good": good, "cast": cast, "who": who, "main": main, "refs": refs, "need": need, "anime": anime} if got else None


def text_check(files: list[Path], work: Path, cap: float = 45) -> set[Path]:
    """🧹 คลิปที่ตัดมาแล้ว → ภาพต้น/กลาง/ท้ายคลิป ให้ Gemini ดูว่ามีซับ/เครดิต/โลโก้ฝังไหม → ไฟล์ที่ไม่ควรใช้"""
    import footage as FT
    work.mkdir(parents=True, exist_ok=True)
    tiles, own = [], {}
    for f in files:
        try:
            d = float(P.probe(f)["duration"])
        except Exception:
            continue
        for q in (0.12, 0.5, 0.88):
            c = f"T{len(tiles) + 1}"
            g = work / f"{c}.jpg"
            try:
                P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{d * q:.2f}", "-i", str(f), "-frames:v", "1", "-vf", "scale=320:-2", str(g)], timeout=20)
            except Exception:
                continue
            if g.is_file():
                tiles.append({"code": c, "img": g})
                own[c] = f
    if not tiles:
        return set()
    try:
        d = _call(TEXTCHK.format(), FT._sheets(tiles), cap)
        bad = {own[c] for c in (str(v).strip().upper() for v in d.get("text") or []) if c in own}
    except Exception as e:
        print("🧹 Gemini ตรวจซับในคลิปไม่ได้:", str(e)[:140])
        return set()
    print(f"🧹 ตรวจตัวหนังสือฝัง {len(files)} คลิป · ไม่ใช้ {len(bad)}")
    return bad if len(bad) < 0.7 * len(files) else set()


VERIFY = """Final quality check of a Thai documentary edit. Title: {title}
Contact sheets with yellow codes are attached, all tiles you may use. What the tiles were identified as:
{tiles}
Every narration line and the tile now on screen for it ("-" = previous picture stays):
{lines}

Look at each picture again and be strict. List every line whose picture is WRONG: different person/character/form/object than the line's subject,
or it contradicts the line (e.g. happy scene for a death, wrong fighter winning). General but correct-subject pictures are fine, do not list them.
Also list "-" lines longer than 5 s where some tile truly fits.
For each, give up to 3 better codes ([] if no tile honestly fits).
Reply JSON only: {{"wrong": [{{"id": 12, "better": ["V3"]}}]}}
Check only these line ids: {ids}"""


def verify(texts: list[str], lens: list[float], codes: list[str], tiles: list[dict], seen: dict, info: dict, title: str,
           cap: float = 90, say=lambda m: None, fit=None, ok=None) -> tuple[list[str], set[int], bool]:
    """🔍 Gemini ตรวจซ้ำทุกช็อต: ผิด → เปลี่ยนเป็นภาพที่ตรงกว่า · ไม่มีภาพที่ตรง → ไม่ใส่ภาพผิด + แจ้งบอส
    → (codes ใหม่, ช็อตที่ไม่มั่นใจ, ตรวจสำเร็จไหม)"""
    import footage as FT
    say("Gemini ตรวจซ้ำทุกช็อตว่าภาพตรงประโยค")
    parts = FT._sheets(tiles)
    tl = "\n".join(f"{k}: {v}" for k, v in seen.items())[:12000]
    ln = "\n".join(f"{i + 1}. [{codes[i] or '-'}] ({lens[i]:.0f}s) {t[:200]}" for i, t in enumerate(texts))
    res = _blocks(list(range(len(texts))), lambda b, left: [
        x for x in _call(VERIFY.format(title=(title or "-")[:200], tiles=tl, lines=ln, ids=f"{b[0] + 1}-{b[-1] + 1}"), parts, left)["wrong"]
        if str(x.get("id")).isdigit() and int(x["id"]) - 1 in b], cap)
    if all(r is None for r in res):
        print("🔍 Gemini ตรวจซ้ำไม่ได้ (ใช้ผลรอบแรก)")
        return codes, set(), False
    wrong = [x for r in res for x in (r or [])]
    out, doubt, n = list(codes), set(), 0
    if len(wrong) > 0.6 * len(texts):  # ตอบแบบเหมาผิดเกือบหมด = เชื่อไม่ได้
        print(f"🔍 Gemini บอกว่าผิด {len(wrong)}/{len(texts)} — ผิดปกติ ไม่เปลี่ยนตาม")
        return codes, set(), False
    for x in wrong:
        try:
            i = int(x.get("id")) - 1
        except (TypeError, ValueError, AttributeError):
            continue
        if not 0 <= i < len(out):
            continue
        if out[i] and out[i] in [str(v).strip().upper() for v in x.get("better") or []]:
            continue  # บอกว่าผิดแต่เสนอภาพเดิม = ภาพเดิมใช้ได้
        near = {info[out[k]]["key"] for k in (i - 1, i + 1) if 0 <= k < len(out) and out[k]}
        good = [c for c in (str(v).strip().upper() for v in x.get("better") or []) if c in info and c != out[i] and (ok is None or c in ok) and (fit is None or fit(c, i) < 9)]
        good = sorted(good, key=lambda c: sum(info[q]["key"] == info[c]["key"] for q in out if q))  # ใช้น้อยก่อน
        pick = next((c for c in good if info[c]["key"] not in near and not (c in out and info[c]["len"])), None) or (good[0] if good else "")
        if pick:
            out[i] = pick
            n += 1
        else:
            if i and out[i]:
                out[i] = ""
            doubt.add(i)
    print(f"🔍 Gemini ตรวจซ้ำ {len(texts)} ช็อต · เปลี่ยน {n} · ไม่มีภาพที่ตรง {len(doubt)}")
    return out, doubt, True


def choose(lines: dict[int, list[str]], n: int, lens: list[float], info: dict[str, dict], soft: dict | None = None) -> list[str]:
    """ตัวเลือกของ AI → ภาพเดียวต่อช็อต: ตรงก่อน แล้วค่อยกันซ้ำ · "" = ใช้ภาพก่อนหน้าต่อ
    info[code] = {"key": กุญแจภาพซ้ำ, "len": ความยาวคลิป (รูป = 0)}"""
    uses: Counter = Counter()
    seq: list[str] = []  # กุญแจภาพของแต่ละช็อต
    out: list[str] = []
    held = 0.0
    for i in range(n):
        picks = [(c, 0.25 * r + (0.3 if c[0] == "V" else 0)) for r, c in enumerate(lines.get(i) or [])]
        picks += [(c, 1.0 + 0.04 * r + (0.3 if c[0] == "V" else 0)) for r, c in enumerate((soft or {}).get(i) or [])]  # ตัวละครเดียวกัน กันภาพซ้ำ
        if not picks and held + lens[i] > 7:  # ไม่มีภาพตรง และภาพเดิมจะค้างนาน → ยืมภาพของประโยคใกล้ๆ (เรื่องเดียวกัน)
            for off in (1, 2, 3):
                for k in (i - off, i + off):
                    picks += [(c, 0.8 + 0.35 * r) for r, c in enumerate(lines.get(k) or [])]
        best, bc = "", 9e9
        for c, cost in picks:
            key, vl = info[c]["key"], info[c]["len"]
            ago = next((d for d in range(1, 11) if d <= len(seq) and seq[-d] == key), 99)
            cost += 0.45 * uses[key] + (0.9 if ago <= 2 else 0.55 if ago <= 5 else 0.3 if ago <= 10 else 0)
            if vl:
                cost += (1.2 if uses[key] else 0) + (0.5 if vl < lens[i] - 0.6 else 0)
            if cost < bc:
                best, bc = c, cost
        if best:
            key = info[best]["key"]
            held = held + lens[i] if seq and seq[-1] == key else lens[i]
            uses[key] += 1
            seq.append(key)
        else:
            held += lens[i]
            seq.append(seq[-1] if seq else "")
        out.append(best)
    if out and not out[0]:  # ช็อตแรกต้องมีภาพ
        out[0] = next((c for c in out if c), "")
    return out


def by_order(n: int, codes: list[str]) -> list[str]:
    """Gemini ไม่ว่าง: รูปของบอสเรียงตามเรื่อง → แบ่งช่วงตามลำดับที่อัป (รูปที่ 1 = ต้นเรื่อง)"""
    return [codes[min(len(codes) - 1, i * len(codes) // n)] for i in range(n)] if codes else [""] * n


def assign(texts: list[str], lens: list[float], photos: list[Path], scenes: list[dict], title: str = "",
           say=lambda m: None, cap: float = 150, videos: list[Path] | None = None, work: Path | None = None, anime: dict | None = None) -> dict:
    """photos = รูป/คลิปของบอส (ตามลำดับที่อัป) · scenes = [{video, start, len, img}] จาก footage.scene_pool
    → {"pick": [Path | scene | None ต่อช็อต], "seen": {ชื่อไฟล์: คำบรรยาย}, "how": "gemini"|"order"}"""
    tiles, src, info = [], {}, {}
    ph = [f for f in photos if _pic(f).is_file()][:90]
    keys = _same([_pic(f) for f in ph])
    for k, f in enumerate(ph):
        c = f"P{k + 1}"
        ln = 0.0
        if f.suffix.lower() in VID:
            try:
                ln = float(P.probe(f)["duration"])
            except Exception:
                ln = 4.0
        tiles.append({"code": c, "img": _pic(f)})
        src[c], info[c] = f, {"key": keys[k], "len": ln}
    for k, s in enumerate(scenes):
        c = f"V{k + 1}"
        tiles.append({"code": c, "img": s["img"]})
        src[c], info[c] = s, {"key": c, "len": s["len"]}
    if not tiles or not texts:
        return {"pick": [None] * len(texts), "seen": {}, "how": "none", "doubt": set()}
    import story as ST
    t0 = time.time()
    r = ask(texts, tiles, title, cap, say, videos=videos, work=work, anime=anime) if ST.vision_ready() else None
    pc = [t["code"] for t in tiles if t["code"][0] == "P"]
    loc = None
    if not r and pc and not scenes:  # 👀 Gemini ล่ม → ตาสำรองในคอมดูรูปแทน (เดิมเรียงตามลำดับโดยไม่ดูภาพ)
        try:
            import matcher as MT
            loc = MT.pair_long(texts, ph, title, say)
        except Exception as e:
            print("👀 ตาสำรองจับคู่คลิปยาวไม่ได้:", str(e)[:140])
    codes = choose(r["lines"], len(texts), lens, info, r["soft"]) if r else \
        [pc[k] if k is not None else "" for k in loc["pick"]] if loc else by_order(len(texts), pc)
    if loc and codes and not codes[0]:
        codes[0] = next((c for c in codes if c), "")
    doubt: set[int] = set(loc["unsure"]) if loc else set()
    if r:
        codes, doubt, _ = verify(texts, lens, codes, tiles, r["tiles"], info, title, 90, say, r["fit"], r["good"])
        doubt |= {i for i in range(len(texts)) if lens[i] > 2.5 and not codes[i]}
    print(f"⏱ 🎯 จับคู่ภาพทั้งเรื่อง ({'Gemini ดูภาพ' if r else 'ตาสำรองในคอม' if loc else 'ตามลำดับรูปที่อัป'}) {len(tiles)} ภาพ {len(texts)} ช็อต "
          f"· ใช้ {len(set(c for c in codes if c))} ภาพ · {time.time() - t0:.0f} วิ")
    rank = {i: [src[c] for c in (r["lines"].get(i) or []) + (r["soft"].get(i) or [])[:12]] for i in range(len(texts))} if r else {}
    return {"rank": rank, "pick": [src.get(c) for c in codes], "how": "gemini" if r else "local" if loc else "order", "doubt": doubt, "r": r or {},
            "seen": {(src[c].name if isinstance(src[c], Path) else c): v for c, v in (r or {}).get("tiles", {}).items() if c in src}}
