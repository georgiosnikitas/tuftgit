const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

function proxyWithCalls(respond = () => "[]") {
  const calls = [];
  let handler;
  const context = {
    URL, console, __dirname: process.cwd(),
    require: (name) => {
      if (name === "node:http") return { createServer: (callback) => {
        handler = callback;
        return { listen: () => {} };
      } };
      if (name === "node:child_process") return { execFile: (command, args, options, callback) => {
        calls.push(args);
        callback(null, respond(args), "");
      } };
      return require(name);
    }
  };
  vm.createContext(context);
  vm.runInContext(fs.readFileSync("server.js", "utf8"), context);
  return { githubGet: vm.runInContext("githubGet", context), api: vm.runInContext("api", context),
    rest: vm.runInContext("rest", context), calls, handler };
}

function publicProxy(pages) {
  const calls = [];
  const context = {
    URL, URLSearchParams, AbortSignal, console, __dirname: process.cwd(),
    fetch: async (target) => {
      const url = new URL(target);
      calls.push(`${url.pathname}${url.search}`);
      const page = pages.get(`${url.pathname}${url.search}`);
      if (page === undefined) return {
        ok: false, status: 404, url: url.href, text: async () => "", json: async () => ({})
      };
      return {
        ok: true, status: 200, url: url.href,
        text: async () => page,
        json: async () => page
      };
    },
    require: (name) => {
      if (name === "node:http") return { createServer: () => ({ listen: () => {} }) };
      if (name === "node:child_process") return { execFile: () => { throw new Error("Anonymous reads must not invoke gh."); } };
      return require(name);
    }
  };
  vm.createContext(context);
  vm.runInContext(fs.readFileSync("server.js", "utf8"), context);
  return { publicData: vm.runInContext("publicData", context), calls };
}

const script = (id, value) =>
  `<script type="application/json" id="${id}">${JSON.stringify(value)}</script>`;

test("the localhost server serves the profile list without exposing other JSON files", async () => {
  const { handler } = proxyWithCalls();
  async function get(url) {
    const result = {};
    await handler({ headers: { host: "127.0.0.1:4317" }, method: "GET", url }, {
      setHeader() {},
      writeHead(status, headers) { Object.assign(result, { status, headers }); return this; },
      end(body) { result.body = body; }
    });
    return result;
  }
  const list = await get("/profiles.json");
  assert.equal(list.status, 200);
  assert.equal(list.headers["Content-Type"], "application/json; charset=utf-8");
  const { defaultProfile, profiles } = JSON.parse(list.body);
  assert.ok(profiles.some(({ username }) => username === defaultProfile));
  assert.equal((await get("/profile.example.json")).status, 404);
  const logo = await get("/bmc-logo.svg");
  assert.equal(logo.status, 200);
  assert.equal(logo.headers["Content-Type"], "image/svg+xml");
  assert.match(String(logo.body), /^<svg /);
});

test("GitHub proxy permits branch and tag lists and qualified refs only on contents", async () => {
  const { githubGet, calls } = proxyWithCalls();
  const request = (path) => {
    const url = new URL("http://127.0.0.1:4317/api/github");
    url.searchParams.set("path", path);
    return url;
  };
  await githubGet(request("/repos/octocat/repo/branches?per_page=100&page=1"));
  await githubGet(request("/repos/octocat/repo/tags?per_page=100&page=1"));
  await githubGet(request("/repos/octocat/repo/contents/file?ref=refs%2Fheads%2Frelease%2Fv1%2Bfix"));
  await githubGet(request("/repos/octocat/repo/contents/file?ref=refs%2Ftags%2Frelease%2Fv1"));
  assert.match(calls[2][3], /ref=refs%2Fheads%2Frelease%2Fv1%2Bfix/);
  assert.match(calls[3][3], /ref=refs%2Ftags%2Frelease%2Fv1/);
  await assert.rejects(githubGet(request("/repos/octocat/repo/issues?ref=refs%2Fheads%2Fmain")), /Unsupported GitHub query/);
  await assert.rejects(githubGet(request("/repos/octocat/repo/contents/file?ref=main")), /Unsupported GitHub query/);
  assert.equal(calls.length, 4);
});

