"""github.Client against a fake transport: the simulator's github-data.test.js and
server.test.js cases, ported to the device's direct GitHub requests."""
import base64
import json
import unittest

from support import Server, github, graph, net, reply, run, secrets

REPO = {"owner": "octocat", "name": "repo"}


def fails(test, message, task):
    with test.assertRaises(github.GitHubError) as caught:
        run(task)
    test.assertIn(message, str(caught.exception))


def script(ident, value):
    return '<script type="application/json" id="%s">%s</script>' % (ident, json.dumps(value))


def memex_page(project_id, title, view, columns, payload):
    return "".join([script("memex-data", {"public": True, "id": project_id, "title": title,
                                          "shortDescription": "A roadmap"}),
                    script("memex-views", [view]), script("memex-columns-data", columns),
                    script("memex-paginated-items-data", payload)])


STATUS = [{"id": "Status", "databaseId": 2, "name": "Status", "dataType": "singleSelect",
           "settings": {"options": [{"id": "todo", "name": "Todo"}]}}]
BOARD = {"number": 1, "name": "Board", "layout": "board_layout", "filter": "", "groupBy": [2]}


def memex_item(ident, title, url=None):
    item = {"id": ident, "state": "open", "memexProjectColumnValues": [
        {"memexProjectColumnId": "Title", "value": {"title": {"raw": title},
                                                     "url": "https://github.com/674938/1506082953/issues/1"}},
        {"memexProjectColumnId": "Status", "value": {"id": "todo"}}]}
    if url:
        item["content"] = {"id": 1, "url": url}
    return item


class Transport(unittest.TestCase):
    def test_graphql_is_an_authenticated_post_with_the_operation_variables(self):
        def handler(request):
            self.assertEqual((request.host, request.path, request.method), (net.API, "/graphql", "POST"))
            self.assertEqual(request.headers["Authorization"], "Bearer test-token")
            self.assertEqual(request.headers["User-Agent"], github.USER_AGENT)
            return graph({"repository": {"pullRequests": {"nodes": [], "pageInfo": {"hasNextPage": False}}}})

        with Server(handler) as server:
            run(github.Client("octocat").graph("repoPullRequests", {"login": "octocat", "repo": "repo",
                                                                    "cursor": "next"}))
        request = server.requests[0]
        self.assertIn("pullRequests(first:100,after:$cursor,orderBy:{field:CREATED_AT,direction:DESC})",
                      request.body["query"])
        self.assertEqual(request.variables, {"login": "octocat", "repo": "repo", "cursor": "next"})

    def test_issue_project_and_task_queries_take_a_validated_number(self):
        with Server(lambda request: graph({})) as server:
            client = github.Client("octocat")
            run(client.graph("repoIssueProjects", {"login": "octocat", "repo": "repo", "number": 7, "cursor": "next"}))
            run(client.graph("repoTask", {"login": "octocat", "repo": "repo", "number": "7", "cursor": "next"}))
            for number in ("", "0", "-1", "1.5", "1e3", "07", "1234567890", "7&x=1", "@/etc/passwd", None):
                params = {"login": "octocat", "repo": "repo"}
                if number is not None:
                    params["number"] = number
                fails(self, "Invalid issue or pull request number.", client.graph("repoTask", params))
        self.assertEqual(len(server.requests), 2)
        self.assertRegex(server.requests[0].body["query"],
                         r"(?s)issue\(number:\$number\).*projectItems\(first:100,after:\$cursor\)")
        self.assertIn("issueOrPullRequest(number:$number)", server.requests[1].body["query"])
        for request in server.requests:
            self.assertEqual(request.variables, {"login": "octocat", "repo": "repo", "number": 7, "cursor": "next"})

    def test_rest_reads_are_limited_to_the_simulator_proxy_routes(self):
        with Server(lambda request: reply([])) as server:
            client = github.Client("octocat")
            for path in ("/repos/octocat/repo/branches?per_page=100&page=1",
                         "/repos/octocat/repo/tags?per_page=100&page=1",
                         "/repos/octocat/repo/commits?sha=release%2Fv1%2Bfix&per_page=100&page=1",
                         "/repos/octocat/repo/commits/" + "a" * 40,
                         "/repos/octocat/repo/contents/file?ref=refs%2Fheads%2Frelease%2Fv1%2Bfix",
                         "/repos/octocat/repo/contents/file?ref=refs%2Ftags%2Frelease%2Fv1",
                         "/repos/octocat/repo/pulls?state=all&per_page=100&page=1",
                         "/repos/octocat/repo/issues/7?per_page=100&page=1",
                         "/repos/octocat/repo/issues/7/comments?per_page=100&page=1",
                         "/repos/octocat/repo/issues/7/timeline?per_page=100&page=1"):
                run(client.get(path))
            for path, message in (("/repos/octocat/repo/issues?ref=refs%2Fheads%2Fmain", "Unsupported GitHub query."),
                                  ("/repos/octocat/repo/contents/file?ref=main", "Unsupported GitHub query."),
                                  ("/repos/octocat/repo/branches?sha=main", "Unsupported GitHub query."),
                                  ("/repos/octocat/repo/commits?sha=", "Unsupported GitHub query."),
                                  ("/repos/octocat/repo/pulls/42/merge", "Unsupported GitHub path."),
                                  ("/repos/octocat/repo/issues/7/labels", "Unsupported GitHub path."),
                                  ("/repos/octocat/repo/issues/0/comments", "Unsupported GitHub path."),
                                  ("//evil.example/repos", "Invalid GitHub path.")):
                fails(self, message, client.get(path))
        self.assertEqual(len(server.requests), 10)
        self.assertEqual(server.paths[2], "/repos/octocat/repo/commits?sha=release%2Fv1%2Bfix&per_page=100&page=1")
        self.assertEqual(server.paths[3], "/repos/octocat/repo/commits/" + "a" * 40)
        self.assertTrue(server.paths[4].endswith("?ref=refs%2Fheads%2Frelease%2Fv1%2Bfix"))
        self.assertTrue(server.paths[5].endswith("?ref=refs%2Ftags%2Frelease%2Fv1"))

    def test_errors_read_as_the_gh_cli_reports_them(self):
        client = github.Client("octocat")
        with Server(lambda request: reply({"message": "Not Found"}, 404)):
            fails(self, "gh: Not Found (HTTP 404)", client.profile())
        with Server(lambda request: reply("", 502)):
            fails(self, "gh: HTTP 502", client.profile())
        for error, message in ((OSError(113), github.NETWORK_ERROR), (ValueError("max_bytes exceeded"), github.TOO_LARGE),
                               (net.NetError("Wi-Fi is offline."), "Wi-Fi is offline.")):
            def handler(request, error=error):
                raise error
            with Server(handler):
                with self.assertRaises(github.GitHubError) as caught:
                    run(client.profile())
                self.assertEqual(str(caught.exception), message)
        for error, message in ((OSError(110), "The operation was aborted due to timeout"), (OSError(113), "fetch failed")):
            def handler(request, error=error):
                raise error
            with Server(handler):
                with self.assertRaises(github.GitHubError) as caught:
                    run(client.packages())
                self.assertEqual(str(caught.exception), message)

    def test_rest_redirects_are_followed_within_the_api(self):
        def handler(request):
            if request.path == "/repos/octocat/old":
                return reply({}, 301, {"Location": "https://api.github.com/repositories/1"})
            return reply({"name": "new"})

        with Server(handler) as server:
            self.assertEqual(run(github.Client("octocat").get("/repos/octocat/old"))["name"], "new")
        self.assertEqual(server.paths, ["/repos/octocat/old", "/repositories/1"])


