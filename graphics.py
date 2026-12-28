"""
โมชันกราฟิกเล็กๆ ช่วยให้คนดูเข้าใจ (โหมดข้อความ → คลิป) วาดด้วย libass (.ass) ทับบนภาพ
  stat     ตัวเลขสำคัญ นับขึ้น + หน่วย + คำอธิบาย          {"type":"stat","value":"1","unit":"มม./ปี","label":"ฝนเฉลี่ยต่อปี"}
  compare  แท่งเปรียบเทียบ ค่อยๆ ยืดออก                    {"type":"compare","unit":"มม.","items":[{"label":"อาตากามา","value":1},…]}
  list     หัวข้อย่อยทีละข้อ                               {"type":"list","items":["ไม่มีฝน","ไม่มีพืช"]}
  keyword  คำสำคัญในกล่องสีเด้งขึ้น                         {"type":"keyword","text":"แห้งแล้งที่สุดในโลก"}
พร้อมเสียงเอฟเฟกต์เบาๆ (วูบ/ป๊อป/ติ๊ก/ติ๊ง) ที่สร้างด้วย ffmpeg — ปิดได้ในหน้าตรวจบท
"""
from __future__ import annotations

import re

import pipeline as P

TYPES = {"stat": "ตัวเลขเด่น", "compare": "แท่งเปรียบเทียบ", "list": "หัวข้อย่อย", "keyword": "คำสำคัญ",
         "score": "ป้ายสกอร์"}
ACCENTS = ["FFD43B", "5AD8FF", "FF6FB5", "7CF29A"]
CARD, WHITE, DARK = "12162C", "FFFFFF", "14121F"
CARD2 = "22103A"                                     # การ์ดไล่สีกรมท่า → ม่วง
EDGE = ["FFD43B", "FF4FA3", "5AD8FF"]               # ขอบการ์ดไล่สีเรือง เหลือง → ชมพู → ฟ้า
TAG = ["FF4FA3", "FFB03B"]                           # ป้ายหัวการ์ด ชมพู → ส้ม
MUTED, TRACK = "C9D1E0", "2A3247"  # ตัวหนังสือรอง · รางแท่งกราฟ
LIGHT = {"FFD43B": "FFF1A6", "5AD8FF": "B8F0FF", "FF6FB5": "FFC2E0", "7CF29A": "CFFFD9"}

# ───────── 🎨 สไตล์กราฟิก (บอสเลือกได้ต่อคลิป) ─────────
STYLES = {"neon": "🌈 นีออนเกมมิ่ง", "classic": "🌙 การ์ดเข้มแบบเดิม", "white_gold": "🤍 ขาวล้วน + ทอง (หรู)",
          "ivory": "📰 งาช้าง + ดำ (นิตยสาร)", "glass": "🪟 กระจกขาวฝ้า"}
_BASE = dict(ACCENTS=ACCENTS, CARD=CARD, CARD2=CARD2, WHITE=WHITE, DARK=DARK, MUTED=MUTED, TRACK=TRACK,
             EDGE=EDGE, TAG=TAG, LIGHT=LIGHT)
THEMES = {
    "neon": {},
    "white_gold": dict(ACCENTS=["B08D3C", "6B6B6B", "C9A24A", "8C7A5B"], CARD="FFFFFF", CARD2="FBF8F1", WHITE="141414",
                       DARK="FFFFFF", MUTED="6E6E6E", EDGE=None, TAG=None, LIGHT={}, _label="B08D3C", _line="C9A24A",
                       _track=("ECECEC", 0), _num=["141414"], _glow=False, _radius=28, _vs=("C9A24A", "B08D3C", "1A1A1A", "000000"),
                       _vstext="B08D3C", _kw=("FFFFFF", "C9A24A", "141414", 0), _shadow=0x78, _light=True),
    "ivory": dict(ACCENTS=["C0392B", "141414", "C0392B", "141414"], CARD="F7F3EC", CARD2="F4EFE6", WHITE="141414",
                  DARK="F7F3EC", MUTED="5A5A5A", EDGE=None, TAG=None, LIGHT={}, _label="141414", _line="141414",
                  _track=("E6E0D4", 0), _num=["141414"], _glow=False, _radius=6, _topbar="141414",
                  _bars="141414", _vs=("141414", "141414", "C0392B", "C0392B"), _vstext="141414",
                  _kw=("F7F3EC", "141414", "141414", 2), _shadow=0x70, _light=True),
    "glass": dict(ACCENTS=["F3D27A", "FFFFFF", "F3D27A", "FFFFFF"], CARD="FFFFFF", CARD2="F4F6FA", WHITE="FFFFFF",
                  DARK="141414", MUTED="F2F2F2", EDGE=["FFFFFF"], TAG=None, LIGHT={}, _label="FFFFFF", _line="F3D27A",
                  _track=("FFFFFF", 0xB0), _num=["FFFFFF"], _glow=False, _radius=36, _cardalpha=0xC4, _edgealpha=0x70,
                  _vs=("FFFFFF", "F3D27A", "FFFFFF", "F3D27A"), _vstext="FFFFFF", _kw=("FFFFFF", "F3D27A", "141414", 0),
                  _shadow=0x88, _textshadow=True, _blur=True, _kwalpha=0x28),
}
T: dict = {}
_THEME_LOCK = __import__("threading").RLock()


def _t(key, default=None):
    return T.get(key, default)


def text_w(text: str, px: float) -> float:
    """กว้างของข้อความ (พิกเซล) ไว้วาดกล่องมุมมนพอดีตัวหนังสือ — วัดจากฟอนต์จริงถ้ามี ไม่งั้นประมาณ"""
    try:
        from PIL import ImageFont
        f = None
        for c in (P.FONT_DIR / "Kanit-Bold.ttf", P.FONT_DIR / "Kanit-SemiBold.ttf"):
            if c.exists():
                f = str(c)
                break
        f = f or P.thai_font_file(True)
        if f:
            import re as _re
            base = _re.sub("[\u0E31\u0E34-\u0E3A\u0E47-\u0E4E]", "", text)  # สระบน/ล่าง วรรณยุกต์ ไม่กินที่
            ft = ImageFont.truetype(f, 100)
            asc, desc = ft.getmetrics()  # libass ย่อฟอนต์ให้ (ascent+descent) = ขนาด \\fs
            return ft.getlength(base) * px / (asc + desc) * 1.03
    except Exception:
        pass
    return len(text) * px * 0.52

GRAPHIC_RULES = """- "graphic": an optional small motion graphic that helps viewers UNDERSTAND this scene, or null.
  Use it only when the narration has a number, a comparison, a list of points, or one key idea — roughly 1 in 3 scenes, never two "keyword" in a row.
  All text in THAI, short. Numbers must be copied exactly from the narration — never invent or estimate numbers.
  {"type":"stat","value":"1","unit":"มม./ปี","label":"ฝนเฉลี่ยต่อปี"}   (one key number from the narration)
  {"type":"compare","unit":"มม.","items":[{"label":"อาตากามา","value":1},{"label":"กรุงเทพฯ","value":1500}]}   (2-4 numbers stated in the narration)
  {"type":"list","items":["ไม่มีฝน","ไม่มีพืช","คล้ายดาวอังคาร"]}   (2-4 points, 2-5 words each)
  {"type":"keyword","text":"แห้งแล้งที่สุดในโลก"}   (one key phrase, 2-6 words)
  {"type":"score","left":"บาร์ซ่า","right":"ลิเวอร์พูล","a":3,"b":0}   (a match/vote result stated in the narration, short side names)
  {"type":"vs","left":"ฮัลค์","right":"ดูมส์เดย์"}   (two characters/teams/things pitted against each other: "A ปะทะ B", "ใครจะชนะ")
  {"type":"timeline","items":[{"when":"1962","text":"ฮัลค์เปิดตัว"},{"when":"1992","text":"ดูมส์เดย์เปิดตัว"}]}   (2-4 dated/ordered events from the narration, years copied exactly)
  {"type":"percent","value":"70","label":"ของโลกปกคลุมด้วยน้ำ"}   (ONE percentage stated in the narration, 0-100)
  {"type":"verdict","ok":false,"text":"ไม่จริง!"}   (the narration settles a myth/claim: ok=true for true/correct, ok=false for false/myth; text 1-3 words)
  {"type":"rank","items":["ฮัลค์","ธอร์","ซูเปอร์แมน"]}   (a top-3/ranking stated in the narration, #1 first, 2-3 short names)"""


