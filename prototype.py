"""Medical delivery rule-based planner (EPITA RLA prototype).

This is a deterministic, rule-based decision-support tool — not an optimizer.
Every assignment follows explicit phased rules that a first-year student can explain.
"""
import csv
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "output"

# Suburban logistics warehouse — Rungis area, inner southern Paris suburbs.
# The lat/lon is used for map visualization; travel times to each zone come
# from the company's operational averages in data/travel_times.csv.
DEPOT = {"name": "Warehouse Rungis", "lat": 48.7569, "lon": 2.3500}
WORK_DAY_START = "08:00"
CRITICAL_TARGET = "09:00"
SOFT_SHIFT_HOURS = 8
HARD_SHIFT_HOURS = 10
DEFAULT_TRAVEL_FALLBACK = 30
VEHICLE_COLORS = ["#e63946", "#1d3557", "#2a9d8f", "#6164f4", "#264653", "#9b5de5"]

WARNINGS: list[str] = []


def warn(msg: str) -> None:
    WARNINGS.append(msg)
    print(msg, file=sys.stderr)


def load_env_file(path: Path = ROOT / ".env") -> None:
    """Load simple KEY=VALUE pairs from a .env file into os.environ.

    Existing environment variables are preserved.
    """
    if not path.exists():
        return

    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as e:
        warn(f"Could not read {path.name}: {e}")
        return

    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if not key:
            continue

        os.environ.setdefault(key, value)


def parse_time(hhmm: str) -> datetime:
    hhmm = hhmm.strip()
    if ":" in hhmm:
        h, m = hhmm.split(":")
    else:
        h, m = hhmm, "0"
    return datetime(2026, 5, 14, int(h), int(m))


