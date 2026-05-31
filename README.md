# Medical Delivery Planner — Paris Prototype

**EPITA RLA — rule-based medical delivery planner for Paris and inner suburbs.**

## Purpose

This is a rule-based decision-support prototype, not an optimizer. Every assignment can be explained by a deterministic rule. A first-year computer science student can walk through the algorithm step by step and justify every decision.

The planner reads sample delivery data (18 deliveries, 6 vehicles, 5 drivers, travel times) and produces a feasible delivery plan in three output files: a CSV plan, a human-readable summary, and a JSON route file consumed by the Gantt-timeline web view.

## Scenario

A small medical-delivery company operates from a warehouse in the Paris inner suburbs, serving hospitals, pharmacies, clinics, and laboratories across Paris and four inner-suburb zones. The fleet has 3 small Paris vans, 2 large suburb vans, and 1 refrigerated van. Five drivers handle 15–20 deliveries per day. Constraints include refrigerated-product handling, critical hospital 09:00 deadlines, strict time windows, and a 10-hour maximum driver shift. Travel times between the warehouse and each delivery zone come from the company's operational averages and are stored in `data/travel_times.csv`.

### Actors

- **Drivers (5).** Plan and execute the day's routes. Each driver has a defined shift start (`shift_start` in `data/drivers.csv`), a 10-hour hard maximum shift, a list of zones they know well, and an optional refrigerated-handling certification. Only certified drivers may operate the refrigerated van.
- **Vehicles (6).** Move medical goods from the warehouse to clients. Three small Paris vans, two large suburban vans, and one refrigerated van. Each carries a `capacity_kg` and a `preferred_zone_kind` (`paris`, `suburb`, or `any`). The refrigerated van is the only vehicle that may carry refrigerated deliveries.
- **Clients (18 sample deliveries).** Hospitals, pharmacies, clinics, and laboratories spread across Paris and four inner-suburb zones. Each delivery has a priority (`critical`, `strict`, `flexible`), a time window, a service duration, a `weight_kg`, and an optional refrigerated flag.
- **Warehouse (depot).** A single suburban warehouse (Warehouse Rungis). Every vehicle starts and ends its day here.

## Project layout

```
data/
  deliveries.csv        # 18 sample deliveries exercising every rule
  vehicles.csv           # 6 vehicles (type, capacity, refrigeration, zone preference)
  drivers.csv            # 5 drivers (certifications, known zones, shift start)
  travel_times.csv       # symmetric travel-time table between all zones
output/
  .gitkeep               # keeps directory tracked in git
web/
  index.html             # Gantt-style daily plan view (vanilla HTML)
  style.css              # timeline + tooltip layout
  app.js                 # vanilla JS: time-axis segments, tooltips
prototype.py             # main planner (stdlib only)
.gitignore
README.md
```

## How to run the planner

```bash
cd /Users/Wael\ Bahi/Desktop/RLA2
python3 prototype.py
ls output/
# plan.csv   summary.txt   routes.json
```

The planner runs with Python standard library only. No `pip install` is needed for the default execution path.

## How to run the web demo

After running the planner (which writes `output/routes.json`), serve the project root with Python's built-in HTTP server:

```bash
python3 -m http.server 8000
```

Then open **http://localhost:8000/web/** in a browser. You will see a Gantt-style timeline with one row per vehicle showing travel, service, and wait segments aligned to the day's time axis. Hover any segment for details. The page also lists the day's warnings below the timeline.

No build step, no `npm install`, no external CDN. The page reads `../output/routes.json` directly.

## Algorithm explanation (rule-based, phased)

The assignment runs in **three sequential phases**, in this exact order. Phases are never interleaved or globally re-scored — that would defeat explainability.

### Phase A — Refrigerated deliveries

All deliveries requiring refrigeration are assigned **first**, to vehicle V06 (the refrigerated van). The certified driver with the best zone coverage for these deliveries is selected. If no refrigerated-certified driver exists, all refrigerated deliveries are flagged as unassigned with a warning.

### Phase B — Critical and strict-time-window deliveries

Non-refrigerated deliveries marked `critical` or `strict` are assigned next.
- **Critical** deliveries (hospital, target arrival ≤ 09:00) are placed first, sorted by earliest time-window end.
- **Strict** deliveries (narrow time window) follow, sorted by earliest time-window start.

For each delivery:
1. A vehicle is selected from V01–V05. Preference is given to vehicles whose `preferred_zone_kind` matches the delivery zone (Paris vs. suburb). Tie-breakers: fewest current stops, then lowest estimated route time.
2. A driver is selected. Preference is given to drivers who know the delivery zone. Drivers at ≥ 10 hours of planned work are skipped. Drivers at ≥ 8 hours receive a soft-cap warning but can still be assigned.

### Phase C — Flexible deliveries

All remaining `flexible` non-refrigerated deliveries are assigned last, sorted by zone (so deliveries in the same area cluster on the same route) then by time-window start.

Vehicle selection additionally prefers vehicles already serving the same zone, keeping routes geographically tight.

### Route timing and warnings

After assignment, each vehicle's route is walked in order. Arrival times are computed using `travel_times.csv`. The following conditions generate warnings:

- Arrival after a delivery's `time_window_end`.
- Critical delivery arrival after 09:00.
- Driver exceeding 8 continuous hours (soft warning).
- Driver exceeding 10 continuous hours (hard violation, flagged in red in the report).

Unassigned deliveries are listed with the reason in all output files.

Additionally, a per-vehicle capacity check rejects any candidate vehicle whose cumulative `weight_kg` load would exceed its `capacity_kg`. If a delivery cannot fit any eligible vehicle, it is flagged as unassigned with a warning.

## Hard vs Soft Constraints

