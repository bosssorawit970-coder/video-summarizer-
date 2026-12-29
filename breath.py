"""🌬 ลบเสียงสูดหายใจในเสียงพากย์ Paxa (เสียง AI เลียนแบบคนพูด พอเจอช่องว่างในบทจะหายใจเข้า)
ทำจากไฟล์เสียงที่มีอยู่แล้ว ไม่พากย์ใหม่ ไม่เสียเครดิต · แทนด้วยความเงียบจริงและย่อช่องให้พอดีจังหวะพูด
ผิดปกติข้อไหน = คืนเสียงเดิม ไม่ให้เสียงพากย์พังเพราะตัวนี้"""
import subprocess
import time
from pathlib import Path

import numpy as np

SR, HOP, WIN, FS = 16000, 160, 400, 44100
GATE = lambda jid: False  # app.py ใส่ให้: งานนี้เปิดใช้ไหม (ตั้งค่า + งานใหม่)


def on(jid: str, voice: str) -> bool:
    try:
        return str(voice).startswith("paxa:") and bool(GATE(jid))
    except Exception:
        return False


def _read(p: Path, sr: int) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                       capture_output=True, timeout=120, check=True)
    return np.frombuffer(r.stdout, np.float32).copy()


def _feats(x: np.ndarray):
    """ทุก 10 มิลลิวิ: ความดัง (dB) · ความเป็นเสียงก้องแบบคนพูด 0-1 · ความถี่เด่น (Hz)"""
    n = max(0, (len(x) - WIN) // HOP)
    e, per, cen = np.zeros(n, np.float32), np.zeros(n, np.float32), np.zeros(n, np.float32)
    han, f = np.hanning(WIN).astype(np.float32), np.fft.rfftfreq(WIN, 1 / SR)
    v = np.lib.stride_tricks.sliding_window_view(x, WIN)[::HOP][:n]
    for a in range(0, n, 4096):  # ทีละก้อน เสียงยาวเป็นชั่วโมงก็ไม่กินแรม
        s = v[a:a + 4096]
        e[a:a + 4096] = 10 * np.log10((s ** 2).mean(1) + 1e-12)
        ac = np.fft.irfft(np.abs(np.fft.rfft(s, 1024, axis=1)) ** 2, axis=1)
        per[a:a + 4096] = ac[:, 40:230].max(1) / (ac[:, 0] + 1e-9)
        S = np.abs(np.fft.rfft(s * han, axis=1)) ** 2 + 1e-12
        cen[a:a + 4096] = (S * f).sum(1) / S.sum(1)
    return e, per, cen


def _lead(e, per, ref: float) -> int:
    """หอบ/หายใจก่อนคำแรก → เฟรมที่คำแรกเริ่ม (0 = ไม่มี) · หายใจช่วงนี้ดังได้เกือบเท่าเสียงพูด แต่ไม่มีเสียงก้องของคนพูด"""
    v = np.convolve((per >= 0.45) & (e > ref - 12), np.ones(5), "valid") >= 4  # คำแรก = ก้องติดกัน ~50 มิลลิวิ
    if not v.any():
        return 0
    k = j = int(np.argmax(v))
    # เก็บหัวพยัญชนะ (ส ช ฟ ค พ ท) ที่ติดกับคำแรกไว้ ถอยไม่เกิน 0.12 วิ หยุดเมื่อเจอช่องเงียบ
    while k > 0 and j - k < 12 and e[k - 1] > ref - 28:
        k -= 1
    # หัวไฟล์สั้นกว่า 0.2 วิ = ปกติ · มีเสียงดังเท่าคำพูดอยู่ข้างหน้า = อาจเป็นคำสั้น ไม่ตัด
    return k if 20 <= k < 300 and float(e[:k].max()) < ref - 10 else 0


def _find(x: np.ndarray) -> list[tuple[float, float, bool]]:
    """ช่วงหายใจ/เงียบระหว่างคำ [(เริ่ม, จบ, อยู่ขอบไฟล์)] — เบากว่าเสียงพูดชัดเจนและไม่มีเสียงก้องของคนพูด"""
    e, per, cen = _feats(x)
    n = len(e)
    if n < 50:
        return []
    ref = float(np.percentile(e, 90))
    q = np.concatenate([[False], e < ref - 18, [False]])
    d = np.flatnonzero(q[1:] != q[:-1])
    out = []
    for i, j in zip(d[::2], d[1::2]):
        if j - i < 20 or float(np.median(per[i:j])) >= 0.45:  # สั้นกว่า 0.2 วิ = จังหวะพูดปกติ ไม่ใช่หายใจ
            continue
        k = j  # คำถัดไปขึ้นต้นด้วยเสียงซ่า (ส ซ ช ฟ) → เก็บหัวคำไว้ให้ครบ
        while j < n and k > i and j - k < 15 and e[k - 1] > ref - 32 and cen[k - 1] > 3500:
            k -= 1
        a = 0.0 if i == 0 else i * 0.01 + 0.05
        b = len(x) / SR if j >= n else k * 0.01 - 0.035
        if b - a >= 0.07:
            out.append((a, b, i == 0 or j >= n))
    k = _lead(e, per, ref)
    if k:  # รวมทุกช่วงก่อนคำแรกเป็นช่วงเดียว (หอบ 2 เฮือกติดกันก็ตัดหมด)
        b = k * 0.01
        out = [(0.0, b, True)] + [g for g in out if g[0] >= b]
    return out


def clean(src: Path, out: Path, keep: float = 0.26) -> Path:
    """→ ไฟล์ที่ไม่มีเสียงหายใจ (ช่องระหว่างคำเหลือไม่เกิน keep วิ) · ไม่มีอะไรต้องแก้/ผิดปกติ → คืนไฟล์เดิม"""
    try:
        src, out = Path(src), Path(out)
        gaps = _find(_read(src, SR))
        if not gaps:
            return src
        y = _read(src, FS)
        fd = int(0.02 * FS)
        ramp = np.linspace(0, 1, fd, dtype=np.float32)
        parts, pos = [], 0
        for a, b, edge in gaps:
            A, B = int(a * FS), min(int(b * FS), len(y))
            g = int(min(b - a, 0.06 if edge else keep) * FS)
            if A > pos:  # หางคำก่อนหน้า ค่อยๆ เบาลง
                s = y[pos:min(A + fd, len(y))].copy()
                m = min(fd, len(s))
                s[-m:] *= ramp[::-1][-m:]
                parts.append(s)
                g -= fd
            if B < len(y):
                y[B - fd:B] *= ramp
                g -= fd
                pos = B - fd
            else:
                pos = len(y)
            parts.append(np.zeros(max(0, g), np.float32))
        parts.append(y[pos:])
        z = np.concatenate(parts)
        if len(z) < len(y) * 0.6:  # หายเยอะผิดปกติ
            return src
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(FS), "-ac", "1", "-i", "-", "-c:a", "pcm_s16le", str(out)],
                       input=z.astype(np.float32).tobytes(), check=True, timeout=120)
        return out
    except Exception as e:
        print("🌬 ลบเสียงหายใจไม่ได้ (ใช้เสียงเดิม):", str(e)[-150:])
        return Path(src)


def clean_all(files: list, keep: float = 0.26, cap: float = 20, skip=()) -> list:
    """ทุกท่อนของคลิป · เกินเพดานเวลา → ท่อนที่เหลือใช้เสียงเดิม"""
    t0, out, n = time.time(), list(files), 0
    for i, f in enumerate(files):
        if not f or i in skip or not Path(f).exists():
            continue
        if time.time() - t0 > cap:
            print("🌬 ลบเสียงหายใจครบเพดานเวลา — ท่อนที่เหลือใช้เสียงเดิม")
            break
        f = Path(f)
        out[i] = clean(f, f.with_name(f.stem + "_nb.wav"), keep)
        n += out[i] != f
    if n:
        print(f"⏱ 🌬 ลบเสียงหายใจ {n} ท่อน {time.time() - t0:.1f} วิ")
    return out
