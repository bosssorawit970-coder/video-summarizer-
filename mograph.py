"""✨ กราฟิกโมชั่นในคลิปยาว: ป้ายชื่อ · เปิดบท · ไฮไลต์คำ · คำพูด · เทียบสองฝั่ง · รายการ · เปลี่ยนจาก→เป็น · ตัวเลขวิ่ง
วาดด้วย ASS (libass) ตอนรวมคลิปรอบเดียว → เป็นชิ้นบนไทม์ไลน์ แก้/ย้าย/ลบได้ทีละชิ้น ไม่ต้องตัดฉากใหม่
กติกา: ข้อความต้องมาจากบทจริง (ตรวจด้วยโค้ด ไม่เชื่อ AI) · ไม่ทับซับ · ไม่มีจอสั่น · เว้นห่างกัน ไม่รก"""
from __future__ import annotations

import re

import graphics as G
import pipeline as P

STYLES = {"name": "ป้ายชื่อ", "chapter": "เปิดบท", "key": "ไฮไลต์คำ", "quote": "คำพูด", "versus": "เทียบ 2 ฝั่ง",
          "list": "รายการ", "flow": "จาก → เป็น", "stat": "ตัวเลขวิ่ง"}
DUR = {"name": 4.0, "chapter": 3.4, "key": 3.0, "quote": 4.0, "versus": 4.2, "list": 5.5, "flow": 4.2, "stat": 3.6}
YEL, PNK, CYN, INK, WHT = "FFD43B", "FF4FA3", "5AD8FF", "0E0F16", "FFFFFF"
GAP = 9.0  # ห่างกันอย่างน้อย (วิ)

PROMPT = """You are the motion-graphics designer of a Thai documentary YouTube channel. Title: {title}
Numbered narration lines (start second):
{lines}

Pick at most {n} moments where a small motion graphic makes the story clearer. Skip a moment rather than decorate it.
Types and fields (Thai unless the script itself uses English):
- "name": first time an important person/character/organisation is introduced. a = the name exactly as in the script, b = who they are, copied from the script (max 34 chars) or "".
- "chapter": the story clearly turns to a new part (at most {ch}). a = title, max 24 chars, using words of the script.
- "key": the one phrase that is the point of the line. a = exact words from the line (max 24 chars).
- "quote": somebody's actual spoken words in the line. a = exact words (max 48 chars), b = speaker name or "".
- "versus": the line compares/opposes two sides. a, b = the two sides as named in the script (max 18 chars each).
- "flow": the line says someone/something changed from one state to another. a = before, b = after (words from the script, max 20 chars each).
- "list": the line lists 2-4 things. items = the things, exact words (max 22 chars each), a = short heading from the script or "".
- "stat": the line contains a striking number. a = the number exactly as in the line, b = what it counts (words from the line, max 26 chars).
Rules: text must be copied from the narration, never invented, never translated. Spread over the whole video. Mix types. Not two within 9 seconds.
Reply JSON only: {{"items": [{{"id": 3, "type": "name", "a": "...", "b": "...", "items": []}}]}}"""


def _n(t: str) -> str:
    return re.sub(r"[\s\"'“”‘’.,!?…:;()\-–—]+", "", str(t or "")).lower()


def clean(it: dict) -> dict | None:
    """ตรวจ/จำกัดค่า 1 ชิ้น (จาก AI หรือหน้าเว็บ)"""
    st = str(it.get("style") or "")
    if st not in STYLES:
        return None
    s = lambda v, m: re.sub(r"[{}\\\r\n]+", " ", str(v or "")).strip()[:m]
    x = {"style": st, "a": s(it.get("a"), 60), "b": s(it.get("b"), 44)}
    if st == "list":
        x["items"] = [v for v in (s(q, 28) for q in (it.get("items") or [])[:4]) if v]
        if len(x["items"]) < 2:
            return None
    elif not x["a"] or (st in ("versus", "flow") and not x["b"]):
        return None
    return x


