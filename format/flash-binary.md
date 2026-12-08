# Binary Flash files (pre-CS5): what the bytes mean

What `convert/binary.py` reads. Started from FLA-RE's `mfc/FORMAT.md`
(the object walk, verified byte-exact there on 5,847 of 5,864 streams); the
parts marked **Flank** were decoded on 2026-12-08 by matching binary files
against XFL copies of the same rigs:

- `!old!/stk_c01_twilight_sparkle_….fla` (binary) ↔ `fla/stk_c01_twilight_sparkle.fla` (XFL)
- `fla/509_C23_Lotus_Blossom.fla` (binary, holds Princess Twilight) ↔ `fla/STK_C23_Princess_Twilight_Sparkle.fla`

The copies are different revisions, so a few parts differ for real (a
re-registered ear, a reordered horn chart, an older mane drawing).

## The container

An OLE2 compound file (`D0 CF 11 E0` at the start). Streams:

- `Contents`: the library list. Each entry has a stream name (a length byte,
  then UTF-16), the library name (CString), and a `u32` symbol id. Folders
  aren't decoded yet, so two symbols can share a name; Flank adds the
  stream name to repeats: `STOCK*vert5s (Symbol 455)`.
- `Symbol N` / `S N <time>`: one library symbol each. `Page N` / `P N <time>`:
  the scenes (`Page 1` is usually `Scene 1`).
- `Media N` / `M N <time>`: bitmaps and sounds (not read yet).

Old files name symbols with `*` where later ones use `_` (`TS*Head` →
`TS_Head`). Flank keeps the names exactly as written.

## The object walk

Every symbol stream is an MFC `CArchive`: a tree of objects read front to
back from byte 1 (byte 0 is always `01`). Each object starts with a `u16`:

- `0x0000`: no object (also ends every list of children)
- `0xFFFF`: a class seen for the first time: `u16 schema, u16 length, ASCII
  name`. The class takes the next index, then the object takes the next.
- `0x8000 | n`: a new object of class `n`
- anything else: the object with that index, read earlier

Text is an MFC `CString`: `FF FE FF`, then a length (`FF` → `u16` follows,
`FFFF` → `u32`), then UTF-16.

Drawable objects (`CPic…`) start with `u8 version, u8 flags`, then their
children until `0x0000`, then `i32 x, i32 y` (**Flank: the pivot, in the
parent's coordinates, in twips**; `0x80000000` means unset), then 2 bytes.
Placed objects then have `u8 kind` and a matrix (`4 × i32` 16.16 for a–d,
`2 × i32` twips for tx, ty).

## Classes

| Class | After the header |
|---|---|
| `CPicPage` | 9 bytes, `u32 n`, `n × 8` bytes of ruler guides. Children: layers, **bottom first**. |
| `CPicLayer` | `u8`, name, 19 bytes, `u8 kind`, an object (its parent: the mask or folder layer; may be written right here the first time), 2 bytes. |
| `CPicFrame` | placed, a drawing (the layer's loose shapes), then the frame tail (below). Children: groups, instances, text. |
| `CPicShape` | placed, a drawing. **With children it's a group.** |
| `CPicSymbol` | placed, 29 bytes (below), instance name, `u32 symbol id`, 7 bytes. |
| `CPicSprite` | a movie clip: like `CPicSymbol` with 6 bytes, then 17 bytes, 2 strings, 21 or 22 bytes, component XML, 1 byte. |
| `CPicText` | placed, `4 × i32` box, 8 bytes, a string, text runs, more strings, 2 or 3 bytes. |
| `CPicBitmap` | placed, `u16 media id`, 1 byte. |
| `CPicMorphShape`, `CMorphSegment`, `CMorphCurve`, `CMorphHintItem`, `CObList` | shape-tween data; no `CPic` header. See FLA-RE's notes. |

**Layer kinds (Flank):** 0 normal, 1 guide, 3 folder, 4 mask.

## Frame tail

```
24 bytes   the head (below)
CString    label
16 bytes, CString
12 bytes   [8]: 1 = the label is a comment, 0 = a name
object     shape tween data (CPicMorphShape) or none
4 bytes, object (shape hints) or none, CString
20 bytes   [16:20] ≠ 0 → custom eases follow: 6 curves (all, position,
           rotation, scale, color, filters), each u32 n, then n points of
           6 doubles: handle in (x, y), anchor (x, y), handle out (x, y)
```

**The 24-byte head (Flank):**

| Bytes | Meaning |
|---|---|
| `[1:3]` | `u16` length in frames. **0 happens:** a frame that takes no time and never shows. Skip it, or every later frame on the layer lands one late (FLA-RE's `bin2xfl` made it 1). |
| `[3]` | tween: 0 none, 1 motion (classic), 2 shape |
| `[4]` | flags; bit 0 = orient to path |
| `[5:7]` | `i16` ease (`acceleration`, -100 … 100). Stays set after a tween is removed: only counts when `[3]` is 1. |
| `[13]` | extra rotation: 0 and 3 seen, both meaning none. Clockwise and counter-clockwise not seen yet (Flank notes them). |

## Instance block (29 bytes after the matrix)

| Bytes | Meaning |
|---|---|
| `[0:2]` | `u16` first frame |
| `[2:4]` | `u16` loop: **0 loop, 1 play once, 2 single frame** (Flank; ~5,000 matches) |
| `[4]` | always `01` so far |
| `[5:21]` | **the color transform (Flank):** four channels in the order alpha, red, green, blue; each `i16` multiplier (×256) and `i16` offset |
| `[21]` | the color mode the artist picked: 0 none, 1 brightness, 2 tint, 4 alpha |
| `[23:25]` | `i16` its amount, in percent |
| `[25:28]` | the tint color |

The multipliers and offsets are already the finished transform, so Flank
uses only those.

## Drawings

```
u8 5, u32 edge count
u16 n fills:   RGBA, u8 type, u8 flags, then by type:
                 0x10 / 0x12 / 0x13 gradients: 6 × i32 matrix, u8 n stops,
                 8 bytes, n × (u8 ratio, RGBA)
                 0x40–0x43 bitmap fill: 6 × i32 matrix, u16 media id
u16 n strokes: RGBA, u16 weight (twips), 10 bytes (caps and joins: not
               decoded yet), a fill
edges until a 0 byte
u32 n, n × 32 bytes   the original cubic curves (not needed)
```

Edge type byte: bits 0–1 move size, 2–3 control size, 4–5 end size (0 none,
1 = 4 bytes, 2 = 8 bytes, 3 = 2 × i16 / 2), bit 6 new styles follow (stroke,
left fill, right fill), bit 7 styles are `u8` (else `u16`). Coordinates are
twips, relative to the pen.

## Not decoded yet

- Library folders in `Contents`.
- Stroke caps and joins (Flank assumes round).
- Version-5 objects and some components (about 0.5% of streams across 61
  stock files fail to read; the converter notes each one).
- Two large files (`stk_c20_incidental_ponies`, `…_unicorns`) that the
  OLE2 reader refuses ("incorrect end of DIFAT").
