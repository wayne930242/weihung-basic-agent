// A subagent that ends by itself starts without the tools subagents never use; a main, an interactive child and a role with its own list keep theirs.
import assert from "node:assert/strict";
import childTools, { UNUSED } from "../pi/extensions/child-tools.ts";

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
console.log("child-tools: ok");
