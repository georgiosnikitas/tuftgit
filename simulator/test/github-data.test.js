const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

function clientWith(handler, origin = "http://127.0.0.1:4317") {
  const context = {
    location: { origin }, URL, URLSearchParams, TextDecoder, Uint8Array, atob,
    fetch: async (url) => {
      const request = new URL(url, origin === "null" ? "https://example.test" : origin);
      const value = await handler(request);
      return { ok: value.ok !== false, status: value.status || 200, json: async () => value.data };
    }
  };
  vm.createContext(context);
  vm.runInContext(fs.readFileSync("github-data.js", "utf8"), context);
  return vm.runInContext('githubClient("octocat")', context);
}

test("calendar loads real daily counts and status", async () => {
  const client = clientWith((url) => {
    assert.equal(url.searchParams.get("operation"), "calendar");
    assert.equal(url.searchParams.get("year"), "2025");
    return { data: { data: { user: { status: { message: "Working", emoji: "🌱" },
      contributionsCollection: { totalCommitContributions: 2, totalIssueContributions: 1,
        totalPullRequestContributions: 0, totalPullRequestReviewContributions: 0, contributionCalendar: { weeks: [
        { contributionDays: [{ date: "2025-01-01", contributionCount: 3 }] }
      ] } } } } } };
  });
  const result = await client.calendar(2025);
  assert.equal(result.days["2025-01-01"], 3);
  assert.equal(result.status.message, "Working");
  assert.equal(result.summary.commits, 2);
});

test("discussions follow GraphQL pagination", async () => {
  const cursors = [];
  const client = clientWith((url) => {
    const cursor = url.searchParams.get("cursor");
    cursors.push(cursor);
    return { data: { data: { user: { repositoryDiscussions: {
      pageInfo: { hasNextPage: !cursor, endCursor: cursor ? null : "next" },
      nodes: [{ id: "D_kwDOExample", title: cursor || "first", bodyText: "body", url: "https://github.com/x/y/discussions/1",
        number: 1, createdAt: "2025-01-01", author: { login: "octocat" },
        category: { name: "General" }, comments: { totalCount: 2 }, repository: { nameWithOwner: "x/y" } }]
    } } } } };
  });
  const entries = await client.discussions();
  assert.equal(entries.length, 2);
  assert.deepEqual(cursors, [null, "next"]);
  assert.equal(entries[1].title, "next");
  assert.equal(entries[0].discussionId, "D_kwDOExample");
});

test("discussion comments follow GraphQL pagination and include author and date", async () => {
  const cursors = [];
  const replyRequests = [];
  const client = clientWith((url) => {
    const operation = url.searchParams.get("operation");
    const cursor = url.searchParams.get("cursor");
    if (operation === "discussionComments") {
      assert.equal(url.searchParams.get("id"), "D_kwDOExample");
      cursors.push(cursor);
      const first = !cursor;
      return { data: { data: { node: { comments: {
        pageInfo: { hasNextPage: first, endCursor: first ? "next" : null },
        nodes: first ? [{
          id: "parent", body: "First comment", createdAt: "2025-01-02T10:00:00Z",
          author: { login: "octocat" },
          replies: {
            totalCount: 2, pageInfo: { hasNextPage: true, endCursor: "reply-next" },
            nodes: [{
              id: "reply1", body: "First reply", createdAt: "2025-01-03T10:00:00Z",
              author: { login: "alice" }, replies: { totalCount: 1 }
            }]
          }
        }] : [{
          id: "second", body: "Second comment", createdAt: "2025-01-04T10:00:00Z",
          author: null, replies: { totalCount: 0, pageInfo: { hasNextPage: false, endCursor: null }, nodes: [] }
        }]
      } } } } };
    }
    assert.equal(operation, "discussionReplies");
    const id = url.searchParams.get("id");
    replyRequests.push([id, cursor]);
    if (id === "parent") {
      return { data: { data: { node: { replies: {
        totalCount: 2, pageInfo: { hasNextPage: false, endCursor: null },
        nodes: [{
          id: "reply2", body: "Second reply", createdAt: "2025-01-03T11:00:00Z",
          author: { login: "bob" }, replies: { totalCount: 0 }
        }]
      } } } } };
    }
    assert.equal(id, "reply1");
    return { data: { data: { node: { replies: {
      totalCount: 1, pageInfo: { hasNextPage: false, endCursor: null },
      nodes: [{
        id: "nested", body: "Nested reply", createdAt: "2025-01-03T12:00:00Z",
        author: { login: "carol" }, replies: { totalCount: 0 }
      }]
    } } } } };
  });
  const comments = await client.discussionComments("D_kwDOExample");
  assert.deepEqual(cursors, [null, "next"]);
  assert.deepEqual(replyRequests, [["parent", "reply-next"], ["reply1", null]]);
  assert.equal(comments.length, 2);
  assert.deepEqual(JSON.parse(JSON.stringify(Array.from(comments, ({ meta, body, replies }) => [meta, body, replies]))), [
    ["@octocat · 2025-01-02", "First comment", [
      { meta: "@alice · 2025-01-03", body: "First reply", replies: [
        { meta: "@carol · 2025-01-03", body: "Nested reply", replies: [] }
      ] },
      { meta: "@bob · 2025-01-03", body: "Second reply", replies: [] }
    ]],
    ["@ghost · 2025-01-04", "Second comment", []]
  ]);
});

