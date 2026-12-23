"""net.py's fixes for the firmware's HTTP client."""
import os
import sys
import tempfile
import unittest
import unittest.mock

import support  # noqa: F401 - sets up paths and the fetch stand-in
import github
import net


def read_line(line):
    """What the client hands the firmware's header parser when the socket delivers `line`."""
    def firmware_read_line(self):
        yield
        return line

    with unittest.mock.patch.object(net.fetch.AsyncFetch, "_read_line", firmware_read_line):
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


class _Radio:
    """network.WLAN's connection and RSSI queries."""

    def __init__(self, connected, rssi):
        self.connected = connected
        self.rssi = rssi

    def isconnected(self):
        return self.connected

    def status(self, param):
        if isinstance(self.rssi, Exception):
            raise self.rssi
        return self.rssi


class SignalBars(unittest.TestCase):
    def bars(self, connected=True, rssi=-50, network=object()):
        wifi = net._Wifi()
        wifi.wlan = _Radio(connected, rssi)
        with unittest.mock.patch.object(net, "network", network):
            return wifi.bars()

    def test_rssi_lights_one_arc_per_threshold_crossed(self):
        for rssi, bars in ((-30, 3), (-60, 3), (-61, 2), (-70, 2), (-71, 1), (-80, 1), (-81, 0), (-95, 0)):
            self.assertEqual(self.bars(rssi=rssi), bars, rssi)

    def test_strength_is_unknown_offline_without_a_radio_or_when_the_query_fails(self):
        self.assertIsNone(self.bars(connected=False))
        self.assertIsNone(self.bars(network=None))
        self.assertIsNone(self.bars(rssi=OSError(5)))


class Secrets(unittest.TestCase):
    def test_a_secrets_file_that_fails_to_run_stops_every_request_with_a_message_that_hides_its_values(self):
        # MicroPython reports a token without quotes (or in curly quotes) as NameError: name '<the token>' isn't defined.
        for text in ("GITHUB_TOKEN = ghp_unquoted\n", "GITHUB_TOKEN = \u201cghp_curly\u201d\n"):
            with tempfile.TemporaryDirectory() as folder:
                with open(os.path.join(folder, "secrets.py"), "w", encoding="utf-8") as file:
                    file.write(text)
                stub = sys.modules.pop("secrets")
                sys.path.insert(0, folder)
                try:
                    self.assertEqual(net._load_secrets(), (None, net.BAD_SECRETS))
                finally:
                    sys.path.remove(folder)
                    sys.modules["secrets"] = stub
        with unittest.mock.patch.object(net, "secrets", None), \
                unittest.mock.patch.object(net, "secrets_error", net.BAD_SECRETS):
            for task in (github.Client("octocat").profile(), github.Client("octocat").calendar(2025)):
                with self.assertRaises(github.GitHubError) as caught:
                    support.run(task)
                self.assertEqual(str(caught.exception), net.BAD_SECRETS)


if __name__ == "__main__":
    unittest.main()
