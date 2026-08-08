/* FaceAttend UI — camera (getUserMedia) with upload fallback, page routing,
   enrollment, live recognition and records. Talks to the local FastAPI backend. */

const $  = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

let stream = null, hasCamera = false, autoTimer = null, busy = false;
let uploadA = null, uploadB = null;      // fallback images (attendance / enroll)

/* ---------------- routing ---------------- */
$$(".nav-item").forEach(btn => {
  btn.onclick = () => {
    const page = btn.dataset.page;
    $$(".nav-item").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    $$(".page").forEach(p => p.classList.remove("active"));
    $("#page-" + page).classList.add("active");
    if (page === "records") loadRecords();
    if (page === "attend")  loadOverview();
    if (page === "settings") loadSettings();
    if (page !== "attend" && $("#autoScan").checked) {
      $("#autoScan").checked = false; clearInterval(autoTimer);
    }
  };
});

/* ---------------- camera ---------------- */
async function initCamera() {
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: { width: 1280, height: 720 } });
    $("#video").srcObject = stream;
    $("#video2").srcObject = stream;
    hasCamera = true;
  } catch (e) {
    hasCamera = false;
    ["#camOff", "#camOff2"].forEach(s => $(s).hidden = false);
    ["#uploadWrap", "#uploadWrap2"].forEach(s => $(s).hidden = false);
    $(".brackets").style.display = "none";
    $(".oval-guide").style.display = "none";
    $("#liveState").classList.add("off");
    $("#liveState").innerHTML = "<i></i>Camera off";
  }
}

function grab(videoSel) {
  const v = $(videoSel);
  const w = v.videoWidth || 640, h = v.videoHeight || 480;
  const c = $("#canvas");
  c.width = w; c.height = h;
  c.getContext("2d").drawImage(v, 0, 0, w, h);
  return c.toDataURL("image/jpeg", 0.92);
}

/* file fallbacks */
$("#fileInput").onchange = e => readFile(e, img => { uploadA = img; $("#fileName").textContent = e.target.files[0].name; });
$("#fileInput2").onchange = e => readFile(e, img => { uploadB = img; $("#fileName2").textContent = e.target.files[0].name; });
function readFile(e, cb) {
  const f = e.target.files[0]; if (!f) return;
  const r = new FileReader(); r.onload = () => cb(r.result); r.readAsDataURL(f);
}

const imgAttend = () => hasCamera ? grab("#video") : uploadA;
const imgEnroll = () => hasCamera ? grab("#video2") : uploadB;

/* ---------------- attendance ---------------- */
function setResult({ icon = "idle", name, sub, time = "", status = "", statusCls = "" }) {
  const ico = $("#rIco");
  ico.className = "r-ico " + icon;
  ico.innerHTML = icon === "bad"
    ? `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M15 9l-6 6M9 9l6 6"/></svg>`
    : icon === "warn"
    ? `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 8v5M12 16.5v.5"/><circle cx="12" cy="12" r="9"/></svg>`
    : `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>`;
  $("#rName").textContent = name;
  $("#rSub").textContent = sub;
  $("#rTime").textContent = time;
  const st = $("#rStatus"); st.textContent = status; st.className = statusCls;
}

async function scan() {
  if (busy) return;
  const img = imgAttend();
  if (!img) { setResult({ icon: "warn", name: "No image", sub: "Choose an image first (no camera detected)" }); return; }
  busy = true; $("#btnScan").disabled = true;
  try {
    const r = await fetch("/api/recognize", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ image: img })
    });
    const j = await r.json();
    if (j.status === "recognized") {
      const t = (j.at || "").split("T")[1] || "";
      const hhmm = t.slice(0, 5);
      const nice = hhmm ? to12h(hhmm) : "";
      const late = j.att_status === "late";
      setResult({
        icon: "ok", name: j.name,
        sub: `${j.roll}${j.department ? " • " + j.department : ""}`,
        time: nice,
        status: j.newly_marked ? (late ? "Marked Late" : "Marked Present") : "Already marked",
        statusCls: late ? "late" : ""
      });
      loadOverview();
    } else if (j.status === "spoof") {
      setResult({ icon: "bad", name: "Spoof detected", sub: "Photo or screen — not a live face", status: "Rejected", statusCls: "bad" });
    } else if (j.status === "unknown") {
      setResult({ icon: "warn", name: "Not recognised", sub: `Closest match ${(j.score * 100).toFixed(0)}% — enroll this student first` });
    } else {
      setResult({ icon: "warn", name: "No face detected", sub: "Move closer and ensure good lighting" });
    }
  } catch {
    setResult({ icon: "bad", name: "Server error", sub: "Could not reach the backend" });
  } finally { busy = false; $("#btnScan").disabled = false; }
}
function to12h(hhmm) {
  let [h, m] = hhmm.split(":").map(Number);
  const ap = h >= 12 ? "PM" : "AM"; h = h % 12 || 12;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")} ${ap}`;
}

$("#btnScan").onclick = scan;
$("#autoScan").onchange = e => {
  clearInterval(autoTimer);
  if (e.target.checked) autoTimer = setInterval(scan, 2500);
};

async function loadOverview() {
  try {
    const j = await (await fetch("/api/overview")).json();
    $("#stPresent").textContent = j.present;
    $("#stLate").textContent = j.late;
    $("#stAbsent").textContent = j.absent;
  } catch {}
}

/* ---------------- enrollment ---------------- */
$("#btnNew").onclick = () => {
  $("#enrollForm").reset();
  $("#enrollMsg").textContent = ""; $("#enrollMsg").className = "form-msg";
  $("#capStatus").textContent = "Ready to capture";
  $("#capBar").style.width = "0%";
  $("#enName").focus();
};