test("push activity shows event details and loads the latest commit message", async () => {
  const head = "a".repeat(40);
  const before = "b".repeat(40);
  const client = clientWith((url) => {
    const path = url.searchParams.get("path");
    if (path === "/users/octocat/events/public?per_page=100") {
      return { data: [{
        type: "PushEvent", repo: { name: "octocat/repo" }, actor: { login: "octocat" },
        created_at: "2025-03-01T10:30:00Z", payload: { ref: "refs/heads/main", head, before }
      }] };
    }
    assert.equal(path, `/repos/octocat/repo/commits/${head}`);
    return { data: { commit: { message: "Fix login\n\nExplain the change." } } };
  });
  const [entry] = await client.activity(2025);
  assert.match(entry.body, /Branch: main/);
  assert.match(entry.body, /Actor: @octocat/);
  assert.match(entry.body, /When: 2025-03-01T10:30:00Z/);
  assert.match(entry.body, /Head commit: a{12}/);
  assert.equal(entry.url, `https://github.com/octocat/repo/compare/${before}...${head}`);
  assert.equal(await client.activityCommit(entry.activityCommit), "Fix login\n\nExplain the change.");
});

test("activity retains issue descriptions and reports missing commit messages", async () => {
  const client = clientWith((url) => {
    if (url.searchParams.get("path").includes("/events/public")) {
      return { data: [{
        type: "IssuesEvent", repo: { name: "octocat/repo" }, actor: { login: "octocat" },
        created_at: "2025-03-01T10:30:00Z",
        payload: { action: "opened", issue: { title: "Bug", body: "Steps to reproduce", html_url: "https://github.com/octocat/repo/issues/1" } }
      }, {
        type: "PublicEvent", repo: { name: "octocat/repo" }, actor: { login: "octocat" },
        created_at: "2025-03-02T10:30:00Z", payload: {}
      }] };
    }
    return { data: { commit: {} } };
  });
  const [issue, publicEvent] = await client.activity(2025);
  assert.match(issue.body, /Steps to reproduce/);
  assert.equal(issue.url, "https://github.com/octocat/repo/issues/1");
  assert.equal(publicEvent.title, "Made a repository public");
  assert.match(publicEvent.body, /Actor: @octocat/);
  await assert.rejects(client.activityCommit({ owner: "octocat", name: "repo", sha: "a".repeat(40) }), /did not return a commit message/);
});

