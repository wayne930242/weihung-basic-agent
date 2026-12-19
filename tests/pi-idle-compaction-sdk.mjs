import assert from "node:assert/strict";
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { findPackageJSON } from "node:module";
import { tmpdir } from "node:os";
import { delimiter, dirname, join } from "node:path";
import test from "node:test";
import { setImmediate } from "node:timers/promises";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = new URL("../", import.meta.url);
const manifest = JSON.parse(readFileSync(new URL("package.json", root), "utf8"));
const extensions = manifest.pi.extensions.filter((p) => p.endsWith("compaction.ts"))
  .map((p) => fileURLToPath(new URL(p, root)));

// Resolve the installed host and its own pi-ai, even in a worktree without node_modules.
const cli = process.env.PATH.split(delimiter).map((dir) => join(dir, "pi")).find(existsSync);
const sdk = findPackageJSON("@earendil-works/pi-coding-agent", cli ? realpathSync(cli) : import.meta.url);

function loadPackage(manifest) {
  const { main } = JSON.parse(readFileSync(manifest, "utf8"));
  return import(pathToFileURL(join(dirname(manifest), main)));
}

async function offlineSession(t, provider, beforeCompact = () => {}, options = {}) {
  const home = mkdtempSync(join(tmpdir(), "pi-idle-compaction-"));
  const agentDir = join(home, ".pi/agent");
  const env = { HOME: home, PI_CODING_AGENT_DIR: agentDir, PI_OFFLINE: "1" };
  for (const [name, value] of Object.entries(env)) {
    const before = process.env[name];
    process.env[name] = value;
    t.after(() => {
      if (before === undefined) delete process.env[name];
      else process.env[name] = before;
    });
  }
  t.after(() => rmSync(home, { recursive: true, force: true }));
  const network = t.mock.method(globalThis, "fetch", () => { throw new Error("Unexpected network request"); });
  t.after(() => assert.equal(network.mock.callCount(), 0));
  const {
    createAgentSession, DefaultResourceLoader, ModelRuntime, SessionManager, SettingsManager, VERSION,
  } = await loadPackage(sdk);
  const {
    fauxAssistantMessage, fauxProvider, InMemoryCredentialStore,
  } = await loadPackage(findPackageJSON("@earendil-works/pi-ai", sdk));
  t.diagnostic(`pi ${VERSION}, offline`);

  const id = "gpt-6.3-astra";
  const faux = fauxProvider({ provider, models: [{ id, contextWindow: 272_000, reasoning: true }] });
  faux.getModel().headers = { "X-Local": "override" };
  // Exercise request-time routing without loading credentials from disk.
  faux.provider.auth.apiKey.resolve = async () => ({
    auth: { apiKey: "offline", headers: { "X-Route": "fixture" }, baseUrl: "https://offline.invalid" },
  });
  const modelRuntime = await ModelRuntime.create({
    credentials: new InMemoryCredentialStore(), modelsPath: null, refreshOnCreate: false,
  });
  modelRuntime.registerNativeProvider(faux.provider);
  const settingsManager = SettingsManager.inMemory({
    compaction: { enabled: true, modelOverrides: { [`${provider}/${id}`]: { reserveTokens: 27_200 } } },
    cacheWarming: "off", retry: { enabled: !!options.retry, maxRetries: 1, baseDelayMs: 1,
      provider: { timeoutMs: 1234, maxRetries: 2, maxRetryDelayMs: 3456 } },
    websocketConnectTimeoutMs: 2345,
  });
  const resourceLoader = new DefaultResourceLoader({
    cwd: home, agentDir, settingsManager,
    noExtensions: true, noSkills: true, noPromptTemplates: true, noThemes: true, noContextFiles: true,
    additionalExtensionPaths: extensions,
    extensionFactories: [(pi) => {
      pi.on("session_before_compact", beforeCompact);
      options.setup?.(pi);
    }],
    // Like the installed Jev fork, filter preparation before basic sees it.
    extensionsOverride: (base) => ({ ...base, extensions: [...base.extensions].sort((a, b) =>
      Number(extensions.includes(a.path)) - Number(extensions.includes(b.path))) }),
  });
  await resourceLoader.reload();
  assert.deepEqual(resourceLoader.getExtensions().errors, []);
  const { session } = await createAgentSession({
    cwd: home, agentDir, settingsManager, resourceLoader, modelRuntime, model: faux.getModel(), thinkingLevel: "high",
    sessionManager: SessionManager.create(home, join(home, "sessions")), noTools: true,
  });
  t.after(async () => {
    try { await session.extensionRunner.emit({ type: "session_shutdown", reason: "quit" }); }
    finally { session.dispose(); }
  });
  if (!options.retry) t.mock.timers.enable({ apis: ["setTimeout"] });
  const errors = [];
  await session.bindExtensions({ onError: (error) => errors.push(error) });
  t.after(() => assert.deepEqual(errors, []));
  const branch = () => session.sessionManager.getBranch();
  const summaries = () => branch().filter((entry) => entry.type === "compaction");
  return { session, faux, reply: fauxAssistantMessage, branch, summaries };
}

