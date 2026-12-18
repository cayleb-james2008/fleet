/**
 * Cross-harness sync, SOTA research baseline, and Harness² recursive self-improvement store.
 * Pure Node ESM built-ins only; executes CLIs strictly via `execFile` with array args.
 */
import { execFile } from 'node:child_process';
import {
  closeSync,
  constants as fsConstants,
  existsSync,
  fstatSync,
  lstatSync,
  openSync,
  readFileSync,
  readSync,
  readdirSync,
  realpathSync,
  statSync,
} from 'node:fs';
import { homedir } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const FLEET_ROOT = resolve(__dirname, '..', '..');

const DOCTOR_CACHE_TTL_MS = 15_000;
const DOCTOR_TIMEOUT_MS = 5_000;
const ACTION_TIMEOUT_MS = 30_000;
const RECALL_TIMEOUT_MS = 10_000;
const MAX_EXPERIENCE_RETURN = 12;
const MAX_PROPOSALS_RETURN = 20;
const MAX_SWARM_TRACE_LINES = 24;
const MAX_TEXT_READ_BYTES = 1024 * 1024;
const TRANSCRIPT_TAIL_BYTES = 128 * 1024;

const TOPIC_RE = /^[a-z0-9][a-z0-9_-]{0,47}$/i;
const CTRL_RE = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/;
const HARNESS2_LINE_RE = /harness(?:\^?2|²)\s*:|recalled\s+[^;\n]+;\s*reflect\s*:/i;

const KNOWN_HARNESSES = [
  { id: 'antigravity', label: 'Antigravity', skillRel: '.gemini/config/skills', adapterRel: '.gemini/config/AGENTS.md' },
  { id: 'opencode', label: 'OpenCode', skillRel: '.config/opencode/skills', adapterRel: '.config/opencode/AGENTS.md' },
  { id: 'claude', label: 'Claude Code', skillRel: '.claude/skills', adapterRel: '.claude/CLAUDE.md' },
  { id: 'codex', label: 'Codex', skillRel: '.codex/skills', adapterRel: '.codex/AGENTS.md' },
];

function isIntegratedFleetMode(opts = {}) {
  const customRoot = opts?.unifiedRoot || process.env.UNIFIED_HARNESS_ROOT;
  return !customRoot && existsSync(join(FLEET_ROOT, 'scripts', 'status.py'));
}

let doctorCache = { key: '', at: 0, data: null };

export function clearHarnessCaches() {
  doctorCache = { key: '', at: 0, data: null };
}

function resolvePaths(opts = {}) {
  const home = resolve(opts.home || process.env.HARNESS_HOME || process.env.HOME || homedir());
  const unifiedRoot = resolve(
    opts.unifiedRoot ||
      process.env.UNIFIED_HARNESS_ROOT ||
      join(home, 'Work', 'shared-workflows', 'unified-harness'),
  );
  const h2Root = resolve(
    opts.h2Root ||
      process.env.HARNESS_SQUARED_ROOT ||
      process.env.H2_ROOT ||
      join(home, 'Work', 'shared-workflows', 'harness-squared'),
  );
  const contextDir = resolve(
    opts.contextDir ||
      process.env.HARNESS_CONTEXT_DIR ||
      join(unifiedRoot, '..', 'context-portfolio'),
  );
  return { home, unifiedRoot, h2Root, contextDir };
}

