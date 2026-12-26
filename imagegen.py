"""
ภาพประกอบฉาก:
  • AI วาดภาพ — SDXL-Lightning (1024px คมและตรงคำสั่งกว่า) บนการ์ดจอ Colab
    ถ้าโหลดไม่ได้ ถอยไป SDXL-Turbo → SD-Turbo → ภาพพื้นหลังไล่สี ตามลำดับ
  • ภาพถ่ายจริงจากคลังภาพฟรี: Pexels / Pixabay (ถ้ามีคีย์) หรือ Openverse (ไม่ต้องมีคีย์)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# (ชื่อไทย, คำนำหน้าคำสั่งวาด) — ใส่สไตล์ไว้หน้าคำสั่ง เพราะโมเดลอ่านได้แค่ ~77 คำแรก
STYLES = {
    "cinematic": ("ภาพสมจริงแบบหนัง", "cinematic film still, realistic photo"),
    "anime": ("การ์ตูนอนิเมะ", "anime illustration, vibrant colors"),
    "digital": ("ภาพวาดดิจิทัล", "digital painting, concept art"),
    "doc": ("ภาพวาดสารคดี (ดูไม่ปลอม)", "documentary illustration, painterly digital art, muted cinematic colors, "
                                       "soft brush strokes, atmospheric, no text"),
    "3d": ("การ์ตูน 3 มิติ", "3D animated feature film still, stylized characters with big expressive eyes, "
                         "soft global illumination, subsurface skin, cinematic depth of field, vibrant colors, highly detailed 3D render"),
    "2d": ("การ์ตูน 2 มิติ (แบบนิทาน/การ์ตูนทีวี)", "2D cartoon animation still, hand-drawn cel animation style, "
                                              "clean bold outlines, flat cel shading, expressive characters, "
                                              "vibrant colors, painted storybook background, no text"),
    "flat": ("ภาพกราฟิกแบน", "flat vector illustration, minimal, bold colors"),
}

MODELS = ["lightning", "stabilityai/sdxl-turbo", "stabilityai/sd-turbo"]
if os.environ.get("IMAGE_MODEL"):
    MODELS.insert(0, os.environ["IMAGE_MODEL"])

_pipe = None
_pipe_err: str | None = None
_model = ""
_offload = False  # โหลดขึ้นการ์ดจอทีละส่วน → ตอนไม่ได้วาด โมเดลอยู่ใน RAM ไม่กินการ์ดจอ
_lock = threading.Lock()


def _small_vram(torch) -> bool:
    """การ์ดจอ VRAM น้อย (เช่น RTX 5050 8 GB): SDXL ทั้งชุด ~7 GB + ตอนวาด → ล้นไปใช้ RAM ช้าลง 10-20 เท่า (เคยวัดได้ 74 วิ/ภาพ)"""
    try:
        return torch.cuda.get_device_properties(0).total_memory < 11 * 2**30
    except Exception:
        return False


def _fit_gpu(pipe, torch):
    """VRAM น้อย → ย้ายเฉพาะส่วนที่กำลังใช้ขึ้นการ์ดจอทีละส่วน (ตัวอ่านคำสั่ง → ตัววาด → ตัวถอดภาพ) ไม่ล้น
    VRAM เยอะ → ใส่การ์ดจอทั้งชุด (เร็วสุด) · ทำ offload ไม่ได้ (ไม่มี accelerate) → แบบเดิม"""
    global _offload
    _offload = False
    if _small_vram(torch):
        try:
            pipe.enable_model_cpu_offload()
            _offload = True
            print("การ์ดจอ VRAM น้อย → โหลดโมเดลขึ้นการ์ดจอทีละส่วน (กันล้นไป RAM)")
            return pipe
        except Exception as e:
            print("ใช้แบบโหลดทีละส่วนไม่ได้ ใส่การ์ดจอทั้งชุดแทน:", e)
    return pipe.to("cuda")


def _fp16_vae(torch):
    """ตัวถอดภาพ SDXL แบบ fp16 ที่แก้แล้ว (~160 MB โหลดครั้งเดียว) — ตัวเดิมต้องแปลงเป็น fp32 ตอนถอดภาพ
    กินการ์ดจอเพิ่มอีกหลาย GB และช้า (วัดได้ ~40 วิ/ภาพบนการ์ด 8 GB) · โหลดไม่ได้ → ใช้ตัวเดิม"""
    try:
        from diffusers import AutoencoderKL
        vae = AutoencoderKL.from_pretrained("madebyollin/sdxl-vae-fp16-fix", torch_dtype=torch.float16)
        vae.config.force_upcast = False
        return vae
    except Exception as e:
        print("โหลดตัวถอดภาพ fp16 ไม่ได้ ใช้ตัวเดิม:", str(e)[:150])
        return None


def _load_lightning(torch):
    """SDXL + Lightning 4 ขั้น (ByteDance) — คุณภาพระดับ SDXL ที่ 1024px แต่วาดเร็ว"""
    from diffusers import EulerDiscreteScheduler, StableDiffusionXLPipeline, UNet2DConditionModel
    from huggingface_hub import hf_hub_download
    from safetensors.torch import load_file
    base = "stabilityai/stable-diffusion-xl-base-1.0"
    unet = UNet2DConditionModel.from_config(base, subfolder="unet").to(torch.float16)
    unet.load_state_dict(load_file(hf_hub_download("ByteDance/SDXL-Lightning",
                                                   "sdxl_lightning_4step_unet.safetensors"), device="cpu"))
    kw = {"unet": unet, "torch_dtype": torch.float16, "variant": "fp16"}
    vae = _fp16_vae(torch)
    if vae is not None:
        kw["vae"] = vae
    pipe = StableDiffusionXLPipeline.from_pretrained(base, **kw)
    pipe.scheduler = EulerDiscreteScheduler.from_config(pipe.scheduler.config, timestep_spacing="trailing")
    return _fit_gpu(pipe, torch)


def _load(progress=None):
    global _pipe, _pipe_err, _model
    if _pipe is not None or _pipe_err is not None:
        return _pipe
    try:
        import torch
        from diffusers import AutoPipelineForText2Image
    except Exception as e:
        _pipe_err = f"{type(e).__name__}: {e}"
        print("วาดภาพด้วย AI ไม่ได้ จะใช้ภาพพื้นหลังไล่สีแทน:", _pipe_err)
        return None
    cuda = torch.cuda.is_available()
    if not cuda and not os.environ.get("IMAGEGEN_CPU"):
        # ไม่มีการ์ดจอ: วาดบน CPU ช้ามาก (หลายนาที/ภาพ) และกิน RAM ~5 GB จน Colab ค้างได้ → ไม่วาด
        _pipe_err = "ไม่มีการ์ดจอ"
        print("ไม่มีการ์ดจอ — ข้ามการวาดภาพด้วย AI (ใช้ภาพถ่าย/รูปของคุณ/ภาพพื้นหลังแทน)")
        return None
    models = MODELS if cuda else MODELS[-1:]
    for m in models:
        try:
            if progress:
                progress(f"กำลังโหลดโมเดลวาดภาพ {m.split('/')[-1]} (ครั้งแรกดาวน์โหลดหลาย GB รอสักครู่)")
            if m == "lightning":
                pipe = _load_lightning(torch)
            else:
                kw = {"torch_dtype": torch.float16, "variant": "fp16"} if cuda else {}
                pipe = AutoPipelineForText2Image.from_pretrained(m, **kw)
                pipe = _fit_gpu(pipe, torch) if cuda else pipe.to("cpu")
            pipe.set_progress_bar_config(disable=True)
            _pipe, _model = pipe, m
            try:
                free, tot = torch.cuda.mem_get_info() if cuda else (0, 0)
                print(f"ใช้โมเดลวาดภาพ: {m} · การ์ดจอ {torch.cuda.get_device_name(0) if cuda else '-'} "
                      f"ว่าง {free / 2**30:.1f}/{tot / 2**30:.1f} GB หลังโหลด")
            except Exception:
                print("ใช้โมเดลวาดภาพ:", m)
            return _pipe
        except Exception as e:
            print(f"โหลดโมเดล {m} ไม่สำเร็จ:", e)
            _pipe_err = f"{type(e).__name__}: {e}"
            try:
                import gc
                gc.collect()
                torch.cuda.empty_cache()
            except Exception:
                pass
    print("วาดภาพด้วย AI ไม่ได้ จะใช้ภาพพื้นหลังไล่สีแทน:", _pipe_err)
    return None


def available() -> bool:
    """วาดภาพด้วย AI ได้ไหม (ต้องมีไลบรารี + การ์ดจอ)"""
    try:
        import diffusers  # noqa: F401
        import torch
        return bool(torch.cuda.is_available() or os.environ.get("IMAGEGEN_CPU"))
    except Exception:
        return False


_NEG = re.compile(r"(?i)(?:^|(?<=[,;.]))\s*(?:no|without|avoid|never)\s[^,;.]*")


def fit_prompt(prefix: str, prompt: str, tok=None, limit: int = 75) -> str:
    """คำสั่งวาดของโมเดลในเครื่องอ่านได้แค่ 77 โทเคน ที่เกินถูกตัดทิ้งเงียบๆ (เคยตัด "no text, no logos" หายทุกภาพ)
    · ตัดคำว่า "no …" ออก (โมเดลนี้ไม่เข้าใจคำปฏิเสธ ใส่ "no text" กลับได้ตัวหนังสือในภาพ)
    · ยังยาวเกิน → ตัด "highly detailed" → ย่อสไตล์ → ตัดท้ายคำบรรยายฉาก (ส่วนต้นคือตัวหลักของภาพ เก็บไว้)"""
    def clean(t: str) -> str:
        t = _NEG.sub("", t or "")
        return re.sub(r"\s*[,;]\s*(?=[,;]|$)", "", re.sub(r"\s+", " ", t)).strip(" ,;.")

    def n(t: str) -> int:
        if tok is not None:
            try:
                return len(tok(t, truncation=False)["input_ids"]) - 2
            except Exception:
                pass
        return len(re.findall(r"\w+|[^\w\s]", t))  # ประมาณ: 1 คำ/เครื่องหมาย ≈ 1 โทเคน

    body, pre = clean(prompt), clean(prefix)
    for t in (f"{pre}, {body}, highly detailed, sharp focus", f"{pre}, {body}"):
        if n(t) <= limit:
            return t
    pre = ", ".join(pre.split(", ")[:2])
    words = body.split(" ")
    while len(words) > 4 and n(f"{pre}, {' '.join(words)}") > limit:
        words.pop()
    return f"{pre}, {' '.join(words).rstrip(' ,;')}"


def generate(prompt: str, out: Path, width: int = 1024, height: int = 1024, style: str = "cinematic",
             seed: int | None = None, progress=None) -> bool:
    """วาดภาพ 1 ภาพ (จัตุรัส หรือแนวตั้งถ้า height > width) คืน True ถ้าวาดด้วย AI ได้ (False = ใช้ภาพไล่สีแทน)"""
    prefix = STYLES.get(style, STYLES["cinematic"])[1]
    full = f"{prefix}, {prompt.strip()}, highly detailed, sharp focus"
    if seed is None:
        seed = int(hashlib.md5(full.encode()).hexdigest()[:8], 16)
    with _lock:  # การ์ดจอใช้ทีละงาน
        try:
            import pipeline as _P
            _P.free_whisper_gpu()
        except Exception:
            pass
        pipe = _load(progress)
        if pipe is not None:
            full = fit_prompt(prefix, prompt, getattr(pipe, "tokenizer", None))
            try:
                import torch
                g = torch.Generator(device="cpu").manual_seed(seed)  # แบบโหลดทีละส่วน pipe.device = cpu อยู่แล้ว
                tall = height > width * 1.2  # ขอภาพแนวตั้ง (คลิปแนวตั้งเต็มจอ)
                wide = width > height * 1.2  # ขอภาพแนวนอน (คลิป 16:9 เต็มจอ ไม่มีแถบเบลอข้าง)
                if _model == "lightning":
                    (pw, ph), steps = ((768, 1344) if tall else (1344, 768) if wide else (1024, 1024)), 4
                elif "sdxl" in _model:
                    (pw, ph), steps = ((512, 896) if tall else (896, 512) if wide else (512, 512)), 4
                else:
                    (pw, ph), steps = ((512, 768) if tall else (768, 512) if wide else (512, 512)), 3
                import time as _t
                t0 = _t.time()
                img = pipe(prompt=full, num_inference_steps=steps, guidance_scale=0.0,
                           width=pw, height=ph, generator=g).images[0]
                img.save(out)
                dt = _t.time() - t0
                msg = f"⏱ การ์ดจอวาด {_model} {pw}x{ph} ใน {dt:.1f} วิ"
                if dt > 20:
                    try:
                        free, tot = torch.cuda.mem_get_info()
                        msg += f" ⚠️ ช้าผิดปกติ · การ์ดจอว่าง {free / 2**30:.1f}/{tot / 2**30:.1f} GB"
                    except Exception:
                        pass
                print(msg)
                return True
            except Exception as e:
                print("วาดภาพไม่สำเร็จ ใช้ภาพไล่สีแทน:", e)
    placeholder(out, width, height, seed)
    return False


# ───────────────────────── ภาพถ่ายจริง (คลังภาพฟรี) ─────────────────────────
# ลำดับ: Pexels (ถ้ามีคีย์) → Pixabay (ถ้ามีคีย์) → Openverse (ไม่ต้องมีคีย์ ภาพสาธารณะ CC0/Public Domain)
UA = {"User-Agent": "sarupclip/1.0 (personal short-video maker)"}


_img_quota_day = [""]


def gemini_image(prompt: str, out: Path, tall: bool = False, ref: Path | None = None) -> bool:
    """วาดภาพด้วย Gemini (รุ่นทำภาพ) — เข้าใจคำสั่งละเอียดกว่าโมเดลในเครื่องมาก (วาดของชิ้นเล็กๆ เฉพาะเจาะจงได้)
    ใช้ได้เมื่อคีย์มีสิทธิ์/โควตารุ่นทำภาพ ไม่งั้นคืน False"""
    import base64
    import io
    import json as _json
    import os

    import pipeline as P
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    try:
        models = P.gemini_models("image")
    except Exception:
        models = []
    import time as _tm
    if not key or not models or _img_quota_day[0] == _tm.strftime("%Y-%m-%d", _tm.gmtime(_tm.time() - 8 * 3600)):
        return False  # โควตาวาดภาพของวันนี้หมดแล้ว → ไม่ต้องลองทุกฉาก (รีเซ็ตบ่าย 3 โมง)
    text = (f"Create one photo-realistic image (no text, no letters, no watermark): {prompt}. "
            f"{'Vertical 9:16 composition.' if tall else 'Square composition.'}")
    parts = [{"text": text}]
    if ref:  # รูปตัวอย่างจากผู้ใช้: ทำภาพใหม่ "ประมาณนี้" (มุมกล้อง/บรรยากาศ/สไตล์) ไม่ใช่ลอกทั้งภาพ
        from PIL import Image
        im = Image.open(ref).convert("RGB")
        im.thumbnail((1024, 1024))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
        parts = [{"text": text + " Use the attached reference image as a guide for the subject's look, framing, "
                                 "lighting and mood, but create a NEW original image (do not copy it exactly, "
                                 "remove any logos, watermarks or text)."},
                 {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}]
    for model in models[:2]:
        for cfg in ({"responseModalities": ["TEXT", "IMAGE"], "imageConfig": {"aspectRatio": "9:16" if tall else "1:1"}},
                    {"responseModalities": ["TEXT", "IMAGE"]}):
            body = _json.dumps({"contents": [{"role": "user", "parts": parts}],
                                "generationConfig": cfg}).encode()
            try:
                data = P._gemini_post(model, body, key)
            except Exception as e:
                msg = str(getattr(e, "_msg_text", "") or e)
                print(f"Gemini วาดภาพไม่ได้ ({model}):", msg[:200])
                if "quota" in msg.lower() and model == models[:2][-1]:
                    _img_quota_day[0] = _tm.strftime("%Y-%m-%d", _tm.gmtime(_tm.time() - 8 * 3600))
                    print("โควตา Gemini วาดภาพวันนี้หมด — ฉากที่เหลือวาดด้วยการ์ดจอในเครื่องเลย")
                if "imageConfig" in msg or "aspect" in msg.lower():
                    continue  # รุ่นนี้ไม่รู้จักการตั้งสัดส่วน → ลองแบบไม่ตั้ง
                break
            for part in ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    from PIL import Image
                    Image.open(io.BytesIO(base64.b64decode(inline["data"]))).convert("RGB").save(out)
                    return True
            break
    return False


def _keys() -> tuple[str, str]:
    """คืน (คีย์ Pexels, คีย์ Pixabay) — วางคีย์ Pixabay ในช่อง PEXELS_API_KEY ก็ได้ (แยกจากรูปแบบคีย์)"""
    pex = (os.environ.get("PEXELS_API_KEY") or "").strip()
    pix = (os.environ.get("PIXABAY_API_KEY") or "").strip()
    if pex and re.fullmatch(r"\d+-[0-9a-f]{16,}", pex):  # รูปแบบคีย์ Pixabay
        pix, pex = pix or pex, ""
    return pex, pix


def pexels_key() -> str:  # คงไว้ให้โค้ดเดิมเรียกได้
    return _keys()[0]


def photo_source() -> str:
    pex, pix = _keys()
    return "Pexels" if pex else "Pixabay" if pix else "Openverse"


def _get_json(url: str, headers: dict | None = None) -> dict:
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def _pexels_urls(query: str, n: int, lang: str = "en") -> list[str]:
    for q, ori in ((query, "square"), (query, None)):
        params = {"query": q, "per_page": n, "size": "medium", **({"orientation": ori} if ori else {}),
                  **({"locale": "th-TH"} if lang == "th" else {})}
        photos = _get_json("https://api.pexels.com/v1/search?" + urllib.parse.urlencode(params),
                           {"Authorization": _keys()[0]}).get("photos", [])
        if photos:
            return [p["src"].get("large2x") or p["src"]["original"] for p in photos]
    return []


def _pixabay_urls(query: str, n: int, lang: str = "en") -> list[str]:
    params = {"key": _keys()[1], "q": query[:100], "image_type": "photo", "per_page": max(3, n),
              "safesearch": "true", "order": "popular", "lang": lang}
    hits = _get_json("https://pixabay.com/api/?" + urllib.parse.urlencode(params)).get("hits", [])
    return [h.get("largeImageURL") or h["webformatURL"] for h in hits[:n]]


def _openverse_urls(query: str, n: int, lang: str = "en") -> list[str]:
    params = {"q": query, "license": "cc0,pdm", "page_size": n * 2, "mature": "false"}
    res = _get_json("https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(params)).get("results", [])
    return [r["url"] for r in res if r.get("url")]


_commons_last = [0.0]


def commons_photos(query: str, outs: list[Path]) -> list[Path]:
    """ภาพจริงจาก Wikimedia Commons (สนาม นักกีฬา สถานที่ เหตุการณ์ บุคคลสำคัญ) — สัญญาอนุญาตเสรี ต้องให้เครดิต
    บันทึกเป็น PNG + ไฟล์ .credit (ผู้ถ่าย · สัญญาอนุญาต · ลิงก์) ไว้ใส่ในคำอธิบายคลิป"""
    from PIL import Image
    q = " ".join(query.split()[:6])
    if not q or not outs:
        return []
    params = {"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
              "gsrsearch": f"{q} filetype:bitmap", "gsrlimit": max(6, len(outs) * 3), "prop": "imageinfo",
              "iiprop": "url|extmetadata|mime|size", "iiurlwidth": 1280}  # ขนาดมาตรฐานของ Wikimedia (ขนาดอื่นโดนจำกัด 429 บ่อย)
    import time as _t
    pages = {}
    for attempt in range(4):  # Wikimedia จำกัดความถี่ (429) → รอแล้วลองใหม่ ช้าลงเรื่อยๆ
        try:
            _t.sleep(max(0.0, _commons_last[0] + 1.2 - _t.time()))  # เว้นระยะระหว่างคำขอ
            _commons_last[0] = _t.time()
            pages = (_get_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params))
                     .get("query") or {}).get("pages") or {}
            break
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:
                _t.sleep(4 * (attempt + 1))
                continue
            print("ค้น Wikimedia Commons ไม่ได้:", e)
            return []
        except Exception as e:
            print("ค้น Wikimedia Commons ไม่ได้:", e)
            return []
    got = []
    for pg in sorted(pages.values(), key=lambda x: x.get("index", 99)):
        if len(got) >= len(outs):
            break
        ii = (pg.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata") or {}
        lic = re.sub(r"<[^>]+>", "", (meta.get("LicenseShortName") or {}).get("value", "")).strip()
        if ii.get("mime") not in ("image/jpeg", "image/png") or min(ii.get("width", 0), ii.get("height", 0)) < 500:
            continue
        if not lic or re.search(r"fair use|non-free", lic, re.I):
            continue
        artist = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", ""))).strip()[:60]
        out = outs[len(got)]
        try:
            req = urllib.request.Request(ii.get("thumburl") or ii["url"], headers=UA)
            tmp = out.with_suffix(".dl")
            with urllib.request.urlopen(req, timeout=30) as r:
                tmp.write_bytes(r.read())
            im = Image.open(tmp).convert("RGB")
            im.thumbnail((2048, 2048))
            im.save(out)
            out.with_suffix(".credit").write_text(
                f"{artist or 'ไม่ระบุชื่อ'} · {lic} · {ii.get('descriptionurl', '')}", encoding="utf-8")
            got.append(out)
        except Exception:
            pass
        finally:
            out.with_suffix(".dl").unlink(missing_ok=True)
    return got


WM_UA = {"User-Agent": "sarupclip/1.0 (https://github.com/bosssorawit970-coder/video-summarizer-; video maker)"}


def _wm_json(url: str) -> dict:
    """เรียก API ของ Wikimedia/Wikipedia: เว้นระยะ 1.2 วิ + ลองใหม่เมื่อโดนจำกัด (429) · ใส่ User-Agent ตามกติกา Wikimedia"""
    import time as _t
    for attempt in range(4):
        _t.sleep(max(0.0, _commons_last[0] + 1.2 - _t.time()))
        _commons_last[0] = _t.time()
        try:
            return _get_json(url, WM_UA)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:
                _t.sleep(3 * (attempt + 1))
                continue
            raise
    return {}


def wiki_photos(query: str, outs: list[Path]) -> list[Path]:
    """🌐 ภาพหลักจากหน้า Wikipedia ของชื่อนั้น (คน สถานที่ องค์กร เหตุการณ์) — แม่นกว่าค้นคลังภาพฟรีมากสำหรับชื่อเฉพาะ
    ใช้เฉพาะไฟล์ที่อยู่บน Wikimedia Commons และสัญญาอนุญาตเสรี (ไม่เอาภาพ fair use/โลโก้/โปสเตอร์ที่มีลิขสิทธิ์) · เก็บ .credit"""
    from PIL import Image
    q = " ".join(query.split()[:6])
    if not q or not outs:
        return []
    try:
        res = _wm_json("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "query", "format": "json", "generator": "search", "gsrsearch": q, "gsrlimit": 4,
             "prop": "pageimages|categories", "piprop": "name", "cllimit": "max", "redirects": 1}))
        pages = sorted(((res.get("query") or {}).get("pages") or {}).values(), key=lambda x: x.get("index", 99))
        # ไม่เอาหน้าบุคคล (ภาพหลักเป็นรูปคน — กฎช่อง: ไม่ดึงภาพบุคคลสาธารณะใส่ให้อัตโนมัติ)
        person = lambda p: any(re.search(r"Living people|\d{3,4}s? births|\d{3,4}s? deaths|People from", c.get("title", ""))
                               for c in p.get("categories") or [])
        files = [p["pageimage"] for p in pages if p.get("pageimage") and not person(p)][:4]
        if not files:
            return []
        info = _wm_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "query", "format": "json", "titles": "|".join("File:" + f for f in files),
             "prop": "imageinfo", "iiprop": "url|extmetadata|mime|size", "iiurlwidth": 1280}))
    except Exception as e:
        print("ค้น Wikipedia ไม่ได้:", e)
        return []
    got = []
    for pg in ((info.get("query") or {}).get("pages") or {}).values():
        if len(got) >= len(outs) or int(pg.get("ns", 6)) != 6 or "missing" in pg:  # missing = ไม่ได้อยู่บน Commons (มักเป็นภาพมีลิขสิทธิ์)
            continue
        ii = (pg.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata") or {}
        lic = re.sub(r"<[^>]+>", "", (meta.get("LicenseShortName") or {}).get("value", "")).strip()
        if ii.get("mime") not in ("image/jpeg", "image/png") or min(ii.get("width", 0), ii.get("height", 0)) < 400:
            continue
        if not lic or re.search(r"fair use|non-free", lic, re.I):
            continue
        artist = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", ""))).strip()[:60]
        out = outs[len(got)]
        try:
            req = urllib.request.Request(ii.get("thumburl") or ii["url"], headers=WM_UA)
            tmp = out.with_suffix(".dl")
            with urllib.request.urlopen(req, timeout=30) as r:
                tmp.write_bytes(r.read())
            im = Image.open(tmp).convert("RGB")
            im.thumbnail((2048, 2048))
            im.save(out)
            out.with_suffix(".credit").write_text(
                f"{artist or 'ไม่ระบุชื่อ'} · {lic} · {ii.get('descriptionurl', '')}", encoding="utf-8")
            got.append(out)
        except Exception:
            pass
        finally:
            out.with_suffix(".dl").unlink(missing_ok=True)
    return got


def credit_of(path: Path) -> str:
    c = path.with_suffix(".credit")
    return c.read_text(encoding="utf-8").strip() if c.exists() else ""


def translate_th_en(text: str) -> str:
    """แปลคำค้นไทยสั้นๆ เป็นอังกฤษ (MyMemory ฟรี ไม่ต้องมีคีย์) — คลังภาพส่วนใหญ่ค้นภาษาอังกฤษได้แม่นกว่า"""
    text = text.strip()[:200]
    if not text or not re.search(r"[ก-๙]", text):
        return text
    try:
        data = _get_json("https://api.mymemory.translated.net/get?" +
                         urllib.parse.urlencode({"q": text, "langpair": "th|en"}))
        out = str((data.get("responseData") or {}).get("translatedText") or "").strip()
        if out and not re.search(r"[ก-๙]", out) and "MYMEMORY" not in out.upper():
            return re.sub(r"[^\w\s-]", " ", out).strip()
    except Exception as e:
        print("แปลคำค้นไม่ได้:", e)
    return ""


def search_photos(query: str, outs: list[Path], lang: str = "en") -> list[Path]:
    """ค้นภาพถ่ายจริงแล้วบันทึกเป็น PNG ตามรายชื่อไฟล์ที่ให้ คืนไฟล์ที่ได้จริง
    lang="th": คำค้นภาษาไทย (Pixabay/Pexels ค้นภาษาไทยได้ · Openverse ไม่ค่อยได้)"""
    from PIL import Image
    words = query.split()
    query = " ".join(words[:6]) or "nature"
    pex, pix = _keys()
    sources = ([("Pexels", _pexels_urls)] if pex else []) + ([("Pixabay", _pixabay_urls)] if pix else []) \
        + [("Openverse", _openverse_urls)]
    errors = []
    for name, fn in sources:
        urls = []
        for q in dict.fromkeys([query, " ".join(words[:2])]):  # ไม่เจอ → ลองคำค้นสั้นลง
            try:
                urls = fn(q, len(outs), lang)
            except urllib.error.HTTPError as e:
                errors.append(f"{name}: " + ("คีย์ไม่ถูกต้อง" if e.code in (401, 403) else
                                            "ค้นบ่อยเกินโควตา ลองใหม่ภายหลัง" if e.code == 429 else f"HTTP {e.code}"))
                break
            except Exception as e:
                errors.append(f"{name}: {e}")
                break
            if urls:
                break
        got = []
        for url in urls:
            if len(got) >= len(outs):
                break
            out = outs[len(got)]
            try:
                req = urllib.request.Request(url, headers=UA)
                tmp = out.with_suffix(".dl")
                with urllib.request.urlopen(req, timeout=30) as r:
                    tmp.write_bytes(r.read())
                im = Image.open(tmp).convert("RGB")
                if min(im.size) < 300:  # ภาพเล็กเกิน ไม่คมในคลิป
                    raise ValueError("ภาพเล็กเกินไป")
                im.thumbnail((2048, 2048))
                im.save(out)
                got.append(out)
            except Exception:
                pass
            finally:
                out.with_suffix(".dl").unlink(missing_ok=True)
        if got:
            return got
    if errors:
        raise RuntimeError("หาภาพถ่ายไม่ได้ — " + "; ".join(errors))
    return []


# ───────────────────────── วิดีโอฟรี (แทรกบางฉาก) ─────────────────────────

def videos_available() -> bool:
    """วิดีโอฟรีต้องมีคีย์ Pixabay หรือ Pexels (Openverse ไม่มีวิดีโอ)"""
    pex, pix = _keys()
    return bool(pex or pix)


def _pixabay_video_urls(query: str, n: int, lang: str = "en") -> list[str]:
    params = {"key": _keys()[1], "q": query[:100], "per_page": max(3, n * 2), "safesearch": "true",
              "order": "popular", "lang": lang}
    hits = _get_json("https://pixabay.com/api/videos/?" + urllib.parse.urlencode(params)).get("hits", [])
    out = []
    for h in hits:
        v = h.get("videos") or {}
        pick = next((v[k] for k in ("medium", "small", "large") if (v.get(k) or {}).get("url")), None)
        if pick and float(h.get("duration") or 0) >= 3:
            out.append(pick["url"])
    return out


def _pexels_video_urls(query: str, n: int, lang: str = "en") -> list[str]:
    out = []
    for ori in ("portrait", None):
        params = {"query": query, "per_page": n * 2, "size": "medium", **({"orientation": ori} if ori else {}),
                  **({"locale": "th-TH"} if lang == "th" else {})}
        vids = _get_json("https://api.pexels.com/videos/search?" + urllib.parse.urlencode(params),
                         {"Authorization": _keys()[0]}).get("videos", [])
        for v in vids:
            files = [f for f in v.get("video_files") or [] if f.get("file_type") == "video/mp4" and f.get("link")]
            # ใกล้ 1280 ที่สุด แต่ไม่เอาเกิน 1920 (ไฟล์ 4K ใหญ่ โหลดช้า)
            files.sort(key=lambda f: (max(f.get("width") or 0, f.get("height") or 0) > 1920,
                                      abs(max(f.get("width") or 0, f.get("height") or 0) - 1280)))
            if files:
                out.append(files[0]["link"])
        if out:
            break
    return out


def _download_one(url: str, out: Path) -> bool:
    tmp = out.with_suffix(".dl")
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=45) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                if f.tell() > 150 * 1024 * 1024:
                    raise ValueError("คลิปสต็อกใหญ่เกิน 150MB — ข้ามไปใช้คลิปถัดไป")
        normalize_video(tmp, out)
        return True
    except Exception as e:
        print("ข้ามคลิปสต็อก 1 คลิป (ไม่กระทบงาน ใช้คลิปสำรองแทน):", str(e)[-200:])
        out.unlink(missing_ok=True)
        return False
    finally:
        tmp.unlink(missing_ok=True)


def _download_videos(urls: list[str], outs: list[Path]) -> list[Path]:
    """โหลด+แปลงหลายคลิปพร้อมกัน (เดิมทีละคลิป ช้ามาก) เผื่อตัวสำรอง 2 คลิปเผื่อบางลิงก์เสีย"""
    from concurrent.futures import ThreadPoolExecutor
    if not outs or not urls:
        return []
    urls = urls[:len(outs) + 2]
    tmp_outs = [outs[0].with_name(f"{outs[0].stem}_try{k}.mp4") for k in range(len(urls))]
    with ThreadPoolExecutor(max_workers=4) as ex:
        ok = list(ex.map(_download_one, urls, tmp_outs))
    good = [t for t, o in zip(tmp_outs, ok) if o and t.exists()]
    got = []
    for t in good:
        if len(got) < len(outs):
            dst = outs[len(got)]
            t.replace(dst)
            png = t.with_suffix(".png")
            if png.exists():
                png.replace(dst.with_suffix(".png"))
            got.append(dst)
        else:
            t.unlink(missing_ok=True)
            t.with_suffix(".png").unlink(missing_ok=True)
    return got


def search_videos(query: str, outs: list[Path], lang: str = "en") -> list[Path]:
    """ค้นวิดีโอฟรีแล้วแปลงเป็นคลิปสั้นมาตรฐาน (≤ 20 วิ, ไม่เกิน 1280px, ไม่มีเสียง) + ภาพตัวอย่าง .png
    outs = ชื่อไฟล์ .mp4 ปลายทาง คืนไฟล์ที่ได้จริง"""
    import subprocess
    words = query.split()
    query = " ".join(words[:5]) or "nature"
    pex, pix = _keys()
    sources = ([_pexels_video_urls] if pex else []) + ([_pixabay_video_urls] if pix else [])
    if not sources:
        raise RuntimeError("วิดีโอฟรีต้องมีคีย์ Pixabay (ใส่ในช่อง PEXELS_API_KEY ของโน้ตบุ๊ก)")
    errors = []
    for fn in sources:
        urls = []
        for q in dict.fromkeys([query, " ".join(words[:2])]):
            try:
                urls = fn(q, len(outs), lang)
            except urllib.error.HTTPError as e:
                errors.append("คีย์ไม่ถูกต้อง" if e.code in (401, 403) else "ค้นบ่อยเกินโควตา" if e.code == 429
                              else f"HTTP {e.code}")
                break
            except Exception as e:
                errors.append(str(e))
                break
            if urls:
                break
        got = _download_videos(urls, outs)
        if got:
            return got
    if errors:
        raise RuntimeError("หาวิดีโอไม่ได้ — " + "; ".join(errors))
    return []


def normalize_video(src: Path, out: Path, max_len: float = 20) -> None:
    """แปลงวิดีโอเป็นคลิปมาตรฐานสำหรับแทรกในฉาก + ภาพตัวอย่าง (ชื่อเดียวกัน .png)"""
    import subprocess
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-t", f"{max_len}",
                        "-an", "-vf", "scale='if(gt(iw,ih),min(1280,iw),-2)':'if(gt(iw,ih),-2,min(1280,ih))',fps=30,"
                                      "format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                        "-movflags", "+faststart", str(out)], capture_output=True, text=True)
    if r.returncode != 0 or not out.exists():
        raise RuntimeError("แปลงวิดีโอไม่ได้: " + (r.stderr or "")[-200:])
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", "1", "-i", str(out),
                    "-frames:v", "1", "-vf", "scale='min(1024,iw)':-2", str(out.with_suffix(".png"))])
    if not out.with_suffix(".png").exists():  # คลิปสั้นกว่า 1 วิ
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(out),
                        "-frames:v", "1", str(out.with_suffix(".png"))])


def placeholder(out: Path, width: int, height: int, seed: int = 0) -> None:
    """ภาพพื้นหลังไล่สีสวยๆ (ใช้เมื่อวาดด้วย AI ไม่ได้)"""
    from PIL import Image, ImageDraw, ImageFilter
    import colorsys
    import random
    rnd = random.Random(seed)
    w, h = max(64, width // 4), max(64, height // 4)
    hue = rnd.random()
    c1 = tuple(int(x * 255) for x in colorsys.hsv_to_rgb(hue, 0.65, 0.55))
    c2 = tuple(int(x * 255) for x in colorsys.hsv_to_rgb((hue + 0.12) % 1, 0.75, 0.25))
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3)))
    for _ in range(7):  # วงแสงฟุ้งๆ
        r = rnd.randint(w // 8, w // 3)
        x, y = rnd.randint(0, w), rnd.randint(0, h)
        col = tuple(int(v * 255) for v in colorsys.hsv_to_rgb((hue + rnd.random() * 0.3) % 1, 0.4, 0.9))
        layer = Image.new("RGB", (w, h), (0, 0, 0))
        ImageDraw.Draw(layer).ellipse((x - r, y - r, x + r, y + r), fill=col)
        img = Image.blend(img, Image.composite(layer, img, layer.convert("L")), 0.25)
    img = img.filter(ImageFilter.GaussianBlur(max(2, w // 40))).resize((width, height), Image.LANCZOS)
    img.save(out)
