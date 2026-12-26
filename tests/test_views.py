import sys
import types
import unittest
from unittest.mock import patch

from support import run

with patch.dict(sys.modules, {"ui": types.ModuleType("ui")}):
    import views


REPO = {"owner": "octocat", "name": "repo", "defaultBranch": "main"}
SHA = "a" * 40


class Layout:
    def __init__(self):
        self.rows_data = []
        self.code_data = None

    def heading(self, *args):
        pass

    def panel(self, *args):
        pass

    def metrics(self, *args):
        pass

    def rows(self, entries):
        self.rows_data = entries

    def code(self, lines, language):
        self.code_data = (lines, language)


class Client:
    def commits(self, repo, ref, page=1):
        yield
        return {"commits": [{"sha": SHA, "title": "Add a feature", "meta": "@octocat · 2025-03-01"}],
                "hasMore": page == 1}

    def commit(self, repo, sha):
        yield
        return {"sha": sha, "message": "Add a feature", "author": "octocat", "date": "2025-03-01",
                "files": [{"filename": "src/app.py", "status": "modified", "additions": 1, "deletions": 1}]}

    def commit_diff(self, repo, sha, filename):
        yield
        return ["@@ -1 +1 @@", "-old", "+new"]


class App:
    def __init__(self):
        self.github = Client()
        self.state = types.SimpleNamespace(page=types.SimpleNamespace(data=None))
        self.selected = {"kind": "branch", "name": "main"}
        self.opened = None
        self.more_page = None

    def selected_ref(self, repo):
        return self.selected

    def open_loaded(self, kind, title, factory):
        self.opened = (kind, title, factory)

    def open(self, kind, data):
        self.opened = (kind, data)

    def load_more_commits(self, page):
        self.more_page = page

    def browse_folder(self, repo):
        pass


class CommitViews(unittest.TestCase):
    def test_repository_history_commit_and_diff_actions_follow_the_screen_flow(self):
        app = App()
        layout = Layout()
        views.repository(app, layout, REPO)
        next(row for row in layout.rows_data if row[0] == "Commits")[3]()
        kind, title, factory = app.opened
        self.assertEqual((kind, title), ("commits", "Commits"))
        page = run(factory())
        self.assertEqual((page["ref"], page["page"], page["hasMore"]),
                         ({"kind": "branch", "name": "main"}, 1, True))

        app.state.page = types.SimpleNamespace(data=page)
        views.commit_history(app, layout, page)
        next(row for row in layout.rows_data if row[0] == "Load older commits")[3]()
        self.assertIs(app.more_page, app.state.page)
        next(row for row in layout.rows_data if row[0] == "Add a feature")[3]()
        kind, title, factory = app.opened
        self.assertEqual((kind, title), ("commit", "Commit"))
        detail = run(factory())
        views.commit_detail(app, layout, detail)

        next(row for row in layout.rows_data if row[0] == "src/app.py")[3]()
        kind, title, factory = app.opened
        self.assertEqual((kind, title), ("diff", "src/app.py"))
        diff = run(factory())
        views.file_diff(app, layout, diff)
        self.assertEqual(layout.code_data, (["@@ -1 +1 @@", "-old", "+new"], "Diff"))
