// Builds tuftgit/assets/tz.txt: every IANA zone name (and alias) the simulator's
// Intl.DateTimeFormat accepts, with UTC offsets and en-US short zone names for
// each period between 2024 and 2050.
//
// Format:  "@<id> <offset>,<name>[;<minute>,<offset>,<name>]..."  (offset in
// minutes east of UTC, minute = transition instant in minutes since the epoch)
// followed by "<lower-case zone name> <id>" lines.
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";

const FROM = Date.UTC(2024, 0, 1);
const TO = Date.UTC(2051, 0, 1);
const HOUR = 3600000;

const names = new Set(Intl.supportedValuesOf("timeZone"));
names.add("UTC");
const files = execFileSync("find", ["-L", "/usr/share/zoneinfo", "-type", "f"], { encoding: "utf8" })
  .split("\n").map((path) => path.replace("/usr/share/zoneinfo/", "")).filter(Boolean);
for (const name of files) {
  if (/^(posix|right)\/|^[a-z+]|\.tab$|\.zi$|VERSION|localtime|Factory/.test(name)) continue;
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: name });
    names.add(name);
  } catch {}
}

const formatters = new Map();
function describe(zone, time) {
  if (!formatters.has(zone)) {
    formatters.set(zone, new Intl.DateTimeFormat("en-US", {
      timeZone: zone, hour: "numeric", minute: "2-digit", timeZoneName: "short",
      year: "numeric", month: "numeric", day: "numeric", hourCycle: "h23"
    }));
  }
  const parts = Object.fromEntries(formatters.get(zone).formatToParts(new Date(time)).map((p) => [p.type, p.value]));
  const local = Date.UTC(+parts.year, +parts.month - 1, +parts.day, +parts.hour % 24, +parts.minute);
  const offset = Math.round((local - Math.floor(time / 60000) * 60000) / 60000);
  return `${offset},${parts.timeZoneName}`;
}

function periods(zone) {
  const out = [describe(zone, FROM)];
  let previous = out[0];
  for (let time = FROM + HOUR; time < TO; time += 6 * HOUR) {
    const current = describe(zone, time);
    if (current === previous) continue;
    let lo = time - 6 * HOUR;
    let hi = time;
    while (hi - lo > 60000) {
      const mid = lo + Math.floor((hi - lo) / 120000) * 60000;
      if (describe(zone, mid) === previous) lo = mid;
      else hi = mid;
    }
    out.push(`${hi / 60000},${current}`);
    previous = current;
  }
  return out.join(";");
}

const sets = new Map();
const zones = [];
for (const name of [...names].sort()) {
  const data = periods(name);
  if (!sets.has(data)) sets.set(data, sets.size);
  zones.push(`${name.toLowerCase()} ${sets.get(data)}`);
}
const lines = [...sets].map(([data, id]) => `@${id} ${data}`).concat(zones);
const target = new URL("../tuftgit/assets/tz.txt", import.meta.url);
writeFileSync(target, lines.join("\n") + "\n");
console.log(`${names.size} zones, ${sets.size} rule sets, ${lines.join("\n").length} bytes`);
