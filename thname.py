"""🔤 กัน AI เขียนชื่อเฉพาะผิด + ลอกประโยคตัวอย่างในคำสั่งมาใส่

ที่มา (31 ธ.ค.): Gemini ล่ม AI ตัวเล็กในคอมเขียนแทน → ป้าย/ชื่อคลิป "เดปทูดี้" (Deadpool) · ปก "เลือดเป็นสีฟ้า?!" (ลอกตัวอย่าง)
  right(ข้อความ, บท)   ชื่อที่สะกดมั่ว → ชื่อแบบที่บอสเขียนในบท
  related(ข้อความ, บท) ข้อความพูดถึงเรื่องเดียวกับบทไหม
  glossary(คำสั่ง)      รายชื่อเฉพาะต่อท้ายคำสั่งของ AI ในคอม
⏱ ใช้พจนานุกรมในเครื่องล้วน (< 0.1 วิ) ไม่ถาม AI เพิ่ม"""
from __future__ import annotations

import re

FAR = .60  # เสียงห่างเกินนี้ = คำอื่น ไม่ใช่ชื่อที่สะกดผิด


def _known() -> dict:
    import voice as V
    return {**V.PRON_BUILTIN, **V._pron_load()}


def names(script: str) -> list[dict]:
    """ชื่ออังกฤษในบท เรียงตามจำนวนครั้ง → [{"w": แบบที่บอสเขียน, "th": คำอ่านไทยที่รู้}]"""
    import sayname as SN
    import voice as V
    kn, n = _known(), {}
    for m in SN.PHRASE.finditer(re.sub(r"https?://\S+|#\S+", " ", script or "")):
        w = m.group(0).strip(" .-'’")
        if len(re.sub(r"[^A-Za-z]", "", w)) >= 3 and w.lower() not in SN.PLAIN:
            n[w] = n.get(w, 0) + 1
    return [{"w": w, "th": re.sub(r"\s", "", V.speakable(w, kn, legacy=True).replace(V.PAD, ""))} for w in sorted(n, key=lambda w: -n[w])]


def _in(text: str, x: dict) -> bool:
    t = re.sub(r"\s", "", text or "").lower()
    return re.sub(r"\s", "", x["w"]).lower() in t or bool(x["th"]) and x["th"].lower() in t


def _odd(text: str) -> list[str]:
    """คำที่ไม่มีในพจนานุกรม (ชิ้นติดกันรวมเป็นคำเดียว)"""
    import earcheck as EC
    out, cur = [], ""
    for w, nm in EC._words(text) + [(" ", False)]:
        if nm and re.search(r"[ก-ฮ]", w):
            cur += w
        else:
            if len(cur) >= 5:
                out.append(cur)
            cur = ""
    return out


def right(text: str, script: str, others: str = "") -> str:
    """others = ข้อความอื่นที่ขึ้นคู่กัน (อีกฝั่งของป้าย VS) ชื่อที่อยู่ตรงนั้นแล้วไม่เอามาซ้ำ"""
    try:
        import earcheck as EC
        import sayname as SN
        said = re.sub(r"#\S+|https?://\S+|📷.*", " ", text or "")  # มีชื่อแค่ในแฮชแท็ก/เครดิต = ยังไม่ได้พูดถึงชื่อนั้นในประโยค
        ns = [x for x in names(script) if not _in(said, x) and not _in(others, x)]
        if not text or not ns:
            return text
        ok = re.sub(r"\s", "", script + " " + " ".join(_known().values()))
        for w in dict.fromkeys(_odd(said)):
            if w in ok:
                continue
            z, best = EC.sound(w), []
            for x in ns:
                e = SN.lat(x["w"])
                if z and e and z[0] == e[0] and .5 <= len(z) / len(e) <= 2:
                    best.append(((SN.dist(e, z) + SN.dist(z, e)) / 2, x["w"]))
            if best and min(best)[0] <= FAR:
                nw = min(best)[1]
                print(f"🔤 AI สะกดชื่อผิด: {w} → {nw}")
                text = re.sub(r" {2,}", " ", re.sub(re.escape(w) + r"(?=[\s:,.!?)\]]|$)", nw, re.sub(r"(?<=[^\s(\[])" + re.escape(w), " " + w, text)).replace(w, nw + " ")).strip()
        return text
    except Exception as e:
        print("🔤 ตรวจชื่อไม่ได้ (ใช้แบบเดิม):", str(e)[-100:])
        return text


def tag(t: str, known: list[str]) -> str:
    """แท็กอังกฤษที่สะกดเพี้ยน 1-2 ตัว (#TheNewMutians → #TheNewMutants) · คำที่ต่างกันแค่เติม s/คำท้าย ไม่แตะ"""
    import difflib
    k = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    a = k(t)
    if len(a) < 6 or re.search(r"[ก-๙]", t):
        return t
    for w in known:
        b = k(w)
        if a == b or a.startswith(b) or b.startswith(a) or a.endswith(b) or b.endswith(a):
            return t
    hit = [(r, w) for w in known if len(k(w)) >= 6 and a[0] == k(w)[0] and (r := difflib.SequenceMatcher(None, a, k(w)).ratio()) >= .87]
    return (("#" if t.startswith("#") else "") + (re.sub(r"[^A-Za-z0-9]", "", max(hit)[1]) if " " not in t else max(hit)[1])) if hit else t