function maskHome(text, home = '') {
  let out = String(text ?? '');
  if (home) {
    const cleanHome = home.replace(/\/+$/, '');
    if (cleanHome && cleanHome !== '/') {
      out = out.split(cleanHome).join('~');
    }
  }
  return out.replace(/\/(?:home|Users)\/[^/\s"'`]+(\/|$)/g, (_, sepCh) => `~${sepCh}`);
}

function oneLine(text, max = 220) {
  const s = String(text ?? '').replace(/\s+/g, ' ').trim();
  return s.length > max ? `${s.slice(0, max - 1).trimEnd()}…` : s;
}

function safeReadUtf8(filePath, maxBytes = MAX_TEXT_READ_BYTES) {
  try {
    if (!existsSync(filePath)) return '';
    const st = statSync(filePath);
    if (!st.isFile() || st.size > maxBytes) return '';
    return readFileSync(filePath, 'utf8');
  } catch {
    return '';
  }
}

function safeReadTailUtf8(filePath, tailBytes = TRANSCRIPT_TAIL_BYTES) {
  try {
    if (!existsSync(filePath)) return '';
    const lst = lstatSync(filePath);
    if (!lst.isFile() || lst.isSymbolicLink()) return '';
    const buf = readFileSync(filePath);
    if (buf.length <= tailBytes) return buf.toString('utf8');
    const sliced = buf.subarray(buf.length - tailBytes).toString('utf8');
    const nl = sliced.indexOf('\n');
    return nl >= 0 ? sliced.slice(nl + 1) : sliced;
  } catch {
    return '';
  }
}

function execFileAsync(cmd, args, { timeout = DOCTOR_TIMEOUT_MS, env = process.env, allowExitOneJson = false } = {}) {
  return new Promise((resolvePromise) => {
    execFile(
      cmd,
      args,
      {
        encoding: 'utf8',
        timeout,
        killSignal: 'SIGKILL',
        maxBuffer: 4 * 1024 * 1024,
        env,
      },
      (err, stdout, stderr) => {
        const outStr = typeof stdout === 'string' ? stdout : '';
        const errStr = typeof stderr === 'string' ? stderr : '';
        if (err) {
          if (allowExitOneJson && err.code === 1 && outStr.trim().startsWith('{')) {
            return resolvePromise({ ok: true, code: 1, stdout: outStr, stderr: errStr, timedOut: false });
          }
          const timedOut = Boolean(
            err.killed || err.signal === 'SIGKILL' || err.signal === 'SIGTERM' || err.code === 'ETIMEDOUT',
          );
          return resolvePromise({
            ok: false,
            code: typeof err.code === 'number' ? err.code : 1,
            stdout: outStr,
            stderr: errStr,
            timedOut,
            error: timedOut ? `${basename(cmd)} timed out after ${timeout}ms` : err.message,
          });
        }
        resolvePromise({ ok: true, code: 0, stdout: outStr, stderr: errStr, timedOut: false });
      },
    );
  });
}

function buildExecEnv(paths, { omitDefaultHarnessHome = false } = {}) {
  const next = {
    ...process.env,
    HOME: paths.home,
    UNIFIED_HARNESS_ROOT: paths.unifiedRoot,
    HARNESS_CONTEXT_DIR: paths.contextDir,
    H2_HOME: paths.home,
    H2_ROOT: paths.h2Root,
  };
  if (!omitDefaultHarnessHome || process.env.HARNESS_HOME) {
    next.HARNESS_HOME = process.env.HARNESS_HOME || paths.home;
  }
  return next;
}

function countSkillsInDir(dirPath) {
  try {
    if (!existsSync(dirPath)) return { exists: false, symlinkCount: 0, dirCount: 0, skillCount: 0, fleetLinked: false };
    const st = statSync(dirPath);
    if (!st.isDirectory()) return { exists: false, symlinkCount: 0, dirCount: 0, skillCount: 0, fleetLinked: false };
    let symlinkCount = 0;
    let dirCount = 0;
    let skillCount = 0;
    let fleetLinked = false;
    for (const entry of readdirSync(dirPath)) {
      if (entry.startsWith('.')) continue;
      const full = join(dirPath, entry);
      try {
        const lst = lstatSync(full);
        if (lst.isSymbolicLink()) {
          if (existsSync(join(full, 'SKILL.md'))) {
            symlinkCount += 1;
            skillCount += 1;
            if (entry === 'fleet') fleetLinked = true;
          }
        } else if (lst.isDirectory() && existsSync(join(full, 'SKILL.md'))) {
          dirCount += 1;
          skillCount += 1;
          if (entry === 'fleet') fleetLinked = true;
        }
      } catch {
        // ignore dangling entry
      }
    }
    return { exists: true, symlinkCount, dirCount, skillCount, fleetLinked };
  } catch {
    return { exists: false, symlinkCount: 0, dirCount: 0, skillCount: 0, fleetLinked: false };
  }
}

async function runDoctorSnapshot(paths, opts = {}) {
  const integrated = isIntegratedFleetMode(opts);
  const now = Date.now();
  const cacheKey = `${paths.home}\0${paths.unifiedRoot}\0${integrated ? '1' : '0'}`;
  if (doctorCache.data && doctorCache.key === cacheKey && now - doctorCache.at < DOCTOR_CACHE_TTL_MS) {
    return doctorCache.data;
  }

  const env = buildExecEnv(paths);
  let doctorJson = null;
  let doctorAvailable = false;
  let doctorError = '';
  let statusJson = null;

  if (integrated) {
    const statusScript = join(FLEET_ROOT, 'scripts', 'status.py');
    const statusEnv = buildExecEnv(paths, { omitDefaultHarnessHome: true });
    const stRes = await execFileAsync('python3', [statusScript, '--json'], {
      timeout: DOCTOR_TIMEOUT_MS,
      env: statusEnv,
      allowExitOneJson: true,
    });
    if (stRes.ok && stRes.stdout.trim()) {
      try {
        statusJson = JSON.parse(stRes.stdout);
        doctorAvailable = true;
      } catch {
        doctorError = 'Invalid Fleet status JSON';
      }
    } else {
      doctorError = stRes.error || stRes.stderr || 'Fleet status check failed';
    }
  }

  if (!statusJson) {
    const binRes = await execFileAsync('harness-sync', ['doctor', '--json'], {
      timeout: DOCTOR_TIMEOUT_MS,
      env,
      allowExitOneJson: true,
    });
    if (binRes.ok && binRes.stdout.trim()) {
      try {
        doctorJson = JSON.parse(binRes.stdout);
        doctorAvailable = true;
      } catch {
        doctorError = 'Invalid doctor JSON';
      }
    } else {
      const pyScript = join(paths.unifiedRoot, 'harness-sync');
      if (existsSync(pyScript)) {
        const pyRes = await execFileAsync('python3', ['-I', pyScript, 'doctor', '--json'], {
          timeout: DOCTOR_TIMEOUT_MS,
          env,
          allowExitOneJson: true,
        });
        if (pyRes.ok && pyRes.stdout.trim()) {
          try {
            doctorJson = JSON.parse(pyRes.stdout);
            doctorAvailable = true;
          } catch {
            doctorError = 'Invalid doctor JSON';
          }
        } else {
          doctorError = pyRes.error || binRes.error || '';
        }
      } else {
        doctorError = binRes.error || '';
      }
    }
  }

  const skillDirsReport = doctorJson?.skill_dirs && typeof doctorJson.skill_dirs === 'object' ? doctorJson.skill_dirs : {};
  const adaptersReport = doctorJson?.adapters && typeof doctorJson.adapters === 'object' ? doctorJson.adapters : {};
  const statusHarnessMap = new Map(
    (Array.isArray(statusJson?.harnesses) ? statusJson.harnesses : []).map((row) => [row.id, row]),
  );
  const agentsSkillsDir = join(paths.home, '.agents', 'skills');
  const agentsSkillCount = countSkillsInDir(agentsSkillsDir);
  const fleetPluginSkillCount = countSkillsInDir(join(FLEET_ROOT, 'skills'));

  const harnesses = KNOWN_HARNESSES.map((h) => {
    const statusRow = statusHarnessMap.get(h.id);
    const docDir = skillDirsReport[h.skillRel];
    const docAdapter = adaptersReport[h.adapterRel];
    const fsStats = countSkillsInDir(join(paths.home, h.skillRel));
    const agPluginFleet =
      h.id === 'antigravity' && existsSync(join(paths.home, '.gemini', 'config', 'plugins', 'fleet', 'skills', 'fleet', 'SKILL.md'));
    const codexPluginFleet =
      h.id === 'codex' &&
      (statusRow?.synced || existsSync(join(paths.home, '.codex', 'config.toml')));
    const installed = statusRow
      ? Boolean(statusRow.installed)
      : Boolean(docDir ? docDir.exists : fsStats.exists);
    const brokenCount = Array.isArray(docDir?.broken_symlinks) ? docDir.broken_symlinks.length : 0;
    const missingCount = Array.isArray(docDir?.missing_canonical) ? docDir.missing_canonical.length : 0;
    const symlinkCount = typeof docDir?.symlink_count === 'number' ? docDir.symlink_count : fsStats.symlinkCount;
    const dirCount = typeof docDir?.dir_count === 'number' ? docDir.dir_count : fsStats.dirCount;
    const skillCount = fsStats.skillCount || symlinkCount + dirCount || (agPluginFleet ? fleetPluginSkillCount.skillCount : 0);
    const adapterInSync = statusRow
      ? Boolean(statusRow.synced)
      : docAdapter
        ? Boolean(docAdapter.exists && docAdapter.in_sync)
        : existsSync(join(paths.home, h.adapterRel));
    const synced = statusRow
      ? Boolean(statusRow.synced)
      : installed && brokenCount === 0 && missingCount === 0 && adapterInSync;
    return {
      id: h.id,
      label: h.label,
      installed,
      synced,
      skillCount,
      symlinkCount,
      dirCount,
      brokenCount,
      missingCount,
      adapterInSync,
      fleetSkillLinked: Boolean(fsStats.fleetLinked || agPluginFleet || codexPluginFleet || (statusRow && statusRow.synced)),
      skillDir: maskHome(join(paths.home, h.skillRel), paths.home),
    };
  });

  const payload = {
    available: doctorAvailable,
    ok: statusJson ? Boolean(statusJson.ok) : doctorJson ? Boolean(doctorJson.ok) : harnesses.some((h) => h.installed && h.synced),
    error: doctorAvailable ? '' : maskHome(doctorError, paths.home),
    canonicalSkillsCount:
      typeof doctorJson?.canonical_skills_count === 'number'
        ? doctorJson.canonical_skills_count
        : Math.max(agentsSkillCount.skillCount, fleetPluginSkillCount.skillCount),
    brokenSymlinksTotal:
      typeof doctorJson?.broken_symlinks_total === 'number' ? doctorJson.broken_symlinks_total : 0,
    fleetUiInstalled: existsSync(join(paths.home, '.local', 'bin', 'fleet-ui')),
    agentsSharedSkillLinked: agentsSkillCount.fleetLinked || existsSync(join(paths.home, '.agents', 'AGENTS.md')),
    runtimeHealth: statusJson
      ? {
          memory: statusJson.memory || null,
          updates: statusJson.updates || null,
        }
      : null,
    antigravityBudget: doctorJson?.antigravity_budget
      ? {
          ok: Boolean(doctorJson.antigravity_budget.ok),
          enabledPlugins: Array.isArray(doctorJson.antigravity_budget.enabled_plugins)
            ? doctorJson.antigravity_budget.enabled_plugins
            : [],
          totalSkillChars: Number(doctorJson.antigravity_budget.total_global_skill_prompt_chars) || 0,
          rulesBytes: Number(doctorJson.antigravity_budget.antigravity_rules_total_bytes) || 0,
        }
      : null,
    harnesses,
    checkedAt: new Date(now).toISOString(),
  };

  doctorCache = { key: cacheKey, at: now, data: payload };
  return payload;
}

function stripInlineMarkdown(text) {
  return String(text || '')
    .replace(/!\[([^\]]*)\]\([^)]+\)/g, '$1')
    .replace(/\[([^\]]+)\]\((?:[^()\s]+|\([^)]*\))+\)/g, '$1')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/__([^_]+)__/g, '$1')
    .replace(/\*([^*\n]+)\*/g, '$1')
    .replace(/(^|[^A-Za-z0-9_])_([^_\n]+)_(?=[^A-Za-z0-9_]|$)/g, '$1$2')
    .replace(/`([^`\n]+)`/g, '$1')
    .replace(/[*`]+/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function parseSotaArchitecture(markdown, home = '') {
  if (!markdown) return { present: false, updatedAt: '', pillars: [], summary: '' };
  const sections = [];
  let current = null;
  let intro = '';
  for (const rawLine of markdown.split(/\r?\n/)) {
    const line = rawLine.trim();
    const h2 = /^##\s+(?:\d+\.\s*)?(.+)$/.exec(line);
    if (h2) {
      if (current) sections.push(current);
      const title = stripInlineMarkdown(maskHome(h2[1].trim(), home));
      current = {
        id: title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, ''),
        title,
        bullets: [],
      };
      continue;
    }
    if (!current) {
      if (line && !line.startsWith('#') && !intro) {
        intro = stripInlineMarkdown(maskHome(line, home));
      }
      continue;
    }
    const bullet = /^(?:\d+\.|-)\s+\*\*(.+?)\*\*:?\s*(.*)$/.exec(line);
    if (bullet && current.bullets.length < 6) {
      current.bullets.push({
        title: stripInlineMarkdown(maskHome(bullet[1].replace(/[:*]+$/, '').trim(), home)),
        detail: oneLine(stripInlineMarkdown(maskHome(bullet[2].trim(), home)), 220),
      });
    }
  }
  if (current) sections.push(current);

  const pillars = sections
    .filter((s) => s.bullets.length > 0)
    .slice(0, 6);

  return {
    present: true,
    summary: intro,
    pillars,
  };
}

