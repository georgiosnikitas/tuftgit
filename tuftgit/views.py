# Screen content: a port of the simulator's render() switch (simulator/tuftgit.js)
# onto ui.Layout. Each screen function adds blocks to a layout; row actions are
# closures over the app object `A` (app.py), which owns navigation and loading.
import ojson
import ui
from github import U, en_us, first, js, js_str, truthy

SECTIONS = (
    ("overview", "Overview", "home", "Profile and contribution activity"),
    ("repos", "Repositories", "repo", "Code, issues, pull requests and more"),
    ("projects", "Projects", "board", "Boards, columns and cards"),
    ("discussions", "Discussions", "chat", "Conversations across repositories"),
    ("packages", "Packages", "box", "Published packages"),
    ("stars", "Stars", "star", "Starred repositories"),
)
ELLIPSIS = "\u2026"
DOT = " \u00b7 "
COFFEE_URL = "https://buymeacoffee.com/georgiosnikitas"
COFFEE_PITCH = "Tuftgit is brewed on late nights and strong coffee. Enjoying it? Fuel the next commit."


def standalone(kind):
    """Screens that work before a profile loads."""
    return kind == "menu" or kind == "coffee"


def section_name(key):
    for name, title, _symbol, _hint in SECTIONS:
        if name == key:
            return title
    return None


def text(value):
    """element.textContent = value (undefined leaves it empty, null clears it)."""
    if value is U or value is None:
        return ""
    return js_str(value)


def hint(value):
    return js_str(value) if truthy(value) else None


def tag(value):
    """row(..., tag): undefined means no tag; anything else is shown (null as empty)."""
    if value is U:
        return None
    return text(value)


def count(value):
    """Intl.NumberFormat("en-US").format(value)"""
    if value is None:
        return "0"
    if value is U:
        return "NaN"
    return en_us(value)


def length(value):
    return len(value) if isinstance(value, (list, str)) else 0


def last_segment(path):
    return path.split("/")[-1]


def repo_key(repo):
    """`${repo.owner}/${repo.name}`"""
    return js_str(js(repo, "owner")) + "/" + js_str(js(repo, "name"))


# ---------------------------------------------------------------- shared blocks

def ref_label(ref):
    if ref is None:
        return "Default branch"
    return "%s%s%s" % ("Branch" if js(ref, "kind") == "branch" else "Tag", DOT, js_str(js(ref, "name")))


def record_list(A, L, title, entries, symbol="issue"):
    page = A.state.page
    L.heading(title, "%d %s" % (len(entries), "ENTRY" if len(entries) == 1 else "ENTRIES"))
    if title == "Contribution activity":
        summary = js(A.calendars.get(A.selected_year), "summary")
        if truthy(summary):
            L.panel([("h3", "%d contribution overview" % A.selected_year),
                     ("meta", "%s commits%s%s issues%s%s pull requests%s%s reviews" % (
                         count(js(summary, "commits")), DOT, count(js(summary, "issues")), DOT,
                         count(js(summary, "pullRequests")), DOT, count(js(summary, "reviews"))))])
        L.panel([("meta", "GitHub only returns recent public events; this is not a full history.")])
    if title == "Discussions" and page.kind == "discussions":
        L.panel([("meta", "Discussions created by this profile.")])
    if not entries:
        L.panel([("p", "No entries returned.")])
        return
    rows = []
    for entry in entries:
        badge = js(entry, "badge")
        rows.append((text(js(entry, "title")), hint(js(entry, "meta")), symbol, _record_action(A, entry),
                     tag(badge), "red" if badge == "Failed" else "teal"))
    L.rows(rows)


def _merged(entry, extra):
    merged = dict(entry)
    for key in extra:
        merged[key] = extra[key]
    return merged


def _with_checks(client, entry):
    checks = yield from client.action_checks(entry["repository"], entry)
    return _merged(entry, {"checks": checks})


def _with_issue(client, entry):
    details = yield from client.issue_details(entry["issueRef"])
    return _merged(entry, details)


def _with_comments(client, entry):
    comments = yield from client.discussion_comments(entry["discussionId"])
    return _merged(entry, {"comments": comments})


