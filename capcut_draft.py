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


# ───────── CapCut 9.x (โครงหลายไทม์ไลน์: Timelines/<id>/…) ─────────
# ไม่เก็บแม่แบบไว้ใน GitHub (มีรหัสเครื่องของ CapCut) — อ่านจากโปรเจกต์ที่บอสสร้างเองในเครื่องตอนใช้งานครั้งแรก
# แล้วเก็บสำเนาไว้ใน jobs/_assets (ไม่ขึ้น GitHub)
SMALL = ["attachment_pc_common.json", "draft_agency_config.json", "performance_opt_info.json",
         "common_attachment/attachment_pc_timeline.json"]
TL_SMALL = ["attachment_editing.json", "attachment_pc_common.json", "common_attachment/attachment_action_scene.json",
            "common_attachment/attachment_gen_ai_info.json", "common_attachment/attachment_pc_timeline.json",
            "common_attachment/attachment_plugin_draft.json", "common_attachment/attachment_script_video.json"]
EMPTY_DIRS = ["adjust_mask", "matting", "qr_upload", "smart_crop", "subdraft", "Resources/audioAlg",
              "Resources/videoAlg", "Resources/combination", "Resources/restore_lut"]


def _cid() -> str:
    """รูปแบบ id แบบที่ CapCut 9 เขียนเอง (กลุ่มที่ 3-4 ตัวเล็ก)"""
    p = str(uuid.uuid4()).upper().split("-")
    return "-".join([p[0], p[1], p[2].lower(), p[3], p[4]])


def _text_template(projects: list[Path]) -> dict | None:
    """ข้อความแบบที่บอสแต่งเอง (ฟอนต์/สี/ขอบ/เงา/ตำแหน่ง/แอนิเมชันเข้า-ออก) จากโปรเจกต์ล่าสุดที่มีข้อความ"""
    for p in projects:
        try:
            c = json.loads((p / "draft_content.json").read_text(encoding="utf-8"))
            tt = next(t for t in c["tracks"] if t["type"] == "text" and t["segments"])
            seg = tt["segments"][0]
            mat = next(m for m in c["materials"]["texts"] if m["id"] == seg["material_id"])
            anims, anim_mat = [], None
            for sg in tt["segments"]:
                for r in sg.get("extra_material_refs") or []:
                    a = next((x for x in c["materials"].get("material_animations", []) if x.get("id") == r), None)
                    if a:
                        anim_mat = anim_mat or a
                        for an in a.get("animations") or []:
                            if an.get("type") not in [x.get("type") for x in anims]:  # เข้า 1 + ออก 1
                                anims.append(an)
            track = copy.deepcopy(tt)
            track["segments"] = []
            return {"track": track, "seg": seg, "mat": mat, "anim_mat": anim_mat, "anims": anims, "from": p.name}
        except Exception:
            continue
    return None