def _num(v) -> float | None:
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _digits(text: str) -> set[str]:
    return {re.sub(r"[,\s]", "", m) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")}


def clean(g, narration: str = "", strict: bool = True) -> dict | None:
    """ตรวจ/ทำความสะอาดกราฟิกที่ AI ให้มา — strict: ตัวเลขต้องมีอยู่จริงในบท (กัน AI แต่งตัวเลข)
    strict=False: ผู้ใช้แก้เองในหน้าเว็บ เชื่อตามที่พิมพ์"""
    if not isinstance(g, dict):
        return None
    t = str(g.get("type") or "").lower()
    nums = _digits(narration)
    txt = lambda v, n=24: P.cut_words(P.clean_text(str(v or "")), n)  # noqa: E731
    if t == "stat":
        value = str(g.get("value") or "").strip()
        if not value or (strict and _num(value) is not None and re.sub(r"[,\s]", "", value) not in nums):
            return None
        return {"type": "stat", "value": value[:16], "unit": txt(g.get("unit"), 14), "label": txt(g.get("label"), 30)}
    if t == "compare":
        items = []
        for it in (g.get("items") or [])[:4]:
            v = _num((it or {}).get("value")) if isinstance(it, dict) else None
            if v is None or v < 0:
                continue
            if strict and re.sub(r"\.0$", "", f"{v:g}") not in {re.sub(r"\.0$", "", n) for n in nums}:
                continue  # ตัวเลขไม่มีในบท = AI แต่งเอง → ไม่ใช้
            items.append({"label": txt(it.get("label"), 18), "value": v})
        return {"type": "compare", "unit": txt(g.get("unit"), 10), "items": items} if len(items) >= 2 else None
    if t == "list":
        items = [txt(x, 28) for x in (g.get("items") or [])[:4] if txt(x)]
        return {"type": "list", "items": items} if len(items) >= 2 else None
    if t == "keyword":
        text = txt(g.get("text"), 30)
        return {"type": "keyword", "text": text} if text else None
    if t == "score":
        a, b = _num(g.get("a")), _num(g.get("b"))
        left, right = txt(g.get("left"), 14), txt(g.get("right"), 14)
        if a is None or b is None or not left or not right or a < 0 or b < 0:
            return None
        if strict and not ({f"{a:g}", f"{b:g}"} <= nums | {"0"}):
            return None  # สกอร์ไม่มีในบท = AI แต่งเอง
        return {"type": "score", "left": left, "right": right, "a": int(a), "b": int(b)}
    if t == "vs":
        left, right = txt(g.get("left"), 16), txt(g.get("right"), 16)
        return {"type": "vs", "left": left, "right": right} if left and right else None
    if t == "timeline":
        items = []
        for it in (g.get("items") or [])[:4]:
            if not isinstance(it, dict):
                continue
            when, what = txt(it.get("when"), 12), txt(it.get("text"), 22)
            if not when or not what:
                continue
            if strict and re.search(r"\d", when) and not (_digits(when) <= nums):
                continue  # ปี/เวลาที่ไม่มีในบท = AI แต่งเอง
            items.append({"when": when, "text": what})
        return {"type": "timeline", "items": items} if len(items) >= 2 else None
    if t == "percent":
        v = _num(str(g.get("value") or "").replace("%", ""))
        if v is None or not 0 <= v <= 100:
            return None
        if strict and re.sub(r"\.0$", "", f"{v:g}") not in {re.sub(r"\.0$", "", n) for n in nums}:
            return None
        return {"type": "percent", "value": f"{v:g}", "label": txt(g.get("label"), 30)}
    if t == "verdict":
        ok = g.get("ok")
        ok = ok if isinstance(ok, bool) else str(ok).lower() in ("true", "1", "yes", "จริง")
        text = txt(g.get("text"), 14) or ("จริง!" if ok else "ไม่จริง!")
        return {"type": "verdict", "ok": ok, "text": text}
    if t == "rank":
        items = [txt(x, 16) for x in (g.get("items") or [])[:3] if txt(x)]
        return {"type": "rank", "items": items} if len(items) >= 2 else None
    return None


_SKIP = set("เพียง มี ประมาณ กว่า ถึง ราว เกือบ แค่ ได้ ถึง ทั้งหมด เป็น คือ ที่ ของ และ ใน กับ".split())


NO_UNIT = {"ของ", "ที่", "และ", "ใน", "ซึ่ง", "แต่", "จาก", "เมื่อ", "ก็", "แล้ว", "เขา", "เธอ", "เกิด", "มี", "เป็น", "คือ", "โดย", "หรือ",
           "จน", "จะ", "ได้", "ไป", "มา", "ว่า", "ตอนนี้", "หลัง", "ก่อน", "นี้", "นั้น", "กับ", "ถึง", "อยู่", "ยัง", "ไม่", "ให้", "เลย"}  # คำต่อท้ายตัวเลขที่ไม่ใช่หน่วย


def guess(narration: str) -> dict | None:
    """ไม่มี AI: ถ้าบทมีตัวเลขเด่น ทำกราฟิกตัวเลขให้ (ตัวเลข + หน่วยที่ตามมา + คำนำหน้า)"""
    text = narration or ""
    try:
        from pythainlp.tokenize import word_tokenize
        toks = [t for t in word_tokenize(text, engine="newmm", keep_whitespace=False) if t.strip()]
    except Exception:
        toks = re.findall(r"\d[\d,]*(?:\.\d+)?|[^\s\d]+", text)
    # รวมตัวเลขที่ถูกตัดแยก เช่น "12" "," "000"
    merged: list[str] = []
    for t in toks:
        if merged and re.fullmatch(r"[\d,.]+", t) and re.fullmatch(r"\d[\d,.]*", merged[-1]) and \
                (merged[-1].endswith((",", ".")) or t.startswith((",", "."))):
            merged[-1] += t
        else:
            merged.append(t)
    for k, t in enumerate(merged):
        m = re.fullmatch(r"(\d[\d,]*(?:\.\d+)?)([^\d]*)", t)
        if not m:
            continue
        value, rest = m.group(1), m.group(2)
        if k and merged[k - 1].endswith("ที่"):
            continue  # ลำดับที่ (ตอนที่ 33 / ครั้งที่ 2) ไม่ใช่สถิติ
        if re.fullmatch(r"(25|19|20)\d\d", value.replace(",", "")):
            continue  # น่าจะเป็นปี
        if re.fullmatch(r"\d{3,4}", value) and k and re.search(r"(ปี|ค\.ศ\.|พ\.ศ\.|ศักราช)$", "".join(merged[max(0, k - 4):k]).strip()):
            continue  # ปี 1883 / ค.ศ. 476 = ปี ไม่ใช่สถิติ
        unit = rest
        nxt = merged[k + 1:k + 4]
        if not unit and nxt and re.search(r"[ก-๙A-Za-z%]", nxt[0]):
            unit = nxt[0]
            if len(nxt) >= 3 and nxt[1] == "ต่อ":
                unit += "/" + nxt[2]
        if len(value.replace(",", "")) < 2 and not unit:
            continue
        unit = re.split(r"(?<=[ก-๙])(?=ที่|และ|ซึ่ง|แต่|ของ|เลย|เท่านั้น|เมื่อ)", unit)[0]
        if unit in NO_UNIT:
            unit = ""
        before = [w for w in merged[max(0, k - 4):k] if w not in _SKIP and re.search(r"[ก-๙A-Za-z]", w)]
        label = "".join(before[-2:])
        if len(label) > 18:  # ตัดคำไม่ได้ (ไม่มีตัวตัดคำ) → ไม่ใส่คำอธิบาย ดีกว่าตัดกลางคำ
            label = ""
        if unit.startswith(("%", "เปอร์เซ็นต์")) and (_num(value) or 0) <= 100:
            return {"type": "percent", "value": value.replace(",", ""), "label": label}
        return {"type": "stat", "value": value, "unit": unit[:14], "label": label}
    return None


def summary(g: dict | None) -> str:
    if not g:
        return ""
    t = g.get("type")
    if t == "stat":
        return f"{g.get('value', '')} {g.get('unit', '')} — {g.get('label', '')}".strip(" —")
    if t == "compare":
        return " vs ".join(f"{i['label']} {i['value']:g}" for i in g.get("items", []))
    if t == "list":
        return " · ".join(g.get("items", []))
    if t == "score":
        return f"{g.get('left')} {g.get('a')} - {g.get('b')} {g.get('right')}"
    if t == "vs":
        return f"{g.get('left')} VS {g.get('right')}"
    if t == "timeline":
        return " → ".join(f"{i['when']} {i['text']}" for i in g.get("items", []))
    if t == "percent":
        return f"{g.get('value')}% {g.get('label', '')}".strip()
    if t == "verdict":
        return ("✅ " if g.get("ok") else "❌ ") + g.get("text", "")
    if t == "rank":
        return " · ".join(f"#{k + 1} {x}" for k, x in enumerate(g.get("items", [])))
    return g.get("text", "")


# ───────────────────────── วาด (ASS) ─────────────────────────

def _c(hex_rgb: str, alpha: int = 0) -> str:
    return P._ass_color(hex_rgb, alpha) + "&"


def _rect(w: float, h: float, r: float = 0) -> str:
    """สี่เหลี่ยมมุมมน (คำสั่งวาดของ ASS)"""
    w, h = int(w), int(h)
    r = int(min(r, w / 2, h / 2))
    if r <= 0:
        return f"m 0 0 l {w} 0 {w} {h} 0 {h}"
    k = int(r * 0.45)
    return (f"m {r} 0 l {w - r} 0 b {w - k} 0 {w} {k} {w} {r} l {w} {h - r} b {w} {h - k} {w - k} {h} {w - r} {h} "
            f"l {r} {h} b {k} {h} 0 {h - k} 0 {h - r} l 0 {r} b 0 {k} {k} 0 {r} 0")


def _mix(colors: list[str], t: float) -> str:
    """สีไล่ระดับ: colors = จุดสี (hex) เรียงซ้ายไปขวา t = 0..1"""
    t = max(0.0, min(1.0, t)) * (len(colors) - 1)
    i = min(int(t), len(colors) - 2) if len(colors) > 1 else 0
    if len(colors) == 1:
        return colors[0]
    f = t - i
    a, b = colors[i], colors[i + 1]
    return "".join(f"{int(int(a[k:k + 2], 16) * (1 - f) + int(b[k:k + 2], 16) * f):02X}" for k in (0, 2, 4))


def _fmt(v: float, like: str) -> str:
    dec = len(like.split(".")[1]) if "." in like else 0
    s = f"{v:,.{dec}f}" if ("," in like or abs(v) >= 10000) else f"{v:.{dec}f}"
    return s


class _Draw:
    def __init__(self, ass: "P.Ass", t0: float, t1: float):
        self.ass, self.t0, self.t1 = ass, t0, t1
        self.W, self.H = ass.W, ass.H
        self.vertical = ass.H > ass.W
        self.s = min(ass.W, ass.H) / 1080 * (1.3 if ass.W > ass.H else 1.12)  # ใหญ่ขึ้นให้อ่านง่ายบนมือถือ
        self.font = P.thai_font()
        self.bottom = 0.69

    def ev(self, layer: int, a: float, b: float, tags: str, body: str, style: str = "Sub") -> None:
        a, b = max(self.t0, a), min(self.t1, b)
        if b - a > 0.01:
            self.ass.events.append(f"Dialogue: {layer},{P._ass_time(a)},{P._ass_time(b)},{style},,0,0,0,,{{{tags}}}{body}")

    def shape(self, layer, a, b, x, y, draw, color, alpha=0, extra="") -> None:
        pos = "" if "\\move(" in extra else f"\\pos({int(x)},{int(y)})"
        self.ev(layer, a, b, f"\\an7{pos}\\bord0\\shad0\\1c{_c(color)}\\1a&H{alpha:02X}&{extra}\\p1",
                draw + "{\\p0}")

    def text(self, layer, a, b, x, y, text, size, color=WHITE, align=7, extra="", bold=True, raw=False) -> None:
        body = text if raw else P.ass_text(text)
        pos = "" if "\\move(" in extra else f"\\pos({int(x)},{int(y)})"
        self.ev(layer, a, b, f"\\an{align}{pos}\\fn{self.font}\\fs{int(size * self.s)}\\b{1 if bold else 0}"
                             f"\\bord{max(2, int(3 * self.s))}\\3c{_c('000000')}\\shad0\\1c{_c(color)}{extra}", body)

    def clean(self, layer, a, b, x, y, text, size, color=WHITE, align=7, extra="", raw=False) -> None:
        """ตัวหนังสือแบบใหม่: ไม่มีขอบดำหนา (อยู่บนการ์ดเข้มแล้ว) มีเงานุ่มๆ นิดเดียว"""
        body = text if raw else P.ass_text(text)
        pos = "" if "\\move(" in extra else f"\\pos({int(x)},{int(y)})"
        sh = f"\\shad{max(2, int(3 * self.s))}\\4c{_c('000000')}\\4a&H50&" if _t("_textshadow") else \
            f"\\shad{max(1, int(2 * self.s))}\\4c{_c('000000')}\\4a&H90&" if not _t("_light") else "\\shad0"
        self.ev(layer, a, b, f"\\an{align}{pos}\\fn{self.font}\\fs{int(size * self.s)}\\b1\\bord0"
                             f"{sh}\\1c{_c(color)}{extra}", body)

    def pill(self, layer, a, b, x, y, w, h, color, alpha=0, extra="") -> None:
        self.shape(layer, a, b, x, y, _rect(w, h, h / 2), color, alpha, extra)

    def grad(self, layer, a, b, x, y, w, h, r, colors, alpha=0, extra="", n=14) -> None:
        """สี่เหลี่ยมมนไล่สีแนวนอน (ASS ไม่มีไล่สี → ตัดเป็นแถบแคบๆ ด้วย \\clip ต่อกัน)"""
        for i in range(n):
            x1, x2 = x + w * i / n, x + w * (i + 1) / n
            clip = "\\clip(%d,%d,%d,%d)" % (int(x1), int(y - 4), int(x2) + (2 if alpha == 0 else 0), int(y + h + 4))  # ทึบ = ซ้อนกัน 2px ไม่เห็นรอยต่อ
            self.shape(layer, a, b, x, y, _rect(w, h, r), _mix(colors, (i + 0.5) / n), alpha, clip + extra)

    def tag(self, a, b, x, y, text, center=False) -> float:
        """ป้ายหัวการ์ด (แคปซูลไล่สีชมพู→ส้ม ตัวขาว) คืนความสูงที่ใช้"""
        s = self.s
        fade = "\\fad(200,250)"
        if not TAG:  # สไตล์หรู: ตัวหนังสือห่างๆ สีทอง/ดำ + เส้นบางใต้ป้าย
            size = 40
            tw = text_w(text, size * s) + len(text) * 5 * s
            px = x - tw / 2 if center else x
            self.clean(4, a, b, px + (tw / 2 if center else 0), y + 22 * s, text, size, _t("_label", WHITE),
                       5 if center else 4, f"\\fsp{int(5 * s)}\\shad0" + fade)
            lw = 70 * s if T.get("_line") != "141414" else 0
            if lw:
                self.shape(4, a + 0.1, b, (x - lw / 2) if center else x, y + 50 * s, _rect(lw, 3 * s, 1), _t("_line"), 0,
                           "\\fscx0\\t(0,300,\\fscx100)" + fade)
            else:  # นิตยสาร: เส้นบางยาวเต็มการ์ด
                self.shape(4, a + 0.1, b, x if not center else x - 400 * s, y + 52 * s, _rect(800 * s, 2 * s, 0), "141414", 0xB0, fade)
            return 56 * s
        size = 40
        tw = text_w(text, size * s)
        pw, ph = tw + 56 * s, 62 * s
        px = x - pw / 2 if center else x
        self.grad(3, a, b, px, y, pw, ph, ph / 2, TAG, 0, fade, n=16)
        self.clean(4, a, b, px + pw / 2, y + ph / 2, text, size, WHITE, 5, "\\shad0" + fade)
        return ph

    def card(self, h: float, tag: str = "", center: bool = False) -> tuple[float, float, float, float]:
        """การ์ดกระจกเข้มไล่สีกรมท่า→ม่วง + ขอบเรืองไล่สี เหลือง→ชมพู→ฟ้า + เงานุ่ม + ป้ายหัวการ์ด (ถ้ามี)
        แนวตั้ง = ส่วนล่างของภาพ (เหนือซับ) · แนวนอน = มุมขวา · คืนพื้นที่เนื้อหา (ใต้ป้าย)"""
        s = self.s
        th = (62 + 22) * s if tag else 0
        if self.vertical:
            w = min(940 * s, self.W - 70 * self.W / 1080)
            x0 = (self.W - w) / 2
            y0 = self.H * self.bottom - h * s - th
        else:
            w = 780 * s
            x0 = self.W - w - 60 * s
            y0 = self.H * 0.74 - h * s - th
        hh = h * s + th
        a, r = self.t0, 44 * s
        fade = "\\fad(220,250)"
        e = 4 * s
        r = _t("_radius", 44) * s
        self.shape(0, a, self.t1, x0, y0 + 26 * s, _rect(w, hh, r), "000000", _t("_shadow", 0x60), f"\\blur{int(30 * s)}" + fade)  # เงานุ่ม
        if EDGE:
            ea = _t("_edgealpha", 0)
            if _t("_glow", True):
                self.grad(0, a, self.t1, x0 - e, y0 - e, w + 2 * e, hh + 2 * e, r + e, EDGE, 0x10, f"\\blur{max(1, int(6 * s))}" + fade, n=10)  # แสงเรืองรอบขอบ
            self.grad(1, a, self.t1, x0 - e, y0 - e, w + 2 * e, hh + 2 * e, r + e, EDGE, ea, fade, n=18 if len(EDGE) > 1 else 1)  # ขอบ
        if _t("_blur"):  # 🪟 กระจกฝ้า: บอกฉากให้เบลอภาพหลังการ์ด (ทำใน story.render_scene)
            self.ass.blur = (x0, y0, w, hh, r, a, self.t1)
        ca = _t("_cardalpha", 0)
        self.grad(2, a, self.t1, x0, y0, w, hh, r, [CARD, CARD2], ca, fade, n=24 if ca == 0 else 1)  # ตัวการ์ด
        if _t("_topbar"):  # 📰 แถบดำหนาด้านบน (สไตล์นิตยสาร)
            self.shape(2, a, self.t1, x0, y0, _rect(w, 12 * s, 0), _t("_topbar"), 0, fade)
        if tag:
            self.tag(a + 0.12, self.t1, x0 + (w / 2 if center else 44 * s), y0 + 30 * s, tag, center)
        return x0, y0 + th, w, h * s


# ───────────────────────── เสียงเอฟเฟกต์เบาๆ ตอนกราฟิกขึ้น ─────────────────────────
# สร้างด้วย ffmpeg ทั้งหมด (ไม่ใช้ไฟล์จากเน็ต = ไม่ติดลิขสิทธิ์)  ชื่อ: (คำสั่ง lavfi, filter, ความดัง)
SFX = {
    "whoosh": ("anoisesrc=d=0.4:c=pink:a=0.6:r=44100",
               "highpass=f=700,lowpass=f=6000,afade=t=in:st=0:d=0.22:curve=exp,afade=t=out:st=0.22:d=0.18", 0.4),
    "pop": ("aevalsrc='sin(2*PI*(520*t+4200*t*t))*exp(-38*t)':d=0.12:s=44100", "lowpass=f=4000", 0.25),
    "tick": ("aevalsrc='sin(2*PI*2300*t)*exp(-260*t)':d=0.03:s=44100", "highpass=f=900", 0.18),
    "ding": ("aevalsrc='(0.6*sin(2*PI*1320*t)+0.4*sin(2*PI*1980*t))*exp(-5.5*t)':d=0.7:s=44100", "anull", 0.13),
    "hit": ("aevalsrc='sin(2*PI*(110-70*t)*t)*exp(-7*t)+0.25*sin(2*PI*55*t)*exp(-4*t)':d=0.6:s=44100", "lowpass=f=900", 0.32),
    "rise": ("aevalsrc='sin(2*PI*(260*t+700*t*t))*min(1,t*12)*exp(-2.6*t)':d=0.65:s=44100", "lowpass=f=2500", 0.25),
    # ── เสียงประกอบตามเนื้อหา (AI เลือกต่อฉาก) ──
    "boom": ("aevalsrc='sin(2*PI*(70-40*t)*t)*exp(-2.2*t)+0.4*sin(2*PI*35*t)*exp(-1.5*t)':d=1.8:s=44100",
             "lowpass=f=500,aecho=0.6:0.5:120:0.3", 0.42),
    "beep": ("aevalsrc='sin(2*PI*1050*t)*(lt(t,0.1)+between(t,0.22,0.32))':d=0.4:s=44100", "lowpass=f=5000", 0.1),
    "riser": ("anoisesrc=d=1.6:c=white:a=0.5:r=44100",
              "highpass=f=300,lowpass=f=5000,volume='pow(t/1.6,2)':eval=frame,afade=t=out:st=1.5:d=0.1", 0.28),
    "heart": ("aevalsrc='sin(2*PI*52*t)*(exp(-28*t)+0.75*gte(t,0.24)*exp(-28*(t-0.24)))':d=0.7:s=44100", "lowpass=f=160", 1.2),
    "shutter": ("anoisesrc=d=0.12:c=white:a=0.8:r=44100", "highpass=f=1500,afade=t=out:st=0.01:d=0.1", 0.22),
    "glitch": ("aevalsrc='sin(2*PI*(400+1800*gt(sin(2*PI*23*t),0))*t)*gt(sin(2*PI*11*t),-0.3)*0.6':d=0.35:s=44100",
               "highpass=f=200,lowpass=f=5000", 0.1),
}

# ───────────────────────── เสียงบรรยากาศ (เบาๆ คลอตลอดฉาก วนซ้ำได้) ─────────────────────────
# {ชื่อ: (ชื่อไทย, [แหล่งเสียง lavfi], กราฟ filter)} — สร้างด้วย ffmpeg ทั้งหมด ไม่ติดลิขสิทธิ์
AMB = {
    "space": ("🌌 อวกาศ (หึ่งลึกๆ)", ["anoisesrc=d=10:c=brown:a=0.5:r=44100",
              "aevalsrc='0.35*sin(2*PI*55*t)*(0.7+0.3*sin(2*PI*0.2*t))+0.2*sin(2*PI*82.5*t)':d=10:s=44100"],
              "[0]lowpass=f=220[n];[1]lowpass=f=300[d];[n][d]amix=inputs=2:normalize=0"),
    "signal": ("📡 สัญญาณวิทยุ ซ่า+บี๊บ", ["anoisesrc=d=9.6:c=white:a=0.15:r=44100",
               "aevalsrc='0.35*sin(2*PI*1050*t)*lt(mod(t,1.2),0.1)+0.25*sin(2*PI*1050*t)*between(mod(t,1.2),0.2,0.3)':d=9.6:s=44100"],
               "[0]bandpass=f=1800:width_type=h:w=1800,tremolo=f=7:d=0.4[n];[n][1]amix=inputs=2:normalize=0"),
    "tension": ("😰 ตึงเครียด/ลึกลับ", ["aevalsrc='0.4*sin(2*PI*65*t)+0.3*sin(2*PI*65.7*t)+0.15*sin(2*PI*97.5*t)*(0.6+0.4*sin(2*PI*0.1*t))':d=10:s=44100",
                "anoisesrc=d=10:c=brown:a=0.15:r=44100"],
                "[0]lowpass=f=400[d];[1]lowpass=f=250[n];[d][n]amix=inputs=2:normalize=0"),
    "heart": ("💓 หัวใจเต้น (ลุ้น)", ["aevalsrc='sin(2*PI*52*t)*(exp(-28*mod(t,0.9))+0.75*gte(mod(t,0.9),0.24)*exp(-28*(mod(t,0.9)-0.24)))':d=9:s=44100"],
              "[0]lowpass=f=160,volume=2"),
    "clock": ("⏰ นาฬิกาเดิน", ["aevalsrc='0.6*sin(2*PI*(2100+600*mod(floor(t),2))*t)*exp(-180*mod(t,1))':d=10:s=44100"],
              "[0]highpass=f=700"),
    "wind": ("🌬 ลม/หนาว", ["anoisesrc=d=10:c=pink:a=0.6:r=44100"],
             "[0]bandpass=f=450:width_type=o:w=2,tremolo=f=0.2:d=0.8,lowpass=f=1600"),
    "rain": ("🌧 ฝนตก", ["anoisesrc=d=10:c=white:a=0.25:r=44100", "anoisesrc=d=10:c=pink:a=0.3:r=44100"],
             "[0]highpass=f=900,lowpass=f=7000[a];[1]lowpass=f=400[b];[a][b]amix=inputs=2:normalize=0"),
    "waves": ("🌊 ทะเล/คลื่น", ["anoisesrc=d=10:c=brown:a=0.6:r=44100"],
              "[0]lowpass=f=700,volume='0.25+0.75*pow(sin(PI*t/5),2)':eval=frame"),
    "fire": ("🔥 ไฟปะทุ", ["anoisesrc=d=10:c=brown:a=0.35:r=44100", "aevalsrc='gt(random(0),0.9992)*(random(1)*1.6-0.8)':d=10:s=44100"],
             "[0]lowpass=f=320[n];[1]highpass=f=1200,lowpass=f=6000[c];[n][c]amix=inputs=2:normalize=0"),
    "war": ("💥 สงคราม (ระเบิดไกลๆ)", ["anoisesrc=d=10:c=brown:a=0.45:r=44100",
            "aevalsrc='sin(2*PI*38*t)*(exp(-2.5*mod(t,3.3))+0.6*exp(-3*mod(t+1.7,5)))':d=10:s=44100"],
            "[0]lowpass=f=140[n];[1]lowpass=f=120[b];[n][b]amix=inputs=2:normalize=0"),
    "night": ("🦗 กลางคืน/จิ้งหรีด", ["aevalsrc='0.3*sin(2*PI*4400*t)*gt(sin(2*PI*28*t),0.3)*gt(mod(t,1.3),0.75)':d=10.4:s=44100",
              "anoisesrc=d=10.4:c=pink:a=0.08:r=44100"],
              "[0]bandpass=f=4400:width_type=h:w=800[c];[1]lowpass=f=600[n];[c][n]amix=inputs=2:normalize=0"),
    "magic": ("✨ เวทมนตร์/ความฝัน", ["aevalsrc='0.2*sin(2*PI*1760*t)*(0.5+0.5*sin(2*PI*3*t))+0.15*sin(2*PI*2637*t)*(0.5+0.5*sin(2*PI*2.3*t))+0.1*sin(2*PI*880*t)':d=10:s=44100"],
              "[0]aecho=0.8:0.7:180|370:0.4|0.25"),
}
FX_NAMES = {"boom": "💥 ตึ้ง! (เปิดเผย/ช็อก)", "riser": "📈 ไต่ขึ้น (ก่อนเฉลย)", "beep": "📟 บี๊บ บี๊บ",
            "heart": "💓 หัวใจเต้น 1 ที", "shutter": "📸 ชัตเตอร์กล้อง", "glitch": "📺 สัญญาณรบกวน",
            "ding": "🔔 ติ๊ง", "whoosh": "💨 ฟิ้ว", "pop": "🫧 ป๊อป"}


def make_amb(workdir, name: str):
    """สร้างไฟล์เสียงบรรยากาศ (ความดังมาตรฐาน -26 LUFS วนซ้ำได้) คืน path หรือ None"""
    if name not in AMB:
        return None
    f = workdir / f"amb_{name}.wav"
    if not f.exists():
        _, ins, graph = AMB[name]
        args = []
        for src in ins:
            args += ["-f", "lavfi", "-i", src]
        P.run(["ffmpeg", "-y", "-hide_banner", *args, "-filter_complex", graph + ",loudnorm=I=-26:TP=-5[o]",
               "-map", "[o]", "-ac", "2", "-ar", "44100", str(f)])
    return f


def make_sfx(workdir) -> dict:
    """สร้างไฟล์เสียงเอฟเฟกต์ไว้ใน workdir (ครั้งเดียว) คืน {ชื่อ: (path, ความดัง)}"""
    out = {}
    for name, (src, af, vol) in SFX.items():
        f = workdir / f"gsfx_{name}.wav"
        if not f.exists():
            P.run(["ffmpeg", "-y", "-hide_banner", "-f", "lavfi", "-i", src, "-af", af, "-ac", "2", str(f)])
        out[name] = (f, vol)
    return out


def render(ass: "P.Ass", g: dict | None, t0: float, t1: float, bottom: float = 0.69,
           style: str = "neon") -> list[tuple[float, str]]:
    """เลือกสไตล์กราฟิก: classic = แบบเดิมก่อนนีออน · neon · white_gold · ivory · glass"""
    if style == "classic":
        import graphics_classic as GC
        return GC.render(ass, g, t0, t1, bottom)
    global T
    with _THEME_LOCK:  # สลับชุดสีของทั้งโมดูลชั่วคราว (ตัดต่อหลายฉากพร้อมกันได้ ไม่ปนกัน)
        th = THEMES.get(style) or {}
        old = {k: globals()[k] for k in _BASE}
        globals().update({k: v for k, v in th.items() if not k.startswith("_")})
        T = th
        try:
            return _render(ass, g, t0, t1, bottom)
        finally:
            globals().update(old)
            T = {}


def _render(ass: "P.Ass", g: dict | None, t0: float, t1: float, bottom: float = 0.69) -> list[tuple[float, str]]:
    """วาดกราฟิกลงไฟล์ซับ ตั้งแต่ t0 ถึง t1 (วินาทีในฉาก) คืนจังหวะเสียงเอฟเฟกต์ [(เวลา, ชื่อเสียง)]
    bottom = ขอบล่างของกรอบกราฟิก (สัดส่วนความสูงจอ แนวตั้ง)"""
    g = clean(g, "", strict=False)
    if not g or t1 - t0 < 1.2:
        return []
    cues: list[tuple[float, str]] = []
    d = _Draw(ass, t0, t1)
    d.bottom = bottom
    s, fade = d.s, "\\fad(200,250)"
    t = g["type"]
    pop_in = "\\fscx70\\fscy70\\t(0,220,0.5,\\fscx100\\fscy100)"
    if t == "stat":
        has_label = bool(g.get("label"))
        x0, y0, w, h = d.card(330 if has_label else 250, g.get("tag") or "สถิติ", center=True)
        cues.append((t0, "whoosh"))
        cx = x0 + w / 2
        unit = g.get("unit") or ""
        val = _num(g["value"])
        steps, dur = 16, 0.9
        unit_tag = f"{{\\fs{int(58 * s)}\\1c{_c(WHITE)}}} {P.ass_text(unit)}" if unit else ""
        ny = y0 + 52 * s
        glow = f"\\blur{int(14 * s)}\\1a&H90&"
        if val is not None and abs(val) > 0:
            for k in range(steps):  # นับเลขขึ้น (ค่อยๆ ช้าลงตอนใกล้ถึง)
                p = 1 - (1 - (k + 1) / steps) ** 3
                a = t0 + 0.25 + dur * k / steps
                b = t0 + 0.25 + dur * (k + 1) / steps if k < steps - 1 else t1
                num = P.ass_text(_fmt(val * p, g["value"]))
                end = "\\fad(0,250)" if k == steps - 1 else ""
                if _t("_glow", True):
                    d.clean(3, a, b, cx, ny, num + unit_tag, 170, "FFB000", 8, glow + end, raw=True)   # เรืองแสงหลังตัวเลข
                for bi, bc in enumerate(_t("_num") or ("FFF6B0", "FFD43B", "FF9F1C")):  # ตัวเลขไล่สีทอง (บน → ล่าง)
                    nb = len(_t("_num") or "123")
                    yb = ny + 170 * s * 1.25 * bi / nb
                    clip = "\\clip(0,%d,%d,%d)" % (int(yb) - (400 if bi == 0 else 0), d.W,
                                                  int(ny + 170 * s * 1.25 * (bi + 1) / nb) + (400 if bi == nb - 1 else 0))
                    d.clean(4, a, b, cx, ny, num + unit_tag, 170, bc, 8, clip + end, raw=True)

            cues.append((t0 + 0.25 + dur, "ding"))
        else:
            d.clean(4, t0 + 0.25, t1, cx, ny, P.ass_text(g["value"]) + unit_tag, 130, ACCENTS[0], 8,
                    pop_in + fade, raw=True)
            cues.append((t0 + 0.25, "pop"))
        if has_label:
            ly = y0 + h - 44 * s
            d.clean(4, t0 + 0.6, t1, cx, ly, g["label"], 52, MUTED, 2,
                    f"\\move({int(cx)},{int(ly + 24 * s)},{int(cx)},{int(ly)},0,300){fade}")
    elif t == "compare":
        items = g["items"][:4]
        row = 140
        x0, y0, w, h = d.card(78 + row * len(items), g.get("tag") or "เทียบกันชัดๆ")
        cues.append((t0, "whoosh"))
        top = max(i["value"] for i in items) or 1
        pad = 56 * s
        maxw = w - 2 * pad
        unit = g.get("unit") or ""
        for k, it in enumerate(items):
            a = t0 + 0.3 + 0.35 * k
            y = y0 + (56 + row * k) * s
            color = ACCENTS[k % len(ACCENTS)]
            cues.append((a, "rise"))
            label = f"{_fmt(it['value'], str(it['value']) if it['value'] % 1 else '0')} {unit}".strip()
            d.clean(4, a, t1, x0 + pad, y, it["label"], 52, WHITE, 7, fade)
            d.clean(4, a + 0.5, t1, x0 + w - pad, y, label, 56, color, 9, fade)
            by = y + 66 * s
            bh = 34 * s
            tc, ta = _t("_track", ("FFFFFF", 0xE6))
            if not _t("_glow", True):
                bh = 16 * s
            d.pill(3, a, t1, x0 + pad, by, maxw, bh, tc, ta, fade)          # ราง
            bw = max(bh, maxw * it["value"] / top)
            grow = f"\\fscx0\\t(0,750,0.5,\\fscx100){fade}"
            bc = _t("_bars") or color
            if _t("_glow", True):
                d.pill(3, a, t1, x0 + pad, by, bw, bh, bc, 0x70, f"\\blur{int(12 * s)}" + grow)  # แสงเรือง
            d.pill(4, a, t1, x0 + pad, by, bw, bh, bc, 0, grow)
            if LIGHT:
                d.pill(5, a, t1, x0 + pad + bh * 0.3, by + bh * 0.16, max(bh * 0.4, bw - bh * 0.6), bh * 0.3,
                       LIGHT.get(color, "FFFFFF"), 0x60, grow)                                     # เงาวาวด้านบน
    elif t == "list":
        items = g["items"][:4]
        row = 108
        x0, y0, w, h = d.card(60 + row * len(items), g.get("tag") or "สรุปให้")
        cues.append((t0, "whoosh"))
        for k, item in enumerate(items):
            a = t0 + 0.3 + 0.45 * k
            cues.append((a, "pop"))
            y = y0 + (48 + row * k) * s
            x = x0 + 56 * s
            color = ACCENTS[k % len(ACCENTS)]
            dot = 76 * s
            pop = _org(x + dot / 2, y + dot / 2) + "\\fscx0\\fscy0\\t(0,220,0.5,\\fscx100\\fscy100)" + fade
            if TAG:  # นีออน: กล่องสีมีเงาวาว
                d.shape(3, a, t1, x, y, _rect(dot, dot, dot * 0.28), color, 0, pop)             # กล่องเลขข้อ
                d.shape(4, a, t1, x + dot * 0.12, y + dot * 0.1, _rect(dot * 0.76, dot * 0.3, dot * 0.15),
                        LIGHT.get(color, "FFFFFF"), 0x70, pop)                                     # เงาวาว
                d.clean(5, a + 0.08, t1, x + dot / 2, y + dot / 2, str(k + 1), 46, DARK, 5, "\\shad0" + fade)
            else:  # หรู: เลข 01 02 สีทอง/แดง + เส้นคั่นบาง
                d.clean(5, a, t1, x + dot / 2, y + dot / 2, f"{k + 1:02d}", 46, ACCENTS[0], 5, "\\shad0" + fade)
                d.shape(4, a, t1, x + dot + 8 * s, y + dot * 0.18, _rect(2 * s, dot * 0.64, 0), _t("_line"), 0x60, fade)
            tx = x + dot + 30 * s
            d.clean(4, a, t1, tx, y + dot / 2, item, 60, WHITE, 4,
                    f"\\move({int(tx - 36 * s)},{int(y + dot / 2)},{int(tx)},{int(y + dot / 2)},0,280)" + fade)
    elif t == "keyword":
        cx = d.W / 2 if d.vertical else d.W - 440 * s
        cy = d.H * ((bottom - 0.07) if d.vertical else 0.66)
        size = 84 if len(g["text"]) <= 12 else 72 if len(g["text"]) <= 18 else 60
        tw = text_w(g["text"], size * s)
        pw, ph = tw + 96 * s, size * s * 1.55
        a = t0 + 0.25
        zoom = "\\fscx60\\fscy60\\t(0,200,0.5,\\fscx104\\fscy104)\\t(200,320,\\fscx100\\fscy100)"
        tilt = "\\frz4" + _org(cx, cy)
        r = 26 * s
        if _t("_kw"):  # สไตล์หรู: ป้ายตรง เรียบ ขอบ/เส้นใต้สีทอง
            fill, line, txt, bord = _t("_kw")
            r = _t("_radius", 26) * s * 0.6
            d.shape(1, a, t1, cx - pw / 2, cy - ph / 2 + 16 * s, _rect(pw, ph, r), "000000", 0x80, f"\\blur{int(22 * s)}" + zoom + fade)
            d.ev(2, a, t1, f"\\an5\\pos({int(cx)},{int(cy)})\\bord{int(bord * s)}\\3c{_c(line)}\\shad0\\1c{_c(fill)}"
                           f"\\1a&H{_t('_kwalpha', _t('_cardalpha', 0)):02X}&\\p1" + _org(cx, cy) + zoom + fade, _rect(pw, ph, r) + "{\\p0}")
            d.shape(3, a + 0.15, t1, cx - pw * 0.3, cy + ph / 2 - 14 * s, _rect(pw * 0.6, 4 * s, 2 * s), line, 0,
                    "\\fscx0\\t(0,300,\\fscx100)" + fade)
            d.clean(4, a, t1, cx, cy, g["text"], size, txt, 5, "\\shad0" + _org(cx, cy) + zoom + fade)
        else:
            d.ev(1, a, t1, f"\\an5\\pos({int(cx)},{int(cy + 18 * s)})\\bord0\\shad0\\1c{_c('FFA000')}\\1a&H70&\\blur{int(26 * s)}\\p1" + tilt + zoom + fade,
                 _rect(pw, ph, r) + "{\\p0}")                                                    # แสงเรืองส้ม
            d.ev(2, a, t1, f"\\an5\\pos({int(cx)},{int(cy)})\\bord{max(4, int(9 * s))}\\3c{_c('111111')}\\shad0\\1c{_c('FFB52E')}\\p1" + tilt + zoom + fade,
                 _rect(pw, ph, r) + "{\\p0}")                                                    # ป้ายส้มขอบดำหนา
            d.ev(3, a, t1, f"\\an5\\pos({int(cx)},{int(cy - ph * 0.18)})\\bord0\\shad0\\1c{_c('FFE15A')}\\p1" + tilt + zoom + fade,
                 _rect(pw - 4 * s, ph * 0.62, r) + "{\\p0}")                                     # ไล่สีเหลืองด้านบน
            d.clean(4, a, t1, cx, cy, g["text"], size, "111111", 5, "\\shad0" + tilt + zoom + fade)
        cues.append((a, "pop"))
    elif t == "score":
        x0, y0, w, h = d.card(250, g.get("tag") or "สกอร์", center=True)
        cues.append((t0, "whoosh"))
        cx, cy = x0 + w / 2, y0 + 76 * s
        d.clean(4, t0 + 0.2, t1, x0 + w * 0.2, cy, g["left"], 44, MUTED, 8, fade)
        d.clean(4, t0 + 0.2, t1, x0 + w * 0.8, cy, g["right"], 44, MUTED, 8, fade)
        for k, (v, x) in enumerate(((g["a"], x0 + w * 0.2), (g["b"], x0 + w * 0.8))):
            a = t0 + 0.45 + 0.35 * k
            d.clean(4, a, t1, x, cy + 100 * s, str(v), 130, ACCENTS[0], 5,
                    "\\fscx40\\fscy40\\t(0,180,\\fscx112\\fscy112)\\t(180,300,\\fscx100\\fscy100)" + fade)
            cues.append((a, "pop"))
        d.pill(3, t0 + 0.45, t1, cx - 30 * s, cy + 92 * s, 60 * s, 14 * s, TRACK, 0, fade)
        cues.append((t0 + 1.2, "ding"))
    elif t == "vs":
        _vs(d, g, t0, t1, fade, cues)
    elif t == "timeline":
        _timeline(d, g, t0, t1, fade, cues)
    elif t == "percent":
        _percent(d, g, t0, t1, fade, cues)
    elif t == "verdict":
        _verdict(d, g, t0, t1, fade, cues, bottom)
    elif t == "rank":
        _rank(d, g, t0, t1, fade, cues)
    return [(round(max(0.0, c), 3), n) for c, n in cues if c < t1 - 0.1]



# ───────────────────────── กราฟิกชุดใหม่ ─────────────────────────

def _org(x, y) -> str:
    return "\\org(%d,%d)" % (int(x), int(y))


def _vs(d, g, t0, t1, fade, cues) -> None:
    """⚔️ ปะทะ: ป้ายสองฝั่งพุ่งเข้าหากัน แล้ว VS กระแทกตรงกลาง"""
    s = d.s
    x0, y0, w, h = d.card(250)
    cy = y0 + h / 2 + 8 * s
    pw, ph = w * 0.4, 128 * s
    a = t0 + 0.15
    for k, (name, color) in enumerate(((g["left"], ACCENTS[0]), (g["right"], ACCENTS[1]))):
        px = x0 + 36 * s if k == 0 else x0 + w - 36 * s - pw
        frm = px - 160 * s if k == 0 else px + 160 * s
        mv = "\\move(%d,%d,%d,%d,0,260)" % (frm, cy - ph / 2, px, cy - ph / 2)
        vs = _t("_vs")
        top, deep = (vs[0], vs[1]) if (vs and k == 0) else (vs[2], vs[3]) if vs else (color, "FF5F3B" if k == 0 else "3B5BFF")
        rr = _t("_radius", 30) * s * 0.7
        d.shape(2, a, t1, 0, 0, _rect(pw, ph, rr), deep, _t("_cardalpha", 0) if vs and top == "FFFFFF" else 0, mv + fade)
        d.shape(3, a, t1, 0, 0, _rect(pw, ph * 0.58, rr), top, _t("_cardalpha", 0) if vs and top == "FFFFFF" else 0, mv + fade)
        size = 72 if len(name) <= 6 else 58 if len(name) <= 9 else 46
        ntc = ("141414" if _t("_vs") and _t("_vs")[2 * k] == "FFFFFF" else "FFFFFF") if _t("_vs") else WHITE
        d.clean(4, a, t1, 0, 0, name, size, ntc, 5,
                "\\move(%d,%d,%d,%d,0,260)" % (frm + pw / 2, cy, px + pw / 2, cy) + fade)
    cues.append((a, "whoosh"))
    a = t0 + 0.45
    cx = x0 + w / 2
    hit = "\\fscx0\\fscy0\\t(0,200,0.5,\\fscx115\\fscy115)\\t(200,320,\\fscx100\\fscy100)"
    if _t("_glow", True):
        d.clean(4, a, t1, cx, cy, "VS", 96, "FF4FA3", 5, f"\\blur{int(16 * s)}\\frz-8" + hit + fade)   # แสงเรืองชมพู
    d.clean(5, a, t1, cx, cy, "VS", 96, _t("_vstext", WHITE), 5, ("\\frz-8\\i1" if _t("_glow", True) else "\\fsp6") + hit + fade)
    cues.append((a, "hit"))


def _timeline(d, g, t0, t1, fade, cues) -> None:
    """🕰 เส้นเวลา: เส้นค่อยๆ ยาวออก จุดขึ้นทีละจุด ปีอยู่บน เหตุการณ์อยู่ล่าง"""
    s = d.s
    items = g["items"][:4]
    x0, y0, w, h = d.card(330, g.get("tag") or "ไทม์ไลน์")
    cues.append((t0, "whoosh"))
    pad = 110 * s
    ly = y0 + 160 * s
    span = w - 2 * pad
    d.pill(2, t0 + 0.2, t1, x0 + pad, ly - 4 * s, span, 8 * s, TRACK, 0x20,
           "\\fscx0\\t(0,%d,\\fscx100)" % (300 + 350 * len(items)) + fade)
    for k, it in enumerate(items):
        a = t0 + 0.35 + 0.4 * k
        x = x0 + pad + (span * k / (len(items) - 1) if len(items) > 1 else span / 2)
        color = ACCENTS[k % len(ACCENTS)]
        dot = 34 * s
        d.shape(3, a, t1, x - dot / 2, ly - dot / 2, _rect(dot, dot, dot / 2), color, 0,
                _org(x, ly) + "\\fscx0\\fscy0\\t(0,200,0.5,\\fscx100\\fscy100)" + fade)
        d.clean(4, a, t1, x, ly - 60 * s, it["when"], 58, color, 5, fade)
        slot = span / max(1, len(items) - 1) if len(items) > 1 else span
        size = 46
        while size > 28 and text_w(it["text"], size * s) > min(slot * 0.95, 340 * s):
            size -= 2
        d.clean(4, a + 0.1, t1, x, ly + 72 * s, it["text"], size, WHITE, 5,
                "\\move(%d,%d,%d,%d,0,260)" % (x, ly + 92 * s, x, ly + 72 * s) + fade)
        cues.append((a, "pop"))


def _arc(cx, cy, r, frac, thick=0.28, segs=48) -> str:
    """วงแหวนหนา เริ่ม 12 นาฬิกา หมุนตามเข็ม frac = 0..1"""
    import math
    n = max(2, int(segs * frac) + 1)
    ri = r * (1 - thick)
    ang = [2 * math.pi * frac * i / (n - 1) for i in range(n)]
    pts = [(cx + r * math.sin(t), cy - r * math.cos(t)) for t in ang] + \
          [(cx + ri * math.sin(t), cy - ri * math.cos(t)) for t in reversed(ang)]
    return "m %d %d l " % pts[0] + " ".join("%d %d" % p for p in pts[1:])


def _percent(d, g, t0, t1, fade, cues) -> None:
    """🍩 วงแหวนเปอร์เซ็นต์: วงค่อยๆ เต็มพร้อมเลขนับขึ้น + คำอธิบายข้างๆ"""
    s = d.s
    x0, y0, w, h = d.card(300, g.get("tag") or "เปอร์เซ็นต์")
    cues.append((t0, "whoosh"))
    v = float(g["value"])
    r = 112 * s
    has_label = bool(g.get("label"))
    cx = (x0 + 80 * s + r) if has_label else (x0 + w / 2)
    cy = y0 + h / 2 + 6 * s
    tc, ta = _t("_track", ("FFFFFF", 0xE6))
    thick = 0.3 if _t("_glow", True) else 0.12
    d.shape(2, t0 + 0.2, t1, 0, 0, _arc(cx, cy, r, 0.9999, thick), tc, ta, fade)
    steps, dur = 14, 0.9
    for k in range(steps):
        p = 1 - (1 - (k + 1) / steps) ** 3
        a = t0 + 0.25 + dur * k / steps
        b = t0 + 0.25 + dur * (k + 1) / steps if k < steps - 1 else t1
        end = fade if k == steps - 1 else ""
        if v > 0:
            if _t("_glow", True):
                d.shape(3, a, b, 0, 0, _arc(cx, cy, r, max(0.01, v / 100 * p), thick), "FFB000", 0x60, f"\\blur{int(14 * s)}" + end)
            d.shape(4, a, b, 0, 0, _arc(cx, cy, r, max(0.01, v / 100 * p), thick), ACCENTS[0], 0, end)
        d.clean(5, a, b, cx, cy, f"{v * p:.0f}%", 68, WHITE, 5, end)
    cues.append((t0 + 0.25 + dur, "ding"))
    if has_label:
        tx = cx + r + 50 * s
        maxw = x0 + w - 40 * s - tx
        size = 60
        while size > 30 and text_w(g["label"], size * s) > maxw:
            size -= 2
        d.clean(4, t0 + 0.5, t1, tx, cy, g["label"], size, WHITE, 4,
                "\\move(%d,%d,%d,%d,0,300)" % (tx + 30 * s, cy, tx, cy) + fade)


def _verdict(d, g, t0, t1, fade, cues, bottom) -> None:
    """✅/❌ ตราประทับ: ใหญ่ เอียง กระแทกลงมาแล้วเด้งนิดๆ"""
    s = d.s
    ok = bool(g.get("ok"))
    color = "22C55E" if ok else "EF4444"
    cx = d.W / 2 if d.vertical else d.W - 440 * s
    cy = d.H * ((bottom - 0.1) if d.vertical else 0.62)
    label = ("✓ " if ok else "✗ ") + g["text"]
    size = 96 if len(g["text"]) <= 6 else 76
    tw = text_w(label, size * s)
    pw, ph = tw + 110 * s, size * s * 1.7
    a = t0 + 0.2
    stamp = (_org(cx, cy) + "\\frz-7\\fscx260\\fscy260\\t(0,170,\\fscx100\\fscy100)"
             "\\t(170,260,\\fscx108\\fscy108)\\t(260,340,\\fscx100\\fscy100)")
    d.shape(1, a, t1, cx - pw / 2, cy - ph / 2 + 14 * s, _rect(pw, ph, 22 * s), "000000", 0x60,
            "\\blur%d" % int(18 * s) + stamp + fade)
    d.shape(2, a, t1, cx - pw / 2, cy - ph / 2, _rect(pw, ph, 22 * s), "FFFFFF", 0x10, stamp + fade)
    m = 10 * s
    d.shape(3, a, t1, cx - pw / 2 + m, cy - ph / 2 + m, _rect(pw - 2 * m, ph - 2 * m, 16 * s), color, 0, stamp + fade)
    d.clean(4, a, t1, cx, cy, label, size, WHITE, 5, "\\shad0" + stamp + fade)
    cues.append((a + 0.12, "hit"))


def _rank(d, g, t0, t1, fade, cues) -> None:
    """🥇 อันดับ: แท่นโพเดียม (2-1-3) ขึ้นจากอันดับท้ายไปที่ 1 ชื่ออยู่บนแท่น"""
    s = d.s
    items = g["items"][:3]
    x0, y0, w, h = d.card(400, g.get("tag") or "จัดอันดับ", center=True)
    cues.append((t0, "whoosh"))
    medal = ["FFD54A", "CBD5E1", "E08A3C"]
    order = [1, 0, 2] if len(items) == 3 else [1, 0]
    cw = (w - 80 * s) / len(order)
    base = y0 + h - 34 * s
    heights = {0: 180, 1: 135, 2: 100}
    for slot, idx in enumerate(order):
        a = t0 + 0.3 + 0.4 * (len(items) - 1 - idx)
        ph = heights[idx] * s
        px = x0 + 40 * s + cw * slot + 10 * s
        pw = cw - 20 * s
        d.shape(2, a, t1, px, base - ph, _rect(pw, ph, 14 * s), medal[idx], 0,
                _org(px, base) + "\\fscy0\\t(0,280,0.5,\\fscy100)" + fade)
        d.clean(3, a + 0.2, t1, px + pw / 2, base - ph / 2, f"#{idx + 1}", 60, DARK, 5, "\\shad0" + fade)
        name = items[idx]
        size = 54
        while size > 30 and text_w(name, size * s) > cw * 0.98:
            size -= 2
        ny = base - ph - 42 * s
        d.clean(4, a + 0.25, t1, px + pw / 2, ny, name, size, WHITE, 5,
                "\\move(%d,%d,%d,%d,0,260)" % (px + pw / 2, ny + 24 * s, px + pw / 2, ny) + fade)
        cues.append((a, "ding" if idx == 0 else "pop"))

def badge(ass: "P.Ass", text: str, x: float, y: float, t0: float, t1: float, u: float) -> None:
    """ป้ายวันที่·สถานที่ แบบเม็ดยาเข้ม + จุดสีเหลือง เลื่อนเข้าจากซ้าย (มุมบนซ้ายของภาพ)"""
    d = _Draw(ass, 0, t1)
    size = 38 * u
    tw = text_w(text, size)
    h = size * 1.75
    w = tw + h * 0.9 + 44 * u
    mv = f"\\move({int(x - 40 * u)},{int(y)},{int(x)},{int(y)},0,300)\\fad(180,220)"
    d.ev(1, t0, t1, f"\\an7{mv}\\bord0\\shad0\\1c{_c('000000')}\\1a&H70&\\blur{int(10 * u)}\\p1",
         _rect(w, h, h / 2) + "{\\p0}")
    d.ev(2, t0, t1, f"\\an7{mv}\\bord0\\shad0\\1c{_c(CARD)}\\1a&H38&\\p1", _rect(w, h, h / 2) + "{\\p0}")
    dot = h * 0.34
    d.ev(3, t0, t1, f"\\an7\\move({int(x - 40 * u + h * 0.42)},{int(y + (h - dot) / 2)},{int(x + h * 0.42)},"
                    f"{int(y + (h - dot) / 2)},0,300)\\fad(180,220)\\bord0\\shad0\\1c{_c(ACCENTS[0])}\\p1",
         _rect(dot, dot, dot / 2) + "{\\p0}")
    tx = x + h * 0.42 + dot + 18 * u
    d.ev(3, t0, t1, f"\\an4\\move({int(tx - 40 * u)},{int(y + h / 2)},{int(tx)},{int(y + h / 2)},0,300)\\fad(180,220)"
                    f"\\fn{d.font}\\fs{int(size)}\\b1\\bord0\\shad0\\1c{_c(WHITE)}", P.ass_text(text))


def quote(ass: "P.Ass", text: str, cx: float, cy: float, t0: float, t1: float, u: float, maxw: float) -> None:
    """คำพูดดัง: ตัวหนังสือขาวตัวใหญ่ บนแถบเงาเข้มนุ่มๆ + เครื่องหมายคำพูดสีเหลืองตัวโต"""
    d = _Draw(ass, 0, t1)
    size = 58 * u
    while size > 32 * u and text_w(text, size) > maxw * 0.86:
        size -= 2 * u
    tw = min(maxw, text_w(text, size))
    bw, bh = tw + 120 * u, size * 2.1
    fade = "\\fad(220,250)"
    d.ev(1, t0, t1, f"\\an5\\pos({int(cx)},{int(cy)})\\bord0\\shad0\\1c{_c('000000')}\\1a&H68&"
                    f"\\blur{int(26 * u)}{fade}\\p1", _rect(bw, bh, bh / 2) + "{\\p0}")
    d.ev(2, t0 + 0.05, t1, f"\\an5\\pos({int(cx)},{int(cy - bh * 0.5)})\\fn{d.font}\\fs{int(size * 3)}\\b1"
                           f"\\bord0\\shad0\\1c{_c(ACCENTS[0])}\\fscx50\\fscy50\\t(0,220,0.5,\\fscx100\\fscy100){fade}", "“")
    d.ev(3, t0 + 0.12, t1, f"\\an5\\pos({int(cx)},{int(cy)})\\fn{d.font}\\fs{int(size)}\\b1\\bord0"
                           f"\\shad{max(1, int(2 * u))}\\4c{_c('000000')}\\4a&H80&\\1c{_c(WHITE)}"
                           f"\\fscx92\\fscy92\\t(0,260,0.5,\\fscx100\\fscy100){fade}", P.ass_text(text))


# ───────────────────────── แอนิเมชันตัวหนังสือ (โหมดไม่มีภาพจริง) ─────────────────────────

PALETTES = [  # (บน, ล่าง, สีเน้น) — สดใสแบบคลิปป้ายยา
    ("FF7A59", "FFB547", "FFF3B0"), ("7B5CFF", "FF6FB5", "FFE66D"), ("00B4D8", "48E5C2", "FFF3B0"),
    ("FF4E8B", "FF9A62", "FFFFFF"), ("2B2D6E", "6C4BD8", "FFD43B"), ("10B981", "84CC16", "FFFFFF"),
]


def anim_background(out, W: int, H: int, k: int = 0) -> None:
    """พื้นหลังแอนิเมชันแบบแฟลต: ไล่สี + วงกลมจางๆ + จุดลาย (ขยับด้วยกล้องตอนเรนเดอร์)"""
    import random
    from PIL import Image, ImageDraw, ImageFilter
    top, bot, acc = PALETTES[k % len(PALETTES)]
    c1, c2 = [tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) for h in (top, bot)]
    w, h = int(W * 1.15), int(H * 1.15)
    im = Image.new("RGB", (w, h))
    px = ImageDraw.Draw(im)
    for y in range(h):
        t = y / max(1, h - 1)
        px.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(c1, c2)))
    rnd = random.Random(k * 7 + 3)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(7):  # วงกลมใหญ่จางๆ
        r = rnd.randint(int(w * 0.12), int(w * 0.45))
        x, y = rnd.randint(-r // 2, w), rnd.randint(-r // 2, h)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rnd.randint(18, 40)))
    layer = layer.filter(ImageFilter.GaussianBlur(18))
    dots = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dots)
    step = int(w / 14)
    for yy in range(0, h, step):  # จุดลายเบาๆ
        for xx in range((yy // step % 2) * step // 2, w, step):
            dd.ellipse([xx - 4, yy - 4, xx + 4, yy + 4], fill=(255, 255, 255, 34))
    im = Image.alpha_composite(Image.alpha_composite(im.convert("RGBA"), layer), dots).convert("RGB")
    im.save(out)


def sparkles(ass: "P.Ass", t0: float, t1: float, cx: float, cy: float, r: float, k: int = 0) -> None:
    """ประกายรูปดาว 4 แฉก วิ้งๆ รอบสินค้า (แบบโฆษณาสินค้า)"""
    import random
    d = _Draw(ass, t0, t1)
    rnd = random.Random(k * 31 + 7)
    for m in range(7):
        a = t0 + rnd.uniform(0, 1.6)
        x, y = cx + rnd.uniform(-r, r), cy + rnd.uniform(-r * 1.1, r * 0.9)
        z = rnd.uniform(28, 60) * d.s
        q = z * 0.18
        star = f"m 0 {-z:.0f} b {q:.0f} {-q:.0f} {q:.0f} {-q:.0f} {z:.0f} 0 b {q:.0f} {q:.0f} {q:.0f} {q:.0f} 0 {z:.0f} " \
               f"b {-q:.0f} {q:.0f} {-q:.0f} {q:.0f} {-z:.0f} 0 b {-q:.0f} {-q:.0f} {-q:.0f} {-q:.0f} 0 {-z:.0f}"
        period = rnd.randint(900, 1600)
        tw = "".join(f"\\t({p},{p + period // 2},\\fscx100\\fscy100\\alpha&H00&)"
                     f"\\t({p + period // 2},{p + period},\\fscx10\\fscy10\\alpha&HFF&)"
                     for p in range(0, int((t1 - a) * 1000), period))
        d.ev(4, a, t1, f"\\an7\\pos({int(x)},{int(y)})\\bord0\\shad0\\blur2\\1c{_c('FFFFFF')}"
                       f"\\fscx10\\fscy10\\alpha&HFF&{tw}\\p1", star + "{\\p0}")


def kinetic(ass: "P.Ass", text: str, t0: float, t1: float, k: int = 0,
            cy: float | None = None, shapes: bool = True) -> list[tuple[float, str]]:
    """ข้อความตัวใหญ่กลางจอ เด้งทีละคำ + รูปทรงตกแต่งลอยไปมา + วงแหวนระเบิดตอนขึ้น คืนจังหวะเสียงเอฟเฟกต์"""
    d = _Draw(ass, t0, t1)
    s, W, H = d.s, d.W, d.H
    acc = PALETTES[k % len(PALETTES)][2]
    cues: list[tuple[float, str]] = []
    cx, cy = W / 2, H * (cy if cy is not None else 0.33 if d.vertical else 0.4)
    # รูปทรงตกแต่ง: วงกลม/วงแหวน/สี่เหลี่ยมหมุน ลอยช้าๆ ทั้งฉาก
    import random
    rnd = random.Random(k * 13 + 1)
    for m in range(5 if shapes else 0):
        x1, y1 = rnd.uniform(0.05, 0.95) * W, rnd.uniform(0.08, 0.92) * H
        x2, y2 = x1 + rnd.uniform(-120, 120) * s, y1 + rnd.uniform(-160, 160) * s
        size = rnd.uniform(40, 110) * s
        shape = _rect(size, size, size / 2) if m % 3 == 0 else _rect(size, size, size * 0.18)
        rot = f"\\frz{rnd.randint(0, 40)}\\t(\\frz{rnd.randint(120, 300)})" if m % 3 else ""
        d.ev(0, t0, t1, f"\\an5\\move({int(x1)},{int(y1)},{int(x2)},{int(y2)})\\bord0\\shad0"
                        f"\\1c{_c('FFFFFF')}\\1a&H{rnd.choice([0xB0, 0xC8, 0xD8]):02X}&{rot}\\fad(300,300)\\p1",
             shape + "{\\p0}")
    # วงแหวนระเบิดหลังตัวหนังสือตอนเริ่ม
    ring = 360 * s
    d.ev(1, t0 + 0.1, t0 + 0.8, f"\\an5\\pos({int(cx)},{int(cy)})\\bord{int(10 * s)}\\shad0\\1a&HFF&"
                                f"\\3c{_c(acc)}\\fscx20\\fscy20\\t(0,600,\\fscx160\\fscy160\\3a&HFF&)\\p1",
         _rect(ring, ring, ring / 2) + "{\\p0}")
    # คำทีละคำ (ช่องว่างในหัวข้อ = แบ่งคำ) — คำสุดท้ายเป็นสีเน้น
    words = [w for w in re.split(r"\s+", text.strip()) if w][:6] or [text]
    lines, cur = [], ""
    for w in words:  # ห่อบรรทัด ~10 ตัวอักษร
        if cur and len(cur) + len(w) > (10 if d.vertical else 22):
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    size = 165 if max(len(x) for x in lines) <= 7 else 140 if max(len(x) for x in lines) <= 10 else 118
    gap = size * 1.12 * s
    y0 = cy - gap * (len(lines) - 1) / 2
    n = 0
    for li, line in enumerate(lines):
        for wi, w in enumerate(line.split(" ")):
            n += 1
        a = t0 + 0.15 + 0.22 * li
        last = li == len(lines) - 1
        d.text(3, a, t1, cx, y0 + gap * li, line, size, acc if last else WHITE, 5,
               f"\\bord{int(9 * s)}\\shad{int(6 * s)}\\4c{_c('000000')}\\4a&H70&"
               f"\\fscx30\\fscy30\\frz{-4 if li % 2 else 4}"
               f"\\t(0,170,\\fscx118\\fscy118\\frz0)\\t(170,300,\\fscx100\\fscy100)"
               f"\\t(300,{int((t1 - a) * 1000)},\\fscx106\\fscy106)\\fad(0,220)")
        cues.append((a, "pop"))
    cues.insert(0, (t0 + 0.05, "whoosh"))
    return cues
