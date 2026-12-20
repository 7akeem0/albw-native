#!/usr/bin/env python3
"""contact_sheet.py <dir> <out.png> [columns] [scale] -- ALBW_SHOT frames on one page

Lays out the screens ALBW_SHOT wrote into a folder (shot_<frame>_top.ppm / shot_<frame>_bottom.ppm,
native/platform/platform.c shot_maybe; ALBW_SHOT_DIR) as a grid in frame order, each frame's bottom screen
centred under its top one and labelled with the frame number: the quickest way to see where a scripted
run (tools/route_vane.sh, tools/robust_battery.sh ...) got to and when something went wrong. The cell size
follows the images, so any ALBW_RENDER_SCALE works. columns: default 8; scale: default 0.5 (nearest
neighbour). Standard library only (no Pillow). Exit status: 0 written, 1 no frames found, 2 usage.

Adapted from world-across tools/contact_sheet.py (https://github.com/PaceTea/world-across, 179d527), which
is under the MIT License:

    Copyright (c) 2026 PaceTea

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.

Changes here (GPL-2.0-or-later, as the rest of tools/): our file names, cells sized from the images,
PPM / PNG and the digit labels done with the standard library. Tested by tools/tests/contact_sheet_test.py.
"""
import math
import operator
import os
import re
import struct
import sys
import zlib

BG = b'\x28\x28\x28'       # sheet background (40, 40, 40)
INK = b'\xff\xff\x00'      # label colour (yellow)
LABEL_H = 14               # label bar above each cell
DIGITS = {                 # 3x5 digit glyphs, drawn 2x
    '0': ('111', '101', '101', '101', '111'), '1': ('010', '110', '010', '010', '111'),
    '2': ('111', '001', '111', '100', '111'), '3': ('111', '001', '111', '001', '111'),
    '4': ('101', '101', '111', '001', '001'), '5': ('111', '100', '111', '001', '111'),
    '6': ('111', '100', '111', '101', '111'), '7': ('111', '001', '010', '010', '010'),
    '8': ('111', '101', '111', '101', '111'), '9': ('111', '101', '111', '001', '111'),
}


def read_ppm(path):
    """(width, height, RGB bytes) of a binary PPM (P6, maxval 255) as shot_maybe writes it"""
    data = open(path, 'rb').read()
    fields, pos = [], 0
    while len(fields) < 4:
        while data[pos:pos + 1].isspace():
            pos += 1
        if data[pos:pos + 1] == b'#':
            pos = data.index(b'\n', pos) + 1
            continue
        end = pos
        while end < len(data) and not data[end:end + 1].isspace():
            end += 1
        fields.append(data[pos:end])
        pos = end
    if fields[0] != b'P6' or fields[3] != b'255':
        raise ValueError(f'{path}: not a P6 PPM with maxval 255')
    w, h = int(fields[1]), int(fields[2])
    pixels = data[pos + 1:pos + 1 + w * h * 3]
    if len(pixels) != w * h * 3:
        raise ValueError(f'{path}: {len(pixels)} bytes of pixels, want {w * h * 3}')
    return w, h, pixels


def scaled_rows(img, dst_w, dst_h):
    """the rows of img resized to dst_w x dst_h (nearest neighbour)"""
    w, h, pixels = img
    pick = operator.itemgetter(*[(x * w // dst_w) * 3 + c for x in range(dst_w) for c in range(3)])
    rows = []
    for y in range(dst_h):
        sy = y * h // dst_h
        row = pixels[sy * w * 3:(sy + 1) * w * 3]
        rows.append(bytes(pick(row)))
    return rows


def write_png(path, w, h, rgb):
    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body) & 0xFFFFFFFF)
    raw = b''.join(b'\x00' + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(h))
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


def main():
    if len(sys.argv) < 3:
        print(__doc__.strip().splitlines()[0], file=sys.stderr)
        return 2
    folder, out = sys.argv[1], sys.argv[2]
    try:
        columns = int(sys.argv[3]) if len(sys.argv) > 3 else 8
        scale = float(sys.argv[4]) if len(sys.argv) > 4 else 0.5
    except ValueError:
        columns, scale = 0, 0.0
    if columns < 1 or not math.isfinite(scale) or scale <= 0:
        print('columns must be a whole number >= 1 and scale a finite number > 0', file=sys.stderr)
        return 2
    # frame number -> the name it was found under (sorted by number; a name is opened as it is, never rebuilt).
    # Two names for one frame (shot_2_top.ppm, shot_002_top.ppm): the one the game writes (unpadded, shot_%ld),
    # else the shortest, then the first in sort order, so the folder's listing order never decides
    names = {}
    for name in os.listdir(folder):
        m = re.fullmatch(r'shot_(\d+)_top\.ppm', name)
        if m:
            frame, digits = int(m.group(1)), m.group(1)
            had = names.get(frame)
            if had is None or (digits != str(frame), len(digits), digits) < (had != str(frame), len(had), had):
                names[frame] = digits
    frames = sorted(names)
    if not frames:
        print(f'no shot_<frame>_top.ppm in {folder}', file=sys.stderr)
        return 1
    shots = []
    for frame in frames:
        top = read_ppm(os.path.join(folder, f'shot_{names[frame]}_top.ppm'))
        bottom_path = os.path.join(folder, f'shot_{names[frame]}_bottom.ppm')
        shots.append((frame, top, read_ppm(bottom_path) if os.path.exists(bottom_path) else None))
    # one cell: the widest screen across, top height + bottom height down (400x480 at render scale 1)
    src_w = max(max(t[0], b[0] if b else 0) for _, t, b in shots)
    src_h = max(t[1] + (b[1] if b else 0) for _, t, b in shots)
    cell_w, cell_h = max(1, round(src_w * scale)), max(1, round(src_h * scale))
    rows_n = (len(shots) + columns - 1) // columns
    sheet_w, sheet_h = columns * cell_w, rows_n * (cell_h + LABEL_H)
    sheet = bytearray(BG * (sheet_w * sheet_h))

    def paste(rows, x, y):
        for k, row in enumerate(rows):
            at = ((y + k) * sheet_w + x) * 3
            sheet[at:at + len(row)] = row

    for i, (frame, top, bottom) in enumerate(shots):
        x, y = (i % columns) * cell_w, (i // columns) * (cell_h + LABEL_H)
        # the cell at source size (black behind and beside the screens), then scaled as one picture
        cell = bytearray(src_w * src_h * 3)
        placed = [(top, (src_w - top[0]) // 2, 0)]
        if bottom:
            placed.append((bottom, (src_w - bottom[0]) // 2, top[1]))
        for img, ox, oy in placed:
            w, h, pixels = img
            for k in range(h):
                at = ((oy + k) * src_w + ox) * 3
                cell[at:at + w * 3] = pixels[k * w * 3:(k + 1) * w * 3]
        paste(scaled_rows((src_w, src_h, bytes(cell)), cell_w, cell_h), x, y + LABEL_H)
        lx = x + 3
        for ch in str(frame):
            for gy, line in enumerate(DIGITS[ch]):
                for gx, bit in enumerate(line):
                    if bit == '1':
                        for dy in range(2):
                            px = lx + gx * 2
                            if px + 2 <= x + cell_w:
                                paste([INK * 2], px, y + 2 + gy * 2 + dy)
            lx += 8
    write_png(out, sheet_w, sheet_h, sheet)
    print(f'{len(shots)} frames')
    return 0


if __name__ == '__main__':
    sys.exit(main())
