/* Medical delivery — daily plan (Gantt timeline).
 *
 * Pure vanilla. Fetches ../output/routes.json and renders five vehicle
 * rows aligned to a 07:00–18:00 time axis with priority + refrigeration
 * visual encoding, a 09:00 critical-deadline marker, and per-vehicle
 * load/capacity surfaced inline.
 */

const DAY_START_MIN = 7 * 60;
const DAY_END_MIN   = 18 * 60;
const DAY_SPAN_MIN  = DAY_END_MIN - DAY_START_MIN;
const DEADLINE_MIN  = 9 * 60;

const CAPACITY_FALLBACK = {
  V01: 300, V02: 300, V03: 300, V04: 800, V05: 800, V06: 400,
};

/* ---------- time helpers ---------- */
function hhmmToMin(s) {
  const [h, m] = s.split(":").map(Number);
  return h * 60 + m;
}
function pctFromMin(mins) {
  return ((mins - DAY_START_MIN) / DAY_SPAN_MIN) * 100;
}
function pctFromDur(dur) {
  return (dur / DAY_SPAN_MIN) * 100;
}
function formatHM(minutes) {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return `${h}h${String(m).padStart(2, "0")}`;
}

/* ---------- data helpers ---------- */
function computeLoad(v) {
  if (typeof v.load_kg === "number") return v.load_kg;
  return (v.stops || []).reduce((acc, s) => acc + (s.weight_kg || 0), 0);
}
function computeCap(v) {
  if (typeof v.capacity_kg === "number") return v.capacity_kg;
  return CAPACITY_FALLBACK[v.vehicle_id] || 0;
}
function capState(load, cap) {
  if (!cap) return "neutral";
  const r = load / cap;
  if (r > 1) return "over";
  if (r >= 0.8) return "warn";
  return "neutral";
}

/* ---------- inline SVG icons ---------- */
const ICON = {
  small_van: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 16V8h10l4 4v4"/><path d="M3 16h14"/><circle cx="7" cy="17.5" r="1.5"/><circle cx="15.5" cy="17.5" r="1.5"/></svg>`,
  large_van: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2.5" y="6.5" width="14" height="10" rx="1"/><path d="M16.5 9.5h3l2 3v4h-5"/><circle cx="6.5" cy="17.5" r="1.5"/><circle cx="17.5" cy="17.5" r="1.5"/></svg>`,
  refrigerated_van: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2.5" y="9" width="13" height="8" rx="1"/><path d="M15.5 11h3l2 3v3h-5"/><circle cx="6.5" cy="18" r="1.5"/><circle cx="17.5" cy="18" r="1.5"/><g transform="translate(9 5)" stroke-width="1.2"><line x1="0" y1="-2.5" x2="0" y2="2.5"/><line x1="-2.5" y1="0" x2="2.5" y2="0"/><line x1="-1.8" y1="-1.8" x2="1.8" y2="1.8"/><line x1="-1.8" y1="1.8" x2="1.8" y2="-1.8"/></g></svg>`,
  snowflake: `<svg viewBox="-6 -6 12 12" width="9" height="9" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" aria-hidden="true"><line x1="0" y1="-5" x2="0" y2="5"/><line x1="-5" y1="0" x2="5" y2="0"/><line x1="-3.5" y1="-3.5" x2="3.5" y2="3.5"/><line x1="-3.5" y1="3.5" x2="3.5" y2="-3.5"/></svg>`,
};

function iconForVehicle(v) {
  if (v.refrigerated) return ICON.refrigerated_van;
  if (v.vehicle_type === "large_van") return ICON.large_van;
  return ICON.small_van;
}

/* ============================================================
   MAIN
   ============================================================ */
async function main() {
  let data;
  try {
    const resp = await fetch("../output/routes.json", { cache: "no-store" });
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    data = await resp.json();
  } catch (e) {
    document.getElementById("warnings").innerHTML =
      `<div class="warnings-card">
         <div class="warnings-head"><h2>Failed to load plan</h2></div>
         <p style="margin:0;color:var(--critical-ink);font-size:12.5px;">
           Could not fetch <code>../output/routes.json</code>. Run
           <code>python3 prototype.py</code> first.
         </p>
       </div>`;
    return;
  }

  renderHeader(data);
  renderAxis();
  renderOverlay();
  renderRows(data.vehicles);
  renderWarnings(data.warnings);
  wireTooltip();
}

