"""🇯🇵 ชื่อญี่ปุ่นตัวโรมัน (Tokitokoro, Aruto) → คำอ่านไทย ตามกฎเสียงญี่ปุ่น · ไม่ใช้ AI ไม่ใช้เน็ต ผลเหมือนเดิมทุกครั้ง
ใช้ตอนที่ถาม Gemini ไม่ได้ (โควตาฟรีเต็ม) — เดิมส่งตัวอังกฤษดิบให้เสียงพากย์ เลยอ่านเป็นภาษาอื่น"""
import re
from pathlib import Path

_S = re.compile(r"(sh|ch|ts|[kstnhfmyrwgzjdbp])?(y)?(aa|ai|ii|uu|ei|ee|ou|oo|oh(?![aiueoy])|[aiueo])(?:(n|m(?=[bmp]))(?![aiueoy]))?(?:(k)(?=k)|(t)(?=t|ch)|(p)(?=p)|(s)(?=s))?")
# พยัญชนะ: ต้นคำ / กลางคำ (หลักเขียนทับศัพท์ญี่ปุ่น: คาคาชิ → คากาชิ แต่ต้นคำยังเป็น ค)
_C = {"k": "คก", "t": "ทต", "ch": "ชจ", "s": "ซซ", "ts": "ซซ", "sh": "ชช", "n": "นน", "h": "ฮฮ", "f": "ฟฟ", "m": "มม", "y": "ยย", "r": "รร",
      "w": "วว", "g": "กก", "z": "ซซ", "j": "จจ", "d": "ดด", "b": "บบ", "p": "พป", "": "ออ"}
_not: set | None = None


def english(w: str) -> bool:
    """คำอังกฤษ/ชื่อฝรั่งที่หน้าตาเหมือนญี่ปุ่น (unite, are, Maria) → ไม่แตะ"""
    global _not
    if _not is None:
        try:
            _not = set(Path(__file__).with_name("romaji_not.txt").read_text(encoding="utf-8").split())
        except Exception:
            _not = set()
    return w in _not


def thai(word: str) -> str:
    """→ คำอ่านไทย · ไม่ใช่คำญี่ปุ่น/ไม่แน่ใจ → "" """
    w = (word or "").lower().replace("ō", "ou").replace("ū", "uu")
    if not re.fullmatch(r"[a-z]{4,24}(?:-[a-z]{2,24})*", w) or not _S or english(w):
        return ""
    if "-" in w:  # Shin-Osaka
        ps = [thai(p) for p in w.split("-")]
        return "".join(ps) if all(ps) else ""
    i, syl = 0, []
    while i < len(w):
        m = _S.match(w, i)
        if not m:
            return ""
        syl.append(m)
        i = m.end()
        if m[5] is None and m[6] is None and m[7] is None and m[8] is None:
            continue
    if len(syl) < 2:
        return ""
    out = []
    for k, m in enumerate(syl):
        c, v = _C[m[1] or ""][1 if k else 0], m[3]
        if m[2]:  # kya kyu kyo
            if not m[1]:
                c = "ย"
            elif m[1] in ("sh", "ch", "ts", "y", "w", "j"):
                return ""
        end = "น" if m[4] == "n" else "ม" if m[4] else "ก" if m[5] else "ต" if m[6] else "ป" if m[7] else "ส" if m[8] else ""
        last = k == len(syl) - 1 and not end
        y = bool(m[2] and m[1])
        if v == "ai":
            out.append(f"ไ{c}ย" if y else f"ไ{c}")
            out[-1] += end
        elif v in ("a", "aa"):
            q = f"{c}ย" if y else c
            out.append(f"{q}ั{end}" if end else f"{q}ะ" if last and v == "a" else f"{q}า")
        elif v in ("i", "ii"):
            out.append(c + ("ี" if v == "ii" else "ิ") + end)
        elif v in ("u", "uu"):
            if y:
                out.append(f"{c}ิว" + end)
            elif v == "u":
                out.append(c + ("ึ" if m[1] in ("s", "ts", "z") else "ุ") + end)
            else:
                out.append(f"{c}ู" + end)
        elif v in ("e", "ei", "ee"):
            out.append(f"เ{c}็{end}" if end else f"เ{c}ะ" if last and v == "e" else f"เ{c}")
        else:
            if y:
                out.append(f"เ{c}ียว" + end)
            else:
                out.append((f"{c}็อ{end}" if end in ("ก", "ต", "ป", "ส") else f"โ{c}{end}") if end else f"โ{c}ะ" if last and v == "o" else f"โ{c}")
    return "".join(out)