def _write_v9(folder: Path, c: dict, tpl: dict, meta_entries: list, root: Path, now_s: int) -> None:
    """เขียนโครงไฟล์แบบ CapCut 9 (Timelines/<id>/…) ตามโปรเจกต์ของบอสเอง"""
    tid = c["id"]
    data = json.dumps(c, ensure_ascii=False, separators=(",", ":"))
    tl = folder / "Timelines" / tid
    for d_ in EMPTY_DIRS:
        (folder / d_).mkdir(parents=True, exist_ok=True)
    (tl / "common_attachment").mkdir(parents=True, exist_ok=True)
    for p in (folder / "draft_content.json", folder / "draft_content.json.bak",
              tl / "draft_content.json", tl / "draft_content.json.bak"):
        p.write_text(data, encoding="utf-8")
    for fn, txt in tpl["files"].items():
        (folder / fn).parent.mkdir(parents=True, exist_ok=True)
        (folder / fn).write_text(txt, encoding="utf-8")
    for fn, txt in tpl["tfiles"].items():
        (tl / fn).write_text(txt, encoding="utf-8")
    (tl / "attachment" / "patch").mkdir(parents=True, exist_ok=True)
    (tl / "attachment" / "patch" / "patch.json").write_text('{"patch_data":[]}', encoding="utf-8")
    segs = [sg for tr in c["tracks"] for sg in tr["segments"]]
    idmap = json.dumps({"id_mapping": {"mapping": [{"short_id": str(1002 + i), "uuid": sg["id"]}
                                                    for i, sg in enumerate(segs)]}})
    (folder / "common_attachment" / "attachment_id_mapping.json").write_text(idmap, encoding="utf-8")
    (tl / "common_attachment" / "attachment_id_mapping.json").write_text(idmap, encoding="utf-8")
    (folder / "draft_biz_config.json").write_text("", encoding="utf-8")
    now = int(time.time() * US)
    pj = copy.deepcopy(tpl["project"])
    pj.update(create_time=now, update_time=now, id=_cid(), main_timeline_id=tid,
              timelines=[{"create_time": now, "id": tid, "is_marked_delete": False, "name": "Timeline 01", "update_time": now}])
    for fn in ("project.json", "project.json.bak"):
        (folder / "Timelines" / fn).write_text(json.dumps(pj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (folder / "timeline_layout.json").write_text(json.dumps(
        {"dockItems": [{"dockIndex": 0, "ratio": 1, "timelineIds": [tid], "timelineNames": ["Timeline 01"]}],
         "layoutOrientation": 1}), encoding="utf-8")
    (folder / "draft_settings").write_text(
        f"[General]\ndraft_create_time={now_s}\ndraft_last_edit_time={now_s}\nreal_edit_seconds=0\nreal_edit_keys=0\n",
        encoding="utf-8")
    meta = copy.deepcopy(tpl["meta"])
    groups = []
    for g in meta.get("draft_materials", []):
        groups.append({"type": g["type"], "value": meta_entries if g["type"] == 0 else []})
    meta.update(draft_materials=groups, draft_fold_path=str(folder).replace("\\", "/"), draft_id=_cid(),
                draft_name=folder.name, draft_root_path=str(root), tm_draft_create=now, tm_draft_modified=now,
                tm_duration=c["duration"], draft_timeline_materials_size_=sum(x.stat().st_size for x in (folder / "media").iterdir()) if (folder / "media").is_dir() else 0,
                draft_segment_extra_info=[], draft_materials_copied_info=[], draft_cover="draft_cover.jpg")
    (folder / "draft_meta_info.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    (folder / "draft_virtual_store.json").write_text(json.dumps({"draft_materials": [], "draft_virtual_store": [
        {"type": 0, "value": [{"creation_time": 0, "display_name": "", "filter_type": 0, "id": "", "import_time": 0,
                               "import_time_us": 0, "material_color_tag": "", "sort_sub_type": 0, "sort_type": 0,
                               "subdraft_filter_type": 0}]},
        {"type": 1, "value": [{"child_id": e["id"], "parent_id": ""} for e in meta_entries]},
        {"type": 2, "value": []}]}, ensure_ascii=False), encoding="utf-8")


def upgrade_to_v9(folder: Path, tpl: dict, root: Path) -> None:
    """โปรเจกต์ที่สร้างด้วยแม่แบบเก่า (CapCut 10) → ปรับเลขรุ่น + โครงไฟล์ให้ตรงกับ CapCut ในเครื่องบอส
    (เดิม CapCut 9.9 ขึ้น "Update needed — 10.0.0 or later" เปิดไม่ได้)"""
    c = json.loads((folder / "draft_content.json").read_text(encoding="utf-8"))
    base = tpl["content"]
    for k in ("version", "new_version", "platform", "last_modified_platform"):
        if k in base:
            c[k] = copy.deepcopy(base[k])
    c["id"] = _cid()
    now_s = int(time.time())
    entries = []
    for m in (c.get("materials") or {}).get("videos") or []:
        e = copy.deepcopy(tpl["entry"])
        e.update(create_time=now_s, import_time=now_s, import_time_ms=int(time.time() * 1000),
                 duration=int(m.get("duration") or 0), extra_info=m.get("material_name") or Path(m.get("path", "")).name,
                 file_Path=m.get("path", ""), width=m.get("width", 0), height=m.get("height", 0),
                 id=str(uuid.uuid4()), roughcut_time_range={"duration": int(m.get("duration") or 0), "start": 0},
                 metetype="photo" if m.get("type") == "photo" else "video")
        entries.append(e)
    _write_v9(folder, c, tpl, entries, root, now_s)
    if (folder / "draft_cover.jpg").exists():
        shutil.copy(folder / "draft_cover.jpg", folder / "Timelines" / c["id"] / "draft_cover.jpg")


