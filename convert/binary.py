"""Binary (pre-CS5) Flash files → the same XML elements the XFL reader gives.

Used by flash.py; the converter never knows which kind of file it read.
Layout of the bytes: ../format/flash-binary.md.

Reworked from FLA-RE's mfc/walk.py (the object walk, verified byte-exact
there). Instance colors, loop modes, pivots, tweens and eases were decoded
for Flank by matching binary files against XFL copies of the same rigs.
"""
import re
import struct
import xml.etree.ElementTree as ET

import olefile

FLASH_NAMESPACE = '{http://ns.adobe.com/xfl/2008/}'
UNSET = -0x80000000                 # a point Flash never set
LOOP_MODES = {0: 'loop', 1: 'play once', 2: 'single frame'}
LAYER_KINDS = {0: 'normal', 1: 'guide', 3: 'folder', 4: 'mask'}
EASE_TARGETS = ('all', 'position', 'rotation', 'scale', 'color', 'filters')


def tag(name):
    return FLASH_NAMESPACE + name


class BadStream(Exception):
    pass


# ── the object walk (MFC CArchive) ──────────────────────────────────────────

class Archive:
    """Reads one stream: a tree of objects, front to back, no guessing."""

    def __init__(self, data):
        self.data, self.at = data, 1          # byte 0 is always 01
        self.classes, self.objects, self.next_index = {}, {}, 1

    def u8(self):
        self.at += 1
        return self.data[self.at - 1]

    def unpack(self, fmt):
        values = struct.unpack_from(fmt, self.data, self.at)
        self.at += struct.calcsize(fmt)
        return values if len(values) > 1 else values[0]

    def raw(self, n):
        self.at += n
        return self.data[self.at - n:self.at]

    def text(self):
        """MFC CString: FF FE FF marks UTF-16; lengths grow FF → u16 → u32."""
        size, utf16 = self.u8(), False
        if size == 0xFF:
            wide = self.unpack('<H')
            if wide != 0xFFFE:
                return self.raw(wide).decode('latin1')
            utf16, size = True, self.u8()
        if size == 0xFF:
            size = self.unpack('<H')
            if size == 0xFFFF:
                size = self.unpack('<I')
        return self.raw(size * 2).decode('utf-16-le') if utf16 else self.raw(size).decode('latin1')

    def matrix(self):
        a, b, c, d, tx, ty = self.unpack('<6i')
        return (a / 65536, b / 65536, c / 65536, d / 65536, tx / 20, ty / 20)

    def read_object(self):
        """One object and everything inside it, or None for the end-of-list mark."""
        start, mark = self.at, self.unpack('<H')
        if mark == 0:
            return None
        if mark == 0xFFFF:                             # a class seen for the first time
            _schema, length = self.unpack('<HH')
            kind = self.raw(length).decode('ascii')
            self.classes[self.next_index] = kind
            self.next_index += 1
        elif mark & 0x8000:                            # another object of a known class
            kind = self.classes.get(mark & 0x7FFF)
            if kind is None:
                raise BadStream(f'unknown class {mark:#x} at byte {start}')
        else:                                          # an object we already read
            if mark not in self.objects:
                raise BadStream(f'unknown object {mark} at byte {start}')
            return self.objects[mark]
        obj = {'class': kind}
        self.objects[self.next_index] = obj
        self.next_index += 1
        if kind in PLAIN_READERS:                      # plain classes: no drawable header
            PLAIN_READERS[kind](self, obj)
            return obj
        obj['version'], obj['flags'] = self.u8(), self.u8()
        obj['children'] = []
        while (child := self.read_object()) is not None:
            obj['children'].append(child)
        obj['point'] = self.unpack('<ii')              # pivot, in the parent's twips
        self.raw(2)
        if kind not in READERS:
            raise BadStream(f'no reader for {kind}')
        READERS[kind](self, obj)
        return obj


def read_placed(archive, obj):
    obj['kind'] = archive.u8()
    obj['matrix'] = archive.matrix()


