# Tuftgit application state, navigation, input and frame loop: a port of the
# simulator's controller (simulator/tuftgit.js: open/jump/load/back/control,
# loadProfiles/loadProfile, ensureCalendar and the header clock/battery/Wi-Fi).
import gc
import time

import github
import net
import profiles
import qr
import tz
import ui
import views
from github import js, truthy

try:
    import tuftgit_probe as probe  # written by the verification harness only
except ImportError:
    probe = None

PROFILES_PATH = "/system/apps/tuftgit/profiles.json"
AVATAR_PREFIX = "https://" + net.AVATARS
SCROLL_STEP = 28
REPEAT_DELAY = 600
REPEAT_RATE = 150
DEBOUNCE = 50
TASK_BUDGET = 30
BATTERY_PERIOD = 10000
WIFI_PERIOD = 5000
FALLBACK = "Unable to load GitHub data."
COMMIT_FALLBACK = "Unable to load the commit message."
MEMORY_MESSAGE = "Not enough memory to show this on the badge."
ELLIPSIS = "\u2026"
KEYS = (("a", BUTTON_A), ("b", BUTTON_B), ("c", BUTTON_C), ("up", BUTTON_UP), ("down", BUTTON_DOWN))  # noqa: F821


def message(error, fallback):
    """error.message || fallback, for the errors a device can raise."""
    if isinstance(error, github.GitHubError):
        return str(error) or fallback
    if isinstance(error, MemoryError):
        return MEMORY_MESSAGE
    print("Tuftgit error:", repr(error))
    return fallback


def ready(value):
    """Promise.resolve(value) as a task."""
    return value
    yield  # noqa: B901 - makes this a generator


class Page:
    def __init__(self, kind, section, data=None, title=None, loading=False, loading_title=None):
        self.kind = kind
        self.section = section
        self.data = data
        self.title = title
        self.loading = loading
        self.loading_title = loading_title
        self.error = None
        self.retry = None
        self.commit_loading = False
        self.commit_message = None
        self.commit_error = None


class State:
    def __init__(self, page, index=0, scroll=None):
        self.page = page
        self.index = index
        self.scroll = scroll


