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
