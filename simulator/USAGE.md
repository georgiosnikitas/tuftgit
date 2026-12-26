# Tuftgit

Tuftgit is a browser prototype for the [Pimoroni Tufty 2350](https://github.com/pimoroni/tufty2350). It uses a 320×240 logical screen, Macchiato and Latte themes, and the badge's five-button layout.

## Run

Install Node.js, then run:

```sh
npm ci
npm start
```

Open <http://127.0.0.1:4317/>. Edit [profiles.json](profiles.json) to list the GitHub logins you want to browse, following [profile.example.json](profile.example.json). Set `defaultProfile` to one of the `username` values: Tuftgit opens that profile automatically at startup. To switch profiles, press **C** and choose **Select profile** in the device menu. Switching does not change the default; reload after editing the file.

Each profile can optionally set `timeZone` to an IANA zone such as `Europe/Athens` and `status` to override the GitHub status. Tuftgit does not guess time zones from locations.

The profile-level Projects and Packages screens use GitHub's public pages and need no GitHub CLI scopes. They show only public boards and packages. Repository-linked project boards first try the local GitHub CLI so private boards appear; if the CLI token lacks `read:project`, Tuftgit falls back to the repository's public project list and shows only public boards. If GitHub has no public list for the repository (for example, it is private), the screen keeps the `read:project` instruction. To include private repository projects, authorize the scope:

```sh
gh auth login
gh auth refresh -h github.com -s read:project
```

Retry the affected repository screen after authorizing. GitHub may also require repository-specific permissions for security alerts and private resources. Dependabot alerts use GitHub's cursor pagination; an actual permissions error can still occur if the CLI account cannot access the repository's alerts. The selected profile is not necessarily the authenticated CLI account: Tuftgit can only show authenticated data that the CLI account is allowed to access.

| Button | Keyboard | Action |
| --- | --- | --- |
| Up / Down | Up / Down arrows | Move to the previous or next item, scrolling it into view when it is cut off or starts just past the edge; longer content in between scrolls 28 px per press |
| A | A or Enter on the screen | Open the selected item |
| B | B or Escape | Go back; return to Overview at the top level |
| C | C | Open the device menu; no action while the menu is open |

Location and profile time are on Overview. Open the profile card to share the profile by QR code; the sharing screen shows the avatar, display name, and GitHub handle once. **Switch year** opens a year picker and returns directly to Overview after selection. The header shows browser connectivity, battery if exposed by the browser, and browser-local time, in that order. Browsers do not expose Wi-Fi signal strength.

Press **C** and choose **Switch theme** to change between Macchiato and Latte.

The last item in the device menu, **Buy Me a Coffee**, shows a QR code for <https://buymeacoffee.com/georgiosnikitas>. It works before a profile loads; press **B** to return to the menu.

In a repository, open **Branches & tags**, then **Branches** or **Tags**, to choose a ref. Press **B** from its code root to return to the branch or tag list you chose it from. When **Code** is opened directly from the repository, **B** returns to the repository. The chosen ref stays selected for that repository during the current session until another profile is loaded or the selection is changed; nested folders and file previews use the same ref.

Open **Commits** in a repository to browse the history of the currently selected branch or tag. Choose a commit to see its changed files, then choose a file to view its text diff. Load older commits from the end of the list; GitHub may not provide a text diff for some files.

## Where the data comes from

Tuftgit uses anonymous GitHub public pages for profile-level public Projects and Packages, and as the repository Projects fallback when the CLI lacks `read:project`. Public project pages supply their views, columns and paginated items; package descriptions are loaded from their public detail pages when selected. Private projects and packages are not returned. GitHub does not provide these public listings through an unauthenticated API, so this uses public page data and GitHub's read-only item-pagination route; changes to those page formats can require parser updates. Other live data uses GitHub's REST and GraphQL APIs through the local server and, where required, the authenticated GitHub CLI. It reads profiles and status, yearly contribution calendars, repositories, files, issues, pull requests, workflows and jobs, repository-linked project views and items, discussions, stars, security alerts and basic repository insights. Repository issue details include descriptions, paginated comments, assignees, labels, types, project memberships, milestones, linked issues and pull requests, commits, and participants. When the CLI lacks `read:project`, issue memberships are matched against public repository projects; private projects and projects not listed for the repository cannot be shown. Pull requests include open, draft, closed and merged changes. The signed-in account's owned private repositories are included when accessible; another selected user's repository list is public. Profile-level discussions are discussions created by that user; repository discussions are listed separately. Security categories are loaded separately because access and availability vary. GitHub rate limits, disabled features, and permission errors are shown on the relevant screen.

The local server loads repository pull requests through GraphQL, including for repositories with Issues disabled. Restart the server after updating Tuftgit so it picks up new queries.

GitHub project views are displayed with their single-select grouping where available. Tuftgit passes each view's filter to GitHub's project item search; view sorting is **not** applied, and unsupported grouping is indicated. An item with more than 100 fields reports a limit instead of silently omitting data. Lists otherwise follow API pages, subject to GitHub's own limits. Contribution activity uses recent public events, not a complete historical timeline. Push details include the latest commit message when GitHub makes it available; other event details depend on the event payload. File previews require UTF-8 text and are limited to 200 KB.

Live discussions show comments and recursively nested replies when opened, including paginated threads. Imported discussion records remain local and do not fetch comments.

Opening an issue or pull request card in a project board shows its description and every conversation comment, including paginated ones. They are read through the GitHub CLI with its normal repository access, so no `read:project` scope is needed, even for public boards listed anonymously. Pull request review comments and review summaries are not shown. Draft project items have no comments; their descriptions appear only when the board is read through the CLI with `read:project`, because GitHub's public pages do not include them. Imported project records remain local and do not fetch details.

The server listens only on `127.0.0.1:4317`, allows only the application's read-only operations, and never puts the CLI token into the profile file or browser. Anyone with access to this computer or browser session may be able to view data accessible to the signed-in GitHub account. Stop the server with Ctrl+C when finished. Use the localhost URL rather than opening `index.html` directly so the browser can read `profiles.json`.

Optional existing exports for projects, discussions, packages, repository extras and contribution calendars can be copied into the matching entry in `profiles.json`. Do not put credentials in the file. Imported section data takes precedence over live data for that section.

- `contributions`: object keyed by year, with each year mapping actual `YYYY-MM-DD` dates to non-negative counts. Missing dates are shown as missing, not as zero.
- `discussions` and `packages`: arrays of records. A record has `title` and optional text fields `meta`, `body`, `badge`, and `note`, plus an optional `url` on `https://github.com/`.
- `projects`: array of project records, with a `views` array on each project, a `columns` array on each view, and a `cards` array on each column. Views, columns, and cards also have `title` fields.
- `repositories`: object keyed by `owner/name`. Each value may include `projects`, `discussions`, or `security` records for that repository.

### Export an actual contribution year

With the GitHub CLI authenticated locally, replace the username, time zone, and year below. The command writes a profile object containing calendar data returned by GitHub. Copy its `contributions` into the corresponding entry in `profiles.json`, then reload Tuftgit. Your GitHub CLI credentials are never written to the file.

```sh
gh api graphql \
  -f login='YOUR-GITHUB-USERNAME' \
  -f from='2025-01-01T00:00:00Z' \
  -f to='2025-12-31T23:59:59Z' \
  -f query='query($login: String!, $from: DateTime!, $to: DateTime!) {
    user(login: $login) {
      login
      contributionsCollection(from: $from, to: $to) {
        contributionCalendar { weeks { contributionDays { date contributionCount } } }
      }
    }
  }' \
  --jq '.data.user | {
    username: .login,
    timeZone: "Europe/Athens",
    contributions: (.contributionsCollection.contributionCalendar.weeks
      | [.[].contributionDays[]]
      | group_by(.date[:4])
      | map({key: .[0].date[:4], value: (map({key: .date, value: .contributionCount}) | from_entries)})
      | from_entries)
  }' > profile.json
```

Tuftgit is a browser prototype, not Tufty firmware. It makes no writes to GitHub. Run `npm test` for the focused data-client tests.
