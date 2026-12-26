const icons = {
  branch: '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="6" r="2"/><path d="M6 7v10M18 8v1a7 7 0 0 1-7 7H6"/>',
  tag: '<path d="M3 4v7l9 9 9-9-9-9H5a2 2 0 0 0-2 2z"/><circle cx="8" cy="7" r="1"/>',
  home: '<path d="m3 10 9-7 9 7v10H3zM9 20v-6h6v6"/>',
  repo: '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M5 17h14M9 7h6"/>',
  board: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16m6-16v16M5 8h2m4 0h2m4 0h2"/>',
  chat: '<path d="M21 5v11h-9l-5 4v-4H3V5zM7 9h10m-10 3h7"/>',
  box: '<path d="m12 3 9 5v8l-9 5-9-5V8zM3 8l9 5 9-5m-9 5v8M7.5 5.5l9 5"/>',
  star: '<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-2.9-5.6 2.9 1.1-6.2L3 9.6l6.2-.9z"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2"/>',
  pulse: '<path d="M2 12h5l3-7 4 14 3-7h5"/>',
  code: '<path d="m8 6-6 6 6 6m8-12 6 6-6 6m-2-15-4 18"/>',
  folder: '<path d="M3 6h7l2 3h9v10H3z"/>',
  issue: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="1.5"/>',
  pull: '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="19" r="2"/><path d="M6 7v10M18 17V9a4 4 0 0 0-4-4h-3m2-2-2 2 2 2"/>',
  play: '<circle cx="12" cy="12" r="9"/><path d="m10 8 6 4-6 4z"/>',
  shield: '<path d="m12 3 8 3v5c0 5-3 8-8 10-5-2-8-5-8-10V6zM8 12l3 3 5-6"/>',
  chart: '<path d="M3 4v16h18M8 16v-4m5 4V8m5 8V5"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2"/>',
  battery: '<rect x="2" y="6" width="18" height="12" rx="2"/><path d="M23 10v4"/><rect class="battery-fill" x="5" y="9" width="0" height="6" rx=".5" fill="currentColor" stroke="none"/>',
  wifi: '<path d="M2 8a16 16 0 0 1 20 0M5 12a11 11 0 0 1 14 0M8 16a6 6 0 0 1 8 0"/><circle cx="12" cy="20" r="1" fill="currentColor" stroke="none"/>'
};

const sections = [
  ["overview", "Overview", "home", "Profile and contribution activity"],
  ["repos", "Repositories", "repo", "Code, issues, pull requests and more"],
  ["projects", "Projects", "board", "Boards, columns and cards"],
  ["discussions", "Discussions", "chat", "Conversations across repositories"],
  ["packages", "Packages", "box", "Published packages"],
  ["stars", "Stars", "star", "Starred repositories"]
];

const $ = (selector) => document.querySelector(selector);
const screen = $("#screen");
const body = $("#screen-body");
const count = new Intl.NumberFormat("en-US");
let profile;
let github;
let profileFile;
let profileConfig;
let profileTarget;
let profileMessage = "Reading profiles.json…";
let profileLoading = true;
let selectedYear = new Date().getFullYear();
let theme = "macchiato";
let stack = [];
let state = { page: { kind: "overview", section: "overview" }, index: 0 };
let items = [];
let scale = 1;
let profileSequence = 0;
let calendars = {};
let githubStatus;
let repositoryRefs = new Map();
const coffeeUrl = "https://buymeacoffee.com/georgiosnikitas";
// Screens that work without a loaded GitHub profile.
const standalone = (kind) => kind === "menu" || kind === "coffee";

