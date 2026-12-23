# Harness-only stand-in for the firmware's `wifi` module: the browser is online.
def connect(ssid=None, psk=None, timeout=60, retries=5):
    return True


def is_connected():
    return True


def status():
    return 3, "Got IP"
