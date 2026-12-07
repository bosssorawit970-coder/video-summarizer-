"""🎬 ตัดต่อคลิปยาวให้เสร็จทั้งคลิป: บท + เสียงพากย์ของบอส + รูป/คลิปของบอส → วิดีโอพร้อมอัป
ใช้ช็อตลิสต์ที่จับเวลากับเสียงจริงแล้ว (shots.align) → แต่ละช็อต = 1 ฉาก
  ภาพ: รูป/คลิปของบอสก่อน → (เลือกได้) หาภาพฟรีให้ช็อตที่ว่าง → ที่เหลือใช้รูปของบอสซ้ำ สลับมุมกล้อง
  ฉาก: กล้องเคลื่อนตามอารมณ์ · ทรานซิชัน · ซับตามเสียง · กราฟิกตัวเลข · เสียงประกอบ (คลังเสียงของบอส)
  เสียงพากย์: ปูไฟล์ต้นฉบับเต็มทั้งไฟล์ทีหลัง (ไม่ตัดต่อเสียงพากย์เลย → ตรงเวลาเป๊ะ ไม่มีสะดุด)"""
from __future__ import annotations

import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pipeline as P
import story as ST

MIN_SHOT = 1.2  # ช็อตสั้นกว่านี้ (วิ) รวมกับช็อตก่อนหน้า ภาพไม่กระพริบเร็วเกิน
GROUP = 20      # ให้ตรงกับ story.join_xfade (คลิปยาวต่อทีละ 20 ฉาก แล้วต่อชุดแบบไม่มีทรานซิชัน)


def _scenes(shots: list[dict], total: float) -> list[dict]:
    """ช็อตลิสต์ → ฉาก (start = เริ่มพูด · a/b = ช่วงเวลาของฉากบนไทม์ไลน์ ไม่มีช่องว่าง)"""
    body = [dict(s) for s in shots if not s.get("head") and (s.get("text") or "").strip()]
    out: list[dict] = []
    for s in body:
        if out and (float(s["end"]) - float(s["start"]) < MIN_SHOT
                    or float(out[-1]["end"]) - float(out[-1]["start"]) < MIN_SHOT) and not (s.get("own") and out[-1].get("own")):
            prev = out[-1]  # รวมเข้าฉากก่อนหน้า
            prev["text"] = (prev["text"] + " " + s["text"]).strip()
            prev["end"] = s["end"]
            prev["own"] = prev.get("own") or s.get("own")
            prev["search"] = prev.get("search") or s.get("search")
            continue
        out.append(s)
    for k, s in enumerate(out):
        s["a"] = 0.0 if k == 0 else float(s["start"])
        s["b"] = float(out[k + 1]["start"]) if k + 1 < len(out) else float(total)
    return [s for s in out if s["b"] - s["a"] > 0.05]


def _cut(voice: Path, t0: float, t1: float, out: Path) -> None:
    """ท่อนเสียงของฉาก (ใช้จับเวลาซับ/ปากมาสคอตเท่านั้น) — ตัดความเงียบท้ายออก ซับจะได้ไม่ค้างตอนเงียบ"""
    P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t0:.3f}", "-to", f"{t1:.3f}", "-i", str(voice),
           "-af", "areverse,silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.08,areverse",
           "-ac", "1", "-ar", "24000", str(out)])


MAX_RUN = 2  # รูปเดียวกันติดกันได้ไม่เกิน 2 ช็อต (เดิมช็อตว่างหลายช็อตติดกัน → ภาพค้าง 12 วิ)


def _pool(own_dir: Path) -> list[Path]:
    """รูป/คลิปทั้งหมดที่บอสอัปโหลด (รวมที่ AI ไม่ได้จับคู่กับช็อตไหน) เรียงตามชื่อ = ลำดับเรื่อง"""
    if not own_dir.is_dir():
        return []
    out = []
    for f in sorted(own_dir.iterdir()):
        ext = f.suffix.lower()
        if ext == ".png" and f.with_suffix(".mp4").exists():
            continue  # ภาพตัวอย่างของคลิป
        if ext in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".mov", ".webm"):
            out.append(f)
    return out


