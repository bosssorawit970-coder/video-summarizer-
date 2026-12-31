"""🌍 คลิปยาวทุกแนว: หาฟุตเทจจริงตามช่วงของบท (กีฬา ข่าว ประวัติศาสตร์ สารคดี วิทยาศาสตร์ เกม บุคคล ซีรีส์ที่ไม่มีเพลย์ลิสต์)
เดิม: ค้น YouTube 4-8 คำจากบททั้งเรื่อง แล้วเอาคลิปแรกๆ มาวนใช้ทั้งคลิป → ภาพซ้ำ/หลุดเรื่อง
1. brief(): AI อ่านทั้งบท → แนวอะไร พูดถึงใคร/เหตุการณ์ไหน ปีไหน อะไรที่ห้ามสับสน
2. plan(): แต่ละช่วง (~60-85 วิ) → คำค้นเฉพาะช่วงนั้น + ภาพที่ควรเห็นของทุกประโยค
3. find(): ค้นพร้อมกัน → AI เลือกคลิปที่ "เห็นของจริง" ไม่ใช่คนนั่งพูดถึง · ช่วงละ 2-3 คลิป
4. ดูฉาก + การ์ดจอ + AI เทียบภาพกับประโยค ใช้เครื่องมือเดียวกับ eppick → ฉากไม่ซ้ำ
5. ประโยคที่ไม่มีฉากตรงจริง → เว้นว่าง ให้ตัวหาภาพนิ่ง/กราฟิกเดิมเติม ดีกว่าใส่ภาพมั่ว
⏱ เพดานรวม CAP วิ
+ find_list(): อนิเมะ/ซีรีส์ที่บอสไม่ได้แปะเพลย์ลิสต์ → หาเพลย์ลิสต์ตอนเต็มจากช่องทางการเอง"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import urllib.parse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

import numpy as np

import eppick as EP
import pipeline as P

CAP = 900.0
WORLD = ("sports", "film_series", "anime", "game")  # ทุกคลิปที่ผ่านการตรวจ = เรื่อง/แมตช์เดียวกัน ใช้แทนกันได้
MAX_VID, MAX_MIN = 22, 170.0  # คลิปที่โหลด / นาทีรวม
OFFICIAL = re.compile(r"muse|ani-?one|crunchyroll|wetv|iqiyi|youku|\bviu\b|tencent|mango ?tv|netflix|bilibili|toei|tms anime|gundam|aniplex|kadokawa|avex|pony ?canyon|"
                      r"official|ทางการ|gmm|one ?31|ช่อง ?\d|\bch ?[378]\b|workpoint|cj ?enm|\bkbs\b|\bsbs\b|\bmbc\b|\btvn\b|jtbc|trueid|dmm|monomax|cartoon ?club|rose ?animation|dex", re.I)
SKIP = re.compile(r"reaction|react(?:s|ing) to|watch ?along|podcast|พอดแคสต์|full match replay|\blive\b(?! action)|ถ่ายทอดสด|efootball|\bpes\b|fifa ?2\d|\bfc ?2\d\b|gameplay prediction|predict(?:ion|ed)|"
                  r"tik ?tok|\bedits?\b|\bfmv\b|capcut|lyrics|karaoke|slowed|nightcore|ringtone|\bamv\b|\bmmv\b|\basmr\b|how to draw|unboxing|10 hours|1 hour", re.I)

BRIEF = """Read this Thai YouTube script. Title: {title}
{script}

Answer JSON only, in English:
{{"genre": "sports|news|history|documentary|science|game|film_series|anime|music|people|business|travel|other",
"about": "one sentence: exactly what this video is about, with the full names, teams, competition, title, year",
"entities": ["the main people / teams / places / works, official English spelling (add the original-language name when not English)"],
"result": "only for a sports match: the final score exactly as the script says, written like 'Arsenal 3-2 Manchester United' (score order must match the team order), '' otherwise",
"art": "comic when the story comes from printed comics, manga, manhwa or webtoons so its real pictures are comic pages; none for an anime, film, series, game or real events",
"when": "exact date, season or era the events belong to ('' if timeless)",
"beware": "what could be confused with it (another match of the same teams, a namesake, a remake, a video game version), '' if nothing",
"lang": "language in which original footage of this is mostly uploaded"}}"""

PLAN = """You are the footage researcher of a Thai YouTube video.
Video: {about}
When: {when} · Do not confuse with: {beware}
Below is part {k} of {n} of the narration.
{lines}

{more}Reply JSON only:
{{"topic": "what this part shows, English, max 12 words, with names",
"queries": ["3 different YouTube searches that would find videos SHOWING what this part talks about: real footage, official highlights, archive film, documentary b-roll, official scenes/trailer. Name the exact people, event, place and year. Make the three really different: 1) the exact event of this part, 2) the person, thing or place this part is about (same season/era), 3) atmosphere of the place or a wider event. Mostly English; one in {lang} when that is not English. Never 'reaction', 'explained', 'review'."],
"lines": [{{"id": <line number>, "see": "the ideal picture for that line, plain English, max 16 words: who (clothes, team kit, hair), doing what, where. Something a camera can really film: never a chart, table, scoreboard, split screen, logo or text. For numbers, opinions and facts: the real moment of the same story that would run behind the words."}}]}}
For greetings, "subscribe", "comment", "save this video" and questions to the viewer: the main subject of the whole video in a strong, instantly recognisable picture (a different one each time); never phones, buttons, screens or people using computers.
For the narrator's own opinion: the person or thing he is judging, in a fitting mood.
Every line number must appear once in "lines"."""

RANK = """Choose source videos for a Thai YouTube video. Video: {about}
When: {when} · Do not confuse with: {beware}
Parts of the script and their search results (code | title | channel | length | views):
{cands}

For each part pick the 2-4 results that will really SHOW the subject of that part on screen (match footage, archive film, event footage, official scenes, real places).
Reject: people talking to a camera, podcasts, reactions, video-game recreations, fan edits with big text, slideshows, a different match/year/person, unrelated topics.
Prefer official channels, news agencies, museums, broadcasters, and clean uploads. The same code may serve several parts.
{more}If nothing fits a part, give []. Reply JSON only: {{"parts": [{{"part": 1, "pick": ["V3", "V7"]}}]}}"""

CHOOSE = """You are the picture editor of a Thai YouTube video: {title}
{refs}
The sheets hold scene tiles, each with a yellow code. For every line you get candidate codes.

{{lines}}

For each line list the candidate codes that honestly show what the line talks about, best first, max 4:
- a line that names a person, team, place, object or animal needs THAT one (right kit, right era, right species), clearly visible;
- a line about feelings, opinions or facts: a real moment of the same story in a fitting mood is fine;
{more}- never list: a person talking to the camera or in a studio, a video-game picture, credits, subtitles, big text, a title card, a channel logo screen, a tiny or blurred subject;
- no candidate fits = [].
Reply JSON only: {{{{"lines": [{{{{"id": 1, "pick": ["S12", "S7"]}}}}]}}}}"""

EVENTS = """Watch this video. It is a source of footage for: {about}
List what is VISIBLE, in time order, as the moments an editor would cut out: goals, shots, saves, fouls, cards, celebrations, reactions of named people, arrivals, explosions, animals doing something, places, objects, archive scenes...
Name people, teams, places when you can tell (commentary, captions, shirt numbers). Skip adverts, title cards, and people talking to the camera.
At most 60 moments, each 2-15 seconds. "same": "no" if this video is about a DIFFERENT match, date, season, person, version or event than the one described above (look at the score, kits, names, date), "part" if it only shows the same people or place at another time, otherwise "yes".
"talk": true if it is mostly people talking to a camera, an interview or a press conference.
"ads": true if sponsor boxes, price banners or adverts sit on top of the picture during the footage, or a watermark / burned-in text such as "PREVIEW ONLY" or a running timecode lies across it (a small score bug or one small corner logo is fine).
"vertical": true if the picture is a phone-shaped (vertical) video in the middle with blurred or black sides.
"subs": true if subtitles or big captions are burned into most of the footage (speech balloons and caption boxes that belong to comic pages do not count).
"made": true if most pictures are home-made: simple animated cartoon characters, stick figures, motion-graphic icons, or AI-generated pictures, instead of real footage, real photos or the real published artwork.
Reply JSON only: {{"same": "yes|part|no", "talk": false, "made": false, "ads": false, "vertical": false, "subs": false, "events": [["m:ss", "m:ss", "what is seen, English, max 14 words"]]}}"""

LINK = """Video: {about}
Numbered narration lines (in story order):
{lines}

Moments available in the source videos (code | what is seen):
{events}