def template_v9(root: Path, cache: Path) -> dict | None:
    """หาโปรเจกต์ CapCut 9 ในเครื่องที่มีคลิปวิดีโออย่างน้อย 1 คลิป → ดึงโครงไฟล์มาเป็นแม่แบบ"""
    cands = sorted((p for p in root.iterdir() if (p / "Timelines" / "project.json").exists()),
                   key=lambda p: p.stat().st_mtime, reverse=True) if root and root.is_dir() else []
    for p in cands:
        try:
            c = json.loads((p / "draft_content.json").read_text(encoding="utf-8"))
            vt = next(t for t in c["tracks"] if t["type"] == "video" and t["segments"])
            seg = vt["segments"][0]
            mat = next(m for m in c["materials"]["videos"] if m["id"] == seg["material_id"] and m["type"] == "video")
            extras = {}
            for r in seg["extra_material_refs"]:
                for k, v in c["materials"].items():
                    x = next((x for x in v if isinstance(x, dict) and x.get("id") == r), None) if isinstance(v, list) else None
                    if x:
                        extras[k] = x
            meta = json.loads((p / "draft_meta_info.json").read_text(encoding="utf-8"))
            entry = next(e for g in meta["draft_materials"] if g["type"] == 0 for e in g["value"] if e.get("metetype") == "video")
            tl = p / "Timelines" / json.loads((p / "Timelines" / "project.json").read_text(encoding="utf-8"))["main_timeline_id"]
            files = {f: (p / f).read_text(encoding="utf-8") for f in SMALL if (p / f).exists()}
            tfiles = {f: (tl / f).read_text(encoding="utf-8") for f in TL_SMALL if (tl / f).exists()}
            skel = copy.deepcopy(c)
            for k, v in skel["materials"].items():
                if isinstance(v, list):
                    skel["materials"][k] = []
            track = copy.deepcopy(vt)
            track["segments"] = []
            skel["tracks"] = []
            tpl = {"content": skel, "track": track, "seg": seg, "mat": mat, "extras": extras, "meta": meta,
                   "entry": entry, "files": files, "tfiles": tfiles,
                   "project": json.loads((p / "Timelines" / "project.json").read_text(encoding="utf-8")),
                   "from": p.name}
            old_text = None
            if cache.exists():
                try:
                    old_text = json.loads(cache.read_text(encoding="utf-8")).get("text")
                except Exception:
                    pass
            tpl["text"] = _text_template(cands) or old_text
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(tpl, ensure_ascii=False), encoding="utf-8")
            return tpl
        except Exception:
            continue
    if cache.exists():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except Exception:
            pass
    return None