def _fill_gaps(scenes: list[dict], sc: list[dict], own_dir: Path, sd: Path) -> int:
    """ช็อตที่ยังไม่มีภาพ: ใช้ภาพฉากข้างๆ ต่อได้ไม่เกิน MAX_RUN ช็อต — เกินแล้วหยิบรูปของบอสรูปอื่น
    (ที่ยังไม่ได้ใช้ก่อน เลือกตามตำแหน่งในเรื่อง แล้วค่อยรูปที่ใช้น้อยสุดและไม่ซ้ำฉากข้างๆ)"""
    pool = _pool(own_dir)
    n = len(scenes)
    src_of: dict[str, str] = {}  # ชื่อไฟล์ในโฟลเดอร์ฉาก → ไฟล์ต้นฉบับ (นับว่ารูปไหนใช้ไปแล้ว)
    for i, x in enumerate(scenes):
        if x.get("img") and sc[i].get("own"):
            src_of[x["img"]] = sc[i]["own"]
    used: dict[str, int] = {}
    for v in src_of.values():
        used[v] = used.get(v, 0) + 1
    filled = 0

    def run_len(i: int, img: str) -> int:
        k, j = 0, i - 1
        while j >= 0 and scenes[j].get("img") == img:
            k, j = k + 1, j - 1
        return k

    def put(i: int, f: Path) -> None:
        dst = sd / f"fill_{i:03}{f.suffix.lower()}"
        shutil.copy(f, dst)
        scenes[i].update(img=dst.name, options=[dst.name], img_locked=True, ref_direct=True, ref_reuse=True)
        if ST.is_video(dst.name):
            scenes[i]["own_video"] = True
        src_of[dst.name] = f.name
        used[f.name] = used.get(f.name, 0) + 1

    for i, x in enumerate(scenes):
        if x.get("img"):
            continue
        prev = scenes[i - 1].get("img") if i else None
        nxt = next((scenes[j].get("img") for j in range(i + 1, n) if scenes[j].get("img")), None)
        if prev and run_len(i, prev) < MAX_RUN:  # ภาพก่อนหน้ายังใช้ต่อได้ (เล่าเรื่องเดียวกันต่อ)
            x.update(img=prev, options=[prev], img_locked=True, ref_direct=True, ref_reuse=True,
                     own_video=scenes[i - 1].get("own_video", False))
            filled += 1
            continue
        near = {src_of.get(prev or ""), src_of.get(nxt or "")}
        cand = [f for f in pool if f.name not in near]
        if not cand:
            continue  # ให้ fill_with_refs จัดการ
        fresh = [f for f in cand if not used.get(f.name)]
        if fresh:  # รูปที่ยังไม่ได้ใช้: เลือกตัวที่ลำดับในเรื่องใกล้ตำแหน่งช็อตนี้ที่สุด
            pos = i / max(1, n - 1)
            f = min(fresh, key=lambda f_: abs(pool.index(f_) / max(1, len(pool) - 1) - pos))
        else:
            f = min(cand, key=lambda f_: (used.get(f_.name, 0), abs(pool.index(f_) - i * len(pool) / n)))
        put(i, f)
        filled += 1
    return filled


def _channels(f: Path) -> int:
    import subprocess
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels",
                            "-of", "csv=p=0", str(f)], capture_output=True, text=True, timeout=30)
        return int(r.stdout.strip().splitlines()[0])
    except Exception:
        return 2


