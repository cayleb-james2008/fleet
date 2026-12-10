// Both primary requests and compaction must see the same project context.
export async function registerContextHooks(session, getContext) {
  const addContext = (event) => {
    const text = getContext();
    if (text && Array.isArray(event?.system)) {
      event.system.push({ type: "text", text });
    }
  };
  await session.hook("context", addContext);
  await session.hook("compaction", addContext);
}