function node(tag, className = "", text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function icon(name, element = node("span")) {
  element.dataset.icon = name;
  element.setAttribute("aria-hidden", "true");
  element.innerHTML = `<svg class="icon" viewBox="0 0 24 24">${icons[name]}</svg>`;
  return element;
}

document.querySelectorAll("[data-icon]").forEach((element) => icon(element.dataset.icon, element));

function selectable(className, action) {
  const button = node("button", `${className} selectable`);
  button.type = "button";
  const index = items.length;
  items.push({ button, action });
  button.addEventListener("focus", () => select(index, false));
  button.addEventListener("click", () => {
    select(index, false);
    action();
  });
  return button;
}

function row(title, hint, symbol, action, tag, accent) {
  const button = selectable("row", action);
  if (accent) button.style.setProperty("--row-accent", `var(--${accent})`);
  const glyph = node("span", "row-icon");
  glyph.append(icon(symbol));
  const copy = node("span", "row-copy");
  copy.append(node("strong", "", title));
  if (hint) copy.append(node("small", "", hint));
  button.append(glyph, copy);
  if (tag !== undefined) button.append(node("span", "row-tag", tag));
  button.append(chevron());
  return button;
}

function chevron() {
  const arrow = node("span", "chevron", "›");
  arrow.setAttribute("aria-hidden", "true");
  return arrow;
}

function rows(entries) {
  const list = node("div", "rows");
  list.append(...entries);
  body.append(list);
}

function heading(title, hint) {
  const header = node("div", "heading");
  if (hint) header.append(node("span", "hint", hint));
  header.append(node("h2", "", title));
  body.append(header);
}

function panel(...children) {
  const element = node("div", "tile detail");
  element.append(...children);
  body.append(element);
}

function unavailable(title, explanation) {
  heading(title);
  panel(node("p", "", explanation));
}

function metrics(values) {
  const strip = node("div", `metrics${values.length === 2 ? " metrics-two" : ""}`);
  for (const [value, label] of values) {
    const tile = node("div", "tile metric");
    tile.append(node("strong", "", value), node("span", "hint", label));
    strip.append(tile);
  }
  body.append(strip);
}

function open(kind, data, title) {
  stack.push({ ...state, scroll: body.scrollTop, left: body.scrollLeft });
  state = { page: { kind, data, title, section: state.page.section }, index: 0 };
  render();
}

function jump(kind, keepFocus = body.contains(document.activeElement)) {
  stack = [];
  const loaders = {
    repos: ["Repositories", () => github.repositories()],
    stars: ["Stars", () => github.stars()],
    discussions: ["Discussions", () => profileFile.discussions ? Promise.resolve(profileFile.discussions) : github.discussions()],
    projects: ["Projects", () => profileFile.projects ? Promise.resolve(profileFile.projects) : github.projects()],
    packages: ["Packages", () => profileFile.packages ? Promise.resolve(profileFile.packages) : github.packages()]
  };
  const loader = github && loaders[kind];
  state = { page: { kind, section: kind, loading: Boolean(loader), loadingTitle: loader?.[0] }, index: 0 };
  render(keepFocus);
  if (loader) load(state.page, loader[0], loader[1]);
}

function load(page, title, fetchData) {
  page.loading = true;
  delete page.error;
  page.retry = () => load(page, title, fetchData);
  page.loadingTitle = title;
  if (state.page === page) render();
  fetchData().then((data) => {
    page.data = data;
  }, (error) => {
    page.error = error.message || "Unable to load GitHub data.";
  }).finally(() => {
    page.loading = false;
    if (state.page === page) render();
  });
}

function openLoaded(kind, title, fetchData) {
  const page = { kind, title, section: state.page.section, loading: true };
  stack.push({ ...state, scroll: body.scrollTop, left: body.scrollLeft });
  state = { page, index: 0 };
  load(page, title, fetchData);
}

function back() {
  if (stack.length) {
    state = stack.pop();
    render();
  } else if (state.page.kind !== "overview") {
    jump("overview");
  }
}

function avatar() {
  const image = node("img", "avatar");
  image.src = profile.avatar_url;
  image.alt = `${profile.name || profile.login} avatar`;
  image.referrerPolicy = "no-referrer";
  return image;
}

function yearData(year) {
  const start = Date.UTC(year, 0, 1);
  const end = Date.UTC(year + 1, 0, 1);
  const day = 86400000;
  const days = (end - start) / day;
  const first = new Date(start).getUTCDay();
  const source = calendars[year]?.days || profileFile.contributions?.[year];
  if (!source) return null;
  const cells = Array.from({ length: Math.ceil((first + days) / 7) * 7 }, (_, index) => {
    const date = index - first;
    if (date < 0 || date >= days) return null;
    return source[new Date(start + date * day).toISOString().slice(0, 10)] ?? null;
  });
  return { year, cells, total: cells.reduce((sum, value) => sum + (value ?? 0), 0) };
}

function ensureCalendar(year) {
  if (!github || profileFile.contributions?.[year] || calendars[year]?.loading || calendars[year]?.days) return;
  const client = github;
  calendars[year] = { loading: true };
  client.calendar(year).then((result) => {
    if (github !== client) return;
    calendars[year] = { days: result.days, summary: result.summary };
    githubStatus = result.status;
  }, (error) => {
    if (github !== client) return;
    calendars[year] = { error: error.message };
  }).finally(() => {
    if (github === client && state.page.kind === "overview" && selectedYear === year) render();
  });
}

function heatmap({ cells }) {
  const grid = node("span", "heatmap");
  grid.setAttribute("aria-hidden", "true");
  for (const value of cells) {
    const level = value === null ? "" : `heat-${Math.min(4, Math.ceil(value / 3))}`;
    grid.append(node("i", level));
  }
  return grid;
}

function contributionTile(year) {
  const data = yearData(year);
  const tile = selectable("tile activity-card", () => open("years"));
  const top = node("span", "activity-head");
  const title = node("strong");
  if (data) title.append(node("b", "", count.format(data.total)), " contributions");
  else title.textContent = "Contributions";
  top.append(title, node("span", "year-switch", `${year} · Switch year`));
  if (!data) {
    const status = calendars[year];
    tile.append(top, node("span", "hint", status?.loading ? "Loading contribution calendar…" :
      status?.error || "No contribution calendar available."));
    return tile;
  }
  const foot = node("span", "activity-foot");
  const legend = node("span", "legend");
  legend.setAttribute("aria-hidden", "true");
  legend.append("LESS");
  for (let level = 0; level <= 4; level++) legend.append(node("i", `heat-${level}`));
  legend.append("MORE");
  foot.append(node("span", "", "JAN · MAR · MAY · JUL · SEP · NOV"), legend);
  tile.append(top, heatmap(data), foot);
  return tile;
}

function overview() {
  body.classList.add("overview");
  const card = selectable("tile profile-card", () => open("profile"));
  const copy = node("span", "profile-copy");
  const stats = node("span", "stats");
  stats.append(node("b", "", count.format(profile.followers)), "followers", node("b", "", count.format(profile.following)), "following");
  const localTime = profileFile.timeZone ? node("time", "profile-time") :
    node("span", "hint", "Time zone not set");
  copy.append(node("strong", "clamp", profile.name || profile.login), node("span", "handle clamp", `@${profile.login}`));
  const status = profileFile.status || [githubStatus?.emoji, githubStatus?.message].filter(Boolean).join(" ");
  if (status) copy.append(node("span", "clamp profile-description", status));
  if (profile.bio && profile.bio !== status) copy.append(node("span", "clamp profile-description", profile.bio));
  const location = node("span", "profile-place");
  location.append(node("span", "clamp", profile.location || "No location set"), localTime);
  copy.append(location, stats);
  card.append(avatar(), copy, chevron());
  body.append(card, contributionTile(selectedYear), row("Contribution activity", `${selectedYear} · Recent public events`, "pulse",
    () => openLoaded("activity", "Contribution activity", () => github.activity(selectedYear)), undefined, "teal"));
  updateProfileTime(new Date());
}

function profileDetail() {
  body.classList.add("profile-share");
  const card = node("div", "tile share-card");
  const identity = node("div", "share-identity");
  const profileUrl = `https://github.com/${profile.login}`;
  const name = profile.name?.trim();
  const title = node("h2");
  identity.append(avatar());
  if (name && name.toLowerCase() !== profile.login.toLowerCase()) {
    title.textContent = name;
    identity.append(title, node("span", "handle", `@${profile.login}`));
  } else {
    title.textContent = `@${profile.login}`;
    identity.append(title);
  }
  identity.append(node("span", "share-hint", "Scan to open on GitHub"));
  card.append(identity, qrCode(profileUrl));
  body.append(card);
}

function qrCode(url) {
  if (typeof qrcode !== "function") return node("p", "hint", "QR encoder missing. Run npm ci and reload.");
  const qr = qrcode(0, "M");
  qr.addData(url);
  qr.make();
  const cellSize = Math.floor(148 / (qr.getModuleCount() + 8));
  const graphic = node("span", "profile-qr");
  graphic.role = "img";
  graphic.setAttribute("aria-label", `QR code for ${url}`);
  graphic.innerHTML = qr.createSvgTag({ cellSize, margin: cellSize * 4 });
  return graphic;
}

function coffeeCup() {
  const cup = node("img");
  cup.src = "bmc-logo.svg";
  cup.alt = "Buy Me a Coffee logo";
  return cup;
}

function coffee() {
  body.classList.add("coffee-share");
  const card = node("div", "tile share-card coffee-card");
  const pitch = node("div", "share-identity");
  const logo = node("span", "coffee-logo");
  logo.append(coffeeCup());
  pitch.append(
    logo,
    node("h2", "", "Buy Me a Coffee"),
    node("p", "coffee-pitch", "Tuftgit is brewed on late nights and strong coffee. Enjoying it? Fuel the next commit.")
  );
  card.append(pitch, qrCode(coffeeUrl));
  body.append(card);
}

function repoList(repositories) {
  heading("Repositories", `${repositories.length} REPOSITORIES`);
  if (!repositories.length) panel(node("p", "", "No repositories returned."));
  rows(repositories.map((repo) => row(repo.name, [repo.language, repo.description].filter(Boolean).join(" · "), "repo",
    () => open("repo", repo), `★ ${repo.stars}`, "peach")));
}

function selectedRef(repo) {
  return repositoryRefs.get(`${repo.owner}/${repo.name}`) ||
    (repo.defaultBranch ? { kind: "branch", name: repo.defaultBranch } : undefined);
}

function refLabel(ref) {
  return ref ? `${ref.kind === "branch" ? "Branch" : "Tag"} · ${ref.name}` : "Default branch";
}

function refMenu(repo) {
  heading("Branches & tags", repo.name);
  panel(node("p", "meta", `Current: ${refLabel(selectedRef(repo))}`));
  rows([
    row("Branches", "Browse repository branches", "branch", () =>
      openLoaded("refs", "Branches", async () => ({ repo, kind: "branch", refs: await github.branches(repo) }))),
    row("Tags", "Browse repository tags", "tag", () =>
      openLoaded("refs", "Tags", async () => ({ repo, kind: "tag", refs: await github.tags(repo) })))
  ]);
}

function refList({ repo, kind, refs }) {
  heading(kind === "branch" ? "Branches" : "Tags", repo.name);
  if (!refs.length) {
    panel(node("p", "", kind === "branch" ? "No branches returned." : "No tags returned."));
    return;
  }
  const current = selectedRef(repo);
  rows(refs.map((ref) => {
    const selected = current?.kind === ref.kind && current.name === ref.name;
    const isDefault = ref.kind === "branch" && ref.name === repo.defaultBranch;
    return row(ref.name, isDefault ? "Default branch" : kind === "branch" ? "Branch" : "Tag",
      kind === "branch" ? "branch" : "tag", () => {
        repositoryRefs.set(`${repo.owner}/${repo.name}`, ref);
        openLoaded("folder", repo.name, async () =>
          ({ repo, path: "", ref, files: await github.folder(repo, "", ref) }));
      }, selected ? "SELECTED" : isDefault ? "DEFAULT" : undefined);
  }));
}

function loadMoreCommits(data) {
  if (data.moreLoading) return;
  data.moreLoading = true;
  delete data.moreError;
  state.scroll = body.scrollTop;
  state.left = body.scrollLeft;
  render();
  github.commits(data.repo, data.ref, data.page + 1).then(({ commits, hasMore }) => {
    data.commits.push(...commits);
    data.page++;
    data.hasMore = hasMore;
  }, (error) => {
    data.moreError = error.message || "Unable to load more commits.";
  }).finally(() => {
    data.moreLoading = false;
    if (state.page.kind === "commits" && state.page.data === data) {
      state.scroll = body.scrollTop;
      state.left = body.scrollLeft;
      render();
    }
  });
}

function commitHistory(data) {
  const { repo, ref, commits: entries } = data;
  heading("Commits", `${repo.name} · ${refLabel(ref)}`);
  if (!entries.length && !data.hasMore) {
    panel(node("p", "", "No commits returned."));
    return;
  }
  const commitRows = entries.map((entry) => row(entry.title, entry.meta, "code", () =>
    openLoaded("commit", "Commit", async () => ({ repo, commit: await github.commit(repo, entry.sha) }))));
  if (data.hasMore || data.moreError) {
    commitRows.push(row(data.moreLoading ? "Loading older commits" :
      data.moreError ? "Retry loading older commits" : "Load older commits",
    data.moreError || `Show more of this ${ref.kind}'s history`, "branch", () => loadMoreCommits(data)));
  }
  rows(commitRows);
}

function commitDetail({ repo, commit }) {
  heading("Commit", `${repo.name} · ${commit.sha.slice(0, 7)}`);
  panel(node("p", "", commit.message), node("p", "meta", `${commit.author} · ${commit.date}`));
  if (!commit.files.length) {
    panel(node("p", "", "No changed files returned."));
    return;
  }
  rows(commit.files.map((file) => row(file.filename,
    `${file.status} · +${file.additions} / -${file.deletions}`, "code",
    () => open("diff", { ...file, repo, sha: commit.sha }))));
}

function fileDiff(file) {
  heading(file.filename, `${file.sha.slice(0, 7)} · ${file.status}`);
  panel(node("p", "meta", `+${file.additions} additions · -${file.deletions} deletions`));
  if (!file.patch) {
    panel(node("p", "", "GitHub did not provide a text diff for this file."));
    return;
  }
  const pre = node("pre", "tile code diff");
  for (const line of file.patch.split(/\r?\n/)) {
    const kind = line.startsWith("+++") || line.startsWith("---") ? "diff-meta" :
      line.startsWith("+") ? "diff-add" : line.startsWith("-") ? "diff-remove" :
        line.startsWith("@@") ? "diff-hunk" : "";
    const lineElement = node("span", `code-line ${kind}`);
    lineElement.append(node("code", "", line));
    pre.append(lineElement);
  }
  body.append(pre);
}

function repository(repo) {
  heading(repo.name, repo.owner);
  panel(node("p", "", repo.description || "No description provided."));
  metrics([[count.format(repo.stars), "Stars"], [repo.language || "Not specified", "Language"]]);
  const supplemental = profileFile.repositories?.[`${repo.owner}/${repo.name}`];
  const accountData = (key, title) => {
    if (supplemental?.[key]) open(key === "projects" ? "project-list" : "records", supplemental[key], title);
    else if (key === "security") open("security", repo, title);
    else openLoaded(key === "projects" ? "project-list" : "records", title, () => github[key](repo));
  };
  const links = [
    ["Code", `Files & folders · ${refLabel(selectedRef(repo))}`, "code", () => browseFolder(repo)],
    ["Branches & tags", refLabel(selectedRef(repo)), "branch", () => open("ref-menu", repo)],
    ["Commits", `History · ${refLabel(selectedRef(repo))}`, "code", () => {
      const ref = selectedRef(repo);
      openLoaded("commits", "Commits", async () => ({ repo, ref, page: 1, ...await github.commits(repo, ref) }));
    }],
    ["Issues", "Open and closed tickets", "issue", () => openLoaded("records", "Issues", () => github.issues(repo))],
    ["Pull requests", "Open, closed and merged changes", "pull", () =>
      openLoaded("records", "Pull requests", () => github.pullRequests(repo))],
    ["Discussions", "Topics and replies", "chat", () => accountData("discussions", "Discussions")],
    ["Actions", "Workflow runs and checks", "play", () => openLoaded("records", "Actions", async () =>
      (await github.actions(repo)).map((entry) => ({ ...entry, repository: repo })))],
    ["Projects", "Boards and cards", "board", () => accountData("projects", "Projects")],
    ["Security & quality", "Alerts and findings", "shield", () => accountData("security", "Security & quality")],
    ["Insights", "Repository statistics", "chart", () => openLoaded("insights", "Insights", () => github.insights(repo))]
  ];
  rows(links.map(([title, hint, symbol, action]) => row(title, hint, symbol, action)));
}

function browseFolder(repo, path = "", ref = selectedRef(repo)) {
  openLoaded("folder", path.split("/").at(-1) || repo.name, async () =>
    ({ repo, path, ref, files: await github.folder(repo, path, ref) }));
}

function folder({ repo, path, ref, files }) {
  heading(path.split("/").at(-1) || repo.name, [repo.name, refLabel(ref), path, "CODE"].filter(Boolean).join(" / "));
  const entries = files.map((file) => row(file.name, file.type === "dir" ? "Folder" : `${count.format(file.size)} bytes`,
    file.type === "dir" ? "folder" : "code", () => {
      if (file.type === "dir") browseFolder(repo, file.path, ref);
      else openLoaded("file", file.name, () => github.file(repo, file, ref));
    }, undefined, file.type === "dir" ? "peach" : "blue"));
  if (!files.length) panel(node("p", "", "No files or folders returned."));
  rows(entries);
}

function sourceFile(file) {
  heading(file.name, `${file.path} / ${file.language}`);
  const pre = node("pre", "tile code");
  const tokens = file.language === "Markdown" ? /(?<string>`[^`]+`)|(?<keyword>^#{1,6}\s.*$)/g :
    /(?<comment>#.*|\/\/.*)|(?<string>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`)|\b(?<keyword>def|from|import|return|if|True|False|export|function|const)\b|\b\d+\b/g;
  for (const [index, line] of file.lines.entries()) {
    const lineNumber = node("span", "line-number", String(index + 1));
    lineNumber.setAttribute("aria-hidden", "true");
    const code = node("code");
    let offset = 0;
    for (const token of line.matchAll(tokens)) {
      const { comment, string, keyword } = token.groups;
      const type = comment ? "comment" : string ? "string" : keyword ? "keyword" : "number";
      code.append(line.slice(offset, token.index), node("span", `tok-${type}`, token[0]));
      offset = token.index + token[0].length;
    }
    code.append(line.slice(offset));
    const lineElement = node("span", "code-line");
    lineElement.append(lineNumber, code);
    pre.append(lineElement);
  }
  body.append(pre);
}