def fmt_time(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def zone_kind(zone: str) -> str:
    return "paris" if zone.startswith("paris") else "suburb"


def load_deliveries() -> list[dict]:
    rows: list[dict] = []
    with (DATA / "deliveries.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            row["lat"] = float(row["lat"])
            row["lon"] = float(row["lon"])
            row["service_minutes"] = int(row["service_minutes"])
            row["weight_kg"] = int(row["weight_kg"])
            row["refrigerated"] = row["refrigerated"].strip().lower() == "true"
            rows.append(row)
    return rows


def load_vehicles() -> list[dict]:
    rows: list[dict] = []
    with (DATA / "vehicles.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            row["capacity_kg"] = int(row["capacity_kg"])
            row["refrigerated"] = row["refrigerated"].strip().lower() == "true"
            rows.append(row)
    return rows


def load_drivers() -> list[dict]:
    rows: list[dict] = []
    with (DATA / "drivers.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            row["refrigerated_certified"] = row["refrigerated_certified"].strip().lower() == "true"
            row["known_zones"] = [z.strip() for z in row["known_zones"].split(";")]
            rows.append(row)
    return rows


def load_travel_times() -> dict[tuple[str, str], int]:
    times: dict[tuple[str, str], int] = {}
    with (DATA / "travel_times.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = (row["from"].strip(), row["to"].strip())
            times[key] = int(row["minutes"])
    return times


def travel_minutes(times: dict[tuple[str, str], int], a: str, b: str) -> int:
    if a == b:
        return 0
    return times.get((a, b), DEFAULT_TRAVEL_FALLBACK)


def estimate_route_minutes(stops: list[dict], driver: dict, times: dict[tuple[str, str], int]) -> int:
    if not stops:
        return 0
    total = 0
    prev_zone = "depot"
    for stop in stops:
        total += travel_minutes(times, prev_zone, stop["zone"])
        total += stop["service_minutes"]
        prev_zone = stop["zone"]
    total += travel_minutes(times, prev_zone, "depot")
    return total


def assign() -> tuple[list[dict], list[dict]]:
    deliveries = load_deliveries()
    vehicles = load_vehicles()
    drivers = load_drivers()
    times = load_travel_times()

    vehicle_dict = {v["id"]: v for v in vehicles}
    driver_dict = {d["id"]: d for d in drivers}

    assigned: set[str] = set()
    vehicle_stops: dict[str, list[dict]] = {v["id"]: [] for v in vehicles}
    vehicle_load_kg: dict[str, int] = {v["id"]: 0 for v in vehicles}
    vehicle_driver: dict[str, dict | None] = {v["id"]: None for v in vehicles}
    driver_total_minutes: dict[str, int] = {d["id"]: 0 for d in drivers}
    unassigned: list[dict] = []

    unassigned_drivers_remaining = lambda: sum(
        1 for d in drivers
        if d["id"] not in {vd["id"] for vd in vehicle_driver.values() if vd is not None}
    )

    def vehicle_can_get_driver(vid: str) -> bool:
        if vehicle_driver[vid] is not None:
            return True
        return unassigned_drivers_remaining() > 0

    def pick_vehicle(deliv: dict, candidates: list[str]) -> str | None:
        best_id = None
        best_score = (9999, 9999)
        for vid in candidates:
            if not vehicle_can_get_driver(vid):
                continue
            v = vehicle_dict[vid]
            if v["preferred_zone_kind"] != "any" and v["preferred_zone_kind"] != zone_kind(deliv["zone"]):
                continue
            if vehicle_load_kg[vid] + deliv["weight_kg"] > v["capacity_kg"]:
                continue
            stops_count = len(vehicle_stops[vid])
            route_est = 0
            if vehicle_driver[vid] is not None:
                route_est = estimate_route_minutes(vehicle_stops[vid], vehicle_driver[vid], times)
            score = (stops_count, route_est)
            if score < best_score:
                best_score = score
                best_id = vid
        if best_id is None:
            for vid in candidates:
                if not vehicle_can_get_driver(vid):
                    continue
                v = vehicle_dict[vid]
                if v["refrigerated"]:
                    continue
                if vehicle_load_kg[vid] + deliv["weight_kg"] > v["capacity_kg"]:
                    continue
                stops_count = len(vehicle_stops[vid])
                route_est = 0
                if vehicle_driver[vid] is not None:
                    route_est = estimate_route_minutes(vehicle_stops[vid], vehicle_driver[vid], times)
                score = (stops_count + 100, route_est)
                if best_id is None or score < best_score:
                    best_score = score
                    best_id = vid
                warn(f"{deliv['id']} assigned to vehicle without preferred zone match")
            if best_id is not None:
                return best_id
        return best_id

    def pick_driver(deliv: dict, vid: str) -> dict | None:
        if vehicle_driver[vid] is not None:
            return vehicle_driver[vid]
        assigned_driver_ids = {vd["id"] for vd in vehicle_driver.values() if vd is not None}
        eligible = []
        for d in drivers:
            if d["id"] in assigned_driver_ids:
                continue
            if driver_total_minutes[d["id"]] >= HARD_SHIFT_HOURS * 60:
                continue
            eligible.append(d)
        if vid == "V06":
            eligible = [d for d in eligible if d["refrigerated_certified"]]
        if not eligible:
            return None
        best_d = None
        best_known = -1
        for d in eligible:
            in_known = 1 if deliv["zone"] in d["known_zones"] else 0
            zone_overlap = len(set(d["known_zones"]) & {s["zone"] for s in vehicle_stops[vid]})
            score = in_known * 100 + zone_overlap
            if score > best_known or (score == best_known and driver_total_minutes[d["id"]] < driver_total_minutes.get(best_d["id"], 9999)):
                best_known = score
                best_d = d
        return best_d

    priority_order = {"critical": 0, "strict": 1, "flexible": 2}

    # Phase A — Refrigerated
    refrig_deliveries = [d for d in deliveries if d["refrigerated"] and d["id"] not in assigned]
    refrig_deliveries.sort(key=lambda d: (priority_order[d["priority"]], d["time_window_start"]))
    if refrig_deliveries:
        certified_drivers = [d for d in drivers if d["refrigerated_certified"]]
        if not certified_drivers:
            warn("no refrigerated-certified driver available")
            unassigned.extend(refrig_deliveries)
        else:
            best_driver = None
            best_coverage = -1
            refrig_zones = set(d["zone"] for d in refrig_deliveries)
            for d in certified_drivers:
                coverage = len(refrig_zones & set(d["known_zones"]))
                if coverage > best_coverage:
                    best_coverage = coverage
                    best_driver = d
            vehicle_driver["V06"] = best_driver
            for deliv in refrig_deliveries:
                vehicle_stops["V06"].append(deliv)
                vehicle_load_kg["V06"] += deliv["weight_kg"]
                assigned.add(deliv["id"])
            if best_driver:
                est = estimate_route_minutes(vehicle_stops["V06"], best_driver, times)
                driver_total_minutes[best_driver["id"]] = est
            v06_cap = vehicle_dict["V06"]["capacity_kg"]
            if vehicle_load_kg["V06"] > v06_cap:
                warn(f"V06 refrigerated load {vehicle_load_kg['V06']} kg exceeds capacity {v06_cap} kg")

    # Phase B — Critical + strict (non-refrigerated)
    phase_b = [d for d in deliveries if d["priority"] in ("critical", "strict") and not d["refrigerated"] and d["id"] not in assigned]
    phase_b.sort(key=lambda d: (priority_order[d["priority"]],
                                  d["time_window_end"] if d["priority"] == "critical" else d["time_window_start"]))
    candidate_vehicles = ["V01", "V02", "V03", "V04", "V05"]
    for deliv in phase_b:
        vid = pick_vehicle(deliv, candidate_vehicles)
        if vid is None:
            warn(f"{deliv['id']} could not be assigned — no eligible vehicle")
            unassigned.append(deliv)
            continue
        drv = pick_driver(deliv, vid)
        if drv is None:
            warn(f"{deliv['id']} could not be assigned — no eligible driver")
            unassigned.append(deliv)
            continue
        vehicle_driver[vid] = drv
        vehicle_stops[vid].append(deliv)
        vehicle_load_kg[vid] += deliv["weight_kg"]
        assigned.add(deliv["id"])
        est = estimate_route_minutes(vehicle_stops[vid], drv, times)
        driver_total_minutes[drv["id"]] = est
        if est > SOFT_SHIFT_HOURS * 60:
            warn(f"driver {drv['name']} exceeds soft 8h cap (estimated {est} min)")

    # Phase C — Flexible
    phase_c = [d for d in deliveries if d["priority"] == "flexible" and not d["refrigerated"] and d["id"] not in assigned]
    phase_c.sort(key=lambda d: (d["zone"], d["time_window_start"]))
    for deliv in phase_c:
        same_zone_vids = [vid for vid in candidate_vehicles
                          if any(s["zone"] == deliv["zone"] for s in vehicle_stops[vid])]
        if same_zone_vids:
            preferred = same_zone_vids + [v for v in candidate_vehicles if v not in same_zone_vids]
        else:
            preferred = candidate_vehicles
        vid = pick_vehicle(deliv, preferred)
        if vid is None:
            warn(f"{deliv['id']} could not be assigned — no eligible vehicle")
            unassigned.append(deliv)
            continue
        drv = pick_driver(deliv, vid)
        if drv is None:
            warn(f"{deliv['id']} could not be assigned — no eligible driver")
            unassigned.append(deliv)
            continue
        vehicle_driver[vid] = drv
        vehicle_stops[vid].append(deliv)
        vehicle_load_kg[vid] += deliv["weight_kg"]
        assigned.add(deliv["id"])
        est = estimate_route_minutes(vehicle_stops[vid], drv, times)
        driver_total_minutes[drv["id"]] = est
        if est > HARD_SHIFT_HOURS * 60:
            warn(f"driver {drv['name']} exceeds 10h hard shift ({est} min)")

    for d in deliveries:
        if d["id"] not in assigned:
            warn(f"{d['id']} could not be assigned")
            unassigned.append(d)

    for vid, load in vehicle_load_kg.items():
        cap = vehicle_dict[vid]["capacity_kg"]
        if load > cap:
            warn(f"{vid} load {load} kg exceeds capacity {cap} kg")

    routes = []
    for vid, stops in vehicle_stops.items():
        if not stops:
            continue
        routes.append({
            "vehicle_id": vid,
            "stops": stops,
            "driver": vehicle_driver[vid],
            "vehicle": vehicle_dict[vid],
        })

    return routes, unassigned


def compute_route_timing(routes: list[dict], times: dict[tuple[str, str], int]) -> None:
    for route in routes:
        drv = route["driver"]
        if drv is None:
            continue
        current_time = parse_time(drv["shift_start"])
        prev_zone = "depot"
        route_stop_details: list[dict] = []

        for stop in route["stops"]:
            travel = travel_minutes(times, prev_zone, stop["zone"])
            current_time += timedelta(minutes=travel)
            arrival = current_time

            tw_start = parse_time(stop["time_window_start"])
            tw_end = parse_time(stop["time_window_end"])
            wait_minutes = 0

            if arrival < tw_start:
                wait_minutes = int((tw_start - arrival).total_seconds() / 60)
                current_time = tw_start
                arrival = tw_start

            if arrival > tw_end:
                warn(f"{stop['id']} arrives at {fmt_time(arrival)} after window {stop['time_window_end']}")
            if stop["priority"] == "critical":
                critical_dt = parse_time(CRITICAL_TARGET)
                if arrival > critical_dt:
                    warn(f"{stop['id']} (critical) arrives at {fmt_time(arrival)}, after {CRITICAL_TARGET} target")

            depart = current_time + timedelta(minutes=stop["service_minutes"])
            current_time = depart

            route_stop_details.append({
                "delivery_id": stop["id"],
                "client_name": stop["client_name"],
                "client_type": stop["client_type"],
                "zone": stop["zone"],
                "priority": stop["priority"],
                "refrigerated": stop["refrigerated"],
                "lat": stop["lat"],
                "lon": stop["lon"],
                "time_window_start": stop["time_window_start"],
                "time_window_end": stop["time_window_end"],
                "arrival_time": fmt_time(arrival),
                "depart_time": fmt_time(depart),
                "wait_minutes": wait_minutes,
            })
            prev_zone = stop["zone"]

        return_travel = travel_minutes(times, prev_zone, "depot")
        current_time += timedelta(minutes=return_travel)

        shift_start = parse_time(drv["shift_start"])
        total_minutes = int((current_time - shift_start).total_seconds() / 60)

        route["route_stops"] = route_stop_details
        route["total_minutes"] = total_minutes

        if total_minutes > HARD_SHIFT_HOURS * 60:
            warn(f"driver {drv['name']} exceeds 10h shift ({total_minutes} min)")
        elif total_minutes > SOFT_SHIFT_HOURS * 60:
            warn(f"driver {drv['name']} exceeds soft 8h cap ({total_minutes} min)")


def export_plan_csv(routes: list[dict], unassigned: list[dict]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    delivery_warnings: dict[str, list[str]] = {}
    for w in WARNINGS:
        for route in routes:
            for stop in route.get("stops", []):
                if stop["id"] in w:
                    delivery_warnings.setdefault(stop["id"], []).append(w)
        for u in unassigned:
            if u["id"] in w:
                delivery_warnings.setdefault(u["id"], []).append(w)

    with (OUT / "plan.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["delivery_id", "client_name", "client_type", "zone", "priority",
                          "refrigerated", "vehicle_id", "driver_id", "arrival_time",
                          "depart_time", "wait_minutes", "warnings"])
        for route in routes:
            for stop in route.get("route_stops", []):
                dw = delivery_warnings.get(stop["delivery_id"], [])
                writer.writerow([
                    stop["delivery_id"], stop["client_name"], stop["client_type"],
                    stop["zone"], stop["priority"], stop["refrigerated"],
                    route["vehicle_id"], route["driver"]["id"] if route["driver"] else "",
                    stop["arrival_time"], stop["depart_time"],
                    stop["wait_minutes"], ";".join(dw),
                ])
        for u in unassigned:
            dw = delivery_warnings.get(u["id"], [])
            writer.writerow([
                u["id"], u["client_name"], u["client_type"], u["zone"], u["priority"],
                u["refrigerated"], "", "", "", "", "", ";".join(dw),
            ])


def export_summary_txt(routes: list[dict], unassigned: list[dict]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append(f"Medical delivery plan — prototype")
    lines.append(f"Generated: {datetime.now().isoformat(timespec='seconds')}")
    lines.append("=" * 60)
    assigned_count = 0

    for route in routes:
        rs = route.get("route_stops", [])
        if not rs:
            continue
        drv_name = route["driver"]["name"] if route["driver"] else "—"
        v = route["vehicle"]
        ttl = route["total_minutes"]
        h, m = divmod(ttl, 60)
        load_kg = sum(stop.get("weight_kg", 0) for stop in route.get("stops", []))
        cap_kg = v.get("capacity_kg", 0)
        lines.append(f"\nVehicle {route['vehicle_id']} ({v['type']}, {drv_name}) — {len(rs)} stops, {h}h{m:02d}, {load_kg} kg / {cap_kg} kg")
        for stop in rs:
            pmark = ""
            if stop["priority"] == "critical":
                pmark = "(critical)"
            elif stop["refrigerated"]:
                pmark = "(refrigerated)"
            lines.append(f"  {stop['arrival_time']}  {stop['delivery_id']}  {stop['client_name']}  {pmark}")
            assigned_count += 1

    lines.append(f"\n{'─' * 40}")
    if unassigned:
        lines.append(f"Unassigned deliveries ({len(unassigned)}):")
        for u in unassigned:
            lines.append(f"  {u['id']}  {u['client_name']}  ({u['zone']})")
    else:
        lines.append("Unassigned deliveries: (none)")

    lines.append(f"\n{'─' * 40}")
    lines.append("Warnings:")
    if WARNINGS:
        for i, w in enumerate(WARNINGS, 1):
            lines.append(f"  {i}. {w}")
    else:
        lines.append("  (none)")

    lines.append(f"\n{'─' * 40}")
    lines.append(f"Totals: {assigned_count} assigned / {len(unassigned)} unassigned")
    lines.append(f"Warnings: {len(WARNINGS)}")

    with (OUT / "summary.txt").open("w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def export_routes_json(routes: list[dict], unassigned: list[dict]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    vehicles_out = []
    for i, route in enumerate(routes):
        rs = route.get("route_stops", [])
        if not rs:
            continue
        drv = route["driver"]
        v = route["vehicle"]

        polyline = [[DEPOT["lat"], DEPOT["lon"]]]
        for stop in rs:
            polyline.append([stop["lat"], stop["lon"]])
        polyline.append([DEPOT["lat"], DEPOT["lon"]])

        try:
            ors_poly = fetch_ors_polyline(polyline, route["vehicle_id"])
            if ors_poly is not None:
                polyline = ors_poly
        except Exception:
            pass

        vehicles_out.append({
            "vehicle_id": route["vehicle_id"],
            "vehicle_type": v["type"],
            "driver_name": drv["name"] if drv else "—",
            "color": VEHICLE_COLORS[i % len(VEHICLE_COLORS)],
            "refrigerated": v["refrigerated"],
            "total_minutes": route["total_minutes"],
            "stops": rs,
            "polyline": polyline,
        })

    unassigned_out = []
    for u in unassigned:
        reason = ""
        for w in WARNINGS:
            if u["id"] in w:
                reason = w
                break
        unassigned_out.append({
            "delivery_id": u["id"],
            "client_name": u["client_name"],
            "zone": u["zone"],
            "reason": reason,
            "lat": u["lat"],
            "lon": u["lon"],
        })

    data = {
        "depot": DEPOT,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "vehicles": vehicles_out,
        "unassigned": unassigned_out,
        "warnings": WARNINGS,
    }

    with (OUT / "routes.json").open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def fetch_ors_polyline(coords: list[list[float]], vehicle_id: str = "") -> list[list[float]] | None:
    ors_key = os.environ.get("ORS_API_KEY")
    if not ors_key:
        return None
    try:
        import requests  # type: ignore
    except ImportError:
        return None

    ors_coords = [[lon, lat] for lat, lon in coords]
    url = "https://api.openrouteservice.org/v2/directions/driving-car/geojson"
    headers = {"Authorization": ors_key, "Content-Type": "application/json"}
    body = {"coordinates": ors_coords}

    try:
        resp = requests.post(url, json=body, headers=headers, timeout=10)
    except Exception as e:
        warn(f"ORS API failure for vehicle {vehicle_id}: {e}")
        return None

    if resp.status_code != 200:
        warn(f"ORS API failure for vehicle {vehicle_id}: HTTP {resp.status_code}")
        return None

    try:
        geom = resp.json()["features"][0]["geometry"]["coordinates"]
    except Exception as e:
        warn(f"ORS API failure for vehicle {vehicle_id}: bad response — {e}")
        return None

    return [[lat, lon] for lon, lat in geom]


def main() -> None:
    load_env_file()
    print("Medical delivery planner — loading data...")
    routes, unassigned = assign()
    times = load_travel_times()
    compute_route_timing(routes, times)

    print("Exporting output/plan.csv ...")
    export_plan_csv(routes, unassigned)
    print("Exporting output/summary.txt ...")
    export_summary_txt(routes, unassigned)
    print("Exporting output/routes.json ...")
    export_routes_json(routes, unassigned)

    assigned_count = sum(len(r.get("route_stops", [])) for r in routes)
    print(f"Done. {assigned_count} deliveries assigned, {len(unassigned)} unassigned, {len(WARNINGS)} warnings.")
    if WARNINGS:
        print("(see stderr or summary.txt for warning details)", file=sys.stderr)


if __name__ == "__main__":
    main()
