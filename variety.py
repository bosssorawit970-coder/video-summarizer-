"""🔁 คลิปยาว: ภาพไม่ซ้ำ + คลิป YouTube ที่ไม่ตรงประโยค → ภาพนิ่งที่ตรงแทน (ธ.ค. 2026)
1. การ์ดจอเทียบคลิปที่หามาว่าหน้าตาเหมือนกันไหม (เรือลำเดิม มุมเดิม = ซ้ำ แม้ตัดคนละช่วง)
2. AI ให้คะแนนว่าแต่ละคลิป "แสดงสิ่งที่ประโยคพูด" แค่ไหน (แค่เป็นเรื่องเดียวกันไม่พอ)
3. ช็อตที่ซ้ำ/ไม่ตรง/ไม่มีภาพ → หาภาพนิ่งจากเน็ต (คำค้นจาก seek.py) แล้วให้ AI เทียบกับคลิปเดิม → เปลี่ยนเฉพาะที่ดีกว่าจริง
ไม่แตะ: ภาพของบอสที่ใช้ไม่เกิน 3 ครั้ง · ช็อตที่ปักหมุด · ช็อตกราฟิก · ไม่วาดภาพ AI
⏱ ราว 1–2 นาที เพดาน 4 นาที · AI/การ์ดจอใช้ไม่ได้ = ใช้ของเดิม"""
from __future__ import annotations

import hashlib
import shutil
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

import pipeline as P

SINCE = 1798256500          # งานที่สร้างก่อนมีฟีเจอร์นี้ไม่แตะ
SAME, LIKE = 0.93, 0.88     # ภาพเดียวกัน / หน้าตาเหมือนกัน (วัดจริง: เรือลำเดิม .94–.99 · เรือคนละลำ .77–.81)
REUSE = 3                   # รูปของบอส 1 รูปใช้ได้กี่ครั้งต่อคลิปก่อนหาภาพอื่นมาแทน
FAR_S, FAR_N = 45.0, 10     # ภาพหน้าตาเดิมกลับมาได้ถ้าห่างเกินนี้ (วินาที และจำนวนช็อต)
VID = (".mp4", ".mov", ".m4v", ".webm", ".mkv")

JUDGE = """You are a strict picture editor of a Thai documentary. Title: {title}
The contact sheets show numbered pictures (number on the yellow label). For each narration line below, its candidate pictures are listed.
Score every candidate 0-10 for how well a viewer SEES what that sentence says:
10 = shows exactly the thing/action in the sentence; 7 = clearly the thing the sentence is about; 5 = same story but not what this sentence says
(e.g. the ship again while the sentence is about food on a table); 2 = other subject; 0 = unrelated, collage, or full of text.
If the line names a person or character and the picture shows someone else: at most 2.
An obviously modern photo for a sentence set in the past: at most 4.
Something odd that the sentence does not mention steals the attention (a cat at the table, a posing model, a logo): at most 4.
An awkward close-up of a body part (crotch, chest, bottom), a blurred or unrecognisable picture: at most 2.
{lines}
Reply JSON only: {{"lines": [{{"id": 1, "scores": {{"12": 7, "13": 3}}}}]}} with every line and every candidate."""


def pic(f: Path) -> Path:
    return f.with_suffix(".png") if f.suffix.lower() in VID else f


