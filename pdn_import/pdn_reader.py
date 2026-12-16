"""Pure-Python reader for Paint.NET 3.x/4.x/5.x (.pdn, PDN3 layout) files.

Layout: b"PDN3" | uint24 LE header length | XML header | 0x00 0x01 |
.NET binary-serialization (MS-NRBF) stream describing the Document |
per layer: pixel blocks (format byte, BE chunk size, then numbered chunks).

No third-party dependencies, so it runs inside Krita's bundled Python.
"""

import struct
import zlib

MAX_LAYERS = 1024
MAX_LAYER_BYTES = 1 << 31

BLEND_BY_INDEX = [
    "Normal", "Multiply", "Additive", "ColorBurn", "ColorDodge", "Reflect",
    "Glow", "Overlay", "Difference", "Negation", "Lighten", "Darken",
    "Screen", "Xor",
]


class PdnError(Exception):
    pass


class Layer(object):
    def __init__(self, name, visible, is_background, opacity, blend_mode,
                 width, height, bgra):
        self.name = name
        self.visible = visible
        self.is_background = is_background
        self.opacity = opacity  # 0..255
        self.blend_mode = blend_mode  # name from BLEND_BY_INDEX
        self.width = width
        self.height = height
        self.bgra = bgra  # bytes, tightly packed, BGRA, straight alpha


class PdnImage(object):
    def __init__(self, width, height, layers):
        self.width = width
        self.height = height
        self.layers = layers  # bottom to top


# ---------------------------------------------------------------- NRBF ----

class _Ref(object):
    __slots__ = ("id",)

    def __init__(self, ref_id):
        self.id = ref_id


class _Obj(object):
    def __init__(self, cls_name, obj_id):
        self.cls = cls_name
        self.id = obj_id
        self.fields = {}


class _NullRun(object):
    __slots__ = ("count",)

    def __init__(self, count):
        self.count = count


_PRIM_SIZE = {1: 1, 2: 1, 6: 8, 7: 2, 8: 4, 9: 8, 10: 1, 11: 4, 12: 8,
              13: 8, 14: 2, 15: 4, 16: 8}
_PRIM_FMT = {1: "?", 2: "B", 6: "<d", 7: "<h", 8: "<i", 9: "<q", 10: "b",
             11: "<f", 12: "<q", 13: "<Q", 14: "<H", 15: "<I", 16: "<Q"}


