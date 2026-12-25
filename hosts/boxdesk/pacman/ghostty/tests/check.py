"""Checks a screenshot of cases.sh against expected.txt (run by render-test.sh).

For each case row it finds the separate pieces of ink (8-connected bright pixels) and reports each
piece as start+width in terminal cells, left to right, e.g. "3+1 4+3". Joined Arabic letters are
one piece and unjoined ones are one piece each; reading order shows in where the pieces sit. The
first row holds two full blocks nine cells apart, which give the cell grid.

    check.py screen.ppm expected.txt      compare, exit 1 on any difference
    check.py screen.ppm                   print what is drawn, to write expected.txt

Plain Python, no packages: it reads the binary PPM that ImageMagick's `import` writes.
"""

import sys

INK = 110  # a pixel is ink when its brightest channel reaches this (white or red on black)


def read_ppm(path):
    data = open(path, "rb").read()
    fields, pos = [], 0
    while len(fields) < 4:
        while data[pos : pos + 1].isspace():
            pos += 1
        if data[pos : pos + 1] == b"#":
            pos = data.index(b"\n", pos) + 1
            continue
        end = pos
        while not data[end : end + 1].isspace():
            end += 1
        fields.append(data[pos:end])
        pos = end
    pos += 1
    if fields[0] != b"P6" or fields[3] != b"255":
        sys.exit(f"{path}: not an 8-bit binary PPM")
    w, h = int(fields[1]), int(fields[2])
    px = data[pos : pos + w * h * 3]
    ink = bytearray(w * h)
    for i in range(w * h):
        r, g, b = px[3 * i], px[3 * i + 1], px[3 * i + 2]
        ink[i] = max(r, g, b) >= INK
    return w, h, ink


def pieces(w, ink, y0, y1, x0=0, x1=None):
    """Bounding boxes (xmin, xmax, ymin, ymax, area) of the ink pieces in a band."""
    x1 = w if x1 is None else x1
    seen = bytearray(len(ink))
    found = []
    for y in range(y0, y1):
        for x in range(x0, x1):
            i = y * w + x
            if not ink[i] or seen[i]:
                continue
            seen[i] = 1
            stack = [(x, y)]
            box = [x, x, y, y, 0]
            while stack:
                cx, cy = stack.pop()
                box[0], box[1] = min(box[0], cx), max(box[1], cx)
                box[2], box[3] = min(box[2], cy), max(box[3], cy)
                box[4] += 1
                for dy in (-1, 0, 1):
                    ny = cy + dy
                    if ny < y0 or ny >= y1:
                        continue
                    for dx in (-1, 0, 1):
                        nx = cx + dx
                        if nx < x0 or nx >= x1:
                            continue
                        j = ny * w + nx
                        if ink[j] and not seen[j]:
                            seen[j] = 1
                            stack.append((nx, ny))
            found.append(tuple(box))
    return sorted(found)


def grid(w, h, ink):
    """Cell width, height and the screen origin, from the two blocks on the first row."""
    top = next((y for y in range(h) if any(ink[y * w : (y + 1) * w])), None)
    if top is None:
        sys.exit("the screenshot is blank: nothing was drawn")
    bottom = next((y for y in range(top, h) if not any(ink[y * w : (y + 1) * w])), h)
    band = pieces(w, ink, top, bottom)
    blocks = [b for b in band if b[4] > 50]
    if len(blocks) != 2:
        sys.exit(f"expected the two grid blocks on the first row, found {len(blocks)} pieces")
    (ax0, ax1, ay0, ay1, _), (bx0, _, _, _, _) = blocks
    cw, ch = (bx0 - ax0) / 9, ay1 - ay0 + 1
    if abs((ax1 - ax0 + 1) - cw) > 2:
        sys.exit(f"grid block is {ax1 - ax0 + 1}px wide but the cells are {cw:.1f}px")
    return cw, ch, ax0, ay0


def observe(path):
    w, h, ink = read_ppm(path)
    cw, ch, ox, oy = grid(w, h, ink)
    rows = []
    case = 1
    while True:
        y0 = round(oy + 2 * case * ch)
        y1 = min(h, round(oy + (2 * case + 2) * ch))
        if y0 >= h:
            break
        found = [p for p in pieces(w, ink, y0, y1) if p[4] >= max(4, cw * ch * 0.01)]
        if not found:
            break
        spans = []
        for xmin, xmax, _, _, _ in found:
            start = round((xmin - ox) / cw)
            width = max(1, round((xmax - xmin + 1) / cw))
            spans.append(f"{start}+{width}")
        rows.append(" ".join(spans))
        case += 1
    return f"cell {cw:.1f}x{ch}px", rows


def main():
    info, rows = observe(sys.argv[1])
    if len(sys.argv) < 3:
        print(info)
        for i, r in enumerate(rows, 1):
            print(f"case {i}: {r}")
        return 0
    expected = []
    for line in open(sys.argv[2], encoding="utf-8"):
        line = line.split("#", 1)[0].strip()
        if line:
            name, spans = line.split(":", 1)
            expected.append((name.strip(), " ".join(spans.split())))
    print(info)
    failed = 0
    for i, (name, want) in enumerate(expected):
        got = rows[i] if i < len(rows) else "(nothing drawn)"
        ok = got == want
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}" + ("" if ok else f"   (expected {want})"))
    if len(rows) > len(expected):
        print(f"FAIL {len(rows) - len(expected)} more rows drawn than expected.txt lists")
        failed += 1
    print(f"{len(expected) - failed if failed <= len(expected) else 0}/{len(expected)} cases pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
