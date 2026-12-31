"""🗣 จับคู่ประโยคกับ "ตอนที่คลิปต้นทางกำลังเล่าเรื่องเดียวกัน"
คลิปเล่าเรื่อง/สารคดี/สรุปคอมมิก โชว์ภาพตรงกับที่กำลังพูดอยู่แล้ว → อ่านคำพูดของคลิปต้นทาง (ซับ YouTube ก่อน · ไม่มีค่อยถอดเสียงด้วยการ์ดจอ)
แล้วให้ AI บอกว่าประโยคไหนของบทตรงกับนาทีที่เท่าไร · แม่นกว่าดูหน้าตาภาพอย่างเดียว (คลิปดูม: ดูภาพอย่างเดียวตรง 1 จาก 88 ช็อตที่ต้องแก้มือ)
⏱ เพดาน: อ่านคำพูด 75 วิ (ทำคู่กับการโหลดคลิป) · จับคู่ 70 วิ · อ่านแล้วจำไว้ ใช้ซ้ำได้"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

import pipeline as P

SAID = """A Thai YouTube video needs pictures. Video: {about}
Below are its narration lines in story order, then the timed transcript of ONE source video that shows pictures while its narrator talks.

THAI LINES
{lines}

SOURCE "{title}" (time | words)
{words}