test("GitHub proxy permits paginated commit lists by ref and commit details only", async () => {
  const { githubGet, calls } = proxyWithCalls();
  const request = (path) => {
    const url = new URL("http://127.0.0.1:4317/api/github");
    url.searchParams.set("path", path);
    return url;
  };
  const sha = "a".repeat(40);
  await githubGet(request("/repos/octocat/repo/commits?sha=release%2Fv1%2Bfix&per_page=100&page=1"));
  await githubGet(request(`/repos/octocat/repo/commits/${sha}`));
  assert.equal(calls[0][3], "repos/octocat/repo/commits?sha=release%2Fv1%2Bfix&per_page=100&page=1");
  assert.equal(calls[1][3], `repos/octocat/repo/commits/${sha}`);
  await assert.rejects(githubGet(request("/repos/octocat/repo/commits/not-a-sha")), /Unsupported GitHub path/);
  await assert.rejects(githubGet(request("/repos/octocat/repo/branches?sha=main")), /Unsupported GitHub query/);
  await assert.rejects(githubGet(request("/repos/octocat/repo/commits?sha=")), /Unsupported GitHub query/);
  assert.equal(calls.length, 2);
});

test("GitHub proxy permits repository pull request lists but not arbitrary pull routes", async () => {
  const { githubGet, calls } = proxyWithCalls();
  const request = (path) => {
    const url = new URL("http://127.0.0.1:4317/api/github");
    url.searchParams.set("path", path);
    return url;
  };
  await githubGet(request("/repos/octocat/repo/pulls?state=all&per_page=100&page=1"));
  assert.equal(calls[0][3], "repos/octocat/repo/pulls?state=all&per_page=100&page=1");
  await assert.rejects(githubGet(request("/repos/octocat/repo/pulls/42/merge")), /Unsupported GitHub path/);
  assert.equal(calls.length, 1);
});

test("GitHub proxy permits issue detail, comment, and timeline reads only", async () => {
  const { githubGet, calls } = proxyWithCalls();
  const request = (path) => {
    const url = new URL("http://127.0.0.1:4317/api/github");
    url.searchParams.set("path", path);
    return url;
  };
  await githubGet(request("/repos/octocat/repo/issues/7?per_page=100&page=1"));
  await githubGet(request("/repos/octocat/repo/issues/7/comments?per_page=100&page=1"));
  await githubGet(request("/repos/octocat/repo/issues/7/timeline?per_page=100&page=1"));
  assert.equal(calls.length, 3);
  await assert.rejects(githubGet(request("/repos/octocat/repo/issues/7/labels")), /Unsupported GitHub path/);
  await assert.rejects(githubGet(request("/repos/octocat/repo/issues/0/comments")), /Unsupported GitHub path/);
  assert.equal(calls.length, 3);
});

test("Dependabot alerts use cursor-aware CLI pagination and combine all pages", async () => {
  const { rest, calls } = proxyWithCalls(() => JSON.stringify([
    [{ number: 2, state: "open", security_advisory: { summary: "First alert" } }],
    [{ number: 1, state: "fixed", security_advisory: { summary: "Second alert" } }]
  ]));
  const alerts = await rest(new URL("http://127.0.0.1:4317/api/rest?kind=dependabot&login=octocat&repo=repo"));
  assert.deepEqual(Array.from(calls[0]), [
    "api", "--method", "GET", "repos/octocat/repo/dependabot/alerts?per_page=100", "--paginate", "--slurp"
  ]);
  assert.deepEqual(Array.from(alerts, (alert) => alert.title), ["First alert", "Second alert"]);
});

test("other security alerts retain numbered pagination", async () => {
  const { rest, calls } = proxyWithCalls();
  for (const kind of ["code", "secrets"]) {
    await rest(new URL(`http://127.0.0.1:4317/api/rest?kind=${kind}&login=octocat&repo=repo&page=2`));
  }
  assert.equal(calls[0][3], "repos/octocat/repo/code-scanning/alerts?per_page=100&page=2");
  assert.equal(calls[1][3], "repos/octocat/repo/secret-scanning/alerts?per_page=100&page=2");
});

