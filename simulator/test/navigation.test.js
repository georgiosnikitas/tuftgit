const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

class Element {
  constructor(tag = "") {
    this.tag = tag;
    this.children = [];
    this.dataset = {};
    this.style = { setProperty() {} };
    this.classList = { add() {}, remove() {} };
    this.scrollTop = 0;
    this.scrollLeft = 0;
    this.textContent = "";
  }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  setAttribute(name, value) { this[name] = value; }
  getAttribute(name) { return this[name]; }
  addEventListener() {}
  contains() { return false; }
  focus() {}
  querySelector(tag) {
    for (const child of this.children) {
      if (!(child instanceof Element)) continue;
      if (child.tag === tag) return child;
      const found = child.querySelector(tag);
      if (found) return found;
    }
    return null;
  }
}

function app(profileSetup) {
  const elements = new Map();
  const document = {
    body: new Element("body"),
    documentElement: new Element("html"),
    createElement: (tag) => new Element(tag),
    querySelector: (selector) => {
      if (selector === ".profile-time") return null;
      if (!elements.has(selector)) elements.set(selector, new Element());
      return elements.get(selector);
    },
    querySelectorAll: () => [],
    addEventListener() {}
  };
  const context = vm.createContext({
    document, window: { addEventListener() {}, location: { protocol: "http:" } }, navigator: { onLine: true },
    fetch: profileSetup?.fetch ?? (() => new Promise(() => {})),
    githubClient: profileSetup?.githubClient,
    ResizeObserver: class { observe() {} }, setTimeout() {}, console, URL
  });
  vm.runInContext(fs.readFileSync("tuftgit.js", "utf8"), context);
  if (!profileSetup) vm.runInContext(`
    profile = { login: "octocat", name: "Octocat", avatar_url: "" };
    profileFile = {};
    github = {
      branches: async () => [{ kind: "branch", name: "feature/new" }],
      tags: async () => [{ kind: "tag", name: "v1" }],
      pullRequests: async () => [{
        title: "Improve navigation", meta: "#42 · @octocat", badge: "Merged",
        body: "Change details", note: "feature → main"
      }],
      folder: async (repo, path) => path ?
        [{ type: "file", name: "readme.md", path: "docs/readme.md", size: 1 }] :
        [{ type: "dir", name: "docs", path: "docs" }],
      file: async () => ({ name: "readme.md", path: "repo/docs/readme.md", language: "Text", lines: ["hello"] })
    };
    state = { page: { kind: "repo", section: "repos", data: {
      owner: "octocat", name: "repo", defaultBranch: "main", stars: 0,
      url: "https://github.com/octocat/repo"
    } }, index: 0 };
    render(false);
  `, context);
  const evaluate = (code) => vm.runInContext(code, context);
  return {
    evaluate,
    click: (title) => {
      context.title = title;
      evaluate(`{
        const entry = items.find(({ button }) => button.querySelector("strong")?.textContent === title);
        if (!entry) throw new Error("Missing button: " + title);
        entry.action();
      }`);
    },
    settle: () => new Promise((resolve) => setImmediate(resolve)),
    labels: () => Array.from(evaluate('items.map(({ button }) => button.querySelector("strong")?.textContent)')),
    kind: () => evaluate("state.page.kind"),
    hasLinks: () => {
      const containsLink = (element) => element.tag === "a" ||
        element.children.some((child) => child instanceof Element && containsLink(child));
      return containsLink(elements.get("#screen-body"));
    }
  };
}

