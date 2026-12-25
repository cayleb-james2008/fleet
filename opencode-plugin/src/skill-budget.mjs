// The skill list goes into every session and every helper, so each line of it has a budget.
// Before this, 62 descriptions cost 7,000 tokens at every start, and every added skill made all sessions dearer.
// The full text stays in SKILL.md; the skill router reads it there.
const BUDGET = 220;
const TRIGGER = /^(?:use|load|trigger|required|mandatory|always|do not|not for)\b/i;

/** The first sentence says what a skill does; the first "Use when ..." sentence says when. Keep those, within the budget. */
export function brief(description, budget = BUDGET) {
  const text = String(description).replace(/\s+/g, " ").trim();
  if (text.length <= budget) return text;
  const sentences = text.match(/[^.!?]+(?:[.!?](?!\s|$)[^.!?]*)*[.!?]*\s*/g) ?? [text];
  const first = sentences[0].trim();
  const when = sentences.slice(1).find((sentence) => TRIGGER.test(sentence.trim()))?.trim() ?? "";
  const both = when && first.length < budget * 0.6 ? `${first} ${when}` : first;
  if (both.length <= budget) return both;
  return `${both.slice(0, budget - 1).replace(/[\s,;:(]+\S*$/, "")}…`;
}

const listed = (skills) => skills.filter((skill) => skill.description && skill.autoinvoke !== false);
const FAMILY = / Also: [\w-]+(?:, [\w-]+)*\.$/;
const tooLong = (skills) => listed(skills).some((skill) => skill.description.replace(FAMILY, "").length > BUDGET);

/** Skills named "<other skill>-..." are listed as one family on that skill's line, still loadable by name. */
export function budgetSkills(skills) {
  const all = listed(skills.list());
  const ids = new Set(all.map((skill) => skill.id));
  const families = new Map();
  for (const { id } of all) {
    const head = [...ids].find((other) => id.startsWith(`${other}-`));
    if (head) families.set(head, [...(families.get(head) ?? []), id]);
  }
  const members = new Set([...families.values()].flat());
  for (const { id } of all) {
    skills.update(id, (skill) => {
      if (members.has(id)) skill.autoinvoke = false;
      else {
        const family = families.has(id) ? ` Also: ${families.get(id).join(", ")}.` : (FAMILY.exec(skill.description)?.[0] ?? "");
        skill.description = brief(skill.description.replace(FAMILY, "")) + family;
      }
    });
  }
}

/**
 * The host adds the skills it finds on disk after every plugin's setup, and a budget only counts for what was added before
 * it. So look again and again right after setup, because a reload would otherwise send the long list to every session at
 * work, and once at every prompt.
 * @param {any} ctx
 */
export async function registerSkillBudget(ctx) {
  if (!ctx?.skill?.transform || !ctx?.skill?.list || !ctx?.session?.hook) return;
  const shorten = async () => {
    try {
      if (tooLong((await ctx.skill.list()).data)) await ctx.skill.transform(budgetSkills);
    } catch {
      // the long list works too
    }
  };
  await ctx.session.hook("prompt", shorten);
  void (async () => {
    for (let waited = 0, pause = 50; waited < 10_000; waited += pause) {
      pause = waited < 2000 ? 50 : 500;
      await new Promise((resolve) => { setTimeout(resolve, pause).unref?.(); });
      await shorten();
    }
  })();
}