function parseTrendingMarkdown(markdown) {
  if (!markdown) return { present: false, generatedAt: '', trackedCount: 0, sections: [] };
  let generatedAt = '';
  const genMatch = /^Generated:\s*`([^`]+)`/m.exec(markdown);
  if (genMatch) generatedAt = genMatch[1].trim();
  const headings = [...markdown.matchAll(/^##\s+(.+)$/gm)].map((m) => m[1].trim());
  const trackedRows = [...markdown.matchAll(/^\|\s*`([^`]+)`\s*\|/gm)].map((m) => m[1]);
  return {
    present: true,
    generatedAt,
    trackedCount: trackedRows.length,
    sections: headings.slice(0, 10),
  };
}

function loadSotaBaseline(paths) {
  const radarRaw = safeReadUtf8(join(paths.unifiedRoot, 'radar.json'));
  const sotaMd = safeReadUtf8(join(paths.unifiedRoot, 'SOTA-ARCHITECTURE.md'));
  const trendingMd = safeReadUtf8(join(paths.unifiedRoot, 'TRENDING-RADAR.md'));

  let radar = { present: false, generatedAt: '', domains: [], tracked: [] };
  if (radarRaw) {
    try {
      const parsed = JSON.parse(radarRaw);
      const domainsObj = parsed?.domains && typeof parsed.domains === 'object' ? parsed.domains : {};
      const domains = Object.entries(domainsObj).map(([id, d]) => ({
        id,
        label: String(d?.label || id),
        refreshedAt: String(d?.refreshed_at || ''),
        repos: Array.isArray(d?.repos)
          ? d.repos.slice(0, 6).map((r) => ({
              fullName: String(r?.full_name || ''),
              url: String(r?.html_url || ''),
              stars: Number(r?.stars) || 0,
              pushedAt: String(r?.pushed_at || ''),
              language: String(r?.language || ''),
              description: oneLine(String(r?.description || ''), 160),
            }))
          : [],
      }));
      const tracked = Array.isArray(parsed?.tracked)
        ? parsed.tracked.map((t) => ({
            repo: String(t?.repo || ''),
            kind: String(t?.kind || ''),
            localExists: Boolean(t?.local_exists),
            upstreamPushedAt: String(t?.upstream_pushed_at || ''),
            stars: typeof t?.stars === 'number' ? t.stars : null,
            stale: Boolean(t?.stale),
          }))
        : [];
      radar = {
        present: true,
        generatedAt: String(parsed?.generated_at || ''),
        domains,
        tracked,
      };
    } catch {
      radar = { present: false, generatedAt: '', domains: [], tracked: [] };
    }
  }

  const architecture = parseSotaArchitecture(sotaMd, paths.home);
  const trending = parseTrendingMarkdown(trendingMd);
  const frontierRepos = radar.domains.find((d) => d.id === 'frontier-labs')?.repos || [];
  const topHighlightRepos = (frontierRepos.length ? frontierRepos : radar.domains[0]?.repos || []).slice(0, 4);

  const baselinePromptLines = [
    'SOTA Research Baseline (Planner -> Builder -> Cold Verifier):',
    '- Maintain a default-FAIL verification contract before implementation; verify live artifacts after the final edit.',
    '- Keep static context concise, disclose domain skills on demand, and isolate parallel edits in separate git worktrees.',
    '- Recall prior domain lessons before coding and record one concrete lesson (or NO_ENTRY) after verification.',
    ...(topHighlightRepos.length
      ? [`- Tracked OSS leaders: ${topHighlightRepos.map((r) => `${r.fullName} (${r.stars}*)`).join(', ')}`]
      : []),
  ];

  return {
    present: Boolean(radar.present || architecture.present || trending.present),
    generatedAt: radar.generatedAt || trending.generatedAt || '',
    architecture,
    radar,
    trending,
    baselinePrompt: baselinePromptLines.join('\n'),
  };
}

function parseExperienceEntry(domain, slug, text, home) {
  const titleMatch = /^#\s+(.+)$/m.exec(text);
  const dateMatch = /^-\s*date:\s*(.+)$/m.exec(text) || /^(\d{4}-\d{2}-\d{2})/.exec(slug);
  const verdictMatch = /^verdict:\s*(.+)$/m.exec(text);
  const cueMatch = /^-\s*\*\*cue\*\*:\s*(.*)$/m.exec(text);
  const lessonMatch = /^-\s*\*\*lesson\*\*:\s*(.*)$/m.exec(text);
  const confMatch = /^-\s*\*\*confidence\*\*:\s*(.*)$/m.exec(text);

  let lesson = lessonMatch ? lessonMatch[1].trim() : '';
  if (!lesson && lessonMatch) {
    // Handle multi-line indented bullet lists after `- **lesson**:`
    const idx = lessonMatch.index + lessonMatch[0].length;
    const after = text.slice(idx).split(/\r?\n/);
    const lines = [];
    for (const ln of after) {
      if (/^-\s*\*\*\w+\*\*:/.test(ln.trim())) break;
      if (ln.trim()) lines.push(ln.trim().replace(/^-\s*/, ''));
      if (lines.length >= 2) break;
    }
    lesson = lines.join(' ');
  }

  return {
    domain,
    slug,
    date: dateMatch ? dateMatch[1].trim().slice(0, 10) : '',
    title: titleMatch ? oneLine(maskHome(titleMatch[1].trim(), home), 120) : slug,
    verdict: verdictMatch ? oneLine(verdictMatch[1].trim(), 48) : '',
    confidence: confMatch ? oneLine(maskHome(confMatch[1].trim(), home), 120) : 'unstated',
    cue: cueMatch ? oneLine(maskHome(cueMatch[1].trim(), home), 220) : '',
    lesson: oneLine(maskHome(lesson, home), 280),
    path: `library/${domain}/entries/${slug}/EXPERIENCE.md`,
  };
}

function parseProposals(markdown, home) {
  if (!markdown) return [];
  const parts = markdown.split(/^##\s+/m).slice(1);
  const out = [];
  for (const part of parts) {
    const lines = part.split(/\r?\n/);
    const title = oneLine(maskHome(lines[0] || '', home), 120);
    if (!title) continue;
    const body = lines.slice(1).join('\n');
    const targetMatch = /^-\s*(?:\*\*target\*\*|target|path):\s*(.+)$/im.exec(body);
    const changeMatch = /^-\s*(?:\*\*exact change\*\*|\*\*change\*\*|change):\s*(.+)$/im.exec(body);
    const supportMatch = /^-\s*(?:\*\*supporting entry\*\*|source):\s*(.+)$/im.exec(body);
    const statusMatch = /^-\s*(?:\*\*status\*\*|status):\s*(.+)$/im.exec(body);
    out.push({
      id: title.toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, 48),
      title,
      target: targetMatch ? oneLine(maskHome(targetMatch[1].trim(), home), 160) : '',
      change: changeMatch ? oneLine(maskHome(changeMatch[1].trim(), home), 240) : oneLine(maskHome(body, home), 220),
      supportingEntry: supportMatch ? oneLine(maskHome(supportMatch[1].trim(), home), 160) : '',
      status: statusMatch ? oneLine(statusMatch[1].trim(), 48) : 'proposed',
    });
    if (out.length >= MAX_PROPOSALS_RETURN) break;
  }
  return out;
}