test("startup reads the configured default and the Select profile menu item switches profiles without changing it", async () => {
  const config = {
    defaultProfile: "github",
    profiles: [{ username: "octocat" }, { username: "GitHub", timeZone: "Europe/Athens" }]
  };
  const requests = [];
  const ui = app({
    fetch: async (url) => {
      assert.equal(url, "profiles.json");
      return { ok: true, json: async () => config };
    },
    githubClient: (username) => ({
      profile: async () => {
        requests.push(username);
        return { login: username.toLowerCase(), followers: 0, following: 0 };
      },
      calendar: async () => ({ days: {} })
    })
  });
  await ui.evaluate("startup");
  assert.deepEqual(requests, ["GitHub"]);
  assert.equal(ui.kind(), "overview");
  assert.equal(ui.evaluate("profileFile.timeZone"), "Europe/Athens");
  assert.equal(ui.evaluate('$("#profile-status").textContent'), "");
  assert.equal(ui.evaluate('$("#browsing-profile").textContent'), "Browsing @github");
  ui.evaluate('repositoryRefs.set("github/repo", "old-ref"); control("c")');
  ui.click("Switch theme");
  assert.equal(ui.evaluate("theme"), "latte");
  assert.deepEqual(ui.labels().slice(-2), ["Select profile", "Buy Me a Coffee"]);
  ui.click("Select profile");
  assert.deepEqual(ui.labels(), ["@octocat", "@GitHub"]);
  ui.click("@octocat");
  await ui.settle();
  assert.deepEqual(requests, ["GitHub", "octocat"]);
  assert.equal(ui.kind(), "overview");
  assert.equal(ui.evaluate("profile.login"), "octocat");
  assert.equal(ui.evaluate("repositoryRefs.size"), 0);
  assert.equal(ui.evaluate("profileConfig.defaultProfile.username"), "GitHub");
});

test("startup shows a profile-specific connection screen while GitHub is responding", async () => {
  const config = { defaultProfile: "octocat", profiles: [{ username: "octocat" }] };
  const ui = app({
    fetch: async () => ({ ok: true, json: async () => config }),
    githubClient: () => ({ profile: () => new Promise(() => {}) })
  });
  ui.evaluate("startup");
  await ui.settle();
  assert.equal(ui.evaluate('$("#browsing-profile").textContent'), "Browsing @octocat");
  assert.equal(ui.evaluate('$("#screen-body").children[0].children[1].textContent'), "Connecting to GitHub");
  assert.equal(ui.evaluate('$("#screen-body").children[1].className'), "connection-panel");
  assert.equal(ui.evaluate('$("#screen-body").children[1].children[1].children[0].textContent'), "@octocat");
  assert.deepEqual(ui.labels(), []);
});

test("the device menu uses a concise MENU title", () => {
  const ui = app();
  ui.evaluate('open("menu")');
  assert.equal(ui.evaluate('$("#screen-body").querySelector("h2")?.textContent'), "MENU");
});

test("the last menu item opens a Buy Me a Coffee QR screen, even before a profile loads", () => {
  const ui = app({});
  ui.evaluate(`qrcode = () => ({
    addData(url) { this.url = url; }, make() {}, getModuleCount: () => 33,
    createSvgTag() { return "<svg data-url='" + this.url + "'></svg>"; }
  })`);
  ui.evaluate('control("c")');
  assert.equal(ui.labels().at(-1), "Buy Me a Coffee");
  ui.click("Buy Me a Coffee");
  assert.equal(ui.kind(), "coffee");
  assert.equal(ui.evaluate('$("#screen-location").textContent'), "Coffee");
  assert.equal(ui.evaluate('$("#screen-body").querySelector("h2")?.textContent'), "Buy Me a Coffee");
  const qr = ui.evaluate('$("#screen-body").children[0].children[1]');
  assert.equal(qr["aria-label"], "QR code for https://buymeacoffee.com/georgiosnikitas");
  assert.match(qr.innerHTML, /data-url='https:\/\/buymeacoffee\.com\/georgiosnikitas'/);
  assert.deepEqual(ui.labels(), []);
  assert.equal(ui.evaluate('$("#a-label").textContent'), "—");
  ui.evaluate('control("b")');
  assert.equal(ui.kind(), "menu");
});

test("the C footer action is shown as unavailable while the menu is open", () => {
  const ui = app();
  ui.evaluate('control("c")');
  assert.equal(ui.kind(), "menu");
  assert.equal(ui.evaluate('$("#c-label").textContent'), "-");
  ui.evaluate('state.index = 2; $("#screen-body").scrollTop = 42; control("c")');
  assert.equal(ui.kind(), "menu");
  assert.equal(ui.evaluate("state.index"), 2);
  assert.equal(ui.evaluate('$("#screen-body").scrollTop'), 42);
  ui.evaluate('control("b")');
  assert.equal(ui.kind(), "repo");
  assert.equal(ui.evaluate('$("#c-label").textContent'), "Menu");
});