test("project views paginate and apply each view filter to grouped items", async () => {
  const filters = [];
  const client = clientWith((url) => {
    if (url.searchParams.get("operation") === "projectViews") {
      const cursor = url.searchParams.get("cursor");
      return { data: { data: { node: { views: {
        pageInfo: { hasNextPage: !cursor, endCursor: cursor ? null : "next" },
        nodes: [{
          name: cursor ? "Second" : "Board", layout: "BOARD_LAYOUT", filter: cursor ? null : "is:open",
          groupByFields: { nodes: [{ name: "Status", options: [{ name: "Todo" }, { name: "Done" }] }] }
        }]
      } } } } };
    }
    assert.equal(url.searchParams.get("operation"), "projectItems");
    filters.push(url.searchParams.get("filter"));
    return { data: { data: { node: { items: { pageInfo: { hasNextPage: false }, nodes: [{
      isArchived: false, content: { title: "Task", bodyText: "Details", url: "https://github.com/x/y/issues/1" },
      fieldValues: { pageInfo: { hasNextPage: false }, nodes: [{ name: "Done", field: { name: "Status" } }] }
    }] } } } } };
  });
  const project = await client.project({ id: "PVT_123", title: "Project" });
  assert.equal(project.views.length, 2);
  assert.deepEqual(filters, ["is:open", null]);
  assert.match(project.views[0].meta, /View filter applied/);
  assert.equal(project.views[0].columns[1].title, "Done");
  assert.equal(project.views[0].columns[1].cards[0].title, "Task");
  assert.deepEqual(JSON.parse(JSON.stringify(project.views[0].columns[1].cards[0].task)), { owner: "x", name: "y", number: 1 });
  assert.equal(project.views[0].columns[0].cards.length, 0);
});

test("public project cards reference their issue or pull request; drafts and other links do not", async () => {
  const cards = [
    { title: "Issue", url: "https://github.com/acme/widgets/issues/12" },
    { title: "Pull request", url: "https://github.com/acme/widgets/pull/34" },
    { title: "Draft" },
    { title: "Other", url: "https://github.com/acme/widgets/discussions/5" }
  ];
  const client = clientWith(() => ({ data: { title: "Plan", views: [{ title: "Board", columns: [{ title: "Todo", cards }] }] } }));
  const result = await client.project({ title: "Plan", url: "https://github.com/users/octocat/projects/7" });
  assert.deepEqual(JSON.parse(JSON.stringify(result.views[0].columns[0].cards.map((card) => card.task ?? null))), [
    { owner: "acme", name: "widgets", number: 12 }, { owner: "acme", name: "widgets", number: 34 }, null, null
  ]);
});

test("project task details load the description and every comment page", async () => {
  const requests = [];
  const client = clientWith((url) => {
    requests.push(Object.fromEntries(url.searchParams));
    const cursor = url.searchParams.get("cursor");
    return { data: { data: { repository: { issueOrPullRequest: {
      bodyText: "Task description",
      comments: {
        pageInfo: { hasNextPage: !cursor, endCursor: cursor ? null : "next" },
        nodes: cursor ?
          [{ id: "2", bodyText: "Second", createdAt: "2025-01-03T09:00:00Z", author: null }] :
          [{ id: "1", bodyText: "First", createdAt: "2025-01-02T10:00:00Z", author: { login: "alice" } }]
      }
    } } } } };
  });
  const details = await client.taskDetails({ owner: "acme", name: "widgets", number: 7 });
  assert.deepEqual(requests, [
    { operation: "repoTask", login: "acme", repo: "widgets", number: "7" },
    { operation: "repoTask", login: "acme", repo: "widgets", number: "7", cursor: "next" }
  ]);
  assert.deepEqual(JSON.parse(JSON.stringify(details)), {
    body: "Task description",
    comments: [
      { meta: "@alice · 2025-01-02", body: "First", replies: [] },
      { meta: "@ghost · 2025-01-03", body: "Second", replies: [] }
    ]
  });
  const missing = clientWith(() => ({ data: { data: { repository: { issueOrPullRequest: null } } } }));
  await assert.rejects(missing.taskDetails({ owner: "acme", name: "widgets", number: 8 }), /did not return this resource/);
});