function scanAllExperienceEntries(paths) {
  const libDir = join(paths.h2Root, 'library');
  const lessonsDir = join(paths.home, '.local', 'share', 'unified-agent-harness', 'lessons');
  const hasLib = existsSync(libDir);
  const hasLessons = existsSync(lessonsDir);
  if (!hasLib && !hasLessons) return { present: false, domains: [], totalEntries: 0, entries: [] };

  const domainCounts = [];
  const allEntries = [];
  try {
    if (hasLib) {
      for (const domainName of readdirSync(libDir).sort()) {
        const domainPath = join(libDir, domainName);
        try {
          if (!statSync(domainPath).isDirectory()) continue;
        } catch {
          continue;
        }
        const entriesDir = join(domainPath, 'entries');
        let count = 0;
        if (existsSync(entriesDir)) {
          for (const slug of readdirSync(entriesDir).sort()) {
            const expPath = join(entriesDir, slug, 'EXPERIENCE.md');
            const text = safeReadUtf8(expPath);
            if (!text) continue;
            count += 1;
            allEntries.push(parseExperienceEntry(domainName, slug, text, paths.home));
          }
        }
        domainCounts.push({ domain: domainName, count });
      }
    }
    if (hasLessons) {
      let lessonCount = 0;
      for (const fname of readdirSync(lessonsDir).sort()) {
        if (!fname.endsWith('.md') || fname === 'README.md') continue;
        const lessonPath = join(lessonsDir, fname);
        try {
          const lst = lstatSync(lessonPath);
          if (lst.isSymbolicLink() || !lst.isFile()) continue;
        } catch {
          continue;
        }
        const text = safeReadUtf8(lessonPath);
        if (!text) continue;
        const slug = fname.replace(/\.md$/i, '');
        const parsed = parseExperienceEntry('lessons', slug, text, paths.home);
        if (!parsed.lesson) {
          const plain = stripInlineMarkdown(maskHome(text, paths.home));
          parsed.lesson = oneLine(plain, 280);
        }
        parsed.path = `lessons/${fname}`;
        lessonCount += 1;
        allEntries.push(parsed);
      }
      if (lessonCount > 0) domainCounts.push({ domain: 'lessons', count: lessonCount });
    }
  } catch {
    return { present: false, domains: [], totalEntries: 0, entries: [] };
  }

  allEntries.sort((a, b) => {
    const cmpDate = b.date.localeCompare(a.date);
    if (cmpDate !== 0) return cmpDate;
    return b.slug.localeCompare(a.slug);
  });

  return {
    present: true,
    domains: domainCounts,
    totalEntries: allEntries.length,
    entries: allEntries,
  };
}

function parseHarness2Line(rawText, home) {
  const text = maskHome(String(rawText || ''), home);
  const recalledMatch = /recalled\s+([^;\n]+)/i.exec(text);
  const reflectMatch = /reflect\s*:\s*([^\n]+)/i.exec(text);
  return {
    text: oneLine(text, 280),
    recalled: recalledMatch ? oneLine(recalledMatch[1].trim(), 140) : '',
    reflect: reflectMatch ? oneLine(reflectMatch[1].trim(), 140) : '',
  };
}

function extractSwarmHarness2Trace(swarmId, { appDataDirs = [], resolveConversationSwarm = null, home = '' } = {}) {
  if (!swarmId || typeof resolveConversationSwarm !== 'function' || !Array.isArray(appDataDirs) || appDataDirs.length === 0) {
    return { swarmId: swarmId || null, lines: [] };
  }
  const resolved = resolveConversationSwarm(appDataDirs, swarmId);
  if (!resolved?.appData || !resolved?.swarm) {
    return { swarmId, lines: [] };
  }

  const lines = [];
  const brainRoot = resolve(resolved.appData, 'brain');
  const isInsideBrain = (targetPath) => {
    try {
      const realBrain = realpathSync(brainRoot);
      const lst = lstatSync(targetPath);
      if (lst.isSymbolicLink() || !lst.isFile()) return false;
      const realTarget = realpathSync(targetPath);
      return realTarget.startsWith(`${realBrain}/`);
    } catch {
      return false;
    }
  };

  // 1. Scan board.jsonl for Harness² Recall/Reflect posts
  const boardPath = join(brainRoot, resolved.swarm, '.system_generated', 'swarm', 'board.jsonl');
  if (isInsideBrain(boardPath)) {
    const rawBoard = safeReadUtf8(boardPath, 2 * 1024 * 1024);
    if (rawBoard) {
      for (const raw of rawBoard.split('\n')) {
        if (!raw.trim()) continue;
        try {
          const msg = JSON.parse(raw);
          const msgText = String(msg?.text || '');
          for (const ln of msgText.split(/\r?\n/)) {
            if (!HARNESS2_LINE_RE.test(ln)) continue;
            const parsed = parseHarness2Line(ln, home);
            lines.push({
              source: 'board',
              author: String(msg?.agent || 'unknown'),
              seq: Number(msg?.seq) || 0,
              time: String(msg?.time || ''),
              ...parsed,
            });
          }
        } catch {
          // ignore corrupt line
        }
      }
    }
  }

  // 2. Scan member transcripts (tail) for Harness² lines if board lines were sparse
  const membersPath = join(brainRoot, resolved.swarm, '.system_generated', 'swarm', 'members.json');
  if (isInsideBrain(membersPath)) {
    try {
      const roster = JSON.parse(readFileSync(membersPath, 'utf8'));
      const members = roster?.members && typeof roster.members === 'object' ? Object.entries(roster.members) : [];
      for (const [memberName, info] of members) {
        const cid = typeof info?.conversation_id === 'string' ? info.conversation_id.trim() : '';
        if (
          !cid ||
          cid.includes('..') ||
          (cid.includes('/') && !/^v1\/[A-Za-z0-9._:-]+\/[A-Za-z0-9._:-]+\/[A-Za-z0-9._:-]+$/.test(cid))
        ) {
          continue;
        }
        const trPath = join(brainRoot, cid, '.system_generated', 'logs', 'transcript.jsonl');
        if (!isInsideBrain(trPath)) continue;
        const tail = safeReadTailUtf8(trPath);
        if (!tail) continue;
        for (const raw of tail.split('\n')) {
          if (!raw.includes('Harness') && !raw.includes('recalled')) continue;
          try {
            const step = JSON.parse(raw);
            const content = String(step?.content || '');
            for (const ln of content.split(/\r?\n/)) {
              if (!HARNESS2_LINE_RE.test(ln)) continue;
              const parsed = parseHarness2Line(ln, home);
              if (lines.some((x) => x.text === parsed.text && x.author === memberName)) continue;
              lines.push({
                source: 'transcript',
                author: memberName,
                seq: Number(step?.step_index) || 0,
                time: String(step?.created_at || ''),
                ...parsed,
              });
            }
          } catch {
            // ignore torn line
          }
        }
      }
    } catch {
      // ignore corrupt members.json
    }
  }

  return {
    swarmId: resolved.swarm,
    lines: lines.slice(-MAX_SWARM_TRACE_LINES),
  };
}

function fallbackRecall(query, top, paths) {
  const tokens = String(query || '')
    .toLowerCase()
    .match(/[a-z0-9]+/g)
    ?.filter((t) => t.length > 1) || [];
  if (!tokens.length) return [];
  const scanned = scanAllExperienceEntries(paths);
  const scored = [];
  for (const e of scanned.entries) {
    const cueLow = e.cue.toLowerCase();
    const metaLow = `${e.domain} ${e.slug}`.toLowerCase();
    const lessonLow = e.lesson.toLowerCase();
    let score = 0;
    for (const tok of new Set(tokens)) {
      if (cueLow.includes(tok)) score += 2.5;
      if (metaLow.includes(tok)) score += 1.5;
      if (lessonLow.includes(tok)) score += 1.0;
    }
    if (score > 0) {
      scored.push({
        domain: e.domain,
        slug: e.slug,
        path: e.path,
        score: Number(score.toFixed(4)),
        cue: e.cue,
        lesson: e.lesson,
        confidence: e.confidence,
      });
    }
  }
  scored.sort((a, b) => b.score - a.score || a.slug.localeCompare(b.slug));
  return scored.slice(0, top);
}

const CONTEXT_LAYERS = [
  '01-identity.md',
  '02-active-projects.md',
  '03-taste-and-deslop.md',
  '04-decision-log.md',
  '05-architecture-standards.md',
  '06-tool-stack.md',
  '07-living-brief.md',
];
const SKILL_STOP_WORDS = new Set([
  'the', 'and', 'for', 'with', 'from', 'that', 'this', 'into', 'across', 'over',
  'your', 'our', 'new', 'add', 'use', 'using', 'all', 'task', 'swarm', 'work',
]);
const SKILL_FALLBACK_PRIORITY = [
  '100x', 'ultra-loop', 'codeguard', 'graphify', 'sota-radar', 'modern-web-guidance', 'fleet', 'harness-squared',
];

