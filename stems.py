"""🔊 แยกเสียงคนพูดออกจากเสียงฉาก (ในเครื่องบอส ฟรี) — ตอนพากย์ทับ เหลือเสียงฉากจริงไว้ใต้เสียงพากย์
ใช้ BandIt Plus (แยกหนังเป็น 3 ชั้น: คนพูด / ดนตรี / เสียงฉาก) เอาเฉพาะ "เสียงฉาก" → ไม่มีเสียงคนพูดเดิม และไม่มีเพลงของต้นฉบับติดมาด้วย
โครงข่ายเขียนใหม่ย่อจาก github.com/ZFTurbo/Music-Source-Separation-Training (MIT) · งานวิจัย arXiv 2309.02539 · ตัวน้ำหนัก 149 MB โหลดครั้งเดียว"""
from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path

import numpy as np

URL = "https://github.com/ZFTurbo/Music-Source-Separation-Training/releases/download/v.1.0.3/model_bandit_plus_dnr_sdr_11.47.chpt"
SIZE = 148891175
SR, NFFT, HOP, CHUNK = 44100, 2048, 512, 264600
CAP = 20.0          # เพดานเวลาต่อคลิป (วิ) — เกิน = พากย์อย่างเดียวแบบเดิม
STEMS = ("speech", "music", "effects")
_net = None
_lock = threading.Lock()


def _bands(n: int = 64) -> list[tuple[int, int]]:
    """ช่วงความถี่ 64 แถบแบบโน้ตดนตรี (ซ้อนกัน) ตรงกับตอนที่โมเดลถูกฝึก"""
    nf, df = NFFT // 2 + 1, SR / NFFT
    midi = lambda hz: 12 * np.log2(hz / 440.0) + 69
    mult = 2.0 ** (np.log2(SR / 2 / df) / n)
    pts = 440.0 * 2.0 ** ((np.linspace(max(0, midi(df)), midi(SR / 2), n) - 69) / 12)
    lo, hi = np.floor(pts / mult / df).astype(int), np.ceil(pts * mult / df).astype(int)
    out = [(int(a), int(min(b + 1, nf))) for a, b in zip(lo, hi)]
    return [(0, out[0][1])] + out[1:-1] + [(out[-1][0], nf)]


def _build():
    import torch
    from torch import nn

    class Rnn(nn.Module):
        def __init__(self):
            super().__init__()
            self.norm = nn.LayerNorm(128)
            self.rnn = nn.GRU(128, 256, batch_first=True, bidirectional=True)
            self.fc = nn.Linear(512, 128)

        def forward(self, z):
            b, u, a, e = z.shape
            y = self.rnn(self.norm(z).reshape(b * u, a, e).contiguous())[0]
            return self.fc(y).reshape(b, u, a, e) + z

    class In(nn.Module):
        def __init__(self, w):
            super().__init__()
            self.norm, self.fc = nn.LayerNorm(2 * w), nn.Linear(2 * w, 128)

    class Out(nn.Module):
        def __init__(self, w):
            super().__init__()
            self.norm = nn.LayerNorm(128)
            self.hidden = nn.Sequential(nn.Linear(128, 512), nn.Tanh())
            self.output = nn.Sequential(nn.Linear(512, w * 4), nn.GLU(-1))

    class Est(nn.Module):
        def __init__(self, bands):
            super().__init__()
            self.norm_mlp = nn.ModuleList(Out(b - a) for a, b in bands)
            for i, (a, b) in enumerate(bands):
                self.register_buffer(f"freq_weights/{i}", torch.zeros(b - a))

    class Core(nn.Module):
        def __init__(self, bands):
            super().__init__()
            self.band_split = nn.Module()
            self.band_split.norm_fc_modules = nn.ModuleList(In(b - a) for a, b in bands)
            self.tf_model = nn.Module()
            self.tf_model.seqband = nn.ModuleList(Rnn() for _ in range(16))
            self.mask_estim = nn.ModuleDict({s: Est(bands) for s in STEMS})

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.bands = _bands()
            self.bsrnn = Core(self.bands)

        def masks(self, X, stems=("effects",)):
            """X = สเปกตรัมเชิงซ้อน (ชุด, ความถี่, เวลา) → {ชั้น: สเปกตรัมที่แยกแล้ว}"""
            c, (B, F, T) = self.bsrnn, X.shape
            xr = torch.view_as_real(X).permute(0, 2, 3, 1)  # ชุด, เวลา, จริง/จินต์, ความถี่
            z = torch.stack([m.fc(m.norm(xr[..., a:b].reshape(B, T, -1))) for m, (a, b) in zip(c.band_split.norm_fc_modules, self.bands)], 1)
            for r in c.tf_model.seqband:
                z = r(z).transpose(1, 2)
            out = {}
            for s in stems:
                e, m = c.mask_estim[s], torch.zeros(B, F, T, dtype=torch.complex64, device=X.device)
                for i, (o, (a, b)) in enumerate(zip(e.norm_mlp, self.bands)):
                    y = o.output(o.hidden(o.norm(z[:, i]))).reshape(B, T, b - a, 2).float().contiguous()
                    m[:, a:b] += torch.view_as_complex(y).transpose(1, 2) * e.get_buffer(f"freq_weights/{i}")[:, None]
                out[s] = X * m
            return out
    return Net()