def pick(lines: list[tuple], total: float, title: str = "", provider: str = "", cap: float = 45, busy=()) -> list[dict]:
    """lines = [(เริ่ม, จบ, ข้อความ, หัวข้อบท|"")] → ของบนไทม์ไลน์ [{kind: motion, …}] · busy = [(a, b)] ช่วงที่มีฉากกราฟิกเต็มจออยู่แล้ว"""
    lines = [x for x in lines if (x[2] or "").strip()]
    if not lines or total < 20:
        return []
    n, ch = max(2, min(30, round(total / 20))), max(1, min(6, round(total / 100)))
    raw: list[dict] = []
    if provider:
        try:
            with P.gemini_deadline(cap):
                d = P._parse_json(P._ask_gemini_core(PROMPT.format(
                    title=(title or "-")[:200], n=n, ch=ch,
                    lines="\n".join(f"{k + 1}. [{x[0]:.0f}s] {x[2][:220]}" for k, x in enumerate(lines))[:40000])))
            for x in d.get("items") or []:
                if isinstance(x, dict):
                    raw.append({**x, "style": str(x.get("type") or ""), "k": int(x.get("id") or 0) - 1})
        except Exception as e:
            print("✨ AI เลือกกราฟิกโมชั่นไม่ได้ (ใช้เฉพาะหัวข้อบท/คำพูดในเครื่องหมายคำพูด):", str(e)[:150])
    for k, x in enumerate(lines):  # ของที่รู้แน่จากบทเอง
        if len(x) > 3 and x[3]:
            raw.insert(0, {"style": "chapter", "a": x[3], "k": k, "sure": True})
        elif not provider or not raw:
            m = re.search(r"[“\"]([^”\"]{6,48})[”\"]", x[2])
            if m:
                raw.append({"style": "quote", "a": m.group(1), "k": k})
    script = _n(" ".join(x[2] for x in lines))
    out: list[dict] = []
    names: set[str] = set()
    nch = 0
    for r in sorted(raw, key=lambda r: (not r.get("sure"), {"chapter": 0, "name": 1, "versus": 2, "flow": 2, "list": 2, "quote": 2, "stat": 2}.get(r["style"], 3))):
        k = r["k"]
        x = clean(r)
        if not x or not 0 <= k < len(lines):
            continue
        a0, b0, text = float(lines[k][0]), float(lines[k][1]), lines[k][2]
        if not r.get("sure") and ("waitwhat" in _n(x["a"]) or (x["style"] in ("key", "chapter") and k >= len(lines) - 2)):
            continue  # ชื่อช่อง/ประโยคลาท้าย ไม่ใช่เนื้อหา
        near = _n(" ".join(q[2] for q in lines[max(0, k - 1):k + 2]))
        st = x["style"]
        if st == "chapter":
            tri = [_n(x["a"])[i:i + 3] for i in range(max(1, len(_n(x["a"])) - 2))]
            if not r.get("sure") and (len(x["a"]) > 30 or sum(t in script for t in tri) < 0.7 * len(tri)):
                continue
            if nch >= ch and not r.get("sure"):
                continue
        else:
            words = x["items"] if st == "list" else [x["a"]] + ([x["b"]] if st in ("versus", "flow") else [])
            if any(_n(w) not in near for w in words):  # คำไม่อยู่ในบทตรงนั้น = AI แต่งเอง → ทิ้ง
                continue
            if x["b"] and st not in ("versus", "flow") and _n(x["b"]) not in script:
                x["b"] = ""
            if st == "list" and x["a"] and _n(x["a"]) not in script:
                x["a"] = ""
            if st == "stat" and not re.search(r"\d", x["a"]):
                continue
            if st == "stat" and re.match(r"(ของ|ที่|และ|ใน|จาก|เป็น)", x["b"]):
                x["b"] = ""
            if st == "flow" and not re.search(r"กลายเป็น|เปลี่ยน|มาเป็น|กลับเป็น|จาก.{1,60}(เป็น|สู่)", text):
                continue  # ไม่ได้พูดถึงการเปลี่ยนแปลงจริง (เคยได้ "TheBee Zecter → ปฏิเสธเขา")
            if st == "name" and (_n(x["a"]) in names or not x["b"]):
                continue
        # เวลา: ขึ้นตอนที่พูดถึงคำนั้น (ตามตำแหน่งคำในประโยค)
        key = _n(x["items"][0] if st == "list" else x["a"])
        body = _n(text)
        pos = body.find(key)
        t = a0 + (b0 - a0) * (pos / max(1, len(body)) if pos > 0 else 0) - 0.15
        d = DUR[st]
        t = max(0.6, min(t, total - d - 0.5))
        if any(t < q[1] + 0.3 and t + d > q[0] - 0.3 and (len(q) < 3 or q[2] == st) for q in busy) or any(abs(t - o["t"]) < GAP for o in out):
            continue
        nch += st == "chapter"
        if st in ("name", "chapter"):
            names.add(_n(x["a"]))
        out.append({"kind": "motion", "t": round(t, 2), "d": d, "mg": True, **x})
        if len(out) >= n:
            break
    out.sort(key=lambda o: o["t"])
    c = 0
    for o in out:
        if o["style"] == "chapter":
            c += 1
            o["no"] = c
    return out


