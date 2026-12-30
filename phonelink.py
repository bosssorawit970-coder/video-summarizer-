"""📱 ลิงก์มือถือ (Cloudflare quick tunnel) ที่ไม่ตายง่าย
- ตัวทำลิงก์ทำงานแยกจากโปรแกรม: อัปเดต/เปิดโปรแกรมใหม่ → ใช้ลิงก์เดิมต่อ (ลิงก์และกุญแจในมือถือยังใช้ได้)
- ค้าง/ดับ/ลิงก์ตาย → ปิดแล้วสร้างใหม่เองไปเรื่อยๆ · ถูกจำกัดจำนวนครั้ง → เว้นนานขึ้น"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = re.compile(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com")
WAIT_URL = 45  # รอลิงก์นานสุด (วิ) เกินนี้ = ค้าง → ปิดแล้วลองใหม่
WAITS = (5, 15, 30, 60, 120, 300)
CHECK = 60
READY = 240  # รอให้ลิงก์ใหม่เปิดได้จริงนานสุด (วิ) ก่อนส่งเข้ามือถือ — เคยใช้ ~3 นาที


def load(state: Path) -> dict:
    try:
        d = json.loads(state.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save(state: Path, d: dict) -> None:
    t = state.with_suffix(".tmp")
    t.write_text(json.dumps(d), encoding="utf-8")
    os.replace(t, state)


def alive(pid) -> bool:
    """ยังเป็นตัวทำลิงก์ของเราอยู่ไหม (เลขโปรเซสถูกใช้ซ้ำโดยโปรแกรมอื่นได้ → ดูชื่อด้วย)"""
    try:
        pid = int(pid or 0)
        if pid <= 0:
            return False
        if os.name == "nt":
            o = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                               timeout=15, creationflags=0x08000000).stdout
            return "cloudflared" in (o or "").lower()
        c = Path(f"/proc/{pid}/cmdline").read_bytes()
        return b"cloudflared" in c
    except Exception:
        return False


def kill(pid) -> None:
    if not alive(pid):
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"], capture_output=True, timeout=15, creationflags=0x08000000)
        else:
            os.kill(int(pid), signal.SIGKILL)
    except Exception:
        pass


def code(url: str, timeout: float = 12) -> int:
    """รหัสตอบของหน้าเว็บ · 0 = ต่อไม่ได้"""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "sarup-clip", "Cache-Control": "no-cache"}), timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def works(url: str) -> bool:
    return code(url.rstrip("/") + "/login") == 200


def dns_ok(url: str) -> bool | None:
    """ชื่อลิงก์ขึ้นในระบบแล้วหรือยัง · ถามผ่านเว็บ ไม่ถาม DNS ของเครื่อง (ถามเร็วไป เครื่องจะจำว่า "ไม่มี" ไว้นาน) · None = ถามไม่ได้"""
    host, asked = url.split("//", 1)[-1].split("/")[0], False
    for api in ("https://cloudflare-dns.com/dns-query", "https://dns.google/resolve"):
        try:
            req = urllib.request.Request(f"{api}?name={host}&type=A", headers={"Accept": "application/dns-json", "User-Agent": "sarup-clip"})
            with urllib.request.urlopen(req, timeout=8) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            asked = True
            if d.get("Status") == 0 and d.get("Answer"):
                return True
        except Exception:
            pass
    return False if asked else None


def ready(url: str, dead, stop, cap: float | None = None) -> bool:
    """รอจนลิงก์ใหม่เปิดได้จริง แล้วค่อยส่งเข้ามือถือ (มือถือกดก่อนลิงก์พร้อม = เปิดไม่ได้ และจำผลนั้นไว้อีกพัก)"""
    t0, cap = time.time(), READY if cap is None else cap
    while time.time() - t0 < cap and not stop() and not dead():
        d = dns_ok(url)
        if (d or d is None and time.time() - t0 > min(60, cap / 2)) and works(url):
            return True
        _nap(4, stop)
    return False


def online() -> bool:
    return any(code(u, 8) for u in ("https://ntfy.sh/v1/health", "https://www.google.com/generate_204"))


def _back(url: str, port: int, stop) -> bool:
    """ลิงก์เดิมยังใช้ได้ไหม (รอโปรแกรมเปิดเสร็จก่อน ไม่งั้นลิงก์ดีๆ จะดูเหมือนตาย)"""
    t0 = time.time()
    while time.time() - t0 < 90 and not stop() and code(f"http://127.0.0.1:{port}/login", 5) != 200:
        time.sleep(1)
    for _ in range(5):
        if works(url):
            return True
        _nap(3, stop)
    return False


def spawn(exe: Path, port: int, log: Path, http2: bool) -> subprocess.Popen:
    cmd = [str(exe), "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"] + (["--protocol", "http2"] if http2 else [])
    kw = {"creationflags": 0x08000000 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
    with open(log, "wb") as f:  # เขียนลงไฟล์ (ไม่ใช่ท่อ) → โปรแกรมหลักปิดไป ตัวทำลิงก์ไม่ดับตาม
        return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=f, close_fds=True, **kw)


def reason(text: str) -> str:
    """บรรทัดผิดพลาดท้ายสุด (ไม่มีลิงก์ปน)"""
    ls = [ln for ln in text.splitlines() if re.search(r"ERR|error|failed|429|Too Many", ln)]
    return URL.sub("", ls[-1])[-160:].strip() if ls else ""


def run(exe: Path, port: int, state: Path, keys: dict, on_url, on_status, stop=lambda: False) -> None:
    """วนดูแลลิงก์ตลอดเวลาที่โปรแกรมเปิด · on_url(url, ลิงก์ใหม่ไหม) · on_status(ข้อความ)"""
    log = state.with_suffix(".log")
    old, proc, url, bad, fails = load(state), None, "", 0, 0
    pid = old.get("pid")
    if old.get("url") and old.get("port") == port and alive(pid) and _back(old["url"], port, stop):
        url = old["url"]
        on_url(url, old.get("sent") is False)  # ลิงก์ที่ยังไม่เคยส่งเข้ามือถือ → ส่งตอนนี้
        save(state, {**old, "sent": True})
        on_status("พร้อม")
    elif pid:
        kill(pid)
    while not stop():
        if not url:
            on_status("กำลังสร้างลิงก์มือถือ…")
            txt = ""
            try:
                proc = spawn(exe, port, log, fails % 2 == 1)
                pid = proc.pid
                t0 = time.time()
                while time.time() - t0 < WAIT_URL and not url:
                    time.sleep(0.5)
                    txt = log.read_text(encoding="utf-8", errors="replace")
                    m = URL.search(txt)
                    url = m.group(0) if m else ""
                    if not url and proc.poll() is not None:
                        break
            except Exception as e:
                txt = f"ERR {e}"
            if not url:
                if proc and proc.poll() is None:
                    kill(proc.pid)
                    proc.wait(10)
                why = reason(txt) or f"ไม่ได้ลิงก์ใน {WAIT_URL} วิ"
                w = max(WAITS[min(fails, len(WAITS) - 1)], 120 if re.search(r"429|1015|Too Many|invalid character", txt) else 0)
                fails += 1
                print(f"  📱 สร้างลิงก์มือถือไม่สำเร็จ ครั้งที่ {fails}: {why} · ลองใหม่ใน {w} วิ")
                on_status(f"สร้างลิงก์มือถือไม่สำเร็จ ลองใหม่เองใน {w} วิ")
                _nap(w, stop)
                continue
            st = {"pid": pid, "url": url, "port": port, **keys, "t": time.time()}
            save(state, {**st, "sent": False})  # จดไว้ก่อน: โปรแกรมปิดระหว่างรอ รอบหน้าใช้ต่อ/ปิดทิ้งได้ ไม่ค้าง
            on_status("ได้ลิงก์แล้ว รอให้เปิดได้จริงก่อนส่งเข้ามือถือ…")
            if not ready(url, lambda: proc.poll() is not None, stop):
                if stop():
                    return
                kill(pid)
                url, w = "", WAITS[min(fails, len(WAITS) - 1)]
                fails += 1
                print(f"  📱 ลิงก์มือถือใหม่เปิดไม่ได้ ครั้งที่ {fails} · สร้างใหม่ใน {w} วิ")
                on_status(f"ลิงก์มือถือยังเปิดไม่ได้ สร้างใหม่เองใน {w} วิ")
                _nap(w, stop)
                continue
            fails, bad = 0, 0
            save(state, {**st, "sent": True})
            on_url(url, True)
            on_status("พร้อม")
        _nap(CHECK, stop)
        if stop():
            return
        if proc is not None and proc.poll() is not None or not alive(pid):
            bad = 99
        elif works(url):
            bad = 0
        elif online():  # เน็ตคอมปกติแต่ลิงก์ไม่ตอบ (เน็ตหลุดเฉยๆ ไม่นับ)
            bad += 1
        if bad >= 3:
            print("  📱 ลิงก์มือถือไม่ตอบ → สร้างใหม่")
            kill(pid)
            url, proc = "", None


def _nap(sec: float, stop) -> None:
    t = time.time() + sec
    while time.time() < t and not stop():
        time.sleep(min(1.0, max(0.05, t - time.time())))
