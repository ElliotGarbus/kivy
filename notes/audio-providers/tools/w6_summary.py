"""Prints the main fields of a w6_streams.py result, one case per block.

    python w6_summary.py RESULT.json
"""
import json
import sys

SKIP = {"url", "transitions", "pos_trace", "pos_trace_after_restore"}

data = json.load(open(sys.argv[1]))
print("providers:", data["providers"])
for name, row in data["cases"].items():
    print("==", name, row["url"])
    events = ["%s %s%s" % (e["t"], e["event"],
                           ": " + e["detail"] if e["detail"] else "")
              for e in row["events"]]
    print("   events:", "; ".join(events))
    for key, value in row.items():
        if key not in SKIP and key != "events":
            print("   %s: %s" % (key, value))
    for key in ("pos_trace", "pos_trace_after_restore"):
        if row.get(key):
            print("   %s: %s" % (key, " ".join(
                "%s:%s" % (t, p) for t, p in row[key])))