def _with_task(client, entry):
    details = yield from client.task_details(entry["task"])
    return _merged(entry, details)


def _record_action(A, entry):
    def action():
        page = A.state.page
        title = js(entry, "title")
        if truthy(js(entry, "repository")):
            A.open_loaded("detail", title, lambda: _with_checks(A.github, entry))
        elif page.title == "Issues" and truthy(js(entry, "issueRef")):
            A.open_loaded("detail", title, lambda: _with_issue(A.github, entry))
        elif page.kind == "packages" and not truthy(js(A.profile_file, "packages")):
            A.open_loaded("detail", title, lambda: A.github.package(entry))
        elif page.kind == "discussions" and truthy(js(entry, "discussionId")):
            A.open_loaded("detail", title, lambda: _with_comments(A.github, entry))
        elif page.kind == "column" and truthy(js(entry, "task")):
            A.open_loaded("detail", title, lambda: _with_task(A.github, entry))
        elif truthy(js(entry, "activityCommit")):
            A.open("detail", entry)
            A.load_activity_commit(A.state.page, A.github)
        else:
            A.open("detail", entry)
    return action


def _comment_count(comments):
    total = 0
    for comment in comments:
        replies = js(comment, "replies")
        total += 1 + _comment_count(replies if truthy(replies) else [])
    return total


def _comment(comment):
    children = [("h3", text(js(comment, "meta"))), ("p", text(first(js(comment, "body"), "No comment text.")))]
    replies = js(comment, "replies")
    for reply in (replies if truthy(replies) else []):
        children.append(("reply", _comment(reply)))
    return children


def _section(L, title, values, empty, fmt=text):
    if isinstance(values, list) and values:
        lines = [("meta", fmt(value)) for value in values]
    else:
        lines = [("meta", empty)]
    L.panel([("h3", title)] + lines)


def _at(login):
    return "@" + js_str(login)


def _linked(item):
    return js_str(js(item, "title")) + DOT + js_str(js(item, "meta"))


def pill_pen(badge):
    slug = ""
    gap = False
    for ch in badge.lower():
        if "a" <= ch <= "z":
            slug += ch
            gap = False
        elif not gap:
            slug += "-"
            gap = True
    if slug in ("passed", "clear", "answered"):
        return "green"
    if slug in ("failed", "blocked"):
        return "red"
    if slug in ("open", "discussion", "public"):
        return "blue"
    if slug == "review":
        return "peach"
    return "sub"


def record_detail(A, L, entry):
    page = A.state.page
    L.heading(text(js(entry, "title")), hint(js(entry, "meta")))
    content = [("p", text(first(js(entry, "body"), "No description provided.")))]
    badge = js(entry, "badge")
    if truthy(badge):
        badge = js_str(badge)
        content.insert(0, ("pill", badge, pill_pen(badge)))
    note = js(entry, "note")
    if truthy(note):
        content.append(("meta", js_str(note)))
    L.panel(content)
    comments = js(entry, "comments")
    if isinstance(comments, list):
        L.panel([("h3", "Comments (%d)" % _comment_count(comments))])
        if not comments:
            L.panel([("meta", "No comments yet.")])
        else:
            for comment in comments:
                L.panel(_comment(comment))
    if truthy(js(entry, "issueDetails")):
        _section(L, "Assignees", js(entry, "assignees"), "Unassigned", _at)
        _section(L, "Labels", js(entry, "labels"), "No labels")
        kind = js(entry, "type")
        _section(L, "Type", [kind] if truthy(kind) else [], "Not specified")
        error = js(entry, "projectError")
        _section(L, "Projects", js(entry, "projects"),
                 "Could not load projects: " + js_str(error) if truthy(error) else "No projects")
        milestone = js(entry, "milestone")
        _section(L, "Milestone", [milestone] if truthy(milestone) else [], "No milestone")
        _section(L, "Relationships", js(entry, "relationships"), "No linked issues", _linked)
        _section(L, "Development", js(entry, "development"), "No linked pull requests or commits", _linked)
        _section(L, "Participants", js(entry, "participants"), "No participants", _at)
    if page.commit_loading:
        L.panel([("meta", "Loading latest commit message" + ELLIPSIS)])
    if truthy(page.commit_message):
        L.panel([("h3", "Latest commit"), ("p", page.commit_message)])
    if truthy(page.commit_error):
        L.panel([("p", "Could not load latest commit: " + page.commit_error)])
        L.rows([("Retry", "Load the commit message again", "pulse",
                 lambda: A.load_activity_commit(A.state.page, A.github), None, None)])
    checks = js(entry, "checks")
    if truthy(checks):
        L.panel([("h3", "Workflow checks")] + [("meta", text(check)) for check in checks])


