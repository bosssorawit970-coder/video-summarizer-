"""🎭 ตัวละครต้องถูกคน (คลิปยาวเรื่องอนิเมะ/มังงะ · ธ.ค. 2026)
เคยเอารูปซันซัสไปใส่ตอนพูดถึงฮิบาริ และพูดถึงแรมโบ้แต่ไม่มีแรมโบ้ในภาพ เพราะ AI เดาหน้าจากความจำ
1. named(): ประโยคไหนเอ่ยชื่อใคร — เทียบชื่อในบทกับรายชื่อตัวละครจริงของเรื่อง (AI ช่วยเฉพาะชื่อที่สะกดต่างไป และต้องชี้คำในบทได้จริง)
2. refs(): ภาพหน้าตัวละครทางการ → ภาพอ้างอิงให้ AI เทียบหน้า แทนการเดา
3. gate(): ด่านสุดท้ายก่อนตัดต่อ — ประโยคที่เอ่ยชื่อใคร ภาพต้องมีคนนั้น · ผิด = สลับเป็นภาพที่มีคนนั้น → ภาพทางการของตัวละคร
ไม่แตะ: ช็อตที่ปักหมุด · ช็อตกราฟิก · ประโยคที่ไม่ได้เอ่ยชื่อ
⏱ ราว 20–60 วิ เพดาน 100 วิ ครั้งเดียวต่องาน · AI ใช้ไม่ได้ = ใช้ของเดิม"""
from __future__ import annotations

import hashlib
import re
import shutil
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

WHO = """You check the pictures of a finished video about "{title}". Every tile has a yellow code.
R tiles are official portraits, they are proof of who is who. A portrait may show a character older or younger than in most of the show; both count:
{refs}
For every T tile compare face, eyes, hair style AND hair colour, age, scars and clothes with the R portraits (the art style can differ, the design does not).
"who": ids of characters that are clearly recognisable and large enough for a viewer to notice, most prominent first.
"else": true when a prominent character is nobody from the R portraits.
"group": true when more than 4 characters share the picture about equally.
Two characters with the same hair colour are still different people. Not sure = leave the id out. Do not report R tiles.
Reply JSON only: {{"tiles": {{"T1": {{"who": ["A3"], "else": false, "group": false}}}}}}"""


def _pic(f: Path) -> Path:
    return f.with_suffix(".png") if f.suffix.lower() in VID else f


def _ask(pr: str, parts: list, cap: float) -> dict:
    """Gemini → AI รุ่นใหญ่ในคอม"""
    t0 = time.time()
    try:
        with P.gemini_deadline(cap * 0.6 if parts else cap):
            d = P._parse_json(P._ask_gemini_core(pr, parts))
    except Exception as e:
        print("🎭 Gemini ไม่ว่าง:", str(e)[:100])
        import eyes as EY
        if not EY.ready() or len(parts) > 12:
            raise
        d = P._parse_json(EY.ask(pr, parts, timeout=max(20, cap - (time.time() - t0))))
    if not isinstance(d, dict):
        raise RuntimeError("AI ตอบผิดรูปแบบ")
    return d


def work_of(series: dict | None) -> dict | None:
    """เรื่องหลักของคลิป (เฉพาะอนิเมะ/มังงะที่มีภาพตัวละคร)"""
    ws = [w for w in (series or {}).get("works") or [] if not w.get("film") and any(c.get("pic") for c in w.get("chars") or [])]
    return ws[0] if len(ws) == 1 and len((series or {}).get("works") or []) == 1 else None


_CON = str.maketrans({**dict.fromkeys("กขคฆ", "k"), **dict.fromkeys("จฉชฌ", "c"), **dict.fromkeys("ซศษส", "s"), **dict.fromkeys("ดฎตฏถฐทธฑฒ", "t"), **dict.fromkeys("บปผพภ", "b"),
                      **dict.fromkeys("ฝฟ", "f"), **dict.fromkeys("นณ", "n"), **dict.fromkeys("รลฬ", "l"), "ม": "m", "ย": "y", "ญ": "y", "ว": "w", "ห": "h", "ฮ": "h", "ง": "n"})


