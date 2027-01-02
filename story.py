"""
โหมดข้อความ → คลิป: เรียบเรียงข้อความเป็นบทคลิปสั้น แบ่งฉาก วาดภาพประกอบ
แล้วทำแอนิเมชัน (ซูม/แพน, หัวข้อเลื่อนเข้า, ซับ, ทรานซิชัน) พร้อมเสียงพากย์
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import graphics as G
import imagegen
import pipeline as P

STORY_PROMPT = """คุณเป็นครีเอเตอร์คลิปสั้น TikTok ชาวไทยมืออาชีพ เปลี่ยนข้อมูลด้านล่างให้เป็นบทคลิปสั้นแนวตั้งที่น่าดูจนจบ

ข้อกำหนด:
- ความยาวรวมประมาณ {target} วินาที แบ่งเป็น {n} ฉาก (ฉากละ 4-9 วินาที)
- สำคัญมาก: บทพากย์ทุกฉากรวมกันต้องไม่เกิน {budget} ตัวอักษร (ไม่นับช่องว่าง) เพื่อให้คลิปยาวไม่เกิน {target} วินาที
  ถ้าข้อมูลยาว ให้สรุปเฉพาะประเด็นที่น่าสนใจที่สุด ไม่ต้องเล่าทุกรายละเอียด
- ฉากแรกต้องเปิดแรง ดึงความสนใจทันที (ตั้งคำถาม/ประโยคน่าตกใจ/สัญญาว่าจะได้อะไร)
- เล่าต่อเนื่อง ภาษาพูดเป็นกันเอง กระชับ เหมือนเพื่อนเล่าเรื่องให้ฟัง น้ำเสียงจริงใจ ไม่โอเวอร์
  ความตื่นเต้นมาจากเนื้อเรื่อง ไม่ใช่จากคำเว่อร์ — ห้ามใช้คำเกินจริงซ้ำๆ (สุดยอด/ไม่น่าเชื่อ/ช็อกโลก/ระดับตำนาน/บ้าไปแล้ว)
  ทั้งคลิปใช้เครื่องหมาย ! ได้ไม่เกิน 1 ครั้ง ห้ามลากเสียง (ว้าววว มากกก) ห้ามอุทาน (โอ้โห/ว้าว/เฮ้ย) เกิน 1 ครั้ง
- ฉากสุดท้ายปิดด้วย 2 อย่างสั้นๆ (รวมไม่เกิน 2 ประโยค):
  (1) เหตุผลที่ควรกดติดตาม โดยทิ้งปมเรื่องที่เกี่ยวข้องให้อยากรู้ต่อ (เช่น "ยังมีตัวละครที่แข็งแกร่งกว่านี้อีก กดติดตามไว้ เดี๋ยวมาเล่า")
  (2) คำถามสั้นๆ ชวนคอมเมนต์ (เช่น "คุณว่าใครชนะ? คอมเมนต์บอกหน่อย")
  ถ้าทำได้ ให้ประโยคจบต่อกลับไปหาประโยคเปิดของคลิปได้ลื่นๆ (คนดูวนซ้ำ)
  ห้ามใช้ประโยคเหมาๆ อย่าง "ฝากกดไลก์ กดแชร์ กดติดตาม กดกระดิ่ง" และอย่าสัญญาเรื่องที่ไม่มีในข้อมูลแบบระบุรายละเอียด
- ยึดตามข้อมูลที่ให้มา ห้ามแต่งข้อเท็จจริง ตัวเลข หรือชื่อที่ไม่มีในข้อมูล
- ถ้าข้อมูลเป็นภาษาอื่น (เช่น อังกฤษ) ให้แปลและเล่าเป็นภาษาไทยที่เป็นธรรมชาติ ไม่แข็งแบบแปลตรงตัว ชื่อคน/สถานที่/แบรนด์ให้ทับศัพท์
{extra}
- ปูทางก่อนเฉลยเสมอ: เขาเป็นใคร อยากได้อะไร → เกิดอะไรขึ้นกับเขา → เขาเลยทำอะไร → ผลเป็นยังไง
  จะบอกว่าใครแค้น เปลี่ยนไป หรือทำเรื่องใหญ่ ต้องเล่าสาเหตุให้คนดูเข้าใจก่อน ห้ามโผล่มาแค่ "เพราะเขาเสียครอบครัว" แล้วข้ามไป
- หนึ่งฉากหนึ่งความคิด ประโยคสั้น ฟังรอบเดียวเข้าใจ ชื่อหรือตัวเลขใหม่ไม่เกิน 1-2 อย่างต่อฉาก
- เลือกเล่าเรื่องเดียวให้จบและเข้าใจ ดีกว่ายัดหลายประเด็น ตัดประเด็นรองทิ้งได้ แต่ห้ามตัดสาเหตุที่ทำให้เรื่องเกิด
- เล่าเรื่อยๆ ไม่เร่ง หลังคำถามหรือเรื่องสำคัญ อย่าเพิ่งต่อข้อมูลใหม่ทันที ให้คนดูได้คิดตาม
- บทพากย์แต่ละฉาก (narration) 1-2 ประโยค ยาวประมาณ {per_scene} ตัวอักษร ห้ามมีอีโมจิ
- headline: ข้อความสั้นบนจอ 2-6 คำ สรุปฉากนั้น (ไม่ต้องซ้ำบทพากย์) เว้นว่างได้
- image: คำบรรยายภาพประกอบเป็นภาษาอังกฤษ 10-25 คำ บรรยายสิ่งที่เห็นชัดๆ (คน สถานที่ สิ่งของ แสง มุมกล้อง)
  ห้ามใส่ชื่อคนจริง คนดัง ตัวละครหรือโลโก้ที่มีลิขสิทธิ์ — ให้บรรยายแบบทั่วไปแทน และห้ามให้มีตัวหนังสือในภาพ
- search: คำค้นภาพถ่ายในคลังภาพ ภาษาอังกฤษ 2-4 คำ (เช่น "black coffee cup", "woman jogging park")
{graphic_rules}
{mood_rules}
{badge_rules}

ตอบเป็น JSON อย่างเดียว:
{{"title": "ชื่อคลิปดึงดูด (อีโมจิได้ 1-2 ตัว)", "summary": "แคปชัน 1-2 ประโยค + แฮชแท็ก 3-5 อัน",
 "scenes": [{{"narration": "...", "headline": "...", "image": "...", "search": "...", "graphic": null, "mood": "calm", "badge": "", "quote": "", "real": false}}]}}

ข้อมูล:
{text}"""

VISUAL_PROMPT = """You are a storyboard artist for short vertical videos.
Below is a Thai narration script, already split into {n} numbered scenes. Do NOT change the narration.

Step 1 — read the WHOLE script and work out: the main topic, the setting/place, the era, and the main characters.
Step 2 — for EACH scene write:
- "headline": short on-screen text in THAI, 2-6 words, summarising that scene (may be empty "")
- "image": an English image-generation prompt, 15-35 words, that shows EXACTLY what that scene's narration talks about.
  Start with the main subject, then the action, then the place, lighting and camera shot (close-up / wide shot).
  Stay consistent with the topic and setting from Step 1 — every image must clearly belong to this same story.
  Recurring characters must be described with the SAME appearance every time (age, gender, hair, clothes).
  If the scene states a fact, number or idea, show a concrete visual of it (never an unrelated generic scene).
  The SPECIFIC object the narration is about must be the main subject and clearly visible — if it is small or a detail
  (e.g. "the tiny hole in an airplane window"), use a macro / extreme close-up of exactly that detail and describe its
  shape and location, instead of a wide view of the whole thing (not just "airplane wing in the sky").
  No text or letters in the image. No real people's names, celebrities, brands or copyrighted characters — describe them generically.
  NEVER put in characters, logos, costumes or people from a DIFFERENT franchise/company/story than this one
  (e.g. no Superman, Batman or Wonder Woman in a Marvel story). Do not draw a real person's face: show their work,
  workplace, hands or a silhouette instead (and set "real": true so a real photo is searched).
- "search": 2-4 English words to search a stock-photo site for this scene (e.g. "shark swimming deep ocean").
  If the scene is about a specific real person/event/place/product, the search MUST contain its exact English name
  (e.g. "Stan Lee", "Fantastic Four 1961 comic") so a real photo can be found.
  BUT every scene needs a DIFFERENT photo: search for what THIS scene's narration shows (the exact place, event,
  object, year or action it mentions), not only the main person's name. When the main person appears in many scenes,
  add the scene's own subject ("Rocafonda Mataro neighbourhood", "La Masia academy Barcelona", "Euro 2024 final trophy");
  never give two scenes the same search words.
  A story set in the past: say the era in the search ("vintage classroom 1900s", "old wooden sailing ship"), so no modern photo turns up.
{graphic_rules}
{mood_rules}
{badge_rules}
Also write "cta": a short natural spoken Thai ending (max 110 characters, 2 short sentences, no emoji):
first a REASON to follow the channel that teases a related topic (e.g. "ยังมีตัวละครที่แข็งแกร่งกว่านี้อีก กดติดตามไว้ เดี๋ยวมาเล่า"),
then a short question that invites comments (e.g. "คุณว่าใครชนะ? คอมเมนต์บอกหน่อย").
Never use generic lines like "ฝากกดไลก์ กดแชร์ กดติดตาม กดกระดิ่ง". Vary the wording to fit this story.

Reply with JSON only:
{{"topic": "one English sentence: what the story is about", "characters": "English description of main characters, or empty", "cta": "...",
 "title": "catchy Thai title (1-2 emoji ok)", "summary": "Thai caption 1-2 sentences + 3-5 hashtags",
 "scenes": [{{"headline": "...", "image": "...", "search": "...", "graphic": null, "mood": "calm", "badge": "", "quote": "", "real": false}}]}}
"scenes" must contain exactly {n} items, in order.

Script:
{scenes}"""

SCENE_PROMPT = """Write an English image-generation prompt for ONE scene of a Thai short video.
Story topic: {topic}
Previous scene: {prev}
THIS scene's Thai narration: {narr}
Next scene: {next}

The image must show exactly what THIS scene's narration is about, matching the story topic.
15-30 words: main subject first, then action, place, lighting, camera shot. No text in the image.
No real people's names, celebrities, brands or copyrighted characters.
Reply with JSON only: {{"image": "...", "search": "2-4 English words for a stock photo", "headline": "Thai 2-6 words"}}"""

MOOD_RULES = """- "mood": the feeling of this scene, so the animation can match it. One of:
  "hook" (attention-grabbing opener — usually scene 1), "calm", "info" (explaining facts/numbers),
  "exciting" (action, fast, competition), "shock" (surprise, twist, danger), "sad" (sad, serious, loss),
  "happy" (fun, good news, success, friendly ending). Vary it with the story — not the same mood everywhere."""

BADGE_RULES = """- "badge": ONLY for true stories (history, sports, news, real people/places): a short Thai date/place tag for this scene,
  like "1 พ.ค. 2019 · คัมป์นู" or "ปี 1969 · ดวงจันทร์". Use only facts you are sure of; otherwise "". Fiction/general topics: "".
- "quote": a short famous line really said in this moment (max 30 characters, Thai or original language), e.g. "Never Give Up".
  Only if it is a well-known real quote; otherwise "". Never invent quotes.
