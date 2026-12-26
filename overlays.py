"""✨ ใส่ตัวหนังสือ / สติกเกอร์ / เสียงเอฟเฟกต์ ตรงเวลาที่บอสเลือก ลงคลิปที่ตัดเสร็จแล้ว (แก้จากมือถือ แทน CapCut)
ทำจากไฟล์ก่อนใส่ (final_base.mp4) ทุกครั้ง → ลบ/แก้ของที่ใส่ไปแล้วได้ ไม่ซ้อนกันเอง
สติกเกอร์: Twemoji (CC BY 4.0 · © Twitter/X และผู้ร่วมพัฒนา) — ต้องใส่เครดิตในคำอธิบายคลิป"""
from __future__ import annotations

import shutil
from pathlib import Path

import pipeline as P

EMOJI_DIR = Path(__file__).parent / "static" / "emoji"
EMOJI = {  # ชื่อไฟล์ → ป้ายในหน้าเว็บ
    "1f631": "😱", "1f92f": "🤯", "1f602": "😂", "1f525": "🔥", "2753": "❓", "2757": "❗",
    "1f480": "💀", "1f440": "👀", "1f60d": "😍", "1f4af": "💯", "26a1": "⚡", "1f914": "🤔",
}
CREDIT = "สติกเกอร์อีโมจิ: Twemoji (CC BY 4.0) https://github.com/jdecked/twemoji"
TEXT_STYLES = {  # สีตัวหนังสือ, สีขอบ
    "white": ("FFFFFF", "000000"), "yellow": ("FFD43B", "000000"), "pink": ("FF4FA3", "FFFFFF"), "red": ("FF3B3B", "FFFFFF"),
}
MAX_ITEMS = 220
SFX_DIR: Path | None = None  # เสียงฉากที่โปรแกรมโหลดมา (app.py ตั้งให้)


def clean(items: list) -> list[dict]:
    """ตรวจ/จำกัดค่าที่ส่งมาจากหน้าเว็บ"""
    import graphics as G
    out = []
    for it in (items or [])[:MAX_ITEMS]:
        try:
            kind = it.get("kind")
            t = max(0.0, float(it.get("t") or 0))
            d = max(0.5, min(10.0, float(it.get("d") or 2.5)))
            pos = it.get("pos") if it.get("pos") in ("top", "mid", "bottom", "tl", "tr", "bl", "br") else "mid"
            if kind == "text":
                txt = str(it.get("text") or "").strip()[:80]
                if not txt:
                    continue
                out.append({"kind": "text", "t": round(t, 2), "d": d, "pos": pos, "text": txt,
                            "color": it.get("color") if it.get("color") in TEXT_STYLES else "white"})
            elif kind == "sticker" and str(it.get("emoji")) in EMOJI:
                out.append({"kind": "sticker", "t": round(t, 2), "d": d, "pos": pos, "emoji": str(it["emoji"])})
            elif kind == "motion":  # ✨ กราฟิกโมชั่น
                import mograph as MG
                m = MG.clean(it)
                if not m:
                    continue
                x = {"kind": "motion", "t": round(t, 2), "d": d, **m, "snd": it.get("snd") is not False}
                if it.get("mg"):
                    x["mg"] = True
                if it.get("pro"):  # เสียงเปิดบทชุดใหม่
                    x["pro"] = True
                if str(it.get("no") or "").isdigit():
                    x["no"] = int(it["no"])
                out.append(x)
            elif kind == "sfx" and str(it.get("fx")) in G.FX_NAMES:
                out.append({"kind": "sfx", "t": round(t, 2), "d": d, "fx": str(it["fx"])})
            elif kind == "sfx" and amb_file(str(it.get("fx") or ""), None):  # 🔊 เสียงบรรยากาศ/ไฟล์ในคลัง คลอยาวเท่าฉาก
                x = {"kind": "sfx", "t": round(t, 2), "d": round(max(0.5, min(60.0, float(it.get("d") or 4))), 2),
                     "fx": str(it["fx"]), "vol": round(max(0.05, min(1.5, float(it.get("vol") or 0.5))), 2)}
                if it.get("auto"):
                    x["auto"] = True
                if isinstance(it.get("si"), list):
                    x["si"] = [int(v) for v in it["si"][:60]]
                out.append(x)
        except (TypeError, ValueError):
            continue
    return sorted(out, key=lambda x: x["t"])


