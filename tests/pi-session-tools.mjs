import assert from "node:assert/strict";
import { test } from "node:test";
import childTools from "../pi/extensions/child-tools.ts";

const goals = ["goal_complete", "goal_blocked", "goal_wait"];
const list = "codex_list_image_artifacts";
// Pinned releases: pi-goal 0.59.0, pi-codex-image-gen 0.4.0, pi-web-access 0.49.0.
const sizes = new Map([...goals, list, "source_check"].map((name, i) => [name, [888, 1053, 1134, 393, 839][i]]));
function setup({ search = true, argv = [], env = {}, entries = [], extra = ["web_enable"] } = {}) {
  const hooks = {};
  let active = ["read", ...extra, ...sizes.keys()];
  const all = active.map(name => ({ name, exposure: goals.includes(name) ? "model-only" : "direct" }));
  if (search) all.push({ name: "tool_search", exposure: "direct", reachesTools: () => "all" });
  const ctx = { sessionManager: { getBranch: () => entries } };
  const pi = {
    getAllTools: () => all, getActiveTools: () => active, setActiveTools: names => { active = names; },
    on(name, handler) { (hooks[name] ??= []).push(handler); },
  };
  childTools(pi, env, argv);
  function fire(name, data = {}) {
    for (const hook of hooks[name] ?? []) Object.assign(data, hook(data, ctx));
    return data;
  }
  fire("session_start");
  function request(prompt = "", messages = []) {
    fire("before_agent_start", { prompt, systemPromptOptions: {} });
    const head = { role: "system", toolsAdded: active.map(name => ({ name })) };
    return fire("context_with_system", { messages: [head, ...messages] }).messages.flatMap(m => (m.toolsAdded ?? []).map(t => t.name));
  }
  return { fire, request, active: () => active };
}

test("the five idle tools contribute zero of 4307 characters without breaking /goal's preflight", () => {
  const entries = [], h = setup({ entries });
  const tools = h.request("goal_wait source_check codex_list_image_artifacts");
  assert.equal(tools.reduce((sum, name) => sum + (sizes.get(name) ?? 0), 0), 0);
  assert.ok(goals.every(name => h.active().includes(name)));
  const state = status => ({ type: "custom", customType: "goal-state", data: { goal: { status } } });
  entries.push(state("active"));
  assert.deepEqual(h.request().filter(n => goals.includes(n)), goals);
  entries.push(state("paused"));
  assert.ok(!h.request().includes("goal_complete"));
  const contract = { role: "custom", customType: "goal-contract", details: { state: "active" } };
  assert.ok(h.request("", [contract]).includes("goal_wait"));
  entries.push(state("budget_limited"));
  assert.ok(h.request().includes("goal_complete"));
});

test("skills and real tool results restore only the relevant tool, never a mention in output", () => {
  const h = setup();
  h.request();
  const read = path => h.fire("tool_result", { toolName: "read", input: { path }, content: [{ type: "text", text: list }] });
  read("/tmp/example.md");
  assert.ok(!h.request().includes(list));
  read("/skills/imagegen/SKILL.md");
  assert.ok(h.request().includes(list));
  assert.ok(!h.request().includes("source_check"));
  h.fire("tool_result", { toolName: "web_enable" });
  assert.ok(h.request().includes("source_check"));
  assert.ok(setup().request('<skill name="imagegen" location="/x">').includes(list));
  const generation = setup();
  generation.request();
  generation.fire("tool_result", { toolName: "codex_generate_image_artifact" });
  assert.ok(generation.request().includes(list));
});

test("web searches leave source checking inactive, even on resume", () => {
  const entries = [], h = setup({ entries });
  h.request();
  h.fire("tool_result", { toolName: "web_search" });
  assert.ok(!h.request().includes("source_check"));
  entries.push({ type: "message", message: { role: "toolResult", toolName: "web_search" } });
  assert.ok(!setup({ entries }).request().includes("source_check"));
});

test("an unfamiliar goal contract keeps controls visible for text and structured messages", () => {
  for (const content of ["<goal_id>abc</goal_id>", [{ type: "text", text: "<goal_id>abc</goal_id>" }]]) {
    const unknown = { role: "custom", customType: "new-contract", content };
    assert.ok(setup().request("", [unknown]).includes("goal_wait"));
    const paused = { type: "custom", customType: "goal-state", data: { goal: { status: "paused" } } };
    assert.ok(!setup({ entries: [paused] }).request("", [unknown]).includes("goal_wait"));
  }
});

test("exact discovery of an inactive third-party tool gives a usable result and survives reload", () => {
  const entries = [], h = setup({ entries });
  h.request();
  const result = h.fire("tool_result", { toolName: "tool_search", input: { query: list }, details: { loaded: [] }, content: [{ type: "text", text: "No matching tools found." }] });
  assert.ok(h.request().includes(list));
  assert.match(result.content[0].text, /codex_list_image_artifacts/);
  assert.deepEqual(result.details.loaded, [list]);
  entries.push({ type: "message", message: { role: "system", toolsAdded: [{ name: list }] } });
  h.fire("session_start", { reason: "reload" });
  assert.ok(h.request().includes(list));
});

test("older hosts, explicit selections and trimmed auto-exit children keep their behavior", () => {
  for (const params of [{ search: false }, { argv: ["--tools=read,goal_wait"] }]) {
    assert.ok([...sizes.keys()].every(name => setup(params).request().includes(name)));
  }
  const child = setup({ env: { PI_SUBAGENT_AUTO_EXIT: "1" } });
  assert.ok(!child.request().includes(list));
  assert.ok(!child.active().includes("goal_complete"));
});
