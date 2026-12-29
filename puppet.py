"""🐷 มาสคอตขยับได้จากรูปจริง (หุ่นเชิดเป็นชั้นภาพ): พูดตามเสียงพากย์ กะพริบตา หันหน้า ชูนิ้วโป้ง กระโดด — ท่าเลือกเองตามอารมณ์/บทของฉาก
ชุดหุ่น = โฟลเดอร์ใน jobs/_assets/mascot ที่มี puppet.json + ชั้นภาพ (อัปเป็น .zip ที่ปุ่ม + เพิ่มมาสคอต) · ไฟล์หุ่นเป็นของบอส ไม่อยู่ในรีโป
ใช้ซีพียูล้วน ~0.1 วิ/เฟรม/แกน · เพดานเวลา CAP วิ (คลิปยาว/เครื่องช้า → ลดเฟรมต่อวินาทีของตัวมาสคอต ไม่ลดของคลิป)"""
from __future__ import annotations

import json
import math
import os
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

CAP = 240.0
N = 2048  # พิกัดรูปต้นฉบับ
NEED = ("BACK", "HEAD", "FRONT", "STR0", "STR1", "ARM", "HAND", "RA", "LA", "TA", "TH", "NOEYE")
FIG = (0.100, 0.0696, 0.900, 0.913)  # กรอบตัวมาสคอตในผืนภาพ (ซ้าย บน ขวา ล่าง) ท่าปล่อยแขน
SAD = re.compile(r"ตาย|เสียชีวิต|ศพ|ฆ่า|ฆาตกรรม|เหยื่อ|สังหาร|ร้องไห้|เศร้า|สูญเสีย|โศก|ระเบิดปรมาณู|ข่มขืน|ทรมาน|ป่วยหนัก|อุบัติเหตุ|จมน้ำ")
GOOD = re.compile(r"ติดตาม|กดไลก์|กดไลค์|กดใจ|สุดยอด|เยี่ยม|เจ๋ง|เก่ง|เทพ|ชนะ|สำเร็จ|ดีที่สุด|ประทับใจ|ตื่นเต้น|ฉลาด|คุ้ม|แนะนำ|(?:ถ้า|ใคร|ผม|เรา|โคตร|น่า)ชอบ")
NEG = re.compile(r"ไม่(?:ค่อย)?(?:ชอบ|เห็นด้วย|เก่ง|คุ้ม|ชนะ|สำเร็จ|ตื่นเต้น|ฉลาด|แนะนำ|โอเค|น่า)|แย่|ห่วย|ผิดหวัง|น่ากลัว|เกินจริง|หลอก|เสียดาย|น่าเบื่อ|อันตราย")
_cv = None


def cv():
    """OpenCV (ยังไม่มี → ติดตั้งให้เองครั้งเดียว ~40 MB)"""
    global _cv
    if _cv is None:
        try:
            import cv2
        except ImportError:
            print("🐷 ติดตั้งตัวช่วยขยับมาสคอต (ครั้งเดียว)")
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "opencv-python-headless"], capture_output=True, timeout=300)
            import importlib
            importlib.invalidate_caches()
            import cv2
        _cv = cv2
    return _cv


def is_puppet(path) -> bool:
    return bool(path) and (Path(path) / "puppet.json").is_file()


def check(folder: Path) -> None:
    m = json.loads((folder / "puppet.json").read_text(encoding="utf-8"))
    miss = [k for k in NEED if k not in m.get("layers", {}) or not (folder / Path(m["layers"][k][0]).name).is_file()]
    if m.get("kind") != "puppet" or miss:
        raise ValueError("ชุดมาสคอตขยับได้ไม่ครบไฟล์: " + ", ".join(miss[:4]))


