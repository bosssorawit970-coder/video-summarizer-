"""🎵 โหมดวิเคราะห์เพลง (หน้าสรุปจากลิงก์ · แบบสรุป = วิเคราะห์เพลง)
โครงคลิป: เปิดด้วยฮุค 3-4 วิ → พากย์วิเคราะห์ความหมาย/เบื้องหลัง/ความเห็นของเรา (ภาพ MV เบาเสียงเพลง)
→ ตัดเข้าท่อนฮุคเต็มๆ 8-12 วิ (ลงบีต) → ปิดด้วยข้อคิด/คำถามชวนคอมเมนต์
· หาฮุค: Gemini ฟังเพลง (เพดาน 60 วิ) → ไม่ได้ = หาท่อนที่วนซ้ำบ่อย+ดังที่สุดเอง (numpy ~1-2 วิ)
· ไม่ใส่เนื้อเพลงบนจอ (ซับมีแค่บทพากย์ของเรา) และบทห้ามยกเนื้อเพลงมาทั้งท่อน (ลิขสิทธิ์)"""
from __future__ import annotations

import base64
import concurrent.futures as cf
import re
import subprocess
import time
from pathlib import Path

import numpy as np

import pipeline as P

TEASE = 3.5          # ฮุคเปิดคลิป (วิ)
HOOK = (8.0, 12.0)   # ฮุคเต็ม (วิ)
UNDER = 0.12         # เสียงเพลงใต้เสียงพากย์

HOOK_PROMPT = """ฟังเพลงนี้ทั้งเพลง แล้วบอกช่วงเวลา "ท่อนฮุค" (ท่อนที่ติดหูที่สุด มักเป็นคอรัสที่วนซ้ำ ดังและพีคที่สุด)
เลือกครั้งที่ฮุคมาเต็มที่และชัดที่สุด ยาว 8-12 วินาที เริ่มตรงต้นประโยคของท่อนนั้น
ตอบ JSON อย่างเดียว: {"start": 61.5, "end": 72.0}"""

SONG_PROMPT = """คุณเป็นผู้เล่าเรื่องช่อง YouTube "วิเคราะห์เพลง" ภาษาไทย น้ำเสียงเป็นกันเอง สนุก มีมุมมอง
เพลง/ชื่อคลิป: {title}
ท่อนฮุคอยู่ที่วินาที {h0:.0f}-{h1:.0f}
คำถอดเสียงจากเพลง (ใช้ทำความเข้าใจความหมายเท่านั้น อาจสะกดผิด):
{lyrics}

เขียนบทพากย์สำหรับคลิปวิเคราะห์เพลง ยาวรวมประมาณ {chars} ตัวอักษร (อ่านราว 11 ตัวอักษรต่อวินาที):
- "intro": เปิดเรื่องสั้นๆ 1-2 ประโยค ดึงคนดู (เช่น เพลงนี้จริงๆ แล้วพูดถึงอะไร)
- "parts": 2-4 ท่อน เล่าความหมายของเพลง เพลงสื่อถึงอะไร ใช้ภาพเปรียบอะไร เบื้องหลัง/ที่มา และความเห็นของเรา
  ท่อนสุดท้ายของ parts ต้องพาเข้าท่อนฮุค (เช่น "และนี่คือท่อนที่ทำให้เพลงนี้ดัง...")
- "outro": หลังฮุคจบ ปิดด้วยข้อคิดหรือคำถามชวนคอมเมนต์ 1-2 ประโยค
กติกา:
- ห้ามยกเนื้อเพลงมาเป็นประโยค (ลิขสิทธิ์) ให้เล่าความหมายด้วยคำพูดของเราเอง อ้างได้แค่คำสั้นๆ ไม่เกิน 3-4 คำ
- ข้อมูลเบื้องหลัง/ศิลปิน ใส่เฉพาะที่แน่ใจว่าจริง ไม่แน่ใจให้พูดเป็นการตีความ ("เรามองว่า...")
- ใช้ "เรา" ไม่ใช้ ผม/ฉัน · ห้ามอีโมจิ/สัญลักษณ์
- "imgs": คำค้นภาพภาษาอังกฤษ 2-5 คำ ต่อท่อนใน parts (จำนวนเท่า parts) เป็นภาพบรรยากาศ/สิ่งที่เพลงเปรียบ
  เช่น "sunrise over mountains", "person walking alone rain" ห้ามใส่ชื่อคน/ศิลปิน
ตอบ JSON อย่างเดียว: {{"title": "ชื่อคลิปไทยชวนดู", "summary": "สรุป 2-3 ประโยค", "intro": "...", "parts": ["...", "..."], "imgs": ["...", "..."], "outro": "..."}}"""