for (const provider of ["openai-codex", "openai"]) {
  test(`${provider}: one child result crosses Astra's native threshold, one summary`, { timeout: 10_000 }, async (t) => {
    const releaseIdle = Promise.withResolvers();
    const starts = [];
    const { session, faux, reply } = await offlineSession(t, provider, async ({ reason }) => {
      starts.push(reason);
      // ctx.compact() enters as manual. Let that older preparation finish last.
      if (reason === "manual") await releaseIdle.promise;
    });
    const child = {
      customType: "subagent_result", details: { id: "child-1" }, display: true, content: "done".repeat(21_000),
    };
    const deliveredAt = [];
    faux.setResponses([
      reply("ready"), reply("waiting"),
      ({ messages }) => {
        for (const m of messages) {
          if (m.role === "user" && m.content[0]?.text === child.content) deliveredAt.push(session.getContextUsage().tokens);
        }
        return reply("received");
      },
      reply("native summary"), reply("stale idle summary"),
    ]);
    // Two turns leave an older prefix that can already be summarized at idle.
    await session.prompt("Start work");
    await session.prompt("data".repeat(230_000));
    const idle = session.getContextUsage().tokens;
    assert.ok(session.isIdle && idle > 200_000 && idle < 244_800);
    t.mock.timers.tick(100);
    await setImmediate();
    try {
      await session.sendCustomMessage(child, { triggerTurn: true, deliverAs: "steer" });
    } finally {
      releaseIdle.resolve();
      await session.waitForIdle();
    }
    t.mock.timers.tick(100);
    await setImmediate();
    await session.waitForIdle();
    const entries = readFileSync(session.sessionFile, "utf8").trim().split("\n").map((line) => JSON.parse(line));
    const results = entries.filter((entry) => entry.type === "custom_message" && entry.customType === child.customType);
    const summaries = entries.filter((entry) => entry.type === "compaction");
    t.diagnostic(`idle ${idle}, child ${deliveredAt}, summaries ${summaries.map((s) => s.tokensBefore)}`);
    assert.equal(deliveredAt.length, 1);
    assert.ok(deliveredAt[0] > 244_800 && deliveredAt[0] < 272_000);
    assert.deepEqual(results.map((result) => result.details.id), [child.details.id]);
    assert.deepEqual(summaries.map((s) => s.summary), ["native summary"]);
    assert.ok(summaries[0].tokensBefore >= deliveredAt[0]);
    assert.equal(summaries[0].firstKeptEntryId, results[0].id);
    assert.deepEqual(starts, ["threshold"]);
    assert.equal(faux.state.callCount, 4);
  });
}

async function sessionWithHistory(t) {
  const attempts = [];
  const { session, faux, reply } = await offlineSession(t, "openai-codex", (event) => {
    attempts.push([event.reason, event.customInstructions, event.willRetry]);
  });
  faux.setResponses([reply("ready"), reply("waiting")]);
  await session.prompt("Start work");
  await session.prompt("data".repeat(21_000));
  return { session, faux, reply, attempts };
}

test("Astra keeps manual compaction instructions", { timeout: 10_000 }, async (t) => {
  const { session, faux, reply, attempts } = await sessionWithHistory(t);
  faux.setResponses([reply("manual summary")]);
  const result = await session.compact("Keep decisions");
  assert.equal(result.summary, "manual summary");
  assert.deepEqual(attempts, [["manual", "Keep decisions", false]]);
});

