#!/usr/bin/env python3
"""Turn the raw scan into the site's weekend fares file.

Usage: make_fares.py AREAS_JSON RAW_SCAN_JSON_OR_DIR OUT_FARES_JSON [PREVIOUS_FARES_JSON]
Areas missing from the new scan keep their previous weekends (re-dated), so one failed job never empties them.

For each area and each weekend (Thursday index w from first_thu) it keeps the cheapest nonstop round trip
per person, as compact arrays [price, origin, airport, out_day(0=Thu,1=Fri), out_time, out_airline,
back_day(3=Sun,4=Mon), back_time, back_airline], in up to four variants:
  s = out Thu after thu_after or Fri before fri_before, back Sunday
  m = same, back Sunday or Monday (kept only if cheaper than s)
  a = out any time Thu or Fri, back Sunday (kept only if cheaper than s)
  b = any time out, back Sunday or Monday (kept only if cheaper than s, m and a)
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
    for r in raw["results"]:
        for x in r.get("rows", []):
            hhmm = x["dep"][11:16]
            if r["dir"] == "out":
                outs[(x["from"], x["to"], r["date"])].append((x["price"], hhmm, x["airline"]))
            else:
                backs[(x["to"], x["from"], r["date"])].append((x["price"], hhmm, x["airline"]))

    def best_out(o, ap, thu, strict):
        c = [(p, 0, t, a) for p, t, a in outs.get((o, ap, str(thu)), [])
             if not strict or int(t[:2]) >= cfg["thu_after"]]
        c += [(p, 1, t, a) for p, t, a in outs.get((o, ap, str(thu + dt.timedelta(1))), [])
              if not strict or int(t[:2]) < cfg["fri_before"]]
        return min(c) if c else None

    def best_back(o, ap, day):
        c = backs.get((o, ap, str(day)), [])
        return min(c) if c else None

    fares = {}
    for area in cfg["areas"]:
        weeks = []
        for wi in range(cfg["weeks"]):
            thu = first_thu + dt.timedelta(7 * wi)
            best = {}
            for strict in (True, False):
                for o in cfg["origins"]:
                    for ap in area["airports"]:
                        bo = best_out(o, ap, thu, strict)
                        if not bo:
                            continue
                        for back_off in (3, 4):
                            bb = best_back(o, ap, thu + dt.timedelta(back_off))
                            if not bb:
                                continue
                            opt = [int(round(bo[0] + bb[0])), o, ap, bo[1], bo[2], bo[3], back_off, bb[1], bb[2]]
                            key = ("s" if strict else "a") + ("s" if back_off == 3 else "m")
                            if key not in best or opt[0] < best[key][0]:
                                best[key] = opt
            ss, sm, as_, am = (best.get(k) for k in ("ss", "sm", "as", "am"))

            def low(*xs):
                return min([x[0] for x in xs if x] or [10 ** 9])

            w = {"w": wi}
            if ss:
                w["s"] = ss
            if sm and sm[0] < low(ss):
                w["m"] = sm
            if as_ and as_[0] < low(ss):
                w["a"] = as_
            if am and am[0] < low(ss, sm, as_):
                w["b"] = am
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
