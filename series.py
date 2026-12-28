"""🎌 คลิปเล่าเรื่องอนิเมะ/มังงะ → ใช้ภาพของเรื่องนั้นจริงๆ (ปก ภาพตัวละคร ภาพจากแต่ละตอน) แทนคลังภาพฟรี
เคยค้นคำว่า "Reborn" ในคลังภาพฟรีแล้วได้ตุ๊กตาเด็กทารก (reborn doll) มาใส่ในคลิปรีบอร์น
ข้อมูลจาก AniList (API ทางการ ไม่ต้องมีคีย์ · ค้นชื่อไทยได้ · ฟรีเมื่อรายได้ไม่เกิน 150 ดอลลาร์/เดือน)
หาไม่เจอ/เน็ตล่ม/เกินเวลา → คืนว่าง โปรแกรมทำแบบเดิม"""
import io
import json
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

API = "https://graphql.anilist.co"
UA = {"User-Agent": "sarupclip/1.0 (personal short-video maker)"}
CAP = 25.0  # วินาที: ค้นเรื่อง + โหลดภาพ ต่อคลิป
KEY = re.compile(r"อนิเม|มังงะ|มังฮวา|การ์ตูนญี่ปุ่น|โชเน็น|ไลท์โนเวล|\banime\b|\bmanga\b|\bmanhwa\b", re.I)
_TONE = re.compile(r"[่้๊๋]")
_memo: dict = {}

_LIST = """{id type format status popularity siteUrl startDate{year} title{romaji english} synonyms}"""
_FULL = """{id type format status popularity siteUrl title{romaji english native} synonyms coverImage{extraLarge} bannerImage
 streamingEpisodes{title thumbnail}
 characters(perPage:25,sort:[ROLE,FAVOURITES_DESC]){nodes{name{full alternative} image{large}}}
 relations{edges{relationType node{id type format status popularity isAdult title{romaji english} coverImage{extraLarge} bannerImage}}}}"""


