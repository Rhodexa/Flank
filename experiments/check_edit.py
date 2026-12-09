"""Format experiment: what did an edit actually change?

  python3 experiments/check_edit.py ORIGINAL_FOLDER EDITED_FOLDER OUT.png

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


def main(original_path, edited_path, picture_path):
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

    from PIL import Image
    root = original['root']
    length = original['symbols'][root]['length']
    frames = [round(i * (length - 1) / 5) for i in range(6)]
    rows = []
    for doc in (original, edited):
        row = []
        for frame in frames:
            out = Path(tempfile.mkdtemp()) / 'f.png'
            save_png(rasterize(doc, root, frame, 300), out, '#FFFFFF')
            row.append(Image.open(out))
        rows.append(row)
    sheet = Image.new('RGB', (sum(t.width + 10 for t in rows[0]), 620), 'white')
    for r, row in enumerate(rows):
        x = 0
        for tile in row:
            sheet.paste(tile, (x, r * 310))
            x += tile.width + 10
    sheet.save(picture_path)
    print('pictures (top: before, bottom: after):', picture_path)


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
