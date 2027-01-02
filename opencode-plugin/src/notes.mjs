// What Fleet tells a chat: what this request needs, and their own words after a memory cut.
// Notes are session instructions: they reach every provider, and OpenCode repeats them after each summary by itself.
import { createHash } from "node:crypto";
import { ask } from "./run.mjs";

const WAIT = 1500; // a slow hook never holds up what the user typed
const KEPT = 60; // tool calls remembered per request

/** What they typed, with a skill command written the way they typed it: `/name the rest`. */
export function typed(prompt) {
  const text = String(prompt?.text ?? "").trim();
  const command = /^Load the `([\w-]+)` skill and follow it\.(?:\s+Arguments:)?\s*/.exec(text);
  const names = [command?.[1], ...(prompt?.skills ?? []).map((skill) => skill?.id)].filter((name) => name && !text.startsWith(`/${name}`));
  return [...new Set(names)].map((name) => `/${name} `).join("") + (command ? text.slice(command[0].length) : text);
}

const inTime = (work) => {
  let timer;
  const late = new Promise((resolve) => (timer = setTimeout(resolve, WAIT, "")));
  return Promise.race([work.catch(() => ""), late]).finally(() => clearTimeout(timer));
};

/**
 * @param {any} ctx the plugin's host
 * @param {typeof ask} hook
 */
export async function registerNotes(ctx, _root, hook = ask) {
  const session = ctx?.session;
  if (!session?.hook || !session.instructions?.entry?.put) return;
  const work = new Map(); // chat -> the tools it used for the request it works on
  const helper = async (sessionID) => Boolean((await session.get?.({ sessionID }))?.parentID);
  const folder = async (sessionID) => (await session.get?.({ sessionID }))?.location?.directory ?? ctx.location?.directory ?? process.cwd();
  // The last thing the agent said: what the user's next message is about. OpenCode gives a plugin no message list, only
  // the chat as the model gets it, oldest first; reading only a list, no reply was ever seen there.
  const newest = async (sessionID) => {
    if (session.message?.list) return (await session.message.list({ sessionID, limit: 5, order: "desc", type: "assistant" }))?.data ?? [];
    return ((await session.context?.({ sessionID })) ?? []).filter((message) => message?.type === "assistant").reverse();
  };
  const reply = async (sessionID) => {
    const said = (await newest(sessionID)).map((message) => (message?.content ?? []).filter((part) => part?.type === "text").map((part) => part.text).join("\n"));
    return said.find((text) => text.trim()) ?? "";
  };
  const pin = (sessionID, key, value) => session.instructions.entry.put({ sessionID, key, value });

  await session.hook("prompt", async ({ sessionID, prompt, metadata }) => {
    const text = typed(prompt);
    if (!text) return;
    const isHelper = (await helper(sessionID)) || Boolean(metadata?.sessionOrigin); // written by an agent, not by the user
    const answers = isHelper ? {} : { did: work.get(sessionID) ?? [], got: await inTime(reply(sessionID)) };
    if (work.size > 500) work.clear();
    if (!isHelper) work.set(sessionID, []);
    const note = await inTime(hook("prompt", { sessionID, prompt: text, helper: isHelper, cwd: await folder(sessionID), ...answers }));
    if (note) await pin(sessionID, `fleet-${createHash("sha256").update(note).digest("hex").slice(0, 8)}`, note);
  });

  // Before the summary is written, so that it already stands there when the chat goes on.
  await session.hook("compaction", async ({ sessionID }) => {
    if (await helper(sessionID)) return;
    const words = await inTime(hook("cut", { sessionID }));
    if (words) await pin(sessionID, "fleet-words", words);
  });

  await ctx.tool?.hook?.("execute.before", (call) => {
    const did = work.get(call?.sessionID);
    if (did) work.set(call.sessionID, [...did.slice(1 - KEPT), [String(call.tool), JSON.stringify(call.input ?? {}).slice(0, 4000)]]);
  });
}
