"""Build Kivy 3 Android wheels carrying a Kivy checkout's audio providers.

Takes the newest published Android wheels and overlays the checkout's
``kivy/core/audio_output/*.py`` (only those: other Python files may depend
on compiled code newer than the wheels). Only sound while the checkout
changes no compiled audio code since the wheels were built; check with
``git log --since=2026-11-07 -- kivy/core/audio_output/audio_sdl3.pyx``.
For ``.pyx`` changes build real wheels (kivyforge's kivy-dev-build guide).

    python make_wheels.py PATH_TO_KIVY_CHECKOUT
"""

import base64
import csv
import hashlib
import io
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

BASE = (
    "https://github.com/ElliotGarbus/kivy-mobile-wheels/releases/download/"
    "kivy-android-3.0.0.dev202611071844/"
)
WHEELS = {
    "kivy-3.0.0.dev202611071844-cp314-cp314-android_24_arm64_v8a.whl":
        "46d0a16d58ce748c2bb85f3de99b7218506d7db58631a13a51feec03a2514e6f",
    "kivy-3.0.0.dev202611071844-cp314-cp314-android_24_x86_64.whl":
        "2b83d34f502a21ab18cbeee9acb451b2d9cb92f37c614d5170b8363a4103f100",
}
HERE = Path(__file__).parent
OVERLAY = "kivy/core/audio_output/*.py"


def tracked_sources(checkout):
    out = subprocess.run(
        ["git", "-C", str(checkout), "ls-files", OVERLAY],
        check=True, capture_output=True, text=True).stdout
    return sorted(out.split())


def fetch(name, sha256):
    # Not under wheels/: find_links would see two wheels with one name.
    cache = HERE / "base-wheels" / name
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(BASE + name) as response:
            cache.write_bytes(response.read())
    data = cache.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise SystemExit("{}: hash mismatch".format(name))
    return data


def record_hash(data):
    digest = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def overlay(data, checkout):
    source = zipfile.ZipFile(io.BytesIO(data))
    files = {info.filename: source.read(info) for info in source.infolist()}
    record_name = next(n for n in files if n.endswith(".dist-info/RECORD"))
    changed = []
    for rel in tracked_sources(checkout):
        # The checkout may use CRLF line endings; the wheels use LF.
        new = (checkout / rel).read_bytes().replace(b"\r\n", b"\n")
        if files.get(rel) != new:
            changed.append(rel if rel in files else rel + " (new)")
            files[rel] = new

    rows = [
        (name, record_hash(content), str(len(content)))
        for name, content in files.items() if name != record_name
    ]
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows + [(record_name, "", "")])
    files[record_name] = out.getvalue().encode()

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for name, content in files.items():
            target.writestr(name, content)
    return buffer.getvalue(), changed


def main():
    checkout = Path(sys.argv[1]).resolve()
    (HERE / "wheels").mkdir(exist_ok=True)
    for name, sha256 in WHEELS.items():
        patched, changed = overlay(fetch(name, sha256), checkout)
        (HERE / "wheels" / name).write_bytes(patched)
        print("{}: {} files overlaid".format(name, len(changed)))
    for rel in changed:
        print("  " + rel)


if __name__ == "__main__":
    main()
