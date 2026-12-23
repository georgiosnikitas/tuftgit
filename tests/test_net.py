"""net.py's fixes for the firmware's HTTP client."""
import unittest
from unittest import mock

import support  # noqa: F401 - sets up paths and the fetch stand-in
import net


def read_line(line):
    """What the client hands the firmware's header parser when the socket delivers `line`."""
    def firmware_read_line(self):
        yield
        return line

    with mock.patch.object(net.fetch.AsyncFetch, "_read_line", firmware_read_line):
        net._clients.pop(net.AVATARS, None)
        try:
            return support.run(net._client(net.AVATARS)._read_line())
        finally:
            net._clients.pop(net.AVATARS, None)


class HeaderLines(unittest.TestCase):
    def test_empty_values_lose_the_space_the_firmware_splits_on(self):
        # The firmware raises on `name, value = line.strip().split(": ", 1)` when the value is empty, which
        # failed every avatar download: the avatars host sends "x-github-tenant: ".
        for line in (b"x-github-tenant: \r\n", b"x-github-tenant: \n", b"x-github-tenant:   \r\n"):
            fixed = read_line(line)
            self.assertNotIn(b": ", fixed)
            self.assertTrue(fixed.endswith(b"\n"))
            self.assertTrue(fixed.startswith(b"x-github-tenant:"))

    def test_other_lines_are_untouched(self):
        for line in (b"HTTP/1.1 200 OK\r\n", b"Content-Type: image/jpeg\r\n", b"Date: Wed, 23 Dec 2026 15:02:03 GMT\r\n",
                     b"x-empty:\r\n", b"1a2b\r\n", b"0\r\n", b"\r\n", b"\n"):
            self.assertEqual(read_line(line), line)


if __name__ == "__main__":
    unittest.main()
