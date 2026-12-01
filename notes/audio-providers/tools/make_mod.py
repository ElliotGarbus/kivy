"""Writes a minimal 4-channel ProTracker MOD: one square-wave sample, one
pattern of 64 rows playing a note every 16 rows (about 1.3 s at speed 6)."""
import struct
import sys

out = sys.argv[1]
sample = bytes(([0x40] * 16 + [0xC0] * 16) * 64)  # 2048 bytes, signed 8-bit
header = b'kivy w2 mod'.ljust(20, b'\0')
header += b'square'.ljust(22, b'\0') + struct.pack(
    '>HBBHH', len(sample) // 2, 0, 64, 0, 1)
for _ in range(30):
    header += b'\0' * 22 + struct.pack('>HBBHH', 0, 0, 0, 0, 1)
header += bytes([1, 127]) + bytes(128) + b'M.K.'
period = 428  # C-3
pattern = b''
for row in range(64):
    for ch in range(4):
        if ch == 0 and row % 16 == 0:
            pattern += struct.pack('>BBBB', (period >> 8) & 0x0F,
                                   period & 0xFF, 0x10, 0x00)
        else:
            pattern += b'\0\0\0\0'
with open(out, 'wb') as f:
    f.write(header + pattern + sample)
