"""📋 โหมดคลิปยาว: บทพูด + ไฟล์เสียง → แบ่งช็อต (เวลาตรงเสียง) + AI แนะนำภาพ → ตารางช็อต · ซับ .srt · วิดีโอไกด์
บอสเอาไปวางภาพ/คลิปเองใน CapCut — ระบบไม่หาภาพให้ (ภาพที่ใช้ได้จริงคนเลือกเองดีที่สุด)"""
from __future__ import annotations

import csv
import difflib
import json
import re
from pathlib import Path

import pipeline as P

HEAD = re.compile(r"^\s*#{1,3}\s*(.+?)\s*#*\s*$")
CPS = 14.0  # ตัวอักษรต่อวินาทีโดยประมาณ (ใช้ตอนหาเวลาไม่ได้)
NL = "\\N"  # ขึ้นบรรทัดใหม่ใน ASS


def _norm(t: str) -> str:
    return re.sub(r"[^0-9A-Za-zก-๎]", "", t or "").lower()


# ───────────────────────── 1) แบ่งบทเป็นช็อต ─────────────────────────
def split_script(text: str, lo: int = 40, hi: int = 95) -> list[dict]:
    """ตัดบทเป็นช็อตละ ~3-7 วิ ตรงช่องว่าง/เครื่องหมายวรรคตอน · บรรทัด ## = ชื่อบท"""
    shots, chapter, no = [], "", 0
    for para in re.split(r"\n\s*\n|\n", text or ""):
        m = HEAD.match(para)
        hd, rest = (m.group(1).strip(), "") if m else P.script_heading(para)
        if hd is not None:  # "## ชื่อบท" · "[00:00-00:50] เปิดเรื่อง" · "[เปิดเรื่อง]" = หัวข้อ ไม่พากย์/ไม่ขึ้นซับ
            if hd:
                chapter, no = hd[:60], no + 1
                shots.append({"chapter": chapter, "chapter_no": no, "text": "", "head": True})
            continue
        para = P.glue_mai_yamok(rest)
        words = [w for w in re.split(r"(?<=[\s.!?。…,;:])", para.strip()) if w]
        cur = ""
        for w in words:
            if cur and len(_norm(cur + w)) > hi:
                shots.append({"chapter": chapter, "chapter_no": no, "text": cur.strip()})
                cur = ""
            cur += w
            if len(_norm(cur)) >= lo and re.search(r"[.!?…]\s*$|\s$", w):
                shots.append({"chapter": chapter, "chapter_no": no, "text": cur.strip()})
                cur = ""
        if cur.strip():
            if shots and not shots[-1].get("head") and len(_norm(cur)) < 18 and \
                    len(_norm(shots[-1]["text"] + cur)) <= hi + 20:
                shots[-1]["text"] = (shots[-1]["text"] + " " + cur.strip()).strip()  # เศษสั้นๆ ต่อท้ายช็อตก่อน
            else:
                shots.append({"chapter": chapter, "chapter_no": no, "text": cur.strip()})
    return shots