function recordList(title, entries, symbol = "issue") {
  heading(title, `${entries.length} ${entries.length === 1 ? "ENTRY" : "ENTRIES"}`);
  if (title === "Contribution activity") {
    const summary = calendars[selectedYear]?.summary;
    if (summary) {
      panel(node("h3", "", `${selectedYear} contribution overview`),
        node("p", "meta", `${count.format(summary.commits)} commits · ${count.format(summary.issues)} issues · ${count.format(summary.pullRequests)} pull requests · ${count.format(summary.reviews)} reviews`));
    }
    panel(node("p", "meta", "GitHub only returns recent public events; this is not a full history."));
  }
  if (title === "Discussions" && state.page.kind === "discussions") panel(node("p", "meta", "Discussions created by this profile."));
  if (!entries.length) panel(node("p", "", "No entries returned."));
  else rows(entries.map((entry) => row(entry.title, entry.meta, symbol, () => {
    if (entry.repository) openLoaded("detail", entry.title, async () => ({ ...entry, checks: await github.actionChecks(entry.repository, entry) }));
    else if (state.page.title === "Issues" && entry.issueRef) {
      openLoaded("detail", entry.title, async () => ({ ...entry, ...await github.issueDetails(entry.issueRef) }));
    }
    else if (state.page.kind === "packages" && !profileFile.packages) {
      openLoaded("detail", entry.title, () => github.package(entry));
    } else if (state.page.kind === "discussions" && entry.discussionId) {
      openLoaded("detail", entry.title, async () => ({
        ...entry, comments: await github.discussionComments(entry.discussionId)
      }));
    } else if (state.page.kind === "column" && entry.task) {
      openLoaded("detail", entry.title, async () => ({ ...entry, ...await github.taskDetails(entry.task) }));
    }
    else if (entry.activityCommit) {
      open("detail", entry);
      loadActivityCommit(state.page, github);
    } else open("detail", entry);
  }, entry.badge,
    entry.badge === "Failed" ? "red" : "teal")));
}