test("Dependabot rejects malformed paginated responses", async () => {
  const { rest } = proxyWithCalls(() => JSON.stringify({ message: "unexpected" }));
  await assert.rejects(rest(new URL(
    "http://127.0.0.1:4317/api/rest?kind=dependabot&login=octocat&repo=repo"
  )), /Unexpected GitHub paginated response/);
});

test("pull request GraphQL query uses the selected repository and cursor", async () => {
  const { api, calls } = proxyWithCalls();
  await api(new URL("http://127.0.0.1:4317/api/graphql?operation=repoPullRequests&login=octocat&repo=repo&cursor=next"));
  assert.match(calls[0][3], /pullRequests\(first:100,after:\$cursor,orderBy:\{field:CREATED_AT,direction:DESC\}\)/);
  assert.deepEqual(Array.from(calls[0].slice(4)), ["-f", "login=octocat", "-f", "repo=repo", "-f", "cursor=next"]);
});

test("issue project GraphQL query uses the repository, issue number, and cursor", async () => {
  const { api, calls } = proxyWithCalls();
  await api(new URL("http://127.0.0.1:4317/api/graphql?operation=repoIssueProjects&login=octocat&repo=repo&number=7&cursor=next"));
  assert.match(calls[0][3], /issue\(number:\$number\).*projectItems\(first:100,after:\$cursor\)/s);
  assert.deepEqual(Array.from(calls[0].slice(4)), [
    "-f", "login=octocat", "-f", "repo=repo", "-F", "number=7", "-f", "cursor=next"
  ]);
});

test("task GraphQL query reads one issue or pull request by a validated number", async () => {
  const { api, calls } = proxyWithCalls();
  const request = (query) => api(new URL(`http://127.0.0.1:4317/api/graphql?operation=repoTask&login=octocat&repo=repo${query}`));
  await request("&number=7&cursor=next");
  assert.match(calls[0][3], /issueOrPullRequest\(number:\$number\)/);
  assert.deepEqual(Array.from(calls[0].slice(4)), ["-f", "login=octocat", "-f", "repo=repo", "-F", "number=7", "-f", "cursor=next"]);
  for (const number of ["", "0", "-1", "1.5", "1e3", "07", "1234567890", "7%26x%3D1", "%40%2Fetc%2Fpasswd"]) {
    await assert.rejects(request(`&number=${number}`), /Invalid issue or pull request number/, number);
  }
  await assert.rejects(request(""), /Invalid issue or pull request number/);
  assert.equal(calls.length, 1);
});

test("public project and package lists are parsed without GitHub CLI access", async () => {
  const pages = new Map([
    ["/octocat?tab=projects", '<a href="/users/octocat/projects/7">Public &amp; private project</a><a href="/users/other/projects/9">Other user</a>'],
    ["/octocat?tab=packages", '<a href="/users/octocat/packages/npm/package/octo-package">octo-package</a><a href="/users/octocat/packages/npm/package/octo-package">duplicate</a>']
  ]);
  const { publicData, calls } = publicProxy(pages);
  const projects = await publicData(new URL("http://127.0.0.1:4317/api/public?kind=projects&login=octocat"));
  const packages = await publicData(new URL("http://127.0.0.1:4317/api/public?kind=packages&login=octocat"));
  assert.deepEqual(JSON.parse(JSON.stringify(projects)), [{
    title: "Public & private project", meta: "Public project", url: "https://github.com/users/octocat/projects/7"
  }]);
  assert.deepEqual(JSON.parse(JSON.stringify(packages)), [{
    title: "octo-package", meta: "npm · Public", note: "Public package",
    url: "https://github.com/users/octocat/packages/npm/package/octo-package"
  }]);
  assert.deepEqual(calls, ["/octocat?tab=projects", "/octocat?tab=packages"]);
});