# ───────── โหลดตัวน้ำหนัก (ครั้งเดียว เบื้องหลัง) ─────────
def path() -> Path:
    import pipeline as P
    return Path(P.AI_DIR) / "bandit_plus_dnr.chpt"


def have() -> bool:
    try:
        return path().stat().st_size == SIZE
    except OSError:
        return False


def ready() -> bool:
    import smart as SM
    return have() and SM.status()["ready"]


def net():
    global _net
    import torch
    import smart as SM
    with _lock:
        if _net is None:
            d = torch.load(path(), map_location="cpu", weights_only=True)
            d = d.get("state_dict", d.get("state", d))
            n = _build()
            miss, extra = n.load_state_dict({k: v.float() for k, v in d.items() if k.startswith("bsrnn.")}, strict=False)
            if miss or extra:
                raise RuntimeError(f"ตัวแยกเสียงไม่ตรงรุ่น ({len(miss)} หาย {len(extra)} เกิน)")
            _net = n.to(SM._dev()).eval()
        return _net


def free() -> None:
    """คืนหน่วยความจำการ์ดจอให้ขั้นถัดไป"""
    global _net
    _net = None
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass


def split(x: np.ndarray, stems=("effects",), cap: float = CAP) -> dict[str, np.ndarray]:
    """x = (ช่อง, ตัวอย่าง) 44.1k → {ชั้น: เสียง} · ทำทีละ 6 วิซ้อนกันครึ่งหนึ่ง"""
    import torch
    n, t0 = net(), time.time()
    dev = next(n.parameters()).device
    L = x.shape[1]
    hop = CHUNK // 2
    X = torch.from_numpy(np.pad(x.astype(np.float32), ((0, 0), (hop, hop + CHUNK))))
    win, fade = torch.hann_window(NFFT, device=dev), torch.hann_window(CHUNK, device=dev)
    out = {s: torch.zeros(x.shape[0], X.shape[1]) for s in stems}
    starts = list(range(0, L + hop, hop))
    k = 0
    size = 4 if dev.type == "cuda" else 1
    with torch.inference_mode():
        while k < len(starts):
            if time.time() - t0 > cap:
                raise TimeoutError(f"แยกเสียงเกิน {cap:.0f} วิ")
            part = starts[k:k + size]
            w = torch.stack([X[:, s:s + CHUNK] for s in part]).to(dev)  # ชุด, ช่อง, ตัวอย่าง
            b, c, m = w.shape
            f = torch.stft(w.reshape(b * c, m), NFFT, HOP, window=win, center=True, pad_mode="constant", return_complex=True)
            for s, y in n.masks(f, stems).items():
                y = torch.istft(y, NFFT, HOP, window=win, center=True, length=m).reshape(b, c, m) * fade
                for i, a in enumerate(part):
                    out[s][:, a:a + CHUNK] += y[i].cpu()
            k += size
    return {s: v[:, hop:hop + L].numpy() for s, v in out.items()}


# ───────── เอาไปใช้: เสียงฉากใต้เสียงพากย์ ─────────
def read(f: Path, a: float, t: float) -> np.ndarray:
    """เสียงช่วง a ถึง a+t → (2, ตัวอย่าง) · ไม่มีเสียง/สั้นกว่า = เติมความเงียบ"""
    n = int(round(t * SR))
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, a):.3f}", "-t", f"{t:.3f}", "-i", str(f), "-vn", "-ac", "2",
                        "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, timeout=60).stdout
    x = np.frombuffer(r, np.float32).reshape(-1, 2).T[:, :n]
    return np.pad(x, ((0, 0), (0, n - x.shape[1])))