def trim(f: Path) -> bool:
    """🖼 รูปเก่าที่มีขอบสีเรียบ (น้ำเงิน/ดำ/ขาว/เทา) ติดมา → ตัดขอบออก · พื้นหลังเรียบในภาพจริงไม่โดน (ต้องตัดคมเป็นแนวเกือบทั้งด้าน)"""
    import numpy as np
    from PIL import Image
    try:
        with Image.open(f) as im:
            im = im.convert("RGB")
            w, h = im.size
            a = np.asarray(im.resize((240, 240)), np.float32)

        def side(m) -> int:  # m = (ลึกจากขอบ, ตามแนวขอบ, สี)
            c = np.median(m[:2].reshape(-1, 3), axis=0)
            flat = (np.abs(m - c).max(2) < 16).mean(1)
            k = next((k for k in range(96) if flat[k] < .93), 96)
            if not 4 <= k < 96:
                return 0
            return k + 1 if float((np.abs(m[min(k + 2, 239)] - c).max(1) > 26).mean()) > .7 else 0
        T = a.transpose(1, 0, 2)
        l, r, t, b = side(T), side(T[::-1]), side(a), side(a[::-1])
        if not (l or r or t or b):
            return False
        box = (int(w * l / 240) + (2 if l else 0), int(h * t / 240) + (2 if t else 0), w - int(w * r / 240) - (2 if r else 0), h - int(h * b / 240) - (2 if b else 0))
        if box[2] - box[0] < max(320, .35 * w) or box[3] - box[1] < max(240, .35 * h):
            return False
        im.crop(box).save(f, **({"quality": 94} if f.suffix.lower() in (".jpg", ".jpeg") else {}))
        return True
    except Exception as e:
        print("🖼 ตัดขอบรูปไม่ได้:", str(e)[:80])
        return False


def looks(files: list[Path]):
    """ความเหมือนกันของภาพทุกคู่ (-1..1) · การ์ดจอไม่พร้อม = None"""
    import smart as SM
    if not files or not SM.ready():
        return None
    if SM._eye():
        E = SM.eye_image([pic(f) for f in files])
        return (E @ E.T - SM.EYE_B) / SM.EYE_A
    E = SM.image_emb([pic(f) for f in files])
    return E @ E.T


def judge(title: str, rows: list[tuple[str, list[Path]]], cap: float = 40) -> list[list[float]] | None:
    """rows = [(ประโยค, [ภาพ…])] → คะแนนทุกภาพ · Gemini รุ่นเล็กก่อน → AI รุ่นใหญ่ในคอม · ไม่ได้เลย = None"""
    import eyes as EY
    import footage as FT
    t0, tiles, lines, num = time.time(), [], [], []
    for i, (text, files) in enumerate(rows):
        ks = []
        for f in files:
            tiles.append({"code": str(len(tiles) + 1), "img": pic(f)})
            ks.append(len(tiles))
        num.append(ks)
        lines.append(f"Line {i + 1}: {text[:220]}\n  candidates: {', '.join(map(str, ks))}")
    if not tiles:
        return None
    pr, parts, d = JUDGE.format(title=(title or "-")[:200], lines="\n".join(lines)), FT._sheets(tiles), None
    try:
        with P.gemini_deadline(cap):
            d = P._parse_json(P._ask_gemini(pr, parts, lite_first=True))
    except Exception as e:
        print("🔁 Gemini ให้คะแนนภาพไม่ได้:", str(e)[:120])
        try:
            if EY.ready() and len(tiles) <= 48:
                d = P._parse_json(EY.ask(pr, parts, timeout=max(30, 1.8 * cap - (time.time() - t0))))
        except Exception as e2:
            print("🔁 AI ในคอมให้คะแนนภาพไม่ได้:", str(e2)[:120])
    if not isinstance(d, dict):
        return None
    out: list[list[float]] = [[-1.0] * len(k) for k in num]
    for x in d.get("lines") or []:
        try:
            i = int(x.get("id")) - 1
            sc = x.get("scores") or {}
            for j, k in enumerate(num[i]):
                if str(k) in sc:
                    out[i][j] = float(sc[str(k)])
        except (TypeError, ValueError, IndexError, AttributeError):
            continue
    got = sum(v >= 0 for r in out for v in r)
    return out if got >= 0.6 * len(tiles) else None


def repeats(S, order: list[int], t: list[float], score: list[float], thr: float = LIKE) -> set[int]:
    """ช็อตที่ภาพหน้าตาเหมือนช็อตอื่นที่ใกล้กัน → เก็บตัวที่ตรงประโยคที่สุดไว้ ที่เหลือ = ซ้ำ"""
    keep: list[int] = []
    for i in sorted(order, key=lambda i: (-score[i], i)):
        if not any(S[i][k] >= thr and (abs(t[i] - t[k]) < FAR_S or abs(i - k) < FAR_N) for k in keep):
            keep.append(i)
    return set(order) - set(keep)