def read_xy(archive, precision):
    """A coordinate pair in twips, in one of three sizes."""
    if precision == 1:
        fx, ix, fy, iy = archive.unpack('<BbBb')
        return ix + fx / 256, iy + fy / 256
    if precision == 2:
        pair = []
        for _ in range(2):
            b = archive.raw(4)
            whole = b[1] | b[2] << 8 | b[3] << 16
            if whole >= 0x800000:
                whole -= 0x1000000
            pair.append(whole + b[0] / 256)
        return tuple(pair)
    if precision == 3:
        x, y = archive.unpack('<hh')
        return x / 2, y / 2
    raise BadStream(f'bad coordinate size {precision} at byte {archive.at}')


def read_fill(archive):
    rgba = tuple(archive.raw(4))
    kind, _flags = archive.u8(), archive.u8()
    fill = {'rgba': rgba, 'type': kind}
    if kind == 0:
        return fill
    if kind in (0x10, 0x12, 0x13):                     # linear, radial, focal radial
        a, b, c, d, tx, ty = archive.unpack('<6i')
        fill['matrix'] = (a / 65536, b / 65536, c / 65536, d / 65536, tx / 20, ty / 20)
        count = archive.u8()
        archive.raw(8)
        fill['stops'] = [(archive.u8(), tuple(archive.raw(4))) for _ in range(count)]
        return fill
    if kind in (0x40, 0x41, 0x42, 0x43):               # bitmap fills
        archive.raw(24)
        fill['media'] = archive.unpack('<H')
        return fill
    raise BadStream(f'unknown fill type {kind:#x} at byte {archive.at - 2}')


def read_shape(archive, obj):
    """Fills, strokes and edges. Edges become (style, commands) runs."""
    if archive.u8() != 5:
        raise BadStream(f'shape version at byte {archive.at - 1}')
    archive.unpack('<I')                               # edge count
    obj['fills'] = [read_fill(archive) for _ in range(archive.unpack('<H'))]
    obj['strokes'] = []
    for _ in range(archive.unpack('<H')):
        rgba, weight = tuple(archive.raw(4)), archive.unpack('<H') / 20
        archive.raw(10)                                # caps, joins, scaling: not decoded yet
        obj['strokes'].append({'rgba': rgba, 'weight': weight, 'fill': read_fill(archive)})
    commands, x, y, style = [], 0.0, 0.0, (0, 0, 0)
    while (edge_type := archive.u8()) != 0:
        if edge_type & 0x40:                           # new styles: stroke, left fill, right fill
            if edge_type & 0x80:
                style = (archive.u8(), archive.u8(), archive.u8())
            else:
                style = tuple(value & 0x7FFF for value in archive.unpack('<3H'))
        move, control, to = edge_type & 3, (edge_type >> 2) & 3, (edge_type >> 4) & 3
        if move:
            dx, dy = read_xy(archive, move)
            x, y = x + dx, y + dy
            commands.append(('!', style, x, y))
        if control:
            cx, cy = read_xy(archive, control)
            cx, cy = cx + x, cy + y
        ex, ey = read_xy(archive, to)
        ex, ey = ex + x, ey + y
        commands.append(('[', style, cx, cy, ex, ey) if control else ('|', style, ex, ey))
        x, y = ex, ey
    obj['edges'] = commands
    archive.raw(32 * archive.unpack('<I'))             # the original cubic curves: not needed


def read_frame(archive, obj):
    read_placed(archive, obj)
    read_shape(archive, obj)                           # the layer's loose drawing
    obj['head'] = archive.raw(24)
    obj['label'] = archive.text()
    archive.raw(16)
    archive.text()
    obj['label_kind'] = archive.raw(12)[8]
    obj['morph'] = archive.read_object()               # shape tween data, or None
    archive.raw(4)
    archive.read_object()                              # shape hints, or None
    archive.text()
    tail = archive.raw(20)
    if struct.unpack_from('<I', tail, 16)[0]:          # custom eases follow
        obj['eases'] = []
        for _ in EASE_TARGETS:
            count = archive.unpack('<I')
            numbers = archive.unpack(f'<{6 * count}d') if count else ()
            numbers = numbers if isinstance(numbers, tuple) else (numbers,)
            obj['eases'].append([numbers[i:i + 6] for i in range(0, len(numbers), 6)])


def read_instance(archive, obj):
    read_placed(archive, obj)
    block = archive.raw(29)
    obj['first_frame'], obj['loop'] = struct.unpack_from('<HH', block, 0)
    obj['color'] = block[4:]
    obj['instance_name'] = archive.text()
    obj['symbol_id'] = archive.unpack('<I')
    archive.raw(7 if obj['class'] == 'CPicSymbol' else 6)