def build_v9(tpl: dict, files: list, name: str, root: Path, *, fps: float = 60.0,
             vertical: bool = False, texts: list | None = None, audios: list | None = None, overlays: list | None = None,
             progress=lambda p, m: None) -> Path:
    """คลิปเรียงต่อกันบนไทม์ไลน์เดียว ในโครงไฟล์เดียวกับที่ CapCut ของบอสเขียนเอง
    files: Path (ใช้ทั้งไฟล์) หรือ {"file": Path, "start": วินาที, "dur": วินาที, "copy": False}
      แบบหลัง = ช่วงหนึ่งของไฟล์ต้นฉบับทั้งไฟล์ → ใน CapCut ลากขอบคลิปยืดออกได้ (ฟุตเทจไม่ขาด)"""
    safe = re.sub(r'[\\/:*?"<>|]', "", name).strip()[:60] or "คลิปเกม"
    folder, k = root / safe, 2
    while folder.exists():
        folder, k = root / f"{safe} ({k})", k + 1
    media = folder / "media"
    media.mkdir(parents=True)
    tid = _cid()
    c = copy.deepcopy(tpl["content"])
    mats = c["materials"]
    track = copy.deepcopy(tpl["track"])
    track.update(id=_cid(), segments=[])
    meta_entries, t = [], 0
    now_s = int(time.time())
    known: dict[str, tuple[dict, int]] = {}
    def place(f0, tr, at: int) -> int:
        it = f0 if isinstance(f0, dict) else {"file": f0, "copy": True}
        key = str(it["file"])
        if key not in known:
            if it.get("copy", True):
                f = media / Path(it["file"]).name
                shutil.copy(it["file"], f)
            else:
                f = Path(it["file"]).resolve()
            info = _probe(f)
            full = max(100_000, int(info["duration"] * US))
            path = str(f).replace("\\", "/")
            m = copy.deepcopy(tpl["mat"])
            m.update(id=_cid(), duration=full, path=path, material_name=f.name, width=info["width"], height=info["height"],
                     has_audio=True, local_material_id="", media_path="")
            mats.setdefault("videos", []).append(m)
            known[key] = (m, full)
            e = copy.deepcopy(tpl["entry"])
            e.update(create_time=now_s, import_time=now_s, import_time_ms=int(time.time() * 1000), duration=full,
                     extra_info=f.name, file_Path=path, width=info["width"], height=info["height"],
                     id=str(uuid.uuid4()), roughcut_time_range={"duration": full, "start": 0})
            meta_entries.append(e)
        m, full = known[key]
        s0 = min(full - 100_000, max(0, int(float(it.get("start") or 0) * US)))
        d = int(float(it["dur"]) * US) if it.get("dur") else full - s0
        d = max(100_000, min(d, full - s0))
        sp = float(it.get("speed") or 1.0)  # สโลว์ (0.5 = ช้าลงครึ่งหนึ่ง) — ปรับ/ลบได้ในแถบความเร็วของ CapCut
        refs = []
        for kind, x0 in tpl["extras"].items():
            x = copy.deepcopy(x0)
            x["id"] = _cid()
            if x.get("type") == "speed":
                x["speed"] = sp
            mats.setdefault(kind, []).append(x)
            refs.append(x["id"])
        s = copy.deepcopy(tpl["seg"])
        s.update(id=_cid(), material_id=m["id"], extra_material_refs=refs,
                 source_timerange={"start": s0, "duration": d}, target_timerange={"start": at, "duration": int(d / sp)},
                 volume=1.0, last_nonzero_volume=1.0, speed=sp)
        if "volume" in it:  # เสียงในคลิปปิดไว้ (เสียงแยกไปอยู่แทร็กของตัวเอง)
            s["volume"] = float(it["volume"])
        tr["segments"].append(s)
        return int(d / sp)

    for i, f0 in enumerate(files):
        progress(85 + 10 * i / max(1, len(files)), f"วางคลิป {i + 1}/{len(files)} ลงโปรเจกต์ CapCut")
        t += place(f0, track, t)
    tracks = [track]
    if overlays:  # 🎨 แทร็กวิดีโอชั้นบน (กราฟิกโปร่งใส) วางตามเวลา
        otrack = copy.deepcopy(tpl["track"])
        otrack.update(id=_cid(), segments=[])
        for ov in sorted(overlays, key=lambda o: float(o["pos"])):
            at = int(float(ov["pos"]) * US)
            if otrack["segments"]:
                last = otrack["segments"][-1]["target_timerange"]
                at = max(at, last["start"] + last["duration"])  # ชั้นเดียวกันห้ามซ้อน
            if at < t - 100_000:
                place({**ov, "copy": ov.get("copy", False), "volume": 0.0, "start": 0}, otrack, at)
        if otrack["segments"]:
            tracks.append(otrack)
    tt = tpl.get("text")
    if texts and tt:  # ซับคำพูด = ข้อความ CapCut สไตล์เดียวกับตัวอย่างของบอส (แก้ทีละบรรทัดได้)
        ttrack = copy.deepcopy(tt["track"])
        ttrack.update(id=_cid(), segments=[])
        for t0, t1, txt in texts:
            a, b = int(float(t0) * US), min(t, int(float(t1) * US))
            txt = _clean(str(txt))
            if not txt or b - a < 100_000:
                continue
            m = copy.deepcopy(tt["mat"])
            body = json.loads(m["content"])
            st = (body.get("styles") or [{}])[0]
            st["range"] = [0, len(txt)]
            body.update(text=txt, styles=[st])
            m.update(id=_cid(), content=json.dumps(body, ensure_ascii=False))
            mats.setdefault("texts", []).append(m)
            refs = []
            if tt.get("anim_mat"):
                am = copy.deepcopy(tt["anim_mat"])
                am.update(id=_cid(), animations=copy.deepcopy(tt.get("anims") or []))
                mats.setdefault("material_animations", []).append(am)
                refs.append(am["id"])
            sg = copy.deepcopy(tt["seg"])
            sg.update(id=_cid(), material_id=m["id"], extra_material_refs=refs,
                      target_timerange={"start": a, "duration": b - a})
            ttrack["segments"].append(sg)
        if ttrack["segments"]:
            tracks.append(ttrack)
    for au in audios or []:  # 🎙 แทร็กเสียงแยก (เสียงพากย์/เพลง) — ปรับความดัง/ตัดได้ใน CapCut
        try:
            src = Path(au["file"])
            f = media / (au.get("name") or src.name)
            shutil.copy(src, f)
            ad = int(_probe(f)["duration"] * US)
            dur = min(ad, t) if au.get("fit", True) else ad
            if dur < 100_000:
                continue
            am = copy.deepcopy(TPL["mat"]["audio"])
            am.update(id=_cid(), name=f.name, path=str(f).replace("\\", "/"), duration=ad)
            mats.setdefault("audios", []).append(am)
            for k in TPL["refs"]["audio"]:
                mats.setdefault(k, [])
            sg = _seg("audio", am["id"], 0, dur, mats, clip=None, uniform_scale=None)
            sg["id"] = _cid()
            sg["volume"] = float(au.get("volume", 1.0))
            atr = copy.deepcopy(TPL["tracks"]["audio"])
            atr.update(id=_cid(), segments=[sg])
            tracks.append(atr)
        except Exception as e:
            print("ใส่แทร็กเสียงใน CapCut ไม่ได้:", str(e)[-200:])
    c.update(id=tid, duration=t, fps=float(fps), tracks=tracks)
    c["canvas_config"] = {"ratio": "9:16" if vertical else "16:9", "width": 1080 if vertical else 1920,
                          "height": 1920 if vertical else 1080, "background": None}
    _write_v9(folder, c, tpl, meta_entries, root, now_s)
    try:
        import pipeline as P
        f1 = files[0] if not isinstance(files[0], dict) else files[0]["file"]
        st = 1 if not isinstance(files[0], dict) else float(files[0].get("start") or 0) + 1
        P.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{st:.2f}", "-i", str(f1),
               "-frames:v", "1", "-vf", "scale=640:-2", str(folder / "draft_cover.jpg")])
        shutil.copy(folder / "draft_cover.jpg", folder / "Timelines" / c["id"] / "draft_cover.jpg")
    except Exception:
        pass
    return folder