Following the assessment brief's Objective 2, constraints are split into two categories. **Hard constraints must hold for every assignment** — the planner refuses any candidate that would violate one. **Soft constraints shape the choice** between otherwise-equivalent candidates and are surfaced as warnings when violated.

| Hard constraints (must hold) | Where enforced |
|------------------------------|----------------|
| Refrigerated deliveries → refrigerated van + certified driver | Phase A in `prototype.py` |
| Vehicle capacity (cumulative `weight_kg` ≤ `capacity_kg`) | `pick_vehicle` hard filter + Phase A post-check + final per-vehicle check |
| Driver hard shift cap (10 hours) | `pick_driver` eligibility filter (`HARD_SHIFT_HOURS`) |
| Delivery time window end (`time_window_end`) — warning if exceeded | `compute_route_timing` |
| 24-hour maximum product time in vehicle (see next section) | Implicit — see below |

| Soft constraints (preferred, warned when violated) | Where applied |
|---------------------------------------------------|---------------|
| Driver soft shift cap (8 hours nominal) | Warning emitted, assignment continues |
| Vehicle `preferred_zone_kind` (paris vs suburb) | `pick_vehicle` preferred branch; fallback emits warning |
| Driver zone familiarity (`known_zones`) | `pick_driver` scoring |
| Critical-priority deliveries before 09:00 | Warning if missed |
| Route compactness (cluster flexible deliveries by zone) | Phase C sort order + same-zone vehicle preference |

The planner deliberately does NOT optimize globally; it commits to each phase's assignments before moving on. This keeps every decision explainable in plain language — a first-year student can walk through the trace and justify every choice.

## 24-hour product-in-vehicle constraint

The assessment brief states that medical products cannot remain in a transport vehicle for more than 24 hours. This is treated as a **hard constraint** in our model.

In the current single-day prototype, this constraint is **implicitly satisfied** by the driver shift caps: every vehicle's complete round trip (depot → all stops → depot) finishes within at most `HARD_SHIFT_HOURS = 10` hours, well under the 24-hour limit. No delivery loaded at the start of the shift can possibly remain in transit longer than the shift itself.

Extending the model to multi-day planning (e.g., a vehicle that begins loading the previous evening, or a delivery that must roll over to the next day due to a missed window) would require an explicit per-package timer:

- Record each package's `load_time` when it enters a vehicle.
- At every stop and at end-of-shift, check `now() - load_time < 24h` for every package still onboard.
- Refuse any assignment that would predictably violate the bound.

This is a documented extension path, not a current feature.

## Known limitations

- **Capacity is checked as a simple kg total** per vehicle (sum of `weight_kg` from `deliveries.csv` vs. `capacity_kg` on each vehicle). Volume, package dimensions, and dynamic loading constraints are not modeled.
- **Travel times are static averages** from `travel_times.csv` — they do not vary by time of day or traffic conditions.
- **Single depot** only. Multi-depot routing is not supported.
- **5 drivers / 6 vehicles fleet is fixed.** Dynamic fleet resizing is not implemented.

## Tools & Technologies — Justification

The assessment brief notes that advanced tools (optimization solvers, mapping APIs) should be justified if used. This prototype deliberately uses none of them. Every choice below is the simplest tool that satisfies the requirement.

- **Python 3 (stdlib only).** No external solver, no `pandas`, no `numpy`. The phased rule-based assignment is plain Python — every line maps to a human-readable rule from `## Algorithm explanation`. Standard `csv` and `json` modules handle all I/O. Runs on any Python 3.10+ install without `pip install`.
- **Vanilla HTML / CSS / JavaScript** for the web demo. No build step, no framework, no CDN. The Gantt view is rendered with absolute positioning and percentage widths against a fixed time axis — no charting library required. A grader can open `web/app.js` and read every rendering decision directly.
- **No mapping API.** This prototype intentionally does not call any routing or geocoding service. The rule-based planner consumes operational travel-time averages from `data/travel_times.csv`, which are independent of any geographic API. A planning tool needs to justify *why* each route was chosen; a routing API would only tell us *how* to drive a given pair of coordinates, which is a different problem.
- **No solver / optimizer (OR-tools, etc.).** The brief explicitly prefers "simpler solutions that clearly explain decisions" over black-box systems. A solver would compute a globally optimal tour but provide no per-step justification — the opposite of what an explainable rule-based prototype needs.
- **No database.** Input is three CSV files. Output is one CSV, one TXT, one JSON. The same files can be opened in a spreadsheet, a text editor, or jq, and they survive between runs without any infrastructure.

Trade-offs accepted: the rule-based plan is not provably optimal, and the static travel times do not reflect real-time traffic. These are knowingly chosen in exchange for explainability and zero-infrastructure operation.

## Files

### Input CSVs

| File | Columns | Notes |
|------|---------|-------|
| `deliveries.csv` | id, client_name, client_type, address, zone, lat, lon, priority, time_window_start, time_window_end, refrigerated, service_minutes, weight_kg, notes | 18 sample deliveries exercising all rule sets |
| `vehicles.csv` | id, type, capacity_kg, refrigerated, preferred_zone_kind | 6 vehicles; prefered_zone_kind is coarse (paris/suburb) |
| `drivers.csv` | id, name, refrigerated_certified, known_zones (;-separated), shift_start | 5 drivers; 2 certified for refrigerated |
| `travel_times.csv` | from, to, minutes | Symmetric table including both directions explicitly |

### Output files

| File | Format | Contents |
|------|--------|----------|
| `plan.csv` | CSV | One row per delivery: vehicle, driver, arrival, departure, wait, warnings |
| `summary.txt` | Plain text | Human-readable route summaries, warnings, totals |
| `routes.json` | JSON | Depot, per-vehicle routes with shift_start and stops, unassigned list, all warnings |