def build(shots: list[dict], voice: Path, total: float, own_dir: Path, workdir: Path, out: Path, *,
          fill: str = "reuse", subtitles: bool = True, sfx: bool = True, brand: dict | None = None,
          music: Path | None = None, music_volume: float = 0.2, progress=lambda p, m: None,
          layout: str = "original") -> dict:
    import imagegen as IG
    workdir = workdir.resolve()
    shutil.rmtree(workdir, ignore_errors=True)
    sd = workdir / "scenes"
    sd.mkdir(parents=True)
    sc = _scenes(shots, total)
    if not sc:
        raise RuntimeError("ไม่มีช็อตให้ตัดต่อ")
    n = len(sc)
    progress(2, f"เตรียมภาพ {n} ฉาก")
    scenes, mine, found = [], 0, 0
    for i, s in enumerate(sc):
        x = {"narration": s["text"]}
        src = own_dir / s["own"] if s.get("own") else None
        if src and src.exists():
            dst = sd / f"own_{i:03}{src.suffix.lower()}"
            shutil.copy(src, dst)
            x.update(img=dst.name, options=[dst.name], img_locked=True, ref_direct=True)
            if ST.is_video(dst.name):
                x["own_video"] = True
            mine += 1
        scenes.append(x)
    if fill == "photos":  # หาภาพฟรีให้ช็อตที่ยังว่าง (ใช้คำค้นที่ AI แนะนำไว้ในช็อตลิสต์)
        want = [i for i, x in enumerate(scenes) if not x.get("img") and sc[i].get("search")]
        done = [0]

        def one(i):
            f = sd / f"p{i:03}.png"
            try:
                if IG.search_photos(sc[i]["search"], [f]):
                    scenes[i].update(img=f.name, options=[f.name])
            except Exception as e:
                print(f"ฉาก {i + 1} หาภาพไม่ได้:", str(e)[:120])
            done[0] += 1
            progress(2 + 10 * done[0] / max(1, len(want)), f"หาภาพให้ช็อตที่ว่าง {done[0]}/{len(want)}")
        with ThreadPoolExecutor(3) as ex:
            list(ex.map(one, want))
        found = sum(1 for i in want if scenes[i].get("img"))
    reused = _fill_gaps(scenes, sc, own_dir, sd)
    reused += ST.fill_with_refs({"scenes": scenes}, sd)
    for k in range(1, n):  # ภาพเดียวกันติดกัน → มุมกล้องต่างกัน
        x = scenes[k]
        if x.get("img") == scenes[k - 1].get("img") and not x.get("cam"):
            pc = ST.scene_style(scenes[k - 1], k - 1)["cam"]
            x["cam"] = next(c for r in range(len(ST.CAMS)) if (c := ST.CAMS[(k + r) % len(ST.CAMS)]) != pc)
    if not any(x.get("img") for x in scenes):
        raise RuntimeError("ยังไม่มีภาพเลย — ใส่รูป/คลิปของบอสในช็อตอย่างน้อย 1 รูป (กด 📎) หรือติ๊ก \"หาภาพฟรีให้ช็อตที่ว่าง\"")
    ST.finish_graphics(scenes)  # อารมณ์ฉาก (กล้อง/ทรานซิชัน) + เสียงประกอบ + กราฟิกตัวเลข

    # ความยาวฉาก: ช่วงเวลาบนไทม์ไลน์เสียง + เผื่อทรานซิชันที่ซ้อนกับฉากถัดไป (ยกเว้นฉากสุดท้ายของแต่ละชุด 20 ฉาก)
    grouped = n > 24
    for k, (x, s) in enumerate(zip(scenes, sc)):
        last_in_group = k == n - 1 or (grouped and k % GROUP == GROUP - 1)
        x["_D"] = (s["b"] - s["a"]) + (0 if last_in_group else ST.XF)
        x["_lead"] = max(0.0, float(s["start"]) - s["a"])
        x["_novoice"] = True
        if layout == "original":
            x["_subscale"] = 1.5  # คลิปแนวนอน: ซับใหญ่ขึ้น (แนวตั้งใช้ขนาดเดิมของ Shorts)
    narrs: list[Path | None] = []
    for k, s in enumerate(sc):
        f = workdir / f"narr_{k:03}.wav"
        try:
            _cut(voice, float(s["start"]), s["b"], f)
            narrs.append(f if P.probe(f)["duration"] > 0.2 else None)
        except Exception:
            narrs.append(None)

    files: list[Path | None] = [None] * n
    durs: list[float] = [0.0] * n
    local = threading.local()
    count = [0]

    def scene(k: int) -> None:
        if not hasattr(local, "wd"):  # ไฟล์ชั่วคราวของแต่ละเธรดแยกกัน
            local.wd = workdir / f"w{threading.get_ident()}"
            local.wd.mkdir(exist_ok=True)
        x = scenes[k]
        f = local.wd / f"scene_{k:03}.mp4"  # render_scene เขียนไฟล์ในโฟลเดอร์ทำงานของมัน
        try:
            d = ST.render_scene(sd / x["img"], x, k, narrs[k], f, local.wd, layout, subtitles,
                                True, brand, sfx=sfx, ambience=sfx)
        except Exception as e:
            print(f"ฉาก {k + 1} แบบเต็มไม่สำเร็จ ลองแบบเรียบ:", str(e)[-300:])
            d = ST.render_scene(sd / x["img"], x, k, narrs[k], f, local.wd, layout, False, False, None)
        dst = workdir / f.name  # ต่อฉากอ่านไฟล์จากโฟลเดอร์เดียวกัน
        shutil.move(str(f), dst)
        files[k], durs[k] = dst, d
        count[0] += 1
        progress(14 + 76 * count[0] / n, f"ตัดต่อฉาก {count[0]}/{n}")
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(scene, range(n)))

    progress(91, "ต่อฉากพร้อมทรานซิชัน")
    joined = workdir / "joined.mp4"
    ST.join_xfade([f for f in files if f], durs, joined, workdir, [ST.scene_style(x, k)["tr"] for k, x in enumerate(scenes)])

    progress(95, "ปูเสียงพากย์ของบอส + เสียงประกอบ")
    norm = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    mono = _channels(voice) == 1  # เสียงโมโน → ก๊อปไปทั้งสองข้างเต็มระดับ (แปลงอัตโนมัติจะเบาลง 3 dB)
    vin = "pan=stereo|c0=c0|c1=c0," if mono else ""
    mixed = workdir / "mixed.mp4"
    # เข้ารหัสภาพใหม่เป็นสเปกมาตรฐาน (yuv420p) — ภาพจากรูป PNG ทำให้ได้ 4:4:4 ซึ่งมือถือเล่นไม่ได้
    base = ["ffmpeg", "-y", "-hide_banner", "-i", str(joined), "-i", str(voice), "-filter_complex",
            f"[0:v]format=yuv420p,setsar=1[vo];[1:a]{vin}{norm}[v];[0:a]{norm}[e];"
            f"[v][e]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
            f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]",  # ความดังมาตรฐาน YouTube เหมือนโหมดอื่น
            "-map", "[vo]", "-map", "[a]", "-r", "30"]
    tail = [*P.FINAL_AUDIO, "-t", f"{total:.3f}", "-movflags", "+faststart", str(mixed)]
    done = False
    if P._has_nvenc():
        try:
            P.run(base + P._final_video_args(True) + tail)
            done = True
        except RuntimeError as e:
            print("เข้ารหัสด้วยการ์ดจอไม่ได้ ใช้ CPU แทน:", str(e)[-200:])
    if not done:
        P.run(base + P._final_video_args(False) + tail)
    if music and Path(music).exists():
        progress(98, "ใส่เพลงประกอบ (เบาลงเองตอนพูด)")
        P.add_music(mixed, Path(music), music_volume, out)
    else:
        shutil.move(str(mixed), out)
    vd = P.probe(out)["duration"]
    return {"scenes": n, "mine": mine, "found": found, "reused": reused, "duration": vd, "drift": round(vd - total, 2)}


