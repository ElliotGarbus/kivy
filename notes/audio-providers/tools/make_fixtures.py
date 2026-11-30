"""Generate the audio fixtures both machines test with (plan step M0).

ffmpeg is not needed: soundfile (libsndfile >= 1.2 writes wav, aiff, flac,
ogg/vorbis, ogg/opus and mp3) and Apple's ``afconvert`` for the AAC
containers (m4a, aac/adts) and caf. Run it on the Mac.

Signals, written in every format:

* ``tone10``: 10.0 s of a 440 Hz sine with a short click at every whole
  second, so drift, loop gaps and glitches are audible by ear.
* ``short1``: 1.0 s of a 440 Hz sine, used for end-of-playback and loop
  timing.

Bad files, for the same extensions (SP1 and W-SP1 use both):

* ``notaudio``: 4 KiB of random bytes from the first byte.
* ``damaged``: the matching ``tone10`` file's header (everything before the
  audio data; see ``header_length``) followed by 64 KiB of random bytes.
  For m4a the ``moov`` box is kept after the ``mdat`` box, so the container
  stays parseable and the sample table points into random bytes.

The random bytes are seeded per file name, so reruns give the same bad
bytes. The encoders aren't guaranteed to be byte-identical between runs
(Ogg stream serial numbers), so the committed files are the reference.

Writes ``../fixtures/<name>.<ext>`` and ``../fixtures/manifest.json``: the
duration reported by ``afinfo`` and by soundfile, size and SHA-256.

Usage: python make_fixtures.py
"""

import hashlib
import json
import re
import struct
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

RATE = 48000  # opus only supports 8/12/16/24/48 kHz
HERE = Path(__file__).parent
OUT = HERE.parent / "fixtures"

SF_FORMATS = {
    "wav": ("WAV", "PCM_16"),
    "aiff": ("AIFF", "PCM_16"),
    "flac": ("FLAC", "PCM_16"),
    "ogg": ("OGG", "VORBIS"),
    "opus": ("OGG", "OPUS"),
    "mp3": ("MP3", "MPEG_LAYER_III"),
}

AFCONVERT_FORMATS = {
    "m4a": ["-f", "m4af", "-d", "aac"],
    "aac": ["-f", "adts", "-d", "aac"],
    "caf": ["-f", "caff", "-d", "LEI16"],
}

EXTENSIONS = list(SF_FORMATS) + list(AFCONVERT_FORMATS)
NOTAUDIO_SIZE = 4 * 1024
DAMAGED_PAYLOAD = 64 * 1024


def tone(seconds, clicks):
    t = np.arange(int(RATE * seconds)) / RATE
    y = 0.3 * np.sin(2 * np.pi * 440 * t)
    if clicks:
        click_len = int(0.005 * RATE)
        for s in range(int(seconds)):
            i = s * RATE
            y[i:i + click_len] = 0.9
    return y.astype(np.float32)


def random_bytes(name, size):
    seed = int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], "big")
    return np.random.default_rng(seed).integers(
        0, 256, size, dtype=np.uint8).tobytes()


def iff_header_length(data, big_endian, data_ids, form_size):
    """Offset of the audio payload in a RIFF/AIFF/CAF style chunk list."""
    pos = form_size
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]
        if form_size == 8:  # CAF: 4-byte id, 8-byte size
            (size,) = struct.unpack(">q", data[pos + 4:pos + 12])
            head = 12
        else:
            fmt = ">I" if big_endian else "<I"
            (size,) = struct.unpack(fmt, data[pos + 4:pos + 8])
            head = 8
        if cid in data_ids:
            # AIFF SSND: offset + block size; CAF data: edit count
            extra = {b"SSND": 8, b"data": 4 if form_size == 8 else 0}[cid]
            return pos + head + extra
        pos += head + size + (size & 1 if form_size != 8 else 0)
    raise ValueError("no data chunk")


def flac_header_length(data):
    pos = 4  # "fLaC"
    while True:
        last = data[pos] & 0x80
        size = int.from_bytes(data[pos + 1:pos + 4], "big")
        pos += 4 + size
        if last:
            return pos


