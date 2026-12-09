"""Format experiment: what did an edit actually change?

  python3 experiments/check_edit.py ORIGINAL_FOLDER EDITED_FOLDER OUT.png [FRAMES]

FRAMES: which frames of the root to picture, e.g. 0,100,102 (default: six spread out).

Prints every symbol and drawing that differs between two symbol object
folders, with the colors that changed, and saves before/after pictures of a
few poses of the root to OUT.png (top row before, bottom row after).
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / 'render'))
from document import load                                       # noqa: E402
from raster import rasterize, save_png                          # noqa: E402


def colors(drawing):
    return {style.get('color') for kind in ('fills', 'strokes') for style in drawing.get(kind, {}).values()}


def main(original_path, edited_path, picture_path, frames=None):
    original, edited = load(original_path), load(edited_path)

    changed = sorted(k for k, d in edited['drawings'].items() if original['drawings'].get(k) != d)
    print(f'drawings changed: {len(changed)}')
    for key in changed:
        before = original['drawings'].get(key)
        if before is None:
            print(f'  + {key} (new)')
            continue
        after = edited['drawings'][key]
        lost, gained = colors(before) - colors(after), colors(after) - colors(before)
        shape = '' if before['edges'] == after['edges'] else ', shape changed'
        print(f'  {key}: {sorted(lost)} → {sorted(gained)}{shape}')
    gone = sorted(set(original['drawings']) - set(edited['drawings']))
    print(f'drawings removed: {len(gone)}')

    print('symbols changed:')
    for name, symbol in edited['symbols'].items():
        before = original['symbols'].get(name)
        if before is None:
            print(f'  + {name} (new)')
        elif symbol != before:
            count = lambda s: sum(len(k['pieces']) for k in s['keys'])
            print(f'  {name}: pieces {count(before)} → {count(symbol)}, keys {len(before["keys"])} → {len(symbol["keys"])}')
    for name in sorted(set(original['symbols']) - set(edited['symbols'])):
        print(f'  - {name} (removed)')

    from PIL import Image, ImageChops, ImageDraw
    root = original['root']
    length = original['symbols'][root]['length']
    frames = frames or [round(i * (length - 1) / 5) for i in range(6)]
    pairs, changed_frames = [], []
    for frame in frames:
        pictures = []
        for doc in (original, edited):
            out = Path(tempfile.mkdtemp()) / 'f.png'
            save_png(rasterize(doc, root, frame, 300), out, '#FFFFFF')
            pictures.append(Image.open(out).convert('RGB'))
        if pictures[0].size != pictures[1].size or ImageChops.difference(*pictures).getbbox():
            changed_frames.append(frame)
        pairs.append((frame, pictures))
    print('frames whose picture changed:', changed_frames or 'none')
    # One column per frame: before on top, after below; ten columns a row.
    width = max(p.width for _, ps in pairs for p in ps) + 10
    rows = (len(pairs) + 9) // 10
    sheet = Image.new('RGB', (width * min(10, len(pairs)), rows * 640), 'white')
    for i, (frame, (before, after)) in enumerate(pairs):
        x, y = (i % 10) * width, (i // 10) * 640
        ImageDraw.Draw(sheet).text((x + 4, y + 2), f'frame {frame}' + (' *' if frame in changed_frames else ''), fill='black')
        sheet.paste(before, (x, y + 16))
        sheet.paste(after, (x, y + 326))
    sheet.save(picture_path)
    print('pictures (each column: before above, after below; * = changed):', picture_path)


if __name__ == '__main__':
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__)
    main(*sys.argv[1:4], [int(f) for f in sys.argv[4].split(',')] if len(sys.argv) == 5 else None)