test("up and down select a cut-off or nearby item and scroll it into view, but step through long content", () => {
  const ui = app();
  ui.evaluate('open("menu")');
  const layout = (tops, height) => ui.evaluate(`{
    const body = $("#screen-body");
    const tops = ${JSON.stringify(tops)};
    body.clientHeight = 191;
    body.scrollHeight = ${height};
    body.scrollTop = 0;
    body.getBoundingClientRect = () => ({ top: 25, bottom: 216 });
    items.forEach(({ button }, index) => {
      button.getBoundingClientRect = () => ({ top: 25 + tops[index] - body.scrollTop, bottom: 63 + tops[index] - body.scrollTop });
    });
  }`);
  const press = (key) => {
    ui.evaluate(`control("${key}")`);
    return [ui.evaluate("state.index"), ui.evaluate('$("#screen-body").scrollTop')];
  };
  layout([9, 51, 93, 135, 177, 219, 261, 303], 350);
  ui.evaluate("state.index = 3");
  assert.deepEqual(press("down"), [4, 24]);
  assert.deepEqual(press("down"), [5, 66]);
  assert.deepEqual([press("up"), press("up"), press("up")], [[4, 66], [3, 66], [2, 66]]);
  assert.deepEqual(press("up"), [1, 51]);

  layout([9, 400, 442, 484, 526, 568, 610, 652], 800);
  ui.evaluate("state.index = 0");
  const steps = [];
  for (let count = 0; count < 8; count++) steps.push(press("down"));
  assert.deepEqual(steps, [[0, 28], [0, 56], [0, 84], [0, 112], [0, 140], [0, 168], [0, 196], [1, 247]]);
});

test("a failed profile connection offers retry and profile selection", async () => {
  const ui = app({
    fetch: async () => ({ ok: true, json: async () => ({
      defaultProfile: "octocat", profiles: [{ username: "octocat" }]
    }) }),
    githubClient: () => ({ profile: async () => { throw new Error("Network unavailable."); } })
  });
  ui.evaluate("startup");
  await ui.settle();
  assert.equal(ui.evaluate('$("#screen-body").children[1].className'), "connection-panel connection-error");
  assert.equal(ui.evaluate('$("#screen-body").children[1].children[1].children[0].textContent'), "Connection paused");
  assert.deepEqual(ui.labels(), ["Retry connection", "Select profile"]);
});

test("an invalid configured default shows an error and does not request a GitHub profile", async () => {
  const requests = [];
  const ui = app({
    fetch: async () => ({ ok: true, json: async () => ({
      defaultProfile: "missing", profiles: [{ username: "octocat" }]
    }) }),
    githubClient: (username) => requests.push(username)
  });
  await ui.evaluate("startup");
  assert.deepEqual(requests, []);
  assert.match(ui.evaluate('$("#profile-status").textContent'), /defaultProfile must match/);
  ui.click("Select profile");
  assert.deepEqual(ui.labels(), ["Retry"]);
});

for (const [category, ref] of [["Branches", "feature/new"], ["Tags", "v1"]]) {
  test(`back from code returns to the selected ${category.toLowerCase()} list`, async () => {
    const ui = app();
    ui.click("Branches & tags");
    ui.click(category);
    await ui.settle();
    ui.click(ref);
    await ui.settle();
    assert.equal(ui.kind(), "folder");
    assert.deepEqual(ui.labels(), ["docs"]);
    ui.click("docs");
    await ui.settle();
    ui.click("readme.md");
    await ui.settle();
    assert.equal(ui.kind(), "file");
    ui.evaluate("back()");
    assert.deepEqual(ui.labels(), ["readme.md"]);
    ui.evaluate("back()");
    assert.deepEqual(ui.labels(), ["docs"]);
    ui.evaluate("back()");
    assert.equal(ui.kind(), "refs");
    assert.deepEqual(ui.labels(), [ref]);
    ui.evaluate("back()");
    assert.equal(ui.kind(), "ref-menu");
    assert.deepEqual(ui.labels(), ["Branches", "Tags"]);
    ui.evaluate("back()");
    assert.equal(ui.kind(), "repo");
    ui.click("Code");
    await ui.settle();
    assert.equal(ui.evaluate("state.page.data.ref.name"), ref);
    ui.evaluate("back()");
    assert.equal(ui.kind(), "repo");
  });
}