def ss(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


class Pup:
    def __init__(s, folder: Path, out: int, ring: bool = True):
        c = s.cv = cv()
        s.O, s.ring = out, max(2, round(out * 0.0052)) if ring else 0
        s.k, s.ox, s.oy = out / (N * 1.10), N / 2, 1035.0
        m = json.loads((folder / "puppet.json").read_text(encoding="utf-8"))
        sc = float(m["scale"])
        s.S = min(sc, s.k * 1.12)
        n = int(round(N * sc))
        s.L, s.box = {}, {}
        for k, (f, x, y) in m["layers"].items():
            b = c.imdecode(np.fromfile(str(folder / Path(f).name), np.uint8), c.IMREAD_UNCHANGED)
            a = np.zeros((n, n, 4), np.uint8)
            a[y:y + b.shape[0], x:x + b.shape[1]] = b
            q = max(1, int(round(N * s.S)))
            s.L[k] = c.resize(a, (q, q), interpolation=c.INTER_AREA).astype(np.float32)
            s.box[k] = (x / sc - 6, y / sc - 6, (x + b.shape[1]) / sc + 6, (y + b.shape[0]) / sc + 6)
        s.S = q / N
        s.g = 8
        q = np.arange(out // 8 + 2, dtype=np.float32) * 8
        X, Y = np.meshgrid(q, q)
        s.QX, s.QY = (X - out / 2) / s.k + s.ox, (Y - out / 2) / s.k + s.oy

    def warp(s, L, fwd, box, it=6):
        """ย้อนหาตำแหน่งต้นทางของทุกจุด (กริดหยาบ 8 พิกเซล) แล้วดึงพิกเซลจากรูปต้นฉบับ
        ทำเฉพาะกรอบที่ชั้นนั้นอยู่ (แขน/เชือกเล็กนิดเดียว ไม่ต้องคำนวณทั้งผืน) คืน (ภาพ, y, x)"""
        c, px, py = s.cv, s.QX.copy(), s.QY.copy()
        for _ in range(it):
            fx, fy = fwd(px, py)
            px += (s.QX - fx) * .92
            py += (s.QY - fy) * .92
        m = (px > box[0]) & (px < box[2]) & (py > box[1]) & (py < box[3])
        r, q = np.where(m.any(1))[0], np.where(m.any(0))[0]
        if not len(r):
            return None, 0, 0
        r0, r1, q0, q1 = max(0, r[0] - 1), min(len(px) - 1, r[-1] + 1), max(0, q[0] - 1), min(len(px) - 1, q[-1] + 1)
        y0, x0 = r0 * 8, q0 * 8
        w, h = min(s.O, q1 * 8 + 1) - x0, min(s.O, r1 * 8 + 1) - y0
        if w <= 0 or h <= 0:
            return None, 0, 0
        M = np.float32([[8, 0, 0], [0, 8, 0]])

        def up(a):
            return c.warpAffine(np.ascontiguousarray(a[r0:r1 + 1, q0:q1 + 1], np.float32), M, (w, h), flags=c.INTER_LINEAR, borderMode=c.BORDER_REPLICATE)
        return c.remap(L, (up(px) + .5) * s.S - .5, (up(py) + .5) * s.S - .5, c.INTER_LINEAR, borderValue=(0, 0, 0, 0)), y0, x0

    @staticmethod
    def _z(x, y):  # ความลึกของหัว: โดม + จมูกยื่น + แว่น
        z = 470 * np.sqrt(np.clip(1 - ((x - 1030) / 760) ** 2 - ((y - 690) / 800) ** 2, 0, 1) + .02)
        u, v = (x - 988) * .995 - (y - 765) * .098, (y - 765) * .995 + (x - 988) * .098
        z = z + 175 * ss(1.28, .72, np.sqrt((u / 262) ** 2 + (v / 178) ** 2))
        return z + 55 * np.exp(-((y - (545 - (x - 990) * .098)) / 135) ** 2) * ss(720, 600, np.abs(x - 1015))

    def frame(s, p: dict) -> np.ndarray:
        """ท่าของเฟรมนี้ → ภาพ RGBA (พื้นใส)"""
        G, rad = p.get, math.radians
        sq, rr, up, lean, br, byaw = G("sq", 0), rad(G("rootR", 0)), G("up", 0), G("lean", 0), G("breath", 0), G("byaw", 0)
        cR, sR = math.cos(rr), math.sin(rr)

        def root(x, y):
            h = 1960 - y
            x2 = 1010 + (x - 1010) * (1 + sq * .75) + lean * (np.maximum(h, 0) / 1900) ** 1.3
            a, b = x2 - 1010, -h * (1 - sq)
            return 1010 + a * cR - b * sR, 1960 + a * sR + b * cR - up

        def body(x, y):
            w = np.exp(-(((x - 1015) / 620) ** 2 + ((y - 1500) / 330) ** 2))
            x2 = x + (x - 1015) * br * w + byaw * 300 * np.sqrt(np.clip(1 - ((x - 1015) / 720) ** 2, 0, 1)) * ss(1950, 1750, y)
            return root(x2, y - br * 60 * ss(1900, 1300, y))
        yaw, pit, rol, jaw, hy, hx, sm = G("yaw", 0), G("pitch", 0), G("roll", 0), G("jaw", 0), G("hy", 0), G("hx", 0), G("smile", 0)
        cy, sy, cp, sp, cr, sr = math.cos(yaw), math.sin(yaw), math.cos(pit), math.sin(pit), math.cos(rol), math.sin(rol)

        def head(x, y):
            y1 = y + jaw * 46 * ss(960, 1090, y) * np.exp(-((x - 1012) / 360) ** 2)
            for cx in (560, 1480):  # ยิ้ม = แก้มยก
                w = np.exp(-((x - cx) / 170) ** 2 - ((y - 830) / 150) ** 2)
                y1, x = y1 - sm * 26 * w, x + sm * 10 * (1 if cx > 1000 else -1) * w
            a, b, z = x - 1030, y1 - 690, s._z(x, y)
            X, Z = a * cy + z * sy, -a * sy + z * cy
            Y, Z = b * cp + Z * sp, -b * sp + Z * cp
            f = 5200 / (5670 - Z)
            a, b = X * f + 15, Y * f - 490
            return root(1015 + a * cr - b * sr + hx, 1180 + a * sr + b * cr + hy - br * 60)

        def rot(f, cx, cy_, an, k=1.0, dy=0.0):
            c_, s_ = math.cos(an) * k, math.sin(an) * k
            return lambda x, y: f(cx + (x - cx) * c_ - (y - cy_) * s_, cy_ + (x - cx) * s_ + (y - cy_) * c_ + dy)

        def front(x, y):
            w = ss(1330, 1000, y)
            return body(x + (yaw * 55 + hx * .35) * w, y + hy * .35 * w)
        R = np.zeros((s.O, s.O, 4), np.float32)

        def put(k, f, L=None):
            t, y0, x0 = s.warp(s.L[k] if L is None else L, f, s.box[k])
            if t is None:
                return
            q = R[y0:y0 + t.shape[0], x0:x0 + t.shape[1]]
            if k != "BACK":
                q *= 1 - t[..., 3:] / 255
            q += t
        put("BACK", lambda x, y: body(x + yaw * 60 * ss(1250, 950, y), y + hy * .4))
        put("HEAD", head, s._paint(p))
        put("FRONT", front)
        for n, cx, cy_ in (("STR0", 742, 1272), ("STR1", 1302, 1270)):
            put(n, rot(front, cx, cy_, rad(G("str", 0))))
        for side, sgn in (("L", 1), ("R", -1)):
            a, k, dy = rad(G("a" + side, 0)), G("k" + side, 1), G("d" + side, 0)
            mx = (lambda x: x) if sgn > 0 else (lambda x: 2036 - x)
            if G("arm" + side, "rest") == "rest":
                put("LA" if sgn > 0 else "RA", rot(body, mx(400), 1300, a, k, dy))
            else:
                f = rot(body, mx(420), 1440, a, k, dy)
                put("ARM" if sgn > 0 else "TA", f)
                put("HAND" if sgn > 0 else "TH", rot(f, mx(372), 1290, rad(G("h" + side, 0))))
        R = np.clip(R, 0, 255)
        A = R[..., 3]
        if s.ring:  # ขอบขาวแบบสติกเกอร์ (ตัวดำบนพื้นมืดยังเห็นชัด)
            c = s.cv
            d = c.GaussianBlur(c.dilate(A, c.getStructuringElement(c.MORPH_ELLIPSE, (2 * s.ring + 1,) * 2)), (3, 3), 0)
            A2 = np.maximum(A, d)
            R[..., :3] += (A2 - A)[..., None]
            A = A2
        o = np.empty((s.O, s.O, 4), np.uint8)
        o[..., :3] = np.clip(R[..., 2::-1] * (255 / np.maximum(A, 1))[..., None], 0, 255)
        o[..., 3] = A
        return o

    def _paint(s, p):
        """วาดตา (กะพริบ/ยิ้มตาหยี/มองซ้ายขวา) และปากลงบนชั้นหัว"""
        H, S, c = s.L["HEAD"].copy(), s.S, s.cv

        def box(x0, y0, x1, y1):
            a, b, e, d = [int(v * S) for v in (x0, y0, x1, y1)]
            Y, X = np.mgrid[b:d, a:e].astype(np.float32)
            return (slice(b, d), slice(a, e)), (X + .5) / S, (Y + .5) / S
        lk, bl, hap = p.get("look", (0, 0)), p.get("blink", 0), p.get("happy", 0)
        px = max(1.0, 1 / S)
        for (cx, cy), r in (((734, 573), 57), ((1250, 521), 59)):
            sl, X, Y = box(cx - 130, cy - 120, cx + 130, cy + 120)
            T, E = H[sl], s.L["NOEYE"][sl]
            O, ea = T.copy(), E[..., 3:] / 255
            dx, dy = lk[0] * 9, lk[1] * 8
            if abs(dx) + abs(dy) > .2:
                q = c.warpAffine(O, np.float32([[1, 0, dx * S], [0, 1, dy * S]]), (O.shape[1], O.shape[0]), borderMode=c.BORDER_REPLICATE)
                m = ss(r + 9, r + 2, np.hypot(X - cx - dx, Y - cy - dy))[..., None]
                T[:] = (T * (1 - ea) + E) * (1 - m) + q * m
            k = max(bl, hap)
            if k > .02:
                u, v = (X - cx) * .995 - (Y - cy) * .098, (Y - cy) * .995 + (X - cx) * .098
                e = np.clip(u / (r + 4), -1, 1)
                arc = np.sqrt(1 - e * e)
                bot = -arc * r * .62 + r * .42 if hap > bl else arc * (r + 4) * .42 + 8
                ln = -arc * (r + 4) * (1 - k) + bot * k
                m = ss(.02, .5, ea) if k > .93 else (ss(3, -3, v - ln) * ss(r + 10, r + 3, np.hypot(u, v)))[..., None] * ss(0, .35, ea)
                ba = np.dstack([E[..., :3] / np.maximum(ea, .02) * (1 - .05 * ss(-60, 40, v))[..., None], np.full(ea.shape[:2], 255., np.float32)])
                T[:] = T * (1 - m) + ba * m
                w = 5.2 * (1 - .45 * np.abs(e) ** 3)
                la = (ss(w + 1.2 + px, w - px, np.abs(v - ln)) * ss(r + 9, r + 1, np.abs(u)) * ss(.05, .3, k))[..., None]
                T[..., :3] = T[..., :3] * (1 - la) + np.array([18, 26, 46], np.float32) * la
        op, tk, sm, wd = p.get("open", 0), p.get("talk", 0), p.get("smile", 0), p.get("wid", 1.)
        if tk > .02:
            sl, X, Y = box(740, 900, 1290, 1290)
            T = H[sl]
            u, v = (X - 1013) * .9951 - (Y - 978) * .098, (Y - 978) * .9951 + (X - 1013) * .098
            W, h, k = (96 + 34 * sm) * wd, op * (118 + 20 * sm), 10 + 22 * sm
            e = np.clip(np.abs(u) / W, 0, 1)
            up = k * (1 - e ** 2) - k * .75
            lo = up + h * (1 - e ** 2.5) ** .58
            ins = np.minimum(np.minimum(v - up, lo - v), (W - np.abs(u)) * .8)
            col = np.empty(X.shape + (3,), np.float32)
            col[:] = (20, 14, 62)
            col *= (.55 + .6 * ss(0, 70, v - up))[..., None]
            tr = np.hypot((u - W * .02) / (W * .62), (v - lo - h * .10) / max(h * .55, 12))  # ลิ้น
            ta = ss(1.03, .95, tr)[..., None]
            tc = np.array([112, 108, 232], np.float32) * ((.80 + .30 * ss(1, .2, tr)) * (1 - .12 * np.exp(-(u / 7) ** 2)))[..., None]
            col = col * (1 - ta) + tc * ta
            th = min(37, h * .55)  # ฟันคู่หน้า
            for q in (-1, 1):
                a, b = np.abs(u - q * 20.5) - 19.2, np.abs(v - up - th / 2 + 6) - (th / 2 + 6)
                d = np.hypot(np.maximum(a + 7, 0), np.maximum(b + 7, 0)) + np.minimum(np.maximum(a, b) + 7, 0) - 7
                fa = ss(px * .7, -px * .7, d)[..., None]
                fc = np.array([222, 238, 250], np.float32) * ((.86 + .14 * ss(0, 14, v - up)) * (.90 + .10 * ss(0, -6, d)))[..., None]
                col = col * (1 - fa) + fc * fa
            ol, aa = ss(-11, -3.5, ins)[..., None] * .92, ss(-px * .8, px * .8, ins)[..., None]
            near = np.maximum(np.maximum(np.maximum(up - v, v - lo), np.abs(u) - W), 0)
            T[..., :3] *= (1 - tk * np.exp(-(near / 26) ** 2) * float(ss(0, 30, h)) * .20)[..., None]
            hi = np.exp(-((v - lo - 24) / 11) ** 2) * ss(1, .3, e) * float(ss(20, 60, h)) * .16 * tk
            T[..., :3] += (255 - T[..., :3]) * hi[..., None] * np.array([.75, .85, 1.], np.float32)
            base = T[..., :3]
            q = base * (1 - ol) + np.array([46, 52, 128], np.float32) * ol  # ริมฝีปาก
            q = q * (1 - aa) + col * aa
            T[..., :3] = base * (1 - tk) + q * tk
        return H


# ───────── เสียงพากย์ → รูปปาก ─────────
def _gf(x, s):
    r = max(1, int(3 * s + .5))
    k = np.exp(-.5 * (np.arange(-r, r + 1) / s) ** 2)
    return np.convolve(np.pad(x, r, mode="edge"), k / k.sum(), "valid")


def _pcm(voice, dur, sr=16000):
    """voice = [(เวลาเริ่ม, ไฟล์เสียง)] → เสียงพากย์ล้วนทั้งคลิป (ไม่มีเพลง/เอฟเฟกต์ปน ปากจึงไม่ขยับตามเสียงอื่น)"""
    y = np.zeros(int(dur * sr) + sr, np.float32)
    for t0, f in voice:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True).stdout
        a = np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float32) / 32768
        i = max(0, int(t0 * sr))
        a = a[:max(0, len(y) - i)]
        y[i:i + len(a)] += a
    return y


