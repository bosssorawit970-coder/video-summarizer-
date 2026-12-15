"""🥁 หาจังหวะเพลง (บีต) ด้วย numpy ล้วน — ใช้เลื่อนจุดตัดฉากให้ลงบีต
ไม่ต้องติดตั้งอะไรเพิ่ม · เพลงที่จังหวะไม่ชัด (เพลงบรรยากาศ) → คืน [] (ไม่บังคับตัดตามบีต)"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

import numpy as np

SR, HOP, NFFT = 11025, 256, 1024
_CACHE: dict = {}


def _decode(music: Path, secs: float) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-t", f"{secs:.0f}", "-i", str(music), "-ac", "1", "-ar", str(SR),
                          "-f", "f32le", "-"], capture_output=True, timeout=60).stdout
    return np.frombuffer(raw, np.float32)


def onset_env(x: np.ndarray) -> np.ndarray:
    """ความแรงของจังหวะทุก ~23 มิลลิวินาที (spectral flux)"""
    n = 1 + max(0, (len(x) - NFFT) // HOP)
    if n < 8:
        return np.zeros(0, np.float32)
    idx = np.arange(NFFT)[None, :] + HOP * np.arange(n)[:, None]
    fr = x[idx] * np.hanning(NFFT)[None, :].astype(np.float32)
    mag = np.log1p(30 * np.abs(np.fft.rfft(fr, axis=1)))
    flux = np.maximum(0, np.diff(mag, axis=0)).sum(1)
    flux = np.concatenate([[0.0], flux])
    flux -= np.convolve(flux, np.ones(16) / 16, "same")  # ตัดพื้นหลังช้าๆ ออก
    flux = np.maximum(flux, 0)
    return (flux / (flux.max() + 1e-9)).astype(np.float32)


def detect(music: Path, secs: float = 600.0) -> tuple[list[float], float]:
    """คืน (เวลาบีตเป็นวินาที, ความมั่นใจ 0..1) · ความมั่นใจต่ำ (< 0.15) = เพลงจังหวะไม่ชัด"""
    key = (str(music), Path(music).stat().st_mtime if Path(music).exists() else 0)
    if key in _CACHE:
        return _CACHE[key]
    t0 = time.time()
    try:
        env = onset_env(_decode(Path(music), secs))
    except Exception as e:
        print("หาจังหวะเพลงไม่ได้:", str(e)[-120:])
        return [], 0.0
    if len(env) < 200:
        return [], 0.0
    fps = SR / HOP
    lo, hi = int(fps * 60 / 180), int(fps * 60 / 70)  # 70–180 BPM
    e = env - env.mean()
    ac = np.correlate(e, e, "full")[len(e) - 1:len(e) - 1 + hi + 2]
    ac = ac / (ac[0] + 1e-9)
    lags = np.arange(lo, hi + 1)
    bpm = 60 * fps / lags
    w = np.exp(-0.5 * (np.log2(bpm / 120) / 0.9) ** 2)  # ชอบช่วง 90–150 BPM
    k = int(np.argmax(ac[lags] * w))
    per = float(lags[k])
    conf = float(max(0.0, ac[lags[k]]))
    # จูนคาบให้ละเอียดกว่า 1 เฟรม (พาราโบลา)
    if 0 < k < len(lags) - 1:
        a, b, c = ac[lags[k] - 1], ac[lags[k]], ac[lags[k] + 1]
        den = a - 2 * b + c
        if abs(den) > 1e-9:
            per += 0.5 * (a - c) / den
    # เฟส: ตำแหน่งเริ่มที่ผลรวมความแรงตรงบีตสูงสุด
    offs = np.arange(int(per))
    sums = [env[np.round(o + per * np.arange(int((len(env) - o) / per))).astype(int)].sum() for o in offs]
    off = float(offs[int(np.argmax(sums))])
    beats = []
    t = off
    while t < len(env) - 1:
        j = int(round(t))
        a, b = max(0, j - 2), min(len(env), j + 3)
        jj = a + int(np.argmax(env[a:b]))  # ขยับเข้าหาจุดตีจริง ±2 เฟรม
        beats.append(jj / fps)
        t += per
    res = (beats if conf >= 0.15 else []), conf
    print(f"⏱ 🥁 หาจังหวะเพลง {60 * fps / per:.0f} BPM (มั่นใจ {conf:.2f}) ใน {time.time() - t0:.1f} วิ")
    _CACHE[key] = res
    return res


def for_video(music: Path, dur: float) -> list[float]:
    """บีตตลอดความยาวคลิป — เพลงสั้นกว่าคลิปจะถูกต่อวนแบบจางซ้อน (pipeline._music_bed) → เลื่อนบีตตามรอบที่วน"""
    beats, _ = detect(music)
    if not beats:
        return []
    try:
        import pipeline as P
        L = float(P.probe(music)["duration"])
    except Exception:
        return [b for b in beats if b <= dur]
    if L >= dur + 0.5:
        return [b for b in beats if b <= dur]
    X = max(0.8, min(4.0, L * 0.2))
    step = max(0.5, L - X)
    out, m = [], 0
    while m * step < dur + 1 and m < 80:
        out += [b + m * step for b in beats if b < step and b + m * step <= dur]
        m += 1
    return out