def _alike(word: str, c: dict) -> bool:
    """คำไทยที่ AI ชี้ ออกเสียงใกล้ชื่อตัวละครจริงไหม (แรมโบ้~Lambo · ซันซัส~Xanxus · วองโกเล่≠Reborn)"""
    from difflib import SequenceMatcher
    a = re.sub(r"[^a-z]", "", re.sub(r".์", "", word).translate(_CON))
    for n in [c["name"], *c["name"].split(), *[x for x in c.get("alt") or [] if x.isascii()]]:
        b = re.sub(r"[aeiou]", "", re.sub(r"(.)\1", r"\1", n.lower().replace("ts", "s").replace("ch", "c").replace("sh", "s").replace("ph", "f").replace("th", "t").replace("ng", "n")))
        b = re.sub(r"[^a-z]", "", b).translate(str.maketrans({"x": "s", "z": "s", "j": "c", "g": "k", "q": "k", "d": "t", "p": "b", "v": "w", "r": "l"}))
        if a and b and SequenceMatcher(None, a, b).ratio() >= 0.65:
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
        print("🎭 AI ช่วยอ่านชื่อไม่ได้ (ใช้เฉพาะชื่อที่สะกดตรง):", str(e)[:100])
    out = []
    for f in flat:
        at: dict[int, int] = {}
        for k, r in rx:
            if m := r.search(f):
                at[k] = min(at.get(k, 9999), m.start())
        out.append([k for k, _ in sorted(at.items(), key=lambda v: v[1])])
    return out


def refs(w: dict, ks: list[int], folder: Path, n0: int = 0, cap: float = 15) -> list[dict]:
    """ภาพหน้าทางการของตัวละครที่บทเอ่ยถึง → [{code, img, k}]"""
    import series as SR
    folder.mkdir(parents=True, exist_ok=True)

    def one(k):
        try:
            f = folder / f"ref_{k}.jpg"
            if not f.is_file():
                SR._get(w["chars"][k]["pic"], 8).save(f, quality=90)
            return {"k": k, "img": f}
        except Exception:
            return None
    ks = [k for k in ks if w["chars"][k].get("pic")][:16]
    with ThreadPoolExecutor(6) as ex:
        got = [x for x in ex.map(one, ks) if x]
    return [{**x, "code": f"R{n0 + i + 1}"} for i, x in enumerate(got)]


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
        else:
            ident[k] = f"A{k}"
            cast[ident[k]] = {"name": w["chars"][k]["name"], "look": w["chars"][k].get("look") or "see the R portrait", "same": set()}
    for i, q in enumerate(nm):
        if q:
            mine = [ident[k] for k in q]
            who[i] = mine[:3]
    out = [{"code": x["code"], "img": x["img"], "who": ident[x["k"]]} for x in refs(w, ks, folder, n0)]
    print(f"🎭 บทเอ่ยชื่อตัวละคร {len(ks)} คน ใน {sum(map(bool, nm))} ประโยค · ภาพอ้างอิงทางการ {len(out)}")
    return out


def identify(files: list[Path], w: dict, rf: list[dict], cap: float = 60, ask=None) -> dict[str, dict]:
    """ภาพในคลิป → {ชื่อไฟล์: {"who": [เลขตัวละคร], "else", "group"}} เทียบกับภาพทางการ"""
    import footage as FT
    ask = ask or _ask
    rl = "\n".join(f"{x['code']} = A{x['k']} {w['chars'][x['k']]['name']}" + (f" (in the show: {w['chars'][x['k']]['look']})" if w["chars"][x["k"]].get("look") else "") for x in rf)
    rt = [{"code": x["code"], "img": x["img"]} for x in rf]
    bl = [files[i:i + 24] for i in range(0, len(files), 24)]

    def one(b):
        try:
            tiles = [{"code": f"T{i + 1}", "img": _pic(f)} for i, f in enumerate(b)]
            d = ask(WHO.format(title=w["title"], refs=rl), FT._sheets(rt + tiles, 3, 480), cap).get("tiles") or {}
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
                                          "else": v.get("else") is True, "group": v.get("group") is True}
        return got
    out: dict = {}
    with ThreadPoolExecutor(3) as ex:
        for g in ex.map(one, bl):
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