function fallbackContextPortfolio(paths) {
  const dir = paths.contextDir;
  const present = [];
  const missingLayers = [];
  for (const fname of CONTEXT_LAYERS) {
    const fp = join(dir, fname);
    let exists = false;
    try {
      const lst = lstatSync(fp);
      exists = !lst.isSymbolicLink() && lst.isFile();
    } catch {
      exists = false;
    }
    if (exists) present.push(fname);
    else missingLayers.push(fname);
  }

  let worm = true;
  let synthesizedAt = '';
  let secretFindings = 0;
  let staleHours = 24;
  const metaRaw = safeReadUtf8(join(dir, 'meta.json'), 64 * 1024);
  if (metaRaw) {
    try {
      const meta = JSON.parse(metaRaw);
      if (meta && typeof meta === 'object') {
        if (typeof meta.worm === 'boolean') worm = meta.worm;
        if (typeof meta.synthesized_at === 'string') synthesizedAt = meta.synthesized_at;
        if (typeof meta.secret_findings === 'number') secretFindings = meta.secret_findings;
        if (typeof meta.stale_hours === 'number' && meta.stale_hours > 0) staleHours = meta.stale_hours;
      }
    } catch {
      // ignore corrupt meta.json
    }
  }

  const briefPath = join(dir, '07-living-brief.md');
  const briefRaw = safeReadUtf8(briefPath, 64 * 1024);
  if (!synthesizedAt && briefRaw) {
    try {
      synthesizedAt = new Date(statSync(briefPath).mtimeMs).toISOString();
    } catch {}
  }

  let ageHours = null;
  let stale = true;
  if (synthesizedAt) {
    const parsedMs = Date.parse(synthesizedAt);
    if (Number.isFinite(parsedMs)) {
      ageHours = Number(Math.max(0, (Date.now() - parsedMs) / 3_600_000).toFixed(2));
      stale = ageHours > staleHours;
    }
  }

  const briefPreview = briefRaw ? oneLine(maskHome(briefRaw, paths.home), 360) : '';
  const ok = Boolean(
    worm &&
    missingLayers.length === 0 &&
    synthesizedAt &&
    !stale &&
    secretFindings === 0,
  );

  return {
    ok,
    worm: true,
    layersPresent: present.length,
    layersExpected: CONTEXT_LAYERS.length,
    missingLayers,
    synthesizedAt,
    ageHours,
    stale,
    secretFindings,
    briefPreview,
    portfolioDir: maskHome(dir, paths.home),
    source: 'fallback',
  };
}

async function loadContextPortfolio(paths) {
  const env = buildExecEnv(paths);
  let res = await execFileAsync('harness-context', ['doctor', '--json'], {
    timeout: DOCTOR_TIMEOUT_MS,
    env,
    allowExitOneJson: true,
  });
  if (!res.ok || !res.stdout.trim().startsWith('{')) {
    const pyScript = join(paths.unifiedRoot, 'context_portfolio.py');
    if (existsSync(pyScript)) {
      res = await execFileAsync('python3', ['-I', pyScript, 'doctor', '--json'], {
        timeout: DOCTOR_TIMEOUT_MS,
        env,
        allowExitOneJson: true,
      });
    }
  }

  if (res.ok && res.stdout.trim().startsWith('{')) {
    try {
      const parsed = JSON.parse(res.stdout);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed) && typeof parsed.layers_present === 'number') {
        const rawPreview = typeof parsed.brief_preview === 'string' ? parsed.brief_preview : '';
        return {
          ok: Boolean(parsed.ok),
          worm: parsed.worm === undefined ? true : Boolean(parsed.worm),
          layersPresent: Number(parsed.layers_present) || 0,
          layersExpected: Number(parsed.layers_expected) || CONTEXT_LAYERS.length,
          missingLayers: Array.isArray(parsed.missing_layers) ? parsed.missing_layers.map((x) => String(x)) : [],
          synthesizedAt: typeof parsed.synthesized_at === 'string' ? parsed.synthesized_at : '',
          ageHours: typeof parsed.age_hours === 'number' && Number.isFinite(parsed.age_hours) ? Number(parsed.age_hours.toFixed(2)) : null,
          stale: Boolean(parsed.stale),
          secretFindings: Number(parsed.secret_findings) || 0,
          briefPreview: rawPreview ? oneLine(maskHome(rawPreview, paths.home), 360) : '',
          portfolioDir: maskHome(String(parsed.portfolio_dir || paths.contextDir), paths.home),
          source: 'harness-context',
        };
      }
    } catch {
      // Fall through to direct-file fallback
    }
  }

  return fallbackContextPortfolio(paths);
}

