"""Minimal reader for Gaijin binary BLK files in the uncompressed FAT format.

War Thunder stores the end-of-battle results at the end of every .wrpl replay
as a FAT BLK (first byte 0x01). Only this variant is supported here.
"""
import struct

FAT = 0x01


class BlkError(ValueError):
    pass


def _uleb(b, p):
    result = shift = 0
    while True:
        x = b[p]
        p += 1
        result |= (x & 0x7F) << shift
        shift += 7
        if x < 0x80:
            return result, p


def parse(data):
    """Parse FAT BLK bytes into a tree: {'name', 'params': [(k, v)], 'blocks': [...]}."""
    if not data or data[0] != FAT:
        raise BlkError("unsupported BLK type %r" % (data[:1],))
    p = 1
    names_count, p = _uleb(data, p)
    names_size, p = _uleb(data, p)
    names = [n.decode("utf-8", "replace") for n in data[p:p + names_size].split(b"\0")[:names_count]]
    p += names_size
    blocks_count, p = _uleb(data, p)
    params_count, p = _uleb(data, p)
    pdata_size, p = _uleb(data, p)
    pdata = data[p:p + pdata_size]
    p += pdata_size

    params = []
    for _ in range(params_count):
        word, raw = struct.unpack_from("<I4s", data, p)
        p += 8
        params.append((word & 0xFFFFFF, word >> 24, raw))

    blocks = []
    for _ in range(blocks_count):
        nid, p = _uleb(data, p)
        n_params, p = _uleb(data, p)
        n_blocks, p = _uleb(data, p)
        first = 0
        if n_blocks:
            first, p = _uleb(data, p)
        blocks.append((nid, n_params, n_blocks, first))

    sized = {4: ("<2f", False), 5: ("<3f", False), 6: ("<4f", False), 7: ("<2i", False),
             8: ("<3i", False), 0xB: ("<12f", False), 0xC: ("<q", True)}

    def value(t, raw):
        u = struct.unpack("<I", raw)[0]
        if t == 1:
            if u & 0x80000000:
                return names[u & 0x7FFFFFFF]
            end = pdata.index(b"\0", u)
            return pdata[u:end].decode("utf-8", "replace")
        if t == 2:
            return struct.unpack("<i", raw)[0]
        if t == 3:
            return struct.unpack("<f", raw)[0]
        if t == 9:
            return u != 0
        if t == 0xA:
            return list(raw)
        if t in sized:
            fmt, scalar = sized[t]
            v = struct.unpack_from(fmt, pdata, u)
            return v[0] if scalar else list(v)
        return None

    nodes = []
    pi = 0
    for nid, n_params, n_blocks, first in blocks:
        ps = [(names[params[pi + k][0]], value(params[pi + k][1], params[pi + k][2])) for k in range(n_params)]
        pi += n_params
        nodes.append((nid, ps, n_blocks, first))

    def build(i, depth=0):
        if depth > 64:
            raise BlkError("BLK nesting too deep")
        nid, ps, n_blocks, first = nodes[i]
        return {"name": names[nid - 1] if nid else "root", "params": ps,
                "blocks": [build(first + k, depth + 1) for k in range(n_blocks)]}

    return build(0)


def to_dict(node):
    """Convert a parsed tree to plain dicts; repeated keys become lists."""
    out, multi = {}, set()

    def add(k, v):
        if k in out:
            if k not in multi:
                out[k] = [out[k]]
                multi.add(k)
            out[k].append(v)
        else:
            out[k] = v

    for k, v in node["params"]:
        add(k, v)
    for child in node["blocks"]:
        add(child["name"], to_dict(child))
    return out