For every line give the 1-3 moments that show exactly what the line tells (the same goal, the same person, the same step of the story), best first. A line about feelings, facts or opinions: a moment of the same subject in a fitting mood. Nothing fits, or the line needs a table, chart or number on screen: [].
Do not give the same moment to more than 2 lines. Reply JSON only: {{"lines": [{{"id": <line number>, "m": ["M4"]}}]}}"""


COMIC = re.compile(r"\bcomics?\b|\bmanga\b|\bmanhwa\b|\bmanhua\b|graphic novel|webtoon|คอมมิ[กค]|มังงะ|มังฮวา|เว็บตูน", re.I)
C_PLAN = """This story comes from printed comics. The pictures we need are the comic panels and covers themselves. Best sources: channels that tell this exact issue or event with the real pages on screen, official recaps and motion comics, so here words like "explained", "recap", "full story" ARE allowed in queries; name the issue or event and the year. In "see" describe the comic panel.
"""
C_RANK = """This story comes from printed comics: prefer videos that tell the same issue or event with the real comic pages on screen (comic recap and explainer channels are right here), and official recaps. Avoid live-action film clips unless the part is about the film.
"""
C_PICK = """- the pictures are comic panels: speech balloons and caption boxes inside the art are fine; prefer panels where the art is large and the action is readable; the right character in the right moment beats a prettier picture;
"""
C_BAD = ["a flat vector cartoon explainer animation with simple characters", "a simple motion graphic with icons on a plain background", "a channel intro with a big logo", "an end screen with video thumbnails", "a page full of printed text without pictures", "a social media post screenshot"]
C_REAL = ["a comic book panel", "a comic book page with speech balloons", "a comic book cover", "a drawing of a superhero", "a drawing of a villain fighting", "a scene from an animated superhero series"]

C_LIVE = ["a still from a live-action movie", "a photorealistic 3d render of an armored man", "a photo of a real person", "a photo of toys or action figures", "a photo of a room or a building"]
FILM = re.compile(r"\bfilm|movie|actor|actress|cinema|trailer|premiere|box office|live[- ]action|red carpet", re.I)


def captioned(fs: list) -> float:
    """สัดส่วนภาพที่มีซับอยู่แถบล่างจอ (คอมมิก: กรอบคำพูดอยู่ทั่วภาพ แต่ซับฝังอยู่แถวเดิมแทบทุกภาพ) · วัดจริง: ช่องที่ฝังซับ .80 · ไม่ฝัง ≤ .33"""
    from PIL import Image
    fs, n = fs[:: max(1, len(fs) // 60)], 0
    for f in fs:
        with Image.open(f) as im:
            a = np.asarray(im.convert("RGB")).min(2)
        n += EP._has_text(a[int(len(a) * .83):int(len(a) * .98)])
    return n / max(1, len(fs))


def spread(img) -> float:
    """ภาพจริงกินความกว้างจอเท่าไร (หน้าคอมมิกเล็กๆ แปะบนพื้นเบลอ = น้อย)"""
    from PIL import Image
    with Image.open(img) as im:
        g = np.asarray(im.convert("L").resize((240, 136)), np.float32)
    e = np.abs(np.diff(g, axis=1)).mean(0)
    return float((e > .3 * np.percentile(e, 85)).mean())


TALK = ["a person talking to the camera in a studio", "a news anchor at a desk", "a youtuber with a microphone in a room", "a podcast interview with microphones", "a face cam reaction video"]
REAL = ["people doing something outdoors", "a football match on the pitch", "a scene from a film", "archive footage of an event", "a landscape or a building", "an animal in nature", "an object close-up", "a crowd in a stadium"]
GAMEY = ["a screenshot of a video game", "a channel intro with a big logo", "a slide with large text", "a chart or a table of statistics"]


def _blocks(sh: list[dict], ids: list[int]) -> list[list[int]]:
    import soundscape as SS
    ln, head = [], False
    for k, x in enumerate(sh):
        if x.get("head"):
            head = True
        elif (x.get("text") or "").strip():
            ln.append((float(x.get("start") or 0), float(x.get("end") or 0), x["text"], head, k))
            head = False
    if not ln:
        return []
    want = set(ids)
    out = [[x[4] for x in ln if a - .3 <= x[0] < b - .3 and x[4] in want] for a, b in SS._blocks(ln, ln[-1][1])]
    return [b for b in out if b][:14]


def _parts(blocks: list[list[int]], sh: list[dict], most: int = 9) -> list[list[int]]:
    """สารคดี: ช่วงหนึ่งมีหลายเรื่องย่อย (ชนภูเขาน้ำแข็ง → เรือล่ม → พบซาก) → แบ่งตามหัวข้อบท ไม่เกิน most ประโยค จะได้ค้นคลิปครบทุกเรื่อง"""
    out: list[list[int]] = []
    for b in blocks:
        cur: list[int] = []
        for i in b:
            new = any(sh[k].get("head") for k in range(cur[-1] + 1, i)) if cur else False
            if cur and (len(cur) >= most or new and len(cur) >= 4):
                out.append(cur)
                cur = []
            cur.append(i)
        if cur:
            if out and len(cur) < 3 and len(out[-1]) < most + 2 and out[-1][-1] in b:
                out[-1] += cur
            else:
                out.append(cur)
    return out[:16]


def _ai(pr: str, cap: float, patient: float = 0) -> dict:
    """ถาม AI เป็นตัวหนังสือ: Gemini ก่อน · โควตาหมด/ไม่ตอบ → AI ในคอม (ช้ากว่า แต่โหมดนี้ไม่ตายเพราะโควตา)"""
    t0 = time.time()
    for again in (False, True):
        if again:  # ⏳ โควตาต่อนาทีเต็ม: รอให้กลับมา (~1 นาที) แล้วถามใหม่ ได้แผนครบกว่าและเร็วกว่าต่อคิว AI ในคอม · patient = ยอมรอกี่วิ
            w = EP._FULL["until"] - time.time()
            if not 0 < w <= patient or _OUT[0] > time.time():
                break
            time.sleep(w + 1 + (hash(pr) % 40) / 10)
            t0 = time.time()
        if time.time() <= _OUT[0]:
            break
        try:
            return EP._gem(pr, None, min(cap, 40))
        except Exception as e:
            full = "429" in str(e) or "โควตา" in str(e)
            if full and again:
                _OUT[0] = time.time() + 240  # รอแล้วยังเต็ม = โควตาทั้งวันหมด: 4 นาทีนี้ไม่ต้องรอ Gemini อีก
            if again or not full or not patient:
                print("🌍 Gemini ไม่ตอบ ใช้ AI ในคอมแทน:", str(e)[:80])
    import eyes as EY
    with _ONE:
        if time.time() - t0 > cap:  # รอคิว AI ในคอมจนหมดเวลาแล้ว (โควตา Gemini เต็ม เคยรอ 226 วิ)
            raise RuntimeError("รอคิว AI ในคอมเกินเวลา")
        if not EY.ready():
            raise RuntimeError("ไม่มี AI ให้ถาม")
        d = P._parse_json(EY.ask(pr, None, timeout=max(30, cap - (time.time() - t0) + 20)))
    if not isinstance(d, dict):
        raise RuntimeError("AI ในคอมตอบผิดรูปแบบ")
    return d


_OUT, _ONE = [0.0], threading.Lock()


def other_match(result: str, title: str) -> bool:
    """ชื่อคลิปบอกสกอร์ของสองทีมนี้ แต่ไม่ใช่สกอร์ในบท (รวมสกอร์กลับข้าง 3-2 กับ 2-3) = คนละนัด · อ่านไม่ออก = False"""
    sc = r"(?<![\d/-])(\d{1,2})\s*[-–:]\s*(\d{1,2})(?![\d/-])"
    m = re.search(sc, result or "")
    if not m:
        return False
    stem = lambda s: {w[:3] for w in re.findall(r"[a-zà-ÿ]{3,}", s.lower()) if w not in ("the", "club", "united", "utd", "city", "real", "football")}
    a, b = stem(result[:m.start()]), stem(result[m.end():])
    a, b = a - b, b - a
    q = re.search(sc, title)
    if not a or not b or not q or max(int(q[1]), int(q[2])) > 15:
        return False
    at = lambda st: min([x.start() for w in st for x in re.finditer(r"\b" + w, title.lower())] or [999])
    pa, pb = at(a), at(b)
    if 999 in (pa, pb):
        return False
    return (q[1], q[2]) != ((m[1], m[2]) if pa < pb else (m[2], m[1]))


def brief(title: str, texts: list[str], cap: float = 45) -> dict:
    s = "\n".join(texts)
    s = s if len(s) < 9000 else s[:5500] + "\n...\n" + s[-3000:]
    d = _ai(BRIEF.format(title=title or "-", script=s), cap, patient=85)
    d["about"] = str(d.get("about") or title)[:400]
    d["result"] = str(d.get("result") or "")[:120]
    for k in ("when", "beware", "lang"):
        d[k] = str(d.get(k) or ("English" if k == "lang" else "-"))[:200]
    d["comic"] = str(d.get("art") or "").lower().startswith("comic") and d.get("genre") not in ("sports", "news", "game", "anime") and bool(COMIC.search(f"{title} {d['about']} {s}"))
    print(f"🌍 แนว {d.get('genre')}{' (ภาพจากคอมมิก)' if d['comic'] else ''}: {d['about'][:160]}")
    return d


def _shape(d) -> dict:
    """AI บางรุ่นห่อคำตอบซ้อน ({"plan": {...}}) · ส่งเป็นลิสต์ · ใช้ชื่อช่องเพี้ยน → จัดให้เป็น {topic, queries, lines}"""
    for _ in range(3):
        if isinstance(d, list):
            d = next((x for x in d if isinstance(x, dict) and ("queries" in x or "lines" in x)), {"lines": d} if d and isinstance(d[0], dict) else {})
        if not isinstance(d, dict) or d.get("queries") or d.get("lines"):
            break
        d = next((v for v in d.values() if isinstance(v, dict) and ("queries" in v or "lines" in v) or isinstance(v, list) and v and isinstance(v[0], dict)), {k: v for k, v in d.items()} | {"_": 1})
        if isinstance(d, dict) and "_" in d:
            break
    if not isinstance(d, dict):
        return {}
    ln, qs = d.get("lines") or [], d.get("queries") or d.get("search") or d.get("search_queries") or []
    if isinstance(ln, dict):  # {"12": "ภาพ..."} แทนลิสต์
        ln = [{"id": k, "see": v.get("see") if isinstance(v, dict) else v} for k, v in ln.items()]
    ln = [{**x, "id": re.sub(r"\D", "", str(x.get("id") or x.get("line") or x.get("n") or "")), "see": x.get("see") or x.get("picture") or x.get("visual") or ""} for x in ln if isinstance(x, dict)]
    return {**d, "lines": ln, "queries": [qs] if isinstance(qs, str) else [q.get("query") or q.get("q") or "" if isinstance(q, dict) else q for q in qs]}


def plan(b: dict, blocks: list[list[int]], sh: list[dict], cap: float = 150) -> list[dict]:
    t0 = time.time()

    def one(k: int) -> dict:
        ids, part = blocks[k], None
        pr = PLAN.format(about=b["about"], when=b["when"], beware=b["beware"], lang=b["lang"], k=k + 1, n=len(blocks), more=C_PLAN if b.get("comic") else "",
                         lines="\n".join(f"{i}. {sh[i]['text'][:220]}" for i in ids))
        for _ in range(3):
            left = cap - (time.time() - t0)
            if left < 8 or _ == 2 and left < cap * .5:
                break
            try:
                raw = _ai(pr, min(left, 50), patient=max(0, left - 45))
                d = _shape(raw)
                see = {int(x["id"]): str(x.get("see") or "")[:160] for x in d.get("lines") or [] if str(x.get("id")).isdigit()}
                if len(set(see) & set(ids)) < .6 * len(ids) and len(see) == len(ids):  # AI นับเลขประโยคใหม่จาก 1 → เรียงตามลำดับเดิม
                    see = dict(zip(ids, (see[q] for q in sorted(see))))
                qs = [re.sub(r"\s+", " ", str(q)).strip()[:90] for q in d.get("queries") or [] if str(q).strip()][:3]
                if qs and len(set(see) & set(ids)) >= .6 * len(ids):
                    return {"ids": ids, "topic": str(d.get("topic") or "")[:120], "queries": qs, "see": see}
                print(f"🌍 แผนช่วง {k + 1} ไม่ครบ: คำค้น {len(qs)} · ประโยค {len(set(see) & set(ids))}/{len(ids)} · ได้มา: {str(raw)[:140]}")
                if qs:
                    part = {"ids": ids, "topic": str(d.get("topic") or "")[:120], "queries": qs, "see": {i: v for i, v in see.items() if i in ids}}
            except Exception as e:
                print(f"🌍 วางแผนช่วง {k + 1} พลาด:", str(e)[:100])
        if part:
            return part
        qs = list(dict.fromkeys(str(sh[i].get("search") or "").strip() for i in ids if len(str(sh[i].get("search") or "")) > 8))  # คำค้นรายประโยคที่คิดไว้ตั้งแต่แบ่งช็อต
        qs = [qs[round(q * (len(qs) - 1) / 2)] for q in range(3)] if len(qs) > 3 else qs
        return {"ids": ids, "topic": " ".join(qs)[:120], "queries": [f"{q} footage" if "footage" not in q else q for q in dict.fromkeys(qs)] or [f"{' '.join((b.get('entities') or [])[:2])} footage".strip()], "see": {}}
    with ThreadPoolExecutor(4) as ex:
        out = list(ex.map(one, range(len(blocks))))
    print(f"⏱ 🌍 วางแผน {len(out)} ช่วง {time.time() - t0:.0f} วิ")
    return out


def _yt(q: str, n: int = 8, plist: bool = False) -> list[dict]:
    import yt_dlp
    o = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True, "socket_timeout": 12, "playlistend": n}
    u = f"https://www.youtube.com/results?search_query={urllib.parse.quote(q)}&sp=EgIQAw%3D%3D" if plist else f"ytsearch{n}:{q}"
    with yt_dlp.YoutubeDL(o) as y:
        return [e for e in ((y.extract_info(u, download=False) or {}).get("entries") or []) if e and e.get("id")]


TALKY = re.compile(r"press conference|post[- ]?match|interview|reacts?\b|\bon\b .*(?:penalty|defeat|win\b)|แถลงข่าว|สัมภาษณ์|วิเคราะห์|fan ?tv|fan ?cam|\brant\b|talk\b", re.I)


def find(b: dict, pl: list[dict], solo: list[str], cap: float = 80) -> dict[str, dict]:
    """→ {รหัสวิดีโอ: {title, dur, parts: [ช่วงที่]}} เรียงตามความสำคัญ"""
    t0 = time.time()
    jobs = [(k, q) for k, p in enumerate(pl) for q in p["queries"]]
    ex = ThreadPoolExecutor(8)
    fs = [(k, q, ex.submit(_yt, q)) for k, q in jobs]
    wait([f for *_, f in fs], timeout=cap * .5)
    ex.shutdown(wait=False, cancel_futures=True)
    skip: set[str] = set()
    seen: dict[str, dict] = {}
    by: dict[int, list[str]] = {k: [] for k in range(len(pl))}
    for k, q, f in fs:
        if not f.done() or f.cancelled() or f.exception():
            continue
        for r, e in enumerate(f.result()):
            t, d = str(e.get("title") or ""), float(e.get("duration") or 0)
            if not 40 <= d <= 1800 or SKIP.search(t) or b["genre"] == "sports" and TALKY.search(t) or "/shorts/" in str(e.get("url") or ""):
                continue
            if b["genre"] == "sports" and other_match(b.get("result") or "", t):
                skip.add(t)
                continue
            v = seen.setdefault(e["id"], {"id": e["id"], "title": t, "ch": str(e.get("channel") or e.get("uploader") or ""), "dur": d, "views": int(e.get("view_count") or 0), "rank": r, "parts": []})
            v["rank"] = min(v["rank"], r)
            if e["id"] not in by[k]:
                by[k].append(e["id"])
    if skip:
        print(f"🌍 ข้ามคลิปคนละนัด {len(skip)} คลิป เช่น {min(skip)[:60]}")
    code = {v: f"V{i + 1}" for i, v in enumerate(seen)}
    back = {c: v for v, c in code.items()}
    got: dict[int, list[str]] = {}
    if seen:
        txt = "\n".join(f"PART {k + 1}: {p['topic']}\n" + "\n".join(f"{code[v]} | {seen[v]['title'][:90]} | {seen[v]['ch'][:30]} | {seen[v]['dur'] / 60:.1f} min | {seen[v]['views']}" for v in by[k][:14]) for k, p in enumerate(pl))
        try:
            d = _ai(RANK.format(about=b["about"], when=b["when"], beware=b["beware"], cands=txt[:26000], more=C_RANK if b.get("comic") else ""), max(12, cap - (time.time() - t0)))
            for x in d.get("parts") or []:
                k = int(x.get("part") or 0) - 1
                if 0 <= k < len(pl):
                    got[k] = [back[c] for c in dict.fromkeys(str(c).strip().upper() for c in x.get("pick") or []) if c in back][:4]
        except Exception as e:
            print("🌍 AI เลือกคลิปไม่ได้ ใช้อันดับการค้น:", str(e)[:100])
            got = {k: sorted(by[k], key=lambda v: seen[v]["rank"])[:2] for k in by}
    if seen and not any(got.values()):
        got = {k: sorted(by[k], key=lambda v: seen[v]["rank"])[:2] for k in by}
    order: dict[str, dict] = {}
    for u in solo:  # ลิงก์ที่บอสส่งมาเอง = ใช้ได้กับทุกช่วง
        m = re.search(r"(?:v=|youtu\.be/|shorts/|live/)([\w-]{11})", u)
        v = m[1] if m and re.search(r"youtu\.?be", u, re.I) else "x_" + hashlib.sha1(u.encode()).hexdigest()[:14]  # TikTok/Facebook/IG ก็ใช้ได้ (เดิมข้ามเงียบๆ)
        order[v] = {"id": v, "url": u, "title": "ลิงก์ของบอส", "ch": "", "dur": 600.0, "mine": True, "parts": list(range(len(pl)))}
    mins = 0.0
    for r in range(4):  # คลิปอันดับแรกของทุกช่วงก่อน
        for k in range(len(pl)):
            if r < len(got.get(k) or []):
                v = got[k][r]
                if v in order:
                    if k not in order[v]["parts"]:
                        order[v]["parts"].append(k)
                    continue
                if len(order) >= MAX_VID or mins + seen[v]["dur"] / 60 > (250 if b.get("comic") else MAX_MIN):
                    continue
                mins += seen[v]["dur"] / 60
                order[v] = {**seen[v], "parts": [k]}
    for v in order.values():
        v["topics"] = " / ".join(str(pl[k].get("topic") or "") for k in v["parts"][:4] if k < len(pl))
    print(f"⏱ 🌍 ค้น {len(jobs)} คำ เจอ {len(seen)} คลิป เลือก {len(order)} ({mins:.0f} นาที) · {time.time() - t0:.0f} วิ")
    for v in order.values():
        print(f"   🌍 ช่วง {[k + 1 for k in v['parts']][:6]} ← {v['title'][:70]} | {v['ch'][:26]}")
    return order


def find_list(series: dict | None, title: str, eps: list[dict], cap: float = 60) -> str:
    """อนิเมะ/ซีรีส์: หาเพลย์ลิสต์ตอนเต็มจากช่องทางการ (มีลิขสิทธิ์ ภาพสะอาดกว่า) · "" = ไม่เจอ"""
    ws = (series or {}).get("works") or []
    if not ws or len(eps) < EP.MIN_LIST:
        return ""
    t0, w = time.time(), ws[0]
    key = lambda s: re.sub(r"[^a-z0-9ก-๙\u3040-\u30ff\u4e00-\u9fff]", "", str(s).lower())
    d = {}
    try:  # ชื่อสั้นๆ อย่าง "REBORN!" ค้นแล้วได้ละครสั้นเรื่องอื่นหมด → ต้องใช้ชื่อเต็มและชื่อไทยทางการ
        d = _ai(f"The series: {w.get('title')} (other names: {', '.join(map(str, (w.get('names') or [])[:8]))}). Topic of the video about it: {title[:120]}\n"
                    'Reply JSON only: {"full": "full official romanized/English title", "native": "title in its original language", "thai": "official Thai title used by Thai licensors, empty if none"}', 14)
    except Exception:
        pass
    full, th, nat = (str(d.get(k) or "").strip()[:80] for k in ("full", "thai", "native"))
    names = [n for n in dict.fromkeys([th, full, nat, *sorted((str(x) for x in [w.get("title"), *(w.get("names") or [])] if x), key=lambda x: -len(key(x)))]) if len(key(n)) >= 5][:8]
    if not names:
        return ""
    keys = [k for n in names if len(k := key(n)) >= 9] or [key(names[0])]
    main = full or names[0]
    hit = lambda t: max((len(k) for k in keys if k[:22] in key(t)), default=0)
    qs = [f"{main} full episodes", f"{main} official", *([f"{th} พากย์ไทย", f"{th} ซับไทย ตอนเต็ม"] if th else [f"{main} ซับไทย ตอนเต็ม"]), *([nat] if nat else [])]
    ex = ThreadPoolExecutor(6)
    fs = [ex.submit(_yt, q, 15, True) for q in qs]
    fv = [ex.submit(_yt, q, 15) for q in ([f"{th} ตอน 1", f"{th} พากย์ไทย ตอน"] if th else [f"{main} ep 1 eng sub"])]
    wait(fs + fv, timeout=cap * .35)
    cs: dict[str, dict] = {}
    done = lambda f: f.done() and not f.cancelled() and not f.exception()
    for f in fs:
        for e in f.result() if done(f) else []:
            if str(e.get("id")).startswith("PL") and hit(e.get("title")):
                cs.setdefault(e["id"], e)
    ch = Counter((e.get("channel_id"), str(e.get("channel") or "")) for f in fv if done(f) for e in f.result() if hit(e.get("title")) and e.get("channel_id") and OFFICIAL.search(str(e.get("channel") or "")))

    def lists(c):  # ช่องทางการที่ลงตอนเต็มไว้ → ดูเพลย์ลิสต์ในช่องนั้นโดยตรง
        import yt_dlp
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True, "socket_timeout": 12, "playlistend": 400}) as y:
            return [e for e in (y.extract_info(f"https://www.youtube.com/channel/{c}/playlists", download=False) or {}).get("entries") or [] if e and hit(e.get("title"))]
    fl = [ex.submit(lists, c) for (c, _), _ in ch.most_common(3)]
    wait(fl, timeout=cap * .3)
    for f in fl:
        for e in f.result() if done(f) else []:
            cs[e["id"]] = {**e, "own": True}
    ex.shutdown(wait=False, cancel_futures=True)
    cs = dict(sorted(cs.items(), key=lambda x: (not x[1].get("own"), -hit(x[1].get("title")))))
    print(f"📺 ค้นเพลย์ลิสต์ของ {' / '.join(names[:3])}: เจอชื่อตรง {len(cs)} รายการ · ช่องทางการที่มีตอนเต็ม {', '.join(n for (_, n), _ in ch.most_common(3)) or '-'}")

    def look(e):
        import yt_dlp
        o = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True, "playlistend": 1200, "socket_timeout": 12}
        with yt_dlp.YoutubeDL(o) as y:
            i = y.extract_info(f"https://www.youtube.com/playlist?list={e['id']}", download=False) or {}
        es = [x for x in i.get("entries") or [] if x and x.get("id") and not re.search(r"private|deleted video", str(x.get("title") or ""), re.I)]
        ch = str(i.get("channel") or i.get("uploader") or e.get("channel") or "")
        chs = Counter(str(x.get("channel") or x.get("uploader") or "") for x in es).most_common(1)
        return {"id": e["id"], "title": str(i.get("title") or e.get("title") or ""), "ch": ch, "own": chs[0][0] if chs else "", "n": len(EP.number(es, eps)), "all": len(es)}
    ex = ThreadPoolExecutor(5)
    fs = [ex.submit(look, e) for e in list(cs.values())[:12]]
    wait(fs, timeout=max(5, cap - (time.time() - t0)))
    ex.shutdown(wait=False, cancel_futures=True)
    good = []
    for f in fs:
        if f.done() and not f.cancelled() and not f.exception():
            x = f.result()
            off = bool(OFFICIAL.search(x["own"] or x["ch"]))
            print(f"   📺 {x['title'][:50]} | {x['own'] or x['ch']} | จับคู่ได้ {x['n']}/{len(eps)} ตอน{' · ช่องทางการ' if off else ''}")
            if off and x["n"] >= max(EP.MIN_LIST, .4 * len(eps)):
                good.append((x["n"], bool(re.search(r"[ก-๙]|thai", x["title"], re.I)), x["id"]))
    print(f"⏱ 📺 หาเพลย์ลิสต์เอง {'ได้' if good else 'ไม่เจอจากช่องทางการ'} {time.time() - t0:.0f} วิ")
    return f"https://www.youtube.com/playlist?list={max(good)[2]}" if good else ""


def _box(fs: list, logo: bool = True) -> tuple[float, float, float] | None:
    """กรอบที่ใช้จริง: ตัดแถบดำบนล่าง (ตัวอย่างหนัง) + ซับฝัง + โลโก้ช่องมุมจอ (กีฬา/เกมไม่ตัดมุม เพราะเป็นป้ายสกอร์)"""
    from PIL import Image
    import footage as FT
    top = []
    for f in fs:
        with Image.open(f) as im:
            top.append(np.asarray(im.convert("L").resize((64, 90)), np.float32))
    row = np.percentile(np.stack(top), 92, axis=(0, 2))  # แถวที่มืดตลอดทั้งคลิป
    a, b = 0, 90
    while a < 20 and row[a] < 22:
        a += 1
    while b > 70 and row[b - 1] < 22:
        b -= 1
    col, c = np.percentile(np.stack(top), 92, axis=(0, 1)), 0  # แถบดำซ้ายขวา (การ์ตูน/ข่าวเก่า 4:3)
    while c < 11 and col[c] < 22 and col[63 - c] < 22:
        c += 1
    p = max(max(a, 90 - b) / 90, c / 64)
    rs = [(p + .004, p + .004, 1 - 2 * p - .008)] if p > .03 else []
    if not FT.LOOSE[0]:
        rs.append(FT.sub_crop(fs)[0])
        if logo:
            rs.append(FT.corner_logo(fs))
    out = None
    for k, q in enumerate(rs):
        if not q:
            continue
        if out is None:
            n = q
        else:
            x0, y0, x1, y1 = max(out[0], q[0]), max(out[1], q[1]), min(out[0] + out[2], q[0] + q[2]), min(out[1] + out[2], q[1] + q[2])
            z = min(x1 - x0, y1 - y0)
            n = (x0 + (x1 - x0 - z) / 2, y0 + (y1 - y0 - z) / 2, z)
        if n[2] >= (.7 if logo and k == len(rs) - 1 else .6):  # ครอปเกินนี้ภาพแตก → ยอมให้โลโก้ติดมาดีกว่า
            out = n
    return out


def stamped(fs: list) -> bool:
    """ลายน้ำ/ตัวหนังสือประทับกลางภาพตลอดทั้งคลิป (เช่น "PREVIEW ONLY" ของคลังฟิล์ม) = เส้นขอบที่อยู่จุดเดิมแทบทุกฉาก · โลโก้มุมจอไม่นับ (ครอปออกได้)"""
    from PIL import Image
    fs = fs[:: max(1, len(fs) // 48)]
    if len(fs) < 12:
        return False
    a = []
    for f in fs:
        with Image.open(f) as im:
            a.append(np.asarray(im.convert("RGB").resize((320, 180), Image.LANCZOS), np.float32))
    a = np.stack(a)
    s, a = a.max(3) - a.min(3), a.mean(3)
    if float(np.abs(np.diff(a, axis=0)).mean((1, 2)).mean()) < 9:  # ทั้งคลิปแทบเป็นภาพเดียว → แยกลายน้ำกับภาพไม่ออก
        return False
    e = np.abs(np.diff(a, axis=2))[:, 1:, :] + np.abs(np.diff(a, axis=1))[:, :, 1:]

    def count(p) -> int:
        p[p.mean(1) > .3, :] = False  # เส้นตรงยาว = ขอบแถบดำ
        p[:, p.mean(0) > .3] = False
        h, w = p.shape
        p[: int(h * .26), : int(w * .28)] = p[: int(h * .26), int(w * .72):] = p[int(h * .78):, : int(w * .28)] = p[int(h * .78):, int(w * .72):] = False
        return int(p.sum())
    if float(np.median(s)) < 6 and count((s > 28).mean(0) > .4) > 70:  # หนังขาวดำ แต่มีสีอยู่ที่เดิมตลอด = ลายน้ำแน่
        return True
    return count((e > 30).mean(0) > .8) > 150


def framed(clip: Path) -> tuple[float, float, float] | None:
    """แถบดำบนล่าง/ซ้ายขวาที่อยู่ตลอดฉาก (ภาพจากหนังจอกว้าง) → กรอบที่ตัดออก · ต้องเห็นตรงกันทั้ง 3 จังหวะ (ฉากมืดเฉยๆ ไม่นับ)"""
    import subprocess
    d, got = float(P.probe(clip)["duration"] or 0), []
    f = clip.with_name(clip.stem + "_fr.jpg")
    try:
        for t in (.12, .45, .8):
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{d * t:.2f}", "-i", str(clip), "-frames:v", "1", "-vf", "scale=480:-2", str(f)], capture_output=True, timeout=30)
            q = bars(f, None) if f.is_file() else None
            if not q:
                return None
            got.append(q)
    finally:
        f.unlink(missing_ok=True)
    z = [q[2] for q in got]
    return ((1 - min(z)) / 2, (1 - min(z)) / 2, min(z)) if max(z) - min(z) < .06 and min(z) >= .6 else None


def _edges(a: np.ndarray) -> tuple[float, float, float, float]:
    """ขอบดำสนิทตัดคม (ซ้าย ขวา บน ล่าง เป็นสัดส่วนของจอ) · ข้างเดียวก็นับ · สองข้างเท่ากัน = ขอบแน่ ภาพมืดครึ่งจอก็ยังนับ"""
    def side(m: np.ndarray) -> tuple[float, float]:
        n, p = m.shape[1], np.percentile(m, 97, axis=0)
        k = next((k for k in range(n) if p[k] > 22), n)
        return (0.0, 0.0) if k < 3 or k > n * .5 else ((k + 1) / n, float((m[:, k + 2:k + 6].mean(1) > 30).mean()))
    out = []
    for m in (a, a.T):
        (x, u), (y, v) = side(m), side(m[:, ::-1])
        lim = .2 if x and y and abs(x - y) < .03 else .45
        out += [x if u > lim else 0.0, y if v > lim else 0.0]
    return tuple(out)


def _sides(got: list) -> tuple[float, float, float, float] | None:
    """ขอบดำของหลายจังหวะ → ขอบที่ต้องเอาออก (ต้องเห็นเกินครึ่งของจังหวะ)"""
    if len(got) < 3:
        return None
    v = tuple(max(x) + .004 if sum(y > 0 for y in x) * 2 > len(x) else 0.0 for x in zip(*got))
    w, h = 1 - v[0] - v[1], 1 - v[2] - v[3]
    return v if min(w, h) <= .985 and min(w, h) >= .3 else None


def _crop(v: tuple) -> tuple[float, float, float] | None:
    """ขอบ (ซ้าย ขวา บน ล่าง) → กรอบ 16:9 ที่ตัดขอบออก · None = ตัดแล้วภาพแตก"""
    l, r, t, b = v
    w, h = 1 - l - r, 1 - t - b
    s = min(w, h)
    return (l + (w - s) / 2, t + (h - s) * .4, s) if s >= .66 else None


def _fill(clip: Path, v: tuple) -> None:
    """เติมพื้นเบลอแทนขอบดำในไฟล์เดิม"""
    l, r, t, b = v
    w, h, d, tmp = 1 - l - r, 1 - t - b, float(P.probe(clip)["duration"] or 0), clip.with_name(clip.stem + "_ub.mp4")
    try:
        P.run(["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-filter_complex",
               f"[0:v]crop=iw*{w:.4f}:ih*{h:.4f}:iw*{l:.4f}:ih*{t:.4f},split[a][b];[a]scale=320:180:force_original_aspect_ratio=increase,crop=320:180,boxblur=12:2,eq=brightness=-.12,scale=1280:720[g];"
               "[b]scale=1280:720:force_original_aspect_ratio=decrease[f];[g][f]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v]", "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", str(tmp)], timeout=60)
        tmp.replace(clip)
        P.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{d * .4:.2f}", "-i", str(clip), "-frames:v", "1", "-vf", "scale=640:-2", str(clip.with_suffix(".png"))])
    finally:
        tmp.unlink(missing_ok=True)


def unbar(clip: Path) -> tuple[float, float, float] | None:
    """ช็อตที่ตัดแล้วยังมีขอบดำข้างใดข้างหนึ่ง (ช่องคอมมิก/ภาพนิ่งที่คลิปต้นทางวางเยื้อง)
    → กรอบที่ตัดออก · ตัดแล้วภาพแตก = เติมพื้นเบลอแทนสีดำในไฟล์เดิมเลย (คืน None)"""
    import subprocess
    from io import BytesIO
    from PIL import Image
    d, got = float(P.probe(clip)["duration"] or 0), []
    for t in (.04, .27, .5, .73, .95):
        b = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{d * t:.2f}", "-i", str(clip), "-frames:v", "1", "-vf", "scale=320:180", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"], capture_output=True, timeout=20).stdout
        if b:
            with Image.open(BytesIO(b)) as im:
                got.append(_edges(np.asarray(im.convert("L"), np.float32)))
    v = _sides(got)
    if v and not _crop(v):
        _fill(clip, v)
        return None
    return v and _crop(v)


def prebox(f: dict, ln: float, world: bool) -> tuple[tuple | None, tuple | None, bool] | None:
    """ดูขอบดำจากภาพย่อย "ก่อน" ตัดคลิป (เดิมตัดก่อนแล้วเปิดดูซ้ำ 8 ครั้ง ค่อยตัดใหม่) → (กรอบใหม่, ขอบที่ต้องเติมเบลอ, แคบเกินใช้ไม่ได้) · None = ไม่มีภาพย่อย"""
    from io import BytesIO
    from PIL import Image
    ims = []
    for q in (.04, .27, .5, .73, .95):
        b = EP.kframe(f, f["t"] + ln * q)
        if b:
            with Image.open(BytesIO(b)) as im:
                ims.append(im.convert("L"))
    if len(ims) < 4:
        return None
    box = o = f.get("box") or (0.0, 0.0, 1.0)

    def view(im, k):
        return im.crop((int(im.width * k[0]), int(im.height * k[1]), int(im.width * (k[0] + k[2])), int(im.height * (k[1] + k[2])))).resize((320, 180))
    got = [bars(view(im, box), None) for im in (ims[1:4] if world else ims[1:2])]
    if world:
        z = [q[2] for q in got if q]
        q = ((1 - min(z)) / 2, (1 - min(z)) / 2, min(z)) if len(z) == len(got) and max(z) - min(z) < .06 and min(z) >= .6 else None
    else:
        q = got[0]
        if q and q[2] < .6:
            return None, None, True
    if q and box[2] * q[2] >= .5:
        box = (box[0] + box[2] * q[0], box[1] + box[2] * q[1], box[2] * q[2])
    v = _sides([_edges(np.asarray(view(im, box), np.float32)) for im in ims])
    c = v and _crop(v)
    if c and c[2] > .97 and box != o:
        v = None  # เศษขอบจากการย่อภาพ ตัดไปแล้ว
    elif c and box[2] * c[2] >= .5:
        box, v = (box[0] + box[2] * c[0], box[1] + box[2] * c[1], box[2] * c[2]), None
    return (box if box != o else f.get("box")), v, False


POPUP = """Every numbered tile is one frame cut from somebody's YouTube video. The frames will be reused as plain footage, so nothing the uploader added on top may remain.
"bad": the codes of the tiles where you can see:
- like / subscribe / share / bell buttons, a social media handle, a pop-up banner or an advert;
- the logo or name of a YouTube channel as a large card or box in the middle of the picture;
- an information card made by the uploader: typed facts, a profile, a list, a ranking, a quiz (more text than picture);
- an end screen with thumbnails of other videos.
"mark": the codes of the tiles whose only fault is a small channel name or watermark near a corner. Never put these in "bad".
Fine, in neither list: speech balloons, caption boxes, covers, titles and lettering that belong to a comic, signs inside the scene.
Reply JSON only: {"bad": ["T3", "T18"], "mark": ["T7"]}"""


FAKE = """Every numbered tile is one frame from YouTube videos that retell the stories of published comics.
List the codes of the tiles that do NOT show the real published art (or a real film / series scene):
- cartoon characters drawn by the YouTuber: simple flat shapes, big round heads, dot or ball eyes, clean vector backgrounds without ink lines;
- motion graphics, icons, maps, charts, typed text cards, channel intros, end screens;
- a panel shown small or tilted on a dark or coloured backdrop next to big typed words of the YouTuber ("THE VILLAINS.", "INTRIGUING.", chapter titles);
- AI-generated pictures.
Real comic panels, pages and covers of any age and style, with or without speech balloons, are fine: do not list them.
Reply JSON only: {"bad": ["T3", "T18"]}"""


def fake_ask(fr: list[dict], cap: float = 40) -> None:
    """คลิปเล่าคอมมิกที่ปนการ์ตูนวาดเอง: ให้ AI ดูตัวอย่างคลิปละ 20 ฉาก → จดไว้ที่ฉาก (f["fk"]) · ทำคู่ไปกับการ์ดจอดูภาพ"""
    import footage as FT
    t0, by = time.time(), {}
    for i, f in enumerate(fr):
        by.setdefault(f["ep"], []).append(i)
    pick = [g[int(k)] for g in by.values() for k in np.linspace(0, len(g) - 1, min(20, len(g)))]
    tiles = [{"code": f"T{k + 1}", "img": fr[i]["img"]} for k, i in enumerate(pick)]

    def one(a: int) -> None:
        g = tiles[a:a + 48]
        try:
            d = EP._gem(FAKE, FT._sheets(g), max(8, cap - (time.time() - t0)), each=20)
            bad = {str(v).strip().upper() for v in d.get("bad") or []}
            for q, x in enumerate(g):
                fr[pick[a + q]]["fk"] = x["code"] in bad
        except Exception as e:
            print("🌍 แยกการ์ตูนวาดเองไม่ได้หนึ่งชุด:", str(e)[:100])
    with ThreadPoolExecutor(5) as ex:
        list(ex.map(one, range(0, len(tiles), 48)))


def fakes(fr: list[dict], I: np.ndarray) -> np.ndarray:
    """เทียบฉากที่เหลือกับตัวอย่างที่ AI ตัดสินแล้ว ด้วยหน้าตาภาพ (การ์ดจอ) → ฉากที่ไม่ใช่ภาพคอมมิกจริง"""
    out, by = np.zeros(len(fr), bool), {}
    for i, f in enumerate(fr):
        by.setdefault(f["ep"], []).append(i)
    ok = np.array([i for i, f in enumerate(fr) if "fk" in f], int)
    y = np.array([bool(fr[i]["fk"]) for i in ok])
    if len(ok) < 20 or not y.any():
        return out
    X = I[:, :-1] / np.maximum(1e-6, np.linalg.norm(I[:, :-1], axis=1, keepdims=True))
    top = np.argsort(-(X @ X[ok].T), axis=1)[:, :5]
    out = y[top].mean(1) >= .6
    out[ok] = y
    for g in by.values():  # ทั้งคลิปเป็นของทำเองเกินครึ่ง (เช่น วิดีโอ AI) → ไม่ใช้ทั้งคลิป เศษที่เหลือมักหลุดมาผิดเรื่อง
        if out[g].mean() > .55:
            out[g] = True
    print(f"🌍 การ์ตูนวาดเอง/กราฟิกที่ไม่ใช่ภาพคอมมิกจริง {int(out.sum())}/{len(fr)} ฉาก (คลิป {', '.join(f'{n}:{int(out[g].sum())}/{len(g)}' for n, g in by.items() if out[g].any())})")
    return out


def popups(fr: list[dict], js: list[int], cap: float = 40) -> set[int]:
    """🚫 ปุ่มกดไลก์/ติดตาม โลโก้ช่องเด้งกลางจอ การ์ดข้อมูล ที่โผล่ระหว่างฉาก → ฉากที่ห้ามใช้ · AI ไม่ตอบ = ข้าม ไม่ทำให้งานช้า"""
    from io import BytesIO
    import footage as FT
    t0, tl = time.time(), [(j, b) for j in dict.fromkeys(js) for b in fr[j].get("peek") or []]
    back = {f"T{k + 1}": j for k, (j, _) in enumerate(tl)}

    def seen(j: int, b: bytes) -> BytesIO:  # เห็นเท่าที่จะขึ้นในคลิปจริง (ตัดโลโก้มุมจอออกแล้ว)
        from PIL import Image
        q, o = fr[j].get("box"), BytesIO()
        if not q:
            return BytesIO(b)
        with Image.open(BytesIO(b)) as im:
            im.crop((int(im.width * q[0]), int(im.height * q[1]), int(im.width * (q[0] + q[2])), int(im.height * (q[1] + q[2])))).convert("RGB").save(o, "JPEG", quality=88)
        return BytesIO(o.getvalue())
    tiles = [{"code": f"T{k + 1}", "img": seen(j, b)} for k, (j, b) in enumerate(tl)]

    def one(g: list) -> set[int]:
        try:
            d = EP._gem(POPUP, FT._sheets(g), max(8, cap - (time.time() - t0)), each=20)
            mk = {str(v).strip().upper() for v in d.get("mark") or []}
            return {back[c] for c in (str(v).strip().upper() for v in d.get("bad") or []) if c in back and c not in mk}
        except Exception as e:
            print("🚫 ตรวจปุ่ม/การ์ดของช่องอื่นไม่ได้หนึ่งชุด:", str(e)[:100])
            return set()
    with ThreadPoolExecutor(5) as ex:
        out = set().union(*ex.map(one, [tiles[k:k + 60] for k in range(0, len(tiles), 60)]))
    by = Counter(fr[j]["ep"] for j in out)
    if len(out) > .4 * len(set(js)) and max(by.values()) < .5 * len(out):  # เสียเกือบครึ่งและกระจายทุกคลิป = AI เข้าใจผิด (กองอยู่คลิปเดียว = คลิปนั้นมีปัญหาจริง)
        print(f"🚫 AI บอกว่ามีของช่องอื่นทับ {len(out)} ฉาก มากผิดปกติ ไม่เชื่อ")
        return set()
    if out:
        print(f"🚫 เจอปุ่มติดตาม/โลโก้/การ์ดของช่องอื่นทับ {len(out)} ฉาก → เปลี่ยนฉาก · {time.time() - t0:.0f} วิ")
    return out


def bars(img, box) -> tuple[float, float, float] | None:
    """ฉากเก่า 4:3 / ภาพเล็กกลางจอ ที่ปนอยู่ในคลิปจอกว้าง → กรอบที่ตัดขอบดำออก (ตรวจทีละฉาก) · ไม่มีขอบ = กรอบเดิม"""
    from PIL import Image
    with (img if isinstance(img, Image.Image) else Image.open(img)) as im:
        g = im.convert("L")
        if box:
            g = g.crop((int(g.width * box[0]), int(g.height * box[1]), int(g.width * (box[0] + box[2])), int(g.height * (box[1] + box[2]))))
        a = np.asarray(g.resize((128, 72)), np.float32)
    col, row = np.percentile(a, 94, axis=0), np.percentile(a, 94, axis=1)

    def edge(v: np.ndarray, most: int) -> int:
        n = len(v)
        l = next((k for k in range(most + 1) if v[k] > 24), most + 1)
        r = next((k for k in range(most + 1) if v[n - 1 - k] > 24), most + 1)
        c = min(l, r)
        if c > most or c < 3 or abs(l - r) > 4:  # มืดทั้งแถบใหญ่ = ฉากกลางคืน/อวกาศ ไม่ใช่ขอบ
            return 0
        return max(l, r) if min(v[l], v[l + 1]) > 30 and min(v[n - 1 - r], v[n - 2 - r]) > 30 else 0
    if not edge(col, 42) and not edge(row, 16):  # ขอบดำข้างเดียว (ฟิล์มเก่าสแกนเยื้อง) · ต้องตัดคมเกือบทั้งแนว
        def one(m: np.ndarray) -> int:
            k = next((k for k in range(28) if np.percentile(m[:, k], 94) > 24), 28)
            return k if 3 <= k <= 27 and float((m[:, k + 1] > 30).mean()) > .4 and float(m[:, k + 1].mean() - m[:, k - 1].mean()) > 12 else 0
        l, r = one(a), one(a[:, ::-1])
        if l or r:
            x0, w = (l + .8) / 128 if l else 0.0, 1 - ((l + .8) if l else 0) / 128 - ((r + .8) if r else 0) / 128
            b = box or (0.0, 0.0, 1.0)
            return (b[0] + b[2] * x0, b[1] + b[2] * (1 - w) * .4, b[2] * w)
    p = max((edge(col, 42) + .8) / 128 if edge(col, 42) else 0, (edge(row, 16) + .8) / 72 if edge(row, 16) else 0)
    if p < .03:
        return box
    b = box or (0.0, 0.0, 1.0)
    return (b[0] + b[2] * p, b[1] + b[2] * p * .8, b[2] * (1 - 2 * p))


FACE = re.compile(r"interview|talking head|to camera|historian|expert|anchor|reporter|presenter|commentator|\bhost\b|narrator", re.I)


COMMON = {"atlantic", "pacific", "ocean", "earth", "world", "north", "south", "east", "west", "american", "british", "european", "english", "french", "german", "russian", "soviet", "edwardian", "victorian", "vintage", "morse", "january",
          "february", "march", "april", "june", "july", "august", "september", "october", "november", "december"}


def alone(see: str, seen: str) -> list[str]:
    """ชื่อเฉพาะในภาพที่อยากได้ แต่ไม่มีคลิปไหนพูดถึงเลย (คลิปที่ได้ไม่มีคน/สิ่งนี้แน่)"""
    w = re.findall(r"[A-Za-zÀ-ÿ][\w'’-]+", see)
    return [q for q in w[1:] if q[0].isupper() and len(q) >= 4 and q.lower() not in COMMON and q.lower().rstrip("s") not in seen]


def upright(fs: list) -> bool:
    """คลิปมือถือแนวตั้งวางกลางจอ ข้างๆ เป็นภาพเบลอ/ดำ"""
    from PIL import Image
    v = []
    for f in fs:
        with Image.open(f) as im:
            g = np.asarray(im.convert("L").resize((240, 136)), np.float32)
        e = np.abs(np.diff(g, axis=0)).mean(0)
        v.append((max(float(e[:70].mean()), float(e[170:].mean())) + .15) / (float(e[90:150].mean()) + .4))
    return float(np.median(v)) < .33


def scenes(ep: int, v: Path, out: Path, logo: bool = True, tall: bool = False) -> list[dict]:
    """คลิปทั่วไป → ฉาก: ตัดตรงรอยต่อจริง ฉากยาวแบ่งท่อนละ ~5 วิ ภาพตัวแทนไม่ใช่ช่วงภาพซ้อน (eppick ดูแค่คีย์เฟรม → ไฮไลต์บอล 10 นาทีได้ไม่ถึง 60 ฉาก)"""
    import subprocess
    from PIL import Image, ImageFilter
    import footage as FT
    out.mkdir(parents=True, exist_ok=True)
    dur, fps = float(P.probe(v)["duration"] or 0), 3
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(v), "-an", "-vf", f"fps={fps},scale=480:-2", "-q:v", "4", str(out / f"e{ep:04}_%05d.jpg")], capture_output=True, timeout=150)
    fs = sorted(out.glob("e*.jpg"))
    if len(fs) < 12:
        return []
    if not tall and upright(fs[:: max(1, len(fs) // 40)]):
        print(f"🌍 คลิป {ep} เป็นแนวตั้งขอบเบลอ ไม่ใช้")
        return []
    if stamped(fs):
        print(f"🌍 คลิป {ep} มีลายน้ำกลางภาพ ไม่ใช้")
        return []
    H, sm = [], []
    for f in fs:
        with Image.open(f) as im:
            a = np.asarray(im.convert("RGB").resize((32, 18)), np.float32)
        sm.append(a)
        H.append(np.concatenate([np.histogram(a[..., c], 16, (0, 256))[0] for c in range(3)]) / 576)
    H, sm = np.stack(H).astype(np.float32), np.stack(sm)
    s = np.abs(H[1:] - H[:-1]).sum(1) / 3 + np.abs(sm[1:] - sm[:-1]).mean((1, 2, 3)) / 127.5
    cut_ = [0] + [k + 1 for k in range(len(s)) if s[k] > max(.55, 3.2 * float(np.median(s[max(0, k - 9):k + 10]))) and s[k] == s[max(0, k - 1):k + 2].max()] + [len(fs)]
    t0, t1 = FT.usable_span(dur)
    try:
        box = _box(fs[:: max(1, len(fs) // 60)], logo)
    except Exception:
        box = None
    res = []
    for a, b in zip(cut_, cut_[1:]):
        L = (b - a) / fps
        if L < 1.6:
            continue
        m = max(1, round(L / 5.5))
        for q in range(m):
            t = a / fps + L * q / m + (.25 if not q else 0)
            nx = a / fps + L * (q + 1) / m
            k = min(b - 1, int(round((t + min(.9, (nx - t) * .4)) * fps)))
            if not t0 <= t <= t1:
                continue
            with Image.open(fs[k]) as im:
                im = im.convert("RGB")
                g = im.convert("L")
                x = np.asarray(g.resize((96, 54)), np.float32)
                tx = EP._has_text(g) or EP._has_text(np.asarray(im).max(2))
                sharp = float(np.asarray(g.resize((192, 108)).filter(ImageFilter.FIND_EDGES), np.float32).var())
                h = EP._dhash(np.asarray(g.resize((17, 16)), np.float32))
            lo, hi = np.percentile(x, (3, 97))
            res.append({"ep": ep, "video": v, "t": t, "nx": nx, "img": fs[k], "h": h, "mean": float(x.mean()), "range": float(hi - lo), "sharp": sharp, "text": tx,
                        "flat": float((np.abs(x - np.median(x)) < 6).mean()), "box": box, "kdir": str(out / f"e{ep:04}_"), "kfps": fps})
    return res


def _sec(v) -> float:
    m = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(v))]
    return m[-1] + 60 * (m[-2] if len(m) > 1 else 0) + 3600 * (m[-3] if len(m) > 2 else 0) if m else -1.0


def events(b: dict, num: dict[int, dict], cap: float = 95, keep: Path | None = None) -> dict[int, list[tuple[float, float, str]]]:
    """Gemini เปิดดูคลิปจากลิงก์ YouTube โดยตรง (ไม่ต้องอัปโหลด) → สารบัญว่านาทีไหนเกิดอะไร · รู้ว่าลูกไหนประตูที่เท่าไร ซึ่งดูภาพนิ่งอย่างเดียวไม่รู้"""
    t0 = time.time()
    use = [n for n, v in num.items() if 40 <= v["dur"] <= 1500 and not str(v.get("id")).startswith("x_")][:18]  # Gemini เปิดดูเองได้เฉพาะ YouTube

    def one(n: int):
        if cap - (time.time() - t0) < 12:
            return n, []
        try:
            mem = keep / f"{num[n].get('id')}.json" if keep and num[n].get("id") else None  # หาภาพใหม่ในงานเดิม: ไม่ต้องให้ AI ดูคลิปเดิมซ้ำ (เร็วขึ้น · ไม่เปลืองโควตา)
            d = json.loads(mem.read_text(encoding="utf-8")) if mem and mem.is_file() else None
            if not d:
                d = EP._gem(EVENTS.format(about=b["about"] + (f" The narration also covers: {num[n]['topics'][:300]}. Footage of any of those subjects counts as the same story, answer same: yes." if num[n].get("topics") and b["genre"] not in WORLD else "") + (f" When: {b['when']}." if b["when"] != "-" else "") + (f" Not to be confused with: {b['beware']}." if b["beware"] != "-" else "")), [{"file_data": {"file_uri": f"https://www.youtube.com/watch?v={num[n]['id']}"}}], min(60, cap - (time.time() - t0)), 45, gen={"mediaResolution": "MEDIA_RESOLUTION_LOW"})
                if mem and d.get("events"):
                    keep.mkdir(parents=True, exist_ok=True)
                    mem.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            num[n]["same"], num[n]["talk"] = str(d.get("same") or "").lower(), d.get("talk") is True
            num[n]["made"] = d.get("made") is True
            num[n]["ads"] = 2 if d.get("ads") is True or d.get("vertical") is True or num[n]["made"] and b["genre"] not in ("anime", "game") else 1 if d.get("subs") is True else 0
            ev = []
            for e in d.get("events") or []:
                a, z = _sec(e[0]), _sec(e[1])
                if 0 <= a < num[n]["dur"] + 5 and str(e[2]).strip():
                    ev.append((a, max(z, a + 2), str(e[2])[:110]))
            return n, ev
        except Exception as e:
            print(f"🌍 ดูสารบัญคลิป {n} ไม่ได้:", str(e)[:90])
            return n, []
    ex = ThreadPoolExecutor(4)
    fs = [ex.submit(one, n) for n in use]
    wait(fs, timeout=cap)
    ex.shutdown(wait=False, cancel_futures=True)
    out = {}
    for f in fs:
        if f.done() and not f.cancelled() and not f.exception():
            n, ev = f.result()
            if ev:
                out[n] = ev
    print(f"⏱ 🌍 สารบัญเหตุการณ์ {len(out)}/{len(use)} คลิป รวม {sum(map(len, out.values()))} จังหวะ · {time.time() - t0:.0f} วิ")
    return out


def link(b: dict, ev: dict[int, list], num: dict[int, dict], pl: list[dict], lines: dict[int, str], cap: float = 60) -> dict[int, list[tuple[int, float, float]]]:
    """ประโยค → [(คลิป, เริ่ม, จบ)] จังหวะที่ตรงกับเรื่อง"""
    t0, out = time.time(), {}
    if not ev:
        return out

    def one(k: int) -> None:
        ms = [(n, *e) for n in ev for e in ev[n] if k in num[n]["parts"] or num[n].get("mine")]
        if b["genre"] in WORLD and len(ms) < 150:  # เรื่องเดียวกันทั้งคลิป → ฉากจากคลิปของช่วงอื่นก็ใช้ได้
            far = [(n, *e) for n in ev for e in ev[n] if not (k in num[n]["parts"] or num[n].get("mine"))]
            ms += far[k % 3:: max(1, len(far) // (200 - len(ms)))]
        if not ms:
            return
        pr = LINK.format(about=b["about"], lines="\n".join(f"{i}. {lines[i][:200]}" for i in pl[k]["ids"]),
                         events="\n".join(f"M{q + 1} | {'clip ' + str(m[0])} {int(m[1] // 60)}:{int(m[1] % 60):02} | {m[3]}" for q, m in enumerate(ms[:240])))
        try:
            d = _ai(pr, max(10, cap - (time.time() - t0)))
        except Exception as e:
            print("🌍 จับคู่เหตุการณ์พลาด:", str(e)[:90])
            return
        for x in d.get("lines") or []:
            try:
                i = int(x["id"])
                q = [int(re.sub(r"\D", "", str(m))) - 1 for m in x.get("m") or []]
            except (KeyError, TypeError, ValueError):
                continue
            if i in lines:
                out[i] = [ms[z][:3] for z in q if 0 <= z < len(ms)][:3]
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, range(len(pl))))
    print(f"⏱ 🌍 ประโยคที่รู้จังหวะแน่ {sum(bool(v) for v in out.values())}/{len(lines)} · {time.time() - t0:.0f} วิ")
    return out


def exact(at: dict[int, list], vids: dict[int, Path], out: Path, cap: float = 40) -> list[dict]:
    """จังหวะที่สารบัญชี้ → ฉากของจังหวะนั้นตรงๆ (ลูกประตู = ช่วงสำคัญสุด แต่ตัวแบ่งฉากมักตัดทิ้งเพราะสั้น/มีกราฟิกมุมจอ) · ต่อเนื่องข้ามมุมกล้องได้"""
    import subprocess
    from PIL import Image
    out.mkdir(parents=True, exist_ok=True)
    t0, want = time.time(), sorted({(n, a, z) for g in at.values() for n, a, z in g if n in vids})

    def one(x):
        n, a, z = x
        f = out / f"x{n:03}_{int(a * 10):06}.jpg"
        if time.time() - t0 > cap:
            return None
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{a + min(1.5, (z - a) * .4):.2f}", "-i", str(vids[n]), "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", str(f)], capture_output=True, timeout=20)
        if not f.is_file():
            return None
        with Image.open(f) as im:
            g = im.convert("L")
            x_ = np.asarray(g.resize((96, 54)), np.float32)
            h = EP._dhash(np.asarray(g.resize((17, 16)), np.float32))
        if x_.mean() < 18 or np.percentile(x_, 97) - np.percentile(x_, 3) < 40:
            return None
        return {"ep": n, "video": vids[n], "t": a, "nx": z, "img": f, "h": h, "mean": float(x_.mean()), "range": 99.0, "sharp": 99.0, "text": False, "flat": 0.0, "box": None, "sure": True, "len": max(2.5, z - a)}
    with ThreadPoolExecutor(4) as ex:
        return [f for f in ex.map(one, want) if f]


# ───────── ทั้งกระบวนการ ─────────

def run(d: Path, sh: list[dict], want: list[int], urls: list[str], title: str, series: dict | None, store: Path, wk: Path,
        say=lambda p, m: None, cap: float = CAP) -> dict | None:
    """ใส่ฟุตเทจให้ช็อต want ของ sh (แก้ในตัว) → สรุปผล · None = ทำไม่ได้ ใช้วิธีเดิม"""
    import castcheck as CC
    import smart as SM
    t0, sec = time.time(), {}
    left = lambda: cap - (time.time() - t0)
    if len(want) < 8 or not SM.ready():
        return None

    def lap(k, t):
        sec[k] = round(time.time() - t)
    say(1, "🌍 AI อ่านบททั้งเรื่อง")
    t = time.time()
    b = brief(title, [x["text"] for x in sh if not x.get("head") and x.get("text")])
    blocks = _blocks(sh, want)
    if b["genre"] not in WORLD:
        blocks = _parts(blocks, sh)
    say(4, f"🌍 วางแผนภาพ {len(blocks)} ช่วง")
    pl = plan(b, blocks, sh)
    lap("plan", t)
    say(10, "🌍 ค้นฟุตเทจของแต่ละช่วง")
    t = time.time()
    vs = find(b, pl, [u for u in urls if not re.search(r"[?&]list=", u)][:5])
    lap("search", t)
    if len(vs) < 2:
        return None
    t, num = time.time(), {n + 1: v for n, v in enumerate(vs.values())}
    pre: dict = {}
    kx = ThreadPoolExecutor(4)

    def look(n: int, f: Path) -> None:
        def go():
            try:
                fr_ = scenes(n, f, wk / "keys" / f"e{n:04}", b["genre"] not in ("sports", "game"), bool(b.get("comic")))  # หน้าคอมมิกเป็นแนวตั้งอยู่แล้ว
                if b.get("comic"):  # 💬 กรอบคำพูดในหน้าคอมมิก ≠ ซับฝัง (เดิมทิ้งหน้าคอมมิก 76-93% ของทุกคลิป)
                    sub_ = captioned([x["img"] for x in fr_])
                    if sub_ > .6:
                        print(f"🌍 คลิป {n} มีซับฝังแถบล่าง ({sub_:.0%} ของภาพ) ใช้เมื่อไม่มีคลิปอื่นเท่านั้น")
                    for x in fr_:
                        x["text"], x["sub"] = False, sub_ > .6
                return fr_
            except Exception as e:
                print(f"🌍 ดูคลิป {n} ไม่ได้:", str(e)[:100])
                return []
        pre[n] = kx.submit(go)
    heard = None
    if b["genre"] not in ("sports", "game", "music"):  # 🗣 คลิปเล่าเรื่อง: ภาพตรงกับที่กำลังพูด
        import narr as NR
        heard = NR.Heard({n: v for n, v in num.items() if v.get("mine") or not re.search(r"[\u0e00-\u0e7f]{4}", v["title"])}, store, wk / "wav")  # คลิปเล่าเรื่องของช่องไทยด้วยกัน: ไม่ตามภาพเขาทีละประโยค
    evx = ThreadPoolExecutor(1)  # ดูสารบัญเหตุการณ์คู่ไปกับการโหลด
    evf = evx.submit(events, b, num, 95, d / "any_ev")
    evx.shutdown(wait=False)
    vids = EP.download([(n, v["id"]) for n, v in num.items()], store, wk / "dl", lambda p, m: say(14 + p * .2, "🌍 " + m.replace("ตอน", "คลิป")), min(260, left() * .4), look, {v["id"]: v["url"] for v in num.values() if v.get("url")})
    lap("load", t)
    if len(vids) < 2:
        kx.shutdown(wait=False, cancel_futures=True)
        return None
    at, ev_ = {}, {}
    px, lf, wf = ThreadPoolExecutor(3), None, None  # ⚡ จับคู่เหตุการณ์ · จับคู่คำพูด · แตกฉาก ทำพร้อมกัน (เดิมต่อคิวกัน ~1-2 นาที)
    try:
        got_ = evf.result(timeout=max(5, min(45, left() * .15)))
        off = {n for n in vids if not num[n].get("mine") and (num[n].get("same") == "no" or num[n].get("talk") or b.get("comic") and num[n].get("made"))}
        m_ = re.search(r"\b(\d{1,2})\s*[-–]\s*(\d{1,2})\b(?!\s*[-–]\s*\d)", b["about"]) if b["genre"] == "sports" else None
        if m_:  # Gemini ไม่ได้เปิดดูให้ (โควตาหมด) → เอาเฉพาะคลิปที่ชื่อบอกสกอร์เดียวกัน กันแมตช์อื่นของสองทีมนี้
            ok_ = {n for n in vids if any({x, y} == {m_[1], m_[2]} for x, y in re.findall(r"\b(\d{1,2})\s*[-–]\s*(\d{1,2})\b", num[n]["title"]))}
            blind = {n for n in vids if n not in ok_ and "same" not in num[n] and not num[n].get("mine")}
            if len(ok_ - off) >= 2:
                for n in blind:
                    num[n]["same"] = "no"
                off |= blind
        for n in off:
            print(f"🌍 ไม่ใช้คลิป {n}: {'คนละเหตุการณ์' if num[n].get('same') == 'no' else 'การ์ตูน/ภาพ AI ที่ช่องทำเอง' if num[n].get('made') else 'คนพูด/สัมภาษณ์'} | {num[n]['title'][:60]}")
        if len(vids) - len(off) >= 2:
            vids = {n: f for n, f in vids.items() if n not in off}
        need, out_ = 1.6 * (float(sh[-1].get("end") or 0) or 600), []
        for n in sorted((n for n in vids if num[n].get("ads") and not num[n].get("mine")), key=lambda n: -num[n]["ads"]):  # โฆษณาทับ/แนวตั้งขอบเบลอก่อน แล้วค่อยซับฝัง → ทิ้งเท่าที่คลิปอื่นยังพอใช้
            if len(vids) > 2 and sum(num[q]["dur"] for q in vids if q != n) >= need * (1.6 if num[n]["ads"] == 1 else 1):
                vids = {q: f for q, f in vids.items() if q != n}
                out_.append(n)
        if out_:
            print(f"🌍 ไม่ใช้คลิปที่มีโฆษณา/ซับทับ หรือเป็นแนวตั้ง {out_}")
        ev_ = {n: e for n, e in got_.items() if n in vids}
        lf = px.submit(link, b, ev_, num, pl, {i: sh[i]["text"] for q in pl for i in q["ids"]})
    except Exception as e:
        print("🌍 ไม่มีสารบัญเหตุการณ์ ใช้ภาพอย่างเดียว:", str(e)[:80] or type(e).__name__)
    if heard:
        def words_(vs_=dict(vids)):
            hd = {n: f for n, f in vs_.items() if n in heard.num}
            ok_ = {n: pre[n].result() for n in hd if n in pre and pre[n].done() and not pre[n].cancelled()}
            weak = {n for n, q in ok_.items() if len(q) < 8 or q[0].get("sub")}  # คลิปที่ไม่มีฉากให้ใช้/ซับฝัง: ไม่เปลืองโควตาฟัง
            hd = {n: f for n, f in hd.items() if n not in weak} if len(hd) - len(weak) >= 2 else hd
            wd_ = heard.get(hd) if hd else {}
            return NR.match(b["about"], {i: sh[i]["text"] for q in pl for i in q["ids"]}, wd_, num, pl, min(70, left() * .15), keep=d / "any_ev") if wd_ else {}
        wf = px.submit(words_)
    t = time.time()
    fr = EP.pool(vids, wk / "keys", lambda p, m: say(34 + p * .12, "🌍 " + m.replace("ตอน", "คลิป")), min(200, left() * .35), per=420 if b.get("comic") else 260, pre=pre, clips=True)
    kx.shutdown(wait=False, cancel_futures=True)
    fr = [f for f in fr if f["ep"] in vids]
    try:
        at = lf.result(timeout=max(5, min(75, left() * .15))) if lf else {}
    except Exception as e:
        print("🌍 จับคู่เหตุการณ์ไม่ทัน ใช้ภาพอย่างเดียว:", str(e)[:80] or type(e).__name__)
    if at:
        box_, kd_ = {f["ep"]: f["box"] for f in fr}, {f["ep"]: {"kdir": f["kdir"], "kfps": f["kfps"]} for f in fr if f.get("kdir")}
        have = {f["ep"] for f in fr}
        at = {i: [x for x in g if x[0] in have] for i, g in at.items()}
        fr += [{**f, **kd_.get(f["ep"], {}), "box": box_.get(f["ep"]), **({"clean": True} if b["genre"] == "sports" else {})} for f in exact(at, vids, wk / "keys" / "exact")]  # กีฬา: ป้ายสกอร์/ชื่อคนยิงของการถ่ายทอด = ปกติ
    lap("look", t)
    if len(fr) < 20:
        return None
    if b.get("comic"):
        ok_ = [f for f in fr if f["ep"] not in {x["ep"] for x in fr if x.get("sub")}]
        if len(ok_) >= max(120, 1.5 * len(want)) and len({f["ep"] for f in ok_}) >= 2:
            fr = ok_
    fkf = px.submit(fake_ask, fr) if b.get("comic") and left() > 150 else None
    t = time.time()
    say(46, f"🌍 การ์ดจอดู {len(fr)} ฉาก")
    I = SM.eye_image([f["img"] for f in fr], lambda p, m: say(46 + p * .12, "🌍 " + m), fast=True)
    said: dict[int, list] = {}
    if wf:
        t_ = time.time()
        try:
            said = wf.result(timeout=max(5, min(80, left() * .2)))
            have_ = {f["ep"] for f in fr}
            said = {i: g for i, q in said.items() if (g := [x for x in q if x[0] in have_])}
        except Exception as e:
            print("🗣 ใช้คำพูดของคลิปต้นทางไม่ได้:", str(e)[:100] or type(e).__name__)
        lap("words", t_)
    gm = GAMEY if b["genre"] in WORLD else GAMEY + ["a silent film title card, white words on a black background", "a page of printed text"]
    if b.get("comic"):
        gm = C_BAD
    T = SM.eye_text(TALK + gm + REAL + (C_REAL if b.get("comic") else []))
    z = I @ T.T
    a, c = len(TALK), len(TALK) + len(gm)
    bad = np.maximum(z[:, :a].max(1), z[:, a:c].max(1)) - z[:, c:].max(1)
    if b.get("genre") == "game":
        bad = z[:, :a].max(1) - z[:, c:].max(1)
    keep = [i for i in range(len(fr)) if bad[i] <= .02]
    print(f"🌍 ตัดคนพูดหน้ากล้อง/การ์ดตัวหนังสือ {len(fr) - len(keep)}/{len(fr)} ฉาก")
    if len(keep) >= max(20, .25 * len(fr)):
        fr, I, bad = [fr[i] for i in keep], I[keep], bad[keep]
    px.shutdown(wait=False)
    if fkf:
        try:
            fkf.result(timeout=45)
        except Exception as e:
            print("🌍 แยกการ์ตูนวาดเองไม่ทัน:", str(e)[:80] or type(e).__name__)
        fk = fakes(fr, I)
        keep = [i for i in range(len(fr)) if not fk[i]]
        if len(fr) > len(keep) >= max(80, 3 * len(want)) and len({fr[i]["ep"] for i in keep}) >= 3:
            fr, I, bad = [fr[i] for i in keep], I[keep], bad[keep]
        elif fk.any():
            bad = bad + .1 * fk
    if b["genre"] not in WORLD:
        talk = [(n, x_ - 1, y_ + 1) for n, e in ev_.items() for x_, y_, s_ in e if FACE.search(s_)]  # สารบัญบอกว่าช่วงนี้คนนั่งให้สัมภาษณ์
        keep = [i for i, f in enumerate(fr) if not any(n == f["ep"] and x_ <= f["t"] <= y_ for n, x_, y_ in talk)]
        if len(fr) > len(keep) >= max(20, .3 * len(fr)):
            print(f"🌍 ตัดช่วงคนให้สัมภาษณ์ {len(fr) - len(keep)} ฉาก")
            fr, I, bad = [fr[i] for i in keep], I[keep], bad[keep]
        nb = 0
        for f in fr:
            try:
                q = bars(f["img"], f.get("box"))
            except Exception:
                continue
            if q != f.get("box"):
                f["box"], nb, f["thin"] = q, nb + 1, q[2] < .6  # ภาพแคบกลางจอ (แนวตั้ง) = ขยายแล้วแตก ไม่ใช้
        keep = [i for i, f in enumerate(fr) if not f.get("thin") and not (f.get("range", 99) < 60 or f.get("flat", 0) > .6)]  # ท้องฟ้าโล่ง/ภาพขาวโพลน = จอว่าง ไม่มีอะไรให้ดู
        if len(fr) > len(keep) >= max(20, .3 * len(fr)):
            fr, I, bad = [fr[i] for i in keep], I[keep], bad[keep]
        if nb:
            print(f"🌍 ฉากเก่ามีขอบดำ: ตัดขอบ {sum(1 for f in fr if f.get('box'))} · แคบเกินไม่ใช้ {nb - sum(1 for f in fr if 'thin' in f)}")
    ids = [i for q in pl for i in q["ids"]]
    of = {i: k for k, q in enumerate(pl) for i in q["ids"]}
    lines = [sh[i]["text"] for i in ids]
    see = [pl[of[i]]["see"].get(i) or f"{sh[i].get('search') or ''} {sh[i].get('show') or ''}".strip() or pl[of[i]]["topic"] or sh[i]["text"] for i in ids]
    hero = [str(v).split("(")[0].strip() for v in b.get("entities") or [] if str(v).strip()][:1]
    for q, i in enumerate(ids):  # 👋 ทักทาย/ชวนติดตาม → ภาพเด่นของตัวเรื่อง ไม่ใช่โทรศัพท์/ปุ่มกด/คนนั่งหน้าคอม
        if hero and (EP.BYE.search(sh[i]["text"]) or re.search(r"\b(?:smartphone|phone|button|subscribe|laptop|computer|headphones|youtube|screen)\b", see[q], re.I) and not re.search(r"phone|computer|laptop|youtube|software|app\b", b["about"], re.I)):
            see[q] = f"{hero[0]}, striking iconic {'comic cover or splash page' if b.get('comic') else 'close-up shot'}, instantly recognisable, looking at the viewer"
    lens = []
    allv = [k for k, x in enumerate(sh) if not x.get("head") and (x.get("text") or "").strip()]
    nxt = {a_: b_ for a_, b_ in zip(allv, allv[1:])}
    for i in ids:
        e = float(sh[nxt[i]].get("start") or 0) if i in nxt else float(sh[i].get("end") or 0)
        lens.append(min(15.0, max(.8, e - float(sh[i].get("start") or 0))))
    mine = [n for n, v in num.items() if v.get("mine")]
    vp = [([n for n, v in num.items() if of[i] in v["parts"] and not v.get("mine") and n in vids] + mine)[:4] for i in ids]
    if b["genre"] in WORLD:
        vp = [v + [n for n in vids if n not in v] for v in vp]
    if said:  # คลิปที่เล่าประโยคนี้อยู่ = ต้นทางหลักของประโยคนี้
        vp = [list(dict.fromkeys([x_[0] for x_ in said.get(i) or [] if x_[3] > 1] + v)) for i, v in zip(ids, vp)]
    if hasattr(series, "result"):  # ค้นข้อมูลเรื่องคู่ไปกับการอ่านบท
        try:
            series = series.result(timeout=30) or None
        except Exception:
            series = None
    w = CC.work_of(series) if series else None
    nm = CC.named(lines, w, 20) if w else [[] for _ in lines]
    names = [[w["chars"][k]["name"] for k in g] for g in nm]
    must = [q for q, _ in CC.needs(nm)] if w else [[] for _ in lines]
    ev = CC.eye([f["img"] for f in fr], w, wk / "refs") if w else {}
    S = EP.scores(fr, see, lines, vp, must, ev, I) - np.clip(bad, 0, .1)[None, :]
    for r_, i in enumerate(ids):  # ⏱ จังหวะที่รู้แน่จากสารบัญ → นำหน้าภาพที่แค่คล้าย
        for q, (n, a_, z_) in enumerate(at.get(i) or []):
            for j, f in enumerate(fr):
                if f["ep"] == n and (f["t"] == a_ if f.get("sure") else a_ - 1.5 <= f["t"] <= max(z_, a_ + 3)):
                    S[r_, j] += (.10, .07, .05)[q] + (.05 if f.get("sure") else 0)
    if said:
        for r_, i in enumerate(ids):
            if said.get(i):
                S[r_] += np.array([NR.inside(f, said[i]) for f in fr], np.float32)
    if b.get("comic"):  # เรื่องจากคอมมิก: หน้าคอมมิกจริงมาก่อนภาพหนัง/ภาพเหมือนจริง (ยกเว้นประโยคที่พูดถึงหนัง) · หน้าเล็กบนพื้นเบลอไว้หลังสุด
        q_ = SM.eye_text(C_REAL + C_LIVE)
        g_ = I @ q_.T
        live_ = np.clip((g_[:, len(C_REAL):].max(1) - g_[:, :len(C_REAL)].max(1)) * 4 + .04, 0, .3)
        with ThreadPoolExecutor(6) as ex:
            thin_ = np.array([.08 if v < .5 else 0 for v in ex.map(lambda f: spread(f["img"]), fr)], np.float32)
        for f, v in zip(fr, thin_):
            f["small"] = bool(v)
        S -= thin_[None, :] + live_[None, :] * np.array([0 if FILM.search(x) else 1 for x in see], np.float32)[:, None]
        print(f"🌍 คอมมิก: ภาพเหมือนจริง {int((live_ > .04).sum())} · หน้าเล็กพื้นเบลอ {int((thin_ > 0).sum())} จาก {len(fr)} ฉาก (ใช้เมื่อไม่มีตัวอื่น)")
    cand = EP.shortlist(S, fr, 9)
    lap("gpu", t)
    t = time.time()
    rf = CC.refs(w, [k for k, _ in Counter(k for q in nm for k in q).most_common()], wk / "refs") if w and any(nm) else []
    refs = [{"name": w["chars"][x["k"]]["name"], "img": x["img"]} for x in rf]
    tpl = CHOOSE.format(title=(b["about"] + (f" When: {b['when']}." if b["when"] != "-" else "") + (f" Do not confuse with: {b['beware']}." if b["beware"] != "-" else "")).replace("{", "(").replace("}", ")"),
                        more=C_PICK if b.get("comic") else "",
                        refs="The first sheets hold R tiles: official portraits, proof of who is who: {refs}" if refs else "")
    memo: dict = {j: f["len"] for j, f in enumerate(fr) if f.get("sure")}
    end_ = EP.prefill(memo, cand, fr)
    ai = EP.ai_pick(lines, [s + (" (the exact moment is among the candidates)" if at.get(i) or said.get(i) else "") for s, i in zip(see, ids)], cand, fr, title, refs, names, min(200, left() * .45), lambda p, m: say(58 + p * .17, "🌍 " + m), extra=min(120, max(0, left() * .2)), tpl=tpl)
    lap("pick", t)
    end_()
    t, ban = time.time(), set()
    for i, k in enumerate(ids):  # สารบัญเห็นทั้งคลิป (รู้ว่าลูกไหนประตูที่เท่าไร) · ภาพนิ่งบอกไม่ได้ → จังหวะที่ชี้ตรงนำหน้า
        if at.get(k):
            pos = {(n, a_): q for q, (n, a_, _) in enumerate(at[k])}
            x_ = sorted((j for j in cand[i] if fr[j].get("sure") and (fr[j]["ep"], fr[j]["t"]) in pos), key=lambda j: pos[(fr[j]["ep"], fr[j]["t"])])
            yes = ai.get(i) or []
            ai[i] = list(dict.fromkeys([j for j in x_ if j in yes] + x_[:1] + yes + x_))[:5]
    for i, k in enumerate(ids):  # 🗣 ฉากในจังหวะที่คลิปต้นทางเล่าประโยคนี้พอดี: AI เห็นด้วย = มาก่อน · AI ไม่ได้ดู/ว่าไม่มี = ใช้ฉากที่ตรงจังหวะสุด
        if sum(x_[3] > 1 for x_ in said.get(k) or []):
            in_ = {j: NR.inside(fr[j], said[k]) for j in cand[i]}
            top = sorted((j for j in in_ if in_[j] >= .10), key=lambda j: -float(S[i, j]))
            yes = ai.get(i) or []
            if any(not fr[j].get("small") for j in top + yes):  # หน้าเล็กบนพื้นเบลอ: ใช้เมื่อไม่มีฉากเต็มจอ
                top, yes = [j for j in top if not fr[j].get("small")], sorted(yes, key=lambda j: bool(fr[j].get("small")))
            if top and (yes or i not in ai or b.get("comic") and said[k][0][3] == 3):
                ok_ = [j for j in yes if in_.get(j, 0) >= .10 and not fr[j].get("small")]
                ai[i] = list(dict.fromkeys(ok_ + (top[:1] + yes[:1] if b.get("comic") and said[k][0][3] == 3 else yes[:1] + top[:1]) + top[1:2] + yes))[:5]
    none = {i for i in range(len(ids)) if i in ai and not ai[i]}  # AI ดูแล้วไม่มีฉากไหนตรง → เว้นให้ภาพนิ่ง/กราฟิก
    live = [i for i in range(len(ids)) if i not in none]
    if len(live) < 5:
        return None

    def go():
        sg, db = EP.assign(S[live], [cand[i] for i in live], {k: ai[i] for k, i in enumerate(live) if i in ai}, fr, [lens[i] for i in live], None if b["genre"] in ("sports", "game") else I, ban=ban, memo=memo, wide=b["genre"] in ("sports", "game"), soft=.9 if b.get("comic") else 0.0 if b["genre"] in WORLD else .885)
        return sg, db
    seg, doubt = go()
    for _ in range(3):
        if left() < 90:
            break
        js = [(i, j, a_) for i, g in enumerate(seg) for j, a_ in g if "clean" not in fr[j]]
        with ThreadPoolExecutor(6) as ex:
            for (i, j, a_), dirty in zip(js, ex.map(lambda q: EP._texty(fr[q[1]], q[2], not b.get("comic")), js)):
                fr[j]["clean"] = not dirty
        if left() > 120 and b["genre"] not in ("sports", "game"):
            look_ = {j for _, j, _ in js if fr[j].get("clean")}
            pop_ = popups(fr, sorted(look_))
            for ep, k in Counter(fr[j]["ep"] for j in pop_).items():  # คลิปที่โดนเกินครึ่งของที่หยิบมา → เลิกใช้ทั้งคลิป ไม่ใช่ไล่เปลี่ยนทีละฉาก
                rest = [f["ep"] for j, f in enumerate(fr) if f["ep"] != ep and f.get("clean") is not False and j not in pop_]
                if k >= 4 and k >= .5 * sum(fr[j]["ep"] == ep for j in look_) and len(rest) >= 3 * len(live) and sum(v >= .5 * len(live) for v in Counter(rest).values()) >= 3:  # ต้องเหลือภาพพอ ≥3 คลิป ไม่งั้นภาพวนซ้ำ
                    pop_ |= {j for j, f in enumerate(fr) if f["ep"] == ep}
                    print(f"🚫 คลิป {ep} มีตัวหนังสือ/ป้ายของช่องอื่นทับเกือบทั้งคลิป → ไม่ใช้")
            for j in pop_:
                fr[j]["clean"] = False
        for f in fr:
            f.pop("peek", None)
        dirt = {j for j, f in enumerate(fr) if f.get("clean") is False}
        if not any(j in dirt for g in seg for j, _ in g):
            break
        ban |= {(q, j) for j in dirt for q in range(len(live))}
        seg, doubt = go()
    sc = {i: float(S[live[i], seg[i][0][0]]) for i in range(len(live)) if seg[i]}
    sure_ = sorted(sc[i] for i in sc if i not in doubt)
    lim = sure_[len(sure_) // 4] if len(sure_) > 7 else 0.0
    for i in sorted((i for i in doubt if i in sc), key=lambda i: sc[i]):  # ฉากที่ AI เลือกถูกใช้ไปแล้ว ตัวสำรองคะแนนต่ำ → เว้นให้ภาพนิ่ง (แต่คงฟุตเทจไว้อย่างน้อย 60%)
        if sc[i] >= lim or sum(bool(g) for g in seg) <= .6 * len(ids):
            break
        seg[i] = []
    doubt = {i for i in doubt if seg[i]}
    gap = [i for i in range(len(ids)) if i in none or not seg[live.index(i)]]  # ประโยคตัวเลข/ความเห็น: ฉากจริงของเรื่องเดียวกันที่ยังไม่ใช้ ดีกว่าค้างภาพเดิม
    if gap and sc:
        lim = float(np.median(list(sc.values()))) - (.12 if b["genre"] in WORLD else .05)
        took = {j for g in seg for j, _ in g} | {j for _, j in ban}
        busy_ = [(fr[j]["ep"], fr[j]["t"], fr[j]["t"] + a_) for g in seg for j, a_ in g]
        ok_ = [j for j in range(len(fr)) if j not in took and not any(e == fr[j]["ep"] and x_ - 2 < fr[j]["t"] < z_ + 1 for e, x_, z_ in busy_) and num[fr[j]["ep"]].get("same", "yes") != "no"]
        lv = {k: i for k, i in enumerate(gap)}
        s2, _ = EP.assign(S[np.ix_(gap, ok_)], [[int(q) for q in np.argsort(-S[i][ok_])[:9]] for i in gap], {}, [fr[j] for j in ok_], [lens[i] for i in gap], None if b["genre"] in ("sports", "game") else I[ok_], wide=b["genre"] in ("sports", "game"), soft=.9 if b.get("comic") else 0.0 if b["genre"] in WORLD else .885) if len(ok_) > 3 else ([[] for _ in gap], set())
        add = 0
        for k, g in enumerate(s2):
            if g and float(S[lv[k], ok_[g[0][0]]]) >= lim and left() > 60:
                g = [(ok_[j], a_) for j, a_ in g]
                if any(EP._texty(fr[j], a_, not b.get("comic")) for j, a_ in g):
                    continue
                if lv[k] in none:
                    none.discard(lv[k])
                    live.append(lv[k])
                    seg.append(g)
                else:
                    seg[live.index(lv[k])] = g
                add += 1
        print(f"🌍 เติมประโยคที่ว่างด้วยฉากจริงของเรื่องเดียวกัน {add}/{len(gap)}")
    if b["genre"] not in WORLD and ev_:  # คลิปที่ได้ไม่มีคน/สิ่งที่ประโยคพูดถึง → ใช้รูปจริงของสิ่งนั้น ดีกว่าภาพอื่นที่ไม่เกี่ยว
        seen = " ".join([b["about"] if len(b.get("entities") or []) < 3 else "", *(num[n]["title"] for n in vids), *(s_ for e in ev_.values() for *_, s_ in e)]).lower()
        odd = sorted((i for i in range(len(ids)) if i in live and seg[live.index(i)] and not at.get(ids[i]) and not said.get(ids[i]) and pl[of[ids[i]]]["see"].get(ids[i]) and alone(see[i], seen)), key=lambda i: float(S[i, seg[live.index(i)][0][0]]))[:max(2, len(ids) // 7)]
        for i in odd:
            seg[live.index(i)] = []
        doubt = {i for i in doubt if seg[i]}
        if odd:
            print(f"🌍 ใช้รูปจริงแทน {len(odd)} ประโยค: " + ", ".join(alone(see[i], seen)[0] for i in odd))
    lap("check", t)
    t, own, done = time.time(), d / "own", [0]
    own.mkdir(exist_ok=True)

    def make(i: int) -> str:
        if not seg[i]:
            return ""
        out = own / f"foot_{ids[live[i]]:03}.mp4"
        try:
            k_ = prebox(fr[seg[i][0][0]], seg[i][0][1], b["genre"] in WORLD) if b["genre"] not in ("sports", "game") and len(seg[i]) == 1 else None
            if k_:
                if k_[2]:
                    return ""
                j = seg[i][0][0]
                fr[j] = {**fr[j], "box": k_[0]}
            EP.cut(seg[i], fr, out)
            if k_:
                if k_[1]:
                    _fill(out, k_[1])
            elif b["genre"] not in ("sports", "game") and len(seg[i]) == 1:  # ตรวจคลิปที่ตัดแล้วอีกที: ขอบดำที่โผล่กลางฉาก
                q = bars(out.with_suffix(".png"), None) if b["genre"] not in WORLD else framed(out)
                if q and q[2] < .6:
                    return ""
                if q:
                    j, o_ = seg[i][0][0], fr[seg[i][0][0]].get("box") or (0.0, 0.0, 1.0)
                    if o_[2] * q[2] >= .5:
                        fr[j] = {**fr[j], "box": (o_[0] + o_[2] * q[0], o_[1] + o_[2] * q[1], o_[2] * q[2])}
                        EP.cut(seg[i], fr, out)
                q = unbar(out)
                j, o_ = seg[i][0][0], fr[seg[i][0][0]].get("box") or (0.0, 0.0, 1.0)
                if q and o_[2] * q[2] >= .5:
                    fr[j] = {**fr[j], "box": (o_[0] + o_[2] * q[0], o_[1] + o_[2] * q[1], o_[2] * q[2])}
                    EP.cut(seg[i], fr, out)
            return out.name
        except Exception as e:
            print(f"🌍 ตัดฉากของช็อต {ids[live[i]] + 1} ไม่ได้:", str(e)[:100])
            return ""
        finally:
            done[0] += 1
            say(82 + 15 * done[0] / len(live), f"🌍 ตัดฉาก {done[0]}/{len(live)}")
    with ThreadPoolExecutor(6 if P._has_nvenc() else 3) as ex:
        nms = list(ex.map(make, range(len(live))))
    n = 0
    for i, f in enumerate(nms):
        x = sh[ids[live[i]]]
        if x.get("pin") or not f:
            continue
        for key in ("own", "auto", "auto_alts", "hold", "srs"):
            x.pop(key, None)
        x["own"], x["doubt"] = f, i in doubt
        n += 1
    for i in ids:  # คำค้นภาพนิ่งของประโยคที่เว้นไว้ → ใช้ภาพที่วางแผนตามเรื่องจริง
        if not sh[i].get("own") and pl[of[i]]["see"].get(i):
            sh[i]["show"] = pl[of[i]]["see"][i]
    try:
        import imgcheck as IC
        IC.subs_ok(own, [f for f in nms if f])
    except Exception:
        pass
    lap("cut", t)
    use = [j for g in seg for j, _ in g]
    st = {"genre": b.get("genre"), "about": b["about"], "shots": len(ids), "matched": n, "videos": len({fr[j]["ep"] for j in use}), "distinct": len(set(use)), "empty": len(ids) - n, "exact": sum(bool(at.get(i)) for i in ids), "said": sum(any(x_[3] > 1 for x_ in said.get(i) or []) for i in ids), "comic": bool(b.get("comic")),
          "doubt": len(doubt), "sec": sec, "total": round(time.time() - t0),
          "idle": [v["url"] for k, v in num.items() if v.get("mine") and v.get("url") and k not in {fr[j]["ep"] for j in use}]}  # ลิงก์ของบอสที่ไม่ได้ใช้สักช็อต → บอกที่หน้าเสร็จ
    try:
        import picks as PK
        PK.save_alts(d, [sh[i] for i in ids], S, ai, fr, [seg[live.index(i)] if i in live else [] for i in range(len(ids))], E=None if b["genre"] in ("sports", "game") else I)  # 🖼 ฉากสำรองให้บอสแตะเลือก
    except Exception as e:
        print("🖼 เก็บฉากสำรองไม่ได้:", str(e)[:100])
    try:
        EP.sheet(seg, fr, doubt, d / "any_sheet.jpg")
        (d / "any_report.json").write_text(json.dumps({**st, "brief": b, "videos_": [{"n": k, **{q: v[q] for q in ("id", "title", "ch", "parts") if q in v}} for k, v in num.items()],
                                                       "blocks": [{"topic": q["topic"], "queries": q["queries"], "ids": q["ids"]} for q in pl],
                                                       "lines": [{"id": ids[i], "text": lines[i], "see": see[i], "ai": ai.get(i) is not None, "none": i in none, "at": [[n_, round(x_), round(y_)] for n_, x_, y_ in at.get(ids[i]) or []], "said": [[n_, round(x_), round(y_), s_] for n_, x_, y_, s_ in said.get(ids[i]) or []],
                                                                  "seg": [[fr[j]["ep"], round(fr[j]["t"], 1), round(a_, 1)] for j, a_ in (seg[live.index(i)] if i in live else [])]} for i in range(len(ids))]}, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        print("🌍 เขียนรายงานไม่ได้:", str(e)[:100])
    EP._store(store)
    print(f"⏱ 🌍 ฟุตเทจทุกแนว: {n}/{len(ids)} ช็อต จาก {st['videos']} คลิป · {st['distinct']} ฉากไม่ซ้ำ · เว้นให้ภาพนิ่ง {st['empty']} · {st['total']} วิ · {sec}")
    return st
