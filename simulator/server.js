const http = require("node:http");
const { execFile } = require("node:child_process");
const { readFile } = require("node:fs/promises");
const path = require("node:path");

const port = 4317;
const origin = `http://127.0.0.1:${port}`;
const files = new Map([
  ["/", ["index.html", "text/html; charset=utf-8"]],
  ["/index.html", ["index.html", "text/html; charset=utf-8"]],
  ["/tuftgit.css", ["tuftgit.css", "text/css; charset=utf-8"]],
  ["/tuftgit.js", ["tuftgit.js", "text/javascript; charset=utf-8"]],
  ["/bmc-logo.svg", ["bmc-logo.svg", "image/svg+xml"]],
  ["/github-data.js", ["github-data.js", "text/javascript; charset=utf-8"]],
  ["/profiles.json", ["profiles.json", "application/json; charset=utf-8"]],
  ["/node_modules/qrcode-generator/dist/qrcode.js", ["node_modules/qrcode-generator/dist/qrcode.js", "text/javascript; charset=utf-8"]]
]);

const queries = {
  calendar: `query($login:String!, $from:DateTime!, $to:DateTime!) {
    user(login:$login) { status { message emoji } contributionsCollection(from:$from, to:$to) {
      totalCommitContributions totalIssueContributions totalPullRequestContributions totalPullRequestReviewContributions
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
    } }
  }`,
  discussions: `query($login:String!, $cursor:String) {
    user(login:$login) { repositoryDiscussions(first:100, after:$cursor, orderBy:{field:UPDATED_AT,direction:DESC}) {
      pageInfo { hasNextPage endCursor } nodes { id title bodyText url number createdAt
        author { login } category { name } comments { totalCount } repository { nameWithOwner } }
    } }
  }`,
  repoDiscussions: `query($login:String!, $repo:String!, $cursor:String) {
    repository(owner:$login,name:$repo) { discussions(first:100,after:$cursor,orderBy:{field:UPDATED_AT,direction:DESC}) {
      pageInfo { hasNextPage endCursor } nodes { id title bodyText url number createdAt
        author { login } category { name } comments { totalCount } repository { nameWithOwner } }
    } }
  }`,
  repoPullRequests: `query($login:String!, $repo:String!, $cursor:String) {
    repository(owner:$login,name:$repo) { pullRequests(first:100,after:$cursor,orderBy:{field:CREATED_AT,direction:DESC}) {
      pageInfo { hasNextPage endCursor } nodes { title number author { login } createdAt
        state isDraft mergedAt body url headRefName baseRefName }
    } }
  }`,
  discussionComments: `query($id:ID!, $cursor:String) {
    node(id:$id) { ... on Discussion { comments(first:100,after:$cursor) {
      pageInfo { hasNextPage endCursor } nodes {
        id body createdAt author { login }
        replies(first:100) { totalCount pageInfo { hasNextPage endCursor } nodes {
          id body createdAt author { login } replies { totalCount }
        } }
      }
    } } }
  }`,
  discussionReplies: `query($id:ID!, $cursor:String) {
    node(id:$id) { ... on DiscussionComment { replies(first:100,after:$cursor) {
      totalCount pageInfo { hasNextPage endCursor } nodes {
        id body createdAt author { login } replies { totalCount }
      }
    } } }
  }`,
  projects: `query($login:String!, $cursor:String) {
    user(login:$login) { projectsV2(first:100,after:$cursor) {
      pageInfo { hasNextPage endCursor } nodes { id title url shortDescription closed }
    } }
  }`,
  repoProjects: `query($login:String!, $repo:String!, $cursor:String) {
    repository(owner:$login,name:$repo) { projectsV2(first:100,after:$cursor) {
      pageInfo { hasNextPage endCursor } nodes { id title url shortDescription closed }
    } }
  }`,
  projectViews: `query($id:ID!, $cursor:String) {
    node(id:$id) { ... on ProjectV2 {
      views(first:100,after:$cursor) { pageInfo { hasNextPage endCursor } nodes { name layout filter
        groupByFields(first:1) { nodes { ... on ProjectV2SingleSelectField { name options { name } } } }
      } }
    } }
  }`,
  projectItems: `query($id:ID!, $cursor:String, $filter:String) {
    node(id:$id) { ... on ProjectV2 {
      items(first:100,after:$cursor,query:$filter) { pageInfo { hasNextPage endCursor } nodes {
        isArchived content {
          ... on Issue { title bodyText url }
          ... on PullRequest { title bodyText url }
          ... on DraftIssue { title body }
        }
        fieldValues(first:100) { pageInfo { hasNextPage } nodes {
          ... on ProjectV2ItemFieldSingleSelectValue { name field { ... on ProjectV2SingleSelectField { name } } }
        } }
      } }
    } }
  }`,
  repoTask: `query($login:String!, $repo:String!, $number:Int!, $cursor:String) {
    repository(owner:$login,name:$repo) { issueOrPullRequest(number:$number) {
      ... on Issue { bodyText comments(first:100,after:$cursor) {
        pageInfo { hasNextPage endCursor } nodes { id bodyText createdAt author { login } }
      } }
      ... on PullRequest { bodyText comments(first:100,after:$cursor) {
        pageInfo { hasNextPage endCursor } nodes { id bodyText createdAt author { login } }
      } }
    } }
  }`,
  repoIssueProjects: `query($login:String!, $repo:String!, $number:Int!, $cursor:String) {
    repository(owner:$login,name:$repo) { issue(number:$number) {
      projectItems(first:100,after:$cursor) {
        pageInfo { hasNextPage endCursor } nodes { project { title url } }
      }
    } }
  }`
};

