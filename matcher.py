"""🎯 จับคู่ภาพกับประโยคให้ตรงที่สุด — ใช้ 2 สายตาที่ไม่ขึ้นต่อกัน แล้วบอกบอสเฉพาะจุดที่AI สองตัวเห็นไม่ตรงกัน

สายตาที่ 1 = AI ที่อ่านบทเข้าใจ: Gemini (เพดาน 45 วิ) · Gemini ล่ม/ช้า → 👀 ตาสำรองในคอม (เพดาน 60 วิ)
สายตาที่ 2 = การ์ดจอให้คะแนนภาพ↔ประโยค (smart.fit_matrix ~1-3 วิ)
· ไม่มีสายตาที่ 1 → ใช้การ์ดจออย่างเดียว · ไม่มีทั้งคู่ → เรียงตามลำดับที่บอสส่ง (ทางสุดท้ายจริงๆ) แล้วบอกให้บอสดู
· รูปที่ไม่เข้ากับฉากไหนเลย "ไม่ถูกใส่" (เดิมยัดลงฉากว่างใกล้ๆ → ได้ภาพไม่เกี่ยวกับเรื่อง)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

import numpy as np

import pipeline as P

WEAK = 0.195     # คะแนนการ์ดจอต่ำกว่านี้ = ภาพน่าจะไม่เกี่ยว (วัดจากงานบอส 3 เรื่อง: ภาพคนละเรื่อง 95% ต่ำกว่า 0.193 · ภาพที่ตรงครึ่งหนึ่งสูงกว่า 0.228)
SURE = 0.23
VID = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
GEMINI_CAP, LOCAL_CAP = 45, 60

ASK = """You are the picture editor of a Thai short documentary. Title: {title}
{n} numbered pictures are attached. The narration is split into numbered scenes.
1) "pictures": say honestly what each picture shows, max 14 words; name the exact person, character, species, machine or place when you recognise it.
2) "scenes": for EVERY scene list up to 3 pictures that honestly show what that sentence talks about, best first.
   Use the lines before it to understand who "it / he / they" is. A closing or thoughtful sentence: a picture of the story's main subject.
   "score" 0-10 for the first picture: 10 = shows exactly this sentence, 7 = right subject, 4 = only loosely related, 0 = nothing fits ("pics": []).
A picture of a different person, character or species than the sentence is about scores 0-3.
The pictures were usually uploaded roughly in story order, but trust the content first.
Do not force pictures: one that fits nowhere is left out. Neighbouring scenes get different pictures when both fit.
Scenes:
{lines}
Reply JSON only: {{"pictures": [{{"id": 1, "shows": "..."}}], "scenes": [{{"id": 1, "pics": [3, 1], "score": 8}}]}}"""

SEE = """This picture was collected for a Thai documentary titled "{title}". Say what the picture really shows: main subject (name the exact person, character, species, machine or place if you can tell), what it is doing, setting, and any readable text. Max 25 words, English. Do not guess beyond what is visible.
Reply JSON only: {{"shows": "..."}}"""

PICK = """The attached picture is a contact sheet; every tile has its number on a yellow label. You are the picture editor of a Thai short documentary. Title: {title}
What the tiles show:
{pics}

Narration in Thai, split into scenes:
{lines}

