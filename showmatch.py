"""🎬 โหมดสรุปคลิป: เลือก "ภาพจากต้นฉบับ" ให้ตรงกับบทแต่ละช่วง
เดิมภาพ = ช่วงเวลาที่มีคนพูดเรื่องนั้น → คลิปข่าว/สัมภาษณ์ได้แต่หน้าคนพูด ทั้งที่ต้นฉบับมีภาพจริงอยู่ช่วงอื่น (ช่วงที่ไม่มีคนพูดเลือกไม่ได้เลย)
ตอนนี้การ์ดจอดูทั้งต้นฉบับ: ช่วงที่เป็นคนนั่งพูดหน้ากล้อง หรือมีภาพที่ตรงบทกว่าชัดเจน → เปลี่ยนไปใช้ภาพที่ตรง (เสียงพากย์เดิม)
c["show"] = [[เริ่ม, จบ, (ซูม), (1 = เก็บส่วนบน 2 = เก็บส่วนล่าง)], ...] วินาทีในต้นฉบับ · ไม่มี = ใช้ช่วงเดิม · การ์ดจอไม่พร้อม/เกินเวลา = ใช้ช่วงเดิมทั้งหมด"""
from __future__ import annotations

import re
import shutil
import subprocess
import time
from pathlib import Path

import numpy as np

CAP = 45.0        # เพดานเวลาทั้งขั้น (วิ)
MAX_F = 240       # ดูไม่เกินกี่เฟรม
GAIN = 0.045      # ภาพอื่นต้องตรงบทกว่าเท่านี้ ถึงเปลี่ยนช่วงที่ภาพเดิมใช้ได้อยู่แล้ว
HEAD = 0.7        # ต้นฉบับเป็นคนพูดหน้ากล้องเกินสัดส่วนนี้ = คนคือเนื้อหา (สตรีมเมอร์/วล็อก) → ไม่ถือว่าเป็นภาพเสีย
FACE = re.compile(r"\b(talk|speak|interview|presenter|to the camera)", re.I)  # AI บอกให้โชว์คนพูด = ไม่ใช้เป็นคำค้นภาพ
# ไม่ใช่ "คนนั่งพูด": มือถือของ/สาธิต/สัตว์/สถานที่/เกม (วัดจริง 3 คลิป: คนพูด +4 ถึง +8 · คนสาธิตทำของ -1 ถึง -8 · สตรีมเมอร์ ~0)
OTHER = ("hands holding a bottle or an object, close-up", "a person demonstrating how to make something", "food or drink close-up",
         "an animal in nature", "a landscape or a place", "a machine or a tool", "people doing an activity together",
         "a computer screen or a video game")
PART = 1.6        # ท่อนภาพสั้นสุด (วิ)


def frames(src: Path, dur: float, work: Path) -> tuple[list[Path], float, list[float]]:
    """→ (เฟรม, ระยะห่างวินาที, เวลาที่ภาพตัด) · ถอดภาพรอบเดียว · คลิปยาวเกิน 12 นาทีดูเฉพาะคีย์เฟรม"""
    step = max(0.5, dur / MAX_F)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    fast = ["-skip_frame", "nokey"] if dur > 720 else []
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *fast, "-i", str(src), "-filter_complex",
                        f"[0:v]scale=384:-2,split[a][b];[a]fps={1 / step:.5f}:round=near[o];[b]select='gt(scene,0.28)',showinfo[n]",
                        "-map", "[o]", "-q:v", "5", str(work / "f_%05d.jpg"), "-map", "[n]", "-f", "null", "-"],
                       capture_output=True, text=True, errors="replace", timeout=CAP * 0.8)
    cuts = [float(x) for x in re.findall(r"pts_time:([\d.]+)", p.stderr)]
    return sorted(work.glob("f_*.jpg")), step, sorted(cuts)


