# Medical Delivery Planner — Paris Prototype

**EPITA RLA — rule-based medical delivery planner for Paris and inner suburbs.**

## Purpose

This is a rule-based decision-support prototype, not an optimizer. Every assignment can be explained by a deterministic rule. A first-year computer science student can walk through the algorithm step by step and justify every decision.

The planner reads sample delivery data (18 deliveries, 6 vehicles, 5 drivers, travel times) and produces a feasible delivery plan in three output files: a CSV plan, a human-readable summary, and a JSON route file ready for map visualization.

## Scenario

A small medical-delivery company operates from a warehouse in the Paris inner suburbs, serving hospitals, pharmacies, clinics, and laboratories across Paris and four inner-suburb zones. The fleet has 3 small Paris vans, 2 large suburb vans, and 1 refrigerated van. Five drivers handle 15–20 deliveries per day. Constraints include refrigerated-product handling, critical hospital 09:00 deadlines, strict time windows, and a 10-hour maximum driver shift. Travel times between the warehouse and each delivery zone come from the company's operational averages and are stored in `data/travel_times.csv`.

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
  index.html             # Leaflet map demo (served from project root)
  style.css              # sidebar + map layout
  app.js                 # vanilla JS: markers, polylines, sidebar, toggles
prototype.py             # main planner (stdlib only by default)
.env.example             # ORS_API_KEY placeholder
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

Start the HTTP server **from the project root** (so `../output/routes.json` resolves correctly):

```bash
python3 -m http.server 8000
```

Then open **http://localhost:8000/web/** in a browser.

## Optional: ORS road-following routes

The planner defaults to straight-line polylines between stops. To get street-level road-following routes:

1. Copy `.env.example` to `.env` (this file is git-ignored).
2. Get a free API key from https://openrouteservice.org/dev/#/signup.
3. Set your key: `ORS_API_KEY=your_free_key_here`.
4. Run the planner (it auto-loads `.env` from the project root):

```bash
python3 prototype.py
```

If `requests` is not installed: `pip3 install requests`. Without a key set, the planner falls back to straight-line polylines and never imports `requests`. OpenRouteService free-tier quotas may change. This prototype reduces calls by requesting each route once per run and caching the result in `routes.json`.

**Important:** the ORS API key is never exposed in `routes.json`, the README, or any web file. The frontend only reads pre-computed polylines.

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

## Known limitations

- **Capacity is checked as a simple kg total** per vehicle (sum of `weight_kg` from `deliveries.csv` vs. `capacity_kg` on each vehicle). Volume, package dimensions, and dynamic loading constraints are not modeled.
- **Travel times are static averages** from `travel_times.csv` — they do not vary by time of day or traffic conditions.
- **Single depot** only. Multi-depot routing is not supported.
- **5 drivers / 6 vehicles fleet is fixed.** Dynamic fleet resizing is not implemented.
- **ORS calls are not retried** on transient HTTP failures. If one vehicle's route call fails, that vehicle gets a straight-line polyline fallback.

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
| `routes.json` | JSON | Depot, per-vehicle routes with polylines, unassigned list, all warnings |