def post(p: dict, script: str, summary: str = "") -> dict:
    """แคปชัน/ชื่อ/คำอธิบาย/แท็ก YouTube"""
    known = [x["w"] for x in names(script)] + re.findall(r"#([A-Za-z0-9]{6,})", summary or "")
    y = p.get("youtube") or {}
    p["caption"] = right(p.get("caption") or "", script)
    for k in ("title", "description"):
        if y.get(k):
            y[k] = re.sub(r"#[A-Za-z0-9]+", lambda m: tag(m.group(0), known), right(y[k], script))
    for d, k in ((p, "hashtags"), (y, "tags")):
        if d.get(k):
            d[k] = list({t.lower(): t for t in reversed([tag(t, known) for t in d[k]])}.values())[::-1]
    return p


def related(text: str, script: str, every: bool = False) -> bool:
    """มีคำสำคัญร่วมกับบทอย่างน้อย 1 คำ (every = ทุกคำ)"""
    try:
        import earcheck as EC
        from pythainlp.corpus import thai_stopwords
        stop, body = thai_stopwords(), re.sub(r"\s", "", script or "").lower()
        ws = [w.lower() for w, _ in EC._words(text or "") if len(re.sub(r"[^ก-ฮA-Za-z0-9]", "", w)) >= 2]
        ws = [w for w in ws if w not in stop and w not in EC._FUNC]
        return not ws or (all if every else any)(w.strip() in body for w in ws)
    except Exception:
        return True


def copied(text: str, prompt: str, script: str) -> bool:
    """ลอกประโยคตัวอย่างในคำสั่งมาทั้งดุ้น (และบทไม่ได้พูดเรื่องนั้น)"""
    k = lambda s: re.sub(r"[^ก-๎A-Za-z0-9]", "", s or "").lower()
    ex = {k(m) for m in re.findall(r'"([^"{}\n]{4,60})"', prompt)}
    return bool(k(text)) and k(text) in ex and not related(text, script, True)


def plan(p: dict, script: str = "") -> int:
    """ชื่อคลิป สรุป หัวข้อบนจอ ป้ายกราฟิก · ทำครั้งเดียวก่อนตัดต่อรอบแรก (ข้อความที่บอสแก้เองทีหลังไม่แตะ)"""
    if p.get("_named"):
        return 0
    p["_named"] = True
    sc = p.get("scenes") or []
    script = "\n".join([script] + [str(s.get("narration") or "") for s in sc])
    if not names(script):
        return 0
    n = 0

    def fix(d, k, others=""):
        nonlocal n
        if isinstance(d.get(k), str) and d[k]:
            t = right(d[k], script, others)
            if t != d[k]:
                d[k] = t
                n += 1
    for k in ("title", "summary"):
        fix(p, k)
    for s in sc:
        for k in ("headline", "badge", "quote"):
            fix(s, k)
        g = s.get("graphic")
        if isinstance(g, dict):
            for a, b in (("left", "right"), ("right", "left"), ("text", ""), ("label", "")):
                fix(g, a, str(g.get(b) or ""))
            for a, b in (("left", "right"), ("right", "left")):  # อีกฝั่งเป็นชื่ออังกฤษแล้ว → เขียนแบบเดียวกันทั้งคู่
                if re.search(r"[A-Za-z]{3}", str(g.get(b) or "")) and (w := next((x["w"] for x in names(script) if re.sub(r"\s", "", str(g.get(a) or "")) == x["th"]), "")):
                    g[a] = w[:16]
            its = g.get("items")
            for q, it in enumerate(its if isinstance(its, list) else []):
                if isinstance(it, dict):
                    fix(it, "label")
                    fix(it, "text")
                elif isinstance(it, str) and (t := right(it, script, " ".join(map(str, its[:q] + its[q + 1:])))) != it:
                    its[q] = t
                    n += 1
    return n


def glossary(prompt: str) -> str:
    """AI ในคอม (รุ่นเล็ก) ชอบถอดชื่ออังกฤษเป็นไทยมั่ว → บอกตัวสะกดที่ถูกไปในคำสั่ง"""
    try:
        if not re.search(r"[ก-๙]", prompt) or '"image"' in prompt and '"headline"' not in prompt:
            return ""
        kn, out = _known(), []
        for x in names("\n".join(l for l in prompt.splitlines() if re.search(r"[ก-๙]", l) and "{" not in l)):
            if any(w.lower() in kn for w in re.findall(r"[A-Za-z]+", x["w"])) and re.fullmatch(r"[ก-๎]{3,40}", x["th"]):
                out.append(f'{x["w"]} = {x["th"]}')
        return ("\n\nชื่อเฉพาะในเรื่องนี้ เขียนตามนี้เท่านั้น ห้ามสะกดเอง: " + ", ".join(out[:12])) if out else ""
    except Exception:
        return ""