test("Astra recovers from overflow with one compact-and-retry", { timeout: 10_000 }, async (t) => {
  const { session, faux, reply, attempts } = await sessionWithHistory(t);
  faux.setResponses([
    reply("", { stopReason: "error", errorMessage: "Your input exceeds the context window of this model" }),
    reply("overflow summary"), reply("recovered"),
  ]);
  await session.prompt("Continue");
  assert.equal(session.getLastAssistantText(), "recovered");
  assert.deepEqual(attempts, [["overflow", undefined, true]]);
});

const retained = "tail".repeat(21_000);
const user = (content) => ({ role: "user", content, timestamp: Date.now() });
const request = ({ messages }) => messages.at(-1).content[0].text;
const call = (name, path) => ({ type: "toolCall", id: path, name, arguments: { path } });
const threshold = (session) => session._runAutoCompaction("threshold", false);
const failed = (reply) => reply("partial", { stopReason: "error", errorMessage: "private fixture failure" });

function span({ session: { sessionManager: sm }, reply }, split = false) {
  sm.appendMessage(user("New decision: wait for permission before publishing."));
  sm.appendMessage(reply([call("read", "private-path"), call("write", "changed.ts")]));
  if (!split) return sm.appendMessage(user(retained));
  sm.appendMessage(user("Split request"));
  sm.appendMessage(reply([call("edit", "prefix.ts")]));
  return sm.appendMessage(reply(retained));
}

for (const provider of ["openai-codex", "openai"]) {
  test(`${provider}: rewrite filtered history, keep the complete index across native and hook cuts`, async (t) => {
    const host = await offlineSession(t, provider, ({ preparation, reason }) => {
      if (reason !== "threshold") return;
      preparation.messagesToSummarize = preparation.messagesToSummarize.filter((m) =>
        !m.content?.some?.((b) => b.id === "private-path"));
    });
    const { session, faux, reply, summaries } = host;
    const sm = session.sessionManager;
    const first = sm.appendMessage(user("continue"));
    const manual = "Earlier decision: publish.\n\n<read-files>\nmanual-text\n</read-files>";
    const indexed = "legacy\npath";
    sm.appendCompaction(`${manual}\n\n<read-files>\n${indexed}\n</read-files>`, first, 123,
      { readFiles: [indexed], modifiedFiles: [] }, false);
    const cut = span(host);
    const requests = [];
    const checkpoint = "Wait for permission before publishing. See decisions.md.";
    faux.setResponses([(context, opts, _state, model) => {
      requests.push({ text: request(context), opts, model });
      return reply(checkpoint);
    }]);
    await threshold(session);
    const [{ text, opts, model }] = requests;
    assert.ok(text.includes(manual));
    assert.ok(!text.includes(indexed) && !text.includes("private-path") && !text.includes("PRESERVE all"));
    assert.match(text, /New decision: wait for permission/);
    assert.match(text, /Additional focus: .*rewrite/i);
    for (const word of ["authority", "unresolved", "pending", "evidence", "paths", "next"]) assert.ok(text.includes(word));
    assert.equal(model.provider, provider);
    assert.equal(model.id, "gpt-6.3-astra");
    assert.equal(model.baseUrl, "https://offline.invalid");
    assert.equal(opts.apiKey, "offline");
    assert.equal(opts.headers["X-Route"], "fixture");
    assert.equal(opts.headers["X-Local"], "override");
    assert.equal(opts.timeoutMs, 1234);
    assert.equal(opts.websocketConnectTimeoutMs, 2345);
    assert.equal(opts.maxRetries, 2);
    assert.equal(opts.maxRetryDelayMs, 3456);
    assert.equal(opts.reasoning, "high");
    assert.equal(opts.cacheRetention, "none");
    assert.notEqual(opts.sessionId, sm.getSessionId());
    const result = summaries().at(-1);
    assert.equal(result.firstKeptEntryId, cut);
    assert.equal(result.summary, checkpoint);
    assert.ok(result.usage.totalTokens > 0);
    assert.deepEqual(result.details.readFiles, [indexed, "private-path"]);
    assert.deepEqual(result.details.modifiedFiles, ["changed.ts"]);
    let after;
    faux.setResponses([(context) => { after = JSON.stringify(context.messages); return reply("ok"); }]);
    await session.prompt("resume");
    assert.ok(after.includes(checkpoint) && !after.includes("private-path") && !after.includes("<read-files>"));
    sm.appendMessage(reply(call("edit", "private-path")));
    sm.appendMessage(user(retained));
    let second;
    faux.setResponses([(context) => { second = request(context); return reply("Keep waiting."); }]);
    await threshold(session);
    assert.ok(second.includes(checkpoint) && !second.includes(indexed) && !second.includes("PRESERVE all"));
    assert.deepEqual(summaries().at(-1).details.modifiedFiles, ["changed.ts", "private-path"]);
    sm.appendMessage(user(retained));
    const native = [];
    faux.setResponses([(context) => { native.push(request(context)); return reply(manual); }]);
    const manualResult = await session.compact("Keep decisions");
    assert.match(native[0], /Additional focus: Keep decisions/);
    assert.ok(manualResult.summary.startsWith(manual));
    assert.deepEqual(manualResult.details.readFiles, [indexed]);
    assert.deepEqual(manualResult.details.modifiedFiles, ["changed.ts", "private-path"]);
    assert.equal(summaries().at(-1).fromHook, false);
  });
}