function parseSkillFrontmatter(text, fallbackName, home) {
  const raw = String(text || '').slice(0, 4096);
  let name = fallbackName;
  let description = '';
  const fmMatch = /^---\r?\n([\s\S]*?)\r?\n---/.exec(raw);
  if (fmMatch) {
    const fm = fmMatch[1];
    const nameMatch = /^name:\s*(.+)$/m.exec(fm);
    if (nameMatch) {
      name = nameMatch[1].trim().replace(/^['"]|['"]$/g, '') || fallbackName;
    }
    const descMatch = /^description:\s*(.*)$/m.exec(fm);
    if (descMatch) {
      const inline = descMatch[1].trim();
      if (inline && inline !== '>' && inline !== '|') {
        description = inline.replace(/^['"]|['"]$/g, '');
      } else {
        const after = fm.slice(descMatch.index + descMatch[0].length).split(/\r?\n/);
        const lines = [];
        for (const ln of after) {
          if (/^[a-zA-Z0-9_-]+\s*:/.test(ln)) break;
          if (ln.trim()) lines.push(ln.trim());
          if (lines.length >= 4) break;
        }
        description = lines.join(' ');
      }
    }
  }
  if (!description) {
    for (const ln of raw.split(/\r?\n/)) {
      const t = ln.trim();
      if (!t || t.startsWith('#') || t === '---') continue;
      description = t;
      break;
    }
  }
  return {
    name: oneLine(maskHome(name, home), 64),
    description: oneLine(stripInlineMarkdown(maskHome(description, home)), 180),
  };
}

function collectLocalSkills(paths) {
  const skills = [];
  const seen = new Set();

  const pushSkill = (skillMdPath, fallbackName, kind, category = '') => {
    const text = safeReadUtf8(skillMdPath, 16 * 1024);
    if (!text) return;
    const parsed = parseSkillFrontmatter(text, fallbackName, paths.home);
    const key = parsed.name.toLowerCase();
    if (!key || seen.has(key)) return;
    seen.add(key);
    skills.push({
      name: parsed.name,
      description: parsed.description,
      kind,
      category,
    });
  };

  const canonicalDir = join(paths.home, '.agents', 'skills');
  try {
    if (existsSync(canonicalDir) && statSync(canonicalDir).isDirectory()) {
      for (const entry of readdirSync(canonicalDir).sort()) {
        if (entry.startsWith('.')) continue;
        pushSkill(join(canonicalDir, entry, 'SKILL.md'), entry, 'canonical', 'canonical');
        if (skills.length >= 120) break;
      }
    }
  } catch {}

  const packsDir = join(paths.home, '.skill-library', 'packs');
  try {
    if (existsSync(packsDir) && statSync(packsDir).isDirectory()) {
      for (const pack of readdirSync(packsDir).sort()) {
        if (pack.startsWith('.')) continue;
        const packPath = join(packsDir, pack);
        try {
          if (!statSync(packPath).isDirectory()) continue;
        } catch {
          continue;
        }
        const topSkill = join(packPath, 'SKILL.md');
        if (existsSync(topSkill)) {
          pushSkill(topSkill, pack, 'pack', pack);
        }
        for (const sub of readdirSync(packPath).sort()) {
          if (sub.startsWith('.')) continue;
          const subSkill = join(packPath, sub, 'SKILL.md');
          if (existsSync(subSkill)) {
            pushSkill(subSkill, sub, 'pack', pack);
          }
          if (skills.length >= 240) break;
        }
        if (skills.length >= 240) break;
      }
    }
  } catch {}

  return skills;
}

function recommendSkillsForSwarm({ swarmTitle = '', goal = '' } = {}, paths) {
  const skills = collectLocalSkills(paths);
  if (!skills.length) return [];

  const rawQuery = `${String(swarmTitle || '')} ${String(goal || '')}`.toLowerCase();
  const tokens = [...new Set((rawQuery.match(/[a-z0-9]{2,}/g) || []).filter((t) => !SKILL_STOP_WORDS.has(t)))];

  const scored = skills.map((sk) => {
    const nameLow = sk.name.toLowerCase();
    const catLow = sk.category.toLowerCase();
    const descLow = sk.description.toLowerCase();
    let score = 0;
    const matched = [];
    for (const tok of tokens) {
      let hit = false;
      if (nameLow.includes(tok)) {
        score += 4;
        hit = true;
      }
      if (catLow.includes(tok)) {
        score += 1.5;
        hit = true;
      }
      if (descLow.includes(tok)) {
        score += 1.5;
        hit = true;
      }
      if (hit) matched.push(tok);
    }
    const prioIdx = SKILL_FALLBACK_PRIORITY.indexOf(nameLow);
    if (score === 0 && prioIdx >= 0) {
      score += 0.5 - prioIdx * 0.04;
    }
    if (sk.kind === 'canonical') score += 0.15;

    const reasonText = sk.description || (matched.length ? `Matches ${matched.slice(0, 3).join(', ')}` : `Local ${sk.kind} skill`);
    return {
      name: sk.name,
      reason: oneLine(reasonText, 140),
      kind: sk.kind,
      score,
    };
  });

  scored.sort((a, b) => b.score - a.score || a.name.localeCompare(b.name));
  return scored.slice(0, 3).map(({ name, reason, kind }) => ({ name, reason, kind }));
}

function fallbackPromotionHealth(paths, scanned, proposals) {
  const totalEntries = scanned.totalEntries || 0;
  const pendingProposals = proposals.filter((p) => !/^(?:applied|declined|rejected|done)$/i.test(p.status || '')).length;
  const nowMs = Date.now();
  let staleCount = 0;
  for (const e of scanned.entries || []) {
    if (!e.date) continue;
    const ms = Date.parse(e.date);
    if (Number.isFinite(ms) && nowMs - ms > 30 * 86_400_000) staleCount++;
  }

  let capabilityUplift = 0;
  let encodedPreference = 0;
  const promotedNames = [];
  for (const relDir of [join(paths.h2Root, 'overlay', 'skills'), join(paths.h2Root, 'skills')]) {
    try {
      if (!existsSync(relDir) || !statSync(relDir).isDirectory()) continue;
      for (const entry of readdirSync(relDir).sort()) {
        if (entry.startsWith('.')) continue;
        const smd = join(relDir, entry, 'SKILL.md');
        const txt = safeReadUtf8(smd, 16 * 1024);
        if (!txt) continue;
        promotedNames.push({ name: entry.toLowerCase(), text: txt.toLowerCase() });
        if (/\b(?:preference|tone|style|taste|format|voice|prose)\b/i.test(txt)) {
          encodedPreference++;
        } else {
          capabilityUplift++;
        }
      }
    } catch {}
  }
  const promotedSkills = capabilityUplift + encodedPreference;
  const promotionRate = totalEntries > 0 ? Number((promotedSkills / totalEntries).toFixed(4)) : 0;
  const unpromotedDomains = (scanned.domains || [])
    .filter((d) => d.count > 0 && !promotedNames.some((s) => s.name.includes(d.domain) || s.text.includes(d.domain)))
    .map((d) => d.domain);

  return {
    totalEntries,
    promotedSkills,
    promotionRate,
    pendingProposals,
    staleCount,
    taxonomyCounts: {
      capabilityUplift,
      encodedPreference,
    },
    unpromotedDomains,
    source: 'fallback',
  };
}

async function loadPromotionHealth(paths, scanned, proposals) {
  const h2Script = join(paths.h2Root, 'h2.py');
  if (existsSync(h2Script)) {
    const res = await execFileAsync('python3', ['-I', h2Script, 'audit', '--json'], {
      timeout: DOCTOR_TIMEOUT_MS,
      env: buildExecEnv(paths),
    });
    if (res.ok && res.stdout.trim().startsWith('{')) {
      try {
        const parsed = JSON.parse(res.stdout);
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed) && typeof parsed.total_entries === 'number') {
          return {
            totalEntries: Number(parsed.total_entries) || 0,
            promotedSkills: Number(parsed.promoted_skills) || 0,
            promotionRate: Number(parsed.promotion_rate) || 0,
            pendingProposals: Number(parsed.pending_proposals) || 0,
            staleCount: Number(parsed.stale_entries) || 0,
            taxonomyCounts: {
              capabilityUplift: Number(parsed.skill_taxonomy?.capability_uplift) || 0,
              encodedPreference: Number(parsed.skill_taxonomy?.encoded_preference) || 0,
            },
            unpromotedDomains: Array.isArray(parsed.unpromoted_domains) ? parsed.unpromoted_domains.map((d) => String(d)) : [],
            source: 'h2.py',
          };
        }
      } catch {
        // Fall through to fallback
      }
    }
  }
  return fallbackPromotionHealth(paths, scanned, proposals);
}

function safeReadNoFollowUtf8(filePath, maxBytes = 256 * 1024) {
  const flags = fsConstants.O_RDONLY | (fsConstants.O_NOFOLLOW || 0);
  let fd;
  try {
    fd = openSync(filePath, flags);
    const st = fstatSync(fd);
    if (!st.isFile() || st.size > maxBytes) return '';
    if (st.size === 0) return '';
    const buf = Buffer.allocUnsafe(st.size);
    let off = 0;
    while (off < st.size) {
      const n = readSync(fd, buf, off, st.size - off, off);
      if (n <= 0) break;
      off += n;
    }
    return buf.toString('utf8', 0, off);
  } catch {
    return '';
  } finally {
    if (fd !== undefined) {
      try {
        closeSync(fd);
      } catch {}
    }
  }
}

function readGoalAndFinishLine(workspaceDir, home = '') {
  const empty = { present: false, title: '', active: false, passed: 0, total: 0, failedNames: [], finishLine: null };
  if (!workspaceDir || typeof workspaceDir !== 'string' || workspaceDir.includes('..') || CTRL_RE.test(workspaceDir)) {
    return empty;
  }
  const goalRaw = safeReadNoFollowUtf8(join(workspaceDir, '.harness', 'goal.json'));
  const contractRaw = safeReadNoFollowUtf8(join(workspaceDir, '.harness', 'contract.json'));
  if (!goalRaw && !contractRaw) return empty;

  let goalJson = null;
  let contractJson = null;
  try {
    if (goalRaw) goalJson = JSON.parse(goalRaw);
  } catch {}
  try {
    if (contractRaw) contractJson = JSON.parse(contractRaw);
  } catch {}
  if (!goalJson && !contractJson) return empty;

  const items = Array.isArray(contractJson?.features)
    ? contractJson.features
    : Array.isArray(contractJson?.checks)
      ? contractJson.checks
      : Array.isArray(goalJson?.checks)
        ? goalJson.checks
        : [];
  const failedNames = [];
  let passed = 0;
  for (const it of items) {
    if (!it || typeof it !== 'object') continue;
    const ok = it.passes === true || it.passed === true || it.status === 'pass' || it.status === 'passed';
    if (ok) passed++;
    else failedNames.push(oneLine(maskHome(String(it.name || it.id || it.title || it.desc || '?'), home), 80));
  }

  const rawFl = goalJson?.finish_line || goalJson?.finishLine || contractJson?.finish_line || contractJson?.finishLine || null;
  const finishLine = rawFl && typeof rawFl === 'object' && !Array.isArray(rawFl)
    ? {
        maxCycles: typeof rawFl.max_cycles === 'number' ? rawFl.max_cycles : typeof rawFl.maxCycles === 'number' ? rawFl.maxCycles : null,
        maxCostUsd: typeof rawFl.max_cost_usd === 'number' ? rawFl.max_cost_usd : typeof rawFl.maxCostUsd === 'number' ? rawFl.maxCostUsd : null,
        targetScore: typeof rawFl.target_score === 'number' ? rawFl.target_score : typeof rawFl.targetScore === 'number' ? rawFl.targetScore : null,
        criteria: Array.isArray(rawFl.criteria) ? rawFl.criteria.slice(0, 8).map((c) => oneLine(maskHome(String(c), home), 100)) : [],
      }
    : null;

  return {
    present: true,
    title: oneLine(maskHome(String(goalJson?.title || goalJson?.goal || contractJson?.title || ''), home), 140),
    active: Boolean(goalJson?.active ?? contractJson?.active),
    passed,
    total: items.length,
    failedNames,
    finishLine,
  };
}

function resolveTargetWorkspace(paths, workspaceDir = '') {
  if (typeof workspaceDir === 'string' && workspaceDir.trim()) {
    const clean = workspaceDir.trim();
    if (!clean.includes('..') && !CTRL_RE.test(clean)) {
      const r = resolve(clean);
      try {
        if (existsSync(r) && statSync(r).isDirectory()) return r;
      } catch {}
    }
  }
  const fleetProj = resolve(paths.home, 'Work', 'projects', 'fleet');
  try {
    if (existsSync(fleetProj) && statSync(fleetProj).isDirectory()) return fleetProj;
  } catch {}
  return paths.home;
}

function fallbackMaturityScore(paths, targetDir, goalCard) {
  const hasPortfolio = CONTEXT_LAYERS.every((f) => existsSync(join(paths.contextDir, f)));
  const hasAgentsDoc = existsSync(join(targetDir, 'AGENTS.md')) || existsSync(join(targetDir, 'README.md'));
  const hasSota = existsSync(join(paths.unifiedRoot, 'SOTA-ARCHITECTURE.md'));
  const contextReadiness = Math.min(100, (hasPortfolio ? 65 : 20) + (hasAgentsDoc ? 20 : 0) + (hasSota ? 15 : 0));

  const hasContract = existsSync(join(targetDir, '.harness', 'contract.json'));
  const hasLedger = existsSync(join(targetDir, 'verify', 'ledger.tsv')) || existsSync(join(targetDir, 'verify', 'autoresearch.tsv'));
  const hasTests = existsSync(join(targetDir, 'tests')) || existsSync(join(targetDir, 'sidecars')) || existsSync(join(targetDir, 'package.json'));
  const verificationContracts = Math.min(100, (hasContract ? 40 : 0) + (hasLedger ? 25 : 0) + (hasTests ? 35 : 0));

  const hasLocalSkills = existsSync(join(targetDir, 'skills'));
  const hasGlobalSkills = existsSync(join(paths.home, '.agents', 'skills'));
  const skillCoverage = Math.min(100, (hasLocalSkills ? 45 : 0) + (hasGlobalSkills ? 55 : 0));

  const hasGuard = existsSync(join(paths.unifiedRoot, 'hooks', 'guard.py'));
  const hasStopGate = existsSync(join(paths.unifiedRoot, 'hooks', 'stop_gate.py'));
  const hasDeslop = existsSync(join(paths.unifiedRoot, 'deslop_check.py'));
  const runtimeGuardrails = Math.min(100, (hasGuard ? 40 : 0) + (hasStopGate ? 25 : 0) + (hasDeslop ? 35 : 0));

  const hasTriage = existsSync(join(paths.unifiedRoot, 'triage_classifier.py'));
  const hasBench = existsSync(join(paths.unifiedRoot, 'blind_bench.py'));
  const hasSync = existsSync(join(paths.unifiedRoot, 'harness-sync'));
  const costAndRouting = Math.min(100, (hasTriage ? 35 : 0) + (hasBench ? 35 : 0) + (hasSync ? 30 : 0));

  const hasLoop = existsSync(join(targetDir, 'program.md')) || existsSync(join(paths.unifiedRoot, 'autoresearch_loop.py'));
  const hasH2 = existsSync(join(paths.h2Root, 'h2.py'));
  const autonomousLoops = Math.min(100, (hasLoop ? 35 : 0) + (hasLedger ? 30 : 0) + (hasH2 ? 35 : 0));

  const dimensions = {
    contextReadiness,
    verificationContracts,
    skillCoverage,
    runtimeGuardrails,
    costAndRouting,
    autonomousLoops,
  };
  const vals = Object.values(dimensions);
  const overall = Math.round(vals.reduce((a, b) => a + b, 0) / vals.length);
  return {
    ok: true,
    workspace: maskHome(basename(targetDir) || targetDir, paths.home),
    overall,
    dimensions,
    recommendations: [],
    goalCard,
    source: 'fallback',
  };
}

async function loadMaturityScore(paths, workspaceDir = '') {
  const targetDir = resolveTargetWorkspace(paths, workspaceDir);
  const goalCard = readGoalAndFinishLine(targetDir, paths.home);
  const env = buildExecEnv(paths);

  let res = await execFileAsync('harness-maturity', ['--dir', targetDir, '--json'], {
    timeout: DOCTOR_TIMEOUT_MS,
    env,
  });
  if (!res.ok || !res.stdout.trim().startsWith('{')) {
    const pyScript = join(paths.unifiedRoot, 'maturity_map.py');
    if (existsSync(pyScript)) {
      res = await execFileAsync('python3', ['-I', pyScript, '--dir', targetDir, '--json'], {
        timeout: DOCTOR_TIMEOUT_MS,
        env,
      });
    }
  }

  if (res.ok && res.stdout.trim().startsWith('{')) {
    try {
      const parsed = JSON.parse(res.stdout);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed) && parsed.dimensions && typeof parsed.dimensions === 'object') {
        const d = parsed.dimensions;
        return {
          ok: Boolean(parsed.ok ?? true),
          workspace: maskHome(String(parsed.workspace || basename(targetDir) || ''), paths.home),
          overall: Number(parsed.overall_score ?? parsed.overall) || 0,
          dimensions: {
            contextReadiness: Number(d.context_readiness ?? d.contextReadiness) || 0,
            verificationContracts: Number(d.verification_contracts ?? d.verificationContracts) || 0,
            skillCoverage: Number(d.skill_coverage ?? d.skillCoverage) || 0,
            runtimeGuardrails: Number(d.runtime_guardrails ?? d.runtimeGuardrails) || 0,
            costAndRouting: Number(d.cost_and_routing ?? d.costAndRouting) || 0,
            autonomousLoops: Number(d.autonomous_loops ?? d.autonomousLoops) || 0,
          },
          recommendations: Array.isArray(parsed.recommendations)
            ? parsed.recommendations.slice(0, 6).map((r) => oneLine(maskHome(String(r), paths.home), 140))
            : [],
          goalCard,
          source: 'harness-maturity',
        };
      }
    } catch {
      // Fall through to fallback
    }
  }

  return fallbackMaturityScore(paths, targetDir, goalCard);
}

