"""Compare the example screenshots across environments and GL backends.

Usage: compare.py <results dir> [reference env/backend]

The reference defaults to nvidia/glew (today's default on real hardware).
For every example and every env/backend it prints the share of pixels that
differ from the reference by more than THRESHOLD in any channel, and writes
<results>/sheets/<example>.png: one row per environment, one column per
backend, plus an amplified diff against the reference.
"""
import json
import os
import sys

from PIL import Image, ImageChops, ImageDraw

BACKENDS = ["glew", "sdl3", "angle_sdl3"]
THRESHOLD = 16
SCALE = 0.4
# Content depends on timing (cursor blink, video position, animation).
TIME_DEPENDENT = {"widgets_textinput", "widgets_videoplayer"}


def load(results, env, backend, example):
    path = os.path.join(results, env, backend, example + "0001.png")
    if not os.path.exists(path):
        return None
    return Image.open(path).convert("RGB")


def differing(a, b):
    if a.size != b.size:
        return None
    diff = ImageChops.difference(a, b)
    mask = diff.point(lambda v: 255 if v > THRESHOLD else 0).convert("L")
    # convert("L") averages the channels; any non-zero means a channel hit.
    hit = sum(1 for v in mask.getdata() if v)
    return hit / (a.size[0] * a.size[1]), diff


def main():
    results = sys.argv[1]
    ref_env, ref_backend = (sys.argv[2] if len(sys.argv) > 2
                            else "nvidia/glew").split("/")
    envs = sorted(d for d in os.listdir(results)
                  if os.path.isfile(os.path.join(results, d,
                                                 "summary.json")))
    examples = sorted(
        f[:-len("0001.png")]
        for f in os.listdir(os.path.join(results, ref_env, ref_backend))
        if f.endswith("0001.png"))
    sheets = os.path.join(results, "sheets")
    os.makedirs(sheets, exist_ok=True)

    report = {}
    for example in examples:
        ref = load(results, ref_env, ref_backend, example)
        w, h = int(ref.size[0] * SCALE), int(ref.size[1] * SCALE)
        cols = len(BACKENDS) + 1
        sheet = Image.new("RGB", (cols * w, len(envs) * (h + 16)), "white")
        draw = ImageDraw.Draw(sheet)
        report[example] = {}
        for row, env in enumerate(envs):
            y = row * (h + 16)
            worst = None
            for col, backend in enumerate(BACKENDS):
                img = load(results, env, backend, example)
                key = "{}/{}".format(env, backend)
                if img is None:
                    report[example][key] = None
                    draw.text((col * w + 4, y + 2), key + " missing",
                              fill="red")
                    continue
                res = differing(ref, img)
                share = None if res is None else round(res[0], 4)
                report[example][key] = share
                if res is not None and (worst is None or res[0] > worst[0]):
                    worst = res
                sheet.paste(img.resize((w, h)), (col * w, y + 16))
                draw.text((col * w + 4, y + 2),
                          "{} {}".format(key, share), fill="black")
            if worst is not None:
                amp = worst[1].point(lambda v: min(255, v * 8))
                sheet.paste(amp.resize((w, h)), (len(BACKENDS) * w, y + 16))
                draw.text((len(BACKENDS) * w + 4, y + 2),
                          "{} worst diff x8".format(env), fill="black")
        sheet.save(os.path.join(sheets, example + ".png"))

        flag = " (time-dependent)" if example in TIME_DEPENDENT else ""
        print(example + flag)
        for key, share in report[example].items():
            print("   {:28s} {}".format(key, share))

    with open(os.path.join(results, "screenshot_diffs.json"), "w") as fh:
        json.dump({"reference": "{}/{}".format(ref_env, ref_backend),
                   "threshold": THRESHOLD, "diffs": report}, fh, indent=2)


if __name__ == "__main__":
    main()