def loud(x: np.ndarray) -> float:
    """ความดังของจังหวะที่มีเสียงจริง (dB) — เปอร์เซ็นไทล์ 90 ของช่วงละ 0.2 วิ ไม่ใช่ค่าเฉลี่ยทั้งช่วง (เสียงตูมสั้นๆ จะได้ไม่หายไป)"""
    k = int(0.2 * SR)
    m = x.mean(0) if x.ndim > 1 else x
    if len(m) < k:
        return -120.0
    w = m[:len(m) // k * k].reshape(-1, k)
    return float(20 * np.log10(np.percentile(np.sqrt((w ** 2).mean(1)), 90) + 1e-9))


def level(x: np.ndarray, target: float) -> np.ndarray | None:
    """ปรับเสียงฉากให้ดังระดับ target (dB) · เบาเกินไปในต้นฉบับ (แทบไม่มีเสียงฉาก) → None"""
    v = loud(x)
    if v < -50:
        return None
    y = x * 10 ** (min(10.0, target - v) / 20)
    top = 10 ** ((target + 12) / 20)  # เสียงกระแทกโดดได้ไม่เกิน 12 dB เหนือระดับ → ไม่กลบเสียงพากย์
    return np.where(np.abs(y) > top, np.sign(y) * (top + np.tanh((np.abs(y) - top) / top) * top * 0.25), y).astype(np.float32)


def write(x: np.ndarray, out: Path) -> Path:
    n = x.shape[1]
    k = min(int(0.06 * SR), n // 4)
    x = x.copy()
    x[:, :k] *= np.linspace(0, 1, k)
    x[:, n - k:] *= np.linspace(1, 0, k)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-c:a",
                    "aac" if out.suffix == ".m4a" else "pcm_s16le", *(["-b:a", "160k"] if out.suffix == ".m4a" else []), str(out)],
                   input=x.T.astype(np.float32).tobytes(), check=True, timeout=60)
    return out


def beds(jobs: list[tuple[list, Path]], target: float = -29.0, cap: float = CAP) -> list[Path | None]:
    """jobs = [([(ไฟล์, เริ่ม, ยาว, ช้ากี่เท่า), ...], ไฟล์ผลลัพธ์)] → เสียงฉากของแต่ละช่วง (None = ไม่มีเสียงฉาก)
    ต่อทุกช่วงเป็นเสียงยาวเส้นเดียว แยกรอบเดียว (โหลดโมเดลครั้งเดียว) · เกินเวลา/พัง = ไม่ใส่ทั้งหมด (พากย์อย่างเดียวแบบเดิม)"""
    if not jobs or not ready():
        return [None] * len(jobs)
    t0 = time.time()
    try:
        cuts, pos, gap = [], 0, np.zeros((2, SR // 2), np.float32)
        wave = []
        for parts, _ in jobs:
            row = []
            for f, a, t, slow in parts:
                x = read(f, a, t)
                wave += [x, gap]
                row.append((pos, x.shape[1], slow))
                pos += x.shape[1] + gap.shape[1]
            cuts.append(row)
        fx = split(np.concatenate(wave, 1), cap=max(5.0, cap - (time.time() - t0)))["effects"]
        out: list[Path | None] = []
        for (parts, f), row in zip(jobs, cuts):
            seg = []
            for p, n, slow in row:
                x = fx[:, p:p + n].copy()
                k = min(int(0.04 * SR), n // 4)  # ต่อท่อนไม่ให้มีเสียงคลิก
                x[:, :k] *= np.linspace(0, 1, k)
                x[:, n - k:] *= np.linspace(1, 0, k)
                if slow > 1.01:  # ภาพถูกชะลอ → เสียงเดินช้าลงเท่ากัน (ทุ้มลงนิดเดียว)
                    m = int(n * slow)
                    x = np.stack([np.interp(np.linspace(0, n - 1, m), np.arange(n), c) for c in x])
                seg.append(x)
            y = level(np.concatenate(seg, 1), target)
            out.append(write(y, f) if y is not None else None)
        print(f"⏱ 🔊 แยกเสียงคนออกจากเสียงฉาก: ใส่เสียงฉากจริง {sum(x is not None for x in out)}/{len(out)} ช่วง · {time.time() - t0:.1f} วิ")
        return out
    except Exception as e:
        print("🔊 แยกเสียงฉากไม่ได้ (พากย์อย่างเดียวแบบเดิม):", str(e)[-160:] or type(e).__name__)
        return [None] * len(jobs)
    finally:
        free()
