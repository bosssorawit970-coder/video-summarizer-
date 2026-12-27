"""🎬 ฉากกราฟิก 3D (หน้าตัดต่อคลิปยาว) — วาดด้วยโค้ด Three.js ในเบราว์เซอร์ที่มีในเครื่อง (Brave / Chrome / Edge)
ไม่ต้องลง Node.js: Python คุมเบราว์เซอร์แบบซ่อนหน้าต่างผ่าน DevTools (aiohttp มากับ edge-tts อยู่แล้ว)
เบราว์เซอร์ที่เปิดเป็นโปรไฟล์ชั่วคราวแยกต่างหาก ไม่แตะแท็บ/ประวัติ/รหัสผ่านของบอส
แบบฉาก: timeline (ไทม์ไลน์ปี) · bignum (ตัวเลขใหญ่) · versus (เทียบ 2 ฝั่ง) · card (การ์ดชื่อ)"""
from __future__ import annotations

import asyncio
import base64
import functools
import hashlib
import http.server
import json
import os
import re as _re0
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pipeline as P

ROOT = Path(__file__).resolve().parent / "gfx3d"
KINDS = {"timeline": "ไทม์ไลน์ปี", "bignum": "ตัวเลขใหญ่", "versus": "เทียบ 2 ฝั่ง", "card": "การ์ดชื่อ",
         "bars": "กราฟแท่ง", "ring": "วงแหวน %", "change": "จาก → เป็น",
         "map": "แผนที่", "callout": "ป้ายชี้", "photo": "การ์ดภาพ", "split": "แบ่งจอเทียบ", "kinetic": "หัวข้อเด้ง"}
PHOTO_ONLY = {"bars", "ring", "change", "callout", "photo", "split", "kinetic"}
NEED_BG2 = {"photo", "split"}  # ต้องมีภาพที่ 2  # แบบที่มีแค่ในหน้า photo.html (ไม่มีภาพพื้น → พื้นมืด)
RENDER_CAP = 180  # เพดานต่อฉาก 3 นาที (ปกติ 5-10 วิ ต่อฉาก 5 วิ) เกินแล้วหยุด ใช้ภาพเดิมแทน
FPS = 30


