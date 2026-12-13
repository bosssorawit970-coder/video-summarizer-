"""📊 เรียนรู้จากยอดวิว — เชื่อมช่อง YouTube (อ่านอย่างเดียว) → ดึงสถิติ + กราฟคนดูหลุด → จับคู่กับงานที่โปรแกรมทำ
→ หาแพทเทิร์นของช่องบอสเอง → (1) กฎให้ AI ใช้ตอนเขียนบท (2) เกณฑ์ให้ 👀 ตรวจคลิปก่อนอัป

ล็อกอินแบบ OAuth ของ Google: บอสสร้าง Client ID เองใน Google Cloud (ฟรี) แล้วใส่ในโปรแกรม
คีย์/โทเคนเก็บใน jobs/.youtube.json (ไม่ขึ้น GitHub) · สิทธิ์ที่ขอ = อ่านอย่างเดียว ลบ/โพสต์อะไรไม่ได้"""
from __future__ import annotations

import difflib
import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(os.environ.get("JOBS_DIR", Path(__file__).resolve().parent / "jobs")).resolve()
CRED = ROOT / ".youtube.json"
STATS = ROOT / "_assets" / "yt_stats.json"
SCOPES = "https://www.googleapis.com/auth/youtube.readonly https://www.googleapis.com/auth/yt-analytics.readonly"
AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
DATA = "https://www.googleapis.com/youtube/v3/"
ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"


# ───────────── เก็บค่า ─────────────
def _load(p: Path) -> dict:
    try:
        return json.loads(p.read_text("utf-8"))
    except Exception:
        return {}


