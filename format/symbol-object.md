# The symbol object — draft 0

Status: **experiment** (2026-12-09). Written to get one frame on screen.
Expect it to change: nothing here is promised to stay.

One folder holds a symbol and everything it uses: the symbols inside it
and their drawings. Everything is a symbol: a character, a part and a scene
are all the same kind of thing.

## The folder

```
twilight/
  object.json                          what this is, and where to start
  symbols/TS_Tail.json                 one file per symbol
  drawings/TS_Tail/Twilight Sparkle.json   one file per drawing
  README.md                            a short guide to reading the folder
```

`object.json`:

```json
{
  "flank": 0,
  "source": { "file": "stk_c01_twilight_sparkle.fla", "symbol": "~TS_Character" },
  "root": "~TS_Character",
  "brushes": { "<id>": { ... } },
  "notes": [ "things the converter couldn't carry over" ]
}
```

- **Symbols** are in `symbols/`, one file each, named after the symbol (a
  symbol in a Flash library folder keeps that folder: `symbols/Body/TS_Eye.json`).
  The file starts with the symbol's full `"name"`, which is what pieces use.
- **Drawings** are in `drawings/`, one file each. A drawing's name is its
  path there without `.json`: `TS_Tail/Twilight Sparkle`. The converter
  names each drawing after the symbol and piece that first show it, so the
  folder says what a drawing belongs to; the last part is the artist's
  layer name (often unhelpful: "Twilight Sparkle_3"). A drawing shown in
  several places is stored once, under its first name.