# ---------------------------------------------------------------- overview & profile

def overview(A, L):
    profile = A.profile
    profile_file = A.profile_file
    status = js(profile_file, "status")
    if not truthy(status):
        parts = [value for value in (js(A.github_status, "emoji"), js(A.github_status, "message")) if truthy(value)]
        status = " ".join(js_str(value) for value in parts)
    descriptions = []
    if truthy(status):
        descriptions.append(js_str(status))
    bio = js(profile, "bio")
    if truthy(bio) and bio != status:
        descriptions.append(js_str(bio))
    zone = js(profile_file, "timeZone")
    year = A.selected_year
    data = A.year_data(year)
    if data is None:
        status = A.calendars.get(year)
        if truthy(js(status, "loading")):
            calendar_hint = "Loading contribution calendar" + ELLIPSIS
        else:
            calendar_hint = text(first(js(status, "error"), "No contribution calendar available."))
    else:
        calendar_hint = None
    L.overview({
        "name": text(first(js(profile, "name"), js(profile, "login"))),
        "login": text(js(profile, "login")),
        "descriptions": descriptions,
        "location": text(first(js(profile, "location"), "No location set")),
        "time": A.profile_time(zone) if truthy(zone) else None,
        "followers": count(js(profile, "followers")),
        "following": count(js(profile, "following")),
        "avatar": A.avatar(40),
        "year": year,
        "total": None if data is None else count(data[1]),
        "cells": None if data is None else data[0],
        "calendar_hint": calendar_hint,
        "open_profile": lambda: A.open("profile"),
        "open_years": lambda: A.open("years"),
        "open_activity": lambda: A.open_loaded("activity", "Contribution activity",
                                               lambda: A.github.activity(A.selected_year)),
    })


def profile_detail(A, L):
    profile = A.profile
    login = text(js(profile, "login"))
    name = js(profile, "name")
    name = ojson.js_trim(name) if isinstance(name, str) else ""
    if name and name.lower() != login.lower():
        title, handle = name, "@" + login
    else:
        title, handle = "@" + login, None
    L.share(title, handle, A.avatar(68), A.qr_modules("https://github.com/" + login))


def years(A, L):
    L.heading("Switch contribution year")
    current = A.local_year()
    try:
        first_year = int(text(js(A.profile, "created_at"))[:4])
        total = max(1, current - first_year + 1)
    except ValueError:
        total = 0
    rows = []
    for index in range(total):
        year = current - index
        annual = A.year_data(year)
        rows.append((str(year), "%s contributions" % count(annual[1]) if annual else "Load calendar", "chart",
                     _pick_year(A, year), "SELECTED" if year == A.selected_year else None, None))
    L.rows(rows)


def _pick_year(A, year):
    def action():
        A.selected_year = year
        A.ensure_calendar(year)
        A.back()
    return action


# ---------------------------------------------------------------- repositories

def repo_list(A, L, repositories):
    L.heading("Repositories", "%d REPOSITORIES" % len(repositories))
    if not repositories:
        L.panel([("p", "No repositories returned.")])
    rows = []
    for repo in repositories:
        parts = [js_str(value) for value in (js(repo, "language"), js(repo, "description")) if truthy(value)]
        rows.append((text(js(repo, "name")), hint(DOT.join(parts)), "repo", _opener(A, "repo", repo),
                     "\u2605 " + js_str(js(repo, "stars")), "peach"))
    L.rows(rows)


def _opener(A, kind, data, title=None):
    return lambda: A.open(kind, data, title)