test("repository commit history follows the selected branch and opens text diffs", async () => {
  const ui = app();
  ui.evaluate(`
    window.commitRequests = [];
    window.commitAttempts = 0;
    github.commits = async (repo, ref, page = 1) => {
      window.commitRequests.push({ ref: ref.name, page });
      if (page === 1) return {
        commits: [{ sha: "a".repeat(40), title: "Improve navigation", meta: "@octocat · 2025-03-01" }],
        hasMore: true
      };
      if (++window.commitAttempts === 1) throw new Error("Rate limited");
      return {
        commits: [{ sha: "b".repeat(40), title: "Earlier change", meta: "@octocat · 2025-02-01" }],
        hasMore: false
      };
    };
    github.commit = async (repo, sha) => ({
      sha, message: "Improve navigation\\n\\nExplain the change.", author: "octocat", date: "2025-03-01",
      files: [
        { filename: "src/app.js", status: "modified", additions: 1, deletions: 1, patch: "@@ -1 +1 @@\\n-old\\n+new" },
        { filename: "assets/logo.png", status: "modified", additions: 0, deletions: 0, patch: null }
      ]
    });
  `);
  ui.click("Branches & tags");
  ui.click("Branches");
  await ui.settle();
  ui.click("feature/new");
  await ui.settle();
  ui.evaluate("back(); back(); back()");
  assert.equal(ui.kind(), "repo");
  ui.click("Commits");
  await ui.settle();
  assert.equal(ui.kind(), "commits");
  assert.equal(ui.evaluate("state.page.data.ref.name"), "feature/new");
  assert.deepEqual(ui.labels(), ["Improve navigation", "Load older commits"]);
  ui.evaluate('$("#screen-body").scrollTop = 42');
  ui.click("Load older commits");
  await ui.settle();
  assert.deepEqual(ui.labels(), ["Improve navigation", "Retry loading older commits"]);
  assert.equal(ui.evaluate('items.at(-1).button.querySelector("small").textContent'), "Rate limited");
  assert.equal(ui.evaluate('$("#screen-body").scrollTop'), 42);
  ui.click("Retry loading older commits");
  await ui.settle();
  assert.deepEqual(JSON.parse(JSON.stringify(ui.evaluate("window.commitRequests.map(({ ref, page }) => [ref, page])"))),
    [["feature/new", 1], ["feature/new", 2], ["feature/new", 2]]);
  assert.deepEqual(ui.labels(), ["Improve navigation", "Earlier change"]);
  assert.equal(ui.evaluate('$("#screen-body").scrollTop'), 42);
  ui.click("Improve navigation");
  await ui.settle();
  assert.equal(ui.kind(), "commit");
  assert.deepEqual(ui.labels(), ["src/app.js", "assets/logo.png"]);
  ui.click("src/app.js");
  assert.equal(ui.kind(), "diff");
  assert.equal(ui.evaluate('$("#screen-body").querySelector("pre").children.map((line) => line.children[0].textContent).join("\\n")'),
    "@@ -1 +1 @@\n-old\n+new");
  ui.evaluate("back()");
  ui.click("assets/logo.png");
  assert.equal(ui.kind(), "diff");
  assert.equal(ui.evaluate('$("#screen-body").querySelector("pre")'), null);
  assert.equal(ui.evaluate('$("#screen-body").children[2].children[0].textContent'),
    "GitHub did not provide a text diff for this file.");
});

test("tag commit history identifies the selected ref in the older-commits hint", async () => {
  const ui = app();
  ui.evaluate("github.commits = async () => ({ commits: [], hasMore: true })");
  ui.click("Branches & tags");
  ui.click("Tags");
  await ui.settle();
  ui.click("v1");
  await ui.settle();
  ui.evaluate("back(); back(); back()");
  ui.click("Commits");
  await ui.settle();
  assert.equal(ui.evaluate('items.at(-1).button.querySelector("small").textContent'),
    "Show more of this tag's history");
});

