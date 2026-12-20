#!/usr/bin/env python3
"""tools/contact_sheet.py on generated ALBW_SHOT dumps (shot_<frame>_top.ppm / shot_<frame>_bottom.ppm,
native/platform/platform.c shot_maybe): frames in numeric order, the bottom screen centred under the top
one, the cell sized from the images (any ALBW_RENDER_SCALE), a frame label, other files ignored.
Standard library only; no ROM, no build."""
import os
import struct
import subprocess
import sys
import tempfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, 'tools', 'contact_sheet.py')
BG = (40, 40, 40)
LABEL = (255, 255, 0)
fails = []


def check(cond, what):
    if not cond:
        fails.append(what)
        print('FAIL', what)


def write_ppm(path, w, h, rgb):
    with open(path, 'wb') as f:
        f.write(b'P6\n%d %d\n255\n' % (w, h))
        f.write(bytes(rgb) * (w * h))


def read_png(path):
    data = open(path, 'rb').read()
    assert data[:8] == b'\x89PNG\r\n\x1a\n', 'not a PNG'
    pos, idat, w = 8, b'', None
    while pos < len(data):
        n, kind = struct.unpack('>I4s', data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        crc = struct.unpack('>I', data[pos + 8 + n:pos + 12 + n])[0]
        assert zlib.crc32(kind + body) & 0xFFFFFFFF == crc, f'bad CRC in {kind}'
        if kind == b'IHDR':
            w, h, depth, ctype = struct.unpack('>IIBB', body[:10])
            assert (depth, ctype) == (8, 2), 'want 8-bit RGB'
        elif kind == b'IDAT':
            idat += body
        pos += 12 + n
    raw = zlib.decompress(idat)
    stride = w * 3 + 1
    rows = []
    for y in range(h):
        line = raw[y * stride:(y + 1) * stride]
        assert line[0] == 0, 'unexpected PNG filter'
        rows.append(line[1:])
    return w, h, rows


def px(img, x, y):
    _, _, rows = img
    return tuple(rows[y][x * 3:x * 3 + 3])


def run(*args):
    return subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True)


