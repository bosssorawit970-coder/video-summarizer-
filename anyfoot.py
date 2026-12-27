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

import json
import re
import time
import urllib.parse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

import numpy as np

import eppick as EP
import pipeline as P

CAP = 900.0
MAX_VID, MAX_MIN = 22, 170.0  # คลิปที่โหลด / นาทีรวม
OFFICIAL = re.compile(r"muse|ani-?one|crunchyroll|wetv|iqiyi|youku|\bviu\b|tencent|mango ?tv|netflix|bilibili|toei|tms anime|gundam|aniplex|kadokawa|avex|pony ?canyon|"
                      r"official|ทางการ|gmm|one ?31|ช่อง ?\d|\bch ?[378]\b|workpoint|cj ?enm|\bkbs\b|\bsbs\b|\bmbc\b|\btvn\b|jtbc|trueid|dmm|monomax|cartoon ?club|rose ?animation|dex", re.I)
SKIP = re.compile(r"reaction|react(?:s|ing) to|watch ?along|podcast|พอดแคสต์|full match replay|\blive\b(?! action)|ถ่ายทอดสด|efootball|\bpes\b|fifa ?2\d|\bfc ?2\d\b|gameplay prediction|predict(?:ion|ed)|"
                  r"lyrics|karaoke|slowed|nightcore|ringtone|\bamv\b|\bmmv\b|\basmr\b|how to draw|unboxing|10 hours|1 hour", re.I)

BRIEF = """Read this Thai YouTube script. Title: {title}
{script}

Answer JSON only, in English:
{{"genre": "sports|news|history|documentary|science|game|film_series|anime|music|people|business|travel|other",
"about": "one sentence: exactly what this video is about, with the full names, teams, competition, title, year",
"entities": ["the main people / teams / places / works, official English spelling (add the original-language name when not English)"],
"when": "exact date, season or era the events belong to ('' if timeless)",
"beware": "what could be confused with it (another match of the same teams, a namesake, a remake, a video game version), '' if nothing",
"lang": "language in which original footage of this is mostly uploaded"}}"""

PLAN = """You are the footage researcher of a Thai YouTube video.
Video: {about}
When: {when} · Do not confuse with: {beware}
Below is part {k} of {n} of the narration.
{lines}

Reply JSON only:
{{"topic": "what this part shows, English, max 12 words, with names",
"queries": ["3 different YouTube searches that would find videos SHOWING what this part talks about: real footage, official highlights, archive film, documentary b-roll, official scenes/trailer. Name the exact people, event, place and year. Mostly English; one in {lang} when that is not English. Never 'reaction', 'explained', 'review'."],
"lines": [{{"id": <line number>, "see": "the ideal picture for that line, plain English, max 16 words: who (clothes, team kit, hair), doing what, where. Something a camera can see. For an abstract line: a fitting real moment of the same story."}}]}}
Every line number must appear once in "lines"."""

RANK = """Choose source videos for a Thai YouTube video. Video: {about}
When: {when} · Do not confuse with: {beware}
Parts of the script and their search results (code | title | channel | length | views):
{cands}

For each part pick the 2-3 results that will really SHOW the subject of that part on screen (match footage, archive film, event footage, official scenes, real places).
Reject: people talking to a camera, podcasts, reactions, video-game recreations, fan edits with big text, slideshows, a different match/year/person, unrelated topics.
Prefer official channels, news agencies, museums, broadcasters, and clean uploads. The same code may serve several parts.
If nothing fits a part, give []. Reply JSON only: {{"parts": [{{"part": 1, "pick": ["V3", "V7"]}}]}}"""