class Profile(unittest.TestCase):
    def test_calendar_loads_daily_counts_and_status(self):
        def handler(request):
            self.assertEqual(request.operation, "calendar")
            self.assertEqual(request.variables, {"login": "octocat", "from": "2025-01-01T00:00:00Z",
                                                 "to": "2025-12-31T23:59:59Z"})
            return graph({"user": {"status": {"message": "Working", "emoji": "\U0001f331"}, "contributionsCollection": {
                "totalCommitContributions": 2, "totalIssueContributions": 1, "totalPullRequestContributions": 0,
                "totalPullRequestReviewContributions": 0, "contributionCalendar": {"weeks": [
                    {"contributionDays": [{"date": "2025-01-01", "contributionCount": 3}]}]}}}})

        with Server(handler):
            result = run(github.Client("octocat").calendar(2025))
        self.assertEqual(result["days"]["2025-01-01"], 3)
        self.assertEqual(result["status"]["message"], "Working")
        self.assertEqual(result["summary"]["commits"], 2)
        fails(self, "Invalid contribution year.", github.Client("octocat").calendar(2007))

    def test_push_activity_shows_event_details_and_loads_the_commit_message(self):
        head, before = "a" * 40, "b" * 40

        def handler(request):
            if request.path == "/users/octocat/events/public?per_page=100":
                return reply([{"type": "PushEvent", "repo": {"name": "octocat/repo"}, "actor": {"login": "octocat"},
                               "created_at": "2025-03-01T10:30:00Z",
                               "payload": {"ref": "refs/heads/main", "head": head, "before": before}}])
            self.assertEqual(request.path, "/repos/octocat/repo/commits/" + head)
            return reply({"commit": {"message": "Fix login\n\nExplain the change."}})

        client = github.Client("octocat")
        with Server(handler):
            [entry] = run(client.activity(2025))
            for line in ("Branch: main", "Actor: @octocat", "When: 2025-03-01T10:30:00Z", "Head commit: " + "a" * 12):
                self.assertIn(line, entry["body"])
            self.assertEqual(entry["url"], "https://github.com/octocat/repo/compare/%s...%s" % (before, head))
            self.assertEqual(run(client.activity_commit(entry["activityCommit"])), "Fix login\n\nExplain the change.")

    def test_activity_keeps_issue_descriptions_and_reports_missing_commit_messages(self):
        def handler(request):
            if "/events/public" in request.path:
                return reply([{"type": "IssuesEvent", "repo": {"name": "octocat/repo"}, "actor": {"login": "octocat"},
                               "created_at": "2025-03-01T10:30:00Z",
                               "payload": {"action": "opened", "issue": {
                                   "title": "Bug", "body": "Steps to reproduce",
                                   "html_url": "https://github.com/octocat/repo/issues/1"}}},
                              {"type": "PublicEvent", "repo": {"name": "octocat/repo"}, "actor": {"login": "octocat"},
                               "created_at": "2025-03-02T10:30:00Z", "payload": {}},
                              {"type": "WatchEvent", "repo": {"name": "octocat/repo"}, "created_at": "2024-12-31T10:30:00Z",
                               "payload": {}}])
            return reply({"commit": {}})

        client = github.Client("octocat")
        with Server(handler):
            issue, public = run(client.activity(2025))
            self.assertIn("Steps to reproduce", issue["body"])
            self.assertEqual(issue["url"], "https://github.com/octocat/repo/issues/1")
            self.assertEqual(public["title"], "Made a repository public")
            self.assertIn("Actor: @octocat", public["body"])
            fails(self, "did not return a commit message",
                  client.activity_commit({"owner": "octocat", "name": "repo", "sha": "a" * 40}))