# ───────── วาด ─────────
def _wrap(t: str, px: float, maxw: float, most: int = 2) -> tuple[list[str], float]:
    """ย่อ/ตัดบรรทัดให้พอดีกรอบ (ตัดตรงช่องว่าง) → (บรรทัด, ขนาดตัวหนังสือ)"""
    if G.text_w(t, px) <= maxw:
        return [t], px
    sp = [m.start() for m in re.finditer(" ", t)]
    if sp and most > 1:
        c = min(sp, key=lambda p: abs(p - len(t) / 2))
        two = [t[:c].strip(), t[c:].strip()]
        w = max(G.text_w(x, px) for x in two)
        if w <= maxw * 1.35:
            return two, px * min(1, maxw / w)
    return [t], max(px * 0.45, px * maxw / G.text_w(t, px))


def draw(ass: "P.Ass", it: dict, W: int, H: int) -> None:
    u, font = min(W / 1920, H / 1080), P.thai_font()
    if H > W:
        u = W / 1080
    u *= 1.3  # ดูบนมือถือต้องอ่านออก
    t0, t1 = float(it["t"]), float(it["t"]) + float(it["d"])
    X = int(W * 0.055)

    def ev(layer, a, b, tags, text):
        if b > a:
            ass.events.append(f"Dialogue: {layer},{P._ass_time(a)},{P._ass_time(b)},Sub,,0,0,0,,{{{tags}}}{text}")

    def wipe(x0, y0, x1, y1, ms, dl=0, rtl=False):  # เผยจากซ้ายไปขวา แล้วเก็บกลับตอนจบ
        full = f"\\clip({int(x0)},{int(y0)},{int(x1)},{int(y1)})"
        zero = f"\\clip({int(x1)},{int(y0)},{int(x1)},{int(y1)})" if rtl else f"\\clip({int(x0)},{int(y0)},{int(x0)},{int(y1)})"
        return f"{zero}\\t({dl},{dl + ms},0.5,{full})"

    def box(layer, x, y, w, h, col, a="00", dl=0.0, ms=320, blur=0, r=0, rtl=False):
        ev(layer, t0 + dl, t1, f"\\an7\\pos({int(x)},{int(y)})\\bord0\\shad0\\1c{G._c(col)}\\1a&H{a}&"
           + (f"\\blur{blur}" if blur else "") + (wipe(x - 60 * u, y - 60 * u, x + w + 60 * u, y + h + 60 * u, ms, rtl=rtl) if ms else "") + "\\fad(0,260)\\p1",
           G._rect(w, h, r) + "{\\p0}")

    def txt(layer, x, y, s, px, col, an=4, dl=0.0, dx=0, extra="", shadow=True, bord=0.0):
        mv = f"\\move({int(x + dx)},{int(y)},{int(x)},{int(y)},0,380)" if dx else f"\\pos({int(x)},{int(y)})"
        ev(layer, t0 + dl, t1, f"\\an{an}{mv}\\fn{font}\\fs{int(px)}\\b1\\bord{bord:.1f}\\3c{G._c('000000')}\\shad{(2.5 * u if shadow else 0):.1f}\\4c{G._c('000000')}\\4a&H50&"
           f"\\1c{G._c(col)}\\fad(200,240){extra}", P.ass_text(s))
    def shade(cols):  # เงาพื้นหลัง [(x0, x1, ความเข้ม)] · จางหมดก่อนถึงซับด้านล่าง (ซับไม่หม่น)
        ys = [0] + [round(H * (0.66 + 0.18 * k / 12)) for k in range(13)]
        for x0, x1, op in cols:
            for q in range(13):
                al = 255 - int(255 * op * (1 if q == 0 else 1 - q / 13))
                if al < 252:
                    ev(0, t0, t1, f"\\an7\\pos({round(x0)},{ys[q]})\\bord0\\shad0\\1c{G._c('000000')}\\1a&H{al:02X}&\\fad(350,350)\\p1",
                       G._rect(round(x1) - round(x0), ys[q + 1] - ys[q]) + "{\\p0}")
    st = it["style"]
    if st == "name":  # ป้ายชื่อ: แท่งชมพูงอก → แผ่นเข้มกวาดออก → ชื่อเหลือง + คำอธิบายขาว
        ls, px = _wrap(it["a"], 100 * u, W * 0.6, 1)
        sub = it.get("b") or ""
        sp = min(56 * u, 56 * u * W * 0.6 / max(1, G.text_w(sub, 56 * u))) if sub else 56 * u
        w = max(G.text_w(ls[0], px), G.text_w(sub, sp) if sub else 0) + 74 * u
        h = (204 if sub else 132) * u
        y = H * 0.70 - h
        box(1, X, y, w + 14 * u, h, INK, "2C", 0.08, 380)
        box(2, X, y, 14 * u, h, PNK, "00", 0, 220)
        box(2, X, y + h - 6 * u, w + 14 * u, 6 * u, YEL, "00", 0.25, 520)
        txt(3, X + 44 * u, y + (70 if sub else 63) * u, ls[0], px, YEL, dl=0.22, dx=-46 * u)
        if sub:
            txt(3, X + 44 * u, y + 150 * u, sub, sp, WHT, dl=0.36, dx=-46 * u)
    elif st == "chapter":  # เปิดบท: เงาไล่จากซ้าย + เลขบท + ชื่อบทตัวใหญ่ + เส้นเหลืองลาก
        shade([(W * 0.8 * k / 40, W * 0.8 * (k + 1) / 40, 0.80 * (1 - (k / 40) ** 1.4)) for k in range(40)])
        ls, px = _wrap(it["a"], 128 * u, W * 0.58)
        y = H * 0.42 - (len(ls) - 1) * px * 0.5
        if it.get("no"):
            txt(3, X, y - px * 0.95, f"{int(it['no']):02d}", 70 * u, YEL, dl=0.1, dx=-30 * u)
            box(3, X + 104 * u, y - px * 0.95 - 3 * u, 150 * u, 6 * u, PNK, "00", 0.2, 400)
        for k, s in enumerate(ls):
            ev(4, t0 + 0.18 + 0.12 * k, t1, f"\\an4\\pos({X},{int(y + k * px)})\\fn{font}\\fs{int(px)}\\b1\\bord0\\shad{3 * u:.1f}\\4a&H50&\\1c{G._c(WHT)}"
               + wipe(X - 10, y + k * px - px * .7, X + G.text_w(s, px) + 40 * u, y + k * px + px * .7, 480) + "\\fad(0,280)", P.ass_text(s))
        box(3, X, y + (len(ls) - 1) * px + px * 0.68, min(W * 0.62, max(G.text_w(s, px) for s in ls)), 12 * u, YEL, "00", 0.45, 600)
    elif st == "key":  # ไฮไลต์: แถบเหลืองปาดเป็นรอยปากกา แล้วคำสีดำโผล่
        ls, px = _wrap(it["a"], 92 * u, W * 0.62)
        for k, s in enumerate(ls):
            w, y = G.text_w(s, px) + 60 * u, H * 0.66 - (len(ls) - 1 - k) * px * 1.12
            ev(2, t0 + 0.12 * k, t1, f"\\an7\\pos({X},{int(y - px * .52)})\\bord0\\shad{5 * u:.1f}\\4c{G._c('000000')}\\4a&H70&\\1c{G._c(YEL)}"
               + wipe(X - 20, y - px, X + w + 30 * u, y + px, 340) + "\\fad(0,240)\\p1",
               f"m {int(12 * u)} 0 l {int(w)} {int(5 * u)} {int(w - 14 * u)} {int(px * 1.04)} 0 {int(px * 1.0)}{{\\p0}}")
            ev(3, t0 + 0.16 + 0.12 * k, t1, f"\\an4\\pos({int(X + 30 * u)},{int(y)})\\fn{font}\\fs{int(px)}\\b1\\bord0\\shad0\\1c{G._c('14151C')}"
               + wipe(X, y - px, X + w, y + px, 320) + "\\fad(0,220)", P.ass_text(s))
    elif st == "quote":  # คำพูด: พื้นมืดนุ่ม + เครื่องหมายคำพูดเหลืองเด้ง + ขึ้นทีละบรรทัด
        shade([(0, W, 0.53)])
        ls, px = _wrap(it["a"], 112 * u, W * 0.72)
        y = H * 0.45 - (len(ls) - 1) * px * 0.55
        ev(3, t0, t1, f"\\an5\\pos({W // 2},{int(y - px * 0.55)})\\fn{font}\\fs{int(300 * u)}\\b1\\bord0\\shad0\\1c{G._c(YEL)}\\fscx30\\fscy30"
           "\\t(0,220,0.5,\\fscx112\\fscy112)\\t(220,340,\\fscx100\\fscy100)\\fad(80,240)", "“")
        for k, s in enumerate(ls):
            txt(4, W / 2, y + px * 0.35 + k * px * 1.12, s, px, WHT, an=5, dl=0.2 + 0.16 * k, extra="\\fscx94\\fscy94\\t(0,320,0.5,\\fscx100\\fscy100)")
        if it.get("b"):
            txt(4, W / 2, y + px * 0.55 + len(ls) * px * 1.12, "— " + it["b"], 50 * u, YEL, an=5, dl=0.55)
    elif st in ("versus", "flow"):  # สองป้ายเลื่อนเข้าหากัน + VS / ลูกศรลาก
        w, h, y = W * 0.33, 150 * u, H * 0.54
        g = 78 * u if st == "versus" else 110 * u
        xl, xr = W / 2 - g - w, W / 2 + g
        cols = (PNK, CYN) if st == "versus" else ("3A3D4E", YEL)
        for k, (x, s, c) in enumerate(((xl, it["a"], cols[0]), (xr, it["b"], cols[1]))):
            dl = 0.0 if st == "versus" else 0.75 * k
            dx = (-1 if k == 0 else 1) * 160 * u if st == "versus" else -50 * u
            ev(1, t0 + dl, t1, f"\\an7\\move({int(x + dx)},{int(y)},{int(x)},{int(y)},0,360)\\bord0\\shad{6 * u:.1f}\\4a&H70&\\4c{G._c('000000')}\\1c{G._c(INK)}\\1a&H14&\\fad(160,240)\\p1", G._rect(w, h, 22 * u) + "{\\p0}")
            ev(2, t0 + dl, t1, f"\\an7\\move({int(x + dx)},{int(y + h - 14 * u)},{int(x)},{int(y + h - 14 * u)},0,360)\\bord0\\shad0\\1c{G._c(c)}\\fad(160,240)\\p1", G._rect(w, 14 * u, 7 * u) + "{\\p0}")
            ls, px = _wrap(s, 70 * u, w - 50 * u)
            for q, l in enumerate(ls):
                txt(3, x + w / 2, y + h / 2 - 5 * u + (q - (len(ls) - 1) / 2) * px, l, px, WHT if k == 0 or st == "versus" else YEL, an=5, dl=dl + 0.08, dx=dx)
        cx, cy = W / 2, y + h / 2
        if st == "versus":
            r = 62 * u
            ev(4, t0 + 0.32, t1, f"\\an5\\pos({int(cx)},{int(cy)})\\bord{6 * u:.1f}\\3c{G._c(WHT)}\\shad0\\1c{G._c(INK)}\\fscx20\\fscy20\\t(0,200,0.5,\\fscx115\\fscy115)\\t(200,300,\\fscx100\\fscy100)\\fad(60,220)\\p1", G._rect(2 * r, 2 * r, r) + "{\\p0}")
            txt(5, cx, cy, "VS", 66 * u, YEL, an=5, dl=0.4, shadow=False)
        else:
            L, k2 = 150 * u, 12 * u
            x = cx - L / 2
            ev(4, t0 + 0.4, t1, f"\\an7\\pos({int(x)},{int(cy - 34 * u)})\\bord0\\shad{3 * u:.1f}\\4a&H60&\\1c{G._c(YEL)}" + wipe(x, cy - 60 * u, x + L, cy + 60 * u, 420) + "\\fad(0,220)\\p1",
               f"m 0 {int(34 * u - k2 / 2)} l {int(L - 46 * u)} {int(34 * u - k2 / 2)} {int(L - 46 * u)} 0 {int(L)} {int(34 * u)} {int(L - 46 * u)} {int(68 * u)} {int(L - 46 * u)} {int(34 * u + k2 / 2)} 0 {int(34 * u + k2 / 2)}{{\\p0}}")
    elif st == "list":  # รายการ: แผงขวา ติ๊กถูกทีละข้อ
        items, px = it["items"], 58 * u
        hd = it.get("a") or ""
        w = min(W * 0.46, max([G.text_w(s, px) + 150 * u for s in items] + [G.text_w(hd, 50 * u) + 90 * u, 420 * u]))
        h = (len(items) * 88 + (92 if hd else 0) + 50) * u
        x, y = W - W * 0.055 - w, max(H * 0.06, H * 0.50 - h / 2)
        box(1, x, y, w, h, INK, "26", 0, 380, r=26 * u, rtl=True)
        box(2, x, y, w, 10 * u, PNK, "00", 0.2, 500)
        yy = y + 40 * u
        if hd:
            txt(3, x + 45 * u, yy + 36 * u, hd, 50 * u, YEL, dl=0.25)
            yy += 92 * u
        step = min(0.9, max(0.3, (t1 - t0 - 2.0) / len(items)))
        for k, s in enumerate(items):
            dl, cy = 0.35 + step * k, yy + 44 * u + k * 88 * u
            ev(3, t0 + dl, t1, f"\\an5\\pos({int(x + 66 * u)},{int(cy)})\\bord0\\shad0\\1c{G._c((YEL, CYN, PNK, '7CF29A')[k % 4])}\\fscx10\\fscy10\\t(0,180,0.5,\\fscx118\\fscy118)\\t(180,280,\\fscx100\\fscy100)\\fad(40,220)\\p1", G._rect(46 * u, 46 * u, 23 * u) + "{\\p0}")
            ev(4, t0 + dl + 0.08, t1, f"\\an5\\pos({int(x + 66 * u)},{int(cy)})\\bord0\\shad0\\1c{G._c(INK)}\\fad(100,220)\\p1",
               f"m 0 {int(13 * u)} l {int(5 * u)} {int(8 * u)} {int(11 * u)} {int(14 * u)} {int(23 * u)} 0 {int(28 * u)} {int(5 * u)} {int(11 * u)} {int(23 * u)}{{\\p0}}")
            txt(3, x + 108 * u, cy, s, px * min(1, (w - 140 * u) / G.text_w(s, px)), WHT, dl=dl + 0.05, dx=36 * u)
    elif st == "stat":  # ตัวเลขวิ่งขึ้น แล้วเด้งหยุด
        m = re.search(r"\d[\d,]*(?:\.\d+)?", it["a"])
        big, y = 230 * u, H * 0.52
        full = it["a"]
        if m and not re.search(r"(ค\.ศ|พ\.ศ|ปี)", full + (it.get("b") or "")):
            num, dec = float(m.group().replace(",", "")), len(m.group().partition(".")[2])
            for k in range(12):
                v = num * (1 - (1 - k / 12) ** 3)
                s = f"{v:,.{dec}f}" if "," in m.group() else f"{v:.{dec}f}"
                ev(3, t0 + k * 0.06, t0 + (k + 1) * 0.06, f"\\an4\\pos({X},{int(y)})\\fn{font}\\fs{int(big)}\\b1\\bord{7 * u:.1f}\\3c{G._c('000000')}\\shad{4 * u:.1f}\\1c{G._c(YEL)}", P.ass_text(full[:m.start()] + s + full[m.end():]))
        ls, px = _wrap(full, big, W * 0.55, 1)
        ev(3, t0 + 0.72, t1, f"\\an4\\pos({X},{int(y)})\\fn{font}\\fs{int(px)}\\b1\\bord{7 * u:.1f}\\3c{G._c('000000')}\\shad{4 * u:.1f}\\1c{G._c(YEL)}\\fscx108\\fscy108\\t(0,180,\\fscx100\\fscy100)\\fad(0,240)", P.ass_text(ls[0]))
        if it.get("b"):
            txt(3, X + 6 * u, y + big * 0.56, it["b"], 60 * u, WHT, dl=0.45, dx=-40 * u, bord=4 * u)
