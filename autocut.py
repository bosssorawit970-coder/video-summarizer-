"""🎬 ตัดต่อคลิปยาวให้เสร็จทั้งคลิป: บท + เสียงพากย์ของบอส + รูป/คลิปของบอส → วิดีโอพร้อมอัป
ใช้ช็อตลิสต์ที่จับเวลากับเสียงจริงแล้ว (shots.align) → แต่ละช็อต = 1 ฉาก
  ภาพ: รูป/คลิปของบอสก่อน → (เลือกได้) หาภาพฟรีให้ช็อตที่ว่าง → ที่เหลือใช้รูปของบอสซ้ำ สลับมุมกล้อง
  ฉาก: กล้องเคลื่อนตามอารมณ์ · ทรานซิชัน · ซับตามเสียง · กราฟิกตัวเลข · เสียงประกอบ (คลังเสียงของบอส)
  เสียงพากย์: ปูไฟล์ต้นฉบับเต็มทั้งไฟล์ทีหลัง (ไม่ตัดต่อเสียงพากย์เลย → ตรงเวลาเป๊ะ ไม่มีสะดุด)"""
from __future__ import annotations

import json
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import pipeline as P
import story as ST

MIN_SHOT = 1.2  # ช็อตสั้นกว่านี้ (วิ) รวมกับช็อตก่อนหน้า ภาพไม่กระพริบเร็วเกิน
GROUP = 20      # ให้ตรงกับ story.join_xfade (คลิปยาวต่อทีละ 20 ฉาก แล้วต่อชุดแบบไม่มีทรานซิชัน)


def _silences(voice: Path) -> list[tuple[float, float]]:
    """ช่วงเงียบในเสียงพากย์ (ระดับเงียบเทียบกับความดังเฉลี่ยของเสียงบอสเอง)"""
    import re
    import subprocess
    import live as LV
    voice = LV.gap_file(voice)  # 🔊 มีเสียงจริงแทรก → จับจังหวะจากพากย์ล้วน ไม่งั้นนับเสียงในคลิปเป็นคำพูด
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(voice), "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=600)
    m = re.search(r"mean_volume: (-?[\d.]+) dB", r.stderr)
    mean = float(m.group(1)) if m else -24.0
    n = max(-50.0, min(-25.0, mean - 12))
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(voice), "-af", f"silencedetect=n={n:.1f}dB:d=0.15",
                        "-f", "null", "-"], capture_output=True, text=True, timeout=600)
    st = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    if len(en) < len(st):
        en.append(1e9)  # เงียบยาวจนจบไฟล์
    return [(max(0.0, a), b) for a, b in zip(st, en)]


def _speech_segments(sil: list[tuple[float, float]], total: float) -> list[tuple[float, float]]:
    segs, t = [], 0.0
    for a, b in sil:
        if a > t + 0.02:
            segs.append((t, min(a, total)))
        t = max(t, b)
    if t < total - 0.02:
        segs.append((t, total))
    return [x for x in segs if x[1] - x[0] > 0.05]


def realign(shots: list[dict], voice: Path) -> int:
    """🎯 จัดเวลาทุกประโยคใหม่จากจังหวะพูดจริง (ไม่เชื่อเวลาจากถอดเสียงอย่างเดียว — จับคู่คำผิดที่ทำให้คลาดหลายวิ)
    แต่ละประโยค/กลุ่มประโยคต้องเริ่มที่จุดหลังเว้นหายใจ และใช้เวลาพูดสมกับจำนวนตัวอักษร (ความเร็วพูดของบอสเอง)
    ประโยคที่พูดต่อกันไม่เว้นช่วง → แบ่งเวลาในกลุ่มตามจำนวนตัวอักษร"""
    import math
    total = float(P.probe(voice)["duration"])
    sil = _silences(voice)
    segs = _speech_segments(sil, total)
    body = [x for x in shots if not x.get("head") and (x.get("text") or "").strip()]
    if len(segs) < 3 or len(body) < 3:
        return 0
    starts = [a for a, _ in segs]                 # จุดเริ่มพูดหลังเว้นหายใจ (ผู้สมัครเป็นต้นประโยค)
    cum = [0.0]
    for a, b in segs:
        cum.append(cum[-1] + (b - a))             # เวลาพูดสะสม (ไม่นับช่วงเงียบ)
    spk = cum[-1]
    chars = [max(2, len(re.sub(r"\s+", "", x["text"]))) for x in body]
    cc = [0]
    for c in chars:
        cc.append(cc[-1] + c)
    rate = cc[-1] / max(1.0, spk)                 # ตัวอักษรต่อวินาที (เวลาพูดจริง)
    N, M = len(body), len(segs)
    prior = [float(x["start"]) for x in body]
    INF = float("inf")
    best = [[INF] * (M + 1) for _ in range(N + 1)]
    back: list[list] = [[None] * (M + 1) for _ in range(N + 1)]
    best[0][0] = 0.0
    MAXL, MAXS = 5, 40
    for i in range(N):
        for j in range(M):
            c0 = best[i][j]
            if c0 == INF:
                continue
            pi = min(10.0, abs(starts[j] - prior[i])) * 0.04   # เวลาจากถอดเสียง = ตัวช่วยเบาๆ
            for k in range(i + 1, min(N, i + MAXL) + 1):
                want = (cc[k] - cc[i]) / rate
                for m in range(j + 1, min(M, j + MAXS) + 1):
                    got = cum[m] - cum[j]
                    if got > want * 3 + 3:
                        break
                    if k < N and m == M:
                        continue
                    if k == N and m != M:
                        continue
                    w = math.log(max(0.05, got) / max(0.3, want))
                    cost = c0 + pi + w * w * (1 + 0.15 * (k - i)) + 0.35 * (k - i - 1)
                    if cost < best[k][m]:
                        best[k][m] = cost
                        back[k][m] = (i, j)
    if best[N][M] == INF:
        return 0
    groups, k, m = [], N, M
    while k:
        i, j = back[k][m]
        groups.append((i, k, j, m))
        k, m = i, j
    groups.reverse()

    def at(sp: float) -> float:  # เวลาพูดสะสม → เวลาจริง
        for q, (a, b) in enumerate(segs):
            if cum[q + 1] >= sp - 1e-9:
                return a + (sp - cum[q])
        return segs[-1][1]
    moved = 0
    for i, k, j, m in groups:
        for n in range(i, k):
            sp = cum[j] + (cum[m] - cum[j]) * (cc[n] - cc[i]) / max(1, cc[k] - cc[i])
            t = at(sp)
            if n > i:  # ในกลุ่ม (พูดต่อกัน): เวลาจากถอดเสียงอยู่ในช่วงที่สมเหตุสมผล → เชื่อถอดเสียง (แม่นกว่าเฉลี่ยตัวอักษร)
                lo = float(body[n - 1]["start"]) + 0.5
                hi = segs[m - 1][1] - 0.5
                if lo < prior[n] < hi and abs(prior[n] - t) < 2.0:
                    t = prior[n]
                near = [a for a in starts[j:m] if abs(a - t) < 0.5]
                if near:
                    t = min(near, key=lambda a: abs(a - t))
            else:
                t = starts[j]
            t = max(0.0, t - 0.08)
            if abs(t - float(body[n]["start"])) > 0.3:
                moved += 1
            body[n]["start"] = round(t, 2)
            # จบที่พูดจริง = จุดเงียบก่อนประโยคถัดไป
        last_end = segs[m - 1][1]
        body[k - 1]["_said"] = round(min(last_end + 0.1, total), 2)
    for n, x in enumerate(body):
        nxt = float(body[n + 1]["start"]) if n + 1 < N else total
        x["end"] = round(nxt, 2)
        if "_said" not in x or float(x["_said"]) > nxt:
            x["_said"] = round(nxt, 2)
    for q, x in enumerate(shots):
        if x.get("head"):
            n2 = next((y for y in shots[q + 1:] if not y.get("head")), None)
            if n2:
                x["start"] = x["end"] = n2["start"]
    return moved


def _implausible(shots: list[dict], voice: Path) -> int:
    """นับประโยคที่เวลาผิดชัดเจน: พูดเร็ว/ช้าเกินที่คนพูดได้ (ตัวอักษรต่อวินาทีของเวลาพูดจริง)"""
    total = float(P.probe(voice)["duration"])
    segs = _speech_segments(_silences(voice), total)

    def sp(a: float, b: float) -> float:
        return sum(max(0.0, min(b, y) - max(a, x)) for x, y in segs)
    bad = 0
    for x in shots:
        if x.get("head") or not (x.get("text") or "").strip():
            continue
        c = len(re.sub(r"\s+", "", x["text"]))
        r = c / max(0.1, sp(float(x["start"]), float(x.get("_said") or x["end"])))
        bad += r > 30 or r < 5
    return bad


