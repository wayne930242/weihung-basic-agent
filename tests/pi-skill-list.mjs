import assert from "node:assert/strict";
import { test } from "node:test";
import { formatSkillsForPrompt } from "@earendil-works/pi-coding-agent";
import manifest from "../package.json" with { type: "json" };
import childTools from "../pi/extensions/child-tools.ts";

// Exercise the installed entry point. Without it, pi sends the original sections.
const entry = manifest.pi.extensions.find(path => path.endsWith("/skill-list.ts"));
const extension = entry && (await import(new URL(`../${entry}`, import.meta.url))).default;
function session(env = {}) {
  const hooks = {};
  extension?.({ on: (name, run) => { hooks[name] = run; } }, env);
  return messages => hooks.context_with_system?.({ messages })?.messages ?? messages;
}
const section = (skills, tool) => `<skills>\n${formatSkillsForPrompt(skills, tool).trim()}\n</skills>`;
const system = skills => ({ role: "system", content: "", sections: { skills } });
const skill = (name, filePath, description = `Use for ${name}.`) => ({ name, filePath, description });
const skills = [
  skill("first", "/a & b/first/SKILL.md", `Read 'this' & "that".\nNext: </skills> 中文`),
  skill("second", "/a & b/second/SKILL.md"),
  skill("alias", "/a & b/other name/SKILL.md"),
  skill("nested", "/a & b/sub/nested/SKILL.md"),
  skill("win", String.raw`C:\My Skills\win\SKILL.md`),
  skill("share", String.raw`\\host\share\here\SKILL.md`),
  skill("standalone", "/lib/my skill.md"),
];

// Reconstruct paths as instructed, not by looking up a skill's original location.
function readList(text) {
  const rows = [];
  let file;
  for (const line of text.split("\n")) {
    if (line.startsWith("File: ")) file = line.slice(6);
    if (!line.startsWith("- ")) continue;
    const [, name, description] = line.match(/^- ([^:]+): (.*)$/);
    const plain = description.replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&amp;", "&");
    rows.push(skill(name, file.replace("{name}", () => name), plain));
  }
  return rows;
}

test("one line per visible skill; shared folder once, instructions and exact file targets retained", () => {
  for (const reader of ["read", "bash", "indirect"]) {
    const xml = section([...skills, { ...skill("hidden", "/secret.md"), disableModelInvocation: true }], reader);
    const text = session()([system(xml)])[0].sections.skills;
    assert.ok(text.startsWith(xml.split("<available_skills>")[0]));
    assert.ok(text.length < xml.length);
    assert.equal(text.split("/a & b/{name}/SKILL.md").length, 2);
    assert.doesNotMatch(text, /<skill>|hidden|secret\.md/);
    assert.deepEqual(readList(text), skills.map(s => ({ ...s, description: s.description.replace("\n", " ") })));
  }
});

test("child selection and layer skills survive; only request sections change, including patches", () => {
  const hooks = {};
  childTools({ on: (name, run) => { hooks[name] = run; } }, { PI_SUBAGENT_AUTO_EXIT: "1" }, ["pi", "--tools=read"]);
  const project = skill("project", "/layer/project/SKILL.md");
  const run = session();
  let previous;
  for (const prompt of ["Check it", "Use vscode"]) {
    const systemPromptOptions = { skills: [project, skill("vscode", "/vscode/SKILL.md")] };
    hooks.before_agent_start({ prompt, systemPromptOptions }, { sessionManager: { getBranch: () => [] } });
    const original = [
      { ...system(section(skills)), toolsAdded: [{ name: "read" }] },
      { role: "user", content: '<skill name="vscode">manual /skill: expansion</skill>' },
      { ...system(section(systemPromptOptions.skills)), toolsRemoved: [{ name: "bash" }] },
      system(null),
    ];
    const snapshot = structuredClone(original);
    const result = run(original);
    assert.deepEqual(original, snapshot, "recorded XML is still available to evals and loaded");
    assert.deepEqual(readList(result[2].sections.skills), [project]);
    assert.equal(readList(result[0].sections.skills).length, skills.length);
    snapshot[0].sections.skills = result[0].sections.skills;
    snapshot[2].sections.skills = result[2].sections.skills;
    assert.deepEqual(result, snapshot);
    assert.deepEqual(run(result), result);
    if (previous) assert.deepEqual(result, previous);
    previous = result;
  }
});

test("unknown format anywhere leaves the entire section alone; one switch restores pi", () => {
  const xml = section(skills);
  const run = session();
  for (const changed of [xml.replace("<available_skills>", "<catalog>"), xml.replace("<name>alias", "<id>alias"),
    xml.replace("</available_skills>", "more instructions\n</available_skills>"), xml.slice(0, -10), "custom"]) {
    assert.equal(run([system(changed)])[0].sections.skills, changed);
  }
  assert.equal(session({ PI_COMPACT_SKILLS: "0" })([system(xml)])[0].sections.skills, xml);
});