def read_movie_clip(archive, obj):
    read_instance(archive, obj)
    archive.raw(17)
    archive.text()
    archive.text()
    # 21 or 22 bytes here (FLA-RE saw both): take the one that lands on a string mark.
    archive.raw(21 if archive.data[archive.at + 21:archive.at + 24] == b'\xff\xfe\xff' else 22)
    archive.text()                                     # component settings (XML)
    archive.raw(1)


def read_layer(archive, obj):
    archive.u8()
    obj['name'] = archive.text()
    archive.raw(19)
    obj['layer_kind'] = archive.u8()
    obj['linked'] = archive.read_object()              # masked layers: their mask layer
    archive.raw(2)


def read_page(archive, obj):
    archive.raw(9)
    archive.raw(8 * archive.unpack('<I'))              # ruler guides


def read_text(archive, obj):
    read_placed(archive, obj)
    obj['box'] = archive.unpack('<4i')                 # twips
    archive.raw(8)
    archive.text()
    obj['runs'] = []
    while (count := archive.unpack('<H')) != 0:
        archive.u8()
        size = archive.unpack('<H') / 20
        font = archive.raw(archive.u8() * 2).decode('utf-16-le')
        rgba = tuple(archive.raw(4))
        archive.raw(35)
        characters = archive.raw(count * 2).decode('utf-16-le')
        obj['runs'].append({'text': characters, 'font': font, 'size': size, 'rgba': rgba})
    archive.text()
    archive.raw(8)
    archive.text()
    archive.text()

    # 2 bytes here in 2014 files, 3 in 2009 ones: take the one that keeps the walk aligned.
    def aligned(at):
        two = archive.data[at:at + 2]
        return (two == b'\x00\x00' and archive.data[at + 5:at + 6] == b'\x80'
                or two[1:2] == b'\x80' or two == b'\xff\xff')
    archive.raw(2 if aligned(archive.at + 2) else 3)


def read_bitmap(archive, obj):
    read_placed(archive, obj)
    obj['media'] = archive.unpack('<H')
    archive.raw(1)


def read_morph(archive, obj):
    archive.u8()
    archive.matrix()
    archive.matrix()
    archive.raw(8)
    for _ in range(archive.unpack('<H')):
        archive.read_object()
    archive.raw(2)
    for _ in range(archive.unpack('<H')):
        read_fill(archive)
    for _ in range(archive.unpack('<H')):
        archive.raw(4 + 2 + 4)


def read_morph_segment(archive, obj):
    archive.raw(32)
    for _ in range(archive.unpack('<H')):
        archive.read_object()


def read_list(archive, obj):
    obj['items'] = [archive.read_object() for _ in range(archive.unpack('<H'))]


READERS = {'CPicPage': read_page, 'CPicLayer': read_layer, 'CPicFrame': read_frame,
           'CPicShape': lambda a, o: (read_placed(a, o), read_shape(a, o)),
           'CPicSymbol': read_instance, 'CPicSprite': read_movie_clip,
           'CPicText': read_text, 'CPicBitmap': read_bitmap}
PLAIN_READERS = {'CPicMorphShape': read_morph, 'CMorphSegment': read_morph_segment,
                 'CMorphCurve': lambda a, o: a.raw(36), 'CMorphHintItem': lambda a, o: a.raw(20),
                 'CObList': read_list}


# ── objects → XFL-shaped elements ───────────────────────────────────────────

def number(value):
    return ('%.4f' % value).rstrip('0').rstrip('.') or '0'


def add_matrix(parent, m, wrapper='matrix'):
    a, b, c, d, tx, ty = m
    holder = ET.SubElement(parent, tag(wrapper))
    ET.SubElement(holder, tag('Matrix'), a=number(a), b=number(b), c=number(c),
                  d=number(d), tx=number(tx), ty=number(ty))


def color_and_alpha(rgba):
    return '#%02X%02X%02X' % rgba[:3], number(rgba[3] / 255)