# ───────────────────────── 2) หาเวลาของแต่ละช็อตจากเสียงจริง ─────────────────────────
def align(shots: list[dict], audio: Path, workdir: Path, progress=lambda p, m: None, hq: bool = False) -> float:
    """ใส่ start/end ให้ทุกช็อต: ถอดเสียงระดับคำ → เทียบตัวอักษรกับบท · ช่วงที่เทียบไม่ได้ → เฉลี่ยตามจำนวนตัวอักษร"""
    body = [s for s in shots if not s.get("head") and not s.get("live")]
    w16 = workdir / "align16k.wav"
    P.extract_audio(audio, w16)
    total = float(P.probe(w16)["duration"])
    progress(5, "ถอดเสียงเพื่อหาเวลาของแต่ละประโยค (นานสุดในงานนี้)")
    model = None
    # 🎯 hq: Whisper รุ่นใหญ่ (ภาษาไทยแม่นกว่ามาก — เวลาแต่ละคำตรงกว่า) ใช้การ์ดจอ · ครั้งแรกดาวน์โหลดโมเดล ~1.6 GB
    names = (["large-v3-turbo", "large-v3", "medium"] if hq and P.has_gpu() else []) + ["small"]
    for nm in names:
        try:
            progress(3, f"โหลดโมเดลฟังเสียง ({nm}) — ครั้งแรกดาวน์โหลดนานหน่อย")
            model = P._load_whisper(nm)
            break
        except Exception as e:
            print(f"โหลด Whisper {nm} ไม่ได้:", str(e)[-200:])
    if model is None:
        model = P._load_whisper("small", force_cpu=True)
    words = []
    segs, _ = model.transcribe(P.load_wav(w16), language="th", word_timestamps=True, beam_size=5,
                               initial_prompt=" ".join(s["text"] for s in body)[:400])
    for sg in segs:
        for w in (sg.words or []):
            if _norm(w.word):
                words.append((w.start, w.end, _norm(w.word)))
        progress(5 + 70 * min(1.0, sg.end / max(1.0, total)), f"ถอดเสียง {int(sg.end // 60)}:{int(sg.end % 60):02d} / "
                                                              f"{int(total // 60)}:{int(total % 60):02d}")
    w16.unlink(missing_ok=True)
    T = [_norm(s["text"]) for s in body]
    full = "".join(T)
    starts = [None] * len(body)
    if words and full:
        S, owner = "", []
        for k, (_, _, w) in enumerate(words):
            S += w
            owner += [k] * len(w)
        sm = difflib.SequenceMatcher(None, full, S, autojunk=False)
        blocks = [b for b in sm.get_matching_blocks() if b.size >= 3]
        pos = 0
        for i, t in enumerate(T):
            # หาตัวอักษรแรกของช็อตนี้ที่อยู่ในช่วงที่เทียบได้ (ภายใน 6 ตัวแรก)
            for off in range(0, min(6, len(t))):
                p = pos + off
                bl = next((b for b in blocks if b.a <= p < b.a + b.size), None)
                if bl:
                    starts[i] = max(0.0, words[owner[bl.b + (p - bl.a)]][0] - 0.05)
                    break
            pos += len(t)
    # ช่องที่หาไม่ได้/ย้อนเวลา → เติมตามสัดส่วนตัวอักษรระหว่างจุดที่รู้
    starts[0] = 0.0 if starts[0] is None or starts[0] > 3 else starts[0]
    for i in range(1, len(starts)):
        if starts[i] is not None and starts[i] <= (starts[i - 1] or 0) + 0.3:
            starts[i] = None
    known = [i for i, s in enumerate(starts) if s is not None] + [len(starts)]
    edge = (words[-1][1] + 0.3) if words else total
    for a, b in zip(known, known[1:]):
        t0 = starts[a]
        t1 = starts[b] if b < len(starts) else min(total, edge)
        chars = [max(1, len(T[k])) for k in range(a, b)]
        acc = 0
        for k in range(a, b):
            starts[k] = t0 + (t1 - t0) * acc / sum(chars)
            acc += chars[k - a]
    for i, s in enumerate(body):
        s["start"] = round(starts[i], 2)
        s["end"] = round(starts[i + 1] if i + 1 < len(body) else total, 2)
    # ชื่อบท = เวลาเดียวกับช็อตแรกของบท
    for k, s in enumerate(shots):
        if s.get("head"):
            nxt = next((x for x in shots[k + 1:] if not x.get("head")), None)
            s["start"] = s["end"] = nxt["start"] if nxt else total
    return total


# ───────────────────────── 3) AI แนะนำภาพทีละช็อต ─────────────────────────
SUGGEST_PROMPT = """You are a YouTube documentary editor planning B-roll for a Thai long-form video. Topic/title: {title}
For EACH shot below (id · Thai narration), suggest what to show on screen while it is spoken.
Rules:
- Be concrete and specific to what the sentence says (who / what event / which year / which place). Never generic.
- "type": one of "clip" (moving footage: gameplay, match highlight, interview, news footage), "photo" (a real photo of a person/place/object), "graphic" (number/date/chart/map/text card) .
- "show": short Thai description of the visual, max 60 chars.
- "search": an English search query to find it (YouTube/Google), include names + year.
- "onscreen": optional short Thai text to put on screen (a date, score, name, number) or "".
- Romanise every Thai-spelled name exactly as it sounds (คาเงยามะ = Kageyama, never Kagami) and keep it identical in every shot.
- Consecutive shots about the same moment may share a visual, but vary angle (close-up, crowd, trophy...).
Shots:
{shots}
Return JSON only: {{"shots": [{{"id": 1, "type": "clip", "show": "...", "search": "...", "onscreen": ""}}, ...]}}"""