# ---------------- ✂️ ตัด Shorts จากคลิปยาว ----------------
PICK_PROMPT = """You are a YouTube Shorts editor. Below is a Thai long-video script split into numbered shots with times (seconds).
Choose up to {n} SEPARATE ranges of consecutive shots that each work as a stand-alone vertical Short of {lo}-{hi} seconds:
- the FIRST shot of each range must hook on its own (a surprising fact, a question, a bold claim) and must not depend on earlier context
  (avoid starting with words like "แล้ว", "ดังนั้น", "ต่อมา", "เขา" when it's unclear who)
- the range should end on a satisfying point (a reveal, a punchline or a conclusion)
- ranges must not overlap; prefer the most interesting parts of the video
Reply with JSON only: {{"shorts": [{{"start": <first shot number>, "end": <last shot number>, "title": "Thai title for the Short, max 60 chars, 1 emoji ok"}}]}}

Shots:
{shots}"""


def pick_segments(sc: list[dict], provider: str, n: int = 3, lo: float = 25, hi: float = 58) -> list[dict]:
    """ช่วงที่ดีที่สุดสำหรับทำ Shorts → [{"i0", "i1", "title"}] (AI เลือก ถ้าไม่ได้ใช้ช่วงต้นบท/ต้นช่วงเท่าๆ กัน)"""
    dur = lambda a, b: sc[b]["b"] - sc[a]["start"]
    out: list[dict] = []
    if provider and provider != "none":
        try:
            lines = "\n".join(f"{k + 1}. [{s['start']:.0f}-{s['b']:.0f}s] {s['text'][:160]}" for k, s in enumerate(sc))
            data = P._parse_json(P.ask_ai(provider, PICK_PROMPT.format(n=n, lo=int(lo), hi=int(hi), shots=lines)))
            used: set[int] = set()
            for v in (data.get("shorts") or [])[:n]:
                a, b = int(v.get("start", 0)) - 1, int(v.get("end", 0)) - 1
                if not (0 <= a <= b < len(sc)) or used & set(range(a, b + 1)):
                    continue
                while b > a and dur(a, b) > hi + 5:  # ยาวเกิน → ตัดท้าย
                    b -= 1
                while b + 1 < len(sc) and dur(a, b) < lo and not (used & {b + 1}):  # สั้นเกิน → ต่อท้าย
                    b += 1
                if dur(a, b) < lo * 0.7:
                    continue
                used |= set(range(a, b + 1))
                out.append({"i0": a, "i1": b, "title": P.clean_text(str(v.get("title") or ""))[:80]})
        except Exception as e:
            print("AI เลือกช่วงทำ Shorts ไม่ได้ ใช้แบบแบ่งเท่าๆ กัน:", str(e)[:200])
    if not out:  # สำรอง: เริ่มที่ต้นคลิป แล้วกระจายจุดเริ่มเท่าๆ กันตลอดคลิป
        starts = [round(k * len(sc) / n) for k in range(n)]
        last = -1
        for a in starts:
            a = max(a, last + 1)
            if a >= len(sc):
                break
            b = a
            while b + 1 < len(sc) and dur(a, b + 1) <= hi:
                b += 1
            if dur(a, b) >= lo * 0.7:
                out.append({"i0": a, "i1": b, "title": ""})
                last = b
    return sorted(out, key=lambda x: x["i0"])