For EVERY scene choose up to 3 tiles that honestly show what that sentence talks about, best first. First work out what the sentence is about (who, what, where) using the scenes before it; the main subject of the tile must be that.
A closing or thoughtful sentence: a tile of the story's main subject.
Score of the first tile: 10 = shows exactly this sentence, 7 = right subject, 4 = loosely related, 0 = nothing fits.
Reply JSON only: {{"scenes": [{{"id": 1, "about": "max 6 words English", "pics": [3, 1], "score": 8}}]}} with one item per scene."""


def pic(f: Path) -> Path:
    return f.with_suffix(".png") if f.suffix.lower() in VID and f.with_suffix(".png").exists() else f


# ───────── คำบรรยายภาพ (จำไว้ ไม่ต้องดูซ้ำ) ─────────
_CAPS: dict[str, str] = {}
_LOADED = [False]


def _store() -> Path:
    return Path(os.environ.get("JOBS_DIR") or "jobs") / "_assets" / "seen.json"


def _key(f: Path) -> str:
    try:
        return hashlib.sha1(pic(f).read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


def remember(f: Path, text: str) -> None:
    k = _key(f)
    if k and text.strip():
        _CAPS[k] = text.strip()[:200]


def seen(f: Path) -> str:
    if not _LOADED[0]:
        _LOADED[0] = True
        try:
            _CAPS.update({**json.loads(_store().read_text(encoding="utf-8")), **_CAPS})
        except Exception:
            pass
    return _CAPS.get(_key(f), "")


def _save() -> None:
    try:
        _store().parent.mkdir(parents=True, exist_ok=True)
        _store().write_text(json.dumps(dict(list(_CAPS.items())[-3000:]), ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


# ───────── สายตาที่ 1: AI อ่านบท ─────────
def _lines(scenes: list[dict]) -> str:
    return "\n".join(f"{i + 1}. {str(s.get('narration') or s.get('text') or '')[:220]}" for i, s in enumerate(scenes))


def _nums(v) -> list[int]:
    return [int(x) for x in re.findall(r"\d+", json.dumps(v))]


def _read(d: dict, n: int, m: int) -> dict[int, tuple[list[int], float]]:
    out: dict[int, tuple[list[int], float]] = {}
    for x in (d or {}).get("scenes") or []:
        try:
            i = _nums(x.get("id"))[0] - 1
            ks = [k - 1 for k in dict.fromkeys(_nums(x.get("pics") or [])) if 1 <= k <= m][:3]
            sc = float(x.get("score") or 0)
        except (IndexError, TypeError, ValueError, AttributeError):
            continue
        if 0 <= i < n:
            out[i] = (ks, max(0.0, min(10.0, sc)) if ks else 0.0)
    if len(out) < 0.6 * n:
        raise RuntimeError(f"ตอบไม่ครบ {len(out)}/{n} ฉาก")
    return out


def by_gemini(scenes: list[dict], files: list[Path], title: str, cap: float = GEMINI_CAP) -> dict:
    import eyes as EY
    import story as ST
    if not ST.vision_ready():
        raise RuntimeError("ไม่มีคีย์ Gemini")
    if P.gemini_down() and EY.ready():
        raise RuntimeError("Gemini เพิ่งล่มเมื่อกี้ ไม่รอซ้ำ")
    parts = []
    for k, f in enumerate(files, 1):
        img = ST._thumb_part(f)
        if img:
            parts += [{"text": f"Picture {k}:"}, img]
    with P.gemini_deadline(cap):
        d = P._parse_json(P.run_cap(cap + 3, _core, cap, ASK.format(title=title or "-", n=len(files), lines=_lines(scenes)), parts))
    for x in d.get("pictures") or []:
        try:
            remember(files[int(x["id"]) - 1], str(x.get("shows") or ""))
        except (KeyError, IndexError, TypeError, ValueError):
            pass
    return _read(d, len(scenes), len(files))


def _core(cap: float, prompt: str, parts: list) -> str:
    with P.gemini_deadline(cap):  # เพดานเวลาผูกกับเธรด ต้องตั้งใหม่ในเธรดนี้
        return P._ask_gemini_core(prompt, parts)


def _ahead(files: list[Path], title: str, stop) -> None:
    """👀 ระหว่างรอ Gemini เกิน 8 วิ → ให้ตาสำรองดูภาพล่วงหน้า (การ์ดจอว่างอยู่แล้ว) · Gemini ตอบมา = หยุดทันที
    Gemini ล่มจึงไม่ต้องเริ่มนับหนึ่งใหม่ (วัดจริง 10 ภาพ: 107 วิ → ราว 65 วิ)"""
    if stop.wait(8):
        return
    for f in files:
        if stop.is_set():
            return
        captions([f], title, 30)


def captions(files: list[Path], title: str, cap: float, say=lambda m: None) -> list[str]:
    """👀 ตาสำรองดูทีละภาพ (~2.5 วิ/ภาพ บนการ์ดจอบอส) · เคยดูแล้วใช้ของเดิม · หมดเวลา → ภาพที่เหลือว่าง"""
    import eyes as EY
    import story as ST
    t0, out, new = time.time(), [], 0
    for k, f in enumerate(files):
        c = seen(f)
        if not c and time.time() - t0 < cap and EY.ready():
            part = ST._thumb_part(f)
            if part:
                say(f"👀 ตาสำรองในคอมดูภาพ {k + 1}/{len(files)} (Gemini ไม่ว่าง)")
                try:
                    r = EY.ask(SEE.format(title=title or "-"), [{"text": "Picture:"}, part], timeout=max(8, min(40, cap - (time.time() - t0) + 5)))
                    c = str(P._parse_json(r).get("shows") or "")
                    remember(f, c)
                    new += 1
                except Exception as e:
                    print("👀 ดูภาพไม่ได้:", str(e)[:120])
        out.append(c)
    if new:
        _save()
    return out


def _sheet(files: list[Path], per: int = 12) -> list[dict]:
    """แผ่นรวมภาพมีหมายเลขทุกช่อง (ส่งทีละภาพ รุ่นเล็กนับเลขเลื่อน — ทดสอบแล้ว)"""
    import base64
    import io
    from PIL import Image, ImageDraw, ImageFont
    W, H, out = 380, 285, []
    try:
        font = ImageFont.load_default(38)
    except TypeError:
        font = ImageFont.load_default()
    for g in range(0, len(files), per):
        grp = files[g:g + per]
        cols = 3 if len(grp) <= 6 else 4
        sh = Image.new("RGB", (cols * W, -(-len(grp) // cols) * H))
        dr = ImageDraw.Draw(sh)
        for k, f in enumerate(grp):
            x, y = k % cols * W, k // cols * H
            try:
                with Image.open(pic(f)) as im:
                    im = im.convert("RGB")
                    im.thumbnail((W, H))
                    sh.paste(im, (x + (W - im.width) // 2, y + (H - im.height) // 2))
            except Exception:
                pass
            dr.rectangle((x, y, x + 58, y + 46), fill=(255, 230, 0))
            dr.text((x + 6, y + 2), str(g + k + 1), fill="black", font=font)
        buf = io.BytesIO()
        sh.save(buf, "JPEG", quality=82)
        out += [{"text": f"Contact sheet, tiles {g + 1}-{g + len(grp)}:"},
                {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}]
    return out


def by_local(scenes: list[dict], files: list[Path], title: str, cap: float = LOCAL_CAP, say=lambda m: None) -> dict:
    """👀 Gemini ใช้ไม่ได้ → ตาสำรองในคอมดูทีละภาพ แล้วดูแผ่นรวม + อ่านบททั้งเรื่องเลือกให้
    (ทดสอบกับงานบอส 3 เรื่อง 26 ฉาก: ดูภาพ+คำบรรยาย+การ์ดจอ+ลำดับที่อัป ถูก 23)"""
    import eyes as EY
    if not EY.ready():
        raise RuntimeError("ยังไม่มีตาสำรองในคอม")
    t0 = time.time()
    caps = captions(files, title, cap * 0.6, say)
    say("👀 ตาสำรองในคอมเลือกภาพให้ทุกฉาก")
    pics = "\n".join(f"Tile {k + 1}: {c}" for k, c in enumerate(caps) if c) or "(look at the sheet)"
    r = EY.ask(PICK.format(title=title or "-", pics=pics, lines=_lines(scenes)), _sheet(files), timeout=max(25, cap - (time.time() - t0)))
    return _read(P._parse_json(r), len(scenes), len(files))


# ───────── สายตาที่ 2: การ์ดจอ ─────────
def by_gpu(scenes: list[dict], files: list[Path]) -> np.ndarray | None:
    try:
        import smart as SM
        return SM.fit_matrix(scenes, [pic(f) for f in files])
    except Exception as e:
        print("การ์ดจอให้คะแนนภาพไม่ได้:", str(e)[-150:])
        return None


# ───────── รวมผล ─────────
def near_order(n: int, m: int) -> np.ndarray:
    """บอสมักส่งรูปเรียงตามเรื่อง → ภาพที่อยู่ใกล้ตำแหน่งนั้นได้แต้มต่อเล็กน้อย (สูงสุด 1.5 จาก 10)"""
    a = np.arange(n)[:, None] / max(1, n - 1)
    b = np.arange(m)[None, :] / max(1, m - 1)
    return 1.5 * (1 - np.minimum(1, 2.5 * np.abs(a - b)))


def merge(J: dict | None, S: np.ndarray | None, n: int, m: int, ordered: bool = False) -> np.ndarray:
    """คะแนนรวม 0-10 (ฉาก × ภาพ): AI อ่านบท 70% + การ์ดจอ 30% (+ ลำดับที่บอสส่งเล็กน้อย)"""
    if ordered and m > 1:
        return merge(J, S, n, m) + near_order(n, m)
    G = np.clip((S - 0.14) / 0.14, 0, 1) * 10 if S is not None else None
    if J is None:
        return G if G is not None else np.zeros((n, m))
    A = np.zeros((n, m))
    for i, (ks, sc) in J.items():
        for r, k in enumerate(ks):
            A[i, k] = max(0.0, sc - 1.2 * r)
    return A if G is None else 0.7 * A + 0.3 * G


def assign(F: np.ndarray, floor: float = 3.0, reuse: int = 2) -> list[int | None]:
    """เลือกภาพให้ทุกฉากพร้อมกัน: รวมแล้วตรงที่สุด · ภาพเดียวไม่เกิน reuse ฉาก · ฉากติดกันไม่ซ้ำ · ไม่ถึงเกณฑ์ = ไม่ใส่"""
    n, m = F.shape
    pick: list[int | None] = [None] * n

    def gain(i: int, k: int | None) -> float:
        if k is None:
            return floor
        used = [j for j in range(n) if j != i and pick[j] == k]
        if len(used) >= reuse:
            return -99.0
        return float(F[i, k]) - 2.5 * len(used) - (4.0 if any(abs(j - i) == 1 for j in used) else 0.0)
    for i in sorted(range(n), key=lambda q: -float(F[q].max()) if m else 0):  # ฉากที่ชัดที่สุดได้เลือกก่อน
        pick[i] = max([None, *range(m)], key=lambda k: gain(i, k))
    for _ in range(6):
        moved = False
        for i in range(n):
            old = pick[i]
            best = max([None, *range(m)], key=lambda k: gain(i, k) + (0.01 if k == old else 0))
            if best != old:
                pick[i], moved = best, True
        for i in range(n):  # สลับคู่กันถ้ารวมแล้วตรงกว่า
            for j in range(i + 1, n):
                if pick[i] == pick[j]:
                    continue
                a = gain(i, pick[i]) + gain(j, pick[j])
                pick[i], pick[j] = pick[j], pick[i]
                if gain(i, pick[i]) + gain(j, pick[j]) > a + 0.05:
                    moved = True
                else:
                    pick[i], pick[j] = pick[j], pick[i]
        if not moved:
            break
    return pick


def why_unsure(i: int, k: int | None, J: dict | None, S: np.ndarray | None) -> str:
    """เหตุผลที่ควรให้บอสดู · "" = มั่นใจ (AI สองตัวเห็นตรงกัน หรือ AI มั่นใจมาก)"""
    if k is None:
        return "ยังไม่มีภาพที่ตรงกับประโยคนี้"
    gpu_ok = gpu_bad = False
    if S is not None:
        rank = int((S[i] > S[i, k]).sum())
        gpu_ok = S[i, k] >= SURE or (S[i, k] >= WEAK and rank <= max(1, S.shape[1] // 4))
        gpu_bad = S[i, k] < WEAK
    if J is None:
        return "" if gpu_ok and S[i, k] >= SURE else "ยังไม่มี AI อ่านบทยืนยัน" if S is not None else "จัดตามลำดับที่ส่งมา ยังไม่มีใครดูภาพ"
    ks, sc = J.get(i, ([], 0.0))
    sc = sc - 1.2 * ks.index(k) if k in ks else 0.0
    if sc >= 8.5 or (sc >= 6 and (gpu_ok or S is None)):
        return ""
    if sc < 5:
        return "ภาพเกี่ยวกับเรื่องนี้แค่หลวมๆ"
    return "AI สองตัวเห็นไม่ตรงกัน" if gpu_bad or not gpu_ok else ""


def pair(scenes: list[dict], files: list[Path], title: str = "", say=lambda m: None, floor: float = 3.5,
         gemini: bool = True) -> dict:
    """→ {"pick": [ลำดับภาพ|None ต่อฉาก], "rank": [[ลำดับภาพ 4 อันดับ]], "unsure": {ฉาก: เหตุผล}, "score": [0-10], "how": ใครเลือก}"""
    n, m, t0 = len(scenes), len(files), time.time()
    if not n or not m:
        return {"pick": [None] * n, "rank": [[] for _ in range(n)], "unsure": {}, "score": [0.0] * n, "how": "none"}
    say(f"🎯 AI ดูภาพ {m} ใบ เทียบกับบท {n} ฉาก")
    J, how = None, ""
    try:
        if not gemini:
            raise RuntimeError("ทดสอบแบบไม่มี Gemini")
        import threading
        stop = threading.Event()
        th = threading.Thread(target=_ahead, args=(list(files)[:40], title, stop), daemon=True)
        th.start()
        try:
            J, how = by_gemini(scenes, files, title), "gemini"
        finally:
            stop.set()
            th.join(12)  # ภาพที่กำลังดูค้างอยู่ให้จบก่อน (ไม่แย่งการ์ดจอกัน)
    except Exception as e:
        print("🎯 Gemini จับคู่ไม่ได้ → ใช้ตาสำรองในคอม:", str(e)[:140])
        try:
            J, how = by_local(scenes, files, title, say=say), "local"
        except Exception as e2:
            print("👀 ตาสำรองใช้ไม่ได้ → การ์ดจออย่างเดียว:", str(e2)[:140])
    S = by_gpu(scenes, files)
    if J is None and S is None:
        pick = [min(m - 1, i * m // n) for i in range(n)]
        F, how = np.zeros((n, m)), "order"
    else:
        F = merge(J, S, n, m, ordered=True)
        how = how or "gpu"
        pick = assign(F, floor, reuse=max(2, -(-n // m)))
    rank = [[int(k) for k in np.argsort(-F[i], kind="stable")[:4]] for i in range(n)]
    loose = set()
    if how != "order":  # ฉากที่ยังว่าง + รูปของบอสที่ยังไม่ได้ใช้และพอเกี่ยว → ใส่ให้ แต่บอกบอสว่าไม่แน่ใจ (ดีกว่าไปหยิบภาพจากเน็ต)
        free = [k for k in range(m) if k not in pick]
        for i in sorted((i for i in range(n) if pick[i] is None), key=lambda i: -max([float(F[i, k]) for k in free] or [0])):
            k = max(free, key=lambda k: float(F[i, k]), default=None)
            if k is not None and float(F[i, k]) >= 2.5:
                pick[i] = k
                free.remove(k)
                loose.add(i)
    uns = {i: w for i in range(n) if (w := why_unsure(i, pick[i], J, S))}
    uns.update({i: uns.get(i) or "ภาพเกี่ยวกับเรื่องนี้แค่หลวมๆ" for i in loose})
    for i, s in enumerate(scenes):  # เศษประโยคสั้นๆ ("ด้วยนะครับ") ไม่ได้พูดถึงอะไร → ใช้ภาพที่ใกล้เคียงที่สุด ไม่ต้องทักบอส
        if len(str(s.get("narration") or s.get("text") or "").strip()) < 15 and how != "order":
            if pick[i] is None:
                near = {pick[q] for q in (i - 1, i + 1) if 0 <= q < n}
                pick[i] = next((k for k in rank[i] if k not in near), rank[i][0])
            uns.pop(i, None)
    _save()
    print(f"⏱ 🎯 จับคู่ {m} ภาพ {n} ฉาก โดย {how}{' + การ์ดจอ' if S is not None and how != 'gpu' else ''} "
          f"· มั่นใจ {n - len(uns)} · ให้บอสดู {len(uns)} · ไม่ได้ใช้ {m - len({k for k in pick if k is not None})} ภาพ · {time.time() - t0:.0f} วิ")
    return {"pick": pick, "rank": rank, "unsure": uns, "how": how,
            "score": [round(min(10.0, float(F[i, k])), 1) if k is not None else 0.0 for i, k in enumerate(pick)]}


CHECK = """You are the picture editor of a Thai short documentary. Title: {title}
For every scene below you get the Thai sentence and the pictures found for it (A, B).
Choose the picture that honestly shows what the sentence talks about. A different person, character, animal species or place = wrong picture.
"score" 0-10 for the chosen picture: 10 = shows exactly this sentence, 7 = right subject, 4 = loosely related, 0 = unrelated.
{items}
Reply JSON only: {{"scenes": [{{"id": 1, "pick": "A", "score": 8}}]}} with one item per scene."""


def check_photos(scenes: list[dict], scene_dir: Path, title: str = "", cap: float = 45, say=lambda m: None) -> int:
    """👀 Gemini ล่มตอนเลือกภาพจากเน็ต → ตาสำรองในคอมดู 2 ภาพแรกของแต่ละฉาก (การ์ดจอเรียงมาแล้ว) แล้วเลือก/เตือน
    ⏱ เพดาน cap วิ (ฉากที่คะแนนการ์ดจอต่ำสุดได้ตรวจก่อน) · คืนจำนวนฉากที่ตรวจได้"""
    import eyes as EY
    import story as ST
    if not scenes or not EY.ready():
        return 0
    t0 = time.time()
    todo = sorted(scenes, key=lambda s: 0 if s.get("weak_photo") else 1)
    rows = []
    for s in todo:
        left = cap * 0.7 - (time.time() - t0)
        if left < 4:
            break
        names = [o for o in s.get("options") or [] if (scene_dir / ST.poster(o)).is_file()][:2]
        caps = captions([scene_dir / ST.poster(o) for o in names], title, left, say)
        if names and any(caps):
            rows.append((s, names, caps))
    if not rows:
        return 0
    items = "\n".join(f"Scene {i + 1}: {str(s.get('narration') or '')[:200]}\n" + "\n".join(f"  {'AB'[k]}: {c}" for k, c in enumerate(cs) if c)
                      for i, (s, _, cs) in enumerate(rows))
    try:
        d = P._parse_json(EY.ask(CHECK.format(title=title or "-", items=items), None, timeout=max(15, cap - (time.time() - t0))))
    except Exception as e:
        print("👀 ตาสำรองเลือกภาพไม่ได้:", str(e)[:120])
        return 0
    n = 0
    for x in d.get("scenes") or []:
        try:
            i, k, sc = _nums(x.get("id"))[0] - 1, "AB".index(str(x.get("pick") or "A").strip().upper()[:1]), float(x.get("score") or 0)
        except (IndexError, ValueError, TypeError, AttributeError):
            continue
        if not 0 <= i < len(rows):
            continue
        s, names, _ = rows[i]
        k = min(k, len(names) - 1)
        s["options"] = [names[k]] + [o for o in s["options"] if o != names[k]]
        if not s.get("img_locked"):
            s["img"] = names[k]
        s["fit10"], s["weak_photo"] = sc, sc < 4
        if sc < 5:
            s["unsure"] = "ภาพเกี่ยวกับเรื่องนี้แค่หลวมๆ" if sc >= 3 else "ภาพน่าจะไม่ตรงกับประโยคนี้"
        n += 1
    print(f"⏱ 👀 ตาสำรองตรวจภาพจากเน็ต {n}/{len(scenes)} ฉาก · {time.time() - t0:.0f} วิ")
    return n


PICK_LONG = """You are the picture editor of a Thai documentary. Title: {title}
Pictures you have:
{pics}