def _photos(want: list[int], rows: dict, wd: Path, cap: float, say) -> dict[int, list[Path]]:
    """หาภาพนิ่งทีละช็อต (พร้อมกัน 3) · rows[i] = {"text","search","see"}"""
    import story as ST
    wd.mkdir(parents=True, exist_ok=True)
    done = [0]

    def one(i):
        P._GQ.on = True
        r, got = rows[i], []
        d = {"narration": r["text"], "search": r["search"], "image": r.get("see") or r["search"], "_web": True}
        for q in dict.fromkeys([r["search"], r.get("see") or "", " ".join(r["search"].split()[:3])]):
            if not q.strip():
                continue
            try:
                got += [n for n in ST.photo_first(d, i, wd, 4, query=q) if not ST.is_video(n) and n not in got]
            except Exception as e:
                print(f"🔁 ช็อต {i + 1} ค้น “{q}” ไม่ได้:", str(e)[-90:])
            if len(got) >= 3:
                break
        done[0] += 1
        say(f"หาภาพนิ่งแทนคลิปที่ซ้ำ/ไม่ตรง {done[0]}/{len(want)}")
        for n in got[:4]:
            trim(wd / n)
        return [wd / n for n in got[:4]]
    ex = ThreadPoolExecutor(3)
    fs = {i: ex.submit(one, i) for i in want}
    wait(list(fs.values()), timeout=cap)
    ex.shutdown(wait=False, cancel_futures=True)
    return {i: f.result() for i, f in fs.items() if f.done() and not f.cancelled() and not f.exception()}


def choose(cur: float, dup: bool, cand: list[tuple[float, Path]], have: bool) -> Path | None:
    """คะแนนคลิปเดิม + ภาพนิ่ง → ใช้ภาพไหน (None = ของเดิม)"""
    if not cand:
        return None
    s, f = max(cand, key=lambda c: c[0])
    if not have:                      # ช็อตที่ไม่มีภาพ (เดิมใช้ภาพก่อนหน้าต่อ)
        return f if s >= 6 else None
    if dup:                           # คลิปซ้ำ: ภาพนิ่งที่ตรงพอ ๆ กันก็ดีกว่าเห็นภาพเดิมอีก
        return f if s >= 6 or (s >= 5 and s >= cur) else None
    return f if s >= 6 and s >= cur + 2 else None


