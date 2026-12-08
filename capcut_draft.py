"""🎬 ส่งออกช็อตลิสต์ (โหมดคลิปยาว) เป็น "โปรเจกต์ CapCut" — เปิด CapCut แล้วเจอไทม์ไลน์ที่วางไว้ให้แล้ว:
แทร็กภาพ (ภาพจริงที่หาเจอ หรือการ์ดบอกว่าช็อตนี้ควรใส่อะไร) · แทร็กซับ (ตรงบททุกคำ) · แทร็กเสียงพากย์
โครงไฟล์ลอกจากโปรเจกต์ตัวอย่างของ CapCut 10 (capcut_template.json — ลบข้อมูลเครื่อง/ที่อยู่ไฟล์ออกแล้ว)"""
from __future__ import annotations

import copy
import glob
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

TPL = json.loads((Path(__file__).with_name("capcut_template.json")).read_text(encoding="utf-8"))
US = 1_000_000  # CapCut นับเวลาเป็นไมโครวินาที
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
W, H = 1920, 1080


def _id() -> str:
    return str(uuid.uuid4()).upper()


def drafts_root() -> Path | None:
    """โฟลเดอร์โปรเจกต์ของ CapCut บน Windows (ไม่มี = ไม่ได้ติดตั้ง / ไม่ใช่ Windows)"""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    p = Path(base) / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft"
    return p if p.is_dir() else None


def _font() -> str:
    """ฟอนต์เริ่มต้นของ CapCut ที่ติดตั้งในเครื่อง (ไม่เจอ = ปล่อยว่าง ให้ CapCut เลือกเอง)"""
    base = os.environ.get("LOCALAPPDATA") or ""
    hits = sorted(glob.glob(os.path.join(base, "CapCut", "Apps", "*", "Resources", "Font", "SystemFont", "en.ttf")))
    return hits[-1].replace("\\", "/") if hits else ""


def _clean(t: str) -> str:
    t = re.sub(r"[\U00010000-\U0010FFFF☀-➿️]", "", t or "")  # อีโมจิ → CapCut แสดงเป็นกล่อง
    return re.sub(r"[ \t]+", " ", t).strip()


def _extras(kind: str, mats: dict) -> list[str]:
    ids = []
    for k in TPL["refs"][kind]:
        x = copy.deepcopy(TPL["extras"][k])
        x["id"] = _id()
        mats[k].append(x)
        ids.append(x["id"])
    return ids


def _seg(kind: str, mid: str, start: int, dur: int, mats: dict, src: bool = True, **kw) -> dict:
    s = copy.deepcopy(TPL["seg"][kind])
    s.update(id=_id(), material_id=mid, target_timerange={"start": start, "duration": dur},
             source_timerange={"start": 0, "duration": dur} if src else None,
             extra_material_refs=_extras(kind, mats))
    s.update(kw)
    return s


def _probe(p: Path) -> dict:
    import pipeline as P
    info = P.probe(p)
    return {"duration": float(info.get("duration") or 0) or 5.0,
            "width": int(info.get("width") or W), "height": int(info.get("height") or H)}


def _cover16x9(src: Path, out: Path) -> None:
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    ImageOps.fit(im, (W, H), Image.LANCZOS, centering=(0.5, 0.4)).save(out, quality=90)