def _formants(w, order=16, sr=16000):
    r = np.correlate(w, w, "full")[len(w) - 1:len(w) + order]
    if r[0] <= 1e-9:
        return np.nan, np.nan
    r[0] *= 1.0001
    a, e = np.zeros(order + 1), r[0]
    a[0] = 1
    for i in range(1, order + 1):  # Levinson–Durbin
        k = -(r[i] + a[1:i] @ r[i - 1:0:-1]) / e
        a[1:i + 1] = a[1:i + 1] + k * np.append(a[i - 1:0:-1], 1.0)
        e *= 1 - k * k
    z = np.roots(a)
    z = z[z.imag > .01]
    f = np.angle(z) * sr / 2 / np.pi
    f = np.sort(f[(f > 200) & (f < 3500) & (-sr / np.pi * np.log(np.abs(z) + 1e-9) < 450)])
    return (f[0] if len(f) else np.nan), (f[1] if len(f) > 1 else np.nan)


def mouth(y, n, fps, sr=16000):
    """(เปิดปาก, ห่อปาก, ความดัง) ต่อเฟรม 0..1"""
    hop = 160
    m = len(y) // hop
    p = np.pad(y, 256)
    e = np.sqrt(np.convolve(p * p, np.ones(512) / 512, "valid")[::hop][:m] + 1e-12)
    db = 20 * np.log10(e + 1e-5)
    act = db[db > db.max() - 40]
    top = np.percentile(act, 93) if len(act) else 0
    lev = np.clip((db - (top - 26)) / 24, 0, 1) if db.max() > -55 else np.zeros(m)
    yp = np.append(y[0], y[1:] - .63 * y[:-1])
    F1, F2, hum = np.full(m, np.nan), np.full(m, np.nan), np.zeros(m, bool)
    win, fq = np.hamming(480), np.fft.rfftfreq(480, 1 / sr)
    for k in range(m):
        if lev[k] < .15:
            continue
        a = k * hop - 240
        if a < 0 or a + 480 > len(y):
            continue
        F1[k], F2[k] = _formants(yp[a:a + 480].astype(np.float64) * win)
        sp = np.abs(np.fft.rfft(y[a:a + 480] * win)) ** 2
        hum[k] = sp[fq > 700].sum() < .035 * (sp.sum() + 1e-12) and lev[k] > .3  # ฮึมทุ้มล้วน = ปากปิด (ม น บ)

    def fill(v, d):
        g = ~np.isnan(v)
        return _gf(np.interp(np.arange(m), np.where(g)[0], v[g]), 2) if g.sum() > 5 else np.full(m, float(d))

    def nm(v, a, b):
        q = v[lev > .3]
        if len(q) < 5:
            return np.full(m, .5)
        lo, hi = np.percentile(q, a), np.percentile(q, b)
        return np.clip((v - lo) / (hi - lo + 1e-6), 0, 1)
    op = lev ** 1.2 * (.38 + .62 * nm(fill(F1, 500), 10, 90))
    op = _gf(np.where(hum, op * .15, op), 1.6)
    rnd = _gf(1 - nm(fill(F2, 1400), 8, 70), 3.2)
    t = (np.arange(n) / fps + .05) * sr / hop
    i = np.arange(m)
    return np.interp(t, i, op), np.interp(t, i, rnd), np.interp(t, i, _gf(lev, 6))