def _account_data(A, repo, key, title):
    def action():
        supplemental = js(A.profile_file, "repositories", repo_key(repo))
        value = js(supplemental, key)
        if truthy(value):
            A.open("project-list" if key == "projects" else "records", value, title)
        elif key == "security":
            A.open("security", repo, title)
        else:
            A.open_loaded("project-list" if key == "projects" else "records", title,
                          lambda: getattr(A.github, key)(repo))
    return action


def _actions(client, repo):
    entries = yield from client.actions(repo)
    result = []
    for entry in entries:
        result.append(_merged(entry, {"repository": repo}))
    return result


def repository(A, L, repo):
    L.heading(text(repo.get("name")), hint(repo.get("owner")))
    L.panel([("p", text(first(js(repo, "description"), "No description provided.")))])
    L.metrics([(count(js(repo, "stars")), "Stars"), (text(first(js(repo, "language"), "Not specified")), "Language")])
    label = ref_label(A.selected_ref(repo))
    links = (
        ("Code", "Files & folders" + DOT + label, "code", lambda: A.browse_folder(repo)),
        ("Branches & tags", label, "branch", _opener(A, "ref-menu", repo)),
        ("Commits", "History" + DOT + label, "code",
         lambda: A.open_loaded("commits", "Commits",
                               lambda: _commit_page(A.github, repo, A.selected_ref(repo)))),
        ("Issues", "Open and closed tickets", "issue",
         lambda: A.open_loaded("records", "Issues", lambda: A.github.issues(repo))),
        ("Pull requests", "Open, closed and merged changes", "pull",
         lambda: A.open_loaded("records", "Pull requests", lambda: A.github.pull_requests(repo))),
        ("Discussions", "Topics and replies", "chat", _account_data(A, repo, "discussions", "Discussions")),
        ("Actions", "Workflow runs and checks", "play",
         lambda: A.open_loaded("records", "Actions", lambda: _actions(A.github, repo))),
        ("Projects", "Boards and cards", "board", _account_data(A, repo, "projects", "Projects")),
        ("Security & quality", "Alerts and findings", "shield",
         _account_data(A, repo, "security", "Security & quality")),
        ("Insights", "Repository statistics", "chart",
         lambda: A.open_loaded("insights", "Insights", lambda: A.github.insights(repo))),
    )
    L.rows([(title, value, symbol, action, None, None) for title, value, symbol, action in links])


def _refs(client, repo, kind):
    refs = yield from (client.branches(repo) if kind == "branch" else client.tags(repo))
    return {"repo": repo, "kind": kind, "refs": refs}


def _commit_page(client, repo, ref, page=1):
    result = yield from client.commits(repo, ref, page)
    return _merged({"repo": repo, "ref": ref, "page": page}, result)


def _commit_data(client, repo, sha):
    commit = yield from client.commit(repo, sha)
    return {"repo": repo, "commit": commit}


def ref_menu(A, L, repo):
    L.heading("Branches & tags", hint(repo.get("name")))
    L.panel([("meta", "Current: " + ref_label(A.selected_ref(repo)))])
    L.rows([
        ("Branches", "Browse repository branches", "branch",
         lambda: A.open_loaded("refs", "Branches", lambda: _refs(A.github, repo, "branch")), None, None),
        ("Tags", "Browse repository tags", "tag",
         lambda: A.open_loaded("refs", "Tags", lambda: _refs(A.github, repo, "tag")), None, None),
    ])


def _pick_ref(A, repo, ref):
    def action():
        A.refs[repo_key(repo)] = ref
        A.open_loaded("folder", text(js(repo, "name")), lambda: folder_data(A.github, repo, "", ref))
    return action


def ref_list(A, L, data):
    repo = data["repo"]
    kind = data["kind"]
    refs = data["refs"]
    L.heading("Branches" if kind == "branch" else "Tags", hint(repo.get("name")))
    if not refs:
        L.panel([("p", "No branches returned." if kind == "branch" else "No tags returned.")])
        return
    current = A.selected_ref(repo)
    rows = []
    for ref in refs:
        selected = current is not None and current.get("kind") == ref.get("kind") and current.get("name") == ref.get("name")
        default = ref.get("kind") == "branch" and ref.get("name") == js(repo, "defaultBranch")
        rows.append((text(ref.get("name")), "Default branch" if default else "Branch" if kind == "branch" else "Tag",
                     "branch" if kind == "branch" else "tag", _pick_ref(A, repo, ref),
                     "SELECTED" if selected else "DEFAULT" if default else None, None))
    L.rows(rows)