/* ---------- header ---------- */
function renderHeader(data) {
  const assigned = (data.vehicles || []).reduce(
    (acc, v) => acc + (v.stops ? v.stops.length : 0), 0
  );
  const unassigned = (data.unassigned || []).length;
  const warnings = (data.warnings || []).length;

  const gen = data.generated_at || "";
  const genShort = gen.replace("T", " · ").slice(0, 16);
  document.getElementById("gen-date").textContent = genShort || "—";

  const stats = document.getElementById("stats");
  stats.innerHTML = `
    <div class="stat">
      <span class="stat-num">${assigned}</span>
      <span class="stat-label">Assigned</span>
    </div>
    <div class="stat">
      <span class="stat-num ${unassigned === 0 ? "zero" : ""}">${unassigned}</span>
      <span class="stat-label">Unassigned</span>
    </div>
    <div class="stat">
      <span class="stat-num ${warnings === 0 ? "zero" : "warn-active"}">${warnings}</span>
      <span class="stat-label">Warnings</span>
    </div>
  `;
}

/* ---------- axis ---------- */
function renderAxis() {
  const track = document.getElementById("axis-track");
  track.innerHTML = "";
  for (let h = 7; h <= 18; h++) {
    const tick = document.createElement("span");
    const isMajor = h === 9 || h === 12 || h === 18;
    tick.className = "axis-tick" + (isMajor ? " tick-major" : "");
    tick.style.left = pctFromMin(h * 60) + "%";
    tick.textContent = `${String(h).padStart(2, "0")}:00`;
    track.appendChild(tick);
  }
}

/* ---------- overlay (gridlines + deadline) ---------- */
function renderOverlay() {
  const overlay = document.getElementById("overlay");
  overlay.innerHTML = "";

  // Hourly gridlines
  for (let h = 7; h <= 18; h++) {
    const line = document.createElement("div");
    line.className = "gridline" + (h === 9 || h === 12 ? " hour" : "");
    line.style.left = pctFromMin(h * 60) + "%";
    overlay.appendChild(line);
  }

  // 09:00 critical deadline marker
  const dl = document.createElement("div");
  dl.className = "deadline-line";
  dl.style.left = pctFromMin(DEADLINE_MIN) + "%";
  overlay.appendChild(dl);

  const lbl = document.createElement("div");
  lbl.className = "deadline-label";
  lbl.style.left = pctFromMin(DEADLINE_MIN) + "%";
  lbl.textContent = "09:00 · critical";
  overlay.appendChild(lbl);
}

/* ---------- rows ---------- */
function renderRows(vehicles) {
  const root = document.getElementById("rows");
  root.innerHTML = "";

  vehicles.forEach((v, i) => {
    const row = document.createElement("div");
    row.className = "vrow";
    row.style.animationDelay = `${i * 35}ms`;

    row.appendChild(renderLabel(v));
    row.appendChild(renderTrack(v));
    root.appendChild(row);
  });
}

function renderLabel(v) {
  const wrap = document.createElement("div");
  wrap.className = "vlabel";

  const icon = document.createElement("div");
  icon.className = "vlabel-icon" + (v.refrigerated ? " cold" : "");
  icon.innerHTML = iconForVehicle(v);
  wrap.appendChild(icon);

  const body = document.createElement("div");
  body.className = "vlabel-body";

  const row1 = document.createElement("div");
  row1.className = "vlabel-row1";
  row1.innerHTML =
    `<span class="vlabel-id">${esc(v.vehicle_id)}</span>` +
    `<span class="vlabel-type">${esc(v.vehicle_type)}</span>`;
  body.appendChild(row1);

  const meta = document.createElement("div");
  meta.className = "vlabel-meta";
  meta.innerHTML =
    `${esc(v.driver_name)}` +
    `<span class="dot">·</span>${v.stops.length} stops` +
    `<span class="dot">·</span>${formatHM(v.total_minutes)}`;
  body.appendChild(meta);

  const cap = document.createElement("div");
  cap.className = "cap";
  const load = computeLoad(v);
  const capKg = computeCap(v);
  const state = capState(load, capKg);
  const pct = capKg ? Math.min(100, (load / capKg) * 100) : 0;
  cap.innerHTML =
    `<div class="cap-bar">
       <div class="cap-fill${state === "warn" ? " warn" : state === "over" ? " over" : ""}"
            style="width:${pct}%"></div>
     </div>
     <div class="cap-text">
       <span class="cap-cur">${load}</span> / ${capKg} kg
     </div>`;
  body.appendChild(cap);

  wrap.appendChild(body);
  return wrap;
}

