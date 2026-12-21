// Both primary requests and compaction must see the same project context.
const userPrompts = (messages) =>
  (Array.isArray(messages) ? messages : [])
    .filter((m) => m?.role === "user")
    .map((m) => (typeof m.content === "string" ? m.content : (m.content ?? []).map((p) => (p?.type === "text" ? p.text : "")).join(" ")).slice(0, 4000))
    .filter((text) => text.trim())
    .slice(-20);

export async function registerContextHooks(session, getContext, getSkills = (_prompts, _sessionID) => "") {
  const addContext = (event) => {
    if (!Array.isArray(event?.system)) return;
    for (const text of [getContext(), getSkills(userPrompts(event.messages), event.sessionID)]) {
      if (text) event.system.push({ type: "text", text });
    }
  };
  await session.hook("context", addContext);
  await session.hook("compaction", addContext);
}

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

// Pin each typed skill as a session instruction. Compaction leaves a loaded skill's text out of its summary, and text
// added by the context hook above does not reach Claude Agent sessions. Session instructions survive one and reach both.
export async function registerTypedSkills(session, listSkills) {
  const pin = async ({ sessionID, prompt }) => {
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
  // Not awaited: a slow or failed pin must never hold up or reject the owner's prompt.
  await session.hook("prompt", (event) => void pin(event).catch(() => {}));
}