def add_fill(parent, fill):
    if fill['type'] in (0x10, 0x12, 0x13):
        gradient = ET.SubElement(parent, tag('LinearGradient' if fill['type'] == 0x10 else 'RadialGradient'))
        add_matrix(gradient, fill['matrix'])
        for ratio, rgba in fill['stops']:
            color, alpha = color_and_alpha(rgba)
            ET.SubElement(gradient, tag('GradientEntry'), color=color, alpha=alpha, ratio=number(ratio / 255))
    elif fill['type'] & 0x40:
        ET.SubElement(parent, tag('BitmapFill'))       # the converter notes it as unsupported
    else:
        color, alpha = color_and_alpha(fill['rgba'])
        ET.SubElement(parent, tag('SolidColor'), color=color, alpha=alpha)


def shape_element(obj, element_name='DOMShape'):
    """A drawing, with its edges grouped into runs of one style, like XFL's."""
    shape = ET.Element(tag(element_name))
    if obj.get('matrix') and obj['matrix'] != (1, 0, 0, 1, 0, 0):
        add_matrix(shape, obj['matrix'])
    fills = ET.SubElement(shape, tag('fills'))
    for index, fill in enumerate(obj['fills'], 1):
        add_fill(ET.SubElement(fills, tag('FillStyle'), index=str(index)), fill)
    strokes = ET.SubElement(shape, tag('strokes'))
    for index, stroke in enumerate(obj['strokes'], 1):
        solid = ET.SubElement(ET.SubElement(strokes, tag('StrokeStyle'), index=str(index)),
                              tag('SolidStroke'), weight=number(stroke['weight']))
        add_fill(ET.SubElement(solid, tag('fill')), stroke['fill'])
    edges = ET.SubElement(shape, tag('edges'))
    run, run_style, pen = [], None, (0.0, 0.0)
    def close_run():
        if run and len(run) > 1:
            stroke, left, right = run_style
            attributes = {'edges': ''.join(run)}
            if stroke: attributes['strokeStyle'] = str(stroke)
            if left: attributes['fillStyle0'] = str(left)
            if right: attributes['fillStyle1'] = str(right)
            ET.SubElement(edges, tag('Edge'), **attributes)
    for command in obj['edges']:
        kind, style, *points = command
        if style != run_style:
            close_run()
            run, run_style = [f'!{number(pen[0])} {number(pen[1])}'], style
        if kind == '!':
            if run and run[-1].startswith('!'):
                run.pop()                              # a move right after a move
            run.append(f'!{number(points[0])} {number(points[1])}')
        else:
            run.append(kind + ' '.join(number(v) for v in points))
        pen = points[-2:]
    close_run()
    return shape


def instance_color(block):
    """The 25 color bytes → XFL Color attributes, or None when there's no effect."""
    alpha, red, green, blue = (struct.unpack_from('<hh', block, 1 + 4 * i) for i in range(4))
    channels = {'red': red, 'green': green, 'blue': blue, 'alpha': alpha}
    attributes = {}
    for name, (multiplier, offset) in channels.items():
        if multiplier != 256:
            attributes[name + 'Multiplier'] = number(multiplier / 256)
        if offset:
            attributes[name + 'Offset'] = str(offset)
    return attributes or None


def local_point(matrix, point):
    """The pivot, from the parent's twips into the instance's own pixels."""
    a, b, c, d, tx, ty = matrix
    x, y = point[0] / 20 - tx, point[1] / 20 - ty
    det = a * d - b * c
    if abs(det) < 1e-9:
        return None
    return ((d * x - c * y) / det, (-b * x + a * y) / det)