class _Nrbf(object):
    def __init__(self, stream):
        self.s = stream
        self.objects = {}
        self.classes = {}  # id -> (name, names, btypes, extras)
        self.root_id = None

    def _read(self, n):
        data = self.s.read(n)
        if len(data) != n:
            raise PdnError("Unexpected end of file (corrupted PDN?)")
        return data

    def _byte(self):
        return self._read(1)[0]

    def _i32(self):
        return struct.unpack("<i", self._read(4))[0]

    def _lpstring(self):
        length = 0
        for shift in range(0, 35, 7):
            b = self._byte()
            length |= (b & 0x7F) << shift
            if not b & 0x80:
                break
        else:
            raise PdnError("Invalid string length prefix")
        return self._read(length).decode("utf-8", "replace")

    def _primitive(self, ptype):
        if ptype in _PRIM_FMT:
            return struct.unpack(_PRIM_FMT[ptype], self._read(_PRIM_SIZE[ptype]))[0]
        if ptype == 3:  # char (utf-8)
            first = self._byte()
            extra = 0 if first < 0x80 else 1 if first < 0xE0 else 2 if first < 0xF0 else 3
            return (bytes([first]) + self._read(extra)).decode("utf-8", "replace")
        if ptype in (5, 18):  # decimal / string
            return self._lpstring()
        if ptype == 17:
            return None
        raise PdnError("Unknown primitive type %d" % ptype)

    def parse(self):
        while True:
            rec = self._record()
            if isinstance(rec, str) and rec == "\0end":
                return
            if self.root_id is None:
                raise PdnError("Serialized stream header missing")

    def root(self):
        return self.objects.get(self.root_id)

    # -- records ----------------------------------------------------------

    def _record(self):
        rt = self._byte()
        if rt == 0:  # SerializedStreamHeader
            self.root_id = self._i32()
            self._i32()
            self._i32()
            self._i32()
            return None
        if rt == 1:  # ClassWithId
            obj_id, meta_id = self._i32(), self._i32()
            if meta_id not in self.classes:
                raise PdnError("Unknown class metadata id")
            return self._members(obj_id, self.classes[meta_id])
        if rt in (4, 5):  # *ClassWithMembersAndTypes
            obj_id, name, names = self._class_info()
            btypes, extras = self._member_type_info(len(names))
            if rt == 5:
                self._i32()  # library id
            meta = (name, names, btypes, extras)
            self.classes[obj_id] = meta
            return self._members(obj_id, meta)
        if rt in (2, 3):
            raise PdnError("Untyped class records are not supported")
        if rt == 6:  # BinaryObjectString
            obj_id = self._i32()
            value = self._lpstring()
            self.objects[obj_id] = value
            return value
        if rt == 7:
            return self._binary_array()
        if rt == 8:  # MemberPrimitiveTyped
            return self._primitive(self._byte())
        if rt == 9:
            return _Ref(self._i32())
        if rt == 10:
            return None
        if rt == 11:
            return "\0end"
        if rt == 12:  # BinaryLibrary
            self._i32()
            self._lpstring()
            return None
        if rt == 13:
            return _NullRun(self._byte())
        if rt == 14:
            return _NullRun(self._i32())
        if rt == 15:  # ArraySinglePrimitive
            obj_id, length, ptype = self._i32(), self._i32(), self._byte()
            if ptype not in _PRIM_SIZE or not 0 <= length <= MAX_LAYER_BYTES:
                raise PdnError("Unsupported primitive array")
            data = self._read(length * _PRIM_SIZE[ptype])
            self.objects[obj_id] = data
            return data
        if rt in (16, 17):  # ArraySingleObject / ArraySingleString
            obj_id, length = self._i32(), self._i32()
            if not 0 <= length <= 1 << 20:
                raise PdnError("Implausible array length")
            items = self._values(length)
            self.objects[obj_id] = items
            return items
        raise PdnError("Unsupported NRBF record type %d" % rt)

    def _class_info(self):
        obj_id = self._i32()
        name = self._lpstring()
        count = self._i32()
        if not 0 <= count <= 4096:
            raise PdnError("Implausible member count")
        return obj_id, name, [self._lpstring() for _ in range(count)]

    def _additional_info(self, btype):
        if btype in (0, 7):
            return self._byte()
        if btype == 3:
            return self._lpstring()
        if btype == 4:
            return (self._lpstring(), self._i32())
        return None

    def _member_type_info(self, count):
        btypes = [self._byte() for _ in range(count)]
        return btypes, [self._additional_info(bt) for bt in btypes]

    def _members(self, obj_id, meta):
        name, names, btypes, extras = meta
        obj = _Obj(name, obj_id)
        self.objects[obj_id] = obj
        pending_nulls = 0
        for fname, bt, extra in zip(names, btypes, extras):
            if bt == 0:
                obj.fields[fname] = self._primitive(extra)
            elif pending_nulls:
                pending_nulls -= 1
                obj.fields[fname] = None
            else:
                value = self._record()
                if isinstance(value, _NullRun):
                    pending_nulls = value.count - 1
                    value = None
                obj.fields[fname] = value
        return obj

    def _values(self, count):
        out = []
        while len(out) < count:
            value = self._record()
            if isinstance(value, _NullRun):
                out.extend([None] * value.count)
            else:
                out.append(value)
        return out

    def _binary_array(self):
        obj_id = self._i32()
        array_type = self._byte()
        rank = self._i32()
        if not 0 < rank <= 32:
            raise PdnError("Implausible array rank")
        lengths = [self._i32() for _ in range(rank)]
        if array_type in (3, 4, 5):
            for _ in range(rank):
                self._i32()
        btype = self._byte()
        extra = self._additional_info(btype)
        total = 1
        for n in lengths:
            total *= n
        if not 0 <= total <= 1 << 20:
            raise PdnError("Implausible array length")
        if btype == 0:
            items = [self._primitive(extra) for _ in range(total)]
        else:
            items = self._values(total)
        self.objects[obj_id] = items
        return items

    # -- resolution -------------------------------------------------------

    def resolve(self, value):
        for _ in range(64):
            if not isinstance(value, _Ref):
                return value
            value = self.objects.get(value.id)
        raise PdnError("Reference cycle")

    def field(self, obj, name):
        """Member lookup tolerant of 'Class+name' / '_name' mangling."""
        obj = self.resolve(obj)
        if not isinstance(obj, _Obj):
            return None
        if name in obj.fields:
            return self.resolve(obj.fields[name])
        target = name.lstrip("_").lower()
        for key, value in obj.fields.items():
            if key.rsplit("+", 1)[-1].lstrip("_").lower() == target:
                return self.resolve(value)
        return None


# -------------------------------------------------------------- reader ----

def _blend_mode(nrbf, bitmap_layer, props):
    mode = nrbf.field(props, "blendMode")
    if isinstance(mode, _Obj):
        mode = nrbf.field(mode, "value__")
    if isinstance(mode, int) and 0 <= mode < len(BLEND_BY_INDEX):
        return BLEND_BY_INDEX[mode]

    # Paint.NET 3.x stored a blend-op object instead of an enum.
    for holder in (props, nrbf.field(bitmap_layer, "properties")):
        op = nrbf.field(holder, "blendOp")
        if isinstance(op, _Obj):
            for candidate in BLEND_BY_INDEX:
                if candidate + "BlendOp" in op.cls:
                    return candidate
    return "Normal"