test("public repository projects follow cursors and keep only public project links", async () => {
  const listing = (query, cursors) => `/octocat/repo/projects?${new URLSearchParams({ query, ...cursors })}`;
  const project = (number, extra = {}) => ({
    title: `Plan ${number}`, url: `/users/octocat/projects/${number}`, public: true, shortDescription: "Roadmap", ...extra
  });
  const pages = new Map([
    [listing("is:open"), { projects: [project(1), project(2, { public: false })], hasNextPage: true,
      cursor: 22, sortQueryCursor: "2026-12-16T21:26:24.000Z" }],
    [listing("is:open", { cursor: "22", sort_query_cursor: "2026-12-16T21:26:24.000Z" }),
      { projects: [project(1), project(3, { url: "/evil/projects/3" })], hasNextPage: false }],
    [listing("is:closed"), { projects: [project(4)], hasNextPage: false }]
  ]);
  const { publicData, calls } = publicProxy(pages);
  const projects = await publicData(new URL("http://127.0.0.1:4317/api/public?kind=repoProjects&login=octocat&repo=repo"));
  assert.deepEqual(JSON.parse(JSON.stringify(projects)), [
    { title: "Plan 1", meta: "Public project · Open", body: "Roadmap", url: "https://github.com/users/octocat/projects/1" },
    { title: "Plan 4", meta: "Public project · Closed", body: "Roadmap", url: "https://github.com/users/octocat/projects/4" }
  ]);
  assert.equal(calls.length, 3);
  await assert.rejects(publicData(new URL("http://127.0.0.1:4317/api/public?kind=repoProjects&login=octocat&repo=..")),
    /Invalid repository name/);
});

test("public repository projects reject cursors that do not advance", async () => {
  const stuck = { projects: [], hasNextPage: true, cursor: 22, sortQueryCursor: "2026-12-16T21:26:24.000Z" };
  const { publicData, calls } = publicProxy(new Map([
    ["/octocat/repo/projects?query=is%3Aopen", stuck],
    ["/octocat/repo/projects?query=is%3Aopen&cursor=22&sort_query_cursor=2026-12-16T21%3A26%3A24.000Z", stuck]
  ]));
  await assert.rejects(publicData(new URL("http://127.0.0.1:4317/api/public?kind=repoProjects&login=octocat&repo=repo")),
    /invalid repository project cursor/);
  assert.equal(calls.length, 2);
});

test("public package details return the description and reject unexpected pages and URLs", async () => {
  const path = "/users/octocat/packages/npm/package/octo-package";
  const pages = new Map([
    [path, '<h1>Package</h1></div></div><div class="header"><div class="col-12"><p>Tools &amp; <strong>more</strong></p></div></div>'],
    ["/users/octocat/packages/npm/package/empty", '<h1>Package</h1></div></div><div><div class="col-12"><p></p></div></div>'],
    ["/users/octocat/packages/npm/package/changed", "<h1>Unexpected page</h1>"],
    ["/users/octocat/packages/container/package/octo%2Fimage", '<h1>Image</h1></div></div><div><div class="col-12"><p>Base image</p></div></div>']
  ]);
  const { publicData, calls } = publicProxy(pages);
  const request = (url) => {
    const result = new URL("http://127.0.0.1:4317/api/public?kind=package&login=octocat");
    result.searchParams.set("url", url);
    return result;
  };
  assert.equal((await publicData(request(`https://github.com${path}`))).body, "Tools & more");
  assert.equal((await publicData(request("https://github.com/users/octocat/packages/npm/package/empty"))).body, "");
  await assert.rejects(publicData(request("https://github.com/users/octocat/packages/npm/package/changed")), /unrecognized package detail page/);
  await assert.rejects(publicData(request("https://example.com/users/octocat/packages/npm/package/octo-package")), /Invalid GitHub package URL/);
  await assert.rejects(publicData(request("https://github.com/users/other/packages/npm/package/octo-package")), /Invalid GitHub package URL/);
  await assert.rejects(publicData(request(`https://github.com${path}?other=1`)), /Invalid GitHub package URL/);
  await assert.rejects(publicData(request("https://github.com/users/octocat/packages/npm/package/bad%zz")), /Invalid GitHub package URL/);
  assert.equal((await publicData(request("https://github.com/users/octocat/packages/container/package/octo%2Fimage"))).body, "Base image");
  assert.equal(calls.length, 4);
});