For every Thai line, find when the source tells the same thing: the same event, the same step of the story, or introduces the same person / object / place. The picture on screen at that moment is the one we want.
- "s": 3 = the very same event or step, 2 = the same person or thing in the same part of the story. Leave out anything weaker. A shared name alone is not enough.
- Lines next to each other usually match moments next to each other; use the narrowest moment, 3-15 seconds, and give neighbouring lines different moments.
- Skip adverts, greetings and "subscribe" talk. Leave out lines this source does not cover. Never force a match.
Reply JSON only: {{"m": [[<line number>, "m:ss", "m:ss", <s>]]}}"""


def _merge(ws: list[tuple[float, str]], span: float = 7.0) -> list[list]:
    out: list[list] = []
    for t, w in ws:
        w = re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]|♪|>>", " ", w)).strip()
        if not w:
            continue
        if out and t - out[-1][0] < span:
            out[-1][1] += " " + w
        else:
            out.append([round(t, 1), w])
    return out


def _online(vid: str) -> list[list]:
    """ซับที่ YouTube มีอยู่แล้ว (คนทำก่อน แล้วค่อยซับอัตโนมัติภาษาเดิมของคลิป)"""
    import yt_dlp
    o = {"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 15, "retries": 2, "js_runtimes": {"deno": {}, "node": {}}, "ignore_no_formats_error": True}
    with yt_dlp.YoutubeDL(o) as y:
        d = y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False) or {}
        la = str(d.get("language") or "").split("-")[0]
        man, auto = d.get("subtitles") or {}, d.get("automatic_captions") or {}
        ks = [(man, k) for k in man if k.split("-")[0] == (la or "en")] + [(auto, k) for k in auto if k.endswith("-orig")] + [(auto, k) for k in auto if k == (la or "en")]
        for g, k in ks[:2]:
            u = next((f["url"] for f in g[k] if f.get("ext") == "json3"), "")
            if not u:
                continue
            j = json.loads(y.urlopen(u).read().decode("utf-8"))
            ws = [(float(e.get("tStartMs") or 0) / 1000, "".join(str(s.get("utf8") or "") for s in e.get("segs") or [])) for e in j.get("events") or [] if e.get("segs")]
            if got := _merge(ws):
                return got
    return []


def _listen(f: Path, wk: Path, until: float) -> list[list]:
    """ถอดเสียงด้วยการ์ดจอ (เอาแค่พอจับเรื่อง ไม่ต้องเป๊ะทุกคำ)"""
    if not P.has_gpu():
        return []
    wk.mkdir(parents=True, exist_ok=True)
    w = wk / (f.stem + ".wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(f), "-vn", "-ac", "1", "-ar", "16000", str(w)], capture_output=True, timeout=90)
    if not w.is_file() or w.stat().st_size < 64000:
        return []
    ws = []
    try:
        segs, _ = P._load_whisper("large-v3-turbo").transcribe(P.load_wav(w), vad_filter=True, beam_size=1, condition_on_previous_text=False)
        for s in segs:
            ws.append((float(s.start), s.text))
            if time.time() > until:  # หมดเวลา: ใช้เท่าที่ฟังทัน (ไม่จำลงคลัง)
                ws.append((-1.0, ""))
                break
    finally:
        w.unlink(missing_ok=True)
    return _merge([x for x in ws if x[0] >= 0]) + ([[-1.0, ""]] if ws and ws[-1][0] < 0 else [])


class Heard:
    """อ่านคำพูดของคลิปต้นทางคู่ไปกับการโหลด: look(n, ไฟล์) ตอนโหลดเสร็จ · get() ตอนจะใช้"""

    def __init__(self, num: dict[int, dict], store: Path, wk: Path, cap: float = 75):
        self.num, self.store, self.wk, self.cap, self.got = num, store, wk, cap, {}
        self.ex = ThreadPoolExecutor(3)
        self.fs = {n: self.ex.submit(self._read, n) for n in num}

    def _read(self, n: int) -> list[list]:
        v = self.num[n]["id"]
        q = self.store / f"{v}.words.json"
        try:
            return json.loads(q.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        if str(v).startswith("x_"):  # ลิงก์ที่ไม่ใช่ YouTube: ไม่มีซับออนไลน์ให้อ่าน → ถอดเสียงจากไฟล์แทน
            return []
        try:
            r = _online(v)
        except Exception as e:
            print(f"🗣 อ่านซับคลิป {n} ไม่ได้:", str(e)[:90])
            return []
        self._keep(v, r)
        return r

    def _keep(self, v: str, r: list) -> None:
        if len(r) > 3:
            try:
                self.store.mkdir(parents=True, exist_ok=True)
                (self.store / f"{v}.words.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass

    def get(self, vids: dict[int, Path]) -> dict[int, list[list]]:
        t0 = time.time()
        wait([self.fs[n] for n in vids if n in self.fs], timeout=min(25, self.cap / 3))
        self.ex.shutdown(wait=False, cancel_futures=True)
        out = {n: self.fs[n].result() for n in vids if n in self.fs and self.fs[n].done() and not self.fs[n].cancelled() and not self.fs[n].exception()}
        on = sum(len(v) > 3 for v in out.values())
        for n in sorted((n for n in vids if len(out.get(n) or []) <= 3), key=lambda n: (-len(self.num[n].get("parts") or []), self.num[n].get("dur", 0))):
            if time.time() - t0 > self.cap - 8:
                break
            try:
                r = _listen(vids[n], self.wk, t0 + self.cap)
            except Exception as e:
                print(f"🗣 ถอดเสียงคลิป {n} ไม่ได้:", str(e)[:90])
                continue
            if r and r[-1][0] < 0:
                r = r[:-1]
            else:
                self._keep(self.num[n]["id"], r)
            out[n] = r
        out = {n: r for n, r in out.items() if len(r) > 3 and sum(len(w.split()) for _, w in r) > .5 * (r[-1][0] - r[0][0])}  # พูดน้อยกว่าครึ่งคำต่อวิ = ไม่ใช่คลิปเล่าเรื่อง
        print(f"⏱ 🗣 รู้คำพูดของคลิปต้นทาง {len(out)}/{len(vids)} คลิป (ซับ {on}) · {time.time() - t0:.0f} วิ")
        return out


def _sec(v) -> float:
    m = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(v))]
    return m[-1] + 60 * (m[-2] if len(m) > 1 else 0) + 3600 * (m[-3] if len(m) > 2 else 0) if m else -1.0


def match(about: str, lines: dict[int, str], words: dict[int, list[list]], num: dict[int, dict], pl: list[dict], cap: float = 70, ask=None, keep: Path | None = None) -> dict[int, list[tuple[int, float, float, int]]]:
    """→ {ประโยค: [(คลิป, เริ่ม, จบ, ความแน่ 3/2/1)]} ดีสุดก่อน"""
    import eppick as EP
    t0, out = time.time(), {}
    ids = sorted(lines)
    many = len(ids) > 170  # บทยาวมาก: ถามเฉพาะช่วงที่คลิปนั้นถูกเลือกมา + ช่วงข้างๆ

    def one(n: int):
        use = ids
        if many and not num[n].get("mine"):
            ks = {k + q for k in num[n].get("parts") or [] for q in (-1, 0, 1)}
            use = [i for k, p in enumerate(pl) if k in ks for i in p["ids"]]
        w = words[n]
        pr = SAID.format(about=about, title=str(num[n].get("title") or "")[:90], lines="\n".join(f"{i}. {lines[i][:200]}" for i in use),
                         words="\n".join(f"{int(t // 60)}:{int(t % 60):02} | {x[:260]}" for t, x in w)[:60000])
        mem = keep / f"{num[n].get('id')}_{hashlib.sha1(json.dumps([[i, lines[i]] for i in use], ensure_ascii=False).encode()).hexdigest()[:10]}.said.json" if keep and num[n].get("id") else None
        if mem and mem.is_file():  # หาภาพใหม่ในงานเดิม บทเดิม คลิปเดิม → ใช้ผลเดิม
            try:
                return n, [tuple(x) for x in json.loads(mem.read_text(encoding="utf-8"))]
            except (OSError, ValueError):
                pass
        for _ in range(2):
            left = cap - (time.time() - t0)
            if left < 10:
                return n, []
            try:
                d = (ask or (lambda q: EP._gem(q, None, left, each=45)))(pr)
                r = []
                for x in d.get("m") or []:
                    try:
                        i, a, z, s = int(x[0]), _sec(x[1]), _sec(x[2]), int(x[3])
                    except (TypeError, ValueError, IndexError):
                        continue
                    if i in lines and 0 <= a <= w[-1][0] + 20 and s >= 2:
                        r.append((i, a, min(max(z, a + 3), a + 22), min(s, 3)))
                if mem and r:
                    keep.mkdir(parents=True, exist_ok=True)
                    mem.write_text(json.dumps(r), encoding="utf-8")
                return n, r
            except Exception as e:
                print(f"🗣 จับคู่คำพูดคลิป {n} พลาด:", str(e)[:90])
        return n, []
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, words))
    for n, r in res:
        for i, a, z, s in r:
            out.setdefault(i, []).append((n, a, z, s))
    hit = {n: len({x[0] for x in r}) for n, r in res}
    for i in out:  # แน่กว่าก่อน · เท่ากัน = คลิปที่เล่าเรื่องนี้ละเอียดกว่า (ภาพต่อเนื่องจากคลิปเดียวกัน)
        near = {n: sum(any(y[0] == n for y in out.get(k) or []) for k in range(i - 3, i + 4) if k != i and k in lines) for n in {x[0] for x in out[i]}}
        out[i] = sorted(out[i], key=lambda x: (-x[3], -near[x[0]], -hit[x[0]]))[:4]
    sure = len(out)
    pos, fill = {i: k for k, i in enumerate(ids)}, {}
    for i in ids:  # ประโยคที่คั่นกลางระหว่างสองจังหวะของคลิปเดียวกัน → ภาพระหว่างนั้น
        if i in out:
            continue
        a_ = next((x for k in (1, 2, 3) if pos[i] - k >= 0 for x in out.get(ids[pos[i] - k]) or [] if x[3] > 1), None)
        z_ = a_ and next((x for k in (1, 2, 3) if pos[i] + k < len(ids) for x in out.get(ids[pos[i] + k]) or [] if x[3] > 1 and x[0] == a_[0]), None)
        if z_ and -2 < z_[1] - a_[2] < 60:  # ติดกันพอดี = ภาพรอบรอยต่อ
            fill[i] = [(a_[0], a_[2], z_[1], 1)] if z_[1] - a_[2] > 6 else [(a_[0], a_[1], z_[2], 1)]
        elif a_ and a_[3] == 3 and pos[i] and a_ in (out.get(ids[pos[i] - 1]) or []):  # ประโยคต่อท้าย (ความเห็น/ขยายความ) → ภาพถัดจากจังหวะเดิม
            fill[i] = [(a_[0], a_[2], a_[2] + 15, 1)]
    out.update(fill)
    print(f"⏱ 🗣 ประโยคที่คลิปต้นทางเล่าตรงกัน {sure}/{len(ids)} (+{len(out) - sure} จากช่วงคั่น) · {time.time() - t0:.0f} วิ")
    return out


def inside(f: dict, ms: list[tuple[int, float, float, int]]) -> float:
    """ฉากนี้อยู่ในจังหวะที่เล่าตรงแค่ไหน → แต้มเพิ่ม"""
    best = 0.0
    for q, (n, a, z, s) in enumerate(ms):
        if f["ep"] != n:
            continue
        t, e = float(f["t"]), max(float(f.get("nx") or 0), float(f["t"]) + 1)
        gap = 0.0 if t <= z and e >= a else min(abs(t - z), abs(a - e))
        if gap <= 5:
            best = max(best, {3: .17, 2: .12, 1: .08}[s] * (1 - gap / 8) - .015 * min(q, 2))
    return best