CHOOSE = """You are the picture editor of a Thai YouTube video: {title}
{refs}
The sheets hold scene tiles, each with a yellow code. For every line you get candidate codes.

{{lines}}

For each line list the candidate codes that honestly show what the line talks about, best first, max 4:
- a line that names a person, team, place, object or animal needs THAT one (right kit, right era, right species), clearly visible;
- a line about feelings, opinions or facts: a real moment of the same story in a fitting mood is fine;
- never list: a person talking to the camera or in a studio, a video-game picture, credits, subtitles, big text, a title card, a channel logo screen, a tiny or blurred subject;
- no candidate fits = [].
Reply JSON only: {{{{"lines": [{{{{"id": 1, "pick": ["S12", "S7"]}}}}]}}}}"""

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


def brief(title: str, texts: list[str], cap: float = 45) -> dict:
    s = "\n".join(texts)
    s = s if len(s) < 9000 else s[:5500] + "\n...\n" + s[-3000:]
    d = EP._gem(BRIEF.format(title=title or "-", script=s), None, cap)
    d["about"] = str(d.get("about") or title)[:400]
    for k in ("when", "beware", "lang"):
        d[k] = str(d.get(k) or ("English" if k == "lang" else "-"))[:200]
    print(f"🌍 แนว {d.get('genre')}: {d['about'][:160]}")
    return d


def plan(b: dict, blocks: list[list[int]], sh: list[dict], cap: float = 90) -> list[dict]:
    t0 = time.time()

    def one(k: int) -> dict:
        ids = blocks[k]
        pr = PLAN.format(about=b["about"], when=b["when"], beware=b["beware"], lang=b["lang"], k=k + 1, n=len(blocks),
                         lines="\n".join(f"{i}. {sh[i]['text'][:220]}" for i in ids))
        for _ in range(2):
            left = cap - (time.time() - t0)
            if left < 8:
                break
            try:
                d = EP._gem(pr, None, min(left, 50))
                see = {int(x["id"]): str(x.get("see") or "")[:160] for x in d.get("lines") or [] if str(x.get("id")).isdigit()}
                qs = [re.sub(r"\s+", " ", str(q)).strip()[:90] for q in d.get("queries") or [] if str(q).strip()][:3]
                if qs and len(set(see) & set(ids)) >= .6 * len(ids):
                    return {"ids": ids, "topic": str(d.get("topic") or "")[:120], "queries": qs, "see": see}
            except Exception as e:
                print(f"🌍 วางแผนช่วง {k + 1} พลาด:", str(e)[:100])
        tx = " ".join(str(sh[i].get("search") or "") for i in ids)[:80]
        return {"ids": ids, "topic": tx, "queries": [f"{' '.join((b.get('entities') or [])[:2])} footage".strip()], "see": {}}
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


