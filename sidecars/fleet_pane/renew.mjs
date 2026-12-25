/**
 * After a Fleet update the running pane still holds the old code. Once a minute, while nobody looks, it compares its own
 * files with those it started from; when they changed and have been still for a minute, it starts again in place: same
 * process id, same arguments. A page that is open in the background reconnects by itself.
 */
import { readdirSync, statSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));

/** How many files this server is made of, and when the newest of them changed. */
export function codeState(folder = HERE) {
  const times = [folder, join(folder, 'dist')].flatMap((dir) =>
    readdirSync(dir).filter((name) => /\.(mjs|html)$/.test(name)).map((name) => statSync(join(dir, name)).mtimeMs));
  return { files: times.length, newest: Math.max(...times) };
}

export function renewWhenOld({ watched, folder = HERE, every = 60_000, again = startAgain }) {
  const began = codeState(folder);
  const timer = setInterval(() => {
    try {
      const now = codeState(folder);
      if ((now.files === began.files && now.newest === began.newest) || Date.now() - now.newest < every || watched()) return;
      clearInterval(timer);
      again();
    } catch {
      // In the middle of an update: look again next time.
    }
  }, every);
  timer.unref();
  return timer;
}

function startAgain() {
  // Not on Windows: there the old code runs until the pane is closed.
  process.execve?.(process.execPath, [process.execPath, ...process.execArgv, ...process.argv.slice(1)], process.env);
}