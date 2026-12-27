"""🖼 ตรวจภาพแบบแตะ (คลิปยาว): ช็อตที่โปรแกรมไม่มั่นใจ + ฉากสำรองจากคลิปต้นทางที่ผ่านการให้คะแนนแล้ว → บอสแตะเลือกจากมือถือ
ตอนจับคู่ภาพเก็บฉากสำรองไว้ใน alts.json + alts/*.jpg (รูปเล็ก) · แตะเลือก = ค่อยตัดคลิปฉากนั้นจากต้นทาง (~1-2 วิ)"""
from __future__ import annotations

import hashlib
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

KEEP, MOST = 12, 24  # ฉากสำรองต่อช็อต · ให้ดูมากสุดกี่ช็อต


def save_alts(d: Path, items: list[dict], S: np.ndarray, first: dict[int, list[int]], fr: list[dict], seg: list[list[tuple[int, float]]], skip=frozenset(), E: np.ndarray | None = None) -> int:
    """items = ช็อต (ตามแถวของ S) · first = ที่ AI เลือกไว้ (มาก่อน) · seg = ฉากที่ใช้จริง → จำนวนรูปสำรองที่เก็บ"""
    from PIL import Image
    out = d / "alts"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    used = {j for g in seg for j, _ in g}
    ul = sorted(used)
    twin = (lambda j: bool(ul) and float((E[ul] @ E[j]).max()) > .90) if E is not None else (lambda j: False)  # คนละฉากแต่หน้าตาเหมือนที่ใช้ไปแล้ว
    data, need = {}, {}
    for i, x in enumerate(items):
        mine = [j for j, _ in seg[i]] if i < len(seg) else []
        got: list[int] = []
        for j in [*(first.get(i) or []), *(int(q) for q in np.argsort(-S[i])[:160])]:
            f = fr[j]
            if j in got or j in mine or j in skip or f.get("clean") is False or not f.get("video") or f.get("own"):
                continue
            if any(f["ep"] == fr[q]["ep"] and abs(f["t"] - fr[q]["t"]) < 2.5 for q in got + mine):
                continue
            got.append(j)
            if len(got) >= KEEP:
                break
        got.sort(key=lambda j: j in used or twin(j))  # ฉากที่ยังไม่ได้ใช้ที่อื่นมาก่อน
        x["ak"], x["pq"] = str(i), round(float(S[i, mine[0]]), 3) if mine else -1.0
        data[str(i)] = []
        for j in got:
            f = fr[j]
            nm = hashlib.sha1(f"{f['video']}|{f['t']:.2f}".encode()).hexdigest()[:14] + ".jpg"
            need[nm] = f
            data[str(i)].append({"f": nm, "s": round(float(S[i, j]), 3), "v": str(Path(f["video"]).resolve()), "t": round(float(f["t"]), 2), "box": [round(float(v), 4) for v in f["box"]] if f.get("box") else None, "sl": round(float(f.get("sl", 99)), 2), "u": j in used or twin(j)})

    def thumb(q) -> None:
        nm, f = q
        try:
            with Image.open(f["img"]) as im:
                im = im.convert("RGB")
                b = f.get("box")
                if b:
                    im = im.crop((int(im.width * b[0]), int(im.height * b[1]), int(im.width * (b[0] + b[2])), int(im.height * (b[1] + b[2]))))
                w, h = im.size
                if w / h > 16 / 9:
                    c = int((w - h * 16 / 9) / 2)
                    im = im.crop((c, 0, w - c, h))
                else:
                    c = int((h - w * 9 / 16) / 2)
                    im = im.crop((0, c, w, h - c))
                im = im.resize((384, 216), Image.LANCZOS)
                if np.asarray(im.convert("L")).std() > 9:  # จอดำ/จอสีเดียว ไม่ต้องให้เลือก
                    im.save(out / nm, quality=80)
        except Exception:
            pass
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(thumb, need.items()))
    (d / "alts.json").write_text(json.dumps(data), encoding="utf-8")
    return len(need)