def gate(shots: list[dict], own: Path, wd: Path, series: dict | None, say=lambda m: None, cap: float = 100, ask=None, alias=None) -> dict:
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
    have = {x["k"]: x["img"] for x in rf}
    if not rf:
        return st
    todo = [i for i, q in enumerate(nm) if q and not body[i].get("pin") and not (isinstance(body[i].get("gfx"), dict) and body[i]["gfx"].get("kind") and not body[i]["gfx"].get("auto"))]
    pool = sorted({f for f in own.iterdir() if f.suffix.lower() in (*VID, ".jpg", ".jpeg", ".png", ".webp") and _pic(f).is_file()
                   and not (f.suffix.lower() == ".png" and any(f.with_suffix(v).is_file() for v in VID))
                   and (not f.name.startswith("auto_") or f.name in cur)}, key=lambda f: (f.name not in cur, f.name))[:168]
    seen = identify(pool, w, rf, max(30, cap - 30), ask)
    if len(seen) < 0.4 * len(pool):
        print("🎭 ดูหน้าตัวละครได้ไม่ครบ — ใช้ภาพเดิม")
        st["sec"] = round(time.time() - t0)
        return st

    def ok(n: str, i: int) -> bool:
        v = seen.get(n)
        if v is None:
            return bool(n)  # ไม่ได้คำตอบ = ไม่ตัดสิน
        if v["group"]:
            return len(nm[i]) >= 3
        need, also = nd[i]
        return bool(set(v["who"]) & set(need + also))
    bad = [i for i in todo if not ok(cur[i], i) and float(body[i].get("end") or 0) - t[i] >= 1.0]
    st["wrong"] = len(bad)
    use = Counter(cur)
    for i in bad:
        hit, x = "", body[i]
        near = {cur[q] for q in range(len(body)) if q != i and abs(t[q] - t[i]) < FAR}
        for k in nd[i][0]:
            c = [n for n, v in seen.items() if k in v["who"] and not v["group"] and n not in near and use[n] < 3]
            c.sort(key=lambda n: (use[n], seen[n]["who"][0] != k, len(seen[n]["who"]), seen[n]["else"], not n.startswith("foot_"), n))
            if c and (use[c[0]] < 2 or k not in have):
                hit = c[0]
            elif k in have:  # ภาพทางการของตัวละคร
                f = have[k]
                nm_ = f"auto_{hashlib.sha1(f.read_bytes()).hexdigest()[:10]}.jpg"
                if nm_ not in near and use[nm_] < 3:
                    shutil.copy(f, own / nm_)
                    (own / nm_).with_suffix(".credit").write_text(SR._cr(w), encoding="utf-8")
                    hit = nm_
                elif c:
                    hit = c[0]
            if hit:
                break
        if not hit:
            x["doubt"] = True
            st["left"] += 1
            continue
        old = cur[i]
        for key in ("own", "auto", "hold", "auto_alts", "srs"):
            x.pop(key, None)
        x["auto" if hit.startswith("auto_") else "own"], x["doubt"] = hit, False
        use[old] -= 1
        use[hit] += 1
        cur[i] = hit
        st["fixed"] += 1
        print(f"🎭 ช็อต {i + 1} พูดถึง {', '.join(w['chars'][k]['name'] for k in nd[i][0])}: {old or '-'} → {hit}")
    st["sec"] = round(time.time() - t0)
    print(f"⏱ 🎭 ประโยคที่เอ่ยชื่อ {st['named']} · ภาพผิดคน {len(bad)} · แก้ {st['fixed']} · ไม่มีภาพ {st['left']} · {st['sec']} วิ")
    return st