def amb_file(ref: str, workdir: Path | None) -> Path | None:
    """"file:<ชื่อในคลังเสียง>" · "amb:<เสียงในโปรแกรม>" · "lib:amb/…" → ไฟล์ (workdir=None = เช็กว่ามีจริง คืน Path เปล่าได้)"""
    import graphics as G
    if ref.startswith("file:") and SFX_DIR:
        n = ref[5:]
        f = SFX_DIR / n
        return f if n and "/" not in n and "\\" not in n and not n.startswith(".") and f.is_file() else None
    if ref.startswith("amb:") and ref[4:] in G.AMB:
        if workdir is None:
            return Path("amb")
        workdir.mkdir(parents=True, exist_ok=True)
        f = G.make_amb(workdir, ref[4:])
        return Path(f) if f else None
    if ref.startswith("lib:"):
        import sfxlib as SL
        return SL.path(ref)
    return None


def sfx_file(name: str, workdir: Path) -> Path | None:
    """เสียงเอฟเฟกต์: ใช้คลังเสียงของบอสก่อน (ถ้ามีเสียงแทนชื่อนี้) ไม่งั้นเสียงที่โปรแกรมสร้างเอง"""
    import graphics as G
    try:
        import sfxlib as SL
        f = SL.substitute(name)
        if f and Path(f).is_file():
            return Path(f)
    except Exception:
        pass
    workdir.mkdir(parents=True, exist_ok=True)
    got = G.make_sfx(workdir).get(name)
    return Path(got[0]) if got else None