def find_browser() -> str | None:
    """Brave ก่อน (บอสใช้) → Chrome → Edge (มีในทุก Windows) → Chromium บน Linux"""
    env = os.environ.get("GFX_BROWSER")
    if env and Path(env).is_file():
        return env
    cands = []
    if sys.platform.startswith("win"):
        for base in (os.environ.get("PROGRAMFILES", r"C:\Program Files"), os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
                     os.environ.get("LOCALAPPDATA", "")):
            if not base:
                continue
            cands += [Path(base) / "BraveSoftware/Brave-Browser/Application/brave.exe",
                      Path(base) / "Google/Chrome/Application/chrome.exe",
                      Path(base) / "Microsoft/Edge/Application/msedge.exe"]
    elif sys.platform == "darwin":
        cands += [Path("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
                  Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
    for c in cands:
        if c.is_file():
            return str(c)
    for n in ("brave-browser", "brave", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
        w = shutil.which(n)
        if w:
            return w
    return None


def status() -> str:
    b = find_browser()
    return f"ได้ ({Path(b).stem})" if b else "ไม่ได้ — ไม่พบ Brave/Chrome/Edge"


_TILE = _re0.compile(r"/map/t/(\d)/(\d{1,2})/(\d{1,2})\.jpg")


class _H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def translate_path(self, path):
        p = path.split("?", 1)[0]
        if p.startswith("/fonts/"):  # ไม่มีน้ำหนักที่ขอ → ใช้ Kanit ตัวหนาที่มีในเครื่อง
            want = P.FONT_DIR / Path(p).name
            if want.is_file():
                return str(want)
            for alt in ("Kanit-ExtraBold.ttf", "Kanit-Black.ttf", "Kanit-Bold.ttf", "Kanit-SemiBold.ttf", "Kanit-Medium.ttf", "Kanit-Regular.ttf"):
                if (P.FONT_DIR / alt).is_file():
                    return str(P.FONT_DIR / alt)
            return str(want)
        m = _TILE.fullmatch(p)
        if m:  # 🗺 ภาพแผนที่
            import mapfx as MX
            return str(MX.tile(*map(int, m.groups())))
        if p.startswith("/bg/"):  # ภาพพื้นของฉาก (แบบภาพ + ตัวเลข) — เสิร์ฟเฉพาะไฟล์ที่ลงทะเบียนไว้
            return _BG.get(p[4:], str(ROOT / "__none__"))
        if p.startswith("/node_modules/three/"):
            return str(ROOT / "vendor" / "three.module.min.js")
        return str(ROOT / p.lstrip("/"))

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


_srv = None
_srv_lock = threading.Lock()
_BG: dict[str, str] = {}
AUTO = True  # 🎬 โปรแกรมเลือกฉากกราฟิกเอง (เฉพาะประโยคที่มีปี/ตัวเลขจริง) · ใช้แบบภาพของฉาก + ตัวเลขทับ (บอสโอเค 20 ธ.ค.)


def _bg_url(path) -> str:
    """ลงทะเบียนภาพพื้น → url ในเซิร์ฟเวอร์ภายใน (ไม่เปิดไฟล์อื่นในเครื่อง)"""
    p = Path(path)
    k = hashlib.sha1(f"{p.resolve()}|{p.stat().st_mtime}".encode()).hexdigest()[:16] + p.suffix.lower()
    _BG[k] = str(p.resolve())
    return f"/bg/{k}"


def _server() -> int:
    global _srv
    with _srv_lock:
        if _srv is None:
            _H.extensions_map = {**_H.extensions_map, ".js": "text/javascript", ".mjs": "text/javascript", ".ttf": "font/ttf"}
            _srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H)
            threading.Thread(target=_srv.serve_forever, daemon=True).start()
        return _srv.server_address[1]


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _url(kind: str, data: dict, dur: float, portrait: bool = False, bg=None, bg2=None) -> str:
    """มีภาพพื้น (bg) → photo.html: ภาพของฉากเต็มจอ + ตัวเลข/ปีทับ · ไม่มี → scene.html (แผ่นเหล็ก 3D)"""
    if kind == "map":
        import mapfx as MX
        MX.tile(0, 0, 0)  # ตัดภาพแผนที่ให้เสร็จก่อนเปิดเบราว์เซอร์ (ครั้งแรกครั้งเดียว)
        bg = bg2 = None
    extra = {"bg": _bg_url(bg)} if bg and Path(bg).is_file() else {}
    if bg2 and Path(bg2).is_file():
        extra["bg2"] = _bg_url(bg2)
    d = base64.urlsafe_b64encode(json.dumps({**data, **extra, "kind": kind, "dur": dur}, ensure_ascii=False).encode()).decode().rstrip("=")
    page = "map.html" if kind == "map" else "photo.html" if extra or kind in PHOTO_ONLY else "scene.html"
    return f"http://127.0.0.1:{_server()}/{page}?aspect={'9:16' if portrait else '16:9'}&capture=1&d={d}"


async def _cdp_render(url: str, dur: float, out: Path | None, still: float | None, w: int, h: int, soft: float = 0) -> bytes | None:
    """soft = เพดานเวลาวาด (วิ): วัดความเร็ว 10 เฟรมแรก ช้าไป → ลดความละเอียดลง 2/3 · ยังไม่ทัน → เลิกทันที ไม่รอจนหมดเวลา"""
    import aiohttp
    exe = find_browser()
    if not exe:
        raise RuntimeError("ไม่พบเบราว์เซอร์ (Brave/Chrome/Edge) สำหรับวาดฉากกราฟิก")
    port = _free_port()
    prof = tempfile.mkdtemp(prefix="gfx3d-")
    proc = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={prof}",
                             "--no-first-run", "--no-default-browser-check", "--hide-scrollbars", "--mute-audio",
                             "--disable-extensions", "--disable-background-networking", "--disable-sync",
                             "--disable-component-update", "--ignore-gpu-blocklist", "--enable-webgl",
                             f"--window-size={w},{h}", "--force-device-scale-factor=1", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ff = None
    try:
        async with aiohttp.ClientSession() as http_:
            ws_url = None
            for _ in range(100):
                try:
                    async with http_.get(f"http://127.0.0.1:{port}/json/list") as r:
                        pages = [x for x in await r.json() if x.get("type") == "page"]
                    if pages:
                        ws_url = pages[0]["webSocketDebuggerUrl"]
                        break
                except Exception:
                    pass
                await asyncio.sleep(0.1)
            if not ws_url:
                raise RuntimeError("เปิดเบราว์เซอร์แบบซ่อนไม่ได้")
            async with http_.ws_connect(ws_url, max_msg_size=0) as ws:
                n = [0]

                async def call(method, **params):
                    n[0] += 1
                    mid = n[0]
                    await ws.send_json({"id": mid, "method": method, "params": params})
                    async for m in ws:
                        d = json.loads(m.data)
                        if d.get("id") == mid:
                            if "error" in d:
                                raise RuntimeError(f"{method}: {d['error'].get('message')}")
                            return d.get("result", {})
                    raise RuntimeError("เบราว์เซอร์ปิดไปก่อน")

                async def ev(expr, await_promise=False):
                    r = await call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=await_promise)
                    if r.get("exceptionDetails"):
                        raise RuntimeError(str(r["exceptionDetails"].get("exception", {}).get("description") or r["exceptionDetails"])[:300])
                    return (r.get("result") or {}).get("value")

                await call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False)
                await call("Page.enable")
                await call("Page.navigate", url=url)
                for _ in range(300):
                    try:
                        if await ev("window.READY === true && typeof window.seekTo === 'function'"):
                            break
                    except Exception:
                        pass
                    await asyncio.sleep(0.1)
                else:
                    raise RuntimeError("หน้าฉากกราฟิกโหลดไม่เสร็จ")
                await ev("Promise.all([document.fonts.load('800 60px Kanit'), document.fonts.load('700 60px Kanit')]).catch(() => 0).then(() => document.fonts.ready).then(() => true)", True)

                async def shot(t):
                    await ev(f"Promise.resolve(window.seekTo({t:.4f})).then(() => true)", True)
                    r = await call("Page.captureScreenshot", format="jpeg", quality=90, captureBeyondViewport=False)
                    return base64.b64decode(r["data"])

                if still is not None:
                    return await shot(still)
                frames = max(1, round(dur * FPS))
                await shot(0)
                if soft:
                    for k in (1.0, 2 / 3):
                        if k < 1:
                            await call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=k, mobile=False)
                            await ev(f"window.setScale && window.setScale({k}); true")
                        t0 = time.time()
                        for f in range(10):
                            await shot(dur * f / 10)
                        need = (time.time() - t0) / 10 * frames
                        if need <= soft:
                            break
                    else:
                        raise TimeoutError(f"ต้องใช้ราว {need:.0f} วิ เกินเพดาน {soft:.0f} วิ")
                ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(FPS),
                                       "-i", "-", "-vf", f"scale={w}:{h},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
                                       "-crf", "18", "-r", str(FPS), "-movflags", "+faststart", str(out)],
                                      stdin=subprocess.PIPE, stderr=subprocess.PIPE)
                for f in range(frames):
                    ff.stdin.write(await shot(f / FPS))
                ff.stdin.close()
                if ff.wait(timeout=120) != 0:
                    raise RuntimeError("ffmpeg: " + ff.stderr.read().decode(errors="replace")[-300:])
                return None
    finally:
        if ff and ff.poll() is None:
            ff.kill()
        proc.kill()
        try:
            proc.wait(timeout=10)
        except Exception:
            pass
        shutil.rmtree(prof, ignore_errors=True)