def _audio(src: Path, out: Path, secs: float = 420) -> Path | None:
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-t", f"{secs:.0f}", "-vn", "-ac", "1",
                        "-ar", "24000", "-c:a", "libopus", "-b:a", "32k", str(out)], capture_output=True, timeout=40)
        return out if out.exists() and out.stat().st_size > 1000 else None
    except Exception:
        return None


def gemini_hook(audio: Path, dur: float, cap: float = 60) -> tuple[float, float] | None:
    part = [{"inline_data": {"mime_type": "audio/ogg", "data": base64.b64encode(audio.read_bytes()).decode()}}]
    ex = cf.ThreadPoolExecutor(1)
    try:
        d = P._parse_json(ex.submit(P._ask_gemini, HOOK_PROMPT, part).result(timeout=cap))
        a, b = float(d["start"]), float(d["end"])
        if 0 <= a < b <= dur + 1 and 4 <= b - a <= 30:
            return a, b
        print("🎵 Gemini บอกช่วงฮุคแปลกๆ ไม่ใช้:", d)
    except Exception as e:
        print("🎵 Gemini หาฮุคไม่ได้/ไม่ทัน:", str(e)[:150] or type(e).__name__)
    finally:
        ex.shutdown(wait=False)
    return None


def repeat_hook(src: Path, dur: float, L: float = 10.0) -> tuple[float, float] | None:
    """ท่อนที่ (1) มีท่อนหน้าตาเหมือนกันวนกลับมาอีกในเพลง และ (2) ดัง/แน่นกว่าส่วนอื่น = ฮุค (คอรัส)"""
    SR, hop = 11025, 0.5
    try:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-t", "420", "-i", str(src), "-ac", "1", "-ar", str(SR),
                              "-f", "f32le", "-"], capture_output=True, timeout=60).stdout
    except Exception:
        return None
    x = np.frombuffer(raw, np.float32)
    H = int(SR * hop)
    n = len(x) // H
    if n < 60:
        return None
    fr = x[:n * H].reshape(n, H) * np.hanning(H).astype(np.float32)
    mag = np.abs(np.fft.rfft(fr, axis=1))
    # 24 แถบความถี่แบบ log (คร่าวๆ คล้าย chroma/mel) → เวกเตอร์ "หน้าตาเสียง" ต่อ 0.5 วิ
    edges = np.unique(np.geomspace(3, mag.shape[1] - 1, 25).astype(int))
    F = np.stack([mag[:, a:b].mean(1) for a, b in zip(edges[:-1], edges[1:])], 1)
    F = np.log1p(F * 50)
    F = F - F.mean(1, keepdims=True)
    F /= np.linalg.norm(F, axis=1, keepdims=True) + 1e-9
    S = F @ F.T
    w = int(L / hop)
    if n <= w * 3:
        return None
    rep = np.full(n - w, -1.0)
    for k in range(int(15 / hop), n - w):  # ซ้ำกันห่างอย่างน้อย 15 วิ
        d = np.diagonal(S, k)
        c = np.convolve(d, np.ones(w) / w, "valid")  # c[i] = ความเหมือนของช่วง i..i+w กับ i+k..i+k+w
        m = len(c)
        rep[:min(m, n - w)] = np.maximum(rep[:min(m, n - w)], c[:n - w])
        j = np.arange(k, k + m)
        ok = j < n - w
        rep[j[ok]] = np.maximum(rep[j[ok]], c[ok])
    rms = np.sqrt((fr ** 2).mean(1))
    loud = np.convolve(rms, np.ones(w) / w, "valid")[:n - w]
    loud = (loud - loud.mean()) / (loud.std() + 1e-9)
    edge = np.ones(n - w)
    edge[: int(10 / hop)] = 0.5  # อินโทร/เอาท์โทร มักไม่ใช่ฮุค
    edge[-int(10 / hop):] = 0.5
    score = (rep - rep.mean()) / (rep.std() + 1e-9) + 0.6 * loud
    score *= edge
    i = int(np.argmax(score))
    return i * hop, min(dur, i * hop + L)