function loadActivityCommit(page, client) {
  page.commitLoading = true;
  delete page.commitError;
  if (state.page === page) render();
  client.activityCommit(page.data.activityCommit).then((message) => {
    page.commitMessage = message;
  }, (error) => {
    page.commitError = error.message || "Unable to load the commit message.";
  }).finally(() => {
    page.commitLoading = false;
    if (state.page === page) {
      state.scroll = body.scrollTop;
      state.left = body.scrollLeft;
      render();
    }
  });
}

function recordDetail(entry) {
  heading(entry.title, entry.meta);
  const content = [node("p", "", entry.body || "No description provided.")];
  if (entry.badge) {
    const status = entry.badge.toLowerCase().replace(/[^a-z]+/g, "-");
    content.unshift(node("span", `pill status-${status}`, entry.badge));
  }
  if (entry.note) content.push(node("p", "meta", entry.note));
  panel(...content);
  if (Array.isArray(entry.comments)) {
    const commentCount = (comments) =>
      comments.reduce((total, comment) => total + 1 + commentCount(comment.replies || []), 0);
    panel(node("h3", "", `Comments (${commentCount(entry.comments)})`));
    if (!entry.comments.length) panel(node("p", "meta", "No comments yet."));
    else {
      const renderComment = (comment, depth = 0) => {
        const detail = node("div", `tile detail discussion-comment${depth ? " discussion-reply" : ""}`);
        detail.append(node("h3", "", comment.meta), node("p", "", comment.body || "No comment text."));
        for (const reply of comment.replies || []) detail.append(renderComment(reply, depth + 1));
        return detail;
      };
      for (const comment of entry.comments) body.append(renderComment(comment));
    }
  }
  if (entry.issueDetails) {
    const section = (title, values, empty, format = (value) => value) => {
      const entries = values?.length ? values.map((value) => node("p", "meta", format(value))) :
        [node("p", "meta", empty)];
      panel(node("h3", "", title), ...entries);
    };
    section("Assignees", entry.assignees, "Unassigned", (login) => `@${login}`);
    section("Labels", entry.labels, "No labels");
    section("Type", entry.type ? [entry.type] : [], "Not specified");
    section("Projects", entry.projects, entry.projectError ? `Could not load projects: ${entry.projectError}` : "No projects");
    section("Milestone", entry.milestone ? [entry.milestone] : [], "No milestone");
    section("Relationships", entry.relationships, "No linked issues",
      (item) => `${item.title} · ${item.meta}`);
    section("Development", entry.development, "No linked pull requests or commits",
      (item) => `${item.title} · ${item.meta}`);
    section("Participants", entry.participants, "No participants", (login) => `@${login}`);
  }
  if (state.page.commitLoading) panel(node("p", "meta", "Loading latest commit message…"));
  if (state.page.commitMessage) panel(node("h3", "", "Latest commit"), node("p", "", state.page.commitMessage));
  if (state.page.commitError) {
    panel(node("p", "", `Could not load latest commit: ${state.page.commitError}`));
    rows([row("Retry", "Load the commit message again", "pulse", () => loadActivityCommit(state.page, github))]);
  }
  if (entry.checks) panel(node("h3", "", "Workflow checks"), ...entry.checks.map((check) => node("p", "meta", check)));
}