def find(b: dict, pl: list[dict], solo: list[str], cap: float = 80) -> dict[str, dict]:
    """→ {รหัสวิดีโอ: {title, dur, parts: [ช่วงที่]}} เรียงตามความสำคัญ"""
    t0 = time.time()
    jobs = [(k, q) for k, p in enumerate(pl) for q in p["queries"]]
    ex = ThreadPoolExecutor(8)
    fs = [(k, q, ex.submit(_yt, q)) for k, q in jobs]
    wait([f for *_, f in fs], timeout=cap * .5)
    ex.shutdown(wait=False, cancel_futures=True)
    seen: dict[str, dict] = {}
    by: dict[int, list[str]] = {k: [] for k in range(len(pl))}
    for k, q, f in fs:
        if not f.done() or f.cancelled() or f.exception():
            continue
        for r, e in enumerate(f.result()):
            t, d = str(e.get("title") or ""), float(e.get("duration") or 0)
            if not 40 <= d <= 1800 or SKIP.search(t) or "/shorts/" in str(e.get("url") or ""):
                continue
            v = seen.setdefault(e["id"], {"id": e["id"], "title": t, "ch": str(e.get("channel") or e.get("uploader") or ""), "dur": d, "views": int(e.get("view_count") or 0), "rank": r, "parts": []})
            v["rank"] = min(v["rank"], r)
            if e["id"] not in by[k]:
                by[k].append(e["id"])
    code = {v: f"V{i + 1}" for i, v in enumerate(seen)}
    back = {c: v for v, c in code.items()}
    got: dict[int, list[str]] = {}
    if seen:
        txt = "\n".join(f"PART {k + 1}: {p['topic']}\n" + "\n".join(f"{code[v]} | {seen[v]['title'][:90]} | {seen[v]['ch'][:30]} | {seen[v]['dur'] / 60:.1f} min | {seen[v]['views']}" for v in by[k][:14]) for k, p in enumerate(pl))
        try:
            d = EP._gem(RANK.format(about=b["about"], when=b["when"], beware=b["beware"], cands=txt[:26000]), None, max(12, cap - (time.time() - t0)))
            for x in d.get("parts") or []:
                k = int(x.get("part") or 0) - 1
                if 0 <= k < len(pl):
                    got[k] = [back[c] for c in dict.fromkeys(str(c).strip().upper() for c in x.get("pick") or []) if c in back][:3]
        except Exception as e:
            print("🌍 AI เลือกคลิปไม่ได้ ใช้อันดับการค้น:", str(e)[:100])
            got = {k: sorted(by[k], key=lambda v: seen[v]["rank"])[:2] for k in by}
    order: dict[str, dict] = {}
    for u in solo:  # ลิงก์ที่บอสส่งมาเอง = ใช้ได้กับทุกช่วง
        m = re.search(r"(?:v=|youtu\.be/|shorts/|live/)([\w-]{11})", u)
        if m:
            order[m[1]] = {"id": m[1], "title": "ลิงก์ของบอส", "ch": "", "dur": 600.0, "mine": True, "parts": list(range(len(pl)))}
    mins = 0.0
    for r in range(3):  # คลิปอันดับแรกของทุกช่วงก่อน
        for k in range(len(pl)):
            if r < len(got.get(k) or []):
                v = got[k][r]
                if v in order:
                    if k not in order[v]["parts"]:
                        order[v]["parts"].append(k)
                    continue
                if len(order) >= MAX_VID or mins + seen[v]["dur"] / 60 > MAX_MIN:
                    continue
                mins += seen[v]["dur"] / 60
                order[v] = {**seen[v], "parts": [k]}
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
    names = list(dict.fromkeys(str(x) for x in [w.get("title"), *(w.get("titles") or w.get("names") or [])] if x))[:4]
    key = lambda s: re.sub(r"[^a-z0-9ก-๙\u3040-\u30ff\u4e00-\u9fff]", "", str(s).lower())
    qs = [f"{names[0]} {x}" for x in ("full episodes", "ตอนเต็ม ซับไทย", "official playlist")] + [f"{n} ep 1" for n in names[1:3]]
    ex = ThreadPoolExecutor(5)
    fs = [ex.submit(_yt, q, 12, True) for q in qs]
    wait(fs, timeout=cap * .4)
    ex.shutdown(wait=False, cancel_futures=True)
    cs: dict[str, dict] = {}
    for f in fs:
        if f.done() and not f.cancelled() and not f.exception():
            for e in f.result():
                if str(e.get("id")).startswith("PL") and any(key(n)[:14] and key(n)[:14] in key(e.get("title")) for n in names):
                    cs.setdefault(e["id"], e)
    print(f"📺 ค้นเพลย์ลิสต์ของ {names[0]}: เจอชื่อตรง {len(cs)} รายการ")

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
                return EP._keys(n, f, wk / "keys" / f"e{n:04}")
            except Exception as e:
                print(f"🌍 ดูคลิป {n} ไม่ได้:", str(e)[:100])
                return []
        pre[n] = kx.submit(go)
    vids = EP.download([(n, v["id"]) for n, v in num.items()], store, wk / "dl", lambda p, m: say(14 + p * .2, "🌍 " + m.replace("ตอน", "คลิป")), min(260, left() * .4), look)
    lap("load", t)
    if len(vids) < 2:
        kx.shutdown(wait=False, cancel_futures=True)
        return None
    t = time.time()
    fr = EP.pool(vids, wk / "keys", lambda p, m: say(34 + p * .12, "🌍 " + m.replace("ตอน", "คลิป")), min(200, left() * .35), per=160, pre=pre)
    kx.shutdown(wait=False, cancel_futures=True)
    lap("look", t)
    if len(fr) < 20:
        return None
    t = time.time()
    say(46, f"🌍 การ์ดจอดู {len(fr)} ฉาก")
    I = SM.eye_image([f["img"] for f in fr], lambda p, m: say(46 + p * .12, "🌍 " + m), fast=True)
    T = SM.eye_text(TALK + GAMEY + REAL)
    z = I @ T.T
    a, c = len(TALK), len(TALK) + len(GAMEY)
    bad = np.maximum(z[:, :a].max(1), z[:, a:c].max(1)) - z[:, c:].max(1)
    if b.get("genre") == "game":
        bad = z[:, :a].max(1) - z[:, c:].max(1)
    keep = [i for i in range(len(fr)) if bad[i] <= .02]
    print(f"🌍 ตัดคนพูดหน้ากล้อง/การ์ดตัวหนังสือ {len(fr) - len(keep)}/{len(fr)} ฉาก")
    if len(keep) >= max(20, .25 * len(fr)):
        fr, I, bad = [fr[i] for i in keep], I[keep], bad[keep]
    ids = [i for q in pl for i in q["ids"]]
    of = {i: k for k, q in enumerate(pl) for i in q["ids"]}
    lines = [sh[i]["text"] for i in ids]
    see = [pl[of[i]]["see"].get(i) or f"{sh[i].get('search') or ''} {sh[i].get('show') or ''}".strip() or pl[of[i]]["topic"] or sh[i]["text"] for i in ids]
    lens = []
    allv = [k for k, x in enumerate(sh) if not x.get("head") and (x.get("text") or "").strip()]
    nxt = {a_: b_ for a_, b_ in zip(allv, allv[1:])}
    for i in ids:
        e = float(sh[nxt[i]].get("start") or 0) if i in nxt else float(sh[i].get("end") or 0)
        lens.append(min(15.0, max(.8, e - float(sh[i].get("start") or 0))))
    mine = [n for n, v in num.items() if v.get("mine")]
    vp = [([n for n, v in num.items() if of[i] in v["parts"] and not v.get("mine") and n in vids] + mine)[:4] for i in ids]
    w = CC.work_of(series) if series else None
    nm = CC.named(lines, w, 20) if w else [[] for _ in lines]
    names = [[w["chars"][k]["name"] for k in g] for g in nm]
    must = [q for q, _ in CC.needs(nm)] if w else [[] for _ in lines]
    ev = CC.eye([f["img"] for f in fr], w, wk / "refs") if w else {}
    S = EP.scores(fr, see, lines, vp, must, ev, I) - np.clip(bad, 0, .1)[None, :]
    cand = EP.shortlist(S, fr, 8)
    lap("gpu", t)
    t = time.time()
    rf = CC.refs(w, [k for k, _ in Counter(k for q in nm for k in q).most_common()], wk / "refs") if w and any(nm) else []
    refs = [{"name": w["chars"][x["k"]]["name"], "img": x["img"]} for x in rf]
    tpl = CHOOSE.format(title=(b["about"] + (f" When: {b['when']}." if b["when"] != "-" else "") + (f" Do not confuse with: {b['beware']}." if b["beware"] != "-" else "")).replace("{", "(").replace("}", ")"),
                        refs="The first sheets hold R tiles: official portraits, proof of who is who: {refs}" if refs else "")
    ai = EP.ai_pick(lines, see, cand, fr, title, refs, names, min(200, left() * .45), lambda p, m: say(58 + p * .17, "🌍 " + m), extra=min(120, max(0, left() * .2)), tpl=tpl)
    lap("pick", t)
    t, ban, memo = time.time(), set(), {}
    none = {i for i in range(len(ids)) if i in ai and not ai[i]}  # AI ดูแล้วไม่มีฉากไหนตรง → เว้นให้ภาพนิ่ง/กราฟิก
    live = [i for i in range(len(ids)) if i not in none]
    if len(live) < 5:
        return None

    def go():
        sg, db = EP.assign(S[live], [cand[i] for i in live], {k: ai[i] for k, i in enumerate(live) if i in ai}, fr, [lens[i] for i in live], None, ban=ban, memo=memo)
        return sg, db
    seg, doubt = go()
    for _ in range(2):
        if left() < 90:
            break
        js = [(i, j, a_) for i, g in enumerate(seg) for j, a_ in g if "clean" not in fr[j]]
        with ThreadPoolExecutor(6) as ex:
            for (i, j, a_), dirty in zip(js, ex.map(lambda q: EP._texty(fr[q[1]], q[2]), js)):
                fr[j]["clean"] = not dirty
        dirt = {j for g in seg for j, _ in g if fr[j].get("clean") is False}
        if not dirt:
            break
        ban |= {(q, j) for j in dirt for q in range(len(live))}
        seg, doubt = go()
    drop = {i for i in doubt if live[i] in ai}  # AI เลือกได้ แต่ฉากพวกนั้นถูกใช้/มีตัวหนังสือไปแล้ว ที่เหลือไม่ตรง → เว้นไว้
    if len(live) - len(drop) >= .35 * len(ids):
        for i in drop:
            seg[i] = []
        doubt -= drop
    lap("check", t)
    t, own, done = time.time(), d / "own", [0]
    own.mkdir(exist_ok=True)

    def make(i: int) -> str:
        if not seg[i]:
            return ""
        out = own / f"foot_{ids[live[i]]:03}.mp4"
        try:
            EP.cut(seg[i], fr, out)
            return out.name
        except Exception as e:
            print(f"🌍 ตัดฉากของช็อต {ids[live[i]] + 1} ไม่ได้:", str(e)[:100])
            return ""
        finally:
            done[0] += 1
            say(82 + 15 * done[0] / len(live), f"🌍 ตัดฉาก {done[0]}/{len(live)}")
    with ThreadPoolExecutor(3) as ex:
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
    st = {"genre": b.get("genre"), "about": b["about"], "shots": len(ids), "matched": n, "videos": len({fr[j]["ep"] for j in use}), "distinct": len(set(use)), "empty": len(ids) - n,
          "doubt": len(doubt), "sec": sec, "total": round(time.time() - t0)}
    try:
        EP.sheet(seg, fr, doubt, d / "any_sheet.jpg")
        (d / "any_report.json").write_text(json.dumps({**st, "brief": b, "videos_": [{"n": k, **{q: v[q] for q in ("id", "title", "ch", "parts") if q in v}} for k, v in num.items()],
                                                       "blocks": [{"topic": q["topic"], "queries": q["queries"], "ids": q["ids"]} for q in pl],
                                                       "lines": [{"id": ids[i], "text": lines[i], "see": see[i], "ai": ai.get(i) is not None, "none": i in none,
                                                                  "seg": [[fr[j]["ep"], round(fr[j]["t"], 1), round(a_, 1)] for j, a_ in (seg[live.index(i)] if i in live else [])]} for i in range(len(ids))]}, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        print("🌍 เขียนรายงานไม่ได้:", str(e)[:100])
    EP._store(store)
    print(f"⏱ 🌍 ฟุตเทจทุกแนว: {n}/{len(ids)} ช็อต จาก {st['videos']} คลิป · {st['distinct']} ฉากไม่ซ้ำ · เว้นให้ภาพนิ่ง {st['empty']} · {st['total']} วิ · {sec}")
    return st