function renderTrack(v) {
  const track = document.createElement("div");
  track.className = "vtrack";

  const segments = buildSegments(v);
  segments.forEach((seg) => {
    const el = document.createElement("div");
    el.className = "seg " + seg.kind;
    el.style.left = pctFromMin(seg.startMin) + "%";
    el.style.width = pctFromDur(seg.durMin) + "%";

    if (seg.kind === "svc") {
      el.style.setProperty("--seg-color", v.color);
      const stop = seg.stop;

      if (stop.priority === "critical") el.classList.add("critical");
      else if (stop.priority === "strict") el.classList.add("strict");
      else el.classList.add("flexible");

      // delivery id label — strip the "D" prefix so narrow segments still show the number
      const lbl = document.createElement("span");
      lbl.className = "seg-label";
      lbl.textContent = stop.delivery_id.replace(/^D/, "");
      el.appendChild(lbl);

      // critical corner pip
      if (stop.priority === "critical") {
        const pip = document.createElement("span");
        pip.className = "crit-pip";
        el.appendChild(pip);
      }

      // refrigerated snowflake pip
      if (stop.refrigerated) {
        const cold = document.createElement("span");
        cold.className = "cold-pip";
        cold.innerHTML = ICON.snowflake;
        el.appendChild(cold);
      }
    } else if (seg.kind === "wait" && seg.durMin >= 30) {
      el.textContent = `${seg.durMin}m wait`;
    }

    el.dataset.tooltip = JSON.stringify(seg.tooltip || {});
    track.appendChild(el);
  });

  return track;
}

/* ---------- segment builder ---------- */
function buildSegments(v) {
  const segments = [];
  let cursor = hhmmToMin(v.shift_start);

  v.stops.forEach((stop) => {
    const arrival = hhmmToMin(stop.arrival_time);
    const depart  = hhmmToMin(stop.depart_time);
    const wait    = stop.wait_minutes || 0;
    const travelEnd = arrival - wait;

    const travelDur = travelEnd - cursor;
    if (travelDur > 0) {
      segments.push({
        kind: "trv",
        startMin: cursor,
        durMin: travelDur,
        tooltip: {
          kind: "travel",
          title: "Travel",
          to: stop.delivery_id,
          dur: travelDur,
        },
      });
    }

    if (wait > 0) {
      segments.push({
        kind: "wait",
        startMin: travelEnd,
        durMin: wait,
        tooltip: {
          kind: "wait",
          title: "Wait",
          before: stop.delivery_id,
          dur: wait,
        },
      });
    }

    const svcDur = depart - arrival;
    segments.push({
      kind: "svc",
      startMin: arrival,
      durMin: svcDur,
      stop: stop,
      tooltip: {
        kind: stop.priority === "critical" ? "critical"
            : stop.refrigerated ? "cold"
            : stop.priority,
        title: stop.delivery_id + " · " + stop.client_name,
        client_type: stop.client_type,
        priority: stop.priority,
        refrigerated: stop.refrigerated,
        zone: stop.zone,
        arrival: stop.arrival_time,
        depart: stop.depart_time,
        window: stop.time_window_start + "–" + stop.time_window_end,
      },
    });

    cursor = depart;
  });

  const shiftStartMin = hhmmToMin(v.shift_start);
  const routeEnd = shiftStartMin + v.total_minutes;
  const returnDur = routeEnd - cursor;
  if (returnDur > 0) {
    segments.push({
      kind: "trv",
      startMin: cursor,
      durMin: returnDur,
      tooltip: {
        kind: "travel",
        title: "Return to warehouse",
        dur: returnDur,
      },
    });
  }
  return segments;
}

