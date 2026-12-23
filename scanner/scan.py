#!/usr/bin/env python3
"""Scan nonstop one-way fares between the South Florida airports and every area airport,
for the Thursdays, Fridays, Sundays and Mondays of the coming weeks (Google Flights data via `fli`).

Usage: scan.py AREAS_JSON OUT_JSON [workers] [group_index n_groups]
Writes a list of fetch results: {"dir": "out"|"back", "date": "YYYY-MM-DD", "ok": bool, "rows": [...]}.
Exits non-zero if too many fetches fail (so the site keeps its last good prices).
"""
import datetime as dt
import json
import os
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

FLI = os.environ.get("FLI", "fli")


PAUSE = (float(os.environ.get("SCAN_PAUSE_MIN", "1.5")), float(os.environ.get("SCAN_PAUSE_MAX", "4.0")))
STOP_AFTER = int(os.environ.get("SCAN_STOP_AFTER_FAILS", "8"))
state = {"fails_in_row": 0, "stopped": False}


def fetch(origins, dests, date):
    err = ""
    for attempt in range(2):
        time.sleep(random.uniform(*PAUSE))  # be polite: Google blocks fast bursts
        try:
            p = subprocess.run([FLI, "flights", origins, dests, date, "-s", "0", "--format", "json"],
                               capture_output=True, text=True, timeout=150)
        except subprocess.TimeoutExpired:
            err = "timeout"
            continue
        try:
            d = json.loads(p.stdout)
        except Exception:
            d = None
        if d and d.get("success") is not False:
            rows = []
            for f in d.get("flights") or []:
                legs = f.get("legs") or (f.get("outbound") or {}).get("legs") or []
                if not legs or f.get("price") is None:
                    continue
                rows.append({"from": legs[0]["departure_airport"]["code"], "to": legs[-1]["arrival_airport"]["code"],
                             "airline": legs[0]["airline"]["code"], "dep": legs[0]["departure_time"],
                             "price": f.get("price")})
            return {"ok": True, "rows": rows}
        err = (p.stderr or "")[-300:]
        if "no flights" in err.lower():
            return {"ok": True, "rows": []}
        time.sleep(2 + attempt * 3)
    return {"ok": False, "rows": [], "error": err}


def main():
    cfg = json.load(open(sys.argv[1]))
    out_path = sys.argv[2]
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    origins = ",".join(cfg["origins"])
    airports = sorted({ap for a in cfg["areas"] for ap in a["airports"]})
    groups = [airports[i:i + 7] for i in range(0, len(airports), 7)]
    if len(sys.argv) > 5:  # scan only one slice of the airport groups (parallel GitHub jobs)
        gi, gn = int(sys.argv[4]), int(sys.argv[5])
        groups = [g for i, g in enumerate(groups) if i % gn == gi]
        print("airports:", " ".join(a for g in groups for a in g))
    today = dt.datetime.now(dt.timezone.utc).date()
    first_thu = today + dt.timedelta(days=(3 - today.weekday()) % 7 or 7)
    days = [first_thu + dt.timedelta(d) for d in range(cfg["weeks"] * 7)]
    outs = [d for d in days if d.weekday() in (3, 4)]
    backs = [d for d in days if d.weekday() in (6, 0)] + [first_thu + dt.timedelta(cfg["weeks"] * 7 + 3)]
    # nearest weekends first, so a scan cut short still covers the next weeks for every area
    tasks = [("out", origins, ",".join(g), str(d), g) for g in groups for d in outs]
    tasks += [("back", ",".join(g), origins, str(d), g) for g in groups for d in backs]
    tasks.sort(key=lambda t: (t[3], t[0], t[2]))
    budget = float(os.environ.get("SCAN_BUDGET_S", "4800"))
    t0 = time.time()

    def run(t):
        direction, o, de, date, g = t
        if state["stopped"] or time.time() - t0 > budget:
            return {"dir": direction, "date": date, "airports": g, "ok": False, "skipped": True, "rows": []}
        r = {"dir": direction, "date": date, "airports": g, **fetch(o, de, date)}
        state["fails_in_row"] = 0 if r["ok"] else state["fails_in_row"] + 1
        if state["fails_in_row"] >= STOP_AFTER and not state["stopped"]:
            state["stopped"] = True
            print(f"{STOP_AFTER} lookups failed in a row: Google is pushing back, stopping this scan", flush=True)
        return r

    def save(results):
        tmp = out_path + ".tmp"
        json.dump({"first_thu": str(first_thu), "results": results}, open(tmp, "w"))
        os.replace(tmp, out_path)

    results = []
    with ThreadPoolExecutor(workers) as ex:
        for i, r in enumerate(ex.map(run, tasks), 1):
            results.append(r)
            if i % 50 == 0:
                save(results)
            if i % 100 == 0:
                print(f"{i}/{len(tasks)} fetched in {time.time() - t0:.0f}s", flush=True)
    save(results)
    tried = [r for r in results if not r.get("skipped")]
    failed = sum(1 for r in tried if not r["ok"])
    priced = sum(1 for r in tried if r["rows"])
    print(f"done: {len(tried)} of {len(results)} fetches tried, {priced} with flights, {failed} failed, {time.time() - t0:.0f}s")
    if state["stopped"] or not tried or failed > len(tried) * 0.2 or priced < len(tried) * 0.3:
        print("too many failures or too few flights: keeping the old prices")
        sys.exit(2)


if __name__ == "__main__":
    main()