# ───────── ท่าทาง ─────────
def _spring(keys, n, fps, w, z, kick=()):
    x, v, out, j, dt = float(keys[0][1]), 0., np.empty(n), 0, 1 / fps / 6
    kick = list(kick)
    for f in range(n):
        for q in range(6):
            t = (f + q / 6) / fps
            while j + 1 < len(keys) and keys[j + 1][0] <= t:
                j += 1
            if kick and kick[0][0] <= t:
                x, v = kick.pop(0)[1], 0.
            v += (w * w * (keys[j][1] - x) - 2 * z * w * v) * dt
            x += v * dt
        out[f] = x
    return out


def _arm(ks, n, fps):
    """ks = [(เวลา, 'rest'|'thumb')] → ท่า มุม ขนาด (ง้างก่อนสลับ แล้วเด้งเข้าที่)"""
    T = np.arange(n) / fps + .93 / fps
    pose, tgt, ka, kk = ["rest"] * n, [(0, 0)], [], []
    for i in range(n):
        for t, p in ks:
            if t <= T[i]:
                pose[i] = p
    for (_, p0), (t, p) in zip(ks, ks[1:]):
        if p != p0:
            tgt += [(t - .13, 38 if p0 == "rest" else -42), (t, 0)]
            ka.append((t, -52 if p == "thumb" else 44))
            kk.append((t, .90))
    return pose, _spring(tgt, n, fps, 17, .60, ka), _spring([(0, 1)], n, fps, 16, .45, kk)


