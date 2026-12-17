import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, realpathSync, rmSync } from "node:fs";
import { findPackageJSON } from "node:module";
import { tmpdir } from "node:os";
import { delimiter, dirname, join } from "node:path";
import test from "node:test";
import { setImmediate } from "node:timers/promises";
import { pathToFileURL } from "node:url";
import idleCompaction from "../pi/extensions/idle-compaction.ts";

// Resolve the installed host and its own pi-ai, even in a worktree without node_modules.
function loadPackage(manifest) {
  const { main } = JSON.parse(readFileSync(manifest, "utf8"));
  return import(pathToFileURL(join(dirname(manifest), main)));
}

async function offlineSession(t, provider, beforeCompact) {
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
  const cli = process.env.PATH.split(delimiter).map((dir) => join(dir, "pi")).find(existsSync);
  const sdk = findPackageJSON("@earendil-works/pi-coding-agent", cli ? realpathSync(cli) : import.meta.url);
  const {
    createAgentSession, DefaultResourceLoader, ModelRuntime, SessionManager, SettingsManager, VERSION,
  } = await loadPackage(sdk);
  const {
    fauxAssistantMessage, fauxProvider, InMemoryCredentialStore,
  } = await loadPackage(findPackageJSON("@earendil-works/pi-ai", sdk));
  t.diagnostic(`pi ${VERSION}, offline`);

  const id = "gpt-6.3-astra";
  const faux = fauxProvider({ provider, models: [{ id, contextWindow: 272_000 }] });
  const modelRuntime = await ModelRuntime.create({
    credentials: new InMemoryCredentialStore(), modelsPath: null, refreshOnCreate: false,
  });
  modelRuntime.registerNativeProvider(faux.provider);
  const settingsManager = SettingsManager.inMemory({
    compaction: { enabled: true, modelOverrides: { [`${provider}/${id}`]: { reserveTokens: 27_200 } } },
    cacheWarming: "off", retry: { enabled: false },
  });
  const resourceLoader = new DefaultResourceLoader({
    cwd: home, agentDir, settingsManager,
    noExtensions: true, noSkills: true, noPromptTemplates: true, noThemes: true, noContextFiles: true,
    extensionFactories: [idleCompaction, (pi) => { pi.on("session_before_compact", beforeCompact); }],
  });
  await resourceLoader.reload();
  assert.deepEqual(resourceLoader.getExtensions().errors, []);
  const { session } = await createAgentSession({
    cwd: home, agentDir, settingsManager, resourceLoader, modelRuntime, model: faux.getModel(),
    sessionManager: SessionManager.create(home, join(home, "sessions")), noTools: true,
  });
  t.after(() => session.dispose());
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const errors = [];
  await session.bindExtensions({ onError: (error) => errors.push(error) });
  t.after(() => assert.deepEqual(errors, []));
  return { session, faux, reply: fauxAssistantMessage };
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