function gh(args) {
  return new Promise((resolve, reject) => {
    execFile("gh", args, { timeout: 60000, maxBuffer: 8 * 1024 * 1024 }, (error, stdout, stderr) => {
      if (error) {
        let message = stderr.trim() || `GitHub CLI failed: ${error.message}`;
        if (message.includes("'read:project'")) message = "GitHub CLI needs read:project access. Run: gh auth refresh -h github.com -s read:project";
        reject(new Error(message));
        return;
      }
      try {
        const result = JSON.parse(stdout);
        if (result.errors?.length) throw new Error(result.errors.map((item) => item.message).join("; "));
        resolve(result);
      } catch (parseError) {
        reject(parseError);
      }
    });
  });
}

async function githubGet(url) {
  const requested = url.searchParams.get("path");
  if (!requested || !requested.startsWith("/") || requested.startsWith("//")) throw new Error("Invalid GitHub path.");
  const target = new URL(requested, "https://api.github.com");
  const userPath = /^\/users\/[A-Za-z0-9-]+(?:\/(?:repos|starred|events\/public))?$/;
  const repoPath = /^\/repos\/[A-Za-z0-9-]+\/[A-Za-z0-9_.-]+(?:\/(?:contents(?:\/.*)?|branches|tags|issues(?:\/[1-9]\d{0,8}(?:\/(?:comments|timeline))?)?|pulls|actions\/runs(?:\/\d+\/jobs)?|languages|commits(?:\/[a-fA-F0-9]{40})?))?$/;
  if (target.origin !== "https://api.github.com" || !(target.pathname === "/user" ||
      target.pathname === "/user/repos" || userPath.test(target.pathname) || repoPath.test(target.pathname))) {
    throw new Error("Unsupported GitHub path.");
  }
  const allowed = new Set(["sort", "per_page", "page", "state", "affiliation", "visibility"]);
  for (const [key, value] of target.searchParams) {
    if (key === "sha" && target.pathname.endsWith("/commits") && value &&
        value.length <= 255 && !/[\x00-\x1f\x7f]/.test(value)) continue;
    if (key === "ref" && /\/contents(?:\/|$)/.test(target.pathname) &&
        /^refs\/(?:heads|tags)\/[^\x00-\x1f\x7f]+$/.test(value) && value.length <= 1024) continue;
    if (!allowed.has(key) || !/^[A-Za-z0-9_,.-]+$/.test(value)) throw new Error("Unsupported GitHub query.");
  }
  return gh(["api", "--method", "GET", `${target.pathname.slice(1)}${target.search}`]);
}