def shot_card(out: Path, n: int, s: dict, title: str = "") -> None:
    """การ์ดบอกว่าช็อตนี้ควรใส่อะไร (ใช้แทนภาพที่หาไม่เจอ — ลากภาพจริงมาทับในแทร็กนี้ได้เลย)"""
    from PIL import Image, ImageDraw

    import pipeline as P
    im = Image.new("RGB", (W, H), (21, 22, 28))
    d = ImageDraw.Draw(im)
    col = {"clip": (77, 154, 255), "photo": (255, 212, 59), "graphic": (255, 122, 182)}.get(s.get("type", ""), (230, 230, 230))
    kind = {"clip": "คลิป", "photo": "ภาพ", "graphic": "กราฟิก"}.get(s.get("type", ""), "")

    from PIL import ImageFont
    ff = P.thai_font_file(True)

    def font(sz):
        try:
            return ImageFont.truetype(ff, sz) if ff else ImageFont.load_default(sz)
        except Exception:
            return ImageFont.load_default()
    d.text((70, 60), f"ช็อต {n}", font=font(64), fill=(255, 255, 255))
    if s.get("chapter"):
        d.text((W - 70, 70), _clean(s["chapter"])[:40], font=font(38), fill=(255, 197, 49), anchor="ra")
    show = _clean(s.get("show") or "ใส่ภาพ/คลิปที่เกี่ยวกับประโยคนี้")
    d.text((W // 2, int(H * 0.40)), (f"[{kind}] " if kind else "") + show[:48], font=font(70), fill=col, anchor="mm")
    if s.get("search"):
        d.text((W // 2, int(H * 0.53)), "ค้นหา: " + _clean(s["search"])[:70], font=font(40), fill=(176, 176, 176), anchor="mm")
    if s.get("onscreen"):
        d.text((W // 2, int(H * 0.62)), "ข้อความบนจอ: " + _clean(s["onscreen"])[:50], font=font(40), fill=(255, 197, 49), anchor="mm")
    im.save(out, quality=88)


def build(shots: list[dict], audio: Path, total: float, name: str, root: Path,
          images: dict[int, Path] | None = None, title: str = "", progress=lambda p, m: None) -> Path:
    """สร้างโฟลเดอร์โปรเจกต์ CapCut ใน root · images = {ลำดับช็อต (0..): ไฟล์ภาพที่หาเจอ}"""
    images = images or {}
    body = [s for s in shots if not s.get("head")]
    if not body:
        raise RuntimeError("ไม่มีช็อต")
    safe = re.sub(r'[\\/:*?"<>|]', "", name).strip()[:60] or "คลิปยาว"
    folder, k = root / safe, 2
    while folder.exists():
        folder, k = root / f"{safe} ({k})", k + 1
    media = folder / "media"
    media.mkdir(parents=True)

    content = copy.deepcopy(TPL["content"])
    content["id"] = _id()
    mats = content["materials"]
    T = int(round(total * US))

    # 1) แทร็กภาพ: ช็อตต่อกันไม่มีช่องว่าง (ช็อตแรกเริ่ม 0 · ช็อตสุดท้ายยาวถึงจบเสียง)
    vtrack = copy.deepcopy(TPL["tracks"]["video"])
    vtrack.update(id=_id(), segments=[])
    starts = [0] + [int(round(s["start"] * US)) for s in body[1:]] + [T]
    for i, s in enumerate(body):
        a, b = starts[i], max(starts[i + 1], starts[i] + 100_000)
        progress(20 + 60 * i / len(body), f"วางช็อต {i + 1}/{len(body)} ลงไทม์ไลน์")
        src = images.get(i)
        if src and src.suffix.lower() in VIDEO_EXT:  # 🎬 คลิปของบอส: ปิดเสียงคลิป · สั้นกว่าช็อต = เล่นวนจนเต็มช็อต
            try:
                clip = media / f"shot_{i + 1:03}{src.suffix.lower()}"
                shutil.copy(src, clip)
                info = _probe(clip)
                cd = max(200_000, int(info["duration"] * US))
                m = copy.deepcopy(TPL["mat"]["photo"])
                m.update(id=_id(), type="video", duration=cd, path=str(clip).replace("\\", "/"), material_name=clip.name,
                         width=info["width"], height=info["height"], has_audio=True)
                mats["videos"].append(m)
                t = a
                while t < b:
                    seg_d = min(cd, b - t)
                    vtrack["segments"].append(_seg("video", m["id"], t, seg_d, mats, render_index=0, track_render_index=0,
                                                   volume=0.0, last_nonzero_volume=1.0))
                    t += seg_d
                continue
            except Exception as e:
                print("ใส่คลิปของบอสไม่ได้ ใช้การ์ดแทน:", e)
                src = None
        pic = media / f"shot_{i + 1:03}.jpg"
        try:
            if src:
                _cover16x9(src, pic)
            else:
                shot_card(pic, i + 1, s, title)
        except Exception as e:
            print("ทำภาพช็อตไม่ได้:", e)
            shot_card(pic, i + 1, s, title)
        m = copy.deepcopy(TPL["mat"]["photo"])
        m.update(id=_id(), path=str(pic).replace("\\", "/"), material_name=pic.name, width=W, height=H)
        mats["videos"].append(m)
        vtrack["segments"].append(_seg("video", m["id"], a, b - a, mats, render_index=0, track_render_index=0))

    # 2) แทร็กซับ: ตามบทที่พูดทุกคำ ขอบดำ ด้านล่างจอ
    font = _font()
    ttrack = copy.deepcopy(TPL["tracks"]["text"])
    ttrack.update(id=_id(), segments=[])
    for i, s in enumerate(body):
        txt = _clean(s["text"])
        if not txt:
            continue
        import shots as SH
        txt = SH._wrap2(txt, 40)
        style = {"fill": {"content": {"render_type": "solid", "solid": {"color": [1, 1, 1]}}},
                 "strokes": [{"content": {"render_type": "solid", "solid": {"color": [0, 0, 0]}}, "width": 0.08}],
                 "size": 7, "range": [0, len(txt)]}
        if font:
            style["font"] = {"path": font, "id": ""}
        m = copy.deepcopy(TPL["mat"]["text"])
        m.update(id=_id(), content=json.dumps({"text": txt, "styles": [style]}, ensure_ascii=False),
                 font_path=font, font_size=7.0, text_size=30, border_color="#000000", border_width=0.08,
                 text_color="#FFFFFF", alignment=1)
        mats["texts"].append(m)
        a = int(round(s["start"] * US))
        b = max(a + 300_000, int(round(s["end"] * US)) - 30_000)
        seg = _seg("text", m["id"], a, b - a, mats, src=False)
        seg["clip"]["transform"] = {"x": 0.0, "y": -0.78}
        ttrack["segments"].append(seg)

    # 3) แทร็กเสียงพากย์ (คัดลอกไฟล์เข้าโฟลเดอร์โปรเจกต์ — ย้าย/ลบงานในโปรแกรมแล้ว CapCut ยังเปิดได้)
    progress(85, "ใส่เสียงพากย์")
    ext = audio.suffix.lower()
    snd = media / ("voice" + (ext if ext in (".mp3", ".wav", ".m4a", ".aac") else ".wav"))
    if snd.suffix == ext:
        shutil.copy(audio, snd)
    else:
        import pipeline as P
        P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(audio), "-vn", str(snd)])
    am = copy.deepcopy(TPL["mat"]["audio"])
    am.update(id=_id(), name=snd.name, path=str(snd).replace("\\", "/"), duration=T)
    mats["audios"].append(am)
    atrack = copy.deepcopy(TPL["tracks"]["audio"])
    atrack.update(id=_id(), segments=[_seg("audio", am["id"], 0, T, mats, clip=None, uniform_scale=None)])

    content["tracks"] = [vtrack, ttrack, atrack]
    content["duration"] = T
    content["canvas_config"] = {"ratio": "16:9", "width": W, "height": H, "background": None}
    data = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    (folder / "draft_content.json").write_text(data, encoding="utf-8")

    now = int(time.time() * US)
    meta = copy.deepcopy(TPL["meta"])
    meta.update(draft_fold_path=str(folder).replace("\\", "/"), draft_id=_id(), draft_name=folder.name,
                draft_root_path=str(root), tm_draft_create=now, tm_draft_modified=now, tm_duration=T,
                draft_timeline_materials_size_=sum(f.stat().st_size for f in media.iterdir()))
    (folder / "draft_meta_info.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    try:  # ภาพหน้าปกโปรเจกต์ในหน้าแรกของ CapCut
        from PIL import Image
        im = Image.open(media / "shot_001.jpg")
        im.thumbnail((640, 360))
        im.save(folder / "draft_cover.jpg", quality=85)
    except Exception:
        pass
    return folder


def _text_mat(mats: dict, txt: str, size: float, color=(1, 1, 1), font: str = "") -> str:
    style = {"fill": {"content": {"render_type": "solid", "solid": {"color": list(color)}}},
             "strokes": [{"content": {"render_type": "solid", "solid": {"color": [0, 0, 0]}}, "width": 0.1}],
             "size": size, "bold": True, "range": [0, len(txt)]}
    if font:
        style["font"] = {"path": font, "id": ""}
    m = copy.deepcopy(TPL["mat"]["text"])
    hexc = "#%02X%02X%02X" % tuple(int(c * 255) for c in color)
    m.update(id=_id(), content=json.dumps({"text": txt, "styles": [style]}, ensure_ascii=False),
             font_path=font, font_size=float(size), text_size=30, border_color="#000000", border_width=0.1,
             text_color=hexc, alignment=1)
    mats["texts"].append(m)
    return m["id"]


def build_game(clips: list[dict], name: str, root: Path, *, voice_files: list[Path | None] | None = None,
               orig_volume: float = 1.0, top: str = "", vertical: bool = False,
               progress=lambda p, m: None) -> Path:
    """🎮 คลิปเกม → โปรเจกต์ CapCut: คลิปดิบเฟรมเรตเดิม (60fps) วางต่อกันบนไทม์ไลน์ + เสียงพากย์ (ถ้ามี)
    + ข้อความป้ายช็อตเด็ด (PENTA KILL ฯลฯ ตรงจังหวะ) + ป้ายหัวคลิป — ทุกอย่างแก้/ลบใน CapCut ได้
    clips: [{"file": Path คลิปดิบ, "label": str, "mark": วินาทีในคลิป | None, "narrated": bool}]"""
    if not clips:
        raise RuntimeError("ไม่มีช็อต")
    voice_files = voice_files or [None] * len(clips)
    safe = re.sub(r'[\\/:*?"<>|]', "", name).strip()[:60] or "คลิปเกม"
    folder, k = root / safe, 2
    while folder.exists():
        folder, k = root / f"{safe} ({k})", k + 1
    media = folder / "media"
    media.mkdir(parents=True)
    cw, ch = (1080, 1920) if vertical else (W, H)
    content = copy.deepcopy(TPL["content"])
    content["id"] = _id()
    mats = content["materials"]
    font = _font()
    vtrack = copy.deepcopy(TPL["tracks"]["video"])
    vtrack.update(id=_id(), segments=[])
    atrack = copy.deepcopy(TPL["tracks"]["audio"])
    atrack.update(id=_id(), segments=[])
    ltrack = copy.deepcopy(TPL["tracks"]["text"])
    ltrack.update(id=_id(), segments=[])
    t = 0
    for i, c in enumerate(clips):
        progress(10 + 75 * i / len(clips), f"วางช็อต {i + 1}/{len(clips)} ลงไทม์ไลน์ CapCut")
        f = media / Path(c["file"]).name
        shutil.copy(c["file"], f)
        info = _probe(f)
        d = max(200_000, int(info["duration"] * US))
        m = copy.deepcopy(TPL["mat"]["photo"])
        m.update(id=_id(), type="video", duration=d, path=str(f).replace("\\", "/"), material_name=f.name,
                 width=info["width"], height=info["height"], has_audio=True)
        mats["videos"].append(m)
        vol = orig_volume if c.get("narrated") else 1.0
        vtrack["segments"].append(_seg("video", m["id"], t, d, mats, render_index=0, track_render_index=0,
                                       volume=vol, last_nonzero_volume=1.0))
        vf = voice_files[i] if i < len(voice_files) else None
        if vf and Path(vf).exists():
            af = media / f"voice_{i + 1:03}{Path(vf).suffix}"
            shutil.copy(vf, af)
            ad = max(100_000, int(_probe(af)["duration"] * US))
            am = copy.deepcopy(TPL["mat"]["audio"])
            am.update(id=_id(), name=af.name, path=str(af).replace("\\", "/"), duration=ad)
            mats["audios"].append(am)
            st = t + 250_000
            atrack["segments"].append(_seg("audio", am["id"], st, min(ad, max(100_000, t + d - st)), mats,
                                           clip=None, uniform_scale=None))
        lb = _clean(c.get("label") or "")
        if lb and c.get("mark") is not None:
            a = t + max(0, int(float(c["mark"]) * US) - 200_000)
            dur = min(1_800_000, max(300_000, t + d - a))
            seg = _seg("text", _text_mat(mats, lb, 15, (1, 0.85, 0.1), font), a, dur, mats, src=False)
            seg["clip"]["transform"] = {"x": 0.0, "y": 0.35}
            ltrack["segments"].append(seg)
        t += d
    tracks = [vtrack]
    if top.strip():  # ป้ายหัวคลิปตลอดทั้งคลิป เช่น ไต่แรงก์ EP.3 / Gold IV
        ttrack = copy.deepcopy(TPL["tracks"]["text"])
        ttrack.update(id=_id(), segments=[])
        seg = _seg("text", _text_mat(mats, _clean(top.replace("|", "\n")), 7, (1, 1, 1), font), 0, t, mats, src=False)
        seg["clip"]["transform"] = {"x": 0.0, "y": 0.82}
        ttrack["segments"].append(seg)
        tracks.append(ttrack)
    if ltrack["segments"]:
        tracks.append(ltrack)
    if atrack["segments"]:
        tracks.append(atrack)
    content["tracks"] = tracks
    content["duration"] = t
    content["canvas_config"] = {"ratio": "9:16" if vertical else "16:9", "width": cw, "height": ch, "background": None}
    (folder / "draft_content.json").write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")),
                                               encoding="utf-8")
    now = int(time.time() * US)
    meta = copy.deepcopy(TPL["meta"])
    meta.update(draft_fold_path=str(folder).replace("\\", "/"), draft_id=_id(), draft_name=folder.name,
                draft_root_path=str(root), tm_draft_create=now, tm_draft_modified=now, tm_duration=t,
                draft_timeline_materials_size_=sum(f.stat().st_size for f in media.iterdir()))
    (folder / "draft_meta_info.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    try:  # ภาพหน้าปกโปรเจกต์
        import pipeline as P
        P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", "1", "-i", str(clips[0]["file"]),
               "-frames:v", "1", "-vf", "scale=640:-2", str(folder / "draft_cover.jpg")])
    except Exception:
        pass
    return folder