def _save(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(p)


def cred() -> dict:
    return _load(CRED)


def stats() -> dict:
    return _load(STATS)


def set_client(cid: str, secret: str) -> None:
    c = cred()
    if c.get("client_id") != cid:
        c = {}  # เปลี่ยนโปรเจกต์ → ล็อกอินใหม่
    c.update(client_id=cid.strip(), client_secret=secret.strip())
    _save(CRED, c)


def disconnect() -> None:
    c = cred()
    for k in ("refresh_token", "access_token", "exp", "channel"):
        c.pop(k, None)
    _save(CRED, c)


def status() -> dict:
    c, s = cred(), stats()
    return {"configured": bool(c.get("client_id") and c.get("client_secret")),
            "connected": bool(c.get("refresh_token")), "channel": c.get("channel") or {},
            "at": s.get("at"), "n": len(s.get("videos") or []), "matched": sum(1 for v in s.get("videos") or [] if v.get("job")),
            "insights": s.get("insights") or [], "rules": s.get("rules") or {}, "ai_rules": s.get("ai_rules") or "",
            "use_rules": s.get("use_rules", True), "videos": (s.get("videos") or [])[:60]}


# ───────────── OAuth ─────────────
def auth_url(redirect: str, state: str) -> str:
    c = cred()
    return AUTH + "?" + urllib.parse.urlencode({
        "client_id": c["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true", "state": state})


def _post(url: str, data: dict) -> dict:
    req = urllib.request.Request(url, urllib.parse.urlencode(data).encode(),
                                 {"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(_gerr(e)) from None


def _gerr(e) -> str:
    m = ""
    try:
        j = json.loads(e.read())
        er = j.get("error")
        m = j.get("error_description") or (er.get("message") if isinstance(er, dict) else er) or ""
    except Exception:
        pass
    m = str(m or e)
    if "invalid_grant" in m or "expired" in m.lower() or "revoked" in m.lower():
        return "สิทธิ์เข้าช่องหมดอายุ — กด 🔗 เชื่อมช่องใหม่อีกครั้ง (ถ้าเป็นบ่อย ตั้งแอปใน Google Cloud เป็น In production)"
    if "has not been used" in m or "disabled" in m.lower():
        return "ยังไม่ได้เปิด API ใน Google Cloud — เปิด YouTube Data API v3 และ YouTube Analytics API ก่อน"
    if "redirect_uri_mismatch" in m:
        return "ที่อยู่ redirect ไม่ตรง — คัดลอกที่อยู่ในโปรแกรมไปใส่ใน Google Cloud → Credentials → Authorized redirect URIs"
    return m[:300]


def exchange(code: str, redirect: str) -> None:
    c = cred()
    t = _post(TOKEN, {"code": code, "client_id": c["client_id"], "client_secret": c["client_secret"],
                      "redirect_uri": redirect, "grant_type": "authorization_code"})
    if not t.get("refresh_token"):
        raise RuntimeError("Google ไม่ส่ง refresh token มา — ลองเชื่อมใหม่อีกครั้ง")
    c.update(refresh_token=t["refresh_token"], access_token=t.get("access_token"),
             exp=time.time() + int(t.get("expires_in") or 3000) - 60)
    _save(CRED, c)
    ch = (get("channels", part="snippet", mine="true").get("items") or [{}])[0]
    c = cred()
    c["channel"] = {"id": ch.get("id", ""), "title": (ch.get("snippet") or {}).get("title", "")}
    _save(CRED, c)


def _token() -> str:
    c = cred()
    if not c.get("refresh_token"):
        raise RuntimeError("ยังไม่ได้เชื่อมช่อง YouTube")
    if c.get("access_token") and time.time() < float(c.get("exp") or 0):
        return c["access_token"]
    t = _post(TOKEN, {"client_id": c["client_id"], "client_secret": c["client_secret"],
                      "refresh_token": c["refresh_token"], "grant_type": "refresh_token"})
    c.update(access_token=t["access_token"], exp=time.time() + int(t.get("expires_in") or 3000) - 60)
    _save(CRED, c)
    return c["access_token"]


def _get(url: str, params: dict) -> dict:
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params),
                                 headers={"Authorization": f"Bearer {_token()}"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(_gerr(e)) from None


def get(path: str, **params) -> dict:
    return _get(DATA + path, params)


def report(**params) -> dict:
    return _get(ANALYTICS, {"ids": "channel==MINE", "startDate": "2005-01-01",
                            "endDate": date.today().isoformat(), **params})


# ───────────── ดึงข้อมูล ─────────────
def _iso_secs(d: str) -> float:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 0.0
    dd, h, mi, s = (int(x or 0) for x in m.groups())
    return float(dd * 86400 + h * 3600 + mi * 60 + s)


def _rows(rep: dict) -> list[dict]:
    cols = [h["name"] for h in rep.get("columnHeaders") or []]
    return [dict(zip(cols, r)) for r in rep.get("rows") or []]


def fetch(progress=lambda p, m: None, limit: int = 150, curves: int = 60) -> list[dict]:
    progress(2, "อ่านข้อมูลช่อง")
    ch = (get("channels", part="contentDetails,snippet", mine="true").get("items") or [{}])[0]
    up = ((ch.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
    if not up:
        raise RuntimeError("ไม่เจอคลิปในช่องนี้")
    ids, tok = [], None
    while len(ids) < limit:
        r = get("playlistItems", part="contentDetails", playlistId=up, maxResults=50, **({"pageToken": tok} if tok else {}))
        ids += [x["contentDetails"]["videoId"] for x in r.get("items") or []]
        tok = r.get("nextPageToken")
        if not tok:
            break
    ids = ids[:limit]
    progress(10, f"เจอ {len(ids)} คลิป — อ่านรายละเอียด")
    vids = {}
    for i in range(0, len(ids), 50):
        r = get("videos", part="snippet,contentDetails,statistics", id=",".join(ids[i:i + 50]))
        for x in r.get("items") or []:
            sn, st = x.get("snippet") or {}, x.get("statistics") or {}
            vids[x["id"]] = {"id": x["id"], "title": sn.get("title", ""), "published": sn.get("publishedAt", ""),
                             "dur": _iso_secs((x.get("contentDetails") or {}).get("duration", "")),
                             "views": int(st.get("viewCount") or 0), "likes": int(st.get("likeCount") or 0),
                             "comments": int(st.get("commentCount") or 0)}
    progress(20, "อ่านสถิติคนดู (YouTube Analytics)")
    try:
        rep = report(metrics="views,averageViewDuration,averageViewPercentage,subscribersGained",
                     dimensions="video", sort="-views", maxResults=200)
        for row in _rows(rep):
            v = vids.get(row.get("video"))
            if v:
                v.update(avg_dur=float(row.get("averageViewDuration") or 0), avg_pct=float(row.get("averageViewPercentage") or 0),
                         subs=int(row.get("subscribersGained") or 0))
    except RuntimeError as e:
        raise RuntimeError(f"อ่าน YouTube Analytics ไม่ได้: {e}") from None
    order = sorted(vids.values(), key=lambda v: v.get("published", ""), reverse=True)
    todo = [v for v in order if v.get("views", 0) >= 100][:curves]
    for k, v in enumerate(todo):  # 📉 กราฟคนดูหลุด (100 จุดตลอดคลิป)
        progress(25 + 70 * k / max(1, len(todo)), f"กราฟคนดูหลุด {k + 1}/{len(todo)}: {v['title'][:30]}")
        try:
            rows = _rows(report(metrics="audienceWatchRatio,relativeRetentionPerformance",
                                dimensions="elapsedVideoTimeRatio", filters=f"video=={v['id']}"))
            v["curve"] = [[round(float(r["elapsedVideoTimeRatio"]), 3), round(float(r["audienceWatchRatio"]), 4)]
                          for r in rows]
            rel = [float(r.get("relativeRetentionPerformance") or 0) for r in rows]
            v["rel"] = round(sum(rel) / len(rel), 3) if rel else None
        except Exception as e:
            print("อ่านกราฟคนดูหลุดไม่ได้:", v["id"], str(e)[:200])
    progress(96, "สรุป")
    return order


# ───────────── วิเคราะห์ ─────────────
def _raw_at(c: list, x: float) -> float:
    for (x0, y0), (x1, y1) in zip(c, c[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * ((x - x0) / (x1 - x0) if x1 > x0 else 0)
    return c[0][1] if x < c[0][0] else c[-1][1]


def ret_at(v: dict, sec: float) -> float | None:
    """สัดส่วนคนที่ยังดูอยู่ ณ วินาที sec เทียบกับตอนเริ่มคลิป (0-1)
    Shorts เล่นวนซ้ำ → YouTube ให้ค่าเกิน 100% ได้ → หารด้วยค่าตอนเริ่ม แล้วไม่ให้เกิน 1"""
    c, d = v.get("curve") or [], float(v.get("dur") or 0)
    if not c or d <= 0:
        return None
    y0 = max(_raw_at(c, 0.0), max(y for _, y in c[:3]), 1e-6)
    return max(0.0, min(1.0, _raw_at(c, min(1.0, max(0.0, sec / d))) / y0))


def _norm_title(t: str) -> str:
    t = re.sub(r"#\S+", " ", t or "")
    t = re.sub(r"[^\wก-๙]+", " ", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def match_jobs(videos: list[dict], jobs: list[dict]) -> None:
    """จับคู่คลิปใน YouTube ↔ งานในโปรแกรม: ชื่อคล้ายกัน หรือ ความยาวเท่ากัน (±1.5 วิ)"""
    used = set()
    for v in videos:
        best, bs = None, 0.0
        for j in jobs:
            if j["id"] in used:
                continue
            tt = _norm_title(j.get("title", ""))
            s = difflib.SequenceMatcher(None, _norm_title(v["title"]), tt).ratio() if tt else 0
            if j.get("dur") and v.get("dur") and abs(float(j["dur"]) - v["dur"]) <= 1.5:
                s += 0.35
            if s > bs:
                best, bs = j, s
        if best and bs >= 0.62:
            v["job"] = best["id"]
            used.add(best["id"])
        else:
            v.pop("job", None)


OUTRO = re.compile(r"ติดตาม|คอมเมนต์|กดไลก์|กดแชร์|กระดิ่ง|ซับสไครบ์|subscribe", re.I)
HOOK_Q = re.compile(r"\?|ไหม|มั้ย|ทำไม|อะไร|ใคร|ยังไง|อย่างไร|เท่าไ|หรือเปล่า|รึเปล่า")
HOOK_N = re.compile(r"\d")


def _mean(x):
    x = [a for a in x if a is not None]
    return sum(x) / len(x) if x else None


def analyze(videos: list[dict], plans: dict[str, dict]) -> tuple[dict, list[str], list[dict]]:
    """→ (rules, insights, rows ให้ AI สรุป)
    rules: scene_max (วิ ที่ภาพนิ่งเริ่มทำให้คนหลุด), len_best [lo, hi], hook ("question"/"number")"""
    rules, ins = {}, []
    shorts = [v for v in videos if 0 < v.get("dur", 0) <= 180 and v.get("views", 0) >= 100 and v.get("avg_pct")]
    # ── ความยาวที่คนดูจบเยอะ ──
    if len(shorts) >= 6:
        top = sorted(shorts, key=lambda v: -v["avg_pct"])[:max(3, len(shorts) // 3)]
        ds = sorted(v["dur"] for v in top)
        lo, hi = ds[len(ds) // 4], ds[(3 * len(ds)) // 4]
        if hi - lo < 10:
            lo, hi = max(10, lo - 5), hi + 5
        rules["len_best"] = [round(lo), round(hi)]
        ins.append(f"⏱ คลิปที่คนดูจบเยอะที่สุดของช่องยาวประมาณ {round(lo)}-{round(hi)} วิ")
    # ── 3 วิแรก ──
    r3 = [(v, ret_at(v, 3)) for v in videos if v.get("curve")]
    r3 = [(v, x) for v, x in r3 if x is not None]
    if r3:
        avg = _mean([x for _, x in r3])
        ins.append(f"👀 เฉลี่ยคนยังดูอยู่ที่วินาทีที่ 3: {avg * 100:.0f}%")
    hq, hn, ho = [], [], []
    for v, x in r3:
        p = plans.get(v.get("job") or "")
        first = ((p or {}).get("scenes") or [{}])[0].get("narration", "") if p else ""
        if not first:
            continue
        (hq if HOOK_Q.search(first) else hn if HOOK_N.search(first) else ho).append(x)
    if len(hq) >= 3 and len(hn) + len(ho) >= 3:
        a, b = _mean(hq), _mean(hn + ho)
        if a - b >= 0.04:
            rules["hook"] = "question"
            ins.append(f"❓ คลิปที่เปิดด้วยคำถาม คนอยู่ถึงวิที่ 3 มากกว่า ({a * 100:.0f}% vs {b * 100:.0f}%)")
        elif len(hn) >= 3 and _mean(hn) - _mean(hq + ho) >= 0.04:
            rules["hook"] = "number"
            ins.append(f"🔢 คลิปที่เปิดด้วยตัวเลข คนอยู่ถึงวิที่ 3 มากกว่า ({_mean(hn) * 100:.0f}% vs {_mean(hq + ho) * 100:.0f}%)")
    # ── ฉากไหนทำให้คนหลุด (เฉพาะคลิปที่จับคู่งานได้ + มีไทม์ไลน์ฉาก) ──
    drops = {"s": [], "m": [], "l": [], "foot": [], "still": []}
    worst = []
    for v in videos:
        p = plans.get(v.get("job") or "")
        if not p or not v.get("curve") or not p.get("scenes"):
            continue
        sc = p["scenes"]
        t0 = float(p.get("t0") or 0)
        st = [t0 + float(s.get("t") or 0) for s in sc]
        for k, s in enumerate(sc):
            a = st[k]
            b = st[k + 1] if k + 1 < len(st) else v["dur"]
            if (b - a < 0.8 or k == 0 or k == len(sc) - 1 or a > v["dur"] * 0.85
                    or OUTRO.search(s.get("narration", ""))):  # ฉากแรก/ท้ายคลิป/ชวนติดตาม คนหลุดเป็นธรรมชาติ
                continue
            ya, yb = ret_at(v, a), ret_at(v, b)
            if ya is None or yb is None or ya <= 0:
                continue
            dps = (ya - yb) / ya / (b - a)  # สัดส่วนคนหลุดต่อวินาที
            vid = str(s.get("img", "")).lower().endswith(".mp4")
            drops["foot" if vid else "still"].append(dps)
            if not vid:
                drops["s" if b - a <= 4 else "m" if b - a <= 6 else "l"].append(dps)
            worst.append((dps * (b - a), v, k, a, s))
    A, B, C = _mean(drops["s"]), _mean(drops["m"]), _mean(drops["l"])
    if A and len(drops["s"]) >= 8:
        if C and len(drops["l"]) >= 5 and C > A * 1.3:
            rules["scene_max"] = 6.0
        if B and len(drops["m"]) >= 8 and B > A * 1.3:
            rules["scene_max"] = 4.5
        if rules.get("scene_max"):
            ins.append(f"🖼 ภาพนิ่งที่ค้างเกิน {rules['scene_max']:.0f} วิ คนหลุดเร็วขึ้นชัดเจน — ควรเปลี่ยนภาพ/แทรกวิดีโอ")
    F, S = _mean(drops["foot"]), _mean(drops["still"])
    if F is not None and S and len(drops["foot"]) >= 5:
        if F < S * 0.8:
            ins.append(f"🎬 ฉากที่เป็นวิดีโอจริง คนหลุดน้อยกว่าภาพนิ่ง {round((1 - F / S) * 100)}% — แทรกวิดีโอเพิ่มคุ้ม")
        elif F > S * 1.2:
            ins.append("🎬 ฉากวิดีโอที่แทรกยังไม่ช่วยให้คนอยู่ต่อ — อาจเพราะคลิปไม่ตรงบท")
    seen_v = set()
    top = []
    for w in sorted(worst, key=lambda x: -x[0]):  # คลิปละ 1 จุด
        if w[1]["id"] not in seen_v:
            seen_v.add(w[1]["id"])
            top.append(w)
    for score, v, k, a, s in top[:3]:
        ins.append(f"📉 \"{v['title'][:40]}\" คนหลุดเยอะที่ {int(a) // 60}:{int(a) % 60:02d} (ฉาก {k + 1}: {s.get('narration', '')[:40]}…)")
    # ── หัวข้อที่แมส ──
    now = time.time()

    def per_day(v):
        try:
            t = time.mktime(time.strptime(v["published"][:10], "%Y-%m-%d"))
        except Exception:
            return 0
        return v["views"] / max(1.0, (now - t) / 86400)
    ranked = sorted([v for v in videos if v.get("published")], key=per_day, reverse=True)
    if len(ranked) >= 6:
        ins.append("🔥 แมสสุด (วิว/วัน): " + " · ".join(v["title"][:35] for v in ranked[:3]))
    rows = []
    for v in ranked[:40]:
        p = plans.get(v.get("job") or "") or {}
        rows.append({"title": v["title"][:80], "sec": round(v.get("dur", 0)), "views": v["views"],
                     "views_per_day": round(per_day(v), 1), "avg_pct": round(v.get("avg_pct") or 0),
                     "hold_3s": round((ret_at(v, 3) or 0) * 100) if v.get("curve") else None,
                     "opening": ((p.get("scenes") or [{}])[0].get("narration", "") if p else "")[:120]})
    return rules, ins, rows


AI_PROMPT = """นี่คือสถิติคลิปจริงของช่อง YouTube "{ch}" (ภาษาไทย) เรียงจากแมสสุด (วิว/วัน):
{rows}
(avg_pct = % ความยาวที่คนดูเฉลี่ย · hold_3s = % คนที่ยังดูอยู่วินาทีที่ 3 · opening = ประโยคเปิดคลิป ถ้ามี)

สรุปเป็น "กฎของช่องนี้" สำหรับ AI ที่เขียนบทคลิปสั้นตอนต่อไป 4-7 ข้อ ภาษาไทยสั้นๆ ข้อละบรรทัด
- อิงจากข้อมูลจริงข้างบนเท่านั้น ระบุสิ่งที่คลิปแมส/คนดูจบต่างจากคลิปที่ไม่แมส (หัวข้อ แนวเรื่อง ประโยคเปิด ความยาว)
- เขียนเป็นคำสั่งที่ทำตามได้ เช่น "เปิดด้วยคำถามที่คนดูอยากรู้คำตอบ ไม่เกริ่นนำ" ไม่ต้องอธิบายสถิติ
- ถ้าข้อมูลน้อยเกินจะสรุปได้ ให้ตอบน้อยข้อ
ตอบ JSON อย่างเดียว: {{"rules": ["...", "..."]}}"""


def ai_rules(rows: list[dict], channel: str) -> str:
    if not os.environ.get("GEMINI_API_KEY") or len(rows) < 5:
        return ""
    import pipeline as P
    try:
        r = P._parse_json(P.ask_ai("gemini", AI_PROMPT.format(ch=channel or "ของฉัน",
                                                             rows=json.dumps(rows, ensure_ascii=False))))
        return "\n".join("- " + str(x).strip().lstrip("-• ") for x in (r.get("rules") or [])[:7] if str(x).strip())
    except Exception as e:
        print("AI สรุปกฎช่องไม่ได้:", str(e)[-200:])
        return ""


ANALYZE_VER = 2


def reanalyze(jobs: list[dict], plans: dict[str, dict]) -> bool:
    """สูตรวิเคราะห์เปลี่ยน → คำนวณใหม่จากข้อมูลเดิม (ไม่ต้องดึงจาก YouTube ใหม่ ไม่ต้องรอ)"""
    s = stats()
    if not s.get("videos") or s.get("ver") == ANALYZE_VER:
        return False
    match_jobs(s["videos"], jobs)
    s["rules"], s["insights"], _ = analyze(s["videos"], plans)
    s["ver"] = ANALYZE_VER
    _save(STATS, s)
    return True


def sync(jobs: list[dict], plans: dict[str, dict], progress=lambda p, m: None) -> dict:
    """ดึง → จับคู่ → วิเคราะห์ → บันทึก"""
    vids = fetch(progress)
    match_jobs(vids, jobs)
    rules, ins, rows = analyze(vids, plans)
    progress(97, "✨ ให้ AI สรุปกฎของช่อง")
    old = stats()
    s = {"at": time.strftime("%Y-%m-%d %H:%M"), "videos": vids, "rules": rules, "insights": ins,
         "ai_rules": ai_rules(rows, (cred().get("channel") or {}).get("title", "")) or old.get("ai_rules", ""),
         "use_rules": old.get("use_rules", True), "ver": ANALYZE_VER}
    _save(STATS, s)
    progress(100, "เสร็จ")
    return s


def set_use(on: bool) -> None:
    s = stats()
    s["use_rules"] = bool(on)
    _save(STATS, s)


def review_rules() -> dict:
    s = stats()
    return (s.get("rules") or {}) if s.get("use_rules", True) else {}


def prompt_rules() -> str:
    """กฎของช่อง (จากสถิติจริง) แทรกในคำสั่งเขียนบท"""
    s = stats()
    if not s.get("use_rules", True):
        return ""
    parts = []
    if s.get("ai_rules"):
        parts.append(s["ai_rules"])
    r = s.get("rules") or {}
    if r.get("hook") == "question":
        parts.append("- ฉากแรกเปิดด้วยคำถามที่คนดูอยากรู้คำตอบ (ช่องนี้คลิปที่เปิดด้วยคำถามคนดูอยู่นานกว่า)")
    elif r.get("hook") == "number":
        parts.append("- ฉากแรกเปิดด้วยตัวเลข/ข้อเท็จจริงที่น่าทึ่ง (ช่องนี้คลิปที่เปิดด้วยตัวเลขคนดูอยู่นานกว่า)")
    if r.get("scene_max"):
        parts.append(f"- แต่ละฉากพูดไม่เกิน {r['scene_max']:.0f} วินาที (ภาพค้างนานคนดูหลุด)")
    if not parts:
        return ""
    return "- กฎของช่องนี้ (สรุปจากยอดวิวและกราฟคนดูหลุดของคลิปจริง ทำตามด้วย):\n" + "\n".join(
        "  " + x.strip() for x in "\n".join(parts).splitlines() if x.strip())
