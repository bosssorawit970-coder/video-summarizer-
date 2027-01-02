// หน้าจอแบบใหม่ (ธ.ค. 2026): ช่องเดียว → ทำคลิปเลย → ดูเฉพาะช็อตที่ไม่แน่ใจ → โหลด
// ใช้ฟอร์ม/คำสั่งเดิมของโปรแกรมอยู่เบื้องหลังทั้งหมด (ไม่ได้ทำระบบซ้ำ) · ปิดได้ที่ ตั้งค่า → ใช้หน้าจอแบบเดิม
(() => {
const q = (s, r = document) => r.querySelector(s), qa = (s, r = document) => [...r.querySelectorAll(s)];
const B = document.body;
const h = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const jpost = (u, b) => api(u, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(b)});
const VIEWS = ["nxHome", "nxWork", "nxTools", "nxSet", "nxFix", "nxEdit"];
const MAIN = ["s-upload", "s-progress", "s-review", "s-done", "s-batch", "s-shots"];
const isV = n => /\.(mp4|mov|m4v|webm|mkv)$/i.test(n || "");
const mm = t => `${Math.floor(t / 60)}:${String(Math.round(t % 60)).padStart(2, "0")}`;
const busy = j => ["queued", "analyzing", "rendering"].includes(j.status) || j.cut === "working";
let prefs = {last: {}}, on = true, form = false, view = "nxHome", list = [], listT = null, formT = "";

// ───────── โครงหน้า ─────────
const el = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };
const ICO = {
  plus: '<path d="M12 5v14M5 12h14"/>', work: '<path d="M4 5h16v14H4zM10 9l5 3-5 3z"/>',
  tools: '<path d="M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z"/>',
  set: '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>', back: '<path d="M15 5l-7 7 7 7"/>',
  cover: '<rect x="3" y="5" width="18" height="14" rx="2.5"/><circle cx="8.5" cy="10" r="1.6"/><path d="M4 17.5l5-4.5 3.5 3 3-2.5 5 4"/>',
  song: '<path d="M9 18V6l11-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/>',
  game: '<path d="M7.5 7h9a5 5 0 0 1 4.9 4.2l.5 3.4a2.7 2.7 0 0 1-4.7 2.2L15.5 15h-7l-1.7 1.8a2.7 2.7 0 0 1-4.7-2.2l.5-3.4A5 5 0 0 1 7.5 7z"/><path d="M8 9.6v3M6.5 11.1h3M15.5 10.2h.01M17.3 12h.01"/>',
  product: '<path d="M5 8h14l1 12H4zM8.5 10.5V7a3.5 3.5 0 0 1 7 0v3.5"/>',
  post: '<path d="M3 17l6-6 4 4 8-8M15 7h6v6"/>',
  stats: '<path d="M4 20h16M7 16v-4M12 16V5M17 16V9"/>',
  motion: '<rect x="7" y="5" width="14" height="14" rx="2.5"/><path d="M12 9.2v5.6l4.6-2.8zM3.5 8v8"/>',
  pron: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11.5a7 7 0 0 0 14 0M12 18.5V21M8.5 21h7"/>',
  short: '<rect x="6.5" y="3" width="11" height="18" rx="2.5"/><path d="M10.5 9v6l4.2-3z"/>',
  long: '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M10 9.2v5.6l4.6-2.8z"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3.6-3.6a4 4 0 0 0-5.7-5.7L12.4 6M14 10a4 4 0 0 0-5.7 0l-3.6 3.6a4 4 0 0 0 5.7 5.7l1.2-1.3"/>',
  send: '<path d="M21 3L10.5 13.5M21 3l-6.5 18-4-7.5L3 9.5z"/>', check: '<circle cx="12" cy="12" r="9"/><path d="M8 12.3l2.8 2.8L16 9.5"/>',
  ai: '<path d="M11 4l1.9 5.1L18 11l-5.1 1.9L11 18l-1.9-5.1L4 11l5.1-1.9zM18.5 15.5v5M16 18h5"/>',
  eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  chip: '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="10" y="10" width="4" height="4"/><path d="M9.5 3v3M14.5 3v3M9.5 18v3M14.5 18v3M3 9.5h3M3 14.5h3M18 9.5h3M18 14.5h3"/>',
  addon: '<path d="M4 8h4.2a2.3 2.3 0 1 1 4.6 0H17v4.2a2.3 2.3 0 1 1 0 4.6V20H4z"/>',
  update: '<path d="M20 11.5A8 8 0 0 0 5.6 7.2L4 9M4 4.5V9h4.5M4 12.5a8 8 0 0 0 14.4 4.3L20 15M20 19.5V15h-4.5"/>',
  disk: '<rect x="3" y="13" width="18" height="7" rx="2"/><path d="M3.5 14L6.5 5h11l3 9M7 16.5h.01M10.5 16.5H12"/>',
  power: '<path d="M12 3v9M7 6.3a8 8 0 1 0 10 0"/>',
  phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18h2"/>',
  bell: '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15zM10 20.8h4"/>',
  film: '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M7.5 4.5v15M16.5 4.5v15M3 9.5h4.5M3 14.5h4.5M16.5 9.5H21M16.5 14.5H21"/>',
  note: '<path d="M9 18V5.5l11-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="15.5" r="2.5"/>',
  wind: '<path d="M3 9h11a3 3 0 1 0-3-3M3 13h15a3 3 0 1 1-3 3M3 17h7a2.5 2.5 0 1 1-2.5 2.5"/>',
  layers: '<path d="M12 3.5l9 4.8-9 4.8-9-4.8zM3 12.5l9 4.8 9-4.8M3 16.5l9 4.5 9-4.5"/>',
  screen: '<rect x="3" y="4" width="18" height="12.5" rx="2"/><path d="M8.5 20.5h7M12 16.5v4"/>'};
const svg = (k, s = 24) => `<svg aria-hidden="true" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICO[k]}</svg>`;

const tile = (k, c, small) => `<i class="nxIc${small ? " s" : ""}" style="--c:${c}">${svg(k, small ? 20 : 26)}</i>`;  // ไอคอนสีประจำเมนู (จำสีแล้วหาเจอเร็ว)
const mini = (k, c) => `<i class="nxIc m" style="--c:${c}">${svg(k, 17)}</i>`;  // ขนาดเล็กในปุ่ม

function build() {
  const w = q(".wrap");
  w.prepend(el(`<section id="nxHome" class="nxv">
    <div class="nxTop"><span class="nxLogo">สรุป<i>คลิป</i></span><button type="button" class="nxPc" id="nxPc"><i></i><span>คอมพร้อมทำงาน</span></button></div>
    <h1>วางมาเลย เดี๋ยวทำคลิปให้</h1>
    <div class="nxCard">
      <div><label class="nxL" for="nxText">บท ลิงก์คลิป หรือแค่หัวข้อ</label>
      <textarea id="nxText" rows="5" maxlength="60000" placeholder="แตะแล้ววางได้เลย"></textarea></div>
      <div class="nxFiles" id="nxFiles" hidden></div>
      <div class="nx2"><button type="button" class="nxLine" id="nxAddPic">${mini("cover", "#0b7f8c")}<span>+ รูป / คลิป</span></button><button type="button" class="nxLine" id="nxAddAud">${mini("pron", "#7a3fd1")}<span>+ ไฟล์เสียง</span></button></div>
      <input type="file" id="nxPicIn" accept="image/*,video/*" multiple hidden><input type="file" id="nxAudIn" accept="audio/*,.wav,.mp3,.m4a,.opus" hidden>
      <div class="nxSay" id="nxSay" aria-live="polite" hidden></div>
      <button type="button" class="nxLine" id="nxChk" hidden></button><div class="nxHint" id="nxChkM" aria-live="polite" hidden></div>
    </div>
    <div class="nxSeg" id="nxLen"><button type="button" data-l="short" aria-pressed="true"><b>${mini("short", "#d92d37")}คลิปสั้น</b><span>แนวตั้ง ราว 1 นาที</span></button><button type="button" data-l="long" aria-pressed="false"><b>${mini("long", "#1f6fd6")}คลิปยาว</b><span>แนวนอน 3 นาทีขึ้นไป</span></button></div>
    <div class="nxLastRow"><span id="nxLast"></span><button type="button" class="nxLink" id="nxChange">เปลี่ยน</button></div>
    <button type="button" class="nxMain" id="nxGo" disabled>${svg("ai", 24)}ทำคลิปเลย</button>
    <div id="nxRecent" style="margin-top:14px"></div>
  </section>`));
  const mk = (id, inner) => w.insertBefore(el(`<section id="${id}" class="nxv hidden">${inner}</section>`), q("#s-upload"));
  mk("nxWork", `<h1>งานของฉัน</h1><div id="nxList"></div><button type="button" class="nxLink" id="nxEditList">ลบงาน</button>`);
  mk("nxTools", `<h1>เครื่องมือ</h1><div class="nxTools" id="nxToolGrid"></div>
    <h2>แบบกำหนดเองทุกช่อง</h2><div class="nxRows"><button type="button" class="nxRow" data-full="story"><span>${tile("short", "#d92d37", 1)}บทเป็นคลิปสั้น</span><small>เลือกทุกอย่างเอง</small></button>
    <button type="button" class="nxRow" data-full="shots"><span>${tile("long", "#1f6fd6", 1)}คลิปยาว</span><small>เสียงของฉัน + รูป</small></button><button type="button" class="nxRow" data-full="talk"><span>${tile("link", "#14804a", 1)}สรุปจากลิงก์</span><small>เลือกทุกอย่างเอง</small></button></div>
    <h2>ช่วยเหลือ</h2><div class="nxRows"><button type="button" class="nxRow" id="nxRep"><span>${tile("send", "#5b606c", 1)}ส่งรายงานให้ Claude</span><small>งานล่าสุด</small></button>
    <button type="button" class="nxRow" id="nxTest"><span>${tile("check", "#5b606c", 1)}ทดสอบโปรแกรม</span><small>ใช้เสียงฟรี</small></button></div>`);
  mk("nxSet", `<h1>ตั้งค่า</h1><div class="nxRows" id="nxState"></div><div class="nxRows" id="nxActs"></div><div class="nxRows"><label class="nxRow"><span>${tile("bell", "#b85a00", 1)}แจ้งเตือนเมื่อคลิปเสร็จ</span><input type="checkbox" id="nxNotify" checked></label>
    <label class="nxRow"><span>${tile("layers", "#0b7f8c", 1)}ภาพมีมิติ (รูปนิ่งขยับได้)</span><input type="checkbox" id="nxDepth" checked></label>
    <label class="nxRow"><span>${tile("wind", "#1f6fd6", 1)}ลบเสียงหายใจในเสียง Paxa</span><input type="checkbox" id="nxBreath" checked></label>
    <button type="button" class="nxRow" id="nxOld"><span>${tile("screen", "#5b606c", 1)}ใช้หน้าจอแบบเดิม</span><small>สลับกลับมาได้ทุกเมื่อ</small></button></div>
    <div id="nxStore"></div>`);
  mk("nxFix", `<button type="button" class="nxBack" data-back>${svg("back", 20)}กลับ</button><div class="nxFixTop"><b id="nxFixOk"></b><span id="nxFixN"></span></div><h1 id="nxFixT"></h1><div class="nxHint" id="nxFixWhy"></div>
    <div class="nxPics" id="nxFixP"></div><div class="nx2"><button type="button" class="nxLine" data-find>หาภาพเพิ่ม</button><button type="button" class="nxLine" data-mine>ใช้รูปของฉัน</button></div>
    <div class="nxHint" id="nxFixMsg" style="margin-top:10px;min-height:21px" aria-live="polite"></div><div class="nxStick"><button type="button" class="nxMain" id="nxFixGo">ใช้ภาพนี้</button></div>`);
  mk("nxEdit", `<button type="button" class="nxBack" data-back>${svg("back", 20)}กลับ</button><h1 style="margin-top:2px">แก้คลิป</h1>
    <div class="nxTabs" role="tablist">${[["pic", "ภาพ"], ["text", "บท"], ["voice", "เสียง"], ["music", "เพลง"]].map(([k, t]) => `<button type="button" class="nxTab" role="tab" data-tab="${k}">${t}</button>`).join("")}</div>
    <div id="nxEditB"></div><div class="nxStick"><button type="button" class="nxMain" id="nxSave" disabled>ยังไม่ได้แก้อะไร</button></div>`);
  B.append(el(`<nav id="nxNav" aria-label="เมนูหลัก">${[["nxHome", "plus", "สร้าง"], ["nxWork", "work", "งานของฉัน"], ["nxTools", "tools", "เครื่องมือ"], ["nxSet", "set", "ตั้งค่า"]]
    .map(([v, i, t]) => `<button type="button" data-v="${v}">${svg(i)}${t}</button>`).join("")}</nav>`));
  B.append(el(`<div id="nxShade"><div id="nxSheet" role="dialog" aria-modal="true"></div></div>`));

  q("#s-upload").prepend(el(`<div id="nxFormH"><button type="button" class="nxBack" data-back>${svg("back", 20)}กลับ</button><h1></h1></div>`));
  // กำลังทำ
  const pg = q("#s-progress");
  pg.prepend(el(`<div id="nxProgHead"><button type="button" class="nxBack" data-back>${svg("back", 20)}กลับ</button><h1 id="nxProgT">กำลังเริ่ม</h1><div class="nxHint" id="nxProgS">ปิดหน้านี้ได้ คลิปเสร็จแล้วแจ้งเตือนเข้ามือถือ</div></div>`));
  q("#cancelRow").before(el(`<div id="nxProgB"></div>`));

  // เสร็จ: ปุ่มหลัก 3 ปุ่ม ที่เหลือพับไว้ "อย่างอื่น" (ย้ายกล่องเดิมมาใส่ ไม่ได้ทำใหม่)
  const d = q("#s-done");
  d.prepend(el(`<div id="nxDoneTop" class="nxFixTop"><button type="button" class="nxBack" data-back>${svg("back", 20)}กลับ</button><span id="nxDoneT"></span></div>`));
  q("#outVid").setAttribute("playsinline", "");
  q("#outVid").after(el(`<div id="nxDone"><div id="nxDoneW"></div><a class="nxMain" id="nxDl">โหลดลงมือถือ</a>
    <div class="nx2"><button type="button" class="nxAlt" id="nxCap">ก๊อปแคปชัน</button><button type="button" class="nxAlt" id="nxEditGo">แก้คลิป</button></div>
    <button type="button" class="nxLine" id="nxShare" style="margin-top:8px" hidden>แชร์ / บันทึกลงคลังภาพ</button><div class="nxHint" id="nxWarn" style="margin:12px 4px 0"></div><div class="nxMore" id="nxDoneM"></div></div>`));
  more("#nxDoneM", [["เปลี่ยนเพลง", ["#mixBox"]], ["ชื่อคลิป คำอธิบาย แท็ก", ["#postBox"]], ["ภาพปก", ["#thumbBox"]], ["ตรวจคลิปก่อนอัป", ["#doneQc", "#rvBox"]],
    ["ทำเวอร์ชัน Facebook", ["#fbBox"]], ["ส่งเข้า CapCut", ["#ccBox"]], ["แพ็กเกม + Shorts", ["#gpBox"]]]);
  q("#nxDoneM").prepend(el(`<section id="nxRlS"><button type="button">ใส่เสียงจริง</button></section>`));
  q("#nxRlS button").onclick = () => { q("#outVid").pause(); rlOpen(); };
  q("#nxDoneM").append(el(`<section id="nxTl"><button type="button">ตัดต่อละเอียดบนไทม์ไลน์</button></section>`), el(`<section id="nxAllSc"><button type="button">แก้ทุกอย่างรายฉาก</button></section>`),
    el(`<section><button type="button" class="repBtn">ก๊อปรายงานส่ง Claude</button></section>`));
  q("#nxTl button").onclick = () => edOpen();
  q("#nxAllSc button").onclick = () => { q("#outVid").pause(); enterReview(); };

  // คลิปยาว
  const sh = q("#s-shots");
  sh.prepend(el(`<div id="nxLongTop" class="nxFixTop"><button type="button" class="nxBack" data-back>${svg("back", 20)}กลับ</button><span id="nxLongT"></span></div>`));
  q("#shDoneTitle").after(el(`<div id="nxLong"><div id="nxLongW"></div><div id="nxLongV"></div><a class="nxMain" id="nxLDl">โหลดลงมือถือ</a>
    <div class="nx2"><button type="button" class="nxAlt" id="nxLEd">แก้คลิป</button><button type="button" class="nxAlt" id="nxLCh">ก๊อปคำอธิบาย</button></div>
    <button type="button" class="nxMain" id="nxLCut" style="margin-top:8px">ตัดต่อเลย</button><div class="nxHint" id="nxLMsg" style="margin:10px 4px" aria-live="polite"></div><div class="nxMore" id="nxLongM"></div><div id="nxShots"></div></div>`));
  more("#nxLongM", [["ภาพทุกช็อต", ["#nxShots"]], ["เปลี่ยนเพลง", ["#cutMix"]], ["ตัด Shorts จากคลิปนี้", ["#nxScut"]], ["ใส่คลิปจากลิงก์", ["#footFold"]],
    ["ตั้งค่าตัดต่อ + ส่ง CapCut", ["#cutBox"]], ["ตารางช็อตแบบเต็ม", ["#board", "#shotTbl"]], ["ไฟล์อื่น (ซับ ตารางช็อต บท)", ["#nxFilesRow"]]]);
}
function more(box, rows) {
  const m = q(box);
  for (const [t, ids] of rows) {
    const s = el(`<section><button type="button" aria-expanded="false">${t}</button><div></div></section>`);
    s.dataset.for = ids[0].slice(1);
    s._ids = ids; m.append(s);
    s.firstElementChild.onclick = () => {
      const o = s.classList.toggle("on"); s.firstElementChild.setAttribute("aria-expanded", o);
      if (o) setTimeout(() => s.scrollIntoView({block: "start", behavior: "smooth"}), 30);
    };
  }
}
function adopt() {  // ย้ายกล่องเดิมมาอยู่ในหัวข้อที่พับไว้ (ทำครั้งเดียว ตอนรู้ว่าใช้หน้าจอแบบใหม่)
  if (adopt.did) return; adopt.did = true;
  q("#quickSet").after(q("#presetRow"));  // ชุดค่าที่บันทึกไว้: ย้ายไปใต้การตั้งค่า ไม่ขวางหัวหน้า
  const row = q("#shDlGuide")?.parentElement; if (row) row.id = "nxFilesRow";
  const sc = q("#scutBtn")?.closest("div[style*=dashed]"); if (sc) sc.id = "nxScut";
  const tbl = q("#shotTbl")?.parentElement;
  q("#nxLongV").append(q("#cutVid").parentElement);
  qa("#nxDoneM>section, #nxLongM>section").forEach(s => (s._ids || []).forEach(id => {
    const e = id === "#shotTbl" ? tbl : q(id); if (e) s.lastElementChild.append(e); if (e?.tagName === "DETAILS") e.open = true; }));
}