def _loud(voice: Path) -> tuple["np.ndarray", float]:
    """ความดังทุก 10 มิลลิวินาที (dB) + ความยาวไฟล์ — ใช้หาจุดเว้นหายใจสั้นๆ ที่ silencedetect มองไม่เห็น"""
    import subprocess
    import live as LV
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(LV.gap_file(voice)), "-ac", "1", "-ar", "16000",
                          "-f", "s16le", "-"], capture_output=True, timeout=600).stdout
    x = np.frombuffer(raw[:len(raw) // 2 * 2], np.int16)
    n = len(x) // 160
    e = np.empty(n)
    for a in range(0, n, 60000):  # ทีละ 10 นาที ไม่กินแรม
        f = x[a * 160:(a + 60000) * 160].astype(np.float32) / 32768
        f = f[:len(f) // 160 * 160].reshape(-1, 160)
        e[a:a + len(f)] = (f ** 2).mean(1)
    e = np.convolve(e, np.ones(2) / 2, "same")
    return 10 * np.log10(e + 1e-12), len(x) / 16000


def fit_voice(shots: list[dict], voice: Path) -> int:
    """🎯 จัดต้นประโยคทุกประโยคพร้อมกัน (คิดทั้งคลิป ไม่ใช่ทีละประโยค): ต้องเริ่มหลังจุดเว้นหายใจ
    ความยาวต้องพอดีกับจำนวนตัวอักษร และไม่ห่างจากเวลาที่ถอดเสียงได้ — เดิมดูดเข้าจุดเว้นที่ใกล้สุดทีละประโยค
    จึงไปเกาะจุดเว้นกลางประโยค ภาพ/ซับมาก่อนหรือช้ากว่าเสียง ~1 วิ (คลิปดูม 16 จาก 125 ประโยค)
    คืนจำนวนประโยคที่ขยับ · 0 = จัดไม่ได้ (ใช้วิธีเดิม)"""
    import math
    body = [(i, x) for i, x in enumerate(shots) if not x.get("head") and (x.get("text") or "").strip()]
    db, total = _loud(voice)
    N = len(body)
    if N < 3 or len(db) < 200:
        return 0
    q = db < np.percentile(db, 90) - 27
    edge = np.flatnonzero(np.diff(np.concatenate([[0], q.astype(np.int8), [0]])))
    runs = [(float(a) * .01, float(b) * .01) for a, b in zip(edge[::2], edge[1::2]) if b - a >= 3]
    cum = np.concatenate([[0], np.cumsum(~q)]) * .01
    spk = lambda t: float(cum[max(0, min(len(cum) - 1, int(round(t * 100))))])  # วินาทีที่พูดจริงสะสม
    if len(runs) < N / 3 or cum[-1] < 5:
        return 0
    chars = [max(2, len(re.sub(r"[^\u0e01-\u0e30\u0e32\u0e33\u0e40-\u0e45A-Za-z0-9]", "", x["text"]))) for _, x in body]
    rate = sum(chars) / cum[-1]
    raw = [float(x["start"]) for _, x in body]
    first = next((b for a, b in runs if a < .05), 0.0)
    cand = [[(min(first, raw[0] + 1.0), 1.0)]]
    for k in range(1, N):
        c = [(b, b - a) for a, b in runs if abs(b - raw[k]) <= 1.6]
        if not any(abs(b - raw[k]) < .12 for b, _ in c):
            c.append((raw[k] + .08, 0.0))  # พูดต่อกันไม่เว้น = เชื่อเวลาจากถอดเสียง
        cand.append(c)
    cand.append([(total, 1.0)])
    best: list[dict] = [{0: (0.0, 0)}]
    for k in range(1, N + 1):
        cur = {}
        for n, (t, p) in enumerate(cand[k]):
            u = 0.0
            if k < N:
                u = .3 * min(1.2, abs(t - raw[k] - .1)) + .5 * (1 - min(p, .25) / .25)
                if body[k][0] - body[k - 1][0] > 1 and p < .45:
                    u += 1.2  # ขึ้นบทใหม่ = เว้นยาวกว่าปกติเสมอ
            for m, (c0, _) in best[k - 1].items():
                t0 = cand[k - 1][m][0]
                if t <= t0 + .35:
                    continue
                z = c0 + u + 2 * abs(math.log(max(.05, spk(t) - spk(t0)) * rate / chars[k - 1]))
                if k < N:
                    z += .1 * min(1.0, abs((t - raw[k]) - (t0 - raw[k - 1])))
                if n not in cur or z < cur[n][0]:
                    cur[n] = (z, m)
        if not cur:
            return 0
        best.append(cur)
    n, at = 0, [0.0] * N
    for k in range(N, 0, -1):
        n = best[k][n][1]
        at[k - 1] = cand[k - 1][n][0]
    moved = 0
    for k, (_, x) in enumerate(body):
        t = round(max(0.0, float(at[k]) - .08), 2)
        moved += abs(t - raw[k]) > .05
        x["start"] = t if k else raw[0]
    for k, (_, x) in enumerate(body):
        x["end"] = nxt = float(body[k + 1][1]["start"]) if k + 1 < N else round(max(float(x["end"]), 0.0) or total, 2)
        lim = at[k + 1] if k + 1 < N else total
        gap = next((a for a, b in runs if abs(b - lim) < .02 and a > at[k] + .3), None)
        x["_said"] = round(min(gap + .1, nxt), 2) if gap else nxt
    for i, x in enumerate(shots):  # ชื่อบทเลื่อนตามช็อตแรกของบท
        if x.get("head"):
            n2 = next((y for y in shots[i + 1:] if not y.get("head")), None)
            if n2:
                x["start"] = x["end"] = n2["start"]
    return max(1, moved)


def time_lines(shots: list[dict], voice: Path) -> tuple[list[dict], str, int]:
    """🎯 เวลาซับ/เปลี่ยนภาพ: ลองทุกวิธี แล้วเลือกแบบที่มีประโยคเวลาผิดน้อยกว่า
    ก) เชื่อเวลาจากการฟังเสียง แล้วขยับเข้าจุดเว้นหายใจใกล้ๆ  ข) จัดใหม่ทั้งคลิปจากจังหวะพูด (ใช้เมื่อฟังเสียงพลาดหนัก)
    คืน (ช็อตที่จัดเวลาแล้ว, วิธีที่เลือก, จำนวนประโยคที่ยังน่าสงสัย)"""
    try:
        f = [dict(x) for x in shots]
        if fit_voice(f, voice):
            bf = _implausible(f, voice)
            if bf == 0:
                return f, "fit", 0
        else:
            f, bf = None, 999
    except Exception as e:
        print("จัดเวลาทั้งคลิปพร้อมกันไม่ได้ (ใช้วิธีเดิม):", str(e)[-200:])
        f, bf = None, 999
    a = [dict(x) for x in shots]
    snap_to_voice(a, voice)
    try:
        ba = _implausible(a, voice)
    except Exception:
        return a, "snap", -1
    if f and bf <= ba:
        return f, "fit", bf  # เท่ากัน = เชื่อแบบคิดทั้งคลิป
    if ba == 0:
        return a, "snap", 0
    b = [dict(x) for x in shots]
    try:
        if realign(b, voice):
            bb = _implausible(b, voice)
            if bb < min(ba, bf if f else 999):
                return b, "realign", bb
    except Exception as e:
        print("จัดเวลาใหม่ทั้งคลิปไม่ได้:", str(e)[-200:])
    return a, "snap", ba  # fit แพ้ snap ไปแล้วด้านบน


def snap_to_voice(shots: list[dict], voice: Path) -> int:
    """🎯 ขยับเวลาแต่ละประโยคให้ตรงจังหวะพูดจริง (เวลาจากถอดเสียงบางประโยคเป็นค่าประมาณ คลาดได้หลายวิ)
    เริ่มประโยค = จุดที่เสียงเริ่มหลังช่วงเงียบที่ใกล้ที่สุด · จบที่พูดจริง (_said) = จุดเริ่มเงียบก่อนประโยคถัดไป"""
    try:
        sil = _silences(voice)
    except Exception as e:
        print("หาช่วงเงียบในเสียงพากย์ไม่ได้:", str(e)[-200:])
        return 0
    if not sil:
        return 0
    onsets = [b for a, b in sil if b < 1e8]
    body = [x for x in shots if not x.get("head") and (x.get("text") or "").strip()]
    moved, prev = 0, -1.0
    for k, x in enumerate(body):
        t = float(x["start"])
        win = 1.2 if k else 0.8
        c = [o for o in onsets if abs(o - t) <= win and o > prev + 0.4]
        if c:
            o = min(c, key=lambda o: abs(o - t))
            if abs(o - t) > 0.05:
                moved += 1
            x["start"] = round(max(0.0, o - 0.08), 2)  # เผื่อหัวคำนิดหนึ่ง
        prev = float(x["start"])
    for k, x in enumerate(body):
        nxt = float(body[k + 1]["start"]) if k + 1 < len(body) else float(x["end"])
        if k + 1 < len(body):
            x["end"] = nxt
        # จบที่พูดจริง = ช่วงเงียบสุดท้ายที่เริ่มก่อนประโยคถัดไป และยาวไปจนเกือบถึงประโยคถัดไป
        gaps = [a for a, b in sil if float(x["start"]) + 0.3 < a < nxt and b >= nxt - 0.25]
        x["_said"] = round(min(gaps) + 0.1, 2) if gaps else nxt
    for k, x in enumerate(shots):  # ชื่อบทเลื่อนตามช็อตแรกของบท
        if x.get("head"):
            n2 = next((y for y in shots[k + 1:] if not y.get("head")), None)
            if n2:
                x["start"] = x["end"] = n2["start"]
    return moved


def _pic(s: dict) -> str:
    return str(s.get("own") or s.get("hold") or s.get("auto") or "")


def _scenes(shots: list[dict], total: float) -> list[dict]:
    """ช็อตลิสต์ → ฉาก (start = เริ่มพูด · a/b = ช่วงเวลาของฉากบนไทม์ไลน์ ไม่มีช่องว่าง)"""
    body = [dict(s, _is=[i]) for i, s in enumerate(shots) if not s.get("head") and ((s.get("text") or "").strip() or s.get("live"))]
    out: list[dict] = []
    for s in body:
        if out and not s.get("live") and not out[-1].get("live") and (float(s["end"]) - float(s["start"]) < MIN_SHOT
                    or float(out[-1]["end"]) - float(out[-1]["start"]) < MIN_SHOT) and not (_pic(s) and _pic(out[-1])):  # ต่างคนต่างมีภาพ → ไม่รวม (เดิมรวมแล้วคลิปสั้น 0.9 วิของประโยคแรกวนกระพริบทับรูปของประโยคหลัง)
            prev = out[-1]  # รวมเข้าฉากก่อนหน้า
            prev["text"] = (prev["text"] + " " + s["text"]).strip()
            prev["end"] = s["end"]
            if s.get("_said"):
                prev["_said"] = s["_said"]
            prev["own"] = prev.get("own") or s.get("own")
            prev["search"] = prev.get("search") or s.get("search")
            prev["_is"] = prev["_is"] + s["_is"]
            continue
        out.append(s)
    for k, s in enumerate(out):
        s["a"] = 0.0 if k == 0 else float(s["start"])
        if k:  # ✂️ บอสยืด/หดฉากในหน้าตัดต่อ: เลื่อนจุดเปลี่ยนภาพ (เสียงพากย์ไม่เลื่อน) · ฉากข้างๆ เหลืออย่างน้อย 0.4 วิ
            try:
                off = max(-2.0, min(2.0, float(s.get("a_off") or 0)))
            except (TypeError, ValueError):
                off = 0.0
            if off:
                nxt = float(out[k + 1]["start"]) if k + 1 < len(out) else float(total)
                s["a"] = max(out[k - 1]["a"] + 0.4, min(nxt - 0.4, s["a"] + off))
    for k, s in enumerate(out):
        s["b"] = out[k + 1]["a"] if k + 1 < len(out) else float(total)
    return [s for s in out if s["b"] - s["a"] > 0.05]


ASSIGN_PROMPT = """The user made a Thai long video: a voice-over script split into numbered lines, and {n} of their own
images/clips (numbered Image 1..{n}, shown below). Pick the image that should be ON SCREEN while each line is spoken.
Rules:
- Give each line the number of the image whose subject is what that line talks about.
- Consecutive lines that keep talking about the same subject should keep the SAME image (a story stays on a picture
  while it talks about it) — do not jump to unrelated images.
- Use 0 only when no image fits that line at all (it will keep showing the previous image).
- Never put an image on a line about something clearly different. Every image should appear at least once where it fits best.
- The images are usually in story order (Image 1 = beginning) but trust the content first.
Lines:
{lines}
Reply JSON only: {{"lines": [{{"id": 1, "img": 2}}]}} with one item per line."""


def _clip_assign(queries: list[str], refs: list[Path], emb=None) -> list[int | None] | None:
    """🧠 การ์ดจอจับคู่รูปกับประโยค (คำค้นภาษาอังกฤษของแต่ละช็อต) — ต่อเนื่องเป็นช่วงๆ ไม่สลับรูปไปมา (Viterbi)"""
    import smart as SM
    if not emb and not SM.ready():
        return None
    te, ie = emb or (SM.text_emb, SM.image_emb)
    thumbs = [r.with_suffix(".png") if r.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm", ".mkv")
              and r.with_suffix(".png").exists() else r for r in refs]
    S = te([q or "a photo" for q in queries]) @ ie(thumbs).T if emb else \
        SM.fit_matrix([{"image": q or "a photo"} for q in queries], thumbs)      # (ประโยค, รูป)
    n, m = S.shape
    order = np.array([[abs(i / max(1, n - 1) - k / max(1, m - 1)) for k in range(m)] for i in range(n)])
    U = S - 0.03 * order                                              # รูปเรียงตามเรื่องเล็กน้อย
    SW = 0.02                                                         # ค่าสลับรูป (ให้ใช้รูปเดิมต่อถ้าใกล้เคียง)
    best, back = U[0].copy(), np.zeros((n, m), int)
    for i in range(1, n):
        stay = best
        jump = best.max() - SW
        back[i] = np.where(stay >= jump, np.arange(m), best.argmax())
        best = np.maximum(stay, jump) + U[i]
    out = [int(best.argmax())]
    for i in range(n - 1, 0, -1):
        out.append(int(back[i][out[-1]]))
    out.reverse()
    return [k if S[i, k] > 0.18 else None for i, k in enumerate(out)]


def assign_own(texts: list[str], refs: list[Path], queries: list[str] | None = None) -> list[int | None]:
    """จับคู่รูป/คลิปของบอสกับทุกประโยค (รูปเดียวใช้ต่อเนื่องหลายประโยคได้ ตามเรื่องที่พูด) → ลำดับรูปต่อประโยค
    AI ใช้ไม่ได้ → แบ่งเป็นช่วงตามลำดับชื่อไฟล์ (รูปที่ 1 = ต้นเรื่อง)"""
    n, m = len(texts), len(refs)
    if not n or not m:
        return [None] * n
    order = [min(m - 1, int(i * m / n)) for i in range(n)]

    def fallback():
        if queries:
            try:
                r = _clip_assign(queries, refs)
                if r and any(v is not None for v in r):
                    return r
            except Exception as e:
                print("การ์ดจอจับคู่รูปไม่ได้:", str(e)[-200:])
        return order
    if not ST.vision_ready():
        return _spread(fallback(), refs, queries)
    parts = []
    for k, r in enumerate(refs, 1):
        img = ST._thumb_part(r)
        if img:
            parts += [{"text": f"Image {k}:"}, img]
    lines = "\n".join(f"{i + 1}. {t[:160]}" for i, t in enumerate(texts))
    try:
        data = P._parse_json(P._ask_gemini(ASSIGN_PROMPT.format(n=m, lines=lines), parts))
    except Exception as e:
        print("AI จับคู่รูปกับประโยคไม่ได้ ใช้การ์ดจอ/ลำดับชื่อไฟล์แทน:", e)
        return _spread(fallback(), refs, queries)
    out: list[int | None] = [None] * n
    for x in data.get("lines") or []:
        try:
            i, k = int(x.get("id") or 0) - 1, int(x.get("img") or 0) - 1
        except (TypeError, ValueError):
            continue
        if 0 <= i < n and 0 <= k < m:
            out[i] = k
    if not any(v is not None for v in out):
        return _spread(fallback(), refs, queries)
    for k in range(m):  # รูปที่ AI ไม่ได้ใช้ → ใส่ประโยคที่ว่างใกล้ตำแหน่งตามลำดับเรื่อง
        if k not in out:
            want = min(n - 1, int(k * n / m))
            free = sorted((i for i in range(n) if out[i] is None), key=lambda i: abs(i - want))
            if free:
                out[free[0]] = k
    return _spread(out, refs, queries)


def _spread(out: list, refs: list[Path], queries: list[str] | None) -> list:
    """🔁 ไม่ให้รูปเดียวกันกินหลายสิบช็อต (เคยได้โปสเตอร์รวมนักแสดงรูปเดียว 52 ช็อตจาก 207)
    รูปละไม่เกิน ~1.6 เท่าของค่าเฉลี่ย และติดกันไม่เกิน 3 ช็อต → ส่วนที่เกินใช้รูปอื่นของบอสที่ตรงรองลงมา/ยังใช้น้อย
    (การ์ดจอให้คะแนน · ไม่มีการ์ดจอ = รูปที่อยู่ใกล้ตำแหน่งเรื่อง) · ไม่มีรูปที่เหมาะ = ปล่อยว่างให้โปรแกรมหาภาพจริงจากเน็ต"""
    import math
    from collections import Counter
    n, m = len(out), len(refs)
    if m < 2 or not n:
        return out
    S = None
    if queries:
        try:
            import smart as SM
            if SM.ready():
                thumbs = [r.with_suffix(".png") if r.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm", ".mkv")
                          and r.with_suffix(".png").exists() else r for r in refs]
                S = SM.fit_matrix([{"image": q or "a photo"} for q in queries], thumbs)
        except Exception as e:
            print("ให้คะแนนรูปของบอสไม่ได้ (ใช้ลำดับเรื่องแทน):", str(e)[-120:])
    cap, run_cap = max(4, math.ceil(1.6 * n / m)), 3
    uses: Counter = Counter()
    moved = 0
    for i in range(n):
        k = out[i]
        if k is None:
            continue
        run = 0
        while run < i and out[i - 1 - run] == k:
            run += 1
        if uses[k] >= cap or run >= run_cap:
            prev = out[i - 1] if i else None
            pos = i / max(1, n - 1)
            key = (lambda c: (-float(S[i, c]), uses[c])) if S is not None else (lambda c: (abs(c / max(1, m - 1) - pos), uses[c]))
            pick = None
            for c in sorted(range(m), key=key):
                if c in (k, prev) or uses[c] >= cap:
                    continue
                if S is not None and float(S[i, c]) < float(S[i, k]) - 0.04:
                    break  # รูปที่เหลือไม่ตรงพอ → ปล่อยว่างดีกว่าใส่รูปไม่เกี่ยว
                pick = c
                break
            out[i] = pick
            moved += 1
        if out[i] is not None:
            uses[out[i]] += 1
    if moved:
        print(f"🔁 กระจายรูปของบอส: ย้าย {moved} ช็อตที่ใช้รูปซ้ำเกิน (รูปละไม่เกิน {cap} ช็อต · ติดกันไม่เกิน {run_cap})")
    return out


def _cut(voice: Path, t0: float, t1: float, out: Path) -> None:
    """ท่อนเสียงของฉาก (ใช้จับเวลาซับ/ปากมาสคอตเท่านั้น) — ตัดความเงียบท้ายออก ซับจะได้ไม่ค้างตอนเงียบ"""
    P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t0:.3f}", "-to", f"{t1:.3f}", "-i", str(voice),
           "-af", "areverse,silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.08,areverse",
           "-ac", "1", "-ar", "24000", str(out)])