test("public project views and all embedded item pages are parsed anonymously", async () => {
  const project = { public: true, id: 123, title: "Public plan", shortDescription: "A roadmap" };
  const view = { number: 1, name: "Board", layout: "board_layout", filter: "", groupBy: [2] };
  const columns = [{
    id: "Status", databaseId: 2, name: "Status", dataType: "singleSelect",
    settings: { options: [{ id: "todo", name: "Todo" }] }
  }];
  const item = (title) => ({
    id: title,
    state: "open",
    content: { id: 1, url: "https://github.com/octocat/repo/issues/1" },
    memexProjectColumnValues: [
      { memexProjectColumnId: "Title", value: { title: { raw: title }, url: "https://github.com/674938/1506082953/issues/1" } },
      { memexProjectColumnId: "Status", value: { id: "todo" } }
    ]
  });
  const html = [
    script("memex-data", project),
    script("memex-views", [view]),
    script("memex-columns-data", columns),
    script("memex-paginated-items-data", {
      nodes: [item("First item")],
      pageInfo: { hasNextPage: true, endCursor: "next-page" }
    })
  ].join("");
  const pages = new Map([
    ["/users/octocat/projects/7/views/1", html],
    ["/memexes/123/paginated_items?after=next-page", {
      nodes: [item("Second item")], pageInfo: { hasNextPage: false, endCursor: null }
    }]
  ]);
  const { publicData, calls } = publicProxy(pages);
  const result = await publicData(new URL(
    "http://127.0.0.1:4317/api/public?kind=project&url=https%3A%2F%2Fgithub.com%2Fusers%2Foctocat%2Fprojects%2F7"
  ));
  const normalized = JSON.parse(JSON.stringify(result));
  assert.equal(normalized.title, "Public plan");
  assert.equal(normalized.body, "A roadmap");
  assert.equal(normalized.views[0].columns[0].title, "Todo");
  assert.deepEqual(normalized.views[0].columns[0].cards.map((card) => card.title), ["First item", "Second item"]);
  assert.deepEqual(normalized.views[0].columns[0].cards[0], {
    title: "First item", meta: "open", url: "https://github.com/octocat/repo/issues/1"
  });
  assert.deepEqual(calls, [
    "/users/octocat/projects/7/views/1",
    "/memexes/123/paginated_items?after=next-page"
  ]);
});

test("public grouped project views merge every lane and deduplicate later pages", async () => {
  const project = { public: true, id: 456, title: "Grouped plan" };
  const view = { number: 1, name: "Status board", layout: "board_layout", groupBy: [2] };
  const columns = [{
    id: "Status", databaseId: 2, dataType: "singleSelect",
    settings: { options: [{ id: "todo", name: "Todo" }] }
  }];
  const item = (id, title) => ({
    id, state: "open",
    memexProjectColumnValues: [
      { memexProjectColumnId: "Title", value: { title: { raw: title } } },
      { memexProjectColumnId: "Status", value: { id: "todo" } }
    ]
  });
  const html = [
    script("memex-data", project),
    script("memex-views", [view]),
    script("memex-columns-data", columns),
    script("memex-paginated-items-data", {
      groups: { nodes: [{ groupValue: "Todo", groupMetadata: { id: "todo" } }] },
      groupedItems: [{
        groupId: "todo", nodes: [item(1, "First")],
        pageInfo: { hasNextPage: true, endCursor: "group-cursor" }
      }],
      totalCount: { value: 2, isApproximate: false }
    })
  ].join("");
  const pages = new Map([
    ["/users/octocat/projects/8/views/1", html],
    ["/memexes/456/paginated_items?after=group-cursor", {
      nodes: [item(1, "First"), item(2, "Second")],
      pageInfo: { hasNextPage: false, endCursor: null }
    }]
  ]);
  const { publicData } = publicProxy(pages);
  const result = await publicData(new URL(
    "http://127.0.0.1/api/public?kind=project&url=https%3A%2F%2Fgithub.com%2Fusers%2Foctocat%2Fprojects%2F8"
  ));
  const cards = JSON.parse(JSON.stringify(result)).views[0].columns[0].cards;
  assert.deepEqual(cards.map((card) => card.title), ["First", "Second"]);
});

test("public project fetching rejects URLs outside GitHub", async () => {
  const { publicData, calls } = publicProxy(new Map());
  await assert.rejects(publicData(new URL(
    "http://127.0.0.1:4317/api/public?kind=project&url=https%3A%2F%2Fevil.example%2Fprojects%2F7"
  )), /Unsupported public project URL/);
  assert.equal(calls.length, 0);
});
