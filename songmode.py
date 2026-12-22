"""🎵 โหมดวิเคราะห์เพลง (หน้าสรุปจากลิงก์ · แบบสรุป = วิเคราะห์เพลง)
โครงคลิป (บอสกำหนด): เกริ่นสั้นๆ → ความหมายเพลงสั้นๆ (เพลงคลอเบาๆ) → เข้าท่อนฮุคเต็มๆ 12-20 วิ (ลงบีต) แล้วจบ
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

HOOK_MAX = 45.0      # ฮุคร้องจนจบท่อนคอรัส ยาวได้ไม่เกินนี้ (บอส: 20 วิสั้นไป)
HOOK = (25.0, 35.0)  # ฮุคปิดคลิป (วิ) — บอส: เกริ่น → ความหมายสั้นๆ → เข้าฮุคแล้วจบ
UNDER = 0.0          # ช่วงพากย์ไม่มีเพลงคลอ (บอส) — เพลงค่อยๆ ขึ้นช่วงท้ายพากย์แล้วต่อเข้าฮุค
LEAD = 8.0           # เพลงก่อนฮุคเริ่มคลอเบาๆ ค่อยๆ ดังขึ้นช่วงท้ายพากย์ แล้วตัดเข้าฮุค (วิ)

HOOK_PROMPT = """ฟังเพลงนี้ทั้งเพลง แล้วบอกช่วงเวลา "ท่อนฮุค" (ท่อนที่ติดหูที่สุด มักเป็นคอรัสที่วนซ้ำ ดังและพีคที่สุด)
เลือกครั้งที่ฮุคมาเต็มที่และชัดที่สุด ยาว 25-45 วินาที ให้ครบทั้งท่อน เริ่มตรงต้นประโยคของท่อนนั้น จบตรงท้ายประโยค
ตอบ JSON อย่างเดียว: {"start": 61.5, "end": 72.0}"""

SONG_PROMPT = """คุณเป็นผู้เล่าเรื่องช่อง YouTube ภาษาไทย คลิปสั้นวิเคราะห์เพลง น้ำเสียงเป็นกันเอง กระชับ
เพลง/ชื่อคลิป: {title}
คำถอดเสียงจากเพลง (ใช้ทำความเข้าใจความหมายเท่านั้น อาจสะกดผิด):
{lyrics}

โครงคลิป: เกริ่นสั้นๆ → เล่าความหมายเพลงสั้นๆ → เข้าท่อนฮุคของเพลงแล้วจบ (หลังฮุคไม่มีพากย์)
เขียนบทพากย์รวมประมาณ {chars} ตัวอักษร (อ่านราว 11 ตัวอักษรต่อวินาที):
- "intro": เกริ่น 1 ประโยคสั้นๆ ดึงคนดูทันที (เช่น ชวนสงสัยว่าเพลงนี้จริงๆ พูดถึงอะไร / ทำไมคนฟังแล้วร้องไห้)
- "meaning": ความหมายของเพลง 2-3 ประโยคสั้นๆ ตรงประเด็น (เพลงสื่อถึงอะไร + มุมมองของเรา 1 ประโยค)
  ประโยคสุดท้ายต้องพาเข้าท่อนฮุคแบบลื่นๆ (เช่น "และท่อนนี้แหละ ที่บอกทุกอย่าง")