// ───────── เปลี่ยนหน้า ─────────
function hideAll() { [...VIEWS, ...MAIN].forEach(x => q("#" + x)?.classList.add("hidden")); }
function paintNav() {
  B.classList.toggle("nxDeep", !["nxHome", "nxWork", "nxTools", "nxSet"].includes(view));
  const cur = ["nxHome", "nxWork", "nxTools", "nxSet"].includes(view) ? view : form ? "nxTools" : "nxWork";
  qa("#nxNav button").forEach(b => b.dataset.v === cur ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
}
function go(v, keep) {
  view = v; form = false; hideAll(); q("#" + v).classList.remove("hidden");
  if (!keep) { clearTimeout(poll); clearTimeout(bPoll); }
  q("#outVid")?.pause?.(); q("#cutVid")?.pause?.();
  const hash = {nxHome: "", nxWork: "work", nxTools: "tools", nxSet: "set"}[v];
  if (hash != null) { job = null; if (location.hash.slice(1) !== hash) history.pushState(null, "", hash ? "#" + hash : location.pathname); }
  paintNav(); scrollTo(0, 0);
  if (v === "nxHome" || v === "nxWork") jobsNow();
  if (v === "nxHome") homePaint();
  if (v === "nxSet") setPaint();
}
function onShow(id) {  // หน้าเดิมสั่งเปิดหน้าไหน → จัดหน้าตาแบบใหม่ให้ตรงกัน
  if (!on) return;
  VIEWS.forEach(x => q("#" + x).classList.add("hidden"));
  if (id === "s-upload" && !form) return go("nxHome");
  if (id === "s-upload") q("#nxFormH h1").textContent = formT || {story: "บทเป็นคลิปสั้น", shots: "คลิปยาว", talk: "สรุปจากลิงก์"}[mode()] || "";
  view = id; paintNav(); scrollTo(0, 0);
}
function route(hs) {  // true = จัดการแล้ว
  if (!on) return false;
  if (NX.sent && hs) { NX.sent = false; startDone(); }
  const v = {"": "nxHome", work: "nxWork", tools: "nxTools", set: "nxSet"}[hs];
  if (v) { if (view !== v) go(v); return true; }
  return false;
}
function back() {
  if (view === "nxFix" || view === "nxEdit") return openJob(job.id);
  go(form ? "nxTools" : "nxWork");
}

// ───────── หน้าแรก ─────────
let pics = [], aud = null, len = "short", force = "", kindNow = "";
const VID = /(youtu\.?be|tiktok\.|facebook\.|fb\.watch|instagram\.|twitter\.|\/\/(www\.)?x\.com|bilibili|vimeo|twitch\.|dailymotion)/i;
const isVidF = f => (f.type || "").startsWith("video/") || isV(f.name);
function read() {
  const raw = unglue(q("#nxText").value).trim(), urls = linkList(raw);
  const rest = raw.replace(/https?:\/\/\S+/g, " ").replace(/[ \t]+/g, " ").trim(), n = rest.replace(/\s+/g, "").length;
  const vids = pics.filter(isVidF), ims = pics.filter(f => !isVidF(f)), vu = urls.filter(u => VID.test(u)), lines = rest.split("\n").map(s => s.trim()).filter(s => s.length > 1);
  const script = n >= 160;
  const o = {raw, urls, vu, rest, n, vids, ims, lines, ok: true};
  if (aud) return {...o, k: "shots", ok: n >= 20, say: n >= 20 ? `เสียงของบอส + บท ${long(n)} แบ่งช็อต จับคู่ภาพ แล้วตัดต่อให้จบ` : "ได้ไฟล์เสียงแล้ว วางบทพูดของเสียงนี้ด้วย", ask: n < 20};
  if (!raw && !pics.length) return {...o, k: "", ok: false, say: ""};
  if (!n && !urls.length && !vids.length) return {...o, k: "", ok: false, ask: true, say: `ได้รูป ${ims.length} ใบแล้ว ใส่บทหรือหัวข้อด้วย`};
  if (!script && (vu.length || (vids.length && !urls.length)) && force !== "topic") {
    const c = vu.length + vids.length;
    return {...o, k: "talk", say: `${c > 1 ? `${c} คลิป สรุปเป็นคลิปละเรื่อง` : vu.length ? "สรุปคลิปจากลิงก์" : "สรุปคลิปที่ส่งมา"} พากย์ไทย${n ? " ใส่ความเห็นของบอสไปด้วย" : ""}`};
  }
  if (!script && urls.length) return {...o, k: "story", sub: "link", say: "อ่านเนื้อหาจากลิงก์ แปล แล้วเล่าเป็นคลิป"};
  const mode = force || (script ? "script" : "topic");
  const nl = urls.length ? ` ใช้ภาพจาก${urls.length > 1 ? ` ${Math.min(urls.length, 5)} ลิงก์${urls.length > 5 ? "แรก" : ""}` : "ลิงก์"}` : "";
  const p = nl || ims.length || vids.length ? nl + (ims.length || vids.length ? ` ใช้${ims.length ? `รูปของบอส ${ims.length} ใบ` : ""}${vids.length ? ` คลิป ${vids.length} ไฟล์` : ""}` : "") : " หาภาพจริงจากเน็ตให้";
  if (mode === "topic") {
    const t = lines.length;
    return {...o, k: "story", sub: "topic", say: `หัวข้อ ${t > 1 ? `${Math.min(t, 10)} เรื่อง ได้ ${Math.min(t, 10)} คลิป` : "1 เรื่อง"} AI ค้นข้อมูลแล้วเขียนบทให้${ims.length || nl ? p : ""}`, alt: n >= 40 ? ["script", "พากย์ตามที่พิมพ์เลย"] : null};
  }
  if (len === "long") return {...o, k: "shots", say: `บทคลิปยาว ${long(n)}${p}${credit(n, "shVoice")}`, alt: null};
  return {...o, k: "story", sub: mode, say: `${mode === "rewrite" ? "ให้ AI เรียบเรียงใหม่ให้กระชับ" : `บทเล่าเรื่อง ${long(n)} พากย์ตามทุกคำ`}${p}${mode === "script" ? credit(n, "voice0") : ""}`,
    alt: mode === "rewrite" ? ["script", "พากย์ตามบทเดิมทุกคำ"] : ["rewrite", "ให้ AI เรียบเรียงใหม่"]};
}
const long = n => { const s = Math.round(n / 14.5); return s >= 90 ? `ราว ${Math.round(s / 60)} นาที` : `ราว ${Math.max(5, Math.round(s / 5) * 5)} วินาที`; };
const credit = (n, id) => (q("#" + id)?.value || "").startsWith("paxa:") ? ` (Paxa ราว ${Math.ceil(n / 100)} เครดิต)` : "";
function homePaint() {
  let r = read(); const s = q("#nxSay"), t = q("#nxText"), k = r.k || "story";
  if (k !== kindNow) { kindNow = k; useMode(k); r = read(); }  // เสียงของโหมดนี้มาก่อน แล้วค่อยบอกเครดิต
  t.style.height = "auto"; t.style.height = Math.min(document.activeElement === t ? innerHeight * .4 : 118, Math.max(118, t.scrollHeight)) + "px";
  s.hidden = !r.say; s.classList.toggle("ask", !!r.ask);
  s.innerHTML = r.say ? `<b>${r.ask ? "อีกนิดเดียว:" : "เข้าใจแล้ว:"}</b> ${h(r.say)}${r.alt ? ` <button type="button" data-alt="${r.alt[0]}">${r.alt[1]}</button>` : ""}${k === "talk" ? styleSel() : ""}${k === "story" && r.urls.length && r.sub !== "link" ? `<br>ถ้าอยากได้เสียงจากลิงก์ด้วย พอคลิปเสร็จกด "ใส่เสียงจริง"` : ""}` : "";
  if (q("#nxSty")) q("#nxSty").onchange = e => { q("#talkStyle0").value = e.target.value; q("#talkStyle0").dispatchEvent(new Event("change", {bubbles: true})); };
  q("#nxGo").disabled = !r.ok; chkPaint(r);
  const nf = pics.length; q("#nxAddPic span").textContent = nf ? `รูป / คลิป (${nf})` : "+ รูป / คลิป"; q("#nxAddAud span").textContent = aud ? "เปลี่ยนเสียง" : "+ ไฟล์เสียง";
  qa("#nxLen button").forEach(b => b.setAttribute("aria-pressed", b.dataset.l === (r.k === "shots" ? "long" : len)));
  lastPaint();
}
// 🤣 แนวของคลิปที่สรุป: ปกติโปรแกรมดูคลิปแล้วเลือกให้เอง
const styleSel = () => `<label class="nxRow nxSty"><span>แนวคลิป</span><select id="nxSty">${[["", "เลือกให้เอง"], ["critic", "เล่า + วิจารณ์"], ["fun", "ปั่น / รีแอค"]].map(([v, t]) => `<option value="${v}"${v === (q("#talkStyle0")?.value || "") ? " selected" : ""}>${t}</option>`).join("")}</select></label>`;
// ── ตรวจบทก่อนพากย์ (กดเองเท่านั้น ไม่เพิ่มเวลาทำคลิป ไม่ใช้เครดิตเสียง) ──
const chk = {busy: 0, note: "", was: null};
const isScript = r => !aud && r.n >= 160 && !r.urls.length && (r.k === "shots" || (r.k === "story" && ["script", "rewrite"].includes(r.sub)));
function chkPaint(r) {
  const b = q("#nxChk"), m = q("#nxChkM"), ok = isScript(r); b.hidden = !ok && !chk.busy; b.disabled = !!chk.busy;
  b.innerHTML = chk.busy ? `กำลังตรวจบท <span id="nxChkT"></span>` : `${svg("check", 20)}ตรวจบทก่อนพากย์`;
  m.hidden = b.hidden || !chk.note; m.innerHTML = chk.note ? h(chk.note) + (chk.was != null ? ` <button type="button" class="nxLink" id="nxChkU">ใช้บทเดิม</button>` : "") : "";
  const u = q("#nxChkU"); if (u) u.onclick = () => { q("#nxText").value = chk.was; chk.was = null; chk.note = "กลับไปใช้บทเดิมแล้ว"; homePaint(); };
}
async function chkGo() {
  const text = q("#nxText").value, isLong = read().k === "shots", t0 = Date.now(); chk.busy = 1; chk.note = ""; chk.was = null; homePaint();
  const tick = setInterval(() => { const e = q("#nxChkT"); if (e) e.textContent = `${Math.round((Date.now() - t0) / 1000)} วิ`; }, 1000);
  let r = null, err = "";
  try {
    const {id} = await jpost("/api/scriptcheck", {text, long: isLong});
    for (let miss = 0, late = false; !late;) {  // จอดับไปนาน กลับมาแล้วยังถามผลอีกรอบก่อนยอมแพ้
      late = Date.now() - t0 > 150000;
      await new Promise(z => setTimeout(z, 1500));
      const x = await api("/api/scriptcheck?id=" + id).catch(() => { if (++miss > 8) throw new Error("ต่อคอมไม่ได้ ลองอีกครั้ง"); return null; });
      if (x?.status === "done") { r = x.result; break; } if (x?.status === "error") throw new Error(x.error);
    }
    if (!r) err = "ใช้เวลานานเกินไป ลองใหม่อีกครั้ง";
  } catch (e) { err = e.message || "ตรวจไม่ได้ ลองอีกครั้ง"; }
  clearInterval(tick); chk.busy = 0; chk.note = err; homePaint();
  if (r && view !== "nxHome") chk.note = "ตรวจเสร็จแล้ว กดปุ่มอีกครั้งเพื่อดูผล";
  if (r && view === "nxHome") { if (q("#nxText").value === text) chkSheet(text, r); else { chk.note = "บทเปลี่ยนไปแล้ว กดตรวจใหม่อีกครั้ง"; homePaint(); } }
}
function chkSheet(text, r) {
  const o = r.open, ed = r.items.filter(x => x.group === "edit"), fa = r.items.filter(x => x.group === "fact"), v = r.view, f = r.facts;
  const link = s => s ? ` <a href="${h(s.url)}" target="_blank" rel="noopener noreferrer">${h(s.title)}</a>` : "";
  const item = x => x.look ? `<div class="nxFixI"><b>${h(x.kind)}</b><p>${h(x.old)}</p><small>${h(x.why)}${link(x.src)}</small></div>`
    : `<label class="nxFixI pick"><input type="checkbox" data-i="${x.id}"${x.on ? " checked" : ""}><b>${h(x.kind)}</b><del>${h(x.old)}</del>${x.new ? `<p>${h(x.new)}</p>` : `<p class="cut">ตัดประโยคนี้ออก</p>`}<small>${h(x.why)}${link(x.src)}</small></label>`;
  const none = t => `<div class="nxHint nxNone">${t}</div>`;
  const s = sheet(`<h2>ผลตรวจบท</h2><div class="nxHint">เลือกจุดที่อยากแก้ บทจะเปลี่ยนเมื่อกดปุ่มล่างเท่านั้น</div>
    ${r.edited ? `<h3>เปิดเรื่อง${o?.level ? `: ${h(o.level)}` : ""}</h3>${o?.why ? `<div class="nxHint">${h(o.why)}</div>` : ""}
    ${o?.new.length ? `<div class="nxOpen"><label class="nxFixI pick"><input type="radio" name="nxOp" value="" checked><b>แบบเดิม</b><p>${h(o.old)}</p></label>${o.new.map((t, i) => `<label class="nxFixI pick"><input type="radio" name="nxOp" value="${i}"><b>แบบที่ ${i + 1}</b><p>${h(t)}</p></label>`).join("")}</div>` : ""}
    <h3>ช่วงที่น่าแก้</h3>${ed.map(item).join("") || none("ไม่เจอช่วงยืด วกวน หรือเรื่องที่กระโดดข้าม")}` : none("ตรวจการเรียบเรียงไม่ได้ตอนนี้ ลองกดตรวจใหม่อีกครั้ง")}
    <h3>ข้อมูลในบท</h3>${fa.map(item).join("")}${!f.ok ? none("ค้นเว็บเช็กข้อมูลไม่ได้ตอนนี้ ยังไม่ได้ตรวจส่วนนี้") : `${fa.length ? "" : none(`ค้นเว็บ${f.checked ? ` ${f.checked} ข้อ` : "แล้ว"} ไม่เจอจุดที่ผิดชัดเจน`)}${f.sources.length ? `<div class="nxHint nxSrc">เว็บที่ใช้เช็ก:${f.sources.map(link).join(", ")}</div>` : ""}`}
    ${v.new ? `<h3>มุมมองของช่อง</h3><label class="nxFixI pick"><input type="checkbox" data-v><b>บทยังไม่มีความเห็นของเรา</b><p>${h(v.new)}</p><small>แทรกหลัง “…${h(v.after)}”</small></label>` : ""}
    <button type="button" class="nxMain" data-x="ok" id="nxChkOk" style="margin-top:14px"></button>`);
  const n = () => { const k = qa("[data-i]:checked,[data-v]:checked", s).length + (q("[name=nxOp]:checked", s)?.value ? 1 : 0); q("#nxChkOk").textContent = k ? `ใช้ที่เลือก ${k} จุด` : "ใช้บทเดิม"; return k; };
  s.onchange = n; n();
  q("#nxChkOk").onclick = () => {
    const k = n(); if (!k) return sheetClose();
    const op = q("[name=nxOp]:checked", s)?.value, cuts = [];
    if (op) cuts.push([o.a, o.b, o.new[+op]]);
    qa("[data-i]:checked", s).forEach(c => { const x = r.items.find(y => y.id === +c.dataset.i); if (!cuts.some(([a, b]) => x.a < b && a < x.b)) cuts.push([x.a, x.b, x.new]); });
    let done = cuts.length;
    if (q("[data-v]:checked", s)) { const c = cuts.find(([a, b]) => a < v.at && v.at <= b); if (c) c[2] = (c[2] + " " + v.new).trim(); else cuts.push([v.at, v.at, " " + v.new]); done++; }
    let t = text; cuts.sort((a, b) => b[0] - a[0] || b[1] - a[1]).forEach(([a, b, w]) => { if (!w && (!a || t[a - 1] === "\n") && t[b] === "\n") b++; t = t.slice(0, a) + w + t.slice(b); });
    t = t.replace(/[ \t]{2,}/g, " ").replace(/\n{3,}/g, "\n\n").trim();
    chk.was = text; chk.note = `แก้บทแล้ว ${done} จุด`; q("#nxText").value = t; sheetClose(); homePaint();
  };
}

// ── ชื่อคลิป + ปก 3 แบบ ──
let cov = null;
async function coverSheet(jid) {
  const s = sheet(`<h2>ชื่อและปก 3 แบบ</h2><label class="nxL" for="nxCvT">ชื่อคลิป หัวข้อ หรือวางบททั้งบท</label><textarea id="nxCvT" rows="2" maxlength="4000"></textarea>
    <button type="button" class="nxMain" id="nxCvGo" style="margin-top:8px">คิดให้ 3 แบบ</button><div class="nxHint" id="nxCvM" aria-live="polite" style="margin:8px 2px"></div><div id="nxCvL"></div>
    <div class="nx2" style="margin-top:12px"><button type="button" class="nxLine" id="nxCvOld">ใส่ตัวหนังสือเอง</button><button type="button" class="nxLine" id="nxCvX">ปิด</button></div>`);
  s.onchange = null;
  const T = q("#nxCvT"), M = q("#nxCvM"), old = p => { sheetClose(); q("#thM").classList.remove("hidden"); if (!p) return; q("#thTitle").value = p.title; q("#thPrompt").value = p.prompt; q("#thPromptBox").classList.remove("hidden");
    q("#thTop").value = ""; q("#thMain").value = p.l1.slice(0, 24); q("#thAcc").value = p.l1.includes(p.accent) ? p.accent : ""; q("#thBan").value = p.banner; q("#thNum").value = p.num; };
  const paint = () => {
    q("#nxCvGo").textContent = cov?.packs ? "คิดใหม่อีก 3 แบบ" : "คิดให้ 3 แบบ"; if (!cov?.packs) return q("#nxCvL").innerHTML = "";
    const hi = (t, a, c) => a && t.includes(a) ? h(t).replace(h(a), `<i class="${c}">${h(a)}</i>`) : h(t);
    q("#nxCvL").innerHTML = cov.packs.map((p, i) => `<article class="nxCv"><div class="im"><span>${hi(p.l1, p.accent, "pk")}</span><span>${p.l1.includes(p.accent) ? h(p.l2) : hi(p.l2, p.accent, "pk")}</span>${p.banner ? `<em>${hi(p.banner, p.num, "rd")}</em>` : ""}<u>ตัวเอกอยู่ฝั่งนี้</u></div>
      <b>${i + 1}. ${h(p.label)}</b><p>${h(p.title)}</p>${p.why ? `<small>${h(p.why)}</small>` : ""}
      <div class="nx2"><button type="button" class="nxAlt" data-cp="${i}">ก๊อป prompt ปก</button><button type="button" class="nxLine" data-ct="${i}">ก๊อปชื่อคลิป</button></div></article>`).join("") +
      `<a class="nxLine" href="https://chatgpt.com/" target="_blank" rel="noopener noreferrer">เปิด ChatGPT</a><div class="nxHint" style="margin-top:10px">วาดครบแล้ว ใส่ปกกับชื่อทั้ง 3 แบบใน YouTube Studio บนคอม ที่ A/B testing ให้คนดูตัดสิน ตัวอย่างด้านบนโชว์แค่ข้อความ ภาพจริงมาจาก prompt</div>`;
  };
  q("#nxCvOld").onclick = () => old(cov?.packs?.[0]); q("#nxCvX").onclick = sheetClose;
  q("#nxCvL").onclick = async e => { const b = e.target.closest("[data-cp],[data-ct]"); if (!b) return; const p = cov.packs[+(b.dataset.cp ?? b.dataset.ct)], was = b.textContent;
    let ok = false; try { await navigator.clipboard.writeText(b.dataset.cp != null ? p.prompt : p.title); ok = true; } catch (x) {}
    b.textContent = ok ? "ก๊อปแล้ว" : "ก๊อปไม่ได้ ลองอีกครั้ง"; setTimeout(() => b.textContent = was, 1500); };
  q("#nxCvGo").onclick = async () => { const b = q("#nxCvGo"), t0 = Date.now(); b.disabled = true; b.textContent = "กำลังคิด"; M.textContent = "ไม่เกิน 1 นาที";
    const sent = T.value.trim();
    try { const r = await jpost("/api/thumb/three", {title: sent, job: jid || ""}); cov = r; M.textContent = `เสร็จใน ${Math.round((Date.now() - t0) / 1000)} วิ`; }
    catch (x) { M.textContent = x.message || "คิดไม่ได้ ลองอีกครั้ง"; }
    if (q("#nxCvGo") === b) { b.disabled = false; paint(); } };
  const jt = jid ? job?.plan?.title || job?.opts?.title || "" : "";
  const last = await api("/api/thumb/three").catch(() => ({})); if (q("#nxCvT") !== T) return;
  cov = last?.packs && (!jid || last.job === jid) ? last : null; if (!T.value) T.value = jt || cov?.title || ""; paint();
}

function filesPaint() {
  const f = q("#nxFiles"); f.hidden = !pics.length && !aud; f.innerHTML = "";
  pics.forEach((x, i) => { const d = el(`<div class="f">${isVidF(x) ? "คลิป" : ""}<button type="button" aria-label="เอาออก">×</button></div>`);
    if (!isVidF(x)) { const im = new Image(); im.alt = ""; im.src = URL.createObjectURL(x); im.onload = () => URL.revokeObjectURL(im.src); d.prepend(im); }
    q("button", d).onclick = () => { pics.splice(i, 1); filesPaint(); homePaint(); }; f.append(d); });
  if (aud) { const d = el(`<div class="f">เสียง<button type="button" aria-label="เอาออก">×</button></div>`); q("button", d).onclick = () => { aud = null; filesPaint(); homePaint(); }; f.append(d); }
}

// ── ค่าที่ใช้ครั้งก่อน (จำไว้ที่คอม) ──
const KEEP = {v: ["voice0", "rate0", "sfx0", "music0", "mvol0", "mascot0", "mascotPos0", "mascotShow0", "channel0", "logo0", "gstyle0", "whisper", "shVoice", "nxCutMusic", "nxCutFill", "nxCutSfx", "nxCutLive", "nxCutBoss", "nxLay"],
  c: ["cover0", "real0", "end0", "graphics", "videos", "verify", "refOnly"], r: ["image_source", "clip_style", "style"]};
const extra = {nxCutMusic: "__auto__", nxCutFill: "web", nxCutSfx: "1", nxCutLive: "1", nxCutBoss: "1", nxLay: ""};
const val = id => id in extra ? extra[id] : q("#" + id)?.value;
function setRadio(n, v) { const e = q(`:is(#s-upload,#modeSeg) input[name="${n}"][value="${v}"]`); if (e && !e.checked) { e.checked = true; e.dispatchEvent(new Event("change", {bubbles: true})); } }
function useMode(k) {
  if (!cfg) return;
  setRadio("mode", k); if (mode() !== k) return; modeChanged();
  const L = prefs.last?.[k]; if (!L) return;
  for (const [id, v] of Object.entries(L.v || {})) {
    if (id in extra) { extra[id] = id === "nxCutMusic" && v && v !== "__auto__" && !(assets.music || []).includes(v) ? "__auto__" : v; continue; }  // เพลงที่จำไว้ถูกลบแล้ว → ตามช่วงเรื่อง
    const e = q("#" + id); if (!e || (e.tagName === "SELECT" && ![...e.options].some(o => o.value === String(v)))) continue;
    e.value = v; e.dispatchEvent(new Event(e.type === "range" ? "input" : "change", {bubbles: true}));
  }
  for (const [id, v] of Object.entries(L.c || {})) { const e = q("#" + id); if (e && !e.disabled && e.checked !== v) { e.checked = v; e.dispatchEvent(new Event("change", {bubbles: true})); } }
  for (const [n, v] of Object.entries(L.r || {})) setRadio(n, v);
}
function remember(k) {
  const o = {v: {}, c: {}, r: {}};
  KEEP.v.forEach(id => { const v = val(id); if (v != null) o.v[id] = v; }); KEEP.c.forEach(id => { const e = q("#" + id); if (e) o.c[id] = e.checked; });
  KEEP.r.forEach(n => { const e = q(`#s-upload input[name=${n}]:checked`); if (e) o.r[n] = e.value; });
  (prefs.last ||= {})[k] = o; jpost("/api/prefs", {last: {[k]: o}}).catch(() => {});
}
const optTxt = id => (q("#" + id)?.selectedOptions?.[0]?.textContent || "").replace(/\(.*$|—.*$/s, "").trim();
const vName = id => { const v = q("#" + id)?.value || "", t = optTxt(id).replace(/^[^\wก-๙]+/, ""); return v.startsWith("paxa:") ? (/paxa/i.test(t) ? t : "Paxa " + t) : t; };
function lastPaint() {
  const k = kindNow || "story", parts = [vName(k === "shots" ? "shVoice" : "voice0") || "เสียงมาตรฐาน"];
  if (aud) parts[0] = "เสียงของบอส";
  if (k === "shots") parts.push(extra.nxCutMusic === "" ? "ไม่มีเพลง" : "มีเพลง");
  else parts.push(q("#music0")?.value ? "มีเพลง" : "ไม่มีเพลง", q("#cover0")?.checked ? "มีปก" : "ไม่มีปก");
  q("#nxLast").textContent = (prefs.last?.[k] ? "เหมือนครั้งก่อน: " : "ใช้: ") + parts.join(", ");
}

// คลังเพลงฟรี "♫ อารมณ์ - ชื่อ.mp3" → จัดกลุ่มตามอารมณ์ในช่องเลือก
const libOf = n => /^♫ (.+?) - (.+)\.mp3$/.exec(n);
function musGroups(all) {
  const g = [["เพลงของฉัน", all.filter(n => n[0] !== "✨" && !libOf(n))], ["เพลงที่โปรแกรมหามา", all.filter(n => n[0] === "✨")]], m = new Map();
  all.forEach(n => { const l = libOf(n); if (l) m.set(l[1], [...(m.get(l[1]) || []), n]); });
  return [...g, ...[...m].map(([k, v]) => ["คลังเพลง: " + k, v])].filter(x => x[1].length);
}
const musName = n => (libOf(n)?.[2] || n).replace(/\.(mp3|m4a|aac|wav|ogg|opus)$/i, "");
const musOpts = cur => musGroups(assets.music || []).map(([t, l]) => `<optgroup label="${h(t)}">${l.map(n => `<option value="${h(n)}"${n === cur ? " selected" : ""}>${h(musName(n))}</option>`).join("")}</optgroup>`).join("");
// ── เพลง: จาก YouTube / ไฟล์ในมือถือ / ฟัง (ใช้ทั้งแผ่นตั้งค่าและหน้าแก้คลิป) ──
const musBtns = (to, can) => `<div class="nxMus"><button type="button" class="nxLine ytmOpen" data-to="${to}">เพลงจาก YouTube</button><button type="button" class="nxLine" id="nxMusU">+ ไฟล์เพลง</button><button type="button" class="nxLine" id="nxMusH"${can ? "" : " disabled"}>ฟัง</button><button type="button" class="nxLine" id="nxMusD"${(assets.music || []).length ? "" : " disabled"}>ลบ</button></div>`;
const hearStop = () => { if (NX.au) { NX.au.pause(); NX.au = null; } const b = q("#nxMusH"); if (b) b.textContent = "ฟัง"; };
const SNAP = ["music0", "logo0", "mascot0", "mascotPos0", "mascotShow0", "gstyle0", "end0", "sfxLib0"];  // โหลดรายชื่อเพลงใหม่แล้วช่องพวกนี้เด้งกลับค่าเก่า → จำไว้คืนให้
let snap = [];
function musWire(cur) {
  const keep = () => { hearStop(); snap = SNAP.map(id => q("#" + id)).filter(Boolean).map(e => [e, e.type === "checkbox" ? e.checked : e.value]); };
  q(".nxMus .ytmOpen").addEventListener("click", keep);
  q("#nxMusU").onclick = () => { keep(); q(view === "nxEdit" ? '[data-up="music"][data-to="music"]' : '[data-up="music"]:not([data-to])').click(); };
  q("#nxMusH").onclick = () => { if (NX.au) return hearStop(); const n = cur(); if (!n || n === "__auto__") return;
    NX.au = new Audio(`/api/assets/music/${encodeURIComponent(n)}`); NX.au.volume = .6; NX.au.onended = hearStop; NX.au.play().catch(hearStop); q("#nxMusH").textContent = "หยุด"; };
  q("#nxMusD").onclick = () => musicDel(cur());
}
// ── ลบเพลงออกจากคลัง: เพลงที่เลือกอยู่ขึ้นก่อน · แตะ "ลบ" แล้วแตะ "ยืนยัน" (ไม่มีหน้าต่างเด้ง) ──
async function musicDel(cur, title) {
  hearStop(); const ed = view === "nxEdit", y = q("#nxSheet").scrollTop, name = musName, inSet = view === "nxSet";
  const all = assets.music || [];
  const row = n => `<div class="nxSong" data-n="${h(n)}"><span>${h(name(n))}<small></small></span><button type="button" class="nxLine" data-p>ฟัง</button><button type="button" class="nxLine" data-d>ลบ</button></div>`;
  const part = (t, l) => l.length ? `<div class="nxSongT">${t}</div>${l.map(row).join("")}` : "";
  const s = sheet(`<h2>${title || "ลบเพลง"}</h2><div class="nxHint">คลิปที่ทำเสร็จแล้วไม่กระทบ</div><div id="nxSongs">${part("เลือกอยู่", all.includes(cur) ? [cur] : [])}${musGroups(all.filter(n => n !== cur)).map(([t, l]) => part(t, l)).join("")}</div><button type="button" class="nxMain" data-x="ok" id="nxSongX" style="margin-top:12px">เสร็จแล้ว</button>`);
  q("#nxSongX").onclick = () => { hearStop(); if (inSet) { sheetClose(); setPaint(); } else if (ed) { sheetClose(); editPaint(); } else { openSettings(); q("#nxSheet").scrollTop = y; lastPaint(); } };
  let armed = null, tm = 0; const calm = () => { clearTimeout(tm); if (armed) { armed.classList.remove("on"); armed.textContent = "ลบ"; armed = null; } };
  const quiet = () => { hearStop(); qa("#nxSongs [data-p]").forEach(b => b.textContent = "ฟัง"); };
  q("#nxSongs").onclick = async e => {
    const b = e.target.closest("button"), r = b?.closest(".nxSong"); if (!r) return calm(); const n = r.dataset.n;
    if ("p" in b.dataset) { calm(); const was = b.textContent === "หยุด"; quiet(); if (was) return;
      NX.au = new Audio(`/api/assets/music/${encodeURIComponent(n)}`); NX.au.volume = .6; NX.au.onended = quiet; NX.au.play().catch(quiet); b.textContent = "หยุด"; return; }
    if (armed !== b) { calm(); armed = b; b.classList.add("on"); b.textContent = "ยืนยัน"; tm = setTimeout(calm, 5000); return; }
    clearTimeout(tm); armed = null; quiet(); b.disabled = true; b.textContent = "กำลังลบ";
    try { await api(`/api/assets/music/${encodeURIComponent(n)}`, {method: "DELETE"}); }
    catch (x) { b.disabled = false; b.classList.remove("on"); b.textContent = "ลบ"; r.querySelector("small").textContent = x.message || "ลบไม่ได้ ลองอีกครั้ง"; return; }
    assets.music = (assets.music || []).filter(m => m !== n); fillAssets(); if (store.get("music", "") === n) store.set("music", "");
    if (extra.nxCutMusic === n) extra.nxCutMusic = "__auto__"; if (edOpt?.music === n) delete edOpt.music;
    const t = r.previousElementSibling, last = t?.classList.contains("nxSongT") && !r.nextElementSibling?.classList.contains("nxSong"); r.remove(); if (last) t.remove();
    if (!q("#nxSongs .nxSong")) q("#nxSongs").innerHTML = `<div class="nxHint" style="padding:18px 0">ยังไม่มีเพลงในคลัง</div>`;
  };
  const use = await api("/api/musicuse").catch(() => ({})); qa("#nxSongs .nxSong").forEach(r => { const k = use[r.dataset.n]; if (k) r.querySelector("small").textContent = `ใช้อยู่ใน ${k} คลิป ถ้าแก้คลิปนั้นอีก เพลงจะหาย`; });
}
document.addEventListener("musicsaved", e => {  // เพลงใหม่เข้าโปรแกรมแล้ว → เลือกให้เลย
  if (!on || !q("#nxMusH")) return; const n = e.detail; hearStop();
  if (view === "nxEdit") { edOpt.music = n; return editPaint(); }
  snap.forEach(([x, v]) => { if (x.type === "checkbox") x.checked = v; else x.value = v; });
  if (kindNow === "shots") extra.nxCutMusic = n; else { q("#music0").value = n; q("#music0").dispatchEvent(new Event("change", {bubbles: true})); }
  const y = q("#nxSheet").scrollTop; openSettings(); q("#nxSheet").scrollTop = y; lastPaint();
});

// ── แผ่น "เปลี่ยน" ──
function sheet(html) { const s = q("#nxSheet"); s.innerHTML = html; q("#nxShade").classList.add("on"); s.scrollTop = 0; return s; }
function sheetClose() { hearStop(); q("#nxShade").classList.remove("on"); q("#nxSheet").innerHTML = ""; }
const copySel = (id) => { const e = q("#" + id); return e ? [...e.querySelectorAll("option:not([disabled])")].map(o => [o.value, o.textContent.replace(/\s+/g, " ").replace(/\s—.*$/, "").replace(/\s*\(แนะนำ\)/, "").trim(), o.selected]) : []; };
function openSettings() {
  const k = kindNow || "story", rows = [];
  const sel = (t, id, opts) => rows.push(`<label class="nxRow"><span>${t}</span><select data-id="${id}">${opts.map(([v, x, s]) => v === null ? x : `<option value="${h(v)}"${s ? " selected" : ""}>${h(x)}</option>`).join("")}</select></label>`);
  const ex = (t, id, opts) => sel(t, id, opts.map(([v, x]) => [v, x, extra[id] === v]));
  const chk = (t, id) => { const e = q("#" + id); if (e && !e.disabled) rows.push(`<label class="nxRow"><span>${t}</span><input type="checkbox" data-id="${id}"${e.checked ? " checked" : ""}></label>`); };
  const rad = (t, n) => { const rs = qa(`#s-upload input[name=${n}]`).filter(r => !r.disabled); if (rs.length) sel(t, "r:" + n, rs.map(r => [r.value, r.closest("label").textContent.replace(/\(.*$|—.*$/s, "").replace(/\s+/g, " ").trim().slice(0, 34), r.checked])); };
  if (k === "shots") {
    if (!aud) sel("เสียงพากย์", "shVoice", copySel("shVoice"));
    ex("ช็อตที่ไม่มีรูป", "nxCutFill", [["web", "หาภาพจริงจากเน็ต"], ["mixed", "ภาพจริง + AI วาด"], ["reuse", "ใช้รูปของบอสซ้ำ"]]);
    ex("เพลง", "nxCutMusic", [["__auto__", "ตามช่วงเรื่อง"], ["", "ไม่ใส่เพลง"], [null, musOpts(extra.nxCutMusic)]]);
    rows.push(musBtns("", !!extra.nxCutMusic && extra.nxCutMusic !== "__auto__"));
    ex("เสียงเอฟเฟกต์", "nxCutSfx", [["1", "ใส่เบาๆ"], ["0", "ไม่มีเอฟเฟกต์"]]);
    ex("เสียงจริงจากคลิป", "nxCutLive", [["1", "แทรกในฉากสำคัญ"], ["0", "ไม่แทรก"]]);
    if ((assets.puppet || []).length) ex("มาสคอต", "nxCutBoss", [["1", "โผล่ช่วงความเห็น"], ["0", "ไม่ใส่"]]);
  } else {
    sel("เสียงพากย์", "voice0", copySel("voice0")); sel("ความเร็วพูด", "rate0", copySel("rate0"));
    if (k === "story") { rad("ภาพประกอบ", "image_source"); rad("แบบคลิป", "clip_style"); }
    else ex("ขนาดจอ", "nxLay", [["", "ตามความยาวที่เลือก"], ...Object.entries(cfg.layouts || {})]);
    sel("เพลง", "music0", [["", "ไม่ใส่เพลง"], [null, musOpts(q("#music0").value)]]); rows.push(musBtns("music0", !!q("#music0").value)); sel("เสียงเอฟเฟกต์", "sfx0", copySel("sfx0")); chk("ใส่ภาพปกต้นคลิป", "cover0");
    if (k === "story") { chk("หาเสียงจริงมาแทรกให้", "real0"); chk("รูปไม่พอ ใช้รูปของฉันซ้ำ", "refOnly"); chk("แทรกคลิปวิดีโอฟรี", "videos"); }
    sel("มาสคอต", "mascot0", copySel("mascot0")); if (q("#mascot0").options.length > 1) { const t = id => copySel(id).map(([v, x, s]) => [v, x.replace(/^[^:]+: /, ""), s]); sel("มาสคอตโผล่", "mascotShow0", t("mascotShow0")); sel("ตำแหน่งมาสคอต", "mascotPos0", t("mascotPos0")); }
  }
  const s = sheet(`<h2>ตั้งค่าคลิปนี้</h2><div class="nxHint" style="margin-bottom:6px">จำไว้ใช้ครั้งต่อไปด้วย</div><div class="nxRows">${rows.join("")}</div>
    <div class="nx2" style="margin-top:12px"><button type="button" class="nxLine" id="nxHear">ฟังเสียงพากย์</button><button type="button" class="nxLine" id="nxFull">ตัวเลือกทั้งหมด</button></div>
    <button type="button" class="nxMain" id="nxOk" style="margin-top:10px">ใช้แบบนี้</button>`);
  const mcRows = () => ["mascotShow0", "mascotPos0"].forEach(i => { const e = q(`#nxSheet [data-id=${i}]`); if (e) { e.value = q("#" + i).value; e.closest(".nxRow").hidden = !q("#mascot0").value; } });  // ไม่ใส่มาสคอต = ไม่ต้องเห็นสองช่องนี้
  mcRows();
  s.onchange = e => { const id = e.target.dataset.id; if (!id) return;
    if (id in extra) extra[id] = e.target.value; else if (id.startsWith("r:")) setRadio(id.slice(2), e.target.value);
    else { const o = q("#" + id); if (o.type === "checkbox") o.checked = e.target.checked; else o.value = e.target.value; o.dispatchEvent(new Event("change", {bubbles: true})); }
    if (id === "mascot0") mcRows();
    if (id === "music0" || id === "nxCutMusic") { hearStop(); q("#nxMusH").disabled = !e.target.value || e.target.value === "__auto__"; }
    lastPaint(); };
  musWire(() => val(k === "shots" ? "nxCutMusic" : "music0"));
  q("#nxOk").onclick = () => { remember(k); sheetClose(); homePaint(); };
  q("#nxFull").onclick = () => { sheetClose(); fillForm(read()); full(k); };
  q("#nxHear").onclick = async e => { const b = e.target; b.disabled = true; b.textContent = "กำลังทำเสียง";
    try { const r = await jpost("/api/voice-preview", {voice: q(k === "shots" ? "#shVoice" : "#voice0").value, tone: k === "shots" ? "natural" : "story", rate: k === "shots" ? 0 : +q("#rate0").value, text: "สวัสดีครับ วันนี้มีเรื่องเหลือเชื่อมาเล่าให้ฟัง"}); new Audio(r.url).play().catch(() => {}); b.textContent = r.warn ? "เสียงนี้ใช้ไม่ได้ตอนนี้" : "ฟังอีกครั้ง"; }
    catch (x) { b.textContent = "ฟังไม่ได้"; } b.disabled = false; };
}
function full(k) { formT = ""; if (mode() !== k) useMode(k); form = true; show("s-upload"); form = true; paintNav(); B.classList.add("detOpen"); try { refreshTabs(); } catch (e) {} }

// ── เริ่มทำ: กรอกฟอร์มเดิมให้ แล้วกดปุ่มเดิม ──
const put = (id, fs) => { const d = new DataTransfer(); fs.forEach(f => d.items.add(f)); const e = q("#" + id); e.files = d.files; e.dispatchEvent(new Event("change", {bubbles: true})); };
const fire = (id, v) => { const e = q("#" + id); e.value = v; e.dispatchEvent(new Event("input", {bubbles: true})); e.dispatchEvent(new Event("change", {bubbles: true})); };
const tick = (id, v) => { const e = q("#" + id); if (e && e.checked !== v) { e.checked = v; e.dispatchEvent(new Event("change", {bubbles: true})); } };
function fillForm(r) {
  if (!r.k) return;
  tick("auto", true);
  if (r.k === "talk") {
    fire("url", r.vu.join("\n")); pick(r.vids); q("#note").value = r.rest;
    fire("target", len === "long" ? 300 : 60);
    q("#layout0").value = extra.nxLay || (len === "long" ? "original" : cfg.layouts?.vertical_blur ? "vertical_blur" : q("#layout0").value);
  } else if (r.k === "story") {
    tick("longform", len === "long"); if (len === "long") tick("quick", false);
    fire("storyText", r.sub === "link" ? r.raw : r.rest); tick("research", r.sub === "topic");
    setRadio("script_mode", r.sub === "rewrite" ? "rewrite" : "verbatim");
    put("refImgs", pics); fire("footUrls", r.sub === "link" ? "" : r.urls.join("\n"));
  } else if (r.k === "shots") {
    fire("shText", r.rest); q("#shTitle").value = ""; q(`input[name=shSrc][value=${aud ? "file" : "voice"}]`).click();
    put("shAudio", aud ? [aud] : []); put("shRefs", pics); fire("shFootUrls", r.urls.join("\n"));
  }
}
async function start() {
  const r = read(); if (!r.ok) return;
  if (kindNow !== r.k) { kindNow = r.k; useMode(r.k); }
  fillForm(r); remember(r.k); NX.autoCut = r.k === "shots" ? {...extra} : null;
  const b = q(r.k === "shots" ? "#shGo" : "#go"); b.disabled = false;
  NX.sent = true; b.click();
}
function startDone() {  // งานเข้าแล้ว → ล้างช่อง
  q("#nxText").value = ""; pics = []; aud = null; force = ""; NX.autoCut = null; q("#note").value = ""; if (q("#talkStyle0")) q("#talkStyle0").value = ""; filesPaint();
  ["refImgs", "shRefs", "shAudio"].forEach(k => put(k, [])); ["footUrls", "shFootUrls", "url"].forEach(k => fire(k, ""));  // ของคลิปที่แล้วต้องไม่ค้างในหน้าแบบละเอียด (เดิมลิงก์เก่าติดไปกับคลิปถัดไปโดยมองไม่เห็น)
}

// ───────── รายการงาน ─────────
const STEP = {download: "โหลดคลิป", transcribe: "ถอดเสียง", extract: "แยกเสียง", plan: "เขียนบท", images: "หาภาพ", render: "ตัดต่อ"};
function jobState(j) {
  if (j.status === "done" && j.cut === "working") return ["b", "กำลังตัดต่อ"];
  if (busy(j)) return ["b", j.status === "queued" ? "รอคิว" : `${STEP[j.step] || "กำลังทำ"} ${Math.round(j.progress || 0)}%`];
  if (j.status === "error") return ["e", "ไม่สำเร็จ"]; if (j.status === "cancelled") return ["w", "ยกเลิก"]; if (j.status === "review") return ["w", "รอตรวจบท"];
  if (j.mode === "shots" && j.cut !== "done") return ["w", "ยังไม่ตัดต่อ"];
  return j.weak ? ["w", `ให้ดู ${j.weak} ฉาก`] : ["", "เสร็จแล้ว"];
}
const when = t => { if (!t) return ""; const d = new Date(t * 1000), n = new Date(), same = d.toDateString() === n.toDateString(), y = new Date(n - 864e5).toDateString() === d.toDateString();
  return (same ? "วันนี้" : y ? "เมื่อวาน" : d.toLocaleDateString("th-TH", {day: "numeric", month: "short"})) + " " + d.toLocaleTimeString("th-TH", {hour: "2-digit", minute: "2-digit"}); };
const noTail = t => t.length === 40 && t.lastIndexOf(" ") > 20 ? t.slice(0, t.lastIndexOf(" ")) : t;  // ชื่อเก่าที่ถูกตัดกลางคำ
const cleanName = j => noTail(j.title || j.name || "งาน").replace(/^[^\wก-๙“"]+/u, "").replace(/\.(mp3|wav|m4a|opus|mp4|mov)$/i, "");
function jobCard(j, small) {
  const [c, s] = jobState(j);
  return `<button type="button" class="nxJob" data-id="${j.id}">${j.thumb ? `<img class="th" loading="lazy" alt="" src="/api/jobs/${j.id}/thumb.jpg">` : `<span class="th">${j.mode === "shots" ? "ยาว" : "คลิป"}</span>`}
    <span class="t"><b>${h(cleanName(j))}</b><small>${small ? "คลิปล่าสุด" : when(j.created) + (j.dur ? ` · ${mm(j.dur)} นาที` : "")}</small></span><span class="s ${c}">${s}</span></button>`;
}
async function jobsNow() {
  clearTimeout(listT);
  if (!on || !["nxHome", "nxWork"].includes(view)) return;
  try { list = await api("/api/jobs"); } catch (e) { return; }
  const b = list.filter(busy), pc = q("#nxPc");
  pc.classList.toggle("busy", !!b.length); q("span", pc).textContent = b.length ? (b.length > 1 ? `กำลังทำ ${b.length} งาน` : jobState(b[0])[1]) : "คอมพร้อมทำงาน";
  pc.onclick = () => b[0] && openJob(b[0].id);
  const top = b[0] || list.find(j => j.status === "done" && j.thumb);
  q("#nxRecent").innerHTML = top ? jobCard(top, !b.length) : "";
  if (view === "nxWork") q("#nxList").innerHTML = list.map(j => `<div class="nxJobW">${jobCard(j)}${busy(j) ? "" : `<button type="button" class="nxDel" data-del="${j.id}">ลบ</button>`}</div>`).join("") || `<div class="nxCard nxHint">ยังไม่มีงาน กด "สร้าง" เพื่อเริ่มคลิปแรก</div>`;
  if (b.length) listT = setTimeout(jobsNow, 4000);
}

// ───────── เครื่องมือ + ตั้งค่า ─────────
const TOOLS = [["cover", "ทำปก YouTube", "คิดชื่อและปก 3 แบบ", "#d92d37"], ["song", "วิเคราะห์เพลง", "เล่าความหมายเพลง", "#7a3fd1"], ["game", "ไฮไลต์เกม", "ตัดช่วงมันส์ให้", "#1f6fd6"], ["product", "ป้ายยาสินค้า", "ทำคลิปขายของ", "#b8520a"],
  ["post", "หากระแส เขียนโพสต์", "เรื่องที่คนค้นตอนนี้", "#c2307f"], ["stats", "สถิติช่อง", "คลิปไหนคนดูชอบ", "#14804a"], ["motion", "ภาพนิ่งให้ขยับ", "ทำรูปเป็นวิดีโอ", "#0b7d86"], ["pron", "คำอ่านชื่อเฉพาะ", "สอนให้อ่านถูก", "#4656c9"]];
async function tool(t) {
  if (t === "cover") return coverSheet("");
  if (t === "pron") return pronSheet();
  form = true; formT = TOOLS.find(x => x[0] === t)[1]; setRadio("mode", t === "song" ? "talk" : t); modeChanged(); kindNow = "";
  if (t === "song") { q("#talkStyle0").value = "song"; q("#talkStyle0").dispatchEvent(new Event("change", {bubbles: true})); }
  show("s-upload"); paintNav();
}
async function pronSheet() {
  const s = sheet(`<h2>คำอ่านชื่อเฉพาะ</h2><div class="nxHint">บรรทัดละคำ เช่น Pentakill = เพนต้าคิล</div><textarea id="nxPron" rows="10" style="margin:10px 0;width:100%"></textarea><button type="button" class="nxMain" id="nxPronS" disabled>กำลังโหลด</button><button type="button" class="nxLine" style="margin-top:8px" id="nxPronX">ปิด</button>`);
  q("#nxPronX").onclick = sheetClose;
  try { const r = await api("/api/pron"); q("#nxPron").value = Object.entries(r.mine || {}).map(([a, b]) => `${a} = ${b}`).join("\n"); q("#nxPronS").disabled = false; q("#nxPronS").textContent = "บันทึก"; } catch (e) { q("#nxPronS").textContent = "โหลดไม่ได้"; return; }
  q("#nxPronS").onclick = async () => { const mine = {}; q("#nxPron").value.split("\n").forEach(l => { const i = l.indexOf("="); if (i > 0 && l.slice(i + 1).trim()) mine[l.slice(0, i).trim()] = l.slice(i + 1).trim(); });
    try { await jpost("/api/pron", {mine}); q("#nxPronS").textContent = "บันทึกแล้ว"; setTimeout(sheetClose, 700); } catch (e) { q("#nxPronS").textContent = "บันทึกไม่ได้ ลองอีกครั้ง"; } };
}
async function setPaint() {
  const row = (ic, t, s, id) => `<${id ? "button type=button" : "div"} class="nxRow"${id ? ` id="${id}"` : ""}><span>${tile(ic[0], ic[1], 1)}${t}</span><small>${h(s)}</small></${id ? "button" : "div"}>`;
  q("#nxState").innerHTML = row(["ai", "#7a3fd1"], "AI หลัก (Gemini)", cfg?.providers?.gemini ? "พร้อม" : "ยังไม่ใส่คีย์") + row(["eye", "#0b7f8c"], "ตาสำรองในคอม", "กำลังเช็ก") + row(["chip", "#14804a"], "สมองการ์ดจอ", "กำลังเช็ก");
  q("#nxActs").innerHTML = row(["update", "#1f6fd6"], "อัปเดตโปรแกรม", "ราว 1 นาที", "nxUpd") + (q("#phoneBtn").classList.contains("hidden") ? "" : row(["phone", "#7a3fd1"], "เปิดในมือถือ", "QR กับ PIN", "nxPhone")) + row(["disk", "#5b606c"], "พื้นที่ในคอม", "ดูและลบไฟล์เก่า", "nxStoreB") + (q("#powerBtn").classList.contains("hidden") ? "" : row(["power", "#d92d37"], "ปิดคอม", "", "nxPow"));
  q("#nxUpd").onclick = () => q("#restartBtn").click(); q("#nxPhone") && (q("#nxPhone").onclick = () => q("#phoneBtn").click()); q("#nxPow") && (q("#nxPow").onclick = () => q("#powerBtn").click());
  q("#nxStoreB").onclick = () => { const b = q("#stBox"); q("#nxStore").append(b); b.classList.remove("hidden"); stLoad(); b.scrollIntoView({behavior: "smooth", block: "nearest"}); };
  q("#nxNotify").checked = prefs.notify !== false; q("#nxDepth").checked = prefs.depth !== false; q("#nxBreath").checked = prefs.breath !== false;
  const [ey, sm, tl, tm, ml] = await Promise.all([api("/api/eyes").catch(() => null), api("/api/smart").catch(() => null), api("/api/aitools").catch(() => null), api("/api/tmdb").catch(() => null), api("/api/musiclib").catch(() => null)]);
  const tN = (tl?.tools || []).filter(t => !t.have).length, tT = !tl ? "" : tl.status === "working" ? `กำลังโหลด ${tl.pct}%` : tN ? `ยังไม่มี ${tN} ตัว แตะเพื่อโหลด` : `พร้อม ${tl.tools.length} ตัว`;
  if (view !== "nxSet") return;
  const ins = ey?.install?.status === "working", eT = !ey ? "เช็กไม่ได้" : ins ? `กำลังโหลด ${ey.install.log || ""}` : ey.ready ? `พร้อม (${ey.model})` : ey.ollama ? "แตะเพื่อติดตั้ง 3–7 GB" : "ต้องเปิด Ollama ก่อน";
  q("#nxState").innerHTML = row(["ai", "#7a3fd1"], "AI หลัก (Gemini)", cfg?.providers?.gemini ? "พร้อม" : "ยังไม่ใส่คีย์") + row(["eye", "#0b7f8c"], "ตาสำรองในคอม", eT, ey && !ey.ready && !ins && ey.ollama ? "nxEyes" : "") + row(["chip", "#14804a"], "สมองการ์ดจอ", sm?.ready ? "พร้อม" : "ยังไม่พร้อม") + (tl ? row(["addon", "#b85a00"], "ตัวเสริมภาพและเสียง", tT, tN && tl.status !== "working" ? "nxTl_" : "") : "") + (tm ? row(["film", "#c2264b"], "ภาพหนังและซีรีส์", tm.ready ? "พร้อม" : "แตะเพื่อใส่คีย์ฟรี", "nxTm") : "") + (ml ? row(["note", "#7a3fd1"], "คลังเพลงฟรี", ml.status === "working" ? `กำลังโหลด ${ml.done}/${ml.total || "…"}` : ml.status === "error" ? ml.message : ml.have >= 20 ? `${ml.have} เพลง` : "แตะเพื่อโหลด", ml.status === "working" ? "" : "nxMl") : "");
  q("#nxMl") && (q("#nxMl").onclick = async () => { if (ml.have < 20) { await jpost("/api/musiclib", {}).catch(() => {}); return setPaint(); } assets = await api("/api/assets").catch(() => assets); musicDel("", "คลังเพลง"); });
  q("#nxTm") && (q("#nxTm").onclick = () => tmSheet(tm));
  q("#nxTl_") && (q("#nxTl_").onclick = async () => { await jpost("/api/aitools", {}).catch(() => {}); setPaint(); });
  q("#nxEyes") && (q("#nxEyes").onclick = async () => { await jpost("/api/eyes", {action: "install"}).catch(() => {}); setPaint(); });
  if (ins || tl?.status === "working" || ml?.status === "working") setTimeout(() => view === "nxSet" && setPaint(), 4000);
}

function tmSheet(tm) {  // 🎬 คีย์ TMDB: ภาพจากหนัง/ซีรีส์ที่บทพูดถึง
  const s = sheet(`<h2>ภาพหนังและซีรีส์</h2><div class="nxHint">${tm.ready ? "ใส่คีย์แล้ว บทที่พูดถึงหนังหรือซีรีส์จะได้ภาพจากเรื่องนั้น" : "ใส่คีย์ฟรีจาก TMDB ครั้งเดียว แล้วบทที่พูดถึงหนังหรือซีรีส์จะได้ภาพจากเรื่องนั้น"}</div>
    ${tm.ready ? "" : `<ol class="nxHint" style="margin:10px 0 4px;padding-left:22px"><li><a href="https://www.themoviedb.org/signup" target="_blank" rel="noopener">สมัครที่ TMDB</a> แล้วกดยืนยันในอีเมล</li><li>เปิด <a href="https://www.themoviedb.org/settings/api" target="_blank" rel="noopener">หน้าขอคีย์</a> เลือก Developer</li><li>ก๊อป API Key มาวางข้างล่าง</li></ol>`}
    <label class="nxL" for="nxTmK">${tm.ready ? "เปลี่ยนคีย์" : "คีย์"}</label><input id="nxTmK" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" style="width:100%">
    <div class="nxHint" id="nxTmM" style="margin:8px 0;min-height:21px" aria-live="polite"></div><button type="button" class="nxMain" id="nxTmS">บันทึก</button>
    ${tm.ready ? `<button type="button" class="nxLine" style="margin-top:8px" id="nxTmD">ลบคีย์</button>` : ""}<button type="button" class="nxLine" style="margin-top:8px" id="nxTmX">ปิด</button>
    <div class="nxHint" style="font-size:12px;margin-top:12px">${tm.notice || ""}</div>`);
  const m = q("#nxTmM", s), send = async key => { m.textContent = "กำลังเช็กคีย์"; q("#nxTmS").disabled = true; try { await jpost("/api/tmdb", {key}); sheetClose(); setPaint(); } catch (e) { m.textContent = e.message; q("#nxTmS").disabled = false; } };
  q("#nxTmS").onclick = () => { const k = q("#nxTmK").value.trim(); k ? send(k) : m.textContent = "ยังไม่ได้วางคีย์"; };
  q("#nxTmX").onclick = sheetClose; q("#nxTmD") && (q("#nxTmD").onclick = () => send(""));
}

// ───────── กำลังทำ ─────────
const FLOW = {story: [["plan", "อ่านบทและแบ่งฉาก"], ["images", "ดูภาพแล้วจับคู่กับประโยค"], ["render", "พากย์เสียงและตัดต่อ"]],
  shots: [["transcribe", "พากย์และจับเวลาแต่ละประโยค"], ["plan", "ดูภาพแล้วจับคู่กับประโยค"], ["cut", "ตัดต่อ ใส่ซับและเพลง"]],
  talk: [["download", "โหลดคลิป"], ["transcribe", "ฟังว่าในคลิปพูดอะไร"], ["plan", "ดูคลิปแล้วเขียนบท"], ["render", "พากย์เสียงและตัดต่อ"]]};
function onProgress(cut) {
  if (!on) return;
  const st = job.status, m = job.opts?.mode === "story" ? "story" : job.opts?.mode === "shots" ? "shots" : "talk", f = FLOW[m].filter(x => x[0] !== "download" || job.url);
  const step = cut ? "cut" : st === "rendering" ? "render" : job.step === "extract" ? "transcribe" : m === "story" && job.step === "queued" ? "plan" : job.step;
  let i = f.findIndex(x => x[0] === step); if (i < 0) i = 0;
  if (m === "shots" && !cut) i = (job.progress || 0) >= 90 ? 1 : 0;
  const tm = (job.timing || []).map(x => x[1]), pct = Math.round((cut ? cut.progress : job.progress) || 0);
  q("#nxProgT").textContent = st === "queued" ? "รอคิวอยู่" : f[i][1].replace(/^/, "กำลัง");
  q("#nxProgS").textContent = "ปิดหน้านี้ได้ คลิปเสร็จแล้วแจ้งเตือนเข้ามือถือ";
  const ims = [...new Set((job.plan?.scenes || []).map(s => s.img).filter(n => n && !isV(n)))].slice(-4);
  q("#nxProgB").innerHTML = `<div class="nxSteps">${f.map((x, k) => `<div class="${k < i ? "d" : k === i ? "n" : ""}">${x[1]}<span>${k < i ? "เสร็จ" : k === i ? pct + "%" : "รอ"}</span></div>`).join("")}</div>`
    + (ims.length ? `<div class="nxStrip">${ims.map(n => `<img alt="" src="/api/jobs/${job.id}/scenes/${n}">`).join("")}</div>` : "");
  if (cut) { q("#bar").style.width = pct + "%"; q("#msg").textContent = cut.message || ""; q("#cancelRow").classList.add("hidden"); q("#errRow").classList.add("hidden"); }
}

function onFail(m) {
  if (!on) return; const c = /ยกเลิก/.test(m || "");
  q("#nxProgT").textContent = c ? "ยกเลิกแล้ว" : "ทำไม่สำเร็จ"; q("#nxProgS").textContent = c ? "" : "ไม่ต้องเริ่มใหม่ทั้งหมด กดลองใหม่หรือส่งรายงานให้ Claude ได้"; q("#nxProgB").innerHTML = "";
}
// ───────── เสร็จ ─────────
function onDone() {
  if (!on) return;
  const t = (job.timing || []).reduce((a, x) => a + x[1], 0), D = job.output_duration, st = job.opts?.mode === "story";
  q("#nxDoneT").textContent = [D ? `${mm(D)} นาที` : "", t ? `ใช้เวลาทำ ${mm(t)}` : ""].filter(Boolean).join(", ");
  const wk = job.weak || [], w = q("#nxDoneW");
  w.innerHTML = wk.length ? `<div class="nxNote">มี ${wk.length} ฉากที่ไม่แน่ใจว่าภาพตรงกับประโยค<button type="button" id="nxFixOpen">เลือกภาพให้ ${wk.length} ฉากนี้</button></div>`
    : st && (job.plan?.scenes || []).length ? `<div class="nxGood">ภาพผ่านการตรวจครบทุกฉาก</div>` : "";
  if (job.qc && !job.qc.ok && !job.qc.skipped) w.append(el(`<div class="nxNote">ตรวจคลิปเจอ ${job.qc.issues.length} จุด: ${h(job.qc.issues.slice(0, 2).map(x => x.msg).join(" · "))}</div>`));
  q("#nxWarn").textContent = job.warn || "";
  q("#nxFixOpen") && (q("#nxFixOpen").onclick = fixOpen);
  q("#nxDl").href = `/api/jobs/${job.id}/output?download=1`;
  q("#nxShare").hidden = q("#shareBtn").classList.contains("hidden"); q("#nxCap").textContent = "ก๊อปแคปชัน"; q("#nxCap").disabled = !job.post;
  qa("#nxDoneM>section").forEach(s => { s.classList.remove("on"); if (s._ids) s.hidden = !s._ids.some(id => q(id) && !q(id).classList.contains("hidden")); });
  q("#nxTl").hidden = !st; q("#nxAllSc").hidden = !st; q("#nxRlS").hidden = !st;
}
async function capCopy() {
  const t = q("#postText").value, b = q("#nxCap");
  try { await navigator.clipboard.writeText(t); } catch (e) { const x = document.createElement("textarea"); x.value = t; document.body.append(x); x.select(); document.execCommand("copy"); x.remove(); }
  b.textContent = "ก๊อปแล้ว"; setTimeout(() => b.textContent = "ก๊อปแคปชัน", 1800);
}

// ───────── 🔊 เสียงจริงจากลิงก์ (คลิปสั้น) ─────────
let rl = null, rlT = null;
const rlFmt = t => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, "0")}`;
const rlWhere = at => at <= 0 ? "เปิดคลิป ก่อนเริ่มพูด" : at >= rl.scenes.length ? "ท้ายคลิป" : `หลัง "…${rl.scenes[at - 1].slice(-28).replace(/^[\u0e30-\u0e3a\u0e45-\u0e4e\s]+/, "")}"`;
const rlPrev = o => `/api/jobs/${rl.id}/real/prev.mp4?` + new URLSearchParams({src: o.src, s: o.s, len: o.len, gain: o.gain || 0, at: o.at, pic: o.pic === false ? 0 : 1, ...(o.cx != null ? {cx: o.cx} : {})});
async function rlOpen() {
  const id = job.id; let r; try { r = await api(`/api/jobs/${id}/real`); } catch (e) { return alert(e.message); }
  rl = {id, ...r, items: r.items || [], was: JSON.stringify(r.items || []), src: r.found?.src || r.srcs[0]?.src || "", want: r.found?.want || "", url: "", ed: null, k: -1};
  if (!q("#nxRl")) B.append(el(`<div id="nxRl" class="rl" role="dialog" aria-label="เสียงจริงจากลิงก์"></div>`));
  const R = q("#nxRl"); R.classList.add("on"); B.style.overflow = "hidden"; R.onclick = rlTap; R.oninput = e => { if (e.target.id === "rlUrl") rl.url = e.target.value; if (e.target.id === "rlWant") rl.want = e.target.value; };
  history.pushState({rl: 1}, ""); rlPaint(); if (rl.st?.status === "working") rlWatch();
}
function rlClose(pop) { if (!rl) return; clearTimeout(rlT); rl = null; const R = q("#nxRl"); R.classList.remove("on"); R.innerHTML = ""; B.style.overflow = ""; if (!pop && history.state?.rl) history.back(); }
addEventListener("popstate", () => { if (!rl) return; if (rl.ed) { rl.ed = null; history.pushState({rl: 1}, ""); return rlPaint(); } rlClose(true); });
function rlPaint(keep) {
  const R = q("#nxRl"), y = q(".rlMid", R)?.scrollTop || 0, w = rl.st?.status === "working", dirty = JSON.stringify(rl.items) !== rl.was, F = rl.found && !rl.url && rl.found.src === rl.src ? rl.found : null;
  const top = (t, k, b) => `<div class="pkTop"><button type="button" data-k="${k}">${b}</button><b>${t}</b><span></span></div>`;
  if (rl.ed) {
    const o = rl.ed, st = (k, t, v) => `<div class="rlSt"><span>${t}</span><button type="button" data-n="${k}" data-v="-0.2" aria-label="${t} ลด">−</button><b>${v}</b><button type="button" data-n="${k}" data-v="0.2" aria-label="${t} เพิ่ม">+</button></div>`;
    const seg = (k, t, L, now) => `<div class="rlLb">${t}</div><div class="rlSeg">${L.map(([v, n]) => `<button type="button" data-g="${k}" data-v="${v}" aria-pressed="${String(v) === String(now)}">${n}</button>`).join("")}</div>`;
    R.innerHTML = `${top("ตั้งค่าเสียงนี้", "bk", "กลับ")}<div class="rlMid"><div class="rlPv"><video src="${h(rlPrev(o))}" playsinline controls ${keep ? "autoplay" : ""}></video></div>
      ${st("s", "เริ่มที่", rlFmt(o.s))}${st("len", "ยาว", `${o.len.toFixed(1)} วิ`)}
      <div class="rlLb">วางตรงไหน</div><div class="rlAt">${[...rl.scenes.keys(), rl.scenes.length].map(i => `<button type="button" data-g="at" data-v="${i}" aria-pressed="${i === o.at}">${h(rlWhere(i))}</button>`).join("")}</div>
      ${seg("gain", "ความดัง", [[-5, "เบาลง"], [0, "เท่าเสียงพากย์"], [4, "ดังขึ้น"]], o.gain || 0)}
      ${seg("pic", "ภาพตอนมีเสียง", [["1", "จากคลิปนี้"], ["0", "ภาพเดิมค้างไว้"]], o.pic === false ? "0" : "1")}
      ${o.pic === false ? "" : seg("cx", "เลื่อนกรอบภาพ", [["", "ให้เอง"], [.15, "ซ้าย"], [.5, "กลาง"], [.85, "ขวา"]].concat(o.cx != null && ![.15, .5, .85].includes(o.cx) ? [[o.cx, "ที่ตั้งไว้"]] : []), o.cx ?? "")}
      </div><div class="rlBot"><button type="button" class="nxAlt" data-k="ok">${rl.k < 0 ? "ใส่จุดนี้" : "ใช้ค่านี้"}</button></div>`;
    q(".rlMid", R).scrollTop = keep ? y : 0; if (!keep) { const a = q('.rlAt [aria-pressed="true"]', R); if (a) a.parentElement.scrollTop = Math.max(0, a.offsetTop - a.parentElement.offsetTop - 50); } return;
  }
  R.innerHTML = `${top("เสียงจริงในคลิป", "x", "ปิด")}<div class="rlMid">
    ${rl.st?.status === "error" ? `<div class="nxNote">${h(rl.st.message)}</div>` : ""}
    ${rl.items.length ? `<div class="rlLb">เสียงที่ใส่ในคลิปนี้</div>${rl.items.map((o, i) => `<div class="rlIt"><button type="button" data-e="${i}"><b>${h(rlWhere(o.at))}</b><small>ยาว ${o.len.toFixed(1)} วิ แตะเพื่อฟัง/แก้</small></button><button type="button" data-d="${i}" aria-label="ลบเสียงจุดที่ ${i + 1}">ลบ</button></div>`).join("")}` : ""}
    ${rl.items.length || JSON.parse(rl.was).length ? "" : `<button type="button" class="nxMain" data-k="auto"${w ? " disabled" : ""}>${w && rl.go ? h(rl.st.message || "กำลังทำ") : "หาเสียงจริงให้เอง"}</button><div class="nxHint" role="status" style="margin-top:8px">${rl.st?.op === "auto" && rl.st.status === "done" ? h(rl.st.message) : "AI อ่านบท หาคลิปที่มีเสียงนั้นจริง แล้วแทรกให้ ราว 1 ถึง 3 นาที"}</div>`}
    <div class="rlLb">${rl.items.length ? "เพิ่มเสียงอีกจุด" : "หรือเลือกคลิปเอง"}</div>
    ${rl.srcs.map(x => `<button type="button" class="rlSrc" data-src="${x.src}" aria-pressed="${!rl.url && x.src === rl.src}">${h(x.title)}</button>`).join("")}
    <input type="text" id="rlUrl" inputmode="url" autocomplete="off" placeholder="${rl.srcs.length ? "หรือวางลิงก์อื่น" : "วางลิงก์คลิป"}" value="${h(rl.url)}">
    <input type="text" id="rlWant" maxlength="80" placeholder="อยากได้เสียงอะไร เช่น เสียงคำราม" value="${h(rl.want)}">
    <button type="button" class="nxLine" data-k="find"${w ? " disabled" : ""}>หาเสียงในคลิปนี้</button>
    ${w && !(rl.go && !rl.items.length) ? `<div class="nxHint" role="status">${h(rl.st.message || "กำลังทำ")}</div>` : F ? F.items.length ? `<div class="rlLb">ช่วงที่น่าจะใช่ แตะเพื่อฟัง</div><div class="rlFx">${F.items.map((x, i) => `<button type="button" data-f="${i}"><b>${rlFmt(x.s)}</b><small>${x.len.toFixed(1)} วิ</small></button>`).join("")}</div>` : `<div class="nxHint">ไม่เจอช่วงเสียงที่ใช้ได้ในคลิปนี้</div>` : ""}
    ${!w && rl.more?.length ? `<button type="button" class="nxLine" data-k="next" style="margin-top:8px">หาในลิงก์ถัดไป (เหลือ ${rl.more.length})</button>` : ""}
    </div>${dirty || w && rl.go && rl.items.length ? `<div class="rlBot"><button type="button" class="nxMain" data-k="go"${w ? " disabled" : ""}>${w ? h(rl.st.message || "กำลังทำ") : "ใส่ลงคลิป"}</button><div class="nxHint">ราว 1 นาที เสียงพากย์เดิม ไม่เสียเครดิต</div></div>` : ""}`;
  q(".rlMid", R).scrollTop = y;
}
function rlWatch() {
  clearTimeout(rlT); const id = rl.id;
  rlT = setTimeout(async () => {
    if (rl?.id !== id) return; const r = await api(`/api/jobs/${id}/real`).catch(() => null); if (rl?.id !== id) return;
    if (!r) return rlWatch();
    const go = rl.go; rl.st = r.st; rl.srcs = r.srcs;
    if (r.st?.status === "working") { if (!rl.ed && !["rlUrl", "rlWant"].includes(document.activeElement?.id)) rlPaint(); return rlWatch(); }
    rl.go = false;
    if (go && r.st?.status === "done" && r.st.op !== "auto") { rlClose(); return openJob(id); }
    if (!go && r.st?.status === "done" && r.st.op === "find" && r.found) { rl.found = r.found; rl.src = r.found.src; rl.url = ""; }
    if (!rl.ed) rlPaint();
  }, 1500);
}
async function rlTap(e) {
  const b = e.target.closest("button"); if (!b || !rl) return; const D = b.dataset, o = rl.ed;
  if (D.k === "x") { if (JSON.stringify(rl.items) !== rl.was && !rl.go && !confirm("ยังไม่ได้ใส่ลงคลิป ปิดเลยไหม")) return; return rlClose(); }
  if (D.k === "bk") { rl.ed = null; return rlPaint(); }
  if (D.k === "ok") { if (rl.k < 0) rl.items.push(o); else rl.items[rl.k] = o; rl.items.sort((a, c) => a.at - c.at); rl.ed = null; return rlPaint(); }
  if (D.src) { rl.src = D.src; rl.url = ""; return rlPaint(); }
  if (D.d) { rl.items.splice(+D.d, 1); return rlPaint(); }
  if (D.e) { rl.k = +D.e; rl.ed = {...rl.items[rl.k]}; return rlPaint(); }
  if (D.f) { if (rl.items.length >= 6) return alert("ใส่ได้ไม่เกิน 6 จุดต่อคลิป"); const x = rl.found.items[+D.f]; rl.k = -1; rl.ed = {at: rl.items.some(i => !i.at) ? 1 : 0, src: rl.found.src, url: rl.found.url, title: rl.found.title, s: x.s, len: x.len, gain: 0, pic: true}; return rlPaint(); }
  if (D.n) { const v = +D.v; o[D.n] = +(D.n === "s" ? Math.max(0, o.s + v) : Math.min(8, Math.max(.8, o.len + v))).toFixed(2); return rlPaint(true); }
  if (D.g) { if (D.g === "cx") { if (D.v === "") delete o.cx; else o.cx = +D.v; } else if (D.g === "pic") o.pic = D.v === "1"; else o[D.g] = +D.v; return rlPaint(true); }
  const post = async (body, go) => { try { await jpost(`/api/jobs/${rl.id}/real`, body); rl.st = {status: "working", message: go && rl.items.length ? "เริ่มแทรกเสียง" : "กำลังหาเสียง"}; rl.go = go; rlPaint(); rlWatch(); } catch (er) { alert(er.message); } };
  if (D.k === "next") { rl.url = rl.more.shift(); return post({op: "find", url: rl.url, want: rl.want}, false); }
  if (D.k === "find" && rl.url.trim()) { const L = linkList(rl.url); if (!L.length) return alert("ยังไม่เจอลิงก์ในช่องนี้ ลองวางใหม่อีกครั้ง"); rl.url = L[0]; rl.more = L.slice(1); }  // วางมาหลายลิงก์ → หาทีละลิงก์ ลิงก์ถัดไปรอในช่องให้เลย
  if (D.k === "find") return post(rl.url.trim() ? {op: "find", url: rl.url.trim(), want: rl.want} : {op: "find", src: rl.src, want: rl.want}, false);
  if (D.k === "go") return post({op: "apply", items: rl.items}, true);
  if (D.k === "auto") return post({op: "auto"}, true);
}

// ───────── เลือกภาพที่ไม่แน่ใจ ─────────
let sc = [], base = [], fixL = [], fixI = 0, pickN = "";
const srcOf = n => `/api/jobs/${job.id}/scenes/${isV(n) ? n.replace(/\.\w+$/, ".png") : n}`;
const wide = () => (job.render_opts?.layout || job.opts?.render?.layout) === "original";
const isTalk = () => job.opts?.mode === "talk" && !job.multi && job.opts?.talk_style !== "song";  // สรุปจากลิงก์: แก้เป็นช่วง ไม่ใช่ฉากภาพ
const sig = s => JSON.stringify([s.img, s.narration, !!s.keep_audio, !!s.show, !!s.cut, isMap(s), s.fx || "", !!s.fx_user]);
const isMap = s => s.gfx?.kind === "map", mapTx = s => (s.gfx?.places || []).map(p => p.name).join(" → ");
const load = () => { sc = ((isTalk() ? job.plan?.clips : job.plan?.scenes) || []).map(s => ({...s})); base = sc.map(sig); edOpt = {}; };
const cands = s => { const m = s.opt_match || {}; const o = [...new Set([s.img, ...(s.options || [])])].filter(Boolean); return [o[0], ...o.slice(1).sort((a, b) => (m[b] || 0) - (m[a] || 0))]; };
const picBtn = (n, onP, cap = "") => `<button type="button" class="nxPic${wide() ? " w169" : ""}" data-n="${h(n)}" aria-pressed="${onP}"><img alt="" src="${srcOf(n)}">${cap ? `<span class="c">${cap}</span>` : ""}</button>`;
function fixOpen() { load(); fixL = (job.weak || []).filter(x => sc[x.i]); fixI = 0; if (!fixL.length) return; view = "nxFix"; hideAll(); q("#nxFix").classList.remove("hidden"); paintNav(); q("#outVid").pause(); fixPaint(); }
function fixPaint() {
  const x = fixL[fixI], s = sc[x.i]; pickN = s.img;
  q("#nxFixOk").textContent = `มั่นใจแล้ว ${sc.length - fixL.length} ฉาก`; q("#nxFixN").textContent = `ให้บอสดู ${fixI + 1} จาก ${fixL.length}`;
  q("#nxFixT").textContent = `“${(s.narration || "").trim()}”`; q("#nxFixWhy").textContent = `${x.why} แตะภาพที่ใช่`; q("#nxFixMsg").textContent = "";
  fixPics(); q("#nxFixGo").textContent = fixI < fixL.length - 1 ? "ใช้ภาพนี้" : "ใช้ภาพนี้ แล้วทำคลิป"; scrollTo(0, 0);
}
function fixPics() { const s = sc[fixL[fixI].i]; q("#nxFixP").innerHTML = cands(s).slice(0, 6).map(n => picBtn(n, n === pickN, n === s.img ? "ใช้อยู่ตอนนี้" : isV(n) ? "คลิป" : "")).join(""); }
async function fixNext() {
  const s = sc[fixL[fixI].i];
  if (s.img !== pickN) { s.img = pickN; s.img_locked = true; if (isV(pickN)) s.own_video = true; else delete s.own_video; }
  s.checked = true;
  if (++fixI < fixL.length) return fixPaint();
  const ch = changed().length;
  try { if (ch) await render(); else { await jpost(`/api/jobs/${job.id}/checked`, {ids: fixL.map(x => x.i)}); openJob(job.id); } } catch (e) { fixI--; q("#nxFixMsg").textContent = e.message; }
}
const changed = () => sc.map((s, i) => i).filter(i => sig(sc[i]) !== base[i]);
async function render(o = {}) { const L = isTalk() ? sc.filter(s => !s.cut) : sc; await jpost(`/api/jobs/${job.id}/render`, {scenes: L, clips: L, title: job.plan?.title || "", summary: job.plan?.summary || "", quick: true, ...o}); openJob(job.id); }
async function findMore(i, box, msg, after, video) {
  const s = sc[i]; box.classList.add("nxBusy"); msg.textContent = video ? "กำลังหาคลิปฟรี" : "กำลังหาภาพ ราว 10–40 วินาที";
  try { const r = await jpost(`/api/jobs/${job.id}/scenes/${i}/${video ? "videos" : "photos"}`, {query: s.search || "", prompt: s.image || "", narration: s.narration || ""});
    s.options = [...new Set([...r.imgs, ...(s.options || []), s.img])].filter(Boolean); s.opt_match = {}; msg.textContent = `เจอเพิ่ม ${r.imgs.length} ภาพ`; after(r.imgs[0], r.imgs); } catch (e) { msg.textContent = e.message; }
  box.classList.remove("nxBusy");
}
function mine(i, box, msg, after) {
  const f = document.createElement("input"); f.type = "file"; f.accept = "image/*,video/*";
  f.onchange = async () => { const x = f.files[0]; if (!x) return; box.classList.add("nxBusy"); msg.textContent = "กำลังส่งรูป";
    try { const fd = new FormData(); fd.append("file", await shrinkImage(x)); const r = await api(`/api/jobs/${job.id}/scenes/${i}/upload`, {method: "POST", body: fd});
      const s = sc[i]; s.options = [...new Set([r.img, ...(s.options || []), s.img])].filter(Boolean); msg.textContent = "ใส่แล้ว"; after(r.img, [r.img]); } catch (e) { msg.textContent = e.message; }
    box.classList.remove("nxBusy"); };
  f.click();
}

// ───────── แก้คลิป (คลิปสั้น/บท) ─────────
let tab = "pic", edOpt = {};
function editOpen() {
  if (job.opts?.mode !== "story" && !isTalk()) { q("#outVid").pause(); return enterReview(); }
  load(); tab = isTalk() ? "text" : "pic"; view = "nxEdit"; hideAll(); q("#nxEdit").classList.remove("hidden"); q("#outVid").pause(); paintNav(); editPaint(); scrollTo(0, 0);
}
function savePaint() {
  const n = changed().length, o = Object.keys(edOpt).length, b = q("#nxSave"); b.disabled = !n && !o;
  b.textContent = !n && !o ? "ยังไม่ได้แก้อะไร" : "voice" in edOpt || "rate" in edOpt ? "บันทึก พากย์ใหม่ทั้งคลิป" : ("scene_fx" in edOpt || "gfx_sfx" in edOpt) && !n ? "บันทึก ทำวิดีโอใหม่ เสียงพากย์เดิม" : n ? isTalk() ? `บันทึก แก้ ${n} ช่วง` : `บันทึก ทำใหม่เฉพาะ ${n} ฉากที่แก้` : "บันทึก เปลี่ยนเพลง";
  if (isTalk()) b.disabled = b.disabled || sc.every(s => s.cut);
}
function editPaint() {
  const b = q("#nxEditB"), r = job.render_opts || job.opts?.render || {}; qa("#nxEdit .nxTab").forEach(t => t.setAttribute("aria-selected", t.dataset.tab === tab));
  const wk = new Set((job.weak || []).map(x => x.i)), ch = new Set(changed()), talk = isTalk();
  q('#nxEdit .nxTab[data-tab="pic"]').hidden = talk;
  if (tab === "pic") b.innerHTML = `<div class="nxHint" style="margin:0 4px 10px">แตะภาพที่อยากเปลี่ยน</div><div class="nxGrid${wide() ? " w169" : ""}">${sc.map((s, i) => `<button type="button" class="nxShot" data-i="${i}"><span class="im">${s.img ? `<img loading="lazy" alt="" src="${srcOf(s.img)}">` : ""}${ch.has(i) ? '<span class="tag2 ch">แก้แล้ว</span>' : wk.has(i) && !s.checked ? '<span class="tag2">ไม่แน่ใจ</span>' : isMap(s) ? '<span class="tag2 map">แผนที่</span>' : ""}</span><span class="cap">${h(s.narration || "")}</span></button>`).join("")}</div>`;
  if (tab === "text" && talk) {
    b.innerHTML = `<div class="nxHint" style="margin:0 4px 10px">แก้ช่วงไหน พากย์ใหม่เฉพาะช่วงนั้น</div>` + sc.map((s, i) => `<div class="nxLineTxt${ch.has(i) ? " ch" : ""}${s.cut ? " cut" : ""}"><label for="nxT${i}">ช่วง ${i + 1}</label>
      ${s.cut ? `<div class="nxHint">ตัดช่วงนี้ออกแล้ว</div>` : s.keep_audio || !(s.narration || "").trim() && !s.edit ? `<div class="nxHint">ใช้เสียงจริงจากคลิปต้นฉบับ</div>` : `<textarea id="nxT${i}" data-i="${i}" maxlength="600" rows="2">${h(s.narration || "")}</textarea>`}
      <div class="nxMini">${s.cut ? `<button type="button" data-m="uncut" data-i="${i}">เอากลับ</button>` : `${s.keep_audio || !(s.narration || "").trim() && !s.edit ? `<button type="button" data-m="talk" data-i="${i}">พากย์ทับ</button>` : `<button type="button" data-m="keep" data-i="${i}">ใช้เสียงจริง</button>`}${s.show && !s.keep_audio ? `<button type="button" data-m="orig" data-i="${i}">ใช้ภาพช่วงเดิม</button>` : ""}<button type="button" data-m="cut" data-i="${i}">ตัดออก</button>`}</div></div>`).join("")
      + `<button type="button" class="nxLink" id="nxFine" style="margin:4px 0">ปรับเวลาแต่ละช่วงเอง</button>`;
    qa("textarea", b).forEach(grow); q("#nxFine").onclick = () => enterReview();
  } else if (tab === "text") { b.innerHTML = `<div class="nxHint" style="margin:0 4px 10px">แก้ประโยคไหน พากย์ใหม่เฉพาะประโยคนั้น</div>` + sc.map((s, i) => `<div class="nxLineTxt${ch.has(i) ? " ch" : ""}"><label for="nxT${i}">ฉาก ${i + 1}</label><textarea id="nxT${i}" data-i="${i}" maxlength="300" rows="2">${h(s.narration || "")}</textarea></div>`).join(""); qa("textarea", b).forEach(grow); }
  if (tab === "voice") {
    const cost = Math.ceil(sc.reduce((a, s) => a + (s.narration || "").length, 0) / 100);
    b.innerHTML = `<div class="nxRows"><label class="nxRow"><span>เสียงพากย์</span><select id="nxEV">${copySel("voice").map(([v, t]) => `<option value="${h(v)}"${v === (edOpt.voice ?? r.voice) ? " selected" : ""}>${h(t)}</option>`).join("")}</select></label>
      <label class="nxRow"><span>ความเร็วพูด</span><select id="nxER">${[[-10, "ช้าลง"], [0, "ปกติ"], [5, "พอดี"], [10, "เร็วขึ้นนิด"], [20, "เร็ว"]].map(([v, t]) => `<option value="${v}"${v === (edOpt.rate ?? r.rate) ? " selected" : ""}>${t}</option>`).join("")}</select></label>
      ${talk ? `<label class="nxRow"><span>เสียงฉากจริงใต้เสียงพากย์</span><select id="nxEF">${[["1", "มี เบาๆ"], ["", "ไม่มี"]].map(([v, t]) => `<option value="${v}"${!!v === !!(edOpt.scene_fx ?? r.scene_fx ?? true) ? " selected" : ""}>${t}</option>`).join("")}</select></label>` : ""}
      <button type="button" class="nxRow" id="nxEP"><span>คำที่อ่านเพี้ยน</span><small>สอนคำอ่าน</small></button></div><div class="nxHint" style="margin:0 4px">เปลี่ยนเสียงหรือความเร็ว = พากย์ใหม่ทั้งคลิป ถ้าเป็น Paxa ใช้ราว ${cost} เครดิต</div>${talk ? "" : fxHtml(r)}`;
    if (!talk) fxWire(r);
    q("#nxEV").onchange = e => { e.target.value === r.voice ? delete edOpt.voice : edOpt.voice = e.target.value; savePaint(); };
    q("#nxER").onchange = e => { +e.target.value === r.rate ? delete edOpt.rate : edOpt.rate = +e.target.value; savePaint(); }; q("#nxEP").onclick = pronSheet;
    if (talk) q("#nxEF").onchange = e => { const v = !!e.target.value; v === (r.scene_fx ?? true) ? delete edOpt.scene_fx : edOpt.scene_fx = v; savePaint(); };
  }
  if (tab === "music") {
    const cur = edOpt.music ?? r.music ?? "", vol = Math.round((edOpt.music_volume ?? r.music_volume ?? .25) * 100);
    b.innerHTML = `<div class="nxRows"><label class="nxRow"><span>เพลง</span><select id="nxEM"><option value="">ไม่ใส่เพลง</option>${musOpts(cur)}</select></label>
      <label class="nxRow"><span>ความดัง</span><select id="nxEL">${[[10, "เบามาก"], [15, "เบา"], [20, "พอดี"], [25, "ปกติ"], [35, "ดัง"]].map(([v, t]) => `<option value="${v}"${v === vol ? " selected" : ""}>${t}</option>`).join("")}</select></label></div>
      ${musBtns("music", !!cur)}`;
    q("#nxEM").onchange = e => { edOpt.music = e.target.value; hearStop(); q("#nxMusH").disabled = !e.target.value; savePaint(); }; q("#nxEL").onchange = e => { edOpt.music_volume = e.target.value / 100; edOpt.music ??= cur; savePaint(); };
    musWire(() => q("#nxEM").value);
  }
  savePaint();
}
// ───────── เสียงเอฟเฟกต์ในคลิป (ปิดทั้งคลิป หรือเฉพาะฉาก) ─────────
const FXN = {cartoon: "เสียงการ์ตูน", boom: "ตึ้ง", riser: "เสียงไต่ขึ้น", beep: "บี๊บ", heart: "หัวใจเต้น", shutter: "ชัตเตอร์กล้อง", glitch: "สัญญาณรบกวน", ding: "ติ๊ง", whoosh: "ฟิ้ว", pop: "ป๊อป", impacts: "เสียงกระแทก", cinematic: "เสียงกระแทกหนัง", sting: "เสียงช็อก", money: "เสียงเงิน", transition: "เสียงเปลี่ยนฉาก", typing: "พิมพ์", keyboard: "คีย์บอร์ด"};
const fxName = f => { const c = f.startsWith("lib:") ? f.split("/")[1] : f; return f ? FXN[c] || "เสียง " + c : "เบาๆ อัตโนมัติ"; };
const fxAll = r => (edOpt.gfx_sfx ?? r.gfx_sfx ?? true) !== false;
const fxHtml = r => `<h2>เสียงเอฟเฟกต์</h2><div class="nxRows"><label class="nxRow"><span>ใส่เอฟเฟกต์ในคลิปนี้</span><input type="checkbox" id="nxFxA"${fxAll(r) ? " checked" : ""}></label></div>
  ${fxAll(r) ? `<div class="nxHint" style="margin:0 4px 8px">เอาติ๊กออกเพื่อปิดเสียงของฉากนั้น</div><div class="nxRows" id="nxFxL">${sc.map((s, i) => `<label class="nxRow"><span class="nxFxT">ฉาก ${i + 1}<small>${h((s.narration || "").slice(0, 60))}</small></span><small>${s.fx_user && !s.fx ? "ปิดแล้ว" : h(fxName(s.fx || ""))}</small><input type="checkbox" data-fx="${i}"${s.fx_user && !s.fx ? "" : " checked"}></label>`).join("")}</div>` : ""}`;
function fxWire(r) {
  q("#nxFxA").onchange = e => { const v = e.target.checked, was = r.gfx_sfx !== false; if (v === was) { delete edOpt.gfx_sfx; delete edOpt.ambience; } else { edOpt.gfx_sfx = v; edOpt.ambience = v; } const y = scrollY; editPaint(); scrollTo(0, y); };
  const l = q("#nxFxL"); if (l) l.onchange = e => { const i = +e.target.dataset.fx, s = sc[i], o = job.plan.scenes[i], off = o.fx_user && !o.fx; if (e.target.checked) { s.fx = off ? "" : o.fx; s.fx_user = off ? false : o.fx_user; } else { s.fx = ""; s.fx_user = true; }
    e.target.previousElementSibling.textContent = e.target.checked ? fxName(s.fx || "") : "ปิดแล้ว"; savePaint(); };
}
const grow = t => { t.style.height = "auto"; t.style.height = t.scrollHeight + 2 + "px"; };
const mapSheet = (n, tx, pl, w) => sheet(`<h2>${w} ${n}</h2><div class="nxHint" style="margin-bottom:10px">${h(tx || "")}</div><div class="nxGood">${w}นี้เป็นแผนที่เคลื่อนไหว ${h(pl)}</div><button type="button" class="nxMain" data-x="pic" style="margin-top:12px">ใช้รูปแทนแผนที่</button>`);
function shotSheet(i) {
  const s = sc[i]; let cur = s.img;
  if (isMap(s)) { const mt = mapSheet(i + 1, s.narration, mapTx(s), "ฉาก"); mt.onclick = e => { if (!e.target.closest("[data-x]")) return; mt.onclick = null; delete s.gfx; s.checked = true; editPaint(); shotSheet(i); }; return; }
  const st = sheet(`<h2>ฉาก ${i + 1}</h2><div class="nxHint" style="margin-bottom:10px">${h(s.narration || "")}</div><img class="nxBig" id="nxBig" alt=""><div class="nxThumbs" id="nxTh"></div>
    <div class="nx2"><button type="button" class="nxLine" data-x="find">หาภาพเพิ่ม</button><button type="button" class="nxLine" data-x="mine">ใช้รูปของฉัน</button></div>${cfg?.videos ? `<button type="button" class="nxLine" data-x="vid" style="margin-top:8px">หาคลิปวิดีโอฟรี</button>` : ""}
    <div class="nxHint" id="nxShM" style="min-height:21px;margin:8px 2px" aria-live="polite"></div><button type="button" class="nxMain" data-x="ok">ใช้ภาพนี้</button>`);
  const paint = () => { q("#nxBig").src = cur ? srcOf(cur) : ""; q("#nxTh").innerHTML = cands(s).slice(0, 12).map(n => picBtn(n, n === cur, isV(n) ? "คลิป" : "")).join(""); };
  paint(); const m = q("#nxShM"), then = n => { cur = n; paint(); };
  st.onchange = null;
  st.onclick = e => { const p = e.target.closest("[data-n]"), x = e.target.closest("[data-x]")?.dataset.x; if (p) { cur = p.dataset.n; return paint(); }
    if (x === "find") findMore(i, st, m, then); if (x === "vid") findMore(i, st, m, then, true); if (x === "mine") mine(i, st, m, then);
    if (x === "ok") { if (s.img !== cur) { s.img = cur; s.img_locked = true; if (isV(cur)) s.own_video = true; else delete s.own_video; } s.checked = true; st.onclick = null; sheetClose(); editPaint(); } };
}
async function saveEdit() {
  const b = q("#nxSave"); b.disabled = true; b.textContent = "กำลังส่งงาน";
  try {
    if (!changed().length && Object.keys(edOpt).every(k => k.startsWith("music"))) {  // เปลี่ยนแค่เพลง → ไม่ต้องทำวิดีโอใหม่
      b.textContent = "กำลังใส่เพลง"; const r = job.render_opts || {}; const x = await jpost(`/api/jobs/${job.id}/music`, {target: "output", music: edOpt.music ?? r.music ?? "", music_volume: edOpt.music_volume ?? r.music_volume ?? .25}); job = x.job; return openJob(job.id);
    }
    await render({...edOpt, quick: !("voice" in edOpt || "rate" in edOpt)});
  } catch (e) { alert(e.message); savePaint(); }
}

// ───────── คลิปยาว ─────────
let longT = null;
function onLong() {
  if (!on) return; clearTimeout(longT);
  const c = job.cut || {}, foot = job.foot?.status === "working";
  if (c.status === "working" || (job.opts?.auto_cut && (foot || (!c.status && Date.now() / 1000 - (job.created || 0) < 4 * 3600)))) {
    show("s-progress"); setSteps("render", "media"); onProgress(c.status === "working" ? c : {progress: job.foot?.progress || 0, message: job.foot?.message || "เตรียมตัดต่อ"});
    longT = setTimeout(async () => { const id = job?.id; if (!id || view !== "s-progress") return; const j = await api(`/api/jobs/${id}`).catch(() => null); if (j && job?.id === id && view === "s-progress") { job = j; j.status === "done" ? enterShots() : openJob(id); } else if (job?.id === id) onLong(); }, 2500);
    return true;
  }
  const done = c.status === "done";
  q("#shDoneTitle").textContent = noTail(job.opts?.title || "คลิปยาว"); q("#nxLongT").textContent = job.output_duration ? `${mm(job.output_duration)} นาที` : "";
  q("#nxLongW").innerHTML = c.status === "error" ? `<div class="nxNote">ตัดต่อไม่สำเร็จ: ${h(c.message)}</div>` : "";
  pkCount(done || !c.status);
  q("#nxLDl").hidden = !done; q("#nxLDl").href = `/api/jobs/${job.id}/files/final.mp4?download=1`; q("#nxLEd").disabled = !done; q("#nxLCh").disabled = !done;
  shotsPaint();
  q("#nxLDl").style.display = done ? "" : "none"; q("#nxLCut").style.display = done ? "none" : ""; q("#nxLMsg").textContent = done ? "" : "แบ่งช็อตและจับคู่ภาพเสร็จแล้ว ดูภาพทุกช็อตด้านล่างก่อนได้ หรือกดตัดต่อเลย";
}
// ───────── ตรวจภาพแบบแตะ: ทีละช็อต แตะภาพที่ตรง = เปลี่ยนเลยแล้วไปช็อตถัดไป ─────────
let pk = null;
async function pkCount(show) {
  const id = job.id, W = q("#nxLongW"); if (!show) return;
  let r; try { r = await api(`/api/jobs/${id}/pics`); } catch (e) { return; }
  if (job?.id !== id || !r.total) return;
  W.querySelector(".pkIn")?.remove();
  const n = r.items.length, made = pkMade(id);
  W.append(el(`<div class="pkIn">${n ? `<div class="nxNote">มี ${n} ช็อตที่โปรแกรมไม่มั่นใจว่าภาพตรง จาก ${r.total} ช็อต<button type="button" id="nxLFix">แตะเลือกภาพทีละช็อต</button></div>` : job.cut?.status === "done" ? `<div class="nxGood">ไม่มีช็อตที่ต้องตรวจแล้ว</div>` : ""}${made ? `<button type="button" class="nxAlt" id="nxPkGo" style="margin:0 0 12px">ทำคลิปใหม่ ${made} ช็อตที่เปลี่ยน</button>` : ""}</div>`));
  q("#nxLFix") && (q("#nxLFix").onclick = () => pkOpen(r.items)); q("#nxPkGo") && (q("#nxPkGo").onclick = pkCut);
}
const pkKey = id => "pk_" + id;
const pkMade = (id, v) => { try { if (v != null) v ? localStorage.setItem(pkKey(id), v) : localStorage.removeItem(pkKey(id)); return +localStorage.getItem(pkKey(id)) || 0; } catch (e) { return 0; } };
const ownU = n => `/api/jobs/${job.id}/own/${encodeURIComponent(n)}`, stillU = n => ownU(n.replace(/\.(mp4|mov|m4v|webm|mkv)$/i, ".png"));
function pkOpen(items) {
  pk = {id: job.id, items, at: 0, page: 0, log: [], left: 0, bad: [], n0: items.length};
  if (!q("#nxPk")) B.append(el(`<div id="nxPk" role="dialog" aria-label="ตรวจภาพ"></div>`));
  q("#nxPk").classList.add("on"); B.style.overflow = "hidden"; q("#nxPk").onclick = pkTap; history.pushState({pk: 1}, ""); pkPaint();
}
function pkClose(pop) { if (!pk) return; pk = null; q("#nxPk").classList.remove("on"); q("#nxPk").innerHTML = ""; B.style.overflow = ""; if (!pop && history.state?.pk) history.back(); if (view === "s-shots") onLong(); }
addEventListener("popstate", () => pk && pkClose(true));
function pkPaint() {
  const P = q("#nxPk"), n = pk.items.length, x = pk.items[pk.at], ch = pk.log.filter(l => l.pick).length;
  const top = t => `<div class="pkTop"><button type="button" data-k="x">ปิด</button><b>${t}</b><button type="button" data-k="un"${pk.log.length ? "" : " disabled"}>ย้อน</button></div>`;
  if (!x) { const m = pkMade(pk.id);
    P.innerHTML = `${top("ครบแล้ว")}<div class="pkEnd"><h2>${ch ? `เปลี่ยนภาพ ${ch} ช็อต` : "ไม่ได้เปลี่ยนภาพ"}</h2><p>${pk.left ? `กำลังตัดฉากที่เลือก เหลือ ${pk.left}` : m ? "กดปุ่มนี้เพื่อใส่ภาพใหม่ลงคลิป ทำใหม่เฉพาะช็อตที่เปลี่ยน" : ""}</p>${pk.bad.length ? `<p class="er">ตัดไม่ได้ ${pk.bad.length} ช็อต <button type="button" data-k="re">เลือกใหม่</button></p>` : ""}${m || pk.left ? `<button type="button" class="nxMain" data-k="go"${pk.left ? " disabled" : ""}>ทำคลิปใหม่</button>` : ""}<button type="button" class="nxLine" data-k="x">${m ? "ไว้ทีหลัง" : "ปิด"}</button></div>`; return; }
  const A = x.alts.slice(pk.page * 6, pk.page * 6 + 6), more = x.alts.length > 6;
  P.innerHTML = `${top(`${pk.at + 1} / ${n}`)}<i class="pkBar"><u style="width:${pk.at / n * 100}%"></u></i><div class="pkMid">
    <div class="pkNow">${!x.cur ? "<span>ยังไม่มีภาพ</span>" : isV(x.cur) ? `<video src="${ownU(x.cur)}" poster="${stillU(x.cur)}" muted loop autoplay playsinline></video>` : `<img src="${ownU(x.cur)}" alt="ภาพที่ใช้อยู่">`}<em>ภาพตอนนี้</em></div>
    <p class="pkTx"><small>${mm(x.a)} · ${h(x.why)}</small>${h(x.text)}</p>
    ${A.length ? `<div class="pkHd"><b>แตะภาพที่ตรงกว่า</b>${more ? `<button type="button" data-k="mo">ดูชุดอื่น</button>` : ""}</div><div class="pkG">${A.map((a, j) => `<button type="button" data-a="${pk.page * 6 + j}" aria-label="ใช้ภาพที่ ${j + 1}"><img src="${a.f ? `/api/jobs/${job.id}/alts/${a.f}` : stillU(a.n)}" alt="">${a.u ? "<em>ใช้ที่อื่นแล้ว</em>" : ""}</button>`).join("")}</div>` : `<p class="nxHint">ไม่มีฉากสำรองของช็อตนี้ อัปรูปเองหรือใช้ภาพเดิมได้</p>`}</div>
    <div class="pkBot"><button type="button" class="nxLine" data-k="up">อัปรูปเอง</button><button type="button" class="nxAlt" data-k="keep"${x.cur ? "" : " disabled"}>ภาพเดิมใช้ได้</button></div>`;
  P.scrollTop = 0; const nx = pk.items[pk.at + 1]; nx?.alts.slice(0, 6).forEach(a => a.f && (new Image().src = `/api/jobs/${job.id}/alts/${a.f}`));
}
function pkSend(x, body, pick) {
  const id = pk.id, me = pk, s = job.shots[x.i] || {}, was = {own: s.own, auto: s.auto, hold: s.hold}, l = {x, was, pick}; me.log.push(l); me.left++;
  if (pick) pkMade(id, pkMade(id) + 1);
  l.p = jpost(`/api/jobs/${id}/pics`, {i: x.i, ...body}).then(r => { if (job?.id === id) job.shots = r.shots; }).catch(e => { l.pick = false; if (pick) pkMade(id, Math.max(0, pkMade(id) - 1)); if (!me.bad.includes(x)) me.bad.push(x); })
    .finally(() => { me.left--; if (pk === me && me.at >= me.items.length) pkPaint(); });
  pk.at++; pk.page = 0; pkPaint();
}
async function pkTap(e) {
  const a = e.target.closest("[data-a]"), k = e.target.closest("[data-k]")?.dataset.k; if (!pk) return; const x = pk.items[pk.at];
  if (a) { const c = x.alts[+a.dataset.a]; return pkSend(x, c.f ? {f: c.f} : {n: c.n}, true); }
  if (k === "x") pkClose(); else if (k === "keep") pkSend(x, {keep: true}, false);
  else if (k === "mo") { pk.page = (pk.page + 1) * 6 < x.alts.length ? pk.page + 1 : 0; const y = q(".pkMid").scrollTop; pkPaint(); q(".pkMid").scrollTop = y; }
  else if (k === "re") { pk.items = pk.bad; pk.bad = []; pk.at = 0; pk.page = 0; pkPaint(); }
  else if (k === "un") { const l = pk.log.pop(); if (!l) return; pk.at = Math.max(0, pk.items.indexOf(l.x)); pk.page = 0; pk.bad = pk.bad.filter(b => b !== l.x); const id = pk.id; pkPaint(); await l.p;
    if (l.pick) pkMade(id, Math.max(0, pkMade(id) - 1)); try { const r = await jpost(`/api/jobs/${id}/pics`, {i: l.x.i, back: l.was}); if (job?.id === id) job.shots = r.shots; } catch (er) {} }
  else if (k === "up") { const f = el(`<input type="file" accept="image/*,video/*">`); f.onchange = async () => { if (!f.files[0] || !pk) return; const fd = new FormData(), id = pk.id; fd.append("file", f.files[0]); const b = q('[data-k="up"]'); b.textContent = "กำลังส่ง"; b.disabled = true;
      try { const r = await api(`/api/jobs/${id}/shots/${x.i}/own`, {method: "POST", body: fd}); const was = job.shots[x.i]; pk.log.push({x, was: {own: was.own, auto: was.auto, hold: was.hold}, pick: true, p: null}); job.shots = r.shots; pkMade(id, pkMade(id) + 1); pk.at++; pk.page = 0; } catch (er) { alert(er.message); } pk && pkPaint(); }; f.click(); }
  else if (k === "go") { pkClose(); pkCut(); }
}
async function pkCut() {  // ตัดใหม่เฉพาะช็อตที่เปลี่ยน (ไม่หา/ตรวจภาพใหม่)
  const o = job.cut_opts || {}, id = job.id;
  if (job.cut?.status !== "done") { q("#cutBtn").click(); pkMade(id, 0); setTimeout(() => openJob(id), 900); return; }
  try { await jpost(`/api/jobs/${id}/autocut`, {fill: "reuse", subtitles: o.subtitles ?? true, sfx: o.sfx ?? true, endscreen: !!o.endscreen, gfx_style: o.gfx_style || "neon", music: job.cut?.music ?? o.music ?? "", music_volume: job.cut?.music_volume ?? o.music_volume ?? 0.2, fresh: false, from_editor: true}); pkMade(id, 0); }
  catch (e) { return alert(e.message); }
  setTimeout(() => openJob(id), 500);
}
function shotsPaint() {
  const S = job.shots || [], b = S.map((x, i) => i).filter(i => !S[i].head && (S[i].text || "").trim()), bad = new Set((job.imgchk?.items || []).map(x => x.i)); let last = "";
  const src = n => `/api/jobs/${job.id}/own/${encodeURIComponent(n.replace(/\.(mp4|mov|m4v|webm|mkv)$/i, ".png"))}`;
  q("#nxShots").innerHTML = `<div class="nxHint" style="margin-bottom:10px">แตะภาพที่อยากเปลี่ยน แล้วกดทำใหม่ด้านล่าง ทำเฉพาะที่แก้</div><div class="nxGrid w169">${b.map(i => { const n = S[i].own || S[i].auto || last; last = n;
    return `<button type="button" class="nxShot" data-s="${i}"><span class="im">${n ? `<img loading="lazy" alt="" src="${src(n)}">` : ""}${isMap(S[i]) ? '<span class="tag2 map">แผนที่</span>' : bad.has(i) ? '<span class="tag2">ไม่แน่ใจ</span>' : ""}</span><span class="cap">${h(S[i].text)}</span></button>`; }).join("")}</div><button type="button" class="nxMain" id="nxReCut" style="margin-top:14px">ทำคลิปใหม่ เฉพาะที่แก้</button>`;
  q("#nxReCut").onclick = () => { q("#cutBtn").click(); setTimeout(() => openJob(job.id), 900); };
}
async function longCopy() {
  const b = q("#nxLCh"); let t = job.opts?.title || "";
  try { const c = await fetch(q("#shDlCh").href).then(r => r.ok ? r.text() : ""); t += "\n\n" + c.trim(); } catch (e) {}
  if (job.pic_credit) t += "\n\n📷 " + job.pic_credit;
  if (job.music_credit) t += "\n\n" + job.music_credit;
  try { await navigator.clipboard.writeText(t.trim()); b.textContent = "ก๊อปแล้ว"; } catch (e) { b.textContent = "ก๊อปไม่ได้"; } setTimeout(() => b.textContent = "ก๊อปคำอธิบาย", 1800);
}

// ───────── ผูกปุ่ม ─────────
function wire() {
  q("#nxNav").onclick = e => { const b = e.target.closest("button"); if (b) go(b.dataset.v); };
  document.addEventListener("click", e => { if (e.target.closest("[data-back]")) back(); const j = e.target.closest(".nxJob"); if (j) { location.hash = j.dataset.id; openJob(j.dataset.id); } });
  q("#nxShade").onclick = e => { if (e.target.id === "nxShade") { NX.shut ? NX.shut() : sheetClose(); NX.shut = null; if (view === "nxHome") homePaint(); } };
  addEventListener("keydown", e => { if (e.key === "Escape" && q("#nxShade").classList.contains("on")) q("#nxShade").click(); });
  q("#nxText").oninput = e => { const t = e.target, v = t.value; if (/https?:/i.test(v) && /[^\s=]https?:\/\//i.test(v)) { const g = unglue(v); if (g !== v) { const p = t.selectionStart + g.length - v.length; t.value = g; t.setSelectionRange(p, p); } } force = ""; if (!chk.busy) { chk.note = ""; chk.was = null; } homePaint(); }; q("#nxText").onfocus = homePaint; q("#nxText").onblur = () => setTimeout(homePaint, 180);
  q("#nxChk").onclick = chkGo;
  document.addEventListener("click", e => { const b = on && e.target.closest?.(".thOpen"); if (b) { e.stopPropagation(); e.preventDefault(); coverSheet(job?.id || ""); } }, true);
  q("#nxSay").onclick = e => { const a = e.target.dataset.alt; if (a) { force = a; homePaint(); } };
  q("#nxAddPic").onclick = () => { q("#nxText").blur(); q("#nxPicIn").click(); }; q("#nxAddAud").onclick = () => { q("#nxText").blur(); q("#nxAudIn").click(); };
  q("#nxPicIn").onchange = e => { pics.push(...[...e.target.files].filter(f => !pics.some(p => p.name === f.name && p.size === f.size))); e.target.value = ""; q("#nxText").blur(); filesPaint(); homePaint(); };
  q("#nxAudIn").onchange = e => { aud = e.target.files[0] || aud; e.target.value = ""; filesPaint(); homePaint(); };
  q("#nxLen").onclick = e => { const b = e.target.closest("button"); if (b) { len = b.dataset.l; homePaint(); } };
  q("#nxChange").onclick = openSettings; q("#nxGo").onclick = start;
  q("#nxEditList").onclick = () => { const o = q("#nxWork").classList.toggle("edit"); q("#nxEditList").textContent = o ? "เสร็จแล้ว" : "ลบงาน"; };
  q("#nxList").addEventListener("click", async e => { const id = e.target.dataset.del; if (!id) return; e.stopPropagation(); if (!confirm("ลบงานนี้และไฟล์ทั้งหมดของงาน?")) return; try { await api(`/api/jobs/${id}`, {method: "DELETE"}); jobsNow(); } catch (x) { alert(x.message); } }, true);
  q("#nxToolGrid").innerHTML = TOOLS.map(([k, t, s, c]) => `<button type="button" class="nxTool" data-t="${k}">${tile(k, c)}<b>${t}</b><span>${s}</span></button>`).join("");
  q("#nxToolGrid").onclick = e => { const b = e.target.closest("[data-t]"); if (b) tool(b.dataset.t); };
  qa("[data-full]").forEach(b => b.onclick = () => { kindNow = ""; useMode(b.dataset.full); full(b.dataset.full); });
  q("#nxRep").onclick = async () => { const s = q("#nxRep small"); try { const l = await api("/api/jobs"); if (!l[0]) return; const r = await api(`/api/jobs/${l[0].id}/report`); await navigator.clipboard.writeText(r.text); s.textContent = "ก๊อปแล้ว วางในแชทได้เลย"; } catch (e) { s.textContent = "ก๊อปไม่ได้ เปิดงานแล้วกดในหน้าเสร็จ"; } };
  q("#nxTest").onclick = () => q("#selfTest").click();
  q("#nxDepth").onchange = e => { prefs.depth = e.target.checked; jpost("/api/prefs", {depth: e.target.checked}).catch(() => {}); };
  q("#nxBreath").onchange = e => { prefs.breath = e.target.checked; jpost("/api/prefs", {breath: e.target.checked}).catch(() => {}); };
  q("#nxNotify").onchange = e => { prefs.notify = e.target.checked; jpost("/api/prefs", {notify: e.target.checked}).catch(() => {}); };
  q("#nxOld").onclick = async () => { await jpost("/api/prefs", {ui: "old"}).catch(() => {}); location.hash = ""; location.reload(); };
  q("#nxCap").onclick = capCopy; q("#nxEditGo").onclick = editOpen; q("#nxShare").onclick = () => q("#shareBtn").click();
  q("#nxFixP").onclick = e => { const b = e.target.closest("[data-n]"); if (b) { pickN = b.dataset.n; fixPics(); } };
  const fx = q("#nxFix"); q("[data-find]", fx).onclick = () => findMore(fixL[fixI].i, q("#nxFixP"), q("#nxFixMsg"), n => { pickN = n; fixPics(); });
  q("[data-mine]", fx).onclick = () => mine(fixL[fixI].i, q("#nxFixP"), q("#nxFixMsg"), n => { pickN = n; fixPics(); });
  q("#nxFixGo").onclick = async e => { const b = e.target; b.disabled = true; await fixNext(); b.disabled = false; };
  q("#nxEdit .nxTabs").onclick = e => { const t = e.target.closest("[data-tab]"); if (t) { tab = t.dataset.tab; editPaint(); } };
  q("#nxEditB").addEventListener("click", e => { const b = e.target.closest(".nxShot"); if (b) return shotSheet(+b.dataset.i);
    const m = e.target.closest("[data-m]"); if (!m) return; const s = sc[+m.dataset.i], k = m.dataset.m;
    if (k === "cut") s.cut = true; if (k === "uncut") delete s.cut; if (k === "orig") delete s.show;
    if (k === "keep") { s.old = s.narration; s.keep_audio = true; s.narration = ""; } if (k === "talk") { delete s.keep_audio; s.narration = s.old || ""; s.edit = true; }
    editPaint(); if (k === "talk") q("#nxT" + m.dataset.i)?.focus(); });
  q("#nxEditB").addEventListener("input", e => { const i = e.target.dataset.i; if (i == null) return; sc[i].narration = e.target.value; grow(e.target); e.target.closest(".nxLineTxt").classList.toggle("ch", changed().includes(+i)); savePaint(); });
  q("#nxSave").onclick = saveEdit; q("#nxLEd").onclick = () => edOpen(); q("#nxLCh").onclick = longCopy;
  q("#nxShots").onclick = e => { const b = e.target.closest("[data-s]"); if (!b) return; const i = +b.dataset.s, s = job.shots[i]; if (!isMap(s)) return openPick(i);
    const mt = mapSheet(i + 1, s.text, mapTx(s), "ช็อต"); mt.onclick = async e => { const x = e.target.closest("[data-x]"); if (!x) return; x.disabled = true;
      try { job.shots = (await jpost(`/api/jobs/${job.id}/shots/${i}/look`, {gfx: {}})).shots; mt.onclick = null; sheetClose(); shotsPaint(); } catch (er) { alert(er.message); x.disabled = false; } }; };
  q("#nxLCut").onclick = () => { q("#cutBtn").click(); setTimeout(() => openJob(job.id), 900); };
}
async function ready() {  // หน้าเดิมโหลดการตั้งค่าเสร็จแล้ว
  try { prefs = await api("/api/prefs"); } catch (e) {}
  on = prefs.ui !== "old"; B.classList.toggle("nx", on); NX.on = on;
  if (!on) { VIEWS.forEach(x => q("#" + x).classList.add("hidden")); if (!location.hash) q("#s-upload").classList.remove("hidden");
    q(".side header .hdBtns").prepend(el(`<button type="button" class="ghost" id="nxNew" style="padding:7px 10px;font-size:14px">หน้าจอแบบใหม่</button>`)); q("#nxNew").onclick = async () => { await jpost("/api/prefs", {ui: "new"}); location.reload(); }; return; }
  adopt(); kindNow = "";
  const hs = location.hash.slice(1); if (["", "work", "tools", "set"].includes(hs)) go({"": "nxHome", work: "nxWork", tools: "nxTools", set: "nxSet"}[hs]);
}

window.NX = {on: true, rlOpen, onShow, route, onProgress, onFail, onDone, onLong, startDone, ready, autoCut: null,
  shots() { if (on && view === "s-shots") shotsPaint(); },
  assetsReady() { if (on && view === "nxHome") { kindNow = ""; homePaint(); } if (on && view === "nxEdit" && tab === "music") editPaint(); }};
build(); wire(); hideAll(); q("#nxHome").classList.remove("hidden"); paintNav();
})();
