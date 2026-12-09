"""Writing a symbol object as a folder (format/symbol-object.md, "The folder").

    <name>/
      object.json                     flank, source, root, brushes, notes
      symbols/<symbol name>.json      one per symbol: its length and keys
      drawings/<symbol>/<piece>.json  one per drawing, named where it's first used
      README.md                       how to read the above, for whoever opens it

The converter builds the object in memory with drawings keyed by
fingerprint (so identical drawings are stored once); this gives each a
readable path instead and writes the files. render/document.py reads them.
"""
import json
import re
import shutil
from pathlib import Path


def safe(text):
    """Usable as a file or folder name on any system."""
    return re.sub(r'[<>:"\\|?*\x00-\x1f]', '_', text).strip().rstrip('.') or '_'


def drawing_paths(doc):
    """{fingerprint: readable path}: each drawing is named after the symbol and
    piece that first show it ('TS_Eye/pupil'); repeats get _2, _3."""
    paths, taken = {}, set()

    def give(drawing_id, wanted):
        if drawing_id in paths:
            return
        path, n = wanted, 2
        while path.lower() in taken:              # some systems ignore case in file names
            path, n = f'{wanted}_{n}', n + 1
        paths[drawing_id] = path
        taken.add(path.lower())

    for symbol_name, symbol in doc['symbols'].items():
        for key in symbol['keys']:
            for piece in key['pieces']:
                where = f'{safe(symbol_name.split("/")[-1])}/{safe(piece.get("id", "drawing"))}'
                if 'drawing' in piece:
                    give(piece['drawing'], where)
                for i, morph in enumerate(piece.get('tween', {}).get('morph', [])):
                    give(morph, f'{where} morph {"ab"[i]}')
    for brush_id, brush in doc.get('brushes', {}).items():
        for i, art in enumerate(brush['art'], 1):
            give(art, f'_brushes/{brush_id} art {i}')
    return paths


def dump(value, indent=0):
    """JSON with one thing per line, except short lists of plain values (a
    matrix, an edge, a color) which stay on one line."""
    pad = ' ' * indent
    if isinstance(value, dict):
        if not value:
            return '{}'
        return '{\n' + ',\n'.join(f'{pad} {json.dumps(k)}: {dump(v, indent + 1)}'
                                  for k, v in value.items()) + '\n' + pad + '}'
    if isinstance(value, list):
        if all(not isinstance(v, (dict, list)) for v in value):
            return json.dumps(value)
        return '[\n' + ',\n'.join(pad + ' ' + dump(v, indent + 1) for v in value) + '\n' + pad + ']'
    return json.dumps(value)


README = """# {root}

A Flank symbol object, converted from {source}. Everything is a symbol:
the character, its head, an eye. Full description: Flank's
`format/symbol-object.md`.

- `object.json`: where to start (`root`), brushes, and `notes` on anything
  the converter couldn't carry over.
- `symbols/`: one file per symbol: `length` in frames, and `keys`. A key
  shows `pieces` from `frame` for `duration` frames. `labels` on a key are
  the artists' own frame names from Flash ("a,e,i", "no top lashes").
- `drawings/`: one file per drawing, named after the symbol and piece that
  first show it. A piece's `"drawing"` is that path without `.json`.

Reading a key:

- Pieces are listed **back to front**: later pieces cover earlier ones.
  The same `id` in two keys is the same piece.
- A piece showing a symbol says which of its frames: `start`, then `loop`
  (`loop`, `play once` or `single frame`). So one symbol frame can be shown
  by many keys: search `symbols/` for `"symbol": "<name>"` to see who uses
  a symbol, and which frames.
  Each key counts from its own `frame`: a piece with `start: 3` and
  `play once` shows symbol frame 3 on the key's first frame, 4 on the
  next, and so on, whatever earlier keys showed. `play once` stops on the
  symbol's last frame; `loop` and `single frame` wrap around past it.
  A parent's frame drives everything inside it: a piece on `single
  frame` freezes the whole symbol it shows, nested symbols included.
- `matrix` is `[a, b, c, d, x, y]` in **pixels**, y down. Numbers can be
  written either way: `6` and `6.0` are the same.
- `mask: "m20"` marks a piece as a mask: it isn't drawn, its shape is
  mask `m20` for this key. `clip: "m20"` pieces only show inside it.
  (The eyes use this: pupils clipped to the eye white.)
- `group: "g3"`: pieces that were one Flash group; it changes nothing
  in the picture.
- `hidden: true`: on a layer the artist switched off in Flash. Exports
  still drew it; renderers draw it too unless asked not to.
- `color` is a Flash color effect: `tint` + `amount`, `alpha`, or
  `multiply` + `add`.
- `tween`: the piece moves during its key (Flash's classic tween).
  `matrix` and `color` are where it starts, `tween.to` where it ends.
  `tween.frame` and `tween.length` are frames of **this symbol's
  timeline**, not counted from the key: one tween can run across several
  keys, which all say the same `tween.frame`. Moving keys in time means
  moving their `tween.frame` too. `morph` is a shape tween: two drawings
  blended from one to the other.
- A symbol can grow: add keys after the last one and raise `length`.
- Unused symbols and drawings are allowed; they just aren't drawn.

Reading a drawing:

- `edges` are `[fill on the left, fill on the right, stroke, path]`,
  numbered from `fills` and `strokes`; `0` means none.
- A path is Flash's: `!x y` move, `|x y` line, `[cx cy x y` curve, in
  **twips** (20 twips = 1 pixel). `S1`, `S2`… are selection marks Flash
  leaves behind: they draw nothing and can be ignored.
- Only colors start with `#`.
"""


def write(doc, folder):
    """Write the object as a folder. Replaces symbols/ and drawings/ of an
    earlier conversion in the same place; refuses a folder that isn't one."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()) and not (folder / 'object.json').exists():
        raise SystemExit(f'{folder} exists and is not a converted object: not writing into it')
    for old in ('symbols', 'drawings'):
        if (folder / old).exists():
            shutil.rmtree(folder / old)
    paths = drawing_paths(doc)

    def renamed(piece):
        piece = dict(piece)
        if 'drawing' in piece:
            piece['drawing'] = paths[piece['drawing']]
        if 'morph' in piece.get('tween', {}):
            piece['tween'] = dict(piece['tween'], morph=[paths[m] for m in piece['tween']['morph']])
        return piece

    files = {}
    top = {k: v for k, v in doc.items() if k not in ('symbols', 'drawings')}
    if 'brushes' in top:
        top['brushes'] = {b: dict(brush, art=[paths[a] for a in brush['art']]) for b, brush in top['brushes'].items()}
    files['object.json'] = top
    source = doc.get('source', {})
    files['README.md'] = README.format(root=doc.get('root', ''),
                                       source=f"`{source.get('file', '?')}` (symbol `{source.get('symbol', '?')}`)")
    for name, symbol in doc['symbols'].items():
        keys = [dict(key, pieces=[renamed(p) for p in key['pieces']]) for key in symbol['keys']]
        files['symbols/' + '/'.join(safe(part) for part in name.split('/')) + '.json'] = \
            {'name': name, **dict(symbol, keys=keys)}
    for drawing_id, drawing in doc['drawings'].items():
        if drawing_id in paths:                    # only drawings something uses
            files[f'drawings/{paths[drawing_id]}.json'] = drawing
    for path, content in files.items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content if isinstance(content, str) else dump(content) + '\n')
    return len(files)