MOOD_SMILE = {"happy": .95, "exciting": .75, "hook": .5, "info": .35, "calm": .35, "shock": .12, "sad": 0.}


def plan(scenes, lev, dur, fps, seed=7):
    """เลือกท่าเองจากอารมณ์ฉาก + คำในบท (ไม่ใช้ AI ไม่เสียโควตา)
    scenes = [(เริ่ม, จบ, อารมณ์, บท)] · เรื่องเศร้า/คนตาย ไม่ชูนิ้วโป้ง ไม่กระโดด ไม่ยิ้ม"""
    rnd = random.Random(seed)
    vis = [bool(x[4]) for x in scenes] if any(len(x) > 4 and x[4] for x in scenes) else None  # โผล่เป็นช่วง → ท่าใช้เฉพาะฉากที่เห็นตัว
    scenes = [x[:4] for x in scenes] or [(0., dur, "info", "")]
    grim = sum(bool(SAD.search(x[3] or "")) for x in scenes) >= 2
    sm, L, R, up, sq, happy, last_g, last_hop, which = [(0, .3)], [(0, "rest")], [(0, "rest")], [(0, 0)], [(0, 0)], [], -9., -20., 0
    for i, (a, b, mood, text) in enumerate(scenes):
        text = text or ""
        sad = bool(SAD.search(text)) or mood == "sad"
        cta = "ติดตาม" in text
        good = (bool(GOOD.search(text)) or mood in ("happy", "exciting") or (mood == "hook" and i == 0)) and (cta or not NEG.search(text))
        s_ = MOOD_SMILE.get(mood, .35)
        sm.append((a, 0. if sad else min(s_, .25) if grim and not cta else s_))
        if vis and not vis[i]:
            continue
        if sad or (grim and not cta) or not good or b - a < 1.2:
            continue
        m_ = GOOD.search(text)  # ยกนิ้วตอนพูดถึงคำนั้น
        t = a + .3 + (max(0., b - a - 1.6) * m_.start() / max(1, len(text)) if m_ else 0.)
        if t - last_g < 2.2 and not cta:
            continue
        hold = min(2.6, max(1.2, b - t - .2)) if not cta else max(1.4, b - t + .4)
        both = cta or (mood in ("exciting", "happy") and which % 3 == 2)
        for q, on in ((L, both or which % 2 == 0), (R, both or which % 2 == 1)):
            if on and t > q[-1][0] + .5:
                q += [(t, "thumb")] + ([(t + hold, "rest")] if t + hold < dur - .6 else [])
        sq += [(t - .16, .05), (t, 0)]
        which, last_g = which + 1, t + hold
        if (cta or mood in ("exciting", "happy")) and t - last_hop > 14 and t + 1.4 < dur:
            h = t + .75
            sq += [(h - .14, .085), (h, -.05), (h + .30, .075), (h + .44, 0)]
            up += [(h, 95), (h + .13, 0)]
            happy.append((h + .02, min(h + 1.0, dur)))
            last_hop = h
    # หันหน้า/โยกตัวตามต้นวลี (จุดที่เริ่มพูดหลังเว้นจังหวะ)
    n, quiet, st = len(lev), 9, [0.05]
    for f in range(n):
        if lev[f] < .16:
            quiet += 1
        else:
            if quiet >= .2 * fps and f / fps - st[-1] > 1.1:
                st.append(f / fps)
            quiet = 0
        if f / fps - st[-1] > 3.6:
            st.append(f / fps)
    yaw, pit, rol, hx, lean, lx, ly, d = [(0, 0)], [(0, .02)], [(0, 0)], [(0, 0)], [(0, 0)], [(0, 0)], [(0, 0)], rnd.choice((-1, 1))
    for t in st:
        mood = next((x[2] for x in reversed(scenes) if x[0] <= t + .05), "info")
        k = rnd.uniform(.07, .17) * (0 if rnd.random() < .18 else 1)
        yaw.append((t, d * k))
        rol.append((t, -d * rnd.uniform(.0, .08)))
        hx.append((t, d * k * 90))
        lean.append((t, d * k * 120))
        pit.append((t, .07 if mood == "sad" else -.06 if mood == "shock" else rnd.uniform(-.04, .05)))
        if rnd.random() < .5:
            lx += [(t, d * rnd.uniform(.3, .8)), (t + 1.0, 0)]
            ly += [(t, rnd.uniform(-.5, .3)), (t + 1.0, 0)]
        d = -d
    bl, t = [], rnd.uniform(.6, 1.6)
    while t < dur:
        bl.append(t)
        t += rnd.uniform(2.0, 4.4)
    for q in (sq, up, sm, lx, ly):
        q.sort(key=lambda x: x[0])
    return dict(L=L, R=R, F=dict(up=up, sq=sq, yaw=yaw, pitch=pit, roll=rol, hx=hx, lean=lean, smile=sm, lx=lx, ly=ly), blinks=bl, happy=happy,
                sad=[(a, b) for a, b, m, x in scenes if m == "sad" or SAD.search(x or "")])


