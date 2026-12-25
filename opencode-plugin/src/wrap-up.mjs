// "Wrap up", typed by the owner, outlives a memory cut.
// A session can work for hours past the first "finish up" when the words sit in a part of the chat that was summarized
// away. A session instruction is repeated after every summary.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { FLEET_ROOT } from "./hook-runner.mjs";

const KEY = "fleet-wrap-up";
const WORDS = JSON.parse(readFileSync(join(FLEET_ROOT, "hooks", "wrap-up.json"), "utf8"));
const [ENDING, NOT_YET, NUDGE] = [WORDS.ending, WORDS.notYet, WORDS.nudge].map((words) => new RegExp(words, "i"));

export const isWrapUp = (text) => text.length <= WORDS.longest && ENDING.test(text) && !NOT_YET.test(text);

export const wrapUpNote = (text, when) =>
  `The owner said at ${when}: ${JSON.stringify(text)}. That is an order to end, and it holds until they ask for something new. Finish only what those words name. Merge or save what is already proven, say in one short message what is done and what is not, then stop. Start no new helper, review, check, feature or clean-up, and do not wait for one that only adds certainty.`;

/** @param {any} session */
export function wrapUp(session, now = () => new Date()) {
  const clean = new Set(); // sessions known to have no pin: a restart forgets this, never the pin
  return async ({ sessionID, prompt, metadata }) => {
    const text = String(prompt?.text ?? "").trim();
    if (!text || metadata?.sessionOrigin) return; // sent by another session, not typed by the owner
    const ending = isWrapUp(text);
    if (!ending && (NUDGE.test(text) || clean.has(sessionID))) return;
    if ((await session.get({ sessionID })).parentID) return; // a worker's prompts come from an agent
    const entry = session.instructions.entry;
    if (!ending) {
      clean.add(sessionID);
      return entry.remove({ sessionID, key: KEY });
    }
    clean.delete(sessionID);
    const when = now().toLocaleString("en-US", { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
    await entry.put({ sessionID, key: KEY, value: wrapUpNote(text, when) });
  };
}