- "real": true ONLY if the scene needs a real, identifiable face/event/place that a generic picture cannot show (a specific match, trophy, ceremony, the named person's face, a famous landmark). Atmosphere, childhood, feelings, generic football/sport, objects, streets, crowds → false, and write a vivid "image" prompt for them.
- "amb": quiet background ambience that puts the viewer IN this scene's place/feeling, one of:
  "space", "signal" (radio static + beeps), "tension" (dark mysterious drone), "heart" (heartbeat, suspense),
  "clock" (ticking, time running out), "wind" (cold/wind/snow/desert), "rain", "waves" (sea/beach),
  "fire", "war" (distant explosions/battle), "night" (crickets, quiet night), "magic" (dream/fantasy/wonder), or "" for none.
  Keep the same ambience across consecutive scenes in the same place; use "" when nothing fits.
- "fx": ONE short sound effect at the start of the scene, or "": "boom" (big reveal/shock), "riser" (build-up just
  before a reveal), "beep", "heart", "shutter" (photo taken), "glitch" (error/strange signal), "ding" (good idea/answer).
  Use fx in at most a third of the scenes."""

MOODS = {"hook": "⚡ เปิดแรง", "calm": "🌿 สบายๆ", "info": "💡 ให้ข้อมูล", "exciting": "🔥 ตื่นเต้น",
         "shock": "😱 ช็อก/หักมุม", "sad": "🥀 เศร้า/จริงจัง", "happy": "😄 สนุก/ดีใจ"}

# อารมณ์ฉาก → กล้อง · ทรานซิชันเข้าฉาก (Dissolve เป็นหลัก · ช็อก=จางขาว · เศร้า=จางดำ) · แฟลชตอนเปิด · เสียงเอฟเฟกต์ · โทนสี
MOOD_STYLE = {
    "hook": {"cam": ["punch"], "tr": "fade", "flash": True, "sfx": "whoosh"},
    "calm": {"cam": ["zoom_in", "pan_right", "pan_left"], "tr": "fade"},
    "info": {"cam": ["zoom_in", "pan_up", "pan_right"], "tr": "fade"},
    "exciting": {"cam": ["pan_right", "pan_left"], "tr": "fade", "sfx": "whoosh",
                 "color": "eq=contrast=1.08:saturation=1.15"},
    "shock": {"cam": ["punch"], "tr": "fadewhite", "flash": True, "sfx": "hit",
              "color": "eq=contrast=1.12"},
    "sad": {"cam": ["zoom_out"], "tr": "fadeblack", "color": "eq=saturation=0.65:brightness=-0.03"},
    "happy": {"cam": ["pan_up", "zoom_in"], "tr": "fade", "color": "eq=saturation=1.18:brightness=0.02"},
}


def _badge_rules() -> str:
    import sfxlib as SL
    return BADGE_RULES + SL.ai_rules()


def _badges(v: dict, narr: str = "") -> dict:
    """ป้ายวันที่/สถานที่ + คำพูดดัง จากคำตอบ AI (ตัดให้สั้น ไม่มีอีโมจิ)
    ปี/ตัวเลขในป้ายต้องมีอยู่ในบทฉากนั้นจริง — AI ชอบเดาปีผิด (เช่น ป้าย "1823" ในฉากที่พูดถึงปี 1990)"""
    b = P.clean_text(str(v.get("badge") or ""))[:36]
    narr = narr or str(v.get("narration") or "")
    if b and narr:
        nums = re.findall(r"\d{3,4}", b)
        if any(n not in narr for n in nums):
            b = ""
    q = P.clean_text(str(v.get("quote") or "")).strip('"“”')[:40]
    amb = str(v.get("amb") or "").strip().lower()
    fx = str(v.get("fx") or "").strip().lower()
    return {"badge": b, "quote": q, "real": bool(v.get("real") or b),
            "amb": amb if amb in G.AMB else "", "fx": fx if fx in G.FX_NAMES else "",
            # หมวดจากคลังเสียงของบอส (finish_sound แปลงเป็นไฟล์จริง)
            "sfx_cat": re.sub(r"[^\w\-ก-๙ ]", "", str(v.get("sfx") or ""))[:40].strip(),
            "amb_cat": re.sub(r"[^\w\-ก-๙ ]", "", str(v.get("sfx_amb") or ""))[:40].strip()}


# AI ไม่ได้เลือกเสียงประกอบ → เดาจากคำในบท (ลำดับสำคัญ: ตัวแรกที่เจอชนะ)
AMB_RULES = [
    ("signal", r"สัญญาณ|วิทยุ|คลื่นวิทยุ|ดาวเทียม|เรดาร์|กล้องโทรทรรศน์|รหัสลับ|ข้อความจาก"),
    ("space", r"อวกาศ|ดวงดาว|ดาวเคราะห์|กาแล็กซี|จักรวาล|ดวงจันทร์|ดาวอังคาร|นักบินอวกาศ|มนุษย์ต่างดาว|เอเลี่ยน|ยูเอฟโอ|UFO"),
    ("war", r"สงคราม|สนามรบ|สนามเพลาะ|ทหาร|ระเบิด|ปืนใหญ่|กองทัพ|การรบ"),
    ("waves", r"ทะเล|มหาสมุทร|ชายหาด|คลื่น|เรือ|ใต้น้ำ|ฉลาม|วาฬ|เกาะ"),
    ("rain", r"ฝน|พายุ|ฟ้าผ่า|น้ำท่วม|มรสุม"),
    ("wind", r"หิมะ|หนาว|ขั้วโลก|ทะเลทราย|ภูเขาสูง|ยอดเขา|ลมแรง|น้ำแข็ง|คริสต์มาส"),
    ("fire", r"ไฟไหม้|เปลวไฟ|ภูเขาไฟ|กองไฟ|ลาวา|เผา"),
    ("clock", r"นาฬิกา|นับถอยหลัง|เวลาเหลือ|ทันเวลา|วินาทีสุดท้าย|หมดเวลา"),
    ("night", r"กลางคืน|เที่ยงคืน|ป่าลึก|ในป่า|ค่ำคืน"),
    ("magic", r"เวทมนตร์|ความฝัน|ฝันว่า|มหัศจรรย์|เทพนิยาย|ปาฏิหาริย์"),
    ("tension", r"ปริศนา|ลึกลับ|ไม่มีใครรู้|ไม่มีใครอธิบาย|หายตัว|ผี|สยอง|ฆาตกร|คดี|ความลับ|น่ากลัว"),
]


def guess_amb(text: str) -> str:
    for name, pat in AMB_RULES:
        if re.search(pat, text or "", re.I):
            return name
    return ""


HARSH_AMB = {"signal", "clock", "rain", "fire", "heart"}
# เสียงสังเคราะห์ที่แทนด้วยไฟล์จริงจากคลังเสียงของบอสได้ (เฉพาะเสียงต้นฉาก/ที่ AI เลือก — ไม่แทนเสียงติ๊กของกราฟิกที่ดังถี่)
SUB_LIB = {"whoosh", "hit", "boom", "riser", "glitch", "shutter", "beep", "heart", "ding"}
LIB_VOL = {"whoosh": 0.32, "hit": 0.34, "boom": 0.4, "riser": 0.35, "ding": 0.3}  # คลังปรับไว้ -16 LUFS แล้ว  # เสียงแหลม/ซ่า/เต้นซ้ำๆ ฟังนานแล้วรำคาญ


HEAVY = {"hit", "boom"}  # เสียง "ตึ้ง"


def heavy_plan(scenes: list[dict], gap: int = 3) -> list[bool]:
    """🔇 ลดเสียงตึ้ง: ฉากไหนได้ตึ้ง — ห่างกันอย่างน้อย {gap} ฉาก · ฉากช็อก/เปิดเผย/ที่บอสเลือกเองได้ก่อน
    (ไม่ได้ตึ้ง = ตัดเสียงตึ้งของกราฟิก/อารมณ์ฉากออก เหลือฟิ้ว/ป๊อปเบาๆ)"""
    n = len(scenes)
    ok = [False] * n
    def want(s):
        fx = str(s.get("fx") or "")
        return 3 if s.get("fx_user") and fx else 2 if fx == "boom" or s.get("mood") == "shock" else 0
    for k in sorted(range(n), key=lambda k: (-want(scenes[k]), k)):
        w = want(scenes[k])
        if w == 3 or (w and not any(ok[max(0, k - gap + 1):k + gap])):
            ok[k] = True
    for k in range(n):  # ฉากอื่น (เช่น ตัวเลขกราฟิกขึ้น) ได้ตึ้งเฉพาะที่ห่างจากตึ้งอื่นมากๆ
        if not ok[k] and not any(ok[max(0, k - gap * 2 + 1):k + gap * 2]):
            ok[k] = True
    return ok


def finish_sound(scenes: list[dict]) -> None:
    """ทุกฉากมีเสียงบรรยากาศ (ถ้าเข้ากัน) — ฉากที่ยังไม่ได้เลือก เดาจากบท / ใช้ของฉากก่อนหน้าถ้าเป็นเรื่องเดียวกัน
    เสียงแหลม/ซ่า (สัญญาณ นาฬิกา ฝน ไฟ หัวใจ) ใช้ได้ไม่เกิน 1 ฉากติดกัน · เอฟเฟกต์พิเศษไม่เกิน 1 ใน 3 ฉาก"""
    import sfxlib as SL
    prev, last_fx = "", -9
    used: dict = {}
    has_lib = bool(SL.auto_categories("fx") or SL.auto_categories("amb"))
    for k, s in enumerate(scenes):
        if has_lib:  # 🔊 คลังเสียงของบอส: AI เลือกหมวดมา / เดาจากบท → ไฟล์จริง (บอสเปลี่ยนเองได้ในหน้าตรวจบท)
            narr = s.get("narration", "")
            if not s.get("fx_user") and not str(s.get("fx") or "").startswith("lib:"):
                ai_soon = any(x.get("sfx_cat") or x.get("fx") for x in scenes[k + 1:k + 3])  # อย่าให้การเดาไปบังเสียงที่ AI เลือกฉากถัดไป
                cat = s.pop("sfx_cat", "") or ("" if s.get("fx") or ai_soon or k - last_fx < 3 else SL.guess("fx", narr))
                if cat == "cartoon" and not SL.funny(narr):  # เสียงการ์ตูนเด้งดึ๋ง เฉพาะประโยคตลกจริง (AI ชอบเลือกให้เรื่องจริงจัง)
                    cat = ""
                desc = s.get("search") or s.get("image") or ""  # 🧠 คำบรรยายภาษาอังกฤษของฉาก → การ์ดจอเลือกไฟล์เสียงที่ตรงที่สุด
                ref = SL.resolve_smart("fx", cat, used, desc) if cat else ""
                if ref:
                    s["fx"] = ref
            if not s.get("amb_user") and not s.get("amb"):
                cat = s.pop("amb_cat", "") or SL.guess("amb", narr)
                ref = SL.resolve_smart("amb", cat, used, s.get("search") or s.get("image") or "") if cat else ""
                if ref:
                    s["amb"] = ref
        s.pop("sfx_cat", None); s.pop("amb_cat", None)
        if "amb" not in s or s.get("amb") is None:
            s["amb"] = guess_amb(s.get("narration", "")) or (prev if prev in ("space", "war", "waves", "wind", "night") else "")
        if s.get("amb") in HARSH_AMB and s.get("amb") == prev and not s.get("amb_user"):
            s["amb"] = ""
        if not s.get("fx"):
            s["fx"] = ""
        elif not s.get("fx_user"):
            if k == 0 or k - last_fx < 3:  # ฉากแรกไม่ใส่เสียงให้เอง (ดังก่อนเริ่มพูด = เสียงตึ้งต้นคลิป)  # เอฟเฟกต์ถี่เกิน → ตัดออก
                s["fx"] = ""
            else:
                last_fx = k
        prev = s.get("amb") or ""


def guess_mood(text: str, i: int, n: int) -> str:
    """AI ไม่ได้บอกอารมณ์ฉาก → เดาจากคำในบท"""
    t = text or ""
    if i == 0:
        return "hook"
    if re.search(r"ตกใจ|ช็อก|ไม่น่าเชื่อ|อันตราย|หักมุม|แต่แล้ว|ทันใดนั้น|ระเบิด|สยอง|น่ากลัว|เตือน", t):
        return "shock"
    if re.search(r"เศร้า|เสียใจ|สูญเสีย|เสียชีวิต|ร้องไห้|น่าเสียดาย|โศก|ล้มเหลว|เจ็บปวด", t):
        return "sad"
    if re.search(r"เร็ว|แข่ง|บุก|วิ่ง|สู้|มันส์|ระทึก|พุ่ง|ไล่ล่า|ทะยาน", t):
        return "exciting"
    if re.search(r"ดีใจ|สนุก|สำเร็จ|ชนะ|ยินดี|ตลก|ฮา|มีความสุข|ว้าว", t) or i == n - 1:
        return "happy"
    if re.search(r"\d", t):
        return "info"
    return "calm" if i % 2 else "info"


def clean_mood(v, text: str, i: int, n: int) -> str:
    v = str(v or "").strip().lower()
    return v if v in MOODS else guess_mood(text, i, n)


GENERIC_IMAGES = [
    "soft glowing abstract background, bokeh lights, calm atmosphere",
    "a person thinking at a desk by the window, warm morning light",
    "wide landscape at golden hour, dramatic sky",
    "close-up of hands writing in a notebook, cozy light",
    "city street at night with neon reflections",
    "a cup of coffee on a wooden table, sunlight",
]


GRAPHICS_ON = True  # ปิดได้จากหน้าเว็บ (opts["graphics"])


def _graphic_rules() -> str:
    return G.GRAPHIC_RULES if GRAPHICS_ON else '- "graphic": always null'


def auto_gfx(scenes: list[dict], provider: str) -> int:
    """🎬 บอสให้บทมา → โปรแกรมเลือกฉากที่มีปี/ตัวเลขเด่น/เปรียบเทียบ/แนะนำตัวละคร แล้วทำเป็นฉากกราฟิก 3D ให้เอง
    Shorts ≤2 ฉาก · คลิปยาว ~1 ฉากต่อ 25 ประโยค (ไม่เกิน 6) · ลบ/แก้ได้ในหน้าตัดต่อ (ปุ่ม กราฟิก → เลิกใช้)
    เวลาเพิ่ม: AI เลือก ~5-15 วิ (เพดาน 40 วิ) + วาดฉากละ ~30-60 วิ ตอนทำวิดีโอ (เพดานฉากละ 3 นาที)"""
    try:
        import gfx3d as GX
        if not GX.AUTO or not GX.find_browser() or not scenes:
            return 0
        n = len(scenes)
        mx = 2 if n <= 40 else min(6, n // 25 + 2)
        picks = GX.auto_pick([s.get("narration") or "" for s in scenes], provider, mx)
        for i, g in picks.items():
            scenes[i]["gfx"] = g
        if picks:
            print(f"🎬 เลือกฉากกราฟิกให้เอง {len(picks)} ฉาก: {sorted(i + 1 for i in picks)}")
        return len(picks)
    except Exception as e:
        print("เลือกฉากกราฟิกไม่ได้:", str(e)[-150:])
        return 0


def fix_ai_moods(scenes: list[dict]) -> int:
    """🛡 กฎกันพลาดหลัง AI เขียนบท (AI ในเครื่องชอบใส่อารมณ์ผิดที่): ฉากแรก = เปิดเรื่อง (hook) เสมอ
    · "hook" ที่ฉากอื่น → เดาอารมณ์จากคำในบทแทน (ไม่ให้ฉากจบได้กล้องกระชาก+เสียงฟิ้วแบบฉากเปิด) — คืนจำนวนที่แก้"""
    n, fixed = len(scenes), 0
    for i, sc in enumerate(scenes):
        v = str(sc.get("mood") or "").strip().lower()
        want = "hook" if i == 0 else (v if v != "hook" else (guess_mood(sc.get("narration", ""), i, n).replace("hook", "info")))
        if want != v and (i == 0 or v == "hook"):
            sc["mood"] = want
            fixed += 1
    return fixed


def finish_moods(scenes: list[dict]) -> None:
    for i, sc in enumerate(scenes):
        sc["mood"] = clean_mood(sc.get("mood"), sc.get("narration", ""), i, len(scenes))


def _nums_grounded(g, narration: str) -> bool:
    """ทุกตัวเลขในกราฟิก (ค่า/ป้าย/หน่วย) ต้องอยู่ในบทของฉากนั้น"""
    nums: list[str] = []

    def walk(v):
        if isinstance(v, dict):
            for k, x in v.items():
                if k != "type":
                    walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, (str, int, float)):
            nums.extend(n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", str(v)))
    walk(g)
    have = {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", narration or "")}
    return all(n in have or n.rstrip("0").rstrip(".") in have for n in nums)


def finish_graphics(scenes: list[dict]) -> None:
    finish_moods(scenes)
    finish_sound(scenes)
    """ไม่ให้กราฟิกรกเกินไป (ไม่เกินครึ่งหนึ่งของฉาก ไม่ซ้ำแบบติดกัน) + ฉากไม่มี AI → เดาจากตัวเลขในบท"""
    if not GRAPHICS_ON:
        for s in scenes:
            s["graphic"] = None
        return
    for s in scenes:
        if "graphic" not in s:
            s["graphic"] = G.guess(s.get("narration", ""))
        elif s.get("graphic") and not _nums_grounded(s["graphic"], s.get("narration", "")):
            # 🛡 ตัวเลขในกราฟิกต้องมีอยู่ในบทจริง (เคยได้ "1823 ปี" ทั้งที่บทพูด "ปี 1990" — AI แต่งเลขเอง)
            print("ตัดกราฟิกที่มีตัวเลขไม่ตรงบท:", str(s["graphic"])[:120])
            s["graphic"] = G.guess(s.get("narration", ""))
    limit, used, prev = max(1, (len(scenes) + 1) // 2), 0, None
    for s in scenes:
        g = s.get("graphic")
        if g and (used >= limit or (prev and g["type"] == prev == "keyword")):
            s["graphic"] = None
            g = None
        if g:
            used += 1
        prev = g["type"] if g else None


def _split_sentences(text: str) -> list[str]:
    # ตัวย่อไทย (ดร. ค.ศ. พ.ศ. นพ. กม.) ไม่ใช่จุดจบประโยค — เดิม "ดร. ทันดิน" โดนตัดเป็นคนละฉาก
    text = re.sub(r"(?<![^\s(“\"])((?:[ก-ฮ]{1,3}\.){1,3})\s+(?=\S)", "\\1\u2060", text.strip())
    parts = re.split(r"(?<=[.!?。])\s+|\n+|\s{2,}", text)
    out = []
    for p in parts:
        p = p.replace("\u2060", " ").strip()
        while len(p) > 140:  # ประโยคยาวมาก → ตัดที่ช่องว่าง หรือรอยต่อคำไทยใกล้ 110 ตัวอักษร
            cut = _best_space(p)
            if cut <= 0:
                cut = _thai_boundary(p, 110)
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            out.append(p)
    return out


_HANG = re.compile(r"(?:ว่า|ประมาณ|ชื่อ|ที่|เช่น|คือ|ราว|อีก|ถึง|แค่|เพียง|กว่า|ของ|ใน|จาก|เป็น|นาน|ปี|\d)$")
_FRESH = re.compile(r"^(?:แต่|เพราะ|และ|เมื่อ|ตอน|ระหว่าง|ลอง|ถ้า|โดย|จน|ซึ่ง|แล้ว|จากนั้น|ต่อมา|ที่น่า|สุดท้าย|นี่|หลัง|ก่อน|ทำให้|ดังนั้น|จึง)")


def _best_space(p: str, lo: int = 50, hi: int = 120) -> int:
    """ช่องว่างที่ควรตัดฉาก: ขึ้นต้นประโยคใหม่ (แต่/เพราะ/เมื่อ…) ดีที่สุด · ไม่ตัดกลางตัวเลข+หน่วย หรือหลังคำที่ยังไม่จบ (ว่า/ประมาณ/ชื่อ…)
    เคยได้ "อุณหภูมิประมาณ | 465 องศา" → ภาพฉากหลังไม่รู้ว่าพูดถึงอะไร"""
    best, bs = -1, -99.0
    for m in re.finditer(r" +", p[:hi]):
        k = m.start()
        if k < lo:
            continue
        a, b = p[:k], p[m.end():]
        s = 10 * k / hi + (5 if _FRESH.match(b) else 0) - (12 if _HANG.search(a) or b[:1].isdigit() else 0) - (8 if len(b) < 20 else 0)
        if s > bs:
            best, bs = k, s
    return best


def _thai_boundary(p: str, n: int) -> int:
    try:
        from pythainlp.tokenize import word_tokenize
        pos, best = 0, 0
        for w in word_tokenize(p, engine="newmm"):
            if pos + len(w) > n:
                break
            pos += len(w)
            best = pos
        if best > 40:
            return best
    except Exception:
        pass
    return P._thai_cut(p, n)


def split_script(text: str, max_len: int = 110, cap: int = 40) -> list[str]:
    """แบ่งบทเป็นฉาก โดยเก็บทุกคำไว้ครบ (ฉากละ ~1-2 ประโยค / ไม่เกิน ~110 ตัวอักษร)"""
    paras = [P.glue_mai_yamok(p.strip()) for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    scenes = []
    for para in paras:
        cur = ""
        for s in _split_sentences(para):
            if cur and len(cur) + 1 + len(s) > max_len:
                scenes.append(cur)
                cur = s
            else:
                cur = f"{cur} {s}".strip()
        if cur:
            scenes.append(cur)
    # ฉากสั้นมาก (เช่น "สวัสดีครับ") รวมกับฉากถัดไป
    merged = []
    for sc in scenes:
        if merged and len(merged[-1]) < 25 and len(merged[-1]) + 1 + len(sc) <= max_len + 30:
            merged[-1] = f"{merged[-1]} {sc}"
        else:
            merged.append(sc)
    if len(merged) > 1 and len(merged[-1]) < 25 and len(merged[-2]) + 1 + len(merged[-1]) <= max_len + 30:
        merged[-2:] = [f"{merged[-2]} {merged[-1]}"]  # ปิดท้ายสั้นๆ ("ด้วยนะครับ") ไม่แยกเป็นฉากเดี่ยว
    return merged[:cap]


def thai_ratio(text: str) -> float:
    letters = re.findall(r"[A-Za-zก-๙]", text or "")
    return sum(1 for c in letters if "ก" <= c <= "๙") / len(letters) if letters else 1.0


LABEL_RE = re.compile(r"^\s*[\[(【]?\s*(ชื่อเรื่อง|หัวข้อ|ชื่อคลิป|title|บทพูด|บทพากย์|สคริปต์|script|ฮุก|hook|เนื้อหา|ตอนจบ|ปิดท้าย|"
                      r"ฉากที่\s*\d+|ช็อตที่\s*\d+|scene\s*\d+)\s*[\])】]?\s*[:：\-–]\s*", re.I)


def strip_labels(text: str) -> tuple[str, str]:
    """บทที่วางมามักมีป้ายกำกับ เช่น "ชื่อเรื่อง: …" "ฮุก: …" "ฉากที่ 1: …" — ไม่ใช่คำที่ต้องพากย์
    คืน (บทที่ตัดป้ายออกแล้ว, ชื่อเรื่องถ้ามีบรรทัดชื่อเรื่อง) · บรรทัดชื่อเรื่องไม่ถูกพากย์ (ไปเป็นชื่อคลิปแทน)"""
    title, out = "", []
    for line in text.splitlines():
        hd, line = P.script_heading(line)
        if hd is not None:  # "[00:00-00:50] เปิดเรื่อง" = หัวข้อ/เวลาในบท ไม่ใช่คำพากย์
            continue
        m = LABEL_RE.match(line)
        if m:
            label, rest = m.group(1).lower(), line[m.end():].strip()
            if label in ("ชื่อเรื่อง", "หัวข้อ", "ชื่อคลิป", "title") and not title:
                title = rest.strip(" \"'“”")[:80]
                continue
            line = rest
        out.append(line)
    return "\n".join(out).strip(), title


def make_story_plan(text: str, provider: str, target: float, mode: str = "verbatim",
                    graphics: bool = True, extra: str = "", strict: bool = False, longform: bool = False) -> dict:
    """mode="verbatim": อ่านตามบทที่ใส่ทุกคำ (AI แค่คิดภาพ+หัวข้อ) · "rewrite": ให้ AI เรียบเรียงใหม่
    strict=True (ลิงก์โพสต์/ข่าว): AI แปลไม่สำเร็จ = แจ้งผิดพลาด ไม่เอาต้นฉบับภาษาอื่นมาพากย์ตรงๆ"""
    global GRAPHICS_ON, LAST_AI_ERROR
    GRAPHICS_ON = graphics
    LAST_AI_ERROR = ""
    text = text.strip()
    if len(text) < 10:
        raise RuntimeError("ข้อความสั้นเกินไป ใส่ข้อมูลอย่างน้อย 1-2 ประโยค")
    if longform:
        if mode != "rewrite" and thai_ratio(text) >= 0.3:  # บทของบอสเอง → พากย์ทุกคำ แบ่งบทตามหัวข้อ ##
            return make_long_plan_verbatim(text, provider)
        if provider == "none":
            raise RuntimeError("คลิปยาวแบบให้ AI เรียบเรียงต้องใช้ AI — เลือก Gemini (ฟรี) หรือ Claude")
        return make_long_plan(text, provider, target, extra)
    foreign = thai_ratio(text) < 0.3
    if foreign and provider != "none":  # บทเป็นภาษาอื่น → ต้องแปลเป็นไทยก่อนพากย์
        mode, strict = "rewrite", True
    if mode == "rewrite":
        plan = _rewrite_plan(text, provider, target, extra)
        if plan:
            return plan
        if strict:
            raise RuntimeError("AI แปล/เรียบเรียงเป็นภาษาไทยไม่สำเร็จ"
                               + (f" ({LAST_AI_ERROR})" if LAST_AI_ERROR else "")
                               + " — ลองกดสร้างใหม่อีกครั้ง หรือเปลี่ยน AI (ถ้าโควตา Gemini หมด รอสักพักหรือพรุ่งนี้)")
    if foreign:
        raise RuntimeError("ข้อความเป็นภาษาอื่น ต้องเลือก AI (Gemini ฟรี) เพื่อแปลเป็นไทยก่อน")
    text, given_title = strip_labels(text)
    narrs = split_script(text)
    scenes = [{"narration": n_, "headline": "", "img": "", "image": "", "search": ""} for n_ in narrs]
    plan = {"title": given_title or (narrs[0][:40] if narrs else ""), "summary": "", "scenes": scenes}
    if provider != "none":
        fill_visuals(plan, provider)
    plan.pop("cta", "")  # บทของบอสเอง: ไม่แทรกฉากชวนติดตาม/คอมเมนต์เพิ่ม (บอสเขียนปิดท้ายเองอยู่แล้ว)
    for i, s in enumerate(scenes):  # AI คิดภาพให้ไม่ได้จริงๆ → ใช้ภาพทั่วไป แต่ทำเครื่องหมายเตือนไว้
        if not s["image"]:
            s["image"], s["generic"] = GENERIC_IMAGES[i % len(GENERIC_IMAGES)], True
    if fix_ai_moods(scenes):
        print("🛡 แก้อารมณ์ฉากที่ AI ใส่ผิดที่ (ฉากแรก = เปิดเรื่อง)")
    finish_graphics(scenes)
    auto_gfx(scenes, provider)
    bad = sum(1 for s in scenes if s.get("generic"))
    if bad:
        why = "ยังไม่ได้เลือก AI" if provider == "none" else (plan.pop("ai_error", "") or "AI ตอบไม่ได้")
        plan["note"] = (f"AI คิดภาพให้ตรงเนื้อหาไม่ได้ {bad}/{len(scenes)} ฉาก ({why}) — ฉากเหล่านี้ใช้ภาพทั่วไปที่ไม่เกี่ยวกับเรื่อง "
                        "กด 📷 ภาพถ่ายจริง / 📁 รูปของฉัน ทีละฉาก หรือแก้ปัญหา AI แล้วเริ่มใหม่")
    plan.pop("ai_error", None)
    return plan


LONG_PROMPT = """คุณเป็นนักเล่าเรื่องช่อง YouTube สารคดีภาษาไทยมืออาชีพ เขียนบทคลิปยาว (แนวนอน) ความยาวประมาณ {minutes} นาที จากข้อมูลด้านล่าง

ข้อกำหนด:
- บทพากย์รวมประมาณ {budget} ตัวอักษร (ไม่นับช่องว่าง) ขาด/เกินได้ไม่เกิน 10% — สำคัญ คลิปต้องยาวตามนี้
- แบ่งเป็น {chapters} บท (chapter) แต่ละบทมีชื่อสั้นๆ ไม่เกิน 20 ตัวอักษร เรียงเรื่องให้ลื่นไหล
- บทแรก "เปิดเรื่อง" ยาว 20-40 วินาที: ดึงความสนใจทันที (คำถาม/ข้อเท็จจริงที่น่าทึ่ง) แล้วบอกว่าคลิปนี้จะพาไปรู้อะไร โดยยังไม่เฉลย
- ทุก 1-2 นาที ใส่ประโยคดึงให้ดูต่อ เช่น "แต่เรื่องที่แปลกที่สุดยังไม่มา…" "และนี่คือจุดที่ทุกอย่างเปลี่ยนไป"
- ปูทางก่อนเฉลยเสมอ: เขาเป็นใคร อยากได้อะไร → เกิดอะไรขึ้นกับเขา → เขาเลยทำอะไร → ผลเป็นยังไง
  จะบอกว่าใครแค้น เปลี่ยนไป หรือทำเรื่องใหญ่ ต้องเล่าสาเหตุให้คนดูเข้าใจก่อน ห้ามโผล่มาแค่ "เพราะเขาเสียครอบครัว" แล้วข้ามไป
- หนึ่งย่อหน้าหนึ่งความคิด ประโยคสั้น ฟังรอบเดียวเข้าใจ ชื่อหรือตัวเลขใหม่ไม่เกิน 1-2 อย่างต่อย่อหน้า
- เล่าเรื่อยๆ ไม่เร่ง หลังคำถามหรือเรื่องสำคัญให้ขึ้นย่อหน้าใหม่ ให้คนดูได้คิดตาม
- เล่าแบบสารคดีที่สนุก ภาษาพูดเป็นธรรมชาติ มีจังหวะ ไม่ใช่อ่านรายงาน อธิบายบริบทให้คนที่ไม่รู้เรื่องเข้าใจ
- บทสุดท้าย: สรุปข้อคิด/คำถามที่ยังค้างคา แล้วชวนกดติดตามช่อง และคอมเมนต์ตอบคำถาม 1 ข้อ
- ยึดข้อเท็จจริงจากข้อมูลเท่านั้น ห้ามแต่งตัวเลข ชื่อ วันที่ หรือเหตุการณ์ ถ้าข้อมูลไม่พอ ให้ขยายด้วยการอธิบายบริบท/ความหมาย ไม่ใช่แต่งเพิ่ม
- ชื่อคน/สถานที่ภาษาอื่นให้ทับศัพท์ไทย ห้ามใส่อีโมจิหรือสัญลักษณ์ในบทพากย์
{extra}
ตอบ JSON อย่างเดียว:
{{"title": "ชื่อคลิป YouTube น่าคลิก ไม่เกิน 70 ตัวอักษร", "summary": "สรุปเรื่อง 1-2 ประโยค",
  "chapters": [{{"title": "ชื่อบท", "text": "บทพากย์ทั้งบท แบ่งย่อหน้าด้วยบรรทัดว่าง"}}]}}

ข้อมูล:
{text}"""


def make_long_plan(text: str, provider: str, target: float, extra: str = "") -> dict:
    """📺 คลิปยาว: AI เขียนบทเป็นบทๆ (chapter) → แบ่งฉากละ ~10-14 วิ → คิดภาพทีละชุด → ชื่อบทขึ้นจอตอนเปลี่ยนบท"""
    global LAST_AI_ERROR
    budget = speech_budget(target)
    chapters = max(4, min(9, round(target / 90)))
    data = None
    for limit in (30000, 14000):
        try:
            data = P._parse_json(P.ask_ai(provider, LONG_PROMPT.format(
                minutes=round(target / 60), budget=budget, chapters=chapters, extra=extra, text=text[:limit])))
            if data.get("chapters"):
                break
        except Exception as e:
            LAST_AI_ERROR = str(e)[:200]
            print("เขียนบทคลิปยาวไม่ได้:", e)
    chs = [c for c in (data or {}).get("chapters") or [] if isinstance(c, dict) and str(c.get("text") or "").strip()]
    if not chs:
        raise RuntimeError("AI เขียนบทคลิปยาวไม่สำเร็จ" + (f" ({LAST_AI_ERROR})" if LAST_AI_ERROR else "")
                           + " — ลองใหม่อีกครั้ง (ถ้าโควตา Gemini หมด รอหลังบ่าย 3 โมง)")
    try:  # AI มักเขียนสั้นกว่าที่สั่ง → ขยายบทที่สั้นให้ถึงความยาวที่ตั้ง (เรียก AI เพิ่ม 1 ครั้ง)
        _expand_chapters(chs, provider, budget, text)
    except Exception as e:
        print("ขยายบทคลิปยาวไม่ได้:", e)
    plan = _long_scenes(chs, provider, str(data.get("title") or "")[:90], str(data.get("summary") or ""))
    got = sum(len(re.sub(r"\s", "", s["narration"])) for s in plan["scenes"])
    if got < budget * 0.6:
        plan["note"] = (f"บทที่ได้สั้นกว่าที่ตั้งไว้ (ราว {got / SPEECH_CPS / 60:.1f} นาที) เพราะข้อมูลมีไม่พอเล่ายาว — "
                        "ใส่ข้อมูลเพิ่ม/ลิงก์บทความ หรือเลือกหัวข้อที่มีเรื่องเล่าเยอะกว่า")
    return plan


EXPAND_LONG_PROMPT = """บทคลิปยาวด้านล่าง "สั้นเกินไป" ต้องยาวรวมประมาณ {budget} ตัวอักษร (ตอนนี้ {got})
เขียนแต่ละบท (chapter) ใหม่ให้ยาวตาม "จำนวนตัวอักษรที่ต้องการ" ของบทนั้น (ขาด/เกินไม่เกิน 10%)
วิธีขยาย: เล่ารายละเอียดเหตุการณ์ บริบท เหตุผล ผลกระทบ และคำอธิบายให้คนไม่รู้เรื่องเข้าใจ จากข้อมูลต้นฉบับ
ห้ามแต่งข้อเท็จจริง ตัวเลข ชื่อ วันที่ที่ไม่มีในข้อมูล ห้ามพูดวนซ้ำ คงสำนวนเล่าแบบสารคดีที่สนุก
ตอบ JSON อย่างเดียว: {{"chapters": [{{"title": "ชื่อบทเดิม", "text": "บทที่ขยายแล้ว"}}]}} จำนวนบทเท่าเดิม ({n})

บทเดิม:
{chapters}

ข้อมูลต้นฉบับ:
{text}"""


def _expand_chapters(chs: list[dict], provider: str, budget: int, text: str) -> None:
    def size(t):
        return len(re.sub(r"\s", "", t or ""))
    got = sum(size(c.get("text")) for c in chs)
    if got >= budget * 0.85:
        return
    share = [max(1, size(c.get("text"))) for c in chs]
    want = [int(budget * w / sum(share)) for w in share]
    lines = "\n\n".join(f"### บทที่ {k + 1}: {c.get('title', '')} (ต้องการ ~{want[k]} ตัวอักษร)\n{c.get('text', '')}"
                          for k, c in enumerate(chs))
    data = P._parse_json(P.ask_ai(provider, EXPAND_LONG_PROMPT.format(
        budget=budget, got=got, n=len(chs), chapters=lines, text=text[:20000])))
    new = data.get("chapters") or []
    if len(new) != len(chs):
        return
    for c, nc in zip(chs, new):
        t = str((nc or {}).get("text") or "")
        if size(t) > size(c.get("text")):
            c["text"] = t


def _fill_chunk(sub: dict, provider: str, depth: int = 0) -> None:
    """คิดภาพทีละชุดแบบทนทาน: ชุดใหญ่ได้ไม่ครบ → แบ่งครึ่งแล้วลองใหม่ (ถูกกว่าถามทีละฉาก 18 ครั้งมาก)
    เหลือไม่กี่ฉาก → ค่อยถามทีละฉาก"""
    sc = sub["scenes"]
    for s in sc:
        s.setdefault("image", "")
    try:
        fill_visuals(sub, provider, one_by_one=False)
    except Exception as e:
        print("คิดภาพชุดนี้ไม่ได้:", e)
    miss = [s for s in sc if not s.get("image")]
    if not miss:
        return
    if len(miss) > 6 and depth < 2:
        h = len(miss) // 2
        for part in (miss[:h], miss[h:]):
            _fill_chunk({"title": sub.get("title", ""), "scenes": part}, provider, depth + 1)
            if not sub.get("summary"):
                sub["summary"] = ""
        return
    try:
        fill_visuals({"title": sub.get("title", ""), "scenes": miss}, provider, one_by_one=True)
    except Exception as e:
        print("คิดภาพทีละฉากไม่ได้:", e)


_HEAD = re.compile(r"^\s*(?:#{1,4}\s*|(?:บทที่|ตอนที่|ตอน|ภาค|Chapter)\s*\d+\s*[:.\-–]?\s*|\[)(.{1,60}?)\]?\s*$", re.I)


def make_long_plan_verbatim(text: str, provider: str) -> dict:
    """📺 คลิปยาวจากบทของบอสเอง: พากย์ทุกคำ · บรรทัด "## ชื่อบท" / "บทที่ 2 ..." = เริ่มบทใหม่ (ชื่อขึ้นจอ + ไทม์สแตมป์)"""
    chs, cur = [], {"title": "เปิดเรื่อง", "text": ""}
    for line in text.splitlines():
        hd, line = P.script_heading(line)
        if hd is not None:  # "[00:00-00:50] เปิดเรื่อง" → บทใหม่ชื่อ "เปิดเรื่อง" (ไม่พากย์ตัวเลขเวลา)
            if hd:
                if cur["text"].strip():
                    chs.append(cur)
                cur = {"title": P.clean_text(hd)[:40], "text": ""}
            continue
        m = _HEAD.match(line)
        if m and len(line.strip()) <= 64 and not re.search(r"[.!?。ๆ]\s*$", line.strip()[:-1] or ""):
            if cur["text"].strip():
                chs.append(cur)
            cur = {"title": P.clean_text(m.group(1)) or line.strip("#[] "), "text": ""}
        else:
            cur["text"] += line + "\n"
    if cur["text"].strip():
        chs.append(cur)
    if not chs:
        raise RuntimeError("บทว่างเปล่า")
    plan = _long_scenes(chs, provider, P.clean_text(chs[0]["text"])[:40], "", chapters=len(chs) > 1)
    if len(chs) == 1:
        plan["note"] = ("💡 อยากให้คลิปแบ่งเป็นบท (ชื่อบทขึ้นจอ + ไทม์สแตมป์ในคำอธิบาย) ใส่บรรทัดชื่อบทในบท "
                        "เช่น \"## จุดเริ่มต้น\" แล้วสร้างใหม่")
    return plan


def _long_scenes(chs: list[dict], provider: str, title: str, summary: str, chapters: bool = True) -> dict:
    """บทแบ่งตอน → ฉากละ ~10-14 วิ → คิดภาพทีละชุด 18 ฉาก → ชื่อบทขึ้นจอตอนเปลี่ยนบท"""
    scenes = []
    for ci, ch in enumerate(chs):
        body = re.sub(r"\n{3,}", "\n\n", str(ch.get("text") or "")).strip()
        parts = [P.clean_text(x) for x in split_script(body, max_len=150, cap=10000)]
        name = P.clean_text(str(ch.get("title") or ""))[:24]
        for k, narr in enumerate(x for x in parts if x):
            sc = {"narration": narr, "headline": "", "img": "", "image": "", "search": "", "chapter_no": ci}
            if k == 0 and chapters:
                sc["chapter"] = name or f"บทที่ {ci + 1}"
            scenes.append(sc)
    for k, sc in enumerate(scenes):  # จังหวะสารคดี: เว้นหายใจทุกฉาก เว้นยาวตอนจบบท
        nxt = scenes[k + 1] if k + 1 < len(scenes) else None
        sc["pause"] = 1.1 if nxt is None or nxt.get("chapter") else 0.35
    plan = {"title": title, "summary": summary, "scenes": scenes, "longform": True, "_auto_title": not summary}
    for a in range(0, len(scenes) if provider != "none" else 0, 18):  # คิดภาพทีละ 18 ฉาก (ทั้งเรื่องทีเดียว AI ตอบไม่ครบ)
        sub = {"title": "", "scenes": scenes[a:a + 18]}
        _fill_chunk(sub, provider)
        if not plan["summary"]:
            plan["summary"] = sub.get("summary", "")
        if a == 0 and sub.get("title") and (not plan["title"] or plan.get("_auto_title")):
            plan["title"] = sub["title"]
    plan.pop("_auto_title", None)
    for i, sc in enumerate(scenes):
        if not sc.get("image"):
            sc["image"], sc["generic"] = GENERIC_IMAGES[i % len(GENERIC_IMAGES)], True
        if sc.get("chapter") and sc["chapter_no"] > 0:  # ชื่อบทขึ้นจอ
            sc["graphic"] = {"type": "keyword", "text": f"{sc['chapter_no']}. {sc['chapter']}"[:30]}
    if fix_ai_moods(scenes):
        print("🛡 แก้อารมณ์ฉากที่ AI ใส่ผิดที่ (ฉากแรก = เปิดเรื่อง)")
    finish_graphics(scenes)
    auto_gfx(scenes, provider)
    return plan


def _ask(provider: str, prompt: str, pics: bool = False) -> dict:
    if pics:  # 🔎 งานคิดภาพ: Gemini ล่ม → รุ่นใหญ่ในคอมแทนรุ่นเล็ก
        with P.picture_words():
            return P._parse_json(P.ask_ai(provider, prompt))
    raw = P.ask_ai(provider, prompt)
    return P._parse_json(raw)


def _by_local() -> bool:
    """คำตอบล่าสุดมาจาก AI รุ่นเล็กในคอม → คำค้นภาพต้องตรวจซ้ำกับบท (seek.py)
    (รุ่นใหญ่ในคอมไม่ต้อง: วัดบนคอมบอส คำค้นรอบแรกตรงบทอยู่แล้ว ตรวจซ้ำเสีย 20 วิแล้วคำค้นแย่ลง)"""
    return P.answered_by() == "small"


import threading  # noqa: E402

FACTS = threading.local()  # 🎌 ข้อเท็จจริงของเรื่องที่ทำอยู่ (ชื่อตัวละครจริง) ใส่ในคำสั่ง AI


def fill_visuals(plan: dict, provider: str, one_by_one: bool = True) -> None:
    """คิดภาพประกอบทุกฉากจากบททั้งเรื่อง (รู้ว่าเรื่องเกี่ยวกับอะไร ตัวละครหน้าตายังไง)
    ฉากที่ได้ไม่ครบ → ถามทีละฉากซ้ำ (งานเล็กลง โมเดลเล็กทำได้แม่นขึ้น)"""
    scenes = plan["scenes"]
    topic = characters = ""
    try:
        data = _ask(provider, VISUAL_PROMPT.format(n=len(scenes), graphic_rules=_graphic_rules(), mood_rules=MOOD_RULES, badge_rules=_badge_rules(), scenes=(getattr(FACTS, "t", "") or "") + "\n".join(
            f"Scene {i + 1}: {s['narration']}" for i, s in enumerate(scenes))), pics=True)
        loc = _by_local()
        topic = str(data.get("topic") or "")[:300]
        characters = str(data.get("characters") or "")[:300]
        got = [v for v in data.get("scenes", []) if isinstance(v, dict)]
        if len(got) == len(scenes):  # จำนวนไม่ตรง = จับคู่ฉากผิดได้ → ไม่ใช้ แล้วถามทีละฉาก
            for s, v in zip(scenes, got):
                s["headline"] = P.clean_text(str(v.get("headline", "")))[:40]
                s["image"] = str(v.get("image", "")).strip()[:400]
                s["search"] = str(v.get("search", "")).strip()[:60]
                if loc:
                    s["_loc"] = 1
                s["graphic"] = G.clean(v.get("graphic"), s["narration"])
                s["mood"] = str(v.get("mood") or "")
                s.update(_badges(v, s["narration"]))
        plan["title"] = str(data.get("title") or plan["title"])
        plan["summary"] = str(data.get("summary") or "")
        cta = P.clean_text(str(data.get("cta") or ""))[:130]
        if cta and thai_ratio(cta) > 0.5:
            plan["cta"] = cta
    except Exception as e:
        print("AI คิดภาพทั้งเรื่องไม่สำเร็จ จะถามทีละฉาก:", e)
        plan["ai_error"] = P.error_text(e)
    if not topic:
        topic = " ".join(s["narration"] for s in scenes)[:300]
    topic += "\n" + getattr(FACTS, "t", "") if getattr(FACTS, "t", "") else ""
    for i, s in enumerate(scenes):
        if s["image"] or not one_by_one:
            continue
        try:
            v = _ask(provider, SCENE_PROMPT.format(
                topic=topic, narr=s["narration"],
                prev=scenes[i - 1]["narration"] if i else "(start of video)",
                next=scenes[i + 1]["narration"] if i + 1 < len(scenes) else "(end of video)"), pics=True)
            if _by_local():
                s["_loc"] = 1
            s["image"] = str(v.get("image", "")).strip()[:400]
            s["search"] = s["search"] or str(v.get("search", "")).strip()[:60]
            s["headline"] = s["headline"] or P.clean_text(str(v.get("headline", "")))[:40]
        except Exception as e:
            print(f"AI คิดภาพฉากที่ {i + 1} ไม่สำเร็จ:", e)
            plan["ai_error"] = P.error_text(e)
            if i == 0 and not any(x["image"] for x in scenes):
                break  # ฉากแรกก็ไม่ได้ + ทั้งเรื่องไม่ได้ = AI ใช้ไม่ได้เลย ไม่ต้องลองทุกฉาก
    if characters:  # ให้ตัวละครหน้าตาเหมือนกันทุกฉาก
        plan["characters"] = characters


LAST_AI_ERROR = ""
SPEECH_CPS = 11.5  # เสียงพากย์ไทยพูดได้ราว 11-12 ตัวอักษร/วินาที (ไม่นับช่องว่าง) ที่ความเร็ว +10%


def speech_budget(target: float) -> int:
    """จำนวนตัวอักษรบทพากย์ที่พอดีความยาวคลิป (หักเวลาเว้นระหว่างฉาก/ภาพปก ~10%)"""
    return int(target * 0.9 * SPEECH_CPS)


def _chars(t: str) -> int:
    return len(re.sub(r"\s", "", t or ""))


def fit_length(scenes: list[dict], budget: int) -> int:
    """AI เขียนยาวเกิน → ตัดฉากกลางเรื่องทีละฉาก (เก็บฉากเปิดและฉากปิดไว้) คืนจำนวนที่ตัด"""
    cut = 0
    while len(scenes) > 3 and sum(_chars(s["narration"]) for s in scenes) > budget * 1.15:
        mid = scenes[1:-1]
        drop = max(range(len(mid)), key=lambda k: (not mid[k].get("graphic"), _chars(mid[k]["narration"])))
        scenes.pop(drop + 1)
        cut += 1
    return cut


def _rewrite_plan(text: str, provider: str, target: float, extra: str = "") -> dict | None:
    """ลอง 2 รอบ (รอบสองตัดข้อมูลให้สั้นลง — กัน AI ตอบไม่จบ/JSON ขาด)"""
    global LAST_AI_ERROR
    if provider == "none":
        return None
    for limit in (8000, 3500):
        plan = _rewrite_once(text[:limit], provider, target, extra)
        if plan:
            if thai_ratio(" ".join(s["narration"] for s in plan["scenes"])) < 0.5:
                LAST_AI_ERROR = "AI ตอบกลับมาไม่ใช่ภาษาไทย"
                continue
            return plan
    return None


def _rewrite_once(text: str, provider: str, target: float, extra: str = "") -> dict | None:
    global LAST_AI_ERROR
    n = max(3, min(15, round(target / 7)))
    budget = speech_budget(target)
    try:  # 📊 กฎของช่องจากสถิติจริง (ถ้าเชื่อม YouTube แล้ว)
        import ytstats as YS
        extra = (extra + "\n" + YS.prompt_rules()).strip("\n")
    except Exception as e:
        print("อ่านกฎช่องไม่ได้:", e)
    try:
        prompt = STORY_PROMPT.format(target=int(target), n=n, text=text, graphic_rules=_graphic_rules(), mood_rules=MOOD_RULES, badge_rules=_badge_rules(),
                                     extra=extra, budget=budget, per_scene=max(40, min(110, budget // n)))
        raw = P.ask_ai(provider, prompt)
        loc = _by_local()
        data = P._parse_json(raw)
        scenes = []
        for s in data.get("scenes", []):
            narr = P.clean_text(str(s.get("narration", "")))
            if narr:
                scenes.append({"narration": narr, "headline": P.clean_text(str(s.get("headline", "")))[:40],
                               "image": str(s.get("image", "")).strip()[:300] or GENERIC_IMAGES[0], "img": "",
                               "search": str(s.get("search", "")).strip()[:60],
                               "graphic": G.clean(s.get("graphic"), narr), "mood": str(s.get("mood") or ""),
                               **({"_loc": 1} if loc else {}), **_badges(s)})
        if scenes:
            cut = fit_length(scenes, budget)
            plan = {"title": str(data.get("title", "")), "summary": str(data.get("summary", "")), "scenes": scenes}
            if cut:
                plan["note"] = f"บทยาวเกิน {int(target)} วินาที จึงตัดฉากกลางเรื่องออก {cut} ฉาก (อยากได้ยาวกว่านี้ เลื่อนความยาวคลิปให้มากขึ้นแล้วสร้างใหม่)"
            for s in scenes:
                if s["image"] == GENERIC_IMAGES[0]:
                    s["image"] = ""
            if any(not s["image"] for s in scenes):
                fill_visuals(plan, provider)
            for i, s in enumerate(scenes):
                if not s["image"]:
                    s["image"], s["generic"] = GENERIC_IMAGES[i % len(GENERIC_IMAGES)], True
            if fix_ai_moods(scenes):
                print("🛡 แก้อารมณ์ฉากที่ AI ใส่ผิดที่ (ฉากแรก = เปิดเรื่อง)")
            finish_graphics(scenes)
            auto_gfx(scenes, provider)
            return plan
        LAST_AI_ERROR = "AI ไม่ได้ส่งฉากกลับมา"
    except Exception as e:
        print("AI เรียบเรียงบทไม่สำเร็จ:", e)
        LAST_AI_ERROR = P.error_text(e)[:160]
    return None


def size_for(layout: str) -> tuple[int, int]:
    return (1920, 1080) if layout == "original" else (1080, 1920)


STOP = set("a an the of in on at with and or to for by from into over under very is are this that his her their its".split())


def search_terms(s: dict) -> str:
    if s.get("search"):
        return s["search"]
    words = [w.strip(",.") for w in (s.get("image") or "").split()]
    return " ".join([w for w in words if w.lower() not in STOP][:4]) or "abstract background"


def next_names(scene_dir: Path, i: int, n: int, ext: str = ".png") -> list[Path]:
    """ชื่อไฟล์ภาพ/วิดีโอใหม่ของฉากที่ i (scene_03_v2.png, _v3.mp4 …) ไม่ทับของเดิม"""
    out, v = [], 2
    while len(out) < n:
        p = scene_dir / f"scene_{i + 1:02}_v{v}{ext}"
        if not p.with_suffix(".png").exists() and not p.with_suffix(".mp4").exists() and p not in out:
            out.append(p)
        v += 1
    return out


def is_video(name: str) -> bool:
    return str(name).lower().endswith(".mp4")


def poster(name: str) -> str:
    """ภาพตัวอย่างของวิดีโอ (ชื่อเดียวกัน .png) — ภาพนิ่งคืนชื่อเดิม"""
    return str(name)[:-4] + ".png" if is_video(name) else str(name)


def video_options(s: dict, i: int, scene_dir: Path, n: int = 4, query: str = "") -> list[str]:
    """วิดีโอฟรีให้เลือก (Pixabay/Pexels) ค้นแบบเดียวกับภาพถ่าย"""
    if query:
        lang = "th" if re.search(r"[ก-๙]", query) else "en"
        if lang == "th":
            query = imagegen.translate_th_en(query) or query
            lang = "th" if re.search(r"[ก-๙]", query) else "en"
    else:
        query, lang = scene_query(s)
    got = imagegen.search_videos(query, next_names(scene_dir, i, n, ".mp4"), lang)
    if not got and s.get("image"):
        # คำค้นที่เป็นชื่อเฉพาะ (คน/เหตุการณ์) แทบไม่มีในคลังวิดีโอฟรี → ค้นภาพรวมของฉากแทน (เช่น "old steam train")
        skip = {"a", "an", "the", "of", "in", "on", "with", "and", "close-up", "closeup", "cinematic", "shot", "photo",
                "realistic", "view", "wide", "detailed", "dramatic", "lighting", "showing", "at", "from", "by"}
        words = [w for w in re.findall(r"[A-Za-z-]+", s["image"]) if w.lower() not in skip and len(w) > 2][:4]
        if words:
            got = imagegen.search_videos(" ".join(words), next_names(scene_dir, i, n, ".mp4"), "en")
    return [p.name for p in got]


SAFE_COMPOSITION = (", wide cinematic establishing shot, any people seen from behind, as silhouettes or tiny figures in the distance; "
                    "no close-up faces, no visible hands, no crowds of detailed faces, no text, no logos, no watermark")
# ฉากที่บทไม่มีคน → ไม่พูดถึงคนเลย (เดิมสั่ง "คนหันหลังไกลๆ" ทุกฉาก → ภาพปลาหมึกมีคนโผล่มายืน)
SAFE_NO_PEOPLE = ", wide cinematic establishing shot, no text, no logos, no watermark"
_PEOPLE = re.compile(r"\b(man|men|woman|women|person|persons|people|boy|boys|girl|girls|child|children|kids?|baby|"
                     r"soldiers?|warriors?|kings?|queens?|princes?|princess|crowds?|humans?|figures?|players?|athletes?|"
                     r"footballers?|scientists?|farmers?|workers?|hunters?|villagers?|family|couple|fishermen|fisherman|"
                     r"monks?|pilots?|drivers?|sailors?|explorers?|doctors?|nurses?|students?|teachers?|police|army|troops|"
                     r"he|she|his|her|they|someone|faces?|hands?|silhouettes?)\b", re.I)


def safe_suffix(prompt: str) -> str:
    return SAFE_COMPOSITION if _PEOPLE.search(prompt or "") else SAFE_NO_PEOPLE


def ai_variants(s: dict, i: int, scene_dir: Path, style: str, n: int, progress=None,
                tall: bool = False, safe: bool = False, gemini_first: bool = False,
                wide: bool = False) -> tuple[list[str], bool]:
    """AI วาด n ภาพ (คนละแบบ) คืน (ชื่อไฟล์, วาดด้วย AI ได้ไหม)
    safe=True: สั่งมุมที่ AI ไม่เพี้ยนง่าย (ภาพกว้าง เงาคน ไม่มีใบหน้า/มือใกล้ๆ) · gemini_first: ลอง Gemini ก่อน แล้วค่อยการ์ดจอ"""
    import random
    names, ai = [], True
    base = s.get("image") or GENERIC_IMAGES[0]
    prompt = (base.rstrip(". ") + safe_suffix(base)) if safe else base
    for k, p in enumerate(next_names(scene_dir, i, n)):
        if progress:
            progress(f"วาดภาพที่ {k + 1}/{n}")
        if gemini_first and imagegen.gemini_image(prompt, p, tall=tall):
            names.append(p.name)
            continue
        ai = imagegen.generate(prompt, p, 1792 if wide and not tall else 1024, 1792 if tall else 1024, style,
                               seed=random.randint(1, 2**31 - 1), progress=progress) and ai
        names.append(p.name)
    return names, ai


TH_STOP = set("""และ หรือ แต่ ที่ ซึ่ง ของ ใน บน จาก กับ ให้ ได้ ไป มา เป็น อยู่ คือ มี ว่า จะ ก็ แล้ว ยัง นี้ นั้น
เรา เขา ผม ฉัน คุณ มัน พวก ทุก บาง หลาย มาก น้อย กว่า ที่สุด อย่าง เพราะ ถ้า เมื่อ โดย ตาม เพื่อ จึง ทั้ง
ครับ ค่ะ นะ จ้า เลย ด้วย อีก แค่ เคย ต้อง ควร อาจ สามารถ การ ความ ไม่ ใช่ ไหม อะไร ทำไม อย่างไร ยังไง""".split())


def thai_keywords(text: str, k: int = 3) -> str:
    """ดึงคำนามสำคัญจากบทภาษาไทย (ใช้ค้นภาพเมื่อ AI คิดภาพไม่ได้)"""
    words: list[str] = []
    try:
        from pythainlp.tokenize import word_tokenize
        toks = [t for t in word_tokenize(text, engine="newmm") if t.strip()]
        try:
            from pythainlp.tag import pos_tag
            tagged = pos_tag(toks, corpus="orchid_ud")
            words = [w for w, t in tagged if t in ("NOUN", "PROPN") and len(w) >= 2 and w not in TH_STOP]
        except Exception:
            words = []
        if not words:
            words = [w for w in toks if len(w) >= 3 and w not in TH_STOP and re.search(r"[ก-๙A-Za-z]", w)]
    except Exception:
        words = [w for w in re.split(r"\s+", text) if len(w) >= 3]
    seen: list[str] = []
    for w in sorted(words, key=lambda w: -len(w)):  # คำยาว = มักเป็นคำเฉพาะ (ทะเลทราย, ดาวอังคาร)
        if w not in seen and not any(w in x for x in seen):
            seen.append(w)
    order = [w for w in words if w in seen[:k]]
    return " ".join(dict.fromkeys(order))


def scene_query(s: dict) -> tuple[str, str]:
    """คำค้นภาพของฉาก → (คำค้น, ภาษา) — ถ้า AI คิดภาพไม่ได้ (generic) ใช้คำสำคัญจากบทแทน"""
    if not s.get("generic") and (s.get("search") or (s.get("image") and s["image"] not in GENERIC_IMAGES)):
        return search_terms(s), "en"
    th = thai_keywords(s.get("narration") or "")
    if not th:
        return search_terms(s), "en"
    en = imagegen.translate_th_en(th)
    return (en, "en") if en else (th, "th")


PHOTO_OK = 0.24  # การ์ดจอให้คะแนนภาพถ่าย vs คำค้น (SigLIP2+CLIP) — วัดจาก 300 ภาพ: เก็บภาพที่ตรง 95% · ภาพไม่เกี่ยวหลุดมา 0.6% (เดิม 86% / 0.6%)


def photo_first(s: dict, i: int, scene_dir: Path, n: int = 4, query: str = "") -> list[str]:
    """📷 ภาพถ่ายจริงที่ "ตรงเนื้อหาจริง" เรียงจากตรงสุด · ไม่มีภาพไหนตรงพอ → [] (ให้ไปใช้ฟุตเทจ/รูปบอส/AI วาดแทน)
    การ์ดจอไม่พร้อม → คืนภาพตามที่เว็บเรียงมา"""
    names = photo_options(s, i, scene_dir, n, query=query)
    if not names:
        return []
    try:
        import numpy as np
        import smart as SM
        if not SM.ready():
            return names
        files = [scene_dir / poster(o) for o in names]
        keep = [k for k, f in enumerate(files) if f.exists()]
        if not keep:
            return names
        sc = SM.fit_matrix([{"image": query or search_terms(s)}], [files[k] for k in keep])[0]
        good = [names[keep[k]] for k in np.argsort(-sc) if sc[k] >= PHOTO_OK]
        if not good:
            print(f"ฉาก {i + 1}: ภาพถ่ายที่หาได้ไม่ตรงเนื้อหา (คะแนนสูงสุด {float(sc.max()):.2f}) — ไม่ใช้")
        return good
    except Exception as e:
        print("ตรวจภาพถ่ายกับเนื้อหาไม่ได้:", str(e)[-150:])
        return names


def _no_people(files: list[Path], query: str) -> list[Path]:
    """ภาพจาก Wikipedia ที่เป็นรูปคน (หน้าตาคนชัด) → ไม่ใช้ (กฎช่อง: ไม่ดึงภาพบุคคลสาธารณะใส่ให้อัตโนมัติ) · ใช้สมองการ์ดจอดู"""
    if not files:
        return files
    try:
        import smart as SM
        Q = SM.text_emb(["a portrait photo of a person's face", "a photo of a politician or king or celebrity", query])
        E = SM.image_emb(files)
        sc = E @ Q.T
        keep = []
        for f, r in zip(files, sc):
            if max(float(r[0]), float(r[1])) > float(r[2]) + 0.01:
                print("ข้ามภาพ Wikipedia ที่เป็นรูปคน:", f.name)
                f.unlink(missing_ok=True)
                f.with_suffix(".credit").unlink(missing_ok=True)
            else:
                keep.append(f)
        return keep
    except Exception as e:
        print("ตรวจภาพคนไม่ได้ — ไม่ใช้ภาพ Wikipedia:", str(e)[-100:])
        for f in files:
            f.unlink(missing_ok=True)
        return []


def photo_options(s: dict, i: int, scene_dir: Path, n: int = 4, query: str = "") -> list[str]:
    if query:
        lang = "th" if re.search(r"[ก-๙]", query) else "en"
        if lang == "th":
            query = imagegen.translate_th_en(query) or query
            lang = "th" if re.search(r"[ก-๙]", query) else "en"
    else:
        query, lang = scene_query(s)
    names = next_names(scene_dir, i, n + 5)
    real = bool(s.get("badge") or s.get("real"))  # ฉากเหตุการณ์/บุคคล/สถานที่จริง
    commons = []
    if lang == "en":  # ภาพจริงจาก Wikimedia Commons (ฉากเหตุการณ์จริงเอามาก่อน)
        if (real or s.get("_web")) and _smart_ok():  # 🌐 ชื่อเฉพาะ → ภาพหลักจากหน้า Wikipedia ก่อน (แม่นสุด)
            commons = _no_people(imagegen.wiki_photos(query, names[n + 3:n + 5]), query)
        commons += imagegen.commons_photos(query, names[n:n + (3 if real else 2)])
    try:
        got = imagegen.search_photos(query, names[:n], lang)
    except RuntimeError:
        if not commons:
            raise
        got = []
    if not got and not commons and lang == "en" and s.get("narration"):  # ภาษาอังกฤษไม่เจอ → ลองค้นภาษาไทยตรงๆ
        th = thai_keywords(s["narration"])
        if th:
            got = imagegen.search_photos(th, names[:n], "th")
    return [p.name for p in (commons + got if real else got[:1] + commons + got[1:])]


PICK_PROMPT = """You are a video editor choosing stock photos for a Thai short vertical video.
Story topic: {topic}
For each scene you get its Thai narration and several numbered candidate photos.
Pick the photo that best illustrates THAT scene's narration: the right subject, place and mood.
Prefer clear, relevant, good-looking photos. Avoid photos with big text/watermarks, or that contradict the narration.
Images with visible AI mistakes (deformed hands or faces, extra fingers/limbs, melted or merged objects, garbled
fake text, impossible anatomy) look fake to viewers: rank them last and never give them a score above 4.
order = photo numbers from best to worst. score 0-10 = how well your best pick matches (0 = nothing relevant).
Reply JSON only: {{"scenes": [{{"id": 1, "order": [2, 1, 3], "score": 7}}]}} with one item per scene."""


FIX_PROMPT = """An image was made for one scene of a Thai short video, but it does not show what the narration is about.
Narration (Thai): {narration}
Story topic: {topic}
Old image prompt: {old}
Write a NEW English image prompt (15-35 words) that makes the exact subject of the narration unmistakable:
name the specific object/creature/action as the main subject first, use a close-up or macro shot if it is small,
describe its shape, colour and where it is. Photo-realistic, no text. Also give 2-4 English stock-photo search words.
Reply JSON only: {{"image": "...", "search": "..."}}"""

REF_PROMPT = """The user uploaded a REFERENCE image showing roughly what they want for one scene of a Thai short video.
Scene narration (Thai): {narration}
Story topic: {topic}
Look at the reference and reply JSON only:
{{"desc": "one English sentence: what the reference shows (subject, framing, mood, style)",
 "image": "English image prompt, 15-35 words: the narration's subject shown the way the reference looks (framing, lighting, style). No text, no logos.",
 "search": "2-4 English words to find similar stock photos/videos"}}"""

FIT_OK = 6  # คะแนนความตรงขั้นต่ำ (0-10) ที่ยอมรับภาพ


import threading as _threading
import time as _time

_BUD = _threading.local()


def set_budget(seconds: float | None) -> None:
    """⏱ งบเวลาของงาน "ทำให้ภาพดีขึ้น" (ตรวจภาพ/วาดใหม่/หาภาพแทนภาพซ้ำ/ทำภาพคล้ายรูปตัวอย่าง)
    เกินงบ → ข้ามงานเสริม ใช้ภาพที่มีอยู่ (ทุกฉากยังได้ภาพครบ) — กันคลิปสั้นใช้เวลาเป็นชั่วโมง"""
    _BUD.until = _time.time() + seconds if seconds else None


def over_budget() -> bool:
    u = getattr(_BUD, "until", None)
    return bool(u and _time.time() > u)


def verify_images(plan: dict, scene_dir: Path, layout: str, style: str, progress,
                  only: list[int] | None = None, force: bool = False) -> int:
    """🧠 ตรวจภาพทุกฉากด้วย Gemini ว่าตรงบทไหม — ไม่ตรง (< 6/10) → หาภาพถ่ายจริง + เขียนคำสั่งวาดใหม่ให้ชัดขึ้น
    (Gemini วาด ถ้าคีย์ทำได้ ไม่งั้นวาดในเครื่อง) แล้วให้ AI เลือกภาพที่ตรงที่สุด  คืนจำนวนฉากที่เปลี่ยนภาพ"""
    if not vision_ready():
        return 0
    topic = plan.get("title") or ""
    scenes = plan["scenes"]
    changed = 0
    for i, s in enumerate(scenes):
        img = s.get("img") or ""
        if only is not None and i not in only:
            continue
        if not img or is_video(img) or img.startswith("anim_") or (s.get("img_locked") and not force):
            continue
        if over_budget() and not force:
            print("⏱ เกินงบเวลา ข้ามการตรวจภาพที่เหลือ")
            break
        progress(i / len(scenes) * 100, f"🧠 ตรวจว่าภาพตรงบท ฉากที่ {i + 1}/{len(scenes)}")
        tmp = {"narration": s.get("narration", ""), "options": [img]}
        score = _rank_one(tmp, scene_dir, topic)
        if score is None:
            break  # AI ดูภาพไม่ได้ (โควตา/เน็ต) → หยุดตรวจ ใช้ภาพเดิม (แต่ยังต้องกันภาพซ้ำด้านล่าง)
        s["fit"], s["fit_img"] = score, img
        if score >= FIT_OK and not force:
            continue
        cands = [img] + [o for o in s.get("options") or [] if o != img]
        progress(i / len(scenes) * 100, f"🧠 ภาพฉากที่ {i + 1} ไม่ตรงบท ({score:g}/10) — กำลังหาภาพใหม่")
        try:  # 1) ภาพถ่ายจริง (มักตรงกว่าสำหรับของเฉพาะเจาะจง)
            cands += [o for o in photo_options(s, i, scene_dir, 4) if o not in cands]
        except Exception as e:
            print("หาภาพถ่ายไม่ได้:", e)
        try:  # 2) เขียนคำสั่งวาดใหม่ให้ชัดขึ้น แล้ววาดใหม่
            if plan.get("no_draw"):  # 🌐 โหมดภาพจริงจากเน็ต: ไม่วาด
                raise RuntimeError("โหมดภาพจริงจากเน็ต — ไม่วาด")
            with P.picture_words():
                fix = P._parse_json(P._ask_gemini(FIX_PROMPT.format(narration=s.get("narration", ""), topic=topic,
                                                                    old=s.get("image", ""))))
            if _by_local() and s.get("image") and s.get("search"):
                # รุ่นเล็กในคอมเคยเขียนทับคำค้นดีๆ ("นกกีวี" → "ผลกีวี นิวซีแลนด์") → ใช้คำสั่งเดิม แค่วาดใหม่
                fix = {"image": s["image"], "search": s["search"]}
            if fix.get("image"):
                s["image"] = str(fix["image"])[:300]
                if fix.get("search"):
                    import seek as SK
                    s["search"] = SK.tidy(str(fix["search"]).split(",")[0], f'{topic} {s.get("narration", "")}') or s.get("search", "")
                out = next_names(scene_dir, i, 1)[0]
                if imagegen.gemini_image(s["image"], out, tall=layout != "original"):
                    cands.insert(1, out.name)
                else:
                    names, ai = ai_variants(s, i, scene_dir, style, 1, tall=layout != "original")
                    if ai:
                        cands.insert(1, names[0])
        except Exception as e:
            print("วาดภาพใหม่ไม่ได้:", e)
        tmp = {"narration": s.get("narration", ""), "options": cands[:6]}
        best_score = _rank_one(tmp, scene_dir, topic)
        if best_score is not None and tmp["options"][0] != img:
            s["img"] = tmp["options"][0]
            s["fit"], s["fit_img"] = best_score, s["img"]
            changed += 1
        s["options"] = list(dict.fromkeys(tmp["options"] + cands))
    dedupe_images(plan, scene_dir)
    return changed


def from_reference(s: dict, i: int, scene_dir: Path, ref: Path, layout: str, style: str, topic: str = "",
                   want_video: bool = True, progress=None) -> list[str]:
    """🎯 รูปตัวอย่าง → หาภาพ/วิดีโอ "ประมาณนี้" ให้ฉาก: AI ดูรูปตัวอย่าง → คำสั่งวาด + คำค้น
    → Gemini วาดตามรูปตัวอย่าง + AI ในเครื่องวาด + ภาพถ่าย + วิดีโอฟรี → AI เลือกตัวที่ใกล้ที่สุด
    คืนรายชื่อไฟล์เรียงจากดีสุด (รูปตัวอย่างเองอยู่ท้ายสุด เผื่อจะใช้ตรงๆ)"""
    tall = layout != "original"
    say = progress or (lambda m: None)
    if over_budget():  # เกินงบเวลา → ใช้รูปของบอสตรงๆ
        return []
    part = _thumb_part(ref)
    data = P._parse_json(P._ask_gemini(REF_PROMPT.format(narration=s.get("narration", ""), topic=topic),
                                       [part] if part else None))
    desc = str(data.get("desc") or "")[:200]
    if data.get("image"):
        s["image"] = str(data["image"])[:300]
    if data.get("search"):
        s["search"] = str(data["search"])[:60]
    cands: list[str] = []
    say("Gemini กำลังทำภาพตามรูปตัวอย่าง")
    try:
        out = next_names(scene_dir, i, 1)[0]
        if imagegen.gemini_image(s["image"], out, tall=tall, ref=ref):
            cands.append(out.name)
    except Exception as e:
        print("Gemini ทำภาพตามรูปตัวอย่างไม่ได้:", e)
    if imagegen.available() and not cands:  # Gemini วาดได้แล้ว → ไม่ต้องวาดซ้ำในเครื่อง
        say("AI ในเครื่องกำลังวาด")
        try:
            names, ai = ai_variants(s, i, scene_dir, style, 1, tall=tall)
            if ai:
                cands += names
        except Exception as e:
            print("วาดในเครื่องไม่ได้:", e)
    say("ค้นภาพถ่ายที่คล้ายกัน")
    try:
        cands += [o for o in photo_options(s, i, scene_dir, 3) if o not in cands]
    except Exception as e:
        print("ค้นภาพถ่ายไม่ได้:", e)
    if want_video and imagegen.videos_available() and not over_budget():
        say("ค้นวิดีโอที่คล้ายกัน")
        try:
            cands += [o for o in video_options(s, i, scene_dir, 3, s.get("search", "")) if o not in cands]
        except Exception as e:
            print("ค้นวิดีโอไม่ได้:", e)
    if len(cands) > 1:
        say("AI กำลังเลือกตัวที่ใกล้รูปตัวอย่างที่สุด")
        tmp = {"narration": f"{s.get('narration', '')}\n(The user wants it to look like: {desc})", "options": cands[:6]}
        fit = _rank_one(tmp, scene_dir, topic)
        cands = list(dict.fromkeys(tmp["options"] + cands))
        if fit is not None:
            s["fit"] = fit
    return cands


def match_refs(scenes: list[dict], refs: list[Path], topic: str = "", say=lambda m: None) -> dict[int, int]:
    """จับคู่รูปของบอสกับฉาก → {ฉาก: ลำดับรูป} · รูปที่ไม่เข้ากับฉากไหน = ไม่ใส่ · ฉากที่ไม่แน่ใจจดเหตุผลไว้ใน s["unsure"]
    (Gemini → ตาสำรองในคอม → การ์ดจอ · รายละเอียดใน matcher.py)"""
    import matcher as MT
    if not refs or not scenes:
        return {}
    r = MT.pair(scenes, refs, topic, say)
    for i, s in enumerate(scenes):
        s.pop("unsure", None)
        s["ref_rank"] = r["rank"][i]
        if r["pick"][i] is not None:
            s["fit10"] = r["score"][i]
            if i in r["unsure"]:
                s["unsure"] = r["unsure"][i]
    return {i: k for i, k in enumerate(r["pick"]) if k is not None}


def apply_refs(plan: dict, refs: list[Path], scene_dir: Path, layout: str, style: str, use: str,
               progress, want_video: bool = True) -> int:
    """🎯 รูปตัวอย่างที่ส่งมาพร้อมบท: จับคู่กับฉาก แล้ว
    use="direct" → ใช้รูปนั้นเป็นภาพฉากเลย / "similar" → ทำ/หาภาพใหม่ให้คล้ายรูป (รูปเดิมอยู่ในตัวเลือก)
    ฉากที่ได้รูปจะล็อกไว้ (AI ตรวจภาพ/แทรกวิดีโอไม่เปลี่ยนทับ) คืนจำนวนฉากที่ใช้รูปตัวอย่าง"""
    from PIL import Image
    scenes = plan["scenes"]
    scene_dir.mkdir(parents=True, exist_ok=True)
    progress(0, "🎯 AI กำลังจับคู่รูปตัวอย่างกับฉาก")
    pairs = match_refs(scenes, refs, plan.get("title") or "", lambda m: progress(20, m))
    pairs = {i: k for i, k in pairs.items() if not scenes[i].get("footage")}  # ฉากที่ได้คลิปจากลิงก์แล้ว ไม่แทนที่
    topic = plan.get("title") or ""
    mine: dict[int, str] = {}  # สำเนารูปของบอสในงานนี้ → เป็นตัวเลือกให้แตะเปลี่ยนได้

    def own_copy(k: int) -> str:
        if k not in mine:
            mine[k] = ""
            try:
                if is_video(refs[k].name):
                    f = scene_dir / f"mine_{k + 1:02}.mp4"
                    shutil.copy(refs[k], f)
                    if refs[k].with_suffix(".png").exists():
                        shutil.copy(refs[k].with_suffix(".png"), f.with_suffix(".png"))
                else:
                    f = scene_dir / f"mine_{k + 1:02}.png"
                    Image.open(refs[k]).convert("RGB").save(f)
                mine[k] = f.name
            except Exception as e:
                print("ทำสำเนารูปของบอสไม่ได้:", str(e)[:100])
        return mine[k]
    for i, s in enumerate(scenes):  # ฉากที่ไม่แน่ใจ/ไม่มีภาพ → เตรียมรูปของบอส 4 อันดับที่น่าจะตรงไว้ให้เลือก
        if s.get("unsure") or i not in pairs:
            s["mine_opts"] = [n for n in (own_copy(k) for k in (s.get("ref_rank") or [])[:4] if k != pairs.get(i)) if n]
        s.pop("ref_rank", None)
    for m, (i, k) in enumerate(sorted(pairs.items())):
        s = scenes[i]
        copy = next_names(scene_dir, i, 1)[0]
        if is_video(refs[k].name):  # คลิปของบอส → ใส่ในฉากตรงๆ (ไม่ทำใหม่)
            dst = copy.with_suffix(".mp4")
            try:
                shutil.copy(refs[k], dst)
                if refs[k].with_suffix(".png").exists():
                    shutil.copy(refs[k].with_suffix(".png"), dst.with_suffix(".png"))
            except Exception as e:
                print("ใช้คลิปประกอบไม่ได้:", e)
                continue
            old = [o for o in s.get("options") or ([s["img"]] if s.get("img") else [])]
            s["img"] = dst.name
            s["options"] = list(dict.fromkeys([dst.name] + (s.pop("mine_opts", None) or []) + old))
            s.update(img_locked=True, ref=k + 1, ref_direct=True, own_video=True)
            continue
        try:
            Image.open(refs[k]).convert("RGB").save(copy)
        except Exception as e:
            print("เปิดรูปตัวอย่างไม่ได้:", e)
            continue
        old = [o for o in s.get("options") or ([s["img"]] if s.get("img") else [])]
        names = [copy.name]
        if use != "direct" and vision_ready():
            progress(m / max(1, len(pairs)) * 100, f"🎯 ทำภาพฉากที่ {i + 1} ให้คล้ายรูปตัวอย่าง {k + 1} ({m + 1}/{len(pairs)})")
            try:
                got = from_reference(s, i, scene_dir, copy, layout, style, topic, want_video)
                names = [n for n in got if n != copy.name] + [copy.name]
            except Exception as e:
                print("ทำภาพตามรูปตัวอย่างไม่ได้:", e)
        s["img"] = names[0]
        s["options"] = list(dict.fromkeys(names + (s.pop("mine_opts", None) or []) + old))
        s["img_locked"] = True
        s["ref"] = k + 1
        s["ref_direct"] = names[0] == copy.name
    if use == "direct":  # ⚡ รูปของบอสที่ไม่ได้จับคู่ → เก็บไว้เป็นช็อตเสริมของฉากที่เข้ากัน
        spare = []
        for k, r in enumerate(refs):
            if k in pairs.values() or is_video(r.name) or len(spare) >= 8:
                continue
            try:
                f = scene_dir / f"spare_{k + 1:02}.png"
                Image.open(r).convert("RGB").save(f)
                spare.append(f.name)
            except Exception:
                pass
        plan["spare"] = spare
    return len(pairs)


def vision_ready() -> bool:
    import os
    return bool((os.environ.get("GEMINI_API_KEY") or "").strip())


def _thumb_part(path: Path) -> dict | None:
    import base64
    import io
    from PIL import Image
    try:
        if is_video(path.name):  # คลิป → ใช้ภาพตัวอย่างของคลิป
            path = path.with_suffix(".png")
        im = Image.open(path).convert("RGB")
        im.thumbnail((384, 384))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=70)
        return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}
    except Exception:
        return None


def _smart_ok() -> bool:
    try:
        import smart as SM
        return SM.ready()
    except Exception:
        return False


def clip_rank_photos(scenes: list[dict], scene_dir: Path, progress=None, emb=None) -> int:
    """🧠 การ์ดจอเรียงภาพตัวเลือกทุกฉาก (ตรงคำค้นภาษาอังกฤษของฉาก · ภาพมีตัวหนังสือ/โลโก้/ลายน้ำโดนหักคะแนน)
    ทำก่อน Gemini (ไม่เสียโควตา) — Gemini ใช้ไม่ได้ก็ยังได้ภาพที่ตรงกว่าภาพแรกจากเว็บ"""
    import numpy as np
    import smart as SM
    if not emb and not SM.ready():
        return 0
    te, ie = emb or (SM.text_emb, SM.image_emb)
    fit = None if emb else SM.fit_matrix
    todo = [s for s in scenes if len([o for o in s.get("options") or [] if (scene_dir / poster(o)).exists()]) > 1]
    if not todo:
        return 0
    if progress:
        progress(f"🧠 การ์ดจอเลือกภาพที่ตรงบท ({len(todo)} ฉาก)")
    opts = [[o for o in s["options"] if (scene_dir / poster(o)).exists()] for s in todo]
    flat = [scene_dir / poster(o) for os_ in opts for o in os_]
    E = ie(flat)
    Q = te([search_terms(s) for s in todo])
    bad = te(["an image with lots of text, a watermark or a logo", "a screenshot of a web page"])
    good = te(["a high quality photograph"])
    textish = (E @ bad.T).max(1) - (E @ good.T).max(1)
    pos, done = 0, 0
    M = fit(todo, flat) if fit else None  # 👁 อ่านทั้งบทไทยและคำบรรยายภาพ
    for r_, (s, q, os_) in enumerate(zip(todo, Q, opts)):
        sc = (M[r_, pos:pos + len(os_)] if M is not None else E[pos:pos + len(os_)] @ q) - 0.5 * np.clip(textish[pos:pos + len(os_)], 0, None)
        pos += len(os_)
        order = [os_[k] for k in np.argsort(-sc)]
        s["options"] = order + [o for o in s["options"] if o not in order]
        if not s.get("img_locked"):
            s["img"] = order[0]
        s["weak_photo"] = float(sc.max()) < MATCH_WEAK
        done += 1
    return done


def rank_photos(scenes: list[dict], scene_dir: Path, topic: str = "", progress=None,
                per_call: int = 3) -> int:
    """ให้ Gemini ดูภาพตัวเลือกของแต่ละฉาก แล้วเรียงภาพที่ตรงบทที่สุดขึ้นก่อน (ส่งทีละ 3 ฉากต่อครั้ง ประหยัดโควตา)
    scenes: [{"narration", "options"}] — แก้ options/img ในตัว คืนจำนวนฉากที่เลือกให้สำเร็จ"""
    if not vision_ready():
        return 0
    todo = [s for s in scenes if len([o for o in s.get("options") or [] if (scene_dir / o).exists()]) > 1]
    topic = topic or " ".join(s.get("narration", "") for s in scenes)[:300]
    done = 0
    for g in range(0, len(todo), per_call):
        group = todo[g:g + per_call]
        if progress:
            progress(f"AI กำลังเลือกภาพที่ตรงบท ({g + 1}-{g + len(group)}/{len(todo)})")
        parts, cands = [], []
        for k, s in enumerate(group, 1):
            opts = [o for o in s["options"] if (scene_dir / o).exists()][:6]
            cands.append(opts)
            parts.append({"text": f"Scene {k} narration (Thai): {s.get('narration', '')}"})
            for m, o in enumerate(opts, 1):
                img = _thumb_part(scene_dir / poster(o))  # วิดีโอ → ดูจากภาพตัวอย่าง
                if img:
                    parts += [{"text": f"Scene {k} - photo {m}:"}, img]
        try:
            data = P._parse_json(P._ask_gemini(PICK_PROMPT.format(topic=topic), parts, lite_first=True))
        except Exception as e:
            print("Gemini เลือกภาพไม่ได้ → ใช้ตาสำรองในคอม:", str(e)[:120])
            try:  # โควตาเต็ม/ล่ม → ไม่ลองกลุ่มถัดไป ให้ตาสำรองดูฉากที่เหลือ (เพดาน 45 วิ)
                import matcher as MT
                done += MT.check_photos(todo[g:], scene_dir, topic, 45, progress or (lambda m: None))
            except Exception as e2:
                print("ตาสำรองใช้ไม่ได้ (ใช้ภาพที่การ์ดจอเรียงไว้):", str(e2)[:120])
            break
        for r in data.get("scenes") or []:
            try:
                k = int(r.get("id")) - 1
                order = [int(x) - 1 for x in r.get("order") or []]
                score = float(r.get("score") or 0)
            except (TypeError, ValueError):
                continue
            if not 0 <= k < len(group):
                continue
            s, opts = group[k], cands[k]
            best = [opts[x] for x in dict.fromkeys(order) if 0 <= x < len(opts)]
            new = best + [o for o in opts if o not in best]
            s["options"] = new + [o for o in s["options"] if o not in new]
            s["img"] = new[0]
            s["weak_photo"], s["fit10"] = score < 4, score
            if score < 5:
                s["unsure"] = "ภาพเกี่ยวกับเรื่องนี้แค่หลวมๆ" if score >= 3 else "ภาพน่าจะไม่ตรงกับประโยคนี้"
            else:
                s.pop("unsure", None)
            done += 1
    return done


def _rank_one(tmp: dict, scene_dir: Path, topic: str) -> float | None:
    """เรียงตัวเลือกของฉากเดียว คืนคะแนนความตรงของตัวที่ดีที่สุด (None = AI ดูไม่ได้)"""
    opts = [o for o in tmp["options"] if (scene_dir / poster(o)).exists()][:6]
    parts = [{"text": f"Scene 1 narration (Thai): {tmp.get('narration', '')}"}]
    for m, o in enumerate(opts, 1):
        img = _thumb_part(scene_dir / poster(o))
        if img:
            parts += [{"text": f"Scene 1 - photo {m}:"}, img]
    try:
        data = P._parse_json(P._ask_gemini(PICK_PROMPT.format(topic=topic or tmp.get("narration", "")), parts, lite_first=True))
        r = (data.get("scenes") or [{}])[0]
        order = [int(x) - 1 for x in r.get("order") or []]
        best = [opts[x] for x in dict.fromkeys(order) if 0 <= x < len(opts)]
        tmp["options"] = best + [o for o in tmp["options"] if o not in best]
        return float(r.get("score") or 0)
    except Exception as e:
        print("AI ดูวิดีโอไม่ได้:", e)
        return None


def video_scenes(scenes: list[dict]) -> list[int]:
    """เลือกฉากที่จะแทรกวิดีโอ: ราว 1 ใน 3 กระจายทั้งเรื่อง (ฉากแรกด้วย = เปิดคลิปให้มีชีวิต)"""
    n = len(scenes)
    if n == 0:
        return []
    want = max(1, min(round(n / 3), 15))  # คลิปยาวไม่เกิน 15 ฉาก (โหลด+แปลงวิดีโอกินเวลามาก)
    step = n / want
    return sorted({min(n - 1, int(k * step)) for k in range(want)})


def add_videos(plan: dict, scene_dir: Path, progress, idxs: list[int] | None = None) -> int:
    """แทรกวิดีโอฟรีในบางฉาก (ภาพเดิมยังอยู่ในตัวเลือก) คืนจำนวนฉากที่ได้วิดีโอ"""
    scenes = plan["scenes"]
    idxs = video_scenes(scenes) if idxs is None else idxs
    done: list[dict] = []
    for k, i in enumerate(idxs):
        s = scenes[i]
        progress(k / max(1, len(idxs)) * 100, f"หาวิดีโอฟรีฉากที่ {i + 1} ({k + 1}/{len(idxs)})")
        try:
            vids = video_options(s, i, scene_dir, 4 if vision_ready() else 3)
        except Exception as e:
            plan["note"] = ((plan.get("note") or "") + f" · หาวิดีโอไม่ได้ ({P.error_text(e)})").strip(" ·")
            break  # คีย์ผิด/โควตา → ไม่ต้องลองฉากอื่น
        if not vids:
            continue
        cur = s.get("img") if s.get("img") and (scene_dir / s["img"]).exists() else ""
        if vision_ready():
            # ให้ AI ดูวิดีโอเทียบกับภาพเดิมของฉาก: ใส่วิดีโอเฉพาะเมื่อตรงบทกว่าภาพเดิม และตรงจริง (คะแนน ≥ 6/10)
            tmp = {"narration": s.get("narration", ""), "options": vids + ([cur] if cur else [])}
            score = _rank_one(tmp, scene_dir, plan.get("title") or "")
            best = tmp["options"][0]
            others = [o for o in s.get("options") or [] if o not in tmp["options"]]
            s["options"] = tmp["options"] + others
            if score is None or not is_video(best) or score < 6:
                s["img"] = cur or best  # วิดีโอไม่ตรงพอ → คงภาพเดิม (วิดีโอยังอยู่ในตัวเลือก กดเลือกเองได้)
                continue
            s["img"] = best
        else:  # ไม่มีคีย์ Gemini ดูภาพไม่ได้ → แทรกเฉพาะฉากที่ไม่ใช่ฉากเปิด (กันภาพแรกไม่ตรงเรื่อง)
            s["options"] = vids + [o for o in s.get("options") or [] if o not in vids]
            if i == 0 and cur:
                continue
            s["img"] = vids[0]
        done.append(s)
    return len(done)


def _gem_img_ok() -> bool:
    """Gemini วาดภาพได้ไหม (มีคีย์ + รุ่นทำภาพ + โควตาวันนี้ยังไม่หมด)"""
    try:
        import os, time as _t
        if not (os.environ.get("GEMINI_API_KEY") or "").strip():
            return False
        if imagegen._img_quota_day[0] == _t.strftime("%Y-%m-%d", _t.gmtime(_t.time() - 8 * 3600)):
            return False
        return bool(P.gemini_models("image"))
    except Exception:
        return False


def _web_queries(s: dict, plan: dict) -> list[str]:
    """คำค้นภาพจริงของฉาก: คำค้นที่ AI เขียน → คำบรรยายภาพแบบสั้น → 2 คำแรก → ชื่อเรื่อง (ภาษาอังกฤษ) · ไม่ซ้ำ สูงสุด 4"""
    qs = [str(s.get("search") or "").strip()]
    img = re.sub(r"[^\w\s-]", " ", str(s.get("image") or "")).split()
    qs.append(" ".join(img[:6]))
    if qs[0]:
        qs.append(" ".join(qs[0].split()[:2]))
    t = str(plan.get("title_en") or "").strip()
    if not t and plan.get("title"):
        t = imagegen.translate_th_en(str(plan.get("title"))[:80])
        plan["title_en"] = t
    qs.append(" ".join(str(t).split()[:4]))
    out = []
    for q in qs:
        q = re.sub(r"\s+", " ", q).strip()
        if q and not re.search(r"[ก-๙]", q) and q.lower() not in [o.lower() for o in out]:
            out.append(q)
    return out[:4] or ["nature"]


def draw_images(plan: dict, scene_dir: Path, layout: str, style: str, progress,
                only_missing: bool = True, source: str = "ai", quick: bool = False) -> int:
    """หาภาพทุกฉาก (AI วาด หรือภาพถ่ายจริง) คืนจำนวนฉากที่ได้ภาพจริง (ไม่ใช่ภาพไล่สี)
    quick = ⚡ ทำเร็ว: หาภาพรอบเดียว ไม่ให้ AI จัดอันดับ · ภาพถ่าย/ภาพจริงหาไม่เจอ → พื้นเรียบ + ป้าย "ใส่ภาพเอง" (need_own)"""
    scene_dir.mkdir(parents=True, exist_ok=True)
    n, ok = len(plan["scenes"]), 0
    photo_err = None
    if source == "mixed" and not imagegen.available() and not _gem_img_ok():
        source = "photo"
        plan["note"] = "เครื่องนี้วาดภาพ AI ไม่ได้ (ไม่มีการ์ดจอ/โควตา Gemini) โหมดผสมจึงใช้ภาพถ่ายจริงทั้งหมด"
    if source == "ai" and not imagegen.available():  # ไม่มีการ์ดจอ → ใช้ภาพถ่ายจริงแทน
        source = "photo"
        plan["note"] = f"เครื่องนี้ไม่มีการ์ดจอ จึงใช้ภาพถ่ายจริงจาก {imagegen.photo_source()} แทนการวาดด้วย AI"
    web = source == "web"  # 🌐 ภาพจริงจากเน็ตอย่างเดียว ไม่วาด (บอส: ภาพวาดไม่สมจริง)
    if web:
        plan["no_draw"] = True
    photo_scenes: list[dict] = []
    for i, s in enumerate(plan["scenes"]):
        if only_missing and s.get("img") and (scene_dir / s["img"]).exists():
            continue
        if web:
            s["_web"] = True
            progress(i / n * 100, f"หาภาพจริงจากเน็ต ฉากที่ {i + 1}/{n}")
            names = []
            for q in _web_queries(s, plan):  # เจาะจง → กว้างขึ้นเรื่อยๆ (เพดาน 4 คำค้น)
                try:
                    # 🧠 ทุกคำค้นต้องผ่านการ์ดจอว่าภาพตรงคำค้น (เคยได้แก้ว "shot" ตอนค้น "Ben White cross")
                    names = photo_first(s, i, scene_dir, 3 if quick else 5, query=q)
                except Exception as e:
                    print(f"ฉาก {i + 1}: ค้น “{q}” ไม่ได้:", str(e)[-100:])
                if names:
                    break
            if not names and not quick:  # ภาพไม่เจอ → คลิปวิดีโอฟรี
                try:
                    vs = imagegen.search_videos(_web_queries(s, plan)[0], [scene_dir / f"vid_{i:03}_web.mp4"])
                    names = [v.name for v in vs]
                except Exception as e:
                    print(f"ฉาก {i + 1}: หาคลิปฟรีไม่ได้:", str(e)[-100:])
            if names:
                s["options"], s["img"] = names, names[0]
                s["auto_photo"] = True
                s.pop("need_own", None)
                photo_scenes.append(s)
                ok += 1
            else:
                s["need_own"] = True  # เติมด้วยภาพฉากข้างๆ ท้ายฟังก์ชัน + แจ้งให้บอสใส่รูปเอง
            continue
        # AI คิดภาพไม่ได้ (ภาพทั่วไปไม่เกี่ยวกับเรื่อง) → ใช้ภาพถ่ายฟรีจากคำสำคัญในบทแทนการวาด
        # ฉากเหตุการณ์/บุคคล/สถานที่จริง → ภาพจริง (Wikimedia Commons ก่อน) ดีกว่าให้ AI วาดหน้าคนจริง
        # 📷 โหมดผสม: ลองภาพถ่ายจริงที่ตรงเนื้อหาก่อนทุกฉาก (บอส: ภาพ AI ไม่สมจริง ใช้ให้น้อยที่สุด) — ไม่ตรงพอค่อยให้ AI วาด
        want_photo = (source in ("photo", "mixed") or s.get("real") or s.get("generic"))
        if want_photo and not photo_err:
            progress(i / n * 100, f"หาภาพ{'จริง' if s.get('real') else 'ถ่าย'}ฉากที่ {i + 1}/{n}")
            try:
                k_ = 3 if quick else 6 if vision_ready() else 4
                names = (photo_first(s, i, scene_dir, k_) if source == "mixed" and not s.get("real")
                         else photo_options(s, i, scene_dir, k_))
                if names:
                    s["options"], s["img"] = names, names[0]
                    photo_scenes.append(s)
                    s["auto_photo"] = True  # 📋 นับในรายงานว่าเป็นภาพถ่ายจริง (เดิมนับเฉพาะฉาก generic)
                    s.pop("generic", None)
                    s.pop("need_own", None)
                    ok += 1
                    continue
                if quick and (source == "photo" or s.get("real")):  # ไม่เจอ → เว้นไว้ให้บอสใส่เองใน CapCut
                    f = next_names(scene_dir, i, 1)[0]
                    W_, H_ = (1920, 1080) if layout == "original" else (1080, 1920)
                    imagegen.placeholder(f, W_, H_, i)
                    s["options"], s["img"], s["need_own"] = [f.name], f.name, True
                    continue
            except Exception as e:  # คีย์ผิด/เน็ตมีปัญหา → ใช้ AI วาดแทนทั้งหมด
                photo_err = P.error_text(e)
                plan["note"] = f"หาภาพถ่ายไม่ได้ ({photo_err}) จึงให้ AI วาดแทน"
        progress(i / n * 100, f"วาดภาพฉากที่ {i + 1}/{n}")
        mixed, painted = source == "mixed", True
        names, ai = ai_variants(s, i, scene_dir, style, 1, lambda m: progress(i / n * 100, f"ฉากที่ {i + 1}/{n}: {m}"),
                                tall=layout != "original", safe=mixed, gemini_first=mixed)
        if not ai and not photo_err:  # วาดไม่ได้ (ได้แค่ภาพไล่สี) → ลองภาพถ่ายฟรีแทน
            try:
                got = photo_options(s, i, scene_dir, 6 if vision_ready() or _smart_ok() else 4)
                if got:
                    names, ai, painted = got, True, False
                    photo_scenes.append(s)
            except Exception as e:
                photo_err = P.error_text(e)
        s["options"], s["img"] = names, names[0]
        if mixed and ai and painted:
            s["ai_painted"] = True
        ok += 1 if ai else 0
    if source == "mixed" and not quick:
        try:
            nr = redo_weak_painted(plan, scene_dir, layout, style, lambda m: progress(98, m))
            if nr:
                plan["note"] = ((plan.get("note") or "") + f" · 🎨 วาดใหม่ {nr} ฉากที่ภาพไม่ตรงบท").strip(" ·")
        except Exception as e:
            print("ตรวจภาพที่ AI วาดไม่ได้:", str(e)[-200:])
    if photo_scenes and not quick:
        try:  # 🧠 การ์ดจอเรียงก่อน (ฟรี เร็ว) → Gemini ตรวจซ้ำถ้ามีคีย์
            clip_rank_photos(photo_scenes, scene_dir, lambda m: progress(99, m))
        except Exception as e:
            print("การ์ดจอเลือกภาพไม่ได้:", str(e)[-200:])
    if photo_scenes and vision_ready() and not quick and not over_budget():
        rank_photos(photo_scenes, scene_dir, plan.get("title") or "", lambda m: progress(99, m))
    if web:  # ฉากที่หาภาพไม่เจอ → ยืมภาพตัวเลือกที่ยังไม่ได้ใช้จากฉากข้างๆ (ไม่วาด) แล้วบอกบอสให้ใส่รูปเอง
        used = {x.get("img") for x in plan["scenes"]}
        for k, x in enumerate(plan["scenes"]):
            if x.get("img") and (scene_dir / x["img"]).exists():
                continue
            pool = [o for d in (1, -1, 2, -2, 3, -3) if 0 <= k + d < n for o in (plan["scenes"][k + d].get("options") or [])]
            pick = next((o for o in pool if o not in used and (scene_dir / o).exists()), None) or \
                next((plan["scenes"][k + d]["img"] for d in (1, -1, 2, -2) if 0 <= k + d < n and plan["scenes"][k + d].get("img")), None)
            if pick:
                x["img"], x["options"], x["need_own"] = pick, [pick], True
                used.add(pick)
            else:  # ทั้งคลิปหาภาพไม่ได้เลย (เน็ตล่ม) → ยอมวาด ดีกว่าจอว่าง
                names, ai = ai_variants(x, k, scene_dir, style, 1, tall=layout != "original")
                x["options"], x["img"] = names, names[0]
    dedupe_images(plan, scene_dir)
    try:
        nd = diversify_images(plan, scene_dir, lambda m: progress(99, m))
        if nd:
            plan["note"] = ((plan.get("note") or "") + f" · 🔎 หาภาพใหม่ให้ {nd} ฉากที่ภาพซ้ำกัน (ค้นตามเนื้อหาฉาก)").strip(" ·")
    except Exception as e:
        print("หาภาพแทนภาพซ้ำไม่ได้:", str(e)[-200:])
    auto = sum(1 for s in plan["scenes"] if s.get("auto_photo"))
    if auto:
        plan["note"] = ((plan.get("note") or "") + f" · 📷 ใช้ภาพถ่ายจริงจากคลังภาพฟรี {auto} ฉาก — "
                        "ภาพไหนไม่ตรง กด 📷 ภาพถ่ายจริง เพื่อดูภาพอื่น หรือพิมพ์คำค้นเอง").strip(" ·")
    own = [str(k + 1) for k, s in enumerate(plan["scenes"]) if s.get("need_own")]
    if own:
        plan["note"] = ((plan.get("note") or "") + f" · {'🌐' if web else '⚡'} หาภาพไม่เจอ {len(own)} ฉาก (ฉาก {', '.join(own[:30])}"
                        f"{'…' if len(own) > 30 else ''}) — " + ("ใช้ภาพฉากข้างๆ ไปก่อน · กด 🔎 หารูปเน็ต ในหน้าตัดต่อ" if web else "เว้นไว้ให้ใส่เองใน CapCut หรือกด 📁 รูป/คลิปของฉัน")).strip(" ·")
        if web:
            plan["match_weak"] = sorted(set((plan.get("match_weak") or []) + [int(o) for o in own]))
    weak = [str(k + 1) for k, s in enumerate(plan["scenes"]) if s.get("weak_photo")]
    if weak:
        plan["note"] = ((plan.get("note") or "") + f" · AI ดูแล้วว่าฉาก {', '.join(weak)} ยังไม่มีภาพที่ตรงบทนัก "
                        "ลองพิมพ์คำค้นเอง หรือใช้ 📁 รูปของฉัน").strip(" ·")
    return ok


def redo_weak_painted(plan: dict, scene_dir: Path, layout: str, style: str, progress=None,
                      tries: int = 2, max_redo: int = 20) -> int:
    """🎨 ภาพที่ AI วาดแล้วไม่ตรงบท (การ์ดจอเทียบภาพกับคำบรรยายของฉาก) → วาดใหม่ (ปรับเป็นภาพกว้างปลอดภัย) เก็บภาพที่ตรงที่สุด
    ต้องมีการ์ดจอ (CLIP) — ไม่มี = ข้าม · คืนจำนวนฉากที่ได้ภาพใหม่"""
    import numpy as np
    import smart as SM
    if not SM.ready() or over_budget():
        return 0
    todo = [(k, s) for k, s in enumerate(plan["scenes"]) if s.get("ai_painted") and s.get("img")
            and (scene_dir / s["img"]).exists() and (s.get("image") or s.get("search"))]
    if not todo:
        return 0
    sc = np.array([SM.fit_matrix([s], [scene_dir / s["img"]])[0, 0] for _, s in todo])
    cut = max(0.18, float(np.median(sc)) - 0.04)
    weak = [j for j in np.argsort(sc) if sc[j] < cut][:max_redo]
    redone = 0
    for n_, j in enumerate(weak):
        k, s = todo[j]
        best, best_sc = s["img"], float(sc[j])
        for _ in range(tries):
            if progress:
                progress(f"🎨 ฉากที่ {k + 1} ภาพไม่ตรงบท — วาดใหม่ ({n_ + 1}/{len(weak)})")
            names, ai = ai_variants(s, k, scene_dir, style, 1, tall=layout != "original", safe=True, gemini_first=_gem_img_ok())
            if not ai:
                break
            s2 = float(SM.fit_matrix([s], [scene_dir / names[0]])[0, 0])
            if s2 > best_sc + 0.01:
                best, best_sc = names[0], s2
            if best_sc >= cut:
                break
        if best != s["img"]:
            s["options"] = list(dict.fromkeys([best] + (s.get("options") or [])))
            s["img"] = best
            redone += 1
    return redone


MATCH_OK, MATCH_WEAK = 0.23, 0.195  # 🎯 คะแนนการ์ดจอ (smart.fit_matrix) · วัดจากงานบอส 3 เรื่อง: ภาพคนละเรื่อง 95% ต่ำกว่า 0.193 · ภาพที่ตรงครึ่งหนึ่งสูงกว่า 0.228


def weak_scenes(scenes: list[dict]) -> list[int]:
    """ฉากที่ควรให้บอสดู (นับจาก 0): สองสายตาเห็นไม่ตรงกันตอนจับคู่รูปของบอส หรือคะแนนการ์ดจอต่ำ · ภาพที่บอสเลือกเองแล้วไม่ทัก"""
    out = []
    for k, x in enumerate(scenes):
        if x.get("checked") or not x.get("img"):
            continue
        low = (x.get("opt_match") or {}).get(x["img"], 1) < MATCH_WEAK
        bad = x.get("fit_img") == x["img"] and (x.get("fit") if x.get("fit") is not None else 10) <= 4  # AI ดูแล้วให้คะแนนต่ำ แต่หาภาพใหม่ไม่ได้
        if x.get("unsure") or bad or (low and not x.get("fit10") and not x.get("ref_direct")):
            out.append(k)
    return out


def match_scores(plan: dict, scene_dir: Path, cap: float = 25.0, current_only: bool = False) -> list[int]:
    """🎯 ให้คะแนนว่าภาพของแต่ละฉาก (และตัวเลือกอื่นในฉาก) ตรงบทแค่ไหน → s["opt_match"] = {ชื่อภาพ: คะแนน}
    ใช้สมองการ์ดจอ (ไม่ใช้โควตา Gemini) · อ่านบทไทยได้ · ตรวจรูปที่บอสใส่เองด้วย · เพดานเวลา cap วิ
    คืนเลขฉาก (นับจาก 0) ที่ภาพอาจไม่ตรงบท"""
    import time
    scenes = plan.get("scenes") or []
    try:
        import smart as SM
        if not SM.ready():
            return weak_scenes(scenes)
    except Exception:
        return weak_scenes(scenes)
    t0 = time.time()
    todo = []
    for k, x in enumerate(scenes):
        if not x.get("img") or not (x.get("narration") or x.get("image") or x.get("search")):
            continue
        if current_only and x["img"] in (x.get("opt_match") or {}):
            continue
        names = [x["img"]] if current_only else list(dict.fromkeys([x["img"]] + (x.get("options") or [])))[:8]
        names = [n for n in names if (scene_dir / poster(n)).is_file()]
        if names:
            todo.append((k, names))
    try:
        for g in range(0, len(todo), 24):  # ทีละ 24 ฉาก → หยุดได้ตรงเพดานเวลา
            if time.time() - t0 > cap:
                print(f"🎯 ให้คะแนนภาพครบเวลา {cap:.0f} วิ — ฉากที่เหลือไม่มีคะแนน")
                break
            grp = todo[g:g + 24]
            flat = list(dict.fromkeys(n for _, ns in grp for n in ns))
            S = SM.fit_matrix([scenes[k] for k, _ in grp], [scene_dir / poster(n) for n in flat])
            if S is None:
                break
            for r, (k, ns) in enumerate(grp):
                scenes[k]["opt_match"] = {**(scenes[k].get("opt_match") or {}), **{n: round(float(S[r, flat.index(n)]), 3) for n in ns}}
    except Exception as e:
        print("ให้คะแนนภาพไม่ได้:", str(e)[-150:])
    weak = weak_scenes(scenes)
    print(f"⏱ 🎯 ให้คะแนนภาพ {len(todo)} ฉากใน {time.time() - t0:.1f} วิ · อาจไม่ตรง {len(weak)} ฉาก")
    return weak


def fix_weak(plan: dict, scene_dir: Path) -> tuple[int, list[int]]:
    """🎯 ภาพที่คะแนนต่ำ (อาจไม่เกี่ยวกับเนื้อหา) → เปลี่ยนเป็นภาพตัวเลือกอื่นของฉากที่คะแนนดีกว่าชัดเจน
    ไม่แตะรูปของบอส/ภาพที่บอสเลือกเอง · ใช้คะแนนที่ match_scores ทำไว้แล้ว (ไม่เสียเวลาเพิ่ม)
    คืน (จำนวนฉากที่เปลี่ยน, เลขฉากที่ยังไม่ตรงและไม่มีตัวเลือกดีกว่า)"""
    swapped, still = 0, []
    used = {x.get("img") for x in plan.get("scenes") or []}
    seen = [_ahash(scene_dir / n) for n in used if n]  # ภาพเดียวกันคนละชื่อไฟล์ก็นับว่าซ้ำ
    for k, x in enumerate(plan.get("scenes") or []):
        m = x.get("opt_match") or {}
        cur = m.get(x.get("img"))
        if cur is None or cur >= MATCH_WEAK or x.get("img_locked") or x.get("ref_direct") or x.get("ref") or x.get("footage"):
            continue
        cand = sorted(((v, n) for n, v in m.items() if n != x.get("img") and n not in used and (scene_dir / poster(n)).is_file()), reverse=True)
        best = next(((v, n) for v, n in cand if not any(_same(_ahash(scene_dir / n), h) for h in seen)), None)
        if best and best[0] >= MATCH_WEAK + 0.01 and best[0] - cur >= 0.015:
            print(f"🎯 ฉาก {k + 1}: เปลี่ยนภาพที่ไม่ตรง ({cur:.3f}) เป็นตัวเลือกที่ตรงกว่า ({best[0]:.3f})")
            used.add(best[1])
            seen.append(_ahash(scene_dir / best[1]))
            x["img"] = best[1]
            swapped += 1
        else:
            still.append(k)
    return swapped, sorted(set(still) | set(weak_scenes(plan.get("scenes") or [])))


def _ahash(f: Path) -> int | None:
    """ลายนิ้วมือภาพ (8x8) — ไฟล์คนละชื่อแต่ภาพเดียวกันก็จับได้"""
    if f.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp") or not f.exists():
        return None
    try:
        from PIL import Image
        px = list(Image.open(f).convert("L").resize((8, 8)).getdata())
        avg = sum(px) / 64
        return sum(1 << k for k, v in enumerate(px) if v > avg)
    except Exception:
        return None


def _same(a: int | None, b: int | None) -> bool:
    return a is not None and b is not None and bin(a ^ b).count("1") <= 6


def dedupe_images(plan: dict, scene_dir: Path, max_repeat: int = 1) -> int:
    """ฉากหลายฉากได้ภาพเดียวกัน (ค้นเจอภาพยอดนิยมซ้ำ / รูปตัวอย่างใช้หลายฉาก) → ภาพซ้ำยาวๆ น่าเบื่อ
    ฉากที่ซ้ำ: เปลี่ยนเป็นตัวเลือกถัดไปที่ยังไม่ซ้ำ  (ฉากที่ผู้ใช้ส่งรูปตัวอย่างแบบใช้ตรงๆ ซ้ำได้ max_repeat+1 ครั้ง)"""
    seen: list[int] = []
    count: dict[int, int] = {}
    changed = 0
    for s in plan["scenes"]:
        h = _ahash(scene_dir / s["img"]) if s.get("img") else None
        hit = next((x for x in seen if _same(x, h)), None)
        allow = max_repeat if s.get("ref_direct") else 0
        if hit is None or count.get(hit, 0) <= allow:
            if hit is None and h is not None:
                seen.append(h)
                hit = h
            if hit is not None:
                count[hit] = count.get(hit, 0) + 1
            continue
        for o in s.get("options") or []:
            ho = _ahash(scene_dir / o)
            if (scene_dir / o).exists() and (ho is None or not any(_same(x, ho) for x in seen)):
                s["img"] = o
                if ho is not None:
                    seen.append(ho)
                    count[ho] = 1
                changed += 1
                break
    return changed


ALT_QUERY_PROMPT = """You pick web photos for a Thai documentary video about: {topic}
These scenes currently share the SAME photo as another scene, so they need different photos.
For each scene give 3 DIFFERENT English photo-search queries (2-5 words each) for what THAT scene's narration
actually shows: the specific place, event, object, year or action mentioned. Do NOT just repeat the main person's name;
use the person's name only if it helps find a different kind of photo (e.g. "<name> childhood", "<name> trophy").
Order from most specific to more general. Queries must differ between scenes.
Reply JSON only: {{"scenes": [{{"id": 1, "queries": ["...", "...", "..."]}}]}}

{items}"""


def diversify_images(plan: dict, scene_dir: Path, progress=None, max_scenes: int = 40) -> int:
    """🔎 ภาพซ้ำกันหลายฉาก (ค้นด้วยชื่อคนเดิมทุกฉากเลยได้ภาพยอดนิยมใบเดียว) → ค้นใหม่ตามเนื้อหาของแต่ละฉาก
    ใช้ AI คิดคำค้น 3 แบบต่อฉาก (สถานที่/เหตุการณ์/สิ่งของในบท) แล้วเลือกภาพที่ยังไม่ถูกใช้ — คืนจำนวนฉากที่เปลี่ยนภาพ"""
    scenes = plan["scenes"]
    if over_budget():
        return 0
    hashes: dict[int, int | None] = {}
    for k, s in enumerate(scenes):
        hashes[k] = _ahash(scene_dir / s["img"]) if s.get("img") and not is_video(s["img"]) else None
    first: list[int] = []
    dup: list[int] = []
    for k, s in enumerate(scenes):
        h = hashes[k]
        if h is None or s.get("img_locked") or s.get("ref_direct") or s.get("own_video") or s.get("footage"):
            continue
        if any(_same(hashes[j], h) for j in first):
            dup.append(k)
        else:
            first.append(k)
    if not dup:
        return 0
    dup = dup[:max_scenes]
    topic = plan.get("title") or ""
    queries: dict[int, list[str]] = {}
    try:
        items = "\n".join(f'{k + 1}. {scenes[k].get("narration", "")[:220]}' for k in dup)
        with P.picture_words(), P.gemini_deadline(25):
            data = P._parse_json(P._ask_gemini(ALT_QUERY_PROMPT.format(topic=topic, items=items), lite_first=True))
        for it in data.get("scenes") or []:
            k = int(it.get("id", 0)) - 1
            qs = [str(q).strip()[:60] for q in it.get("queries") or [] if str(q).strip()]
            if k in dup and qs:
                queries[k] = qs[:3]
    except Exception as e:
        print("AI คิดคำค้นใหม่ไม่ได้ ใช้คำสำคัญจากบทแทน:", str(e)[-160:])
    seen = [h for h in hashes.values() if h is not None]
    changed = 0
    for n_, k in enumerate(dup):
        s = scenes[k]
        qs = queries.get(k) or []
        th = thai_keywords(s.get("narration") or "")
        if th:
            qs = qs + [th]
        if progress:
            progress(f"🔎 หาภาพใหม่ให้ฉากที่ {k + 1} ({n_ + 1}/{len(dup)})")
        for q in qs:
            try:
                got = photo_options(s, k, scene_dir, 4, query=q)
            except Exception as e:
                print("ค้นภาพไม่ได้:", str(e)[-120:])
                continue
            pick = None
            for name in got:
                h = _ahash(scene_dir / name)
                if h is not None and not any(_same(x, h) for x in seen):
                    pick = (name, h)
                    break
            if pick:
                s["options"] = list(dict.fromkeys([pick[0]] + got + (s.get("options") or [])))
                s["img"] = pick[0]
                s["search"] = q if re.search(r"[A-Za-z]", q) else s.get("search", "")
                s["diversified"] = True
                seen.append(pick[1])
                changed += 1
                break
    return changed


# ───────────────────────── ตัดต่อ ─────────────────────────

LEAD, TAIL = 0.25, 0.45   # เว้นก่อน/หลังเสียงพากย์ในแต่ละฉาก
XF = 0.35                 # ความยาวทรานซิชัน
FX_DUCK_THR = 0.03        # เสียงพากย์ดังเกินนี้ → เอฟเฟกต์ถูกกดลง
MOTIONS = ["zoom_in", "pan_right", "zoom_out", "pan_up"]
TRANSITIONS = ["fade"]  # บอสชอบ Dissolve (ภาพจางซ้อน) — ไม่ใช้เลื่อนขึ้น/ลง/ซ้าย/วงกลม


SECOND_SHOT = 4.5  # ฉากยาวกว่านี้ (วินาที) → ครึ่งหลังตัดเป็นมุมใกล้ (เปลี่ยนภาพทุก 2-4 วิ ตามจังหวะ Shorts)


# ═════════ 🎬 อัปเกรดตัดต่อ (ธ.ค. 2026) ═════════
_FOCUS: dict = {}
_STATS: dict = {}


def _sig(p: Path):
    try:
        return (str(p), p.stat().st_mtime, p.stat().st_size)
    except Exception:
        return (str(p), 0, 0)


def _box3(a, k: int = 3):
    import numpy as np
    pad = k // 2
    b = np.pad(a, pad, mode="edge")
    c = np.cumsum(np.cumsum(b, 0), 1)
    c = np.pad(c, ((1, 0), (1, 0)))
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def focus_of(img: Path) -> tuple[float, float]:
    """🎯 จุดที่ควรอยู่กลางเฟรมเวลาครอปภาพ (0..1): หน้าคน (ถ้ามี OpenCV) → จุดเด่นของภาพ (saliency) → กลางภาพ
    ใช้กับภาพแนวนอนที่ต้องครอปเป็นแนวตั้ง/จัตุรัส ไม่ให้หัวคน/ตัวสัตว์หลุดขอบ · ภาพละ ~0.05-0.15 วิ"""
    key = _sig(img)
    if key in _FOCUS:
        return _FOCUS[key]
    res = (0.5, 0.5)
    try:
        import numpy as np
        from PIL import Image
        with Image.open(img) as im:
            g = im.convert("L")
            w0, h0 = g.size
            g.thumbnail((480, 480))
            a = np.asarray(g, np.float32)
        h, w = a.shape
        done = False
        try:  # หน้าคน (OpenCV มีมากับหลายแพ็กเกจ — ไม่มีก็ข้าม)
            import cv2
            xml = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
            if not xml.is_file():
                raise FileNotFoundError(xml)
            cc = _FOCUS.get("_cc") or cv2.CascadeClassifier(str(xml))
            _FOCUS["_cc"] = cc
            fs = cc.detectMultiScale(a.astype(np.uint8), scaleFactor=1.1, minNeighbors=6, minSize=(max(20, w // 25),) * 2)
            fs = [f for f in fs if f[2] * f[3] >= 0.004 * w * h]
            if len(fs):
                wt = np.array([f[2] * f[3] for f in fs], np.float32)
                cx = float((np.array([f[0] + f[2] / 2 for f in fs]) * wt).sum() / wt.sum()) / w
                cy = float((np.array([f[1] + f[3] / 2 for f in fs]) * wt).sum() / wt.sum()) / h
                res = (cx, min(1.0, cy + 0.08))  # เว้นที่เหนือหัวนิดหน่อย ไม่ให้หน้าชิดขอบบน
                done = True
        except Exception:
            pass
        if not done:  # จุดเด่นของภาพแบบ spectral residual (Hou & Zhang 2007) บนภาพเล็ก 64px
            s_ = np.asarray(Image.fromarray(a.astype(np.uint8)).resize((64, max(8, int(64 * h / w)))), np.float32)
            F = np.fft.fft2(s_)
            la = np.log(np.abs(F) + 1e-6)
            sal = np.abs(np.fft.ifft2(np.exp((la - _box3(la, 3)) + 1j * np.angle(F)))) ** 2
            sal = _box3(_box3(sal, 5), 5)
            m = sal >= np.quantile(sal, 0.92)
            ys, xs = np.nonzero(m)
            if len(xs) > 3:
                wv = sal[ys, xs]
                cx = float((xs * wv).sum() / wv.sum()) / sal.shape[1]
                cy = float((ys * wv).sum() / wv.sum()) / sal.shape[0]
                res = (0.5 + 0.75 * (cx - 0.5), 0.5 + 0.6 * (cy - 0.5))  # ดึงเข้าหากลางภาพบ้าง กันพลาด
    except Exception as e:
        print("หาจุดเด่นของภาพไม่ได้:", str(e)[-120:])
    res = (round(min(1.0, max(0.0, res[0])), 3), round(min(1.0, max(0.0, res[1])), 3))
    _FOCUS[key] = res
    return res


def img_stats(img: Path) -> tuple[float, float] | None:
    """ความสว่าง (0..1) และความสด (0..1) ของภาพ — ใช้ปรับสีให้ทุกฉากเข้าชุดกัน"""
    key = _sig(img)
    if key in _STATS:
        return _STATS[key]
    try:
        import numpy as np
        from PIL import Image
        with Image.open(img) as im:
            hsv = np.asarray(im.convert("RGB").resize((64, 64)).convert("HSV"), np.float32) / 255
        r = (float(hsv[..., 2].mean()), float(hsv[..., 1].mean()))
    except Exception:
        r = None
    _STATS[key] = r
    return r


def grade_for(img: Path, ref: tuple[float, float] | None) -> str:
    """🎨 ปรับความสว่าง/ความสดของภาพนี้เข้าหาค่ากลางของทั้งคลิป (เบาๆ มีเพดาน) → ภาพจริง/ภาพ AI/ฟุตเทจดูเป็นชุดเดียวกัน"""
    if not ref:
        return ""
    st = img_stats(img)
    if not st:
        return ""
    v, sa = st
    db = max(-0.07, min(0.07, 0.5 * (ref[0] - v)))
    k = max(0.85, min(1.2, 1 + 0.6 * (ref[1] / sa - 1))) if sa > 0.04 else 1.0
    if abs(db) < 0.015 and abs(k - 1) < 0.04:
        return ""
    return f"eq=brightness={db:.3f}:saturation={k:.3f}"


TWIST = re.compile(r"^\s*(แต่|ทว่า|ที่จริง|ความจริง|แท้จริง|ปรากฏว่า|กลับกลายเป็น|ใครจะไปคิด|เฉลย|คำตอบคือ|และแล้ว|สุดท้ายแล้ว)")


def tighten_voice(narr: Path, out: Path, keep: float = 0.3) -> Path:
    """✂️ ตัดช่วงเงียบในเสียงพากย์: หัว-ท้ายเหลือนิดเดียว · ช่องเงียบกลางประโยคยาวเกิน 0.4 วิ → เหลือ {keep} วิ
    ตัดแล้วสั้นลงน้อยกว่า 0.15 วิ หรือหายไปเกิน 40% (ผิดปกติ) → ใช้เสียงเดิม"""
    try:
        d0 = P.probe(narr)["duration"]
        P.run(["ffmpeg", "-y", "-v", "error", "-i", str(narr), "-af",
               "silenceremove=start_periods=1:start_duration=0:start_threshold=-45dB:start_silence=0.05:"
               f"stop_periods=-1:stop_duration=0.4:stop_threshold=-45dB:stop_silence={keep}",
               "-ar", "44100", "-ac", "2", str(out)])
        d1 = P.probe(out)["duration"]
        if d1 < d0 * 0.6 or d0 - d1 < 0.15:
            return narr
        return out
    except Exception as e:
        print("ตัดช่วงเงียบเสียงพากย์ไม่ได้:", str(e)[-150:])
        return narr


def pick_shots(scenes: list[dict], scene_dir: Path, est: list[float], hook: bool = True) -> int:
    """🎞 ภาพเพิ่มในฉาก (จากตัวเลือกที่การ์ดจอให้คะแนนว่าตรงบทแล้ว ไม่ซ้ำฉากอื่น):
    · ฉากแรก: 3 วิแรกเปลี่ยนภาพทุก ~1 วิ ดึงคนดูไม่ให้ปัดทิ้ง
    · ฉากยาวกว่า SECOND_SHOT: ครึ่งหลังเปลี่ยนเป็นอีกภาพ (แทนการซูมภาพเดิม)
    ใส่ s["_shots"] = [[ชื่อภาพ, วินาที], ...] · คืนจำนวนฉากที่ได้ภาพเพิ่ม"""
    mains = {s.get("img") for s in scenes if s.get("img")}
    hashes = [h for h in (_ahash(scene_dir / poster(m)) for m in mains if m) if h is not None]
    used, n = set(), 0
    for k, s in enumerate(scenes):
        s.pop("_shots", None)
        img = s.get("img") or ""
        if not img or is_video(img) or img.startswith("anim_") or s.get("need_own") \
                or (s.get("ref_direct") and not s.get("footage")) or s.get("img_locked"):
            continue
        om = s.get("opt_match") or {}
        base = om.get(img)
        if base is None:
            continue
        D = est[k]
        want = 2 if (k == 0 and hook and D >= 2.6) else 1 if D > SECOND_SHOT else 0
        if not want:
            continue
        alts = []
        for nm, v in sorted(om.items(), key=lambda x: -x[1]):
            if len(alts) >= want:
                break
            if nm == img or nm in mains or nm in used or is_video(nm) or v < max(MATCH_OK, base - 0.03):
                continue
            f = scene_dir / nm
            h = _ahash(f)
            if not f.is_file() or (h is not None and any(_same(h, x) for x in hashes)):
                continue
            alts.append(nm)
            if h is not None:
                hashes.append(h)
        if not alts:
            continue
        used.update(alts)
        if k == 0 and hook:
            sh = [[img, 1.1], [alts[0], 1.0]]
            rest = D - 2.1
            if rest >= 0.6:
                sh.append([alts[1] if len(alts) > 1 else img, rest])
            else:
                sh[-1][1] = D - 1.1
        else:
            sh = [[img, round(D * 0.5, 3)], [alts[0], round(D - D * 0.5, 3)]]
        s["_shots"] = sh
        n += 1
    return n


def beat_adjust(est: list[float], beats: list[float], t0: float = 0.0, lo: float = -0.1, hi: float = 0.2) -> list[float]:
    """🥁 เลื่อนจุดตัดฉากให้ลงบีตเพลงที่ใกล้ที่สุด (ยืดหาง/หดหางฉากได้ {lo}..{hi} วิ — เสียงพากย์ไม่ขาด) · คืนค่าที่ปรับของแต่ละฉาก"""
    import bisect
    adj = [0.0] * len(est)
    if not beats:
        return adj
    halves = [(a + b) / 2 for a, b in zip(beats, beats[1:])]  # ไม่มีบีตใกล้ๆ → ลงครึ่งจังหวะแทน
    t = t0
    for k in range(len(est) - 1):
        cut = t + est[k] - XF / 2  # จุดกึ่งกลางทรานซิชันไปฉากถัดไป
        best = None
        for grid in (beats, halves):
            j = bisect.bisect_left(grid, cut + lo)
            while j < len(grid) and grid[j] <= cut + hi:
                if best is None or abs(grid[j] - cut) < abs(best - cut):
                    best = grid[j]
                j += 1
            if best is not None:
                break
        if best is not None:
            adj[k] = round(best - cut, 3)
        t += est[k] + adj[k] - XF
    return adj


def _motion(kind: str, W: int, H: int, D: float, color: str = "", full: bool = False,
            card: tuple[int, int] | None = None, fit: float = 0.0, second: bool = True,
            focus: tuple[float, float] = (0.5, 0.5)) -> str:
    """ภาพนิ่ง → กล้องเคลื่อนตามอารมณ์ฉาก → filter [0:v] → [mv]
    full=True: ภาพเต็มจอ · False: ภาพจัตุรัสกลางจอบนพื้นหลังเบลอของภาพเดียวกัน
    kind: zoom_in · zoom_out · pan_right/left/up/down · punch (กระชากซูมเข้า) · punch_shake (กระชาก+สั่น) · pan_shake (เลื่อน+สั่นเบาๆ)
    ฉากยาว > SECOND_SHOT วิ: ครึ่งหลังตัดไปมุมใกล้ (ซูม 1.35 เท่า) ให้ภาพเปลี่ยนระหว่างฉาก"""
    S = min(W, H)
    OW, OH = card or ((W, H) if full else (S, S))
    if not card and not full and W > H and fit:  # จอแนวนอน + ภาพแนวตั้ง/จัตุรัส → ภาพเต็มความสูง กว้างตามสัดส่วนจริง (ไม่ครอป)
        OH = H
        OW = max(int(H * 0.5), min(W, int(H * fit))) // 2 * 2
    D3 = f"{D:.3f}"
    u = f"(t/{D3})"
    # z = ซูม (≥1) · cx, cy = ตำแหน่งกล้อง 0..1 ของพื้นที่ที่เหลือ · sx, sy = สั่น (พิกเซล)
    if kind == "still":  # ✋ บอสเลือก "นิ่ง" เอง: ภาพไม่ขยับ
        z, cx, cy = "1.0", "0.5", "0.5"
    elif kind == "zoom_out":
        z, cx, cy = f"(1.12-0.12*{u})", "0.5", "0.5"
    elif kind in ("pan_right", "pan_left"):
        z, cy = "1.14", "0.5"
        cx = u if kind == "pan_right" else f"(1-{u})"
    elif kind in ("pan_up", "pan_down"):
        z, cx = "1.14", "0.5"
        cy = f"(1-{u})" if kind == "pan_up" else u
    elif kind in ("punch", "punch_shake"):  # ไม่สั่นจอแล้ว (บอสไม่ชอบ) — ซูมกระชากอย่างเดียว
        z, cx, cy = f"(1.06+0.12*min(t/0.3,1)+0.04*{u})", "0.5", "0.5"
    elif kind == "pan_shake":  # เดิม เลื่อน+สั่น → เลื่อนเร็วนุ่มๆ ไม่สั่น
        z, cx, cy = "1.18", f"(0.15+0.7*{u})", "0.5"
    else:  # zoom_in
        z, cx, cy = f"(1+0.10*{u})", "0.5", "0.5"
    if D > SECOND_SHOT and second:  # มุมที่ 2: ตัดไปภาพใกล้ช่วงครึ่งหลัง แล้วซูมช้าๆ ต่อ
        M = f"{D * 0.5:.3f}"
        z = f"if(lt(t,{M}),{z},1.35+0.05*(t-{M})/{D - D * 0.5:.3f})"
        cx = f"if(lt(t,{M}),{cx},0.5)"
        cy = f"if(lt(t,{M}),{cy},0.40)"  # ค่อนขึ้นบน (หน้าคน/ตัวเด่นมักอยู่ช่วงบน)
    # 🎥 กล้องลื่น: ใช้ perspective (ตำแหน่งทศนิยม ขยับได้ละเอียดกว่า 1 พิกเซล) แทน scale+crop
    # (เดิมขยับได้ทีละ 1 พิกเซลเต็ม → ภาพแพนช้าๆ กระตุก "ขยับ-หยุด-ขยับ" ทุก 2-3 เฟรม · บอสเห็นว่ารูปสั่น)
    def _T(e: str) -> str:  # perspective ไม่มีตัวแปร t → ใช้เลขเฟรม/30
        return re.sub(r"\bt\b", "(in/30)", e)
    zz, ccx, ccy = _T(z), _T(cx), _T(cy)
    x0 = f"(W-W/({zz}))*({ccx})"
    y0 = f"(H-H/({zz}))*({ccy})"
    x1 = f"{x0}+W/({zz})"
    y1 = f"{y0}+H/({zz})"
    fx, fy = focus  # 🎯 ครอปให้จุดเด่น (หน้าคน/ตัวเอก) อยู่ในเฟรม แทนการตัดกลางภาพเสมอ
    cxy = "" if (fx, fy) == (0.5, 0.5) else (f":x='min(max(iw*{fx:.3f}-ow/2,0),iw-ow)'"
                                             f":y='min(max(ih*{fy:.3f}-oh/2,0),ih-oh)'")
    fg = (f"scale={OW}:{OH}:force_original_aspect_ratio=increase,crop={OW}:{OH}{cxy},setsar=1,"
          f"perspective=x0='{x0}':y0='{y0}':x1='{x1}':y1='{y0}':x2='{x0}':y2='{y1}':x3='{x1}':y3='{y1}'"
          f":interpolation=cubic:sense=source:eval=frame")
    if color:
        fg += "," + color
    if card:
        return fg
    if full:
        return f"[0:v]{fg},setsar=1[mv]"
    y = (H - OH) // 2 - (60 if H > W else 0)
    bg = (f"[b0]scale=270:270,scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
          f"boxblur=10:2,eq=brightness=-0.18:saturation=1.2,setsar=1[bg]")
    return f"[0:v]split[b0][f0];{bg};[f0]{fg}[fg];[bg][fg]overlay=(W-w)/2:{y}[mv]"


PAPER, GRID = "0xF4F0E6", "0xE4DED1"
CARD_PAD = 16


def card_geom(img: Path, W: int, H: int, left: bool = False) -> tuple[int, int, int, int]:
    """สไตล์การ์ดสารคดี: ขนาด/ตำแหน่งภาพในการ์ด (cw, ch, x, y) ตามสัดส่วนภาพจริง"""
    r = 16 / 9
    try:
        if is_video(img.name):
            info = P.probe(img)
            r = float(info["width"]) / float(info["height"])
        else:
            from PIL import Image
            with Image.open(img) as im:
                r = im.width / im.height
    except Exception:
        pass
    if H > W:  # แนวตั้ง: การ์ดกว้างเกือบเต็มจอ ช่วงบน (ซับอยู่ล่าง) · ภาพแนวตั้งครอปเป็นจัตุรัส
        r = max(r, 1.0)
        cw = int(W * 0.86)
        ch = int(min(max(cw / r, cw * 9 / 16), H * 0.38))
        cw = int(min(cw, ch * r)) if ch >= H * 0.38 else cw
        y = int(H * 0.33 - ch / 2)
    else:
        ch = int(H * 0.68)
        cw = int(min(ch * r, W * 0.62))
        ch = int(min(ch, cw / r))
        y = int(H * 0.44 - ch / 2)
    cw, ch = cw // 2 * 2, ch // 2 * 2
    if left and W > H:  # แนวนอน + มีกราฟิกมุมขวา → การ์ดชิดซ้าย ไม่ทับกัน
        return cw, ch, int(W * 0.05), y
    return cw, ch, (W - cw) // 2, y


def _card_layout(img: Path, kind: str, W: int, H: int, D: float, color: str, video: bool, left: bool = False) -> str:
    """พื้นกระดาษตาราง + ภาพ/วิดีโอในการ์ดขาวมีเงา เลื่อนขึ้นมาตอนเปิดฉาก แล้วลอยเบาๆ → [mv]"""
    cw, ch, x, y = card_geom(img, W, H, left)
    b = CARD_PAD
    if video:
        media = f"setpts=PTS-STARTPTS,scale={cw}:{ch}:force_original_aspect_ratio=increase,crop={cw}:{ch},setsar=1"
    else:
        media = _motion(kind, W, H, D, color, card=(cw, ch))
    fy = f"{y - b}+max(0,0.35-t)*700+5*sin(t*1.4)"
    return (f"color=c={PAPER}:s={W}x{H}:r=30:d={D:.3f},drawgrid=w=48:h=48:t=2:c={GRID},format=rgba[pp];"
            f"[0:v]{media},pad={cw + 2 * b}:{ch + 2 * b}:{b}:{b}:color=white,format=rgba,split[c1][c2];"
            f"[c2]colorchannelmixer=rr=0:rg=0:rb=0:gr=0:gg=0:gb=0:br=0:bg=0:bb=0:aa=0.32,"
            f"pad=iw+60:ih+60:30:30:color=black@0,boxblur=14:2[sh];"
            f"[pp][sh]overlay=x={x - b - 30 + 10}:y='{fy}-30+16':format=auto[p1];"
            f"[p1][c1]overlay=x={x - b}:y='{fy}':format=auto,format=yuv420p[mv]")


def full_frame_ok(img: Path, W: int, H: int) -> bool:
    """ใช้ภาพเต็มจอได้ไหม: จอแนวตั้ง + ภาพแนวตั้งหรือจัตุรัส (ภาพแนวนอนกว้างๆ ครอปแล้วเสียเนื้อหามาก → ใช้แบบมีขอบเบลอ)"""
    try:
        if W >= H:  # จอแนวนอน: ภาพต้องแนวนอนพอ (≥ 1.45) ไม่งั้นครอปจนเหลือแค่กลางภาพ ดูไม่รู้เรื่อง → วางทั้งภาพบนพื้นเบลอ
            from PIL import Image
            with Image.open(img) as im:
                w, h = im.size
            return w / max(1, h) >= 1.25  # 4:3 ขึ้นไป = เต็มจอ (ครอปบน-ล่างนิดหน่อย ดีกว่าขอบเบลอสองข้าง)
        from PIL import Image
        with Image.open(img) as im:
            w, h = im.size
        if max(W / max(1, w), H / max(1, h)) > 2.4:  # ภาพเล็กเกิน ต้องขยายเกิน 2.4 เท่า → ภาพแตก · วางกลางจอบนพื้นเบลอแทน
            return False
        return w / max(1, h) <= 1.1
    except Exception:
        return False


CAMS = ("zoom_in", "pan_right", "zoom_out", "pan_left", "pan_up", "pan_down")


def scene_style(scene: dict, i: int) -> dict:
    mood = scene.get("mood") if scene.get("mood") in MOOD_STYLE else "calm"
    st = MOOD_STYLE[mood]
    if scene.get("_calm_vis"):  # 🎬 ลดความจัดจ้าน: ไม่แฟลชขาว/ไม่กระชากซูม/ไม่จางขาว (ฉากอื่นใกล้ๆ ทำไปแล้ว)
        st = {**st, "flash": False, "tr": "fade" if st.get("tr") in ("fadewhite",) else st.get("tr", "fade"),
              "cam": ["zoom_in", "pan_right", "pan_left"] if st["cam"] == ["punch"] else st["cam"]}
    cam = scene.get("cam") if scene.get("cam") in CAMS + ("still", "punch") else st["cam"][i % len(st["cam"])]  # รูปซ้ำ → บังคับมุมกล้องไม่ซ้ำ
    return {**st, "mood": mood, "cam": cam}


def calm_visual(scenes: list[dict], gap: int = 4) -> int:
    """🎬 ตัดต่อให้เนียนตา: แฟลช/กระชากซูม/จางขาว (ฉากฮุก-ช็อก) ห่างกันอย่างน้อย {gap} ฉาก — ฉากแรกได้เสมอ
    คืนจำนวนฉากที่ถูกทำให้นุ่มลง"""
    last, n = -99, 0
    for k, s in enumerate(scenes):
        loud = s.get("mood") in ("hook", "shock") or s.get("cam") in ("punch", "punch_shake")
        s.pop("_calm_vis", None)
        if not loud:
            continue
        if k == 0 or k - last >= gap:
            last = k
        else:
            s["_calm_vis"] = True
            n += 1
            if s.get("cam") in ("punch", "punch_shake"):
                s["cam"] = "zoom_in"
    return n


def fill_with_refs(plan: dict, scene_dir: Path) -> int:
    """🖼 ใช้แต่รูปของบอส: ฉากที่ยังไม่มีรูป → ใช้รูปของฉากใกล้ที่สุดซ้ำ (ไม่วาด/ไม่หาภาพเพิ่ม)
    กล้องสลับมุม (ซูมเข้า/เลื่อนขวา/ซูมออก/…) ต่างจากฉากที่ใช้รูปเดียวกัน คนดูจะไม่รู้สึกว่าภาพซ้ำ"""
    scenes = plan["scenes"]
    has = [i for i, s in enumerate(scenes) if s.get("img") and (scene_dir / s["img"]).exists()]
    if not has:
        return 0
    used: dict[str, int] = {}
    for i in has:
        used[scenes[i]["img"]] = used.get(scenes[i]["img"], 0) + 1
    n = 0
    for i, s in enumerate(scenes):
        if s.get("img") and (scene_dir / s["img"]).exists():
            continue
        near = {scenes[j].get("img") for j in (i - 1, i + 1) if 0 <= j < len(scenes)}
        mine = [o for o in s.get("mine_opts") or [] if (scene_dir / o).exists()]
        s["unsure"] = s.get("unsure") or "ยังไม่มีภาพที่ตรงกับประโยคนี้"
        n += 1
        img = next((o for o in mine if used.get(o, 0) < 2 and o not in near), "")
        if img:  # 🎯 รูปของบอสที่ใกล้เคียงประโยคนี้ที่สุด (ตรงกว่าหยิบภาพฉากข้างๆ)
            used[img] = used.get(img, 0) + 1
            s["img"], s["options"] = img, list(dict.fromkeys([img] + mine))
            s.update(img_locked=True, ref=int(re.sub(r"\D", "", img.split(".")[0]) or 0) or None, ref_direct=True, _rot=i)
            if is_video(img):
                s["own_video"] = True
            s.pop("mine_opts", None)
            s.pop("need_own", None)
            continue
        # ฉากก่อนหน้าที่ใกล้ที่สุด (เล่าต่อเนื่องจากภาพเดิม) ถ้าไม่มีค่อยเอาฉากถัดไป
        src = min(has, key=lambda j: (abs(j - i) + (0.5 if j > i else 0)))
        img = scenes[src]["img"]
        k = used.get(img, 1)
        used[img] = k + 1
        s["img"], s["options"] = img, list(dict.fromkeys([img] + mine))
        s.pop("mine_opts", None)
        s.update(img_locked=True, ref=scenes[src].get("ref"), ref_direct=True, ref_reuse=True)
        s["_rot"] = k
        for f_ in ("own_video",):
            if scenes[src].get(f_):
                s[f_] = True
        s.pop("need_own", None)
    for i, s in enumerate(scenes):  # มุมกล้องไม่ซ้ำกับฉากข้างๆ ที่ใช้รูปเดียวกัน
        if "_rot" not in s:
            continue
        k = s.pop("_rot")
        near = {scene_style(scenes[j], j)["cam"] for j in (i - 1, i + 1) if 0 <= j < len(scenes)
                and scenes[j].get("img") == s["img"] and (j < i or "_rot" not in scenes[j])}
        s["cam"] = next(c for r in range(len(CAMS)) if (c := CAMS[(k + i + r) % len(CAMS)]) not in near)
    return n


def _video_layout(video: Path, W: int, H: int) -> str:
    """วิดีโอแทรก: แนวเดียวกับจอ → เต็มจอ · คนละแนว → วิดีโอสี่เหลี่ยมกลางจอบนพื้นหลังเบลอ (เหมือนฉากภาพนิ่ง)"""
    try:
        info = P.probe(video)
        vw, vh = int(info.get("width") or 0), int(info.get("height") or 0)
    except Exception:
        vw = vh = 0
    same = vw and vh and ((vh > vw) == (H > W)) and (vw / vh >= 1.25 if W > H else abs(vw / vh - W / H) < 0.35)
    if same:
        return (f"[0:v]setpts=PTS-STARTPTS,scale={W}:{H}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H},setsar=1[mv]")
    S = min(W, H)
    y = (H - S) // 2 - (60 if H > W else 0)
    return (f"[0:v]setpts=PTS-STARTPTS,split[b0][f0];"
            f"[b0]scale=270:-2,scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
            f"boxblur=10:2,eq=brightness=-0.18:saturation=1.2,setsar=1[bg];"
            f"[f0]scale={S}:{S}:force_original_aspect_ratio=increase,crop={S}:{S},setsar=1[fg];"
            f"[bg][fg]overlay=(W-w)/2:{y}[mv]")


def render_scene(img: Path, scene: dict, i: int, narr: Path | None, out: Path, workdir: Path,
                 layout: str, subtitles: bool, extras: bool, brand: dict | None, sfx: bool = True,
                 frame: str = "full", less_text: bool = True, ambience: bool = True,
                 sound_dir: Path | None = None) -> float:
    W, H = size_for(layout)
    vertical = H > W
    nd = P.probe(narr)["duration"] if narr else 0.0
    D = max(2.5, nd + LEAD + TAIL + float(scene.get("pause") or 0))  # คลิปยาว: เว้นจังหวะหายใจ/จบบท
    D = max(2.0, D + float(scene.get("_dadj") or 0))  # 🥁 ยืด/หดหางฉากให้จุดตัดลงบีตเพลง + เว้นจังหวะก่อนเฉลย
    # 🎬 ตัดต่อตามเสียงพากย์ของบอส: ความยาวฉากตายตัวตามเสียงจริง · ไม่ใส่เสียงพากย์ในฉาก (ปูเสียงเต็มทีหลัง ไม่เลื่อน)
    lead = float(scene["_lead"]) if "_lead" in scene else LEAD
    novoice = bool(scene.get("_novoice"))
    if scene.get("_D"):
        D = float(scene["_D"])
    ed = False
    if frame == "editorial" and not img.name.startswith("anim_") and not is_video(img.name) \
            and not scene.get("need_own"):  # คลิปจริงเล่นเต็มจอ · ฉากรอใส่ภาพเองไม่ต้องจัดหน้า  # 📰 สารคดีนิตยสาร → ทำภาพเคลื่อนไหวของฉากก่อน
        try:
            import editorial as ED
            img = ED.build(img, scene, i, W, H, D, workdir, img.parent, scene.get("_ed", ""), scene.get("_title", ""))
            ed = True
        except Exception as e:
            print("ทำฉากสารคดีนิตยสารไม่ได้ ใช้แบบเต็มจอแทน:", str(e)[-300:])
        frame = "full"
    toon = False
    hyb = frame == "hybrid" and extras  # 🧩 แบบผสม: ภาพเต็มจอ + ซับไล่คำ + มาสคอตตัวเล็กขยับปาก + ป้ายหัวข้อ
    if hyb and (brand or {}).get("mascot_pos") == "big" and H > W:  # 🐷 เลือกตัวใหญ่ครึ่งล่าง → ไม่วาดตัวเล็กซ้ำ
        import puppet as PU
        hyb = not PU.is_puppet(brand.get("mascot"))
    hyb_msc = (brand or {}).get("mascot_show") != "view" or bool(scene.get("_mc"))
    if frame == "hybrid":
        frame = "full"
    if frame == "cartoon" and not img.name.startswith("anim_") and not scene.get("need_own"):
        # 🧸 การ์ตูนซีรีส์: ทั้งฉาก (พื้น การ์ดภาพ มาสคอต ป้าย ซับในแถบล่าง) ทำเป็นวิดีโอเงียบก่อน
        try:
            import cartoon as CT
            import mascot as MS
            pack = (brand or {}).get("mascot_pack") or {}
            sty0 = scene_style(scene, i)
            msc = MS.pick(pack, sty0["mood"], i) if extras and pack and (MS.show(brand) != "view" or scene.get("_mc")) else None
            img = CT.build(img, scene, i, W, H, D, workdir, narr_start=lead, narr_dur=nd, mood=sty0["mood"],
                           mascot=msc, subtitles=bool(subtitles and extras), plan_title=scene.get("_title", ""), narr=narr,
                           n_scenes=int(scene.get("_n") or 0))
            toon = ed = True
        except Exception as e:
            print("ทำฉากการ์ตูนซีรีส์ไม่ได้ ใช้แบบเต็มจอแทน:", str(e)[-300:])
        frame = "full"
    video = is_video(img.name)
    sty = scene_style(scene, i)
    deep: dict = {}  # 🧊 ลำดับภาพในฉาก → วิดีโอภาพมีมิติที่ใช้แทนรูปนิ่ง (กล้อง/สี/กรอบเดิมทำทับเหมือนเดิม)
    dfx = None
    if extras and (brand or {}).get("depth") and frame == "full" and not video and not ed and not toon and not img.name.startswith("anim_") \
            and not scene.get("need_own") and not scene.get("product_img"):
        import depthfx as dfx
    anim = img.name.startswith("anim_")  # ฉากแอนิเมชันกราฟิก (ไม่มีภาพจริง): พื้นหลังเต็มจอลอยช้าๆ
    shots = None
    if anim:
        motion = (f"[0:v]crop={W}:{H}:x='(iw-{W})/2+(iw-{W})/2*sin(t*0.5)':"
                  f"y='(ih-{H})/2+(ih-{H})/2*cos(t*0.4)',setsar=1[mv]")
    elif frame == "card":
        g_on = bool(extras and scene.get("graphic") and not scene["graphic"].get("off"))
        motion = _card_layout(img, sty["cam"], W, H, D, sty.get("color", ""), video, g_on)
    else:
        full = frame == "full" and full_frame_ok(img, W, H)
        ar = 0.0
        if not video and not full:
            try:
                from PIL import Image
                with Image.open(img) as im_:
                    ar = im_.size[0] / max(1, im_.size[1])
            except Exception:
                ar = 0.0
        ref = scene.get("_ref_ls")
        shots = scene.get("_shots") if (not video and not ed and not toon and frame == "full") else None
        fast = scene.get("_fast") if (not video and not ed and not toon and frame == "full") else None
        if fast:  # ⚡ ภาพเปลี่ยนทุก 2-4 วิ: เตรียมเฟรมเต็มจอไว้ก่อน (ครอปไม่ตัดตัวเอก) แล้วตัดฉับต่อกัน
            import shortfx as SX
            segs, tot, shots = [], 0.0, []
            for k_, sh_ in enumerate(fast):
                dk = float(sh_["dur"]) if k_ < len(fast) - 1 else max(0.4, D - tot)
                tot += dk
                src_ = img.parent / sh_["img"]
                pf = SX.compose(src_, workdir / f"fast_{i:03}_{k_}.png", W, H, sh_["kind"], sh_.get("box"), sh_.get("info"))
                shots.append([str(pf.resolve()), dk])
                if dfx and not sh_.get("info"):
                    deep[k_] = dfx.clip(pf, dk, workdir / f"deep_{i:03}_{k_}.mp4", i, sh_["cam"], (W, H), SX.RECT.get(str(pf.resolve())))
                colk = ",".join(c_ for c_ in (sty.get("color", ""), "" if sh_.get("info") else grade_for(src_, ref)) if c_)
                m_ = _motion(sh_["cam"], W, H, dk, colk, True, second=False).replace("[0:v]", f"[{k_}:v]")
                segs.append(m_.replace("[mv]", f",trim=duration={dk:.3f},setpts=PTS-STARTPTS,format=yuv420p,setsar=1[ms{k_}]"))
            img0, img = img, Path(shots[0][0])
            motion = ";".join(segs) + ";" + "".join(f"[ms{k_}]" for k_ in range(len(shots))) + \
                f"concat=n={len(shots)}:v=1:a=0,trim=duration={D:.3f},setpts=PTS-STARTPTS[mv]"
        elif shots:  # 🎞 หลายภาพในฉากเดียว (ตัดฉับ) — ภาพ 2,3 เป็นอินพุตเพิ่มต่อจากภาพหลัก
            segs, tot = [], 0.0
            for k_, (nm_, dk) in enumerate(shots):
                dk = float(dk) if k_ < len(shots) - 1 else max(0.4, D - tot)
                tot += dk
                pk = img if k_ == 0 else img.parent / nm_
                ark = 0.0
                try:
                    from PIL import Image
                    with Image.open(pk) as im_:
                        ark = im_.size[0] / max(1, im_.size[1])
                except Exception:
                    pass
                fk = frame == "full" and full_frame_ok(pk, W, H)
                camk = sty["cam"] if k_ == 0 else CAMS[(i + 2 * k_) % len(CAMS)]
                colk = ",".join(c_ for c_ in (sty.get("color", ""), grade_for(pk, ref)) if c_)
                sec = dk > SECOND_SHOT and not scene.get("_nosecond")  # ช่วงที่ยังยาว → ตัดเป็นมุมใกล้กลางช่วง (ไม่ค้างภาพเดียวนาน)
                m_ = _motion(camk, W, H, dk, colk, fk, fit=ar if k_ == 0 else ark, second=sec,
                             focus=tuple(scene["_focus"]) if k_ == 0 and scene.get("_focus") else focus_of(pk))
                m_ = m_.replace("[0:v]", f"[{k_}:v]")
                if dfx:
                    deep[k_] = dfx.clip(pk, dk, workdir / f"deep_{i:03}_{k_}.mp4", i + k_, camk, (W, H) if fk else (min(W, H),) * 2)
                for lab in ("b0", "f0", "bg", "fg"):
                    m_ = m_.replace(f"[{lab}]", f"[{lab}_{k_}]")
                m_ = m_.replace("[mv]", f",trim=duration={dk:.3f},setpts=PTS-STARTPTS,format=yuv420p,setsar=1[ms{k_}]")
                segs.append(m_)
            motion = ";".join(segs) + ";" + "".join(f"[ms{k_}]" for k_ in range(len(shots))) + \
                f"concat=n={len(shots)}:v=1:a=0,trim=duration={D:.3f},setpts=PTS-STARTPTS[mv]"
        elif video:
            motion = _video_layout(img, W, H)
        else:
            colr = ",".join(c_ for c_ in (sty.get("color", ""), grade_for(img, ref)) if c_)
            if dfx:
                deep[0] = dfx.clip(img, D, workdir / f"deep_{i:03}_0.mp4", i, sty["cam"], (W, H) if full else (min(W, H),) * 2)
            motion = _motion(sty["cam"], W, H, D, colr, full, fit=ar, second=not scene.get("_nosecond"),
                             focus=tuple(scene["_focus"]) if scene.get("_focus") else focus_of(img))  # ✋ บอสจัดตำแหน่งภาพเอง
    vf = ["fps=30"]
    if video and scene.get("_ref_ls") and frame != "card":  # 🎨 ฟุตเทจ: ปรับสีเข้าชุดกับภาพอื่น (ใช้ภาพตัวอย่างของคลิปวัดค่า)
        gv = grade_for(img.with_suffix(".png"), scene["_ref_ls"])
        if gv:
            vf.append(gv)
    # เปิดฉากด้วยแฟลชขาว (ฉากเปิด/ช็อก) — ฉากแรกที่ไม่มีภาพปกนำ (_open=plain) ไม่แฟลช: เฟรมแรกต้องเห็นภาพเลย
    # ฉากแรกที่มีภาพปกนำ = แฟลชขาวจากปกเสมอ (เดิมแฟลชเฉพาะฉากแรกที่ AI ให้อารมณ์ "hook" — AI ในเครื่องให้อารมณ์ผิด แฟลชเปิดหาย)
    if (sty.get("flash") or scene.get("_cov_flash")) and extras and scene.get("_open") != "plain":
        vf.append("fade=t=in:st=0:d=0.22:color=white")

    # ข้อความไทยทั้งหมด (หัวข้อ, ชื่อช่อง, ซับ) วาดด้วย libass ให้สระ/วรรณยุกต์ถูกตำแหน่ง
    ass = P.Ass(W, H)
    # 🎨 แยกกราฟิกเป็นไฟล์โปร่งใส (วางเป็นแทร็กบนสุดใน CapCut) — ไม่ฝังในภาพ
    gsep = bool(scene.get("_gfx_sep"))
    gass = P.Ass(W, H) if gsep else ass
    if scene.get("_subscale"):  # 🎬 ตัดต่อคลิปยาวให้: ซับใหญ่ขึ้น อ่านง่ายบนมือถือ (ไม่กระทบโหมดอื่น)
        k_ = float(scene["_subscale"])
        ass.styles = [re.sub(r"^(Style: Sub,[^,]*,)([\d.]+)", lambda m_: m_.group(1) + f"{float(m_.group(2)) * k_:.1f}", st)
                      for st in ass.styles]
    if scene.get("_boss"):  # 🐷 คลิปยาว ช่วงความเห็น (จอแยก): ซับอยู่ใต้ภาพที่ย่อ · วางเป็นชั้นบนสุดตอนรวมคลิป (ไม่ย่อตามภาพ)
        import opinion as OP
        OP.sub_style(gass, W, H, float(scene.get("_subscale") or 1) if gsep else 1)
    # 🐾 มาสคอตโผล่เฉพาะฉากสุดท้าย (ตัวเลือก) — ฉากอื่นไม่มีมาสคอต และซับอยู่ตำแหน่งปกติ
    import mascot as MS
    m_here = MS.here(brand, scene)
    m_end = MS.show(brand) != "all"  # โผล่เป็นช่วง → เด้งขึ้นจากขอบล่าง
    stand = bool(extras and m_here and vertical and (brand or {}).get("mascot_pos") == "stand"
                 and (brand or {}).get("mascot_pack") and not toon and not hyb)
    if stand:  # 🧍 มาสคอตยืนซ้ายล่าง → ซับขยับไปอยู่กลางพื้นที่ฝั่งขวาของมาสคอต
        ml = int(W * 0.31)
        ass.styles = [re.sub(r"^(Style: (?:Pop|Sub),(?:[^,]*,){18})\d+,", lambda m_: m_.group(1) + f"{ml},", st)
                      for st in ass.styles]
    big = False
    if extras and vertical and (brand or {}).get("mascot_pos") == "big" and not toon and not hyb:  # 🐷 มาสคอตตัวใหญ่ครึ่งล่าง → ซับอยู่เหนือหัว
        big = MS.big(brand, vertical, scene)
        if big:
            MS.lift_subs(ass, H)
    head = (scene.get("headline") or "").strip() if extras else ""
    # ตัวหนังสือน้อย: มีซับแล้ว → ไม่ใส่ป้ายหัวข้อ/ป้ายคำเด่นซ้ำ (เหลือซับ + กราฟิกตัวเลข/รายการที่ให้ข้อมูลเพิ่ม)
    sub_on = bool(subtitles and narr and scene.get("narration"))
    if (less_text and sub_on and not anim) or ed:  # ฉากนิตยสารมีตัวหนังสือใหญ่ในภาพแล้ว
        head = ""
    kin_cues = []
    pcard = img.parent / scene["product_img"] if anim and extras and scene.get("product_img") else None
    if pcard is not None and not pcard.exists():
        pcard = None
    gfx = scene.get("graphic")
    if (less_text and sub_on or ed) and gfx and gfx.get("type") == "keyword":
        gfx = None
    has_g = bool(extras and gfx and not gfx.get("off")) and not toon
    studio = bool(pcard is not None and scene.get("studio"))
    if head and anim:  # ตัวหนังสือใหญ่เด้งกลางจอ + รูปทรงลอย (มีรูปสินค้า → ย้ายข้อความขึ้นบน)
        kin_cues = G.kinetic(gass, head, 0, D, i, cy=(0.15 if pcard is not None else None),
                             shapes=not studio)
    elif head:
        gass.headline(P._wrap(head, 16 if vertical else 30), 0, D, int(H * (0.105 if vertical else 0.07)))
    if extras and not anim and not toon and (scene.get("badge") and not ed or scene.get("quote")):
        # ป้ายวันที่·สถานที่ (เหลือง มุมล่างซ้ายของภาพ) + คำพูดดัง (ส้ม บนภาพ) — แบบคลิปสารคดี
        if frame == "card":
            cw, ch, cx0, cy0 = card_geom(img, W, H, bool(gfx and not gfx.get("off")))
        else:
            cw, ch, cx0, cy0 = W - 80, int(H * (0.5 if vertical else 0.8)), 40, int(H * (0.16 if vertical else 0.08))
        u = min(W, H) / 1080 * (1.0 if vertical else 1.7)
        top = (cy0 + int(28 * u)) if frame == "card" else int(H * (0.185 if vertical else 0.09))
        if scene.get("badge") and not ed and not scene.get("_hooktext"):  # มุมบนซ้ายของภาพ (ไม่ทับการ์ดกราฟิกด้านล่าง)
            G.badge(gass, scene["badge"], cx0 + int(28 * u), top, 0.45, D, u)
        if scene.get("quote"):
            qy = top + int((150 if scene.get("badge") and not ed else 60) * u) + int(70 * u)
            if ed:  # ฉากนิตยสาร: คำพูดอยู่ส่วนล่างของภาพ (ด้านบนเป็นที่ของชื่อตัวใหญ่)
                qy = int(H * (0.62 if vertical else 0.7))
            if vertical or frame == "card":
                G.quote(gass, scene["quote"], cx0 + cw // 2, qy, 0.8, D, u, cw - 80 * u)
            else:  # แนวนอน: ฝั่งซ้าย (ฝั่งขวาเป็นที่ของการ์ดกราฟิก)
                G.quote(gass, scene["quote"], int(W * 0.3), qy, 0.8, D, u, W * 0.5)
    if scene.get("need_own"):  # ⚡ ป้ายบอกว่าฉากนี้รอใส่ภาพเอง (เอาภาพ/คลิปใน CapCut วางทับก็หายไป)
        u = min(W, H) / 1080 * (1.0 if vertical else 1.7)
        G.quote(ass, f"ฉาก {i + 1} · ใส่ภาพ/คลิปเองตรงนี้", W // 2, int(H * 0.36), 0.0, D, u, W * 0.8)
        kw = (scene.get("search") or "").strip()
        if kw:
            G.badge(ass, "คำค้น: " + kw[:50], int(W * 0.5 - min(W * 0.4, 12 * u * len(kw[:50]))), int(H * 0.45), 0.2, D, u)
    if studio and not has_g:  # ประกายวิ้งๆ รอบสินค้า
        G.sparkles(gass, 0.6, D, W / 2, H * 0.47, W * 0.3, i)
    if has_g:  # โมชันกราฟิกช่วยให้เข้าใจ
        # ฉากสตูดิโอ: กรอบกราฟิกอยู่เหนือสินค้า (สินค้าวางบนแท่นด้านล่าง)
        cues = G.render(gass, gfx, min(0.4, D / 4) + (0.5 if kin_cues else 0), D - 0.2,
                        bottom=0.47 if studio and vertical or big else 0.70 if frame == "card" else 0.69,
                        style=(brand or {}).get("gfx_style") or "neon")
    else:
        cues = []

    def put_subs(to) -> None:
        mc_ = 22 if vertical else 32 if scene.get("_boss") else 40
        if scene.get("_cues"):  # 🎬 ฉากที่รวมหลายประโยค (ภาพเดียวกัน) → ซับทีละประโยคตามเวลาจริง
            for c0, cd, ctext in scene["_cues"]:
                to.subs(ctext, float(c0), float(cd), mc_, pop=subtitles == "pop")
        elif scene.get("_beat"):  # ⏸ เว้นจังหวะกลางฉาก → ซับทีละประโยคตามเวลาที่พูดจริง
            for c0, cd, ctext in scene["_beat"]:
                to.subs(ctext, lead + float(c0), float(cd), mc_, pop=subtitles == "pop")
        else:
            to.subs(scene["narration"], lead, float(scene.get("_subdur") or nd), mc_, pop=subtitles == "pop")
    if scene.get("_boss") and extras and subtitles and narr and scene.get("narration") and not toon:
        put_subs(gass)
    if gsep:
        ass.blur = getattr(gass, "blur", None)  # กระจกฝ้า: เบลอภาพหลังการ์ดยังอยู่ในภาพหลัก
        scene.pop("_gfx_file", None)
        if gass.events:
            gname = f"gfx_{i:03}.mov"
            ok = False
            if gass.write(workdir / f"gfx_{i}.ass"):
                try:
                    P.run(["ffmpeg", "-y", "-hide_banner", "-v", "error", "-f", "lavfi",
                           "-i", f"color=c=black@0.0:s={W}x{H}:r=30:d={D:.3f},format=rgba",
                           "-vf", P.ass_filter(f"gfx_{i}.ass") + ":alpha=1", "-c:v", "prores_ks", "-profile:v", "4444",
                           "-pix_fmt", "yuva444p10le", "-alpha_bits", "8", "-an", gname], cwd=workdir)
                    scene["_gfx_file"] = str((workdir / gname).resolve())
                    ok = True
                except Exception as e:
                    print("แยกกราฟิกเป็นไฟล์โปร่งใสไม่ได้ ฝังในภาพแทน:", str(e)[-200:])
            if not ok:  # ffmpeg รุ่นเก่า/ผิดพลาด → ฝังกราฟิกในภาพเหมือนเดิม
                ass.styles += [st for st in gass.styles if st not in ass.styles]
                ass.events += gass.events
    if sty.get("sfx") and extras:  # เสียงเอฟเฟกต์ตามอารมณ์ฉาก (ฟิ้ว/ตึง) ตอนเปิดฉาก
        cues = [(0.02, sty["sfx"])] + cues
    fx = scene.get("fx") or ""
    if ambience and (fx in G.FX_NAMES or fx.startswith("lib:")):  # เสียงประกอบที่ AI/บอสเลือกตามเนื้อหา
        if fx == "boom":
            cues = [c for c in cues if c[1] != "hit"]  # ไม่ซ้อนกับเสียงตึงของอารมณ์ช็อก
        cues.append((0.12 if fx != "riser" else max(0.1, D - 1.7 - (0.35 if scene.get("_twist") else 0)), fx))  # ก่อนเฉลย: ไต่ขึ้นจบแล้วเงียบนิดนึง
    elif frame == "card" and extras and not anim:  # การ์ดเลื่อนขึ้นมา = เสียงฟิ้วเบาๆ
        cues = [(0.02, "whoosh")] + cues
    if extras and not anim and scene.get("quote") and D > 1.5:
        cues = cues + [(0.8, "pop")]
    cues = sorted(kin_cues + cues)
    if scene.get("fx_user") and not fx:  # 🔇 บอสเลือก "ไม่มีเอฟเฟกต์" = ฉากนี้ไม่มีเสียงเอฟเฟกต์เลย (รวมเสียงตึ้ง/ฟิ้วอัตโนมัติ)
        cues = []
    pro = bool((brand or {}).get("sfx_pro")) and not scene.get("fx_user")  # 🎬 คลิปยาว: เสียงชุดใหม่ ฉากละไม่เกินเสียงเดียว เฉพาะฉากที่จัดคิวไว้
    if pro:
        import sfxpro as SP
        cues = SP.one(cues) if scene.get("_fx1") else []
    if scene.get("_noheavy"):  # 🔇 ลดเสียงตึ้ง: ฉากนี้ไม่ตึ้ง (ฉากใกล้ๆ ตึ้งไปแล้ว)
        cues = [c for c in cues if c[1] not in HEAVY]
    if cues and (brand or {}).get("sfx_calm", True):  # ไม่ให้เสียงเอฟเฟกต์ถี่ยิบในฉากเดียว (ห่างกัน ≥0.6 วิ · ไม่เกิน 3 เสียง)
        keep, last = [], -9.0
        for c in cues:
            if c[0] - last >= 0.6 or str(c[1]).startswith("lib:"):
                keep.append(c); last = c[0]
        cues = keep[:3] + [c for c in keep[3:] if str(c[1]).startswith("lib:")]
    brand = brand or {}
    text = (brand.get("text") or "").strip() if extras and not toon and not hyb else ""  # การ์ตูน/ผสม: มุมซ้ายบนเป็นป้ายหัวข้อ
    logo = brand.get("logo") if extras and not toon and not hyb else None
    hyb_m = None
    if hyb:
        import cartoon as CT
        import mascot as MS
        dr_ = G._Draw(ass, 0, D)
        n_ = int(scene.get("_n") or 0)
        if not scene.get("_fast") and (i == 0 or (n_ > 2 and i == n_ - 1)):  # ป้ายหัวข้อ (WAIT WHAT!/STORY/NO WAY!) เฉพาะฉากเปิด+ฉากจบ — เดิมขึ้นทุกฉาก บอสว่าดูเก่า/รก (จุดสำคัญใช้ "หัวข้อเด้ง" แทน)
            CT.draw_label(dr_, scene, i, W, H, D, sty["mood"], scene.get("_title", ""), n_)
        pack = brand.get("mascot_pack") or {}
        mp = MS.pick(pack, sty["mood"], i) if pack and hyb_msc else None
        if mp is not None:
            try:
                hyb_m = CT.hybrid_mascot(mp, W, H, D, narr, lead, workdir, i)
                CT.draw_icon(dr_, hyb_m[3], hyb_m[4], sty["mood"], D)
            except Exception as e:
                print("ทำมาสคอตแบบผสมไม่ได้:", str(e)[-200:])
    if text:
        ass.brand(text, D, x=(40 + 96 + 18) if logo else 40)
    if extras and subtitles and narr and scene.get("narration") and not toon:  # การ์ตูน: ซับอยู่ในแถบล่างแล้ว
        if not scene.get("_boss"):
            put_subs(ass)
    if extras and (scene.get("_hooktext") or scene.get("_nums")):  # ⚡ ประโยคฮุกช่วงเปิด · ตัวเลขเด้งตอนพูดถึง
        import shortfx as SX
        if scene.get("_hooktext"):
            SX.hook_text(ass, *scene["_hooktext"], W, H, D)
        for nm_, un_, a_, b_ in scene.get("_nums") or []:
            SX.number_pop(ass, nm_, un_, a_, b_, W, H)
    if ass.write(workdir / f"text_{i}.ass"):
        vf.append(P.ass_filter(f"text_{i}.ass"))

    inputs = (["-stream_loop", "-1", "-t", f"{D:.3f}", "-i", str(img)] if video  # วิดีโอสั้นกว่าฉาก → วนซ้ำ
              else ["-t", f"{D:.3f}", "-i", str(deep[0].resolve())] if deep.get(0)
              else ["-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", str(img)])
    parts, n_in = [], 1
    for k_, (nm_, dk) in enumerate(shots or []):
        if k_:
            inputs += ["-i", str(deep[k_].resolve())] if deep.get(k_) else ["-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", str(img.parent / nm_)]
            n_in += 1
    if narr and not novoice:
        inputs += ["-i", str(narr)]; ia = n_in; n_in += 1
    else:
        inputs += ["-f", "lavfi", "-t", f"{D:.3f}", "-i", "anullsrc=r=44100:cl=stereo"]; ia = n_in; n_in += 1
    if logo:
        inputs += ["-loop", "1", "-i", str(logo)]; il = n_in; n_in += 1
        parts.append(motion)
        parts.append(f"[mv]{','.join(vf)}[pre]")
        parts.append(f"[{il}:v]scale=-2:{96 if vertical else 80},format=rgba[lg]")
        parts.append(f"[pre][lg]overlay=40:{'H*0.075-20' if vertical else '40'}:shortest=1,format=yuv420p[v]")
    else:
        parts.append(motion)
        parts.append(f"[mv]{','.join(vf)},format=yuv420p[v]")
    if stand or big:  # เงาดำไล่จางใต้ซับ (ไม่ใช่กล่องทึบ) = พื้นให้มาสคอตยืน · ใส่ก่อนตัวหนังสือ
        gh = int(H * (0.22 if stand else 0.542))
        gp = workdir / f"standgrad_{W}x{gh}.png"
        if not gp.exists():
            from PIL import Image
            col = Image.new("L", (1, gh))
            for y_ in range(gh):
                col.putpixel((0, y_), int(min(1.0, y_ / (gh * 0.55)) ** 1.4 * 175) if stand else int(min(1.0, y_ / (H * 0.177)) ** 1.3 * 255))
            g_ = Image.new("RGBA", (W, gh), (10, 10, 16, 0) if stand else (10, 14, 40, 0))
            g_.putalpha(col.resize((W, gh)))
            g_.save(gp)
        inputs += ["-loop", "1", "-t", f"{D:.3f}", "-i", str(gp)]; ig = n_in; n_in += 1
        parts[parts.index(motion)] = motion.replace("[mv]", "[mv_]")
        up_ = 0
        if big and not anim and not ed:  # ครึ่งล่างโดนมาสคอตบัง → เลื่อนภาพขึ้นไปอยู่กลางส่วนที่มองเห็น (ภาพเต็มจอเลื่อนน้อย กันหัวคนหลุด)
            up_ = int(H * (0.06 if frame == "full" and full_frame_ok(img, W, H) else 0.15)) // 2 * 2
        parts.insert(parts.index(motion.replace("[mv]", "[mv_]")) + 1,
                     (f"[mv_]crop={W}:{H - up_}:0:{up_},pad={W}:{H}:0:0,setsar=1[mvu];" if up_ else "[mv_]null[mvu];")
                     + f"[{ig}:v]format=rgba[gr];[mvu][gr]overlay=0:{int(H * 0.635) if stand else H - gh}:format=auto[mv]")
    gb = getattr(ass, "blur", None)
    if gb:  # 🪟 กระจกฝ้า: เบลอเฉพาะภาพหลังการ์ด (มุมมน) ตอนกราฟิกขึ้น
        bx, by, bw, bh, br, bt0, bt1 = [float(v) for v in gb]
        bx, by, bw, bh = int(max(0, bx)), int(max(0, by)), int(min(W - max(0, bx), bw)) // 2 * 2, int(min(H - max(0, by), bh)) // 2 * 2
        mp = workdir / f"glassmask_{bw}x{bh}_{int(br)}.png"
        if not mp.exists():
            from PIL import Image, ImageDraw
            m_ = Image.new("L", (bw, bh), 0)
            ImageDraw.Draw(m_).rounded_rectangle([0, 0, bw - 1, bh - 1], radius=int(br), fill=255)
            m_.save(mp)
        inputs += ["-loop", "1", "-t", f"{D:.3f}", "-i", str(mp)]; im_ = n_in; n_in += 1
        parts[parts.index(motion)] = motion.replace("[mv]", "[mvg]")
        parts.insert(parts.index(motion.replace("[mv]", "[mvg]")) + 1,
                     f"[mvg]split[gbase][gsrc];[gsrc]crop={bw}:{bh}:{bx}:{by},boxblur=24:3,eq=brightness=0.04,format=rgba[gbl];"
                     f"[{im_}:v]format=gray,scale={bw}:{bh}[gm];[gbl][gm]alphamerge,fade=t=in:st={bt0:.2f}:d=0.22:alpha=1[gcard];"
                     f"[gbase][gcard]overlay={bx}:{by}:enable='between(t,{bt0:.2f},{bt1:.2f})':format=auto[mv]")
    msc = None
    if extras and m_here and not toon and not hyb and brand.get("mascot_pack") and "*" not in brand["mascot_pack"]:  # ชุดมาสคอต: ท่าตามอารมณ์ฉาก โผล่ที่มุมจอทุกฉาก
        import mascot as MS
        msc = MS.pick(brand["mascot_pack"], sty["mood"], i)
    msc_clip = None
    if msc is not None:  # มาสคอตประจำฉาก: ขยับปากตามเสียง + กะพริบตา (ถ้าชุดมี _talk/_blink) + เด้งเบาๆ
        pos = brand.get("mascot_pos", "top_right")
        try:
            import cartoon as CT
            from PIL import Image
            if stand:  # ยืนบนเงาซับ: เท้า (ขอบที่ถูกตัด) จมในเงาเข้ม ไม่ลอย
                mw = int(W * 0.28)
                with Image.open(msc) as im0:
                    mh = int(im0.height * mw / im0.width)
                msc_clip, pad = CT._mascot_clip(Path(msc), mw, D, narr, lead, workdir, i)
                xm, ym = int(W * 0.025) - pad, int(H * 0.775) - mh - pad
            else:
                mh, bx, by = MS._box(W, H, pos)
                mh = int(mh * 1.5)  # ใหญ่ขึ้น ให้เห็นปากขยับชัด
                with Image.open(msc) as im0:
                    mw = max(2, int(im0.width * mh / im0.height))
                msc_clip, pad = CT._mascot_clip(Path(msc), mw, D, narr, lead, workdir, i)
                m_ = int(W * 0.03)
                xm = (W - mw - m_ if bx < 0 else bx) - pad
                ym = (by - (mh - MS._box(W, H, pos)[0]) if pos != "top_right" else by) - pad
            inputs += ["-i", str(msc_clip)]; im_ = n_in; n_in += 1
            last = parts[-1]
            parts[-1] = last[:last.rindex("[v]")] + "[v0]"
            yexp = f"'{ym}+({H}-{ym})*pow(max(0\\,1-t/0.45)\\,2)'" if m_end else str(ym)  # ท้ายคลิป: เด้งขึ้นจากขอบล่าง
            parts.append(f"[{im_}:v]format=rgba[msc];[v0][msc]overlay={xm}:{yexp}:eof_action=repeat:format=auto,format=yuv420p[v]")
        except Exception as e:  # ทำท่าขยับไม่ได้ → ภาพนิ่งแบบเดิม
            print("มาสคอตขยับปากไม่ได้ ใช้ภาพนิ่ง:", str(e)[-200:])
            msc_clip = None
            mf, mxy = MS.scene_overlay(msc, W, H, pos, i)
            inputs += ["-loop", "1", "-t", f"{D:.3f}", "-i", str(msc)]; im_ = n_in; n_in += 1
            last = parts[-1]
            parts[-1] = last[:last.rindex("[v]")] + "[v0]"
            parts.append(f"[{im_}:v]{mf}[msc];[v0][msc]overlay={mxy}:shortest=1:format=auto,format=yuv420p[v]")
    if hyb_m is not None:  # มาสคอตขยับ (คลิปพื้นใส) มุมซ้ายล่าง
        inputs += ["-i", str(hyb_m[0])]; ih = n_in; n_in += 1
        last = parts[-1]
        parts[-1] = last[:last.rindex("[v]")] + "[vh]"
        parts.append(f"[{ih}:v]format=rgba[hm];[vh][hm]overlay={hyb_m[1]}:{hyb_m[2]}:eof_action=repeat:format=auto,format=yuv420p[v]")
    if pcard is not None and studio:  # ฉากสตูดิโอ: สินค้าวางบนแท่น + แถบแสงวิ่งผ่าน + กล้องค่อยๆ ซูมเข้า
        import product as PR
        bw, bh = (int(W * 0.36), int(H * 0.17)) if has_g else (int(W * 0.58), int(H * 0.36))
        band = workdir / "shine_band.png"
        if not band.exists():
            PR.shine_band(band)
        inputs += ["-loop", "1", "-t", f"{D:.3f}", "-i", str(pcard)]; ip = n_in; n_in += 1
        inputs += ["-loop", "1", "-t", f"{D:.3f}", "-i", str(band)]; ib = n_in; n_in += 1
        floor_y = H * PR.STUDIO_TOP + H * 0.012
        parts[parts.index(motion)] = motion.replace("[mv]", "[mv0]")
        parts.insert(parts.index(motion.replace("[mv]", "[mv0]")) + 1,
                     # แถบแสง: วางทับสินค้าแล้วใช้รูปร่างสินค้าเป็นหน้ากาก → แสงวิ่งผ่านเฉพาะตัวสินค้า (เร็วกว่า geq มาก)
                     f"[{ip}:v]scale={bw}:{bh}:force_original_aspect_ratio=decrease,format=rgba,split[pa][pb];"
                     f"[pb]alphaextract[pm];"
                     f"[{ib}:v]format=rgba,scale=-1:{bh * 2}[bd];"
                     f"[pa][bd]overlay=x='-overlay_w+mod(t+{i * 0.7:.1f},3.2)/1.3*(main_w+overlay_w)':y=-{bh // 2}:"
                     f"format=auto[ps];[ps][pm]alphamerge,fade=in:st=0:d=0.3:alpha=1[pc];"
                     f"[mv0][pc]overlay=x=(W-w)/2:y='{floor_y:.0f}-h+max(0,0.35-t)*260':format=auto,"
                     f"zoompan=z='min(1+0.0011*on,1.14)':x='iw/2-(iw/zoom/2)':y='ih*0.45-(ih/zoom*0.45)':"
                     f"d=1:s={W}x{H}:fps=30[mv]")
    elif pcard is not None:  # รูปสินค้าลอยขึ้นมา โยกเบาๆ อยู่ใต้ตัวหนังสือ (ก่อนวาดซับ/กราฟิก)
        inputs += ["-loop", "1", "-t", f"{D:.3f}", "-i", str(pcard)]; ip = n_in; n_in += 1
        cw = int(W * (0.34 if has_g else 0.62))
        cy = H * (0.40 if has_g else 0.52)
        parts[parts.index(motion)] = motion.replace("[mv]", "[mv0]")
        parts.insert(parts.index(motion.replace("[mv]", "[mv0]")) + 1,
                     f"[{ip}:v]scale={cw}:-1,format=rgba,"
                     f"rotate='{(-1) ** i * 0.05:.3f}+0.035*sin(t*1.7)':c=none:ow=rotw(0.09):oh=roth(0.09),"
                     f"fade=in:st=0.1:d=0.35:alpha=1[pc];"
                     f"[mv0][pc]overlay=x='(W-w)/2+{0 if has_g else ((i % 3) - 1) * W * 0.08:.0f}+10*cos(t*1.3)':"
                     f"y='{cy:.0f}-h/2+14*sin(t*2.1)+max(0,0.45-t)*500':"
                     f"eof_action=pass:format=auto[mv]")
    norm = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    d = int(lead * 1000)
    delay = f",adelay={d}|{d}" if narr else ""
    bed = None
    amb = scene.get("amb") or ""
    if amb and not ((brand or {}).get("amb_bed") or scene.get("amb_user")):
        amb = ""  # ปิดเสียงคลอทั้งฉากเป็นค่าเริ่มต้น — เปิดได้ในหน้าตรวจบท หรือเลือกเองรายฉาก
    if ambience and amb:  # เสียงบรรยากาศเบาๆ คลอทั้งฉาก
        try:
            if amb.startswith("file:") and sound_dir:
                f = sound_dir / amb[5:]
                bed = (f, 0.3) if f.is_file() else None
            elif amb.startswith("lib:"):  # บรรยากาศจากคลังเสียงของบอส (ปรับความดังไว้ -24 LUFS แล้ว)
                import sfxlib as SL
                f = SL.path(amb) if (brand or {}).get("sfx_lib", True) or scene.get("amb_user") else None
                bed = (f, 0.55 if not scene.get("pause") else 0.4) if f else None
            else:
                f = G.make_amb(workdir, amb)
                vol = 0.2 if scene.get("pause") else 0.3  # เบาๆ คลอใต้เสียงพากย์ (เดิมดังไป ฟังแล้วรำคาญ)
                if amb in HARSH_AMB:
                    vol *= 0.6
                bed = (f, vol) if f else None
        except Exception as e:
            print("ทำเสียงบรรยากาศไม่ได้:", str(e)[-200:])
    sounds = {}
    if (sfx or ambience) and cues:
        try:
            sounds = G.make_sfx(workdir)
        except Exception as e:
            print("ทำเสียงเอฟเฟกต์กราฟิกไม่ได้:", str(e)[-200:])
    if not sfx:  # ปิดเสียงเอฟเฟกต์กราฟิก → เหลือเฉพาะเสียงประกอบที่ AI เลือก
        cues = [c for c in cues if c[1] == fx]
    if cues:  # 🔊 คลังเสียงของบอส: เสียงที่เลือกเอง (lib:) + ใช้ไฟล์จริงแทนเสียงสังเคราะห์ (ฟิ้ว ตึ้ง ไต่ขึ้น …)
        import sfxlib as SL
        use_lib = (brand or {}).get("sfx_lib", True)
        if not use_lib and not scene.get("fx_user"):  # ปิด "ใช้ชุดเสียงของฉัน" → ไม่ใช้เสียงคลังที่ AI เลือก
            cues = [c for c in cues if not c[1].startswith("lib:")]
        for _, nm in cues:
            if pro and (got := SP.pick(nm, i)):
                sounds[nm] = got
                continue
            if nm in sounds and not (use_lib and nm in SUB_LIB):
                continue
            f = SL.path(nm) if nm.startswith("lib:") else (SL.substitute(nm, i) if use_lib and nm in SUB_LIB else None)
            if f and nm.startswith("lib:") and not scene.get("fx_user") and not SL._ok_auto(f):
                f = None  # 🚫 เสียงต้องห้าม (trailer-hit) ที่ AI เคยเลือกไว้ในงานเก่า → ไม่เล่น
            if f:
                sounds[nm] = (f, LIB_VOL.get(nm, 0.4))
        cues = [c for c in cues if c[1] in sounds]
    if (sounds and cues) or bed:  # มีชุดเสียงแต่ไม่มีจุดเล่นสักจุด (เสียงถูกกรองออกหมด) = ไม่ต้องผสม (amix inputs=0 พัง → ฉากหลุดตัวหนังสือ)
        # เสียงเอฟเฟกต์เบาๆ ตามจังหวะกราฟิก — ทุกเส้น apad ยาวไม่จำกัด ให้ amix หารเท่ากันตลอด แล้วคูณกลับ
        idx = {}
        labels = []
        if sounds:
            for name in dict.fromkeys(n for _, n in cues):
                inputs += [*(["-ss", "0.22"] if pro and name == "whoosh" else []), "-i", str(sounds[name][0])]; idx[name] = n_in; n_in += 1
            for k, (t, name) in enumerate(cues):
                ms = int(t * 1000)
                parts.append(f"[{idx[name]}:a]{norm},volume={sounds[name][1]:.2f},adelay={ms}|{ms},apad[fx{k}]")
                labels.append(f"[fx{k}]")
        if bed:
            inputs += ["-stream_loop", "-1", "-i", str(bed[0])]
            parts.append(f"[{n_in}:a]{norm},atrim=0:{D:.3f},volume={bed[1]:.2f},"
                         f"afade=t=in:st=0:d=0.5,afade=t=out:st={max(0, D - 0.5):.3f}:d=0.5,apad[bed]")
            n_in += 1
            labels.append("[bed]")
        m = len(labels)
        # 🔊 เสียงพากย์ต้องเด่นกว่าเอฟเฟกต์เสมอ: เอฟเฟกต์+เสียงบรรยากาศถูกกดลงตอนมีเสียงพูด (≈ -7 dB) + จำกัดจุดพีค
        parts.append(f"[{ia}:a]{norm}{delay},apad,asplit=2[nar][key]")
        parts.append(f"{''.join(labels)}amix=inputs={m}:duration=first:dropout_transition=0,"
                     f"volume={m},atrim=0:{D:.3f}[fxb]")
        parts.append(f"[fxb][key]sidechaincompress=threshold={FX_DUCK_THR}:ratio=4:attack=8:release=300:makeup=1,"
                     f"alimiter=limit=0.25:level=disabled[fxd]")
        parts.append(f"[nar][fxd]amix=inputs=2:duration=first:dropout_transition=0,"
                     f"volume=2,atrim=0:{D:.3f}[a]")
    else:
        parts.append(f"[{ia}:a]{norm}{delay},apad,atrim=0:{D:.3f}[a]")
    P.run(["ffmpeg", "-y", "-hide_banner", *inputs, "-filter_complex", ";".join(parts),
           "-map", "[v]", "-map", "[a]", "-t", f"{D:.3f}", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "21", "-r", "30", "-video_track_timescale", "90000",
           "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", out.name], cwd=workdir)
    if hyb_m is not None:
        Path(hyb_m[0]).unlink(missing_ok=True)  # คลิปมาสคอต (ใหญ่) ใช้เสร็จแล้วลบ
    if msc_clip is not None:
        Path(msc_clip).unlink(missing_ok=True)
    return D


XF_TYPES = {  # 🎞 ทรานซิชันที่บอสเลือกเองได้ในหน้าตัดต่อ (ชื่อในโปรแกรม → ชื่อใน ffmpeg xfade)
    "cut": "cut", "fade": "fade", "fadeblack": "fadeblack", "fadewhite": "fadewhite", "blur": "hblur",
    "zoom": "zoom", "whip": "smoothleft", "slide": "slideleft", "up": "slideup", "circle": "circleopen",
    "wipe": "diagtl", "squeeze": "squeezeh"}
XF_SPEEDS = (0.25, 0.35, 0.7)
_XF_HAVE: list = []


def _xf_name(tr: str) -> str:
    """ชื่อทรานซิชันที่ ffmpeg เครื่องนี้มีจริง (ไม่มี → Dissolve) — ทรานซิชันเดียวพัง ไม่ให้ทั้งคลิปกลายเป็นตัดฉับ"""
    if not _XF_HAVE:
        import subprocess
        try:
            r = subprocess.run(["ffmpeg", "-hide_banner", "-h", "filter=xfade"], capture_output=True, text=True, timeout=20)
            _XF_HAVE.append(set(re.findall(r"^\s+(\w+)\s", r.stdout, re.M)))
        except Exception:
            _XF_HAVE.append(set())
    have = _XF_HAVE[0]
    name = XF_TYPES.get(tr, tr)
    return name if name in ("cut", "zoom") or not have or name in have else "fade"


def _tr_parts(t) -> tuple[str, float, float]:
    """ทรานซิชันหนึ่งรอยต่อ: ชื่อ | (ชื่อ, ความยาว, ช่วงซ้อน) → (ชื่อ ffmpeg, ความยาวที่ผสมภาพ, ช่วงที่ฉากซ้อนกัน)"""
    if isinstance(t, (list, tuple)):
        name, dur, pad = (list(t) + [None, None])[:3]
    else:
        name, dur, pad = t, None, None
    pad = float(pad or XF)
    name = _xf_name(name or TRANSITIONS[0])
    dur = 0.04 if name == "cut" else min(pad, float(dur or XF))
    return name, dur, pad


def join_xfade(files: list[Path], durs: list[float], out: Path, workdir: Path,
               trans: list | None = None, keys: list[str] | None = None, gcache: Path | None = None, loud: bool = True) -> None:
    """ต่อฉากด้วยทรานซิชัน (ถ้าไม่ได้ ใช้ต่อธรรมดา) — คลิปยาวหลายสิบฉาก: ต่อทีละชุด 20 ฉาก แล้วต่อชุดเข้าด้วยกัน
    (เปิดทุกฉากพร้อมกันใน ffmpeg ตัวเดียว หน่วยความจำไม่พอ)
    trans[k] = ทรานซิชันเข้าฉาก k: ชื่อ หรือ (ชื่อ, ความยาว, ช่วงซ้อน) — ฉาก k-1 ต้องยาวเกินช่องไว้เท่าช่วงซ้อน
    keys + gcache = ⚡ จำชุดฉากที่ต่อแล้ว: แก้ฉากเดียว → ต่อใหม่แค่ชุดนั้น (20 ฉาก) ชุดอื่นใช้ของเดิม แล้วต่อชุดแบบไม่แปลงภาพใหม่"""
    if len(files) > 24:
        import hashlib
        import shutil as _sh
        groups, used, reuse = [], set(), 0
        for g, a in enumerate(range(0, len(files), 20)):
            gf = workdir / f"group_{g:02}.mp4"
            gk = ""
            if gcache and keys and len(keys) == len(files) and all(keys[a:a + 20]):
                gk = hashlib.sha1(json.dumps([keys[a:a + 20], [round(float(x), 3) for x in durs[a:a + 20]],
                                              [str(t) for t in (trans or [])[a:a + 20]], a == 0, "g1"]).encode()).hexdigest()[:20]
                used.add(gk)
                if (gcache / f"{gk}.mp4").is_file():
                    _sh.copy(gcache / f"{gk}.mp4", gf)
                    groups.append(gf)
                    reuse += 1
                    continue
            _join_xfade(files[a:a + 20], durs[a:a + 20], gf, workdir, (trans or [])[a:a + 20] or None)
            groups.append(gf)
            if gk:
                try:
                    gcache.mkdir(parents=True, exist_ok=True)
                    _sh.copy(gf, gcache / f"{gk}.mp4")
                except Exception as e:
                    print("เก็บชุดฉากไว้ใช้ซ้ำไม่ได้:", str(e)[-120:])
        if gcache and gcache.is_dir() and used:
            for f in gcache.glob("*.mp4"):
                if f.stem not in used:
                    f.unlink(missing_ok=True)
        print(f"⏱ ⚡ ต่อฉากเป็น {len(groups)} ชุด · ใช้ชุดเดิมที่ไม่ได้แก้ {reuse} ชุด")
        # ต่อชุดฉากแบบแปลงใหม่ทั้งไฟล์ (เดิมต่อตรงๆ ไม่แปลง → CapCut มือถือค้างตรงรอยต่อทุก 20 ฉาก) · ช้าขึ้น ~1 นาทีต่อคลิป 15 นาที
        P.concat(groups, out, workdir, loud=loud)
        return
    _join_xfade(files, durs, out, workdir, trans)


def _join_xfade(files: list[Path], durs: list[float], out: Path, workdir: Path,
                trans: list | None = None) -> None:
    if len(files) == 1:
        P.concat(files, out, workdir)
        return
    inputs, parts = [], []
    for f in files:
        inputs += ["-i", f.name]
    tps = [_tr_parts(trans[k] if trans and k < len(trans) and trans[k] else TRANSITIONS[(k - 1) % len(TRANSITIONS)])
           for k in range(len(files))]
    vin = [f"[{k}:v]" for k in range(len(files))]
    for k in range(1, len(files)):
        if tps[k][0] == "zoom":  # 🔍 ซูมเข้า: ฉากก่อนหน้าพุ่งซูมเข้าช่วงท้าย แล้วจางซ้อนเข้าฉากใหม่ (xfade zoomin ของ ffmpeg ซูมจนเป็นสีเทา)
            try:
                pr = P.probe(workdir / files[k - 1].name)
                w, h, d0 = int(pr["width"]), int(pr["height"]), float(durs[k - 1])
                t0, pad = d0 - tps[k][2], tps[k][2]
                parts.append(f"{vin[k - 1]}scale=w='trunc(iw*(1+0.7*pow(max(0,(t-{t0:.3f})/{pad:.3f}),2))/2)*2':h=-2:eval=frame,"
                             f"crop={w}:{h},setsar=1[z{k - 1}]")
                vin[k - 1] = f"[z{k - 1}]"
            except Exception as e:
                print("เตรียมซูมเข้าไม่ได้ ใช้จางซ้อนแทน:", str(e)[-120:])
    vlast, alast, off = vin[0], "[0:a]", 0.0
    for k in range(1, len(files)):
        tr, dur, pad = tps[k]
        off += durs[k - 1] - pad
        if tr == "cut":  # ตัดฉับ (ภาพเดิมเปลี่ยนมุม) — เวลาฉากเท่าเดิม แค่ไม่ผสมภาพ
            parts.append(f"{vlast}{vin[k]}xfade=transition=fade:duration=0.04:offset={off:.3f}[v{k}]")
        else:
            parts.append(f"{vlast}{vin[k]}xfade=transition={'fade' if tr == 'zoom' else tr}:duration={dur:.3f}:offset={off:.3f}[v{k}]")
        parts.append(f"{alast}[{k}:a]acrossfade=d={pad:.3f}[a{k}]")
        vlast, alast = f"[v{k}]", f"[a{k}]"
    try:
        P.run(["ffmpeg", "-y", "-hide_banner", *inputs, "-filter_complex", ";".join(parts),
               "-map", vlast, "-map", alast, "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
               "-pix_fmt", "yuv420p", *P.EDIT_FRIENDLY, "-r", "30", "-video_track_timescale", "90000", "-c:a", "aac", "-b:a", "160k",
               "-ar", "44100", "-ac", "2", "-movflags", "+faststart", str(out.resolve())], cwd=workdir)
    except RuntimeError as e:
        print("ทรานซิชันไม่สำเร็จ ต่อแบบธรรมดาแทน:", str(e)[-200:])
        P.concat(files, out, workdir)


def ai_animate(scenes: list[dict], scene_dir: Path, progress) -> dict:
    """🤖 ให้ AI (การ์ดจอ) ขยับภาพนิ่งทุกฉากให้เป็นวิดีโอสั้น วนลูปได้ — เก็บไว้ใช้ซ้ำตอนตัดต่อใหม่
    คืน {ลำดับฉาก: ไฟล์วิดีโอ}  ทำไม่ได้ → ฉากนั้นใช้ภาพนิ่ง + กล้องตามอารมณ์แทน"""
    import motion as MO
    if not MO.ai_available():
        P.TTS_NOTES.append("ไม่พบการ์ดจอ NVIDIA — ข้าม AI ขยับภาพ ใช้กล้องเคลื่อนตามอารมณ์ฉากแทน")
        return {}
    todo = [(i, s) for i, s in enumerate(scenes)
            if s.get("img") and not is_video(s["img"]) and not s["img"].startswith("anim_")]
    out, fails = {}, 0
    strength = {"calm": "soft", "sad": "soft", "info": "soft", "exciting": "strong", "shock": "strong"}
    try:
        for k, (i, s) in enumerate(todo):
            src = scene_dir / s["img"]
            mv = scene_dir / f"{src.stem}_aimove_{s.get('mood', 'calm')}.mp4"
            if not mv.exists():
                def prog(m, k=k, i=i):
                    progress(30, f"🤖 AI ขยับภาพฉากที่ {i + 1} ({k + 1}/{len(todo)}): {m}")
                try:
                    img, (w, h) = MO.load(src, "original")
                    MO.ai_video(img, mv, w, h, 3.0, strength.get(s.get("mood"), "normal"), True, prog)
                except Exception as e:
                    fails += 1
                    mv.unlink(missing_ok=True)
                    print(f"AI ขยับภาพฉาก {i + 1} ไม่สำเร็จ:", str(e)[-300:])
                    if fails >= 2 and not out:  # พังติดกัน (การ์ดจอ/หน่วยความจำ) → เลิกลอง
                        break
                    continue
            out[i] = mv
    finally:
        MO.release_ai()  # คืนการ์ดจอให้ขั้นตัดต่อ
    if fails:
        P.TTS_NOTES.append(f"AI ขยับภาพไม่สำเร็จ {fails} ฉาก — ฉากเหล่านั้นใช้กล้องเคลื่อนตามอารมณ์แทน")
    return out


def _sha(*parts) -> str:
    import hashlib
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _file_sig(f) -> str:
    """ลายเซ็นไฟล์จากเนื้อไฟล์ (ไม่ใช้เวลาแก้ไข — คัดลอกจากแคชแล้วเวลาเปลี่ยน แต่เนื้อเหมือนเดิม)"""
    import hashlib
    try:
        p = Path(f)
        if p.stat().st_size <= 30_000_000:
            return hashlib.sha1(p.read_bytes()).hexdigest()[:16]
        st = p.stat()
        return f"{p.name}:{st.st_size}:{int(st.st_mtime)}"
    except Exception:
        return str(f)


def _scene_key(sc, i, src, narr, *opts) -> str:
    keep = {k: v for k, v in sc.items() if k not in ("t", "options", "fit", "img_locked", "tr", "trd", "opt_match", "checked", "unsure", "why", "fit10")}  # รอยต่อเปลี่ยน ≠ ทำฉากใหม่
    return _sha(keep, i, _file_sig(src), _file_sig(narr) if narr else "", opts, RENDER_VERSION)


RENDER_VERSION = 5  # เปลี่ยนเมื่อแก้หน้าตาฉาก → ของในแคชเก่าใช้ไม่ได้


def _backup(src: Path, safe: Path | None) -> None:
    """สำรองแคชไป Google Drive (Colab) — Colab ตัดเครื่อง/รีสตาร์ต แคชบนดิสก์เครื่องหาย แต่ใน Drive ยังอยู่ → กดสร้างใหม่ทำต่อจากฉากที่ค้าง"""
    if safe is None:
        return
    try:
        safe.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, safe / src.name)
    except Exception as e:
        print("สำรองแคชไป Drive ไม่ได้ (ไม่เป็นไร):", str(e)[:120])


def _restore(cache: Path, safe: Path | None) -> int:
    """ดึงแคชที่สำรองไว้ใน Drive กลับมาดิสก์เครื่อง (เฉพาะไฟล์ที่ยังไม่มี)"""
    if safe is None or not safe.is_dir():
        return 0
    got = 0
    cache.mkdir(parents=True, exist_ok=True)
    for f in safe.glob("*"):
        try:
            if f.is_file() and not (cache / f.name).exists():
                shutil.copy(f, cache / f.name)
                got += 1
        except Exception:
            pass
    return got


def _drop_acted(cache: Path) -> int:
    """เสียงที่เคยพากย์แบบสั่งอารมณ์ (เช้า 2 ม.ค. 70 บอสไม่เอา "เวอร์/แหลม") → พักไว้ ให้พากย์ใหม่เป็นเสียงคนพูดทั้งคลิป"""
    mark, n = cache / "direct.txt", 0
    if mark.exists():
        for f in list(cache.glob("narr_*.mp3")):
            f.replace(f.with_name("acted_" + f.name))
            n += 1
        mark.unlink(missing_ok=True)
    return n


def _tts_cached(texts, workdir, cache, voice, rate, tone, progress, safe=None):
    """เสียงพากย์แคชต่อท่อน: กดสร้างใหม่/แก้บางฉาก → สร้างเสียงเฉพาะท่อนที่เปลี่ยน (ประหยัดโควตาเสียง Gemini มาก)
    เก็บแคชเฉพาะรอบที่ได้เสียงที่เลือกจริง (ถ้าถอยไปใช้เสียงสำรอง ไม่เก็บ — รอบหน้าจะได้ลองเสียงจริงอีก)"""
    import breath as BR
    fake: set = set()  # ท่อนที่ได้เสียงสำรอง (ไม่ใช่ Paxa) — ไม่ลบเสียงหายใจ
    extra = ("paxa-atempo",) if str(voice).startswith("paxa:") else ()  # เสียง Paxa รุ่นเก่า (เร่งในตัว เสียงแหลม) ไม่ใช้ซ้ำ
    # ท่อนที่มีคำอังกฤษ: เสียงเก่าอาจอ่านเพี้ยน (ก่อนมีคำอ่านไทย) → ไม่ใช้แคชเดิม
    import voice as V
    def _old(t, raw=False):  # คีย์ก่อนเรียนคำอ่านใหม่รอบนี้ / คีย์ตอนคำอ่านยังมีขีดคั่น
        sp = V.speakable(t, legacy=True, raw=raw)
        same = re.sub(r"\s+", " ", sp).strip() == re.sub(r"\s+", " ", t).strip()
        return _sha(t if same else sp, voice, rate, tone, *extra)
    was = [[_old(t), _old(t, True)] if t else [] for t in texts]
    V.prepare(texts)  # 🗣 เรียนคำอ่าน (อังกฤษ + คำเสี่ยงไทย) ก่อนคิดคีย์แคช — คีย์ตรงกับเสียงที่พากย์จริง ไม่พากย์ซ้ำ
    def _k(t):  # คำอ่านเปลี่ยน → พากย์ใหม่เฉพาะท่อนนั้น · ท่อนที่คำอ่านไม่ต่างจากบท ใช้แคชเดิมได้ (ไม่เปลืองโควตา)
        sp = V.speakable(t, legacy=True)  # คีย์แบบเดิม: แก้ระยะเว้นวรรคแล้วเสียงเก่ายังใช้ได้ (ไม่พากย์ Paxa ใหม่)
        same = re.sub(r"\s+", " ", sp).strip() == re.sub(r"\s+", " ", t).strip()
        return _sha(t if same else sp, voice, rate, tone, *extra)
    keys = [_k(t) if t else "" for t in texts]
    for t, k, w in zip(texts, keys, was):  # โปรแกรมเพิ่งเรียนคำอ่านใหม่เอง → ฉากที่พากย์แล้วใช้เสียงเดิม ไม่พากย์ใหม่เงียบๆ (เปลือง Paxa · เสียงสลับ)
        if t and not (cache / f"narr_{k}.mp3").exists():
            f = next((cache / f"narr_{q}.mp3" for q in (*w, _old(t, True)) if (cache / f"narr_{q}.mp3").exists()), None)
            if f:
                shutil.copy(f, cache / f"narr_{k}.mp3")
    outs: list = [None] * len(texts)
    todo = []
    for i, (t, k) in enumerate(zip(texts, keys)):
        hit = cache / f"narr_{k}.mp3"
        if t and hit.exists():
            outs[i] = workdir / f"narr_{i:03}.mp3"
            shutil.copy(hit, outs[i])
        else:
            todo.append(i)
    import sayname as SN
    tried: dict = {}
    if any(texts[i] for i in todo):
        # 🗣 ชื่อใหม่: ลองอ่านสั้นๆ ก่อนพากย์จริง (เฉพาะประโยคที่ต้องพากย์ใหม่ · เพดาน 45 วิ/500 ตัวอักษร · จำไว้ใช้ทุกคลิป)
        tried = SN.before([texts[i] for i in todo if texts[i]], voice, workdir, progress=lambda m: progress(1, m))
        before = len(P.TTS_NOTES)
        sub = P.tts_all([texts[i] if i in todo else "" for i in range(len(texts))], workdir, voice, rate, tone,
                        progress, total=30)
        for i in todo:
            outs[i] = sub[i]
        # เก็บแคชทุกท่อนที่ได้ "เสียงที่เลือก" จริง (เดิม: มีท่อนเดียวพลาด → ไม่เก็บสักท่อน
        # กดสร้างใหม่ทีไรเสียค่าเสียง Paxa ทั้งคลิปใหม่หมด)
        used = list(P.LAST_TTS_USED) if len(P.LAST_TTS_USED) == len(texts) else None
        if used is not None or len(P.TTS_NOTES) == before:
            cache.mkdir(parents=True, exist_ok=True)
            for i in todo:
                if used is not None and used[i] != voice:
                    fake.add(i)
                    continue
                if outs[i] and Path(outs[i]).exists():
                    shutil.copy(outs[i], cache / f"narr_{keys[i]}.mp3")
                    _backup(cache / f"narr_{keys[i]}.mp3", safe)
    elif todo:
        pass
    if len(todo) < len(texts):
        progress(30, f"ใช้เสียงพากย์เดิม {len(texts) - len(todo)} ท่อน (ไม่เปลี่ยน) · สร้างใหม่ {sum(1 for i in todo if texts[i])} ท่อน")
    if BR.on(Path(workdir).parent.name, voice):  # 🌬 แคชเก็บเสียงดิบไว้เสมอ ปิด/เปิดได้โดยไม่ต้องพากย์ใหม่
        outs = BR.clean_all(outs, skip=fake)
    import earcheck as EC  # 👂 ฟังซ้ำด้วยการ์ดจอ หาคำที่อ่านเพี้ยน (เพดาน 25 วิ · จำผลต่อไฟล์ · ไม่พากย์ใหม่เอง)
    progress(30, "👂 ฟังตรวจคำที่อ่านเพี้ยน")
    EC.run(outs, texts, cache, skip=fake, hold=True)
    try:  # 🗣 ยังเพี้ยน → พากย์ใหม่เฉพาะประโยคนั้น (เฉพาะที่เพิ่งพากย์รอบนี้ · ไม่เกิน 3 ประโยค/300 ตัวอักษร)
        ear = Path(cache).parent / "ear.json"
        its = json.loads(ear.read_text(encoding="utf-8")).get("items") or [] if todo and ear.exists() else []
        fresh = {i for i in todo if texts[i]} - fake
        if any(i.get("why") == "ear" and i.get("scene") in fresh for i in its):
            progress(30, "🗣 พากย์ใหม่ประโยคที่อ่านเพี้ยน")
        fx = SN.after(outs, texts, its, voice, rate, workdir, fresh)
        for i, f in fx["files"].items():
            shutil.copy(f, cache / f"narr_{keys[i]}.mp3")
            _backup(cache / f"narr_{keys[i]}.mp3", safe)
            outs[i] = BR.clean_all([f])[0] if BR.on(Path(workdir).parent.name, voice) else f
        EC.fixed(Path(cache).parent, set(fx["words"]))
        if msg := SN.note(tried, fx):
            P.TTS_NOTES.append(msg)
    except Exception as e:
        print("🗣 พากย์แก้คำเพี้ยนไม่ได้ (ใช้เสียงเดิม):", str(e)[-150:])
    finally:
        P.free_whisper_gpu()  # คืนการ์ดจอก่อนทำภาพ/ตัดต่อ
    return outs


def _edit_pass(scenes: list[dict], texts: list[str], narrs: list, workdir: Path, scene_dir: Path, *,
               music: Path | None, sfx: bool, cover: bool, hook: bool, plan: dict | None = None) -> dict:
    """🎬 เตรียมตัดต่อก่อนทำแต่ละฉาก (เพดานรวม ~30 วิ):
    ✂️ ตัดช่วงเงียบเสียงพากย์ · ⏸ เว้นจังหวะ+เสียงไต่ขึ้นก่อนประโยคหักมุม · 🥁 จุดตัดลงบีตเพลง
    🎞 ฉากแรกเปลี่ยนภาพถี่ + ฉากยาวใช้ 2 ภาพ · 🎨 ค่ากลางสี/ความสว่างของทั้งคลิป
    คืน {"narrs": เสียงที่ตัดแล้ว, "over": ค่าที่ใส่ทับในแต่ละฉาก}"""
    import time
    n = len(scenes)
    over: list[dict] = [{} for _ in range(n)]
    t_ = time.time()
    narrs = list(narrs)
    cut0 = 0.0
    for k, nr in enumerate(narrs):  # ✂️ เพดาน 20 วิ
        if nr and Path(nr).exists() and not scenes[k].get("_D") and time.time() - t_ < 20:
            try:
                d0 = P.probe(nr)["duration"]
                narrs[k] = tighten_voice(Path(nr), workdir / f"narr_{k:03}_t.wav")
                cut0 += d0 - (P.probe(narrs[k])["duration"] if narrs[k] != nr else d0)
            except Exception:
                pass
    ask: dict = {}
    try:  # ⏸ เว้นให้คนดูคิดตาม: ยืดช่วงเงียบตรงรอยต่อประโยค/คำถาม (ไม่แตะกลางชื่อ) · ซับเดินตามเวลาจริง
        import pace as PC
        narrs, cu, ask = PC.run(narrs, texts, workdir, skip=lambda k: s_fixed(scenes[k]),
                                 base=lambda k: 0.0 if scenes[k].get("pause") else .25)
        for k, c in cu.items():
            if c:
                over[k]["_beat"] = c
    except Exception as e:
        print("⏸ เว้นจังหวะไม่ได้ ใช้เสียงเดิม:", str(e)[-150:])
    est = []
    for k, s in enumerate(scenes):
        try:
            nd = P.probe(narrs[k])["duration"] if narrs[k] else 0.0
        except Exception:
            nd = 0.0
        est.append(max(2.5, nd + LEAD + TAIL + float(s.get("pause") or 0)))
    dadj = [0.0 if s_fixed(scenes[k]) else float(ask.get(k, 0.0)) for k in range(n)]
    last, nt = -9, 0
    for k in range(1, n):  # ⏸ ก่อนประโยคหักมุม ("แต่…", "ที่จริงแล้ว…"): เงียบ 0.3 วิ + เสียงไต่ขึ้นเบาๆ (ห่างกัน ≥ 3 ฉาก)
        p = scenes[k - 1]
        if TWIST.match(texts[k] or "") and k - last >= 3 and not p.get("_D") and not s_fixed(p):
            dadj[k - 1] += 0.3
            over[k - 1]["_twist"] = True
            last, nt = k, nt + 1
            if sfx and not p.get("fx") and not p.get("fx_user"):
                over[k - 1]["fx"] = "riser"
    beats = []
    if music and Path(music).is_file():  # 🥁
        try:
            import beats as BT
            beats = BT.for_video(Path(music), sum(est) + 2)
        except Exception as e:
            print("หาจังหวะเพลงไม่ได้:", str(e)[-120:])
    ba = beat_adjust([e + a for e, a in zip(est, dadj)], beats, 0.4 if cover else 0.0) if beats else [0.0] * n
    nb = 0
    for k in range(n):
        if scenes[k].get("_D"):
            continue
        if ba[k]:
            nb += 1
        dadj[k] += ba[k]
        if dadj[k]:
            over[k]["_dadj"] = round(dadj[k], 3)
    ns = pick_shots(scenes, scene_dir, [e + a for e, a in zip(est, dadj)], hook=hook)  # 🎞
    for k, s in enumerate(scenes):
        if s.get("_shots"):
            over[k]["_shots"] = s.pop("_shots")
    st = [img_stats(scene_dir / poster(s["img"])) for s in scenes
          if s.get("img") and not str(s["img"]).startswith("anim_")]
    st = [x for x in st if x]
    if len(st) >= 3:  # 🎨
        import statistics as _st
        ref = (round(_st.median(x[0] for x in st), 3), round(_st.median(x[1] for x in st), 3))
        now = [str(s.get("img") or "") for s in scenes]
        old = (plan or {}).get("ref_ls")  # เปลี่ยนภาพแค่บางฉาก → ใช้ค่ากลางเดิม ฉากอื่นไม่ต้องทำใหม่
        if isinstance(old, dict) and old.get("v") and sum(x in (old.get("img") or []) for x in now) >= 0.6 * len(now):
            ref = tuple(old["v"])
        elif plan is not None:
            plan["ref_ls"] = {"v": list(ref), "img": now}
        for k in range(n):
            over[k]["_ref_ls"] = list(ref)
    print(f"⏱ 🎬 เตรียมตัดต่อ {time.time() - t_:.1f} วิ · ตัดช่วงเงียบเสียงพากย์ {cut0:.1f} วิ · "
          f"เว้นจังหวะก่อนเฉลย {nt} จุด · จุดตัดลงบีต {nb}/{max(0, n - 1)} · ฉากหลายภาพ {ns}")
    return {"narrs": narrs, "over": over}


def s_fixed(s: dict) -> bool:
    """ฉากที่ความยาวต้องตามเสียงของบอสเป๊ะ (คลิปยาวตัดเอง) — ห้ามยืด/หด"""
    return bool(s.get("_D") or s.get("_novoice"))


def render_story(plan: dict, scene_dir: Path, workdir: Path, out: Path, *, voice: str, rate: int,
                 layout: str, subtitles: bool, progress, brand: dict | None = None,
                 cover: Path | None = None, clean: bool = False, style: str = "cinematic",
                 tone: str = "story", sfx: bool = True, ai_motion: bool = False,
                 frame: str = "full", less_text: bool = True, ambience: bool = True,
                 sound_dir: Path | None = None, keep: list[int] | None = None,
                 music: Path | None = None, punchy: bool = False) -> list[Path]:
    """punchy = ⚡ จังหวะเร็ว (แนวตั้งเท่านั้น): ดู shortfx.py
    keep = ทำเฉพาะบางฉาก (เช่น เวอร์ชัน Facebook) — ใช้ลำดับฉากเดิม แคชเดิมจึงใช้ซ้ำได้
    music = เพลงที่จะใส่ทีหลัง (ใช้หาบีตให้จุดตัดฉากลงจังหวะ)"""
    scene_dir, workdir, out = scene_dir.resolve(), workdir.resolve(), out.resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    ids = [i for i in (keep or []) if 0 <= i < len(plan["scenes"])] or list(range(len(plan["scenes"])))
    if keep:
        plan = {**plan, "scenes": [dict(plan["scenes"][i]) for i in ids]}
    scenes = plan["scenes"]
    if not scenes:
        raise RuntimeError("ไม่มีฉากให้ตัดต่อ")
    missing = [s for s in scenes if not s.get("img") or not (scene_dir / s["img"]).exists()]
    if missing:  # ฉากที่เพิ่มใหม่/ภาพหาย → วาดก่อน
        draw_images(plan, scene_dir, layout, style, lambda p, m: progress(0, m))
    n, files, durs = len(scenes), [], []
    finish_moods(scenes)  # ทุกฉากต้องมีอารมณ์ (กำหนดกล้อง/ทรานซิชัน/เสียงให้เข้ากับเนื้อหา)
    finish_sound(scenes)
    texts = [P.clean_text(s.get("narration", "")) for s in scenes]
    cache = workdir.parent / "cache"  # อยู่ข้างนอก work (work ถูกล้างทุกครั้ง) — ทำใหม่/แก้บางฉาก ไม่ต้องทำทุกฉากซ้ำ
    safe = None  # Colab: แคชอยู่ดิสก์เครื่อง (เร็ว/ไม่หาย) + สำรองไว้ข้างคลิปใน Drive (รอด Colab ตัดเครื่อง)
    if str(cache).startswith("/content/") and not str(cache).startswith("/content/drive") \
            and str(out).startswith("/content/drive"):
        safe = out.parent / "cache"
        got = _restore(cache, safe)
        if got:
            progress(1, f"เจองานที่ทำค้างไว้ {got} ไฟล์ — ทำต่อจากเดิม ไม่ต้องเริ่มใหม่")
    _drop_acted(cache)
    narrs = _tts_cached(texts, workdir, cache, voice, rate, tone, progress, safe)
    moving = ai_animate(scenes, scene_dir, progress) if ai_motion else {}
    if frame == "cartoon":  # 🧸 การ์ตูนซีรีส์: ป้ายตอน/ตอนจบต้องรู้ชื่อเรื่องและจำนวนฉาก
        for s in scenes:
            s["_title"], s["_n"] = plan.get("title") or "", len(scenes)
    if frame == "editorial":  # เลือกเลย์เอาต์นิตยสารล่วงหน้า ไม่ให้ซ้ำฉากติดกัน
        import editorial as ED
        prev = ""
        for i, s in enumerate(scenes):
            s["_ed"] = prev = ED.pick_layout(s, i, prev)
            s["_title"] = plan.get("title") or ""
    edit = _edit_pass(scenes, texts, narrs, workdir, scene_dir, music=music, sfx=sfx and not clean,
                      cover=bool(cover and not clean and Path(cover).exists()), hook=not keep or ids[0] == 0, plan=plan)
    narrs = edit["narrs"]
    mcv: list = []
    if (brand or {}).get("mascot_show") == "view" and not clean:
        import mascot as MS
        mcv = MS.views(texts, brand)
    P.set_sub_names([])
    if punchy and not clean and not keep and layout != "original" and frame in ("full", "hybrid") and not moving:
        try:
            import shortfx as SX
            import time as _t
            t_ = _t.time()
            nds = [P.probe(x)["duration"] if x else 0.0 for x in narrs]
            Ds = [max(2.0, max(2.5, nds[k] + LEAD + TAIL + float(s.get("pause") or 0)) + float(edit["over"][k].get("_dadj") or 0))
                  for k, s in enumerate(scenes)]
            progress(30, "⚡ วางจังหวะภาพ")
            ns = SX.plan_shots(plan, texts, nds, Ds, LEAD, scene_dir, edit["over"])
            print(f"⏱ ⚡ จังหวะเร็ว: {ns} ช็อตใน {n} ฉาก ({_t.time() - t_:.1f} วิ)")
        except Exception as e:
            print("⚡ วางจังหวะเร็วไม่ได้ ใช้แบบเดิม:", str(e)[-200:])
            for o in edit["over"]:
                for k_ in ("_fast", "_hooktext", "_nums"):
                    o.pop(k_, None)
    heavy = heavy_plan(scenes) if (brand or {}).get("sfx_calm", True) else [True] * len(scenes)
    if (brand or {}).get("sfx_calm", True):
        calm_visual(scenes)
    import depthfx as DF
    DF.begin(len(scenes))
    import mapfx as MX
    map_left = MX.CAP  # 🗺 เวลาวาดแผนที่รวมทั้งคลิป
    for k, s in enumerate(scenes):
        i = ids[k]  # ลำดับฉากเดิมในบท (กล้อง/สไตล์/แคชตรงกับคลิปหลัก)
        text, narr = texts[k], narrs[k]
        progress(30 + (k + 0.5) / n * 65, f"ทำแอนิเมชันฉากที่ {k + 1}/{n} ({MOODS.get(s.get('mood'), '')})")
        f = workdir / f"scene_{k:03}.mp4"
        sc = {**s, "narration": text, **edit["over"][k]}
        if sc.get("_fast"):
            sc["quote"] = ""  # ⚡ คำคมลอยกลางจอบังตัวเอก/ชนตัวเลขเด้ง
        if not heavy[k]:
            sc["_noheavy"] = True
        if mcv and mcv[k]:
            sc["_mc"] = True  # 🐷 มาสคอตโผล่ตอนให้ความเห็น
        if k == len(scenes) - 1:
            sc["_last"] = True  # มาสคอตแบบ "โผล่ตอนท้าย"
        if k == 0:  # ฉากแรก: มีภาพปกขึ้นก่อน → แฟลชขาวจากปกเข้าฉาก (แบบเดิม) · ไม่มีปก → เห็นภาพตั้งแต่เฟรมแรก
            sc["_open"] = "cover" if (cover and not clean and Path(cover).exists()) else "plain"
            if sc["_open"] == "cover":
                sc["_cov_flash"] = 1  # อยู่ในกุญแจแคช → ทำฉากแรกใหม่ฉากเดียว
        src = moving.get(k) or scene_dir / s["img"]
        is_map = isinstance(s.get("gfx"), dict) and s["gfx"].get("kind") == "map" and not (s["gfx"].get("auto") and (s.get("footage") or str(s.get("img") or "").startswith("mine_")))
        if is_map and s["gfx"].get("auto") and not all(p_["name"] in (s.get("narration") or "") for p_ in s["gfx"].get("places") or []):
            is_map, s = False, {**s, "gfx": None}  # บอสแก้บทแล้วไม่พูดถึงที่นี่แล้ว → กลับไปใช้ภาพ
        if not is_map and isinstance(s.get("gfx"), dict) and s["gfx"].get("auto") and (k in moving or s.get("footage") or str(s.get("img") or "").lower().endswith(".mp4")):
            print(f"🎬 ฉาก {k + 1} เป็นคลิปวิดีโอ → ไม่ทับด้วยกราฟิกที่โปรแกรมเลือกเอง")  # รูปนิ่งของบอสใส่ได้ (กราฟิกใช้รูปนั้นเป็นพื้น · บอสอนุญาต 21 ธ.ค.)
        elif not is_map and sc.get("_fast") and sc.get("_nums"):  # ⚡ ตัวเลขเด้งทับภาพที่เปลี่ยนเรื่อยๆ แทนวิดีโอกราฟิกภาพเดียวค้าง (เร็วกว่าด้วย)
            sc["graphic"] = None
        elif isinstance(s.get("gfx"), dict) and narr:  # 🎬 ฉากกราฟิก 3D (บอสเลือกในหน้าตัดต่อ) แทนภาพ · วาดไม่ได้ → ใช้ภาพเดิม
            try:
                import gfx3d as GX
                Wg, Hg = size_for(layout)
                gd = round(float(P.probe(narr)["duration"]) + 1.0, 1)
                gf = scene_dir / f"gfx3d_{k:03}.mp4"
                def _still(nm):  # ภาพนิ่งของไฟล์ (คลิป → ภาพตัวอย่าง .png)
                    if not nm:
                        return None
                    p_ = scene_dir / nm
                    if p_.suffix.lower() == ".mp4":
                        p_ = p_.with_suffix(".png")
                    return p_ if p_.is_file() and p_.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") else None
                bgi = _still(s.get("img"))  # ภาพของฉากเป็นพื้น + ตัวเลขทับ (ไม่มีภาพ → แผ่นเหล็ก 3D แบบเดิม)
                gk_ = s["gfx"].get("kind")
                bg2 = None
                if gk_ in GX.NEED_BG2:  # ภาพที่ 2: ภาพตัวเลือกอื่นของฉากนี้ → ภาพฉากถัดไป → ฉากก่อนหน้า
                    cands = [o for o in (s.get("options") or []) if o != s.get("img")]
                    cands += [x.get("img") for x in (scenes[k + 1:k + 2] + scenes[max(0, k - 1):k])]
                    bg2 = next((p_ for p_ in map(_still, cands) if p_ and p_ != bgi), None)
                    if not (bgi and bg2):
                        raise RuntimeError("ภาพไม่พอสำหรับ " + GX.KINDS[gk_])
                if gk_ == "callout" and not s["gfx"].get("pt"):  # 🎯 ให้ AI หาว่าสิ่งที่พูดถึงอยู่ตรงไหนในภาพ (หาไม่เจอ → ใช้ภาพเดิม)
                    pt = GX.locate(bgi, s["gfx"].get("name", ""))
                    if not pt:
                        raise RuntimeError(f"หา \"{s['gfx'].get('name')}\" ในภาพไม่เจอ")
                    s["gfx"]["pt"] = pt
                tm_ = _time.time()
                try:
                    if gk_ == "map":
                        MX.scene(s["gfx"], gd, gf, scene_dir.parent / "gfx_cache", Wg, Hg, max(1.0, map_left), scene_dir / s["img"] if s.get("img") else None, s, i, workdir, layout)
                    else:
                        GX.render(s["gfx"], gd, gf, scene_dir.parent / "gfx_cache", Wg, Hg, bg=bgi, bg2=bg2)
                finally:
                    if gk_ == "map":
                        map_left -= _time.time() - tm_
                src = gf
                sc.update(own_video=True, img_locked=True, cam="still", graphic=None)
                for k_ in ("_shots", "_fast", "badge", "quote"):
                    sc.pop(k_, None)
            except Exception as e:
                print(f"วาดฉากกราฟิกฉาก {k + 1} ไม่ได้ ใช้ภาพเดิม:", str(e)[-200:])
        key = _scene_key(sc, i, src, narr, layout, subtitles, clean, brand, sfx, frame, less_text, ambience, "edit3")  # edit3: ทิ้งแคชฉากที่เคยพังแล้วหลุดตัวหนังสือ
        hit = cache / f"scene_{key}.mp4"
        if hit.exists() and (cache / f"scene_{key}.dur").exists():  # ฉากนี้ไม่เปลี่ยน → ใช้ของเดิม
            shutil.copy(hit, f)
            files.append(f)
            durs.append(float((cache / f"scene_{key}.dur").read_text()))
            continue
        try:
            d = render_scene(src, sc, i, narr, f, workdir, layout, subtitles,
                             not clean, None if clean else brand, sfx=sfx and not clean,
                             frame=frame, less_text=less_text, ambience=ambience and not clean,
                             sound_dir=sound_dir)
        except Exception as e:  # ฟอนต์/ซับ/กราฟิกมีปัญหา → ทำแบบไม่มีตัวหนังสือ
            print("ทำฉากแบบเต็มไม่สำเร็จ ลองแบบไม่มีตัวหนังสือ:", str(e)[-300:])
            hit = None  # ฉากสำรอง (ไม่มีตัวหนังสือ) ไม่เก็บแคช — สร้างใหม่รอบหน้าจะได้ลองแบบเต็มอีก
            try:
                d = render_scene(src, sc, i, narr, f, workdir, layout, False, False, None, frame=frame)
            except Exception as e2:  # ภาพเสีย → ใช้ภาพพื้นเรียบ ไม่ให้งานยาวทั้งงานพังเพราะฉากเดียว
                print(f"ฉากที่ {i + 1} ทำไม่ได้เลย ใช้ภาพพื้นเรียบแทน:", str(e2)[-300:])
                from PIL import Image
                W, H = size_for(layout)
                plain = workdir / f"plain_{i:03}.png"
                Image.new("RGB", (W, H), (18, 20, 28)).save(plain)
                d = render_scene(plain, sc, i, narr, f, workdir, layout, False, False, None, frame="full")
                P.TTS_NOTES.append(f"ฉากที่ {i + 1} ภาพมีปัญหา ใช้พื้นเรียบแทน — เปลี่ยนภาพแล้วสร้างใหม่ได้")
        try:
            if hit is None:
                raise RuntimeError("ไม่เก็บแคชฉากสำรอง")
            cache.mkdir(parents=True, exist_ok=True)
            shutil.copy(f, hit)
            (cache / f"scene_{key}.dur").write_text(str(d))
            _backup(cache / f"scene_{key}.dur", safe)
            _backup(hit, safe)
        except Exception:
            pass
        files.append(f)
        durs.append(d)
    P.set_sub_names([])
    if (brand or {}).get("depth"):
        DF.end()
    progress(97, "ต่อฉากพร้อมทรานซิชัน")
    t = 0.0
    for k, s in enumerate(scenes):  # เวลาเริ่มของแต่ละฉาก (ไทม์สแตมป์บทในคำอธิบาย YouTube)
        s["t"] = round(t, 1)
        t += durs[k] - (XF if k < len(scenes) - 1 else 0)
    joined = workdir / "joined.mp4"
    # 🎞 ทรานซิชัน: บอสเลือกเองในหน้าตัดต่อ (tr/trd) ไม่งั้นตามอารมณ์ฉาก · Shorts ช่วงซ้อนคงที่ XF (ความยาวฉากไม่เปลี่ยน)
    join_xfade(files, durs, joined, workdir, [(s["tr"], min(XF, float(s.get("trd") or XF)), XF) if s.get("tr") in XF_TYPES
                                              else scene_style(s, ids[k])["tr"] for k, s in enumerate(scenes)])
    seq = [joined]
    plan["t0"] = 0.0  # 👀 ตรวจคลิป: เวลาเริ่มฉากในคลิปจริง = t0 + s["t"]
    if cover and not clean and Path(cover).exists():
        cv = workdir / "cover.mp4"
        try:
            P.make_cover_clip(Path(cover), joined, cv)
            seq.insert(0, cv)
            plan["t0"] = 0.4
        except RuntimeError as e:
            print("ใส่ภาพปกต้นคลิปไม่ได้:", e)
    P.concat(seq, out, workdir)  # เข้ารหัสใหม่เป็นสเปกมาตรฐาน (มือถือเล่นได้แน่นอน)
    if (brand or {}).get("mascot") and not clean:  # 🐷 มาสคอตขยับได้: เสียงพากย์แต่ละฉากเริ่มตรงไหนของคลิป
        import mascot as MS
        vt, sc_, t_ = [], [], plan["t0"]
        for k in range(len(scenes)):
            if narrs[k]:
                vt.append((t_ + float({**scenes[k], **edit["over"][k]}.get("_lead", LEAD)), narrs[k]))
            t1_ = t_ + durs[k] - (XF if k < len(scenes) - 1 else 0)
            sc_.append([round(t_, 2), round(t1_, 2), scene_style(scenes[k], ids[k])["mood"], texts[k], int(k < len(mcv) and mcv[k])])
            t_ = t1_
        MS.save_voice(brand, out, vt, sc_)
    return files


# ───────────────────────── 📘 เวอร์ชัน Facebook Reels ─────────────────────────
FB_PROMPT = """You are editing a Thai short video into a punchier Facebook Reels cut (Facebook viewers scroll fast, often muted).
Scenes (id · estimated seconds · narration):
{scenes}

Pick the scenes to KEEP so the total is about {target} seconds (never more than {limit}s):
- ALWAYS keep scene 1 (the hook) and the scene(s) that deliver the answer / payoff / twist.
- Drop background details, repeated points and slow build-up. Keep the original order. The cut must still make sense.
Also write (Thai):
- "hook": 2-5 punchy words shown huge on screen in the first 2 seconds, a curiosity gap that makes people stop scrolling (no emoji, <= 22 characters).
- "question": one short question for the end screen that people can answer in a comment (<= 45 characters, may end with one emoji).
Return JSON only: {{"keep": [1, 2, ...], "hook": "...", "question": "..."}}"""


def _est_secs(s: dict, rate: int = 10) -> float:
    return len(P.clean_text(s.get("narration") or "")) / (13.5 * (1 + rate / 100)) + 0.6 + float(s.get("pause") or 0)


def fb_pick(plan: dict, rate: int = 10, target: float = 35, provider: str = "gemini") -> dict:
    """เลือกฉากสำหรับเวอร์ชัน Facebook (~35 วิ) + ข้อความฮุก + คำถามท้ายคลิป"""
    scenes = plan.get("scenes") or []
    secs = [_est_secs(s, rate) for s in scenes]
    limit = target + 8
    title = (plan.get("title") or "").strip()
    out = {"keep": list(range(len(scenes))), "hook": title[:30], "question": "คุณคิดยังไง? คอมเมนต์บอกหน่อย"}
    if sum(secs) <= limit:  # สั้นอยู่แล้ว → ใช้ทุกฉาก
        pass
    else:
        keep, tot = [0], secs[0]  # สำรอง: ฉากต้น ๆ ต่อกันจนใกล้เป้า + ฉากสุดท้าย (เฉลย)
        last = len(scenes) - 1
        for i in range(1, last):
            if tot + secs[i] + secs[last] > target:
                break
            keep.append(i)
            tot += secs[i]
        if last > 0:
            keep.append(last)
        out["keep"] = keep
    try:
        lines = "\n".join(f"{i + 1} · {secs[i]:.0f}s · {P.clean_text(s.get('narration') or '')[:220]}"
                          for i, s in enumerate(scenes))
        raw = P.ask_ai(provider, FB_PROMPT.format(scenes=lines, target=int(target), limit=int(limit)))
        data = P._parse_json(raw)
        k = sorted({int(x) - 1 for x in data.get("keep") or [] if str(x).strip().isdigit()} & set(range(len(scenes))))
        if k and 0 not in k:
            k = [0] + k
        if k and sum(secs[i] for i in k) <= limit + 6 and (sum(secs) > limit or len(k) == len(scenes)):
            out["keep"] = k
        if str(data.get("hook") or "").strip():
            out["hook"] = str(data["hook"]).strip()[:30]
        if str(data.get("question") or "").strip():
            out["question"] = str(data["question"]).strip()[:50]
    except Exception as e:
        print("AI เลือกฉากเวอร์ชัน Facebook ไม่ได้ ใช้แบบอัตโนมัติ:", str(e)[-200:])
    out["secs"] = round(sum(secs[i] for i in out["keep"]), 1)
    return out


def fb_overlay(src: Path, out: Path, hook: str, question: str, workdir: Path) -> Path:
    """ฮุกตัวใหญ่ 2.6 วิแรก (ดูแบบปิดเสียงก็รู้เรื่อง) + คำถามชวนคอมเมนต์ 3.5 วิสุดท้าย"""
    import graphics as G
    info = P.probe(src)
    W, H, D = int(info.get("width") or 1080), int(info.get("height") or 1920), float(info.get("duration") or 0)
    ass = P.Ass(W, H)
    d = G._Draw(ass, 0, D)
    vertical = H > W
    if hook:
        words = hook.split()
        l1, l2 = (" ".join(words[:max(1, len(words) // 2)]), " ".join(words[max(1, len(words) // 2):])) \
            if len(words) > 1 else ("", hook)
        size = 220 if vertical else 150
        while size > 70 and max(G.text_w(l1, size * d.s), G.text_w(l2, size * d.s)) > W * 0.88:
            size -= 4
        y = H * (0.2 if vertical else 0.14)
        pop = "\\fscx60\\fscy60\\t(0,180,0.5,\\fscx108\\fscy108)\\t(180,280,\\fscx100\\fscy100)\\fad(0,250)"
        style = f"\\bord{int(9 * d.s)}\\3c&H000000&\\shad{int(5 * d.s)}\\4a&H60&"
        if l1:
            d.ev(8, 0, 2.6, f"\\an2\\pos({W // 2},{int(y)})\\fn{d.font}\\fs{int(size * d.s)}\\b1{style}"
                             f"\\1c{G._c('FFFFFF')}{pop}", P.ass_text(l1))
        d.ev(8, 0.08, 2.6, f"\\an8\\pos({W // 2},{int(y + 6 * d.s)})\\fn{d.font}\\fs{int(size * 1.1 * d.s)}\\b1{style}"
                           f"\\1c{G._c('FFD43B')}{pop}", P.ass_text(l2))
    question = re.sub(r"[^\u0000-\uFFFF]", "", question or "").strip()  # อีโมจิ → ฟอนต์ไม่มี ขึ้นเป็นกล่อง
    if question and D > 6:
        G.quote(ass, question, W // 2, int(H * (0.42 if vertical else 0.5)), D - 3.5, D,
                1.55 * min(W, H) / 1080, W * 0.9)
    workdir.mkdir(parents=True, exist_ok=True)
    if not ass.write(workdir / "fb.ass"):
        shutil.copy(src, out)
        return out
    P.run(["ffmpeg", "-y", "-hide_banner", "-i", str(src), "-vf", P.ass_filter("fb.ass"), "-c:v", "libx264",
           "-preset", "veryfast", "-crf", "19", "-c:a", "copy", "-movflags", "+faststart", str(out)], cwd=workdir)
    return out