def _run(coro, cap: float):
    return asyncio.run(asyncio.wait_for(coro, timeout=cap))


def clean(g) -> dict | None:
    """ข้อมูลฉากกราฟิกจากหน้าตัดต่อ → รูปแบบที่ปลอดภัย (ตัดข้อความยาวเกิน) · เก็บธง auto (โปรแกรมเลือกเอง)"""
    r = _clean(g)
    if r and isinstance(g, dict) and g.get("auto"):
        r["auto"] = 1
    return r


def _clean(g) -> dict | None:
    if not isinstance(g, dict) or g.get("kind") not in KINDS:
        return None
    s = lambda v, n=40: str(v or "").strip()[:n]
    k = g["kind"]
    if k == "map":
        import mapfx as MX
        return MX.clean(g)
    if k == "timeline":
        items = [{"year": s(i.get("year"), 12), "name": s(i.get("name"), 24), "sub": s(i.get("sub"), 40)}
                 for i in (g.get("items") or [])[:4] if isinstance(i, dict) and (i.get("year") or i.get("name"))]
        return {"kind": k, "items": items, "title": s(g.get("title"))} if items else None
    if k == "bignum":
        return {"kind": k, "number": s(g.get("number"), 14), "unit": s(g.get("unit"), 20), "label": s(g.get("label")),
                "color": int(g.get("color") or 3) % 4} if s(g.get("number")) else None
    if k == "bars":
        items = [{"name": s(i.get("name"), 24), "value": s(i.get("value"), 14), "unit": s(i.get("unit"), 12)}
                 for i in (g.get("items") or [])[:4] if isinstance(i, dict) and i.get("name") and _re.search(r"\d", str(i.get("value") or ""))]
        return {"kind": k, "items": items, "title": s(g.get("title"))} if len(items) >= 2 else None
    if k == "ring":
        return {"kind": k, "number": s(g.get("number"), 8), "label": s(g.get("label")), "unit": s(g.get("unit"))} \
            if _re.search(r"\d", str(g.get("number") or "")) else None
    if k == "change":
        if not (_re.search(r"\d", str(g.get("from") or "")) and _re.search(r"\d", str(g.get("to") or ""))):
            return None
        return {"kind": k, "from": s(g.get("from"), 20), "to": s(g.get("to"), 20), "fromLabel": s(g.get("fromLabel"), 24),
                "toLabel": s(g.get("toLabel"), 24), "label": s(g.get("label"))}
    if k == "kinetic":
        return {"kind": k, "title": s(g.get("title"), 24), "sub": s(g.get("sub"), 30)} if s(g.get("title")) else None
    if k == "callout":
        pt = g.get("pt")
        pt = [round(min(1.0, max(0.0, float(v))), 3) for v in pt[:3]] if isinstance(pt, list) and len(pt) >= 3 else None
        r = {"kind": k, "name": s(g.get("name"), 24), "sub": s(g.get("sub"), 40)}
        if pt:
            r["pt"] = pt
        return r if r["name"] else None
    if k == "photo":
        return {"kind": k, "caption": s(g.get("caption"), 40), "tag": s(g.get("tag"), 14)}
    if k == "split":
        L, R = g.get("left") or {}, g.get("right") or {}
        if not (s(L.get("title")) and s(R.get("title"))):
            return None
        return {"kind": k, "left": {"title": s(L.get("title"), 20), "sub": s(L.get("sub"))},
                "right": {"title": s(R.get("title"), 20), "sub": s(R.get("sub"))}}
    if k == "versus":
        L, R = g.get("left") or {}, g.get("right") or {}
        if not (s(L.get("title")) and s(R.get("title"))):
            return None
        return {"kind": k, "left": {"title": s(L.get("title"), 24), "sub": s(L.get("sub"))},
                "right": {"title": s(R.get("title"), 24), "sub": s(R.get("sub"))}}
    return {"kind": k, "name": s(g.get("name"), 30), "sub": s(g.get("sub"), 50), "kicker": s(g.get("kicker"), 30),
            "tag": s(g.get("tag"), 12), "color": int(g.get("color") or 0) % 4} if s(g.get("name")) else None