def _gq(query: str, var: dict, t: float = 10) -> dict:
    r = urllib.request.Request(API, json.dumps({"query": query, "variables": var}).encode(),
                               {**UA, "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(r, timeout=t) as f:
        return json.loads(f.read()).get("data") or {}


def _sq(t: str) -> str:
    """ตัดช่องว่าง/เครื่องหมาย/วรรณยุกต์ ไว้เทียบชื่อ"""
    return re.sub(r"[^a-z0-9ก-๙]", "", _TONE.sub("", str(t or "").lower()))


# ───────── หาว่าบทพูดถึงเรื่องไหน ─────────

def _names(text: str) -> list[str]:
    """ชื่อเรื่องที่น่าจะอยู่ในบท: คำอังกฤษติดกัน · คำในเครื่องหมายคำพูด · คำไทยติดกับ "อนิเมะ/มังงะ/เรื่อง" """
    out = sorted((m.strip(" .,:;-") for m in re.findall(r"[A-Za-z][A-Za-z0-9'’:&!.\- ]{2,60}", text)), key=lambda x: -len(x))[:5]
    out += re.findall(r"[\"“”'‘’«]([^\"“”'‘’»\n]{3,40})[\"“”'‘’»]", text)[:3]
    w = r"(?:อนิเมะ|อนิเมชั่น|มังงะ|มังฮวา|การ์ตูนญี่ปุ่น)"
    out += re.findall(w + r"\s*(?:เรื่อง|ของ)?\s*([ก-๙]{4,30})", text)[:4]
    out += re.findall(r"([ก-๙]{4,30})\s*(?:คือ|เป็น)?\s*" + w, text)[:3]
    out += re.findall(r"เรื่อง\s*([ก-๙]{4,30})", text)[:2]
    out += re.findall(r"[ก-๙]{4,24}", text.strip().split("\n")[0])[:3]  # หัวเรื่องบรรทัดแรก
    seen, res = set(), []
    for x in out:
        k = _sq(x)
        if len(k) >= 4 and k not in seen and not KEY.fullmatch(x.strip()):
            seen.add(k)
            res.append(x.strip()[:60])
    return res[:12]


def _titles(m: dict) -> list[str]:
    t = m.get("title") or {}
    return [x for x in [t.get("english"), t.get("romaji"), *(m.get("synonyms") or [])] if x]


def _hit(m: dict, q: str, sq_text: str) -> float:
    """เรื่องนี้ใช่ที่บทพูดถึงไหม (0 = ไม่ใช่) — ชื่อเต็มอยู่ในบท หรือคำค้นตรงกับชื่อเกือบทั้งหมด"""
    best, k = 0.0, _sq(q)
    for t in _titles(m):
        s = _sq(t)
        if len(s) < 4:
            continue
        if s in sq_text:
            best = max(best, 1.0)
        elif SequenceMatcher(None, s, k).ratio() >= 0.86:
            best = max(best, 0.95)
        elif len(k) >= 8 and s.startswith(k):  # "Demon Slayer" ← "Demon Slayer: Kimetsu no Yaiba"
            best = max(best, 0.85)
        elif re.search(r"[ก-๙]", t):  # ชื่อไทยยาว บทเรียกสั้น: "ครูพิเศษจอมป่วน รีบอร์น!" ↔ "รีบอร์น"
            if any(len(_sq(w)) >= 6 and _sq(w) == k for w in t.split()):
                best = max(best, 0.8)
    return best


# ───────── เรื่องชื่อซ้ำหลายเวอร์ชัน (Ultraman 1966 ≠ ULTRAMAN 2019) ─────────
LIVE = re.compile(r"โทคุ[ซส]ั?[ตท]?ั?สึ|คนแสดง|ไลฟ์\s*แอ็?คชั่?น|ไลฟ์\s*แอ็?กชั่?น|ชุดยาง|live[- ]?action|tokusatsu", re.I)
ANIM = re.compile(r"อนิเม|แอนิเมชั่?น|การ์ตูน|\banim", re.I)
_veto: dict = {}


def _years(text: str) -> set[int]:
    """ปี ค.ศ./พ.ศ. ที่บทเอ่ยถึง (ไม่นับจำนวนเงิน/คน)"""
    out = set()
    for m in re.finditer(r"(?<![\d,.])(\d{4})(?![\d,]|\.\d|\s*(?:บาท|คน|ล้าน|ตัว|เมตร|กิโล|ครั้ง|ปี(?!\s*ที่)|วัน|ดอลลาร์))", text):
        y = int(m[1])
        y -= 543 if 2440 <= y <= 2600 else 0
        if 1900 <= y <= 2050:
            out.add(y)
    return out


def _label(v: dict) -> str:
    return f"{v['title']} ({v.get('year') or '?'}, {'animation' if v.get('anim') else 'live-action'} {v.get('kind') or ''})".replace(" )", ")")


AI_VER = """The Thai script below talks about a title that exists in several versions:
{vers}
Which version is the script about? Use the years, the makers and the medium (people in suits = live-action) it mentions. If it speaks about the franchise in general, choose the version whose story or production it describes.
Answer 0 if it is about another version that is not in the list.
Reply JSON only: {{"pick": <number>}}

{text}"""


def _version(best: dict, others: list[dict], text: str, ask=None) -> tuple[dict | None, str]:
    """best = ตัวที่ดังสุด · others = เรื่องชื่อเดียวกันทั้งหมด → (เวอร์ชันที่บทพูดถึง หรือ None = ไม่มีให้ใช้, หมายเหตุเวอร์ชัน)"""
    c = [best] + [v for v in others if v["ref"] != best["ref"] and v.get("year")]
    c = [best] + sorted(c[1:], key=lambda v: -v["pop"])[:7]
    ys, live = _years(text), bool(LIVE.search(text) and not ANIM.search(text))
    late = bool(ys and best.get("year") and best["year"] > max(ys) + 10)  # สร้างหลังทุกปีที่บทเอ่ยถึงเป็นสิบปี = คนละเวอร์ชัน/บทเล่าเรื่องจริง
    if not best.get("year") or not (any(abs(v["year"] - best["year"]) >= 3 or v["anim"] != best["anim"] for v in c[1:]) or live and best.get("anim") or late):
        return best, ""  # มีเวอร์ชันเดียว
    pick = None
    clear = best["year"] in ys and not any(v["year"] in ys for v in c[1:]) and not (live and best["anim"])  # ปีในบทตรงตัวเดียว = ชัดแล้ว ไม่ต้องถาม AI
    if ask and not clear:
        try:
            n = int((ask(AI_VER.format(vers="\n".join(f"{i + 1}. {_label(v)}" for i, v in enumerate(c)), text=text[:2500])) or {}).get("pick"))
            if 0 <= n <= len(c):
                pick = (c[n - 1] if n else None,)
        except Exception as e:
            print("🎌 AI เลือกเวอร์ชันไม่ได้ (ดูจากปีในบทแทน):", str(e)[-100:])
    if pick and pick[0] and live and pick[0]["anim"]:  # AI ตอบอนิเมะ ทั้งที่บทบอกว่าคนแสดง
        pick = None
    if not pick:
        ok = [v for v in c if not (live and v["anim"])]
        hit = [v for v in ok if v["year"] in ys]
        if best in ok and (not hit or best in hit):
            pick = (None if late else best,)
        else:
            pick = (max(hit or [v for v in ok if v["pop"] >= 50 and not (ys and v["year"] > max(ys) + 10)], key=lambda v: v["pop"], default=None),)
    v = pick[0]
    bad = ", ".join(_label(x) for x in c if x is not v)[:300]
    if v:
        return v, f"{_label(v)}|{bad}"
    return None, f"{best['title']} {min(ys) if ys else ''} {'live-action' if live else ''}".strip() + f"|{bad}"


def vetoed(text: str) -> str:
    """บทนี้พูดถึงเวอร์ชันที่ไม่มีภาพในฐานข้อมูล → คำสั่งให้ AI ค้นภาพเวอร์ชันที่ถูก (ว่าง = ไม่มีปัญหานี้)"""
    return _veto.get(hash(str(text or "")), "")


def ver_note(v: str) -> str:
    a, _, b = v.partition("|")
    return (f"VERSION: the story is about {a}. Every picture search must target exactly this version (put its year or 'original series' in the query)"
            + (f"; never show these other versions: {b}." if b else ".")) if v else ""


def _search(names: list[str], text: str, ask=None) -> list[str]:
    """ค้นทุกชื่อในคำขอเดียว → เลขเรื่องที่ใช่ (ไม่เกิน 3)"""
    if not names:
        return []
    names = names[:12]
    q = "query(" + ",".join(f"$q{i}:String" for i in range(len(names))) + "){" + " ".join(
        f"r{i}:Page(perPage:5){{media(search:$q{i},isAdult:false,sort:SEARCH_MATCH){_LIST}}}" for i in range(len(names))) + "}"
    d = _gq(q, {f"q{i}": n for i, n in enumerate(names)})
    sqt, got = _sq(text), []
    for i, n in enumerate(names):
        c = [(h, m) for m in (d.get(f"r{i}") or {}).get("media") or [] if (h := _hit(m, n, sqt)) and (m.get("popularity") or 0) >= 2000]
        A_ = lambda m: {"ref": f'al:{m["id"]}', "title": (m["title"].get("english") or m["title"].get("romaji") or ""), "year": (m.get("startDate") or {}).get("year"), "anim": True, "kind": str(m.get("format") or "").replace("_", " "), "pop": m.get("popularity") or 0, "m": m}
        if c:  # ชื่อเหมือนกันหลายรายการ (อนิเมะ/มังงะ/ภาคพิเศษ) → เรื่องที่คนรู้จักที่สุด อนิเมะก่อน
            h, m = max(c, key=lambda x: (round(x[0], 1), x[1].get("type") == "ANIME" and x[1].get("format") in ("TV", "MOVIE", "ONA"), x[1].get("popularity") or 0))
            sm = {_sq(t) for t in _titles(m)}  # ชื่อเดียวกันแต่คนละยุค (Hunter x Hunter 1999/2011) → เลือกตามบท
            v, note = _version(A_(m), [A_(x) for g, x in c if x.get("type") == "ANIME" and x.get("format") in ("TV", "ONA", "MOVIE") and sm & {_sq(t) for t in _titles(x)}], text, ask) if m.get("type") == "ANIME" else (A_(m), "")
            if note:
                _vers[v["ref"] if v else ""] = note
            if v:
                got.append((h, v["m"]))
    out: list[str] = []
    for h, m in sorted(got, key=lambda x: (-x[0], -(x[1].get("popularity") or 0))):
        if f'al:{m["id"]}' not in out:
            out.append(f'al:{m["id"]}')
    return out[:3]


AI_Q = """Which anime or manga is this Thai script about? Give the official English or romaji title(s), most important first, at most 3.
If it is not about a specific anime/manga, return an empty list.
Reply JSON only: {{"titles": ["..."]}}

{text}"""


_vers: dict = {}  # ref → หมายเหตุเวอร์ชัน ("" = เวอร์ชันที่ไม่มีภาพ)


def find(text: str, ask=None) -> dict:
    """→ {"works": [เรื่อง...], "refs": [...]} หรือ {} · อนิเมะ/มังงะ = AniList · หนัง/ซีรีส์ = TMDB (ต้องใส่คีย์)
    ask(prompt) = ถาม AI เมื่ออ่านชื่อจากบทตรงๆ ไม่ได้"""
    text = str(text or "")
    a, f = bool(KEY.search(text)), bool(FILM.search(text) and tmdb_key())
    if not (a or f):
        return {}
    k = (hash(text), f)
    if _memo.get(k) or (k in _memo and not ask):
        return _memo[k]
    t0, res, bad = time.time(), {}, False
    _vers.clear()
    for on_, names, look, q in ((a, _names, _search, AI_Q), (f, _film_names, _film_search, AI_FILM)):
        if not on_ or res:
            continue
        try:
            refs = look(names(text), text, ask)
            if not refs and ask:  # รวมกรณีชื่อไทยพาไปเจอแต่เวอร์ชันผิด → ค้นอีกทีด้วยชื่ออังกฤษทางการ
                try:
                    ts = [str(x).strip()[:60] for x in (ask(q.format(text=text[:1500])) or {}).get("titles") or [] if str(x).strip()]
                    refs = look(ts[:3], text + " " + " ".join(ts), ask)
                except Exception as e:
                    print("🎌 AI บอกชื่อเรื่องไม่ได้:", str(e)[-100:])
            res = by_refs(refs)
        except Exception as e:
            bad = True
            print("🎌 ค้นข้อมูลเรื่องไม่ได้ (หาภาพแบบเดิม):", str(e)[-120:])
    if res:
        print(f"⏱ 🎌 บทนี้พูดถึง {', '.join(w['title'] for w in res['works'])} ({time.time() - t0:.1f} วิ)")
    if bad and not res:
        return {}
    if res:
        res = {**res, "ver": next((_vers[r_] for r_ in res["refs"] if r_ in _vers), "")}
        if res["ver"]:
            print("🎌 เวอร์ชันที่บทพูดถึง:", res["ver"].split("|")[0])
    elif _vers:
        _veto[hash(text)] = next((v for v in _vers.values() if v), "")
        print("🎌 ไม่มีภาพของเวอร์ชันที่บทพูดถึง → ค้นจากเน็ตแทน:", _veto[hash(text)].split("|")[0])
    if len(_memo) > 30:
        _memo.clear()
    _memo[k] = res
    return res


def by_refs(refs: list[str]) -> dict:
    """["al:1604", "tm:movie:299534"] → ข้อมูลเรื่อง (จำไว้ในเครื่องระหว่างเปิดโปรแกรม)"""
    refs = [str(r) for r in refs or []][:3]
    al = [r for r in refs if r.startswith("al:") and r not in _works]
    if al:
        d = _gq("query{" + " ".join(f"m{i}:Media(id:{int(r[3:])}){_FULL}" for i, r in enumerate(al)) + "}", {})
        for i, r in enumerate(al):
            if d.get(f"m{i}"):
                _works[r] = _work(d[f"m{i}"])
    for r in refs:
        if r.startswith("tm:") and r not in _works:
            _, kind, n = r.split(":")
            _works[r] = _film(kind, int(n))
    ok = [r for r in refs if r in _works and len(_works[r]["pics"]) + len([c for c in _works[r]["chars"] if c["pic"]]) >= 8]
    return {"works": [_works[r] for r in ok], "refs": ok} if ok else {}


_works: dict = {}


# ───────── 🎬 หนัง/ซีรีส์ (TMDB) ─────────
TM = "https://api.themoviedb.org/3"
TM_IMG = "https://image.tmdb.org/t/p/"
TM_NOTICE = "This product uses the TMDB API but is not endorsed or certified by TMDB."
FILM = re.compile(r"(?<!ผิว)หนัง(?!สือ|หน้า|ศีรษะ|กำพร้า|แท้|วัว)|ภาพยนตร์|ซีรี่?[สย]|แอนิเมชั่?น|อนิเมชั่น|การ์ตูน|มาร์เวล|ดิสนีย์|พิกซาร์|คาเมนไรเดอร์|ฮีโร่|เน็ตฟลิกซ์"
                  r"|\b(?:marvel|dcu?|netflix|disney|pixar|hbo|movie|film|series|kamen rider)\b", re.I)


def tmdb_key() -> str:
    import os
    return "".join((os.environ.get("TMDB_API_KEY") or "").split())


def _tm(path: str, t: float = 10, key: str = "", **q) -> dict:
    """เรียก TMDB (รับทั้งคีย์ v3 และ Read Access Token) · ข้อความผิดพลาดไม่มีคีย์ติดมา"""
    import urllib.parse
    k, h = key or tmdb_key(), {**UA, "Accept": "application/json"}
    if len(k) > 60:
        h["Authorization"] = "Bearer " + k
    else:
        q["api_key"] = k
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{TM}{path}?{urllib.parse.urlencode(q)}", headers=h), timeout=t) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        err = RuntimeError("คีย์ TMDB ไม่ถูกต้อง" if e.code == 401 else f"TMDB ตอบ {e.code}")
        err.code = e.code
        raise err from None


def tmdb_check(key: str) -> None:
    """ทดสอบคีย์ (ใช้ไม่ได้ → RuntimeError)"""
    _tm("/configuration", key=key)


def _film_names(text: str) -> list[str]:
    w = r"(?:หนังเรื่อง|หนัง|ภาพยนตร์เรื่อง|ภาพยนตร์|ซีรีส์เรื่อง|ซีรีส์|ซีรี่ส์|ซีรีย์|แอนิเมชัน|แอนิเมชั่น|การ์ตูนเรื่อง|การ์ตูน)"
    out = sorted((m.strip(" .,:;-") for m in re.findall(r"[A-Za-z][A-Za-z0-9'’:&!.\- ]{2,60}", text)), key=lambda x: -len(x))[:5]
    out += re.findall(r"[\"“”'‘’«]([^\"“”'‘’»\n]{3,40})[\"“”'‘’»]", text)[:3]
    out += re.findall(w + r"\s*([ก-๙]{4,30})", text)[:4]
    out += re.findall(r"[ก-๙]{5,24}", text.strip().split("\n")[0])[:2]
    seen, res = set(), []
    for x in out:
        k = _sq(x)
        if len(k) >= 3 and k not in seen and not FILM.fullmatch(x.strip()):
            seen.add(k)
            res.append(x.strip()[:60])
    return res[:9]


def _film_hit(titles: list[str], q: str, sqt: str) -> float:
    best, k = 0.0, _sq(q)
    for t in titles:
        s = _sq(t)
        if len(s) < 3:
            continue
        if s == k:
            best = max(best, 1.0)
        elif len(s) >= 8 and s in sqt:
            best = max(best, 0.95)
        elif len(s) >= 6 and SequenceMatcher(None, s, k).ratio() >= 0.88:
            best = max(best, 0.9)
        elif len(k) >= 8 and s.startswith(k):  # "Avengers Endgame" ← "Avengers: Endgame"/ชื่อย่อของเรื่องยาว
            best = max(best, 0.8)
    return best


def _film_search(names: list[str], text: str, ask=None) -> list[str]:
    """→ ["tm:movie:ID", ...] ไม่เกิน 3 · ชื่อหนังมักเป็นคำธรรมดา จึงรับเฉพาะเรื่องที่คนรู้จักพอควร (โหวต ≥ 150)"""
    names = names[:9]
    if not names:
        return []
    ask_ = [(n, la) for n in names for la in ("en-US", "th-TH")]
    with ThreadPoolExecutor(6) as ex:
        rs = list(ex.map(lambda a: _tm("/search/multi", query=a[0], language=a[1], include_adult="false").get("results") or [], ask_))
    sqt, best, info = _sq(text), {}, {}
    for (n, la), r in zip(ask_, rs):
        c = []
        for k_, m in enumerate(r[:20]):
            if m.get("media_type") not in ("movie", "tv") or (m.get("vote_count") or 0) < 5:
                continue
            h = _film_hit([m.get(x) or "" for x in ("title", "name", "original_title", "original_name")], n, sqt)
            if not h:
                continue
            ref = f"tm:{m['media_type']}:{m['id']}"
            y = str(m.get("first_air_date") or m.get("release_date") or "")[:4]
            old = info.get(ref) or {}  # ชื่ออังกฤษใช้แสดง · ชื่อทุกภาษาใช้เทียบว่าเป็นเรื่องชื่อเดียวกัน
            nm_ = old.get("nm", set()) | {_sq(m.get(x)) for x in ("title", "name", "original_title", "original_name") if len(_sq(m.get(x))) >= 3}
            info[ref] = {"ref": ref, "nm": nm_, "title": (m.get("title") or m.get("name") or "") if la == "en-US" else old.get("title") or next(
                (x for x in (m.get("original_title"), m.get("original_name"), m.get("title"), m.get("name")) if x and x.isascii()), m.get("title") or m.get("name") or ""), "year": int(y) if y.isdigit() else None, "anim": 16 in (m.get("genre_ids") or []),
                         "kind": "film" if m["media_type"] == "movie" else "TV series", "pop": m.get("vote_count") or 0, "h": max(h, old.get("h", 0))}
            if k_ < 8 and (m.get("vote_count") or 0) >= 150:
                c.append((h, m.get("vote_count") or 0, ref))
        if c:
            b = max(c)
            best[n] = max(best.get(n, b), b)
    out, ver, off = [], {}, set()
    for n, (h, v, r) in list(best.items()):  # ชื่อเดียวกันหลายเวอร์ชัน → ตัวที่บทพูดถึง (ปี · คนแสดง/อนิเมะ)
        k, me = _sq(info[r]["title"]), info[r]["nm"]
        if h >= .9 and k not in ver:
            x, note = _version(info[r], [q for q in info.values() if q["nm"] & me and q["h"] >= .95], text, ask)
            ver[k] = x
            if note:
                _vers[x["ref"] if x else ""] = note
                off |= {q["ref"] for q in info.values() if q["nm"] & me and q is not x}
                if x:
                    best[n] = (h, max(v, x["pop"]), x["ref"])
    for h, v, r in sorted(best.values(), reverse=True):
        if r in off:
            continue
        if r not in out:
            out.append(r)
    return out[:3]


def _film(kind: str, n: int) -> dict:
    """หนัง: โปสเตอร์ + ภาพฉากไม่มีตัวหนังสือ + ภาคอื่นในชุดเดียวกัน · ซีรีส์: เพิ่มภาพจากแต่ละตอน (มีเรื่องย่อไว้จับคู่)
    ไม่ใช้รูปถ่ายนักแสดง (กฎช่อง: ไม่ดึงภาพบุคคลสาธารณะ) ใช้แค่ภาพจากตัวหนัง"""
    more = "images,credits" + (",season/1,season/2,season/3" if kind == "tv" else "")
    d = _tm(f"/{kind}/{n}", language="en-US", append_to_response=more, include_image_language="en,null")
    title = d.get("title") or d.get("name") or ""
    th = {}
    try:
        th = _tm(f"/{kind}/{n}", language="th-TH")
    except Exception:
        pass
    pics, im = [], d.get("images") or {}
    late = lambda x: x.get("status") in ("Planned", "In Production", "Post Production", "Rumored") or \
        (x.get("release_date") or "9999")[:10] > time.strftime("%Y-%m-%d")
    add = lambda k, t, p, sz: p and pics.append([k, t, f"{TM_IMG}{sz}{p}"])
    ps = [d.get("poster_path")] + [p.get("file_path") for p in (im.get("posters") or [])[:4]]
    for p in dict.fromkeys(x for x in ps if x):
        add("new" if kind == "movie" and late(d) else "cover", title, p, "w780")
    for b in [b for b in im.get("backdrops") or [] if not b.get("iso_639_1")][:26]:
        add("ep", "", b.get("file_path"), "w1280")
    c = d.get("belongs_to_collection") or {}
    if c.get("id"):
        try:
            for x in (_tm(f"/collection/{int(c['id'])}", language="en-US").get("parts") or [])[:8]:
                if x.get("id") != n:
                    add("new" if late(x) else "rel", x.get("title") or "", x.get("poster_path"), "w780")
                    add("new" if late(x) else "rel", x.get("title") or "", x.get("backdrop_path"), "w1280")
        except Exception:
            pass
    for k in (1, 2, 3):
        for e in ((d.get(f"season/{k}") or {}).get("episodes") or [])[:12]:
            add("ep", f"{e.get('name') or ''} {e.get('overview') or ''}"[:200], e.get("still_path"), "w780")
    cr = d.get("credits") or {}
    chars = []
    for x in (cr.get("cast") or [])[:20]:
        ns = [re.sub(r"\(.*?\)", "", a).strip() for a in str(x.get("character") or "").split("/")]
        ns = [a for a in ns if re.search(r"[A-Za-z]{3}", a) and a.lower() not in ("self", "himself", "herself")]
        if ns:
            chars.append({"name": ns[0], "alt": ns[1:4], "pic": ""})
    names = [t for t in dict.fromkeys([title, d.get("original_title"), d.get("original_name"), th.get("title"), th.get("name")]) if t]
    names += [h for t in names[:] if len(_sq(h := t.split(":")[0])) >= 6 and h not in names]  # "Avengers: Endgame" → "Avengers"
    return {"id": n, "title": title, "url": f"https://www.themoviedb.org/{kind}/{n}", "names": names, "pics": pics, "chars": chars, "film": True}


AI_FILM = """Which movie or TV series is this Thai script about? Give the official English title(s), most important first, at most 3.
If it is not about a specific movie/series, return an empty list.
Reply JSON only: {{"titles": ["..."]}}

{text}"""


def _work(m: dict) -> dict:
    title = (m["title"].get("english") or m["title"].get("romaji") or "").strip()
    pics = []  # [ชนิด, คำบรรยาย, ลิงก์]
    cov = lambda x: (x.get("coverImage") or {}).get("extraLarge")
    kind = lambda x: "new" if x.get("status") == "NOT_YET_RELEASED" else "manga" if x.get("type") == "MANGA" else "cover"
    if cov(m):
        pics.append([kind(m), title, cov(m)])
    if m.get("bannerImage"):
        pics.append(["banner", title, m["bannerImage"]])
    first = lambda e: ((e.get("node") or {}).get("status") != "NOT_YET_RELEASED", {"SOURCE": 0, "ADAPTATION": 0, "SEQUEL": 1, "PREQUEL": 1}.get(e.get("relationType"), 2),
                       -((e.get("node") or {}).get("popularity") or 0))
    for e in sorted((m.get("relations") or {}).get("edges") or [], key=first):  # โปรเจกต์ใหม่ → มังงะต้นฉบับ → ภาคต่อ/ก่อน → อื่นๆ
        n = e.get("node") or {}
        if n.get("isAdult") or e.get("relationType") in ("CHARACTER", "OTHER") and n.get("status") != "NOT_YET_RELEASED":
            continue
        t = (n.get("title") or {}).get("english") or (n.get("title") or {}).get("romaji") or title
        if cov(n) and len(pics) < 14:
            pics.append([kind(n), t, cov(n)])
        if n.get("bannerImage") and len(pics) < 14:
            pics.append(["banner", t, n["bannerImage"]])
    for e in (m.get("streamingEpisodes") or [])[:60]:
        if e.get("thumbnail"):
            pics.append(["ep", re.sub(r"^Episode\s*\d+\s*-\s*", "", str(e.get("title") or ""))[:80], e["thumbnail"]])
    chars = []
    for c in (m.get("characters") or {}).get("nodes") or []:
        im = (c.get("image") or {}).get("large") or ""
        if im and "default" not in im:
            nm = c.get("name") or {}
            chars.append({"name": nm.get("full") or "", "alt": [a for a in nm.get("alternative") or [] if a][:6], "pic": im})
    return {"id": m["id"], "title": title, "url": m.get("siteUrl") or "", "names": _titles(m)[:12], "pics": pics, "chars": chars}


def facts(s: dict) -> str:
    """ข้อเท็จจริงใส่ในคำสั่ง AI กันแต่งชื่อผิด (เคยเขียน Tsuna เป็น Sanae และผู้แต่งผิดคน)"""
    if not s.get("works"):
        return ""
    ln = [f'- "{w["title"]}" characters: ' + ", ".join(c["name"] + (f' ({c["alt"][0]})' if c["alt"] else "") for c in w["chars"][:16])
          for w in s["works"]]
    return ("VERIFIED FACTS: this script is about the title(s) below. In \"search\" and \"image\" use ONLY these exact names when a scene "
            "mentions a character; never invent or change a name; leave the name out if unsure.\n" + "\n".join(ln) + "\n")


# ───────── ชื่อญี่ปุ่น/ฝรั่ง → หน้าตาคำไทย ─────────
_ON = {"": "อ", "k": "[กค]", "s": "[ซส]", "sh": "[ชซ]", "t": "[ตท]", "ts": "[ทต]?[ซส]", "ch": "[ชจ]", "n": "[นณ]", "h": "ฮ", "f": "[ฟฮ]",
       "m": "ม", "y": "[ยญ]", "r": "[รล]", "l": "[ลร]", "w": "ว", "g": "[กง]", "z": "[ซส]", "j": "จ", "d": "[ดต]", "b": "บ", "p": "[พปผ]", "v": "ว"}
_SYL = re.compile(r"(?:(sh|ch|ts|[kstnhfmyrlwgzjdbpv]?)(y?)(aa|ai|a|ii|i|uu|u|ei|ee|e|ou|oo|oh|o)|(n)(?![aiueoy]))")


def _thai_jp(w: str) -> str:
    """romaji → regex คำไทย ("tsuna" ↔ สึนะ/ซึนะ/ทสึนะ) · อ่านเป็นพยางค์ญี่ปุ่นไม่ได้ → "" """
    w, i, out = re.sub(r"y$", "i", re.sub(r"([kstpgdbzfrlmn])\1", r"\1", w).replace("tch", "ch")), 0, []
    while i < len(w):
        m = _SYL.match(w, i)
        if not m:
            return ""
        i = m.end()
        if m[4]:
            out.append("[นงม]")
            continue
        c, y, v = _ON[m[1]], m[2], m[3]
        if y:
            out.append({"a": f"{c}[ิี]?ยา?ะ?", "u": f"{c}[ิี]?(?:ยว|ยู)", "o": f"(?:เ{c}ียว|{c}[ิี]?โย|โ{c}ย)"}.get(v[0], "") or "$^")
        elif v == "aa":
            out.append(f"{c}าอา")
        elif v == "ai":
            out.append(f"(?:ไ{c}|{c}ั?าอิ|{c}ัย)")
        elif v[0] == "a":
            out.append(f"{c}[าะัํ]")
        elif v[0] == "i":
            out.append(f"{c}[ิี]")
        elif v[0] == "u":
            out.append(f"{c}[ึืุู]" + ("?" if m[1] in ("s", "ts") and len(w) > 5 else ""))
        elif v[0] == "e":
            out.append(f"เ{c}[ะย็]?")
        else:
            out.append(f"โ{c}ะ?")
    if sum(x != "[นงม]" for x in out) < 2:  # พยางค์เดียว (Jin, Pain) ตรงกับคำไทยทั่วไปง่ายเกิน
        return ""
    # ชื่อสั้น 2 พยางค์ลงท้าย อิ/อุ: กันไปตรงกลางคำไทย ("มากิ" ใน "มากินข้าว")
    return "".join(out) + (r"(?![กงดนบม](?:[^ะ-ฺเ-ไ]|$))" if len(out) == 2 and w[-1] in "iu" else "")


_CO = [("ph", "f"), ("ck", "k"), ("qu", "k"), (r"c(?!h)", "k"), ("q", "k"), ("x", "ks")]


def _thai_west(w: str) -> str:
    """ชื่อฝรั่ง → พยัญชนะเรียงกัน มีสระคั่นได้ ("reborn" ↔ รีบอร์น) · พยัญชนะน้อยกว่า 4 = เดาพลาดง่าย ไม่ใช้"""
    if w.startswith("x"):
        w = "s" + w[1:]
    for a, b in _CO:
        w = re.sub(a, b, w)
    cs = re.findall(r"sh|ch|ts|[kstnhfmyrlwgzjdbpv]", re.sub(r"(.)\1", r"\1", w))
    if len(cs) < 4:
        return ""
    must = [c for i, c in enumerate(cs) if c != "r" or i in (0, len(cs) - 1)]
    if len(must) < 4 and sum(c in "rl" for c in must) > 1:
        return ""
    v = "[ะ-ฺเ-ไ็-์อว]{0,3}"
    ps = [_ON[c] + ("?" if c == "r" and 0 < i < len(cs) - 1 else "") for i, c in enumerate(cs)]
    return ps[0] + v.replace("{0", "{1") + v.join(ps[1:])  # พยางค์แรกต้องมีสระจริง (กัน "กลาย" ไปตรงกับ colonnello)


def _char_re(c: dict, tw: set = frozenset()) -> list:
    out = []
    if c["name"].lower() == "narrator":
        return out
    for w in dict.fromkeys(re.findall(r"[a-z]{4,}", " ".join([c["name"], *[a for a in c["alt"] if a.strip().isalpha()]]).lower())):
        if w in ("chan", "sama", "kun", "sensei", "senpai"):
            continue
        jp = _thai_jp(w)
        rx = jp or _thai_west(w)
        if rx:  # ชื่อฝรั่งเดาเสียงไทยได้หลวมกว่า → ต้องเป็นคำที่เว้นวรรคแยกออกมาทั้งคำ
            out.append(re.compile(rx if jp or w in tw else rf"(?:^|(?<=[\s\"“(])){rx}(?=$|[\s,.!?\"”)])"))
    return out


_COMMON = {"boss", "prince", "princess", "king", "queen", "captain", "master", "elder", "hero", "lord", "black", "white"}


def who(s: dict, w: dict) -> list[int]:
    """ตัวละครที่ฉากนี้พูดถึง (เรียง: ชื่อในบทไทยก่อน แล้วค่อยชื่อในคำค้นของ AI · ตัวที่ชื่อเดียวกับเรื่องไว้ท้าย)"""
    th = _TONE.sub("", str(s.get("narration") or s.get("text") or ""))
    en = f" {s.get('search') or ''} {s.get('image') or ''} ".lower()
    for t in sorted(w["names"], key=len, reverse=True):  # ตัดชื่อเรื่องออกก่อน ("Katekyo Hitman Reborn 2010" ไม่ได้พูดถึงตัว Reborn)
        if len(re.findall(r"[a-z]+", t.lower())) > 1:
            en = re.sub(r"\W+".join(map(re.escape, re.findall(r"[a-z0-9]+", t.lower()))) or "$^", " ", en)
    raw = th.lower()
    tw = {x for t in w["names"] for x in re.findall(r"[a-z]{4,}", t.lower())}
    got = []
    for k, c in enumerate(w["chars"]):
        if "_re" not in c:
            c["_re"] = _char_re(c, tw)
        # ฉายายาวๆ ไม่นับ ("Strongest Vongola Guardian" เคยทำให้คำว่า Vongola ไปได้ภาพฮิบาริ)
        ws = {x for x in re.findall(r"[a-z]{4,}", " ".join([c["name"], *[a for a in c["alt"] if a.strip().isalpha()]]).lower())} - _COMMON
        first = min((m.start() for r in c["_re"] if (m := r.search(th))), default=None)
        if first is None:
            first = min((m.start() for x in ws if (m := re.search(rf"\b{x}\b", raw))), default=None)
        if first is not None:
            got.append((bool(ws & tw), 0, first, k))
        elif (hit := [m.start() for x in [*ws, *(re.escape(a.lower()) for a in [c["name"], *c["alt"]] if re.fullmatch(r"[A-Za-z.' -]+ [A-Za-z.' -]+", a))]
                      if (m := re.search(rf"\b{x}\b", en))]):
            got.append((bool(ws & tw), 1, min(hit), k))
    if any(g[1] == 0 for g in got):  # บทไทยเอ่ยชื่อแล้ว → ไม่ต้องเดาจากคำบรรยายภาพของ AI
        got = [g for g in got if g[1] == 0]
    return [g[-1] for g in sorted(got)]


# ───────── ใส่ภาพลงฉาก ─────────

def _get(url: str, t: float = 12):
    from PIL import Image
    if url not in _pics:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=t) as r:
            im = Image.open(io.BytesIO(r.read()))
            im.load()
        if min(im.size) < 200:
            raise ValueError("ภาพเล็กเกินไป")
        if len(_pics) > 200:
            _pics.clear()
        _pics[url] = im.convert("RGB")
    return _pics[url]


_pics: dict = {}


def _cr(w: dict) -> str:
    return f"ภาพจาก {w['title']} © ผู้สร้าง/ผู้ถือลิขสิทธิ์" + (" (ผ่าน TMDB)" if w.get("film") else "") + f" · {w['url']}"


def _blank(im) -> bool:
    """ภาพเกือบว่าง (โลโก้บนพื้นดำ/ขาวล้วน) → ไม่น่าดูในคลิป"""
    h = im.convert("L").resize((64, 64)).histogram()
    k = max(range(256), key=lambda i: h[i])
    return sum(h[max(0, k - 6):k + 7]) > 0.82 * 4096


def _put(url: str, w: dict, out: Path) -> bool:
    try:
        _get(url).save(out)
        out.with_suffix(".credit").write_text(_cr(w), encoding="utf-8")
        return True
    except Exception as e:
        print("🎌 โหลดภาพไม่ได้:", str(e)[-80:])
        return False


_NEW = re.compile(r"โปรเจ|ประกาศ|สร้างใหม่|ภาคใหม่|ภาคต่อ|รีเมก|รีเมค|วันฉาย|เปิดตัว|กลับมา|ซีซั่นใหม่")
# หนัง: "กลับมา/สร้าง" ใช้เล่าเนื้อเรื่องบ่อย (เคยได้โลโก้ภาคหน้าในฉาก "ฮีโร่กลับมารวมตัว") → ต้องพูดถึงภาคใหม่ตรงๆ
_NEW_FILM = re.compile(r"ภาคใหม่|ภาคต่อ|ภาคหน้า|รีเมก|รีเมค|วันฉาย|เปิดตัว|ซีซั่นใหม่|ประกาศสร้าง|กำลังจะเข้า|กำลังจะมา")
_MANGA = re.compile(r"มังงะ|ต้นฉบับ|ผู้แต่ง|ผู้เขียน|ผู้สร้าง|อาจารย์|เล่มที่|ตีพิมพ์|นิตยสาร")
_WHOLE = re.compile(r"อนิเมะ|ทั้งหมด|ตอน|ซีซั่น|ภาค|ออกฉาย|สตูดิโอ")


def _which(s: dict, works: list[dict], last: int) -> int:
    """ฉากนี้พูดถึงเรื่องไหน (คลิปรวมหลายเรื่อง): ชื่อเรื่องอยู่ในบท → เรื่องนั้น · ไม่บอก → เรื่องเดิมต่อ"""
    if len(works) < 2:
        return 0
    t = _sq(s.get("narration") or s.get("text") or "")
    for k, w in enumerate(works):
        if any(len(_sq(n)) >= 4 and _sq(n) in t for n in w["names"]):
            return k
    c = [len(who(s, w)) for w in works]
    return c.index(max(c)) if max(c) else last


def fill(scenes: list[dict], series: dict, folder: Path, names, idx: list[int] | None = None, progress=None, cap: float = CAP,
         locked: bool = True, weak_ok: bool = True, avoid=(), wide: bool = False) -> int:
    """🎌 ใส่ภาพของเรื่องลงฉากที่ยังไม่มีภาพ (ไม่แตะฉากที่มีรูปของบอส/ฟุตเทจแล้ว)
    ลำดับ: ภาพตัวละครที่พูดถึง → ปกโปรเจกต์ใหม่/มังงะ/อนิเมะตามเนื้อหา → ภาพจากตอนที่การ์ดจอว่าตรงบทสุด · ไม่ใช้ภาพซ้ำถ้ายังมีภาพอื่น
    names(i, n) → ชื่อไฟล์ว่าง · คืนจำนวนฉากที่ได้ภาพ"""
    works = series.get("works") or []
    if not works:
        return 0
    t0, folder = time.time(), Path(folder)
    todo = [i for i in (range(len(scenes)) if idx is None else idx) if not scenes[i].get("img")]
    if not todo:
        return 0
    folder.mkdir(parents=True, exist_ok=True)
    if progress:
        progress(f"🎌 หาภาพจากเรื่อง {works[0]['title']}")
    urls = list(dict.fromkeys(p[2] for w in works for p in w["pics"]))
    ex = ThreadPoolExecutor(8)
    jobs = {u: ex.submit(_get, u, 8) for u in urls}
    for u, j in jobs.items():
        try:
            j.result(timeout=max(0.1, cap * 0.6 - (time.time() - t0)))
        except Exception:
            pass
    ex.shutdown(wait=False, cancel_futures=True)
    ok = [u for u in urls if u in _pics]
    ok = [u for u in ok if not _blank(_pics[u])] or ok
    fit = _fit([scenes[i] for i in todo], ok, folder)
    faces = {}  # หน้าตัวละครที่บทพูดถึง → ใช้หาภาพจากตอนที่มีตัวละครนั้น
    for i in todo:
        w = works[_which(scenes[i], works, 0)]
        for k in who(scenes[i], w)[:2]:
            if w["chars"][k]["pic"]:
                faces[w["chars"][k]["pic"]] = 1
    like = _alike(list(faces), [p[2] for w in works for p in w["pics"] if p[0] == "ep" and p[2] in ok], max(2.0, cap * 0.8 - (time.time() - t0)))
    used: set[str] = set(avoid)
    n, last = 0, 0
    for r, i in enumerate(todo):
        if time.time() - t0 > cap:
            print("🎌 หาภาพของเรื่องครบเพดานเวลา — ฉากที่เหลือหาแบบเดิม")
            break
        s = scenes[i]
        last = _which(s, works, last)
        w = works[last]
        t = str(s.get("narration") or s.get("text") or "")
        cs = [w["chars"][k]["pic"] for k in who(s, w)[:3] if w["chars"][k]["pic"]]
        nm = [w["chars"][k]["name"].lower() for k in who(s, w)[:3]]
        kind = {}
        for p in w["pics"]:
            if p[2] in ok:
                kind.setdefault(p[0], []).append(p)
        rank = lambda ps: sorted(ps, key=lambda p: -fit.get((r, p[2]), 0))
        about = [p for p in kind.get("ep", []) if any(x in p[1].lower() for a in nm for x in a.split() if len(x) > 3)]
        sim = {p[2]: max((like[c, p[2]] for c in cs if (c, p[2]) in like), default=None) for p in kind.get("ep", [])}
        if any(v is not None for v in sim.values()):  # ภาพนิ่งจากตอนที่หน้าเหมือนตัวละครที่พูดถึงที่สุด (ตัวไหนก็ได้ในฉาก)
            about = sorted((p for p in kind["ep"] if sim[p[2]] is not None), key=lambda p: -sim[p[2]])[:4]
        whole = kind.get("cover", [])[:1 if w.get("film") else None] + (kind.get("banner", []) if wide else [])  # แบนเนอร์ยาวมาก คลิปแนวตั้งเห็นนิดเดียว
        seq = []
        if (_NEW_FILM if w.get("film") else _NEW).search(t):
            seq += [p[2] for p in kind.get("new", [])]
        if _MANGA.search(t):
            seq += [p[2] for p in kind.get("manga", [])]
        seq += cs + ([p[2] for p in rank(whole)] if _WHOLE.search(t) else [])
        if not weak_ok and not mention(s, works):  # บทแค่พูดถึงอนิเมะผ่านๆ → ใส่เฉพาะฉากที่เอ่ยชื่อ ที่เหลือหาภาพแบบเดิม
            continue
        seq += [p[2] for p in (about if like else rank(about))] + [p[2] for p in rank(kind.get("ep", []) + (kind.get("cover", []) if w.get("film") else whole) + kind.get("manga", []) + ([] if w.get("film") else kind.get("new", [])))]
        seq += [p[2] for p in rank(kind.get("rel", []))] + [p[2] for p in kind.get("new", [])]  # หนังภาคอื่นในชุด = ใช้เมื่อภาพของเรื่องนี้หมดแล้ว
        seq = list(dict.fromkeys(seq))
        seq = [u for u in seq if u not in used] or seq
        outs, got = list(names(i, 4)), []
        for u in seq[:7]:
            if len(got) >= len(outs):
                break
            f = Path(outs[len(got)])
            if _put(u, w, f):
                if not got:
                    used.add(u)
                got.append(f.name)
        if got:
            s["img"], s["options"], s["series"] = got[0], got, w["title"]
            s["_srs"] = seq[:len(outs)]
            s["checked"] = True  # จับคู่จากชื่อเรื่อง/ตัวละครแล้ว ไม่ต้องเตือนว่า "อาจไม่ตรงบท"
            if locked:
                s["img_locked"] = True
            for k_ in ("need_own", "generic"):
                s.pop(k_, None)
            n += 1
    print(f"⏱ 🎌 ใช้ภาพจากเรื่องจริง {n} ฉาก ใน {time.time() - t0:.1f} วิ (เพดาน {cap:.0f} วิ)")
    return n


def _alike(faces: list[str], urls: list[str], cap: float) -> dict:
    """การ์ดจอเทียบหน้าตัวละครกับภาพจากแต่ละตอน → {(หน้า, ภาพ): ความเหมือน} · ไม่มีการ์ดจอ → {}"""
    if not faces or not urls:
        return {}
    try:
        import smart as SM
        if not SM.ready():
            return {}
        import tempfile
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(lambda u: _try(u, min(6.0, cap)), faces))
        faces = [u for u in faces if u in _pics]
        with tempfile.TemporaryDirectory(prefix="series_") as t:
            fs = []
            for k, u in enumerate(faces + urls):
                fs.append(Path(t) / f"{k:03}.jpg")
                im = _pics[u]
                if k < len(faces):  # ภาพตัวละครเป็นแนวตั้ง → เอาครึ่งบนที่เห็นหน้า
                    im = im.crop((0, 0, im.width, min(im.height, im.width)))
                im.save(fs[-1], quality=90)
            E = SM.image_emb(fs)
        n = len(faces)
        S = E[:n] @ E[n:].T
        S = S - S.mean(0, keepdims=True) if n > 1 else S  # ภาพที่เหมือนทุกคน = ไม่ใช่ตัวละครนี้
        return {(f, u): float(S[a][b]) for a, f in enumerate(faces) for b, u in enumerate(urls)}
    except Exception as e:
        print("🎌 การ์ดจอเทียบหน้าตัวละครไม่ได้:", str(e)[-100:])
        return {}


