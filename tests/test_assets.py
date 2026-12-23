"""The PNGs Tuftgit ships must load on the badge. Its decoder (PNGdec in picovector) hands
zlib every byte left in its 2 KB read buffer, whatever chunk the byte belongs to, so a small PNG
split over several IDAT chunks fails with "cannot load PNG: corrupt or truncated data". The stock
menu loads each app's icon.png at start-up, so one such icon stops the whole menu from booting."""
import os
import struct
import unittest
import zlib

from support import APP, ASSETS

SIGNATURE = b"\x89PNG\r\n\x1a\n"
BYTES_PER_PIXEL = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}  # by colour type, at 8 bits per sample


def chunks(data, start):
    """[(type, body)] of the PNG whose signature is at `start`, through IEND, checking each CRC."""
    out = []
    pos = start + len(SIGNATURE)
    while True:
        length, = struct.unpack(">I", data[pos:pos + 4])
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        crc, = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])
        if zlib.crc32(kind + body) & 0xFFFFFFFF != crc:
            raise ValueError("bad CRC in the %s chunk at offset %d" % (kind.decode("latin-1"), pos))
        out.append((kind, body))
        pos += 12 + length
        if kind == b"IEND":
            return out


class PngAssets(unittest.TestCase):
    def test_launcher_icon(self):
        self.check_png(os.path.join(APP, "icon.png"), 24, 24)

    def test_coffee_logo(self):
        # ui.logo() blits windows of this strip: the 19x27 logo at x 0 and the 10x14 one at x 19.
        self.check_png(os.path.join(ASSETS, "bmc-logo.png"), 29, 27)

    def check_png(self, path, expected_width, expected_height):
        with open(path, "rb") as handle:
            data = handle.read()
        self.assertTrue(data.startswith(SIGNATURE))
        parts = chunks(data, 0)
        self.assertEqual(parts[0][0], b"IHDR")
        width, height, depth, color, _compression, _filter, interlace = struct.unpack(">IIBBBBB", parts[0][1])
        self.assertEqual((width, height, depth, interlace), (expected_width, expected_height, 8, 0))
        idat = [body for kind, body in parts if kind == b"IDAT"]
        self.assertEqual(len(idat), 1, "the badge cannot load a PNG split over several IDAT chunks")
        self.assertEqual(len(zlib.decompress(idat[0])), height * (1 + width * BYTES_PER_PIXEL[color]))

    def test_emoji_strips(self):
        with open(os.path.join(ASSETS, "emoji.bin"), "rb") as handle:
            data = handle.read()
        found = 0
        start = data.find(SIGNATURE)
        while start >= 0:
            kinds = [kind for kind, _body in chunks(data, start)]
            self.assertEqual(kinds.count(b"IDAT"), 1, "emoji strip at offset %d" % start)
            found += 1
            start = data.find(SIGNATURE, start + len(SIGNATURE))
        self.assertGreater(found, 0)


if __name__ == "__main__":
    unittest.main()