def main():
    with tempfile.TemporaryDirectory() as d:
        shots = os.path.join(d, 'shots')
        os.mkdir(shots)
        # render scale 1: top 400x240, bottom 320x240; frame 10 has no bottom screen
        colours = {2: ((200, 0, 0), (0, 0, 200)), 10: ((0, 200, 0), None), 300: ((0, 200, 200), (200, 0, 200))}
        for frame, (top, bottom) in colours.items():
            write_ppm(os.path.join(shots, f'shot_{frame}_top.ppm'), 400, 240, top)
            if bottom:
                write_ppm(os.path.join(shots, f'shot_{frame}_bottom.ppm'), 320, 240, bottom)
        # not part of the series: a manual screenshot (time stamp), a window dump, a stray file
        write_ppm(os.path.join(shots, 'shot_20261219_210500_top.ppm'), 400, 240, (255, 255, 255))
        write_ppm(os.path.join(shots, 'win_5.ppm'), 400, 480, (255, 255, 255))
        open(os.path.join(shots, 'notes.txt'), 'w').write('x')

        out = os.path.join(d, 'sheet.png')
        r = run(shots, out, '2', '0.5')
        check(r.returncode == 0, f'exit {r.returncode}: {r.stderr.strip()}')
        check('3 frames' in r.stdout, f'reports 3 frames: {r.stdout.strip()!r}')
        img = read_png(out)
        w, h, _ = img
        # 2 columns, 2 rows of 200x240 cells (400x480 scaled by 0.5) under a 14-pixel label bar
        check((w, h) == (400, 2 * (14 + 240)), f'sheet size {(w, h)}, want (400, 508)')
        # cell 0 = frame 2, cell 1 = frame 10, cell 2 = frame 300 (numeric order, not 10 < 2)
        check(px(img, 100, 14 + 60) == (200, 0, 0), 'frame 2 top in cell 0')
        check(px(img, 100, 14 + 180) == (0, 0, 200), 'frame 2 bottom under its top')
        check(px(img, 10, 14 + 180) == (0, 0, 0), 'frame 2 bottom centred (black margin left of it)')
        check(px(img, 25, 14 + 180) == (0, 0, 200), 'frame 2 bottom starts 20 px in (40 px at scale 1)')
        check(px(img, 300, 14 + 60) == (0, 200, 0), 'frame 10 top in cell 1')
        check(px(img, 300, 14 + 180) == (0, 0, 0), 'frame 10 has no bottom screen: black')
        check(px(img, 100, 254 + 14 + 60) == (0, 200, 200), 'frame 300 top in cell 2 (second row)')
        check(px(img, 100, 254 + 14 + 180) == (200, 0, 200), 'frame 300 bottom')
        check(px(img, 300, 254 + 100) == BG, 'empty cell 3 is background')
        label0 = {px(img, x, y) for x in range(0, 40) for y in range(0, 14)}
        check(LABEL in label0 and BG in label0, 'frame label drawn in the bar of cell 0')
        label1 = [x for x in range(200, 260) for y in range(0, 14) if px(img, x, y) == LABEL]
        label2 = [x for x in range(0, 60) for y in range(254, 268) if px(img, x, y) == LABEL]
        check(label1 and label2 and max(label2) - min(label2) > max(label1) - min(label1),
              'label "300" is wider than label "10"')

        # render scale 2 (800x480 / 640x480): the cell follows the images, defaults columns 8 and scale 0.5
        shots2 = os.path.join(d, 'shots2')
        os.mkdir(shots2)
        write_ppm(os.path.join(shots2, 'shot_7_top.ppm'), 800, 480, (10, 20, 30))
        write_ppm(os.path.join(shots2, 'shot_7_bottom.ppm'), 640, 480, (40, 50, 60))
        out2 = os.path.join(d, 'sheet2.png')
        r = run(shots2, out2)
        check(r.returncode == 0, f'scale-2 exit {r.returncode}: {r.stderr.strip()}')
        if r.returncode == 0:
            img2 = read_png(out2)
            check(img2[:2] == (8 * 400, 14 + 480), f'scale-2 sheet size {img2[:2]}, want (3200, 494)')
            check(px(img2, 200, 14 + 100) == (10, 20, 30), 'scale-2 top')
            check(px(img2, 200, 14 + 360) == (40, 50, 60), 'scale-2 bottom')
            check(px(img2, 30, 14 + 360) == (0, 0, 0), 'scale-2 bottom centred')

        # no ALBW_SHOT frames: an error, no sheet
        empty = os.path.join(d, 'empty')
        os.mkdir(empty)
        out3 = os.path.join(d, 'none.png')
        r = run(empty, out3)
        check(r.returncode == 1 and not os.path.exists(out3), f'empty folder: exit {r.returncode}, want 1')
        r = run()
        check(r.returncode == 2, f'no arguments: exit {r.returncode}, want 2')

        # Codex F10 (PR #180): a bad number is a usage error (exit 2, no traceback, no sheet); a zero-padded name
        # (not what platform.c writes) is read by its own name, not by the frame number rebuilt from it
        for args in (('x',), ('8', 'half'), ('8', 'nan'), ('8', 'inf'), ('0',), ('8', '0')):
            out4 = os.path.join(d, 'bad.png')
            r = run(empty, out4, *args)
            check(r.returncode == 2 and 'Traceback' not in r.stderr and not os.path.exists(out4),
                  f'arguments {args}: exit {r.returncode}, want 2 without a traceback ({r.stderr.strip()[-80:]})')
        padded = os.path.join(d, 'padded')
        os.mkdir(padded)
        write_ppm(os.path.join(padded, 'shot_002_top.ppm'), 4, 2, (10, 20, 30))
        out5 = os.path.join(d, 'padded.png')
        r = run(padded, out5)
        check(r.returncode == 0 and os.path.exists(out5),
              f'zero-padded frame name: exit {r.returncode} ({r.stderr.strip()[-80:]})')
        # shot_2_top.ppm and shot_002_top.ppm are both frame 2: the name the game writes (unpadded, shot_%ld) is
        # used whatever order the folder lists them in (os.listdir order is the file system's)
        both = os.path.join(d, 'both')
        os.mkdir(both)
        canonical, padded_rgb = (10, 200, 10), (200, 10, 10)
        write_ppm(os.path.join(both, 'shot_2_top.ppm'), 16, 8, canonical)
        write_ppm(os.path.join(both, 'shot_002_top.ppm'), 16, 8, padded_rgb)
        listed = ['shot_2_top.ppm', 'shot_002_top.ppm']
        for order in (listed, listed[::-1]):
            out6 = os.path.join(d, 'both.png')
            code = ('import os, runpy, sys\n'
                    'order = sys.argv[1].split(",")\n'
                    'os.listdir = lambda path: list(order)\n'
                    'sys.argv = [sys.argv[2]] + sys.argv[3:]\n'
                    'sys.exit(runpy.run_path(sys.argv[0], run_name="__main__"))\n')
            r = subprocess.run([sys.executable, '-c', code, ','.join(order), TOOL, both, out6, '1', '1'],
                               capture_output=True, text=True)
            ok = r.returncode in (0, None) and os.path.exists(out6)
            got = px(read_png(out6), 15, 14 + 7) if ok else None
            check(ok and got == canonical,
                  f'listing {order}: frame 2 drawn from {got}, want shot_2_top.ppm {canonical} '
                  f'(exit {r.returncode} {r.stderr.strip()[-80:]})')
            if os.path.exists(out6):
                os.remove(out6)

    if fails:
        print(f'contact_sheet_test: {len(fails)} failure(s)')
        return 1
    print('contact_sheet_test: ok')
    return 0


if __name__ == '__main__':
    sys.exit(main())