def _try(u: str, t: float) -> None:
    try:
        _get(u, t)
    except Exception:
        pass


def _fit(scenes: list[dict], urls: list[str], folder: Path) -> dict:
    """การ์ดจอให้คะแนนว่าภาพไหนตรงบทฉากไหน · ไม่มีการ์ดจอ → ไม่มีคะแนน เรียงตามเดิม"""
    try:
        import smart as SM
        if not SM.ready() or not urls:
            return {}
        import shutil
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="series_"))
        try:
            fs = []
            for k, u in enumerate(urls):
                fs.append(tmp / f"{k:03}.jpg")
                _pics[u].save(fs[-1], quality=90)
            S = SM.fit_matrix(scenes, fs)
            return {} if S is None else {(r, u): float(S[r][k]) for r in range(len(scenes)) for k, u in enumerate(urls)}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    except Exception as e:
        print("🎌 การ์ดจอจัดอันดับภาพไม่ได้:", str(e)[-100:])
        return {}


def mention(s: dict, works: list[dict]) -> bool:
    """ฉากนี้เอ่ยชื่อเรื่องหรือตัวละครไหม (ดูจากบทไทย ไม่เชื่อคำค้นของ AI)"""
    x = {"narration": s.get("narration") or s.get("text") or ""}
    t = _sq(x["narration"])
    return any(any(len(_sq(n)) >= 4 and _sq(n) in t for n in w["names"]) or who(x, w) for w in works)


