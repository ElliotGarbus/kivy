"""Run Kivy's test suite once per GL backend and summarise the outcomes.

Usage: runtests.py <label> <python.exe> <kivy checkout> <out dir>
                   [--backends a,b] [VAR=value ...]

Writes <out>/<label>/<backend>/tests.xml (JUnit) and tests.log, plus
<out>/<label>/tests_summary.json with counts and the failing test ids.
"""
import glob
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

BACKENDS = ["glew", "sdl3", "angle_sdl3"]


def parse_junit(path):
    counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    bad = []
    root = ET.parse(path).getroot()
    for case in root.iter("testcase"):
        test_id = "{}::{}".format(case.get("classname"), case.get("name"))
        if case.find("failure") is not None:
            counts["failed"] += 1
            bad.append(test_id)
        elif case.find("error") is not None:
            counts["error"] += 1
            bad.append(test_id)
        elif case.find("skipped") is not None:
            counts["skipped"] += 1
        else:
            counts["passed"] += 1
    return counts, sorted(bad)


def main():
    label, python = sys.argv[1:3]
    checkout, out = map(os.path.abspath, sys.argv[3:5])
    rest = sys.argv[5:]
    backends = BACKENDS
    extra = {}
    i = 0
    while i < len(rest):
        if rest[i] == "--backends":
            backends = rest[i + 1].split(",")
            i += 2
            continue
        key, value = rest[i].split("=", 1)
        extra[key] = value
        i += 1

    summary = {}
    for backend in backends:
        dest = os.path.join(out, label, backend)
        os.makedirs(dest, exist_ok=True)
        xml = os.path.join(dest, "tests.xml")
        log = os.path.join(dest, "tests.log")
        env = dict(os.environ)
        env.pop("KIVY_NO_CONSOLELOG", None)
        env.update(extra)
        env.update({"KIVY_GL_BACKEND": backend, "KIVY_NO_ARGS": "1"})
        # An unbuilt checkout (CI installs a wheel): test the installed copy.
        if glob.glob(os.path.join(checkout, "kivy", "_event*.pyd")):
            env["PYTHONPATH"] = checkout
            target = [os.path.join(checkout, "kivy", "tests")]
        else:
            target = ["--pyargs", "kivy.tests"]
        cmd = [python, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
               "--timeout=400", "--junitxml", xml] + target
        start = time.perf_counter()
        with open(log, "w", encoding="utf-8", errors="replace") as fh:
            try:
                # Not cwd=checkout: "python -m" would import its source kivy.
                proc = subprocess.run(cmd, cwd=dest, env=env, stdout=fh,
                                      stderr=subprocess.STDOUT,
                                      timeout=60 * 60)
                code = proc.returncode
            except subprocess.TimeoutExpired:
                code = "timeout"
        result = {"exit": code,
                  "seconds": round(time.perf_counter() - start, 1)}
        if os.path.exists(xml):
            result["counts"], result["bad"] = parse_junit(xml)
        summary[backend] = result
        print(label, backend, result.get("counts"), "exit", code,
              "{}s".format(result["seconds"]), flush=True)
        for test_id in result.get("bad", []):
            print("   ", test_id, flush=True)

    with open(os.path.join(out, label, "tests_summary.json"), "w") as fh:
        json.dump(summary, fh, indent=2)


if __name__ == "__main__":
    main()