def render(g: dict, dur: float, out: Path, cache: Path | None = None, w: int = 1920, h: int = 1080, bg=None, bg2=None, soft: float = 0) -> Path:
    """w < h = Shorts แนวตั้ง"""
    """วาดฉากกราฟิกยาว dur วิ → out (.mp4 ไม่มีเสียง) · เคยวาดแบบเดียวกันแล้วใช้ไฟล์เดิม"""
    g = clean(g)
    if not g:
        raise RuntimeError("ข้อมูลฉากกราฟิกไม่ครบ")
    dur = round(float(dur), 2)
    bgk = "|".join(f"{Path(b).resolve()}|{Path(b).stat().st_mtime}" for b in (bg, bg2) if b and Path(b).is_file())
    key = hashlib.sha1(json.dumps([g, dur, w, h, "m1" if g["kind"] == "map" else "v1", "" if g["kind"] == "map" else bgk], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
    if cache:
        hit = cache / f"gfx_{key}.mp4"
        if hit.is_file():
            shutil.copy(hit, out)
            return out
    t0 = time.time()
    tmp = out.with_name(out.stem + ".part.mp4")
    if soft and soft < 3:
        raise TimeoutError("ใช้เวลาวาดแผนที่ครบเพดานของคลิปนี้แล้ว")
    _run(_cdp_render(_url(g["kind"], g, dur, h > w, bg, bg2), dur, tmp, None, w, h, soft), soft + 25 if soft else RENDER_CAP)
    tmp.replace(out)
    print(f"⏱ 🎬 วาดฉากกราฟิก ({KINDS[g['kind']]} {dur:.1f} วิ) {time.time() - t0:.1f} วิ")
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        shutil.copy(out, cache / f"gfx_{key}.mp4")
    return out


def preview(g: dict, dur: float = 6.0, portrait: bool = False, bg=None, bg2=None) -> bytes:
    """ภาพตัวอย่าง 1 ภาพ (ตอนฉากขึ้นครบ) ให้ดูในหน้าตัดต่อก่อนทำวิดีโอ · ~3-6 วิ"""
    g = clean(g)
    if not g:
        raise RuntimeError("ข้อมูลฉากกราฟิกไม่ครบ")
    w, h = (1080, 1920) if portrait else (1920, 1080)
    return _run(_cdp_render(_url(g["kind"], g, dur, portrait, bg, bg2), dur, None, dur * 0.82, w, h), 60)


# ───────── 🤖 เลือกฉากที่ควรเป็นกราฟิกให้เอง (บอสให้บทมา → โปรแกรมทำแอนิเมชันให้ฉากที่มีปี/ตัวเลข/เปรียบเทียบ) ─────────
import re as _re

_UNITS = r"(ตอน|ปี|ครั้ง|คน|ล้าน|พันล้าน|แสน|หมื่น|พัน|ชิ้น|ประเทศ|เมือง|กิโลเมตร|กิโล|เมตร|ฟุต|ตัว|ลำ|เปอร์เซ็นต์|%|องศา|ชั่วโมง|นาที|วัน|เดือน|บาท|ดอลลาร์|ตัน|เท่า)"


def _guess_one(t: str) -> dict | None:
    years = list(dict.fromkeys(_re.findall(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)", t)))
    if len(years) >= 2:
        return {"kind": "timeline", "items": [{"year": y, "name": "", "sub": ""} for y in years[:4]], "title": ""}
    m = _re.search(r"(?<![\d.])(\d[\d,]*(?:\.\d+)?)\s*(%|เปอร์เซ็นต์)", t)
    if m:
        return {"kind": "ring", "number": m.group(1), "label": "", "unit": ""}
    m = _re.search(r"จาก\D{0,12}?(\d[\d,]*(?:\.\d+)?)\s*(\S{0,10}?)\s*(?:เป็น|เหลือ|ขึ้นเป็น|เพิ่มเป็น|ลดเหลือ)\D{0,6}?(\d[\d,]*(?:\.\d+)?)\s*(\S{0,10})", t)
    if m:
        u = m.group(4) if _re.fullmatch(_UNITS, m.group(4) or "") else ""
        return {"kind": "change", "from": f"{m.group(1)} {u}".strip(), "to": f"{m.group(3)} {u}".strip(), "fromLabel": "", "toLabel": "", "label": ""}
    m = _re.search(r"(?<![\d.])(\d[\d,]*(?:\.\d+)?)\s*" + _UNITS, t)
    if m and not _re.fullmatch(r"1[5-9]\d\d|20\d\d", m.group(1)):
        return {"kind": "bignum", "number": m.group(1), "unit": m.group(2), "label": ""}
    return None


def locate(img, name: str) -> list[float] | None:
    """🎯 ให้ Gemini ดูภาพแล้วบอกว่า "name" อยู่ตรงไหน → [x, y, รัศมี] (0..1 ของภาพ) · ไม่เจอ/ไม่มีคีย์ → None · เพดาน 25 วิ"""
    import os
    if not os.environ.get("GEMINI_API_KEY") or not img or not Path(img).is_file():
        return None
    try:
        import io
        from PIL import Image
        im = Image.open(img).convert("RGB")
        im.thumbnail((768, 768))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
        part = {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}
        prompt = (f'ในภาพนี้ "{name}" อยู่ตรงไหน ตอบ JSON อย่างเดียว: {{"found":true,"box_2d":[ymin,xmin,ymax,xmax]}} '
                  '(ค่า 0-1000 ตามขนาดภาพ) · ไม่เห็นในภาพ/ไม่แน่ใจ ตอบ {"found":false}')
        txt = P.run_cap(25, P._ask_gemini_core, prompt, [part], True)
        d = P._parse_json(txt)
        b = d.get("box_2d") if d.get("found") else None
        if not (isinstance(b, list) and len(b) == 4):
            return None
        y0, x0, y1, x1 = [min(1000.0, max(0.0, float(v))) / 1000 for v in b]
        if x1 - x0 < 0.03 or y1 - y0 < 0.03:
            return None
        return [round((x0 + x1) / 2, 3), round((y0 + y1) / 2, 3), round(min(0.45, max(x1 - x0, y1 - y0) * 0.6), 3)]
    except Exception as e:
        print("หาตำแหน่งในภาพไม่ได้:", str(e)[-120:])
        return None


def _grounded(g: dict, t: str) -> bool:
    """🛡 กราฟิกที่โปรแกรมเลือกเองต้องมีตัวเลขจากประโยคจริง (กัน AI เลือกฉากไม่มีข้อมูลแล้วได้แผ่นเปล่า/ชื่อเกมโผล่มาเฉยๆ)
    เลือกเองได้แค่ timeline (ปี ≥2 ที่อยู่ในประโยค) กับ bignum (ตัวเลขที่อยู่ในประโยค) · versus/card ให้บอสใส่เองในหน้าตัดต่อ"""
    digits = lambda v: _re.sub(r"[^\d]", "", str(v or ""))
    tn = digits(t) and _re.sub(r"[,\s]", "", t)
    if g["kind"] == "timeline":
        ys = [digits(i.get("year")) for i in g.get("items") or []]
        return len([y for y in ys if y and y in tn]) >= 2
    if g["kind"] in ("bignum", "ring"):
        d = digits(g.get("number"))
        return bool(d) and d in (tn or "") and (g["kind"] == "bignum" or "%" in t or "เปอร์เซ็นต์" in t)
    if g["kind"] == "change":
        a, b = digits(g.get("from")), digits(g.get("to"))
        return bool(a and b and a != b) and a in (tn or "") and b in (tn or "")
    sq = lambda v: _re.sub(r"\s+", "", str(v or ""))
    T_ = sq(t)
    inn = lambda v: bool(sq(v)) and sq(v) in T_
    if g["kind"] == "kinetic":
        return inn(g.get("title")) and (not g.get("sub") or inn(g.get("sub")))
    if g["kind"] == "callout":
        return inn(g.get("name"))
    if g["kind"] == "photo":
        return not g.get("caption") or inn(g.get("caption"))
    if g["kind"] == "split":
        return inn((g.get("left") or {}).get("title")) and inn((g.get("right") or {}).get("title"))
    if g["kind"] == "bars":
        vs = [digits(i.get("value")) for i in g.get("items") or []]
        return len(vs) >= 2 and all(v and v in (tn or "") for v in vs)
    return False


def _with_maps(picks: dict[int, dict], maps: dict[int, dict], max_n: int) -> dict[int, dict]:
    """รวมฉากแผนที่กับกราฟิกอื่น: แผนที่มาก่อน · ไม่ติดกัน · รวมกันไม่เกิน max_n+1 ฉาก"""
    out = dict(maps)
    for i in sorted(picks):
        if len(out) >= max_n + 1 or any(abs(i - j) < 2 for j in out):
            continue
        out[i] = picks[i]
    return dict(sorted(out.items()))


def auto_pick(texts: list[str], provider: str = "", max_n: int = 4, skip_first: bool = True) -> dict[int, dict]:
    """กราฟิกตัวเลข + 🗺 แผนที่ (ถาม AI พร้อมกัน ไม่เพิ่มเวลารอ)"""
    from concurrent.futures import ThreadPoolExecutor
    import mapfx as MX
    ex = ThreadPoolExecutor(1)
    fm = ex.submit(MX.pick, texts, provider, 1 if len(texts) <= 12 else 2)
    ex.shutdown(wait=False)
    picks = _auto_nums(texts, provider, max_n, skip_first)
    try:
        maps = fm.result(timeout=45)
    except Exception as e:
        print("🗺 เลือกฉากแผนที่ไม่ได้:", str(e)[-120:])
        maps = {}
    return _with_maps(picks, maps, max_n) if maps else picks


def _auto_nums(texts: list[str], provider: str = "", max_n: int = 4, skip_first: bool = True) -> dict[int, dict]:
    """คืน {ลำดับประโยค: ข้อมูลฉากกราฟิก} ไม่เกิน max_n ฉาก ไม่ติดกัน · มี AI (Gemini/Claude) ให้ AI เลือกและเขียนข้อความสั้นๆ
    ไม่มี AI / AI ตอบไม่ได้ → เลือกจากประโยคที่มีปี 2 ปีขึ้นไป หรือตัวเลข+หน่วย · ใช้เวลา AI ~5-15 วิ (เพดาน 40 วิ)"""
    n = len(texts)
    if not n or max_n <= 0:
        return {}
    picks: dict[int, dict] = {}
    if provider in ("gemini", "claude"):
        lines = "\n".join(f"{i}: {str(t)[:220]}" for i, t in enumerate(texts))
        prompt = (f"บทคลิป YouTube ภาษาไทย (ลำดับ: ประโยค)\n{lines}\n\n"
                  f"เลือกประโยคที่ควรแสดงเป็นอินโฟกราฟิกแทนภาพ ไม่เกิน {max_n} ประโยค (ไม่เลือกประโยค 0 ไม่เลือกติดกัน) "
                  "เลือกเฉพาะประโยคที่มีตัวเลขเขียนอยู่ในประโยคจริงๆ: ปีตั้งแต่ 2 ปีขึ้นไปเรียงเหตุการณ์ (timeline) · ตัวเลขเด่นน่าทึ่ง เช่น จำนวน ราคา สถิติ (bignum) "
                  "· เปอร์เซ็นต์ (ring) · ตัวเลขเปลี่ยนจาก X เป็น Y (change) · เทียบตัวเลข 2-4 อย่างในประโยคเดียว (bars) "
                  "· ประโยคไคลแมกซ์/หักมุม 1-2 ประโยคต่อคลิป: ดึงคำสำคัญสั้นๆ จากประโยค (kinetic) "
                  "· พูดถึงตัวละคร/สิ่งของ/คนที่น่าจะเห็นในภาพครั้งแรก (callout: name = ชื่อนั้นตามที่เขียนในประโยค) "
                  "· เทียบ 2 สิ่งชัดๆ เช่น A หรือ B, A ต่างจาก B (split: title ซ้าย/ขวา = คำในประโยค) "
                  "· พูดถึงของอีกชิ้นที่ควรโชว์ภาพเพิ่ม (photo: caption = วลีจากประโยค) "
                  "ข้อความทุกช่องต้องเป็นคำที่มีอยู่ในประโยคนั้นจริง "
                  "ประโยคที่ไม่มีตัวเลขห้ามเลือก · ไม่มีประโยคไหนเข้าเกณฑ์ ตอบ picks ว่าง\n"
                  "ข้อความในกราฟิกต้องสั้น ภาษาไทย ตรงตามบท ห้ามแต่งข้อมูลเพิ่ม\n"
                  'ตอบเป็น JSON อย่างเดียว: {"picks":[{"i":3,"kind":"timeline","items":[{"year":"1982","name":"…","sub":"…"}],"title":"…"},'
                  '{"i":7,"kind":"bignum","number":"44","unit":"ตอน","label":"…"},'
                  '{"i":9,"kind":"ring","number":"70","label":"…","unit":"…"},'
                  '{"i":11,"kind":"change","from":"1,500 บาท","to":"2,400 บาท","fromLabel":"ปี 2020","toLabel":"ปี 2026","label":"…"},'
                  '{"i":13,"kind":"bars","title":"…","items":[{"name":"…","value":"120","unit":"ล้าน"},{"name":"…","value":"85","unit":"ล้าน"}]},'
                  '{"i":15,"kind":"kinetic","title":"ถอดออกจากร้าน","sub":"ภายใน 24 ชม."},'
                  '{"i":17,"kind":"callout","name":"Depresso","sub":"…"},'
                  '{"i":19,"kind":"split","left":{"title":"คืนเงิน","sub":"…"},"right":{"title":"แจกเกมฟรี","sub":"…"}},'
                  '{"i":21,"kind":"photo","caption":"…","tag":"…"}]}')
        try:
            if provider == "gemini" and P.gemini_down():
                raise RuntimeError("Gemini เพิ่งล่ม ไม่รอซ้ำ")
            txt = P.run_cap(40, P.ask_ai, provider, prompt)
            for p_ in (P._parse_json(txt).get("picks") or []):
                try:
                    i = int(p_.get("i"))
                except (TypeError, ValueError):
                    continue
                g = clean(p_)
                if g and 0 <= i < n and not (skip_first and i == 0) and _grounded(g, str(texts[i])):
                    picks[i] = g
        except Exception as e:
            print("AI เลือกฉากกราฟิกไม่ได้ ใช้แบบเดาจากตัวเลขแทน:", str(e)[-150:])
    if not picks:
        for i, t in enumerate(texts):
            if skip_first and i == 0:
                continue
            g = _guess_one(str(t))
            if g:
                picks[i] = clean(g)
    for i, g in list(picks.items()):  # "ปี 1957 …" = บอกปี ไม่ใช่จำนวน (เคยขึ้น "1,957 ปี")
        if g and g.get("kind") == "bignum" and _re.fullmatch(r"(1[4-9]|2[0-5])\d\d", str(g.get("number") or "").replace(",", "").strip()) \
                and _re.search(r"(ปี|ค\.ศ\.|พ\.ศ\.|คริสต์ศักราช|[ก-๙]คม|[ก-๙]ยน|กุมภาพันธ์)\s*" + str(g["number"]).replace(",", ""), str(texts[i])):
            picks.pop(i)
    out: dict[int, dict] = {}
    for g in picks.values():
        if g:
            g["auto"] = 1
    for i in sorted(picks):  # ไม่ติดกัน · ไม่เกิน max_n · กระจายทั้งคลิป (timeline ก่อน)
        if len(out) >= max_n or any(abs(i - j) < 2 for j in out) or not picks[i]:
            continue
        out[i] = picks[i]
    return out