/* ---------- warnings ---------- */
function renderWarnings(warnings) {
  const root = document.getElementById("warnings");
  if (!warnings || warnings.length === 0) {
    root.innerHTML = `
      <div class="warnings-card empty">
        <div class="warnings-head">
          <h2>Warnings</h2>
          <span class="warnings-count">0</span>
        </div>
        <p class="warnings-empty">No warnings — every delivery satisfies its hard constraints.</p>
      </div>`;
    return;
  }

  const items = warnings.map(w => `<li>${esc(w)}</li>`).join("");
  root.innerHTML = `
    <div class="warnings-card">
      <div class="warnings-head">
        <h2>Plan warnings</h2>
        <span class="warnings-count">${warnings.length}</span>
      </div>
      <ul class="warnings-list">${items}</ul>
    </div>`;
}

/* ---------- tooltip ---------- */
function wireTooltip() {
  const tip = document.getElementById("tooltip");

  document.body.addEventListener("mousemove", (e) => {
    const el = e.target.closest(".seg");
    if (!el || !el.dataset.tooltip) {
      tip.hidden = true;
      return;
    }
    let d;
    try { d = JSON.parse(el.dataset.tooltip); }
    catch { tip.hidden = true; return; }
    if (!d.title) { tip.hidden = true; return; }

    tip.innerHTML = buildTooltipHTML(d);
    positionTooltip(tip, e);
    tip.hidden = false;
  });

  document.body.addEventListener("mouseleave", () => { tip.hidden = true; });
}

function buildTooltipHTML(d) {
  const head = (() => {
    const kindMap = {
      critical: { class: "crit", text: "Critical" },
      cold:     { class: "cold", text: "Refrigerated" },
      strict:   { class: "",     text: "Strict window" },
      flexible: { class: "",     text: "Flexible" },
      travel:   { class: "",     text: "Travel" },
      wait:     { class: "warn", text: "Wait" },
    };
    const tag = kindMap[d.kind] || { class: "", text: d.kind || "" };
    return `<div class="tt-head">
      <span>${esc(d.title)}</span>
      ${tag.text ? `<span class="tt-kind ${tag.class}">${tag.text}</span>` : ""}
    </div>`;
  })();

  const lines = [];
  if (d.client_type) {
    lines.push(`<span class="tt-line">${esc(d.client_type)} <span class="tt-sep">·</span> zone <strong>${esc(d.zone)}</strong></span>`);
  }
  if (d.window) {
    lines.push(`<span class="tt-line">Window <strong>${esc(d.window)}</strong></span>`);
  }
  if (d.arrival) {
    lines.push(`<span class="tt-line">Arrive <strong>${esc(d.arrival)}</strong> <span class="tt-sep">·</span> depart <strong>${esc(d.depart)}</strong></span>`);
  }
  if (d.refrigerated && d.kind !== "cold") {
    lines.push(`<span class="tt-line">Refrigerated</span>`);
  }
  if (d.to) {
    lines.push(`<span class="tt-line">To <strong>${esc(d.to)}</strong> <span class="tt-sep">·</span> ${d.dur} min</span>`);
  }
  if (d.before) {
    lines.push(`<span class="tt-line">Before <strong>${esc(d.before)}</strong> <span class="tt-sep">·</span> ${d.dur} min</span>`);
  }
  if (d.kind === "travel" && !d.to && d.dur) {
    lines.push(`<span class="tt-line">${d.dur} min</span>`);
  }

  return head + lines.join("");
}

function positionTooltip(tip, e) {
  const pad = 14;
  const tipW = 280;
  const tipH = 110;
  let x = e.clientX + pad;
  let y = e.clientY + pad;
  if (x + tipW > window.innerWidth)  x = e.clientX - pad - tipW;
  if (y + tipH > window.innerHeight) y = e.clientY - pad - tipH;
  tip.style.left = x + "px";
  tip.style.top  = y + "px";
}

/* ---------- utils ---------- */
function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

main();