function validName(value) {
  return typeof value === "string" && /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$/.test(value);
}

async function api(url) {
  const operation = url.searchParams.get("operation");
  if (!Object.hasOwn(queries, operation)) throw new Error("Unknown operation.");
  const args = ["api", "graphql", "-f", `query=${queries[operation]}`];
  if (operation === "projectViews" || operation === "projectItems" ||
      operation === "discussionComments" || operation === "discussionReplies") {
    const id = url.searchParams.get("id");
    if (!id || id.length > 200 || !/^[A-Za-z0-9_+/=-]+$/.test(id)) {
      throw new Error(operation.startsWith("discussion") ? "Invalid discussion ID." : "Invalid project ID.");
    }
    args.push("-f", `id=${id}`);
  } else {
    const login = url.searchParams.get("login");
    if (!validName(login)) throw new Error("Invalid GitHub username.");
    args.push("-f", `login=${login}`);
  }
  if (operation === "projectItems" && url.searchParams.has("filter")) {
    const filter = url.searchParams.get("filter");
    if (filter.length > 8192) throw new Error("Project view filter is too long.");
    args.push("-f", `filter=${filter}`);
  }
  if (operation.startsWith("repo")) {
    const repo = url.searchParams.get("repo");
    if (!repo || !/^[A-Za-z0-9_.-]{1,100}$/.test(repo) || repo === "." || repo === "..") throw new Error("Invalid repository name.");
    args.push("-f", `repo=${repo}`);
  }
  if (operation === "repoTask" || operation === "repoIssueProjects") {
    const number = url.searchParams.get("number");
    if (!/^[1-9][0-9]{0,8}$/.test(number)) throw new Error("Invalid issue or pull request number.");
    args.push("-F", `number=${number}`);
  }
  if (operation === "calendar") {
    const year = Number(url.searchParams.get("year"));
    if (!Number.isInteger(year) || year < 2008 || year > new Date().getUTCFullYear()) throw new Error("Invalid contribution year.");
    args.push("-f", `from=${year}-01-01T00:00:00Z`, "-f", `to=${year}-12-31T23:59:59Z`);
  } else {
    const cursor = url.searchParams.get("cursor");
    if (cursor) {
      if (cursor.length > 500 || !/^[A-Za-z0-9_+/=-]+$/.test(cursor)) throw new Error("Invalid cursor.");
      args.push("-f", `cursor=${cursor}`);
    }
  }
  return gh(args);
}

async function rest(url) {
  const login = url.searchParams.get("login");
  const repo = url.searchParams.get("repo");
  const kind = url.searchParams.get("kind");
  const page = Number(url.searchParams.get("page") || 1);
  if (!validName(login) || !Number.isInteger(page) || page < 1 || page > 100) throw new Error("Invalid request.");
  if (!repo || !/^[A-Za-z0-9_.-]{1,100}$/.test(repo) || repo === "." || repo === "..") throw new Error("Invalid repository name.");
  const routes = { dependabot: "dependabot/alerts", code: "code-scanning/alerts", secrets: "secret-scanning/alerts" };
  if (!Object.hasOwn(routes, kind)) throw new Error("Unknown security category.");
  const endpoint = `repos/${encodeURIComponent(login)}/${encodeURIComponent(repo)}/${routes[kind]}?per_page=100`;
  const result = kind === "dependabot" ?
    await gh(["api", "--method", "GET", endpoint, "--paginate", "--slurp"]) :
    await gh(["api", "--method", "GET", `${endpoint}&page=${page}`]);
  if (kind === "dependabot" && (!Array.isArray(result) || !result.every(Array.isArray))) {
    throw new Error("Unexpected GitHub paginated response.");
  }
  const data = kind === "dependabot" ? result.flat() : result;
  if (!Array.isArray(data)) throw new Error("Unexpected GitHub response.");
  if (kind === "dependabot" && data.length > 10000) throw new Error("GitHub returned more than 10,000 entries.");
  return data.map((item) => ({
    number: item.number, state: item.state, html_url: item.html_url, created_at: item.created_at,
    title: kind === "dependabot" ? item.security_advisory?.summary :
      kind === "code" ? item.rule?.description : item.secret_type_display_name,
    description: kind === "dependabot" ? item.security_advisory?.description :
      kind === "code" ? item.most_recent_instance?.message?.text : undefined,
    severity: kind === "dependabot" ? item.security_advisory?.severity : item.rule?.security_severity_level
  }));
}