test("repository issue details load comments and metadata, relationships, and development links", async () => {
  const requested = [];
  const client = clientWith((url) => {
    const path = url.searchParams.get("path");
    const operation = url.searchParams.get("operation");
    if (path) {
      requested.push(path);
      if (path.startsWith("/repos/acme/widgets/issues?state=all")) {
        return { data: [{
          number: 7, title: "Issue", user: { login: "octocat" }, created_at: "2025-01-01",
          state: "open", html_url: "https://github.com/acme/widgets/issues/7", comments: 101
        }] };
      }
      if (path.startsWith("/repos/acme/widgets/issues/7/comments")) {
        const page = Number(new URLSearchParams(path.split("?")[1]).get("page"));
        return { data: page === 1 ?
          Array.from({ length: 100 }, (_, index) => ({
            user: { login: index === 0 ? "alice" : "member" }, body: `Comment ${index}`,
            created_at: "2025-02-01T10:00:00Z"
          })) :
          [{ user: { login: "bob" }, body: "Last comment", created_at: "2025-02-02T10:00:00Z" }] };
      }
      if (path.startsWith("/repos/acme/widgets/issues/7/timeline")) {
        return { data: [
          { event: "cross-referenced", source: { issue: {
            number: 8, title: "Related issue", state: "open", html_url: "https://github.com/acme/widgets/issues/8"
          } } },
          { event: "cross-referenced", source: { pull_request: {
            number: 9, title: "Fixes issue", state: "closed", html_url: "https://github.com/acme/widgets/pull/9"
          } } },
          { event: "referenced", commit_id: "abcdef1234567890", commit_url: "https://api.github.com/repos/acme/widgets/commits/abcdef" }
        ] };
      }
      if (path === "/repos/acme/widgets/issues/7") {
        return { data: {
          number: 7, body: "Issue description", state: "open",
          user: { login: "octocat" }, assignees: [{ login: "alice" }],
          labels: [{ name: "bug" }, { name: "priority: high" }],
          type: { name: "Bug" }, milestone: { title: "1.0" }
        } };
      }
    }
    assert.equal(operation, "repoIssueProjects");
    return { data: { data: { repository: { issue: { projectItems: {
      pageInfo: { hasNextPage: false, endCursor: null },
      nodes: [{ project: { title: "Roadmap", url: "https://github.com/users/acme/projects/1" } }]
    } } } } } };
  });
  const [summary] = await client.issues({ owner: "acme", name: "widgets" });
  assert.deepEqual(JSON.parse(JSON.stringify(summary.issueRef)), { owner: "acme", name: "widgets", number: 7 });
  const details = await client.issueDetails({ owner: "acme", name: "widgets", number: 7 });
  assert.deepEqual(JSON.parse(JSON.stringify({
    body: details.body, badge: details.badge, assignees: details.assignees, labels: details.labels,
    type: details.type, projects: details.projects, milestone: details.milestone,
    relationships: details.relationships.map(({ title }) => title),
    development: details.development.map(({ title }) => title),
    participants: details.participants, comments: details.comments.length
  })), {
    body: "Issue description", badge: "Open", assignees: ["alice"], labels: ["bug", "priority: high"],
    type: "Bug", projects: ["Roadmap"], milestone: "1.0",
    relationships: ["#8 Related issue"],
    development: ["#9 Fixes issue", "Commit abcdef1"],
    participants: ["octocat", "alice", "member", "bob"], comments: 101
  });
  assert.ok(requested.includes("/repos/acme/widgets/issues/7"));
  assert.ok(requested.includes("/repos/acme/widgets/issues/7/comments?per_page=100&page=2"));
  assert.ok(requested.includes("/repos/acme/widgets/issues/7/timeline?per_page=100&page=1"));
});

