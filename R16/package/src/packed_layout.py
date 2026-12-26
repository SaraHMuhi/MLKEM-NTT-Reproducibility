"""Three-family extension of the qualified static stage-sliced image."""

from struct import pack

FAMILY = dict(P="P", B0="B", L="B", C="B", K="K")
BANK = dict(B="barrett", P="plantard", K="kred")
WIDTH = dict(B=2, P=4, K=2)
FLAGS = dict(B=0, P=128, K=32768)
CONTEXT = dict(B=1, P=2, K=3)


def allocate(counts):
    position = 16
    regions = {}
    for f, n in zip(BANK, counts):
        w = WIDTH[f]
        depth = 1 << (n - 1).bit_length() if n else 0
        gap = (-position) % w if n else 0
        position += gap
        regions[f] = dict(ByteBase=position, Used=n, Capacity=depth, Width=w, AlignmentBytes=gap)
        position += depth * w
    return position, regions


def compile_image(pattern, banks):
    counts = {f: 0 for f in BANK}
    data = {f: bytearray() for f in BANK}
    header = bytearray()
    for h, f in enumerate(pattern):
        n = 1 << h
        base = counts[f]
        assert 0 <= base < 128
        header += pack("<H", base | FLAGS[f] | (n << 8))
        for value in banks[BANK[f]][n - 1 : 2 * n - 1]:
            data[f] += int(value).to_bytes(WIDTH[f], "little")
        counts[f] += n
    size, regions = allocate(tuple(counts.values()))
    image = bytearray(size)
    image[:14] = header
    for f, r in regions.items():
        assert len(data[f]) == counts[f] * WIDTH[f]
        image[r["ByteBase"] : r["ByteBase"] + len(data[f])] = data[f]
    return bytes(image), regions


def bind(model, image, regions):
    descriptors = {}
    for i, e in model["descriptors"].items():
        if e["Kind"] == 4:
            pos = 2 * (e["Stage"] - 1)
            tag = int.from_bytes(image[pos : pos + 2], "little")
            f = "P" if tag & 128 else "K" if tag & 32768 else "B"
            local = e["Address"] + 1 - ((tag >> 8) & 127)
            r = regions[f]
            assert 0 <= local < (tag >> 8) & 127 and e["Context"] == CONTEXT[f]
            j = (tag & 127) + local
            assert j < r["Used"]
            e = dict(e, Address=r["ByteBase"] + j * r["Width"])
        descriptors[i] = e
    return dict(model, descriptors=descriptors)