def track(dur, fps, voice, scenes, seed=7):
    """ท่าของทุกเฟรมตลอดคลิป"""
    n = max(1, int(math.ceil(dur * fps)))
    o, r, l = mouth(_pcm(voice, dur), n, fps)
    g = plan(scenes, l, dur, fps, seed)
    T, q = np.arange(n) / fps, fps / 30
    o = np.clip(1.35 * np.clip(o, 0, 1) ** .88, 0, 1)
    o = np.where(o < .05, 0, o)
    bt = _gf(o, 2.2 * q)
    beat = np.clip((bt - _gf(o, 7 * q)) * 3, -1, 1)
    w = max(1, int(5 * q))
    on = np.convolve((o > .07).astype(float), np.ones(2 * w + 1), "same") > 0
    talk = np.clip(_gf(on.astype(float), 1.3 * q) * 1.15, 0, 1)
    F = {k: _spring(v, n, fps, 11, .70) for k, v in g["F"].items()}
    yaw = F["yaw"] + .030 * np.sin(T * 1.3)
    pit = F["pitch"] + .05 * beat * l
    rol = F["roll"] + .018 * np.sin(T * 1.7 + 1)
    up, rr = np.maximum(F["up"], 0), .9 * np.sin(T * 1.1)
    acc = np.gradient(np.gradient(yaw * 170 - rol * 300 + np.deg2rad(rr) * 700)) * fps * fps if n > 2 else np.zeros(n)
    x = v = 0.
    S = np.empty(n)
    for i in range(n):  # เชือกฮู้ดแกว่ง
        for _ in range(4):
            v += (-70 * x - 5 * v + acc[i] * .0475) / fps / 4
            x += v / fps / 4
        S[i] = max(-16, min(16, x))
    AR = {"L": _arm(g["L"], n, fps), "R": _arm(g["R"], n, fps)}
    out = []
    for i in range(n):
        t, d = T[i], {}
        bl = max([min(1, max(0, 1.25 - abs(t - b) / .075)) for b in g["blinks"] if abs(t - b) < .2] + [0])
        if any(a <= t < b for a, b in g["sad"]):
            bl = max(bl, .30)  # ตาปรือตอนเศร้า
        hp = max([min(1, max(0, min(t - a, b - t) / .07)) for a, b in g["happy"]] + [0])
        for s_, sg, ph in (("L", 1, 0), ("R", -1, 1.3)):
            p, a, k = AR[s_]
            th = p[i] == "thumb"
            d.update({"arm" + s_: p[i], "k" + s_: k[i], "d" + s_: -10 * bt[i] if th else 0,
                      "a" + s_: sg * (a[i] + (2 * math.sin(t * 2.1 + ph) + 5 * beat[i] if th else 1.8 * math.sin(t * 1.9 + ph) + 4 * bt[i] + .10 * up[i])),
                      "h" + s_: sg * (4 * math.sin(t * 2.6 + ph) + 7 * beat[i]) if th else 0})
        d.update(open=o[i], jaw=o[i], talk=talk[i], wid=1.06 - .36 * r[i] * (o[i] > .06), smile=min(1, max(0, F["smile"][i])), blink=bl, happy=hp,
                 look=(F["lx"][i], F["ly"][i]), yaw=yaw[i], pitch=pit[i], roll=rol[i], hy=-10 * bt[i], hx=F["hx"][i], up=up[i],
                 sq=F["sq"][i] + .006 * math.sin(t * 2.4), rootR=rr[i], lean=F["lean"][i], breath=.010 * math.sin(t * 2.4), byaw=yaw[i] * .35, str=S[i])
        out.append({k: float(x) if isinstance(x, (np.floating, np.bool_)) else x for k, x in d.items()})
    return out


