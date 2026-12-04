"""Print one block per SP8 row from run_sp8.sh's results.

    python sp8_summary.py results/<SERIAL>-sp8
"""

import json
import sys
from pathlib import Path


def background(row):
    trace, beats = row["trace"], row["beats"]
    lifecycle = dict((name, t) for name, t in row["lifecycle"])
    paused, resumed = lifecycle.get("on_pause"), lifecycle.get("on_resume")
    before = [s for s in trace if paused and s[0] <= paused]
    after = [s for s in trace if resumed and s[0] >= resumed]
    inside = [s for s in trace if paused and resumed
              and paused < s[0] < resumed]
    beat_gap = max(b - a for a, b in zip(beats, beats[1:]))
    print("background {} (block hint {}): out {:.1f} s".format(
        row["provider"], row["block_hint"], resumed - paused))
    print("  events", [(e[0], e[1]) for e in row["events"]])
    print("  Clock samples while out: {}; position {} before, {} after "
          "(states {})".format(
              len(inside), before[-1][2] if before else None,
              after[0][2] if after else None,
              sorted({s[1] for s in trace})))
    print("  thread: {} beats, largest gap {:.2f} s".format(
        len(beats), beat_gap))


def count(row):
    print("count {} loop={}: loaded {}, playing {}, {} on_error, {} s".format(
        row["provider"], row["loop"], row["loaded"], row["playing"],
        row["n_errors"], row["seconds"]))
    if row["failure"]:
        print("  first failure", row["failure"])


def main():
    for path in sorted(Path(sys.argv[1]).glob("*.json")):
        print("==", path.name)
        for row in json.loads(path.read_text()):
            (count if row["item"] == "count" else background)(row)


if __name__ == "__main__":
    main()