function projectList(projects, emptyMessage = "No projects returned.") {
  heading("Projects", `${projects.length} ${projects.length === 1 ? "PROJECT" : "PROJECTS"}`);
  if (!projects.length) panel(node("p", "", emptyMessage));
  else rows(projects.map((project) => row(project.title, project.meta, "board", () => {
    if (project.views) open("project", project);
    else openLoaded("project", project.title, () => github.project(project));
  })));
}

function projectDetail(project) {
  heading(project.title, "PROJECT / VIEWS");
  if (!project.views.length) panel(node("p", "", "No views returned."));
  else rows(project.views.map((view) => row(view.title, view.meta || `${view.columns.length} columns`, "board", () => open("board", view))));
}

function boardView(board) {
  heading(board.title, "BOARD / COLUMNS");
  if (board.meta) panel(node("p", "meta", board.meta));
  const accents = ["purple", "peach", "green"];
  rows(board.columns.map((column, index) => {
    const lane = row(column.title, column.cards.map((card) => card.title).join(" · "), "board",
      () => open("column", column), column.cards.length, accents[index % accents.length]);
    lane.classList.add("board-lane");
    return lane;
  }));
}

function insights(data) {
  heading("Insights", "REPOSITORY");
  metrics(data.metrics);
  const list = node("div", "rows insight-rows");
  for (const entry of data.entries) list.append(row(entry.title, entry.meta, "chart", () => open("detail", entry)));
  body.append(list);
}

