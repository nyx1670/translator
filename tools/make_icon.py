"""Generate translator/assets/translator.ico (stdlib only). Run: python tools/make_icon.py"""
import struct
from pathlib import Path

BLUE, WHITE, ORANGE = (45, 108, 223), (255, 255, 255), (255, 170, 40)


def draw(n: int):
    """n x n RGBA pixels: blue rounded square, white 'T', orange dot."""
    px = [[(0, 0, 0, 0)] * n for _ in range(n)]
    r = n * 0.22
    for y in range(n):
        for x in range(n):
            cx, cy = min(x, n - 1 - x), min(y, n - 1 - y)
            inside = not (cx < r and cy < r and (r - cx - .5) ** 2 + (r - cy - .5) ** 2 > r * r)
            if inside:
                px[y][x] = (*BLUE, 255)

    def rect(x0, y0, x1, y1, c):
        for y in range(int(y0), int(y1)):
            for x in range(int(x0), int(x1)):
                if 0 <= x < n and 0 <= y < n:
                    px[y][x] = (*c, 255)

    t = max(2, n // 6)
    rect(n * .22, n * .22, n * .78, n * .22 + t, WHITE)            # T bar
    rect(n / 2 - t / 2, n * .22, n / 2 + t / 2, n * .78, WHITE)    # T stem
    d = max(2, n // 7)
    rect(n * .66, n * .66, n * .66 + d, n * .66 + d, ORANGE)       # dot
    return px


def dib(n: int) -> bytes:
    px = draw(n)
    header = struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    rows = b"".join(b"".join(struct.pack("<BBBB", b, g, r, a) for r, g, b, a in px[y]) for y in range(n - 1, -1, -1))
    mask = b"\0" * (((n + 31) // 32) * 4 * n)  # AND mask: all opaque (alpha channel does the work)
    return header + rows + mask


def main() -> None:
    sizes = [16, 24, 32, 48]
    images = [dib(n) for n in sizes]
    out = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    for n, img in zip(sizes, images):
        out += struct.pack("<BBBBHHII", n, n, 0, 0, 1, 32, len(img), offset)
        offset += len(img)
    out += b"".join(images)
    path = Path(__file__).resolve().parent.parent / "translator" / "assets" / "translator.ico"
    path.write_bytes(out)
    print("wrote", path, len(out), "bytes")


if __name__ == "__main__":
    main()