def suggest(shots: list[dict], provider: str, title: str = "", progress=lambda p, m: None) -> int:
    body = [s for s in shots if not s.get("head")]
    if provider in ("", "none"):
        return 0
    from concurrent.futures import ThreadPoolExecutor
    done = [0]

    def one(k: int) -> int:
        part, got = body[k:k + 35], 0
        lines = "\n".join(f"{k + n + 1} · {s['text'][:200]}" for n, s in enumerate(part))
        data = {}
        for t in range(2):  # เคยพลาดชุดแรกชุดเดียว → 35 ช็อตแรกไม่มีคำค้นภาพเลย
            try:
                pr = SUGGEST_PROMPT.format(title=title or "-", shots=lines)
                if t and provider == "gemini":  # ⏱ Gemini ยุ่ง/ช้าเกิน 80 วิ (เคยรอ 6 นาทียังไม่จบ) → รุ่นเล็กที่ตอบไว → AI ในคอม
                    import anyfoot as AF
                    data = AF._ai(pr, 60)
                else:
                    with P.picture_words(), P.gemini_deadline(80):
                        data = P._parse_json(P.ask_ai(provider, pr))
                if data.get("shots"):
                    break
            except Exception as e:
                print("AI แนะนำภาพไม่ได้:", str(e)[-200:])
                data = {}
        for it in data.get("shots") or []:
            try:
                i = int(it.get("id")) - 1
            except Exception:
                continue
            if 0 <= i < len(body):
                s = body[i]
                s["type"] = str(it.get("type") or "")[:10]
                s["show"] = str(it.get("show") or "")[:90]
                s["search"] = str(it.get("search") or "")[:120]
                s["onscreen"] = str(it.get("onscreen") or "")[:60]
                got += 1
        done[0] += len(part)
        progress(78 + 12 * done[0] / max(1, len(body)), f"AI แนะนำภาพ {done[0]}/{len(body)} ช็อต")
        return got
    progress(78, f"AI แนะนำภาพ {len(body)} ช็อต")
    with ThreadPoolExecutor(3) as ex:  # ถามพร้อมกัน (เดิมทีละชุด คลิป 11 นาทีเสีย 3.5 นาที)
        return sum(ex.map(one, range(0, len(body), 35)))