def run(shots: list[dict], own: Path, wd: Path, title: str = "", empties: bool = True, say=lambda m: None, cap: float = 240,
        series: dict | None = None, real: bool = False, wide: bool = True) -> dict:
    """แก้ shots ในตัว · คืน {"dup","weak","empty","changed","sec"}"""
    t0 = time.time()
    left = lambda: cap - (time.time() - t0)
    body = [i for i, x in enumerate(shots) if not x.get("head") and (x.get("text") or "").strip()]
    lines = [str(shots[i].get("text") or "") for i in body]
    t = [float(shots[i].get("start") or 0) for i in body]
    img = [str(shots[i].get("own") or "") for i in body]

    def free(k: int) -> bool:
        g = shots[body[k]].get("gfx")
        g = g if isinstance(g, dict) else {}
        return not shots[body[k]].get("pin") and (not g or (bool(g.get("auto")) and g.get("kind") != "map"))  # กราฟิกอื่นวางทับภาพ → ยังต้องมีภาพที่ตรง
    foot = [k for k in range(len(body)) if img[k].startswith("foot_") and free(k) and pic(own / img[k]).is_file()]
    mine = [k for k in range(len(body)) if img[k] and not img[k].startswith(("foot_", "auto_")) and free(k) and pic(own / img[k]).is_file()]
    empty = [k for k in range(len(body)) if empties and not img[k] and not shots[body[k]].get("auto") and not shots[body[k]].get("hold")
             and free(k) and float(shots[body[k]].get("end") or 0) - t[k] >= 1.4]
    use: Counter = Counter(img[k] for k in mine)
    busy = [k for k in mine if use[img[k]] > REUSE]  # 🖼 รูปของบอสที่วนใช้หลายรอบ (รูปน้อยกว่าบท) → เก็บครั้งที่ตรงที่สุดไว้ ที่เหลือหาภาพอื่น
    st = {"dup": 0, "weak": 0, "empty": len(empty), "reuse": 0, "changed": 0, "sec": 0}
    if not foot and not empty and not busy:
        return st
    say("ตรวจว่าคลิปซ้ำกัน/ตรงประโยคไหม")
    score = [5.0] * len(body)
    al = foot + busy
    bl = [al[g:g + 36] for g in range(0, len(al), 36)]
    with ThreadPoolExecutor(3) as ex:
        for part, r in zip(bl, ex.map(lambda p: judge(title, [(lines[k], [own / img[k]]) for k in p], 45), bl)):
            for k, v in zip(part, r or []):
                if v[0] >= 0:
                    score[k] = v[0]
    dup: set[int] = set()
    S = looks([own / img[k] for k in foot])
    if S is not None:
        pos = {k: n for n, k in enumerate(foot)}
        M = {a: {b: S[pos[a]][pos[b]] for b in foot} for a in foot}
        dup = repeats(M, foot, t, score, LIKE if not real else .97 if wide else .90)  # ฟุตเทจทุกแนวเลือกฉากไม่ซ้ำมาแล้ว (มุมกว้างสนามบอลหน้าตาคล้ายกันหมด ≠ ซ้ำ)
    weak = {k for k in foot if score[k] < 5.5} - dup
    if real:  # 🌍 ฉากผ่านการดูภาพ+เลือกโดย AI มาแล้ว · ตัวให้คะแนนรอบนี้แกว่ง (ฟิล์มเก่าเคยโดน 37/41 ช็อต ทั้งที่ตรง = หารูปเพิ่ม 3 นาที) → เอาเฉพาะที่แย่จริง
        weak = set(sorted((k for k in weak if score[k] <= 3), key=lambda k: score[k])[:max(3, len(foot) // 8)])
    kept: dict[str, list[int]] = {}
    again: set[int] = set()
    for k in sorted(busy, key=lambda k: (-score[k], k)):
        q = kept.setdefault(img[k], [])
        if len(q) < REUSE and all(abs(t[k] - t[o]) >= FAR_S for o in q):
            q.append(k)
        else:
            again.add(k)
    dup |= again
    st.update(dup=len(dup) - len(again), weak=len(weak), reuse=len(again))
    want = sorted(dup | weak | set(empty), key=lambda k: (k not in empty if real else False, k not in dup, score[k]))[:max(12, int(cap / (2.5 if series else 5)))]
    print(f"🔁 คลิปที่หามา {len(foot)} ช็อต · ซ้ำ {st['dup']} · ไม่ตรงประโยค {len(weak)} · ไม่มีภาพ {len(empty)} · รูปบอสวนซ้ำ {len(again)}")
    if not want or left() < 40:
        st["sec"] = round(time.time() - t0)
        return st
    found: dict[int, list[Path]] = {}
    if series:  # 🎌 เรื่องที่มีภาพทางการ (อนิเมะ/หนัง) → ใช้ภาพของเรื่องนั้น ไม่เอาภาพสต็อกมาปน
        import series as SR
        import story as ST
        tmp = [{"narration": x, "search": ""} for x in lines]
        SR.fill(tmp, series, wd, lambda i, n: ST.next_names(wd, i, n), idx=want, cap=min(40, left() * 0.4), wide=True)
        found = {k: [wd / n for n in (tmp[k].get("options") or [])[:4] if (wd / n).is_file()] for k in want if tmp[k].get("img")}
    else:
        import seek as SK
        rows = {k: {"text": lines[k], "search": SK.tidy(shots[body[k]].get("search") or ""), "see": ""} for k in want}
        for g in range(0, len(want), 15):
            if left() < 60:
                break
            part = sorted(want[g:g + 15])
            try:
                with P.picture_words(), P.gemini_deadline(20):
                    for k, x in SK.ask(title, lines, part).items():
                        rows[k].update(search=x["search"], see=SK.tidy(x["see"]))
            except Exception as e:
                print("🔁 คิดคำค้นภาพนิ่งไม่ได้ (ใช้คำค้นเดิม):", str(e)[:120])
                break
        if P.answered_by() == "big":
            import eyes as EY
            EY.free()
        found = _photos(want, rows, wd, max(20, left() - 50), say)
    # ภาพนิ่งที่หน้าตาเหมือนภาพที่ใช้อยู่ = ไม่ช่วยอะไร
    say("เทียบภาพนิ่งกับคลิปเดิม")
    stay = [k for k in range(len(body)) if img[k] and k not in dup and pic(own / img[k]).is_file()]
    cand = [(k, f) for k in want for f in found.get(k) or [] if f.is_file()]
    if not cand:
        st["sec"] = round(time.time() - t0)
        return st
    A = [own / img[k] for k in stay] + [f for _, f in cand]
    S = looks(A)
    at = [t[k] for k in stay] + [t[k] for k, _ in cand]
    n0 = len(stay)

    def near(q: int, others: list[int]) -> bool:
        return S is not None and any(S[q][o] >= (LIKE if abs(at[q] - at[o]) < FAR_S else SAME) for o in others)
    ok = [q for q in range(len(cand)) if not near(n0 + q, [o for o in range(n0) if stay[o] != cand[q][0]])]
    byk: dict[int, list[int]] = {}
    for q in ok:
        byk.setdefault(cand[q][0], []).append(q)
    ks = [k for k in want if byk.get(k)]
    val: dict[int, float] = {}
    for g in range(0, len(ks), 9):
        if left() < 5:
            break
        part = ks[g:g + 9]
        files = [([own / img[k]] if img[k] else []) + [cand[q][1] for q in byk[k][:4]] for k in part]
        r = judge(title, list(zip([lines[k] for k in part], files)), min(40, max(15, left())))
        for k, v in zip(part, r or []):
            if img[k] and v[0] >= 0:
                score[k] = v[0]
                v = v[1:]
            elif img[k]:
                v = v[1:]
            for q, s in zip(byk[k][:4], v):
                val[q] = s
    used = list(range(n0))
    for k in sorted(ks):
        c = [(val[q], cand[q][1]) for q in byk[k][:4] if val.get(q, -1) >= 0 and not near(n0 + q, [u for u in used if u >= n0 or stay[u] != k])]
        f = choose(score[k], k in dup, c, bool(img[k]))
        if f is None:
            if img[k] and score[k] < 4:  # ไม่ตรงและไม่มีตัวแทนที่ดีกว่า → แจ้งบอสในผลตรวจ
                shots[body[k]]["doubt"] = True
            continue
        nm = f"auto_{hashlib.sha1(f.read_bytes()).hexdigest()[:10]}{f.suffix.lower()}"
        shutil.copy(f, own / nm)
        x = shots[body[k]]
        for key in ("own", "hold", "auto_alts"):
            x.pop(key, None)
        x["auto"], x["doubt"] = nm, False
        used.append(n0 + next(q for q in byk[k] if cand[q][1] == f))
        st["changed"] += 1
        print(f"🔁 ช็อต {k + 1}: {'คลิปซ้ำ' if k in dup else 'คลิปไม่ตรง' if img[k] else 'ไม่มีภาพ'} ({score[k]:.0f}) → ภาพนิ่ง ({max(c)[0]:.0f})")
    st["sec"] = round(time.time() - t0)
    print(f"⏱ 🔁 ภาพไม่ซ้ำ: เปลี่ยน {st['changed']}/{len(want)} ช็อต · {st['sec']} วิ")
    return st