def shots(n: int, step: float, dur: float, cuts: list[float], E, bad) -> list[dict]:
    """แบ่งต้นฉบับเป็นช็อต (ตัดตรงรอยตัดภาพ + จุดที่ภาพเปลี่ยนเรื่อง) → [{a, b, k: ลำดับเฟรม, bad}]"""
    edge = [0.0] + [c for c in cuts if 0.3 < c < dur - 0.3] + [dur]
    for k in range(1, n):  # เฟดเข้าหากัน (ตัวจับรอยตัดไม่เห็น)
        if (float(E[k] @ E[k - 1]) < 0.80 or bad[k] != bad[k - 1]) and not any(abs(k * step - step / 2 - c) <= step for c in edge):
            edge.append(k * step - step / 2)
    edge = sorted(set(round(x, 2) for x in edge))
    out = []
    for a, b in zip(edge, edge[1:]):
        ks = [k for k in range(n) if a <= k * step < b]
        if b - a < 0.8 or not ks:
            continue
        out.append({"a": a + (0.08 if a else 0.0), "b": b - 0.1, "k": ks, "bad": float(np.mean([bad[k] for k in ks])) >= 0.5})
    return out


def need_of(c: dict) -> float:
    n = len(re.sub(r"\s", "", c.get("narration") or ""))
    return max(2.5, n / 14.0 + 0.9)


def pick(clips: list[dict], S, sh: list[dict], step: float, gain: float = GAIN) -> list[list[list[float]] | None]:
    """เลือกภาพให้แต่ละช่วงตามลำดับบท
    · ภาพที่ใช้ไปแล้วไม่ใช้ซ้ำถ้ายังมีภาพอื่น · เว้นภาพในช่วงของบทอื่นไว้ให้เจ้าของก่อน
    · ภาพดีหมด → ใช้ภาพเดิมซ้ำได้อีกครั้งแบบซูมเข้า (ดีกว่าหน้าคนพูด) · ไม่พออีก → ช่วงเดิมของมัน"""
    spoken = lambda c: not c.get("keep_audio") and bool((c.get("narration") or "").strip())
    used: list[tuple[float, float]] = [(c["start"], c["end"]) for c in clips if not spoken(c)]
    twice: list[tuple[float, float]] = []
    n = S.shape[1]
    good = [s for s in sh if not s["bad"]]
    span = lambda c: (float(c["start"]), min(max(float(c["end"]), float(c["start"]) + need_of(c)), sh[-1]["b"]))  # ช่วงที่จะขึ้นจอจริง (บทยาวกว่า = ภาพเดินต่อ)
    lap = lambda a, b, x, y: max(0.0, min(b, y) - max(a, x))

    def free(s, taken):  # ส่วนที่ยังไม่ถูกใช้ของช็อต
        segs = [[s["a"], s["b"]]]
        for ua, ub in taken:
            nx = []
            for a, b in segs:
                if ub <= a or ua >= b:
                    nx.append([a, b])
                    continue
                if ua - a >= PART:
                    nx.append([a, ua])
                if b - ub >= PART:
                    nx.append([ub, b])
            segs = nx
        return [x for x in segs if x[1] - x[0] >= PART]

    def score(row, a, b):
        ks = [k for k in range(n) if a - step / 2 <= k * step <= b + step / 2] or [min(n - 1, int(a / step))]
        return float(np.mean(S[row, ks]))

    def take(cand, row, need, parts, zoom, store):
        """หยิบท่อนตามคะแนนจนพอเวลาบท → ได้มากี่วินาที"""
        got = 0.0
        for v, a, b in sorted(cand, key=lambda x: -x[0]):
            if got >= need * 0.9 or len(parts) >= 5 or (parts and v < max(x[0] for x in cand) - 0.08):
                break
            L = max(PART, need - got)
            if b - a > L + PART:  # หยิบชิดหัวหรือท้ายช็อต ไม่เจาะกลาง (ส่วนที่เหลือจะได้ใช้ต่อได้)
                a, b = (a, a + L) if score(row, a, a + L) >= score(row, b - L, b) - 0.01 else (b - L, b)
            elif b - a > L:
                b = a + L
            parts.append([round(a, 2), round(b, 2)] + ([zoom] if zoom > 1 else []))
            store.append((a, b))
            got += b - a
        return got
    out: list = []
    row = -1
    for ci, c in enumerate(clips):
        if not spoken(c):
            out.append(None)
            continue
        row += 1
        need = need_of(c)
        a0, b0 = span(c)
        others = [span(x) for k, x in enumerate(clips) if k > ci and spoken(x)]
        head = sum(lap(a0, b0, s["a"], s["b"]) for s in sh if s["bad"]) / max(0.1, b0 - a0) >= 0.18
        cand = [[score(row, a, b) + (0.015 if lap(a, b, a0, b0) > 0 else 0.0)
                 - (0.03 if any(lap(a, b, x, y) > 0.5 * (b - a) for x, y in others) else 0.0), a, b]
                for s in good for a, b in free(s, used)]
        base = score(row, a0, b0)
        if not (head or (cand and max(x[0] for x in cand) >= base + gain)):  # ช่วงเดิมใช้ได้ → ไม่แตะ (คลิปสาธิตเป็นขั้นตอน สลับแล้วเพี้ยน)
            used.append((a0, b0))
            out.append(None)
            continue
        parts: list = []
        got = take(cand, row, need, parts, 1.0, used)
        if got < need * 0.85 and good:  # ภาพดีที่ยังไม่ใช้หมดแล้ว → ใช้ซ้ำแบบซูม (คนละท่อนกับที่เพิ่งใช้)
            near = twice + [tuple(p[:2]) for p in parts] + ([tuple(p[:2]) for p in out[-1]] if out and out[-1] else [])
            again = [[score(row, a, b), a, b] for s in good for a, b in free(s, near)]
            got += take(again, row, need - got, parts, 1.35, twice)
        if got < need * 0.85 and good and any(x["bad"] for x in sh):  # ภาพดีมีน้อย → วนรอบสามแบบซูมต่างกัน ดีกว่าปล่อยคนนั่งพูดหน้ากล้องยาวๆ (เว้นภาพที่เพิ่งขึ้นจอ)
            near = [tuple(p[:2]) for p in parts] + ([tuple(p[:2]) for p in out[-1]] if out and out[-1] else [])
            again = [[score(row, a, b), a, b] for s in good for a, b in free(s, near)]
            got += take(again, row, need - got, parts, 1.6, [])
        if got < need * 0.7:  # ยังไม่พอจริงๆ → เติมด้วยช่วงเดิม
            t = max(PART, need - got)
            own = next(([s["a"], s["b"]] for s in sorted(sh, key=lambda s: s["a"] - s["b"])
                        if lap(a0, b0, s["a"], s["b"]) > 0 and all(lap(s["a"], s["b"], p[0], p[1]) <= 0 for p in parts)), None)
            if own:
                a = max(own[0], min(a0, own[1] - t))
                parts.append([round(a, 2), round(min(own[1], a + t), 2)])
        first = [p for p in parts if len(p) == 2]
        out.append(sorted(first) + sorted(p for p in parts if len(p) > 2) or None)
    return out