test("issue projects fall back to scanning public repository boards when read:project is unavailable", async () => {
  const requested = [];
  const client = clientWith((url) => {
    if (url.pathname === "/api/graphql") {
      return { data: { errors: [{ message: "GitHub CLI needs read:project access." }] } };
    }
    if (url.pathname === "/api/public") {
      const kind = url.searchParams.get("kind");
      requested.push([kind, url.searchParams.get("url")]);
      if (kind === "repoProjects") return { data: [
        { title: "Roadmap", url: "https://github.com/users/acme/projects/1" },
        { title: "Other", url: "https://github.com/users/acme/projects/2" }
      ] };
      return { data: {
        views: [{ columns: [{ cards: [{
          url: url.searchParams.get("url").endsWith("/1") ?
            "https://github.com/acme/widgets/issues/7" : "https://github.com/acme/widgets/issues/8"
        }] }] }]
      } };
    }
    const path = url.searchParams.get("path");
    if (path.includes("/comments") || path.includes("/timeline")) return { data: [] };
    return { data: { number: 7, body: "Description", state: "open", user: { login: "octocat" } } };
  });
  const details = await client.issueDetails({ owner: "acme", name: "widgets", number: 7 });
  assert.deepEqual(JSON.parse(JSON.stringify(details.projects)), ["Roadmap"]);
  assert.equal(details.projectError, undefined);
  assert.deepEqual(requested, [
    ["repoProjects", null],
    ["project", "https://github.com/users/acme/projects/1"],
    ["project", "https://github.com/users/acme/projects/2"]
  ]);
});

test("Dependabot alerts make one request even when GitHub returns a full page", async () => {
  const requests = [];
  const client = clientWith((url) => {
    requests.push(Object.fromEntries(url.searchParams));
    return { data: Array.from({ length: 100 }, (_, index) => ({
      number: index + 1, title: `Alert ${index + 1}`, state: "open", created_at: "2025-01-01"
    })) };
  });
  const alerts = await client.security({ owner: "acme", name: "widgets" }, "dependabot");
  assert.equal(alerts.length, 100);
  assert.equal(alerts[99].title, "Alert 100");
  assert.deepEqual(requests, [{ login: "acme", repo: "widgets", kind: "dependabot" }]);
});

test("Dependabot access errors remain visible", async () => {
  const client = clientWith(() => ({
    ok: false, status: 403, data: { error: "Dependabot alerts are not accessible." }
  }));
  await assert.rejects(client.security({ owner: "acme", name: "widgets" }, "dependabot"),
    /Dependabot alerts are not accessible/);
});

test("public projects and packages use the anonymous GitHub page proxy", async () => {
  const requests = [];
  const client = clientWith((url) => {
    assert.equal(url.pathname, "/api/public");
    requests.push(Object.fromEntries(url.searchParams));
    if (url.searchParams.get("kind") === "projects") {
      return { data: [{ title: "Public plan", meta: "Public project", url: "https://github.com/users/octocat/projects/7" }] };
    }
    return { data: [{ title: "octo-package", meta: "npm · Public", note: "Public package" }] };
  });
  const projects = await client.projects();
  const packages = await client.packages();
  assert.equal(projects[0].title, "Public plan");
  assert.equal(packages[0].title, "octo-package");
  assert.deepEqual(requests, [
    { kind: "projects", login: "octocat" },
    { kind: "packages", login: "octocat" }
  ]);
});

test("repository projects fall back to public pages when the CLI lacks read:project", async () => {
  const operations = [];
  const client = clientWith((url) => {
    if (url.pathname === "/api/graphql") {
      operations.push(url.searchParams.get("operation"));
      return { ok: false, status: 502, data: { error: "GitHub CLI needs read:project access. Run: gh auth refresh -h github.com -s read:project" } };
    }
    assert.deepEqual(Object.fromEntries(url.searchParams), { kind: "repoProjects", login: "octocat", repo: "repo" });
    return { data: [{ title: "Public plan", url: "https://github.com/users/octocat/projects/7" }] };
  });
  const projects = await client.projects({ owner: "octocat", name: "repo" });
  assert.deepEqual(operations, ["repoProjects"]);
  assert.equal(projects[0].title, "Public plan");
});

test("repository projects do not hide other GraphQL failures", async () => {
  const client = clientWith(() => ({ ok: false, status: 502, data: { error: "Could not resolve to a Repository" } }));
  await assert.rejects(client.projects({ owner: "octocat", name: "repo" }), /Could not resolve/);
});

test("repository projects keep the read:project guidance when public pages cannot list them", async () => {
  const guidance = "GitHub CLI needs read:project access. Run: gh auth refresh -h github.com -s read:project";
  const client = clientWith((url) => url.pathname === "/api/graphql" ?
    { ok: false, status: 502, data: { error: guidance } } :
    { ok: false, status: 502, data: { error: "GitHub public page returned HTTP 404." } });
  await assert.rejects(client.projects({ owner: "octocat", name: "private" }), { message: guidance });
});