def _snap(t: float, beats: list[float], lim: float = 0.6) -> float:
    if not beats:
        return t
    b = min(beats, key=lambda x: abs(x - t))
    return b if abs(b - t) <= lim else t


def find_hook(src: Path, dur: float, work: Path) -> tuple[float, float, str]:
    t0 = time.time()
    hk, how = None, ""
    au = _audio(src, work / "_song.ogg")
    if au:
        hk, how = gemini_hook(au, dur), "Gemini ฟังเพลง"
        au.unlink(missing_ok=True)
    if not hk:
        hk, how = repeat_hook(src, dur), "หาท่อนที่วนซ้ำ"
    if not hk:  # หาไม่ได้เลย → ราว 1 ใน 3 ของเพลง (คอรัสแรกมักอยู่แถวนั้น)
        hk, how = (dur * 0.33, dur * 0.33 + 10), "เดาตำแหน่ง"
    a, b = hk
    try:
        import beats as BT
        bts, _ = BT.detect(src, secs=min(dur, 420))
    except Exception:
        bts = []
    a = _snap(a, bts)
    b = max(a + HOOK[0], min(a + HOOK[1], b))
    b = min(dur, _snap(b, bts, 0.4))
    print(f"⏱ 🎵 หาท่อนฮุค ({how}) {P.fmt_time(a)}-{P.fmt_time(b)} ใน {time.time() - t0:.0f} วิ")
    return a, b, how


def _ranges(dur: float, a: float, b: float, lens: list[float]) -> list[float]:
    """จุดเริ่มภาพ MV สำหรับแต่ละท่อนพากย์ — เรียงตามเพลง ไม่ทับช่วงฮุค กระจายทั้งเพลง"""
    free = [(0.0, max(0.0, a - 1.0)), (min(dur, b + 1.0), dur)]
    total = sum(max(0.0, y - x) for x, y in free)
    out, pos = [], 0.0
    span = total / max(1, len(lens))
    for k, ln in enumerate(lens):
        want = k * span
        acc = 0.0
        for x, y in free:
            if want <= acc + (y - x):
                st = x + (want - acc)
                break
            acc += y - x
        else:
            st = max(0.0, dur - ln)
        st = max(st, pos)
        if st + ln > dur:
            st = max(0.0, dur - ln)
        out.append(st)
        pos = st + ln
    return out


def _still_clip(img: Path, src: Path, a0: float, L: float, out: Path, W: int, H: int) -> bool:
    """ภาพนิ่งซูมช้าๆ + เสียงเพลงช่วงเดียวกัน (ให้เพลงคลอใต้เสียงพากย์เหมือนช่วง MV) · เพดาน 40 วิ"""
    fr = int(L * 30) + 30
    vf = (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},"
          f"zoompan=z='min(1+0.0009*on,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={fr}:s={W}x{H}:fps=30,"
          f"format=yuv420p")
    try:
        P.run(["ffmpeg", "-y", "-hide_banner", "-loop", "1", "-t", f"{L:.2f}", "-i", str(img),
               "-ss", f"{a0:.2f}", "-t", f"{L:.2f}", "-i", str(src), "-map", "0:v", "-map", "1:a?", "-vf", vf,
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k",
               "-t", f"{L:.2f}", str(out)], timeout=40)
        return out.exists()
    except Exception as e:
        print("🎵 ทำภาพประกอบเป็นคลิปไม่ได้:", str(e)[-150:])
        return False


