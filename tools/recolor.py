"""Recolor a symbol object in place from a palette file.

    python3 tools/recolor.py OBJECT_FOLDER PALETTE.json

The palette maps old colors to new ones, everywhere or only in some parts
(a part is a drawing's folder: the symbol that first shows it):

    {
      "everywhere": { "#93FFDB": "#D6D3E0" },
      "parts": [ { "match": "Hair|Mane|Tail", "colors": { "#FFFFFF": "#E8B43E" } } ]
    }

`match` is a regular expression on the part name. Part rules come first,
then "everywhere". Fills, strokes, gradient stops and piece tints all
change; nothing else does. Prints what it changed.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'convert'))
from folder import dump  # noqa: E402


def main():
    folder, palette = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text())
    everywhere = {k.upper(): v for k, v in palette.get('everywhere', {}).items()}
    rules = [(re.compile(r['match'], re.I), {k.upper(): v for k, v in r['colors'].items()})
             for r in palette.get('parts', [])]
    changed = Counter()

    def new_color(color, part):
        for pattern, colors in rules:
            if pattern.search(part) and color.upper() in colors:
                return colors[color.upper()]
        return everywhere.get(color.upper(), color)

    def swap(color, part):
        result = new_color(color, part)
        if result != color:
            changed[(color.upper(), result)] += 1
        return result

    for path in sorted((folder / 'drawings').rglob('*.json')):
        part = path.relative_to(folder / 'drawings').parts[0]
        drawing = json.loads(path.read_text())
        for kind in ('fills', 'strokes'):
            for style in drawing.get(kind, {}).values():
                if 'color' in style:
                    style['color'] = swap(style['color'], part)
                for gradient in ('linear', 'radial'):
                    for stop in style.get(gradient, {}).get('stops', []):
                        stop[1] = swap(stop[1], part)
        path.write_text(dump(drawing) + '\n')
    for path in sorted((folder / 'symbols').rglob('*.json')):
        symbol = json.loads(path.read_text())
        part = symbol['name'].split('/')[-1]
        for key in symbol['keys']:
            for piece in key['pieces']:
                for effect in (piece.get('color'), piece.get('tween', {}).get('to', {}).get('color')):
                    if effect and 'tint' in effect:
                        effect['tint'] = swap(effect['tint'], part)
        path.write_text(dump(symbol) + '\n')
    for (old, new), n in sorted(changed.items(), key=lambda x: -x[1]):
        print(f'{old} → {new}: {n}')


if __name__ == '__main__':
    main()