- **Unused parts are allowed.** A symbol or drawing nothing places is
  simply not drawn: a library can keep spare parts (other mouths, props, a
  new character's pieces). To take something out of view, remove the
  pieces that place it; deleting its files as well is tidying, not needed.
  The converter itself writes only what the root uses.

Why a folder: you can open one part and read it, and a change shows up as
the files of that part (tested 2026-12-08: `experiments/format-test.md`).

## A symbol

```json
{
  "length": 120,
  "keys": [
    { "frame": 0, "duration": 4, "pieces": [ ... ] },
    { "frame": 4, "duration": 2, "pieces": [ ... ] }
  ]
}
```

- **Frame first.** A *key* says what the symbol shows from `frame` for
  `duration` frames. A key exists wherever anything changes, on any layer.
- **Labels.** `"labels": ["a,e,i"]` on a key carries the artists' frame
  labels and comments from Flash: what a chart frame is ("m,b,p", "no top
  lashes") or where a section starts ("Rotation", "Expressions").
- **Adding frames.** A symbol can grow: add keys after the last one and
  raise `length`. Nothing else needs to change.
- **Pieces** are listed **back to front**: list order *is* draw order.
  There are no layers in the file; a layer was only ever a place in the
  draw order.

## A piece

Every piece has an `id`. The same id in two keys means **the same piece**
(the hoof in frame 10 is the hoof in frame 11).

A piece shows a **drawing**:

```json
{ "id": "eye", "drawing": "TS_Eye/pupil", "matrix": [1, 0, 0, 1, 12.5, -40] }
```

or a **symbol**:

```json
{ "id": "hoof", "symbol": "PTS_FrontLeg_3-4_hoof", "start": 0, "loop": "loop",
  "matrix": [a, b, c, d, tx, ty], "color": { "tint": "#ED438D", "amount": 1 } }
```

- `matrix`: `[a, b, c, d, tx, ty]`, Flash's convention, pixels, y down.
  Missing means no transform.
- `start`, `loop`: which frame of the symbol shows when the key begins,
  and how it advances after that, as Flash does: `loop` (wraps around),
  `play once` (stops at the end), `single frame` (doesn't advance).
- `color`: a color effect, written the way Flash's color panel sets it:
  - `{ "tint": "#ED438D", "amount": 0.4 }`: blend toward a color (amount 1
    = that color entirely),
  - `{ "alpha": 0.2 }`: see-through,
  - both together,
  - or, when it is neither, `{ "multiply": [r, g, b, a], "add": [r, g, b,
    a] }` (Flash's "advanced": each channel times a number, plus an offset
    in 0–255).

  Missing means none. A search for a color finds the tints that use it.
- `mask: "m1"`: this piece is not drawn; its shape is mask `m1`.
- `clip: "m1"`: this piece is only visible inside mask `m1`.
- `group: "g3"`: these pieces were one Flash group (kept so it can be
  rebuilt).
- `hidden: true`: the piece's layer was switched off (the eye in Flash's
  timeline, on the layer or a folder it's in). Flash's export still draws
  it when "include hidden layers" is on, as in the show's files, so a
  renderer draws it by default; leaving it out shows what the artist last
  saw on the stage. `MLP924_026`'s painted background is one; so are
  Tirek's magic-beam pieces and Chrysalis's nostrils.
- `tween`: the piece moves during this key (below).

### Tweens

A tween is kept as **data**, not baked into frames: the piece's `matrix`
and `color` are where it starts, `tween.to` is where it ends, and the
renderer works out every frame in between.

```json
{ "id": "nose", "symbol": "TX_nose", "matrix": [1, 0, 0, 1, 10, 4],
  "tween": { "frame": 81, "length": 4,
             "to": { "matrix": [1.2, 0, 0, 1, 14, 2], "color": { "alpha": 0.5 }, "pivot": [3, 5] },
             "pivot": [3, 5], "ease": 50, "rotate": "clockwise", "turns": 1 } }
```

- `frame`, `length`: the tween runs from this frame for this many frames;
  at `frame + length` the next key takes over. (A key can be shorter than
  the tween, when another layer changes in the middle of it: `frame` says
  where the tween really began.)
- `to`: the end pose. `pivot` / `to.pivot`: the transformation point at the
  start and end (missing means `[0, 0]`); it travels in a straight line and
  the piece scales, skews and rotates around it, as Flash does.
- `ease`: missing means even speed. A number, Flash's stored
  `acceleration`: 100 is a slow start, -100 a slow end. (Yes, that way
  round: the stored sign is the opposite of what Flash's ease slider
  suggests. Found on the castle doors in `MLP823_025`.) Or custom curves, one per target (`all`, `position`,
  `rotation`, `scale`, `color`), each a chain of cubic Béziers written as
  points: anchor, handle, handle, anchor, …, from `[0, 0]` to `[1, 1]`.
- `rotate`, `turns`: extra whole turns, `clockwise` or `counter-clockwise`.
- The end key may show a different symbol (a swap): the start symbol is
  the one that moves, as in Flash.

**Shape tweens** morph a drawing. The piece keeps its real drawing (what
the artist drew on the key), and the tween carries Flash's own morph as a
pair of drawings with the same edges in the same order, start and end:

```json
{ "id": "tail", "drawing": "d81", "matrix": [1, 0, 0, 1, 22.35, 11.65],
  "tween": { "frame": 0, "length": 3, "morph": ["d82", "d83"], "ease": 50 } }
```

On the key the renderer shows `drawing`; strictly between keys it blends
every point and color of `morph[0]` toward `morph[1]`. (Flash's morph
re-samples the curves, so it is close to the real drawings, not exact:
that's why the keys use the real one, as Flash does.) The morph drawings
are in the piece's own coordinates, so `matrix` applies to them too.

A piece can also hold **text**, carried as data and not drawn (in the show
files it's production notes: rotation labels, "THIS FRAME NOT FINAL",
director notes left in scenes):

```json
{ "id": "text", "matrix": [1, 0, 0, 1, -421.8, -230.15],
  "text": { "kind": "input", "width": 287.7, "height": 121.25,
            "runs": [{ "text": "-give RD up down cycle", "font": "_typewriter",
                       "size": 20, "color": "#0000FF" }] } }
```

`kind` is Flash's: `static`, `dynamic` or `input`. Each run is a stretch of
one font, size and color; lines break with `\n`. The font name is as the
file wrote it: XFL files give the PostScript name (`Arial-Black`), binary
files the family name (`Arial Black`).

## A drawing

Stored as **edges**, exactly as Flash stores them: each edge says which fill
is on its left, which on its right, and which stroke runs along it.

```json
{
  "fills":   { "1": { "color": "#C49FE0" }, "2": { "color": "#000000", "alpha": 0.5 } },
  "strokes": { "1": { "color": "#352A4C", "weight": 1.5, "caps": "round" } },
  "edges": [ [1, 0, 0, "!1220 -340[1300 -360 1380 -300|1400 -100"] ]
}
```

- `edges`: `[fill_left, fill_right, stroke, path]`, `0` meaning none.
  `path` is Flash's own edge string: `!x y` move, `|x y` or `/x y` line,
  `[cx cy x y` or `]cx cy x y` curve, coordinates in twips (1/20 px).
  Flash writes some numbers in hex (`#F1.EE`); the converter writes them as
  decimals (`241.9297`), so in a drawing only colors start with `#`.
  (Rounded to 1/10000 twip: no visible difference.)
- Gradients: `{ "linear" | "radial": { "matrix": [...], "stops": [[ratio,
  "#color", alpha], ...] } }`, as Flash defines them.
- Closed shapes are **not** stored. A renderer builds them when it draws.

### Brushes

A stroke can use an **art brush** (Animate's Paint Brush tool): instead of
a plain line, a piece of artwork is bent along it. Chrysalis's mane in the
S9 finale is drawn this way.

```json
"strokes": { "1": { "weight": 50, "caps": "round", "brush": "bb1a41be0af" } }

"brushes": { "bb1a41be0af": { "art": ["de9769e0dcc", "d16eb58aebc"],
                              "width": 45, "height": 213,
                              "along": "bottom to top", "size": 64 } }
```

- `art`: the artwork, as ordinary drawings, **back to front** (one per
  color, so overlaps stack instead of adding up). Its box runs from 0, 0
  to `width`, `height` pixels.
- `along`: which way the stroke travels through the artwork: `left to
  right`, `right to left`, `top to bottom` or `bottom to top`. The
  artwork's length is stretched over the whole stroke.
- Across the stroke the artwork is scaled by `weight` ÷ `size`: at the size
  the brush was made for, it shows at its natural width.
- Stroke pieces that meet end to start are one stroke.

Checked by eye against the episode for `bottom to top` (Chrysalis). The
other directions and the width rule follow Illustrator's conventions and
look right on Grogar's magic swirls, but aren't proven.

## Not carried yet

Motion tweens (the newer kind, not classic), shape tweens from binary
files and ones Flash saved no morph for (noted), bitmaps, oval objects
(rectangle objects become ordinary drawings), pattern brushes (drawn as
plain strokes), drawing text,
filters, blend modes. The converter lists anything
it skipped in `notes`.