function decodeHtml(value) {
  const entities = { amp: "&", lt: "<", gt: ">", quot: "\"", apos: "'", "#39": "'" };
  return value.replace(/&(#x[\da-f]+|#\d+|amp|lt|gt|quot|apos|#39);/gi, (match, entity) => {
    if (entity[0] !== "#") return entities[entity.toLowerCase()] ?? match;
    const hex = entity[1].toLowerCase() === "x";
    const code = Number.parseInt(entity.slice(hex ? 2 : 1), hex ? 16 : 10);
    return Number.isFinite(code) && code <= 0x10ffff ? String.fromCodePoint(code) : match;
  });
}

function anchorEntries(html) {
  const entries = [];
  for (const match of html.matchAll(/<a\b[^>]*href=(?:"([^"]+)"|'([^']+)')[^>]*>([\s\S]*?)<\/a>/gi)) {
    const href = decodeHtml(match[1] ?? match[2]);
    const label = decodeHtml(match[3].replace(/<[^>]*>/g, " ").replace(/\s+/g, " ")).trim();
    entries.push({ href, label });
  }
  return entries;
}

async function publicGitHubPage(path, accept = "text/html") {
  const target = new URL(path, "https://github.com");
  if (target.origin !== "https://github.com") throw new Error("Unsupported GitHub public page.");
  const response = await fetch(target, {
    headers: { Accept: accept },
    signal: AbortSignal.timeout(20000)
  });
  const finalUrl = new URL(response.url || target);
  if (finalUrl.origin !== "https://github.com") throw new Error("GitHub redirected outside its public site.");
  if (!response.ok) throw new Error(`GitHub public page returned HTTP ${response.status}.`);
  return accept === "application/json" ? response.json() : response.text();
}

async function publicProjects(login) {
  const html = await publicGitHubPage(`/${encodeURIComponent(login)}?tab=projects`);
  const projects = new Map();
  for (const { href, label } of anchorEntries(html)) {
    const target = new URL(href, "https://github.com");
    const match = target.pathname.match(/^\/users\/([A-Za-z0-9-]+)\/projects\/(\d+)(?:\/views\/\d+)?\/?$/);
    if (!match || match[1].toLowerCase() !== login.toLowerCase() || !label) continue;
    const number = Number(match[2]);
    if (!projects.has(number)) projects.set(number, {
      title: label, meta: "Public project", url: `https://github.com/users/${match[1]}/projects/${number}`
    });
  }
  return [...projects.values()];
}

async function publicRepoProjects(login, repo) {
  const projects = new Map();
  const cursorText = (value) => Number.isSafeInteger(value) && value >= 0 ? String(value) :
    typeof value === "string" && value.length > 0 && value.length <= 500 ? value : undefined;
  for (const state of ["open", "closed"]) {
    const positions = new Set();
    let cursor;
    let sortCursor;
    for (let pages = 0; ; pages++) {
      if (pages === 100) throw new Error("This repository lists more public projects than Tuftgit can load.");
      const params = new URLSearchParams({ query: `is:${state}` });
      if (cursor !== undefined) params.set("cursor", cursor);
      if (sortCursor !== undefined) params.set("sort_query_cursor", sortCursor);
      const page = await publicGitHubPage(
        `/${encodeURIComponent(login)}/${encodeURIComponent(repo)}/projects?${params}`, "application/json");
      if (!Array.isArray(page.projects)) throw new Error("GitHub returned invalid repository project data.");
      for (const project of page.projects) {
        const match = typeof project.url === "string" &&
          project.url.match(/^\/((?:users|orgs)\/[A-Za-z0-9-]+\/projects\/\d+)\/?$/);
        if (!match || project.public !== true || typeof project.title !== "string" || !project.title.trim()) continue;
        const url = `https://github.com/${match[1]}`;
        if (!projects.has(url)) projects.set(url, {
          title: project.title.trim(),
          meta: `Public project · ${state === "closed" ? "Closed" : "Open"}`,
          ...(typeof project.shortDescription === "string" && project.shortDescription ?
            { body: project.shortDescription } : {}),
          url
        });
      }
      if (!page.hasNextPage) break;
      cursor = cursorText(page.cursor);
      sortCursor = page.sortQueryCursor == null ? undefined : cursorText(page.sortQueryCursor);
      const position = `${cursor}\n${sortCursor}`;
      if (cursor === undefined || (page.sortQueryCursor != null && sortCursor === undefined) || positions.has(position)) {
        throw new Error("GitHub returned an invalid repository project cursor.");
      }
      positions.add(position);
    }
  }
  return [...projects.values()];
}

