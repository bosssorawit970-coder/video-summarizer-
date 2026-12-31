"""👂 ฟังตรวจหลังพากย์: ถอดเสียงพากย์ในเครื่อง (การ์ดจอ) เทียบเสียงอ่านกับบท → ชี้คำที่น่าจะอ่านเพี้ยน
ไม่พากย์ใหม่เอง ไม่เสียเครดิต · เทียบ "เสียง" ไม่ใช่ตัวสะกด (โจ๊กเกอร์ = Joker = โจ๊คเกอ) · จำผลต่อไฟล์ แก้ฉากเดียวฟังแค่ฉากนั้น
ชื่อเฉพาะ/คำทับศัพท์ = จับเข้มกว่า · คำไทยทั่วไปเตือนเฉพาะที่ต่างชัดๆ (ตัวถอดเสียงเองก็สะกดพลาดบ่อย)"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

CAP = 25.0       # วิ ต่อคลิปสั้น
NAME, WORD = 0.16, 0.45   # เกณฑ์ความต่าง 0-1 (ชื่อเฉพาะ / คำไทยทั่วไป) — ต่ำได้เพราะต้องผ่านการฟังซ้ำ 2 รอบ
MAX_RE = 14              # ฟังซ้ำไม่เกินกี่จุดต่อคลิป
VER = "1"
_C = {**dict.fromkeys("กขฃคฅฆ", "k"), "ง": "G", **dict.fromkeys("จฉชฌ", "j"), **dict.fromkeys("ซศษส", "s"), **dict.fromkeys("ญย", "y"),
      **dict.fromkeys("ฎดฏตฐฑฒถทธ", "t"), **dict.fromkeys("ณน", "n"), **dict.fromkeys("บปผพภ", "p"), **dict.fromkeys("ฝฟ", "f"), "ม": "m",
      **dict.fromkeys("รลฬ", "l"), "ว": "w", **dict.fromkeys("หฮ", "h"), "ฤ": "l"}
_V = {**dict.fromkeys("ะาัำๅ", "a"), **dict.fromkeys("ิีึื", "i"), **dict.fromkeys("ุู", "u"), **dict.fromkeys("เแ", "e"), **dict.fromkeys("โอ", "o"), **dict.fromkeys("ใไ", "I")}
_LAT = [("tion", "jan"), ("ge", "je"), ("gi", "ji"), ("sch", "s"), ("sh", "j"), ("ch", "j"), ("ck", "k"), ("ph", "f"), ("th", "t"), ("gh", ""), ("ng", "G"), ("wh", "w"), ("wr", "l"), ("kn", "n"),
        ("ee", "i"), ("ea", "i"), ("oo", "u"), ("ou", "u"), ("ow", "o"), ("ay", "e"), ("ai", "e"), ("x", "ks"), ("qu", "kw"), ("b", "p"), ("c", "k"), ("d", "t"),
        ("g", "k"), ("q", "k"), ("r", "l"), ("v", "w"), ("z", "s")]
_NEAR = [set("ln"), set("nm"), set("nG"), set("fw"), set("pf"), set("js"), set("jt"), set("ts"), set("kh"), set("yj"), set("wu"), set("yi"), set("lw")]


def _lat(w: str) -> str:
    w = w.lower()
    for a, b in _LAT:
        w = w.replace(a, b)
    w = re.sub(r"(?<=[^aeiou])e\b", "", w)
    return re.sub(r"[^a-zG]", "", re.sub(r"(.)\1+", r"\1", w))


def sound(t: str) -> str:
    """ตัวหนังสือไทย → รหัสเสียงหยาบๆ (ไม่สนวรรณยุกต์ ตัวการันต์ ตัวสะกดพ้องเสียง)"""
    t = re.sub(r"[ก-ฮ][ิุ]?์", "", t or "")
    t = re.sub(r"ห(?=[งญนมยรลว])", "", t)       # ห นำ
    t = re.sub(r"[า]ย(?![ะ-ูั])", "I", t)   # ราย = ไร
    t = t.replace("รร", "ั").replace("ทร", "ซ").replace("อย", "ย").replace("ัว", "ua").replace("็อ", "อ")
    t = re.sub(r"([เแโใไ])([ก-ฮ])([รลว](?=[่-๋]?[ก-ฮาะ็ีื]))?", lambda m: m[2] + (m[3] or "") + m[1], t)  # สระหน้า → เรียงตามเสียง
    t = re.sub(r"อ(?=[ะ-ูเ-ไ])", "", t)   # อ ที่เป็นแค่ที่นั่งสระ
    out = []
    for c in t:
        out.append(_C.get(c) or _V.get(c) or (c if c in "uaIG" else ""))
    return re.sub(r"(.)\1+", r"\1", "".join(out))


def _cost(a: str, b: str) -> float:
    if a == b:
        return 0.0
    va, vb = a in "aiueoI", b in "aiueoI"
    if va and vb:
        return 0.35
    if va != vb:
        return 1.0
    return 0.35 if any(a in s and b in s for s in _NEAR) else 1.0


def _gap(c: str) -> float:
    return 0.35 if c in "aiueoI" else 0.5 if c in "hlwy" else 0.9


def diff(want: str, heard: str) -> list[tuple[float, int]]:
    """ต้นทุนของแต่ละเสียงใน want + ตำแหน่งใน heard ที่จับคู่ (แก้ไขระยะทางแบบถ่วงน้ำหนัก)"""
    n, m = len(want), len(heard)
    D = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        D[i][0] = D[i - 1][0] + _gap(want[i - 1])
    for k in range(1, m + 1):
        D[0][k] = D[0][k - 1] + _gap(heard[k - 1])
    for i in range(1, n + 1):
        a, Di, Dp = want[i - 1], D[i], D[i - 1]
        ga = _gap(a)
        for k in range(1, m + 1):
            Di[k] = min(Dp[k - 1] + _cost(a, heard[k - 1]), Dp[k] + ga, Di[k - 1] + _gap(heard[k - 1]))
    out = [(0.0, 0)] * n
    i, k, extra = n, m, 0.0
    while i > 0:
        if k > 0 and abs(D[i][k] - D[i - 1][k - 1] - _cost(want[i - 1], heard[k - 1])) < 1e-9:
            out[i - 1] = (_cost(want[i - 1], heard[k - 1]) + extra, k - 1)
            i, k, extra = i - 1, k - 1, 0.0
        elif abs(D[i][k] - D[i - 1][k] - _gap(want[i - 1])) < 1e-9:
            out[i - 1] = (_gap(want[i - 1]) + extra, max(0, k - 1))
            i, extra = i - 1, 0.0
        else:
            extra += _gap(heard[k - 1])
            k -= 1
    return out


def _words(t: str) -> list[tuple[str, bool]]:
    """(คำ, เป็นชื่อเฉพาะ/คำทับศัพท์ไหม) · ชิ้นที่ไม่อยู่ในพจนานุกรมติดกัน = ชื่อเดียวกัน"""
    try:
        from pythainlp.corpus import thai_words
        from pythainlp.tokenize import word_tokenize
        D, ws = thai_words(), word_tokenize(t, engine="newmm")
    except Exception:
        return [(w, False) for w in re.split(r"(\s+)", t) if w]
    out: list[list] = []
    for w in ws:
        name = bool(re.search(r"[ก-ฮ]", w)) and (w not in D or bool(re.fullmatch(r"[A-Za-z]+", w)))
        if name and out and out[-1][1] and re.search(r"[ก-ฮ]", out[-1][0]):
            out[-1][0] += w
        else:
            out.append([w, name])
    k = 1
    while k < len(out):  # "ฮา"+"วเลอร์" → ชื่อเดียว (ตัวตัดคำหั่นหน้าชื่อเป็นคำไทยสั้นๆ)
        a, b = out[k - 1], out[k]
        if b[1] and not a[1] and re.fullmatch(r"[ก-ฮะ-์]{1,4}", a[0]) and a[0] not in _FUNC:
            out[k - 1:k + 1] = [[a[0] + b[0], True]]
        else:
            k += 1
    return [(a, b) for a, b in out]


_FUNC = set("ก็ มี ให้ ได้ จะ ว่า ไป มา นี้ นั้น ที่ ใน แต่ เท่า แค่ ถ้า ทำ ผู้ ใช้ ใส่ ดู ตัว ไม่ แม้ แล้ว กับ และ หรือ ของ คือ โดย จาก ถึง เป็น อยู่ เขา เรา ผม คุณ เธอ มัน พวก ทีม ชุด หนัง เกม ชื่อ คน ปี วัน ทุก บาง อีก เลย ด้วย ตอน ช่วง ฝั่ง งาน เมือง โลก อย่าง เรื่อง ทั้ง รับ เล่น บอก เรียก พบ เจอ ใต้ บน".split())


_NUM = re.compile(r"[\d๐-๙][\d๐-๙,.:]*")


def _num(m) -> str:
    s = m.group(0).translate(str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")).replace(",", "").strip(".:")
    try:
        from pythainlp.util import num_to_thaiword
        return num_to_thaiword(int(s))
    except Exception:
        return ""


def heard_sound(words: list, V) -> tuple[str, list[int]]:
    """คำที่ถอดได้ → รหัสเสียง + แต่ละเสียงมาจากคำที่เท่าไร"""
    txt = "".join(w[0] for w in words)
    known = {**V.PRON_BUILTIN, **V._pron_load(), "dr": "ดอกเตอร์", "doctor": "ดอกเตอร์", "mr": "มิสเตอร์"}
    out, at, pos = [], [], []
    for k, w in enumerate(words):
        pos += [k] * len(w[0])
    for m in re.finditer(r"[A-Za-z][A-Za-z'\-]*|[\d๐-๙][\d๐-๙,.]*|[^A-Za-z\d๐-๙]+", txt):
        s = m.group(0)
        if re.match(r"[A-Za-z]", s):
            r = known.get(V._wkey(s)) or known.get(s.lower())
            z = sound(r) if r else _lat(s)
        else:
            z = sound(_num(re.match(r".*", s)) if re.match(r"[\d๐-๙]", s) else s)
        n = len(z)
        for q, c in enumerate(z):
            out.append(c)
            at.append(m.start() + min(len(s) - 1, int(q * len(s) / max(1, n))))
    return "".join(out), [pos[a] for a in at], at, txt


def _whole(txt: str, a: int, b: int) -> str:
    """ขยายช่วงที่ได้ยินให้เต็มคำ (ไม่ให้ขึ้นเป็นเศษพยางค์ "งเริ")"""
    out, p = "", 0
    for m in re.finditer(r"[A-Za-z']+|[^A-Za-z']+", txt):
        ws = [m.group(0)] if re.match(r"[A-Za-z]", m.group(0)) else [w for w, _ in _words(m.group(0))]
        for w in ws:
            if p + len(w) > a and p < b:
                out += w
            p += len(w)
    return re.sub(r"\s+", " ", out).strip(" .,?!")[:40]


def _open(w: str) -> bool:
    """คำอังกฤษที่ลงท้ายด้วยเสียงสระ (Mutanae, Mutanaire, Mutaner) — ไม่นับ e ที่ไม่ออกเสียง (stroke)"""
    return bool(re.search(r"(?:[aiouy]|[aeiou]{2}|[aeiou]{1,2}(?:re?|h))$", w))


def extra(text: str, heard: str) -> list[tuple[str, str, int]]:
    """ชื่ออังกฤษที่ลงท้ายด้วยตัวสะกด แต่ได้ยินเกินมาอีกพยางค์ ("มิวแทนท์ส" → Mutanae)
    ตัวเทียบเสียงมองข้าม เพราะต้นคำตรงกันหมด → [(คำในบท, ที่ได้ยิน, ตำแหน่ง)]"""
    con, out = (lambda w: re.sub(r"[aeiouy]", "", _lat(w))), []
    hs = list(re.finditer(r"[A-Za-z]{4,}", heard or ""))
    for w in dict.fromkeys(re.findall(r"(?<![A-Za-z])[A-Z][a-z]{3,}(?![A-Za-z])", re.sub(r"https?://\S+|#\S+", " ", text or ""))):
        k = w.lower()
        c = re.sub(r"(?<=[^s])[stk]+$", "", con(k))
        if _open(k) or len(c) < 2 or any(m.group(0).lower().rstrip("s") == k.rstrip("s") for m in hs):
            continue  # มีจุดไหนได้ยินเป็นคำนี้ตรงๆ = อ่านถูก
        for m in hs:
            h = m.group(0).lower()
            it = iter(con(h))
            if h[0] == k[0] and _open(h) and len(k) - 1 <= len(h) <= len(k) + 5 and all(q in it for q in c):
                out.append((w, m.group(0), m.start()))
                break
    return out


def compare(text: str, words: list, V) -> list[dict]:
    """→ คำที่น่าจะเพี้ยน [{word, heard, score, t}] · words = [(คำ, เริ่ม, จบ, มั่นใจ)]"""
    want_t = _NUM.sub(lambda m: "\ue000" + _num(m) + "\ue001", V.speakable(text))
    toks, z = [], ""
    innum = False
    for part in re.split(r"([\ue000\ue001])", want_t):
        if part in ("\ue000", "\ue001"):
            innum = part == "\ue000"
            continue
        for w, name in ([(part, False)] if innum else _words(part)):
            s = sound(w)
            if s:
                toks.append((w.strip(), name, innum, len(z), len(z) + len(s)))
                z += s
    h, wi, ci, txt = heard_sound(words, V)
    if len(z) < 4 or len(h) < 0.4 * len(z):
        return []
    d, out = diff(z, h), []
    try:
        import sayname as SN
        nums = SN.numbered()
    except Exception:
        nums = []
    for w, name, num, a, b in toks:
        n = b - a
        if num or n < (3 if name else 5) or len(re.sub(r"[^ก-ฮ]", "", w)) < 3:
            continue
        tot = sum(_gap(c) for c in z[a:b])
        sc = sum(c for c, _ in d[a:b]) / max(1e-6, tot)
        if name and n > 7:  # ชื่อยาวหลายพยางค์ เพี้ยนแค่ท้าย/กลางคำ → ดูช่วงที่แย่สุด 5 เสียง
            sc = max(sc, .85 * max(sum(c for c, _ in d[q:q + 5]) / sum(_gap(c) for c in z[q:q + 5]) for q in range(a, b - 4)))
        if sc < (NAME if name else WORD):
            continue
        k0, k1 = d[a][1], d[b - 1][1]
        got = _whole(txt, ci[k0], ci[k1] + 1)
        if nums and re.search(r"\d", txt[max(0, ci[k0] - 3):ci[k1] + 4]) and any(w.strip() in s or s in w for s in nums):
            continue  # ชื่อที่มีเลข (Ben 10) ถอดเป็นตัวเลข → ตัดสินไม่ได้ ไม่เตือน
        out.append({"word": w, "heard": got, "score": round(sc, 2), "name": name, "t": float(words[wi[k0]][1])})
    return out


def _hear(model, x, hint: str = "") -> list:
    segs, _ = model.transcribe(x, language="th", beam_size=5, condition_on_previous_text=False, word_timestamps=True, hotwords=hint or None)
    return [(w.word, round(w.start, 2), round(w.end, 2), round(w.probability, 2)) for z in segs for w in (z.words or [])]


def _still(model, x, sr: int, it: dict, V) -> dict | None:
    """ฟังซ้ำเฉพาะช่วงคำนั้น 2 รอบ (เปล่าๆ / บอกใบ้คำที่ถูก) — ยังได้ยินไม่ตรงทั้งคู่ = น่าจะเพี้ยนจริง"""
    a = max(0, int((it["t"] - 1.2) * sr))
    y = x[a:a + int((2.4 + .09 * len(it["word"])) * sr)]
    got = None
    lim = NAME if it["name"] else WORD
    for hint in ("", it["word"]):
        ws = _hear(model, y, hint)
        if not ws:
            return None
        h, _, ci, txt = heard_sound(ws, V)
        z = sound(it["word"])
        best, span = 9.0, (0, 0)
        for n in range(max(1, len(z) - 3), len(z) + 4):  # หาช่วงที่ใกล้คำนี้ที่สุดในเสียงท่อนนั้น
            for q in range(0, max(1, len(h) - n + 1)):
                c = sum(v for v, _ in diff(z, h[q:q + n])) / sum(_gap(v) for v in z)
                if c < best:
                    best, span = c, (q, min(len(h), q + n))
        said = txt[ci[span[0]]:(ci[span[1]] if span[1] < len(ci) else len(txt))]
        # ถอดเป็นตัวอังกฤษ = ได้ยินเป็นชื่อฝรั่งจริง แต่เดาเสียงจากตัวสะกดอังกฤษไม่แม่น → ต้องต่างมากถึงจะเตือน
        if best < (max(lim, 0.5) if re.search(r"[A-Za-z]{2}", said) else lim):
            return None
        if hint == "":
            got = _whole(txt, ci[span[0]], ci[max(span[0], span[1] - 1)] + 1)
    return {**it, "heard": (got or it["heard"])[:40]}


def check(files: list, texts: list[str], store: Path | None = None, cap: float = CAP, progress=None) -> dict:
    """→ {"items": [{scene, word, heard, t, why}], "heard": ฟังกี่ท่อน, "of": ทั้งหมด, "sec"}
    why: "raw" = ยังไม่มีคำอ่านไทย (เสียงพากย์เดาเองจากตัวอังกฤษ) · "ear" = ฟังแล้วไม่ตรงบท"""
    import breath as BR
    import pipeline as P
    import voice as V
    t0, items, n, sr = time.time(), [], 0, 16000
    todo = [(k, Path(f), t) for k, (f, t) in enumerate(zip(files, texts)) if f and t and Path(f).exists()]
    for k, _, t in todo:
        for w in V.raw_words(t):
            items.append({"scene": k, "word": w, "heard": "", "t": 0.0, "why": "raw"})
    model, back = None, None
    for k, f, t in todo:
        left = cap - (time.time() - t0)
        if left < 1.5:
            break
        try:
            key = hashlib.md5(f.read_bytes() + (VER + V.speakable(t)).encode()).hexdigest()[:16]
            q = store / f"ear_{key}.json" if store else None
            if q and q.exists():
                got = json.loads(q.read_text(encoding="utf-8"))
            else:
                if model is None:
                    if not P.has_gpu():  # ไม่มีการ์ดจอ: ช้าเกินไปสำหรับทุกคลิป
                        return {"items": items, "heard": 0, "of": len(todo), "sec": 0.0, "off": "ไม่มีการ์ดจอ"}
                    model = P._load_whisper("large-v3-turbo")
                x = BR._read(f, sr)
                got = []
                ws = _hear(model, x)
                txt, at = "".join(w[0] for w in ws), [w[1] for w in ws for _ in w[0]]
                for w, h, p in extra(t, txt)[:3]:
                    if back is None:
                        back = 0
                    if back >= MAX_RE or cap - (time.time() - t0) <= 1:
                        break
                    back += 1
                    a = max(0, int((at[p] - 1.2) * sr))  # ฟังซ้ำเฉพาะช่วงนั้น ยังเกินพยางค์อยู่ถึงเตือน
                    if any(q[0] == w for q in extra(w, "".join(z[0] for z in _hear(model, x[a:a + int(3.2 * sr)])))):
                        got.append({"word": V.speakable(w).strip(), "heard": h, "t": round(float(at[p]), 1), "why": "ear"})
                for it in sorted(compare(t, ws, V), key=lambda i: -i["score"])[:5]:
                    if back is None:
                        back = 0
                    if back < MAX_RE and cap - (time.time() - t0) > 1:
                        back += 1
                        if r := _still(model, x, sr, it, V):
                            got.append({"word": r["word"], "heard": r["heard"], "t": round(r["t"], 1), "why": "ear"})
                if q:
                    q.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
            items += [{**g, "scene": k} for g in got]
            n += 1
        except Exception as e:
            print("👂 ฟังตรวจท่อนนี้ไม่ได้:", k + 1, str(e)[-120:])
        if progress:
            progress(n, len(todo))
    items.sort(key=lambda i: (i["scene"], i["t"]))
    return {"items": items, "heard": n, "of": len(todo), "sec": round(time.time() - t0, 1)}


def _save(d: Path, r: dict) -> None:
    (d / "ear.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")


def fixed(d: Path, done: set) -> None:
    """คำที่พากย์แก้ให้แล้ว {(ลำดับประโยค/ช็อต, คำ)} → ไม่เตือนซ้ำ"""
    try:
        r = json.loads((Path(d) / "ear.json").read_text(encoding="utf-8"))
        r["items"] = [i for i in r.get("items") or [] if (i.get("scene", i.get("shot")), i.get("word")) not in done]
        _save(Path(d), r)
    except (OSError, ValueError):
        pass


def run(files: list, texts: list[str], cache: Path, skip: set = frozenset(), progress=None, hold: bool = False) -> None:
    """คลิปสั้น/สรุปคลิป: ฟังทุกท่อนหลังพากย์ → <งาน>/ear.json · พังตรงไหนก็ไม่ขวางการทำคลิป"""
    d = Path(cache).parent
    try:
        (d / "ear.json").unlink(missing_ok=True)
        import pipeline as P
        fs = [None if k in skip else f for k, f in enumerate(files)]
        r = check(fs, texts, Path(cache), CAP, progress)
        if not hold:
            P.free_whisper_gpu()  # คืนการ์ดจอก่อนทำภาพมีมิติ/ตัดต่อ
        _save(d, r)
        print(f"⏱ 👂 ฟังตรวจเสียงพากย์ {r['heard']}/{r['of']} ท่อน {r['sec']} วิ · น่าจะเพี้ยน {len(r['items'])} คำ"
              + "".join(f" · ฉาก {i['scene'] + 1} {i['word']}" + (f"→{i['heard']}" if i["heard"] else "") for i in r["items"][:8]))
    except Exception as e:
        print("👂 ฟังตรวจเสียงพากย์ไม่ได้ (ข้ามไป):", str(e)[-150:])


def run_long(shots: list[dict], audio: Path, d: Path, cap: float = 75.0, progress=None) -> None:
    """คลิปยาว: เสียงไฟล์เดียว → ฟังทีละ ~24 วิ ตามเวลาช็อต"""
    try:
        (d / "ear.json").unlink(missing_ok=True)
        import breath as BR
        import pipeline as P
        import voice as V
        if not P.has_gpu():
            return
        t0, items, sr = time.time(), [], 16000
        body = [(k, x) for k, x in enumerate(shots) if not x.get("head") and not x.get("live") and (x.get("text") or "").strip() and x.get("end")]
        for k, x in body:
            items += [{"shot": k, "word": w, "heard": "", "t": float(x["start"]), "why": "raw"}
                      for w in V.raw_words(x["text"])]
        G, cur = [], []
        for k, x in body:
            if cur and x["end"] - cur[0][1]["start"] > 24:
                G.append(cur)
                cur = []
            cur.append((k, x))
        G += [cur] if cur else []
        wav, model, back, n = BR._read(Path(audio), sr), P._load_whisper("large-v3-turbo"), 0, 0
        for g in G:
            if cap - (time.time() - t0) < 2:
                break
            a = max(0.0, g[0][1]["start"] - .15)
            y = wav[int(a * sr):int((g[-1][1]["end"] + .25) * sr)]
            for it in sorted(compare(" ".join(x["text"] for _, x in g), _hear(model, y), V), key=lambda i: -i["score"])[:5]:
                if back >= MAX_RE * 3 or cap - (time.time() - t0) < 1:
                    break
                back += 1
                if q := _still(model, y, sr, it, V):
                    t = a + q["t"]
                    k = next((k for k, x in g if x["start"] - .1 <= t < x["end"] + .1), g[0][0])
                    items.append({"shot": k, "word": q["word"], "heard": q["heard"], "t": round(t, 1), "why": "ear"})
            n += 1
            if progress:
                progress(n, len(G))
        items.sort(key=lambda i: i["t"])
        _save(d, {"items": items, "heard": n, "of": len(G), "sec": round(time.time() - t0, 1), "long": True})
        print(f"⏱ 👂 ฟังตรวจเสียงพากย์ {n}/{len(G)} ช่วง {time.time() - t0:.0f} วิ · น่าจะเพี้ยน {len(items)} คำ"
              + "".join(f" · {i['t']:.0f}วิ {i['word']}" + (f"→{i['heard']}" if i["heard"] else "") for i in items[:8]))
    except Exception as e:
        print("👂 ฟังตรวจเสียงพากย์ไม่ได้ (ข้ามไป):", str(e)[-150:])


def add(q: dict | None, d: Path, scenes: list[dict] | None = None, limit: int = 6, fixed: set = frozenset()) -> dict | None:
    """รวมคำที่น่าจะเพี้ยนเข้าผลตรวจคลิป 🩺 (ขึ้นก่อนเรื่องอื่น แตะเวลาเพื่อไปฟังได้)"""
    try:
        r = json.loads((Path(d) / "ear.json").read_text(encoding="utf-8"))
        its = sorted([i for i in r.get("items") or [] if i.get("shot") is None or i["shot"] not in fixed], key=lambda i: i.get("why") != "ear")[:limit]
        if not its:
            return q
        out = []
        for i in its:
            k = i.get("scene")
            at = float(i.get("t") or 0)
            if k is not None and scenes and k < len(scenes):  # ฉากที่ k เริ่มวินาทีไหนของคลิป (โหมดสรุปคลิปไม่มี t → บวกความยาวช่วงก่อนหน้า)
                at += float(scenes[k]["t"]) if scenes[k].get("t") is not None else sum(
                    max(0.0, float(c.get("end") or 0) - float(c.get("start") or 0)) for c in scenes[:k])
            w = f"ฉาก {k + 1} " if k is not None else ""
            out.append({"t": round(at, 1), "kind": "word", "msg": f"🗣 {w}คำว่า “{i['word']}” " + (
                f"น่าจะอ่านเพี้ยน (ได้ยินเป็น “{i['heard']}”)" if i.get("why") == "ear" else "ยังไม่มีคำอ่านไทย ลองฟังก่อนลงคลิป")})
        q = dict(q or {"ok": True, "issues": [], "loud": None})
        q["issues"] = sorted(out, key=lambda x: x["t"]) + list(q.get("issues") or [])
        q["ok"] = False
    except (OSError, ValueError, KeyError, IndexError):
        pass
    return q
