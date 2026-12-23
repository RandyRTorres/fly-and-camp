#!/usr/bin/env python3
"""Turn the raw scan into the site's weekend fares file.

Usage: make_fares.py AREAS_JSON RAW_SCAN_JSON_OR_DIR OUT_FARES_JSON [PREVIOUS_FARES_JSON]
Areas missing from the new scan keep their previous weekends (re-dated), so one failed job never empties them.

For each area and each weekend (Thursday index w from first_thu) it keeps the cheapest nonstop round trip
per person for every combination of: preferred departure time or any time (s/a), out Thursday or Friday
(0/1) and back Sunday or Monday (3/4). Key examples: "s03" = Thursday night out, Sunday back.
Each value is [price, origin, airport, out_day, out_time, out_airline, back_day, back_time, back_airline].
Any-time options are kept only when cheaper than the preferred-time one for the same days.
"""
import datetime as dt
import glob
import json
import os
import sys
from collections import defaultdict


def main():
    cfg = json.load(open(sys.argv[1]))
    src = sys.argv[2]
    files = sorted(glob.glob(os.path.join(src, "*.json"))) if os.path.isdir(src) else [src]
    raw = {"first_thu": None, "results": []}
    for f in files:
        try:
            r = json.load(open(f))
        except Exception:
            continue
        raw["first_thu"] = raw["first_thu"] or r["first_thu"]
        raw["results"] += r["results"]
    if not raw["first_thu"]:
        print("no scan results: keeping the old prices")
        sys.exit(2)
    out_path = sys.argv[3]
    prev = None
    if len(sys.argv) > 4 and os.path.exists(sys.argv[4]):
        try:
            prev = json.load(open(sys.argv[4]))
        except Exception:
            prev = None
    first_thu = dt.date.fromisoformat(raw["first_thu"])
    outs, backs = defaultdict(list), defaultdict(list)
    # which (airport, direction, date) lookups actually succeeded; older scans did not record it
    covered, tracked = set(), False
    for r in raw["results"]:
        if "airports" in r:
            tracked = True
            if r.get("ok"):
                for ap in r["airports"]:
                    covered.add((ap, r["dir"], r["date"]))
    for r in raw["results"]:
        for x in r.get("rows", []):
            hhmm = x["dep"][11:16]
            if r["dir"] == "out":
                outs[(x["from"], x["to"], r["date"])].append((x["price"], hhmm, x["airline"]))
            else:
                backs[(x["to"], x["from"], r["date"])].append((x["price"], hhmm, x["airline"]))

    def best_out_day(o, ap, thu, od, strict):
        day = thu + dt.timedelta(od)
        ok = (lambda h: h >= cfg["thu_after"]) if od == 0 else (lambda h: h < cfg["fri_before"])
        c = [(p, t, a) for p, t, a in outs.get((o, ap, str(day)), []) if not strict or ok(int(t[:2]))]
        return min(c) if c else None

    def best_back(o, ap, day):
        c = backs.get((o, ap, str(day)), [])
        return min(c) if c else None

    prev_weeks = {}
    if prev:
        shift = (dt.date.fromisoformat(prev["thu0"]) - first_thu).days // 7
        for code, ws in prev.get("fares", {}).items():
            prev_weeks[code] = {w["w"] + shift: dict(w, w=w["w"] + shift) for w in ws if 0 <= w["w"] + shift < cfg["weeks"]}
    fares = {}
    for area in cfg["areas"]:
        weeks = []
        for wi in range(cfg["weeks"]):
            thu = first_thu + dt.timedelta(7 * wi)
            best = {}
            for strict in (True, False):
                for o in cfg["origins"]:
                    for ap in area["airports"]:
                        for od in (0, 1):
                            bo = best_out_day(o, ap, thu, od, strict)
                            if not bo:
                                continue
                            for back_off in (3, 4):
                                bb = best_back(o, ap, thu + dt.timedelta(back_off))
                                if not bb:
                                    continue
                                opt = [int(round(bo[0] + bb[0])), o, ap, od, bo[1], bo[2], back_off, bb[1], bb[2]]
                                key = ("s" if strict else "a") + f"{od}{back_off}"
                                if key not in best or opt[0] < best[key][0]:
                                    best[key] = opt
            w = {"w": wi}
            days = {"out": [thu, thu + dt.timedelta(1)], "back": [thu + dt.timedelta(3), thu + dt.timedelta(4)]}
            seen = not tracked or all(any((ap, d, str(day)) in covered for ap in area["airports"]) for d in days for day in days[d])
            if not seen and prev_weeks.get(area["code"], {}).get(wi):
                weeks.append(prev_weeks[area["code"]][wi])  # this weekend wasn't scanned this time: keep the last prices
                continue
            for key, opt in best.items():
                if key[0] == "a" and ("s" + key[1:]) in best and best["s" + key[1:]][0] <= opt[0]:
                    continue  # the any-time choice is no cheaper than the preferred-time one
                w[key] = opt
            if len(w) > 1:
                weeks.append(w)
        if weeks:
            fares[area["code"]] = weeks
        elif prev and area["code"] in prev.get("fares", {}):
            shift = (dt.date.fromisoformat(prev["thu0"]) - first_thu).days // 7
            old = [dict(w, w=w["w"] + shift) for w in prev["fares"][area["code"]] if 0 <= w["w"] + shift < cfg["weeks"]]
            if old:
                fares[area["code"]] = old
                print("kept previous prices for", area["code"])
    if len(fares) < len(cfg["areas"]) * 0.5:
        print(f"only {len(fares)} areas have fares: keeping the old prices")
        sys.exit(2)
    data = {"updated": dt.datetime.now(dt.timezone.utc).replace(microsecond=0, tzinfo=None).isoformat() + "Z", "thu0": str(first_thu),
            "weeks": cfg["weeks"], "fares": fares}
    json.dump(data, open(out_path, "w"), separators=(",", ":"))
    print(f"wrote {out_path}: {len(fares)} areas")


if __name__ == "__main__":
    main()
