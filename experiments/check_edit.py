"""Format experiment: what did an edit actually change?

  python3 experiments/check_edit.py ORIGINAL.json EDITED OUT.png

EDITED is a single-file symbol object or a folder (folder_layout.py).
Prints every symbol and drawing that differs, by readable name, with the
colors that changed; saves before/after pictures of a few poses to OUT.png.
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / 'render'))
from folder_layout import join, name_drawings                  # noqa: E402
from raster import rasterize, save_png                          # noqa: E402


def load(path):
    path = Path(path)
    if path.is_dir():
        with tempfile.TemporaryDirectory() as scratch:
            join(path, Path(scratch) / 'joined.json')
            return json.loads((Path(scratch) / 'joined.json').read_text())
    return json.loads(path.read_text())


def colors(drawing):
    return {style.get('color') for kind in ('fills', 'strokes') for style in drawing.get(kind, {}).values()}


def main(original_path, edited_path, picture_path):
    original, edited = load(original_path), load(edited_path)
    names = name_drawings(original)
    by_name = {names[i]: d for i, d in original['drawings'].items()}
    # A folder names drawings by path; a single file keeps fingerprints.
    folder = Path(edited_path).is_dir()
    lookup = (lambda key: by_name.get(key)) if folder else (lambda key: original['drawings'].get(key))
    label = (lambda key: key) if folder else (lambda key: names.get(key, key))

    changed = [k for k, d in edited['drawings'].items() if lookup(k) != d]
    print(f'drawings changed: {len(changed)}')
    for key in sorted(changed, key=label):
        before = lookup(key)
        if before is None:
            print(f'  + {label(key)} (new)')
            continue
        lost, gained = colors(before) - colors(edited['drawings'][key]), colors(edited['drawings'][key]) - colors(before)
        shape = '' if before['edges'] == edited['drawings'][key]['edges'] else ', shape changed'
        print(f'  {label(key)}: {sorted(lost)} → {sorted(gained)}{shape}')
    if not folder:
        gone = set(original['drawings']) - set(edited['drawings'])
        print(f'drawings removed: {len(gone)}')

    print('symbols changed:')
    for name, symbol in edited['symbols'].items():
        before = original['symbols'].get(name)
        if before is None:
            print(f'  + {name} (new)')
            continue
        if folder:      # compare with drawing paths turned back into the original fingerprints
            back = {v: k for k, v in names.items()}
            symbol = json.loads(json.dumps(symbol))
            for key in symbol['keys']:
                for piece in key['pieces']:
                    if piece.get('drawing') in back:
                        piece['drawing'] = back[piece['drawing']]
                    morph = piece.get('tween', {}).get('morph')
                    if morph:
                        piece['tween']['morph'] = [back.get(m, m) for m in morph]
        if symbol != before:
            pieces_before = sum(len(k['pieces']) for k in before['keys'])
            pieces_after = sum(len(k['pieces']) for k in symbol['keys'])
            print(f'  {name}: pieces {pieces_before} → {pieces_after}')
    for name in set(original['symbols']) - set(edited['symbols']):
        print(f'  - {name} (removed)')

    from PIL import Image
    root = original['root']
    frames = [0, 25, 50, 75, 100, 125]
    tiles = []
    for doc in (original, edited):
        row = []
        for frame in frames:
            out = Path(tempfile.mkdtemp()) / 'f.png'
            save_png(rasterize(doc, root, frame % original['symbols'][root]['length'], 300), out, '#FFFFFF')
            row.append(Image.open(out))
        tiles.append(row)
    width = sum(t.width for t in tiles[0]) + 10 * len(frames)
    sheet = Image.new('RGB', (width, 620), 'white')
    for r, row in enumerate(tiles):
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