test("split history and prefix keep their native order, cut, summed usage and complete paths", async (t) => {
  const host = await offlineSession(t, "openai");
  const { session, reply, faux, summaries } = host;
  const cut = span(host, true);
  const prompts = [];
  faux.setResponses(["first", "second"].map((part) => (context) => {
    prompts.push(request(context)); return reply(part);
  }));
  await threshold(session);
  assert.equal(prompts.length, 2);
  assert.ok(prompts[0].includes("New decision") && !prompts[0].includes("Split request"));
  assert.ok(prompts[1].includes("Split request") && !prompts[1].includes("New decision"));
  const [saved] = summaries();
  assert.equal(saved.summary, "first\n\n---\n\n**Turn Context (split turn):**\n\nsecond");
  assert.equal(saved.firstKeptEntryId, cut);
  assert.equal(saved.usage.output, 4);
  assert.deepEqual(saved.details.modifiedFiles, ["changed.ts", "prefix.ts"]);
});

for (const mode of ["history", "prefix", "length", "empty", "abort", "stale"]) {
  test(`split ${mode} failure: no partial checkpoint, fallback or identical retry`, async (t) => {
    const host = await offlineSession(t, "openai-codex");
    const { session, reply, faux, summaries, branch } = host;
    span(host, true);
    const leaf = session.sessionManager.getLeafId();
    let signal;
    faux.setResponses([mode === "history" ? failed(reply) : reply("first"), (_, opts) => {
      signal = opts.signal;
      if (mode === "abort") session.abortCompaction();
      if (mode === "stale") session.sessionManager.branch(branch()[0].id);
      if (mode === "prefix") return failed(reply);
      return reply(mode === "empty" ? " " : "partial", { stopReason: mode === "length" ? "length" : "stop" });
    }]);
    await threshold(session);
    assert.equal(summaries().length, 0);
    if (mode === "abort") assert.equal(signal.aborted, true);
    if (mode === "stale") session.sessionManager.branch(leaf);
    if (mode !== "stale") await threshold(session);
    assert.equal(faux.state.callCount, mode === "history" ? 1 : 2);
    const metrics = branch().filter((entry) => entry.type === "custom" && entry.customType === "astra-compaction");
    if (mode !== "stale") {
      assert.ok(metrics.length > 0);
      assert.doesNotMatch(JSON.stringify(metrics), /private|partial|decision/);
    }
  });
}

test("one configured retry inside compact; no parallel or recursive summary", {timeout: 5000}, async (t) => {
  const host = await offlineSession(t, "openai", undefined, { retry: true });
  const { session, reply, faux, summaries } = host;
  span(host);
  const started = Promise.withResolvers();
  const release = Promise.withResolvers();
  faux.setResponses([async () => {
    started.resolve(); await release.promise;
    return reply("", { stopReason: "error", errorMessage: "terminated" });
  }, reply("retried")]);
  const first = threshold(session);
  await started.promise;
  try { await threshold(session); } finally { release.resolve(); }
  await first;
  assert.equal(faux.state.callCount, 2);
  assert.deepEqual(summaries().map((e) => e.summary), ["retried"]);
});