def match(plan: dict, src: Path, dur: float, work: Path) -> int:
    """ใส่ c["show"] ให้ช่วงที่ควรเปลี่ยนภาพ → จำนวนช่วงที่เปลี่ยน"""
    import footage as FT
    import smart as SM
    from PIL import Image
    clips = plan.get("clips") or []
    talk = [c for c in clips if not c.get("keep_audio") and (c.get("narration") or "").strip()]
    if len(talk) < 1 or dur < 12 or dur > 3 * 3600 or not SM.ready():
        return 0
    t0 = time.time()
    try:
        fs, step, cuts = frames(src, dur, work)
        if len(fs) < 8:
            return 0
        S = SM.fit_matrix([{"image": "" if FACE.search(c.get("see") or "") else c.get("see") or "", "narration": c["narration"]} for c in talk], fs)
        if S is None or time.time() - t0 > CAP:
            return 0
        import subclean as SC
        clean = SC.ready()  # มีตัวลบซับ → ภาพที่มีซับใช้ได้ ไม่ต้องหลบ/ซูม
        try:  # ช่วงที่ต้นฉบับมีซับ/แถบหัวข้อฝัง (จะโดนเบลอ) → เลือกทีหลัง
            cb = FT.caption_band(src, dur) if dur <= 600 else None
            if cb:
                S = S - (0.008 if clean else 0.03) * np.array([any(a <= k * step <= b for a, b in cb[2]) for k in range(len(fs))], np.float32)[None, :]
        except Exception:
            cb = None
        E = SM.image_emb(fs)
        bad = (E @ SM.text_emb(list(FT.TALK_PROMPTS)).T).max(1) - (E @ SM.text_emb(list(OTHER)).T).max(1) > 0.02
        frac = float(bad.mean())
        if frac > HEAD:
            print(f"🎬 ต้นฉบับเป็นคนหน้ากล้อง {frac * 100:.0f}% (คนคือเนื้อหา) → ใช้ภาพตามช่วงเดิม")
            return 0
        if frac >= 0.15 and sum(need_of(c) for c in talk) >= 10:  # 🙅 ช่วงเปิดเสียงเดิมที่เป็นคนนั่งพูดหน้ากล้อง (ไม่มีซับไทย คนดูฟังไม่รู้เรื่อง) → ตัดทิ้ง
            for c in [c for c in clips if c.get("keep_audio") and not c.get("song")]:
                ks = [k for k in range(len(fs)) if c["start"] - step / 2 <= k * step <= c["end"] + step / 2]
                if ks and float(np.mean([bad[k] for k in ks])) >= 0.7:
                    clips.remove(c)
                    print(f"🙅 ตัดช่วงคนพูดหน้ากล้องออก {c['start']:.0f}-{c['end']:.0f} วิ")
        import eppick as EP
        ims = [Image.open(f).convert("L") for f in fs]
        y0, y1 = cb[:2] if cb else (0.7, 1.0)  # ดูเฉพาะเหนือแถบซับ: แผ่นชื่อเรื่อง/ตัวหนังสือใหญ่ของช่องอื่น (วัดจริง 38/38 เฟรม)
        w, h = ims[0].size
        box = (0, int(h * .05), w, int(h * (y0 - .02))) if y0 > .4 else (0, int(h * (y1 + .02)), w, int(h * .95))
        card = np.array([EP._has_text(np.asarray(m.crop(box).resize((480, max(8, (box[3] - box[1]) * 480 // w))))) for m in ims], bool)
        if card.mean() >= 0.5:  # ป้ายเครดิต/ลายน้ำค้างทั้งคลิป = เลี่ยงไม่ได้
            card[:] = False
        card |= np.r_[card[1:], False] | np.r_[False, card[:-1]]  # เผื่อป้ายที่กำลังเลื่อนเข้า/ออก (เคยโผล่ครึ่งวิต้นคลิป)
        card |= np.array([float(np.asarray(m.resize((48, 48))).mean()) < 9 for m in ims])  # จอดำ/เฟด
        if card.mean() < 0.6:
            bad = bad | card
        sh = shots(len(fs), step, dur, cuts, E, bad)
        if len(sh) < 2:
            return 0
        res = pick(clips, S, sh, step, 0.0 if plan.get("critic") else GAIN if frac >= 0.15 else 0.07)  # บทวิจารณ์ไม่ได้เล่าตามเวลา → เลือกภาพตามที่พูดเต็มที่
        n = 0
        for c, p in zip(clips, res):
            c.pop("show", None)
            if p:
                c["show"] = p if clean else dodge(p, cb)
                n += 1
        print(f"⏱ 🎬 ภาพตรงบท: เปลี่ยนภาพ {n}/{len(talk)} ช่วง · ต้นฉบับ {len(sh)} ช็อต · คนพูดหน้ากล้อง {frac * 100:.0f}%"
              f" · {time.time() - t0:.1f} วิ")
        return n
    except Exception as e:
        print("🎬 เลือกภาพให้ตรงบทไม่ได้ (ใช้ช่วงเดิม):", str(e)[-160:] or type(e).__name__)
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def dodge(parts: list, cb) -> list:
    """ท่อนที่มีซับ/แถบหัวข้อฝัง → ซูมเฉพาะส่วนที่ไม่มีซับ (สะอาดกว่าแถบเบลอ) · แถบอยู่กลางจอ/ใหญ่ไป = ปล่อยให้เบลอ"""
    if not cb:
        return parts
    y0, y1, spans = cb
    side = 1 if y0 >= 0.58 else 2 if y1 <= 0.42 else 0
    if not side:
        return parts
    z = 1 / (y0 - 0.01) if side == 1 else 1 / (1 - y1 - 0.01)
    out = []
    for p in parts:
        for s, e in spans:  # ซับโผล่แค่ปลายท่อน → หั่นปลายทิ้ง ไม่ต้องซูมทั้งท่อน
            if s <= p[0] < e <= p[0] + 1.0 and p[1] - e >= PART:
                p = [round(e, 2), *p[1:]]
            elif p[1] - 1.0 <= s < p[1] <= e and s - p[0] >= PART:
                p = [p[0], round(s, 2), *p[2:]]
        hit = sum(max(0.0, min(p[1], e) - max(p[0], s)) for s, e in spans)
        out.append([p[0], p[1], round(max(z, p[2] if len(p) > 2 else 1.0), 3), side] if hit > 0.15 else p)
    return out


def fit(parts: list, need: float) -> tuple[list, float]:
    """ให้ภาพยาวพอดีเสียงพากย์จริง: ยาวไป → หั่นท่อนที่ยาวสุดก่อน (ไม่ทิ้งท่อนไหน) · สั้นไป → ชะลอภาพไม่เกิน 1.35 เท่า"""
    p = [list(map(float, x)) for x in parts]
    tot = sum(x[1] - x[0] for x in p)
    while tot > need + 0.05:
        k = max(range(len(p)), key=lambda i: p[i][1] - p[i][0])
        room = p[k][1] - p[k][0] - PART
        if room <= 0.01:
            if len(p) == 1:
                break
            tot -= p[-1][1] - p[-1][0]
            p.pop()
            continue
        cut = min(room, max(0.1, (tot - need) / 2), tot - need)
        p[k][1] -= cut
        tot -= cut
    return p, min(1.35, max(1.0, need / max(0.1, sum(x[1] - x[0] for x in p))))


def build(src: Path, parts: list, out: Path, need: float, fps: int = 30) -> Path:
    """ต่อท่อนภาพของช่วงเดียวเป็นไฟล์ชั่วคราว (ไม่มีเสียง) ให้ตัวตัดต่อใช้แทนต้นฉบับ"""
    import pipeline as P
    parts, slow = fit(parts, need)
    inp, fc = [], ""
    i0 = P.probe(src)
    W, H = int(i0["width"]) // 2 * 2, int(i0["height"]) // 2 * 2
    for k, x in enumerate(parts):
        a, b, z = x[0], x[1], (x[2] if len(x) > 2 else 1.0)
        inp += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(src)]
        y = {1: "0", 2: "ih-oh"}.get(int(x[3]) if len(x) > 3 else 0, "(ih-oh)*0.4")
        crop = f"crop=iw/{z:.3f}:ih/{z:.3f}:(iw-ow)/2:{y}," if z > 1.01 else ""
        fc += f"[{k}:v]setpts=(PTS-STARTPTS)*{slow:.4f},{crop}scale={W}:{H},fps={fps},setsar=1,format=yuv420p[v{k}];"
    fc += "".join(f"[v{k}]" for k in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[v]"
    P.run(["ffmpeg", "-y", "-v", "error", *inp, "-filter_complex", fc, "-map", "[v]", "-an",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", str(out)], timeout=180)
    return out


def middle(c: dict) -> float:
    """วินาทีที่เป็นตัวแทนภาพของช่วงนี้ (ทำปก/ภาพตัวอย่าง)"""
    p = max(c["show"], key=lambda x: x[1] - x[0]) if c.get("show") else (float(c["start"]), float(c["end"]))
    return (float(p[0]) + float(p[1])) / 2


def valid(show, dur: float) -> list | None:
    try:
        p = [[round(max(0.0, float(x[0])), 2), round(min(dur or 1e9, float(x[1])), 2)] + ([min(2.0, max(1.0, float(x[2])))] if len(x) > 2 else []) + ([int(x[3])] if len(x) > 3 else [])
             for x in show][:6]
        return [x for x in p if x[1] - x[0] >= 0.5] or None
    except (TypeError, ValueError, IndexError):
        return None