Full narration in Thai, numbered:
{lines}

For each line listed at the end choose up to 3 pictures that honestly show what that line talks about, best first. Work out who or what the line is about from the lines before it; the main subject of the picture must be that.
Score of the first picture: 10 = shows exactly this line, 7 = right subject, 4 = loosely related, 0 = nothing fits.
Reply JSON only: {{"scenes": [{{"id": 1, "pics": [3, 1], "score": 8}}]}} with one item per line.
Line ids to answer: {ids}"""


def pair_long(texts: list[str], files: list[Path], title: str = "", say=lambda m: None, cap: float = 180) -> dict | None:
    """👀 คลิปยาว ตอน Gemini ล่ม: ตาสำรองดูรูปทุกใบ (≤ 60) แล้วอ่านบททีละ 24 ประโยค + การ์ดจอ + ลำดับที่อัป
    เดิมแบ่งรูปตามลำดับโดยไม่ดูภาพ · ⏱ เพดาน cap วิ · ใช้ไม่ได้ → None (กลับไปเรียงตามลำดับ)"""
    import eyes as EY
    n, m, t0 = len(texts), len(files), time.time()
    if not n or not m or not EY.ready():
        return None
    sc = [{"narration": t} for t in texts]
    caps = captions(files[:60], title, cap * 0.55, say) + [""] * max(0, m - 60)
    if sum(map(bool, caps)) < 0.4 * min(m, 60):
        return None
    pics = "\n".join(f"Picture {k + 1}: {c}" for k, c in enumerate(caps) if c)
    lines = "\n".join(f"{i + 1}. {t[:160]}" for i, t in enumerate(texts))
    J: dict = {}
    for g in range(0, n, 24):
        left = cap - (time.time() - t0)
        if left < 12:
            break
        ids = range(g, min(n, g + 24))
        say(f"👀 ตาสำรองในคอมเลือกภาพ ช็อต {g + 1}-{ids[-1] + 1}/{n} (Gemini ไม่ว่าง)")
        try:
            r = P._parse_json(EY.ask(PICK_LONG.format(title=title or "-", pics=pics, lines=lines, ids=", ".join(str(i + 1) for i in ids)),
                                     None, timeout=max(12, left)))
            for x in r.get("scenes") or []:
                i, ks = _nums(x.get("id"))[0] - 1, [k - 1 for k in dict.fromkeys(_nums(x.get("pics") or [])) if 1 <= k <= m][:3]
                if i in ids:
                    J[i] = (ks, float(x.get("score") or 0) if ks else 0.0)
        except Exception as e:
            print("👀 ตาสำรองพลาดช่วงหนึ่ง:", str(e)[:120])
    if len(J) < 0.4 * n:
        return None
    S = by_gpu(sc, files)
    pick = assign(merge(J, S, n, m, ordered=True), 2.0, reuse=max(2, -(-16 * n // (10 * m))))
    uns = {i for i in range(n) if pick[i] is None or i not in J or J[i][1] < 5}
    print(f"⏱ 👀 คลิปยาว: ตาสำรองจับคู่ {m} ภาพ {n} ช็อต · ไม่แน่ใจ {len(uns)} · {time.time() - t0:.0f} วิ")
    return {"pick": pick, "unsure": uns}
