"""Check a pause edit: does every new frame look exactly like the old frame it should?

    python3 experiments/check_retime.py ORIGINAL EDITED OUT.png --at 120 --hold 12 [--frames 0,60,...]

A pause at frame A of H frames means: new frames up to A are old frames up to
A, new A+1 … A+H are old A, and new N after that is old N − H. By default it
checks frames around the pause, every key of the root symbol in the new
file, and the last frame. OUT.png shows each pair, old above new, with
mismatches marked.
"""
import argparse
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'render'))
from document import load      # noqa: E402
from raster import rasterize   # noqa: E402

HEIGHT = 300
docs = {}


def init(original, edited):
    docs['old'], docs['new'] = load(original), load(edited)


def picture(job):
    which, frame = job
    doc = docs[which]
    return job, rasterize(doc, doc['root'], frame, HEIGHT)


def old_frame(new, at, hold):
    if new <= at:
        return new
    if new <= at + hold:
        return at
    return new - hold


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('original')
    parser.add_argument('edited')
    parser.add_argument('out')
    parser.add_argument('--at', type=int, required=True)
    parser.add_argument('--hold', type=int, required=True)
    parser.add_argument('--frames', help='new frame numbers to check, comma-separated')
    parser.add_argument('--workers', type=int, default=12)
    args = parser.parse_args()

    new_doc, old_doc = load(args.edited), load(args.original)
    old_length = old_doc['symbols'][old_doc['root']]['length']
    new_length = new_doc['symbols'][new_doc['root']]['length']
    print(f'length: {old_length} → {new_length} (expected {old_length + args.hold})')
    if args.frames:
        frames = sorted({int(f) for f in args.frames.split(',')})
    else:
        keys = {k['frame'] for k in new_doc['symbols'][new_doc['root']]['keys']}
        around = range(args.at - 2, args.at + args.hold + 4)
        frames = sorted(f for f in keys | set(around) | {0, new_length - 1} if 0 <= f < new_length)
    pairs = [(f, old_frame(f, args.at, args.hold)) for f in frames]

    jobs = sorted({('new', n) for n, _ in pairs} | {('old', o) for _, o in pairs})
    with Pool(args.workers, init, (args.original, args.edited)) as pool:
        pictures = dict(pool.imap_unordered(picture, jobs))

    bad, tiles = [], []
    for new, old in pairs:
        a, b = pictures[('old', old)], pictures[('new', new)]
        same = a.shape == b.shape and np.abs(a.astype(float) - b.astype(float)).max() < 1e-6
        if not same:
            bad.append((new, old))
        tiles.append((new, old, same, a, b))
    print(f'checked {len(pairs)} frames: {len(pairs) - len(bad)} match')
    for new, old in bad:
        print(f'  new {new} ≠ old {old}')

    def image(array):
        rgba = (np.clip(array, 0, 1) * 255).astype(np.uint8)
        im = Image.fromarray(rgba, 'RGBA')
        flat = Image.new('RGB', im.size, 'white')
        flat.paste(im, mask=im.split()[3])
        return flat

    cell_w = max(max(t[3].shape[1], t[4].shape[1]) for t in tiles)
    cell_h = max(t[3].shape[0] for t in tiles) + max(t[4].shape[0] for t in tiles) + 16
    columns = 8
    rows = (len(tiles) + columns - 1) // columns
    sheet = Image.new('RGB', (cell_w * columns, cell_h * rows), 'white')
    draw = ImageDraw.Draw(sheet)
    for i, (new, old, same, a, b) in enumerate(tiles):
        x, y = (i % columns) * cell_w, (i // columns) * cell_h
        draw.text((x + 2, y + 2), f'new {new} / old {old}' + ('' if same else '  MISMATCH'),
                  fill='black' if same else 'red')
        sheet.paste(image(a), (x, y + 14))
        sheet.paste(image(b), (x, y + 14 + a.shape[0]))
    sheet.save(args.out)
    print(f'pictures (old above, new below): {args.out}')


if __name__ == '__main__':
    main()