class Builder:
    def __init__(self, symbol_names):
        self.symbol_names = symbol_names               # symbol id → library name
        self.notes = set()

    def symbol(self, name, page):
        item = ET.Element(tag('DOMSymbolItem'), name=name)
        timeline = ET.SubElement(ET.SubElement(item, tag('timeline')), tag('DOMTimeline'), name=name)
        layers_xml = ET.SubElement(timeline, tag('layers'))
        layers = self.layers_top_first(page)
        position = {id(layer): i for i, layer in enumerate(layers)}
        for layer in layers:
            kind = LAYER_KINDS.get(layer['layer_kind'])
            if kind is None:
                self.notes.add(f'layer kind {layer["layer_kind"]} in {name}: read as normal')
                kind = 'normal'
            attributes = {'name': layer['name']}
            if kind != 'normal':
                attributes['layerType'] = kind
            mask = mask_of(layer)
            if mask is not None and id(mask) in position:
                attributes['parentLayerIndex'] = str(position[id(mask)])
            layer_xml = ET.SubElement(layers_xml, tag('DOMLayer'), **attributes)
            frames_xml = ET.SubElement(layer_xml, tag('frames'))
            index = 0
            for frame in layer['children']:
                duration = struct.unpack_from('<H', frame['head'], 1)[0]
                if duration == 0:
                    continue                           # a frame that takes no time: never shows
                frames_xml.append(self.frame(name, layer['name'], frame, index, duration))
                index += duration
        return item

    @staticmethod
    def layers_top_first(page):
        """Binary pages list layers bottom first, and a mask may only appear
        inside the layer it masks; XFL lists every layer, top first."""
        listed, seen = [], set()
        for layer in page['children']:
            if layer['class'] == 'CPicLayer' and id(layer) not in seen:
                seen.add(id(layer))
                listed.append(layer)
        for layer in list(listed):
            mask = mask_of(layer)
            if mask is not None and id(mask) not in seen:
                seen.add(id(mask))
                listed.insert(listed.index(layer) + 1, mask)   # a mask sits above what it masks
        return listed[::-1]

    def frame(self, symbol_name, layer_name, frame, index, duration):
        head = frame['head']
        attributes = {'index': str(index), 'duration': str(duration)}
        if frame['label']:
            attributes['name'] = frame['label']
            attributes['labelType'] = 'comment' if frame['label_kind'] else 'name'
        tween_kind = head[3]
        where = f'{symbol_name} (layer {layer_name})'
        if tween_kind == 1:
            attributes['tweenType'] = 'motion'
            acceleration = struct.unpack_from('<h', head, 5)[0]
            if acceleration:
                attributes['acceleration'] = str(acceleration)
            if head[13] not in (0, 3):                 # 0 and 3: no extra turns
                self.notes.add(f'tween rotation code {head[13]} in {where}: not decoded, ignored')
            if frame.get('eases'):
                attributes['hasCustomEase'] = 'true'
        elif tween_kind == 2:
            attributes['tweenType'] = 'shape'
        elif tween_kind:
            self.notes.add(f'tween kind {tween_kind} in {where}: not decoded, ignored')
        frame_xml = ET.Element(tag('DOMFrame'), **attributes)
        if tween_kind == 1 and frame.get('eases'):
            self.add_eases(frame_xml, frame['eases'], where)
        elements = ET.SubElement(frame_xml, tag('elements'))
        if frame['edges']:
            elements.append(shape_element(frame))      # loose drawing: always under the rest
        self.add_elements(elements, frame['children'])
        return frame_xml

    def add_eases(self, frame_xml, curves, where):
        """Binary keeps each curve as (handle in, anchor, handle out) per point;
        XFL writes anchor, handle, handle, anchor..."""
        holder = ET.SubElement(frame_xml, tag('tweens'))
        def points(curve):
            out = []
            for i, (ix, iy, ax, ay, ox, oy) in enumerate(curve):
                if i:
                    out.append((ix, iy))
                out.append((ax, ay))
                if i < len(curve) - 1:
                    out.append((ox, oy))
            return out
        everything = points(curves[0])
        ease = ET.SubElement(holder, tag('CustomEase'), target='all')
        for x, y in everything:
            ET.SubElement(ease, tag('Point'), x=number(x), y=number(y))
        if any(points(c) != everything for c in curves[1:5] if c):
            self.notes.add(f'custom ease in {where} differs per property: only "all" carried')

    def add_elements(self, parent, children):
        for child in children:
            kind = child['class']
            if kind == 'CPicShape' and child['children']:   # a shape with children is a group
                group = ET.SubElement(parent, tag('DOMGroup'))
                add_matrix(group, child['matrix'])
                members = ET.SubElement(group, tag('members'))
                if child['edges']:
                    members.append(shape_element(child))
                self.add_elements(members, child['children'])
            elif kind == 'CPicShape':
                parent.append(shape_element(child))
            elif kind in ('CPicSymbol', 'CPicSprite'):
                parent.append(self.instance(child))
            elif kind == 'CPicText':
                left, top, right, bottom = child['box']
                text = ET.SubElement(parent, tag('DOMStaticText'),
                                     width=number((right - left) / 20), height=number((bottom - top) / 20))
                add_matrix(text, child['matrix'])
                runs = ET.SubElement(text, tag('textRuns'))
                for run in child['runs']:
                    run_xml = ET.SubElement(runs, tag('DOMTextRun'))
                    ET.SubElement(run_xml, tag('characters')).text = run['text']
                    ET.SubElement(ET.SubElement(run_xml, tag('textAttrs')), tag('DOMTextAttrs'),
                                  face=run['font'], size=number(run['size']),
                                  fillColor=color_and_alpha(run['rgba'])[0])
            elif kind == 'CPicBitmap':
                bitmap = ET.SubElement(parent, tag('DOMBitmapInstance'))
                add_matrix(bitmap, child['matrix'])
            else:
                self.notes.add(f'{kind}: not carried yet')

    def instance(self, obj):
        library_name = self.symbol_names.get(obj['symbol_id'], f'Symbol {obj["symbol_id"]}')
        attributes = {'libraryItemName': library_name}
        if obj['class'] == 'CPicSprite':
            attributes['symbolType'] = 'movie clip'
        else:
            attributes['loop'] = LOOP_MODES.get(obj['loop'], 'loop')
            if obj['first_frame']:
                attributes['firstFrame'] = str(obj['first_frame'])
        element = ET.Element(tag('DOMSymbolInstance'), **attributes)
        add_matrix(element, obj['matrix'])
        if obj['point'][0] != UNSET:
            point = local_point(obj['matrix'], obj['point'])
            if point and (abs(point[0]) > 1e-3 or abs(point[1]) > 1e-3):
                holder = ET.SubElement(element, tag('transformationPoint'))
                ET.SubElement(holder, tag('Point'), x=number(point[0]), y=number(point[1]))
        color = instance_color(obj['color'])
        if color:
            ET.SubElement(ET.SubElement(element, tag('color')), tag('Color'), **color)
        return element


