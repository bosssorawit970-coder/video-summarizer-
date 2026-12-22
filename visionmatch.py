"""🎯 Gemini ดูรูปของบอส + ฉากจากคลิปต้นฉบับ พร้อมบททั้งเรื่อง แล้วเลือกภาพให้ทุกช็อต
ทำไมไม่ใช้การ์ดจอ (CLIP): CLIP ไม่รู้จักชื่อตัวละคร (เคยใส่รูปชนเผ่าใส่หน้ากากแทน KickHopper, เอาคนอื่นแทนตัวที่พูดถึง)
⏱ จับคู่ ~20-60 วิ (เพดาน 150) + ตรวจซ้ำทุกช็อต ~20-60 วิ (เพดาน 90) · Gemini ไม่ว่าง → เรียงตามลำดับรูปที่บอสอัป (ไม่เดามั่ว)"""
from __future__ import annotations

import hashlib
import time
from collections import Counter
from pathlib import Path

import pipeline as P

VID = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
PROMPT = """You edit a Thai YouTube documentary and you know pop culture, history, sports, films and TV very well.
Title: {title}

Contact sheets follow. Every tile has a yellow code.
P-codes = the editor's own photos, uploaded roughly in story order. V-codes = scenes from the source footage.

Full narration, numbered:
{lines}

Step 1: for every tile write what it really shows (max 8 words). Identify the exact character / person / form / object / team by name when you can,
using the names in the narration. Similar-looking characters are different characters.
Step 2: for EVERY narration line choose up to 4 tiles, best first, that honestly show what that line talks about:
- the line's subject must be the subject of the tile (resolve pronouns from the lines before it);
- line about an object/weapon/device -> a tile of that object; about a fight move -> a tile of that move; about two people -> a tile with both;
- a thoughtful line about a person -> that person (face or out of costume before in-costume);
- never choose a tile whose main subject is a different person/character than the line's subject;
- vary: neighbouring lines should get different tiles whenever several fit;
- if no tile honestly fits, use [].
Reply JSON only: {{"tiles": {{"P1": "..."}}, "lines": [{{"id": 1, "pick": ["P3", "V12"]}}]}}"""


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


def ask(texts: list[str], tiles: list[dict], title: str, cap: float = 150, say=lambda m: None, only: set[int] | None = None) -> dict | None:
    """tiles = [{code, img}] → {"tiles": {...}, "lines": {i: [code, …]}} · ใช้ไม่ได้ = None"""
    import footage as FT
    parts = FT._sheets(tiles)
    pr = PROMPT.format(title=(title or "-")[:200], lines="\n".join(f"{i + 1}. {t[:220]}" for i, t in enumerate(texts)))
    if only:
        pr += "\nOnly these line ids need a picture now (use the other lines as context, do not output them): " + ", ".join(str(i + 1) for i in sorted(only))
    codes, t0 = {t["code"] for t in tiles}, time.time()
    for k in range(3):
        left = cap - (time.time() - t0)
        if left < 20:
            break
        say(f"Gemini ดูภาพ {len(tiles)} ใบ เทียบกับบททั้งเรื่อง" + (f" (รอบ {k + 1})" if k else ""))
        try:
            with P.gemini_deadline(left):
                d = P._parse_json(P._ask_gemini_core(pr, parts))
            got: dict[int, list[str]] = {}
            for x in d.get("lines") or []:
                try:
                    i = int(x.get("id")) - 1
                except (TypeError, ValueError):
                    continue
                if 0 <= i < len(texts):
                    got[i] = [c for c in (str(v).strip().upper() for v in x.get("pick") or []) if c in codes][:4]
            if only is not None or len(got) >= 0.7 * len(texts) and sum(1 for v in got.values() if v) >= 0.3 * len(texts):
                return {"tiles": {str(a): str(b)[:80] for a, b in (d.get("tiles") or {}).items()}, "lines": got}
            print(f"🎯 Gemini ตอบไม่ครบ ({len(got)}/{len(texts)} ช็อต) — ลองใหม่")
        except Exception as e:
            print("🎯 Gemini จับคู่ภาพไม่ได้:", str(e)[:200])
        if k < 2 and cap - (time.time() - t0) > 35:
            time.sleep(8)
    return None


VERIFY = """Final quality check of a Thai documentary edit. Title: {title}
Contact sheets with yellow codes are attached, all tiles you may use. What the tiles were identified as:
{tiles}
Every narration line and the tile now on screen for it ("-" = previous picture stays):
{lines}

Look at each picture again and be strict. List every line whose picture is WRONG: different person/character/form/object than the line's subject,
or it contradicts the line (e.g. happy scene for a death, wrong fighter winning). General but correct-subject pictures are fine, do not list them.
Also list "-" lines longer than 5 s where some tile truly fits.
For each, give up to 3 better codes ([] if no tile honestly fits).
Reply JSON only: {{"wrong": [{{"id": 12, "better": ["V3"]}}]}}"""


def verify(texts: list[str], lens: list[float], codes: list[str], tiles: list[dict], seen: dict, info: dict, title: str,
           cap: float = 90, say=lambda m: None) -> tuple[list[str], set[int], bool]:
    """🔍 Gemini ตรวจซ้ำทุกช็อต: ผิด → เปลี่ยนเป็นภาพที่ตรงกว่า · ไม่มีภาพที่ตรง → ไม่ใส่ภาพผิด + แจ้งบอส
    → (codes ใหม่, ช็อตที่ไม่มั่นใจ, ตรวจสำเร็จไหม)"""
    import footage as FT
    say("Gemini ตรวจซ้ำทุกช็อตว่าภาพตรงประโยค")
    pr = VERIFY.format(title=(title or "-")[:200], tiles="\n".join(f"{k}: {v}" for k, v in seen.items())[:9000],
                       lines="\n".join(f"{i + 1}. [{codes[i] or '-'}] ({lens[i]:.0f}s) {t[:200]}" for i, t in enumerate(texts)))
    try:
        with P.gemini_deadline(cap):
            d = P._parse_json(P._ask_gemini_core(pr, FT._sheets(tiles)))
        wrong = d["wrong"]
    except Exception as e:
        print("🔍 Gemini ตรวจซ้ำไม่ได้ (ใช้ผลรอบแรก):", str(e)[:200])
        return codes, set(), False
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
        picks = [(c, 0.35 * r) for r, c in enumerate(lines.get(i) or [])]
        if not picks and held + lens[i] > 7:  # ไม่มีภาพตรง และภาพเดิมจะค้างนาน → ยืมภาพของประโยคใกล้ๆ (เรื่องเดียวกัน)
            for off in (1, 2, 3):
                for k in (i - off, i + off):
                    picks += [(c, 0.8 + 0.35 * r) for r, c in enumerate(lines.get(k) or [])]
        best, bc = "", 9e9
        for c, cost in picks:
            key, vl = info[c]["key"], info[c]["len"]
            ago = next((d for d in range(1, 9) if d <= len(seq) and seq[-d] == key), 99)
            cost += 0.3 * uses[key] + (0.9 if ago <= 2 else 0.55 if ago <= 5 else 0.25 if ago <= 8 else 0)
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