test("back from Code's default branch root returns to the repository", async () => {
  const ui = app();
  ui.click("Code");
  await ui.settle();
  assert.deepEqual(ui.labels(), ["docs"]);
  ui.evaluate("back()");
  assert.equal(ui.kind(), "repo");
});

test("repository pull requests open a list and details and return to the repository", async () => {
  const ui = app();
  ui.click("Pull requests");
  await ui.settle();
  assert.equal(ui.kind(), "records");
  assert.deepEqual(ui.labels(), ["Improve navigation"]);
  ui.click("Improve navigation");
  assert.equal(ui.kind(), "detail");
  assert.equal(ui.evaluate("state.page.data.badge"), "Merged");
  assert.equal(ui.evaluate("state.page.data.body"), "Change details");
  ui.evaluate("back()");
  assert.deepEqual(ui.labels(), ["Improve navigation"]);
  ui.evaluate("back()");
  assert.equal(ui.kind(), "repo");
});

test("repository issue details show the description, comments, and requested metadata sections", async () => {
  const ui = app();
  ui.evaluate(`
    github.issues = async () => [{
      title: "Fix navigation", meta: "#7 · @octocat", badge: "Open", body: "Issue description",
      issueRef: { owner: "octocat", name: "repo", number: 7 }
    }];
    github.issueDetails = async () => ({
      issueDetails: true, body: "Issue description", badge: "Open",
      assignees: ["alice"], labels: ["bug"], type: "Bug", projects: ["Roadmap"],
      milestone: "1.0", relationships: [{ title: "#8 Related issue", meta: "open" }],
      development: [{ title: "#9 Fix", meta: "merged" }], participants: ["octocat", "alice"],
      comments: [{ meta: "@alice · 2025-01-02", body: "Comment details", replies: [] }]
    });
  `);
  ui.click("Issues");
  await ui.settle();
  ui.click("Fix navigation");
  await ui.settle();
  const text = JSON.parse(ui.evaluate(`JSON.stringify((() => {
    const values = [];
    const visit = (element) => {
      if (["h2", "h3", "p", "span"].includes(element.tag) && element.textContent) values.push(element.textContent);
      element.children.forEach(visit);
    };
    visit($("#screen-body"));
    return values;
  })())`));
  for (const value of [
    "Issue description", "Comments (1)", "Comment details", "Assignees", "@alice", "Labels", "bug",
    "Type", "Bug", "Projects", "Roadmap", "Milestone", "1.0", "Relationships",
    "#8 Related issue · open", "Development", "#9 Fix · merged", "Participants", "@octocat"
  ]) assert.ok(text.includes(value), `Missing issue detail: ${value}`);
});

test("live discussions load and render nested comments in the detail screen", async () => {
  const ui = app();
  ui.evaluate(`
    github.discussions = async () => [{
      discussionId: "D_kwDOExample", title: "Question", meta: "octocat/repo · #1",
      body: "Discussion body", note: "General · 1 comments"
    }];
    github.discussionComments = async () => [{
      meta: "@octocat · 2025-01-02", body: "A useful answer", replies: [{
        meta: "@alice · 2025-01-03", body: "A reply", replies: [{
          meta: "@bob · 2025-01-04", body: "A nested reply", replies: []
        }]
      }]
    }];
    jump("discussions");
  `);
  await ui.settle();
  ui.click("Question");
  await ui.settle();
  assert.equal(ui.kind(), "detail");
  assert.equal(ui.evaluate("state.page.data.comments[0].replies[0].replies.length"), 1);
  assert.deepEqual(JSON.parse(ui.evaluate(`JSON.stringify((() => {
    const text = [];
    const visit = (element) => {
      if (["h3", "p"].includes(element.tag) && element.textContent) text.push(element.textContent);
      element.children.forEach(visit);
    };
    visit($("#screen-body"));
    return text;
  })())`)), ["Discussion body", "General · 1 comments", "Comments (3)", "@octocat · 2025-01-02", "A useful answer", "@alice · 2025-01-03", "A reply", "@bob · 2025-01-04", "A nested reply"]);
});