def mask_of(layer):
    linked = layer.get('linked')
    return linked if linked and linked.get('class') == 'CPicLayer' and linked['layer_kind'] == 4 else None


# ── the file ────────────────────────────────────────────────────────────────

STREAM = re.compile(r'^(Symbol|Page|S|P) (\d+)( \d+)?$')


def library_names(contents):
    """Contents stream → {stream name: library name}. Each entry is the stream
    name as UTF-16 (length byte first), then the library name as a CString."""
    names = {}
    pattern = re.compile(rb'([\x01-\x40])((?:[A-Za-z0-9 ]\x00){1,40})\xff\xfe\xff')
    for found in pattern.finditer(contents):
        size, raw = found.group(1)[0], found.group(2)
        if len(raw) != size * 2:
            continue
        stream = raw.decode('utf-16-le')
        if not STREAM.match(stream):
            continue
        archive = Archive(contents)
        archive.at = found.end() - 3
        names[stream] = archive.text()
    return names


def read_binary(path):
    """{name: DOMSymbolItem element} for every symbol and scene, plus notes."""
    ole = olefile.OleFileIO(str(path))
    streams = ['/'.join(entry) for entry in ole.listdir()]
    names = library_names(ole.openstream('Contents').read())

    # Library names aren't unique without their folders (not decoded yet):
    # a repeated name gets its stream number.
    stream_names, used = {}, {}
    for stream in streams:
        if STREAM.match(stream):
            name = names.get(stream, stream)
            used[name] = used.get(name, 0) + 1
            stream_names[stream] = name
    for stream, name in stream_names.items():
        if used[name] > 1:
            stream_names[stream] = f'{name} ({stream})'
    symbol_names = {}
    for stream, name in stream_names.items():
        kind, number_text = STREAM.match(stream).group(1, 2)
        if kind in ('Symbol', 'S'):
            symbol_names[int(number_text)] = name

    builder = Builder(symbol_names)
    symbols = {}
    for stream, name in stream_names.items():
        try:
            page = Archive(ole.openstream(stream).read()).read_object()
        except (BadStream, struct.error, IndexError, UnicodeDecodeError) as problem:
            builder.notes.add(f'could not read {stream} ({name}): {problem}')
            continue
        symbols[name] = builder.symbol(name, page)
    return symbols, builder.notes