test("public project entries load their views anonymously", async () => {
  const client = clientWith((url) => {
    assert.equal(url.pathname, "/api/public");
    assert.equal(url.searchParams.get("kind"), "project");
    assert.equal(url.searchParams.get("url"), "https://github.com/users/octocat/projects/7");
    return { data: { title: "Public plan", views: [{ title: "Board", columns: [] }] } };
  });
  const result = await client.project({ title: "Public plan", url: "https://github.com/users/octocat/projects/7" });
  assert.equal(result.views[0].title, "Board");
});

test("public package details preserve the list entry and load its description", async () => {
  const client = clientWith((url) => {
    assert.equal(url.pathname, "/api/public");
    assert.equal(url.searchParams.get("kind"), "package");
    assert.equal(url.searchParams.get("login"), "octocat");
    assert.equal(url.searchParams.get("url"), "https://github.com/users/octocat/packages/npm/package/example");
    return { data: { body: "Package description" } };
  });
  const entry = { title: "example", meta: "npm · Public", url: "https://github.com/users/octocat/packages/npm/package/example" };
  const result = await client.package(entry);
  assert.equal(result.title, entry.title);
  assert.equal(result.body, "Package description");
});

test("own repositories include private repositories and follow REST pages", async () => {
  const requests = [];
  const client = clientWith((url) => {
    const path = url.searchParams.get("path");
    requests.push(path);
    if (path === "/user") return { data: { login: "octocat" } };
    const page = new URL(path, "https://api.github.com").searchParams.get("page");
    return { data: Array.from({ length: page === "1" ? 100 : 1 }, (_, index) => ({
      name: `repo-${page}-${index}`, owner: { login: "octocat" }, stargazers_count: 0, default_branch: "main"
    })) };
  });
  const repositories = await client.repositories();
  assert.equal(repositories.length, 101);
  assert.equal(repositories[0].defaultBranch, "main");
  assert.match(requests[1], /^\/user\/repos\?sort=updated&affiliation=owner&visibility=all/);
  assert.match(requests[2], /page=2/);
});

test("pull requests include every page and preserve their status and details", async () => {
  const requests = [];
  const client = clientWith((url) => {
    requests.push([url.searchParams.get("operation"), url.searchParams.get("login"),
      url.searchParams.get("repo"), url.searchParams.get("cursor")]);
    const cursor = url.searchParams.get("cursor");
    const item = (number, state, isDraft, mergedAt) => ({
      number, title: `Change ${number}`, author: number === 2 ? null : { login: "octocat" },
      createdAt: "2025-03-01T10:30:00Z", state, isDraft, mergedAt,
      body: "Description", url: `https://github.com/octocat/repo/pull/${number}`,
      headRefName: "feature", baseRefName: "main"
    });
    return { data: { data: { repository: { pullRequests: {
      pageInfo: { hasNextPage: !cursor, endCursor: cursor ? null : "next" },
      nodes: !cursor ?
        Array.from({ length: 100 }, (_, index) => item(index + 1, "OPEN", index === 1, null)) :
        [item(101, "CLOSED", false, null), item(102, "MERGED", false, "2025-03-02T00:00:00Z")]
    } } } } };
  });
  const entries = await client.pullRequests({ owner: "octocat", name: "repo" });
  assert.equal(entries.length, 102);
  assert.deepEqual(Array.from([entries[0].badge, entries[1].badge, entries[100].badge, entries[101].badge]),
    ["Open", "Draft", "Closed", "Merged"]);
  assert.equal(entries[1].meta, "#2 · @ghost · 2025-03-01");
  assert.equal(entries[0].body, "Description");
  assert.equal(entries[0].note, "feature → main");
  assert.equal(entries[0].url, "https://github.com/octocat/repo/pull/1");
  assert.deepEqual(requests, [
    ["repoPullRequests", "octocat", "repo", null],
    ["repoPullRequests", "octocat", "repo", "next"]
  ]);
});