def make_shorts(shots: list[dict], voice: Path, total: float, own_dir: Path, workdir: Path, outdir: Path, *,
                provider: str = "none", n: int = 3, music: Path | None = None, music_volume: float = 0.2,
                progress=lambda p, m: None) -> list[dict]:
    """คลิปยาว → Shorts แนวตั้ง n ตัว (ใช้เสียงพากย์ + รูปเดิม ไม่ต้องพากย์ใหม่)"""
    sc = _scenes(shots, total)
    progress(2, "ให้ AI เลือกช่วงที่เหมาะทำ Shorts")
    segs = pick_segments(sc, provider, n)
    if not segs:
        raise RuntimeError("คลิปสั้นเกินไป หาช่วงทำ Shorts ไม่ได้")
    workdir = workdir.resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    res = []
    for k, sg in enumerate(segs):
        t0 = max(0.0, float(sc[sg["i0"]]["start"]) - 0.12)
        t1 = float(sc[sg["i1"]]["b"])
        cut = workdir / f"voice_{k}.wav"
        P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t0:.3f}", "-to", f"{t1:.3f}", "-i", str(voice), str(cut)])
        sub = [{**{x: y for x, y in s.items() if x not in ("a", "b")},
                "start": float(s["start"]) - t0, "end": float(s["end"]) - t0}
               for s in sc[sg["i0"]:sg["i1"] + 1]]
        out = outdir / f"short_{k + 1}.mp4"
        base = 5 + 95 * k / len(segs)
        build(sub, cut, t1 - t0, own_dir, workdir / f"s{k}", out, layout="vertical", music=music, music_volume=music_volume,
              brand={"sfx_lib": True, "amb_bed": False},
              progress=lambda p, m, base=base, k=k: progress(base + p * 0.95 / len(segs), f"Short {k + 1}/{len(segs)}: {m}"))
        res.append({"file": out.name, "title": sg["title"] or sc[sg["i0"]]["text"][:60], "start": round(t0, 1),
                    "end": round(t1, 1), "duration": round(t1 - t0, 1)})
    return res