def _xy(pos: str, W: int, H: int, size: int) -> tuple[int, int]:
    m = int(min(W, H) * 0.06)
    return {
        "top": ((W - size) // 2, m), "mid": ((W - size) // 2, (H - size) // 2), "bottom": ((W - size) // 2, H - size - int(H * 0.2)),
        "tl": (m, m), "tr": (W - size - m, m), "bl": (m, H - size - int(H * 0.2)), "br": (W - size - m, H - size - int(H * 0.2)),
    }[pos]


def apply(base: Path, items: list[dict], out: Path, workdir: Path, progress=lambda p, m: None) -> Path:
    """ใส่ของทั้งหมดลง base → out (เข้ารหัสใหม่ 1 รอบ · มีแค่เสียง = ไม่เข้ารหัสภาพใหม่)"""
    import graphics as G
    workdir.mkdir(parents=True, exist_ok=True)
    info = P.probe(base)
    W, H, dur = int(info["width"]), int(info["height"]), float(info["duration"])
    items = [x for x in items if x["t"] < dur]
    texts = [x for x in items if x["kind"] == "text"]
    motions = [x for x in items if x["kind"] == "motion"]
    stks = [x for x in items if x["kind"] == "sticker" and (EMOJI_DIR / f"{x['emoji']}.png").is_file()]
    fxs = [(x, sfx_file(x["fx"], workdir) if x["fx"] in G.FX_NAMES else amb_file(x["fx"], workdir))
           for x in items if x["kind"] == "sfx"]
    fxs = [(x, f) for x, f in fxs if f]
    for x in motions:  # เสียงฟิ้วเบาๆ เฉพาะเปิดบท/เทียบสองฝั่ง
        if x.get("snd", True) and x["style"] in ("chapter", "versus"):
            if x.get("pro"):  # 🎬 ลมเข้า→ตุบลึกนุ่ม ให้จังหวะตุบตรงตอนชื่อบทขึ้น
                import sfxpro as SP
                got = SP.pick("chapter" if x["style"] == "chapter" else "whoosh", int(x["t"]))
                if got:
                    fxs.append(({"t": max(0.0, x["t"] - 0.4), "d": 3, "fx": "whoosh", "g": round(got[1], 2)}, got[0]))
                    continue
            f = sfx_file("whoosh", workdir)
            if f:
                fxs.append(({"t": x["t"], "d": 1, "fx": "whoosh", "low": True}, f))
    if not items:
        shutil.copy(base, out)
        return out
    inputs, vchain, achain = ["-i", str(base)], "", ""
    last = "[0:v]"
    size = int(min(W, H) * 0.22)
    for k, x in enumerate(stks):  # สติกเกอร์: เด้งเข้า (ขยาย 0→110→100%) แล้วหายตอนครบเวลา
        n_ = inputs.count("-i")
        inputs += ["-loop", "1", "-framerate", "30", "-t", f"{x['d']:.2f}", "-i", str(EMOJI_DIR / f"{x['emoji']}.png")]
        px, py = _xy(x["pos"], W, H, size)
        vchain += (f"[{n_}:v]format=rgba,scale={size}:{size},fade=in:st=0:d=0.12:alpha=1,"
                   f"fade=out:st={max(0.1, x['d'] - 0.2):.2f}:d=0.2:alpha=1,setpts=PTS+{x['t']:.3f}/TB[s{k}];"
                   f"{last}[s{k}]overlay={px}:{py}:eof_action=pass:format=auto[v{k}];")
        last = f"[v{k}]"
    if texts or motions:  # ตัวหนังสือ: ตัวหนาขอบดำหนา เด้งเข้า
        a = P.Ass(W, H)
        font = P.thai_font()
        fs = int(H * 0.075)
        for x in texts:
            fc, oc = TEXT_STYLES[x["color"]]
            an, px, py = {"top": (8, W // 2, int(H * 0.08)), "mid": (5, W // 2, H // 2), "bottom": (2, W // 2, int(H * 0.80)),
                          "tl": (7, int(W * 0.05), int(H * 0.08)), "tr": (9, int(W * 0.95), int(H * 0.08)),
                          "bl": (1, int(W * 0.05), int(H * 0.80)), "br": (3, int(W * 0.95), int(H * 0.80))}[x["pos"]]
            tag = (f"\\an{an}\\pos({px},{py})\\fn{font}\\fs{fs}\\b1\\bord{max(4, fs // 9)}\\shad3\\1c{G._c(fc)}\\3c{G._c(oc)}"
                   f"\\4c{G._c('000000')}\\4a&H60&\\fscx40\\fscy40\\t(0,150,\\fscx110\\fscy110)\\t(150,250,\\fscx100\\fscy100)\\fad(0,150)")
            a.add("Sub", x["t"], x["t"] + x["d"], x["text"], tag)
        if motions:
            import mograph as MG
            for x in motions:
                try:
                    MG.draw(a, {**x, "d": min(x["d"], dur - x["t"])}, W, H)
                except Exception as e:
                    print("✨ วาดกราฟิกโมชั่นไม่ได้:", x.get("style"), str(e)[-120:])
        ap = workdir / "overlay.ass"
        a.write(ap)
        vchain += f"{last}{P.ass_filter(ap.name)}[vt];"
        last = "[vt]"
    amap = "0:a"
    if fxs:  # เสียงเอฟเฟกต์: เบากว่าเสียงพากย์เสมอ (เสียงคลิปเดิมไม่ถูกลด)
        parts = []
        for k, (x, f) in enumerate(fxs):
            n_ = inputs.count("-i")
            ms = int(x["t"] * 1000)
            if x["fx"] not in G.FX_NAMES:  # คลอยาวเท่าฉาก วนถ้าสั้น เฟดหัวท้าย · เสียงในโปรแกรม -26 LUFS / คลัง -24 → ยกให้เท่า -20
                d_ = min(x["d"], dur - x["t"])
                g = x.get("vol", 0.5) * (2.0 if x["fx"].startswith("amb:") else 1.6 if x["fx"].startswith("lib:") else 1.0)
                fo = min(0.8, d_ / 3)
                inputs += ["-stream_loop", "-1", "-t", f"{d_:.2f}", "-i", str(f)]
                achain += (f"[{n_}:a]aresample=44100,aformat=channel_layouts=stereo,volume={g:.3f},"
                           f"afade=t=in:st=0:d={min(0.5, d_ / 3):.2f},afade=t=out:st={d_ - fo:.2f}:d={fo:.2f},"
                           f"adelay={ms}|{ms}[f{k}];")
                parts.append(f"[f{k}]")
                continue
            inputs += ["-i", str(f)]
            achain += f"[{n_}:a]aresample=44100,aformat=channel_layouts=stereo,volume={x.get('g') or (0.22 if x.get('low') else 0.45)},adelay={ms}|{ms}[f{k}];"
            parts.append(f"[f{k}]")
        achain += (f"[0:a]aresample=44100,aformat=channel_layouts=stereo[a0];[a0]{''.join(parts)}"
                   f"amix=inputs={len(parts) + 1}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95[ao];")
        amap = "[ao]"
    visual = bool(stks or texts or motions)
    fc = (vchain + achain).rstrip(";")
    cmd = ["ffmpeg", "-y", "-hide_banner", *inputs]
    if fc:
        cmd += ["-filter_complex", fc]
    cmd += ["-map", last if visual else "0:v", "-map", amap]
    progress(10, "ใส่ตัวหนังสือ/สติกเกอร์/เสียงลงคลิป")
    tail = [*P.FINAL_AUDIO, "-t", f"{dur:.3f}", "-movflags", "+faststart", str(out)]
    if not visual:
        P.run(cmd + ["-c:v", "copy"] + tail, cwd=workdir)
        return out
    done = False
    if P._has_nvenc():
        try:
            P.run(cmd + P._final_video_args(True) + tail, cwd=workdir)
            done = True
        except RuntimeError as e:
            print("เข้ารหัสด้วยการ์ดจอไม่ได้ ใช้ CPU แทน:", str(e)[-200:])
    if not done:
        P.run(cmd + P._final_video_args(False) + tail, cwd=workdir)
    return out