กติกา:
- ห้ามยกเนื้อเพลงมาเป็นประโยค (ลิขสิทธิ์) ให้เล่าความหมายด้วยคำพูดของเราเอง อ้างได้แค่คำสั้นๆ ไม่เกิน 3-4 คำ
- ข้อมูลเบื้องหลัง/ศิลปิน ใส่เฉพาะที่แน่ใจว่าจริง ไม่แน่ใจให้พูดเป็นการตีความ ("เรามองว่า...")
- ใช้ "เรา" ไม่ใช้ ผม/ฉัน · ห้ามอีโมจิ/สัญลักษณ์ · ห้ามยืดเยื้อ
- "img": คำค้นภาพภาษาอังกฤษ 2-5 คำ เป็นภาพบรรยากาศ/สิ่งที่เพลงเปรียบ ใช้ประกอบช่วง meaning ห้ามใส่ชื่อคน/ศิลปิน
ตอบ JSON อย่างเดียว: {{"title": "ชื่อคลิปไทยชวนดู", "summary": "สรุป 1-2 ประโยค", "intro": "...", "meaning": "...", "img": "..."}}"""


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
        if 0 <= a < b <= dur + 1 and 4 <= b - a <= 60:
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


def lyrics(src: Path, work: Path, model: str, dur: float, cap: float = 120) -> list[dict]:
    """ถอดเนื้อร้องทั้งเพลงแบบไม่ตัดช่วงดนตรีทิ้ง (ถอดเสียงปกติตัดเสียงเพลงทิ้งจนเหลือไม่กี่ประโยค) · เพดาน 2 นาที"""
    wav = work / "_lyrics.wav"
    ex = cf.ThreadPoolExecutor(1)
    try:
        P.extract_audio(src, wav)

        def go():
            m = P._load_whisper(model)
            segs, _ = m.transcribe(P.load_wav(wav), language="th", vad_filter=False, beam_size=1,
                                   condition_on_previous_text=False, word_timestamps=True)
            # เริ่มที่คำแรกจริง (ต้นประโยคมักรวมช่วงดนตรีก่อนร้อง)
            return [{"start": round(x.words[0].start if x.words else x.start, 2), "end": round(x.end, 2), "text": x.text.strip()} for x in segs if x.text.strip()]
        return ex.submit(go).result(timeout=cap)
    except Exception as e:
        print("🎵 ถอดเนื้อร้องไม่ได้/ไม่ทัน:", str(e)[:120] or type(e).__name__)
        return []
    finally:
        ex.shutdown(wait=False)
        try:
            wav.unlink(missing_ok=True)
        except Exception:
            pass


def _norm(t: str) -> str:
    return re.sub(r"[\s\W_]+", "", t or "").lower()


HOOK_CHECK = """เพลง: {title}
เนื้อร้องที่ถอดได้ (เวลา นาที:วินาที อาจสะกดผิด):
{lyrics}

ท่อนที่วนกลับมาร้องซ้ำในเพลง (ผู้สมัครเป็น "ท่อนฮุค"):
{cands}