MAX_RUN = 2  # รูปเดียวกันติดกันได้ไม่เกิน 2 ช็อต (เดิมช็อตว่างหลายช็อตติดกัน → ภาพค้าง 12 วิ)


AUTO = "auto_"  # 🤖 ภาพที่โปรแกรมหา/วาดให้ในรอบตัดต่อก่อน (เก็บไว้ในคลังของงาน → บอสเห็น/เปลี่ยนได้ทีละช็อต)


def _pool(own_dir: Path, auto: bool = False) -> list[Path]:
    """รูป/คลิปทั้งหมดที่บอสอัปโหลด (รวมที่ AI ไม่ได้จับคู่กับช็อตไหน) เรียงตามชื่อ = ลำดับเรื่อง
    auto=True → รวมภาพที่โปรแกรมหาให้ (auto_…) ด้วย (ไว้ให้บอสเลือกในกระดานช็อต)"""
    if not own_dir.is_dir():
        return []
    out = []
    for f in sorted(own_dir.iterdir()):
        if f.name.startswith(AUTO) and not auto:
            continue
        ext = f.suffix.lower()
        if ext == ".png" and f.with_suffix(".mp4").exists():
            continue  # ภาพตัวอย่างของคลิป
        if ext in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".mov", ".webm"):
            out.append(f)
    return out


def _fill_gaps(scenes: list[dict], sc: list[dict], own_dir: Path, sd: Path) -> int:
    """ช็อตที่ยังไม่มีภาพ: ใช้ภาพของเรื่องที่กำลังพูดอยู่ต่อ (ภาพก่อนหน้า · ต้นคลิปใช้ภาพถัดไป)
    เดิมหยิบรูปอื่นของบอสมาแทรกเมื่อภาพเดิมยาวเกิน 2 ช็อต → ภาพไม่ตรงกับที่พูด (บอสบอก)
    ภาพเดิมยาวๆ ไม่น่าเบื่อแล้ว เพราะต่อเป็นฉากเดียวกล้องเคลื่อนต่อเนื่อง + ตัดเปลี่ยนมุมทุก ~10 วิ (ดู _merge)"""
    filled = 0
    n = len(scenes)
    for i, x in enumerate(scenes):
        if x.get("img"):
            continue
        prev = next((scenes[j] for j in range(i - 1, -1, -1) if scenes[j].get("img")), None)
        nxt = next((scenes[j] for j in range(i + 1, n) if scenes[j].get("img")), None)
        ref = prev or nxt
        if not ref:
            continue  # ให้ fill_with_refs จัดการ
        x.update(img=ref["img"], options=[ref["img"]], img_locked=True, ref_direct=True, ref_reuse=True,
                 own_video=ref.get("own_video", False))
        filled += 1
    if not any(x.get("img") for x in scenes):  # ไม่มีภาพที่จับคู่ไว้เลย → ใช้รูปของบอสตามลำดับ
        pool = _pool(own_dir)
        for i, x in enumerate(scenes):
            if pool:
                f = pool[min(len(pool) - 1, int(i * len(pool) / max(1, n)))]
                dst = sd / f"fill_{pool.index(f):03}{f.suffix.lower()}"
                if not dst.exists():
                    shutil.copy(f, dst)
                x.update(img=dst.name, options=[dst.name], img_locked=True, ref_direct=True, ref_reuse=True,
                         own_video=ST.is_video(dst.name))
                filled += 1
    return filled


def _keep_auto(scenes: list[dict], sc: list[dict], sd: Path, own_dir: Path) -> dict:
    """🤖 เก็บภาพที่โปรแกรมหา/วาดให้ (และตัวเลือกอื่นอีก ≤3) ไว้ในคลังของงาน → {ลำดับช็อต: {"img", "alts"}}
    บอสเห็นในกระดานช็อตว่าแต่ละช็อตได้ภาพอะไร · เปลี่ยน/จัดตำแหน่งแล้วตัดใหม่ได้ (ไม่ต้องหาใหม่ทั้งคลิป)"""
    import hashlib
    out: dict = {}
    own_dir.mkdir(parents=True, exist_ok=True)
    names: dict = {}

    def keep(nm: str) -> str | None:
        if nm in names:
            return names[nm]
        f = sd / nm
        if not f.is_file():
            return None
        if nm.startswith(AUTO) and (own_dir / nm).is_file():
            names[nm] = nm
            return nm
        h = hashlib.sha1(f.read_bytes()[:2_000_000] + str(f.stat().st_size).encode()).hexdigest()[:10]
        dst = own_dir / f"{AUTO}{h}{f.suffix.lower()}"
        if not dst.exists():
            shutil.copy(f, dst)
            pv = f.with_suffix(".png")
            if ST.is_video(nm) and pv.is_file():
                shutil.copy(pv, dst.with_suffix(".png"))
        names[nm] = dst.name
        return dst.name

    for x, s in zip(scenes, sc):
        if x.get("_hold") and x.get("img"):  # 🖼 ภาพที่เปลี่ยนให้ตอนภาพค้างนาน → จำไว้ที่ช็อต (ตัดรอบหน้าใช้ภาพเดิม)
            try:
                main = keep(x["img"])
                if main:
                    for i in s.get("_is") or []:
                        out[i] = {"hold": main}
            except Exception as e:
                print("เก็บภาพไว้ในคลังไม่ได้:", str(e)[-120:])
            continue
        if s.get("own") or x.get("ref_direct") or x.get("ref_reuse") or not x.get("img"):
            continue  # รูปของบอส / ใช้ภาพก่อนหน้าต่อ → ไม่ต้องเก็บ
        try:
            main = keep(x["img"])
            if not main:
                continue
            alts = [a for a in (keep(o) for o in (x.get("options") or [])[:5] if o != x["img"]) if a and a != main][:3]
            for i in s.get("_is") or []:
                out[i] = {"img": main, "alts": alts, **({"srs": 1} if x.get("series") else {})}
        except Exception as e:
            print("เก็บภาพไว้ในคลังไม่ได้:", str(e)[-120:])
    return out


