"""⏸ จังหวะเล่า: เว้นตรงรอยต่อประโยคให้คนดูคิดตาม (คำถาม · ก่อนหักมุม · จบประโยค) ไม่เว้นกลางชื่อหรือกลางวลี
เสียงพากย์พูดติดกันแทบไม่หยุด (วัด Paxa 1 ม.ค. 70: หยุดกลางย่อหน้าราว 0.3 วิ ยาวสุด 0.5) คนดูบ่นว่ายัดจนตามไม่ทัน
หาช่วงเงียบที่มีอยู่แล้วในเสียง จับคู่กับรอยต่อประโยคในบท แล้วยืดให้ยาวขึ้น · ไม่มีช่วงเงียบตรงนั้น = ไม่แทรก (กันคำขาด)
ไม่เรียก AI ไม่เสียเครดิตเสียง · เวลาเพิ่มตอนทำคลิป ~0.2 วิ/ฉาก (เพดาน 20 วิ) · คลิปยาวขึ้นไม่เกิน 15%"""
from __future__ import annotations

import re
import subprocess
import time
import wave
from pathlib import Path

ASK = re.compile(r"(?:ไหม|มั้ย|หรือเปล่า|หรือไม่|หรือยัง|อะไร|ทำไม|ยังไง|อย่างไร|ใคร|ที่ไหน|เมื่อไหร่|เมื่อไร|เท่าไหร่|เท่าไร|จริงเหรอ|จริงหรือ)"
                 r"(?:ครับ|คะ|ค่ะ|นะ|กัน|ล่ะ|แน่|ต่อ|ได้)*[\s?？.…\"”]*$|[?？]\s*$")
TWIST = re.compile(r"^(?:แต่(?!ละ|ง|ก่อน)|ทว่า|ที่จริง|ความจริง|แท้จริง|ปรากฏว่า|กลับกลายเป็น|เฉลย|คำตอบ|และแล้ว|สุดท้าย)")
NEXT = re.compile(r"^(?:เพราะ|และ(?!ะ)|เมื่อ|ตอน(?!ที่\s*\d)|ระหว่าง|ลอง|ถ้า|จน|แล้ว|จากนั้น|ต่อมา|หลังจาก|ก่อนหน้า|ดังนั้น|เขา|เธอ|มัน|พวกเขา|ผม|เรา|นี่|นั่น|วันนั้น|ไม่นาน)")
ABBR = re.compile(r"(?:^|\s)[ก-ฮ]{1,4}\.$|\d\.$")
HANG = re.compile(r"(?:ว่า|คือ|ชื่อ|เช่น|ที่|ของ|กับ)$")   # ประโยคยังค้างอยู่ ห้ามเว้นเพิ่ม
WANT = {"ask": .9, "twist": .75, "end": .6, "next": .55, "part": .45}   # วินาทีที่อยากให้เงียบ


def _n(t: str) -> int:
    return len(re.sub(r"[\s\u200b\u200c]", "", t or ""))


def joints(text: str) -> list[tuple[int, str]]:
    """รอยต่อทุกช่องว่างในบท → [(จำนวนตัวอักษรก่อนหน้า, ชนิด)] · ชนิด "" = ช่องว่างธรรมดา (ชื่อคน/วลี) ห้ามเว้นเพิ่ม"""
    out, last = [], 0
    for m in re.finditer(r"\s+", text.strip()):
        t = text.strip()
        a, b = t[:m.start()], t[m.end():]
        k = ""
        if "\n" in m.group() or (re.search(r"[.!?？。…]$", a) and not ABBR.search(a[-8:])):
            k = "end"
        if ASK.search(a[last:][-30:]) and _n(a[last:]) >= 8:
            k = "ask"
        elif TWIST.match(b) and _n(a[last:]) >= 8:
            k = "twist"
        elif not k and NEXT.match(b) and _n(a[last:]) >= 16:
            k = "next"
        elif not k:  # วลียาวต่อวลียาว = คนละความคิด (ชื่อคนสั้นกว่านี้) · ยืดเฉพาะที่เสียงพากย์หยุดเองอยู่แล้ว
            if not HANG.search(a) and _n(a.split()[-1]) >= 12 and _n(b.split()[0]) >= 12:
                k = "part"
        if k:
            last = m.end()
        out.append((_n(a), k))
    return out


def _sil(f: Path) -> list[tuple[float, float]]:
    import voice as V
    return V._silences(f)