# ───────── ทำเป็นคลิป ─────────
def _render(pup: Pup, frames: list[dict], cap: float, progress=None):
    """เฟรมทั้งหมดตามลำดับ (หลายแกนพร้อมกัน) · ช้ากว่าเพดาน → ข้ามเฟรม (ใช้ภาพก่อนหน้าซ้ำ) คลิปไม่พัง ไม่รอนาน"""
    c = cv()
    old = c.getNumThreads()
    w = max(1, min(8, (os.cpu_count() or 2) - 1))
    c.setNumThreads(1)
    t0, n, step, i, last = time.time(), len(frames), 1, 0, None
    todo = np.cumsum([f is not None for f in frames])  # None = ช่วงที่มาสคอตไม่ได้อยู่บนจอ (ไม่ต้องวาด)
    first, made = None, 0  # จับเวลาเฉพาะตอนวาดจริง — เดิมนับช่วงรอวิดีโอก่อนมาสคอตโผล่ด้วย เลยนึกว่าเครื่องช้า ลดเหลือ 10 ภาพ/วิ (กระตุก)
    blank = np.zeros((pup.O, pup.O, 4), np.uint8)
    try:
        with ThreadPoolExecutor(w) as ex:
            while i < n:
                idx = list(range(i, min(n, i + w * 4 * step), step))
                k_ = sum(frames[k] is not None for k in idx)
                if k_ and first is None:
                    first = time.time()
                for j, im in zip(idx, ex.map(lambda k: blank if frames[k] is None else pup.frame(frames[k]), idx)):
                    last = im
                    for _ in range(min(step, n - j)):
                        yield im
                made += k_
                i = min(n, idx[-1] + step)
                if first is not None and i < n and made >= w * 4:
                    el = time.time() - first
                    if el > 4:
                        need = el / made * (todo[-1] - todo[i - 1])  # วิที่ต้องใช้ต่อ ถ้าวาดครบทุกเฟรม
                        new = next((q for q in (1, 2) if el + need / q <= cap), 3)  # เร็วพอ → กลับมาลื่นเต็ม 30 ได้
                        if new != step:
                            step = new
                            print(f"🐷 มาสคอตขยับ: {30 // step} ภาพ/วิ (เพดาน {cap:.0f} วิ)")
                    if el > cap * 1.5:  # เกินเพดานมาก → ค้างท่าสุดท้าย
                        for _ in range(n - i):
                            yield last
                        return
                if progress:
                    progress(i / n)
    finally:
        c.setNumThreads(old)


def place(W: int, H: int, pos: str) -> tuple[int, int, int]:
    """(ขนาดผืนภาพของหุ่น, x, y) ตามตำแหน่งที่เลือก"""
    tall = H > W
    if pos == "big" and tall:  # ตัวใหญ่ครึ่งล่าง
        O = int(W * .86) // 2 * 2
        return O, (W - O) // 2, H - O + int(H * .021)
    if pos == "stand" and tall:
        O = int(W * .37) // 2 * 2
        return O, int(W * .02 - O * FIG[0]), int(H * .775 - O * FIG[3])
    O = int(H * (.20 if tall else .46 if pos == "big" else .34)) // 2 * 2
    m = int(W * .03)
    x = m - O * FIG[0] if pos == "bottom_left" else W - m - O * FIG[2]
    y = H * (.80 if tall else .985) - O * FIG[3] if pos.startswith("bottom") or pos == "big" else H * (.12 if tall else .04) - O * FIG[1]
    return O, int(x), int(y)


def windows(scenes: list, D: float) -> list[tuple[float, float]]:
    """ฉากที่ให้มาสคอตโผล่ (ช่องที่ 5 = 1) → ช่วงเวลา · ฉากติดกันรวมเป็นช่วงเดียว ไม่ผลุบๆ โผล่ๆ"""
    out: list[list[float]] = []
    for x in scenes:
        if len(x) > 4 and x[4]:
            if out and x[0] - out[-1][1] < .6:
                out[-1][1] = x[1]
            else:
                out.append([float(x[0]), float(x[1])])
    return [(max(0., a), D + 9 if b > D - .8 else b) for a, b in out]