def commit_history(A, L, data):
    repo = data["repo"]
    ref = data["ref"]
    entries = data["commits"]
    L.heading("Commits", "%s%s%s" % (text(js(repo, "name")), DOT, ref_label(ref)))
    if not entries and not data["hasMore"]:
        L.panel([("p", "No commits returned.")])
        return
    rows = [(text(js(entry, "title")), hint(js(entry, "meta")), "code",
             lambda entry=entry: A.open_loaded("commit", "Commit",
                                                 lambda: _commit_data(A.github, repo, entry["sha"])), None, None)
            for entry in entries]
    if data["hasMore"] or data.get("moreError"):
        page = A.state.page
        title = "Loading older commits" if data.get("moreLoading") else \
            "Retry loading older commits" if data.get("moreError") else "Load older commits"
        rows.append((title, text(data.get("moreError") or "Show more of this ref's history"),
                     "branch", lambda: A.load_more_commits(page), None, None))
    L.rows(rows)


def commit_detail(A, L, data):
    repo = data["repo"]
    commit = data["commit"]
    L.heading("Commit", "%s%s%s" % (text(js(repo, "name")), DOT, commit["sha"][:7]))
    L.panel([("p", commit["message"]), ("meta", "%s%s%s" % (commit["author"], DOT, commit["date"]))])
    files = commit["files"]
    if not files:
        L.panel([("p", "No changed files returned.")])
        return
    L.rows([(text(js(file, "filename")),
             "%s%s+%s / -%s" % (file["status"], DOT, file["additions"], file["deletions"]),
             "code", _commit_file_action(A, repo, commit, file), None, None) for file in files])


def _commit_file_action(A, repo, commit, file):
    def action():
        A.open_loaded("diff", text(file["filename"]), lambda: _file_diff(A.github, repo, commit, file))
    return action


def _file_diff(client, repo, commit, file):
    lines = yield from client.commit_diff(repo, commit["sha"], file["filename"])
    return {"repo": repo, "commit": commit, "file": file, "lines": lines}


def file_diff(A, L, data):
    file = data["file"]
    commit = data["commit"]
    L.heading(text(file["filename"]), "%s%s%s" % (commit["sha"][:7], DOT, file["status"]))
    L.panel([("meta", "+%s additions%s-%s deletions" %
              (file["additions"], DOT, file["deletions"]))])
    if data["lines"] is None:
        L.panel([("p", "GitHub did not provide a text diff for this file.")])
        return
    L.code(data["lines"], "Diff")


def folder_data(client, repo, path, ref):
    files = yield from client.folder(repo, path, ref)
    return {"repo": repo, "path": path, "ref": ref, "files": files}


def _file_action(A, repo, item, ref):
    def action():
        if item.get("type") == "dir":
            A.browse_folder(repo, item.get("path"), ref)
        else:
            A.open_loaded("file", text(item.get("name")), lambda: A.github.file(repo, item, ref))
    return action


def folder(A, L, data):
    repo = data["repo"]
    path = data["path"]
    ref = data["ref"]
    files = data["files"]
    parts = [value for value in (text(repo.get("name")), ref_label(ref), path, "CODE") if value]
    L.heading(last_segment(path) or text(repo.get("name")), " / ".join(parts))
    rows = []
    for item in files:
        is_dir = item.get("type") == "dir"
        rows.append((text(item.get("name")), "Folder" if is_dir else count(js(item, "size")) + " bytes",
                     "folder" if is_dir else "code", _file_action(A, repo, item, ref), None,
                     "peach" if is_dir else "blue"))
    if not files:
        L.panel([("p", "No files or folders returned.")])
    L.rows(rows)


def source_file(A, L, data):
    L.heading(text(js(data, "name")), "%s / %s" % (js_str(js(data, "path")), js_str(js(data, "language"))))
    L.code(data["lines"], data.get("language"))