def _cache_key(x: dict, k: int, s: dict, sd: Path, voice: Path, *opts, rel: bool = False) -> str:
    """กุญแจแคชฉาก: เนื้อหาฉาก + ไฟล์ภาพ + ช่วงเสียง (ไม่ใช้ไฟล์เสียงชั่วคราวที่ตัดใหม่ทุกครั้ง)"""
    import hashlib
    keep = {kk: v for kk, v in x.items() if kk not in ("options", "fit", "_gfx_file", "opt_match", "_auto", "checked", "unsure", "why", "fit10")}
    imgs = [x.get("img") or ""] + [nm for nm, _ in (x.get("_shots") or [])]
    sig = []
    for nm in imgs:
        try:
            st = (sd / nm).stat()
            sig.append([nm, st.st_size])
        except Exception:
            sig.append([nm, 0])
    try:
        vs = [voice.stat().st_size, int(voice.stat().st_mtime)]
    except Exception:
        vs = []
    if rel:  # 🔊 มีเสียงจริงแทรก: ลบ/เปลี่ยนจุดหนึ่ง → ฉากอื่นเลื่อนเวลา/ลำดับแต่ภาพเหมือนเดิม → ใช้ของเดิมได้
        def rd(v):
            return round(v + 1e-6, 2) if isinstance(v, float) else [rd(q) for q in v] if isinstance(v, (list, tuple)) else {a: rd(b) for a, b in v.items()} if isinstance(v, dict) else v
        keep = {a: rd(b) for a, b in keep.items() if a not in ("_ref_ls", "start", "end", "t", "_t0", "pin", "doubt")}
        op = [str({a: b for a, b in o.items() if a != "sfx_heads"}) if isinstance(o, dict) else str(o) for o in opts]
        raw = json.dumps([keep, sig, round(float(s["start"]) - float(s["a"]) + 1e-6, 2), round(float(s["b"]) - float(s["a"]), 2), op, ST.RENDER_VERSION, "ac2"], ensure_ascii=False, sort_keys=True, default=str)
        raw = re.sub(r"own_\d{3}\.", "own.", raw)  # ชื่อไฟล์ชั่วคราวเลื่อนตามลำดับ (ขนาดไฟล์อยู่ในกุญแจแล้ว)
        return hashlib.sha1(raw.encode()).hexdigest()[:20]
    raw = json.dumps([keep, k, sig, vs, round(float(s["start"]), 3), round(float(s["a"]), 3), round(float(s["b"]), 3),
                      [str(o) for o in opts], ST.RENDER_VERSION, "ac1"], ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()[:20]


_NAMED_NO = re.compile(r"(อะพอลโล|อพอลโล|เจมินี|รุ่น|เวอร์ชั่?น|ภาค|ซีซั่?น|เฟส|หมายเลข|เบอร์|ห้อง|ช่อง|[A-Za-z]{3,})\s?\d{1,2}(?!\d)|\d{1,2} (ระหว่าง|ใน|จาก|ก็|ถูก|ได้|เป็น|คือ|กับ|และ|ลงจอด)")
MAX_HOLD = 6.0  # ภาพเดียวกันต่อเนื่องเป็นฉากเดียวได้ยาวสุดเท่านี้ (วิ) แล้วตัดเปลี่ยนมุม (ไม่ใช้ทรานซิชัน)


def _transitions(scenes: list[dict], sc: list[dict]) -> list[tuple[str, float, float]]:
    """🎞 ทรานซิชันเข้าแต่ละฉาก (ชื่อ, ความยาว, ช่วงซ้อน) — ค่าเดิม Dissolve 0.35 วิ · ภาพเดิมแบ่งช่วง = ตัดฉับ
    บอสเลือกเองต่อรอยต่อได้ (ช็อตแรกของฉาก: tr / trd) · ช้า 0.7 วิ = ฉากก่อนหน้ายาวเกินช่องเพิ่ม (ทำฉากนั้นใหม่)"""
    out = []
    for k, (x, s) in enumerate(zip(scenes, sc)):
        if k == 0 or x.get("_cutin"):
            out.append(("cut" if k else "fade", 0.04, ST.XF))
            continue
        tr = s.get("tr") if s.get("tr") in ST.XF_TYPES else "fade"
        try:
            d = float(s.get("trd") or ST.XF)
        except (TypeError, ValueError):
            d = ST.XF
        d = min(ST.XF_SPEEDS, key=lambda v: abs(v - d))
        out.append((tr, 0.04 if tr == "cut" else d, max(ST.XF, d)))
    return out


def _user_splits(scenes: list[dict], sc: list[dict], sd: Path, own_dir: Path) -> int:
    """✂️ บอสแบ่งภาพในหน้าตัดต่อ: ช็อตมี split = {"at": วินาทีบนไทม์ไลน์, "img": ภาพครึ่งหลัง}
    → ฉากนั้นตัดฉับเป็น 2 ภาพ ตรงเวลาที่บอสเลือก (ภาพนิ่งเท่านั้น · ฉากที่เป็นคลิปวิดีโอไม่แบ่ง)"""
    n = 0
    for x, s in zip(scenes, sc):
        sp = next((p.get("split") for p in s.get("_parts") or [s] if isinstance(p.get("split"), dict)), None)
        if not sp or not x.get("img") or ST.is_video(x["img"]):
            continue
        nm, D = str(sp.get("img") or ""), float(x.get("_D") or (s["b"] - s["a"]))
        try:
            rel = float(sp.get("at")) - s["a"]
        except (TypeError, ValueError):
            continue
        src = own_dir / Path(nm).name
        if not nm or ST.is_video(nm) or not src.is_file() or not (0.4 <= rel <= (s["b"] - s["a"]) - 0.4):
            continue
        dst = sd / f"split_{Path(nm).name}"
        if not dst.exists():
            shutil.copy(src, dst)
        x["_shots"] = [[x["img"], round(rel, 3)], [dst.name, round(D - rel, 3)]]
        n += 1
    return n


def _user_gfx(scenes: list[dict], sc: list[dict], sd: Path, cache: Path, progress=None) -> int:
    """🎬 บอสเปลี่ยนฉากเป็นฉากกราฟิก 3D ในหน้าตัดต่อ (ช็อตแรกของฉากมี gfx) → วาดเป็นคลิปยาวเท่าฉาก แทนภาพเดิม
    วาดไม่ได้/เกินเพดาน 3 นาที → ใช้ภาพเดิม · เคยวาดแบบเดียวกันแล้วใช้ไฟล์เดิม (ไม่วาดใหม่ทุกครั้งที่ตัด)"""
    todo = [(k, x, s) for k, (x, s) in enumerate(zip(scenes, sc)) if isinstance(((s.get("_parts") or [s])[0]).get("gfx"), dict)]
    if not todo:
        return 0
    import gfx3d as GX
    import mapfx as MX
    n, left = 0, MX.CAP
    for j, (k, x, s) in enumerate(todo):
        g = (s.get("_parts") or [s])[0]["gfx"]
        if progress:
            progress(88, f"🎬 วาดฉากกราฟิก {j + 1}/{len(todo)}")
        out = sd / f"gfx3d_{k:03}.mp4"
        try:
            bgi = sd / str(x.get("img") or "") if x.get("img") else None  # ภาพของฉาก (ถ้าเป็นภาพนิ่ง) เป็นพื้น + ตัวเลขทับ
            if not (bgi and bgi.is_file() and bgi.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")):
                vf = bgi if bgi and bgi.is_file() else None
                bgi = None
                if vf and g.get("kind") in GX.PHOTO_ONLY:  # ฉากเป็นวิดีโอ → ใช้ภาพนิ่งจากวิดีโอเป็นพื้น (เดิมไม่มีพื้น = จอดำ)
                    fr = sd / f"gfxbg_{k:03}.jpg"
                    P.run(["ffmpeg", "-y", "-v", "error", "-ss", "0.8", "-i", str(vf), "-frames:v", "1", "-q:v", "2", str(fr)], timeout=30)
                    if not fr.is_file():
                        raise RuntimeError("ดึงภาพจากวิดีโอไม่ได้")
                    bgi = fr
            def _st(nm):
                p_ = sd / str(nm or "")
                return p_ if nm and p_.is_file() and p_.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") else None
            bg2 = None
            if g.get("kind") in GX.NEED_BG2:  # ภาพที่ 2 = ภาพฉากถัดไป/ก่อนหน้า
                bg2 = next((p_ for p_ in (_st(y.get("img")) for y in scenes[k + 1:k + 2] + scenes[max(0, k - 1):k]) if p_ and p_ != bgi), None)
                if not (bgi and bg2):
                    raise RuntimeError("ภาพไม่พอสำหรับ " + GX.KINDS[g["kind"]])
            if g.get("kind") == "callout" and not g.get("pt"):
                pt = GX.locate(bgi, g.get("name", ""))
                if not pt:
                    raise RuntimeError(f"หา \"{g.get('name')}\" ในภาพไม่เจอ")
                g["pt"] = pt
            tm_, is_map = time.time(), g.get("kind") == "map"
            try:
                dur_ = float(x.get("_D") or (s["b"] - s["a"]))
                if is_map:
                    MX.scene(g, dur_, out, cache, 1920, 1080, max(1.0, left), sd / str(x["img"]) if x.get("img") else None, x, k, sd, "original")
                else:
                    GX.render(g, dur_, out, cache, bg=bgi, bg2=bg2)
            finally:
                left -= time.time() - tm_ if is_map else 0
        except Exception as e:
            print(f"วาดฉากกราฟิกฉาก {k + 1} ไม่ได้ ใช้ภาพเดิม:", str(e)[-200:])
            continue
        for key in ("_shots", "own_video", "search", "image"):
            x.pop(key, None)
        x.update(img=out.name, options=[out.name], img_locked=True, ref_direct=True, own_video=True, cam="still", graphic=None)
        n += 1
    print(f"🎬 ฉากกราฟิก {n}/{len(todo)} ฉาก")
    return n


def _merge(scenes: list[dict], sc: list[dict]) -> tuple[list[dict], list[dict]]:
    """ช็อตติดกันที่ใช้ภาพเดียวกัน → ฉากเดียว (กล้องเคลื่อนต่อเนื่อง ไม่มีทรานซิชันภาพเดิมซ้อนภาพเดิม)
    ยาวเกิน MAX_HOLD → แบ่งเป็นฉากใหม่ภาพเดิม แต่ "ตัดฉับ" เปลี่ยนมุมกล้อง (แบบตัดต่อมืออาชีพ punch-in)
    ซับยังตรงทีละประโยค (_cues)"""
    ms, mc = [], []
    for x, s in zip(scenes, sc):
        same = ms and x.get("img") == ms[-1].get("img")
        if same and s["b"] - mc[-1]["a"] <= MAX_HOLD + 0.01:
            y, g = ms[-1], mc[-1]
            y["narration"] = (y["narration"] + " " + x["narration"]).strip()
            g["text"] = (g["text"] + " " + s["text"]).strip()
            g["end"], g["b"] = s["end"], s["b"]
            g["_parts"].append(s)
            continue
        y = dict(x)
        g = dict(s)
        g["_parts"] = [s]
        if same:
            y["_cutin"] = True  # ภาพเดิม → ตัดฉับเปลี่ยนมุม
        ms.append(y)
        mc.append(g)
    for y, g in zip(ms, mc):
        if len(g["_parts"]) > 1:  # ซับทีละประโยคตามเวลาจริง (เวลาในฉาก)
            y["_cues"] = [[max(0.0, float(p["start"]) - g["a"]),
                           max(0.3, min(float(p.get("_said") or p["end"]), p["b"]) - float(p["start"])), p["text"]] for p in g["_parts"]]
    return ms, mc


HOLD_MAX = 7.0  # ภาพเดียวกันค้างบนจอได้ไม่เกินเท่านี้ (วิ) — เกินแล้วหาภาพใหม่ให้ช่วงถัดไป (คลิปอีมู: ภาพเดียวค้าง 45 วิ)


def _hold_segments(scenes: list[dict], sc: list[dict]) -> list[list[int]]:
    """ช่วงที่ภาพเดียวกันค้างนานเกิน HOLD_MAX → แบ่งเป็นท่อนละ ~HOLD_MAX วิ · คืนรายการท่อนที่ต้องหาภาพใหม่ (ไม่รวมท่อนแรก)"""
    out, n, i = [], len(scenes), 0
    while i < n:
        img, j = scenes[i].get("img"), i
        while j + 1 < n and scenes[j + 1].get("img") == img:
            j += 1
        if img and not ST.is_video(img) and sc[j]["b"] - sc[i]["a"] > HOLD_MAX + 1.0:
            seg, t0 = [], sc[i]["a"]
            for k in range(i + 1, j + 1):
                if sc[k]["a"] - t0 >= HOLD_MAX - 1.0 and sc[j]["b"] - sc[k]["a"] >= 2.5:
                    if seg:
                        out.append(seg)
                    seg, t0 = [k], sc[k]["a"]
                elif seg:
                    seg.append(k)
            if seg:
                out.append(seg)
        i = j + 1
    return out


def _break_long_holds(scenes: list[dict], sc: list[dict], sd: Path, own_dir: Path, fill: str, topic: str,
                      progress, own_src: dict[str, Path] | None = None) -> int:
    """🖼 ภาพค้างนาน → ช่วงหลังได้ภาพใหม่ที่ตรงกับที่พูด: โหมดหา/วาดภาพ = หาหรือวาดใหม่ · โหมดรูปของฉัน = รูปอื่นของบอสที่ตรงเรื่อง
    หาไม่ได้ → ใช้ภาพเดิมต่อ (ตัดฉับเปลี่ยนมุมกล้องทุก MAX_HOLD วิ)"""
    segs = _hold_segments(scenes, sc)
    if not segs:
        return 0
    keep = {seg[0]: {k: dict(scenes[k]) for k in seg} for seg in segs}
    heads = [seg[0] for seg in segs]
    for k in heads:
        for key in ("img", "options", "img_locked", "ref_direct", "ref_reuse", "own_video"):
            scenes[k].pop(key, None)
    progress(12, f"ภาพค้างนาน {len(heads)} ช่วง — หาภาพใหม่ให้")
    if fill in ("mixed", "photos", "web"):
        try:
            _fill_mixed(scenes, sc, sd, topic, progress, no_paint=fill == "web")
        except Exception as e:
            print("หาภาพใหม่ให้ช่วงภาพค้างไม่ได้:", str(e)[-200:])
    else:
        pool = _pool(own_dir)
        if len(pool) > 1:
            try:
                pick = assign_own([sc[k]["text"] for k in heads], pool, [sc[k].get("search") or "" for k in heads])
            except Exception as e:
                print("จับคู่รูปของบอสให้ช่วงภาพค้างไม่ได้:", str(e)[-200:])
                pick = [None] * len(heads)
            inv = {str(own_dir / o): dst.name for o, dst in (own_src or {}).items()}  # รูปที่คัดลอกไว้แล้ว ใช้ไฟล์เดิม
            for k, r in zip(heads, pick):
                if r is None:
                    continue
                src = pool[r]
                old = keep[k][k].get("img")
                nm = inv.get(str(src))
                if not nm:
                    nm = f"own_h{r:03}{src.suffix.lower()}"
                    if not (sd / nm).exists():
                        shutil.copy(src, sd / nm)
                if nm == old:
                    continue
                scenes[k].update(img=nm, options=[nm], img_locked=True, ref_direct=True, own_video=ST.is_video(nm))
    changed = 0
    for seg in segs:
        h = seg[0]
        if scenes[h].get("img") and scenes[h]["img"] != keep[h][h].get("img"):
            changed += 1
            scenes[h]["_hold"] = True
            for k in seg[1:]:  # ทั้งท่อนใช้ภาพใหม่ (ไม่สลับภาพทุกประโยค)
                for key in ("img", "options", "img_locked", "ref_direct", "own_video", "ai_painted", "search", "image", "_hold"):
                    if key in scenes[h]:
                        scenes[k][key] = scenes[h][key]
        else:
            scenes[h].clear()
            scenes[h].update(keep[h][h])  # หาไม่ได้ → ภาพเดิม
    return changed


def _channels(f: Path) -> int:
    import subprocess
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels",
                            "-of", "csv=p=0", str(f)], capture_output=True, text=True, timeout=30)
        return int(r.stdout.strip().splitlines()[0])
    except Exception:
        return 2


