# Video inside Flash files

Some scene files carry the shot's **animatic** (storyboard panels timed to
the dialogue) as an embedded video: `DOMVideoItem` in `DOMDocument.xml`,
with its data in `bin/M <n> <time>.dat`. Found in `MLP924_026` (2026-12-08):
`MLP924_026.flv`, 768×432, 24 fps, 9.96 s. Not part of a character, so
Flank doesn't convert it. This is how to get it out by hand.

The `.dat` is not an FLV file. Its layout (little-endian):

| Bytes | What |
|---|---|
| 0–1 | `03 04` |
| 11–18 | frames per second, a double (24.0) |
| 37–44 | length in seconds, a double (9.958) |
| … | an index, one 17-byte entry per frame: offset u32, size u32, `1` u32, kind u32 (5 = keyframe, 4 = in-between), one byte |
| 4144… | the frames, raw VP6, back to back; an entry's offset counts from here |

The index starts at the entry whose offset is 0. To find the frames' start,
look for the first keyframe: VP6 keyframes hold the picture size in 16-pixel
blocks, here `1b 30 1b 30` (27 × 48 blocks), two bytes after the frame
starts. Wrap each frame in an FLV video tag (codec byte `0x14` for
keyframes, `0x24` otherwise, then one `00` byte) and ffmpeg decodes all of it.

## Sound

The shot's dialogue track sits beside it as `DOMSoundItem` (here
`MLP924_026.aif`, `bin/M 1 ….dat`). Despite the `.aif` name, the `.dat` is
raw PCM with no header, little-endian, in the item's `format`
(`44kHz 16bit Stereo`); its length is exactly the item's `dataLength`.
`ffmpeg -f s16le -ar 44100 -ac 2 -i 'M 1 ….dat' out.wav` reads it.
