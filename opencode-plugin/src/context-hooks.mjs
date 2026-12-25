// Everything Fleet tells a session goes in as a session instruction (a "note" here): it reaches every provider (text
// added to a request by the context hook never reached Claude Agent sessions) and is repeated after each summary.

const WAIT = 1500;

/**
 * One prompt hook for every note. They run side by side and the prompt waits for them (60 to 100 ms), so the first
 * request already carries them; a slow or failed one never holds up or rejects what the owner typed.
 * The host calls this hook only for sessions in the plugin's own project folder.
 * @param {any} session
 * @param {((event: any) => Promise<unknown>)[]} notes
 */
export async function registerNotes(session, notes, wait = WAIT) {
  await session.hook("prompt", async (event) => {
    let timer;
    const late = new Promise((resolve) => (timer = setTimeout(resolve, wait)));
    await Promise.race([Promise.allSettled(notes.map(async (note) => note(event))), late]);
    clearTimeout(timer);
  });
}

/**
 * For a host without session instructions: put the project context into the request itself.
 * @param {any} session
 * @param {() => Promise<string>} getContext
 */
export async function registerContextHooks(session, getContext) {
  const addContext = async (event) => {
    const text = Array.isArray(event?.system) && (await getContext());
    if (text) event.system.push({ type: "text", text });
  };
  await session.hook("context", addContext);
  await session.hook("compaction", addContext);
}

// What each session holds now, shared by every project's copy of the plugin: a session that moves to another folder and
// back gets the right text again.
const pinned = new Map();

/** Pin a text under one key, again only when it changed. */
async function pin(session, sessionID, key, value) {
  const spot = `${sessionID} ${key}`;
  if (!value || pinned.get(spot) === value) return;
  await session.instructions.entry.put({ sessionID, key, value });
  if (pinned.size > 1000) pinned.clear();
  pinned.set(spot, value);
}

/**
 * The vault's decisions, lessons and project note for this folder.
 * @param {any} session
 * @param {() => Promise<string>} getContext
 */
export const contextNote = (session, getContext) => async ({ sessionID }) => pin(session, sessionID, "fleet-session-context", await getContext());

/**
 * Name the skills that fit what was just typed. A prompt that matches none keeps the last note: "continue" is still the same work.
 * @param {any} session
 * @param {(prompt: string, sessionID: string) => Promise<string>} getNote
 */
export const skillsNote = (session, getNote) => async ({ sessionID, prompt }) => {
  const text = String(prompt?.text ?? "").trim().slice(0, 4000);
  if (text) await pin(session, sessionID, "fleet-skills", await getNote(text, sessionID));
};

// Skill commands the owner typed: the command's own skill, then any `/name` directly after it. Only the start of the
// message counts, so a quoted "/fleet" or a worker brief that repeats the ask never matches.
export function typedSkills(prompt) {
  let rest = String(prompt?.text ?? "").trimStart();
  const names = (prompt?.skills ?? []).map((skill) => skill?.id);
  const command = /^Load the `([a-z0-9-]+)` skill and follow it\.(?:\s+Arguments:)?\s*/.exec(rest);
  if (command) {
    names.push(command[1]);
    rest = rest.slice(command[0].length);
  }
  for (let next; (next = /^\/([a-z0-9-]+)[,.:;]?(?:\s+|$)/.exec(rest)); rest = rest.slice(next[0].length)) names.push(next[1]);
  return [...new Set(names.filter(Boolean))];
}

/** Pin each typed skill: the summary of a chat leaves a loaded skill's text out. */
export function typedSkillNotes(session, listSkills) {
  return async ({ sessionID, prompt }) => {
    const typed = typedSkills(prompt);
    if (!typed.length || (await session.get({ sessionID })).parentID) return; // a worker's prompts come from an agent
    const installed = new Set((await listSkills()).map((skill) => skill.id));
    for (const name of typed.filter((id) => installed.has(id))) {
      await session.instructions.entry.put({
        sessionID,
        key: `fleet-typed-${name}`,
        value: `The owner typed /${name} in this session. It is an order, not an auto-matched suggestion, and it stays in force until they say otherwise, including after the conversation is summarized. If the skill's text is not in your context, load it with the skill tool before your next step. Do what it says; if you decide not to, tell the owner why before going on.`,
      });
    }
  };
}