def fill(d: Path, shots: list[dict]) -> int:
    """ช็อตที่หาทั้งคลิปและรูปไม่ได้ (เดิมภาพก่อนหน้าค้างต่อ = เห็นภาพเดิมซ้ำ) → ฉากสำรองที่ใกล้เคียงสุด ให้บอสตรวจในหน้าเลือกภาพ"""
    A, n, took = _alts(d), 0, set()
    pq = sorted(float(x["pq"]) for x in shots if x.get("own") and float(x.get("pq") or -1) > 0)
    if not A or len(pq) < 8:
        return 0
    lim = pq[len(pq) // 4]
    for i, x in enumerate(shots):
        if x.get("head") or x.get("live") or x.get("pin") or not (x.get("text") or "").strip() or any(x.get(k) for k in ("own", "auto", "hold")) or (x.get("gfx") or {}).get("kind") or float(x["end"]) - float(x["start"]) < 1.2:
            continue
        a = next((a for a in A.get(str(x.get("ak")), []) if not a["u"] and a["f"] not in took and float(a.get("s") or 0) >= lim and (d / "alts" / a["f"]).is_file()), None)
        if a:
            try:
                x["own"], x["doubt"] = take(d, shots, i, a["f"]), True
                took.add(a["f"])
                n += 1
            except Exception as e:
                print("🖼 เติมฉากสำรองไม่ได้:", str(e)[:80])
    return n


def _alts(d: Path) -> dict:
    try:
        return json.loads((d / "alts.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def span(shots: list[dict], i: int) -> float:
    """ช็อตนี้ขึ้นจอนานเท่าไร (ถึงต้นช็อตถัดไป)"""
    for x in shots[i + 1:]:
        if x.get("head") or not (x.get("live") or x.get("own") or x.get("auto") or x.get("hold")):  # ช็อตถัดไปไม่มีภาพ = ใช้ภาพนี้ต่อ
            continue
        return max(1.0, float(x["start"]) - float(shots[i]["start"]))
    return max(1.0, float(shots[i]["end"]) - float(shots[i]["start"]) + .5)


def unsure(d: Path, shots: list[dict], chk: dict | None) -> list[dict]:
    """ช็อตที่ควรให้บอสดู เรียงตามเวลา → [{i, text, a, b, cur, why, alts:[{f|n, u}]}]"""
    A, own = _alts(d), d / "own"
    flag = {int(x["i"]): x for x in (chk or {}).get("items") or []}
    out = []
    bad = sorted((i for i, x in enumerate(shots) if x.get("doubt") and not x.get("pin") and not x.get("live") and (x.get("own") or x.get("auto"))), key=lambda i: shots[i].get("pq", 0))
    bad = set(bad[:MOST])  # มีเยอะ → เอาเฉพาะที่คะแนนต่ำสุด ไม่ให้บอสต้องไล่ดูทั้งคลิป
    for i, x in enumerate(shots):
        if x.get("head") or x.get("live") or not (x.get("text") or "").strip() or x.get("pin") or (x.get("gfx") or {}).get("kind"):
            continue
        cur = x.get("hold") or x.get("own") or x.get("auto") or ""
        why = "ไม่มั่นใจว่าภาพตรงกับประโยค" if i in bad else "ใช้ภาพของช็อตก่อนหน้าค้างไว้" if not cur else (flag.get(i) or {}).get("why") or ""
        if not (i in bad or not cur or i in flag):
            continue
        al = [{"f": a["f"], "u": a["u"]} for a in A.get(str(x.get("ak")), []) if (d / "alts" / a["f"]).is_file() and Path(a["v"]).is_file()]
        for n in [*((flag.get(i) or {}).get("alts") or []), *(x.get("auto_alts") or [])]:
            if (own / n).is_file() and n != cur and not any(a.get("n") == n for a in al):
                al.append({"n": n, "u": False})
        k = i
        while not cur and k > 0:
            k -= 1
            cur = "" if shots[k].get("head") else shots[k].get("hold") or shots[k].get("own") or shots[k].get("auto") or ""
        out.append({"i": i, "text": x["text"], "a": float(x["start"]), "b": float(x["end"]), "cur": cur, "why": why, "alts": al})
    return out


def take(d: Path, shots: list[dict], i: int, f: str) -> str:
    """ตัดฉากสำรอง f มาเป็นคลิปของช็อต i → ชื่อไฟล์ใน own/"""
    import eppick as EP
    a = next((a for a in _alts(d).get(str(shots[i].get("ak")), []) if a["f"] == f), None)
    if not a or not Path(a["v"]).is_file():
        raise ValueError("ฉากนี้ไม่อยู่ในเครื่องแล้ว ลองภาพอื่น")
    nm = f"foot_{i:03}_{Path(f).stem[:6]}.mp4"
    if not (d / "own" / nm).is_file():
        EP.cut([(0, span(shots, i))], [{"video": Path(a["v"]), "t": a["t"], "box": a["box"], "sl": a.get("sl", 99)}], d / "own" / nm)
    return nm


def take_at(d: Path, shots: list[dict], i: int, v: Path, t: float, box=None, sl: float = 0) -> str:
    """ตัดฉากจากคลิปต้นทางที่โหลดไว้ ณ วินาที t มาเป็นภาพของช็อต i (Claude เลือกฉากเองจากคลิปทั้งเรื่อง) · sl = ฉากยาวกี่วิ (หมดแล้วค้างเฟรมสุดท้าย)"""
    import eppick as EP
    nm = f"foot_{i:03}_{hashlib.sha1(f'{v.name}|{t:.2f}|{box}|{sl}h'.encode()).hexdigest()[:6]}.mp4"
    if not (d / "own" / nm).is_file():
        EP.cut([(0, span(shots, i))], [{"video": v, "t": t, "box": box, "sl": sl or 99, "hold": sl}], d / "own" / nm)
    return nm