MIX_PROMPT = """You choose pictures for shots of a Thai documentary video (topic: {topic}).
MAIN SUBJECT of the whole story (use EXACTLY this whenever a shot shows it): {subject}
For each numbered shot you get the Thai narration line and an English search hint (the hint may be WRONG about the species/object —
trust the main subject above, not the hint).
Decide per shot: "real": true if it needs a real identifiable thing a generic picture cannot show (a specific match, trophy,
ceremony, the named person's face, a famous place) OR if it shows the main subject and the main subject is a real animal
species (real photos of that species look right; paintings look fake). Atmosphere, feelings, generic streets/objects -> false.
"search": a short English stock-photo query (2-5 words) for this shot, using the correct main subject when it appears.
"image": an English painting prompt (15-30 words) of exactly what THAT narration line shows, with the main subject described
exactly as above when it appears. A toy, plush or doll of an animal is ALWAYS an object held or hugged — never a live animal of
that species. NO real people's names; people only as silhouettes/from behind/distant; no text, no logos.
Reply JSON only: {{"shots": [{{"id": 1, "real": false, "search": "...", "image": "..."}}]}}

{items}"""

SUBJECT_PROMPT = """Topic of a Thai documentary video: {topic}
First narration lines:
{lines}

Who/what is the MAIN real subject? Reply JSON only:
{{"subject": "exact visual description in English, 6-15 words (exact species/breed, age, look; if a toy/doll matters, say it is a toy)",
 "photo": "2-4 word English stock-photo query for the subject itself"}}
Example: {{"subject": "a baby Japanese macaque monkey with pink face hugging an orange orangutan plush toy", "photo": "baby Japanese macaque"}}"""

_SUBJECT: dict[str, dict] = {}
_WIDE = [False]  # คลิปแนวนอน 16:9 → ให้ AI วาดภาพแนวนอน (ตั้งใน build)


def _main_subject(topic: str, lines: list[str]) -> dict:
    """ตัวเอกของเรื่อง (ชนิดสัตว์/คนที่ถูกต้อง) — กัน AI วาดผิดตัว เช่น "ลูกลิงกอดตุ๊กตาอุรังอุตัง" แต่วาดเป็นอุรังอุตัง"""
    if topic in _SUBJECT:
        return _SUBJECT[topic]
    out = {"subject": "", "photo": ""}
    try:
        with P.picture_words(), P.gemini_deadline(30):
            d = P._parse_json(P._ask_gemini(SUBJECT_PROMPT.format(topic=topic, lines="\n".join(lines[:40])[:3000]),
                                            lite_first=True))
        out = {"subject": str(d.get("subject") or "")[:200], "photo": str(d.get("photo") or "")[:60]}
        print("ตัวเอกของเรื่อง:", out["subject"])
    except Exception as e:
        print("หาตัวเอกของเรื่องไม่ได้:", str(e)[-150:])
    _SUBJECT[topic] = out
    return out


def _img_hash(f: Path) -> str:
    import hashlib
    try:
        return hashlib.md5(f.read_bytes()).hexdigest()
    except Exception:
        return f.name


def _fill_series(scenes: list[dict], sc: list[dict], sd: Path, topic: str, progress, want: list[int]) -> int:
    """🎌 คลิปยาวเรื่องอนิเมะ/มังงะ: ภาพของเรื่องนั้นลงช็อตที่ว่าง (เพดาน 40 วิ) · ไม่ใช่คลิปอนิเมะ → 0"""
    try:
        import series as SR
        s = SR.of_shots(topic, sc)
        if not s:
            return 0
        tmp = [{"narration": x.get("text") or "", "search": x.get("search") or ""} for x in sc]
        n = SR.fill(tmp, s, sd, lambda i, k: ST.next_names(sd, i, k), idx=want, cap=40, wide=True, progress=lambda m: progress(3, m))
        for i in want:
            if tmp[i].get("img"):
                scenes[i].update(img=tmp[i]["img"], options=tmp[i]["options"], search=tmp[i]["search"], series=tmp[i]["series"], img_locked=True)
        return n
    except Exception as e:
        print("🎌 ใส่ภาพจากอนิเมะไม่ได้:", str(e)[-150:])
        return 0