function menu() {
  heading("MENU");
  rows([
    ...sections.map(([key, title, symbol, hint]) => row(title, hint, symbol, () => jump(key))),
    row("Switch theme", theme === "macchiato" ? "Move to Latte" : "Move to Macchiato", "sun",
      () => setTheme(theme === "macchiato" ? "latte" : "macchiato")),
    row("Select profile", profile ? `Browsing @${profile.login}` : "Choose a configured profile", "user",
      () => open("profiles")),
    coffeeRow()
  ]);
}

function coffeeRow() {
  const button = row("Buy Me a Coffee", "Support Tuftgit", "star", () => open("coffee"));
  button.children[0].replaceChildren(coffeeCup());
  return button;
}

function profilePicker() {
  heading("Select profile");
  if (profileLoading || !profileConfig || profileMessage) panel(node("p", "", profileMessage));
  if (profileConfig) {
    rows(profileConfig.profiles.map((entry) => row(`@${entry.username}`,
      entry === profileConfig.defaultProfile ? "Default on startup" : "", "user",
      () => loadProfile(entry), entry === profileFile ? "SELECTED" : undefined)));
  } else if (!profileLoading) {
    rows([row("Retry", "Read profiles.json again", "pulse", loadProfiles)]);
  }
}

function connectionPanel(error = false) {
  const panel = node("div", `connection-panel${error ? " connection-error" : ""}`);
  panel.setAttribute("role", "status");

  const visual = node("span", "connection-visual");
  visual.setAttribute("aria-hidden", "true");
  const track = node("span", "connection-track");
  const packet = node("span", "connection-packet");
  const source = node("span", "connection-node connection-source");
  source.append(icon("user"));
  const destination = node("span", "connection-node connection-destination");
  destination.append(icon("branch"));
  visual.append(track, packet, source, destination);

  const copy = node("span", "connection-copy");
  copy.append(
    node("strong", "", error ? "Connection paused" : (profileTarget ? `@${profileTarget}` : "Preparing your profile")),
    node("span", "", error ? profileMessage :
      (profileTarget ? "Fetching your profile and setting up Tuftgit." : "Reading your configured GitHub profiles."))
  );
  const progress = node("span", "connection-progress");
  progress.append(node("i"), node("i"), node("i"));
  copy.append(progress);
  panel.append(visual, copy);
  return panel;
}

function render(keepFocus = body.contains(document.activeElement)) {
  // Screen controls own their focus; direct screen interactions follow the selection.
  body.replaceChildren();
  body.classList.remove("overview", "profile-share", "coffee-share");
  items = [];
  const { kind, section, data, title } = state.page;
  const sectionName = sections.find(([key]) => key === section)?.[1];
  $("#screen-location").textContent = kind === "menu" ? "Menu" : kind === "coffee" ? "Coffee" : kind === "profiles" ? "Profiles" : kind === "profile" ? "Profile" : sectionName;
  if (state.page.loading) {
    heading(state.page.loadingTitle);
    panel(node("p", "", "Loading from GitHub…"));
  } else if (state.page.error) {
    heading(state.page.loadingTitle);
    panel(node("p", "", state.page.error));
    rows([row("Retry", "Request this page again", "pulse", state.page.retry)]);
  } else if (kind === "profiles") {
    profilePicker();
  } else if (!profile && !standalone(kind)) {
    const failed = !profileLoading;
    heading(failed ? "Connection interrupted" : "Connecting to GitHub", profileTarget ? `@${profileTarget}` : "PROFILE SETUP");
    body.append(connectionPanel(failed));
    if (failed) {
      rows([
        row(profileConfig ? "Retry connection" : "Reload profiles", profileConfig ? "Try GitHub again" : "Read profiles.json again",
          "pulse", profileConfig ? () => loadProfile(profileConfig.defaultProfile) : loadProfiles),
        row("Select profile", profileConfig ? "Choose another configured account" : "Retry profile setup",
          "user", () => open("profiles"))
      ]);
    }
  } else switch (kind) {
    case "overview": overview(); break;
    case "profile": profileDetail(); break;
    case "years": {
      heading("Switch contribution year");
      const current = new Date().getFullYear();
      const firstYear = new Date(profile.created_at).getUTCFullYear();
      const years = Array.from({ length: Math.max(1, current - firstYear + 1) }, (_, index) => current - index);
      rows(years.map((year) => {
        const annual = yearData(year);
        return row(String(year), annual ? `${count.format(annual.total)} contributions` : "Load calendar", "chart", () => {
          selectedYear = year;
          ensureCalendar(year);
          back();
        }, year === selectedYear ? "SELECTED" : undefined);
      }));
      break;
    }
    case "activity": recordList("Contribution activity", data, "pulse"); break;
    case "repos": repoList(data); break;
    case "repo": repository(data); break;
    case "ref-menu": refMenu(data); break;
    case "refs": refList(data); break;
    case "commits": commitHistory(data); break;
    case "commit": commitDetail(data); break;
    case "diff": fileDiff(data); break;
    case "folder": folder(data); break;
    case "file": sourceFile(data); break;
    case "discussions":
    case "packages":
    case "projects":
      if (kind === "projects") {
        projectList(data, "No public projects are listed for this profile. Private projects require authentication.");
      }
      else recordList(sectionName, data, kind === "packages" ? "box" : "chat");
      break;
    case "stars": recordList("Stars", data, "star"); break;
    case "records": recordList(title, data ?? [], title === "Discussions" ? "chat" : title === "Actions" ? "play" : title === "Security & quality" ? "shield" : "issue"); break;
    case "detail": recordDetail(data); break;
    case "project-list": projectList(data); break;
    case "project": projectDetail(data); break;
    case "board": boardView(data); break;
    case "column": recordList(data.title, data.cards, "board"); break;
    case "insights": insights(data); break;
    case "security":
      heading("Security & quality", "REPOSITORY ALERTS");
      rows([
        ["Dependabot", "dependabot"],
        ["Code scanning", "code"],
        ["Secret scanning", "secrets"]
      ].map(([label, category]) => row(label, "Requires access to alerts", "shield",
        () => openLoaded("records", label, () => github.security(data, category)))));
      break;
    case "menu": menu(); break;
    case "coffee": coffee(); break;
    case "unavailable": unavailable(title, data.explanation); break;
    default: throw new Error(`Unknown screen: ${kind}`);
  }
  body.scrollTop = state.scroll ?? 0;
  body.scrollLeft = state.left ?? 0;
  body.tabIndex = items.length ? -1 : 0;
  body.setAttribute("aria-label", body.querySelector("h2")?.textContent ?? sectionName);
  $("#a-label").textContent = items.length ? "Open" : "—";
  $("#c-label").textContent = kind === "menu" ? "-" : "Menu";
  if (keepFocus && !items.length) body.focus({ preventScroll: true });
  select(state.index, keepFocus);
  announce();
}