for (const [durations, response, expected] of [
  [[300_000, 300_000], "yes", 1], [[299_999, 300_000], "yes", 0], [[100, 100], "yes", 0],
  [[300_000, 305_000], "absent", 0], [[300_000, 305_000], "late", 0],
  [[300_000, 305_000], "no", 0], [[300_000, 305_000], "twice", 0],
  [[300_000, 305_000], "interrupted", 1],
]) {
  test(`rotation advisory ${durations}ms, ${response}: ${expected} notices, no extra turn`, async (t) => {
    const queries = [];
    let clock = 1;
    t.mock.method(performance, "now", () => clock);
    const host = await offlineSession(t, "openai-codex", undefined, { setup(pi) {
      if (response === "absent") return;
      pi.events.on("straw-boss:rotation-advisory", ({ v, sessionId, reply }) => {
        queries.push([v, sessionId]);
        if (response === "late") return queueMicrotask(() => reply(true));
        if (response === "twice") reply(true);
        reply(response !== "no" && !(response === "interrupted" && queries.length === 2));
      });
    } });
    const { session, faux, reply, summaries } = host;
    for (const duration of durations) {
      clock += 1_000_000; // Time between turns is not summary latency.
      span(host);
      faux.setResponses([() => { clock += duration; return reply("same summary"); }]);
      await threshold(session);
    }
    assert.equal(summaries().length, 2);
    const turns = [];
    const step = (message) => (context) => { turns.push(JSON.stringify(context.messages)); return message; };
    faux.setResponses([step(reply("ready"))]);
    await session.prompt("data".repeat(202_000));
    t.mock.timers.tick(100);
    await setImmediate();
    assert.ok(session.isIdle && session.getContextUsage().tokens > 200_000);
    assert.equal(faux.state.callCount, 3);
    const tool = (id) => reply([{ type: "toolCall", name: "offline", arguments: {}, id }], { stopReason: "toolUse" });
    faux.setResponses([step(tool("a")), step(tool("b")), step(reply("done"))]);
    await session.prompt("continue");
    assert.equal(faux.state.callCount, 6);
    faux.setResponses([step(reply("safe pause"))]);
    await session.prompt("next task");
    assert.equal(faux.state.callCount, 7);
    const occurrences = (text) => text.split("boss_rotate").length - 1;
    assert.deepEqual(turns.map(occurrences), [0, expected, response === "interrupted" ? 0 : expected, expected, expected]);
    assert.ok(queries.every(([v, sessionId]) => v === 1 && sessionId === session.sessionManager.getSessionId()));
    if (expected) {
      assert.equal(queries.length, 4);
      assert.equal(turns[1].indexOf("boss_rotate"), turns[4].indexOf("boss_rotate"), "keep the same advisory in place");
    }
    const sm = session.sessionManager;
    const notices = () => sm.getBranch().filter((e) => e.type === "custom" && e.data?.phase === "advisory");
    assert.equal(notices().length, expected);
    assert.ok(!JSON.stringify(sm.getBranch()).includes("boss_rotate"));
    assert.deepEqual(summaries().map((entry) => entry.details.astraRewrite.elapsedMs), durations);
    if (!expected) return;
    if (response === "interrupted") {
      sm.appendModelChange("other", "different");
      sm.appendModelChange("openai-codex", "gpt-6.3-astra");
    } else {
      span(host);
      faux.setResponses([reply("fast reset")]);
      await threshold(session);
      assert.equal(summaries().length, 3);
      faux.setResponses([step(reply("ready again"))]);
      await session.prompt("data".repeat(202_000));
    }
    faux.setResponses([step(reply("cleared"))]);
    await session.prompt("continue after reset");
    assert.equal(occurrences(turns.at(-1)), 0);
    assert.equal(notices().length, 1);
    assert.equal(queries.length, 4);
  });
}

test("same model ID on another provider keeps native threshold compaction", async (t) => {
  const host = await offlineSession(t, "other");
  span(host);
  host.faux.setResponses([host.reply("native")]);
  await threshold(host.session);
  assert.equal(host.summaries()[0].fromHook, false);
  assert.match(host.summaries()[0].summary, /<read-files>/);
});

