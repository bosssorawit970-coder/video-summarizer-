"""อัปเดตโปรแกรมในคอมเองตอนเปิด run.bat — ไม่ต้อง Download ZIP มาวางทับเองอีก
เช็กเวอร์ชันล่าสุดบน GitHub → ถ้ามีใหม่ โหลดมาวางทับ (ไม่แตะ settings.txt / คีย์ / งานที่ทำไว้ / .venv)
เน็ตหลุดหรือ GitHub ล่ม → ข้ามไป ใช้เวอร์ชันเดิมต่อ (ไม่ทำให้เปิดโปรแกรมไม่ได้)"""
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

REPO = "bosssorawit970-coder/video-summarizer-"
BRANCH = "main"
HERE = Path(__file__).resolve().parent
VER = HERE / ".version"
SKIP = {"settings.txt", "ตั้งค่า.txt", ".env", ".keys.json", "run.bat"}  # run.bat กำลังรันอยู่ ห้ามเขียนทับ
SKIP_DIRS = {".venv", "jobs", "uploads", "assets", ".git", ".tools"}
UA = {"User-Agent": "sarupclip-updater"}


def main() -> int:
    for st in (sys.stdout, sys.stderr):  # หน้าต่างดำของ Windows บางเครื่องพิมพ์ภาษาไทยไม่ได้ → ไม่ให้ล่ม
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/commits/{BRANCH}", headers=UA)
        info = json.load(urllib.request.urlopen(req, timeout=15))
        sha = info["sha"]
        when = info["commit"]["committer"]["date"][:16].replace("T", " ")
    except Exception as e:
        print(f"   (เช็กอัปเดตไม่ได้: {str(e)[:80]} — ใช้เวอร์ชันเดิม)")
        return 0
    old = VER.read_text().strip() if VER.exists() else ""
    if sha == old:
        print(f"   เวอร์ชันล่าสุดแล้ว ✓ ({when} UTC)")
        return 0
    print(f"   มีเวอร์ชันใหม่ ({when} UTC) — กำลังอัปเดต…")
    try:
        req = urllib.request.Request(f"https://codeload.github.com/{REPO}/zip/refs/heads/{BRANCH}", headers=UA)
        data = urllib.request.urlopen(req, timeout=120).read()
        zf = zipfile.ZipFile(io.BytesIO(data))
    except Exception as e:
        print(f"   (โหลดเวอร์ชันใหม่ไม่ได้: {str(e)[:80]} — ใช้เวอร์ชันเดิม)")
        return 0
    req_old = (HERE / "requirements.txt").read_bytes() if (HERE / "requirements.txt").exists() else b""
    n = 0
    for name in zf.namelist():
        rel = name.split("/", 1)[1] if "/" in name else ""
        if not rel or name.endswith("/"):
            continue
        parts = Path(rel).parts
        if parts[0] in SKIP_DIRS or rel in SKIP:
            continue
        dst = HERE / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        body = zf.read(name)
        if not dst.exists() or dst.read_bytes() != body:
            dst.write_bytes(body)
            n += 1
    VER.write_text(sha)
    if (HERE / "requirements.txt").read_bytes() != req_old:
        (HERE / ".venv" / "installed.ok").unlink(missing_ok=True)  # มีไลบรารีใหม่ → ติดตั้งเพิ่มให้เอง
        print("   มีไลบรารีใหม่ — จะติดตั้งเพิ่มให้ (ครั้งเดียว)")
    print(f"   อัปเดตแล้ว ✓ ({n} ไฟล์)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