test("pull request failures surface and can be retried", async () => {
  let attempts = 0;
  const client = clientWith(() => ++attempts === 1 ?
    { ok: false, status: 502, data: { error: "Access denied" } } :
    { data: { data: { repository: { pullRequests: { nodes: [], pageInfo: { hasNextPage: false } } } } } });
  const repo = { owner: "octocat", name: "repo" };
  await assert.rejects(client.pullRequests(repo), /Access denied/);
  assert.equal((await client.pullRequests(repo)).length, 0);
  assert.equal(attempts, 2);
});

test("anonymous pull requests continue to use the public REST API", async () => {
  const client = clientWith((url) => {
    assert.equal(url.pathname, "/repos/octocat/repo/pulls");
    assert.equal(url.searchParams.get("state"), "all");
    return { data: [{
      number: 1, title: "Public change", user: { login: "octocat" }, created_at: "2025-03-01T10:30:00Z",
      state: "open", draft: false, merged_at: null, body: "", html_url: "https://github.com/octocat/repo/pull/1",
      head: { ref: "feature" }, base: { ref: "main" }
    }] };
  }, "null");
  const entries = await client.pullRequests({ owner: "octocat", name: "repo" });
  assert.equal(entries[0].title, "Public change");
  assert.equal(entries[0].badge, "Open");
});

test("branches and tags paginate and retain their distinct types", async () => {
  const requests = [];
  const client = clientWith((url) => {
    const path = new URL(url.searchParams.get("path"), "https://api.github.com");
    requests.push(`${path.pathname}?${path.searchParams}`);
    const page = path.searchParams.get("page");
    const branch = path.pathname.endsWith("/branches");
    return { data: Array.from({ length: branch && page === "1" ? 100 : 1 }, (_, index) =>
      ({ name: index === 0 ? "release/v1" : `branch-${index}` })) };
  });
  const repository = { owner: "octocat", name: "repo" };
  const branches = await client.branches(repository);
  const tags = await client.tags(repository);
  assert.equal(branches.length, 101);
  assert.equal(branches[0].kind, "branch");
  assert.equal(tags[0].kind, "tag");
  assert.equal(branches[0].name, tags[0].name);
  assert.match(requests[1], /branches\?per_page=100&page=2/);
});

test("commit history pages use the selected ref and expose whether more commits remain", async () => {
  const requests = [];
  const client = clientWith((url) => {
    const path = new URL(url.searchParams.get("path"), "https://api.github.com");
    requests.push({ sha: path.searchParams.get("sha"), page: path.searchParams.get("page") });
    const page = path.searchParams.get("page");
    const items = page === "1" ? Array.from({ length: 100 }, (_, index) => ({
      sha: index.toString(16).padStart(40, "0"),
      commit: { message: `Change ${index}\n\nDetails`, author: { name: "Octocat", date: "2025-03-01T10:30:00Z" } },
      author: { login: "octocat" }, html_url: `https://github.com/octocat/repo/commit/${index}`
    })) : [{
      sha: "f".repeat(40), commit: { message: "Older change", author: { name: "Octocat", date: "2025-02-01T10:30:00Z" } },
      author: { login: "octocat" }, html_url: "https://github.com/octocat/repo/commit/older"
    }];
    return { data: items };
  });
  const repository = { owner: "octocat", name: "repo" };
  const ref = { kind: "branch", name: "release/v1+fix" };
  const firstPage = await client.commits(repository, ref);
  assert.equal(firstPage.commits.length, 100);
  assert.equal(firstPage.commits[0].title, "Change 0");
  assert.equal(firstPage.commits[0].meta, "octocat · 2025-03-01 · 0000000");
  assert.equal(firstPage.hasMore, true);
  const secondPage = await client.commits(repository, ref, 2);
  assert.equal(secondPage.commits[0].title, "Older change");
  assert.equal(secondPage.hasMore, false);
  assert.deepEqual(requests, [
    { sha: "release/v1+fix", page: "1" },
    { sha: "release/v1+fix", page: "2" }
  ]);
});

