# The site's own record of OPW river flows (discharge) on and into the Shannon navigation, kept under archive/flow/.
# No AI in the loop. Run by GitHub Actions (.github/workflows/flows.yml). Companion to tools/archive_gauges.py,
# which keeps the levels; this script never touches the level files.
#
#   archive_flows.py log   <flow dir>   Append every 15-minute OPW flow of the last month that the log doesn't hold
#                                       yet to <flow dir>/log/YYYY-MM.csv. Written as first seen, never rewritten.
#   archive_flows.py daily <flow dir>   Rebuild the daily history from the start of each station's published flow
#                                       record: flows_daily.csv (daily mean, one column per station),
#                                       flows_daily_long.csv (min, max, mean, quality codes) and stations.csv.
#
# Source: OPW Hydro-Data (waterlevel.ie/hydro-data), CC BY 4.0. Flows in cubic metres per second (OPW "cumec"),
# exactly as OPW publish them. Nothing is computed or filled in: where OPW leave the daily mean blank, it stays blank.
import csv, json, os, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta

BASE = "https://waterlevel.ie/hydro-data/data/internet"
UA = {"User-Agent": "shannon-chart-depth archive (github.com/gettierswhole)"}
# station no, short id (column name), name, river, where it joins. Upstream first.
# Stations OPW do not publish a flow for are reported in stations.csv as has_flow = no, and skipped.
STATIONS = [
    ("26085", "jamestown", "Jamestown", "Shannon", "main river, above Lough Ree"),
    ("26019", "mullagh", "Mullagh", "Camlin", "joins at Tarmonbarry / Cloondara"),
    ("26021", "ballymahon", "Ballymahon", "Inny", "into Lough Ree"),
    ("26027", "athlone", "Athlone", "Shannon", "main river, below Athlone weir"),
    ("26005", "derrycahill", "Derrycahill", "Suck", "joins below Shannonbridge"),
    ("26007", "bellagill", "Bellagill", "Suck", "joins below Shannonbridge"),
    ("26354", "ballinasloe_town", "Ballinasloe Town", "Suck", "joins below Shannonbridge"),
    ("25006", "ferbane", "Ferbane", "Brosna", "joins above Banagher"),
    ("25017", "banagher", "Banagher", "Shannon", "main river, Banagher"),
    ("25021", "croghan", "Croghan", "Little Brosna", "joins below Victoria Lock"),
    ("25029", "clarianna", "Clarianna", "Nenagh", "into Lough Derg"),
    ("25030", "scarriff", "Scarriff", "Graney", "into Lough Derg"),
]
DAY_SERIES = {"WEB.Day.Min": "min", "WEB.Day.Max": "max", "WEB.Day.Mean": "mean"}
MAX_FLOW = 2000.0   # m3/s. A sanity limit only: a value above this, or below zero, is not stored.


def get_json(url, tries=3):
    err = None
    for i in range(tries):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
        except Exception as e:
            err = e
        time.sleep(5 * (i + 1))
    raise err


def q_file(no, name):
    """OPW's flow file for a station: a list of series objects, or None if OPW publish no flow there."""
    j = get_json(f"{BASE}/stations/0/{no}/Q/{name}.json")
    return j if isinstance(j, list) and j else None


def ok_value(v, q):
    if v is None or (q is not None and int(q) < 0):
        return False
    return 0 <= float(v) <= MAX_FLOW


