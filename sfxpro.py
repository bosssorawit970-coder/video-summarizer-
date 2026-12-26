"""🎬 เสียงเอฟเฟกต์คลิปยาว (ธ.ค. 2026) — แทนเสียงฟิ้ว/ป๊อป/ติ๊งสังเคราะห์ที่บอสบอกว่า "ดูกาก"
ลมพัดนุ่ม ๆ ตอนเปลี่ยนช่วง · ตุบลึกตอนเปิดบท · ใช้น้อยจุด ห่างกันอย่างน้อย GAP วิ เบากว่าเสียงพากย์
ไม่แตะ: คลิปสั้น · เสียงที่บอสเลือกเอง · "ไม่มีเอฟเฟกต์" ยังเงียบเหมือนเดิม · ไม่เพิ่มเวลาทำคลิป"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent / "static" / "sfxpro"
SINCE = 1798269600   # งานที่สร้างก่อนหน้านี้ใช้เสียงเดิม
GAP = 14.0           # เสียงเปลี่ยนฉากห่างกันอย่างน้อยกี่วินาที
KIND = {"whoosh": "whoosh", "hit": "boom", "boom": "boom", "riser": "riser", "rise": "riser", "chapter": "chapter",
        "pop": "tick", "ding": "tick", "beep": "tick", "tick": "tick", "shutter": "tick"}
VOL = {"whoosh": 0.55, "boom": 0.6, "riser": 0.45, "chapter": 0.8, "tick": 0.5}  # ไฟล์ปรับไว้ราว -20 LUFS (พากย์ -14)
RANK = {"boom": 0, "hit": 0, "whoosh": 1, "ding": 2}  # ฉากเดียวมีหลายเสียง → เก็บเสียงสำคัญสุดเสียงเดียว


def pick(name: str, seed: int = 0) -> tuple[Path, float] | None:
    """ชื่อเสียงในโปรแกรม → (ไฟล์, ความดัง) · ไม่มี = None"""
    k = KIND.get(name)
    fs = sorted(ROOT.glob(f"{k}-*.m4a")) if k else []
    return (fs[seed % len(fs)], VOL[k]) if fs else None


def one(cues: list) -> list:
    """เสียงของฉากเดียว → เหลือเสียงเดียว (เดิมฟิ้ว+ป๊อป+ป๊อป+ติ๊งในฉากเดียว)"""
    c = [x for x in cues if x[1] in KIND]
    return [min(c, key=lambda x: (RANK.get(x[1], 3), x[0]))] if c else []


def plan(start: list[float], want: list[int], heads: list[float]) -> set[int]:
    """ฉากไหนมีเสียงได้: ไม่ใช่ฉากแรก · ห่างเสียงก่อนหน้า ≥ GAP · ไม่ชนเสียงเปิดบท (want = ความสำคัญ 0 = ไม่ต้องมี)"""
    keep: list[int] = []
    for i in sorted((i for i, v in enumerate(want) if v and i), key=lambda i: (-want[i], i)):
        if all(abs(start[i] - start[k]) >= GAP for k in keep) and all(abs(start[i] - h) >= 6 for h in heads):
            keep.append(i)
    return set(keep)
