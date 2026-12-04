'''Splits an MPEG-1/2 Layer III file into frames, dropping ID3 tags and
the Xing/Info header frame, so the frames can be looped as an endless
stream with no duration in it.'''

_BITRATES = {
    1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
}
_RATES = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000],
          0: [11025, 12000, 8000]}


def frames(data):
    '''Returns (frames, seconds_per_frame) for the MP3 bytes `data`.'''
    i = 0
    if data[:3] == b'ID3':
        size = 0
        for b in data[6:10]:
            size = (size << 7) | (b & 0x7f)
        i = 10 + size
    out = []
    seconds = 0
    while i + 4 <= len(data):
        h = data[i:i + 4]
        if h[0] != 0xff or (h[1] & 0xe0) != 0xe0:
            if data[i:i + 3] == b'TAG':
                break
            i += 1
            continue
        version = (h[1] >> 3) & 3
        layer = (h[1] >> 1) & 3
        br = (h[2] >> 4) & 15
        sr = (h[2] >> 2) & 3
        if layer != 1 or version == 1 or br in (0, 15) or sr == 3:
            i += 1
            continue
        table = 1 if version == 3 else 2
        bitrate = _BITRATES[table][br] * 1000
        rate = _RATES[version][sr]
        pad = (h[2] >> 1) & 1
        size = (144 if version == 3 else 72) * bitrate // rate + pad
        frame = data[i:i + size]
        if b'Xing' in frame[:64] or b'Info' in frame[:64]:
            i += size
            continue
        out.append(frame)
        seconds = (1152 if version == 3 else 576) / rate
        i += size
    return out, seconds


if __name__ == '__main__':
    import sys
    with open(sys.argv[1], 'rb') as f:
        fr, seconds = frames(f.read())
    print(len(fr), 'frames,', len(fr) * seconds, 's,',
          sum(len(x) for x in fr), 'bytes')