def _film_mention(s: dict, w: dict) -> bool:
    """หนังฝรั่ง: บทไทยถอดเสียงชื่อตัวละครได้หลายแบบ → ดูชื่ออังกฤษที่ AI ใส่ในคำค้น (AI ได้รายชื่อจริงไปแล้ว)"""
    return bool(who({"narration": "", "search": s.get("search")}, w)) or \
        any(len(_sq(n)) >= 5 and _sq(n) in _sq(s.get("search")) for n in w["names"])


def is_main(series: dict, scenes: list[dict]) -> bool:
    """บททั้งเรื่องเกี่ยวกับอนิเมะเรื่องนี้ไหม (แค่พูดถึงผ่านๆ ฉากเดียว = ไม่ใช่)"""
    ws = series.get("works") or []
    if not ws or not scenes:
        return False
    hit = [mention(s, ws) or any(w.get("film") and _film_mention(s, w) for w in ws) for s in scenes]
    return sum(hit) >= max(2, 0.25 * len(scenes)) or len(scenes) <= 3 and any(hit)


def more(scene: dict, series: dict, folder: Path, names, key: str) -> list[str]:
    """🔎 ปุ่ม "หาภาพเพิ่ม" ในคลิปอนิเมะ: ภาพอื่นของเรื่องที่ยังไม่เคยเสนอฉากนี้ (กดซ้ำ = ได้ชุดถัดไป)"""
    s = {k: v for k, v in scene.items() if k in ("narration", "search", "image")}
    old = _seen.setdefault(key, set())
    if fill([s], series, folder, names, avoid=old) < 1:
        return []
    old.update(s["_srs"])
    return s["options"]


_seen: dict = {}


def credit(series: dict) -> str:
    return "\n".join(_cr(w) for w in series.get("works") or [])


def _ask_gem(p: str) -> dict:
    import pipeline as P
    with P.gemini_deadline(20):
        return P._parse_json(P._ask_gemini(p, lite_first=True))


def of_shots(topic: str, shots: list[dict]) -> dict:
    """คลิปยาว: เรื่องที่บททั้งคลิปพูดถึง (ต้องเป็นเรื่องหลักจริงๆ)"""
    ls = [x for x in shots if not x.get("head") and (x.get("text") or "").strip()]
    s = find("\n".join([str(topic or "")] + [x["text"] for x in ls]), _ask_gem)
    return s if is_main(s, ls) else {}