test("project task cards load their description and all comments; draft cards stay local", async () => {
  const ui = app();
  ui.evaluate(`
    const loaded = [];
    github.taskDetails = async (task) => {
      loaded.push(task.number);
      return { body: "Task description", comments: [
        { meta: "@octocat · 2025-01-02", body: "First comment", replies: [] },
        { meta: "@ghost · 2025-01-03", body: "Second comment", replies: [] }
      ] };
    };
    open("column", { title: "Todo", cards: [
      { title: "Live task", meta: "open", task: { owner: "octocat", name: "repo", number: 7 } },
      { title: "Draft task", body: "Draft description" }
    ] });
  `);
  const text = () => JSON.parse(ui.evaluate(`JSON.stringify((() => {
    const text = [];
    const visit = (element) => {
      if (["h3", "p"].includes(element.tag) && element.textContent) text.push(element.textContent);
      element.children.forEach(visit);
    };
    visit($("#screen-body"));
    return text;
  })())`));
  ui.click("Live task");
  await ui.settle();
  assert.equal(ui.kind(), "detail");
  assert.deepEqual(text(), ["Task description", "Comments (2)", "@octocat · 2025-01-02", "First comment", "@ghost · 2025-01-03", "Second comment"]);
  ui.evaluate("back()");
  ui.click("Draft task");
  assert.equal(ui.kind(), "detail");
  assert.deepEqual(text(), ["Draft description"]);
  assert.deepEqual(JSON.parse(ui.evaluate("JSON.stringify(loaded)")), [7]);
});

test("live packages load details on selection; imported packages remain local", async () => {
  const ui = app();
  ui.evaluate(`
    github.packages = async () => [{ title: "Live", url: "https://github.com/users/octocat/packages/npm/package/live" }];
    github.package = async (entry) => ({ ...entry, body: "Live description" });
    jump("packages");
  `);
  await ui.settle();
  ui.click("Live");
  await ui.settle();
  assert.equal(ui.kind(), "detail");
  assert.equal(ui.evaluate("state.page.data.body"), "Live description");
  ui.evaluate(`
    profileFile.packages = [{ title: "Imported", body: "Imported description" }];
    github.package = async () => { throw new Error("Imported packages must not be fetched"); };
    jump("packages");
  `);
  await ui.settle();
  ui.click("Imported");
  assert.equal(ui.evaluate("state.page.data.body"), "Imported description");
});

test("package detail errors can be retried", async () => {
  const ui = app();
  ui.evaluate(`
    let packageAttempts = 0;
    github.packages = async () => [{ title: "Live", url: "https://github.com/users/octocat/packages/npm/package/live" }];
    github.package = async (entry) => {
      if (++packageAttempts === 1) throw new Error("Package unavailable");
      return { ...entry, body: "Recovered description" };
    };
    jump("packages");
  `);
  await ui.settle();
  ui.click("Live");
  await ui.settle();
  assert.equal(ui.evaluate("state.page.error"), "Package unavailable");
  ui.click("Retry");
  await ui.settle();
  assert.equal(ui.evaluate("state.page.data.body"), "Recovered description");
});

test("empty profile Projects screen explains anonymous visibility", () => {
  const ui = app();
  ui.evaluate(`state = { page: { kind: "projects", data: [], section: "projects" }, index: 0 }; render(false)`);
  assert.equal(
    ui.evaluate('$("#screen-body").querySelector("p")?.textContent'),
    "No public projects are listed for this profile. Private projects require authentication."
  );
});

test("repository, profile and detail screens do not render outbound GitHub links", () => {
  const ui = app();
  assert.equal(ui.hasLinks(), false);
  ui.evaluate('open("profile")');
  assert.equal(ui.hasLinks(), false);
  ui.evaluate('open("detail", { title: "Issue", body: "Details", url: "https://github.com/octocat/repo/issues/1" })');
  assert.equal(ui.hasLinks(), false);
  ui.evaluate('open("project", { title: "Project", url: "https://github.com/octocat/repo/projects/1", views: [] })');
  assert.equal(ui.hasLinks(), false);
});