def overlay(video: Path, out: Path, folder: Path, pos: str, voice: list, scenes: list, show: str = "all", cap: float = CAP, progress=None) -> dict:
    """วางมาสคอตขยับได้ (เสียงเดิมไม่แปลงใหม่) · show = all อยู่ทั้งคลิป · view โผล่เฉพาะฉากที่ให้ความเห็น · end เฉพาะฉากสุดท้าย"""
    import pipeline as P
    info = P.probe(video)
    W, H, D = int(info["width"]), int(info["height"]), float(info["duration"])
    O, x, y = place(W, H, pos)
    t0 = time.time()
    fr = track(D, 30, voice, scenes, seed=int(D * 100) % 9973)
    win = [] if show == "all" else windows(scenes, D) if show == "view" else []
    if show != "all" and not win:
        win = [(max(0., min(D - 2.0, scenes[-1][0] if scenes else D - 4.0)), D + 9)]
    if win:
        fr = [f if any(a - .05 <= i / 30 <= b + .05 for a, b in win) else None for i, f in enumerate(fr)]
    pup = Pup(folder, O)
    # เด้งขึ้นจากขอบล่างตอนเริ่มช่วง · หลบลงตอนจบช่วง (มุมบน = เลื่อนมาจากขอบบน)
    far = -O if y < H * .3 else H
    seen = "+".join(f"between(t,{a:.3f},{b:.3f})*(1-pow(max(0,1-(t-{a:.3f})/0.40),3)-pow(max(0,1-({b:.3f}-t)/0.30),2))" for a, b in win)
    pop = f"'{far}+({y}-{far})*clip({seen},0,1)'" if win else str(y)
    fc = f"[1:v]format=rgba[m];[0:v][m]overlay=x={x}:y={pop}:eof_action=repeat:format=auto,format=yuv420p[v]"
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{O}x{O}", "-r", "30",
                           "-thread_queue_size", "64", "-i", "-", "-filter_complex", fc, "-map", "[v]", "-map", "0:a?", *P._final_video_args(P._has_nvenc()),
                           "-r", str(round(float(info.get("fps") or 30)) if float(info.get("fps") or 30) > 31 else 30), "-c:a", "copy", "-movflags", "+faststart",
                           "-t", f"{D:.3f}", str(out)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for im in _render(pup, fr, cap, progress):
            ff.stdin.write(im.tobytes())
    except BrokenPipeError:
        pass  # ffmpeg จบก่อน (ครบความยาวคลิปแล้ว)
    finally:
        try:
            ff.stdin.close()
        except OSError:
            pass
    err = ff.stderr.read().decode("utf-8", "ignore")
    if ff.wait() or not out.exists() or abs(P.probe(out)["duration"] - D) > .5:
        raise RuntimeError("วางมาสคอตขยับได้ไม่สำเร็จ: " + err[-200:])
    r = {"sec": round(time.time() - t0, 1), "frames": sum(f is not None for f in fr)}
    print(f"⏱ 🐷 มาสคอตขยับ {r['sec']} วิ ({r['frames']} ภาพ ขนาด {O}" + (f" · โผล่ {len(win)} ช่วง" if win else "") + ")")
    return r


def scene_clip(folder: Path, mw: int, mh: int, D: float, narr, start: float, out: Path, i: int, mood: str = "info") -> int:
    """คลิปพื้นใสของฉากเดียว (แบบผสม/การ์ตูนซีรีส์ ที่วาดมาสคอตรายฉาก) คืนขอบเผื่อ"""
    pad = int(mw * .12)
    O = int(round(mw / (FIG[2] - FIG[0]))) // 2 * 2
    fr = track(D + .05, 30, [(start, narr)] if narr else [], [(0., D, mood, "")], seed=i * 31 + 7)
    pup = Pup(folder, O, ring=True)
    bw, bh = mw + 2 * pad, mh + 2 * pad
    ox, oy = pad - int(O * FIG[0]), pad - int(O * FIG[1])
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{bw}x{bh}", "-r", "30", "-i", "-",
                           "-c:v", "qtrle", str(out)], stdin=subprocess.PIPE)
    for im in _render(pup, fr, 40):
        c = np.zeros((bh, bw, 4), np.uint8)
        x0, y0 = max(0, ox), max(0, oy)
        x1, y1 = min(bw, ox + O), min(bh, oy + O)
        c[y0:y1, x0:x1] = im[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
        ff.stdin.write(c.tobytes())
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg เข้ารหัสมาสคอตขยับไม่สำเร็จ")
    return pad


def poster(folder: Path) -> Path:
    """ภาพนิ่งของหุ่น (ยืนเฉย) ตัดพอดีตัว ไว้ใช้ตรงที่ต้องการรูปเดียว"""
    f = folder / "poster.png"
    if not f.exists():
        from PIL import Image
        im = Image.fromarray(Pup(folder, 1000, ring=False).frame({}), "RGBA")
        im.crop([int(1000 * v) for v in FIG]).save(f)
    return f
