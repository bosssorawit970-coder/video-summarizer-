"""
เสียงพากย์ทางเลือก
  • Gemini TTS — เสียง AI เหมือนคนจริง สั่งอารมณ์ได้ (ใช้คีย์ GEMINI_API_KEY)
  • โคลนเสียงตัวเอง — ThonburianTTS (F5-TTS ภาษาไทย, biodatlab)
    ⚠️ สัญญาอนุญาตโมเดล CC BY-NC-SA 4.0 = ห้ามใช้เชิงพาณิชย์
ถ้าใช้ไม่ได้ (โควตาเต็ม/ไม่มีการ์ดจอ/ติดตั้งไม่สำเร็จ) ผู้เรียกจะถอยไปใช้เสียง Edge TTS เดิม
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

# ───────────────────────── Gemini TTS ─────────────────────────

GEMINI_VOICES = [
    ("Kore", "หญิง เสียงหนักแน่น"),
    ("Leda", "หญิง สดใส"),
    ("Aoede", "หญิง นุ่มสบาย"),
    ("Puck", "ชาย ร่าเริง"),
    ("Charon", "ชาย ทุ้ม น่าเชื่อถือ"),
    ("Fenrir", "ชาย ตื่นเต้น"),
]

# (ชื่อไทย, สไตล์การพูด) — สไตล์เป็น "คำกำกับ" ห้ามให้โมเดลอ่านออกเสียง (ดู _tts_prompt)
TONES = {
    "natural": ("เป็นธรรมชาติ", ""),
    "caster": ("แคสเตอร์เกม ตื่นเต้น", "Hyped, energetic Thai esports caster. Fast, punchy, rising excitement."),
    "story": ("เล่าเรื่อง น่าติดตาม", "Engaging Thai storyteller, warm and expressive, natural pauses between ideas."),
    "horror": ("เรื่องผี หลอนๆ", "Eerie Thai ghost-story narrator, low and suspenseful, slow with tense pauses."),
    "bright": ("สดใส ร่าเริง", "Bright, cheerful, upbeat Thai presenter with a smile in the voice."),
    "calm": ("สุภาพ นุ่มนวล", "Warm, gentle Thai documentary narrator, smooth and sincere."),
}


def _tts_prompt(text: str, tone: str) -> str:
    """สไตล์ใส่เป็นหัวข้อกำกับ + บอกชัดว่าพูดเฉพาะใต้ TRANSCRIPT
    (เดิมเขียนคำสั่งต่อหน้าบท → โมเดลอ่านคำสั่งภาษาอังกฤษออกเสียงไปด้วย)"""
    style = TONES.get(tone, TONES["natural"])[1]
    if not style:
        return text  # ไม่มีสไตล์ = ส่งบทล้วนๆ ปลอดภัยที่สุด
    return ("Synthesize speech for the performance below. Everything above the transcript is direction only, "
            "do NOT speak it. Speak ONLY the Thai lines under #### TRANSCRIPT, word for word.\n\n"
            f"### PERFORMANCE\nStyle: {style}\nLanguage: Thai (th-TH), native Thai pronunciation.\n\n"
            f"#### TRANSCRIPT\n{text}")


def _too_long(seconds: float, text: str) -> bool:
    """เสียงยาวผิดปกติเทียบกับความยาวบท = โมเดลน่าจะอ่านคำกำกับออกมาด้วย"""
    chars = len("".join(text.split()))
    return seconds > chars / 9 + 2.5

def _tts_models() -> list[str]:
    import pipeline as P
    return P.gemini_models("tts") or ["gemini-3.8-flash-tts", "gemini-2.5-flash-preview-tts"]
_pinned: str | None = None   # รุ่นเสียง Gemini ที่ใช้ในงานนี้
_spent: dict[str, str] = {}   # รุ่นที่โควตาฟรีวันนี้หมดแล้ว {รุ่น: วันที่ (เวลาแปซิฟิก)} — แต่ละรุ่นมีโควตาของตัวเอง


def _pt_day() -> str:
    import datetime as _dt
    return (_dt.datetime.utcnow() - _dt.timedelta(hours=8)).date().isoformat()  # โควตารีเซ็ตเที่ยงคืนแปซิฟิก


def _alive_models() -> list[str]:
    return [m for m in _tts_models() if _spent.get(m) != _pt_day()]


def switch_model() -> bool:
    """รุ่นที่ใช้อยู่โควตาวันนี้หมดกลางคลิป แต่ยังมีรุ่นอื่นเหลือ → ปลดล็อก ให้ทำใหม่ทั้งคลิปด้วยรุ่นใหม่"""
    global _pinned, _gemini_off
    if _pinned and _spent.get(_pinned) == _pt_day() and _alive_models():
        _pinned, _gemini_off = None, None
        return True
    return False
_gemini_off: str | None = None   # โควตาเต็ม/ใช้ไม่ได้ → ไม่ต้องลองซ้ำทุกฉากในรอบนี้


def gemini_ready() -> bool:
    return bool((os.environ.get("GEMINI_API_KEY") or "").strip())


def _to_mp3(raw: bytes, mime: str, out: Path, rate: int) -> None:
    """แปลงเสียงที่ Gemini ส่งมา (PCM 24kHz หรือ WAV) เป็น mp3 + ปรับความเร็ว"""
    tmp = out.with_suffix(".raw")
    tmp.write_bytes(raw)
    tempo = max(0.6, min(1.6, 1 + rate / 100))
    if raw[:4] == b"RIFF":
        src = ["-i", str(tmp)]
    else:
        m = re.search(r"rate=(\d+)", mime or "")
        src = ["-f", "s16le", "-ar", m.group(1) if m else "24000", "-ac", "1", "-i", str(tmp)]
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *src, "-af", f"atempo={tempo:.3f}",
                        "-c:a", "libmp3lame", "-q:a", "3", str(out)], check=True)
    finally:
        tmp.unlink(missing_ok=True)


def gemini_tts(text: str, out: Path, voice: str, tone: str = "natural", rate: int = 0) -> None:
    global _gemini_off
    if _gemini_off:
        raise RuntimeError(_gemini_off)
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("ยังไม่ได้ใส่คีย์ Gemini")
    if TONES.get(tone, TONES["natural"])[1]:
        try:
            _gemini_call(_tts_prompt(text, tone), out, voice, rate, key)
            dur = _duration(out)
            if not _too_long(dur, text):
                return
            print(f"เสียง Gemini ยาวผิดปกติ ({dur:.1f} วิ) อาจอ่านคำกำกับออกมา → สร้างใหม่แบบบทล้วน")
        except RuntimeError:
            if _gemini_off:
                raise
    _gemini_call(text, out, voice, rate, key)


def _silences(f: Path) -> list[tuple[float, float]]:
    """ช่วงเงียบในไฟล์เสียง [(เริ่ม, จบ)]"""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(f), "-af", "silencedetect=noise=-35dB:d=0.15",
                        "-f", "null", "-"], capture_output=True, text=True)
    st = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    return list(zip(st, en))


def _norm(t: str) -> str:
    """เทียบข้อความ: ตัดช่องว่าง/เครื่องหมาย เหลือตัวอักษรไทย อังกฤษ ตัวเลข"""
    return re.sub(r"[^0-9A-Za-z\u0E01-\u0E4E]", "", t or "").lower()


def _align_cuts(texts: list[str], audio: Path) -> list[float]:
    """หาจุดตัดระหว่างท่อนจาก "คำที่ได้ยินจริง": ถอดเสียง (Whisper ระดับคำ) → เทียบตัวอักษรกับบท
    → ตัดตรงช่องว่างระหว่างคำที่ตรงกับรอยต่อของท่อน · ไม่แน่ใจ → raise (ให้ไปทำทีละท่อนแทน)"""
    import difflib
    import pipeline as P
    try:
        model = P._load_whisper("small")
    except Exception:
        model = P._load_whisper("small", force_cpu=True)
    w16 = audio.with_suffix(".16k.wav")
    P.extract_audio(audio, w16)
    segs, _ = model.transcribe(P.load_wav(w16), language="th", word_timestamps=True, beam_size=5,
                               initial_prompt=" ".join(texts)[:400])
    segs = list(segs)
    w16.unlink(missing_ok=True)
    words = [(w.start, w.end, _norm(w.word)) for sg in segs for w in (sg.words or []) if _norm(w.word)]
    if not words:
        raise RuntimeError("ถอดเสียงไม่ได้")
    S, owner = "", []  # ตัวอักษรของคำที่ได้ยิน → คำที่เท่าไร
    for k, (_, _, w) in enumerate(words):
        S += w
        owner += [k] * len(w)
    T = [_norm(t) for t in texts]
    full = "".join(T)
    sm = difflib.SequenceMatcher(None, full, S, autojunk=False)
    if sm.ratio() < 0.6:
        raise RuntimeError(f"เสียงที่ได้ไม่ตรงกับบท ({sm.ratio():.0%})")
    blocks = sm.get_matching_blocks()

    def to_s(pos: int) -> int:  # ตำแหน่งในบท → ตำแหน่งในคำที่ได้ยิน
        best = None
        for bl in blocks:
            if bl.size and bl.a <= pos < bl.a + bl.size:
                return bl.b + (pos - bl.a)
            if bl.size and bl.a >= pos:
                return bl.b
            best = bl
        return len(S) - 1

    cuts, acc = [], 0
    for t in T[:-1]:
        acc += len(t)
        k = owner[min(len(owner) - 1, to_s(acc))]  # คำแรกของท่อนถัดไป
        prev_end = words[k - 1][1] if k > 0 else words[0][0]
        cuts.append((prev_end + words[k][0]) / 2)
    # ตรวจ: ความยาวแต่ละท่อนต้องสมเหตุผลกับจำนวนตัวอักษร (ต่างกันไม่เกิน 2.5 เท่า)
    end = words[-1][1]
    pts = [0.0] + cuts + [end]
    rate = end / max(1, len(full))
    for t, x0, x1 in zip(T, pts, pts[1:]):
        want = len(t) * rate
        if x1 - x0 < 0.25 or not (want / 2.5 <= x1 - x0 <= want * 2.5 + 0.6):
            raise RuntimeError("ตัดแบ่งท่อนไม่แน่ใจ")
    return cuts


def gemini_tts_batch(texts: list[str], outs: list[Path], voice: str, tone: str = "natural", rate: int = 0,
                     progress=None) -> None:
    """สร้างเสียง Gemini ทีละหลายท่อนในคำขอเดียว แล้วตัดแบ่งตามช่วงเงียบ
    (โควตาฟรีนับเป็น "จำนวนครั้งต่อวัน" ราว 10 ครั้ง — เดิมท่อนละ 1 ครั้ง คลิปเดียวก็หมด
    แบบนี้ทั้งคลิปใช้ 1-2 ครั้ง + น้ำเสียงต่อเนื่องเป็นคนเดียวกันทั้งคลิป)"""
    if _gemini_off:
        raise RuntimeError(_gemini_off)
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("ยังไม่ได้ใส่คีย์ Gemini")
    groups, cur, size = [], [], 0
    for k, t in enumerate(texts):
        n = len(t)
        if cur and size + n > 1500:
            groups.append(cur)
            cur, size = [], 0
        cur.append(k)
        size += n
    if cur:
        groups.append(cur)
    style = TONES.get(tone, TONES["natural"])[1]
    for g, idx in enumerate(groups):
        if progress:
            progress(f"สร้างเสียง Gemini ทั้งบทรวดเดียว ({g + 1}/{len(groups)})")
        part = [texts[k].strip() for k in idx]
        body = "\n\n".join(part)
        tmp = outs[idx[0]].with_name(f"gbatch_{g}.mp3")
        prompt = body
        if style or len(idx) > 1:
            prompt = ("Synthesize speech for the performance below. Everything above the transcript is direction only, "
                      "do NOT speak it. Speak ONLY the Thai lines under #### TRANSCRIPT, word for word, "
                      "with a short clear pause between paragraphs.\n\n"
                      f"### PERFORMANCE\nStyle: {style or 'Natural, clear Thai narrator.'}\n"
                      f"Language: Thai (th-TH), native Thai pronunciation.\n\n#### TRANSCRIPT\n{body}")
        _gemini_call(prompt, tmp, voice, rate, key)
        dur = _duration(tmp)
        if _too_long(dur * max(0.6, 1 + rate / 100), body):  # อ่านคำกำกับออกมาด้วย → ส่งบทล้วน
            print(f"เสียง Gemini ยาวผิดปกติ ({dur:.1f} วิ) → สร้างใหม่แบบบทล้วน")
            _gemini_call(body, tmp, voice, rate, key)
            dur = _duration(tmp)
        if len(idx) == 1:
            tmp.replace(outs[idx[0]])
            continue
        cuts = [0.0] + _align_cuts(part, tmp) + [dur]
        for j, k in enumerate(idx):
            a, b = cuts[j], cuts[j + 1]
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-ss", f"{a:.3f}", "-to", f"{b:.3f}",
                            "-c:a", "libmp3lame", "-q:a", "3", str(outs[k])], check=True)
        tmp.unlink(missing_ok=True)


def _duration(f: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _gemini_call(prompt: str, out: Path, voice: str, rate: int, key: str) -> None:
    global _gemini_off
    body = json.dumps({
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseModalities": ["AUDIO"],
                             "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}},
    }).encode()
    global _pinned
    last = "เรียกเสียง Gemini ไม่สำเร็จ"
    # รุ่นที่ใช้ได้แล้วในงานนี้ → ใช้รุ่นเดียวทั้งคลิป (คนละรุ่นเสียงต่างกันชัด ห้ามสลับรุ่นกลางคลิป)
    for model in ([_pinned] if _pinned else _alive_models()):
        tries = 0
        while True:
            req = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = json.loads(r.read())
                break
            except urllib.error.HTTPError as e:
                full = e.read().decode("utf-8", "replace")
                msg = full[:200]
                if e.code == 429:
                    # โควตาต่อนาที → รอแล้วลองใหม่ (ไม่ให้เสียงสลับกลางคลิป) · โควตาต่อวันหมด → เลิก
                    m = re.search(r'"retryDelay":\s*"(\d+)', full)
                    if tries < 4 and "PerDay" not in full:
                        tries += 1
                        time.sleep(min(65, int(m.group(1)) + 2 if m else 20 * tries))
                        continue
                    last = "โควตาเสียง Gemini ฟรีเต็ม"
                    if "PerDay" in full:
                        _spent[model] = _pt_day()
                elif e.code in (500, 502, 503, 504) and tries < 3:  # เซิร์ฟเวอร์ยุ่งชั่วคราว → รอแล้วลองซ้ำ
                    tries += 1
                    time.sleep(5 * tries)
                    continue
                elif e.code in (400, 404):  # รุ่นนี้ไม่มี/ไม่รองรับรูปแบบนี้ → ลองรุ่นถัดไป
                    last = f"Gemini เสียงรุ่น {model}: {msg}"
                elif e.code in (401, 403):
                    _gemini_off = "คีย์ Gemini ใช้กับเสียงไม่ได้"
                    raise RuntimeError(_gemini_off) from e
                else:
                    last = f"Gemini เสียง ({e.code}): {msg}"
                data = None
                break
            except Exception as e:
                last = f"Gemini เสียง: {e}"
                data = None
                break
        if data is None:
            continue
        for part in ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                _to_mp3(base64.b64decode(inline["data"]), inline.get("mimeType") or inline.get("mime_type", ""),
                        out, rate)
                _pinned = model
                return
        last = "Gemini ไม่ส่งเสียงกลับมา"
    if "โควตา" in last and not _alive_models():  # ทุกรุ่นหมดแล้ว → ใช้เสียง Edge ทั้งคลิป
        _gemini_off = last + " (ทุกรุ่น — รีเซ็ตราวบ่าย 3 โมงเวลาไทย)"
    elif not _pinned and not _alive_models():
        _gemini_off = "โควตาเสียง Gemini ฟรีเต็ม (ทุกรุ่น — รีเซ็ตราวบ่าย 3 โมงเวลาไทย)"
    raise RuntimeError(_gemini_off or last)


def reset() -> None:
    """เริ่มงานใหม่ → ลองเสียง Gemini ใหม่ (โควตาอาจกลับมาแล้ว)"""
    global _gemini_off, _pinned
    _gemini_off = None
    _pinned = None
    globals()["_eleven_off"] = None
    globals()["_paxa_off"] = None


def gemini_off() -> bool:
    return bool(_gemini_off)


# ───────────────────────── โคลนเสียง (ThonburianTTS) ─────────────────────────

CLONE_CKPT = os.environ.get("CLONE_CKPT") or "hf://biodatlab/ThonburianTTS/megaF5/mega_f5_last.safetensors"
CLONE_VOCAB = os.environ.get("CLONE_VOCAB") or "hf://biodatlab/ThonburianTTS/megaF5/mega_vocab.txt"
REF_SENTENCE = ("สวัสดีครับทุกคน วันนี้ผมจะมาเล่าเรื่องสนุกๆ ให้ฟัง "
                "ถ้าชอบคลิปนี้ อย่าลืมกดติดตามกันด้วยนะครับ")
_clone = None
_clone_lock = threading.Lock()


def _has_cuda() -> bool:
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:
        return False


CLONE_SRC = Path(os.environ.get("CLONE_SRC") or Path.home() / ".cache" / "thonburian-tts")


def _install_clone(progress=None) -> None:
    if str(CLONE_SRC) not in sys.path and (CLONE_SRC / "flowtts").is_dir():
        sys.path.insert(0, str(CLONE_SRC))
    try:
        import flowtts.inference  # noqa: F401
        return
    except Exception:
        pass
    if progress:
        progress("กำลังติดตั้งระบบโคลนเสียง (ครั้งแรกใช้เวลา 2-4 นาที)")
    if not (CLONE_SRC / "flowtts").is_dir():
        # clone แทน pip install เพื่อไม่ให้มันติดตั้ง torch/gradio ทับของ Colab
        r = subprocess.run(["git", "clone", "-q", "--depth", "1", "https://github.com/biodatlab/thonburian-tts.git",
                            str(CLONE_SRC)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("ดาวน์โหลดระบบโคลนเสียงไม่สำเร็จ: " + (r.stderr or "")[-300:])
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "f5-tts", "cached-path", "vocos", "pydub",
                        "hydra-core", "omegaconf", "soundfile", "librosa"], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ติดตั้งระบบโคลนเสียงไม่สำเร็จ: " + (r.stderr or "")[-300:])
    import importlib
    importlib.invalidate_caches()
    if str(CLONE_SRC) not in sys.path:
        sys.path.insert(0, str(CLONE_SRC))
    import flowtts.inference  # noqa: F401


def _load_clone(progress=None):
    global _clone
    if _clone is not None:
        return _clone
    if not _has_cuda() and not os.environ.get("CLONE_CPU"):
        raise RuntimeError("โคลนเสียงต้องใช้การ์ดจอ (ตอนนี้เครื่องไม่มี)")
    _install_clone(progress)
    if progress:
        progress("กำลังโหลดโมเดลโคลนเสียง (ครั้งแรกดาวน์โหลด ~1.5 GB)")
    from flowtts.inference import AudioConfig, FlowTTSPipeline, ModelConfig
    _clone = FlowTTSPipeline(
        model_config=ModelConfig(language="th", model_type="F5", checkpoint=CLONE_CKPT, vocab_file=CLONE_VOCAB,
                                 vocoder="vocos", device="cuda" if _has_cuda() else "cpu"),
        audio_config=AudioConfig(silence_threshold=-45, cfg_strength=2.5, nfe_step=32, speed=1.0),
        temp_dir=str(Path(os.environ.get("JOBS_DIR") or ".") / "_clone_tmp"))
    return _clone


def clone_tts(text: str, out: Path, ref_wav: Path, ref_text: str, rate: int = 0, progress=None) -> None:
    with _clone_lock:
        pipe = _load_clone(progress)
        wav = out.with_suffix(".clone.wav")
        speed = max(0.7, min(1.4, 1 + rate / 100))
        pipe(text=text, ref_voice=str(ref_wav), ref_text=ref_text or None, output_file=str(wav),
             speed=speed, check_duration=True)
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-c:a", "libmp3lame",
                        "-q:a", "3", str(out)], check=True)
    finally:
        wav.unlink(missing_ok=True)


def prepare_reference(src: Path, out_wav: Path) -> float:
    """แปลงเสียงตัวอย่างเป็น WAV 24kHz mono ตัดช่วงเงียบหัวท้าย ยาวไม่เกิน 12 วินาที คืนความยาว"""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
                    "-af", "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.1,"
                           "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.2,areverse,"
                           "loudnorm=I=-18:TP=-2",
                    "-ac", "1", "-ar", "24000", "-t", "12", str(out_wav)], check=True)
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(out_wav)], capture_output=True, text=True).stdout.strip()
    return float(out or 0)


# ───────────────────────── 🎤 ElevenLabs (เสียงพากย์คุณภาพสูง จ่ายตามตัวอักษร) ─────────────────────────
ELEVEN_API = "https://api.elevenlabs.io/v1"
_eleven_off: str | None = None
_eleven_cache: dict = {}
# รุ่นที่อ่านไทยได้ เรียงจากเสียงดีสุด (โปรแกรมเช็กกับรายการรุ่นจริงของบัญชีก่อนใช้)
ELEVEN_MODEL_ORDER = ["eleven_v4", "eleven_v3", "eleven_multilingual_v2", "eleven_flash_v2_5", "eleven_turbo_v2_5"]
ELEVEN_GUESS = ["eleven_v3", "eleven_flash_v2_5", "eleven_multilingual_v2"]  # ดูรายการรุ่นไม่ได้ (คีย์ไม่ได้เปิด Models) → ลองตามนี้


def eleven_key() -> str:
    return "".join((os.environ.get("ELEVENLABS_API_KEY") or "").split())


def eleven_ready() -> bool:
    return bool(eleven_key())


def _eleven(path: str, body: dict | None = None, timeout: int = 120) -> bytes:
    req = urllib.request.Request(ELEVEN_API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"xi-api-key": eleven_key(), "Content-Type": "application/json",
                                          "Accept": "*/*"}, method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            det = json.loads(raw).get("detail") or {}
            msg = det.get("message") if isinstance(det, dict) else str(det)
            status = det.get("status", "") if isinstance(det, dict) else ""
        except Exception:
            msg, status = raw[:200], ""
        err = RuntimeError(f"ElevenLabs {e.code}: {msg or raw[:200]}")
        err.code, err.status = e.code, status
        raise err from None


def eleven_voices() -> list[dict]:
    """เสียงในบัญชี (รวมเสียงที่กดเพิ่มจาก Voice Library เช่น เสียงคนไทย) — เก็บไว้ 10 นาที"""
    import time as _t
    c = _eleven_cache.get("voices")
    if c and _t.time() - c[0] < 600:
        return c[1]
    out = []
    try:
        data = json.loads(_eleven("/voices", timeout=20))
        for v in data.get("voices") or []:
            lab = v.get("labels") or {}
            desc = " · ".join(x for x in (lab.get("gender"), lab.get("accent") or lab.get("language"), lab.get("age")) if x)
            cat = v.get("category") or ""
            out.append({"id": v["voice_id"], "name": v.get("name", "?"), "desc": desc,
                        "library": cat not in ("premade", "cloned", "generated", "")})
    except Exception as e:
        print("ดึงรายชื่อเสียง ElevenLabs ไม่ได้:", e)
    _eleven_cache["voices"] = (_t.time(), out)
    return out


def _eleven_model() -> str:
    if "model" in _eleven_cache:
        return _eleven_cache["model"]
    pick = ""
    try:
        models = json.loads(_eleven("/models", timeout=20))
        thai = [m["model_id"] for m in models if m.get("can_do_text_to_speech")
                and any((l.get("language_id") or "").lower().startswith("th") for l in m.get("languages") or [])]
        ranked = [m for m in ELEVEN_MODEL_ORDER if m in thai] + [m for m in thai if m not in ELEVEN_MODEL_ORDER]
        if ranked:
            pick = ranked[0]
    except Exception as e:
        print("ดูรุ่น ElevenLabs ไม่ได้ ใช้รุ่นมาตรฐาน:", e)
    _eleven_cache["model"] = pick
    return pick


def eleven_tts(text: str, out: Path, voice_id: str, rate: int = 0) -> None:
    """ElevenLabs → mp3 · โควตาหมด/คีย์ผิด → จำไว้ ไม่ลองซ้ำทั้งงาน"""
    global _eleven_off
    import time as _t
    if _eleven_off:
        raise RuntimeError(_eleven_off)
    if not eleven_ready():
        raise RuntimeError("ยังไม่ได้ใส่คีย์ ElevenLabs")
    model = _eleven_model() or (_eleven_cache.get("guess") or ELEVEN_GUESS)[0]
    body = {"text": text, "model_id": model,
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True,
                               "speed": round(max(0.7, min(1.2, 1 + rate / 100)), 2)}}
    if "flash" in model or "turbo" in model:
        body["language_code"] = "th"
    last = None
    for attempt in range(4):
        try:
            data = _eleven(f"/text-to-speech/{voice_id}?output_format=mp3_44100_128", body)
            if len(data) < 500:
                raise RuntimeError("ElevenLabs ส่งเสียงว่างกลับมา")
            out.write_bytes(data)
            return
        except RuntimeError as e:
            last = e
            code, status = getattr(e, "code", 0), getattr(e, "status", "")
            if status in ("quota_exceeded",) or (code == 401 and "quota" in str(e).lower()):
                _eleven_off = "เครดิต ElevenLabs เดือนนี้หมดแล้ว"
                raise RuntimeError(_eleven_off) from None
            if code == 402:  # แพ็กฟรีใช้เสียงจาก Voice Library ผ่าน API ไม่ได้ / เครดิตไม่พอ
                why = ("แพ็กฟรีใช้เสียงจาก Voice Library ผ่านโปรแกรมไม่ได้ — เลือกเสียงมาตรฐานของ ElevenLabs "
                       "(เช่น Rachel, Adam, Sarah) หรืออัปเกรดเป็นแพ็ก Starter" if "library" in str(e).lower()
                       else f"เครดิตหรือแพ็กไม่พอ ({e})")
                _eleven_off = f"ใช้ ElevenLabs ไม่ได้: {why}"
                raise RuntimeError(_eleven_off) from None
            if code in (401, 403):
                why = str(e)
                if "permission" in why.lower() or "missing" in why.lower():
                    why += " — คีย์ไม่ได้เปิดสิทธิ์ Text to Speech: สร้างคีย์ใหม่แล้วตั้ง Text to Speech = Access"
                elif "unusual" in why.lower() or "free tier" in why.lower():
                    why += " — แพ็กฟรีถูกบล็อกเมื่อใช้ผ่าน Colab/VPN: ใช้ในคอม หรือแพ็กเสียเงิน"
                _eleven_off = f"ใช้ ElevenLabs ไม่ได้ ({why})"
                raise RuntimeError(_eleven_off) from None
            if code == 400 and "language_code" in body:
                body.pop("language_code")
                continue
            if code in (400, 404, 422) and not _eleven_cache.get("model"):  # รุ่นที่เดาใช้ไม่ได้ → ลองรุ่นถัดไป
                guess = [m for m in (_eleven_cache.get("guess") or ELEVEN_GUESS) if m != body["model_id"]]
                _eleven_cache["guess"] = guess
                if guess:
                    body["model_id"] = guess[0]
                    if "flash" in guess[0] or "turbo" in guess[0]:
                        body["language_code"] = "th"
                    continue
            if code in (400, 404, 422):
                raise
            _t.sleep(3 * (attempt + 1))  # 429 คนใช้เยอะ / 5xx → รอแล้วลองใหม่
        except Exception as e:
            last = e
            _t.sleep(3 * (attempt + 1))
    raise RuntimeError(f"สร้างเสียง ElevenLabs ไม่สำเร็จ ({last})")


def eleven_off() -> bool:
    return bool(_eleven_off)


# ───────────────────────── 🇹🇭 Paxa Labs (เสียงไทยจากบริษัทไทย ราคาถูก จ่ายตามตัวอักษร) ─────────────────────────
PAXA_API = "https://api.paxalabs.com/v1"
PAXA_MODEL = "paxa-tts-flash-v2"
_paxa_off: str | None = None
# (id, เพศ, คำอธิบาย) — เสียงที่เหมาะกับคลิปเล่าเรื่องขึ้นก่อน
PAXA_VOICES = [
    ("khanomkrok", "m", "ชาย สุขุม · สารคดี/บรรยาย"), ("foithong", "f", "หญิง · นักเล่าเรื่องยาว/อธิบาย"),
    ("tako", "f", "หญิง สบายๆ · สรุปเรื่อง/อธิบาย"), ("matum", "f", "หญิง ชัดเจน · สารคดี"),
    ("massaman", "m", "ชาย หนักแน่น · ตัวอย่างหนัง/ดราม่า"), ("thongek", "m", "ชาย น่าเชื่อถือ · ข่าว"),
    ("kaengphet", "m", "ชาย ยิ่งใหญ่ · ตัวอย่างหนัง"), ("hormok", "m", "ชาย ก้องกังวาน · แฟนตาซี/มหากาพย์"),
    ("chuchi", "m", "ชาย ชัด · ครู/ความรู้"), ("khaoniao", "m", "ชาย ทุ้มช้า · สารคดี"),
    ("tomyum", "f", "หญิง พูดเร็ว เป็นกันเอง · สรุปละคร/คลิปโซเชียล"), ("mooping", "m", "ชาย มั่นใจ · โฆษณา/Shorts"),
    ("khaijiao", "m", "ชาย พลังสูง · พากย์เกม/ตัวอย่าง"), ("satay", "m", "ชาย หนุ่ม · อนิเมะ/เกม"),
    ("thongyod", "f", "หญิง สดใส · อนิเมะ/เกม"), ("nomyen", "f", "หญิง กระตือรือร้น · โปรโมต"),
    ("namprik", "f", "หญิง เสียงต่ำ · ดราม่า/เรื่องเล่า"), ("miangkham", "f", "หญิง ดุ · เรื่องผี"),
    ("panang", "m", "ชาย แบบนักแสดงละครเวที"), ("kaprao", "m", "ชาย สบายๆ · อธิบาย"),
    ("salim", "f", "หญิง เป็นกันเอง · รีวิว/vlog"), ("khanomchan", "f", "หญิง ร่าเริง · คลิปโซเชียล"),
    ("krayasat", "m", "ชาย คุณตาใจดี · นิทาน"), ("kluaytod", "m", "ชาย ตลก · การ์ตูน"),
    ("kaengpa", "m", "ชาย ตัวร้าย"), ("makham", "f", "หญิง ตัวร้าย เย็นชา"),
]


def paxa_key() -> str:
    return "".join((os.environ.get("PAXA_API_KEY") or "").split())


def paxa_ready() -> bool:
    return bool(paxa_key())


def _paxa(body: dict, timeout: int = 120) -> tuple[bytes, dict]:
    req = urllib.request.Request(PAXA_API + "/tts", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {paxa_key()}", "Content-Type": "application/json",
                                          "User-Agent": "sarupclip/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            j = json.loads(raw)
            msg = f"{j.get('title', '')} {j.get('detail', '')}".strip()
        except Exception:
            msg = raw[:200]
        err = RuntimeError(f"Paxa {e.code}: {msg}")
        err.code = e.code
        err.status = (msg.split() or [""])[0]
        raise err from None


# 🎭 น้ำเสียง Paxa: คำสั่งในวงเล็บเหลี่ยมนำหน้าบท (ไม่ถูกอ่านออกเสียง แต่คิดเครดิตตามตัวอักษร) · บอสฟังเทียบแล้วเลือกแบบนี้ 2 ม.ค. 70
#    เดิมปุ่มโทนไม่เคยส่งไปถึง Paxa เลย เสียงจึงเนือย
PAXA_SAY = {"story": "[excited, punchy, like telling a friend something unbelievable]"}
_direct = threading.local()


def direct(tone: str | None) -> None:
    """ตั้งน้ำเสียงให้เสียง Paxa ที่พากย์ต่อจากนี้ในเธรดนี้ · None = อ่านตามเสียงเดิม"""
    _direct.say = PAXA_SAY.get(tone or "", "")


def paxa_tts(text: str, out: Path, voice_id: str, rate: int = 0) -> None:
    """Paxa Labs → mp3 · เครดิตหมด/คีย์ผิด → จำไว้ ไม่ลองซ้ำทั้งงาน"""
    global _paxa_off
    import time as _t
    if _paxa_off:
        raise RuntimeError(_paxa_off)
    if not paxa_ready():
        raise RuntimeError("ยังไม่ได้ใส่คีย์ Paxa Labs")
    say = getattr(_direct, "say", "")
    plain = text.strip()[:4900]
    text = f"{say} {plain}" if say else plain
    # ให้ Paxa พูดความเร็วปกติ (เสียงตรงกับในเว็บ) แล้วค่อยเร่งเองด้วย atempo ซึ่งไม่ทำให้เสียงแหลมขึ้น
    body = {"text": text, "voice": voice_id, "model": PAXA_MODEL, "format": "mp3", "language": "th"}
    tempo = max(0.6, min(1.6, 1 + rate / 100))
    last = None
    for attempt in range(4):
        try:
            data, _ = _paxa(body, timeout=120 if len(body["text"]) < 1000 else 360)  # ก้อนยาว = รอนานขึ้น (ตัดก่อน = เสียเครดิตซ้ำ)
            if len(data) < 500:
                raise RuntimeError("Paxa ส่งเสียงว่างกลับมา")
            if abs(tempo - 1) < 0.01:
                out.write_bytes(data)
                return
            tmp = out.with_suffix(".paxa.mp3")
            tmp.write_bytes(data)
            try:
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-af", f"atempo={tempo:.3f}",
                                "-c:a", "libmp3lame", "-q:a", "2", str(out)], check=True)
            finally:
                tmp.unlink(missing_ok=True)
            return
        except RuntimeError as e:
            last = e
            code = getattr(e, "code", 0)
            if code == 402:
                _paxa_off = "เครดิต Paxa Labs หมดแล้ว (เติมได้ที่ paxalabs.com → ซื้อเครดิต)"
                raise RuntimeError(_paxa_off) from None
            if code in (401, 403):
                _paxa_off = "คีย์ Paxa Labs ใช้ไม่ได้" + (" หรือถึงวงเงินที่ตั้งไว้ของคีย์" if code == 403 else "")
                raise RuntimeError(_paxa_off) from None
            if code == 400 and "tag_invalid" in str(e):  # ข้อความมี [..] ที่ระบบนึกว่าเป็นคำสั่งอารมณ์ → เอาออก
                if say and body["text"] != plain:  # คำสั่งน้ำเสียงไม่ผ่าน → ตัดทั้งวงเล็บ ไม่ให้อ่านออกเสียง
                    body["text"] = plain
                    continue
                body["text"] = re.sub(r"[\[\]<>]", " ", body["text"])
                continue
            if code in (400, 422) and set(body) - {"text", "voice", "model"}:
                # ระบบไม่รับค่าเสริม (รูปแบบไฟล์/ภาษา) → ลองแบบค่าพื้นฐานอย่างเดียว
                print("Paxa ไม่รับค่าที่ส่งไป ลองแบบพื้นฐาน:", str(e)[:200])
                body = {k: body[k] for k in ("text", "voice", "model")}
                continue
            if code in (400, 413, 422):
                raise
            _t.sleep(3 * (attempt + 1))  # 429 / 5xx → รอแล้วลองใหม่
        except Exception as e:
            last = e
            _t.sleep(3 * (attempt + 1))
    raise RuntimeError(f"สร้างเสียง Paxa ไม่สำเร็จ ({last})")


def paxa_off() -> bool:
    return bool(_paxa_off)


# ---------------- 🗣 คำอังกฤษในบท → คำอ่านไทยก่อนส่งพากย์ (ซับยังเป็นภาษาอังกฤษเหมือนเดิม) ----------------
# เสียงพากย์ AI เจอคำอังกฤษ (โดยเฉพาะต้นประโยค/ตัวพิมพ์ใหญ่ทั้งคำ) มักเพี้ยนไปพูดสำเนียง/ภาษาอื่น หรือสะกดทีละตัวอักษร
PRON_BUILTIN = {
    "godzilla": "ก๊อดซิลล่า", "kong": "คอง", "spacegodzilla": "สเปซก๊อดซิลล่า", "monsterverse": "มอนสเตอร์เวิร์ส",
    "supernova": "ซูเปอร์โนวา", "monarch": "โมนาร์ค", "marvel": "มาร์เวล", "dc": "ดีซี", "netflix": "เน็ตฟลิกซ์",
    "youtube": "ยูทูบ", "tiktok": "ติ๊กต็อก", "facebook": "เฟซบุ๊ก", "ai": "เอไอ", "vs": "ปะทะ", "x": "เอ็กซ์",
    "the": "เดอะ", "new": "นิว", "empire": "เอ็มไพร์", "king": "คิง", "titan": "ไททัน", "titans": "ไททัน",
    "flash": "แฟลช", "quicksilver": "ควิกซิลเวอร์", "warner": "วอร์เนอร์", "bros": "บราเธอร์ส", "legendary": "เลเจนดารี",
}
# 🇯🇵🦸 ชื่อที่ช่องใช้บ่อย (โทคุซัตสึ/อนิเมะ/คอมิก) — มีติดโปรแกรม ไม่ต้องรอ Gemini (โควตาฟรีเต็มบ่อย → เดิมส่งตัวอังกฤษดิบ เสียงพากย์อ่านเป็นภาษาอื่น)
PRON_BUILTIN.update({k: v for k, v in (x.split("=") for x in """
kamen=คาเมน rider=ไรเดอร์ riders=ไรเดอร์ zero-one=เซโร่วัน henshin=เฮนชิน toei=โตเอะ tokusatsu=โทคุซัตสึ sentai=เซนไต tokyo=โตเกียว comic=คอมิก comics=คอมิกส์
con=คอน comic-con=คอมิกคอน manga=มังงะ anime=อนิเมะ kaiju=ไคจู ultraman=อุลตร้าแมน bandai=บันได tsuburaya=ซึบุรายะ ishinomori=อิชิโนโมริ shotaro=โชทาโร่
hiden=ฮิเด็น aruto=อารุโตะ izu=อิซึ tokitokoro=โทคิโทโคโระ kuuga=คูกะ agito=อากิโตะ ryuki=ริวคิ faiz=ไฟซ์ blade=เบลด hibiki=ฮิบิกิ kabuto=คาบูโตะ
den-o=เดนโอ kiva=คิบะ decade=ดีเคด fourze=โฟเซ่ gaim=ไกมุ ghost=โกสต์ ex-aid=เอ็กเซด build=บิลด์ zi-o=จีโอ saber=เซเบอร์ revice=รีไวซ์ geats=กีตส์
gotchard=กัตชาร์ด gavv=กัฟ zeztz=เซ็ตซ์ shocker=ช็อกเกอร์ gozilla=ก๊อดซิลล่า osaka=โอซาก้า kyoto=เกียวโต hokkaido=ฮอกไกโด shibuya=ชิบูย่า akihabara=อากิฮาบาระ
nintendo=นินเทนโด sony=โซนี่ toyota=โตโยต้า honda=ฮอนด้า naruto=นารูโตะ sasuke=ซาสึเกะ sakura=ซากุระ goku=โกคู luffy=ลูฟี่ zoro=โซโร gojo=โกโจ
batman=แบทแมน superman=ซูเปอร์แมน spider-man=สไปเดอร์แมน spiderman=สไปเดอร์แมน ironman=ไอรอนแมน aquaman=อควาแมน joker=โจ๊กเกอร์ robin=โรบิน
gotham=ก๊อตแธม bruce=บรูซ wayne=เวย์น clark=คลาร์ก kent=เคนต์ kenny=เคนนี่ porter=พอร์เตอร์ legend=เลเจนด์ legends=เลเจนด์ unite=ยูไนต์
avengers=อเวนเจอร์ส downey=ดาวนี่ justice=จัสติซ league=ลีก crossover=ครอสโอเวอร์ x-men=เอ็กซ์เมน deadpool=เดดพูล wolverine=วูล์ฟเวอรีน thanos=ธานอส
""".split())})
_PRON_LOCK = threading.Lock()


def _pron_file():
    from pathlib import Path
    base = Path(os.environ.get("JOBS_DIR") or (Path(__file__).resolve().parent / "jobs"))
    return base / "_assets" / "pron.json"


_BAD_TH = re.compile(r"(^|[^ก-ฮ])[ัิ-ฺ]|ั([^ก-ฮ่-๋]|$)|[เแโใไ]([^ก-ฮ]|$)|[ั-ฺ]{2}|[่-๋]{2}")  # สะกดไทยพัง เช่น "บัเคิล" → เสียงอ่านมั่ว
PRON_FIX = {"who": "ฮู", "what": "ว็อท", "wait": "เวท", "buckle": "บัคเคิล", "ZECT": "เซคโต", "zecter": "เซคเตอร์", "punch": "พันช์", "pok": "โป"}


def _pron_load() -> dict:
    try:
        d = json.loads(_pron_file().read_text(encoding="utf-8"))
    except Exception:
        d = {}
    return {**{k: v for k, v in d.items() if not _BAD_TH.search(v)}, **PRON_FIX}


_WORD = re.compile(r"[A-Za-z][A-Za-z'’\-\.]*[A-Za-z]|[A-Za-z]")


def _wkey(w: str) -> str:
    """คีย์คำอ่าน: ตัวย่อตัวพิมพ์ใหญ่ (WHO, NASA, UFC) แยกจากคำปกติ (who) — ไม่งั้น WHO ถูกอ่านว่า "ฮู" """
    w = w.strip(".")
    return w if (w.isupper() and 2 <= len(w) <= 6) else w.lower()


def latin_words(texts: list[str]) -> list[str]:
    seen = []
    for t in texts:
        for w in _WORD.findall(t or ""):
            k = _wkey(w)
            if k and k not in seen:
                seen.append(k)
    return seen


def learn_pron(words: list[str], context: str = "") -> dict:
    """ให้ Gemini เขียนคำอ่านไทยของคำอังกฤษที่ยังไม่รู้จัก (ครั้งเดียวต่อคำ เก็บไว้ใช้ทุกคลิป)"""
    import pipeline as P
    with _PRON_LOCK:
        known = {**PRON_BUILTIN, **_pron_load()}
        want = [w for w in words if w not in known]
        if want and (os.environ.get("GEMINI_API_KEY") or "").strip():
            try:
                prompt = ("Give the natural Thai-script pronunciation (คำอ่านภาษาไทย ที่คนไทยพูดจริง) for each English word "
                          "or name below, as used in a Thai YouTube narration about: " + context[:300] +
                          "\nReturn JSON object {\"word\": \"คำอ่าน\"} using the exact words as keys. Keep brand/movie names as Thai people say them. "
                          "ALL-CAPS words are acronyms: write how Thai people say them (WHO → ดับเบิลยูเอชโอ, NASA → นาซ่า, FIFA → ฟีฟ่า, UFC → ยูเอฟซี). "
                          "Words:\n" + "\n".join(want[:200]))
                # Gemini เท่านั้น (เดิม lite_first → ไปถาม Ollama 4B ในเครื่องก่อน เขียนคำอ่านเพี้ยนแล้วจำไว้ถาวร)
                data = P._parse_json(P.run_cap(TH_RISK_CAP, P._ask_gemini_core, prompt, None, True))
                if isinstance(data, dict):
                    got = {_wkey(str(k)): str(v).strip() for k, v in data.items()
                           if v and re.search(r"[ก-๙]", str(v)) and not re.search(r"[A-Za-z]", str(v)) and not _BAD_TH.search(str(v))}
                    if got:
                        allp = {**_pron_load(), **got}
                        f = _pron_file()
                        f.parent.mkdir(parents=True, exist_ok=True)
                        f.write_text(json.dumps(allp, ensure_ascii=False, indent=0), encoding="utf-8")
                        known.update(got)
            except Exception as e:
                print("หาคำอ่านคำอังกฤษไม่ได้:", str(e)[-200:])
        try:  # 🇯🇵 ยังไม่รู้คำอ่าน แต่เป็นชื่อญี่ปุ่น → แปลงตามกฎเสียงญี่ปุ่น (จำไว้ คำอ่านจะได้คงที่ ไม่พากย์ซ้ำเปลืองเครดิต)
            import romaji as RJ
            jp = {w: v for w in want if w not in known and not w.isupper() and (v := RJ.thai(w)) and not _BAD_TH.search(v)}
            if jp:
                f = _pron_file()
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps({**_pron_load(), **jp}, ensure_ascii=False, indent=0), encoding="utf-8")
                known.update(jp)
                print("🇯🇵 คำอ่านชื่อญี่ปุ่น:", ", ".join(f"{k}→{v}" for k, v in jp.items())[:300])
            left = [w for w in want if w not in known and w.lower() not in known]
            if left:
                print("🗣 ยังไม่มีคำอ่าน (เสียงพากย์อ่านจากตัวอังกฤษ):", ", ".join(left)[:300])
        except Exception as e:
            print("แปลงชื่อญี่ปุ่นไม่ได้:", str(e)[-150:])
        return known


# 🗣 เช็กคำเสี่ยงก่อนพากย์: ตัวย่อไทย (ค.ศ. กม. ดร.) · ชื่อต่างชาติที่เขียนไทย · สัญลักษณ์ (% & / ×) → คำอ่าน
# จำทีละคำใน pron_th.json (คำเดิมไม่ถาม AI ซ้ำ · คำอ่านคงที่ → แคชเสียงพากย์ไม่เปลี่ยน ไม่เปลืองเครดิต Paxa) · เพดาน 30 วิ/ครั้ง
TH_RISK_CAP = 30.0


def _th_file():
    return _pron_file().with_name("pron_th.json")


def pron_th() -> dict:
    try:
        return json.loads(_th_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def learn_th(texts: list[str]) -> dict:
    import hashlib
    import pipeline as P
    body = "\n".join(t for t in texts if t).strip()
    have = pron_th()
    if not body or not (os.environ.get("GEMINI_API_KEY") or "").strip():
        return have
    seen_f = _th_file().with_name("pron_th_seen.json")  # บทที่เช็กแล้ว (ไม่ถามซ้ำทุกครั้งที่กดทำวิดีโอ)
    try:
        seen = json.loads(seen_f.read_text(encoding="utf-8"))
    except Exception:
        seen = []
    h = hashlib.sha1(body.encode()).hexdigest()[:16]
    if h in seen:
        return have
    prompt = ("ด้านล่างคือบทพากย์ภาษาไทยที่จะส่งให้เสียง AI อ่าน หาคำที่เสียง AI มักอ่านผิด เฉพาะ 3 แบบนี้:\n"
              "1) ตัวย่อภาษาไทยที่มีจุด/ไม่มีจุด เช่น ค.ศ. พ.ศ. กม. ดร. ผอ. ม.\n"
              "2) ชื่อคน/สถานที่/แบรนด์ต่างชาติที่เขียนเป็นตัวไทยแต่สะกดแบบอ่านยาก\n"
              "3) สัญลักษณ์ เช่น % & / × ~ +\n"
              "4) ชื่อคน/ทีม/สถานที่ต่างชาติที่เขียนเป็นตัวไทยแล้วมีช่องว่างคั่น เช่น เบน ไวต์ · ปิเอโร ฮินคาปิเอ → say เขียนติดกัน "
              "(เบนไวต์ · ปิเอโรฮินคาปิเอ) เพราะเสียง AI หยุดตรงช่องว่างกลางชื่อ\n"
              "ห้ามใส่คำไทยธรรมดา ห้ามใส่ตัวเลขล้วน ห้ามใส่ภาษาอังกฤษ · คำต้องตรงตัวตามที่อยู่ในบท\n"
              'ตอบ JSON อย่างเดียว: {"words":[{"w":"ค.ศ.","say":"คริสต์ศักราช"}]} ไม่มีก็ {"words":[]}\n\nบท:\n' + body[:6000])
    try:
        data = P._parse_json(P.run_cap(TH_RISK_CAP, P._ask_gemini_core, prompt, None, True))  # Gemini เท่านั้น (Ollama 4B แยกคำไทยไม่แม่น)
    except Exception as e:
        print("เช็กคำเสี่ยงก่อนพากย์ไม่ได้ (ข้ามไป):", str(e)[-150:])
        return have
    got = {}
    for it in (data.get("words") if isinstance(data, dict) else None) or []:
        w, say = str((it or {}).get("w") or "").strip(), str((it or {}).get("say") or "").strip()
        if not w or not say or w == say or w not in body or len(w) > 30 or len(say) > 60:
            continue
        if re.search(r"[A-Za-z]", w + say) or re.fullmatch(r"[\d,.\s]+", w) or not re.search(r"[ก-๙]", say):
            continue
        if len(w) >= 4 and re.fullmatch(r"[ก-๙]+", w) and w in ("ประเทศ", "รัฐบาล"):  # กันคำธรรมดา
            continue
        got[w] = say
    try:
        print(f"🗣 เช็กคำเสี่ยงก่อนพากย์แล้ว: เจอ {len(got)} คำ")
        if got:
            have = {**have, **got}
            _th_file().parent.mkdir(parents=True, exist_ok=True)
            _th_file().write_text(json.dumps(have, ensure_ascii=False, indent=0), encoding="utf-8")
            print("🗣 คำเสี่ยงที่แปลงก่อนพากย์:", ", ".join(f"{k}→{v}" for k, v in got.items())[:300])
        seen_f.write_text(json.dumps((seen + [h])[-300:]), encoding="utf-8")
    except Exception:
        pass
    return have


def prepare(texts: list[str]) -> None:
    """ก่อนคิดแคชเสียงพากย์: เรียนคำอ่านคำอังกฤษ + คำเสี่ยงภาษาไทยให้ครบก่อน (คีย์แคชจะได้ตรงกับเสียงที่พากย์จริง)"""
    try:
        words = latin_words(texts)
        if words:
            learn_pron(words, " ".join(t for t in texts if t)[:300])
    except Exception as e:
        print("เตรียมคำอ่านคำอังกฤษไม่ได้:", str(e)[-120:])
    learn_th(texts)


# 🗣 คำไทยที่เสียงพากย์ตัดคำผิด (เช่น "ก็อดซิลล่า" → อ่าน "ก็ / อด / ซิล่า" เพราะเห็น "ก็" เป็นคำเชื่อม)
# แก้เฉพาะคำ — ไม่แก้ "ก็อ" ทั้งหมด (จะไปโดน "ก็อดทน", "ก็อยาก" ที่ถูกอยู่แล้ว)
TH_FIX = [
    (r"ก็อดซิล+[ลา่้]*", "ก๊อดซิลล่า"), (r"ก็อตแธม", "ก๊อตแธม"), (r"ก็อปปี้", "ก๊อปปี้"), (r"ก็อบลิน", "ก๊อบลิน"),
    (r"ก็อตซิล+[ลา่้]*", "ก๊อดซิลล่า"), (r"ก็อด(?=\s?ออฟ|\s?ฟาเธอร์|\s?แห่ง)", "ก๊อด"),
    # บอสฟังแล้วเลือกเอง (29 ธ.ค.): สตาร์ค เคยอ่าน "สะ-ตาก" · มาร์เวล เคยอ่าน "มาเวน" → ส่งเป็นคำอังกฤษ Paxa อ่านติดกันถูก
    # เว้น ซูเปอร์สตาร์คนนี้ / สตาร์คราฟต์ / มาร์เวลลัส
    (r"สตาร์(?:ค(?![ะ-ฺ็์รคฟ]|น(?![ัิ-ฺาำ])|ว(?!่า))|ก(?![ก-๎]))", " Stark "), (r"มา(?:ร์)?เวล(?:ส์|ล์)?(?!ลัส|[ะ-ฺ็์])", " Marvel "),
    (r"อ(?:ะ)?เวนเจอร์ส", " Avengers "), (r"อ(?:ะ)?เวนเจอร์(?!ส)", " Avenger "),  # เคยอ่าน "ออเวนเจอ" ไม่มีเสียง ส ท้าย
    (r"ดาวนีย์", "ดาวนี่"),  # Downey: บอสให้อ่าน "ดาวนี่"
    (r"ฮัล[คก](?:์|(?![ะ-ฺ็์]))", " Hulk "),  # เคยอ่าน "ฮัน" (ล สะกด = น)
    # บอสเลือกสำเนียงไทย (30 ธ.ค.): วูฟเวอรีน ต้องไม่มีวรรณยุกต์ (ใส่ไม้โท = อ่านเป็น "รี่น")
    (r"วู(?:ล์?)?ฟ์?\s?เวอ(?:ร์)?[- ]?รี[นล]", "วูฟเวอรีน"),
    (r"เอ็กซ์[\s-]?เม็?น(?![ะ-ฺ็-์])", "เอ็กสะเม็น"),  # X-Men: เคยอ่าน "เอ็กเมน" เสียง ส หาย
    (r"รอย\s*โ[ธท]มัส", " Roy Thomas "),  # สะกดไทย = "โทมัด"
    (r"เลน\s?ไวน์", "เลน วีน"),  # Len Wein อ่าน "วีน"
    (r"มัลติเวิร์ส", " Multiverse "),  # เคยอ่าน "มันติเวิร์ด" (ล สะกด = น)
    (r"ซีเคร็?[ตท]\s*วอร์ส?|[Ss]ecret\s*[Ww]ars", "ซีเคร็ตวอ"),  # Secret Wars: เคยอ่านสั้นเป็น "วอส" → บอสให้อ่าน "วอ"
]
# V3 = "วีสาม" (บอสเลือก 30 ธ.ค.) · ติดกับ "ไรเดอร์" ไม่เว้นวรรค: เดิมส่ง "ไรเดอร์ วี 3" ท้ายคำ "เดอร์" เสียงดิ่งจนสั่นพร่า · ไม่ใช้กับคีย์แคชเก่า (ไม่พากย์ซ้ำเปลืองเครดิต)
TH_FIX_NEW = [(r"เอ็กสะเม็น|(?:เอ็กซ์|(?<![A-Za-z])[Xx])[\s-]?[Mm][Ee][Nn](?![A-Za-z])", "เอ็กเม็น"),  # X-Men แบบคนไทยพูด (บอสเลือก 31 ธ.ค.) · กฎเดิมใน TH_FIX อยู่ต่อ คลิปเก่าจะได้ไม่ถูกพากย์ซ้ำ
              (r"(?:(?<=ไรเดอร์)\s*|(?<![ก-๎A-Za-z]))(?:วีทรี|(?:V|วี)\s?-?3(?![\d.]))", "วีสาม"),
              # Deadpool (บอสเลือก 31 ธ.ค.): "เดด" Paxa อ่านยาวเสียงตก · "พูล" อ่านเป็น พูน เบาจนเหมือน "พู"
              (r"เดดพูล|(?<![A-Za-z])[Dd][Ee][Aa][Dd][ \t-]?[Pp][Oo][Oo][Ll](?![A-Za-z])", "เด๊ดพูว"),
              # Mutant(s) (บอสเลือก 31 ธ.ค.): "มิวแทนท์ส" Paxa อ่านแตกเป็น "มิวทาแน"
              (r"มิวแทน[ตท]์(?:[สซ]์?(?![ก-๎]))?|มิวแทน[สซ]์|มิวแทน(?![ก-๎])|(?<![A-Za-z])[Mm][Uu][Tt][Aa][Nn][Tt][Ss]?(?![A-Za-z])", "มิวแท้น"),
              # Ben 10 (31 ธ.ค.): เคยอ่าน "เบนสิบ" · "โกสต์ฟรีก" Paxa อ่าน "กะ-โส-รีก" · Zs'Skayr อ่าน "ซาสแกร์" — เว้น "Ben 10 ขวบ/ปี", "กระเบน 10 ตัว"
              (r"(?<!กระ)(?<!เบี่ยง)(?:เบ็?น|(?<![A-Za-z])[Bb][Ee][Nn])\s?(?:10|[Tt][Ee][Nn])(?![\d.,A-Za-z]|\s?(?:ขวบ|ปี|ตัว|คน|ครั้ง|ร่าง|นาที|วัน|องศา|%))", "เบนเท็น"),
              (r"(?:โกสต์|(?<![A-Za-z])[Gg]host)\s?(?:ฟรี[กค]|[Ff]reak(?![A-Za-z]))", "โกสฟรีค"),
              (r"(?:ซีสเคอร์|(?<![A-Za-z])Zs?['’]?\s?[Ss]kayr)", "ซาสแกร์"),
              # บอสฟังเจอ 31 ธ.ค.: "ดาร์ก" Paxa อ่านเสียงต่ำเป็น "ดาก" · "แสบ" อ่านแตกเป็น "สะ-แบบ" (ไม่แตะ กระแสบ… / แสบั…)
              (r"ดาร์[กคข]์?|(?<![A-Za-z])[Dd](?:ark|ARK)(?![A-Za-z])", "ด๊าก"),
              (r"(?<!กระ)แสบ(?![ะ-ฺ็-์])", "แส็บ"),
              (r"ไซลีน(?![ะ-ฺ็-์])|(?<![A-Za-z])Xylene(?![A-Za-z])", "ซายลีน"),  # Paxa อ่าน "ชื่อ ไซลีน" มี ส แทรกเป็น "ไซสลีน" (เบนเท็น 1 ม.ค.)
              # บอสฟังเจอ 1 ม.ค.: "เบน" Paxa อ่านเป็น "เบล" · "เกวน" แตกเป็น "กะ-เว็น" → สระสั้นอ่านถูกทุกจุด (ลองจริง) · ไม่แตะ กระเบน เบี่ยงเบน เบนเข็ม เบนความสนใจ
              (r"(?<!กระ)(?<!เบี่ยง)(?<!หัก)เบน(?!์|เข็ม|ความ|สาย|ทิศ|หน้า|หัว|เป้า)|(?<![A-Za-z])Ben(?![A-Za-z])", "เบ็น"),
              (r"เกวน(?![ะ-ฺ็-์])|(?<![A-Za-z])Gwen(?![A-Za-z])", "เกว็น"),
              # "แม็กซ์" Paxa อ่านเสียงต่ำเป็น "แหมก" บางจุด (บอสเจอ 1 ม.ค.) → ไม้ตรีเสียงสูงทุกจุด · ตามด้วย ก ต้องเว้น ไม่งั้นกลืนเป็น "แม่ก็"
              (r"(?:แม็กซ์|(?<![A-Za-z])Max(?![A-Za-z]))(?=\s?ก)", "แม๊ก "),
              (r"แม็กซ์(?!เวล|วิล|มัส|ิ)|(?<![A-Za-z])Max(?![A-Za-z])", "แม๊ก"),
              (r"(?:เบ็?น|(?<![A-Za-z])Ben)\s+(?:เทนนิสัน|Tennyson)", "เบ็นเทนนิสัน"),  # มีวรรคกลางชื่อ = Paxa ลาก "เบ็น……เทนนิสัน" (บอสเจอ 1 ม.ค.)
              (r"วิลแก็กซ์|(?<![A-Za-z])Vilgax(?![A-Za-z])", "วิลแก๊ก"),  # "แก็กซ์" ต้นประโยค Paxa เว้นกลางชื่อ 0.4 วิ
              (r"นิรันดร์", "นิรัน"),
              (r"กาแล็?[กค]ซ[ีิ]่?(?![ก-ฮ]์|[ะ-ฺ็-์])|(?<![A-Za-z])[Gg]alaxy(?![A-Za-z])", "กาแล็คซี่"),  # บอสให้อ่าน "ซี่" (1 ม.ค.)
              (r"แอสคาลอน", "แอ๊สคาลอน"),
              # Marvel (บอสฟังเลือกเอง 1 ม.ค. 70): รีด ต้องเสียงสูง ไม่ใช่ "รีดผ้า" · เนมอร์ เคยอ่าน "นะเมอ" · เวน่อม เคยอ่าน "วะเนือม"
              (r"(?:รีด|(?<![A-Za-z])Reed)\s*(?:ริชาร์ดส?์?|Richards?(?![A-Za-z]))", "รี้ดริช่าด"),
              (r"(?<![A-Za-z])Reed(?![A-Za-z])", "รี้ด"),
              (r"ริชาร์ด(?:ส์)?(?!สัน)|(?<![A-Za-z])Richards?(?![A-Za-z])", "ริช่าด"),
              (r"เจสสิก้?า\s*โจนส์|(?<![A-Za-z])Jessica\s+Jones(?![A-Za-z])", "เจ๊สซิก้าโจน"),
              (r"เจสสิก้?า|(?<![A-Za-z])Jessica(?![A-Za-z])", "เจ๊สซิก้า"),
              (r"วิชัน(?![ะ-ฺ็-์])|(?<![A-Za-z])Vision(?![A-Za-z])", "วิชั่น"),
              (r"เนมอร์|(?<![A-Za-z])Namor(?![A-Za-z])", "เน-มอ"),
              (r"เวน่?อม(?![ะ-ฺ็-์])|(?<![A-Za-z])Venom(?![A-Za-z])", "เว-น่อม"),
              (r"เพอร์เพิล\s?แมน", " Purple Man "),
              (r" ?(?<![A-Za-z])Avengers?(?![A-Za-z]) ?", "อะเว็นเจ้อ"),  # ส่งเป็นอังกฤษแล้วออกสำเนียงฝรั่ง บอสเลือกแบบไทย (1 ม.ค. 70)
              (r"ฮอว์กอาย|(?<![A-Za-z])Hawkeye(?![A-Za-z])", "ฮ้อกอาย"),
              (r"วอสป์|(?<![A-Za-z])Wasp(?![A-Za-z])", "วอส"),
              (r"สการ์เล็?ต\s?วิตช์|(?<![A-Za-z])Scarlet\s+Witch(?![A-Za-z])", "สกาเล็ตวิช"),
              (r"(?:เบ็?น|(?<![A-Za-z])Ben)\s?(?:กริมม์|Grimm(?![A-Za-z]))", "เบ็นกริม"),
              (r"ชีลด์|(?<![A-Za-z])S\.H\.I\.E\.L\.D\.?", "ชีล")]  # ซ/ส ท้ายพยางค์ Paxa อ่านเป็น "แอด-คา-ลอน"
EN_OK = {w.lower() for _, v in TH_FIX for w in re.findall(r"[A-Za-z]+", v)}  # คำที่ตั้งใจส่งเป็นอังกฤษ (ฟังแล้วว่าอ่านถูก)


def raw_words(text: str) -> list[str]:
    """คำอังกฤษที่ยังไม่มีคำอ่าน (เสียงพากย์จะเดาเอง) — ไม่นับคำที่ตั้งใจส่งเป็นอังกฤษ"""
    return [w for w in dict.fromkeys(re.findall(r"[A-Za-z][A-Za-z'\-]{2,}", speakable(text))) if w.lower() not in EN_OK]




def _mine_file():
    return _pron_file().with_name("pron_mine.json")


def pron_mine() -> dict:
    """คำอ่านที่บอสใส่เอง (ชนะทุกอย่าง) — คีย์เป็นคำตามบท (อังกฤษหรือไทย)"""
    try:
        return json.loads(_mine_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def set_pron_mine(d: dict) -> None:
    f = _mine_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({str(k).strip(): str(v).strip() for k, v in d.items() if str(k).strip() and str(v).strip()},
                            ensure_ascii=False, indent=0), encoding="utf-8")


# 📣 ชื่อช่อง: บอสเลือกให้อ่าน "เวท วอท" (เดิม "เวทว็อท" ติดกัน ฟังเป็นคำเดียว) · บอสตั้งคำอ่านเองในหน้าคำอ่าน = ใช้ของบอส
CHANNEL = (re.compile(r"(?<![A-Za-z])wait[\s,!.\-]*what(?![A-Za-z'’])(?!\s+(?:if|is|are|the|a|do|does|did)\b)", re.I), "เวท วอท")


def calm(text: str) -> str:
    """🎙 ไม่ให้เสียงพากย์โอเวอร์: ! / ?! / ลากเสียง (ว้าววว มากกก) / ... ทำให้ TTS ตะโกนหรือลากยาว → ตัดออก (ซับยังเหมือนเดิม)"""
    t = re.sub(r"[!！]+\s*\?|\?\s*[!！]+", "?", text or "")
    t = re.sub(r"[!！]+", " ", t)
    t = re.sub(r"([ก-ฮ])\1{2,}", r"\1", t)          # ว้าวววว → ว้าว · มากกกก → มาก
    t = re.sub(r"ๆ(\s*ๆ)+", "ๆ", t)
    t = re.sub(r"\.{2,}|…", " ", t)
    return t


PAD, NAMEJ = "\x00", "\x01"


def _unpad(t: str) -> str:
    """ช่องว่างที่ใส่รอบคำที่แปลง: ระหว่างตัวไทยกับตัวไทย/ช่องว่าง → ไม่ต้องเว้น (Paxa หยุดทุกช่องว่าง)
    ติดอังกฤษ/ตัวเลขฝั่งใดฝั่งหนึ่ง → เว้นวรรค 1 ช่อง · กลางชื่อหลายคำ (\\x01) → ติดกัน"""
    t = re.sub(r"[\x00\x01]*\x01[\x00\x01]*", "\x01", t)
    t = re.sub(r"\x00+", "\x00", t)

    def sep(m):
        a, b = m.group(1), m.group(3)
        if not a or not b or a.isspace() or b.isspace():
            return a + b
        return a + (" " if re.match(r"[A-Za-z0-9]", a) or re.match(r"[A-Za-z0-9]", b) else "") + b
    prev = None
    while prev != t:
        prev = t
        t = re.sub(r"(^|.)([\x00\x01])(.|$)", sep, t, flags=re.S)
    return t


def fixed(t: str) -> str:
    """คำอ่านที่ใส่เข้าบท → หน้าตาที่ส่งพากย์จริง (ผ่านกฎคำที่บอสเลือกไว้)"""
    for pat, fix in TH_FIX + TH_FIX_NEW:
        t = re.sub(pat, fix, t)
    return re.sub(r"[ \t]{2,}", " ", calm(t)).strip()


def ruled(name: str) -> bool:
    """บอสเคยกำหนดคำอ่านของชื่อนี้ (หรือส่วนหนึ่งของชื่อ) ไว้แล้ว → ไม่ต้องลองอ่าน ไม่ต้องเปลี่ยน"""
    low = name.lower()
    if any(k.lower() in low or low in k.lower() for k in pron_mine()) or CHANNEL[0].search(name):
        return True
    known = {**PRON_BUILTIN, **_pron_load()}
    t = _WORD.sub(lambda m: known.get(_wkey(m.group(0))) or known.get(m.group(0).lower().strip(".")) or m.group(0), name)
    return any(re.search(p, q) for p, _ in TH_FIX + TH_FIX_NEW for q in (name, t, re.sub(r"(?<=[ก-๎])\s+(?=[ก-๎V\d])", "", t)))


def speakable(text: str, known: dict | None = None, legacy: bool = False) -> str:
    """แทนคำอังกฤษด้วยคำอ่านไทย · คำที่ไม่รู้คำอ่าน: ตัวพิมพ์ใหญ่ทั้งคำ → ตัวเล็ก (ไม่ให้สะกดทีละตัว)"""
    known = known if known is not None else {**PRON_BUILTIN, **_pron_load()}
    mine = pron_mine()
    text = text or ""
    if not legacy and not any(CHANNEL[0].search(k) for k in mine):
        text = CHANNEL[0].sub("\ue0ff", text)
    # ชื่ออังกฤษหลายคำ (Ben White, Manchester United) → คำอ่านไทยติดกัน (เสียง AI/Paxa หยุดตรงช่องว่างกลางชื่อ)
    for _ in range(0 if legacy else 2):  # รอบสอง: ชื่อ 3 คำขึ้นไป
        text = re.sub(r"(?<![A-Za-z])([A-Z][a-z]+)[ \t]+(?=[A-Z][a-z])", r"\1" + NAMEJ, text)
    keep = []  # คำที่บอสล็อก → พักเป็นสัญลักษณ์ไว้ก่อน ไม่ให้ขั้นถัดไปแปลงซ้ำ (เคย: Sec → เซค)

    def lock(v):
        if legacy:
            return v
        keep.append(v)
        return chr(0xE000 + len(keep) - 1)
    for k in sorted(mine, key=len, reverse=True):  # คำของบอสก่อน (คำยาวก่อน ไม่ให้คำสั้นไปตัดคำยาว)
        if re.search(r"[A-Za-z]", k):
            pat = r"(?<![A-Za-z])" + re.escape(k).replace(r"\ ", "[ \t\x01]+") + r"(?![A-Za-z])"
            if re.search(pat, text, flags=re.I):
                v = PAD + lock(mine[k]) + PAD
                text = re.sub(pat, lambda m, v=v: v, text, flags=re.I)
        elif k in text:
            text = text.replace(k, lock(mine[k]))
    if not legacy:  # 🗣 ชื่อที่ลองอ่านแล้ว (ทั้งก้อน เช่น Ben 10) — ไม่นับในคีย์แคช เสียงเก่าไม่พากย์ซ้ำ
        try:
            import sayname as SN
            for pat, say in SN.patterns(mine):
                if re.search(pat, text, flags=re.I):
                    v = PAD + lock(say) + PAD
                    text = re.sub(pat, lambda m, v=v: v, text, flags=re.I)
        except Exception as e:
            print("ใช้คำอ่านชื่อที่จำไว้ไม่ได้:", str(e)[-120:])

    def rep(m):
        w = m.group(0)
        k = _wkey(w)
        if k not in known:
            k = w.lower().strip(".")
        if k in known:
            return PAD + known[k] + PAD
        return w.capitalize() if w.isupper() and len(w) > 3 else w
    out = text or ""
    th = pron_th()
    for k in sorted(th, key=len, reverse=True):  # คำเสี่ยงภาษาไทย/สัญลักษณ์ (คำที่บอสใส่เองชนะ)
        if k not in mine and k in out:
            out = out.replace(k, PAD + th[k] + PAD)
    out = _WORD.sub(rep, out)
    out = out.replace("\ue0ff", PAD + CHANNEL[1] + PAD)
    for n, v in enumerate(keep):
        out = out.replace(chr(0xE000 + n), v)
    out = out.replace(PAD, " ") if legacy else _unpad(out)  # legacy = แบบเดิม (คีย์แคชเสียงเก่า ไม่พากย์ซ้ำเปลืองเครดิต)
    for pat, fix in TH_FIX + ([] if legacy else TH_FIX_NEW):
        out = re.sub(pat, fix, out)
    out = re.sub(r"\s*:\s*", " ", out)          # Godzilla x Kong:Supernova → ไม่มีโคลอน (บางเสียงอ่าน "โคลอน")
    out = calm(out)
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def speakable_all(texts: list[str]) -> list[str]:
    words = latin_words(texts)
    known = learn_pron(words, " ".join(t for t in texts if t)[:300]) if words else None
    return [speakable(t, known) if t else t for t in texts]