def iso(d): return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cmd_log(out):
    logdir = os.path.join(out, "log")
    os.makedirs(logdir, exist_ok=True)
    now = datetime.now(timezone.utc)
    have, files = set(), {}
    for m in {(now - timedelta(days=d)).strftime("%Y-%m") for d in (0, 35)}:
        p = os.path.join(logdir, m + ".csv")
        files[m] = p
        if os.path.exists(p):
            with open(p, newline="") as f:
                for r in csv.DictReader(f):
                    have.add((r["station_no"], r["time_utc"]))
    new, report, failed = {}, [], 0
    for no, sid, name, *_ in STATIONS:
        try:
            j = q_file(no, "month")
        except Exception as e:
            report.append(f"{no} {name}: unavailable ({e})"); failed += 1; continue
        if not j:
            report.append(f"{no} {name}: no flow published"); continue
        n = bad = 0
        for r in j[0].get("data") or []:
            if len(r) < 2:
                continue
            q = r[2] if len(r) > 2 else None
            if r[1] is None:
                continue
            if not ok_value(r[1], q):
                bad += 1; continue
            t = r[0].replace(".000Z", "Z")
            if (no, t) in have or t[:7] not in files:
                continue
            new.setdefault(t[:7], []).append([t, no, sid, r[1], q if q is not None else "", iso(now)])
            have.add((no, t)); n += 1
        report.append(f"{no} {name}: {n} new" + (f", {bad} refused" if bad else ""))
    cols = ["time_utc", "station_no", "station", "flow_m3s", "quality", "logged_utc"]
    for m, rows in new.items():
        p = files[m]
        exists = os.path.exists(p)
        rows.sort(key=lambda r: (r[0], r[1]))
        with open(p, "a", newline="") as f:
            w = csv.writer(f)
            if not exists:
                w.writerow(cols)
            w.writerows(rows)
    print("\n".join(report))
    if failed == len(STATIONS):
        sys.exit("OPW could not be reached for any station")


def cmd_daily(out):
    os.makedirs(out, exist_ok=True)
    listed = set()
    try:
        listed = {str(s.get("station_no")) for s in get_json(f"{BASE}/layers/30/index.json") or []}
    except Exception as e:
        print("flow station list unavailable:", e)
    by_station, stations_rows, failed = {}, [], 0
    for no, sid, name, river, joins in STATIONS:
        days = {}
        try:
            j = q_file(no, "year")
        except Exception as e:
            print(f"{no} {name}: unavailable ({e})"); j = None; failed += 1
        for s in j or []:
            stat = DAY_SERIES.get(s.get("ts_shortname"))
            if not stat:
                continue
            for r in s.get("data") or []:
                if len(r) < 2:
                    continue
                q = r[2] if len(r) > 2 else None
                if not ok_value(r[1], q):
                    continue
                d = days.setdefault(r[0][:10], {})
                d[stat], d[stat + "_q"] = r[1], q
        by_station[no] = days
        ds = sorted(days)
        stations_rows.append([no, sid, name, river, joins, "yes" if j else "no",
                              "yes" if no in listed else ("no" if listed else ""),
                              ds[0] if ds else "", ds[-1] if ds else "",
                              sum(1 for d in ds if "mean" in days[d]), len(ds)])
        print(f"{no} {name}: {len(ds)} days" + (f" from {ds[0]}" if ds else "") + ("" if j else " (no flow published)"))
    if failed:
        sys.exit(f"{failed} station(s) could not be read: nothing rewritten, so no history is lost")
    all_days = sorted({d for v in by_station.values() for d in v})
    with open(os.path.join(out, "flows_daily.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date"] + [sid + "_mean_m3s" for _, sid, *_ in STATIONS])
        for d in all_days:
            w.writerow([d] + [by_station[no].get(d, {}).get("mean", "") for no, *_ in STATIONS])
    with open(os.path.join(out, "flows_daily_long.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "station_no", "station", "min_m3s", "max_m3s", "mean_m3s", "min_q", "max_q", "mean_q"])
        for no, sid, *_ in STATIONS:
            for d in sorted(by_station[no]):
                v = by_station[no][d]
                w.writerow([d, no, sid] + [v.get(k, "") for k in ("min", "max", "mean")]
                           + ["" if v.get(k) is None else v.get(k) for k in ("min_q", "max_q", "mean_q")])
    with open(os.path.join(out, "stations.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["station_no", "station", "name", "river", "joins", "has_flow", "in_opw_flow_list",
                    "first_day", "last_day", "days_with_mean", "days_with_any"])
        w.writerows(stations_rows)
    print(f"{len(all_days)} days")


if __name__ == "__main__":
    mode, out = sys.argv[1], sys.argv[2]
    {"log": cmd_log, "daily": cmd_daily}[mode](out)