# ---------------------------------------------------------------- projects & insights

def _project_action(A, project):
    def action():
        if truthy(js(project, "views")):
            A.open("project", project)
        else:
            A.open_loaded("project", text(js(project, "title")), lambda: A.github.project(project))
    return action


def project_list(A, L, projects, empty="No projects returned."):
    L.heading("Projects", "%d %s" % (len(projects), "PROJECT" if len(projects) == 1 else "PROJECTS"))
    if not projects:
        L.panel([("p", empty)])
        return
    L.rows([(text(js(project, "title")), hint(js(project, "meta")), "board", _project_action(A, project), None, None)
            for project in projects])


def project_detail(A, L, project):
    L.heading(text(js(project, "title")), "PROJECT / VIEWS")
    views = js(project, "views")
    if not views:
        L.panel([("p", "No views returned.")])
        return
    rows = []
    for view in views:
        rows.append((text(js(view, "title")), hint(first(js(view, "meta"), "%d columns" % length(js(view, "columns")))),
                     "board", _opener(A, "board", view), None, None))
    L.rows(rows)


def board_view(A, L, board):
    L.heading(text(js(board, "title")), "BOARD / COLUMNS")
    meta = js(board, "meta")
    if truthy(meta):
        L.panel([("meta", js_str(meta))])
    accents = ("purple", "peach", "green")
    rows = []
    for index, column in enumerate(js(board, "columns")):
        cards = js(column, "cards")
        titles = DOT.join(text(js(card, "title")) for card in cards)
        rows.append((text(js(column, "title")), hint(titles), "board", _opener(A, "column", column),
                     str(len(cards)), accents[index % 3], True))
    L.rows(rows)


def insights(A, L, data):
    L.heading("Insights", "REPOSITORY")
    L.metrics([(text(value), text(label)) for value, label in data["metrics"]])
    L.rows([(text(js(entry, "title")), hint(js(entry, "meta")), "chart", _opener(A, "detail", entry), None, None)
            for entry in data["entries"]])


def security(A, L, repo):
    L.heading("Security & quality", "REPOSITORY ALERTS")
    rows = []
    for label, category in (("Dependabot", "dependabot"), ("Code scanning", "code"), ("Secret scanning", "secrets")):
        rows.append((label, "Requires access to alerts", "shield", _security_action(A, repo, label, category), None, None))
    L.rows(rows)


def _security_action(A, repo, label, category):
    return lambda: A.open_loaded("records", label, lambda: A.github.security(repo, category))


# ---------------------------------------------------------------- menu, profiles, connection

def _jumper(A, key):
    return lambda: A.jump(key)


def menu(A, L):
    L.heading("MENU")
    rows = [(title, value, symbol, _jumper(A, key), None, None) for key, title, symbol, value in SECTIONS]
    latte = A.theme == "macchiato"
    rows.append(("Switch theme", "Move to Latte" if latte else "Move to Macchiato", "sun",
                 lambda: A.set_theme("latte" if A.theme == "macchiato" else "macchiato"), None, None))
    rows.append(("Select profile", "Browsing @" + text(js(A.profile, "login")) if A.profile is not None
                 else "Choose a configured profile", "user", _opener(A, "profiles", None), None, None))
    rows.append(("Buy Me a Coffee", "Support Tuftgit", "bmc", _opener(A, "coffee", None), None, None))
    L.rows(rows)


def coffee(A, L):
    L.coffee("Buy Me a Coffee", COFFEE_PITCH, A.qr_modules(COFFEE_URL))


def _load_profile(A, entry):
    return lambda: A.load_profile(entry)


def profile_picker(A, L):
    L.heading("Select profile")
    if A.profile_loading or A.config is None or A.profile_message:
        L.panel([("p", A.profile_message)])
    if A.config is not None:
        entries, default = A.config
        L.rows([("@" + entry["username"], "Default on startup" if entry is default else "", "user",
                 _load_profile(A, entry), "SELECTED" if entry is A.profile_file else None, None)
                for entry in entries])
    elif not A.profile_loading:
        L.rows([("Retry", "Read profiles.json again", "pulse", A.load_profiles, None, None)])


