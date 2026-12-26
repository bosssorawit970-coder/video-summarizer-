"""🖼 ตรวจภาพ/วิดีโอทุกช็อตก่อนตัดคลิปยาว: ไม่ตรงบท · ใช้ซ้ำเกิน · ค้างนาน · ฟุตเทจมีซับฝัง
เปลี่ยนให้เองเมื่อมีตัวที่ตรงกว่าชัดเจน (ในคลังของงาน → หาใหม่จากเน็ต) · ที่ไม่แน่ใจส่งให้บอสเลือก
ไม่แตะภาพที่บอสเลือกเองกับมือ (pin) · การ์ดจอไม่พร้อม = ตรวจได้แค่ซ้ำ/ค้าง/ซับฝัง"""
from __future__ import annotations

import json
import math
import re
import shutil
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

VID = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
WEAK, GAIN, HOLD = 0.195, 0.02, 10.0  # คะแนนต่ำกว่านี้ = อาจไม่ตรง (เกณฑ์เดียวกับ story.MATCH_WEAK) · ต้องดีกว่าเดิมเท่านี้ถึงเปลี่ยน · ค้างนาน (วิ)


def is_vid(n: str) -> bool:
    return Path(n or "").suffix.lower() in VID


def pic(own: Path, n: str) -> Path:
    f = own / n
    return f.with_suffix(".png") if is_vid(n) else f


def cur(x: dict) -> str:
    return x.get("hold") or x.get("own") or x.get("auto") or ""


def is_mine(x: dict) -> bool:
    """ภาพที่บอสใส่เอง (ไม่ใช่ฟุตเทจ/ภาพที่โปรแกรมหา) → แจ้งได้ แต่ห้ามเปลี่ยนให้เอง"""
    return not x.get("hold") and bool(x.get("own")) and not str(x["own"]).startswith(("foot_", "auto_"))


