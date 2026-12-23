#!/usr/bin/env python3
"""Send cheap-weekend alerts after a fare refresh.

Usage: notify.py FARES_JSON SITES_JSON
Env: FIREBASE_SA (service account JSON), VAPID_PRIVATE_PEM (PEM text). Optional DRY_RUN=1.
Each device doc in Firestore `subs/{id}` has alerts {AREA: max_price}, mon, any, sub (push subscription JSON).
A weekend is announced once, and again only if it gets cheaper (tracked in `sent/{id}`).
"""
import datetime as dt
import json
import os
import sys
import tempfile

import requests
from google.auth.transport.requests import Request
from google.oauth2 import service_account
from pywebpush import WebPushException, webpush

SITE = "https://randyrtorres.github.io/fly-and-camp/"
AP = {"FLL": "Ft. Lauderdale", "SFB": "Sanford", "MCO": "Orlando", "PBI": "Palm Beach", "VRB": "Vero Beach", "MLB": "Melbourne"}


def main():
    fares = json.load(open(sys.argv[1]))
    names = {a["code"]: a["name"] for a in json.load(open(sys.argv[2]))["areas"]}
    dry = os.environ.get("DRY_RUN") == "1"
    sa = json.loads(os.environ["FIREBASE_SA"])
    creds = service_account.Credentials.from_service_account_info(sa, scopes=["https://www.googleapis.com/auth/datastore"])
    creds.refresh(Request())
    H = {"Authorization": "Bearer " + creds.token}
    base = f"https://firestore.googleapis.com/v1/projects/{sa['project_id']}/databases/(default)/documents"
    pem = tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False)
    pem.write(os.environ["VAPID_PRIVATE_PEM"])
    pem.close()

    docs, token = [], None
    while True:
        r = requests.get(base + "/subs", headers=H, params={"pageSize": 300, **({"pageToken": token} if token else {})}, timeout=30)
        r.raise_for_status()
        j = r.json()
        docs += j.get("documents", [])
        token = j.get("nextPageToken")
        if not token:
            break
    thu0 = dt.date.fromisoformat(fares["thu0"])
    today = dt.datetime.now(dt.timezone.utc).date()
    sent_n = 0
    for doc in docs:
        sid = doc["name"].rsplit("/", 1)[1]
        f = doc.get("fields", {})
        try:
            sub = json.loads(f["sub"]["stringValue"])
        except Exception:
            continue
        alerts = {k: int(v.get("integerValue", 0)) for k, v in f.get("alerts", {}).get("mapValue", {}).get("fields", {}).items()}
        if not alerts:
            continue
        mon = f.get("mon", {}).get("booleanValue", False)
        any_ = f.get("any", {}).get("booleanValue", False)
        sr = requests.get(f"{base}/sent/{sid}", headers=H, timeout=30)
        sent = {}
        if sr.ok:
            sent = {k: int(v.get("integerValue", 0)) for k, v in sr.json().get("fields", {}).get("deals", {}).get("mapValue", {}).get("fields", {}).items()}
        deals = []
        for area, cap in alerts.items():
            for w in fares["fares"].get(area, []):
                keys = ["s03", "s13"] + (["s04", "s14"] if mon else []) + ((["a03", "a13"] + (["a04", "a14"] if mon else [])) if any_ else [])
                opts = [w[k] for k in keys if w.get(k)]
                if not opts:
                    continue
                o = min(opts, key=lambda x: x[0])
                thu = thu0 + dt.timedelta(7 * w["w"])
                if o[0] > cap or thu < today:
                    continue
                key = f"{area}_{thu.isoformat()}"
                if key in sent and sent[key] <= o[0]:
                    continue
                deals.append((o[0] / cap, o[0], area, thu, o, key))
        # forget weekends that are over
        sent = {k: v for k, v in sent.items() if k.rsplit("_", 1)[1] >= today.isoformat()}
        if not deals:
            continue
        deals.sort()
        _, price, area, thu, o, key = deals[0]
        out_day = thu + dt.timedelta(o[3])
        back_day = thu + dt.timedelta(o[6])
        more = len(deals) - 1
        h, m = map(int, o[4].split(":"))
        t12 = f"{h % 12 or 12}{':%02d' % m if m else ''} {'pm' if h >= 12 else 'am'}"
        body = f"Leave {out_day:%a %b} {out_day.day} at {t12} from {AP.get(o[1], o[1])}, back {back_day:%a %b} {back_day.day}."
        if more:
            body += f" Plus {more} more cheap weekend{'s' if more > 1 else ''}."
        payload = {"title": f"{names.get(area, area)} weekend for ${price}", "body": body, "url": f"./#area/{area}", "tag": f"fc-{area}"}
        print(f"{sid[:8]}: {payload['title']} | {body}")
        if dry:
            continue
        try:
            webpush(subscription_info=sub, data=json.dumps(payload), vapid_private_key=pem.name,
                    vapid_claims={"sub": SITE}, ttl=86400)
            sent_n += 1
        except WebPushException as e:
            code = getattr(e.response, "status_code", None)
            print(f"  push failed ({code})")
            if code in (404, 410):  # the device unsubscribed: forget it
                requests.delete(f"{base}/subs/{sid}", headers=H, timeout=30)
                requests.delete(f"{base}/sent/{sid}", headers=H, timeout=30)
            continue
        for d in deals:
            sent[d[5]] = d[1]
        body_fields = {"deals": {"mapValue": {"fields": {k: {"integerValue": str(v)} for k, v in sent.items()}}}}
        requests.patch(f"{base}/sent/{sid}", headers=H, json={"fields": body_fields}, timeout=30).raise_for_status()
    os.unlink(pem.name)
    print(f"{len(docs)} devices, {sent_n} alerts sent")


if __name__ == "__main__":
    main()