def add_photos(clips: list[dict], imgs: list[str], src: Path, work: Path, cap: float = 60.0) -> int:
    """🖼 ช่วงพากย์ใช้ภาพจริงจากเน็ต (ตรงความหมายเพลง · การ์ดจอตรวจว่าตรงคำค้น) สลับกับภาพ MV — ภาพไม่ซ้ำทั้งคลิป
    ไม่เจอ/เกินเพดาน = ใช้ภาพ MV แบบเดิม · ไม่ใช้ภาพบุคคล (ไม่ค้นชื่อศิลปิน)"""
    import story as ST
    t0, n = time.time(), 0
    info = P.probe(src)
    w0, h0 = int(info.get("width") or 1920), int(info.get("height") or 1080)
    W, H = (1920, 1080) if w0 >= h0 else (1080, 1920)
    sd = work / "songimg"
    sd.mkdir(exist_ok=True)
    talk = [c for c in clips if c.get("narration") and not c.get("keep_audio")]
    for k, c in enumerate(talk):
        if k % 2 == 0 and len(talk) > 2:
            continue  # สลับ: ท่อนคู่ใช้ภาพ MV · ท่อนคี่ใช้ภาพจากเน็ต (คลิปยังเห็น MV/ศิลปิน)
        q = (imgs[min(k, len(imgs) - 1)] if imgs else "").strip()
        if not q or re.search(r"[ก-๙]", q) or time.time() - t0 > cap:
            continue
        try:
            names = ST.photo_first({"narration": c["narration"]}, 900 + k, sd, 3, query=q)
        except Exception as e:
            print("🎵 หาภาพประกอบไม่ได้:", str(e)[:120])
            continue
        if not names:
            continue
        L = float(c["end"]) - float(c["start"]) + 2.0
        out = work / f"song_{k:02}.mp4"
        if _still_clip(sd / ST.poster(names[0]), src, float(c["start"]), L, out, W, H):
            c["src"] = f"{work.name}/{out.name}"
            c["start"], c["end"] = 0.0, L - 2.0
            c["img_q"] = q
            n += 1
    print(f"⏱ 🖼 ภาพประกอบช่วงพากย์ {n} ท่อน ใน {time.time() - t0:.0f} วิ")
    return n


def make_song_plan(segs: list[dict], provider: str, target: float, dur: float, title: str,
                   src: Path, work: Path) -> dict:
    if provider == "none":
        raise RuntimeError("🎵 วิเคราะห์เพลงต้องใช้ AI เขียนบท — เลือก Gemini/Claude/Ollama ใน \"ใช้อะไรสรุปเนื้อหา\"")
    a, b, how = find_hook(src, dur, work)
    narr_secs = max(20.0, target - TEASE - (b - a))
    lyr = "\n".join(f"{s['start']:.0f}s: {s['text']}" for s in (segs or []))[:6000] or "(ไม่มีคำร้องที่ถอดได้)"
    raw = P.ask_ai(provider, SONG_PROMPT.format(title=title[:300] or "-", h0=a, h1=b, lyrics=lyr, chars=int(narr_secs * 11)))
    d = P._parse_json(raw)
    intro = P.clean_text(str(d.get("intro") or ""))
    parts = [P.clean_text(str(x)) for x in (d.get("parts") or []) if str(x).strip()][:4]
    outro = P.clean_text(str(d.get("outro") or ""))
    if not parts:
        raise RuntimeError("AI เขียนบทวิเคราะห์เพลงไม่ได้ ลองใหม่อีกครั้ง")
    body = ([intro + " " + parts[0]] if intro else [parts[0]]) + parts[1:]
    est = lambda t: max(3.0, len(re.sub(r"\s", "", t)) / 11.0 + 0.8)
    starts = _ranges(dur, a, b, [est(t) for t in body] + [est(outro)] if outro else [est(t) for t in body])
    clips = [{"start": a, "end": min(dur, a + TEASE), "narration": "", "keep_audio": True, "orig_vol": 1.0, "song": "tease"}]
    for t, st in zip(body, starts):
        clips.append({"start": st, "end": min(dur, st + est(t)), "narration": t, "orig_vol": UNDER, "fit": True})
    clips.append({"start": a, "end": b, "narration": "", "keep_audio": True, "orig_vol": 1.0, "song": "hook"})
    if outro:
        st = starts[len(body)] if len(starts) > len(body) else min(b + 1, max(0.0, dur - est(outro)))
        clips.append({"start": st, "end": min(dur, st + est(outro)), "narration": outro, "orig_vol": UNDER, "fit": True})
    try:
        nimg = add_photos(clips, [str(x) for x in (d.get("imgs") or []) if str(x).strip()], src, work)
    except Exception as e:
        nimg = 0
        print("🎵 ใส่ภาพประกอบไม่ได้ (ใช้ภาพ MV):", str(e)[:150])
    note = (f"🖼 ภาพจากเน็ต {nimg} ท่อน · " if nimg else "") + f"🎵 ท่อนฮุค {P.fmt_time(a)}-{P.fmt_time(b)} ({how}) · ไม่ใส่เนื้อเพลงบนจอ · ใช้เสียงเพลงจริง YouTube มักเคลมลิขสิทธิ์"
    return {"title": str(d.get("title") or title), "summary": str(d.get("summary") or ""), "clips": clips,
            "note": note, "song": {"hook": [a, b], "how": how}}
