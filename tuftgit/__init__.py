# Tuftgit for the Pimoroni Tufty 2350: browse a GitHub profile on the badge.
# The launcher imports this package from /system/apps/tuftgit; app.py holds the
# state and frame loop, views.py the screens and ui.py the renderer.
badge.mode(HIRES)  # noqa: F821
badge.default_clear = None  # noqa: F821 - screens repaint only what changed
screen.antialias = image.X4  # noqa: F821

import app  # noqa: E402


def update():
    app.update()


def on_exit():
    pass


run(update)  # noqa: F821