async function publicPackages(login) {
  const html = await publicGitHubPage(`/${encodeURIComponent(login)}?tab=packages`);
  const packages = new Map();
  for (const { href, label } of anchorEntries(html)) {
    const target = new URL(href, "https://github.com");
    const match = target.pathname.match(/^\/users\/([A-Za-z0-9-]+)\/packages\/(npm|maven|rubygems|docker|nuget|container)\/package\/(.+)$/i);
    if (!match || match[1].toLowerCase() !== login.toLowerCase()) continue;
    const name = decodeURIComponent(match[3]);
    const key = `${match[2].toLowerCase()}/${name.toLowerCase()}`;
    if (!packages.has(key)) packages.set(key, {
      title: label || name,
      meta: `${match[2].toLowerCase()} · Public`,
      note: "Public package",
      url: `https://github.com${target.pathname}`
    });
  }
  return [...packages.values()];
}

async function publicPackage(login, value) {
  let target;
  try {
    target = new URL(value);
  } catch {
    throw new Error("Invalid GitHub package URL.");
  }
  const match = target.pathname.match(/^\/users\/([A-Za-z0-9-]+)\/packages\/(npm|maven|rubygems|docker|nuget|container)\/package\/([^/]+(?:\/[^/]+)*)$/i);
  if (target.origin !== "https://github.com" || target.username || target.password || target.search || target.hash ||
      !match || match[1].toLowerCase() !== login.toLowerCase()) {
    throw new Error("Invalid GitHub package URL.");
  }
  // Rebuild the path from encoded parts so the request cannot leave this user's package pages.
  let name;
  try {
    name = match[3].split("/").map((part) => encodeURIComponent(decodeURIComponent(part))).join("/");
  } catch {
    throw new Error("Invalid GitHub package URL.");
  }
  const html = await publicGitHubPage(
    `/users/${encodeURIComponent(match[1])}/packages/${encodeURIComponent(match[2])}/package/${name}`);
  const description = html.match(/<\/h1>\s*<\/div>\s*<\/div>\s*<div\b[^>]*>\s*<div\s+class=["']col-12["']\s*>\s*<p(?:\s[^>]*)?>([\s\S]*?)<\/p>\s*<\/div>\s*<\/div>/i);
  if (!description) throw new Error("GitHub returned an unrecognized package detail page.");
  return { body: decodeHtml(description[1].replace(/<[^>]*>/g, " ").replace(/\s+/g, " ")).trim() };
}

function projectScript(html, id) {
  const escapedId = id.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = html.match(new RegExp(`<script\\b[^>]*id="${escapedId}"[^>]*>([\\s\\S]*?)</script>`, "i"));
  if (!match) throw new Error(`GitHub did not include public project data (${id}).`);
  try {
    return JSON.parse(match[1]);
  } catch {
    throw new Error(`GitHub returned invalid public project data (${id}).`);
  }
}

function appendUniqueItems(items, seen, additions) {
  for (const item of additions) {
    const key = item.id ?? item.contentId;
    if (key === undefined || seen.has(key)) continue;
    seen.add(key);
    items.push(item);
  }
}

async function completeProjectItems(projectId, payload) {
  const grouped = Array.isArray(payload.groupedItems);
  const initialGroups = grouped ? payload.groupedItems : [payload];
  if ((!grouped && !initialGroups.length) || initialGroups.some((group) =>
    !Array.isArray(group.nodes) || !group.pageInfo)) {
    throw new Error("GitHub returned invalid project board data.");
  }

  const items = [];
  const seen = new Set();
  const cursors = new Set();
  for (const group of initialGroups) {
    appendUniqueItems(items, seen, group.nodes);
    if (group.pageInfo.hasNextPage) {
      if (!group.pageInfo.endCursor) throw new Error("GitHub returned an invalid project cursor.");
      cursors.add(group.pageInfo.endCursor);
    }
  }

  for (const startCursor of cursors) {
    let cursor = startCursor;
    let pages = 0;
    while (cursor) {
      if (pages >= 100) throw new Error("This public project view exceeds GitHub's 10,000-item limit.");
      if (!/^[A-Za-z0-9_+/=-]{1,500}$/.test(cursor)) throw new Error("GitHub returned an invalid project cursor.");
      const next = await publicGitHubPage(
        `/memexes/${projectId}/paginated_items?after=${encodeURIComponent(cursor)}`, "application/json");
      if (!Array.isArray(next.nodes) || !next.pageInfo) throw new Error("GitHub returned invalid paginated project data.");
      appendUniqueItems(items, seen, next.nodes);
      cursor = next.pageInfo.hasNextPage ? next.pageInfo.endCursor : undefined;
      if (next.pageInfo.hasNextPage && !cursor) throw new Error("GitHub returned an invalid project cursor.");
      pages++;
    }
  }

  const count = payload.totalCount?.value;
  if (!payload.totalCount?.isApproximate && Number.isSafeInteger(count) && count !== items.length) {
    throw new Error("GitHub returned an incomplete public project view.");
  }
  return items;
}

function projectView(view, columns, payload, items) {
  const groupedData = Array.isArray(payload.groupedItems) ? payload.groups?.nodes ?? [] : [];
  const groupingId = view.groupBy?.[0];
  const firstGroupOption = groupedData[0]?.groupMetadata?.id;
  const groupingField = columns.find((column) => column.databaseId === groupingId) ??
    columns.find((column) => column.settings?.options?.some((option) => option.id === firstGroupOption));
  const options = groupingField?.settings?.options ?? [];
  const lanes = options.map((option) => ({ title: option.name, cards: [] }));
  for (const group of groupedData) {
    if (!lanes.some((lane) => lane.title === group.groupValue)) {
      lanes.push({ title: group.groupValue || "No value", cards: [] });
    }
  }
  const ungrouped = { title: groupingField ? "No value" : "All items", cards: [] };

  for (const item of items) {
    const titleValue = item.memexProjectColumnValues?.find((value) =>
      value.memexProjectColumnId === "Title")?.value;
    const title = titleValue?.title?.raw;
    if (typeof title !== "string" || !title.trim()) continue;
    const groupValue = groupingField && item.memexProjectColumnValues?.find((value) =>
      value.memexProjectColumnId === groupingField.id)?.value;
    const groupName = options.find((option) => option.id === groupValue?.id)?.name;
    const lane = lanes.find((candidate) => candidate.title === groupName) ?? ungrouped;
    const itemUrl = [item.content?.url, titleValue.url].find((value) =>
      typeof value === "string" && value.startsWith("https://github.com/"));
    lane.cards.push({
      title,
      ...(item.state ? { meta: item.state } : {}),
      ...(itemUrl ? { url: itemUrl } : {})
    });
  }
  if (ungrouped.cards.length || !lanes.length) lanes.push(ungrouped);
  return {
    title: view.name,
    meta: `${String(view.layout ?? "table").replace("_layout", "").toLowerCase()} · ${view.filter ? "View filter applied" : "Unfiltered"}`,
    columns: lanes
  };
}

async function publicProject(url) {
  let projectUrl;
  try {
    projectUrl = new URL(url);
  } catch {
    throw new Error("Invalid public project URL.");
  }
  if (projectUrl.origin !== "https://github.com" ||
      !/^\/(?:users|orgs)\/[A-Za-z0-9-]+\/projects\/\d+\/?$/.test(projectUrl.pathname)) {
    throw new Error("Unsupported public project URL.");
  }
  const basePath = projectUrl.pathname.replace(/\/$/, "");
  const firstPage = await publicGitHubPage(`${basePath}/views/1`);
  const project = projectScript(firstPage, "memex-data");
  if (project.public !== true) throw new Error("This project is not publicly available.");
  const views = projectScript(firstPage, "memex-views");
  if (!Array.isArray(views)) throw new Error("GitHub returned invalid project views.");
  const renderedViews = [];

  for (const view of views) {
    if (!Number.isSafeInteger(view.number) || view.number < 1) throw new Error("GitHub returned an invalid project view.");
    const html = view.number === 1 ? firstPage :
      await publicGitHubPage(`${basePath}/views/${view.number}`);
    const pageProject = projectScript(html, "memex-data");
    if (pageProject.id !== project.id || pageProject.public !== true) {
      throw new Error("GitHub returned a different or non-public project view.");
    }
    const columns = projectScript(html, "memex-columns-data");
    const payload = projectScript(html, "memex-paginated-items-data");
    if (!Array.isArray(columns)) throw new Error("GitHub returned invalid project board columns.");
    const items = await completeProjectItems(project.id, payload);
    renderedViews.push(projectView(view, columns, payload, items));
  }

  return {
    title: project.title,
    meta: "Public project",
    body: project.shortDescription || project.description || "",
    url: `https://github.com${basePath}`,
    views: renderedViews
  };
}

async function publicData(url) {
  const kind = url.searchParams.get("kind");
  if (kind === "project") return publicProject(url.searchParams.get("url"));
  const login = url.searchParams.get("login");
  if (!validName(login)) throw new Error("Invalid GitHub username.");
  if (kind === "projects") return publicProjects(login);
  if (kind === "repoProjects") {
    const repo = url.searchParams.get("repo");
    if (!repo || !/^[A-Za-z0-9_.-]{1,100}$/.test(repo) || repo === "." || repo === "..") throw new Error("Invalid repository name.");
    return publicRepoProjects(login, repo);
  }
  if (kind === "packages") return publicPackages(login);
  if (kind === "package") return publicPackage(login, url.searchParams.get("url"));
  throw new Error("Unknown public GitHub data type.");
}

const server = http.createServer(async (req, res) => {
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Cache-Control", "no-store");
  if (req.headers.host !== `127.0.0.1:${port}` ||
      (req.headers.origin && req.headers.origin !== origin) ||
      req.headers["sec-fetch-site"] === "cross-site") {
    res.writeHead(403).end("Forbidden");
    return;
  }
  if (req.method !== "GET") {
    res.writeHead(405, { Allow: "GET" }).end("Method not allowed");
    return;
  }
  const url = new URL(req.url, origin);
  try {
    if (url.pathname === "/api/graphql" || url.pathname === "/api/rest" || url.pathname === "/api/github" ||
        url.pathname === "/api/public") {
      const result = await (url.pathname === "/api/graphql" ? api(url) :
        url.pathname === "/api/rest" ? rest(url) : url.pathname === "/api/github" ? githubGet(url) : publicData(url));
      res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" }).end(JSON.stringify(result));
    } else if (files.has(url.pathname)) {
      const [filename, type] = files.get(url.pathname);
      const content = await readFile(path.join(__dirname, filename));
      res.writeHead(200, { "Content-Type": type }).end(content);
    } else {
      res.writeHead(404).end("Not found");
    }
  } catch (error) {
    res.writeHead(502, { "Content-Type": "application/json; charset=utf-8" }).end(JSON.stringify({ error: error.message }));
  }
});

server.listen(port, "127.0.0.1", () => console.log(`Tuftgit: ${origin}`));
