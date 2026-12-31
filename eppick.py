"""📺 คลิปยาวเล่าอนิเมะ/ซีรีส์ + ลิงก์เพลย์ลิสต์ → เลือกตอนตามเนื้อหาแต่ละช่วง แล้วเลือกฉากให้ตรงประโยค ไม่ใช้ซ้ำ (ธ.ค. 2026)
เดิม: หยิบ 8 ตอนจาก 204 มาใช้ทั้งคลิป → ภาพวน 64 จาก 158 ช็อต ช่วงวาเรีย/มิลฟีโอเร่ไม่มีภาพเลย
1. episodes(): เรื่องย่อทุกตอนจาก Kitsu (อนิเมะ · ไม่ต้องมีคีย์) หรือ TMDB (หนัง/ซีรีส์)
2. plan(): AI อ่านบท + เรื่องย่อ → แต่ละประโยคควรใช้ตอนไหน และควรเห็นภาพอะไร · AI ไม่ว่าง = เทียบชื่อตัวละคร/คำสำคัญกับเรื่องย่อเอง
3. pool(): ดูเฉพาะภาพเปลี่ยนฉาก (keyframe) ของตอนที่เลือก ~2-3 วิ/ตอน · ตัดเพลงเปิด/ปิด เครดิต จอมืดออก
4. match(): การ์ดจอคัดฉากที่เข้าข่าย → AI ดูภาพเลือก → แต่ละฉากใช้ได้ครั้งเดียว · ฉากสั้นกว่าประโยค = ต่อหลายฉาก ไม่วนซ้ำ
⏱ เพดานรวม CAP วินาที · เกินเวลา = ใช้ผลเท่าที่มี แล้วบอกว่าประโยคไหนไม่มั่นใจ"""
from __future__ import annotations

import json
import math
import re
import subprocess
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import pipeline as P

CAP = 1200.0        # ⏱ เลือกตอน + โหลด + ดูฉาก + เลือกฉาก + ตัด รวมกันไม่เกิน 20 นาที
MAX_EPS = 30        # โหลดมากสุดกี่ตอน (~7 วิ/ตอน)
MIN_LIST = 12       # เพลย์ลิสต์สั้นกว่านี้ใช้วิธีเดิม
TOPK = 7            # ให้ AI ดูกี่ฉากต่อประโยค
PHOTO, EXTRA = 0, 9000  # ep พิเศษ: รูปของบอส · คลิปเดี่ยวที่บอสส่งลิงก์มา
SEG_MIN = 1.3       # ฉากสั้นกว่านี้ไม่ใช้ (วิ)

BYE = re.compile(r"กด(?:ติดตาม|ไลก์|ไลค์|แชร์|กระดิ่ง|ซับ)|ฝากติดตาม|คอมเมนต์|เจอกัน(?:อีก)?(?:ใหม่)?(?:ใน)?(?:คลิป|ตอน|เรื่อง)(?:หน้า|ต่อไป|ใหม่|ถัดไป)|(?:แล้ว|ไว้)(?:กลับมา)?เจอกันใหม่|ดูทีหลัง|ขอบคุณที่(?:รับชม|ดู|ติดตาม)|^\s*สวัสดีครับ")  # ประโยคคุยกับคนดู → ภาพตัวเอกชัดๆ ไม่ใช่ภาพสุ่ม/ปุ่มกด

PLAN = """You are the footage researcher of a Thai YouTube video essay about the series "{title}". You know the series well.
EPISODES (code | title | synopsis):
{eps}

NARRATION (it tells the story in order; lines marked * need an answer, the others are context):
{lines}

STORY ARCS of the series:
{arcs}

The line codes L1, L2 ... and the episode codes E1, E2 ... are unrelated numberings: line L71 has nothing to do with episode E71.
For every line marked * think in this order:
"topic": what the line is about, in English, max 9 words. Resolve pronouns from the lines before; name the characters, the arc and the fight, spelled as in the synopses.
"arc": code of the arc that part of the narration is telling, "" when it is not telling the story (news, author, opinions, greetings).
"eps": the 1-3 episodes, best first, where exactly that topic is on screen, by the evidence of the titles and synopses
   (first meeting of a character = the early episode where he appears; a named arc or fight = the episodes of that arc or fight; the summary of an arc = its key episodes).
   Neighbouring lines about one topic share episodes. Lines that are not about the story (news, dates, the author, opinions, goodbye): episodes with a scene in a fitting mood.
"see": the ideal picture for that line, plain English, max 14 words: hair, clothes, age, action, place. Things a camera can see; no abstract words.
Reply JSON only: {{"lines": [{{"id": "L1", "topic": "...", "arc": "A2", "eps": ["E12", "E13"], "see": "..."}}]}}"""

ARCS = """Series: "{title}". Episode list (code | title | synopsis):
{eps}

Split the series into its story arcs in order, as fans know them (3-12 arcs; split very long arcs into their parts, e.g. training / raid / final battle).
"name": arc name in English + main opponents or key characters; "from"/"to": first and last episode code. The arcs follow each other without gaps.
Reply JSON only: {{"arcs": [{{"name": "...", "from": "E1", "to": "E19"}}]}}"""

PICK = """You are the picture editor of a Thai video essay about the series "{title}". You know the series and its characters well.
The first sheets hold R tiles: official portraits, proof of who is who: {refs}
The other sheets hold scene tiles, each with a yellow code. For every line you get candidate codes.

{lines}

For each line list the candidate codes that honestly show what the line talks about, best first, max 4:
- a line that names a character needs THAT character clearly visible (compare with the R portraits: hair, scars, clothes);
- the action or mood must fit the words; prefer clear, well composed pictures over tiny figures, blur, empty rooms or half faces;
- never list a tile with credits, subtitles, a logo or a title card, unless the line talks about the title of the show;
- no candidate fits = [].
Reply JSON only: {{"lines": [{{"id": 1, "pick": ["S12", "S7"]}}]}}"""


# ───────── ข้อมูลตอน ─────────

def _get(url: str, t: float = 12) -> dict:
    r = urllib.request.Request(url, headers={"User-Agent": "sarupclip/1.0 (personal short-video maker)", "Accept": "application/vnd.api+json"})
    with urllib.request.urlopen(r, timeout=t) as f:
        return json.loads(f.read())


_eps: dict = {}


def episodes(series: dict | None) -> list[dict]:
    """เรื่องหลักของคลิป → [{n, title, syn}] เรียงตามเลขตอน (นับต่อเนื่องทุกซีซั่น) · ไม่มีข้อมูล = []"""
    ws = (series or {}).get("works") or []
    if not ws:
        return []
    w = ws[0]
    k = f"{'tm' if w.get('film') else 'al'}:{w['id']}"
    if k in _eps:
        return _eps[k]
    out: list[dict] = []
    try:
        if w.get("film"):
            import series as SR
            if "/tv/" in str(w.get("url")):
                d = SR._tm(f"/tv/{w['id']}", language="en-US")
                ss = [s["season_number"] for s in d.get("seasons") or [] if s.get("season_number")][:12]
                with ThreadPoolExecutor(4) as ex:
                    for s in ex.map(lambda n: SR._tm(f"/tv/{w['id']}/season/{n}", language="en-US"), ss):
                        out += [{"n": len(out) + i + 1, "title": e.get("name") or "", "syn": e.get("overview") or ""} for i, e in enumerate(s.get("episodes") or [])]
        else:
            q = urllib.parse.urlencode({"filter[externalSite]": "anilist/anime", "filter[externalId]": w["id"], "include": "item"})
            ids = [x["id"] for x in _get("https://kitsu.io/api/edge/mappings?" + q).get("included") or [] if x.get("type") == "anime"]
            if ids:
                page = lambda o: _get(f"https://kitsu.io/api/edge/anime/{ids[0]}/episodes?page%5Blimit%5D=20&page%5Boffset%5D={o}&sort=number")
                first = page(0)
                tot = min(1200, int((first.get("meta") or {}).get("count") or 0))
                with ThreadPoolExecutor(6) as ex:
                    ds = [first, *ex.map(page, range(20, tot, 20))]
                out = [{"n": int(a["number"]), "title": a.get("canonicalTitle") or "", "syn": a.get("synopsis") or ""}
                       for d in ds for x in d.get("data") or [] if (a := x.get("attributes") or {}).get("number")]
    except Exception as e:
        print("📺 โหลดเรื่องย่อตอนไม่ได้:", str(e)[:140])
    out = sorted({e["n"]: e for e in out}.values(), key=lambda e: e["n"])
    if out:
        _eps[k] = out
        print(f"📺 {w['title']}: {len(out)} ตอน มีเรื่องย่อ {sum(bool(e['syn']) for e in out)}")
    return out


_EPNO = re.compile(r"(?:ตอน(?:ที่)?|\bEP(?:isode)?\.?|第|#)\s*0*(\d{1,4})", re.I)


def playlist(url: str) -> list[dict]:
    import yt_dlp
    o = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True, "playlistend": 1200}
    with yt_dlp.YoutubeDL(o) as y:
        es = [e for e in ((y.extract_info(url, download=False) or {}).get("entries") or []) if e and e.get("id")]
    return [e for e in es if "private" not in str(e.get("title") or "").lower() and "deleted video" not in str(e.get("title") or "").lower()]