export async function getWorkspaceMaturity({
  workspaceDir = '',
  home,
  unifiedRoot,
  h2Root,
  contextDir,
} = {}) {
  if (workspaceDir && (typeof workspaceDir !== 'string' || workspaceDir.includes('..') || CTRL_RE.test(workspaceDir))) {
    return { ok: false, status: 400, error: 'Invalid workspace directory' };
  }
  const paths = resolvePaths({ home, unifiedRoot, h2Root, contextDir });
  const maturityScore = await loadMaturityScore(paths, workspaceDir);
  return { ok: true, status: 200, maturityScore };
}

async function loadSwarmUpstream(paths, opts = {}) {
  const scriptPath = join(FLEET_ROOT, 'scripts', 'swarm_upstream.py');
  if (!existsSync(scriptPath)) {
    return {
      ok: false,
      status: 'unavailable',
      drifted: false,
      changedFiles: [],
      addedFiles: [],
      removedFiles: [],
      newRoutes: [],
      removedRoutes: [],
      newFlags: [],
      newHeadings: [],
      summary: 'Swarm parity check script unavailable',
      checkedAt: new Date().toISOString(),
    };
  }
  const env = {
    ...buildExecEnv(paths),
    ANTIGRAVITY_BUILTIN_SWARM_DIR:
      opts.swarmDir ||
      process.env.ANTIGRAVITY_BUILTIN_SWARM_DIR ||
      join(paths.home, '.gemini', 'antigravity', 'builtin', 'plugins', 'swarm', 'sidecars', 'swarm_board'),
  };
  const res = await execFileAsync('python3', ['-I', scriptPath, 'check', '--json'], {
    timeout: DOCTOR_TIMEOUT_MS,
    env,
    allowExitOneJson: true,
  });
  if (res.stdout.trim().startsWith('{')) {
    try {
      return JSON.parse(res.stdout);
    } catch {
      // fall through
    }
  }
  return {
    ok: false,
    status: 'unavailable',
    drifted: false,
    changedFiles: [],
    addedFiles: [],
    removedFiles: [],
    newRoutes: [],
    removedRoutes: [],
    newFlags: [],
    newHeadings: [],
    summary: maskHome(res.error || res.stderr || 'Swarm parity check failed', paths.home),
    checkedAt: new Date().toISOString(),
  };
}

export async function getHarnessState({
  swarmId = '',
  swarmTitle = '',
  goal = '',
  workspaceDir = '',
  appDataDirs = [],
  resolveConversationSwarm = null,
  home,
  unifiedRoot,
  h2Root,
  contextDir,
  swarmDir,
} = {}) {
  const opts = { home, unifiedRoot, h2Root, contextDir, swarmDir };
  const paths = resolvePaths(opts);
  const scanned = scanAllExperienceEntries(paths);
  const proposals = parseProposals(safeReadUtf8(join(paths.h2Root, 'PROPOSALS.md')), paths.home);
  const [syncStatus, swarmUpstream, sota, contextPortfolio, promotionHealth, maturityScore] = await Promise.all([
    runDoctorSnapshot(paths, opts),
    loadSwarmUpstream(paths, opts),
    Promise.resolve(loadSotaBaseline(paths)),
    loadContextPortfolio(paths),
    loadPromotionHealth(paths, scanned, proposals),
    loadMaturityScore(paths, workspaceDir),
  ]);
  const swarmTrace = extractSwarmHarness2Trace(swarmId, {
    appDataDirs,
    resolveConversationSwarm,
    home: paths.home,
  });
  const recommendedSkills = recommendSkillsForSwarm({ swarmTitle, goal }, paths);

  return {
    ok: true,
    sync: syncStatus,
    swarmUpstream,
    sota,
    contextPortfolio,
    promotionHealth,
    maturityScore,
    recommendedSkills,
    harnessSquared: {
      present: scanned.present || proposals.length > 0,
      totalEntries: scanned.totalEntries,
      domains: scanned.domains,
      recentEntries: scanned.entries.slice(0, MAX_EXPERIENCE_RETURN),
      proposals,
      swarmTrace,
    },
  };
}

