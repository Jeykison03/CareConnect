"""Check a running deployment from the outside, like a user would.

    DEMO_PASSWORD=... python backend/scripts/smoke_test.py http://localhost:8080

Uses only the standard library. Needs the synthetic demo data. It reads and is refused; it changes no records.
"""

import json
import os
import sys
import urllib.error
import urllib.request

base = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080").rstrip("/")
password = os.environ["DEMO_PASSWORD"]
failures = 0


def call(path, token=None, body=None):
    request = urllib.request.Request(base + path, data=json.dumps(body).encode() if body else None)  # noqa: S310
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310
            text = response.read().decode()
            return response.status, json.loads(text) if "json" in response.headers["Content-Type"] else text
    except urllib.error.HTTPError as error:
        return error.code, None


def check(name, passed):
    global failures
    failures += not passed
    print(("PASS  " if passed else "FAIL  ") + name)


check("web page loads", "CareConnect" in str(call("/login")[1]))
check("API is healthy", call("/api/health")[1] == {"status": "ok"})
check("API documentation is not public here", call("/api/docs")[0] == 404)

tokens = {}
for role in ("admin", "doctor", "nurse", "patient"):
    status, session = call("/api/auth/login", body={"email": f"{role}@careconnect.test", "password": password})
    check(f"{role} can sign in", status == 200 and session["user"]["role"] == role)
    tokens[role] = session["access_token"] if session else None

if not all(tokens.values()):
    sys.exit("\nSign-in failed. Is the demo data loaded, and does DEMO_PASSWORD match it?")

check("no records without signing in", call("/api/patients")[0] == 401)
check("admin sees totals", call("/api/admin/stats", tokens["admin"])[1]["patients"] > 0)
check("admin cannot list clinical records", call("/api/patients", tokens["admin"])[0] == 403)
check("patient cannot open admin pages", call("/api/admin/users", tokens["patient"])[0] == 403)

own = {row["id"] for row in call("/api/patients?size=100", tokens["doctor"])[1]["items"]}
everyone = call("/api/admin/patients?size=100", tokens["admin"])[1]["items"]
stranger = next(row["id"] for row in everyone if row["id"] not in own)
check("doctor opens an assigned patient", call(f"/api/patients/{next(iter(own))}", tokens["doctor"])[0] == 200)
check("doctor cannot open an unassigned patient", call(f"/api/patients/{stranger}", tokens["doctor"])[0] == 404)
check("doctor cannot read their check-ins", call(f"/api/check-ins?patient_id={stranger}", tokens["doctor"])[0] == 404)
check("patient sees their own dashboard", call("/api/patients/me/dashboard", tokens["patient"])[0] == 200)

print("\nAll checks passed." if not failures else f"\n{failures} check(s) failed.")
sys.exit(bool(failures))
