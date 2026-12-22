"""🎯 Gemini ดูรูปของบอส + ฉากจากคลิปต้นฉบับ พร้อมบททั้งเรื่อง แล้วเลือกภาพให้ทุกช็อต
ทำไมไม่ใช้การ์ดจอ (CLIP): CLIP ไม่รู้จักชื่อตัวละคร (เคยใส่รูปชนเผ่าใส่หน้ากากแทน KickHopper, เอาคนอื่นแทนตัวที่พูดถึง)
⏱ ระบุภาพ+จับคู่ ~40-90 วิ (เพดาน 150) + ตรวจซ้ำทุกช็อต ~20-60 วิ (เพดาน 90) · Gemini ไม่ว่าง → เรียงตามลำดับรูปที่บอสอัป (ไม่เดามั่ว)"""
from __future__ import annotations

import hashlib
import time
from collections import Counter
from pathlib import Path

import pipeline as P

VID = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
BLOCK = 46  # จับคู่ทีละกี่ช็อต (ถามทีเดียวทั้งเรื่อง รุ่นเล็กตอบภาพเดิมวนๆ)
IDENT = """You know pop culture, films, TV, sports and history very well. Contact sheets follow; every tile has a yellow code.
P-codes = the editor's own photos (uploaded roughly in story order). V-codes = scenes cut from source footage.
They will illustrate this Thai documentary. Title: {title}
Full narration:
{script}

For every tile: "is" = what it really shows, max 9 words: exact character / person / form / object / place, using the names in the narration, plus the action or mood
(e.g. "Tendou alone, confident", "TheBee with Shadow troopers"). Similar-looking characters are different characters; write "unknown man" if unsure.
"ok" = false when its main subject is nothing the narration ever talks about (random passer-by, unrelated object, unrelated event, blur, title card).
Reply JSON only: {{"tiles": {{"P1": {{"is": "...", "ok": true}}}}}}"""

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
        bl[-2] += bl.pop()
    with ThreadPoolExecutor(3) as ex:
        return list(ex.map(one, bl))


def ask(texts: list[str], tiles: list[dict], title: str, cap: float = 150, say=lambda m: None, only: set[int] | None = None) -> dict | None:
    """tiles = [{code, img}] → {"tiles": {code: คำบรรยาย}, "lines": {i: [code, …]}} · ใช้ไม่ได้ = None"""
    import footage as FT
    parts, codes, t0 = FT._sheets(tiles), {t["code"] for t in tiles}, time.time()
    say(f"Gemini ดูว่าภาพ {len(tiles)} ใบคือใคร/อะไร")
    seen, bad = {}, set()
    try:
        d = _call(IDENT.format(title=(title or "-")[:200], script="\n".join(t[:220] for t in texts)[:30000]), parts, cap * 0.4)
        for c, v in (d.get("tiles") or {}).items():
            c = str(c).strip().upper()
            v = v if isinstance(v, dict) else {"is": v}
            if c in codes:
                seen[c] = str(v.get("is") or "")[:90]
                if v.get("ok") is False and c[0] == "V":  # รูปที่บอสให้มาไม่ทิ้ง
                    bad.add(c)
        if len(bad) > 0.8 * sum(c[0] == "V" for c in codes):
            bad = set()
    except Exception as e:
        print("🎯 Gemini ระบุภาพไม่ได้ (จับคู่ต่อเลย):", str(e)[:160])
    good = codes - bad
    lines = "\n".join(f"{i + 1}. {t[:220]}" for i, t in enumerate(texts))
    desc = "\n".join(f"{c}: {seen[c]}" for c in (t["code"] for t in tiles) if c in seen and c in good) or "-"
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
                got[i] = [c for c in dict.fromkeys(str(v).strip().upper() for v in x.get("pick") or []) if c in good][:6]
        if len(got) < 0.6 * len(b):
            raise RuntimeError(f"ตอบไม่ครบ {len(got)}/{len(b)}")
        return got
    got: dict[int, list[str]] = {}
    for g in _blocks(want, one, cap - (time.time() - t0)):
        got.update(g or {})
    print(f"🎯 Gemini ({P.LAST_GEMINI_MODEL[0]}) ระบุ {len(seen)} ภาพ · ทิ้งที่ไม่เกี่ยว {len(bad)} · จับคู่ {len(got)}/{len(want)} ช็อต · {time.time() - t0:.0f} วิ")
    if only is None and (len(got) < 0.7 * len(texts) or sum(1 for v in got.values() if v) < 0.3 * len(texts)):
        return None
    return {"tiles": seen, "lines": got} if got else None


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
           cap: float = 90, say=lambda m: None) -> tuple[list[str], set[int], bool]:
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
        good = [c for c in (str(v).strip().upper() for v in x.get("better") or []) if c in info and c != out[i]]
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


def choose(lines: dict[int, list[str]], n: int, lens: list[float], info: dict[str, dict]) -> list[str]:
    """ตัวเลือกของ AI → ภาพเดียวต่อช็อต: ตรงก่อน แล้วค่อยกันซ้ำ · "" = ใช้ภาพก่อนหน้าต่อ
    info[code] = {"key": กุญแจภาพซ้ำ, "len": ความยาวคลิป (รูป = 0)}"""
    uses: Counter = Counter()
    seq: list[str] = []  # กุญแจภาพของแต่ละช็อต
    out: list[str] = []
    held = 0.0
    for i in range(n):
        picks = [(c, 0.25 * r) for r, c in enumerate(lines.get(i) or [])]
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
           say=lambda m: None, cap: float = 150) -> dict:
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
    r = ask(texts, tiles, title, cap, say) if ST.vision_ready() else None
    codes = choose(r["lines"], len(texts), lens, info) if r else by_order(len(texts), [t["code"] for t in tiles if t["code"][0] == "P"])
    doubt: set[int] = set()
    if r:
        codes, doubt, _ = verify(texts, lens, codes, tiles, r["tiles"], info, title, 90, say)
        doubt |= {i for i in range(len(texts)) if not r["lines"].get(i) and lens[i] > 2.5 and not codes[i]}
    print(f"⏱ 🎯 จับคู่ภาพทั้งเรื่อง ({'Gemini ดูภาพ' if r else 'ตามลำดับรูปที่อัป'}) {len(tiles)} ภาพ {len(texts)} ช็อต "
          f"· ใช้ {len(set(c for c in codes if c))} ภาพ · {time.time() - t0:.0f} วิ")
    return {"pick": [src.get(c) for c in codes], "how": "gemini" if r else "order", "doubt": doubt,
            "seen": {(src[c].name if isinstance(src[c], Path) else c): v for c, v in (r or {}).get("tiles", {}).items() if c in src}}