# ───────────────────────── 4) ไฟล์ผลลัพธ์ ─────────────────────────
def _ts(t: float, srt: bool = False) -> str:
    t = max(0.0, t)
    h, m, s = int(t // 3600), int(t % 3600 // 60), t % 60
    if srt:
        return f"{h:02d}:{m:02d}:{int(s):02d},{int(round((s % 1) * 1000)) % 1000:03d}"
    return f"{h}:{m:02d}:{int(s):02d}" if h else f"{m}:{int(s):02d}"


def _wrap2(text: str, n: int = 38) -> str:
    """ซับ 1-2 บรรทัด ตัดตรงช่องว่างใกล้กลางที่สุด"""
    t = re.sub(r"\s+", " ", text).strip()
    if len(t) <= n:
        return t
    mid = len(t) // 2
    sp = [m.start() for m in re.finditer(" ", t)]
    if not sp:
        return t
    cut = min(sp, key=lambda p: abs(p - mid))
    return t[:cut].strip() + "\n" + t[cut:].strip()


def write_outputs(shots: list[dict], total: float, out_dir: Path, title: str = "") -> dict:
    body = [s for s in shots if not s.get("head")]
    TYPE = {"clip": "🎬 คลิป", "photo": "🖼 ภาพ", "graphic": "🔤 กราฟิก"}
    with open(out_dir / "shots.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ช็อต", "เริ่ม", "จบ", "ยาว(วิ)", "บท", "ประโยคที่พูด", "ประเภท", "ภาพที่แนะนำ", "คำค้น", "ข้อความบนจอ"])
        for n, s in enumerate(body, 1):
            w.writerow([n, _ts(s["start"]), _ts(s["end"]), round(s["end"] - s["start"], 1), s.get("chapter", ""),
                        s["text"], TYPE.get(s.get("type", ""), ""), s.get("show", ""), s.get("search", ""),
                        s.get("onscreen", "")])
    with open(out_dir / "subtitles.srt", "w", encoding="utf-8") as f:
        for n, s in enumerate([dict(s, text=s["text"] or s.get("cap") or "") for s in body if s["text"] or s.get("cap")], 1):
            f.write(f"{n}\n{_ts(s['start'], True)} --> {_ts(max(s['start'] + 0.5, s['end'] - 0.05), True)}\n"
                    f"{_wrap2(s['text'])}\n\n")
    chap = [s for s in shots if s.get("head")]
    lines = ["0:00 เริ่ม"] if not chap or chap[0]["start"] > 1 else []
    lines += [f"{_ts(s['start'])} {s['chapter']}" for s in chap]
    (out_dir / "chapters.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out_dir / "shots.json").write_text(json.dumps(shots, ensure_ascii=False), encoding="utf-8")
    return {"shots": len(body), "chapters": len(chap)}


def guide_video(shots: list[dict], audio: Path, total: float, out: Path, workdir: Path, progress=lambda p, m: None) -> Path:
    """วิดีโอไกด์ 1920×1080: พื้นมืด + เลขช็อต + ภาพที่แนะนำ + คำค้น + ประโยคที่พูด + เสียงของบอส
    ลากเข้า CapCut เป็นแทร็กล่างสุด แล้ววางภาพทับทีละช็อต"""
    import graphics as G
    W, H = 1920, 1080
    ass = P.Ass(W, H)
    d = G._Draw(ass, 0, total)
    f = d.font
    ev = ass.events.append
    body = [s for s in shots if not s.get("head")]
    for n, s in enumerate(body, 1):
        a, b = s["start"], max(s["start"] + 0.3, s["end"])
        A, B = P._ass_time(a), P._ass_time(b)
        col = {"clip": "&H00FF9A4D&", "photo": "&H003BD4FF&", "graphic": "&H00B67AFF&"}.get(s.get("type", ""), "&H00FFFFFF&")
        ev(f"Dialogue: 1,{A},{B},Sub,,0,0,0,,{{\\an7\\pos(70,60)\\fn{f}\\fs64\\b1\\bord0\\shad0\\1c&H00FFFFFF&}}"
           f"ช็อต {n}{{\\fs40\\1c&H00A0A0A0&}}   {_ts(a)}–{_ts(b)} · {b - a:.1f} วิ")
        if s.get("chapter"):
            ev(f"Dialogue: 1,{A},{B},Sub,,0,0,0,,{{\\an9\\pos({W - 70},70)\\fn{f}\\fs38\\b1\\bord0\\shad0"
               f"\\1c&H0031C5FF&}}{P.ass_text(s['chapter'])}")
        kind = {"clip": "[คลิป]", "photo": "[ภาพ]", "graphic": "[กราฟิก]"}.get(s.get("type", ""), "")  # อีโมจิฟอนต์ไม่มี
        show = s.get("show") or "ใส่ภาพ/คลิปที่เกี่ยวกับประโยคนี้"
        ev(f"Dialogue: 1,{A},{B},Sub,,0,0,0,,{{\\an5\\pos({W // 2},{int(H * 0.40)})\\fn{f}\\fs74\\b1\\bord0\\shad0"
           f"\\1c{col}}}{P.ass_text((kind + ' ' if kind else '') + show)}")
        if s.get("search"):
            ev(f"Dialogue: 1,{A},{B},Sub,,0,0,0,,{{\\an5\\pos({W // 2},{int(H * 0.52)})\\fn{f}\\fs40\\bord0\\shad0"
               f"\\1c&H00B0B0B0&}}ค้นหา: {P.ass_text(s['search'])}")
        if s.get("onscreen"):
            ev(f"Dialogue: 1,{A},{B},Sub,,0,0,0,,{{\\an5\\pos({W // 2},{int(H * 0.61)})\\fn{f}\\fs40\\bord0\\shad0"
               f"\\1c&H0031C5FF&}}ข้อความบนจอ: {P.ass_text(s['onscreen'])}")
        said = P.ass_text(_wrap2(s["text"], 60)).replace(chr(10), NL)
        ev(f"Dialogue: 1,{A},{B},Sub,,0,0,0,,{{\\an2\\pos({W // 2},{H - 60})\\fn{f}\\fs44\\bord0\\shad0"
           f"\\1c&H00E6E6E6&\\q0}}{said}")
        # แถบเวลาของช็อต (เห็นว่าเหลืออีกนานเท่าไร)
        ev(f"Dialogue: 0,{A},{B},Sub,,0,0,0,,{{\\an7\\pos(0,{H - 8})\\bord0\\shad0\\1c&H0031C5FF&\\p1"
           f"\\fscx0\\t(0,{int((b - a) * 1000)},\\fscx100)}}m 0 0 l {W} 0 {W} 8 0 8{{\\p0}}")
    for s in shots:  # หน้าชื่อบท 1.5 วิแรกของบท
        if s.get("head"):
            A, B = P._ass_time(s["start"]), P._ass_time(min(total, s["start"] + 1.5))
            ev(f"Dialogue: 2,{A},{B},Sub,,0,0,0,,{{\\an5\\pos({W // 2},{int(H * 0.22)})\\fn{f}\\fs56\\b1\\bord0\\shad0"
               f"\\1c&H0031C5FF&\\fad(150,200)}}บทที่ {s['chapter_no']} · {P.ass_text(s['chapter'])}")
    ass.write(workdir / "guide.ass")
    progress(93, "ทำวิดีโอไกด์")
    P.run(["ffmpeg", "-y", "-hide_banner", "-f", "lavfi", "-i", f"color=c=0x15161c:s={W}x{H}:r=15:d={total:.2f}",
           "-i", str(audio), "-vf", P.ass_filter("guide.ass"), "-map", "0:v", "-map", "1:a", "-shortest",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-tune", "stillimage", "-c:a", "aac", "-b:a", "160k",
           "-movflags", "+faststart", str(out)], cwd=workdir)
    return out