function select(index, moveFocus) {
  if (!items.length) return;
  state.index = Math.min(Math.max(0, index), items.length - 1);
  items.forEach(({ button }, position) => {
    button.dataset.selected = String(position === state.index);
    button.tabIndex = position === state.index ? 0 : -1;
  });
  if (moveFocus) items[state.index].button.focus({ preventScroll: true });
}

function announce() {
  const title = body.getAttribute("aria-label");
  const selected = items[state.index]?.button;
  $("#announcement").textContent = selected ? `${title}. ${selected.querySelector("strong")?.textContent ?? selected.textContent}. ${state.index + 1} of ${items.length}.` : title;
}

function control(key) {
  if (key === "a") items[state.index]?.action();
  else if (key === "b") back();
  else if (key === "c") {
    if (state.page.kind !== "menu") open("menu");
  } else {
    const direction = key === "up" ? -1 : 1;
    if (!items.length) {
      body.scrollTop += direction * 28;
      return;
    }
    const maxScroll = body.scrollHeight - body.clientHeight;
    if (direction < 0 && state.index === 0 && body.scrollTop > 0) {
      body.scrollTop = Math.max(0, body.scrollTop - 28);
      announce();
      return;
    }
    if (direction > 0 && state.index === items.length - 1 && body.scrollTop < maxScroll) {
      body.scrollTop = Math.min(maxScroll, body.scrollTop + 28);
      announce();
      return;
    }
    const nextIndex = Math.min(Math.max(state.index + direction, 0), items.length - 1);
    const viewport = body.getBoundingClientRect();
    const target = items[nextIndex].button.getBoundingClientRect();
    const current = items[state.index].button.getBoundingClientRect();
    const top = target.top - viewport.top;
    const bottom = target.bottom - viewport.top;
    const height = viewport.bottom - viewport.top;
    const fullyVisible = top >= 0 && bottom <= height;
    const onScreen = direction > 0 ? current.top < viewport.bottom : current.bottom > viewport.top;
    const near = direction > 0 ? top < height + 28 : bottom > -28;
    if (fullyVisible) {
      select(nextIndex, body.contains(document.activeElement));
    } else if (direction < 0 && state.index === 0) {
      select(0, body.contains(document.activeElement));
    } else if (onScreen && near) {
      // The next item is cut off at the edge or starts within one scroll step of it:
      // select it and scroll just enough to show it, so each press moves one item.
      const shift = direction > 0 ? Math.ceil(Math.max(0, Math.min(bottom - height, top)))
        : -Math.ceil(-Math.min(0, Math.max(top, bottom - height)));
      body.scrollTop = Math.min(Math.max(0, body.scrollTop + shift), maxScroll);
      select(nextIndex, body.contains(document.activeElement));
    } else {
      body.scrollTop += direction * 28;
    }
    announce();
  }
}

function setTheme(next) {
  theme = next;
  document.documentElement.dataset.theme = theme;
  if (state.page.kind === "menu") {
    state.scroll = body.scrollTop;
    render();
  }
}