def find(text: str, sil: list[tuple[float, float]], dur: float) -> list[tuple[float, float, str, int]]:
    """จับคู่ช่วงเงียบกับรอยต่อประโยค → [(เริ่ม, จบ, ชนิด, ตัวอักษรก่อนหน้า)]"""
    js = joints(text)
    sil = [(a, min(b, dur)) for a, b in sil if b - a >= .15 and a > .25 and b < dur - .2]
    total, quiet = _n(text), sum(b - a for a, b in sil)
    if not total or not any(k for _, k in js) or not sil:
        return []
    cps = total / max(.5, dur - quiet)
    at, acc = [], 0.0
    for a, b in sil:
        at.append((a - acc) * cps)   # ตัวอักษรที่น่าจะพูดไปแล้วตอนเริ่มเงียบ
        acc += b - a
    tol = max(5.0, min(12.0, total * .09))
    got, used = [], set()
    for c, k in js:
        if not k:
            continue
        cand = sorted((abs(x - c), i) for i, x in enumerate(at) if i not in used and abs(x - c) <= (tol if k != "part" else tol * .6))
        for d, i in cand:
            weak = min((abs(at[i] - c2) for c2, k2 in js if not k2), default=99)
            if weak + 1.5 < d:       # ช่วงเงียบนี้ใกล้ช่องว่างกลางวลี/ชื่อมากกว่า → ไม่ใช่รอยต่อประโยค
                continue
            if k == "part" and sil[i][1] - sil[i][0] < .25:
                continue
            used.add(i)
            got.append((*sil[i], k, c))
            break
    got.sort()
    return [g for n, g in enumerate(got) if not n or g[3] > got[n - 1][3]]


def _pcm(f: Path):
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-ac", "1", "-ar", "44100", "-f", "s16le", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.int16)


def stretch(f: Path, adds: list[tuple[float, float]], out: Path) -> Path:
    """แทรกความเงียบ [(กลางช่วงเงียบเดิม, วินาทีที่เพิ่ม)]"""
    import numpy as np
    x = _pcm(f)
    parts, p = [], 0
    for t, s in sorted(adds):
        i = max(p, min(len(x), int(t * 44100)))
        parts += [x[p:i], np.zeros(int(s * 44100), np.int16)]
        p = i
    y = np.concatenate(parts + [x[p:]])
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(y.tobytes())
    return out


def cues(text: str, hits: list[tuple[float, float, str, int]], adds: list[float], dur: float) -> list[list]:
    """ซับแยกตามประโยคตามเวลาจริงหลังเว้นจังหวะ [[เริ่ม, ยาว, ข้อความ]] (นับจากต้นเสียง)"""
    t, out, p, t0, shift = text.strip(), [], 0, 0.0, 0.0
    ends = {c: (a, b, s) for (a, b, _, c), s in zip(hits, adds)}
    for m in re.finditer(r"\s+", t):
        h = ends.pop(_n(t[:m.start()]), None)
        if not h:
            continue
        out.append([round(t0, 3), round(h[0] + shift - t0, 3), t[p:m.start()]])
        shift += h[2]
        p, t0 = m.end(), h[1] + shift
    out.append([round(t0, 3), round(dur + shift - t0, 3), t[p:]])
    return out if all(d > .2 and s for _, d, s in out) else []


def run(narrs: list, texts: list[str], workdir: Path, skip=lambda k: False, cap: float = .15, base=lambda k: .25, limit: float = 20) -> tuple[list, dict, dict]:
    """→ (เสียงที่เว้นจังหวะแล้ว, {ฉาก: ซับตามเวลาจริง}, {ฉาก: เว้นเพิ่มท้ายฉาก})"""
    t_ = time.time()
    n = len(texts)
    narrs, plan, tail, total = list(narrs), {}, {}, 0.0
    import pipeline as P
    for k in range(n):
        if not narrs[k] or skip(k) or time.time() - t_ > limit:
            continue
        try:
            d = P.probe(Path(narrs[k]))["duration"]
            total += d
            hits = find(texts[k], _sil(Path(narrs[k])), d)
            adds = [max(0.0, WANT[h[2]] - (h[1] - h[0])) for h in hits]
            if any(a >= .08 for a in adds):
                plan[k] = (hits, adds, d)
        except Exception as e:
            print("⏸ หาจังหวะเว้นไม่ได้:", str(e)[-120:])
        if k + 1 < n:  # ทรานซิชันกินช่วงเงียบท้ายฉาก (วัดจริงเหลือ 0.2-0.5 วิ) → เติมให้ · จบด้วยคำถาม = นานขึ้นให้คนดูคิด
            tail[k] = base(k) + (.35 if ASK.search((texts[k] or "")[-30:]) else 0)
    room = max(3.0, total * cap)
    need = sum(sum(a) for _, a, _ in plan.values()) + sum(tail.values())
    f = min(1.0, room / need) if need else 1.0
    cu = {}
    for k, (hits, adds, d) in plan.items():
        adds = [round(a * f, 3) for a in adds]
        try:
            out = workdir / f"narr_{k:03}_p.wav"
            stretch(Path(narrs[k]), [((h[0] + h[1]) / 2, a) for h, a in zip(hits, adds) if a >= .05], out)
            adds = [a if a >= .05 else 0.0 for a in adds]
            cu[k] = cues(texts[k], hits, adds, d)
            narrs[k] = out
        except Exception as e:
            print("⏸ เว้นจังหวะฉากนี้ไม่ได้:", str(e)[-120:])
    tail = {k: round(v * f, 3) for k, v in tail.items()}
    m = sum(len(p[0]) for p in plan.values())
    print(f"⏱ ⏸ เว้นจังหวะให้คิดตาม {m} จุด + ท้ายฉาก {len(tail)} จุด · คลิปยาวขึ้น {min(need, room):.1f} วิ · {time.time() - t_:.1f} วิ")
    return narrs, cu, tail
