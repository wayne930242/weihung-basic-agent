// A subagent that ends by itself starts without the tools subagents never use; a main, an interactive child and a role with its own list keep theirs.
import assert from "node:assert/strict";
import childTools, { UNUSED, UNREAD_SKILLS, withoutUnread } from "../pi/extensions/child-tools.ts";

const ALL = ["read", "bash", "todo", "intercom", "team_work", "ask_user_question", "show_doc", "MonitorCreate"];
function start(env, argv = ["node", "pi"]) {
  let active = [...ALL], sets = 0;
  const hooks = [];
  childTools({ on: (name, run) => name === "session_start" && hooks.push(run), getActiveTools: () => active, setActiveTools: (names) => { active = names; sets++; } }, env, argv);
  for (const run of hooks) run();
  for (const run of hooks) run(); // a reload
  return { active, sets };
}
const child = { PI_SUBAGENT_AUTO_EXIT: "1" };
assert.deepEqual(start(child), { active: ["read", "bash", "todo", "intercom", "MonitorCreate"], sets: 1 });
assert.deepEqual(start({}).active, ALL, "a main");
assert.deepEqual(start({ PI_SUBAGENT_AUTO_EXIT: "0" }).active, ALL, "a child the person drives");
for (const flags of [["--tools", "read,ask_user_question"], ["--tools=read"], ["-t", "read"], ["--exclude-tools", "bash"]]) assert.deepEqual(start(child, ["node", "pi", ...flags]).active, ALL, flags[0]);
for (const name of ["read", "bash", "edit", "write", "todo", "intercom", "mcp", "MonitorCreate", "caller_ping", "subagent_done"]) assert.ok(!UNUSED.has(name), name);

const skill = (name) => `  <skill>\n    <name>${name}</name>\n    <description>Use when x.</description>\n    <location>/s/${name}/SKILL.md</location>\n  </skill>\n`;
const prompt = `Before.\n<available_skills>\n${["coding", "team-work", "memory", "vscode"].map(skill).join("")}</available_skills>\nAfter memory and vscode.`;
const names = (text) => [...text.matchAll(/<name>([^<]+)/g)].map((m) => m[1]);
assert.deepEqual(names(withoutUnread(prompt, "Fix it.")), ["coding"]);
assert.deepEqual(names(withoutUnread(prompt, "Load team-work first; in-memory cache.")), ["coding", "team-work", "memory"].filter((n) => n !== "memory"));
assert.equal(withoutUnread(prompt, "x").replace(/ {2}<skill>[^]*<\/skill>\n/, ""), "Before.\n<available_skills>\n</available_skills>\nAfter memory and vscode.");
for (const name of ["coding", "anchorloop", "agent-terse", "inspecting", "weihung-voice", "polishing-prose", "ego-browser"]) assert.ok(!UNREAD_SKILLS.has(name), name);

const hooks = {};
childTools({ on: (name, run) => { hooks[name] = run; }, getActiveTools: () => [], setActiveTools() {} }, child, ["node", "pi"]);
const first = hooks.before_agent_start({ prompt: "Use team-work.", systemPrompt: prompt }).systemPrompt;
assert.deepEqual(names(first), ["coding", "team-work"]);
assert.equal(hooks.before_agent_start({ prompt: "Go on, see vscode.", systemPrompt: prompt }).systemPrompt, first, "later turns keep the list");
console.log("child-tools: ok");
