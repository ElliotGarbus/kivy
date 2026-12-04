"""One line per case of a w6_streams.py result (JSON): time to start, length,
seek(0) on a live stream, play() after stop, what a drop did, and the
on_error/on_eos events.

    python w6_gst_table.py RESULT.json
"""
import json
import sys


def fmt(name, c):
    parts = []
    for key, label in (("ms_to_moving", "moving ms"), ("length", "length"),
                       ("ms_to_moving_after_replay", "replay ms"),
                       ("pos_after_replay", "replay pos"),
                       ("s_from_drop", "s from drop"),
                       ("ms_to_moving_after_restore", "restore ms"),
                       ("s_to_error", "s to error")):
        if c.get(key) is not None:
            parts.append("%s %s" % (label, c[key]))
    if "pos_before_seek" in c:
        parts.append("seek(0) %s->%s" % (c["pos_before_seek"],
                                         c["pos_0.5s_after_seek0"]))
    ends = ["%s %s%s" % (e["t"], e["event"],
                         ": " + e["detail"] if e["detail"] else "")
            for e in c["events"] if e["event"] in ("on_error", "on_eos")]
    return "%s: %s | %s" % (name, ", ".join(parts), " / ".join(ends))


result = json.load(open(sys.argv[1]))
print("platform", result["platform"], "providers", result["providers"])
for name, case in result["cases"].items():
    print(fmt(name, case))