def subs_in(own: Path, names: list[str], cap: float = 40) -> set[str]:
    """ฟุตเทจที่มีซับฝัง (จำผลไว้ ไม่ตรวจไฟล์เดิมซ้ำ) · ตรวจพร้อมกัน 4 ไฟล์"""
    import footage as FT
    import pipeline as P
    cf = own / "_subs.json"
    try:
        mem = json.loads(cf.read_text(encoding="utf-8"))
    except Exception:
        mem = {}
    key = {n: f"{n}:{(own / n).stat().st_size}" for n in names if (own / n).is_file()}

    def one(n):
        try:
            return key[n], bool(FT.caption_band(own / n, float(P.probe(own / n)["duration"]), 0.4))
        except Exception:
            return key[n], None
    todo = [n for n in key if key[n] not in mem]
    if todo:
        ex = ThreadPoolExecutor(4)
        futs = [ex.submit(one, n) for n in todo]
        wait(futs, timeout=cap)
        ex.shutdown(wait=False, cancel_futures=True)
        for f in futs:
            if f.done() and not f.exception() and f.result()[1] is not None:
                mem[f.result()[0]] = f.result()[1]
        try:
            cf.write_text(json.dumps(mem, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    return {n for n in key if mem.get(key[n])}


def subs_ok(own: Path, names: list[str]) -> None:
    """ฉากที่ Gemini ดูแล้วว่าไม่มีซับ/โลโก้ → จำไว้ ไม่เตือนบอสซ้ำ (ตัวตรวจด้วยลายเส้นเตือนผิดบ่อยกับฉากป่า/ลายเยอะ)"""
    cf = own / "_subs.json"
    try:
        mem = json.loads(cf.read_text(encoding="utf-8"))
    except Exception:
        mem = {}
    mem.update({f"{n}:{(own / n).stat().st_size}": False for n in names if (own / n).is_file()})
    try:
        cf.write_text(json.dumps(mem, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


CTA = re.compile(r"(ฝาก(?:กด)?ติดตาม|กดติดตาม|อย่าลืม(?:กด)?ติดตาม|กดไลก์|กดกระดิ่ง)")


def _nearest(shots: list[dict], own: Path, idx: list[int], pool: list[str]) -> dict[int, list[str]]:
    """ภาพในคลังที่ใกล้ประโยคที่สุด (การ์ดจอ) → {ช็อต: [ชื่อไฟล์]} · ไม่พร้อม/ช้า = ว่าง"""
    try:
        import pipeline as P
        import smart as SM
        if not (pool and SM.ready()):
            return {}
        S = P.run_cap(15, SM.fit_matrix, [{"image": shots[i].get("search"), "narration": shots[i].get("text")} for i in idx],
                      [pic(own, n) for n in pool])
        return {i: [pool[int(c)] for c in (-S[k]).argsort()[:4]] for k, i in enumerate(idx)}
    except Exception as e:
        print("🖼 หาภาพใกล้เคียงไม่ได้:", str(e)[-120:])
        return {}


def check(shots: list[dict], own: Path, *, fetch=None, progress=lambda p, m: None, cap: float = 110, emb=None, trust: bool = False) -> dict:
    """คืน {"swap": {i: ชื่อใหม่}, "items": [...ให้บอสดู...], "changed": [...], "scored": bool}
    trust = Gemini จับคู่ทั้งเรื่องแล้ว → ไม่ให้คะแนนด้วยการ์ดจอ (ไม่รู้จักชื่อตัวละคร) และไม่สลับภาพเอง แจ้งอย่างเดียว
    fetch(i, shot) → ชื่อไฟล์ใหม่ใน own (หาจากเน็ต) หรือ "" """
    t0 = time.time()
    body = [i for i, x in enumerate(shots) if not x.get("head") and (x.get("text") or "").strip()]
    img, last = {}, ""
    for i in body:  # ภาพที่ขึ้นจริง: ไม่ใส่ = ใช้ภาพก่อนหน้าต่อ
        last = cur(shots[i]) or last
        img[i] = last
    lead = [i for i in body if cur(shots[i])]  # ช็อตที่ "เริ่ม" ภาพใหม่
    doubt = {i for i in body if trust and shots[i].get("doubt") and not shots[i].get("pin")}
    pool = [f.name for f in sorted(own.iterdir()) if f.is_file() and not f.name.startswith("_")
            and f.suffix.lower() in VID + (".jpg", ".jpeg", ".png", ".webp")
            and not (f.suffix.lower() == ".png" and any(f.with_suffix(v).exists() for v in VID))] if own.is_dir() else []
    pool = [n for n in pool if pic(own, n).is_file()]
    progress(10, "ตรวจซับฝังในฟุตเทจ")
    bad_sub = subs_in(own, [n for n in pool if is_vid(n)], cap=min(40, cap * 0.4))
    S, row, col = None, {}, {n: k for k, n in enumerate(pool)}
    q = {i: (shots[i].get("search") or "").strip() for i in lead}
    qi = [i for i in lead if q[i] or (shots[i].get("text") or "").strip()]
    if qi and pool and not trust:
        try:
            import smart as SM
            if emb or SM.ready():
                progress(35, f"การ์ดจอเทียบภาพกับบท {len(qi)} ช็อต")
                te, ie = emb or (SM.text_emb, SM.image_emb)
                S = te([q[i] for i in qi]) @ ie([pic(own, n) for n in pool]).T if emb else \
                    SM.fit_matrix([{"image": q[i], "narration": shots[i].get("text")} for i in qi], [pic(own, n) for n in pool])
                row = {i: k for k, i in enumerate(qi)}
        except Exception as e:
            print("🖼 ให้คะแนนภาพไม่ได้:", str(e)[-150:])
    score = lambda i, n: float(S[row[i], col[n]]) if S is not None and i in row and n in col else None
    uses = Counter(cur(shots[i]) for i in lead)
    lim = max(3, math.ceil(1.6 * len(lead) / max(1, len(pool))))
    seen: Counter = Counter()
    span = {}
    for i in lead:  # ภาพเดิมอยู่บนจอติดกันกี่วิ
        j, e = body.index(i), float(shots[i].get("end") or 0)
        for k in body[j + 1:]:
            if img[k] != img[i]:
                break
            e = float(shots[k].get("end") or e)
        span[i] = e - float(shots[i].get("start") or 0)
    flags = {}
    for n_, i in enumerate(lead):
        c = cur(shots[i])
        seen[c] += 1
        s = score(i, c)
        prev = cur(shots[lead[n_ - 1]]) if n_ else ""
        why = "วิดีโอมีซับฝัง" if c in bad_sub else "ไม่พบไฟล์ภาพ" if c not in col else \
            "ภาพอาจไม่ตรงกับที่พูด" if s is not None and s < WEAK else \
            f"ใช้ภาพนี้ไปแล้ว {seen[c] - 1} ช็อต" if seen[c] > lim and c != prev and not trust else \
            f"ภาพค้าง {span[i]:.0f} วิ" if span[i] > HOLD and c != prev else ""
        if i in doubt and not why:
            why = "Gemini ไม่มั่นใจว่าภาพตรงกับประโยคนี้"
        if shots[i].get("srs") and why.startswith("ภาพอาจ"):  # 🎌 จับคู่จากชื่อเรื่อง/ตัวละครแล้ว
            why = ""
        if why and not shots[i].get("pin"):
            flags[i] = why
    swap, changed, items, fetched = {}, [], [], 0
    near = lambda i: {swap.get(k, cur(shots[k])) for k in lead if k != i and abs(lead.index(k) - lead.index(i)) <= 1}

    def alts(i, k=3):
        s0 = score(i, cur(shots[i]))
        c = [n for n in pool if n != cur(shots[i]) and n not in bad_sub and n not in near(i) and uses[n] < lim]
        if S is not None and i in row:
            c = sorted(c, key=lambda n: -(score(i, n) or 0) + 0.01 * uses[n])
        else:
            mine = [a for a in shots[i].get("auto_alts") or [] if a in c]
            c = mine + sorted((n for n in c if n not in mine), key=lambda n: uses[n])
        return c[:k], s0
    for n_, (i, why) in enumerate(flags.items()):
        old = cur(shots[i])
        c, s0 = alts(i)
        best = c[0] if c else ""
        sb = score(i, best) if best else None
        hard = why.startswith(("วิดีโอมีซับ", "ไม่พบ"))
        new = best if sb is not None and not is_mine(shots[i]) and sb >= WEAK and (hard or not why.startswith("ภาพอาจ") or sb >= (s0 or 0) + GAIN) else ""
        if not new and fetch and S is not None and not is_mine(shots[i]) and time.time() - t0 < cap and fetched < 25 and q.get(i):
            progress(45 + 50 * n_ / max(1, len(flags)), f"หาภาพที่ตรงกว่า ช็อต {body.index(i) + 1}")
            fetched += 1
            try:
                got = fetch(i, shots[i]) or ""
            except Exception as e:
                got = ""
                print("🖼 หาภาพใหม่ไม่ได้:", str(e)[:120])
            if got and got not in uses:
                new = got
        if new:
            swap[i] = new
            uses[old] -= 1
            uses[new] += 1
            changed.append({"i": i, "from": old, "to": new, "why": why})
        else:
            items.append({"i": i, "img": old, "why": why, "alts": c})
    left = [i for i in sorted(doubt - set(lead)) if not CTA.search(shots[i].get("text") or "")]  # "ฝากติดตาม…" ใช้ภาพไหนก็ได้ ไม่ต้องถาม
    near3 = _nearest(shots, own, left, [n for n in pool if n not in bad_sub]) if left and trust else {}
    for i in left:  # ไม่มีภาพที่ตรงเลย (ใช้ภาพก่อนหน้าต่อ) → เสนอภาพที่ใกล้ที่สุดในคลังให้แตะเลือก
        items.append({"i": i, "img": img.get(i, ""), "why": "ไม่มีภาพที่ตรงประโยคนี้ — ใช้ภาพก่อนหน้าต่ออยู่",
                      "alts": [n for n in near3.get(i, []) if n != img.get(i, "")][:3]})
    items.sort(key=lambda x: x["i"])
    print(f"⏱ 🖼 ตรวจภาพ {len(lead)} ภาพ · เปลี่ยนเอง {len(changed)} · ให้บอสดู {len(items)} · {time.time() - t0:.1f} วิ")
    return {"swap": swap, "items": items[:60], "changed": changed, "scored": S is not None, "trust": bool(trust), "total": len(body),
            "videos": len({i for i in lead if is_vid(cur(shots[i]))})}