test("commit details include changed-file patches and represent missing patches", async () => {
  const sha = "a".repeat(40);
  const client = clientWith((url) => {
    assert.equal(url.searchParams.get("path"), `/repos/octocat/repo/commits/${sha}`);
    return { data: {
      sha,
      commit: { message: "Improve navigation\n\nExplain the behavior.", author: { name: "Octocat", date: "2025-03-01T10:30:00Z" } },
      author: { login: "octocat" },
      files: [
        { filename: "src/app.js", status: "modified", additions: 1, deletions: 1, patch: "@@ -1 +1 @@\n-old\n+new" },
        { filename: "assets/logo.png", status: "modified", additions: 0, deletions: 0 }
      ]
    } };
  });
  const commit = await client.commit({ owner: "octocat", name: "repo" }, sha);
  assert.equal(commit.message, "Improve navigation\n\nExplain the behavior.");
  assert.equal(commit.author, "octocat");
  assert.equal(commit.files[0].patch, "@@ -1 +1 @@\n-old\n+new");
  assert.equal(commit.files[1].patch, null);
});

test("folder and file requests preserve qualified refs and cache them separately", async () => {
  const requests = [];
  const client = clientWith((url) => {
    const path = new URL(url.searchParams.get("path"), "https://api.github.com");
    requests.push({ path: path.pathname, ref: path.searchParams.get("ref") });
    if (path.pathname.endsWith("/nested/read me.js")) throw new Error("Path must be encoded");
    if (path.pathname.endsWith("/nested/read%20me.js")) {
      return { data: { encoding: "base64", content: btoa(path.searchParams.get("ref")), html_url: `https://github.com/octocat/repo/blob/${path.searchParams.get("ref")}/nested/read%20me.js` } };
    }
    return { data: [{ type: "file", name: "read me.js", path: "nested/read me.js", size: 20 }] };
  });
  const repository = { owner: "octocat", name: "repo" };
  const branch = { kind: "branch", name: "release/v1" };
  const tag = { kind: "tag", name: "release/v1" };
  const [branchFile] = await client.folder(repository, "nested", branch);
  assert.equal((await client.file(repository, branchFile, branch)).lines[0], "refs/heads/release/v1");
  const [tagFile] = await client.folder(repository, "nested", tag);
  const preview = await client.file(repository, tagFile, tag);
  assert.equal(preview.lines[0], "refs/tags/release/v1");
  assert.match(preview.url, /refs\/tags\/release\/v1/);
  await client.folder(repository, "nested", branch);
  assert.equal(requests.length, 4);
  assert.equal(requests[0].ref, "refs/heads/release/v1");
  assert.equal(requests[2].ref, "refs/tags/release/v1");
});

test("failed ref requests are not cached or replaced by the default branch", async () => {
  let attempts = 0;
  const client = clientWith((url) => {
    const path = new URL(url.searchParams.get("path"), "https://api.github.com");
    assert.equal(path.searchParams.get("ref"), "refs/heads/feature/fix");
    attempts++;
    return attempts === 1 ? { ok: false, status: 502, data: { error: "Ref unavailable" } } : { data: [] };
  });
  const repository = { owner: "octocat", name: "repo" };
  const ref = { kind: "branch", name: "feature/fix" };
  await assert.rejects(client.folder(repository, "", ref), /Ref unavailable/);
  assert.equal((await client.folder(repository, "", ref)).length, 0);
  assert.equal(attempts, 2);
});

test("authenticated features explain how to start the server when opened as a file", async () => {
  const client = clientWith(() => { throw new Error("Unexpected request"); }, "null");
  await assert.rejects(client.calendar(2025), /npm start/);
});

test("the public client requests a tag without the local proxy", async () => {
  const client = clientWith((url) => {
    assert.equal(url.origin, "https://api.github.com");
    assert.equal(url.pathname, "/repos/octocat/repo/contents/");
    assert.equal(url.searchParams.get("ref"), "refs/tags/release/v1");
    return { data: [] };
  }, "null");
  assert.equal((await client.folder({ owner: "octocat", name: "repo" }, "", { kind: "tag", name: "release/v1" })).length, 0);
});
