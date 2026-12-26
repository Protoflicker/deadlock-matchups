# Valve's .vpk archives and the compiled layout/script files inside them
import hashlib
import os
import struct
import zlib

MAGIC = 0x55AA1234
IN_THIS_FILE = 0x7FFF


class Vpk:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            magic, version, size = struct.unpack("<III", f.read(12))
            if magic != MAGIC:
                raise ValueError("%s is not a .vpk file" % path)
            header = 12
            if version == 2:
                f.read(16)
                header = 28
            tree = f.read(size)
        self.start = header + size
        self.files = {}
        at = 0

        def text():
            nonlocal at
            end = tree.index(b"\0", at)
            value = tree[at:end].decode("utf-8", "replace")
            at = end + 1
            return value

        while True:
            ext = text()
            if not ext:
                break
            while True:
                folder = text()
                if not folder:
                    break
                while True:
                    name = text()
                    if not name:
                        break
                    crc, preload, archive, offset, length, _ = struct.unpack_from("<IHHIIH", tree, at)
                    at += 18
                    first = tree[at:at + preload]
                    at += preload
                    full = ("" if folder == " " else folder + "/") + name + ("" if ext == " " else "." + ext)
                    self.files[full] = (archive, offset, length, first, crc)

    def __contains__(self, name):
        return name in self.files

    def read(self, name):
        archive, offset, length, first, _ = self.files[name]
        if not length:
            return first
        path = self.path
        if archive == IN_THIS_FILE:
            offset += self.start
        else:
            path = path.replace("_dir.vpk", "_%03d.vpk" % archive)
        with open(path, "rb") as f:
            f.seek(offset)
            return first + f.read(length)


def packed(files):
    groups = {}
    for name, data in files.items():
        folder, _, leaf = name.rpartition("/")
        stem, _, ext = leaf.rpartition(".")
        groups.setdefault(ext, {}).setdefault(folder or " ", []).append((stem, data))
    tree, body = b"", b""
    for ext, folders in groups.items():
        tree += ext.encode() + b"\0"
        for folder, entries in folders.items():
            tree += folder.encode() + b"\0"
            for stem, data in entries:
                tree += stem.encode() + b"\0"
                tree += struct.pack("<IHHIIH", zlib.crc32(data), 0, IN_THIS_FILE, len(body), len(data), 0xFFFF)
                body += data
            tree += b"\0"
        tree += b"\0"
    tree += b"\0"
    head = struct.pack("<IIIIIII", MAGIC, 2, len(tree), len(body), 0, 48, 0)
    sums = hashlib.md5(tree).digest() + hashlib.md5(b"").digest()
    sums += hashlib.md5(head + tree + body + sums).digest()
    return head + tree + body + sums


def write(path, files):
    temporary = path + ".new"
    with open(temporary, "wb") as f:
        f.write(packed(files))
    os.replace(temporary, path)


# A compiled file is a list of named blocks. The game takes plain XML and plain JavaScript in the
# DATA block, the other blocks are copied from one of its own files.

def blocks(data):
    version = struct.unpack_from("<H", data, 6)[0]
    count = struct.unpack_from("<I", data, 12)[0]
    found = {}
    for i in range(count):
        at = 16 + 12 * i
        offset, length = struct.unpack_from("<II", data, at + 4)
        start = at + 4 + offset
        found[data[at:at + 4].decode("latin-1")] = data[start:start + length]
    return version, found


def compiled(version, parts):
    at = 16 + 12 * len(parts)
    places = []
    for _, data in parts:
        at = (at + 15) & ~15
        places.append(at)
        at += len(data)
    out = bytearray(at)
    struct.pack_into("<IHHII", out, 0, at, 12, version, 8, len(parts))
    for i, ((name, data), place) in enumerate(zip(parts, places)):
        entry = 16 + 12 * i
        out[entry:entry + 4] = name.encode("latin-1")
        struct.pack_into("<II", out, entry + 4, place - (entry + 4), len(data))
        out[place:place + len(data)] = data
    return bytes(out)


def layout(xml, stock):
    version, old = blocks(stock)
    text = xml.encode("utf-8")
    parts = [("RERL", old["RERL"])] if "RERL" in old else []
    parts += [("RED2", old["RED2"]), ("DATA", struct.pack("<IH", zlib.crc32(text), 0) + text)]
    return compiled(version, parts)


def script(source, stock):
    version, old = blocks(stock)
    return compiled(version, [(name, source.encode("utf-8") if name == "DATA" else data) for name, data in old.items()])
