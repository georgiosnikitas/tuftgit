# TuftGit for the Tufty 2350

[![CI workflow status on main](https://github.com/georgiosnikitas/tuftgit/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/georgiosnikitas/tuftgit/actions/workflows/ci.yml)
[![CodeQL workflow status on main](https://github.com/georgiosnikitas/tuftgit/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/georgiosnikitas/tuftgit/actions/workflows/codeql.yml)
[![Advanced Security enabled](https://img.shields.io/badge/Advanced%20Security-enabled-brightgreen)](https://github.com/georgiosnikitas/tuftgit/security)
[![Release workflow status](https://github.com/georgiosnikitas/tuftgit/actions/workflows/release.yml/badge.svg?event=push)](https://github.com/georgiosnikitas/tuftgit/actions/workflows/release.yml)
[![Tests: unittest and node:test](https://img.shields.io/badge/Tests-unittest%20%2B%20node%3Atest-blue)](tests/)
[![Hardware: Pimoroni Badgeware Tufty 2350](https://img.shields.io/badge/Hardware-Pimoroni%20Badgeware%20Tufty%202350-c51a4a)](https://shop.pimoroni.com/products/tufty-2350)
[![Programming language: Python (MicroPython)](https://img.shields.io/badge/Programming%20language-Python%20%28MicroPython%29-3776ab)](TuftGit/)
[![Simulator: JavaScript (Node.js)](https://img.shields.io/badge/Simulator-JavaScript%20%28Node.js%29-5fa04e)](simulator/)
[![Data: GitHub API](https://img.shields.io/badge/Data-GitHub%20API-181717?logo=github)](https://docs.github.com/en/graphql)
[![Buy me a coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-support-ffdd00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/georgiosnikitas)

TuftGit lets you browse GitHub profiles on the [Pimoroni Tufty 2350](https://github.com/pimoroni/tufty2350) badge. It is a MicroPython port of the [browser simulator](simulator/USAGE.md): the screens, navigation, layout, text wrapping, messages and data rules are the same, and the app was checked screen by screen against the simulator.

![TuftGit running on a Tufty 2350 badge, showing the Overview screen for a GitHub profile](mockups/tuftgit%20city.jpeg)

## Install

1. Connect the badge by USB and double-tap **RESET** on the back. A disk named `Tufty2350` appears.
2. Copy the [TuftGit](TuftGit) folder into the disk's `apps` folder, so the app sits at `/system/apps/TuftGit`.
   - The app needs about 3.6 MB of the disk's 12 MB, so leave out any `__pycache__` folder; the badge does not use it.
   - On macOS, files deleted from the disk go to a hidden `.Trashes` folder on the disk and keep using space. If the copy fails for lack of space, empty the Trash while the badge is still connected.
3. Edit `secrets.py` in the root of the disk:

   ```python
   WIFI_SSID = "your-network"
   WIFI_PASSWORD = "your-password"
   GITHUB_TOKEN = "ghp_..."        # see "GitHub token" below
   TIME_ZONE = "Europe/Athens"     # optional: IANA zone for the header clock
   # or, as used by the badge's clock app:
   REGION = "eu"
   TIMEZONE = 2
   ```

   Keep the straight double quotes around text values. Without them, or with the curly quotes that macOS TextEdit types (turn off Edit > Substitutions > Smart Quotes), the file fails to run, and TuftGit shows *Fix secrets.py: put each text value in straight double quotes, like GITHUB_TOKEN = "ghp_...".*

4. Edit `apps/TuftGit/profiles.json` to choose the GitHub profiles to browse. The format and validation rules are the same as the simulator's [profiles.json](simulator/profiles.json): see [USAGE.md](simulator/USAGE.md) for `defaultProfile`, `timeZone`, `status` and the optional exports.
5. Eject the disk safely. The badge restarts into the menu, where TuftGit has its own icon.

## GitHub token

The simulator reads GitHub through the local `gh` CLI. The badge calls the GitHub REST and GraphQL APIs directly, using `GITHUB_TOKEN` from `secrets.py`.

Use a classic personal access token with these scopes:
- `repo` for private repositories and security alerts (`public_repo` is enough if you only need public data);
- `read:org`, which the `gh` CLI also has by default;
- `read:project` for repository projects and issue project memberships.

Without `read:project`, TuftGit falls back to public project pages, as the simulator does. Where that fallback fails, it shows *GitHub token needs read:project access. Add the read:project scope to GITHUB_TOKEN in secrets.py.* (the simulator's version of this message tells you to run `gh auth refresh` instead).

GraphQL always needs a token. This covers contribution calendars, discussions, pull requests, repository projects and issue details. Without a token, those screens show *GitHub token needed: add GITHUB_TOKEN to secrets.py.* (GitHub itself answers anonymous GraphQL requests with a misleading *API rate limit exceeded for* your IP address). REST screens then use GitHub's anonymous limit of 60 requests an hour per IP address; when it runs out they show *Rate limit reached: add GITHUB_TOKEN to secrets.py.*

The token stays on the badge and is sent only to `api.github.com`. Public pages on `github.com` and avatars on `avatars.githubusercontent.com` are loaded without it. TuftGit never writes to GitHub.

## Controls

| Button | Action |
| --- | --- |
| UP / DOWN | Move to the previous or next item. An item cut off at the screen edge, or starting just past it, is selected and scrolled into view; longer content in between scrolls 28 px per press. Each press moves one step; holding repeats 600 ms after the move appears, then every 150 ms. |
| A | Open the selected item. |
| B | Go back. At the top level, this returns to Overview. |
| C | Open the menu: Overview, Repositories, Projects, Discussions, Packages, Stars, Switch theme, Select profile and Buy Me a Coffee. The last one shows a QR code for <https://buymeacoffee.com/georgiosnikitas> and works before a profile loads. |
| HOME | Leave TuftGit. |

The footer shows the current A, B and C actions, as in the simulator.

In a repository, choose a branch under **Branches & tags** to set the selected ref. Return to the repository and open **Commits** to browse that ref's history. Select a commit and then a changed file to view its text diff; older commits load in pages. GitHub may not provide a text diff for some files.

## Differences from the simulator

The simulator draws with the Mac's system fonts. The badge draws with its own vector fonts and runs on a microcontroller, so a few things differ:

- **Fonts.** Text uses [Inter](https://github.com/rsms/inter) and [Courier Prime](https://github.com/quoteunquoteapps/CourierPrime) outlines. Each sans glyph keeps the advance width that SF Pro has in Chromium at the same size, so line breaks, wrapping and ellipsis points match the simulator; only glyph shapes differ.
  - Kerning is not applied (differences under one pixel).
  - Characters that the fonts do not cover, such as CJK, are not drawn.
- **Emoji.** Emoji use the [Noto Emoji](https://github.com/googlefonts/noto-emoji) images instead of Apple Color Emoji, at the same size and position. Skin-tone variants are drawn as the base emoji.
- **Header.**
  - The Wi-Fi icon shows the badge's Wi-Fi connection and signal strength. While connected, the dot is lit and one, two or three arcs light up from an RSSI of -80, -70 and -60 dBm, checked every 5 seconds. The simulator shows only whether the browser is online.
  - Battery comes from the badge's fuel gauge.
  - The clock shows `--:--` until the first GitHub response sets the time. It then uses `TIME_ZONE`, or `TIMEZONE` with `REGION`'s daylight-saving rule, like the badge's clock app.
- **Size limits.**
  - Responses over 2 MB (256 KB for avatars) show *This GitHub response is too large for the badge to load.*
  - A screen that does not fit in memory shows *Not enough memory to show this on the badge.*
  - File previews keep the simulator's 200 KB limit.
- **Wi-Fi.** The badge connects when the first request needs it. Each attempt gets up to 30 seconds, and a failed attempt is retried once. Wi-Fi errors (missing settings, wrong password, network not found, timeout) are shown where a GitHub error would be: at startup on the *Connection paused* screen, with Retry connection and Select profile; later, in the page's error panel.

## Development

| Path | Contents |
| --- | --- |
| [TuftGit/](TuftGit) | The app. [app.py](TuftGit/app.py) holds state, input and the frame loop. [views.py](TuftGit/views.py) builds the screens, [ui.py](TuftGit/ui.py) renders them, [text.py](TuftGit/text.py) measures and wraps text (Blink's line breaking with UAX #14), [github.py](TuftGit/github.py) is the data client, and [profiles.py](TuftGit/profiles.py) validates `profiles.json`. |
| [TuftGit/assets/](TuftGit/assets) | Fonts (`.af`), emoji, line-break data, time zones and the Buy Me a Coffee logo, built by the tools below. |
| [TuftGit/licenses/](TuftGit/licenses) | Licences for the bundled fonts, emoji, Unicode data and the QR encoder. |
| [simulator/](simulator) | The browser simulator the app is checked against. See [Browser simulator](#browser-simulator). |
| [tests/](tests) | CPython tests: the data-client tests ported from the simulator, profile validation compared with the simulator's own functions, text layout compared with measurements taken in Chromium, and the layout of the shipped PNGs. |
| [tools/](tools) | Asset builders and the visual review tools. |

Run the tests from this folder with Python 3.9 or newer. They need no packages:

```sh
python3 -m unittest discover -s tests
```

### Browser simulator

The [simulator](simulator) is a browser prototype of the app. It needs Node.js. Start the server from the `simulator` folder:

```sh
cd simulator
npm ci
npm start
```

Then open <http://127.0.0.1:4317/>. Run its tests with `npm test`. Once `npm ci` has run in `simulator`, `npm start` and `npm test` also work from the repository root. Edit [simulator/profiles.json](simulator/profiles.json) to choose the GitHub profiles to browse. See [simulator/USAGE.md](simulator/USAGE.md) for configuration, controls and GitHub permissions.

### Continuous integration and releases

| Workflow | Runs on | What it does |
| --- | --- | --- |
| [ci.yml](.github/workflows/ci.yml) | Pushes to `main`, pull requests | The CPython tests above and the simulator's `npm test`; dependency review on pull requests. |
| [codeql.yml](.github/workflows/codeql.yml) | Pushes to `main`, pull requests, weekly | CodeQL code scanning of Python, JavaScript and the workflows with the `security-and-quality` queries. Results appear under **Security → Code scanning**. |
| [release.yml](.github/workflows/release.yml) | Tags `v*`, or run manually with an existing tag | Runs both workflows above, then publishes `tuftgit-<tag>.zip` (the `TuftGit` folder, ready to copy into the badge's `apps` folder, next to the project's `LICENSE` file), its SHA-256 checksum and a build-provenance attestation as a GitHub release. |

To release, tag and push: `git tag -a v0.2.0 -m "TuftGit v0.2.0" && git push origin v0.2.0`. Check a download with `gh attestation verify tuftgit-v0.2.0.zip --repo georgiosnikitas/tuftgit`.

### Visual review

The review tools run the app in the official Badgeware WASM runtime (the MicroPython and picovector build behind <https://try.badgewa.re>) and compare its framebuffer with the simulator, pixel by pixel. The runtime has no sockets, so the tools replace the firmware's `fetch` module with a stand-in: headers and body framing of real responses are not exercised there, only on the badge. To set them up:

1. Run `npm ci` in `tools`.
2. Mirror the runtime into `tools/.cache/bwsim`.
3. Create a Python virtual environment at `tools/.cache/venv` with Pillow.

```sh
# simulator review copy on :4318, next to the normal one on :4317
cd simulator && node --require ../tools/sim-port.cjs server.js
# from tools/: capture both sides after the same keys, then compare
node reference.mjs repo c down a a
node device.mjs repo c down a a
.cache/venv/bin/python compare.py repo     # writes out/cmp-repo.png
```

`device.mjs` adds the token from `gh auth token` on the way out, so it never enters the runtime.

### Rebuilding assets

| Command (from `tools/`) | Output |
| --- | --- |
| `python make_fonts.py .cache/fonts ../TuftGit/assets` | `sans`, `sans-bold`, `sans-black`, `mono` and `mono-bold` `.af` files. On macOS, these take their advance widths from SF Pro. |
| `python make_emoji.py <noto-emoji checkout> <emoji-data.txt> ../TuftGit/assets/emoji.bin` | The emoji pack. |
| `python make_linebreak.py LineBreak.txt EastAsianWidth.txt ../TuftGit/assets/linebreak.bin` | Line-break classes. Use the Unicode 17 files and Python 3.15 or newer. |
| `node make_tz.mjs` | `tz.txt`, the time zones the simulator's `Intl` accepts. |
| `python make_icons.py` | `TuftGit/icons.py`, built from the simulator's SVG icons. |
| `node make_logo.mjs` | `bmc-logo.png`, the simulator's `bmc-logo.svg` rendered by Chromium at the coffee screen's 19×27 and the menu row's 10×14. |

`make_fonts.py` needs fontTools, and `make_emoji.py` needs Pillow.

Every PNG the app ships ([TuftGit/icon.png](TuftGit/icon.png), `bmc-logo.png` and the strips in `emoji.bin`) must have a single `IDAT` chunk. The badge's PNG decoder fails on a small file split over several chunks with `cannot load PNG: corrupt or truncated data`, and the stock menu loads each app's `icon.png` at start-up, so one such icon stops the menu from booting. [tests/test_assets.py](tests/test_assets.py) checks this. If you replace the icon, re-save it with Pillow, which writes a single chunk for an image this small.