def _fill_mixed(scenes: list[dict], sc: list[dict], sd: Path, topic: str, progress, no_paint: bool = False) -> dict:
    """🧩 ช็อตที่ยังไม่มีรูป: ฉากเหตุการณ์/คนจริง = ภาพจริงจากเน็ต · ฉากอื่น = AI วาดมุมที่ไม่เพี้ยน → ตรวจว่าตรงบท → แก้ภาพซ้ำ"""
    import re as _re
    want = [i for i, x in enumerate(scenes) if not x.get("img") and (sc[i].get("text") or "").strip()]
    st = {"real": 0, "painted": 0, "redo": 0, "diverse": 0, "want": len(want)}
    if not want:
        return st
    st["series"] = _fill_series(scenes, sc, sd, topic, progress, want)  # 🎌 คลิปอนิเมะ → ภาพของเรื่องนั้นก่อน
    want = [i for i in want if not scenes[i].get("img")]
    if not want:
        return st
    subj = _main_subject(topic, [x.get("text") or "" for x in sc if not x.get("head")])
    kinds: dict[int, tuple[bool, str]] = {}
    queries: dict[int, str] = {}
    for g in range(0, len(want), 30):
        grp = want[g:g + 30]
        items = "\n".join(f'{k + 1}. {sc[i]["text"][:200]} | hint: {sc[i].get("search", "")[:80]}' for k, i in enumerate(grp))
        try:
            with P.picture_words(), P.gemini_deadline(40):
                data = P._parse_json(P._ask_gemini(MIX_PROMPT.format(topic=topic, items=items,
                                                                     subject=subj["subject"] or "(work it out from the topic)"),
                                                   lite_first=True))
            for it in data.get("shots") or []:
                k = int(it.get("id", 0)) - 1
                if 0 <= k < len(grp):
                    kinds[grp[k]] = (bool(it.get("real")), str(it.get("image") or "")[:300])
                    if it.get("search"):
                        queries[grp[k]] = str(it["search"])[:80]
        except Exception as e:
            print("AI แยกภาพจริง/วาดไม่ได้ ใช้กติกาง่ายๆ แทน:", str(e)[-160:])
    if P.answered_by() == "big":
        import eyes as EY
        EY.free()  # คืนการ์ดจอก่อนเลือก/วาดภาพ
    for i in want:
        if i not in kinds:  # ไม่มี AI → ช็อตที่มีชื่อ/ปีในคำค้น = ภาพจริง ที่เหลือวาดจากคำค้น
            q = sc[i].get("search") or ""
            kinds[i] = (bool(_re.search(r"\b(19|20)\d\d\b", q)) and sc[i].get("type") in ("clip", "photo"), q)
    used: set[str] = set()  # 🔁 ไม่ใช้ภาพเดียวกันซ้ำหลายช็อต (เคยได้ภาพสัตวแพทย์ใส่หน้ากากซ้ำ 3 ช็อต)
    can_paint = (IG_available() or ST._gem_img_ok()) and not no_paint  # 🌐 โหมดภาพจริงจากเน็ต: ไม่วาดเลย
    # 🎨 AI วาดไม่เกิน 1 ใน 4 ของช็อตที่ว่าง (บอส: ภาพ AI ไม่สมจริง) — เกินแล้วช็อตที่เหลือใช้รูปบอส/ฟุตเทจวนแทน
    ai_cap = max(2, len(want) // 4)
    import time as _t
    t_start, cap = _t.time(), max(180, 10 * len(want))  # ⏱ เพดาน: 3 นาที หรือ 10 วิ/ช็อต — เกินแล้วช็อตที่เหลือใช้รูปเดิมวนแทน
    for n_, i in enumerate(want):
        if _t.time() - t_start > cap:
            print(f"⏱ หา/วาดภาพช็อตที่ว่างเกินเพดาน {cap // 60} นาที — ช็อตที่เหลือ {len(want) - n_} ช็อตใช้รูปเดิมวนแทน")
            st["capped"] = len(want) - n_
            break
        real, img_prompt = kinds[i]
        x = scenes[i]
        q_ = queries.get(i) or sc[i].get("search") or subj["photo"] or ""
        d = {"narration": sc[i]["text"], "search": q_, "image": img_prompt or q_, "real": real or no_paint}
        if no_paint:
            d["_web"] = True  # ชื่อเฉพาะ → ภาพจาก Wikipedia ก่อน
        progress(2 + 10 * n_ / max(1, len(want)), f"หา/วาดภาพให้ช็อตที่ว่าง {n_ + 1}/{len(want)}")
        names: list[str] = []
        painted = False
        try:
            # 📷 ภาพถ่ายจริงที่การ์ดจอเช็กแล้วว่าตรงเนื้อหาก่อนเสมอ → ไม่มีค่อยให้ AI วาด (ไม่เกินโควตา) → ไม่งั้นเว้นไว้ใช้รูปบอสวน
            names = [n for n in ST.photo_first(d, i, sd, 4 if ST._smart_ok() else 3, query=d["search"] or d["image"])
                     if _img_hash(sd / n) not in used]
            if not names and no_paint:  # ไม่เจอ → คำค้นกว้างขึ้น (ไม่เกิน 3 รอบ)
                for q2 in ST._web_queries(d, {"title_en": subj.get("photo") or "", "title": topic})[1:]:
                    names = [n for n in ST.photo_first(d, i, sd, 3, query=q2) if _img_hash(sd / n) not in used]
                    if names:
                        break
            if not names and can_paint and st["painted"] < ai_cap:
                names, ok = ST.ai_variants(d, i, sd, "cinematic", 1, tall=False, safe=True, gemini_first=ST._gem_img_ok(),
                                           wide=_WIDE[0])
                painted = bool(ok)
                if not ok:
                    names = []
        except Exception as e:
            print(f"ช็อต {i + 1} หาภาพไม่ได้:", str(e)[:120])
        if names:
            used.add(_img_hash(sd / names[0]))
            x.update(img=names[0], options=names, search=d["search"], image=d["image"])
            if painted:
                x["ai_painted"] = True
                st["painted"] += 1
            else:
                st["real"] += 1
    plan = {"title": topic, "scenes": scenes}
    try:
        ST.clip_rank_photos([scenes[i] for i in want if len(scenes[i].get("options") or []) > 1], sd)
    except Exception as e:
        print("การ์ดจอเลือกภาพไม่ได้:", str(e)[-200:])
    try:
        st["redo"] = ST.redo_weak_painted(plan, sd, "original", "cinematic", lambda m: progress(12, m))
    except Exception as e:
        print("ตรวจภาพที่ AI วาดไม่ได้:", str(e)[-200:])
    try:
        st["diverse"] = ST.diversify_images(plan, sd, lambda m: progress(12, m))
    except Exception as e:
        print("แก้ภาพซ้ำไม่ได้:", str(e)[-200:])
    return st


def IG_available() -> bool:
    import imagegen as IG
    return IG.available()


def build(shots: list[dict], voice: Path, total: float, own_dir: Path, workdir: Path, out: Path, *,
          fill: str = "reuse", subtitles: bool = True, sfx: bool = True, brand: dict | None = None,
          music: Path | None = None, music_volume: float = 0.2, progress=lambda p, m: None,
          layout: str = "original", endscreen: bool = False, keep_dir: Path | None = None, topic: str = "",
          cache_dir: Path | None = None, fresh: bool = False, prep_only: bool = False, keep_holds: bool = False, rel: bool = False,
          boss: dict | None = None) -> dict:
    """boss = {"folder": มาสคอตขยับได้, "wins": ช่วงความเห็นจาก opinion.pick, "cache": โฟลเดอร์} → จอแยกช่วงความเห็น
    cache_dir = แคชฉากที่ตัดแล้ว (ตัดใหม่หลังแก้บางช็อต → ทำใหม่เฉพาะฉากที่เปลี่ยน)
    fresh = ไม่ใช้ภาพที่โปรแกรมหาให้รอบก่อน (หา/วาดใหม่ทั้งหมด) · prep_only = หาภาพให้ครบแล้วหยุด (ไว้ตรวจภาพก่อนตัด)"""
    import imagegen as IG
    workdir = workdir.resolve()
    _WIDE[0] = layout == "original"
    shutil.rmtree(workdir, ignore_errors=True)
    sd = workdir / "scenes"
    sd.mkdir(parents=True)
    shots, how, bad = time_lines(shots, voice)  # 🎯 เวลาประโยคตรงจังหวะพูดจริง (ตรวจตัวเอง เลือกวิธีที่ผิดน้อยสุด)
    print(f"จัดเวลาประโยคตามเสียงพูด ({how}) · ประโยคที่ยังน่าสงสัย {bad}")
    sc = _scenes(shots, total)
    if not sc:
        raise RuntimeError("ไม่มีช็อตให้ตัดต่อ")
    n = len(sc)
    progress(2, f"เตรียมภาพ {n} ฉาก")
    scenes, mine, found = [], 0, 0
    own_copy: dict[str, Path] = {}
    for i, s in enumerate(sc):
        x = {"narration": s["text"] or s.get("cap") or "", "search": s.get("search") or ""}  # search = คำบรรยายอังกฤษ (การ์ดจอเลือกเสียงเอฟเฟกต์)
        if s.get("pin") and s.get("own"):  # 📌 ภาพที่เลือกเองกับมือ → ไม่เอาการ์ด "สถิติ" ที่เดาจากเลขในบทไปบัง (เคยได้ "7 ยอด" ทับหนุมานพบ 7 ยอดมนุษย์)
            x["graphic"] = None
        src = own_dir / s["own"] if s.get("own") else None
        if src and src.exists():
            # รูปเดียวกัน = ไฟล์เดียวกันในฉาก (ช็อตติดกันที่ใช้รูปเดิมจะรวมเป็นฉากต่อเนื่อง ไม่มีทรานซิชันซ้อนตัวเอง)
            if s["own"] not in own_copy:
                own_copy[s["own"]] = sd / f"own_{len(own_copy):03}{src.suffix.lower()}"
                shutil.copy(src, own_copy[s["own"]])
            dst = own_copy[s["own"]]
            x.update(img=dst.name, options=[dst.name], img_locked=True, ref_direct=True)
            if ST.is_video(dst.name):
                x["own_video"] = True
            mine += 1
        elif not fresh and s.get("auto") and (own_dir / s["auto"]).is_file():
            # 🤖 ภาพที่โปรแกรมหาให้รอบก่อน (บอสเห็นในกระดานช็อตแล้ว) → ใช้ต่อ ไม่หาใหม่ · ภาพตัวเลือกอื่นของช็อตมาด้วย
            names = [s["auto"]] + [a for a in (s.get("auto_alts") or []) if (own_dir / a).is_file()]
            for nm in names:
                if not (sd / nm).exists():
                    shutil.copy(own_dir / nm, sd / nm)
                    pv = (own_dir / nm).with_suffix(".png")
                    if ST.is_video(nm) and pv.is_file():
                        shutil.copy(pv, sd / pv.name)
            x.update(img=names[0], options=names, _auto=True)
        hold = s.get("hold")
        if not fresh and hold and (own_dir / hold).is_file():
            # 🖼 ภาพที่โปรแกรมเปลี่ยนให้ตอนภาพเดิมค้างนาน (รอบก่อน) → ใช้ภาพเดิมนี้ ไม่หาใหม่ทุกครั้งที่ตัด (เดิมหาใหม่ทุกรอบ ช้า ~9 นาที + ภาพเปลี่ยนเอง)
            if not (sd / hold).exists():
                shutil.copy(own_dir / hold, sd / hold)
                pv = (own_dir / hold).with_suffix(".png")
                if ST.is_video(hold) and pv.is_file():
                    shutil.copy(pv, sd / pv.name)
            x.update(img=hold, options=[hold], img_locked=True, ref_direct=True, _hold=True)
            x.pop("own_video", None)
            if ST.is_video(hold):
                x["own_video"] = True
        if s.get("focus"):  # ✋ บอสจัดตำแหน่งภาพเอง (จุดที่อยู่กลางเฟรม)
            x["_focus"] = [float(v) for v in s["focus"]][:2]
        if s.get("cam"):
            x["cam"] = s["cam"]
        scenes.append(x)
    reuse_auto = any(x.get("_auto") or x.get("_hold") for x in scenes)
    if fill == "photos":  # หาภาพฟรีให้ช็อตที่ยังว่าง (ใช้คำค้นที่ AI แนะนำไว้ในช็อตลิสต์)
        _fill_series(scenes, sc, sd, topic, progress, [i for i, x in enumerate(scenes) if not x.get("img") and not sc[i].get("head")])
        want = [i for i, x in enumerate(scenes) if not x.get("img") and sc[i].get("search")]
        done = [0]

        smart_ok = ST._smart_ok()

        def one(i):
            fs = [sd / f"p{i:03}{'' if k == 0 else f'_{k}'}.png" for k in range(4 if smart_ok else 1)]
            try:
                got = IG.search_photos(sc[i]["search"], fs)
                if got:
                    scenes[i].update(img=got[0].name, options=[g.name for g in got], search=sc[i]["search"])
            except Exception as e:
                print(f"ฉาก {i + 1} หาภาพไม่ได้:", str(e)[:120])
            done[0] += 1
            progress(2 + 10 * done[0] / max(1, len(want)), f"หาภาพให้ช็อตที่ว่าง {done[0]}/{len(want)}")
        with ThreadPoolExecutor(3) as ex:
            list(ex.map(one, want))
        found = sum(1 for i in want if scenes[i].get("img"))
        if smart_ok:  # 🧠 การ์ดจอเลือกภาพที่ตรงคำค้นที่สุดจาก 4 ตัวเลือก (ไม่มีตัวหนังสือ/ลายน้ำ)
            try:
                ST.clip_rank_photos([scenes[i] for i in want if len(scenes[i].get("options") or []) > 1], sd)
            except Exception as e:
                print("การ์ดจอเลือกภาพไม่ได้:", str(e)[-200:])
    if fill in ("mixed", "web"):
        mx = _fill_mixed(scenes, sc, sd, topic, progress, no_paint=fill == "web")
        print(f"ภาพผสม: ภาพจริง {mx['real']} · AI วาด {mx['painted']} · วาดใหม่ {mx['redo']} · แก้ภาพซ้ำ {mx['diverse']} (ช็อตที่ว่าง {mx['want']})")
    reused = _fill_gaps(scenes, sc, own_dir, sd)
    reused += ST.fill_with_refs({"scenes": scenes}, sd)
    try:
        nb = 0 if reuse_auto or keep_holds else _break_long_holds(scenes, sc, sd, own_dir, fill, topic, progress, own_copy)
        if nb:
            print(f"ภาพค้างนาน: เปลี่ยนภาพใหม่ {nb} ช่วง")
    except Exception as e:
        print("แก้ภาพค้างนานไม่ได้:", str(e)[-200:])
    auto_map = _keep_auto(scenes, sc, sd, own_dir)
    if prep_only:
        return {"auto": auto_map}
    scenes, sc = _merge(scenes, sc)
    n = len(scenes)
    if rel:  # 🔊 จุดเปลี่ยนฉากลงช่อง 0.1 วิ (เสียงจริงที่แทรกก็ยาวเป็นช่องละ 0.1) → แก้จุดเดียว ฉากอื่นยาวเท่าเดิมเป๊ะ ใช้ของเดิมได้
        import zlib
        for k, (x, s) in enumerate(zip(scenes, sc)):
            if k:
                s["a"] = round(round(float(s["a"]) * 10 + 1e-3) / 10, 1)
            if k < n - 1:
                s["b"] = round(round(float(s["b"]) * 10 + 1e-3) / 10, 1)
            if 0 < k < n - 1 and not x.get("mood"):  # อารมณ์ฉากเดาจากบท ไม่ขึ้นกับลำดับฉาก
                x["mood"] = ST.guess_mood(x.get("narration") or "", 2 + (zlib.crc32(str(x.get("narration") or "").encode()) & 1), 99)
    for k in range(1, n):  # ภาพเดียวกันต่อจากฉากก่อน → มุมกล้องต่างกัน (ตัดฉับ)
        x = scenes[k]
        if x.get("_cutin") and not x.get("cam"):
            pc = ST.scene_style(scenes[k - 1], k - 1)["cam"]
            x["cam"] = next(c for r in range(len(ST.CAMS)) if (c := ST.CAMS[(k + r) % len(ST.CAMS)]) != pc)
    if not any(x.get("img") for x in scenes):
        raise RuntimeError("ยังไม่มีภาพเลย — ใส่รูป/คลิปของบอสในช็อตอย่างน้อย 1 รูป (กด 📎) หรือติ๊ก \"หาภาพฟรีให้ช็อตที่ว่าง\"")
    ST.finish_graphics(scenes)  # อารมณ์ฉาก (กล้อง/ทรานซิชัน) + เสียงประกอบ + กราฟิกตัวเลข
    for x, s in zip(scenes, sc):  # การ์ดตัวเลขที่ไม่ได้บอกอะไร: ซับของเสียงจริง · เลขที่เป็นชื่อ (อะพอลโล 1, เฟส 2)
        g = x.get("graphic") or {}
        if s.get("live") or (g.get("type") == "stat" and _NAMED_NO.search(re.sub(r"\s+", " ", x.get("narration") or "")) and len(str(g.get("value") or "")) < 3):
            x["graphic"] = None

    spans: list[tuple[int, int]] = []
    if boss and boss.get("wins") and layout == "original":  # 🐷 ช่วงความเห็น: จอแยก ภาพย่อซ้าย มาสคอตพูดฝั่งขวา
        import opinion as OP
        spans = OP.mark(scenes, sc, boss["wins"])
        for x in scenes:
            if x.get("_boss"):
                x["graphic"] = None  # การ์ดตัวเลขไม่ซ้อนกับจอแยก
    # ความยาวฉาก: ช่วงเวลาบนไทม์ไลน์เสียง + เผื่อทรานซิชันที่ซ้อนกับฉากถัดไป (ยกเว้นฉากสุดท้ายของแต่ละชุด 20 ฉาก)
    grouped = n > 24
    trans = _transitions(scenes, sc)
    for k, (x, s) in enumerate(zip(scenes, sc)):
        last_in_group = k == n - 1 or (grouped and k % GROUP == GROUP - 1)
        x["_D"] = (s["b"] - s["a"]) + (0 if last_in_group else trans[k + 1][2])
        x["_lead"] = max(0.0, float(s["start"]) - s["a"])
        x["_novoice"] = True
        x["_open"] = "plain"  # คลิปยาว: ไม่แฟลชขาวกลางคลิป
        x["_gfx_sep"] = bool(keep_dir)  # 🎨 กราฟิกแยกไฟล์โปร่งใส (ใส่กลับในคลิปตอนรวม + แทร็กบนสุดใน CapCut)
        if s.get("live"):
            x["_live"] = True  # 🔊 เสียงจริง: ไม่ใส่เสียงเอฟเฟกต์ทับ
        x["_nosecond"] = True  # ไม่ซูมเข้า 1.35 เท่าครึ่งหลังฉาก (ภาพแตก/เหลือแค่ส่วนเดียวของภาพ) — ฉากยาวใช้ตัดฉับเปลี่ยนมุมแทน
        x["_subdur"] = max(0.3, min(float(s.get("_said") or s["end"]), s["b"]) - max(float(s["start"]), s["a"]))  # ซับยาวเท่าที่พูดจริง (ไม่รวมช่วงเงียบท้ายประโยค)
        if layout == "original":
            x["_subscale"] = 1.5  # คลิปแนวนอน: ซับใหญ่ขึ้น (แนวตั้งใช้ขนาดเดิมของ Shorts)
    try:  # 🎞 ช็อตยาว → ครึ่งหลังเปลี่ยนเป็นอีกภาพที่ตรงบท · 🎨 ปรับสีทุกฉากให้เข้าชุด (รูปของบอสไม่ปรับ) · เพดานรวม ~35 วิ
        t_ = time.time()
        ST.match_scores({"scenes": scenes}, sd, cap=30)
        ns = ST.pick_shots(scenes, sd, [float(x["_D"]) for x in scenes], hook=False)
        st = [ST.img_stats(sd / ST.poster(x["img"])) for x in scenes if x.get("img")]
        st = [v for v in st if v]
        if len(st) >= 3:
            import statistics as _st
            ref = [round(_st.median(v[0] for v in st), 3), round(_st.median(v[1] for v in st), 3)]
            for x in scenes:
                if not (x.get("ref_direct") and not x.get("footage")):
                    x["_ref_ls"] = ref
        print(f"⏱ 🎬 เตรียมตัดต่อคลิปยาว {time.time() - t_:.1f} วิ · ช็อตยาวใช้ 2 ภาพ {ns} ฉาก")
    except Exception as e:
        print("เตรียมภาพหลายช็อต/ปรับสีไม่ได้:", str(e)[-200:])
    if sfx and (brand or {}).get("sfx_pro"):  # 🔊 เสียงเปลี่ยนฉากน้อยจุด ห่างกันพอ ไม่ชนเสียงเปิดบท
        import sfxpro as SP
        want = [2 if x.get("mood") == "shock" or (x.get("graphic") or {}).get("type") else 1 if ST.scene_style(x, k).get("sfx") else 0 for k, x in enumerate(scenes)]
        want = [0 if x.get("_live") or (k and scenes[k - 1].get("_live")) else w for k, (x, w) in enumerate(zip(scenes, want))]
        at = [float(s["a"]) for s in sc]
        on = SP.plan(at, want, [float(t) for t in (brand or {}).get("sfx_heads") or []])
        for k in on:
            scenes[k]["_fx1"] = 1
        print(f"🔊 เสียงเปลี่ยนฉาก {len(on)} จุด (จากที่ใส่ได้ {sum(map(bool, want))})")
    nsp = _user_splits(scenes, sc, sd, own_dir)
    if layout == "original":
        _user_gfx(scenes, sc, sd, own_dir.parent / "gfx_cache", progress)
    if nsp:
        print(f"✂️ แบ่งภาพตามที่บอสตั้งไว้ {nsp} ฉาก")
    narrs: list[Path | None] = []
    for k, s in enumerate(sc):
        f = workdir / f"narr_{k:03}.wav"
        try:
            _cut(voice, max(float(s["start"]), s["a"]), s["b"], f)  # ฉากที่บอสหดหัว: เสียงเริ่มก่อนฉาก → ซับเริ่มตอนฉากขึ้น
            narrs.append(f if P.probe(f)["duration"] > 0.2 else None)
        except Exception:
            narrs.append(None)

    files: list[Path | None] = [None] * n
    durs: list[float] = [0.0] * n
    local = threading.local()
    count = [0]
    reuse_n = [0]
    used_keys: set = set()
    skeys: list[str] = [""] * n  # กุญแจแคชของแต่ละฉาก (ต่อชุดฉาก: ชุดไหนไม่เปลี่ยนใช้ของเดิม)

    def scene(k: int) -> None:
        if not hasattr(local, "wd"):  # ไฟล์ชั่วคราวของแต่ละเธรดแยกกัน
            local.wd = workdir / f"w{threading.get_ident()}"
            local.wd.mkdir(exist_ok=True)
        x = scenes[k]
        f = local.wd / f"scene_{k:03}.mp4"  # render_scene เขียนไฟล์ในโฟลเดอร์ทำงานของมัน
        key = _cache_key(x, k, sc[k], sd, voice, layout, subtitles, sfx, brand, rel=rel) if cache_dir else ""
        skeys[k] = key
        if key and (cache_dir / f"{key}.mp4").is_file() and (cache_dir / f"{key}.json").is_file():
            try:  # ⚡ ฉากนี้ไม่ได้แก้ → ใช้ของเดิม
                meta = json.loads((cache_dir / f"{key}.json").read_text(encoding="utf-8"))
                dst = workdir / f.name
                shutil.copy(cache_dir / f"{key}.mp4", dst)
                if meta.get("gfx") and (cache_dir / meta["gfx"]).is_file():
                    g = workdir / f"gfx_{k:03}.mov"
                    shutil.copy(cache_dir / meta["gfx"], g)
                    x["_gfx_file"] = str(g)
                files[k], durs[k] = dst, float(meta["d"])
                used_keys.add(key)
                count[0] += 1
                reuse_n[0] += 1
                progress(14 + 76 * count[0] / n, f"ตัดต่อฉาก {count[0]}/{n} (ใช้ของเดิม {reuse_n[0]})")
                return
            except Exception as e:
                print("ใช้ฉากเดิมไม่ได้ ทำใหม่:", str(e)[-120:])
        try:
            d = ST.render_scene(sd / x["img"], x, k, narrs[k], f, local.wd, layout, subtitles,
                                True, brand, sfx=sfx, ambience=sfx)
        except Exception as e:
            print(f"ฉาก {k + 1} แบบเต็มไม่สำเร็จ ลองแบบเรียบ:", str(e)[-300:])
            d = ST.render_scene(sd / x["img"], x, k, narrs[k], f, local.wd, layout, False, False, None)
        dst = workdir / f.name  # ต่อฉากอ่านไฟล์จากโฟลเดอร์เดียวกัน
        shutil.move(str(f), dst)
        files[k], durs[k] = dst, d
        if key:
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy(dst, cache_dir / f"{key}.mp4")
                meta = {"d": d}
                gf = x.get("_gfx_file")
                if gf and Path(gf).is_file():
                    shutil.copy(gf, cache_dir / f"{key}.mov")
                    meta["gfx"] = f"{key}.mov"
                (cache_dir / f"{key}.json").write_text(json.dumps(meta), encoding="utf-8")
                used_keys.add(key)
            except Exception as e:
                print("เก็บฉากไว้ใช้ซ้ำไม่ได้:", str(e)[-120:])
        count[0] += 1
        progress(14 + 76 * count[0] / n, f"ตัดต่อฉาก {count[0]}/{n}")
    import depthfx as DF
    DF.begin(n)
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(scene, range(n)))
    if (brand or {}).get("depth"):
        DF.end()
    print(f"⏱ ⚡ ตัดต่อ {n} ฉาก · ใช้ฉากเดิมที่ไม่ได้แก้ {reuse_n[0]} ฉาก")
    if cache_dir and cache_dir.is_dir():  # ลบฉากเก่าที่ไม่ได้ใช้แล้ว (ไม่ให้แคชบวมทุกครั้งที่ตัดใหม่)
        for f_ in cache_dir.iterdir():
            if f_.stem not in used_keys:
                f_.unlink(missing_ok=True)

    progress(91, "ต่อฉากพร้อมทรานซิชัน")
    joined = workdir / "joined.mp4"
    t_j = time.time()
    ST.join_xfade([f for f in files if f], durs, joined, workdir,
                  [t for f, t in zip(files, trans) if f],  # คลิปยาว: Dissolve (ค่าเดิม) หรือแบบที่บอสเลือกในหน้าตัดต่อ
                  keys=[kk for f, kk in zip(files, skeys) if f] if cache_dir else None,
                  gcache=cache_dir.parent / (cache_dir.name + "_groups") if cache_dir else None, loud=False)
    print(f"⏱ 🎞 ต่อฉาก {time.time() - t_j:.1f} วิ")

    try:  # 🔊 เก็บเสียงเอฟเฟกต์แยกไว้ (หน้าตัดต่อ: ปรับ/ปิดเสียงพากย์บางช่วงโดยไม่กระทบเสียงเอฟเฟกต์)
        P.run(["ffmpeg", "-y", "-v", "error", "-i", str(joined), "-vn", "-c:a", "aac", "-b:a", "160k",
               str(out.with_name(out.stem + "_sfx.m4a"))])
    except Exception as e:
        print("แยกเสียงเอฟเฟกต์ไม่ได้:", str(e)[-120:])
    gfx, pos = [], 0.0  # 🎨 กราฟิกโปร่งใสของแต่ละฉาก (เวลาบนไทม์ไลน์ = ตำแหน่งฉาก)
    for k, (f, s) in enumerate(zip(files, sc)):
        if not f:
            continue
        gf = scenes[k].get("_gfx_file")
        if gf and Path(gf).exists():
            gfx.append({"src": Path(gf), "k": k, "pos": round(pos, 3), "dur": round(min(durs[k], s["b"] - s["a"]), 3)})
        pos += s["b"] - s["a"]
    if keep_dir:  # 🎬 เก็บฉากที่ตัดแล้วทีละฉาก ไว้ส่งเข้า CapCut แบบเดียวกับคลิปนี้ (ทุกฉากยาวเกินช่องไว้ ~0.35 วิ ลากยืดได้)
        try:
            shutil.rmtree(keep_dir, ignore_errors=True)
            keep_dir.mkdir(parents=True)
            # ใช้คลิปที่ต่อฉากพร้อม Dissolve แล้ว (ยังไม่มีเสียงพากย์) ทั้งไฟล์ แบ่งเป็นชิ้นตามฉาก
            # → ใน CapCut ทรานซิชันติดมาครบ · ลากขอบยืดเข้าภาพข้างเคียงได้ · ซับ/เสียงพากย์ตรงเวลาเดียวกับคลิปที่ตัด
            shutil.copy(joined, keep_dir / "คลิปที่ตัด.mp4")
            plan, pos = [], 0.0
            for k, (f, s) in enumerate(zip(files, sc)):
                if f:
                    dur = round(s["b"] - s["a"], 3)
                    plan.append({"pos": round(pos, 3), "dur": dur})
                    pos += dur
            gplan = []
            for g in gfx:
                dst = keep_dir / f"กราฟิก_{g['k'] + 1:03}.mov"
                shutil.copy(g["src"], dst)
                gplan.append({"file": dst.name, "pos": g["pos"], "dur": g["dur"]})
            (keep_dir / "plan.json").write_text(json.dumps({
                "gfx": gplan,
                "joined": "คลิปที่ตัด.mp4", "scenes": plan, "subtitles": bool(subtitles), "layout": layout, "total": total,
                "subs": [[float(x["start"]), float(x.get("_said") or x["end"]), x["text"]] for x in shots
                         if not x.get("head") and (x.get("text") or "").strip()],
                "music": str(music) if music and Path(music).exists() else "", "music_volume": music_volume,
            }, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            print("เก็บฉากไว้ส่ง CapCut ไม่ได้:", str(e)[-200:])

    segs: list[dict] = []
    if spans:
        try:
            segs = OP.render(joined, voice, spans, scenes, sc, Path(boss["folder"]), workdir / "boss", cache=boss.get("cache"),
                             keys=skeys if cache_dir else None, progress=lambda a_, b_: progress(92 + 3 * a_ / max(1, b_), f"🐷 มาสคอตให้ความเห็น {a_ + 1}/{b_}"))
        except Exception as e:
            print("🐷 ใส่มาสคอตช่วงความเห็นไม่ได้:", str(e)[-250:])
    progress(95, "ปูเสียงพากย์ของบอส + เสียงประกอบ")
    t_m = time.time()
    norm = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    mono = _channels(voice) == 1  # เสียงโมโน → ก๊อปไปทั้งสองข้างเต็มระดับ (แปลงอัตโนมัติจะเบาลง 3 dB)
    vin = "pan=stereo|c0=c0|c1=c0," if mono else ""
    mixed = workdir / "mixed.mp4"
    # เข้ารหัสภาพใหม่เป็นสเปกมาตรฐาน (yuv420p) — ภาพจากรูป PNG ทำให้ได้ 4:4:4 ซึ่งมือถือเล่นไม่ได้
    gin, gchain, last = [], "", "[0:v]"
    for n_, g in enumerate(segs):  # 🐷 จอแยกช่วงความเห็น (ทับทั้งเฟรม) → แล้วค่อยวางซับ/กราฟิก
        gin += ["-i", str(g["src"])]
        gchain += (f"[{n_ + 2}:v]setpts=PTS-STARTPTS+{g['pos']:.4f}/TB[bs{n_}];"
                   f"{last}[bs{n_}]overlay=eof_action=pass[bo{n_}];")
        last = f"[bo{n_}]"
    for n_, g in enumerate(gfx):  # 🎨 ใส่กราฟิกโปร่งใสกลับลงคลิป ตรงเวลาของฉาก
        gin += ["-i", str(g["src"])]
        gchain += (f"[{n_ + 2 + len(segs)}:v]setpts=PTS+{g['pos']:.3f}/TB[gs{n_}];"
                   f"{last}[gs{n_}]overlay=eof_action=pass:format=auto[go{n_}];")
        last = f"[go{n_}]"
    base = ["ffmpeg", "-y", "-hide_banner", "-i", str(joined), "-i", str(voice), *gin, "-filter_complex",
            f"{gchain}{last}format=yuv420p,setsar=1[vo];[1:a]{vin}{norm}[v];[0:a]{norm}[e];"
            f"[v][e]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
            f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]",  # ความดังมาตรฐาน YouTube เหมือนโหมดอื่น
            "-map", "[vo]", "-map", "[a]", "-r", "30"]
    tail = [*P.FINAL_AUDIO, "-t", f"{total:.3f}", "-movflags", "+faststart", str(mixed)]
    done = False
    if P._has_nvenc():
        try:
            P.run(base + P._final_video_args(True) + tail)
            done = True
        except RuntimeError as e:
            print("เข้ารหัสด้วยการ์ดจอไม่ได้ ใช้ CPU แทน:", str(e)[-200:])
    if not done:
        P.run(base + P._final_video_args(False) + tail)
    print(f"⏱ 🔊 ใส่เสียงพากย์+กราฟิก (ทั้งคลิป) {time.time() - t_m:.1f} วิ")
    if endscreen and layout == "original":  # 🎬 ฉากจบ 20 วิ ไว้วางปุ่มติดตาม/คลิปถัดไปของ YouTube
        progress(97, "ต่อฉากจบ 20 วิ")
        try:
            P.end_screen(mixed, mixed, workdir / "end")
        except Exception as e:
            print("ต่อฉากจบไม่ได้:", str(e)[-300:])
            endscreen = False
    shutil.copy(mixed, out.with_name(out.stem + "_nomusic.mp4"))  # 🎵 เปลี่ยน/ลบเพลงทีหลังได้ ไม่ต้องตัดต่อใหม่
    if music and Path(music).exists():
        progress(98, "ใส่เพลงประกอบ (เบาลงเองตอนพูด)")
        P.add_music(mixed, Path(music), music_volume, out)
    else:
        shutil.move(str(mixed), out)
    vd = P.probe(out)["duration"]
    extra = P.END_SECONDS if endscreen and layout == "original" else 0.0
    # 🎬 ไทม์ไลน์จริงของคลิปที่ตัด (หน้าตัดต่อในเว็บใช้วางฉาก/ซับตรงเวลา) — ฉาก = ช็อตที่รวมกันแล้ว · tr = ทรานซิชันเข้าฉาก
    tl = {"scenes": [{"a": round(s["a"], 2), "b": round(s["b"], 2), "is": [i for p in s["_parts"] for i in p["_is"]],
                      "tr": (sc[k].get("tr") if sc[k].get("tr") in ST.XF_TYPES else "fade") if k and not scenes[k].get("_cutin") else ("cut" if k else ""),
                      "cutin": bool(scenes[k].get("_cutin"))} for k, s in enumerate(sc)],
          "subs": [[i, round(float(x["start"]), 2), round(float(x.get("_said") or x["end"]), 2)] for i, x in enumerate(shots)
                   if not x.get("head") and (x.get("text") or "").strip()]}
    return {"scenes": n, "mine": mine, "found": found, "reused": reused, "duration": vd, "drift": round(vd - total - extra, 2),
            "auto": auto_map, "tl": tl, **({"boss": len(segs)} if spans else {})}


# ---------------- ✂️ ตัด Shorts จากคลิปยาว ----------------
PICK_PROMPT = """You are a YouTube Shorts editor. Below is a Thai long-video script split into numbered shots with times (seconds).
Choose up to {n} SEPARATE ranges of consecutive shots that each work as a stand-alone vertical Short of {lo}-{hi} seconds:
- the FIRST shot of each range must hook on its own (a surprising fact, a question, a bold claim) and must not depend on earlier context
  (avoid starting with words like "แล้ว", "ดังนั้น", "ต่อมา", "เขา" when it's unclear who)
- the range should end on a satisfying point (a reveal, a punchline or a conclusion)
- ranges must not overlap; prefer the most interesting parts of the video
Reply with JSON only: {{"shorts": [{{"start": <first shot number>, "end": <last shot number>, "title": "Thai title for the Short, max 60 chars, 1 emoji ok"}}]}}

Shots:
{shots}"""


def pick_segments(sc: list[dict], provider: str, n: int = 3, lo: float = 25, hi: float = 58) -> list[dict]:
    """ช่วงที่ดีที่สุดสำหรับทำ Shorts → [{"i0", "i1", "title"}] (AI เลือก ถ้าไม่ได้ใช้ช่วงต้นบท/ต้นช่วงเท่าๆ กัน)"""
    dur = lambda a, b: sc[b]["b"] - sc[a]["start"]
    out: list[dict] = []
    if provider and provider != "none":
        try:
            lines = "\n".join(f"{k + 1}. [{s['start']:.0f}-{s['b']:.0f}s] {s['text'][:160]}" for k, s in enumerate(sc))
            data = P._parse_json(P.ask_ai(provider, PICK_PROMPT.format(n=n, lo=int(lo), hi=int(hi), shots=lines)))
            used: set[int] = set()
            for v in (data.get("shorts") or [])[:n]:
                a, b = int(v.get("start", 0)) - 1, int(v.get("end", 0)) - 1
                if not (0 <= a <= b < len(sc)) or used & set(range(a, b + 1)):
                    continue
                while b > a and dur(a, b) > hi + 5:  # ยาวเกิน → ตัดท้าย
                    b -= 1
                while b + 1 < len(sc) and dur(a, b) < lo and not (used & {b + 1}):  # สั้นเกิน → ต่อท้าย
                    b += 1
                if dur(a, b) < lo * 0.7:
                    continue
                used |= set(range(a, b + 1))
                out.append({"i0": a, "i1": b, "title": P.clean_text(str(v.get("title") or ""))[:80]})
        except Exception as e:
            print("AI เลือกช่วงทำ Shorts ไม่ได้ ใช้แบบแบ่งเท่าๆ กัน:", str(e)[:200])
    if not out:  # สำรอง: เริ่มที่ต้นคลิป แล้วกระจายจุดเริ่มเท่าๆ กันตลอดคลิป
        starts = [round(k * len(sc) / n) for k in range(n)]
        last = -1
        for a in starts:
            a = max(a, last + 1)
            if a >= len(sc):
                break
            b = a
            while b + 1 < len(sc) and dur(a, b + 1) <= hi:
                b += 1
            if dur(a, b) >= lo * 0.7:
                out.append({"i0": a, "i1": b, "title": ""})
                last = b
    return sorted(out, key=lambda x: x["i0"])


def make_shorts(shots: list[dict], voice: Path, total: float, own_dir: Path, workdir: Path, outdir: Path, *,
                provider: str = "none", n: int = 3, music: Path | None = None, music_volume: float = 0.2,
                progress=lambda p, m: None) -> list[dict]:
    """คลิปยาว → Shorts แนวตั้ง n ตัว (ใช้เสียงพากย์ + รูปเดิม ไม่ต้องพากย์ใหม่)"""
    sc = _scenes(shots, total)
    progress(2, "ให้ AI เลือกช่วงที่เหมาะทำ Shorts")
    segs = pick_segments(sc, provider, n)
    if not segs:
        raise RuntimeError("คลิปสั้นเกินไป หาช่วงทำ Shorts ไม่ได้")
    workdir = workdir.resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    res = []
    for k, sg in enumerate(segs):
        t0 = max(0.0, float(sc[sg["i0"]]["start"]) - 0.12)
        t1 = float(sc[sg["i1"]]["b"])
        cut = workdir / f"voice_{k}.wav"
        P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t0:.3f}", "-to", f"{t1:.3f}", "-i", str(voice), str(cut)])
        sub = [{**{x: y for x, y in s.items() if x not in ("a", "b")},
                "start": float(s["start"]) - t0, "end": float(s["end"]) - t0}
               for s in sc[sg["i0"]:sg["i1"] + 1]]
        out = outdir / f"short_{k + 1}.mp4"
        base = 5 + 95 * k / len(segs)
        build(sub, cut, t1 - t0, own_dir, workdir / f"s{k}", out, layout="vertical", music=music, music_volume=music_volume,
              brand={"sfx_lib": True, "amb_bed": False},
              progress=lambda p, m, base=base, k=k: progress(base + p * 0.95 / len(segs), f"Short {k + 1}/{len(segs)}: {m}"))
        res.append({"file": out.name, "title": sg["title"] or sc[sg["i0"]]["text"][:60], "start": round(t0, 1),
                    "end": round(t1, 1), "duration": round(t1 - t0, 1)})
    return res