function validateProfile(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Use a JSON object.");
  if (typeof value.username !== "string" || !/^[a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?$/i.test(value.username.trim())) {
    throw new Error("Enter a GitHub username without @.");
  }
  value.username = value.username.trim();
  if (value.timeZone !== undefined) {
    if (typeof value.timeZone !== "string" || !value.timeZone.trim()) throw new Error("timeZone must be a valid time zone.");
    try {
      new Intl.DateTimeFormat("en-US", { timeZone: value.timeZone });
    } catch (error) {
      if (!(error instanceof RangeError)) throw error;
      throw new Error("Use a valid time zone, such as Europe/Athens.");
    }
  }
  if (value.status !== undefined && (typeof value.status !== "string" || value.status.length > 240)) {
    throw new Error("status must be text of at most 240 characters.");
  }
  validateExport(value);
  return value;
}

function readProfiles(config) {
  if (!Array.isArray(config?.profiles) || !config.profiles.length) {
    throw new Error("profiles.json must contain a non-empty profiles list.");
  }
  const profiles = config.profiles.map(validateProfile);
  const byUsername = new Map(profiles.map((entry) => [entry.username.toLowerCase(), entry]));
  if (byUsername.size !== profiles.length) throw new Error("Each GitHub username must appear only once.");
  const defaultProfile = typeof config.defaultProfile === "string" &&
    byUsername.get(config.defaultProfile.trim().toLowerCase());
  if (!defaultProfile) throw new Error("defaultProfile must match a username in the profiles list.");
  return { profiles, defaultProfile };
}

function validateExport(value) {
  const object = (entry) => entry && typeof entry === "object" && !Array.isArray(entry);
  const list = (items, validate, key) => {
    if (items === undefined) return;
    if (!Array.isArray(items) || items.some((item) => !validate(item))) throw new Error(`Invalid ${key} export.`);
  };
  if (value.contributions !== undefined) {
    if (!object(value.contributions)) throw new Error("contributions must map years to daily counts.");
    for (const [year, days] of Object.entries(value.contributions)) {
      if (!/^\d{4}$/.test(year) || !object(days) || !Object.keys(days).length) throw new Error("Invalid contribution year.");
      for (const [day, hits] of Object.entries(days)) {
        const time = Date.parse(day);
        if (!day.startsWith(`${year}-`) || !Number.isFinite(time) || new Date(time).toISOString().slice(0, 10) !== day ||
            !Number.isSafeInteger(hits) || hits < 0) throw new Error("Invalid contribution date or count.");
      }
    }
  }
  const entry = (item) => object(item) && typeof item.title === "string" && item.title.trim() &&
    ["meta", "body", "badge", "note"].every((key) => item[key] === undefined || typeof item[key] === "string") &&
    (item.url === undefined || (typeof item.url === "string" && /^https:\/\/github\.com\//.test(item.url)));
  const project = (item) => entry(item) && Array.isArray(item.views) && item.views.every((view) =>
    entry(view) && Array.isArray(view.columns) && view.columns.every((column) =>
      entry(column) && Array.isArray(column.cards) && column.cards.every(entry)));
  list(value.projects, project, "projects");
  list(value.discussions, entry, "discussions");
  list(value.packages, entry, "packages");
  if (value.repositories !== undefined) {
    if (!object(value.repositories)) throw new Error("repositories must map owner/name to repository exports.");
    for (const data of Object.values(value.repositories)) {
      if (!object(data)) throw new Error("Invalid repository export.");
      list(data.projects, project, "repository projects");
      list(data.discussions, entry, "repository discussions");
      list(data.security, entry, "repository security");
    }
  }
}

function setProfileStatus(message = "", loading = false) {
  profileMessage = message;
  profileLoading = loading;
  $("#profile-status").textContent = message;
  $("#browsing-profile").textContent = profile
    ? `Browsing @${profile.login}`
    : profileTarget ? `Browsing @${profileTarget}` : "Loading profile…";
  if (state.page.kind === "profiles" || (!profile && !standalone(state.page.kind))) render();
}

async function loadProfiles() {
  profileTarget = undefined;
  setProfileStatus("Reading profiles.json…", true);
  try {
    if (window.location.protocol === "file:") throw new Error("Open Tuftgit at http://127.0.0.1:4317/ after running npm start.");
    const response = await fetch("profiles.json");
    if (!response.ok) throw new Error(`Could not read profiles.json (HTTP ${response.status}).`);
    profileConfig = readProfiles(await response.json());
  } catch (error) {
    setProfileStatus(error instanceof SyntaxError ? "profiles.json is not valid JSON." : error.message);
    return;
  }
  await loadProfile(profileConfig.defaultProfile);
}

async function loadProfile(entry) {
  const sequence = ++profileSequence;
  profileTarget = entry.username;
  setProfileStatus(`Connecting to GitHub for @${entry.username}…`, true);
  const client = githubClient(entry.username);
  let identity;
  try {
    identity = await client.profile();
  } catch (error) {
    if (sequence === profileSequence) setProfileStatus(`Could not load @${entry.username}: ${error.message}`);
    return;
  }
  if (sequence !== profileSequence) return;
  profile = identity;
  github = client;
  profileFile = entry;
  calendars = {};
  githubStatus = undefined;
  repositoryRefs = new Map();
  selectedYear = new Date().getFullYear();
  ensureCalendar(selectedYear);
  jump("overview");
  setProfileStatus();
}

for (const button of document.querySelectorAll("[data-control]")) button.addEventListener("click", () => control(button.dataset.control));
document.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey || event.target.matches("input, textarea, select, [contenteditable]")) return;
  const bindings = { a: "a", b: "b", c: "c", Enter: "a", Escape: "b", ArrowUp: "up", ArrowDown: "down" };
  const pressed = event.key.length === 1 ? event.key.toLowerCase() : event.key;
  const key = Object.hasOwn(bindings, pressed) ? bindings[pressed] : undefined;
  if (!key || (event.key === "Enter" && event.target !== document.body && !body.contains(event.target))) return;
  if (event.repeat && ["a", "b", "c"].includes(key)) return;
  event.preventDefault();
  control(key);
});

const viewport = $(".viewport");
new ResizeObserver(([entry]) => {
  scale = entry.contentRect.width / 320;
  screen.style.transform = `scale(${scale})`;
}).observe(viewport);
const clock = $("#device-clock");
const clockFormat = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
function updateClock() {
  const now = new Date();
  clock.dateTime = clockFormat.format(now);
  clock.textContent = clock.dateTime;
  clock.setAttribute("aria-label", `Local time: ${clock.dateTime}`);
  updateProfileTime(now);
  setTimeout(updateClock, 60000 - now.getTime() % 60000);
}

function updateProfileTime(now) {
  const profileTime = $(".profile-time");
  if (profileTime) {
    const formatter = new Intl.DateTimeFormat("en-US", {
      timeZone: profileFile.timeZone,
      hour: "numeric",
      minute: "2-digit",
      timeZoneName: "short"
    });
    profileTime.dateTime = now.toISOString();
    profileTime.textContent = `${formatter.format(now)} · Local time`;
  }
}
const wifi = $(".wifi");
function updateConnection() {
  const message = navigator.onLine ? "Browser online; Wi-Fi strength unavailable" : "Browser offline";
  wifi.dataset.online = String(navigator.onLine);
  wifi.title = message;
  wifi.setAttribute("aria-label", message);
}
window.addEventListener("online", updateConnection);
window.addEventListener("offline", updateConnection);
updateConnection();
const battery = $(".battery");
battery.title = "Battery level unavailable in this browser";
if (typeof navigator.getBattery === "function") {
  navigator.getBattery().then((status) => {
    function updateBattery() {
      const level = Math.round(status.level * 100);
      $("#battery-level").textContent = `${level}%`;
      $(".battery-fill").setAttribute("width", String(status.level * 12));
      battery.title = `Browser device battery: ${level}%`;
      battery.setAttribute("aria-label", battery.title);
    }
    status.addEventListener("levelchange", updateBattery);
    updateBattery();
  }, (error) => console.warn("Browser battery level is unavailable:", error.message));
}
updateClock();
const startup = loadProfiles();