export async function synthesizeContextPortfolio(opts = {}) {
  const paths = resolvePaths(opts);
  const env = buildExecEnv(paths);
  let res = await execFileAsync('harness-context', ['synthesize', '--json'], {
    timeout: ACTION_TIMEOUT_MS,
    env,
  });
  if (!res.ok) {
    const pyScript = join(paths.unifiedRoot, 'context_portfolio.py');
    if (existsSync(pyScript)) {
      res = await execFileAsync('python3', ['-I', pyScript, 'synthesize', '--json'], {
        timeout: ACTION_TIMEOUT_MS,
        env,
      });
    }
  }
  const contextPortfolio = await loadContextPortfolio(paths);
  if (!res.ok) {
    return {
      ok: false,
      status: 502,
      error: maskHome(res.error || res.stderr || 'harness-context unavailable', paths.home),
      contextPortfolio,
    };
  }
  return {
    ok: true,
    status: 200,
    contextPortfolio,
  };
}

export async function syncHarnesses(opts = {}) {
  const paths = resolvePaths(opts);
  const env = buildExecEnv(paths);
  let res;

  if (isIntegratedFleetMode(opts)) {
    const installScript = join(FLEET_ROOT, 'scripts', 'install.py');
    res = await execFileAsync('python3', [installScript, '--no-memory'], {
      timeout: ACTION_TIMEOUT_MS,
      env,
    });
  } else {
    res = await execFileAsync('harness-sync', ['sync', '--json'], {
      timeout: ACTION_TIMEOUT_MS,
      env,
    });
    if (!res.ok) {
      const pyScript = join(paths.unifiedRoot, 'harness-sync');
      if (existsSync(pyScript)) {
        res = await execFileAsync('python3', ['-I', pyScript, 'sync', '--json'], {
          timeout: ACTION_TIMEOUT_MS,
          env,
        });
      }
    }
  }
  clearHarnessCaches();
  const status = await runDoctorSnapshot(paths, opts);

  if (!res.ok) {
    return {
      ok: false,
      status: 502,
      error: maskHome(res.error || res.stderr || 'harness-sync unavailable', paths.home),
      sync: status,
    };
  }
  let report = null;
  try {
    report = JSON.parse(res.stdout);
  } catch {
    report = null;
  }
  return {
    ok: true,
    status: 200,
    report: report
      ? {
          canonicalSkillCount: Number(report.canonical_skill_count) || 0,
          createdCount: Array.isArray(report.symlinks_created) ? report.symlinks_created.length : 0,
          updatedCount: Array.isArray(report.symlinks_updated) ? report.symlinks_updated.length : 0,
          adaptersUpdated: Array.isArray(report.adapters_updated) ? report.adapters_updated.length : 0,
        }
      : null,
    sync: status,
  };
}

export async function refreshRadar(topic = '', opts = {}) {
  const paths = resolvePaths(opts);
  const cleanTopic = typeof topic === 'string' ? topic.trim() : '';
  if (cleanTopic && !TOPIC_RE.test(cleanTopic)) {
    return {
      ok: false,
      status: 400,
      error: 'topic must be alphanumeric with hyphens or underscores (<= 48 chars)',
    };
  }
  if (cleanTopic === 'swarm') {
    const [sota, swarmUpstream] = await Promise.all([
      Promise.resolve(loadSotaBaseline(paths)),
      loadSwarmUpstream(paths, opts),
    ]);
    return {
      ok: true,
      status: 200,
      topic: 'swarm',
      sota,
      swarmUpstream,
    };
  }
  const args = cleanTopic && cleanTopic !== 'all' ? ['--topic', cleanTopic, '--refresh'] : ['--refresh'];
  const env = buildExecEnv(paths);
  let res;

  if (isIntegratedFleetMode(opts)) {
    const swarmUpstream = await loadSwarmUpstream(paths, opts);
    const harnessScript = join(FLEET_ROOT, 'harness.py');
    if (existsSync(harnessScript)) {
      res = await execFileAsync('python3', [harnessScript, 'research', 'check'], {
        timeout: ACTION_TIMEOUT_MS,
        env,
        allowExitOneJson: true,
      });
      if (!res.ok && res.code === 1) {
        // research check may return exit 1 when pending items exist
        res = { ...res, ok: true };
      }
    } else {
      res = { ok: true, stdout: '', stderr: '' };
    }
    const sota = loadSotaBaseline(paths);
    return {
      ok: Boolean(res?.ok ?? true),
      status: res?.ok === false ? 502 : 200,
      topic: cleanTopic || 'all',
      sota,
      swarmUpstream,
      ...(res?.ok === false ? { error: maskHome(res.error || res.stderr || 'Research check failed', paths.home) } : {}),
    };
  }

  res = await execFileAsync('harness-radar', args, { timeout: ACTION_TIMEOUT_MS, env });
  if (!res.ok) {
    const pyScript = join(paths.unifiedRoot, 'radar.py');
    if (existsSync(pyScript)) {
      res = await execFileAsync('python3', ['-I', pyScript, ...args], {
        timeout: ACTION_TIMEOUT_MS,
        env,
      });
    }
  }
  const [sota, swarmUpstream] = await Promise.all([
    Promise.resolve(loadSotaBaseline(paths)),
    loadSwarmUpstream(paths, opts),
  ]);
  if (!res.ok) {
    return {
      ok: false,
      status: 502,
      error: maskHome(res.error || res.stderr || 'harness-radar unavailable', paths.home),
      sota,
      swarmUpstream,
    };
  }
  return {
    ok: true,
    status: 200,
    topic: cleanTopic || 'all',
    sota,
    swarmUpstream,
  };
}

export async function recallLessons(query, top = 8, opts = {}) {
  if (typeof query !== 'string') {
    return { ok: false, status: 400, error: 'query must be a string' };
  }
  if (CTRL_RE.test(query)) {
    return { ok: false, status: 400, error: 'Control characters are not permitted in query' };
  }
  const cleanQuery = query.trim();
  if (!cleanQuery || cleanQuery.length > 240) {
    return { ok: false, status: 400, error: 'Non-empty query (<= 240 chars) required' };
  }
  let cleanTop = 8;
  if (top !== undefined && top !== null && top !== '') {
    const n = Number(top);
    if (!Number.isInteger(n) || n < 1 || n > 20) {
      return { ok: false, status: 400, error: 'top must be an integer between 1 and 20' };
    }
    cleanTop = n;
  }

  const paths = resolvePaths(opts);
  const h2Script = join(paths.h2Root, 'h2.py');
  if (existsSync(h2Script)) {
    const res = await execFileAsync(
      'python3',
      ['-I', h2Script, 'recall', '--top', String(cleanTop), '--json', '--', cleanQuery],
      {
        timeout: RECALL_TIMEOUT_MS,
        env: buildExecEnv(paths),
      },
    );
    if (res.ok && res.stdout.trim()) {
      try {
        const parsed = JSON.parse(res.stdout);
        const hits = Array.isArray(parsed)
          ? parsed.map((h) => ({
              domain: String(h?.domain || ''),
              slug: String(h?.slug || ''),
              path: maskHome(String(h?.path || ''), paths.home),
              score: Number(h?.score) || 0,
              cue: oneLine(maskHome(String(h?.cue || ''), paths.home), 220),
              lesson: oneLine(maskHome(String(h?.lesson || ''), paths.home), 280),
              confidence: oneLine(maskHome(String(h?.confidence || 'unstated'), paths.home), 120),
            }))
          : [];
        return {
          ok: true,
          status: 200,
          query: cleanQuery,
          top: cleanTop,
          source: 'h2.py',
          results: hits,
        };
      } catch {
        // Fall through to pure Node BM25-lite fallback
      }
    }
  }

  const hits = fallbackRecall(cleanQuery, cleanTop, paths);
  return {
    ok: true,
    status: 200,
    query: cleanQuery,
    top: cleanTop,
    source: 'fallback',
    results: hits,
  };
}