def _read_pixels(stream, length):
    head = stream.read(5)
    if len(head) != 5:
        raise PdnError("Truncated pixel data")
    format_version = head[0]
    chunk_size = struct.unpack(">I", head[1:])[0]
    if chunk_size == 0 or format_version not in (0, 1):
        raise PdnError("Unsupported pixel block format")
    chunk_count = (length + chunk_size - 1) // chunk_size
    data = bytearray(length)
    seen = set()
    for _ in range(chunk_count):
        header = stream.read(8)
        if len(header) != 8:
            raise PdnError("Truncated pixel chunk")
        number, data_size = struct.unpack(">II", header)
        if number >= chunk_count or number in seen:
            raise PdnError("Invalid pixel chunk number (corrupted PDN?)")
        seen.add(number)
        raw = stream.read(data_size)
        if len(raw) != data_size:
            raise PdnError("Truncated pixel chunk")
        offset = number * chunk_size
        expected = min(chunk_size, length - offset)
        if format_version == 0:
            raw = zlib.decompress(raw, 31)  # gzip container
        if len(raw) < expected:
            raise PdnError("Pixel chunk too short")
        data[offset:offset + expected] = raw[:expected]
    return bytes(data)


def _to_bgra(raw, width, height, stride):
    bpp = stride * 8 // width
    row_len = width * bpp // 8
    if bpp == 32:
        if stride == row_len:
            return raw
        return b"".join(raw[y * stride:y * stride + row_len] for y in range(height))
    if bpp == 24:
        out = bytearray(width * height * 4)
        for y in range(height):
            row = raw[y * stride:y * stride + row_len]
            dst = y * width * 4
            out[dst:dst + width * 4:4] = row[0::3]
            out[dst + 1:dst + width * 4:4] = row[1::3]
            out[dst + 2:dst + width * 4:4] = row[2::3]
            out[dst + 3:dst + width * 4:4] = b"\xff" * width
        return bytes(out)
    raise PdnError("Unsupported pixel depth: %d bpp" % bpp)


def read_pdn(path):
    with open(path, "rb") as f:
        if f.read(4) != b"PDN3":
            raise PdnError("Not a Paint.NET PDN3 file")
        size = f.read(3)
        if len(size) != 3:
            raise PdnError("Truncated header")
        f.read(struct.unpack("<I", size + b"\x00")[0])  # XML header, unused
        if f.read(2) != b"\x00\x01":
            raise PdnError("Invalid data marker (corrupted or unsupported PDN)")

        nrbf = _Nrbf(f)
        nrbf.parse()
        doc = nrbf.root()
        width = nrbf.field(doc, "width")
        height = nrbf.field(doc, "height")
        layer_list = nrbf.field(doc, "layers")
        if not isinstance(width, int) or not isinstance(height, int) \
                or width <= 0 or height <= 0 or layer_list is None:
            raise PdnError("Unrecognised document structure")

        count = nrbf.field(layer_list, "size")
        items = nrbf.field(layer_list, "items")
        if not isinstance(count, int) or not isinstance(items, list) \
                or not 0 < count <= min(MAX_LAYERS, len(items)):
            raise PdnError("Unrecognised layer list")

        layers = []
        for i in range(count):
            bl = nrbf.resolve(items[i])
            props = nrbf.field(bl, "Layer+properties")  # BitmapLayer has its own 'properties' too
            surface = nrbf.field(bl, "surface")
            scan0 = nrbf.field(surface, "scan0")
            stride = nrbf.field(surface, "stride")
            length = nrbf.field(scan0, "length64")
            lw = nrbf.field(bl, "width") or width
            lh = nrbf.field(bl, "height") or height
            if not isinstance(stride, int) or not isinstance(length, int) \
                    or length <= 0 or length > MAX_LAYER_BYTES \
                    or stride < lw or length < lh * stride:
                raise PdnError("Invalid surface for layer %d" % i)

            raw = _read_pixels(f, length)
            layers.append(Layer(
                name=nrbf.field(props, "name") or "Layer %d" % (i + 1),
                visible=bool(nrbf.field(props, "visible")),
                is_background=bool(nrbf.field(props, "isBackground")),
                opacity=max(0, min(255, nrbf.field(props, "opacity") or 0)),
                blend_mode=_blend_mode(nrbf, bl, props),
                width=lw, height=lh,
                bgra=_to_bgra(raw, lw, lh, stride),
            ))
        return PdnImage(width, height, layers)


if __name__ == "__main__":
    import sys
    img = read_pdn(sys.argv[1])
    print("%dx%d, %d layers" % (img.width, img.height, len(img.layers)))
    for layer in img.layers:
        print("  %-30s vis=%s opacity=%d blend=%s" % (
            layer.name, layer.visible, layer.opacity, layer.blend_mode))
