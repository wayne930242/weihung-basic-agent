// A subagent that ends by itself starts without the tools subagents never use; a main, an interactive child and a role with its own list keep theirs.
import assert from "node:assert/strict";
import childTools, { UNUSED, UNREAD_SKILLS } from "../pi/extensions/child-tools.ts";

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
assert.deepEqual(start(child), { active: ["read", "bash", "todo", "intercom", "ask_user_question", "MonitorCreate"], sets: 1 });
assert.deepEqual(start({}).active, ALL, "a main");
assert.deepEqual(start({ PI_SUBAGENT_AUTO_EXIT: "0" }).active, ALL, "a child the person drives");
for (const flags of [["--tools", "read,ask_user_question"], ["--tools=read"], ["-t", "read"], ["--exclude-tools", "bash"]]) assert.deepEqual(start(child, ["node", "pi", ...flags]).active, ALL, flags[0]);
for (const name of ["read", "bash", "edit", "write", "todo", "intercom", "mcp", "MonitorCreate", "caller_ping", "subagent_done", "ask_user_question", "LoopCreate", "LoopUpdate"]) assert.ok(!UNUSED.has(name), name);

for (const name of ["coding", "anchorloop", "agent-terse", "inspecting", "weihung-voice", "polishing-prose", "ego-browser"]) assert.ok(!UNREAD_SKILLS.has(name), name);

/** One session; `run` is one agent run, with options built anew as pi does, and gives the skills it leaves and what the handler returns. */
function session(history = []) {
  const hooks = {};
  childTools({ on: (name, run) => { hooks[name] = run; }, getActiveTools: () => [], setActiveTools() {} }, child, ["node", "pi"]);
  const ctx = { sessionManager: { getBranch: () => history } };
  return (prompt) => {
    const systemPromptOptions = { skills: ["coding", "team-work", "memory", "vscode"].map((name) => ({ name })) };
    const returned = hooks.before_agent_start({ prompt, systemPrompt: "x", systemPromptOptions }, ctx);
    assert.equal(returned, undefined, "a returned prompt is forced whole and costs the cached conversation");
    return systemPromptOptions.skills.map((s) => s.name);
  };
}
assert.deepEqual(session()("Fix it."), ["coding"]);
assert.deepEqual(session()("Load team-work first; in-memory cache."), ["coding", "team-work"]);
const run = session();
run("Use team-work.");
assert.deepEqual(run("Go on, see vscode."), ["coding", "team-work"], "later runs keep the list");
const first = { type: "message", message: { role: "user", content: [{ type: "text", text: "Use team-work." }] } };
assert.deepEqual(session([{ type: "model_change" }, first])("Go on, see vscode."), ["coding", "team-work"], "so does a reload or a resume");
console.log("child-tools: ok");