$("#enrollForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const name = $("#enName").value.trim(), roll = $("#enRoll").value.trim();
  const msg = $("#enrollMsg");
  msg.className = "form-msg";
  if (!name || !roll) { msg.className = "form-msg bad"; msg.textContent = "Name and roll number are required"; return; }

  const btn = $("#btnSave"); btn.disabled = true;
  const images = [];
  try {
    if (hasCamera) {
      const N = 3;
      for (let i = 1; i <= N; i++) {
        $("#capStatus").textContent = `Capturing... ${i} / ${N}`;
        $("#capBar").style.width = (i / N * 100) + "%";
        images.push(grab("#video2"));
        await sleep(450);
      }
    } else {
      const img = imgEnroll();
      if (!img) { msg.className = "form-msg bad"; msg.textContent = "Choose an image first (no camera detected)"; btn.disabled = false; return; }
      $("#capStatus").textContent = "Using uploaded image";
      $("#capBar").style.width = "100%";
      images.push(img);
    }

    const r = await fetch("/api/enroll", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, roll, department: $("#enDept").value, year: $("#enYear").value, images })
    });
    const j = await r.json();
    if (r.ok) {
      msg.className = "form-msg ok";
      msg.textContent = `✓ ${j.name} enrolled successfully (${j.shots_used} capture${j.shots_used > 1 ? "s" : ""})`;
      $("#enrollForm").reset();
      $("#capStatus").textContent = "Ready to capture";
      $("#capBar").style.width = "0%";
      loadOverview();
    } else {
      msg.className = "form-msg bad";
      msg.textContent = j.detail || "Could not enroll";
      $("#capBar").style.width = "0%";
      $("#capStatus").textContent = "Ready to capture";
    }
  } catch {
    msg.className = "form-msg bad"; msg.textContent = "Server error while enrolling";
  } finally { btn.disabled = false; }
});

/* ---------------- records ---------------- */
async function loadRecords() {
  try {
    const j = await (await fetch("/api/records/summary")).json();
    $("#rcSessions").textContent = j.sessions;
    $("#rcAvg").textContent = j.avg_attendance + "%";
    $("#rcPresent").textContent = j.present_total;
    $("#rcAbsent").textContent = j.absent_total;

    const filter = $("#deptFilter").value;
    const rows = j.recent.filter(r => !filter || r.department === filter);
    $("#recBody").innerHTML = rows.length ? rows.map(r => `
      <tr><td>${fmtDate(r.day)}</td><td>${r.session}</td><td>${r.department}</td>
      <td>${r.present}</td><td>${r.absent}</td>
      <td><button class="eye" title="View day" data-day="${r.day}">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="2.8"/></svg>
      </button></td></tr>`).join("")
      : `<tr><td colspan="6" class="empty">No attendance records yet</td></tr>`;
    $$("#recBody .eye").forEach(b => b.onclick = () => viewDay(b.dataset.day));
  } catch {}

  try {
    const s = await (await fetch("/api/students")).json();
    $("#stuCount").textContent = s.count + " enrolled";
    $("#stuBody").innerHTML = s.count ? s.students.map(x => `
      <tr><td>${x.name}</td><td>${x.roll}</td><td>${x.department || "—"}</td><td>${x.year || "—"}</td>
      <td><button class="del" data-roll="${x.roll}">Remove</button></td></tr>`).join("")
      : `<tr><td colspan="5" class="empty">No students enrolled yet</td></tr>`;
    $$("#stuBody .del").forEach(b => b.onclick = async () => {
      if (!confirm(`Remove ${b.dataset.roll}? This deletes their attendance too.`)) return;
      await fetch("/api/students/" + encodeURIComponent(b.dataset.roll), { method: "DELETE" });
      loadRecords(); loadOverview();
    });
    // department filter options
    const d = await (await fetch("/api/departments")).json();
    const cur = $("#deptFilter").value;
    $("#deptFilter").innerHTML = `<option value="">All Departments</option>` +
      d.departments.map(x => `<option${x === cur ? " selected" : ""}>${x}</option>`).join("");
  } catch {}
}
$("#deptFilter").onchange = loadRecords;

async function viewDay(day) {
  const j = await (await fetch("/api/attendance?day=" + day)).json();
  const lines = j.records.map(r =>
    `${r.name} (${r.roll})  ${r.ts.split("T")[1]}  ${r.status}`).join("\n");
  alert(`Attendance — ${fmtDate(day)}\n\n${lines || "No records"}`);
}

function fmtDate(d) {
  const [y, m, dd] = d.split("-").map(Number);
  const M = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
  return `${M[m - 1]} ${dd}, ${y}`;
}

/* ---------------- settings ---------------- */
async function loadSettings() {
  try {
    const j = await (await fetch("/api/health")).json();
    $("#sysInfo").innerHTML = `
      <b>Inference device</b><span>${j.provider.toUpperCase()}</span>
      <b>Anti-spoofing (liveness)</b><span>${j.liveness ? "Enabled" : "Disabled — add models to models/anti_spoof"}</span>
      <b>Students enrolled</b><span>${j.students}</span>
      <b>Match threshold</b><span>${j.threshold}</span>
      <b>Camera</b><span>${hasCamera ? "Connected" : "Not detected (upload mode)"}</span>`;
  } catch {}
}

/* ---------------- boot ---------------- */
(function boot() {
  const now = new Date();
  const M = ["January","February","March","April","May","June","July","August","September","October","November","December"];
  $("#todayDate").textContent = `${M[now.getMonth()]} ${now.getDate()}, ${now.getFullYear()}`;
  setResult({ icon: "idle", name: "Ready to scan", sub: "Position a face in the frame" });
  initCamera();
  loadOverview();
})();