def connection(A, L):
    failed = not A.profile_loading
    target = A.target
    L.heading("Connection interrupted" if failed else "Connecting to GitHub",
              "@" + target if target else "PROFILE SETUP")
    if failed:
        title, message = "Connection paused", A.profile_message
    elif target:
        title, message = "@" + target, "Fetching your profile and setting up Tuftgit."
    else:
        title, message = "Preparing your profile", "Reading your configured GitHub profiles."
    L.connection(title, message, failed, A.rendered_at)
    if failed:
        configured = A.config is not None
        L.rows([
            ("Retry connection" if configured else "Reload profiles",
             "Try GitHub again" if configured else "Read profiles.json again", "pulse",
             (lambda: A.load_profile(A.config[1])) if configured else A.load_profiles, None, None),
            ("Select profile", "Choose another configured account" if configured else "Retry profile setup",
             "user", _opener(A, "profiles", None), None, None),
        ])


# ---------------------------------------------------------------- render

def render(A):
    """Lay out the current page -> (layout, header location, A label, C label)."""
    page = A.state.page
    kind = page.kind
    data = page.data
    L = ui.Layout()
    if kind == "menu":
        location = "Menu"
    elif kind == "coffee":
        location = "Coffee"
    elif kind == "profiles":
        location = "Profiles"
    elif kind == "profile":
        location = "Profile"
    else:
        location = section_name(page.section) or ""
    if page.loading:
        L.heading(page.loading_title)
        L.panel([("p", "Loading from GitHub" + ELLIPSIS)])
    elif truthy(page.error):
        L.heading(page.loading_title)
        L.panel([("p", page.error)])
        L.rows([("Retry", "Request this page again", "pulse", page.retry, None, None)])
    elif kind == "profiles":
        profile_picker(A, L)
    elif A.profile is None and not standalone(kind):
        connection(A, L)
    elif kind == "coffee":
        coffee(A, L)
    elif kind == "overview":
        overview(A, L)
    elif kind == "profile":
        profile_detail(A, L)
    elif kind == "years":
        years(A, L)
    elif kind == "activity":
        record_list(A, L, "Contribution activity", data, "pulse")
    elif kind == "repos":
        repo_list(A, L, data)
    elif kind == "repo":
        repository(A, L, data)
    elif kind == "ref-menu":
        ref_menu(A, L, data)
    elif kind == "refs":
        ref_list(A, L, data)
    elif kind == "commits":
        commit_history(A, L, data)
    elif kind == "commit":
        commit_detail(A, L, data)
    elif kind == "diff":
        file_diff(A, L, data)
    elif kind == "folder":
        folder(A, L, data)
    elif kind == "file":
        source_file(A, L, data)
    elif kind == "projects":
        project_list(A, L, data, "No public projects are listed for this profile. Private projects require authentication.")
    elif kind in ("discussions", "packages"):
        record_list(A, L, section_name(page.section), data, "box" if kind == "packages" else "chat")
    elif kind == "stars":
        record_list(A, L, "Stars", data, "star")
    elif kind == "records":
        title = page.title
        symbol = "chat" if title == "Discussions" else "play" if title == "Actions" else \
            "shield" if title == "Security & quality" else "issue"
        record_list(A, L, title, data if data is not None else [], symbol)
    elif kind == "detail":
        record_detail(A, L, data)
    elif kind == "project-list":
        project_list(A, L, data)
    elif kind == "project":
        project_detail(A, L, data)
    elif kind == "board":
        board_view(A, L, data)
    elif kind == "column":
        record_list(A, L, text(js(data, "title")), js(data, "cards"), "board")
    elif kind == "insights":
        insights(A, L, data)
    elif kind == "security":
        security(A, L, data)
    elif kind == "menu":
        menu(A, L)
    elif kind == "unavailable":
        L.heading(page.title)
        L.panel([("p", text(js(data, "explanation")))])
    else:
        raise ValueError("Unknown screen: " + kind)
    L.done()
    return L, location, "Open" if L.items else "\u2014", "-" if kind == "menu" else "Menu"