def number(es: list[dict], eps: list[dict]) -> dict[int, dict]:
    """เลขตอน → คลิปในเพลย์ลิสต์ · อ่านเลขจากชื่อคลิป · ไม่มีเลข = ใช้ลำดับ เมื่อจำนวนเท่ากับจำนวนตอนจริงพอดี"""
    full = [e for e in es if float(e.get("duration") or 1200) >= 480]  # ตัวอย่าง/คลิปสั้นไม่ใช่ตอนเต็ม
    top = eps[-1]["n"] if eps else 0
    no: dict[int, dict] = {}
    dup = 0
    for e in full:
        m = _EPNO.search(str(e.get("title") or ""))
        if m and 0 < int(m[1]) <= top:
            dup += int(m[1]) in no
            no.setdefault(int(m[1]), e)
    if len(no) >= max(MIN_LIST, 0.6 * len(full)) and dup <= 0.1 * len(full):
        return no
    if len(full) >= MIN_LIST and abs(len(full) - len(eps)) <= 1:
        return {eps[i]["n"]: e for i, e in enumerate(full[:len(eps)])}
    return {}


# ───────── วางแผน: ประโยคไหนใช้ตอนไหน ─────────

_STOP = set("the a an and or of to in on at is are was were be been has have had his her their its he she they it that this with for from by as who what when "
            "but not into after before then them him all one two out up off down over also anime scene katekyo hitman episode series show season character".split())


def _tok(t: str) -> list[str]:
    return [x for x in re.findall(r"[a-z]{3,}", str(t).lower().replace("'s", "")) if x not in _STOP]


def _bm(lines: list[str], qs: list[str], names: list[list[str]], eps: list[dict], title: str = "") -> list[list[float]]:
    """ไม่ใช้ AI: ชื่อตัวละคร + คำอังกฤษของช็อต (และช็อตข้างเคียง) เทียบเรื่องย่อแบบ BM25 → คะแนนทุกตอน ต่อประโยค"""
    skip = set(_tok(title))
    docs = [Counter(_tok(e["title"] + " " + e["title"] + " " + e["syn"])) for e in eps]
    dl = [sum(d.values()) or 1 for d in docs]
    avg = sum(dl) / max(1, len(dl))
    df = Counter(x for d in docs for x in d)
    idf = {x: math.log(1 + (len(docs) - n + .5) / (n + .5)) if n < .18 * len(docs) else .05 for x, n in df.items()}  # ตัวเอกอยู่แทบทุกตอน ไม่ช่วยบอกตอน
    out, seen = [], set()
    for i in range(len(lines)):
        q: Counter = Counter()
        for off, g in ((0, 1.0), (-1, .45), (1, .35), (-2, .25), (2, .15)):
            if 0 <= i + off < len(lines):
                for x in set(_tok(qs[i + off])) - skip:
                    q[x] += g
                for nm in names[i + off]:
                    for x in set(_tok(nm)):
                        q[x] += 2.2 * g
        new = [x for nm in names[i] for x in _tok(nm) if x not in seen]
        seen |= set(new)
        sc = []
        for d, L, e in zip(docs, dl, eps):
            s = sum(g * idf.get(x, 0) * d[x] * 2.2 / (d[x] + 1.2 * (.8 + .2 * L / avg)) for x, g in q.items() if x in d)
            sc.append(s * (1.25 if new and any(x in d for x in new) and e["n"] <= min(e2["n"] for d2, e2 in zip(docs, eps) if any(x in d2 for x in new)) + 2 else 1))
        out.append(sc)
    return out


def _arcs_text(arcs: list[dict]) -> str:
    return "\n".join(f"A{k + 1} | {a['name']} | E{a['from']}-E{a['to']}" for k, a in enumerate(arcs)) or "(unknown)"