def ogg_header_length(data, header_pages):
    pos = 0
    for _ in range(header_pages):
        nseg = data[pos + 26]
        lacing = data[pos + 27:pos + 27 + nseg]
        pos += 27 + nseg + sum(lacing)
    return pos


def mp3_header_length(data):
    pos = 0
    if data[:3] == b"ID3":
        size = data[6:10]
        pos = 10 + ((size[0] << 21) | (size[1] << 14) | (size[2] << 7)
                    | size[3])
    return pos + 4  # first frame header


def header_length(ext, data):
    if ext == "wav":
        return iff_header_length(data, False, (b"data",), 12)
    if ext == "aiff":
        return iff_header_length(data, True, (b"SSND",), 12)
    if ext == "caf":
        return iff_header_length(data, True, (b"data",), 8)
    if ext == "flac":
        return flac_header_length(data)
    if ext == "ogg":
        return ogg_header_length(data, 2)  # identification, comment+setup
    if ext == "opus":
        return ogg_header_length(data, 2)  # OpusHead, OpusTags
    if ext == "mp3":
        return mp3_header_length(data)
    if ext == "aac":
        return 7  # ADTS header of the first frame
    raise ValueError(ext)


def mp4_boxes(data):
    pos = 0
    while pos + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        if size == 1:
            (size,) = struct.unpack(">Q", data[pos + 8:pos + 16])
        elif size == 0:
            size = len(data) - pos
        yield kind, data[pos:pos + size]
        pos += size


def damaged_m4a(data, payload):
    out = b""
    for kind, box in mp4_boxes(data):
        if kind == b"mdat":
            out += struct.pack(">I4s", 8 + len(payload), b"mdat") + payload
        else:
            out += box
    return out


def damaged_bytes(ext, good, payload):
    if ext == "m4a":
        return damaged_m4a(good, payload)
    return good[:header_length(ext, good)] + payload


def afinfo_duration(path):
    try:
        out = subprocess.run(
            ["afinfo", str(path)], capture_output=True, text=True, check=True
        ).stdout
    except subprocess.CalledProcessError:
        return None
    m = re.search(r"estimated duration:\s*([\d.]+)", out)
    return float(m.group(1)) if m else None


def sf_duration(path):
    try:
        info = sf.info(str(path))
    except Exception:
        return None
    return info.frames / info.samplerate


def main():
    OUT.mkdir(exist_ok=True)
    nominal = {}
    for name, seconds, clicks in (("tone10", 10.0, True),
                                  ("short1", 1.0, False)):
        y = tone(seconds, clicks)
        for ext, (fmt, subtype) in SF_FORMATS.items():
            sf.write(str(OUT / f"{name}.{ext}"), y, RATE, format=fmt,
                     subtype=subtype)
        wav = OUT / f"{name}.wav"
        for ext, args in AFCONVERT_FORMATS.items():
            subprocess.run(["afconvert", *args, str(wav),
                            str(OUT / f"{name}.{ext}")], check=True)
        for ext in EXTENSIONS:
            nominal[f"{name}.{ext}"] = seconds

    for ext in EXTENSIONS:
        path = OUT / f"notaudio.{ext}"
        path.write_bytes(random_bytes(path.name, NOTAUDIO_SIZE))
        nominal[path.name] = None
        good = (OUT / f"tone10.{ext}").read_bytes()
        path = OUT / f"damaged.{ext}"
        path.write_bytes(damaged_bytes(
            ext, good, random_bytes(path.name, DAMAGED_PAYLOAD)))
        nominal[path.name] = None

    manifest = {}
    for path in sorted(OUT.glob("*.*")):
        if path.name == "manifest.json":
            continue
        data = path.read_bytes()
        manifest[path.name] = {
            "kind": path.stem,
            "nominal": nominal.get(path.name),
            "afinfo": afinfo_duration(path),
            "soundfile": sf_duration(path),
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    for k, v in manifest.items():
        print(f"{k:16} {v['size']:>8} afinfo={v['afinfo']} "
              f"soundfile={v['soundfile']}")


if __name__ == "__main__":
    main()