เลือกผู้สมัครที่เป็น "ท่อนฮุค" จริง = ท่อนคอรัสหลักที่ติดหูที่สุด คนจำเพลงนี้ได้จากท่อนนี้ มักมีชื่อเพลงอยู่
ห้ามเลือก: ท่อนจบเพลง/เอาท์โทร (ร้องซ้ำเบาๆ ก่อนเพลงจบ), ท่อนแยก (bridge), อินโทร, ท่อนเวิร์ส
ถ้ารู้จักเพลงนี้ ให้ใช้ความรู้ว่าฮุคจริงคือท่อนไหนด้วย
ตอบ JSON อย่างเดียว: {{"pick": 2, "why": "สั้นๆ"}}"""


def _mmss(t: float) -> str:
    return f"{int(t // 60)}:{int(t % 60):02}"


def lyric_hook(segs: list[dict], title: str, dur: float, provider: str = "") -> tuple[float, float] | None:
    """ฮุค = ท่อนที่ "วนกลับมาร้องซ้ำ" (คอรัส) — ทำผู้สมัครทุกรอบที่ร้องซ้ำ (ตัดท่อนท้ายเพลง/เอาท์โทรออก)
    แล้วให้ AI อ่านเนื้อร้องทั้งเพลงช่วยตรวจว่ารอบไหนคือฮุคจริง (เพดาน 30 วิ) · AI ไม่ตอบ = คอรัสรอบ 2 ที่ไม่ใช่ช่วงท้ายเพลง
    ถ้ามีชื่อเพลงในท่อนนั้น: ฮุคเริ่มประโยคก่อนชื่อเพลง ร้องต่อจนจบประโยคชื่อเพลงรอบถัดไป"""
    from difflib import SequenceMatcher
    raw = [x for x in segs if len(_norm(x["text"])) >= 4]
    L = [(float(x["start"]), float(x["end"]), _norm(x["text"])) for x in raw]
    n = len(L)
    if n < 6:
        return None
    sim = lambda a, b: SequenceMatcher(None, a, b).ratio()
    rep = [sum(1 for j in range(n) if abs(L[j][0] - L[i][0]) > 20 and sim(L[i][2], L[j][2]) >= 0.55) for i in range(n)]
    # ช่วงคอรัส = ประโยคที่ซ้ำติดกัน (ห่างกันไม่เกิน 4 วิ)
    blocks, cur = [], []
    for i in range(n):
        if rep[i] >= 1 and (not cur or L[i][0] - L[cur[-1]][1] <= 4.0):
            cur.append(i)
        else:
            if len(cur) >= 2:
                blocks.append(cur)
            cur = [i] if rep[i] >= 1 else []
    if len(cur) >= 2:
        blocks.append(cur)
    if not blocks:
        return None
    m = re.search(r"-\s*([^(\[|]+)", title or "")
    th = re.findall(r"[ก-๙]+", re.split(r"\b(?:ft|feat)\b", m.group(1), flags=re.I)[0]) if m else []
    tw = max(th, key=len) if th else ""  # ชื่อเพลงภาษาไทย (ตัด ft./ภาษาอังกฤษออก)
    tw = tw if len(tw) >= 3 else ""
    is_t = lambda i: bool(tw) and (tw in L[i][2] or sim(tw, L[i][2][-len(tw):]) >= 0.7)
    big = max(len(b) for b in blocks)
    good = [b for b in blocks if len(b) >= max(2, big // 2)]
    # ❌ ตัดรอบที่อยู่ช่วงท้ายเพลง (เอาท์โทร/ร้องซ้ำก่อนจบ) — บอสเจอ "เอาท่อนจะจบเพลงมา ฟีลไม่ได้"
    early = [b for b in good if L[b[0]][0] < dur * 0.78 and L[b[-1]][1] < dur - 12]
    good = early or good[:1]

    def window(pick: list[int]) -> tuple[float, float, bool]:
        tline = next((i for i in pick if is_t(i)), None)
        if tline is not None:
            si = tline - 1 if tline - 1 in pick and L[tline][0] - L[tline - 1][1] <= 3.0 else tline
            st = L[si][0]
            end, last_t = st, None
            for i in range(si, n):  # ร้องต่อเนื่องจากต้นฮุค (ทุกประโยค ไม่ใช่แค่ประโยคที่ถอดได้ว่าซ้ำ)
                if L[i][1] - st > 36 or (i > si and L[i][0] - L[i - 1][1] > 3.0):
                    break
                if L[i][1] - st <= 22:
                    end = L[i][1]
                if is_t(i) and L[i][1] - st >= HOOK[0]:
                    last_t = L[i][1]
            end = max(end, last_t or 0)
        else:
            st = L[pick[0]][0]
            end = st
        # 🎵 ร้องต่อจนจบท่อนคอรัส: ประโยคติดกันไปเรื่อยๆ จบที่ประโยคที่ร้องซ้ำประโยคสุดท้าย (ไม่ตัดกลางท่อน)
        if tline is None or end - st < HOOK[0]:
            i0 = next(i for i in range(n) if L[i][0] >= st - 0.01)
            for i in range(i0, n):
                if L[i][1] - st > HOOK_MAX or (i > i0 and L[i][0] - L[i - 1][1] > 3.0):
                    break
                if rep[i] or L[i][1] - st <= HOOK[0]:
                    end = max(end, L[i][1])
        if end - st < 12:
            end = min(dur, st + HOOK[0])
        return st, end, tline is not None

    cands = []
    for b in good:  # ไม่เอาผู้สมัครที่ซ้อนอยู่ในรอบก่อนหน้า (ท่อนเดียวกัน)
        w = window(b)
        if not any(a0 - 1 <= w[0] < b0 for a0, b0, _ in cands):
            cands.append(w)
    k = 1 if len(cands) >= 2 else 0  # ค่าตั้งต้น: คอรัสรอบ 2
    how = f"คอรัสรอบ {k + 1}"
    if provider and provider != "none" and len(cands) >= 2:
        txt = lambda a, b: " / ".join(x["text"].strip() for x in raw if a - 0.5 <= float(x["start"]) < b)[:300]
        prompt = HOOK_CHECK.format(
            title=title[:200] or "-",
            lyrics="\n".join(f"{_mmss(float(x['start']))} {x['text'].strip()}" for x in raw)[:5000],
            cands="\n".join(f"{j + 1}) {_mmss(a)}-{_mmss(b)}: {txt(a, b)}" for j, (a, b, _) in enumerate(cands)))
        ex = cf.ThreadPoolExecutor(1)
        try:
            d = P._parse_json(ex.submit(P.ask_ai, provider, prompt).result(timeout=30))
            j = int(d.get("pick")) - 1
            if 0 <= j < len(cands):
                k, how = j, f"AI ตรวจแล้วเลือกรอบ {j + 1}/{len(cands)} ({str(d.get('why') or '')[:60]})"
        except Exception as e:
            print("🎵 AI ตรวจท่อนฮุคไม่ได้/ไม่ทัน (ใช้คอรัสรอบ 2):", str(e)[:120] or type(e).__name__)
        finally:
            ex.shutdown(wait=False)
    st, end, ht = cands[k]
    print(f"🎵 ฮุคจากเนื้อร้อง: ผู้สมัคร {len(cands)} รอบ · {how}" + (" · จบที่ประโยคชื่อเพลง" if ht else ""))
    return st, end


def _snap(t: float, beats: list[float], lim: float = 0.6) -> float:
    if not beats:
        return t
    b = min(beats, key=lambda x: abs(x - t))
    return b if abs(b - t) <= lim else t


def find_hook(src: Path, dur: float, work: Path, title: str = "", model: str = "small",
              provider: str = "") -> tuple[float, float, str]:
    t0 = time.time()
    hk, how = None, ""
    ly = lyrics(src, work, model, dur)
    if ly:  # แม่นสุด: ท่อนที่ร้องซ้ำจริง (Gemini รุ่นเล็กเคยชี้ท่อนแยกผิดเป็นฮุค)
        hk = lyric_hook(ly, title, dur, provider)
        how = "ท่อนที่ร้องซ้ำ"
    au = _audio(src, work / "_song.ogg") if not hk else None
    if au:
        hk, how = gemini_hook(au, dur), "Gemini ฟังเพลง"
        if hk and hk[0] > dur * 0.8:  # ไม่เอาช่วงท้ายเพลง
            print("🎵 Gemini ชี้ช่วงท้ายเพลง — ไม่ใช้")
            hk = None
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
    if how == "ท่อนที่ร้องซ้ำ":  # จบตรงท้ายประโยคอยู่แล้ว ไม่ยืดเลยท่อน
        b = min(a + HOOK_MAX + 1, max(a + 12, b))
    else:
        b = max(a + HOOK[0], min(a + HOOK_MAX, b))
    b = min(dur, _snap(b, bts, 0.4))
    print(f"⏱ 🎵 หาท่อนฮุค ({how}) {P.fmt_time(a)}-{P.fmt_time(b)} ใน {time.time() - t0:.0f} วิ")
    return a, b, how


def _skip_black(src: Path, t: float, dur: float) -> float:
    """ภาพช่วงเริ่มที่ t ยังเป็นจอดำ/กำลังจางเข้า (MV มักเปิดจากดำ) → เลื่อนไปจุดที่เห็นภาพแล้ว · ดู 12 วิ เพดาน 15 วิ"""
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{t:.2f}", "-t", "12", "-i", str(src), "-an",
                            "-vf", "scale=320:-2,blackdetect=d=0.05:pix_th=0.10:pic_th=0.95", "-f", "null", "-"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
    except Exception:
        return t
    cur = 0.0
    for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", r.stderr or ""):
        if float(a) <= cur + 0.6:
            cur = float(b)
    if cur <= 0 or t + cur + 0.6 > dur - 5:
        return t
    print(f"🎵 ข้ามจอดำต้นช่วง {cur:.1f} วิ")
    return t + cur + 0.6  # เผื่อช่วงจางเข้าให้ภาพสว่างเต็ม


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
        if k % 2 == 0:
            continue  # ท่อนแรก (เกริ่น) ใช้ภาพ MV เห็นศิลปิน · ท่อนความหมายใช้ภาพจากเน็ต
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
                   src: Path, work: Path, model: str = "small") -> dict:
    if provider == "none":
        raise RuntimeError("🎵 วิเคราะห์เพลงต้องใช้ AI เขียนบท — เลือก Gemini/Claude/Ollama ใน \"ใช้อะไรสรุปเนื้อหา\"")
    a, b, how = find_hook(src, dur, work, title, model, provider)
    narr_secs = min(22.0, max(12.0, min(target, 59.0) - (b - a)))
    lyr = "\n".join(f"{s['start']:.0f}s: {s['text']}" for s in (segs or []))[:6000] or "(ไม่มีคำร้องที่ถอดได้)"
    raw = P.ask_ai(provider, SONG_PROMPT.format(title=title[:300] or "-", lyrics=lyr, chars=int(narr_secs * 11)))
    d = P._parse_json(raw)
    intro = P.clean_text(str(d.get("intro") or ""))
    meaning = P.clean_text(str(d.get("meaning") or " ".join(str(x) for x in (d.get("parts") or []))))
    if not meaning:
        raise RuntimeError("AI เขียนบทวิเคราะห์เพลงไม่ได้ ลองใหม่อีกครั้ง")
    body = [t for t in (intro, meaning) if t]
    est = lambda t: max(3.0, len(re.sub(r"\s", "", t)) / 11.0 + 0.8)
    starts = [_skip_black(src, x, dur) for x in _ranges(dur, a, b, [est(t) for t in body])]
    clips = [{"start": st, "end": min(dur, st + est(t)), "narration": t, "orig_vol": UNDER, "fit": True}
             for t, st in zip(body, starts)]
    for c in clips:  # บอส: เพลงคลอตั้งแต่ต้นคลิป ต่อเนื่อง แล้วค่อยๆ ดังขึ้นจนตัดเข้าฮุค (คำนวณตอนตัดต่อ)
        c["bed"] = True
    clips.append({"start": a, "end": b, "narration": "", "keep_audio": True, "orig_vol": 1.0, "song": "hook",
                  "fade_out": 1.5})
    d["imgs"] = [str(d.get("img") or "")] * 2
    try:
        nimg = add_photos(clips, [str(x) for x in (d.get("imgs") or []) if str(x).strip()], src, work)
    except Exception as e:
        nimg = 0
        print("🎵 ใส่ภาพประกอบไม่ได้ (ใช้ภาพ MV):", str(e)[:150])
    note = (f"🖼 ภาพจากเน็ต {nimg} ท่อน · " if nimg else "") + f"🎵 ท่อนฮุค {P.fmt_time(a)}-{P.fmt_time(b)} ({how}) · ไม่ใส่เนื้อเพลงบนจอ · ใช้เสียงเพลงจริง YouTube มักเคลมลิขสิทธิ์"
    return {"title": str(d.get("title") or title), "summary": str(d.get("summary") or ""), "clips": clips,
            "note": note, "song": {"hook": [a, b], "how": how}}
