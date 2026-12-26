function githubClient(username) {
  const cache = new Map();
  const account = `/users/${encodeURIComponent(username)}`;

  async function local(path, params) {
    if (location.origin !== "http://127.0.0.1:4317") {
      throw new Error("Start Tuftgit with npm start and open http://127.0.0.1:4317 for live data.");
    }
    const response = await fetch(`/api/${path}?${new URLSearchParams(params)}`);
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || `Local Tuftgit server returned HTTP ${response.status}.`);
    return result;
  }

  async function graph(operation, params = {}) {
    const result = await local("graphql", { operation, login: username, ...params });
    if (result.errors?.length) throw new Error(result.errors.map((error) => error.message).join("; "));
    return result.data;
  }

  async function publicData(params) {
    return local("public", params);
  }

  async function graphList(operation, params, getConnection) {
    const nodes = [];
    let cursor;
    do {
      const data = await graph(operation, { ...params, ...(cursor ? { cursor } : {}) });
      const connection = getConnection(data);
      if (!connection) throw new Error("GitHub did not return this resource or access was denied.");
      nodes.push(...connection.nodes);
      cursor = connection.pageInfo.hasNextPage ? connection.pageInfo.endCursor : undefined;
      if (connection.pageInfo.hasNextPage && !cursor) throw new Error("GitHub returned an invalid pagination cursor.");
    } while (cursor);
    return nodes;
  }

  async function restList(params) {
    if (params.kind === "dependabot") return local("rest", { login: username, ...params });
    const entries = [];
    let page = 1;
    let batch;
    do {
      batch = await local("rest", { login: username, ...params, page: String(page++) });
      entries.push(...batch);
      if (page > 100 && batch.length === 100) throw new Error("GitHub returned more than 10,000 entries.");
    } while (batch.length === 100);
    return entries;
  }

  async function get(path) {
    if (!cache.has(path)) {
      cache.set(path, (async () => {
        if (location.origin === "http://127.0.0.1:4317") return local("github", { path });
        const response = await fetch(`https://api.github.com${path}`, {
          headers: { Accept: "application/vnd.github+json" }
        });
        if (!response.ok) {
          if (response.status === 403 && response.headers.get("x-ratelimit-remaining") === "0") {
            throw new Error("GitHub's public API rate limit was reached. Try again later.");
          }
          throw new Error(`GitHub returned HTTP ${response.status}.`);
        }
        return response.json();
      })());
    }
    try {
      return await cache.get(path);
    } catch (error) {
      cache.delete(path);
      throw error;
    }
  }

  async function getPages(path, extract = (value) => value) {
    const entries = [];
    let page = 1;
    let batch;
    do {
      batch = extract(await get(`${path}${path.includes("?") ? "&" : "?"}per_page=100&page=${page++}`));
      entries.push(...batch);
    } while (batch.length === 100);
    return entries;
  }

  const repoPath = ({ owner, name }) => `/repos/${encodeURIComponent(owner)}/${encodeURIComponent(name)}`;
  const repo = (item) => ({
    name: item.name, owner: item.owner.login, language: item.language, stars: item.stargazers_count,
    description: item.description, url: item.html_url, defaultBranch: item.default_branch
  });
  const contentsPath = (repository, path, ref) => {
    const base = `${repoPath(repository)}/contents/${path.split("/").map(encodeURIComponent).join("/")}`;
    if (!ref) return base;
    const qualified = `refs/${ref.kind === "branch" ? "heads" : "tags"}/${ref.name}`;
    return `${base}?${new URLSearchParams({ ref: qualified })}`;
  };
  const date = (value) => value ? new Date(value).toISOString().slice(0, 10) : "";
  const discussion = (item) => ({
    discussionId: item.id,
    title: item.title,
    meta: `${item.repository.nameWithOwner} · #${item.number} · @${item.author?.login ?? "ghost"} · ${date(item.createdAt)}`,
    body: item.bodyText, note: `${item.category.name} · ${item.comments.totalCount} comments`, url: item.url
  });
  const project = (item) => ({
    id: item.id, title: item.title, meta: item.closed ? "Closed" : "Open",
    body: item.shortDescription, url: item.url
  });
  const withTask = (card) => {
    const match = /^https:\/\/github\.com\/([A-Za-z0-9-]+)\/([A-Za-z0-9_.-]+)\/(?:issues|pull)\/([1-9]\d{0,8})$/.exec(card.url);
    return match ? { ...card, task: { owner: match[1], name: match[2], number: Number(match[3]) } } : card;
  };
  async function publicIssueProjects(owner, name, number) {
    const projects = await publicData({ kind: "repoProjects", login: owner, repo: name });
    const issueUrl = `https://github.com/${owner}/${name}/issues/${number}`.toLowerCase();
    const matches = [];
    for (const entry of projects) {
      const project = await publicData({ kind: "project", url: entry.url });
      if (project.views.some((view) => view.columns.some((column) =>
        column.cards.some((card) => card.url?.replace(/\/$/, "").toLowerCase() === issueUrl))) &&
          !matches.includes(entry.title)) {
        matches.push(entry.title);
      }
    }
    return matches;
  }
  const activity = (event) => {
    const payload = event.payload;
    const [owner, name] = event.repo.name.split("/");
    const repoUrl = `https://github.com/${encodeURIComponent(owner)}/${encodeURIComponent(name)}`;
    const hash = (value) => typeof value === "string" && /^[a-f0-9]{40}$/i.test(value);
    const subject = payload.issue || payload.pull_request;
    const titles = {
      PushEvent: "Pushed commits", CreateEvent: "Created a branch or tag", DeleteEvent: "Deleted a branch or tag",
      ReleaseEvent: "Published a release", WatchEvent: "Starred a repository", ForkEvent: "Forked a repository",
      PublicEvent: "Made a repository public"
    };
    const lines = [];
    if (payload.action) lines.push(`Action: ${payload.action}`);
    if (payload.ref) lines.push(`${payload.ref_type === "tag" ? "Tag" : "Branch"}: ${payload.ref.replace(/^refs\/heads\//, "")}`);
    else if (payload.ref_type) lines.push(`Reference type: ${payload.ref_type}`);
    if (event.actor?.login) lines.push(`Actor: @${event.actor.login}`);
    if (event.created_at) lines.push(`When: ${event.created_at}`);
    if (hash(payload.head)) lines.push(`Head commit: ${payload.head.slice(0, 12)}`);
    if (hash(payload.before) && !/^0+$/.test(payload.before)) lines.push(`Previous commit: ${payload.before.slice(0, 12)}`);
    const description = payload.comment?.body || payload.release?.body || subject?.body || payload.description;
    if (typeof description === "string" && description.trim()) lines.push(description.trim());
    if (Array.isArray(payload.commits)) {
      const messages = payload.commits.filter((commit) => typeof commit.message === "string" && commit.message.trim())
        .map((commit) => commit.message.trim());
      if (messages.length) lines.push(`Commits:\n${messages.join("\n\n")}`);
    }
    if (!lines.length) lines.push(`Event: ${event.type}`);
    const target = payload.comment?.html_url || payload.release?.html_url || subject?.html_url;
    let url = typeof target === "string" && /^https:\/\/github\.com\//.test(target) ? target : repoUrl;
    if (event.type === "PushEvent" && hash(payload.head)) {
      url = hash(payload.before) && !/^0+$/.test(payload.before) ?
        `${repoUrl}/compare/${payload.before}...${payload.head}` : `${repoUrl}/commit/${payload.head}`;
    }
    return {
      title: subject?.title ?? payload.release?.name ?? titles[event.type] ?? event.type.replace(/Event$/, ""),
      meta: `${event.repo.name} · ${date(event.created_at)}`,
      body: lines.join("\n"), url,
      ...(event.type === "PushEvent" && hash(payload.head) ?
        { activityCommit: { owner, name, sha: payload.head } } : {})
    };
  };

  return {
    profile: () => get(account),
    calendar: async (year) => {
      const data = await graph("calendar", { year: String(year) });
      if (!data.user) throw new Error("GitHub did not return this profile.");
      const collection = data.user.contributionsCollection;
      return {
        days: Object.fromEntries(collection.contributionCalendar.weeks
          .flatMap((week) => week.contributionDays.map((day) => [day.date, day.contributionCount]))),
        status: data.user.status,
        summary: {
          commits: collection.totalCommitContributions,
          issues: collection.totalIssueContributions,
          pullRequests: collection.totalPullRequestContributions,
          reviews: collection.totalPullRequestReviewContributions
        }
      };
    },
    discussions: async (repository) => (await graphList(repository ? "repoDiscussions" : "discussions",
      repository ? { login: repository.owner, repo: repository.name } : {},
      (data) => repository ? data.repository?.discussions : data.user?.repositoryDiscussions)).map(discussion),
    discussionComments: async (id) => {
      const comments = await graphList("discussionComments", { id }, (data) => data.node?.comments);
      async function completeThread(comment) {
        let connection = comment.replies;
        const replies = [];
        if (connection?.pageInfo) {
          replies.push(...connection.nodes);
        } else if (connection?.totalCount) {
          connection = (await graph("discussionReplies", { id: comment.id })).node?.replies;
          if (!connection) throw new Error("GitHub did not return this discussion reply thread or access was denied.");
          replies.push(...connection.nodes);
        }
        let cursor = connection?.pageInfo?.hasNextPage ? connection.pageInfo.endCursor : undefined;
        if (connection?.pageInfo?.hasNextPage && !cursor) {
          throw new Error("GitHub returned an invalid discussion reply cursor.");
        }
        while (cursor) {
          connection = (await graph("discussionReplies", { id: comment.id, cursor })).node?.replies;
          if (!connection) throw new Error("GitHub did not return this discussion reply thread or access was denied.");
          replies.push(...connection.nodes);
          cursor = connection.pageInfo.hasNextPage ? connection.pageInfo.endCursor : undefined;
          if (connection.pageInfo.hasNextPage && !cursor) {
            throw new Error("GitHub returned an invalid discussion reply cursor.");
          }
        }
        const completedReplies = [];
        for (const reply of replies) completedReplies.push(await completeThread(reply));
        return {
          meta: `@${comment.author?.login ?? "ghost"} · ${date(comment.createdAt)}`,
          body: comment.body,
          replies: completedReplies
        };
      }
      const completed = [];
      for (const comment of comments) completed.push(await completeThread(comment));
      return completed;
    },
    projects: async (repository) => {
      if (!repository) return publicData({ kind: "projects", login: username });
      try {
        return (await graphList("repoProjects", { login: repository.owner, repo: repository.name },
          (data) => data.repository?.projectsV2)).map(project);
      } catch (error) {
        if (!/read:project/.test(error.message)) throw error;
        try {
          return await publicData({ kind: "repoProjects", login: repository.owner, repo: repository.name });
        } catch {
          throw error;
        }
      }
    },
    project: async (entry) => {
      if (!entry.id) {
        const result = await publicData({ kind: "project", url: entry.url });
        return { ...result, views: result.views.map((view) => ({
          ...view, columns: view.columns.map((column) => ({ ...column, cards: column.cards.map(withTask) }))
        })) };
      }
      const views = await graphList("projectViews", { id: entry.id }, (data) => data.node?.views);
      const rendered = [];
      for (const view of views) {
        const items = await graphList("projectItems",
          { id: entry.id, ...(view.filter ? { filter: view.filter } : {}) }, (data) => {
            if (!data.node) return null;
            for (const item of data.node.items.nodes) {
              if (item.fieldValues.pageInfo.hasNextPage) throw new Error("A project item has more than 100 fields; Tuftgit cannot group it accurately.");
            }
            return data.node.items;
          });
        const field = view.groupByFields.nodes[0];
        const columns = (field?.options || []).map((option) => ({ title: option.name, cards: [] }));
        const ungrouped = { title: field?.name ? "No value" : "All items", cards: [] };
        for (const item of items.filter((item) => !item.isArchived && item.content)) {
          const value = item.fieldValues.nodes.find((value) => value.field?.name === field?.name)?.name;
          const column = columns.find((candidate) => candidate.title === value) || ungrouped;
          column.cards.push(withTask({ title: item.content.title, body: item.content.bodyText || item.content.body, url: item.content.url }));
        }
        if (ungrouped.cards.length || !columns.length) columns.push(ungrouped);
        rendered.push({
          title: view.name,
          meta: `${view.layout.replace("_LAYOUT", "").toLowerCase()} · ${view.filter ? "View filter applied" : "Unfiltered"} · GitHub sorting not applied${field?.name ? ` · grouped by ${field.name}` : view.groupByFields.nodes.length ? " · grouping unavailable" : ""}`,
          columns
        });
      }
      return { ...entry, views: rendered };
    },
    taskDetails: async ({ owner, name, number }) => {
      let body;
      const comments = await graphList("repoTask", { login: owner, repo: name, number }, (data) => {
        const task = data.repository?.issueOrPullRequest;
        body = task?.bodyText;
        return task?.comments;
      });
      return {
        body,
        comments: comments.map((comment) => ({
          meta: `@${comment.author?.login ?? "ghost"} · ${date(comment.createdAt)}`,
          body: comment.bodyText,
          replies: []
        }))
      };
    },
    issueDetails: async ({ owner, name, number }) => {
      const path = `${repoPath({ owner, name })}/issues/${number}`;
      const [issue, comments, timeline] = await Promise.all([
        get(path),
        getPages(`${path}/comments`),
        getPages(`${path}/timeline`)
      ]);
      if (!issue || typeof issue !== "object" || issue.number !== number) {
        throw new Error("GitHub did not return this issue.");
      }

      let projects = [];
      let projectError;
      try {
        projects = await graphList("repoIssueProjects", { login: owner, repo: name, number },
          (data) => data.repository?.issue?.projectItems);
      } catch (error) {
        if (/read:project/.test(error.message)) {
          try {
            projects = await publicIssueProjects(owner, name, number);
          } catch (fallbackError) {
            projectError = fallbackError.message || "Unable to load public issue projects.";
          }
        } else {
          projectError = error.message || "Unable to load issue projects.";
        }
      }

      const relationships = [];
      const development = [];
      for (const event of timeline) {
        const linked = event.source?.issue ?? event.source?.pull_request ??
          event.issue ?? event.pull_request;
        if (linked?.html_url && typeof linked.title === "string") {
          const item = {
            title: `#${linked.number} ${linked.title}`,
            meta: linked.state || "Linked",
            url: linked.html_url
          };
          if (linked.pull_request || /\/pull\/\d+$/.test(linked.html_url)) development.push(item);
          else if (["cross-referenced", "connected", "disconnected"].includes(event.event)) relationships.push(item);
        } else if (event.commit_id && event.commit_url && event.event === "referenced") {
          development.push({
            title: `Commit ${event.commit_id.slice(0, 7)}`,
            meta: event.actor?.login ? `@${event.actor.login}` : "Referenced commit",
            url: event.commit_url
          });
        }
      }
      const participants = [...new Set([
        issue.user?.login,
        ...comments.map((comment) => comment.user?.login)
      ].filter((login) => typeof login === "string" && login))];
      return {
        issueDetails: true,
        body: issue.body,
        badge: issue.state === "open" ? "Open" : "Closed",
        assignees: (issue.assignees || []).map((assignee) => assignee.login).filter(Boolean),
        labels: (issue.labels || []).map((label) => typeof label === "string" ? label : label.name).filter(Boolean),
        type: issue.type?.name || "Not specified",
        projects: projects.map((entry) => typeof entry === "string" ? entry : entry.project?.title).filter(Boolean),
        projectError,
        milestone: issue.milestone?.title || "No milestone",
        relationships,
        development,
        participants,
        comments: comments.map((comment) => ({
          meta: `@${comment.user?.login ?? "ghost"} · ${date(comment.created_at)}`,
          body: comment.body,
          replies: []
        }))
      };
    },
    packages: async () => {
      return publicData({ kind: "packages", login: username });
    },
    package: async (entry) => ({
      ...entry, ...await publicData({ kind: "package", login: username, url: entry.url })
    }),
    security: async (repository, kind) => (await restList({ kind, login: repository.owner, repo: repository.name }))
      .map((item) => ({
        title: item.title || `${kind} alert #${item.number}`,
        meta: `#${item.number} · ${date(item.created_at)}${item.severity ? ` · ${item.severity}` : ""}`,
        badge: item.state, body: item.description, url: item.html_url
      })),
    repositories: async () => {
      const viewer = location.origin === "http://127.0.0.1:4317" ? await get("/user") : null;
      const path = viewer?.login.toLowerCase() === username.toLowerCase() ?
        "/user/repos?sort=updated&affiliation=owner&visibility=all" : `${account}/repos?sort=updated`;
      return (await getPages(path)).map(repo);
    },
    stars: async () => (await getPages(`${account}/starred`)).map((item) => ({
      title: item.full_name, meta: `${item.language ?? "Unspecified language"} · ${item.stargazers_count} stars`,
      body: item.description, url: item.html_url
    })),
    activity: async (year) => (await get(`${account}/events/public?per_page=100`))
      .filter((event) => date(event.created_at).startsWith(`${year}-`))
      .map(activity),
    activityCommit: async ({ owner, name, sha }) => {
      const result = await get(`${repoPath({ owner, name })}/commits/${sha}`);
      if (typeof result.commit?.message !== "string" || !result.commit.message.trim()) {
        throw new Error("GitHub did not return a commit message.");
      }
      return result.commit.message;
    },
    commits: async (repository, ref, page = 1) => {
      const items = await get(`${repoPath(repository)}/commits?sha=${encodeURIComponent(ref.name)}&per_page=100&page=${page}`);
      return {
        commits: items.map((item) => {
          const message = item.commit?.message ?? "";
          return {
            sha: item.sha,
            title: message.split(/\r?\n/, 1)[0].trim() || `Commit ${item.sha.slice(0, 7)}`,
            meta: `${item.author?.login ?? item.commit?.author?.name ?? "Unknown author"} · ${date(item.commit?.author?.date)} · ${item.sha.slice(0, 7)}`,
            url: item.html_url
          };
        }),
        hasMore: items.length === 100
      };
    },
    commit: async (repository, sha) => {
      const result = await get(`${repoPath(repository)}/commits/${sha}`);
      if (typeof result.commit?.message !== "string" || !result.commit.message.trim()) {
        throw new Error("GitHub did not return this commit.");
      }
      return {
        sha: result.sha,
        message: result.commit.message,
        author: result.author?.login ?? result.commit.author?.name ?? "Unknown author",
        date: date(result.commit.author?.date),
        files: (result.files ?? []).map((item) => ({
          filename: item.filename,
          status: item.status,
          additions: item.additions ?? 0,
          deletions: item.deletions ?? 0,
          patch: typeof item.patch === "string" ? item.patch : null
        }))
      };
    },
    branches: async (repository) => (await getPages(`${repoPath(repository)}/branches`)).map((item) => ({ kind: "branch", name: item.name })),
    tags: async (repository) => (await getPages(`${repoPath(repository)}/tags`)).map((item) => ({ kind: "tag", name: item.name })),
    folder: async (repository, path = "", ref) => {
      const contents = await get(contentsPath(repository, path, ref));
      return contents.filter((item) => item.type === "dir" || item.type === "file")
        .sort((a, b) => Number(b.type === "dir") - Number(a.type === "dir") || a.name.localeCompare(b.name));
    },
    file: async (repository, item, ref) => {
      if (item.size > 200000) throw new Error("This file is too large for the preview (200 KB limit).");
      const result = await get(contentsPath(repository, item.path, ref));
      if (result.encoding !== "base64") throw new Error("GitHub did not return text content for this file.");
      const bytes = Uint8Array.from(atob(result.content), (char) => char.charCodeAt(0));
      if (bytes.includes(0)) throw new Error("Binary files cannot be displayed as source.");
      const language = { py: "Python", js: "JavaScript", md: "Markdown" }[item.name.split(".").pop().toLowerCase()] ?? "Text";
      return { name: item.name, path: `${repository.name}/${item.path}`, language,
        lines: new TextDecoder("utf-8", { fatal: true }).decode(bytes).split(/\r?\n/), url: result.html_url };
    },
    issues: async (repository) => (await getPages(`${repoPath(repository)}/issues?state=all`))
      .filter((item) => !item.pull_request).map((item) => ({
        title: item.title, meta: `#${item.number} · @${item.user.login} · ${date(item.created_at)}`,
        badge: item.state === "open" ? "Open" : "Closed", body: item.body, url: item.html_url,
        note: `${item.comments} comments`, issueRef: { owner: repository.owner, name: repository.name, number: item.number }
      })),
    pullRequests: async (repository) => {
      if (location.origin !== "http://127.0.0.1:4317") {
        return (await getPages(`${repoPath(repository)}/pulls?state=all`)).map((item) => ({
          title: item.title, meta: `#${item.number} · @${item.user?.login ?? "ghost"} · ${date(item.created_at)}`,
          badge: item.merged_at ? "Merged" : item.state === "closed" ? "Closed" : item.draft ? "Draft" : "Open",
          body: item.body, url: item.html_url,
          note: `${item.head.ref} → ${item.base.ref}`
        }));
      }
      return (await graphList("repoPullRequests", { login: repository.owner, repo: repository.name },
        (data) => data.repository?.pullRequests)).map((item) => ({
        title: item.title, meta: `#${item.number} · @${item.author?.login ?? "ghost"} · ${date(item.createdAt)}`,
        badge: item.mergedAt ? "Merged" : item.state === "CLOSED" ? "Closed" : item.isDraft ? "Draft" : "Open",
        body: item.body, url: item.url, note: `${item.headRefName} → ${item.baseRefName}`
      }));
    },
    actions: async (repository) => (await getPages(`${repoPath(repository)}/actions/runs`, (result) => result.workflow_runs))
      .map((item) => ({
        title: item.display_title, meta: `Run #${item.run_number} · ${item.head_branch ?? ""} · ${date(item.created_at)}`,
        badge: item.conclusion === "failure" ? "Failed" : item.conclusion === "success" ? "Passed" :
          (item.conclusion ?? item.status).replaceAll("_", " "),
        body: `Workflow: ${item.name} · Trigger: ${item.event}`, url: item.html_url
      })),
    actionChecks: async (repository, entry) => {
      const runId = new URL(entry.url).pathname.split("/").at(-1);
      const jobs = await getPages(`${repoPath(repository)}/actions/runs/${runId}/jobs`, (result) => result.jobs);
      return jobs.map((job) => `${job.name} · ${(job.conclusion ?? job.status).replaceAll("_", " ")}`);
    },
    insights: async (repository) => {
      const [languages, info] = await Promise.all([get(`${repoPath(repository)}/languages`), get(repoPath(repository))]);
      return { metrics: [[info.stargazers_count, "Stars"], [info.forks_count, "Forks"], [info.open_issues_count, "Open issues & PRs"]],
        entries: Object.keys(languages).length ? [{ title: "Languages", meta: "Repository bytes",
          body: Object.entries(languages).map(([name, bytes]) => `${name}: ${bytes.toLocaleString("en-US")} bytes`).join("\n") }] : [] };
    }
  };
}
