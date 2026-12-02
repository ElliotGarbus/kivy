"""Build Kivy 3 Android wheels carrying a Kivy checkout's audio providers.

Takes the newest published Android wheels and overlays the checkout's
``kivy/core/audio_output/*.py`` and ``kivy/core/__init__.py`` (only those:
other Python files may depend on compiled code newer than the wheels). Only
sound while the checkout changes no compiled audio code since the wheels were
built; check with ``git log --since=2026-11-07 --
kivy/core/audio_output/audio_sdl3.pyx``.

For ``.pyx`` changes, build real wheels with kivy-mobile-wheels'
``build-android`` workflow (``kivy-3.0-sdl3``, publish off) on a branch whose
``[android.kivy]`` pin names the commit, and pass the downloaded artifacts'
folder as ``--base``. Without a checkout they are used as they are. Either
way, pyproject.toml's ``kivy==`` pin is set to the wheels' version.

    python make_wheels.py [--base WHEEL_DIR] [PATH_TO_KIVY_CHECKOUT]
"""

import argparse
import base64
import csv
import hashlib
import io
import re
import subprocess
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
# kivy/core/__init__.py: S1 changes load_with_provider_selection there.
OVERLAY = ("kivy/core/audio_output/*.py", "kivy/core/__init__.py")


def tracked_sources(checkout):
    out = subprocess.run(
        ["git", "-C", str(checkout), "ls-files", *OVERLAY],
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


def pin_version(version):
    path = HERE / "pyproject.toml"
    text = path.read_text()
    new = re.sub(r'"kivy==[^"]+"', '"kivy=={}"'.format(version), text, count=1)
    path.write_text(new)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("checkout", nargs="?", type=Path)
    parser.add_argument("--base", type=Path)
    args = parser.parse_args()
    if args.base:
        bases = {p.name: p.read_bytes()
                 for p in sorted(args.base.rglob("kivy-*.whl"))}
        if not bases:
            raise SystemExit("no kivy-*.whl under {}".format(args.base))
    else:
        bases = {name: fetch(name, sha256) for name, sha256 in WHEELS.items()}

    wheels = HERE / "wheels"
    wheels.mkdir(exist_ok=True)
    for old in wheels.glob("kivy-*.whl"):
        old.unlink()
    changed = []
    for name, data in bases.items():
        if args.checkout:
            data, changed = overlay(data, args.checkout.resolve())
        (wheels / name).write_bytes(data)
        print("{}: {} files overlaid".format(name, len(changed)))
    for rel in changed:
        print("  " + rel)
    pin_version(next(iter(bases)).split("-")[1])


if __name__ == "__main__":
    main()