def arcs_of(eps: list[dict], title: str, memo: Path, cap: float = 60) -> list[dict]:
    """เรื่องนี้แบ่งเป็นภาคอะไร ตอนไหนถึงไหน (ถามครั้งเดียวต่อเรื่อง จำไว้ใช้กับคลิปต่อไป) · ไม่ได้ = []"""
    old: list[dict] = []
    for f in (memo, memo.with_suffix(".local.json")):  # ของ Gemini ใช้เลย · ของ AI ในคอม = เก็บไว้สำรอง ลองถาม Gemini ใหม่
        try:
            old = old or json.loads(f.read_text(encoding="utf-8")) if f.is_file() else old
            if old and f is memo:
                return old
        except Exception:
            pass
    top, t0 = eps[-1]["n"], time.time()

    def ok(d: dict) -> list[dict]:
        num = lambda v: int(m[0]) if (m := re.search(r"\d+", str(v))) else 0
        out = [{"name": str(x.get("name") or "")[:90], "from": num(x.get("from")), "to": num(x.get("to"))} for x in d.get("arcs") or []]
        out = sorted((a for a in out if a["name"] and 0 < a["from"] <= a["to"] <= top), key=lambda a: a["from"])
        cover = len({n for a in out for n in range(a["from"], a["to"] + 1)})
        return out if len(out) >= 2 and cover >= .7 * top else []

    def text(n: int) -> str:
        return ARCS.format(title=title, eps="\n".join(f"E{e['n']} | {e['title'][:50]} | {e['syn'][:n]}" for e in eps))
    got: list[dict] = []
    ex = ThreadPoolExecutor(2)

    def local() -> dict:
        import eyes as EY
        return P._parse_json(EY.ask(text(max(0, min(110, 26000 // len(eps) - 60))), None, timeout=cap + 30)) if EY.ready() else {}
    fs = [ex.submit(lambda: _gem(text(max(60, min(200, 40000 // len(eps)))), None, cap)), ex.submit((lambda: {"arcs": old}) if old else local)]
    ex.shutdown(wait=False)
    for f, by in zip(fs, ("Gemini", "AI ในคอม")):  # Gemini ก่อน · ล่ม = ใช้ของ AI ในคอมที่ถามคู่กันไว้
        try:
            got = ok(f.result(timeout=max(2, cap + 32 - (time.time() - t0))))
        except Exception as e:
            print(f"📺 แบ่งภาคด้วย {by} ไม่ได้:", str(e)[:120])
        if got:
            print(f"⏱ 📺 แบ่งภาคได้ {len(got)} ภาค ({by}) {time.time() - t0:.0f} วิ: " + " · ".join(f"{a['name'][:28]} {a['from']}-{a['to']}" for a in got))
            try:
                memo.parent.mkdir(parents=True, exist_ok=True)
                (memo if by == "Gemini" else memo.with_suffix(".local.json")).write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
            break
    return got


_SLOW: dict[str, float] = {}


_FULL = {"bad": 0, "until": 0.0}


def _gem(pr: str, parts: list | None, cap: float, each: float = 26, big: bool = False, gen: dict | None = None) -> dict:
    """ถาม Gemini แบบไม่รอค้าง: รอบละไม่เกิน each วิ ไม่ตอบ/503 = สลับรุ่นลองใหม่ทันที (ช่วงค่ำรุ่นเดียวค้างทีละ 60 วิ ทั้งที่รุ่นข้างๆ ตอบใน 8 วิ)"""
    import os
    import urllib.error
    t0, k, last = time.time(), 0, ""
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("ไม่มีคีย์ Gemini")
    body = json.dumps({"contents": [{"role": "user", "parts": [{"text": pr}, *(parts or [])]}],
                       "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json", **(gen or {})}}).encode()
    while (left := cap - (time.time() - t0)) > 6:
        if time.time() < _FULL["until"]:
            raise RuntimeError(f"โควตา Gemini เต็มทุกรุ่นตอนนี้ (429) · พัก {_FULL['until'] - time.time():.0f} วิ")
        ms = list(P.gemini_models() or P.GEMINI_FALLBACK)
        lite, full = [m for m in ms if "lite" in m], [m for m in ms if "lite" not in m]
        ms = full[:3] if big and full else lite[:3] + full[:1]  # big = งานเขียน/คิด เอาเฉพาะรุ่นใหญ่ (คนเรียกมีรุ่นเล็กสำรองคู่ไว้)
        if not ms:
            raise RuntimeError("โควตา Gemini วันนี้หมดทุกรุ่น")
        m = min(ms, key=lambda x: (time.time() - _SLOW.get(x, 0) < 90, _SLOW.get(x, 0), ms.index(x)))  # รุ่นที่เพิ่งค้าง/503 ไว้ทีหลัง
        k += 1
        try:
            with P.gemini_quick(), P.gemini_deadline(min(left, each)):
                d = P._gemini_post(m, body, key)
            text = "".join(p.get("text", "") for p in (((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []))
            out = P._parse_json(text)
            _FULL["bad"] = 0
            if isinstance(out, dict):
                return out
            last = "ตอบผิดรูปแบบ"
        except urllib.error.HTTPError as e:
            last = f"{m} {e.code}"
            _SLOW[m] = time.time()
            if e.code == 429:  # ติดกัน 12 ครั้งไม่มีรุ่นไหนตอบ = โควตาเต็มจริง → ไป AI ในคอมเลย ไม่รอขั้นละ 95 วิ
                _FULL["bad"] += 1
                if _FULL["bad"] >= 12:
                    _FULL.update(bad=0, until=time.time() + 90)
            if e.code == 429 and "perday" in str(getattr(e, "_raw", "")).lower().replace("_", ""):
                P._gemini_spent[m] = P._pt_today()
            elif e.code == 404:  # รุ่นที่ Google ปิดแล้ว → วันนี้ไม่ต้องลองอีก
                P._gemini_spent[m] = P._pt_today()
                continue
            elif e.code in (400, 401, 403):
                raise RuntimeError(f"Gemini ปฏิเสธ ({e.code})") from None
            time.sleep(min(3 if e.code != 429 else 8, max(0, left - 6)))
        except Exception as e:
            last = str(e)[:80]
            _SLOW[m] = time.time()
    raise RuntimeError(f"Gemini ไม่ตอบใน {cap:.0f} วิ ({k} ครั้ง · {last})")


def _read(d: dict, b: list[int], have: set[int]) -> dict[int, dict]:
    """คำตอบของ AI → {ประโยค: {...}} · AI รุ่นเล็กเคยเอาเลขประโยคไปตอบเป็นเลขตอน (ประโยค 71 → ตอน 71) = ทิ้งเลขตอนชุดนั้น ใช้แค่หัวข้อ"""
    g = {}
    num = lambda v: int(m[0]) if (m := re.search(r"\d+", str(v))) else 0
    for x in d.get("lines") or []:
        i = num(x.get("id")) - 1
        if i in b:
            e = [n for q in x.get("eps") or [] if (n := num(q)) in have]
            g[i] = {"eps": list(dict.fromkeys(e))[:3], "see": str(x.get("see") or "").strip()[:160], "topic": str(x.get("topic") or x.get("t") or "").strip()[:120], "arc": num(x.get("arc") or x.get("a") or "")}
    same = sum(bool(v["eps"]) and abs(v["eps"][0] - i - 1) <= 1 for i, v in g.items())
    if len(g) >= 6 and same > .3 * len(g):
        print(f"📺 AI สับสนเลขประโยคกับเลขตอน {same}/{len(g)} — ใช้หัวข้อเทียบเรื่องย่อแทน")
        for v in g.values():
            v["eps"] = []
    return g


def _mix(got: dict[int, dict], lines: list[str], qs: list[str], names: list[list[str]], eps: list[dict], title: str, arcs: list[dict]) -> list[list[int]]:
    """รวมหลักฐาน 3 ทาง → 3 ตอนต่อประโยค: ภาคที่กำลังเล่า (กรอบ) · หัวข้อ/ชื่อตัวละครเทียบเรื่องย่อ · เลขตอนที่ AI บอก"""
    n, no = len(lines), [e["n"] for e in eps]
    main = {x for x, c in Counter(x for g in names for x in set(g)).most_common(2) if c >= 5}  # ตัวเอกอยู่ทุกตอน ไม่ช่วยชี้ตอน
    names = [[x for x in g if x not in main] for g in names]
    top = [(got.get(i) or {}).get("topic") or "" for i in range(n)]
    B = _bm(lines, top, names, eps, title)
    text = {e["n"]: set(_tok(e["title"] + " " + e["syn"])) for e in eps}
    df = Counter(x for t in text.values() for x in t)
    rare = [{x for nm in names[i] for x in _tok(nm) if 0 < df[x] < .18 * len(eps)} for i in range(n)]  # ชื่อตัวละครที่ไม่ได้อยู่ทุกตอน
    arc: list[int] = [k - 1 if 0 < (k := int((got.get(i) or {}).get("arc") or 0)) <= len(arcs) else -1 for i in range(n)]
    for i in range(n):  # AI ไม่ได้ตอบประโยคนี้ → ภาคเดียวกับประโยคก่อนและหลัง ถ้าตรงกัน (หรือมีข้างเดียว)
        if i not in got:
            a = next((arc[q] for q in range(i - 1, max(-1, i - 9), -1) if q in got), -1)
            b = next((arc[q] for q in range(i + 1, min(n, i + 9)) if q in got), -1)
            arc[i] = a if a == b or b < 0 else b if a < 0 else min(a, b)
    run, out = [0.5] * n, []
    i = 0
    while i < n:  # เล่าภาคเดียวกันติดๆ กัน → ไล่ตามลำดับเรื่องในภาคนั้น
        j = i
        while j + 1 < n and arc[j + 1] == arc[i]:
            j += 1
        for q in range(i, j + 1):
            run[q] = (q - i + .5) / (j - i + 1)
        i = j + 1
    for i in range(n):
        g, sc = got.get(i) or {}, Counter()
        a = arcs[arc[i]] if arc[i] >= 0 else None
        inn = (lambda e: a["from"] <= e <= a["to"]) if a else (lambda e: True)
        for r, e in enumerate(g.get("eps") or []):
            sc[e] += (1.0, .8, .65)[r] * (.55 if rare[i] and not rare[i] & text[e] else 1) * (1 if inn(e) else .45)
        b = sorted(((v * (1 if inn(e) else .6), e) for v, e in zip(B[i], no)), reverse=True)[:3]
        for r, (v, e) in enumerate(b):
            if v > max(1.5, .45 * b[0][0]):
                sc[e] += (.75, .55, .4)[r]
                for q in g.get("eps") or []:
                    if e != q and abs(e - q) <= 2:  # ตอนติดกัน = ศึก/ช่วงเดียวกัน
                        sc[q] += .3
        if a and (ins := [e for e in no if inn(e)]):
            sc[ins[min(len(ins) - 1, int(run[i] * len(ins)))]] += .35
        out.append([e for e, _ in sc.most_common(3)])
    for i in range(n):
        if not out[i]:
            near = [q for d in range(1, 12) for q in (i - d, i + d) if 0 <= q < n and out[q]][:2]
            out[i] = list(dict.fromkeys(x for q in near for x in out[q][:2]))[:3]
    return out


def plan(lines: list[str], qs: list[str], names: list[list[str]], eps: list[dict], have: set[int], title: str, cap: float = 110, ask=None, memo: Path | None = None, arcs: list[dict] | None = None) -> dict:
    """→ {"eps": [[เลขตอน]] ต่อประโยค, "see": [คำบรรยายภาพอังกฤษ], "ai": กี่ประโยคที่ AI ตอบ}"""
    ok, arcs = [e for e in eps if e["n"] in have], arcs or []
    room = max(80, min(240, 36000 // max(1, len(ok))))
    ep = "\n".join(f"E{e['n']} | {e['title'][:60]} | {e['syn'][:room]}" for e in ok)
    got: dict[int, dict] = {}
    t0 = time.time()
    sig = {}
    try:  # แผนที่ Gemini ตอบไว้รอบก่อน (บทเดิม) → ใช้ต่อ ไม่ถามซ้ำ
        sig = json.loads(memo.read_text(encoding="utf-8")) if memo and memo.is_file() else {}
        got.update({i: v for i, t in enumerate(lines) if (v := sig.get(t)) and "arc" in v})
    except Exception:
        sig = {}
    loc: dict[int, dict] = {}
    lx = ThreadPoolExecutor(1)
    lf = lx.submit(_topics_local, lines, title, got, loc, t0 + cap + 25, arcs) if not ask and len(got) < len(lines) else None  # 🖥 AI ในคอมทำคู่กันไป เผื่อ Gemini ไม่ตอบ

    def one(b):
        b = [i for i in b if i not in got]
        if not b:
            return
        for k in range(2):
            left = cap - (time.time() - t0)
            if left < 15:
                return
            try:
                ln = "\n".join(f"{'*' if q in b else ' '} L{q + 1}. {lines[q][:200]}" for q in range(max(0, b[0] - 12), min(len(lines), b[-1] + 5)))
                pr = PLAN.format(title=title, eps=ep, lines=ln, arcs=_arcs_text(arcs))
                g = _read(ask(pr) if ask else _gem(pr, None, left), b, have)
                got.update(g)
                if len(g) >= 0.6 * len(b):
                    return
            except Exception as e:
                print("📺 AI วางแผนตอนพลาดหนึ่งช่วง:", str(e)[:140])
    ids = list(range(len(lines)))
    bl = [ids[i:i + 27] for i in range(0, len(ids), 27)]
    if len(bl) > 1 and len(bl[-1]) < 10:
        x = bl.pop()  # ห้ามเขียน bl[-2] += bl.pop() (ไพธอนเขียนทับช่วงแรก)
        bl[-1] += x
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, bl))
    if memo and got:
        try:
            memo.write_text(json.dumps({**sig, **{lines[i]: v for i, v in got.items()}}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    ng = len(got)
    if lf:
        if ng < len(lines):
            from concurrent.futures import wait
            wait([lf], timeout=max(1, t0 + cap + 30 - time.time()))
        for i, v in list(loc.items()):
            got.setdefault(i, v)
        lx.shutdown(wait=False)
    see = [(g := got.get(i) or {}).get("see") or " ".join(x for x in (g.get("topic"), qs[i]) if x)[:200] for i in ids]
    print(f"⏱ 📺 วางแผนตอน: Gemini {ng} + AI ในคอม {len(got) - ng} จาก {len(lines)} ประโยค · {time.time() - t0:.0f} วิ")
    return {"eps": _mix(got, lines, qs, names, ok, title, arcs), "see": see, "ai": len(got), "raw": {i + 1: v for i, v in sorted(got.items())}, "arcs": arcs}


TOPIC = """Thai video essay about the series "{title}". Story arcs:
{arcs}

For every line marked * give "t": what it is about in English, max 8 words (resolve pronouns from the lines before; name the characters, arc and fight, spelled as in the arc list);
"a": code of the arc this part of the narration is telling, "" when it is not telling the story (news, author, opinions, greetings).
{lines}
Reply JSON only: {{"lines": [{{"id": "L1", "t": "...", "a": "A2"}}]}}"""


def _topics_local(lines: list[str], title: str, got: dict, out: dict, until: float, arcs: list[dict]) -> None:
    """🖥 AI ในคอม: หัวข้อของแต่ละประโยค ทีละ 12 ประโยค (เลขตอนหาจากเรื่องย่อเอง) · หยุดเมื่อ Gemini ตอบครบ"""
    import eyes as EY
    if not EY.ready():
        return
    bl = [list(range(a, min(len(lines), a + 12))) for a in range(0, len(lines), 12)]
    todo = bl[1::2] + bl[::2]  # สลับช่วง: เวลาไม่พอก็ยังมีคำตอบกระจายทั้งบท
    while todo:
        b = todo.pop(0)
        if all(i in got for i in b):
            continue
        if until - time.time() < 12:
            break
        ln = "\n".join(f"{'*' if q in b else ' '} L{q + 1}. {lines[q][:170]}" for q in range(max(0, b[0] - 3), b[-1] + 1))
        try:
            d = P._parse_json(EY.ask(TOPIC.format(title=title, lines=ln, arcs=_arcs_text(arcs)), None, timeout=min(60, until - time.time())))
            g = _read(d, b, set())
        except Exception as e:
            print("📺 AI ในคอมอ่านบทพลาดหนึ่งช่วง:", str(e)[:120])
            continue
        if len(g) < len(b) and len(b) > 4:  # ตอบไม่ครบ = มักข้ามไปหนึ่งประโยคแล้วเลขเลื่อนทั้งชุด (ซันซัสไปอยู่ประโยคก่อนหน้า) → ถามใหม่ทีละครึ่ง
            h = len(b) // 2
            todo[:0] = [b[:h], b[h:]]
            continue
        out.update(g)


def budget(pl: list[list[int]], lens: list[float], n: int) -> list[int]:
    """เลือกไม่เกิน n ตอนให้ทุกประโยคมีตอนของตัวเอง และตอนที่ใช้หลายประโยคได้ก่อน"""
    left = {i: 1.0 for i, e in enumerate(pl) if e}
    out: list[int] = []
    while len(out) < n:
        g: Counter = Counter()
        for i, need in left.items():
            for r, e in enumerate(pl[i]):
                if e not in out:
                    g[e] += need * lens[i] * (1.0, .55, .3)[min(r, 2)]
        if not g:
            break
        e = max(g, key=lambda x: (g[x], -x))
        out.append(e)
        for i in left:
            if e in pl[i]:
                left[i] *= (.25, .45, .65)[min(pl[i].index(e), 2)]
    return sorted(out)


# ───────── ฉากจากแต่ละตอน ─────────

def _dhash(g: np.ndarray) -> int:
    b = (g[:, 1:] > g[:, :-1]).flatten()
    return int("".join("1" if x else "0" for x in b), 2)


def _has_text(g) -> bool:
    """ซับ/เนื้อเพลง/เครดิต รวมตัวเล็ก (ภาพเทากว้าง 480) · วัดจากภาพจริง 1,267 ใบ: มีตัวหนังสือ ≥ 15 · ไม่มี ≤ 14 · ~3 มิลลิวินาที"""
    a = np.asarray(g, np.uint8)
    p = np.pad(a, 2, mode="edge")
    v = np.minimum.reduce([p[k:k + a.shape[0]] for k in range(5)])
    mn = np.minimum.reduce([v[:, k:k + a.shape[1]] for k in range(5)])
    m = (a > 200) & (a - np.minimum(mn, a) > 110)
    t = m[:, 1:] & ~m[:, :-1]
    if t.sum() < 60:
        return False
    w = t.shape[1]
    c = np.cumsum(np.pad(t, ((0, 0), (1, 0))), 1, dtype=np.int32)
    hw = w // 2
    tr = np.max([c[:, x + hw] - c[:, x] for x in (0, w // 4, w - hw)], 0).astype(np.float32)
    return float(np.convolve(tr, np.ones(5), "valid").max() / 5) >= 14.5


def _keys(ep: int, v: Path, out: Path) -> list[dict]:
    """ภาพเปลี่ยนฉากทั้งตอน → [{ep, video, t, img, h, ...}]"""
    from PIL import Image, ImageFilter
    import footage as FT
    out.mkdir(parents=True, exist_ok=True)
    ts: list[float] = []
    for sync in (["-fps_mode", "passthrough"], ["-vsync", "0"]):  # ffmpeg ใหม่ตัด -vsync ออกแล้ว · รุ่นเก่าไม่รู้จัก -fps_mode
        r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-nostats", "-skip_frame", "nokey", "-i", str(v), "-an", *sync, "-vf", "scale=480:-2,showinfo", "-q:v", "4", str(out / f"e{ep:04}_%05d.jpg")],
                           capture_output=True, timeout=240)
        ts = [float(x) for x in re.findall(rb"pts_time:\s*([\d.]+)", r.stderr)]
        if not r.returncode and ts:
            break
    fs = sorted(out.glob("e*.jpg"))
    n = min(len(ts), len(fs))
    dur = float(P.probe(v)["duration"] or 0)
    t0, t1 = FT.usable_span(dur)
    try:  # โลโก้/ซับฝังของช่องอื่น → จำกรอบที่ต้องตัดไว้ใช้ตอนตัดคลิป
        smp = fs[: n][:: max(1, n // 60)]
        box, _ = (None, []) if FT.LOOSE[0] else FT.sub_crop(smp)
    except Exception:
        box = None
    res = []
    for k in range(n):
        t, nx = ts[k], ts[k + 1] if k + 1 < n else dur
        if not t0 <= t <= t1:
            continue
        try:
            with Image.open(fs[k]) as im:
                g = im.convert("L")
                sm = np.asarray(g.resize((96, 54)), np.float32)
                tx = _has_text(g) or im.mode == "RGB" and _has_text(np.asarray(im).max(2))  # สีเด่นสุด: จับเนื้อเพลงตัวสีฟ้า/ม่วง
                sharp = float(np.asarray(g.resize((192, 108)).filter(ImageFilter.FIND_EDGES), np.float32).var())
                h = _dhash(np.asarray(g.resize((17, 16)), np.float32))
        except Exception:
            continue
        lo, hi = np.percentile(sm, (3, 97))
        flat = float((np.abs(sm - np.median(sm)) < 6).mean())
        res.append({"ep": ep, "video": v, "t": t, "nx": nx, "img": fs[k], "h": h, "mean": float(sm.mean()), "range": float(hi - lo), "sharp": sharp,
                    "text": tx, "flat": flat, "box": box})
    return res


def _far(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def songs(fr: list[dict]) -> int:
    """เพลงเปิด/ปิด โลโก้คั่น โฆษณาหัวคลิป = ภาพเดียวกันโผล่หลายตอน → ทำเครื่องหมาย "song" (รวมภาพที่อยู่ระหว่างกลาง)"""
    by: dict[int, list[dict]] = defaultdict(list)
    for f in fr:
        by[f["ep"]].append(f)
    if len(by) < 3:
        return 0
    H = np.array([[int(c) for c in f"{f['h']:0256b}"] for f in fr], np.int8) * 2 - 1
    E = np.array([f["ep"] for f in fr])
    S = (H.astype(np.float32) @ H.astype(np.float32).T) / 256  # 1 = เหมือนเป๊ะ
    for i, f in enumerate(fr):
        same = set(E[S[i] > .80].tolist()) - {f["ep"]}
        f["rep"] = len(same)
    for g in by.values():
        hit = [f for f in g if f["rep"] >= 2 or (f["rep"] and len(by) <= 6)]
        for a, b in zip(hit, hit[1:]):
            if b["t"] - a["t"] <= 14:
                for f in g:
                    if a["t"] <= f["t"] <= b["t"]:
                        f["song"] = True
        for f in hit:
            f["song"] = True
    return sum(bool(f.get("song")) for f in fr)


def pool(vids: dict[int, Path], work: Path, say=lambda p, m: None, cap: float = 240, per: int = 210, pre: dict | None = None, clips: bool = False) -> list[dict]:
    """ตอน → ฉากที่ใช้ได้ (ไม่มืด ไม่เบลอ ไม่มีตัวหนังสือ ไม่ใช่เพลงเปิด/ปิด ไม่ซ้ำกันเอง)"""
    from concurrent.futures import wait
    t0 = time.time()

    def one(a):
        try:
            return _keys(a[0], a[1], work / f"e{a[0]:04}")
        except Exception as e:
            print(f"📺 ดูตอน {a[0]} ไม่ได้:", str(e)[:120])
            return []
    ex = ThreadPoolExecutor(4)
    pre = pre or {}
    fs = [pre.get(a[0]) or ex.submit(one, a) for a in vids.items()]  # pre = ตอนที่เริ่มดูไปแล้วตั้งแต่ยังโหลดตอนอื่นอยู่
    while (left := cap - (time.time() - t0)) > 0 and wait(fs, timeout=min(3, left)).not_done:
        say(100 * sum(f.done() for f in fs) / len(fs), f"ดูฉากของแต่ละตอน {sum(f.done() for f in fs)}/{len(fs)}")
    ex.shutdown(wait=False, cancel_futures=True)
    fr = [f for q in fs if q.done() and not q.cancelled() for f in q.result()]
    ns = 0 if clips else songs(fr)  # คลิปทั่วไป: สองช่องลงไฮไลต์ลูกเดียวกัน ≠ เพลงเปิด (เดิมทิ้งลูกประตูทั้งคู่)
    out = []
    for ep in vids:
        g = [f for f in fr if f["ep"] == ep]
        if not g:
            continue
        lo = float(np.percentile([f["sharp"] for f in g], 8))
        keep: list[dict] = []
        tt = np.array([f["t"] for f in g if f["text"]])
        for f in g:
            if len(tt) and (np.abs(tt - f["t"]) < 9).sum() >= 3:  # กลางช่วงเครดิต/เนื้อเพลง (บางภาพตัวหนังสือจางจนตรวจไม่เจอ)
                continue
            if f.get("song") or f["text"] or f["mean"] < 22 or f["mean"] > 246 or f["range"] < 45 or f["sharp"] < lo or f["flat"] > .8:
                continue
            if any(_far(f["h"], q["h"]) <= (6 if clips else 14) for q in keep[-12:]):  # ภาพเดิมกลับมา (ตัดสลับสองคนคุยกัน)
                continue
            keep.append(f)
        if len(keep) > per:
            keep = [keep[int(i * len(keep) / per)] for i in range(per)]
        out += keep
    print(f"⏱ 📺 ดู {len(vids)} ตอน {len(fr)} ภาพ · เพลงเปิด/ปิด/คั่น {ns} · ใช้ได้ {len(out)} ฉาก · {time.time() - t0:.0f} วิ")
    return out


def shot_len(video: Path, t: float, most: float = 8.0) -> float:
    """จากจุด t ภาพต่อเนื่องได้กี่วิก่อนตัดฉาก"""
    w, h, fps = 64, 36, 12
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-t", f"{most:.2f}", "-i", str(video), "-an", "-vf", f"fps={fps},scale={w}:{h},format=rgb24",
                          "-f", "rawvideo", "-"], capture_output=True, timeout=40).stdout
    a = np.frombuffer(raw, np.uint8)
    a = a[:len(a) // (w * h * 3) * w * h * 3].reshape(-1, h, w, 3).astype(np.float32)
    if len(a) < 4:
        return 0.0
    d = np.abs(a[1:] - a[:-1]).mean((1, 2, 3))
    lum = a.mean((1, 2, 3))
    for k in range(1, len(d)):
        if lum[k] < 14 or lum[k] > 249:  # ค่อยๆ ดับเป็นจอดำ/ขาววาบ = จบฉากก่อนถึงตรงนั้น
            return max(0.0, (k - 2) / fps)
        near = np.median(d[max(0, k - 5):k + 6])
        if d[k] > 14 and d[k] > 3.2 * near + 4:
            return (k + 1) / fps - .04
    return len(a) / fps


def prefill(memo: dict, cand: list[list[int]], fr: list[dict]):
    """⚡ วัดความยาวฉากของผู้เข้ารอบไว้ก่อน ระหว่างรอ AI เลือกภาพ (เดิมมาวัดทีหลัง ~40 วิ) → ฟังก์ชันสั่งหยุด"""
    import itertools
    import threading
    todo = iter(list(dict.fromkeys(j for q in itertools.zip_longest(*cand) for j in q if j is not None and j not in memo and fr[j]["ep"] != PHOTO)))
    stop, lock = threading.Event(), threading.Lock()

    def work():
        while not stop.is_set():
            with lock:
                j = next(todo, None)
            if j is None:
                return
            try:
                v = shot_len(fr[j]["video"], fr[j]["t"] + .04)
            except Exception:
                continue
            memo.setdefault(j, v)
    ts = [threading.Thread(target=work, daemon=True) for _ in range(5)]
    for t in ts:
        t.start()

    def end():
        stop.set()
        for t in ts:
            t.join(10)
    return end


# ───────── เลือกฉาก ─────────

def scores(fr: list[dict], see: list[str], lines: list[str], pl: list[list[int]], must: list[list[int]], ev: dict, I=None, T=None) -> np.ndarray:
    """(ประโยค, ฉาก) → คะแนน: ภาพตรงคำบรรยาย + เป็นตอนที่วางแผนไว้ + เห็นตัวละครที่ประโยคเอ่ยชื่อ"""
    import smart as SM
    I = SM.eye_image([f["img"] for f in fr]) if I is None else I
    T = (0.7 * SM.eye_text(see) + 0.3 * SM.eye_text(lines)) if T is None else T
    S = I @ T.T  # (ฉาก, ประโยค)
    S = (S - .6 * S.mean(1, keepdims=True)).T  # ภาพที่ "เข้ากับทุกประโยค" ไม่ได้เปรียบ
    S -= S.mean(1, keepdims=True)
    ep = np.array([f["ep"] for f in fr])
    allow = [set(e) | {q for k in (i - 1, i + 1, i - 2, i + 2) if 0 <= k < len(pl) for q in pl[k][:2]} for i, e in enumerate(pl)]
    for i, e in enumerate(pl):
        b = np.full(len(fr), -.05, np.float32)
        b[np.isin(ep, list(allow[i]))] = 0
        b[ep == PHOTO] = .035  # รูปที่บอสให้มา = ภาพที่บอสอยากเห็น
        b[ep >= EXTRA] = 0
        for r, n in enumerate(e):
            b[ep == n] = (.05, .04, .03)[min(r, 2)]
        S[i] += b
        for q, k in enumerate(must[i][:2]):
            for j, f in enumerate(fr):
                v = ev.get((k, f["img"].name))
                if v:
                    S[i, j] += float(np.clip(1.2 * v[1] + .4 * (v[0] - .78), -.07, .07)) * (1 if not q else .5)
    return S


def shortlist(S: np.ndarray, fr: list[dict], k: int = TOPK) -> list[list[int]]:
    """แต่ละประโยค → k ฉากที่คะแนนดีสุด ไม่เอาฉากติดๆ กันจากจุดเดียวกัน · ฉากที่หลายประโยคแย่งกันมีสำรองให้"""
    out, load = [], Counter()
    for i in range(len(S)):
        got: list[int] = []
        for j in np.argsort(-(S[i] - np.array([.006 * load[q] for q in range(S.shape[1])], np.float32)))[:120]:
            j = int(j)
            if any(fr[j]["ep"] == fr[q]["ep"] and abs(fr[j]["t"] - fr[q]["t"]) < 2.5 for q in got):
                continue
            got.append(j)
            if len(got) >= k:
                break
        for j in got:
            load[j] += 1
        out.append(got)
    return out


def ai_pick(lines: list[str], see: list[str], cand: list[list[int]], fr: list[dict], title: str, refs: list[dict], names: list[list[str]], cap: float = 240,
            say=lambda p, m: None, ask=None, block: int = 13, extra: float = 200, tpl: str = "") -> dict[int, list[int]]:
    """AI ดูภาพผู้เข้ารอบของทุกประโยค → {ประโยค: [ฉากที่ตรง เรียงดีสุดก่อน]} · ประโยคที่ไม่มีในคำตอบ = AI ไม่ได้ดู"""
    import footage as FT
    t0, out, done = time.time(), {}, [0]
    ids = [i for i in range(len(lines)) if cand[i]]
    bl = [ids[i:i + block] for i in range(0, len(ids), block)]

    def one(b):
        fs = list(dict.fromkeys(j for i in b for j in cand[i]))
        code = {j: f"S{n + 1}" for n, j in enumerate(fs)}
        back = {c: j for j, c in code.items()}
        use = {n for i in b for n in names[i]}
        rf = [x for x in refs if x["name"] in use][:9]
        parts = FT._sheets([{"code": f"R{n + 1}", "img": x["img"]} for n, x in enumerate(rf)]) + FT._sheets([{"code": code[j], "img": fr[j]["img"]} for j in fs])
        ln = "\n".join(f"{i + 1}. \"{lines[i][:200]}\" — wanted: {see[i][:140]} — candidates: {', '.join(code[j] for j in cand[i])}" for i in b)
        pr = (tpl or PICK).format(title=title, refs=", ".join(f"R{n + 1} = {x['name']}" for n, x in enumerate(rf)) or "(none)", lines=ln)
        for k in range(2):
            left = cap - (time.time() - t0)
            if left < 12:
                return
            try:
                if ask:
                    d = ask(pr, parts)
                else:
                    d = _gem(pr, parts, min(left, 95), each=32)
                g = {}
                for x in d.get("lines") or []:
                    i = int(x.get("id") or 0) - 1
                    if i in b:
                        g[i] = [back[c] for c in dict.fromkeys(str(v).strip().upper() for v in x.get("pick") or []) if c in back and back[c] in cand[i]][:4]
                if len(g) >= .6 * len(b):
                    out.update(g)
                    break
            except Exception as e:
                print("📺 AI เลือกฉากพลาดหนึ่งช่วง:", str(e)[:140])
        done[0] += 1
        say(100 * done[0] / len(bl), f"AI ดูภาพเทียบประโยค {done[0]}/{len(bl)} ชุด")
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, bl))
    miss = [i for i in ids if i not in out]
    if miss and not ask:
        import eyes as EY
        n0, t1 = len(out), time.time()
        order = sorted(miss, key=lambda i: (not names[i], i))  # ประโยคที่เอ่ยชื่อคนก่อน (ผิดแล้วเห็นชัด)
        for a in range(0, len(order), 2):
            left = cap + extra - (time.time() - t0)
            if left < 12 or not EY.ready():
                break
            b = order[a:a + 2]
            fs = list(dict.fromkeys(j for i in b for j in cand[i][:6]))[:12]
            code = {j: f"S{n + 1}" for n, j in enumerate(fs)}
            back = {c: j for j, c in code.items()}
            use = {n for i in b for n in names[i]}
            rf = [x for x in refs if x["name"] in use][:4]
            ln = "\n".join(f"{i + 1}. \"{lines[i][:200]}\" — wanted: {see[i][:140]} — candidates: {', '.join(code[j] for j in cand[i][:6] if j in code)}" for i in b)
            try:
                parts = (FT._sheets([{"code": f"R{n + 1}", "img": x["img"]} for n, x in enumerate(rf)]) if rf else []) + FT._sheets([{"code": code[j], "img": fr[j]["img"]} for j in fs])
                d = P._parse_json(EY.ask((tpl or PICK).format(title=title, refs=", ".join(f"R{n + 1} = {x['name']}" for n, x in enumerate(rf)) or "(none)", lines=ln), parts, timeout=min(45, left)))
                for x in d.get("lines") or []:
                    i = int(x.get("id") or 0) - 1
                    if i in b:
                        out[i] = [back[c] for c in dict.fromkeys(str(v).strip().upper() for v in x.get("pick") or []) if c in back and back[c] in cand[i]][:4]
            except Exception as e:
                print("📺 AI ในคอมเลือกฉากพลาด:", str(e)[:120])
            say(100 * (a + 2) / len(order), f"AI ในคอมดูภาพ {min(len(order), a + 2)}/{len(order)} ประโยค")
        print(f"⏱ 📺 AI ในคอมช่วยเลือก {len(out) - n0}/{len(miss)} ประโยค · {time.time() - t1:.0f} วิ")
    print(f"⏱ 📺 AI เลือกฉาก {len(out)}/{len(ids)} ประโยค · ไม่มีฉากที่ตรงในตัวเลือก {sum(not v for v in out.values())} · {time.time() - t0:.0f} วิ")
    return out


def assign(S: np.ndarray, cand: list[list[int]], ai: dict[int, list[int]], fr: list[dict], lens: list[float], E: np.ndarray | None = None, slen=None, ban: set = frozenset(), memo: dict | None = None, wide: bool = False, soft: float = 0.0) -> tuple[list[list[tuple[int, float]]], set[int]]:
    """→ ([[(ฉาก, กี่วิ)] ต่อประโยค], {ประโยคที่ไม่มั่นใจ}) · ฉากหนึ่งใช้ครั้งเดียวทั้งคลิป และไม่เอาภาพที่หน้าตาเหมือนกันมาก"""
    n = len(cand)
    memo = {} if memo is None else memo
    slen = slen or (lambda j: 60.0 if fr[j]["ep"] == PHOTO else shot_len(fr[j]["video"], fr[j]["t"] + .04))

    def L(j: int) -> float:
        if j not in memo:
            memo[j] = slen(j)
        fr[j]["sl"] = memo[j]
        return memo[j]
    first = sorted({j for i in range(n) for j in (ai.get(i) or cand[i])[:3]} - set(memo))
    with ThreadPoolExecutor(4) as ex:
        for j, v in zip(first, ex.map(slen, first)):
            memo[j] = v
    used: list[tuple[int, float]] = []  # (ฉาก, ความยาวที่ใช้)

    def free(j: int) -> bool:
        for q, d in used:
            if fr[q]["ep"] == PHOTO or fr[j]["ep"] == PHOTO:
                if q == j or fr[q]["h"] == fr[j]["h"]:
                    return False
                continue
            if q == j or fr[q]["ep"] == fr[j]["ep"] and fr[q]["t"] - .5 < fr[j]["t"] < fr[q]["t"] + d + .5:
                return False
            if fr[q]["ep"] == fr[j]["ep"] and 0 < fr[q]["t"] - fr[j]["t"] < min(2.0, L(j)):
                return False
            here = wide and fr[q]["ep"] == fr[j]["ep"]  # มุมกว้างสนามเดียวกันคนละจังหวะ หน้าตาคล้ายกันแต่ไม่ใช่ภาพซ้ำ
            if E is not None and float(E[q] @ E[j]) > (.985 if here else .955) or _far(fr[q]["h"], fr[j]["h"]) <= (6 if here else 20):
                return False
        return True
    at = np.concatenate([[0.0], np.cumsum(lens)])
    when: dict[int, float] = {}

    def like(i: int, j: int) -> bool:
        """🔁 คนละฉากแต่หน้าตาเหมือนกัน (ฟิล์มเก่ามุมเดิมจากหลายคลิป) อยู่ใกล้กันในคลิป"""
        return bool(soft) and E is not None and any(float(E[q] @ E[j]) > (soft if abs(when.get(q, 0.0) - at[i]) < 60 else soft + .035) for q, _ in used if fr[q]["ep"] != PHOTO)
    out: list[list[tuple[int, float]]] = [[] for _ in range(n)]
    doubt: set[int] = set()
    ok = {i: [j for j in ai.get(i) or [] if (i, j) not in ban] for i in range(n)}
    rank = {i: [j for j in dict.fromkeys([*ok[i], *cand[i], *map(int, np.argsort(-S[i])[:60])]) if (i, j) not in ban] for i in range(n)}
    rank = {i: [j for j in g if fr[j]["ep"] != PHOTO or j in ok[i] or i not in ai and j == g[0]] for i, g in rank.items()}  # รูปของบอสลงเฉพาะที่ AI ดูแล้วว่าตรง
    good = {i: len(ok[i]) for i in range(n)}
    order = sorted(range(n), key=lambda i: (good[i] or 9, i))  # ประโยคที่มีตัวเลือกน้อยได้เลือกก่อน
    for i in order:
        if soft:  # ฉากที่ไม่ซ้ำหน้าตามาก่อน ถ้ายังตรงประโยคพอๆ กัน
            top = next((j for j in rank[i] if free(j) and L(j) >= min(SEG_MIN, lens[i])), None)
            if top is not None and like(i, top):
                alt = next((j for pos, j in enumerate(rank[i][:40]) if (pos < good[i] or S[i, j] > S[i, top] - .06) and free(j) and not like(i, j) and L(j) >= min(SEG_MIN, lens[i])), None)
                if alt is not None:
                    rank[i] = [alt] + [j for j in rank[i] if j != alt]
                    if alt not in ok[i]:
                        good[i] = max(good[i], 1)
        for pos, j in enumerate(rank[i]):
            if free(j) and L(j) >= min(SEG_MIN, lens[i]):
                take = min(L(j), lens[i])
                if lens[i] - take < 1.0:  # เศษไม่ถึงวิ ไม่ต้องหาอีกฉาก
                    take = lens[i]
                out[i].append((j, take))
                used.append((j, take))
                when[j] = float(at[i])
                if i in ai and pos >= good[i]:
                    doubt.add(i)
                break
        else:
            doubt.add(i)
    for i in range(n):  # ฉากสั้นกว่าประโยค → ต่อฉากถัดไปที่ตรง (สูงสุด 3)
        while out[i] and len(out[i]) < 3:
            left = lens[i] - sum(d for _, d in out[i])
            if left < .6:
                break
            pick = next((j for pos, j in enumerate(rank[i][:24]) if fr[j]["ep"] != PHOTO and free(j) and not like(i, j) and L(j) >= SEG_MIN and (pos < good[i] or not good[i] or S[i, j] > S[i, out[i][0][0]] - .05)), None)
            if pick is None:
                break
            take = min(L(pick), max(left, SEG_MIN))
            if left - take < 1.0:
                take = max(left, SEG_MIN)
            if left < SEG_MIN:  # แบ่งเวลาจากฉากแรกให้พอ
                j0, d0 = out[i][-1]
                out[i][-1] = (j0, d0 - (SEG_MIN - left))
            out[i].append((pick, take))
            used.append((pick, take))
            when[pick] = float(at[i])
        if out[i] and (gap := lens[i] - sum(d for _, d in out[i])) > .05:  # หาฉากต่อไม่ได้แล้ว → ปล่อยฉากสุดท้ายเล่นต่อ
            out[i][-1] = (out[i][-1][0], out[i][-1][1] + gap)
    return out, doubt


def kframe(f: dict, t: float) -> bytes:
    """ภาพ ณ วินาที t จากภาพย่อยที่แตกไว้แล้วตอนดูคลิป (เร็วกว่าเปิดวิดีโอใหม่ทุกครั้งเป็นสิบเท่า) · ไม่มี = ว่าง"""
    if not f.get("kdir"):
        return b""
    try:
        return Path(f"{f['kdir']}{int(round(t * f['kfps'])) + 1:05}.jpg").read_bytes()
    except OSError:
        return b""


def _texty(f: dict, d: float, words: bool = True) -> bool:
    """กลางฉาก/ท้ายฉากมีตัวหนังสือฝัง หรือกลายเป็นจอดำไหม"""
    from io import BytesIO
    from PIL import Image
    for q in (.35, .7, .95):
        try:
            b = kframe(f, f["t"] + d * q) or subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{f['t'] + d * q:.2f}", "-i", str(f["video"]), "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", "-f", "image2pipe", "-c:v", "mjpeg", "-"],
                               capture_output=True, timeout=20).stdout
            with Image.open(BytesIO(b)) as im:
                im = im.convert("RGB")
                if not 14 <= float(np.asarray(im.convert("L")).mean()) <= 249:  # จอดำ/ขาวล้วนกลางฉาก
                    return True
                f.setdefault("peek", []).append(b)
                if words and (_has_text(im.convert("L")) or _has_text(np.asarray(im).max(2))):
                    return True
        except Exception:
            pass
    return False


def cut(seg: list[tuple[int, float]], fr: list[dict], out: Path, pad: float = 1.0) -> Path:
    """ต่อฉากของประโยคเดียวเป็นคลิปเดียว + ภาพตัวอย่าง · ฉากสุดท้ายเผื่อ pad วิ ไว้ให้รอยต่อ"""
    import footage as FT
    ins, fc = [], ""
    for q, (j, d) in enumerate(seg):
        f = fr[j]
        run = d + (pad if q == len(seg) - 1 else 0)
        d, run = (max(d, min(run, f.get("sl", 99) - .08)), run)  # ส่วนเผื่อรอยต่อ: ไม่ให้เลยไปฉากถัดไปของตอน (เคยเห็นภาพที่ใช้ไปแล้วแวบมา) → ค้างเฟรมสุดท้ายแทน
        if f.get("hold") and f["hold"] < d:  # ฉากสั้นกว่าประโยค → ค้างเฟรมสุดท้าย ไม่ล้ำไปฉากอื่น
            d = max(.3, f["hold"])
        ins += ["-ss", f"{f['t'] + .04:.2f}", "-t", f"{d:.3f}", "-i", str(f["video"])]
        b = f.get("box")
        crop = f"crop=iw*{b[2]:.4f}:ih*{b[2]:.4f}:iw*{b[0]:.4f}:ih*{b[1]:.4f}," if b else ""
        fc += f"[{q}:v]{crop}scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,fps=30,setsar=1,format=yuv420p,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={max(1.6, run - d + .2):.2f},trim=duration={run:.3f}[v{q}];"
    fc += "".join(f"[v{q}]" for q in range(len(seg))) + f"concat=n={len(seg)}:v=1:a=0[v]"
    P.run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", fc, "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", str(out)], timeout=120)
    P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{min(1.0, seg[0][1] / 2):.2f}", "-i", str(out), "-frames:v", "1", "-vf", "scale=640:-2", str(out.with_suffix(".png"))])
    FT._note(out, fr[seg[0][0]]["video"], fr[seg[0][0]]["t"], sum(d for _, d in seg))
    try:  # 🔊 ฉากสุดท้ายของช็อต + กรอบภาพ → live.py เล่นคลิปต่อจากตรงนี้พร้อมเสียงจริงได้
        q, (j, d) = out.with_suffix(".src.json"), seg[-1]
        m = json.loads(q.read_text(encoding="utf-8"))
        m["last"] = {"v": str(Path(fr[j]["video"]).resolve()), "s": round(float(fr[j]["t"]), 2), "len": round(d, 2)}
        m["box"] = [round(float(v), 4) for v in fr[j]["box"]] if fr[j].get("box") else None
        q.write_text(json.dumps(m), encoding="utf-8")
    except (OSError, ValueError):
        pass
    return out


# ───────── ทั้งกระบวนการ ─────────

def _store(folder: Path, keep_gb: float = 8.0) -> None:
    """คลังตอนที่โหลดไว้ (ใช้ซ้ำได้เมื่อทำคลิปเรื่องเดิม) เกินขนาด → ลบตอนที่ไม่ได้ใช้นานสุด"""
    import shutil
    try:
        if shutil.disk_usage(folder).free < 20e9:
            keep_gb = 2.0
        fs = sorted(folder.glob("*.mp4"), key=lambda f: -f.stat().st_mtime)
        tot = 0.0
        for f in fs:
            tot += f.stat().st_size / 1e9
            if tot > keep_gb:
                f.unlink(missing_ok=True)
    except OSError:
        pass


def download(want: list[tuple[int, str]], folder: Path, tmp: Path, say=lambda p, m: None, cap: float = 420, then=lambda n, f: None, urls: dict[str, str] | None = None) -> dict[int, Path]:
    """[(เลขตอน, รหัส YouTube)] เรียงตามความสำคัญ → {เลขตอน: ไฟล์} · โหลดพร้อมกัน 4 · หมดเวลา = เอาเท่าที่ได้"""
    import os
    import shutil
    import threading
    from concurrent.futures import wait
    folder.mkdir(parents=True, exist_ok=True)
    got: dict[int, Path] = {}
    stop = threading.Event()

    def one(a):
        n, vid = a
        dst = folder / f"{vid}.mp4"
        if dst.is_file() and dst.stat().st_size > 1e6:
            os.utime(dst)
            got[n] = dst
            then(n, dst)
            return
        if stop.is_set():
            return
        t = tmp / f"dl_{n}"
        shutil.rmtree(t, ignore_errors=True)
        t.mkdir(parents=True)
        try:
            own = (urls or {}).get(vid)  # ลิงก์ที่บอสวางเอง (TikTok/Facebook ฯลฯ รหัสขึ้นต้น x_)
            f, _ = P.download_url(own if own and vid.startswith("x_") else f"https://www.youtube.com/watch?v={vid}", t, lambda p, m: None)
            shutil.move(str(f), dst)
            if not stop.is_set():
                got[n] = dst
                then(n, dst)
        except Exception as e:
            print(f"📺 โหลดตอน {n} ไม่ได้:", str(e)[:120])
            if (urls or {}).get(vid):
                import footage as FT
                FT.FAILED[urls[vid]] = str(e)
        finally:
            shutil.rmtree(t, ignore_errors=True)
            say(100 * len(got) / len(want), f"โหลดตอนที่เลือก {len(got)}/{len(want)}")
    t0 = time.time()
    ex = ThreadPoolExecutor(4)
    fs = [ex.submit(one, a) for a in want]
    wait(fs, timeout=cap)
    stop.set()
    ex.shutdown(wait=False, cancel_futures=True)
    print(f"⏱ 📺 โหลด {len(got)}/{len(want)} ตอน · {time.time() - t0:.0f} วิ")
    return dict(sorted(got.items()))


def _photos(files: list[Path], VID=(".mp4", ".mov", ".m4v", ".webm", ".mkv")) -> list[dict]:
    from PIL import Image
    out = []
    for k, f in enumerate(files):
        p = f.with_suffix(".png") if f.suffix.lower() in VID else f
        try:
            with Image.open(p) as im:
                h = _dhash(np.asarray(im.convert("L").resize((17, 16)), np.float32))
            out.append({"ep": PHOTO, "video": f, "own": f.name, "t": k * 1000.0, "nx": 0, "img": p, "h": h, "box": None})
        except Exception:
            pass
    return out


def sheet(segs: list[list[tuple[int, float]]], fr: list[dict], doubt: set[int], out: Path) -> None:
    """แผ่นรวมภาพทุกประโยค (ไว้ตรวจด้วยตา) · กรอบแดง = ไม่มั่นใจ"""
    from PIL import Image, ImageDraw
    cols, w, h = 12, 160, 90
    im = Image.new("RGB", (cols * w, math.ceil(len(segs) / cols) * h), "black")
    dr = ImageDraw.Draw(im)
    for i, s in enumerate(segs):
        x, y = i % cols * w, i // cols * h
        for q, (j, _) in enumerate(s[:3]):
            with Image.open(fr[j]["img"]) as a:
                ww = w // len(s[:3])
                a = a.convert("RGB").resize((w, h))
                im.paste(a.crop(((w - ww) // 2, 0, (w - ww) // 2 + ww, h)) if len(s) > 1 else a, (x + q * ww, y))
        dr.text((x + 3, y + 2), str(i + 1), fill="yellow", stroke_width=2, stroke_fill="black")
        if i in doubt:
            dr.rectangle((x, y, x + w - 2, y + h - 2), outline="red", width=3)
    im.save(out, quality=85)


def _official(series: dict | None, lines: list[str], must: list[list[int]], taken: list[int], own: Path) -> dict[int, str]:
    """ประโยคที่พูดถึงโปรเจกต์ใหม่/มังงะต้นฉบับ → ภาพทางการของเรื่อง ภาพละครั้ง · {ประโยค: ชื่อไฟล์}"""
    import hashlib
    import series as SR
    w, out = ((series or {}).get("works") or [None])[0], {}
    if not w:
        return out
    for kinds, rx in ((("new",), re.compile(r"โปรเจ|ประกาศ|รีเมก|รีเมค|ภาคใหม่|อนิเมะใหม่|ภาพวาดใหม่")), (("manga",), SR._MANGA)):
        ps = [p for p in w["pics"] if p[0] in kinds][:3]
        idx = sorted((i for i, t in enumerate(lines) if rx.search(t) and i not in taken and i not in out and not must[i]), key=lambda i: (-len(rx.findall(lines[i])), i))
        for p, i in zip(ps, idx):
            f = own / f"auto_{hashlib.sha1(p[2].encode()).hexdigest()[:10]}.jpg"
            if f.is_file() or SR._put(p[2], w, f):
                out[i] = f.name
    return out


def run(d: Path, sh: list[dict], urls: list[str], title: str, series: dict | None, photos: list[Path], store: Path, wk: Path, say=lambda p, m: None, cap: float = CAP) -> dict | None:
    """แก้ sh ในตัว (own ของแต่ละช็อต) → สรุปผล · None = ไม่เข้าเงื่อนไข/ทำไม่ได้ ให้ใช้วิธีเดิม"""
    import castcheck as CC
    import footage as FT
    import smart as SM
    t0 = time.time()
    left = lambda: cap - (time.time() - t0)
    lists = [u for u in urls if re.search(r"[?&]list=", u) and not re.search(r"[?&]v=|youtu\.be/[\w-]{6,}", u)]
    body = [x for x in sh if not x.get("head") and (x.get("text") or "").strip()]
    if not lists or len(body) < 20 or not SM.ready():
        return None
    eps = episodes(series)
    if len(eps) < MIN_LIST:
        return None
    say(1, "📺 อ่านรายชื่อตอนในเพลย์ลิสต์")
    no: dict[int, dict] = {}
    for u in lists:
        try:
            for n, e in number(playlist(u.split("#")[0]), eps).items():
                no.setdefault(n, e)
        except Exception as e:
            print("📺 อ่านเพลย์ลิสต์ไม่ได้:", str(e)[:120])
    if len(no) < MIN_LIST:
        print(f"📺 จับคู่เลขตอนกับเพลย์ลิสต์ได้ {len(no)} ตอน — ใช้วิธีเดิม")
        return None
    st: dict = {"list": len(no), "sec": {}}

    def lap(k: str, t: float) -> None:
        st["sec"][k] = round(time.time() - t)
    lines = [x["text"] for x in body]
    lens = [max(.5, float(body[i + 1].get("start") or 0) - float(x.get("start") or 0)) if i + 1 < len(body) else max(1.0, float(x.get("end") or 0) - float(x.get("start") or 0))
            for i, x in enumerate(body)]
    lens = [min(v, 15.0) for v in lens]
    qs = [f"{x.get('search') or ''} {x.get('show') or ''}".strip() for x in body]
    say(3, "📺 AI อ่านบทเทียบเรื่องย่อทุกตอน")
    t = time.time()
    w = CC.work_of(series)
    nm = CC.named(lines, w, 20) if w else [[] for _ in lines]
    names = [[w["chars"][k]["name"] for k in g] for g in nm]
    must = [q for q, _ in CC.needs(nm)]
    wid = (series or {}).get("works", [{}])[0]
    arcs = arcs_of(eps, wid.get("title") or title, store / f"arcs_{'tm' if wid.get('film') else 'al'}_{wid.get('id')}.json", 45)
    pl = plan(lines, qs, names, eps, set(no), title, min(110, left() * .15), memo=d / "ep_plan.json", arcs=arcs)
    try:
        import eyes as EY
        EY.free()  # คืนการ์ดจอให้ขั้นดูฉาก
    except Exception:
        pass
    st["ai_plan"] = pl["ai"]
    pick = budget(pl["eps"], lens, max(10, min(MAX_EPS, round(len(body) / 5))))
    lap("plan", t)
    load = Counter(e for q in pl["eps"] for e in q)
    print("📺 ตอนที่เลือก:", ", ".join(map(str, pick)))
    t = time.time()
    pre: dict = {}
    kx = ThreadPoolExecutor(4)

    def look(n: int, f: Path) -> None:  # โหลดเสร็จตอนไหน ดูตอนนั้นเลย ไม่รอให้ครบ
        def go():
            try:
                return _keys(n, f, wk / "keys" / f"e{n:04}")
            except Exception as e:
                print(f"📺 ดูตอน {n} ไม่ได้:", str(e)[:120])
                return []
        pre[n] = kx.submit(go)
    vids = download([(n, no[n]["id"]) for n in sorted(pick, key=lambda n: -load[n])], store, wk / "dl", lambda p, m: say(8 + p * .22, "📺 " + m), min(400, left() * .4), look)
    if len(vids) < min(6, len(pick)):
        return None
    solo = [u for u in urls if u not in lists][:4]
    if solo and left() > 300:
        for k, f in enumerate(FT.fetch(solo, d / "footage", cap=90)):
            vids[EXTRA + k] = f
    lap("load", t)
    t = time.time()
    fr = pool(vids, wk / "keys", lambda p, m: say(30 + p * .15, "📺 " + m), min(240, left() * .35), pre=pre)
    kx.shutdown(wait=False, cancel_futures=True)
    if len(fr) < 1.5 * len(body):
        return None
    fr += _photos(photos)
    lap("look", t)
    t = time.time()
    say(46, f"📺 การ์ดจอดู {len(fr)} ฉาก")
    I = SM.eye_image([f["img"] for f in fr], lambda p, m: say(46 + p * .12, "📺 " + m), fast=True)
    X = I[:, :-1] / np.maximum(1e-6, np.linalg.norm(I[:, :-1], axis=1, keepdims=True))
    ev = CC.eye([f["img"] for f in fr], w, wk / "refs") if w else {}
    top_ = [k for k, _ in Counter(k for q in nm for k in q).most_common(3)] if w else []
    bye = [i for i, x in enumerate(lines) if BYE.search(x) and not nm[i]]
    for q, i in enumerate(bye if top_ else []):  # 👋 ทักทาย/ชวนติดตาม → ตัวเอกหน้าชัดๆ สลับตัวไป
        k = top_[q % len(top_)]
        must[i], names[i] = [k], [w["chars"][k]["name"]]
        pl["see"][i] = f"close-up portrait of {w['chars'][k]['name']}, clear face, looking at the viewer, smiling or confident"
    S = scores(fr, pl["see"], lines, pl["eps"], must, ev, I)
    cand = shortlist(S, fr)
    lap("gpu", t)
    t = time.time()
    ks = [k for k, _ in Counter(k for q in nm for k in q).most_common()]
    rf = CC.refs(w, ks, wk / "refs") if w and ks else []
    refs = [{"name": w["chars"][x["k"]]["name"], "img": x["img"]} for x in rf]
    memo: dict = {}
    end_ = prefill(memo, cand, fr)
    ai = ai_pick(lines, pl["see"], cand, fr, title, refs, names, min(200, left() * .4), lambda p, m: say(58 + p * .17, "📺 " + m), extra=min(200, max(0, left() * .3)))
    lap("pick", t)
    end_()
    t, ban = time.time(), set()
    seg, doubt = assign(S, cand, ai, fr, lens, X, ban=ban, memo=memo)
    sure: dict = {}
    main = {k for k, n in Counter(k for q in nm for k in set(q)).most_common(2) if n >= 5}
    for turn in range(3):  # 🎭 ประโยคที่เอ่ยชื่อใคร ภาพต้องเป็นคนนั้น — เทียบกับภาพทางการทีละคู่ ผิด = เลือกฉากถัดไป
        if not rf or left() < 150:
            break
        ask_, bad = [], []
        for i, q in enumerate(must):
            for k in q[:1]:
                if not any(x["k"] == k for x in rf):
                    continue
                js = [j for j, _ in seg[i]]
                v = [CC.verdict(ev.get((k, fr[j]["img"].name)), k in main) for j in js]
                known = [sure.get((k, fr[j]["img"].name)) for j in js]
                if True in v or True in known:
                    continue
                un = [j for j, a, b in zip(js, v, known) if a is None and b is None]
                if un:
                    ask_ += [(k, fr[j]["img"]) for j in un]
                else:
                    bad.append(i)
                    ban |= {(i, j) for j in js}
        if ask_:
            sure.update(CC.pairs(ask_, w, rf, wk / f"pair{turn}", min(60, left() * .3)))
            for i, q in enumerate(must):
                for k in q[:1]:
                    js = [j for j, _ in seg[i]]
                    if js and all(sure.get((k, fr[j]["img"].name)) is False or CC.verdict(ev.get((k, fr[j]["img"].name)), k in main) is False for j in js):
                        bad.append(i)
                        ban |= {(i, j) for j in js}
        st[f"wrong{turn}"] = len(set(bad))
        if not bad:
            break
        seg, doubt = assign(S, cand, ai, fr, lens, X, ban=ban, memo=memo)
    doubt |= set(locals().get("bad") or [])
    for _ in range(2):  # 🧹 ระหว่างฉากมีเครดิต/ซับโผล่ไหม (ภาพแรกสะอาดแต่กลางฉากมีได้)
        if left() < 100:
            break
        js = [(i, j, a) for i, g in enumerate(seg) for j, a in g if fr[j]["ep"] != PHOTO and "clean" not in fr[j]]
        with ThreadPoolExecutor(6) as ex:
            for (i, j, a), dirty in zip(js, ex.map(lambda q: _texty(fr[q[1]], q[2]), js)):
                fr[j]["clean"] = not dirty
        dirt = {(i, j) for i, g in enumerate(seg) for j, _ in g if fr[j].get("clean") is False}
        st["text"] = st.get("text", 0) + len(dirt)
        if not dirt:
            break
        ban |= {(q, j) for _, j in dirt for q in range(len(seg))}
        old = doubt
        seg, doubt = assign(S, cand, ai, fr, lens, X, ban=ban, memo=memo)
        doubt |= old
    lap("check", t)
    t = time.time()
    own = d / "own"
    own.mkdir(exist_ok=True)
    done = [0]

    def make(i: int) -> str:
        s = seg[i]
        if not s:
            return ""
        if fr[s[0][0]]["ep"] == PHOTO:
            return fr[s[0][0]]["own"]
        out = own / f"foot_{sh.index(body[i]):03}.mp4"
        try:
            cut(s, fr, out)
            return out.name
        except Exception as e:
            print(f"📺 ตัดฉากของช็อต {i + 1} ไม่ได้:", str(e)[:120])
            return ""
        finally:
            done[0] += 1
            say(82 + 15 * done[0] / len(body), f"📺 ตัดฉาก {done[0]}/{len(body)}")
    with ThreadPoolExecutor(3) as ex:
        nms = list(ex.map(make, range(len(body))))
    off = _official(series, lines, must, [i for i, g in enumerate(seg) if g and fr[g[0][0]]["ep"] == PHOTO], own)
    n = 0
    for i, (x, f) in enumerate(zip(body, nms)):
        if x.get("pin"):
            continue
        for key in ("own", "auto", "auto_alts", "hold", "srs"):
            x.pop(key, None)
        if i in off:  # ประโยคข่าว/ต้นฉบับ → ภาพประกาศ/ปกมังงะทางการ
            x["auto"], x["doubt"] = off[i], False
            doubt.discard(i)
            n += 1
            continue
        if f:
            x["own"] = f
            n += 1
        x["doubt"] = i in doubt or not f
    try:
        import imgcheck as IC
        IC.subs_ok(own, [f for f in nms if f.startswith("foot_")])  # ตรวจแล้วว่าสะอาด → ขั้นตรวจภาพไม่ต้องเตือนซ้ำ (เคยเตือนผิด 57 จาก 158 ช็อต)
    except Exception as e:
        print("📺 จดผลตรวจซับไม่ได้:", str(e)[:80])
    lap("cut", t)
    use = [j for s in seg for j, _ in s]
    st.update(shots=len(body), matched=n, eps=sorted({fr[j]["ep"] for j in use if fr[j]["ep"] not in (PHOTO,)}), scenes=len(use), distinct=len(set(use)),
              photos=sum(fr[j]["ep"] == PHOTO for j in use), ai_pick=len(ai), doubt=sorted(i + 1 for i in doubt), total=round(time.time() - t0))
    try:
        import picks as PK
        PK.save_alts(d, body, S, ai, fr, seg)  # 🖼 ฉากสำรองให้บอสแตะเลือก
    except Exception as e:
        print("🖼 เก็บฉากสำรองไม่ได้:", str(e)[:100])
    try:
        sheet(seg, fr, doubt, d / "ep_sheet.jpg")
        (d / "ep_report.json").write_text(json.dumps({**st, "raw": pl["raw"], "arcs": pl["arcs"], "lines": [{"id": i + 1, "text": lines[i], "len": round(lens[i], 1), "plan": pl["eps"][i], "see": pl["see"][i], "need": [w["chars"][k]["name"] for k in must[i]] if w else [],
                                          "ai": i in ai, "seg": [[fr[j]["ep"], round(fr[j]["t"], 1), round(a, 1)] for j, a in seg[i]], "doubt": i in doubt} for i in range(len(body))]}, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        print("📺 เขียนรายงานไม่ได้:", str(e)[:100])
    _store(store)
    print(f"⏱ 📺 เลือกฉากจาก {len(st['eps'])} ตอน · {n}/{len(body)} ช็อต · {st['distinct']} ฉากไม่ซ้ำ · รูปบอส {st['photos']} · ไม่มั่นใจ {len(doubt)} · {st['total']} วิ {st['sec']}")
    return st