class App:
    def __init__(self):
        self.profile = None
        self.github = None
        self.profile_file = None
        self.config = None
        self.target = None
        self.profile_message = "Reading profiles.json" + ELLIPSIS
        self.profile_loading = True
        self.theme = "macchiato"
        self.stack = []
        self.state = State(Page("overview", "overview"))
        self.calendars = {}
        self.github_status = None
        self.refs = {}
        self.avatars = {}
        self.qr = None
        self.seq = 0
        self.tasks = []
        self.layout = None
        self.location = ""
        self.labels = ("\u2014", "Menu")
        self.scroll = 0
        self.rendered_at = 0
        self.dirty = True
        self.chrome = True
        self.clock = "--:--"
        self.minute = None
        self.battery = None
        self.battery_at = None
        self.online = None
        self.bars = None
        self.wifi_at = None
        self.repeat = None
        self.released = {}
        self.presses = 0
        self.idled = -1
        self.selected_year = self.local_year()
        theme = getattr(probe, "THEME", "") if probe else ""
        if theme:
            self.theme = theme
        ui.set_theme(self.theme)
        self.render()
        self.load_profiles()

    # -- time --------------------------------------------------------------

    def utc(self):
        """Epoch seconds, or None until GitHub's Date header set the clock."""
        if probe:
            return probe.NOW
        return net.utc_now()

    def offset(self, utc):
        """The badge's local offset in minutes, from secrets.py like the clock app."""
        zone = net.setting("TIME_ZONE")
        if zone and tz.valid(zone):
            return tz.zone(zone, int(utc))[0]
        hours = net.setting("TIMEZONE")
        try:
            return tz.region_offset(net.setting("REGION"), float(hours), utc) if hours is not None else 0
        except (TypeError, ValueError):
            return 0

    def local_year(self):
        """new Date().getFullYear()"""
        utc = self.utc()
        if utc is None:
            utc = time.time()
        return time.gmtime(int(utc) + self.offset(utc) * 60)[0]

    def profile_time(self, zone):
        utc = self.utc()
        if utc is None:
            utc = time.time()
        return tz.local_time(zone, utc) + " \u00b7 Local time"

    # -- tasks -------------------------------------------------------------

    def spawn(self, gen, ok=None, err=None, fin=None):
        self.tasks.append([gen, ok, err, fin])

    def step(self):
        start = time.ticks_ms()
        while self.tasks:
            for task in list(self.tasks):
                try:
                    next(task[0])
                    continue
                except StopIteration as stop:
                    done, value = True, stop.args[0] if stop.args else None
                except Exception as error:  # noqa: BLE001 - reported to the task's error handler
                    done, value = False, error
                self.tasks.remove(task)
                task[0] = None
                gc.collect()
                try:
                    if done:
                        if task[1]:
                            task[1](value)
                    elif task[2]:
                        task[2](value)
                    else:
                        message(value, FALLBACK)
                finally:
                    if task[3]:
                        task[3]()
            if time.ticks_diff(time.ticks_ms(), start) >= TASK_BUDGET:
                return

    # -- navigation --------------------------------------------------------

    def open(self, kind, data=None, title=None):
        self.stack.append(State(self.state.page, self.state.index, self.scroll))
        self.state = State(Page(kind, self.state.page.section, data, title))
        self.render()

    def open_loaded(self, kind, title, factory):
        page = Page(kind, self.state.page.section, title=title, loading=True)
        self.stack.append(State(self.state.page, self.state.index, self.scroll))
        self.state = State(page)
        self.load(page, title, factory)

    def jump(self, kind):
        self.stack = []
        loader = self.loader(kind) if self.github else None
        page = Page(kind, kind, loading=bool(loader), loading_title=loader[0] if loader else None)
        self.state = State(page)
        self.render()
        if loader:
            self.load(page, loader[0], loader[1])

    def loader(self, kind):
        if kind == "repos":
            return "Repositories", lambda: self.github.repositories()
        if kind == "stars":
            return "Stars", lambda: self.github.stars()
        if kind in ("discussions", "projects", "packages"):
            return views.section_name(kind), lambda: self.exported(kind)
        return None

    def exported(self, kind):
        value = js(self.profile_file, kind)
        if truthy(value):
            return ready(value)
        return getattr(self.github, kind)()

    def load(self, page, title, factory):
        page.loading = True
        page.error = None
        page.retry = lambda: self.load(page, title, factory)
        page.loading_title = title
        if self.state.page is page:
            self.render()
        net.wifi.retry()

        def ok(data):
            page.data = data

        def err(error):
            page.error = message(error, FALLBACK)

        def fin():
            page.loading = False
            if self.state.page is page:
                self.render()

        self.spawn(factory(), ok, err, fin)

    def back(self):
        if self.stack:
            self.state = self.stack.pop()
            self.render()
        elif self.state.page.kind != "overview":
            self.jump("overview")

    def browse_folder(self, repo, path=None, ref=None):
        path = path or ""
        if ref is None:
            ref = self.selected_ref(repo)
        self.open_loaded("folder", views.last_segment(path) or views.text(js(repo, "name")),
                         lambda: views.folder_data(self.github, repo, path, ref))

    def selected_ref(self, repo):
        ref = self.refs.get(views.repo_key(repo))
        if ref:
            return ref
        default = js(repo, "defaultBranch")
        return {"kind": "branch", "name": default} if truthy(default) else None

    def load_activity_commit(self, page, client):
        page.commit_loading = True
        page.commit_error = None
        if self.state.page is page:
            self.render()
        net.wifi.retry()

        def ok(value):
            page.commit_message = value

        def err(error):
            page.commit_error = message(error, COMMIT_FALLBACK)

        def fin():
            page.commit_loading = False
            if self.state.page is page:
                self.state.scroll = self.scroll
                self.render()

        self.spawn(client.activity_commit(page.data["activityCommit"]), ok, err, fin)

    def load_more_commits(self, page):
        data = page.data
        if data.get("moreLoading"):
            return
        data["moreLoading"] = True
        data.pop("moreError", None)
        self.state.scroll = self.scroll
        self.render()
        net.wifi.retry()
        next_page = data["page"] + 1

        def ok(result):
            data["commits"].extend(result["commits"])
            data["page"] = next_page
            data["hasMore"] = result["hasMore"]

        def err(error):
            data["moreError"] = message(error, FALLBACK)

        def fin():
            data["moreLoading"] = False
            if self.state.page is page:
                self.state.scroll = self.scroll
                self.render()

        self.spawn(self.github.commits(data["repo"], data["ref"], next_page), ok, err, fin)

    def set_theme(self, name):
        self.theme = name
        ui.set_theme(name)
        self.chrome = True
        self.dirty = True
        if self.state.page.kind == "menu":
            self.state.scroll = self.scroll
            self.render()

    # -- profiles and calendars -------------------------------------------

    def set_status(self, text="", loading=False):
        self.profile_message = text
        self.profile_loading = loading
        kind = self.state.page.kind
        if kind == "profiles" or (self.profile is None and not views.standalone(kind)):
            self.render()

    def read_profiles(self):
        yield
        try:
            with open(PROFILES_PATH) as handle:
                text = handle.read()
        except OSError:
            raise profiles.ProfileError("Could not read profiles.json.")
        return profiles.load(text)

    def load_profiles(self):
        self.target = None
        self.set_status("Reading profiles.json" + ELLIPSIS, True)

        def ok(config):
            self.config = config
            self.load_profile(config[1])

        def err(error):
            if isinstance(error, profiles.ProfileError):
                self.set_status(str(error))
            else:
                self.set_status(message(error, FALLBACK))

        self.spawn(self.read_profiles(), ok, err)

    def load_profile(self, entry):
        self.seq += 1
        sequence = self.seq
        username = entry["username"]
        self.target = username
        self.set_status("Connecting to GitHub for @%s%s" % (username, ELLIPSIS), True)
        net.wifi.retry()
        client = github.Client(username)

        def ok(identity):
            if sequence != self.seq:
                return
            self.profile = identity
            self.github = client
            self.profile_file = entry
            self.calendars = {}
            self.github_status = None
            self.refs = {}
            self.avatars = {}
            self.qr = None
            self.selected_year = self.local_year()
            self.ensure_calendar(self.selected_year)
            self.jump("overview")
            self.set_status()

        def err(error):
            if sequence == self.seq:
                self.set_status("Could not load @%s: %s" % (username, message(error, FALLBACK)))

        self.spawn(client.profile(), ok, err)

    def year_data(self, year):
        """yearData(year) -> (heat levels with -1 for blank cells, total) or None."""
        source = js(self.calendars.get(year), "days")
        if not truthy(source):
            source = js(self.profile_file, "contributions", str(year))
        if not truthy(source):
            return None
        leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
        days = 366 if leap else 365
        first = (tz.days_from_civil(year, 1, 1) + 4) % 7
        size = (first + days + 6) // 7 * 7
        cells = [-1] * size
        total = 0
        index = first
        prefix = "%04d-" % year
        for month in range(1, 13):
            length = 29 if month == 2 and leap else tz._MONTH_DAYS[month - 1]
            for day in range(1, length + 1):
                value = source.get("%s%02d-%02d" % (prefix, month, day))
                if value is not None:
                    total += value
                    cells[index] = min(4, -(-value // 3)) if isinstance(value, int) else min(4, _ceil(value / 3))
                index += 1
        return cells, total

    def ensure_calendar(self, year):
        if not self.github or truthy(js(self.profile_file, "contributions", str(year))):
            return
        status = self.calendars.get(year)
        if truthy(js(status, "loading")) or truthy(js(status, "days")):
            return
        client = self.github
        self.calendars[year] = {"loading": True}
        net.wifi.retry()

        def ok(result):
            if self.github is not client:
                return
            self.calendars[year] = {"days": result["days"], "summary": result["summary"]}
            self.github_status = result["status"]

        def err(error):
            if self.github is not client:
                return
            self.calendars[year] = {"error": message(error, "")}

        def fin():
            if self.github is client and self.state.page.kind == "overview" and self.selected_year == year:
                self.render()

        self.spawn(client.calendar(year), ok, err, fin)

    # -- images ------------------------------------------------------------

    def avatar(self, size):
        """A holder the painter reads; the image arrives once downloaded."""
        holder = self.avatars.get(size)
        if holder is None:
            holder = self.avatars[size] = {"image": None}
            url = js(self.profile, "avatar_url")
            if isinstance(url, str) and url.startswith(AVATAR_PREFIX + "/"):
                path = url[len(AVATAR_PREFIX):]
                path += ("&" if "?" in path else "?") + "s=%d" % size
                self.spawn(self.fetch_avatar(path, holder, self.profile), err=lambda error: None)
        return holder

    def fetch_avatar(self, path, holder, owner):
        status, _headers, body = yield from net.request(net.AVATARS, path, {"User-Agent": github.USER_AGENT})
        if status == 200 and self.profile is owner:
            holder["image"] = image.load(body)  # noqa: F821
            self.dirty = True

    def qr_modules(self, url):
        if self.qr is None or self.qr[0] != url:
            self.qr = (url, qr.matrix(url))
        return self.qr[1]

    # -- rendering ---------------------------------------------------------

    def render(self):
        self.rendered_at = badge.ticks  # noqa: F821
        self.layout = None
        gc.collect()
        try:
            layout, location, a_label, c_label = views.render(self)
        except MemoryError:
            # The badge cannot lay out this page (a very large file, say): show an error instead.
            page = self.state.page
            page.data = None
            page.loading = False
            page.error = MEMORY_MESSAGE
            page.loading_title = page.loading_title or page.title or views.section_name(page.section)
            if page.retry is None:
                page.retry = self.back
            gc.collect()
            layout, location, a_label, c_label = views.render(self)
        self.layout = layout
        self.labels = (a_label, c_label)
        if location != self.location:
            self.location = location
            self.chrome = True
        scroll = self.state.scroll if self.state.scroll is not None else 0
        self.scroll = max(0, min(scroll, layout.max_scroll()))
        if layout.items:
            self.state.index = max(0, min(self.state.index, len(layout.items) - 1))
        self.dirty = True
        self.chrome = True

    def relayout(self):
        """Lay out the same page again keeping the scroll (profile clock tick)."""
        scroll = self.scroll
        layout = views.render(self)[0]
        self.layout = layout
        self.scroll = max(0, min(scroll, layout.max_scroll()))
        self.dirty = True

    # -- input -------------------------------------------------------------

    def control(self, key):
        items = self.layout.items
        if key == "a":
            if items:
                items[self.state.index][2]()
            return
        if key == "b":
            self.back()
            return
        if key == "c":
            if self.state.page.kind != "menu":
                self.open("menu")
            return
        direction = -1 if key == "up" else 1
        limit = self.layout.max_scroll()
        if not items:
            self.scroll_by(direction, limit)
            return
        index = self.state.index
        if direction < 0 and index == 0 and self.scroll > 0:
            self.scroll_by(direction, limit)
            return
        if direction > 0 and index == len(items) - 1 and self.scroll < limit:
            self.scroll_by(direction, limit)
            return
        target = max(0, min(index + direction, len(items) - 1))
        top, bottom = items[target][0] - self.scroll, items[target][1] - self.scroll
        if direction > 0:
            on_screen = items[index][0] - self.scroll < ui.VIEW_H
            near = top < ui.VIEW_H + SCROLL_STEP
        else:
            on_screen = items[index][1] - self.scroll > 0
            near = bottom > -SCROLL_STEP
        if top >= 0 and bottom <= ui.VIEW_H:
            self.state.index = target
        elif direction < 0 and index == 0:
            self.state.index = 0
        elif on_screen and near:
            # The next item is cut off at the edge or starts within one scroll step of it:
            # select it and scroll just enough to show it, so each press moves one item.
            self.state.index = target
            if direction > 0:
                shift = _ceil(max(0, min(bottom - ui.VIEW_H, top)))
            else:
                shift = -_ceil(-min(0, max(top, bottom - ui.VIEW_H)))
            self.scroll = max(0, min(self.scroll + shift, limit))
        else:
            self.scroll_by(direction, limit)
            return
        self.dirty = True

    def scroll_by(self, direction, limit):
        scroll = max(0, min(self.scroll + direction * SCROLL_STEP, limit))
        if scroll != self.scroll:
            self.scroll = scroll
            self.dirty = True

    def buttons(self):
        # The firmware samples the switches once per frame without debouncing, so
        # contact bounce shows up as extra press edges within a few milliseconds.
        now = badge.ticks  # noqa: F821
        pressed = False
        for key, button in KEYS:
            if badge.released(button):  # noqa: F821
                self.released[key] = now
            elif badge.pressed(button):  # noqa: F821
                last = self.released.get(key)
                if last is not None and time.ticks_diff(now, last) < DEBOUNCE:
                    continue
                self.presses += 1
                pressed = True
                self.repeat = (key, button, None, REPEAT_DELAY) if key in ("up", "down") else None
                self.control(key)
        if self.repeat and not pressed:
            key, button, due, wait = self.repeat
            if not badge.held(button):  # noqa: F821
                if time.ticks_diff(now, self.released[key]) >= DEBOUNCE:
                    self.repeat = None
            elif due is None:
                # This is the first poll after the frame that moved, so the move is on screen now.
                # Timing the hold from here keeps a slow repaint from using up the repeat delay.
                self.repeat = (key, button, now + wait, wait)
            elif time.ticks_diff(now, due) >= 0:
                self.repeat = (key, button, None, REPEAT_RATE)
                self.presses += 1
                self.control(key)

    # -- header ------------------------------------------------------------

    def status(self):
        utc = self.utc()
        if utc is not None:
            clock = tz.clock(utc, self.offset(utc))
            minute = int(utc) // 60
            if minute != self.minute:
                if self.minute is not None and self.state.page.kind == "overview" and self.profile is not None \
                        and not self.state.page.loading and not truthy(self.state.page.error):
                    self.relayout()
                self.minute = minute
        else:
            clock = "--:--"
        if clock != self.clock:
            self.clock = clock
            self.chrome = True
        now = badge.ticks  # noqa: F821
        if self.battery_at is None or time.ticks_diff(now, self.battery_at) >= BATTERY_PERIOD:
            self.battery_at = now
            level = probe.BATTERY if probe else None
            if level is None:
                try:
                    level = badge.battery_level()  # noqa: F821
                except Exception:  # noqa: BLE001 - no fuel gauge: show "--%"
                    level = None
            if level != self.battery:
                self.battery = level
                self.chrome = True
        online = net.wifi.online()
        if online != self.online or self.wifi_at is None or time.ticks_diff(now, self.wifi_at) >= WIFI_PERIOD:
            self.wifi_at = now
            bars = net.wifi.bars()
            if online != self.online or bars != self.bars:
                self.online = online
                self.bars = bars
                self.chrome = True

    # -- frame -------------------------------------------------------------

    def update(self):
        self.buttons()
        if self.tasks:
            self.step()
        self.status()
        layout = self.layout
        if self.dirty or layout.animated:
            ui.paint_body(layout, self.scroll, self.state.index, badge.ticks)  # noqa: F821
            self.dirty = False
        if self.chrome:
            ui.paint_header(self.location, self.online, self.bars, self.battery, self.clock)
            ui.paint_footer(self.labels[0], self.labels[1])
            self.chrome = False
        if probe and not self.tasks and self.idled != self.presses:
            self.idled = self.presses
            probe.idle(self.presses)


def _ceil(value):
    whole = int(value)
    return whole + 1 if value > whole else whole


app = App()


def update():
    app.update()


__all__ = ["App", "app", "update"]
