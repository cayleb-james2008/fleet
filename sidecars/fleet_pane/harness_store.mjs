/**
 * Cross-harness sync, SOTA research baseline, and Harness² recursive self-improvement store.
 * Pure Node ESM built-ins only; executes CLIs strictly via `execFile` with array args.
 */
import { execFile } from 'node:child_process';
import {
  existsSync,
  lstatSync,
  readFileSync,
  readdirSync,
  realpathSync,
  statSync,
} from 'node:fs';
import { homedir } from 'node:os';
import { basename, join, resolve } from 'node:path';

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
  { id: 'hermes', label: 'Hermes', skillRel: '.hermes/skills', adapterRel: '.hermes/SOUL.md' },
];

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
  return { home, unifiedRoot, h2Root };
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

function buildExecEnv(paths) {
  return {
    ...process.env,
    HOME: paths.home,
    HARNESS_HOME: paths.home,
    UNIFIED_HARNESS_ROOT: paths.unifiedRoot,
    H2_HOME: paths.home,
    H2_ROOT: paths.h2Root,
  };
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

async function runDoctorSnapshot(paths) {
  const now = Date.now();
  const cacheKey = `${paths.home}\0${paths.unifiedRoot}`;
  if (doctorCache.data && doctorCache.key === cacheKey && now - doctorCache.at < DOCTOR_CACHE_TTL_MS) {
    return doctorCache.data;
  }

  const env = buildExecEnv(paths);
  let doctorJson = null;
  let doctorAvailable = false;
  let doctorError = '';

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

  const skillDirsReport = doctorJson?.skill_dirs && typeof doctorJson.skill_dirs === 'object' ? doctorJson.skill_dirs : {};
  const adaptersReport = doctorJson?.adapters && typeof doctorJson.adapters === 'object' ? doctorJson.adapters : {};
  const agentsSkillsDir = join(paths.home, '.agents', 'skills');
  const agentsSkillCount = countSkillsInDir(agentsSkillsDir);

  const harnesses = KNOWN_HARNESSES.map((h) => {
    const docDir = skillDirsReport[h.skillRel];
    const docAdapter = adaptersReport[h.adapterRel];
    const fsStats = countSkillsInDir(join(paths.home, h.skillRel));
    const agPluginFleet =
      h.id === 'antigravity' && existsSync(join(paths.home, '.gemini', 'config', 'plugins', 'fleet', 'skills', 'fleet', 'SKILL.md'));
    const installed = Boolean(docDir ? docDir.exists : fsStats.exists);
    const brokenCount = Array.isArray(docDir?.broken_symlinks) ? docDir.broken_symlinks.length : 0;
    const missingCount = Array.isArray(docDir?.missing_canonical) ? docDir.missing_canonical.length : 0;
    const symlinkCount = typeof docDir?.symlink_count === 'number' ? docDir.symlink_count : fsStats.symlinkCount;
    const dirCount = typeof docDir?.dir_count === 'number' ? docDir.dir_count : fsStats.dirCount;
    const skillCount = fsStats.skillCount || symlinkCount + dirCount;
    const adapterInSync = docAdapter
      ? Boolean(docAdapter.exists && docAdapter.in_sync)
      : existsSync(join(paths.home, h.adapterRel));
    const synced = installed && brokenCount === 0 && missingCount === 0 && adapterInSync;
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
      fleetSkillLinked: Boolean(fsStats.fleetLinked || agPluginFleet),
      skillDir: maskHome(join(paths.home, h.skillRel), paths.home),
    };
  });

  const payload = {
    available: doctorAvailable,
    ok: doctorJson ? Boolean(doctorJson.ok) : harnesses.some((h) => h.installed && h.synced),
    error: doctorAvailable ? '' : maskHome(doctorError, paths.home),
    canonicalSkillsCount:
      typeof doctorJson?.canonical_skills_count === 'number'
        ? doctorJson.canonical_skills_count
        : agentsSkillCount.skillCount,
    brokenSymlinksTotal:
      typeof doctorJson?.broken_symlinks_total === 'number' ? doctorJson.broken_symlinks_total : 0,
    fleetUiInstalled: existsSync(join(paths.home, '.local', 'bin', 'fleet-ui')),
    agentsSharedSkillLinked: agentsSkillCount.fleetLinked,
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
  if (!existsSync(libDir)) return { present: false, domains: [], totalEntries: 0, entries: [] };

  const domainCounts = [];
  const allEntries = [];
  try {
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
        if (!cid || cid.includes('..') || cid.includes('/')) continue;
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

export async function getHarnessState({
  swarmId = '',
  appDataDirs = [],
  resolveConversationSwarm = null,
  home,
  unifiedRoot,
  h2Root,
} = {}) {
  const paths = resolvePaths({ home, unifiedRoot, h2Root });
  const [syncStatus, sota] = await Promise.all([
    runDoctorSnapshot(paths),
    Promise.resolve(loadSotaBaseline(paths)),
  ]);
  const scanned = scanAllExperienceEntries(paths);
  const proposals = parseProposals(safeReadUtf8(join(paths.h2Root, 'PROPOSALS.md')), paths.home);
  const swarmTrace = extractSwarmHarness2Trace(swarmId, {
    appDataDirs,
    resolveConversationSwarm,
    home: paths.home,
  });

  return {
    ok: true,
    sync: syncStatus,
    sota,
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

export async function syncHarnesses(opts = {}) {
  const paths = resolvePaths(opts);
  const env = buildExecEnv(paths);

  let res = await execFileAsync('harness-sync', ['sync', '--json'], {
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
  clearHarnessCaches();
  const status = await runDoctorSnapshot(paths);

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
  const args = cleanTopic && cleanTopic !== 'all' ? ['--topic', cleanTopic, '--refresh'] : ['--refresh'];
  const env = buildExecEnv(paths);

  let res = await execFileAsync('harness-radar', args, { timeout: ACTION_TIMEOUT_MS, env });
  if (!res.ok) {
    const pyScript = join(paths.unifiedRoot, 'radar.py');
    if (existsSync(pyScript)) {
      res = await execFileAsync('python3', ['-I', pyScript, ...args], {
        timeout: ACTION_TIMEOUT_MS,
        env,
      });
    }
  }
  const sota = loadSotaBaseline(paths);
  if (!res.ok) {
    return {
      ok: false,
      status: 502,
      error: maskHome(res.error || res.stderr || 'harness-radar unavailable', paths.home),
      sota,
    };
  }
  return {
    ok: true,
    status: 200,
    topic: cleanTopic || 'all',
    sota,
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
