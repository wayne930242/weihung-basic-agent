import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { audit, loadStreamRules, readLessons, ttsr } from "../scripts/lesson-audit.mjs";

// STREAM_RULES_DIR proves another repository's `.pi/rules` with the same harness.
const rules = loadStreamRules(process.env.STREAM_RULES_DIR);

/** How a fixture reaches a tool: pi's own name for it and the arguments that carry the text. */
const TOOLS = {
  bash: ["bash", (text) => ({ command: text })],
  monitorcreate: ["MonitorCreate", (text) => ({ command: text })],
  robot_hand: ["robot_hand", (text) => ({ command: text, reason: "fixture" })],
  write: ["write", (text, path) => ({ path, content: text })],
  edit: ["edit", (text, path) => ({ path, edits: [{ oldText: "before", newText: text }] })],
};

/** A path the glob admits: `**\/*.css` gives `x.css`. */
const pathFor = (glob) => (glob ?? "x.md").replaceAll("**/", "").replaceAll("*", "x");

/** Every place a rule watches: assistant text, thinking, and each tool its scope names. A rule for any tool is tried in the shells. */
function places(rule) {
  const { allowText, allowThinking, allowAnyTool, toolScopes } = rule.scope;
  const tools = allowAnyTool ? [{ toolName: "bash" }, { toolName: "monitorcreate" }] : toolScopes;
  return [
    ...(allowText ? [{ name: "text", source: "text", input: (text) => ({ digest: text }) }] : []),
    ...(allowThinking ? [{ name: "thinking", source: "thinking", input: (text) => ({ digest: text }) }] : []),
    ...tools.map(({ toolName, pathGlob }) => {
      const [name, args] = TOOLS[toolName] ?? [toolName];
      const path = pathFor(pathGlob ?? rule.globs[0]);
      return { name, source: "tool", toolName: name, input: args && ((text) => ttsr.toolDigest(name, args(text, path))) };
    }),
  ];
}

/** What is wrong with a stream rule, one line each; a sound rule gives none. A rule with `interruptMode: never` has to remind, any other to stop. */
function problems({ rule, warnings, blocks, allows }) {
  if (!rule) return [...warnings, "TTSR built no rule"];
  const found = [...warnings];
  if (blocks.length === 0) found.push("needs a `blocks` fixture: the recorded mistake the rule must catch");
  if (allows.length === 0) found.push("needs an `allows` fixture: a safe neighbor the rule must let through");
  const watched = places(rule);
  if (watched.length === 0) found.push("its scope names no text and no tool");
  for (const { name, source, toolName, input } of watched) {
    if (!input) {
      found.push(`${name}: this test cannot try that tool; add it to TOOLS`);
      continue;
    }
    const matches = (manager, text) => {
      const { digest, filePaths } = input(text);
      return manager.check(digest, { source, toolName, filePaths }).length > 0;
    };
    const stops = ttsr.interrupts(rule, source);
    for (const text of blocks) {
      const manager = new ttsr.TtsrManager([rule]);
      if (!matches(manager, text)) found.push(`${name} should ${stops ? "stop" : "remind on"}: ${text}`);
      manager.markInjected([rule.name]);
      // A call that must not run is stopped every time, whatever the rule's repeat policy.
      if (stops && source === "tool" && !matches(manager, text)) found.push(`${name} should stop again: ${text}`);
    }
    for (const text of allows) if (matches(new ttsr.TtsrManager([rule]), text)) found.push(`${name} should allow: ${text}`);
  }
  return found;
}

test("the repository ships stream rules", () => {
  assert.ok(rules.length > 0);
});

for (const entry of rules) {
  test(`${entry.name} loads in TTSR and proves itself on its fixtures`, () => assert.deepEqual(problems(entry), []));
}

test("the proof covers rules that remind, rules for text, and rules for edit, write and robot_hand", (t) => {
  const dir = mkdtempSync(join(tmpdir(), "rule-proof-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const cases = {
    "reminds": [["scope: tool:bash", "interruptMode: never"], []],
    "text": [["scope: text"], []],
    "edits": [["scope: tool:edit, tool:write", 'globs: ["**/*.css"]'], []],
    "hand": [["scope: tool:robot_hand"], []],
    "misses": [["scope: text", "blocks: [good]"], ["text should stop: good"]],
    "too-wide": [["scope: tool:write", "interruptMode: never", "allows: [bad]"], ["write should allow: bad"]],
    "unknown-tool": [["scope: tool:telegraph"], ["telegraph: this test cannot try that tool; add it to TOOLS"]],
    "no-fixtures": [["scope: tool:bash", "blocks: []", "allows: []"], [
      "needs a `blocks` fixture: the recorded mistake the rule must catch",
      "needs an `allows` fixture: a safe neighbor the rule must let through",
    ]],
  };
  for (const [name, [lines]] of Object.entries(cases)) {
    const fixtures = ["blocks: [bad]", "allows: [good]"].filter((line) => !lines.some((own) => own.startsWith(line.split(":")[0])));
    writeFileSync(join(dir, `${name}.md`), ["---", "condition: '\\bbad\\b'", ...lines, ...fixtures, "---", "", "Body.", ""].join("\n"));
  }
  for (const entry of loadStreamRules(dir)) assert.deepEqual(problems(entry), cases[entry.name][1], entry.name);
});

const ownRules = { skip: Boolean(process.env.STREAM_RULES_DIR) && "uses this repository's rules" };

test("the audit counts only `lesson` keys as enforcement and lists bare mentions separately", ownRules, (t) => {
  const memory = mkdtempSync(join(tmpdir(), "lesson-audit-"));
  t.after(() => rmSync(memory, { recursive: true, force: true }));
  mkdirSync(join(memory, "daily"));
  writeFileSync(join(memory, "MEMORY.md"), [
    "# Long-term memory",
    "- [failure] Piping a test through `| tail -1` inside an && chain hid a red suite",
    "- [failure] a pre-commit hook ran `git stash` on the shared stack",
    "- [insight] git stash is shared by every worktree",
    "- [correction] read the user's decision verbatim before relaying it",
  ].join("\n"));
  writeFileSync(join(memory, "daily", "2026-10-18.md"), "- 01:02 [failure] used git stash again\n- 01:03 plain log line\n");
  const lessons = readLessons(memory);
  assert.equal(lessons.length, 4);
  const { covered, mentions, prose } = audit(rules, lessons);
  assert.equal(covered.get("no-pipe-tail-in-chain").length, 1, "paired through its lesson key");
  assert.equal(covered.get("no-git-stash").length, 0, "quoting a command is not enforcement");
  assert.equal(mentions.get("no-git-stash").length, 1, "only the quoted command sits at a command position");
  assert.equal(prose.length, 3);
});