class Discussions(unittest.TestCase):
    def test_discussions_follow_graphql_pagination(self):
        def handler(request):
            cursor = request.variables.get("cursor")
            return graph({"user": {"repositoryDiscussions": {
                "pageInfo": {"hasNextPage": not cursor, "endCursor": None if cursor else "next"},
                "nodes": [{"id": "D_kwDOExample", "title": cursor or "first", "bodyText": "body",
                           "url": "https://github.com/x/y/discussions/1", "number": 1, "createdAt": "2025-01-01",
                           "author": {"login": "octocat"}, "category": {"name": "General"},
                           "comments": {"totalCount": 2}, "repository": {"nameWithOwner": "x/y"}}]}}})

        with Server(handler) as server:
            entries = run(github.Client("octocat").discussions())
        self.assertEqual([request.variables.get("cursor") for request in server.requests], [None, "next"])
        self.assertEqual([entry["title"] for entry in entries], ["first", "next"])
        self.assertEqual(entries[0]["discussionId"], "D_kwDOExample")
        self.assertEqual(entries[0]["meta"], "x/y \u00b7 #1 \u00b7 @octocat \u00b7 2025-01-01")
        self.assertEqual(entries[0]["note"], "General \u00b7 2 comments")

    def test_discussion_comments_load_every_reply_page_with_author_and_date(self):
        replies = []

        def handler(request):
            cursor = request.variables.get("cursor")
            if request.operation == "discussionComments":
                self.assertEqual(request.variables["id"], "D_kwDOExample")
                first = not cursor
                return graph({"node": {"comments": {
                    "pageInfo": {"hasNextPage": first, "endCursor": "next" if first else None},
                    "nodes": [{"id": "parent", "body": "First comment", "createdAt": "2025-01-02T10:00:00Z",
                               "author": {"login": "octocat"},
                               "replies": {"totalCount": 2, "pageInfo": {"hasNextPage": True, "endCursor": "reply-next"},
                                           "nodes": [{"id": "reply1", "body": "First reply",
                                                      "createdAt": "2025-01-03T10:00:00Z", "author": {"login": "alice"},
                                                      "replies": {"totalCount": 1}}]}}] if first else
                    [{"id": "second", "body": "Second comment", "createdAt": "2025-01-04T10:00:00Z", "author": None,
                      "replies": {"totalCount": 0, "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}]}}})
            self.assertEqual(request.operation, "discussionReplies")
            ident = request.variables["id"]
            replies.append([ident, cursor])
            if ident == "parent":
                node = {"id": "reply2", "body": "Second reply", "createdAt": "2025-01-03T11:00:00Z",
                        "author": {"login": "bob"}, "replies": {"totalCount": 0}}
            else:
                self.assertEqual(ident, "reply1")
                node = {"id": "nested", "body": "Nested reply", "createdAt": "2025-01-03T12:00:00Z",
                        "author": {"login": "carol"}, "replies": {"totalCount": 0}}
            return graph({"node": {"replies": {"totalCount": 1, "pageInfo": {"hasNextPage": False, "endCursor": None},
                                               "nodes": [node]}}})

        with Server(handler):
            comments = run(github.Client("octocat").discussion_comments("D_kwDOExample"))
        self.assertEqual(replies, [["parent", "reply-next"], ["reply1", None]])
        self.assertEqual(comments, [
            {"meta": "@octocat \u00b7 2025-01-02", "body": "First comment", "replies": [
                {"meta": "@alice \u00b7 2025-01-03", "body": "First reply", "replies": [
                    {"meta": "@carol \u00b7 2025-01-03", "body": "Nested reply", "replies": []}]},
                {"meta": "@bob \u00b7 2025-01-03", "body": "Second reply", "replies": []}]},
            {"meta": "@ghost \u00b7 2025-01-04", "body": "Second comment", "replies": []}])


READ_PROJECT_ERROR = {"errors": [{"type": "INSUFFICIENT_SCOPES", "message": (
    "Your token has not been granted the required scopes to execute this query. The 'projectsV2' field requires "
    "one of the following scopes: ['read:project'], but your token has only been granted the: ['repo'] scopes.")}]}


class Projects(unittest.TestCase):
    def test_project_views_paginate_and_apply_each_view_filter(self):
        filters = []

        def handler(request):
            cursor = request.variables.get("cursor")
            if request.operation == "projectViews":
                return graph({"node": {"views": {
                    "pageInfo": {"hasNextPage": not cursor, "endCursor": None if cursor else "next"},
                    "nodes": [{"name": "Second" if cursor else "Board", "layout": "BOARD_LAYOUT",
                               "filter": None if cursor else "is:open",
                               "groupByFields": {"nodes": [{"name": "Status",
                                                            "options": [{"name": "Todo"}, {"name": "Done"}]}]}}]}}})
            self.assertEqual(request.operation, "projectItems")
            filters.append(request.variables.get("filter"))
            return graph({"node": {"items": {"pageInfo": {"hasNextPage": False}, "nodes": [{
                "isArchived": False,
                "content": {"title": "Task", "bodyText": "Details", "url": "https://github.com/x/y/issues/1"},
                "fieldValues": {"pageInfo": {"hasNextPage": False},
                                "nodes": [{"name": "Done", "field": {"name": "Status"}}]}}]}}})

        with Server(handler):
            project = run(github.Client("octocat").project({"id": "PVT_123", "title": "Project"}))
        self.assertEqual(len(project["views"]), 2)
        self.assertEqual(filters, ["is:open", None])
        view = project["views"][0]
        self.assertEqual(view["meta"], "board \u00b7 View filter applied \u00b7 GitHub sorting not applied"
                                       " \u00b7 grouped by Status")
        self.assertEqual(view["columns"][1]["title"], "Done")
        self.assertEqual(view["columns"][1]["cards"][0]["title"], "Task")
        self.assertEqual(view["columns"][1]["cards"][0]["task"], {"owner": "x", "name": "y", "number": 1})
        self.assertEqual(view["columns"][0]["cards"], [])

    def test_public_project_cards_reference_their_issue_or_pull_request(self):
        cards = [github.with_task(card) for card in (
            {"title": "Issue", "url": "https://github.com/acme/widgets/issues/12"},
            {"title": "Pull request", "url": "https://github.com/acme/widgets/pull/34"},
            {"title": "Draft"},
            {"title": "Other", "url": "https://github.com/acme/widgets/discussions/5"})]
        self.assertEqual([card.get("task") for card in cards], [
            {"owner": "acme", "name": "widgets", "number": 12}, {"owner": "acme", "name": "widgets", "number": 34},
            None, None])

    def test_public_projects_and_packages_are_parsed_from_profile_pages(self):
        pages = {
            "/octocat?tab=projects": '<a href="/users/octocat/projects/7">Public &amp; private project</a>'
                                     '<a href="/users/other/projects/9">Other user</a>',
            "/octocat?tab=packages": '<a href="/users/octocat/packages/npm/package/octo-package">octo-package</a>'
                                     '<a href="/users/octocat/packages/npm/package/octo-package">duplicate</a>'}

        def handler(request):
            self.assertEqual(request.host, net.WEB)
            self.assertNotIn("Authorization", request.headers)
            return reply(pages[request.path])

        client = github.Client("octocat")
        with Server(handler) as server:
            self.assertEqual(run(client.projects()), [{"title": "Public & private project", "meta": "Public project",
                                                      "url": "https://github.com/users/octocat/projects/7"}])
            self.assertEqual(run(client.packages()), [{
                "title": "octo-package", "meta": "npm \u00b7 Public", "note": "Public package",
                "url": "https://github.com/users/octocat/packages/npm/package/octo-package"}])
        self.assertEqual(server.paths, list(pages))

    def test_repository_projects_fall_back_to_public_pages_without_read_project(self):
        def project(number, **extra):
            value = {"title": "Plan %d" % number, "url": "/users/octocat/projects/%d" % number, "public": True,
                     "shortDescription": "Roadmap"}
            value.update(extra)
            return value

        pages = {
            "/octocat/repo/projects?query=is%3Aopen": {
                "projects": [project(1), project(2, public=False)], "hasNextPage": True, "cursor": 22,
                "sortQueryCursor": "2026-12-16T21:26:24.000Z"},
            "/octocat/repo/projects?query=is%3Aopen&cursor=22&sort_query_cursor=2026-12-16T21%3A26%3A24.000Z": {
                "projects": [project(1), project(3, url="/evil/projects/3")], "hasNextPage": False},
            "/octocat/repo/projects?query=is%3Aclosed": {"projects": [project(4)], "hasNextPage": False}}

        def handler(request):
            if request.host == net.API:
                self.assertEqual(request.operation, "repoProjects")
                return reply(READ_PROJECT_ERROR)
            self.assertEqual(request.headers["Accept"], "application/json")
            return reply(pages[request.path])

        with Server(handler) as server:
            projects = run(github.Client("octocat").projects(REPO))
        self.assertEqual(projects, [
            {"title": "Plan 1", "meta": "Public project \u00b7 Open", "body": "Roadmap",
             "url": "https://github.com/users/octocat/projects/1"},
            {"title": "Plan 4", "meta": "Public project \u00b7 Closed", "body": "Roadmap",
             "url": "https://github.com/users/octocat/projects/4"}])
        self.assertEqual(server.paths, ["/graphql"] + list(pages))

    def test_public_repository_projects_reject_cursors_that_do_not_advance(self):
        stuck = {"projects": [], "hasNextPage": True, "cursor": 22, "sortQueryCursor": "2026-12-16T21:26:24.000Z"}
        with Server(lambda request: reply(stuck)) as server:
            fails(self, "GitHub returned an invalid repository project cursor.",
                  github.public_repo_projects("octocat", "repo"))
        self.assertEqual(len(server.requests), 2)

    def test_repository_projects_do_not_hide_other_graphql_failures(self):
        failure = {"errors": [{"message": "Could not resolve to a Repository with the name 'octocat/repo'."}]}
        with Server(lambda request: reply(failure)) as server:
            fails(self, "gh: Could not resolve to a Repository", github.Client("octocat").projects(REPO))
            fails(self, "Invalid repository name.", github.Client("octocat").projects({"owner": "octocat", "name": ".."}))
        self.assertEqual(len(server.requests), 1)

    def test_repository_projects_keep_the_read_project_guidance_when_public_pages_fail(self):
        with Server(lambda request: reply(READ_PROJECT_ERROR) if request.host == net.API else reply("", 404)):
            with self.assertRaises(github.GitHubError) as caught:
                run(github.Client("octocat").projects({"owner": "octocat", "name": "private"}))
        self.assertEqual(str(caught.exception), github.READ_PROJECT)

    def test_public_project_views_load_every_embedded_item_page(self):
        html = memex_page(123, "Public plan", BOARD, STATUS, {
            "nodes": [memex_item("First item", "First item", "https://github.com/octocat/repo/issues/1")],
            "pageInfo": {"hasNextPage": True, "endCursor": "next-page"}})
        pages = {"/users/octocat/projects/7/views/1": html,
                 "/memexes/123/paginated_items?after=next-page": {
                     "nodes": [memex_item("Second item", "Second item")],
                     "pageInfo": {"hasNextPage": False, "endCursor": None}}}
        with Server(lambda request: reply(pages[request.path])) as server:
            result = run(github.Client("octocat").project({
                "title": "Public plan", "url": "https://github.com/users/octocat/projects/7"}))
        self.assertEqual((result["title"], result["body"]), ("Public plan", "A roadmap"))
        column = result["views"][0]["columns"][0]
        self.assertEqual(column["title"], "Todo")
        self.assertEqual([card["title"] for card in column["cards"]], ["First item", "Second item"])
        self.assertEqual(column["cards"][0], {"title": "First item", "meta": "open",
                                              "url": "https://github.com/octocat/repo/issues/1",
                                              "task": {"owner": "octocat", "name": "repo", "number": 1}})
        self.assertEqual(server.paths, list(pages))

    def test_public_grouped_project_views_merge_every_lane_and_deduplicate_pages(self):
        view = {"number": 1, "name": "Status board", "layout": "board_layout", "groupBy": [2]}
        html = memex_page(456, "Grouped plan", view, STATUS, {
            "groups": {"nodes": [{"groupValue": "Todo", "groupMetadata": {"id": "todo"}}]},
            "groupedItems": [{"groupId": "todo", "nodes": [memex_item(1, "First")],
                              "pageInfo": {"hasNextPage": True, "endCursor": "group-cursor"}}],
            "totalCount": {"value": 2, "isApproximate": False}})
        pages = {"/users/octocat/projects/8/views/1": html,
                 "/memexes/456/paginated_items?after=group-cursor": {
                     "nodes": [memex_item(1, "First"), memex_item(2, "Second")],
                     "pageInfo": {"hasNextPage": False, "endCursor": None}}}
        with Server(lambda request: reply(pages[request.path])):
            result = run(github.public_project("https://github.com/users/octocat/projects/8"))
        self.assertEqual([card["title"] for card in result["views"][0]["columns"][0]["cards"]], ["First", "Second"])

    def test_public_project_urls_must_stay_on_github(self):
        with Server(lambda request: reply("")) as server:
            fails(self, "Unsupported public project URL.", github.public_project("https://evil.example/projects/7"))
        self.assertEqual(server.requests, [])

    def test_project_task_details_load_the_description_and_every_comment_page(self):
        def handler(request):
            cursor = request.variables.get("cursor")
            return graph({"repository": {"issueOrPullRequest": {"bodyText": "Task description", "comments": {
                "pageInfo": {"hasNextPage": not cursor, "endCursor": None if cursor else "next"},
                "nodes": [{"id": "2", "bodyText": "Second", "createdAt": "2025-01-03T09:00:00Z", "author": None}]
                if cursor else
                [{"id": "1", "bodyText": "First", "createdAt": "2025-01-02T10:00:00Z", "author": {"login": "alice"}}]}}}})

        with Server(handler) as server:
            details = run(github.Client("octocat").task_details({"owner": "acme", "name": "widgets", "number": 7}))
        self.assertEqual([request.variables for request in server.requests], [
            {"login": "acme", "repo": "widgets", "number": 7},
            {"login": "acme", "repo": "widgets", "number": 7, "cursor": "next"}])
        self.assertEqual(details, {"body": "Task description", "comments": [
            {"meta": "@alice \u00b7 2025-01-02", "body": "First", "replies": []},
            {"meta": "@ghost \u00b7 2025-01-03", "body": "Second", "replies": []}]})
        with Server(lambda request: graph({"repository": {"issueOrPullRequest": None}})):
            fails(self, "did not return this resource",
                  github.Client("octocat").task_details({"owner": "acme", "name": "widgets", "number": 8}))


class Repository(unittest.TestCase):
    def test_own_repositories_include_private_ones_and_follow_pages(self):
        def handler(request):
            if request.path == "/user":
                return reply({"login": "octocat"})
            page = request.params["page"]
            return reply([{"name": "repo-%s-%d" % (page, index), "owner": {"login": "octocat"}, "stargazers_count": 0,
                           "default_branch": "main"} for index in range(100 if page == "1" else 1)])

        with Server(handler) as server:
            repositories = run(github.Client("octocat").repositories())
        self.assertEqual(len(repositories), 101)
        self.assertEqual(repositories[0]["defaultBranch"], "main")
        self.assertEqual(server.paths, ["/user",
                                        "/user/repos?sort=updated&affiliation=owner&visibility=all&per_page=100&page=1",
                                        "/user/repos?sort=updated&affiliation=owner&visibility=all&per_page=100&page=2"])

    def test_repositories_without_a_token_use_the_public_list(self):
        saved = secrets.GITHUB_TOKEN
        secrets.GITHUB_TOKEN = ""
        try:
            with Server(lambda request: reply([])) as server:
                run(github.Client("octocat").repositories())
        finally:
            secrets.GITHUB_TOKEN = saved
        self.assertEqual(server.paths, ["/users/octocat/repos?sort=updated&per_page=100&page=1"])
        self.assertNotIn("Authorization", server.requests[0].headers)

    def test_without_a_token_graphql_asks_for_one_and_rest_rate_limits_say_how_to_lift_them(self):
        limited = {"message": "API rate limit exceeded for 203.0.113.7. (But here's the good news: Authenticated "
                              "requests get a higher rate limit. Check out the documentation for more details.)"}
        saved = secrets.GITHUB_TOKEN
        secrets.GITHUB_TOKEN = ""
        try:
            with Server(lambda request: reply(limited, 403)) as server:
                with self.assertRaises(github.GitHubError) as caught:
                    run(github.Client("octocat").calendar(2025))
                self.assertEqual(str(caught.exception), github.NO_TOKEN)
                self.assertEqual(server.paths, [])
                with self.assertRaises(github.GitHubError) as caught:
                    run(github.Client("octocat").profile())
                self.assertEqual(str(caught.exception), github.ANONYMOUS_LIMIT)
        finally:
            secrets.GITHUB_TOKEN = saved
        with Server(lambda request: reply(limited, 403)):
            fails(self, "gh: API rate limit exceeded for 203.0.113.7.", github.Client("octocat").profile())

    def test_pull_requests_include_every_page_and_keep_their_status(self):
        def item(number, state, draft, merged):
            return {"number": number, "title": "Change %d" % number,
                    "author": None if number == 2 else {"login": "octocat"}, "createdAt": "2025-03-01T10:30:00Z",
                    "state": state, "isDraft": draft, "mergedAt": merged, "body": "Description",
                    "url": "https://github.com/octocat/repo/pull/%d" % number, "headRefName": "feature",
                    "baseRefName": "main"}

        def handler(request):
            cursor = request.variables.get("cursor")
            return graph({"repository": {"pullRequests": {
                "pageInfo": {"hasNextPage": not cursor, "endCursor": None if cursor else "next"},
                "nodes": [item(index + 1, "OPEN", index == 1, None) for index in range(100)] if not cursor else
                [item(101, "CLOSED", False, None), item(102, "MERGED", False, "2025-03-02T00:00:00Z")]}}})

        with Server(handler) as server:
            entries = run(github.Client("octocat").pull_requests(REPO))
        self.assertEqual(len(entries), 102)
        self.assertEqual([entries[i]["badge"] for i in (0, 1, 100, 101)], ["Open", "Draft", "Closed", "Merged"])
        self.assertEqual(entries[1]["meta"], "#2 \u00b7 @ghost \u00b7 2025-03-01")
        self.assertEqual(entries[0]["body"], "Description")
        self.assertEqual(entries[0]["note"], "feature \u2192 main")
        self.assertEqual(entries[0]["url"], "https://github.com/octocat/repo/pull/1")
        self.assertEqual([(r.operation, r.variables) for r in server.requests], [
            ("repoPullRequests", {"login": "octocat", "repo": "repo"}),
            ("repoPullRequests", {"login": "octocat", "repo": "repo", "cursor": "next"})])

    def test_pull_request_failures_surface_and_can_be_retried(self):
        attempts = []

        def handler(request):
            attempts.append(request)
            if len(attempts) == 1:
                return reply({"message": "Access denied"}, 502)
            return graph({"repository": {"pullRequests": {"nodes": [], "pageInfo": {"hasNextPage": False}}}})

        client = github.Client("octocat")
        with Server(handler):
            fails(self, "Access denied", client.pull_requests(REPO))
            self.assertEqual(run(client.pull_requests(REPO)), [])
        self.assertEqual(len(attempts), 2)

    def test_branches_and_tags_paginate_and_keep_their_kinds(self):
        def handler(request):
            branch = request.pathname.endswith("/branches")
            count = 100 if branch and request.params["page"] == "1" else 1
            return reply([{"name": "release/v1" if index == 0 else "branch-%d" % index} for index in range(count)])

        client = github.Client("octocat")
        with Server(handler) as server:
            branches = run(client.branches(REPO))
            tags = run(client.tags(REPO))
        self.assertEqual(len(branches), 101)
        self.assertEqual((branches[0]["kind"], tags[0]["kind"]), ("branch", "tag"))
        self.assertEqual(branches[0]["name"], tags[0]["name"])
        self.assertEqual(server.paths[1], "/repos/octocat/repo/branches?per_page=100&page=2")

    def test_commit_history_pages_are_limited_to_the_selected_ref(self):
        def commit(index):
            return {"sha": "%040x" % index,
                    "commit": {"message": "Change %d\n\nDetails" % index,
                               "author": {"name": "Octocat", "date": "2025-03-01T10:30:00Z"}},
                    "author": {"login": "octocat"}}

        def handler(request):
            if request.params["page"] == "1":
                return reply([commit(index) for index in range(100)])
            return reply([commit(100)])

        client = github.Client("octocat")
        ref = {"kind": "branch", "name": "release/v1+fix"}
        with Server(handler) as server:
            first_page = run(client.commits(REPO, ref))
            second_page = run(client.commits(REPO, ref, 2))
        self.assertEqual(len(first_page["commits"]), 100)
        self.assertEqual(first_page["commits"][0]["title"], "Change 0")
        self.assertEqual(first_page["commits"][0]["meta"], "@octocat \u00b7 2025-03-01 \u00b7 0000000")
        self.assertTrue(first_page["hasMore"])
        self.assertEqual(second_page["commits"][0]["title"], "Change 100")
        self.assertFalse(second_page["hasMore"])
        self.assertEqual(server.paths, [
            "/repos/octocat/repo/commits?sha=release%2Fv1%2Bfix&per_page=100&page=1",
            "/repos/octocat/repo/commits?sha=release%2Fv1%2Bfix&per_page=100&page=2",
        ])
        fails(self, "Invalid branch name.", client.commits(REPO, {"name": "bad\nref"}))
        for page in (0, None):
            fails(self, "Invalid commit history page.", client.commits(REPO, {"name": "main"}, page))

    def test_commit_details_and_file_diffs_keep_patch_data_only_for_the_selected_file(self):
        sha = "a" * 40

        def handler(_request):
            return reply({"sha": sha,
                          "commit": {"message": "Improve navigation\n\nExplain the behavior.",
                                     "author": {"name": "Octocat", "date": "2025-03-01T10:30:00Z"}},
                          "author": {"login": "octocat"},
                          "files": [
                              {"filename": "src/app.py", "status": "modified", "additions": 1, "deletions": 1,
                               "patch": "@@ -1 +1 @@\n-old\n+new"},
                              {"filename": "assets/logo.png", "status": "modified", "additions": 0, "deletions": 0},
                          ]})

        client = github.Client("octocat")
        with Server(handler) as server:
            commit = run(client.commit(REPO, sha))
            patch = run(client.commit_diff(REPO, sha, "src/app.py"))
            missing = run(client.commit_diff(REPO, sha, "assets/logo.png"))
        self.assertEqual(commit["message"], "Improve navigation\n\nExplain the behavior.")
        self.assertEqual(commit["author"], "octocat")
        self.assertEqual(commit["files"][0], {
            "filename": "src/app.py", "status": "modified", "additions": 1, "deletions": 1,
        })
        self.assertEqual(patch, ["@@ -1 +1 @@", "-old", "+new"])
        self.assertIsNone(missing)
        self.assertEqual(len(server.requests), 3)
        fails(self, "Invalid commit SHA.", client.commit(REPO, "not-a-sha"))

    def test_folder_and_file_requests_keep_qualified_refs_and_cache_them_separately(self):
        def handler(request):
            ref = request.params["ref"]
            if request.pathname.endswith("/nested/read%20me.js"):
                return reply({"encoding": "base64", "content": base64.b64encode(ref.encode()).decode(),
                              "html_url": "https://github.com/octocat/repo/blob/%s/nested/read%%20me.js" % ref})
            self.assertTrue(request.pathname.endswith("/contents/nested"))
            return reply([{"type": "file", "name": "read me.js", "path": "nested/read me.js", "size": 20}])

        client = github.Client("octocat")
        branch = {"kind": "branch", "name": "release/v1"}
        tag = {"kind": "tag", "name": "release/v1"}
        with Server(handler) as server:
            [branch_file] = run(client.folder(REPO, "nested", branch))
            self.assertEqual(run(client.file(REPO, branch_file, branch))["lines"][0], "refs/heads/release/v1")
            [tag_file] = run(client.folder(REPO, "nested", tag))
            preview = run(client.file(REPO, tag_file, tag))
            run(client.folder(REPO, "nested", branch))
        self.assertEqual(preview["lines"][0], "refs/tags/release/v1")
        self.assertIn("refs/tags/release/v1", preview["url"])
        self.assertEqual(preview["path"], "repo/nested/read me.js")
        self.assertEqual(preview["language"], "JavaScript")
        self.assertEqual(len(server.requests), 4)
        self.assertEqual([request.params["ref"] for request in server.requests[::2]],
                         ["refs/heads/release/v1", "refs/tags/release/v1"])

    def test_failed_ref_requests_are_not_cached(self):
        attempts = []

        def handler(request):
            self.assertEqual(request.params["ref"], "refs/heads/feature/fix")
            attempts.append(request)
            return reply({"message": "Ref unavailable"}, 404) if len(attempts) == 1 else reply([])

        client = github.Client("octocat")
        ref = {"kind": "branch", "name": "feature/fix"}
        with Server(handler):
            fails(self, "Ref unavailable", client.folder(REPO, "", ref))
            self.assertEqual(run(client.folder(REPO, "", ref)), [])
        self.assertEqual(len(attempts), 2)

    def test_folders_list_directories_first_in_collation_order(self):
        listing = [{"type": "file", "name": name} for name in ("b.py", "README.md", "a.py", "_x")] + \
                  [{"type": "dir", "name": "src"}, {"type": "dir", "name": "Docs"}, {"type": "symlink", "name": "link"}]
        with Server(lambda request: reply(listing)):
            items = run(github.Client("octocat").folder(REPO))
        self.assertEqual([item["name"] for item in items], ["Docs", "src", "_x", "a.py", "b.py", "README.md"])

    def test_file_previews_reject_large_binary_and_non_text_content(self):
        client = github.Client("octocat")
        item = {"name": "f.bin", "path": "f.bin", "size": 20}
        fails(self, "too large for the preview", client.file(REPO, {"name": "big", "path": "big", "size": 200001}))
        for body, message in (({"encoding": "base64", "content": base64.b64encode(b"a\x00b").decode()}, "Binary files"),
                              ({"encoding": "none"}, "did not return text content"),
                              ({"encoding": "base64", "content": base64.b64encode(b"\xff").decode()},
                               "The encoded data was not valid for encoding utf-8")):
            with Server(lambda request, body=body: reply(body)):
                fails(self, message, github.Client("octocat").file(REPO, item))
        crlf = base64.b64encode(b"\xef\xbb\xbfone\r\ntwo\n").decode()
        with Server(lambda request: reply({"encoding": "base64", "content": crlf[:8] + "\n" + crlf[8:]})):
            self.assertEqual(run(client.file(REPO, {"name": "x.py", "path": "x.py"}))["lines"], ["one", "two", ""])

    def test_issue_details_load_comments_metadata_relationships_and_development(self):
        requested = []

        def handler(request):
            if request.host == net.API and request.path == "/graphql":
                self.assertEqual(request.operation, "repoIssueProjects")
                return graph({"repository": {"issue": {"projectItems": {
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                    "nodes": [{"project": {"title": "Roadmap", "url": "https://github.com/users/acme/projects/1"}}]}}}})
            path = request.path
            requested.append(path)
            if path.startswith("/repos/acme/widgets/issues?state=all"):
                return reply([{"number": 7, "title": "Issue", "user": {"login": "octocat"}, "created_at": "2025-01-01",
                               "state": "open", "html_url": "https://github.com/acme/widgets/issues/7", "comments": 101}])
            if path.startswith("/repos/acme/widgets/issues/7/comments"):
                if request.params["page"] == "1":
                    return reply([{"user": {"login": "alice" if index == 0 else "member"}, "body": "Comment %d" % index,
                                   "created_at": "2025-02-01T10:00:00Z"} for index in range(100)])
                return reply([{"user": {"login": "bob"}, "body": "Last comment", "created_at": "2025-02-02T10:00:00Z"}])
            if path.startswith("/repos/acme/widgets/issues/7/timeline"):
                return reply([
                    {"event": "cross-referenced", "source": {"issue": {
                        "number": 8, "title": "Related issue", "state": "open",
                        "html_url": "https://github.com/acme/widgets/issues/8"}}},
                    {"event": "cross-referenced", "source": {"pull_request": {
                        "number": 9, "title": "Fixes issue", "state": "closed",
                        "html_url": "https://github.com/acme/widgets/pull/9"}}},
                    {"event": "referenced", "commit_id": "abcdef1234567890",
                     "commit_url": "https://api.github.com/repos/acme/widgets/commits/abcdef"}])
            self.assertEqual(path, "/repos/acme/widgets/issues/7")
            return reply({"number": 7, "body": "Issue description", "state": "open", "user": {"login": "octocat"},
                          "assignees": [{"login": "alice"}], "labels": [{"name": "bug"}, {"name": "priority: high"}],
                          "type": {"name": "Bug"}, "milestone": {"title": "1.0"}})

        client = github.Client("octocat")
        with Server(handler):
            [summary] = run(client.issues({"owner": "acme", "name": "widgets"}))
            details = run(client.issue_details(summary["issueRef"]))
        self.assertEqual(summary["issueRef"], {"owner": "acme", "name": "widgets", "number": 7})
        self.assertEqual({key: details[key] for key in ("body", "badge", "assignees", "labels", "type", "projects",
                                                        "projectError", "milestone", "participants")}, {
            "body": "Issue description", "badge": "Open", "assignees": ["alice"], "labels": ["bug", "priority: high"],
            "type": "Bug", "projects": ["Roadmap"], "projectError": None, "milestone": "1.0",
            "participants": ["octocat", "alice", "member", "bob"]})
        self.assertEqual([item["title"] for item in details["relationships"]], ["#8 Related issue"])
        self.assertEqual([item["title"] for item in details["development"]], ["#9 Fixes issue", "Commit abcdef1"])
        self.assertEqual(len(details["comments"]), 101)
        for path in ("/repos/acme/widgets/issues/7", "/repos/acme/widgets/issues/7/comments?per_page=100&page=2",
                     "/repos/acme/widgets/issues/7/timeline?per_page=100&page=1"):
            self.assertIn(path, requested)

    def test_issue_projects_scan_public_boards_without_read_project(self):
        boards = {1: "https://github.com/acme/widgets/issues/7", 2: "https://github.com/acme/widgets/issues/8"}

        def handler(request):
            if request.host == net.API and request.path == "/graphql":
                return reply(READ_PROJECT_ERROR)
            if request.host == net.WEB and request.path.startswith("/acme/widgets/projects?query=is%3Aopen"):
                return reply({"projects": [{"title": "Roadmap", "url": "/users/acme/projects/1", "public": True},
                                           {"title": "Other", "url": "/users/acme/projects/2", "public": True}],
                              "hasNextPage": False})
            if request.host == net.WEB and request.path.startswith("/acme/widgets/projects"):
                return reply({"projects": [], "hasNextPage": False})
            if request.host == net.WEB:
                number = int(request.path.split("/")[4])
                return reply(memex_page(number, "Board %d" % number, BOARD, STATUS, {
                    "nodes": [memex_item(number, "Card", boards[number])], "pageInfo": {"hasNextPage": False}}))
            if "/comments" in request.path or "/timeline" in request.path:
                return reply([])
            return reply({"number": 7, "body": "Description", "state": "open", "user": {"login": "octocat"}})

        with Server(handler) as server:
            details = run(github.Client("octocat").issue_details({"owner": "acme", "name": "widgets", "number": 7}))
        self.assertEqual(details["projects"], ["Roadmap"])
        self.assertIsNone(details["projectError"])
        self.assertEqual([r.path for r in server.requests if r.host == net.WEB], [
            "/acme/widgets/projects?query=is%3Aopen", "/acme/widgets/projects?query=is%3Aclosed",
            "/users/acme/projects/1/views/1", "/users/acme/projects/2/views/1"])


class Security(unittest.TestCase):
    def test_dependabot_follows_link_cursors_and_combines_pages(self):
        def handler(request):
            if "after=" not in request.path:
                link = '<https://api.github.com/repositories/1/dependabot/alerts?per_page=100&after=abc>; rel="next"'
                return reply([{"number": 2, "state": "open", "security_advisory": {"summary": "First alert"}}],
                             headers={"link": link})
            return reply([{"number": 1, "state": "fixed", "security_advisory": {"summary": "Second alert"}}])

        with Server(handler) as server:
            alerts = run(github.Client("octocat").security(REPO, "dependabot"))
        self.assertEqual([alert["title"] for alert in alerts], ["First alert", "Second alert"])
        self.assertEqual(server.paths, ["/repos/octocat/repo/dependabot/alerts?per_page=100",
                                        "/repositories/1/dependabot/alerts?per_page=100&after=abc"])

    def test_dependabot_makes_one_request_for_a_full_page_without_a_next_link(self):
        page = [{"number": index + 1, "title": "Alert", "state": "open", "created_at": "2025-01-01"}
                for index in range(100)]
        with Server(lambda request: reply(page)) as server:
            alerts = run(github.Client("octocat").security({"owner": "acme", "name": "widgets"}, "dependabot"))
        self.assertEqual(len(alerts), 100)
        self.assertEqual(alerts[99]["title"], "dependabot alert #100")
        self.assertEqual(len(server.requests), 1)

    def test_dependabot_errors_and_malformed_pages_surface(self):
        client = github.Client("octocat")
        with Server(lambda request: reply({"message": "Dependabot alerts are not accessible."}, 403)):
            fails(self, "Dependabot alerts are not accessible.", client.security(REPO, "dependabot"))
        with Server(lambda request: reply({"message": "unexpected"})):
            fails(self, "Unexpected GitHub paginated response.", client.security(REPO, "dependabot"))

    def test_code_and_secret_alerts_use_numbered_pages(self):
        def handler(request):
            full = request.params["page"] == "1" and "code-scanning" in request.pathname
            return reply([{"number": 1, "state": "open"}] * (100 if full else 3))

        with Server(handler) as server:
            client = github.Client("octocat")
            self.assertEqual(len(run(client.security(REPO, "code"))), 103)
            run(client.security(REPO, "secrets"))
        self.assertEqual(server.paths, ["/repos/octocat/repo/code-scanning/alerts?per_page=100&page=1",
                                        "/repos/octocat/repo/code-scanning/alerts?per_page=100&page=2",
                                        "/repos/octocat/repo/secret-scanning/alerts?per_page=100&page=1"])


if __name__ == "__main__":
    unittest.main()