test("a failed threshold does not consume overflow recovery", async (t) => {
  const host = await offlineSession(t, "openai");
  const { session, faux, reply, summaries } = host;
  span(host);
  faux.setResponses([failed(reply), reply("recovered")]);
  await threshold(session);
  assert.equal(await session._runAutoCompaction("overflow", true), true);
  assert.equal(faux.state.callCount, 2);
  assert.equal(summaries()[0].fromHook, false);
});

test("overflow preempts an active rewrite but starts its own summary only after it drains", { timeout: 5000 }, async (t) => {
  const host = await offlineSession(t, "openai");
  const { session, faux, reply, summaries } = host;
  span(host);
  const started = Promise.withResolvers();
  const release = Promise.withResolvers();
  faux.setResponses([async (_, opts) => {
    started.resolve(opts.signal);
    await release.promise;
    return reply("superseded");
  }, reply("recovered")]);
  const first = threshold(session);
  const signal = await started.promise;
  const recovery = session._runAutoCompaction("overflow", true);
  await setImmediate();
  const calls = faux.state.callCount;
  release.resolve();
  assert.deepEqual(await Promise.all([first, recovery]), [false, true]);
  assert.equal(signal.aborted, true);
  assert.equal(calls, 1);
  assert.equal(faux.state.callCount, 2);
  assert.equal(summaries().length, 1);
  assert.match(summaries()[0].summary, /^recovered/);
});

test("prefix-only split reuses prior text and index without a history call or stripping literal tags", async (t) => {
  const { session, faux, reply, summaries } = await offlineSession(t, "openai");
  const sm = session.sessionManager;
  const first = sm.appendMessage(user("Split request"));
  const literal = "\n\n<read-files>\nexample\n</read-files>";
  sm.appendCompaction(`Keep this${literal}${literal}`, first, 123, { readFiles: ["example"], modifiedFiles: [] }, false);
  const cut = sm.appendMessage(reply(retained));
  faux.setResponses([reply(`Follow up${literal}`)]);
  await threshold(session);
  assert.equal(faux.state.callCount, 1);
  const saved = summaries().at(-1);
  assert.equal(saved.summary, `Keep this${literal}\n\n---\n\n**Turn Context (split turn):**\n\nFollow up${literal}`);
  assert.deepEqual(saved.details.readFiles, ["example"]);
  assert.equal(saved.firstKeptEntryId, cut);
});

test("Astra idle policy follows same-process reloads and cached factory reuse", async (t) => {
  const { clearExtensionCache, loadExtensionsCached } = await import(
    pathToFileURL(join(dirname(sdk), "dist/core/extensions/loader.js"))
  );
  const home = mkdtempSync(join(tmpdir(), "pi-idle-reload-"));
  t.after(() => rmSync(home, { recursive: true, force: true }));
  t.after(() => clearExtensionCache());
  mkdirSync(join(home, "pi/extensions"), { recursive: true });
  const entry = join(home, "pi/extensions/idle-compaction.ts");
  copyFileSync(new URL("pi/extensions/idle-compaction.ts", root), entry);
  const policy = JSON.parse(readFileSync(new URL("pi/compaction.json", root), "utf8"));
  const model = { provider: "openai-codex", id: "gpt-6.3-astra" };
  const setThreshold = (tokens) => {
    policy.models[`${model.provider}/${model.id}`].idleTokens = tokens;
    writeFileSync(join(home, "pi/compaction.json"), JSON.stringify(policy));
  };
  t.mock.timers.enable({ apis: ["setTimeout"] });
  async function idleCalls() {
    const { errors, extensions } = await loadExtensionsCached([entry], home);
    assert.deepEqual(errors, []);
    const compact = t.mock.fn();
    const ctx = {
      model, compact, isIdle: () => true, hasPendingMessages: () => false,
      getContextUsage: () => ({ tokens: 210_000 }),
    };
    for (const handler of extensions[0].handlers.get("agent_settled")) {
      await handler({ type: "agent_settled", aborted: false }, ctx);
    }
    t.mock.timers.tick(100);
    return compact.mock.callCount();
  }

  setThreshold(200_000);
  assert.equal(await idleCalls(), 1);
  setThreshold(null);
  const reloaded = [];
  for (let i = 0; i < 2; i++) {
    clearExtensionCache();
    reloaded.push(await idleCalls());
  }
  assert.deepEqual(reloaded, [0, 0]);
  setThreshold(200_000);
  assert.equal(await idleCalls(), 1, "a cached factory must read the new policy too");
});
