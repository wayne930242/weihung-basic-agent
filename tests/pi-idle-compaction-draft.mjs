import assert from "node:assert/strict";
import test from "node:test";
import { setImmediate } from "node:timers/promises";
import { offlineSession } from "./support/pi-compaction.mjs";

const opus = "claude-opus-5-6";
const bridge = "claude-bridge";
const model = id => ({ id, contextWindow: 1_000_000 });
const tick = async (t, ms = 100) => { t.mock.timers.tick(ms); await setImmediate(); };
const settle = session => session.extensionRunner.emit({ type: "agent_settled", aborted: false });

async function splitSession(t, { astra = false, update = false, prefixOnly = false } = {}) {
  const cuts = [];
  const host = await offlineSession(t, astra ? "openai-codex" : bridge, ({ preparation: p }) => {
    cuts.push([p.isSplitTurn, p.messagesToSummarize.length, p.turnPrefixMessages.length]);
  }, astra ? {} : { model: model(opus), reserve: 600_000, providers: {} });
  const { session, faux, reply } = host;
  const sm = session.sessionManager;
  const start = sm.appendMessage({ role: "user", content: "Check the build", timestamp: Date.now() });
  const earlier = kept => sm.appendCompaction("Earlier decision", kept, 1000, { readFiles: [], modifiedFiles: [] });
  if (update) earlier(start);
  const skill = sm.appendCustomMessageEntry("skill", "Build guide", false);
  if (prefixOnly) earlier(skill);
  sm.appendMessage(reply([{ type: "toolCall", id: "run", name: "bash", arguments: { command: "make" } }]));
  sm.appendMessage({ role: "toolResult", toolCallId: "run", toolName: "bash", isError: false,
    content: [{ type: "text", text: "x".repeat(2100) }], timestamp: Date.now() });
  sm.appendMessage(reply("Build passed"));
  const cut = sm.appendMessage(reply("kept tail " + "tail".repeat(25_000)));
  const requests = [];
  const capture = context => { requests.push(context.messages.at(-1).content[0].text); return reply("checkpoint"); };
  faux.setResponses([capture, capture]);
  return { ...host, cuts, cut, requests };
}

for (const mode of ["draft", "update", "threshold", "overflow", "manual"]) {
  test(`Claude ${mode}: one summary through the tool result, same live cut and tail`, async t => {
    const { session, summaries, cuts, cut, requests } = await splitSession(t, { update: mode === "update" });
    const draft = mode === "draft" || mode === "update";
    if (draft) {
      t.mock.method(session, "getContextUsage", () => ({ tokens: 310_000, contextWindow: 1_000_000 }));
      await settle(session);
      await tick(t);
      await tick(t);
    } else if (mode === "manual") await session.compact("Keep the build number");
    else await session._runAutoCompaction(mode, false);
    assert.deepEqual(cuts, [[true, 1, 4]]);
    assert.equal(requests.length, 1);
    assert.match(requests[0], /Check the build.*Build guide.*100 more characters truncated.*Build passed/s);
    assert.doesNotMatch(requests[0], /kept tail/);
    if (mode === "update") assert.match(requests[0], /<previous-summary>\nEarlier decision.*PRESERVE all/s);
    if (mode === "manual") assert.match(requests[0], /Additional focus: Keep the build number/);
    const saved = summaries().at(-1);
    assert.deepEqual([saved.summary, saved.firstKeptEntryId, !!saved.fromHook], ["checkpoint", cut, draft]);
    assert.equal(JSON.stringify(session.sessionManager.buildSessionProjection().messages).split("kept tail").length, 2);
  });
}

for (const mode of ["draft", "threshold"]) {
  test(`Claude ${mode}: only part of a turn before the cut updates the earlier summary once`, async t => {
    const { session, summaries, cuts, cut, requests } = await splitSession(t, { prefixOnly: true });
    if (mode === "draft") {
      t.mock.method(session, "getContextUsage", () => ({ tokens: 310_000, contextWindow: 1_000_000 }));
      await settle(session);
      await tick(t);
      await tick(t);
    } else await session._runAutoCompaction(mode, false);
    assert.deepEqual(cuts, [[true, 0, 4]]);
    assert.equal(requests.length, 1);
    assert.equal(requests[0].split("Earlier decision").length, 2);
    assert.match(requests[0], /Build guide.*Build passed/s);
    const saved = summaries().at(-1);
    assert.deepEqual([saved.summary, saved.firstKeptEntryId], ["checkpoint", cut]);
  });
}

test("Claude draft: explain the serializer's marker alongside Pi's own instructions", async t => {
  const { session, requests } = await splitSession(t);
  t.mock.method(session, "getContextUsage", () => ({ tokens: 310_000, contextWindow: 1_000_000 }));
  await settle(session);
  await tick(t);
  const focus = requests[0].split("Additional focus: ").at(1);
  assert.ok(focus, "native draft needs an additional focus");
  assert.match(focus, /\[\.\.\. N more characters truncated\].*your copy.*full/i);
  assert.match(focus, /unread.*reading it again.*tool itself.*do not claim that a whole file/is);
  assert.match(focus, /progress.*latest messages/is);
});

test("Astra: keep the rewrite instructions and include progress after an injected skill", async t => {
  const { session, requests, summaries, cut } = await splitSession(t, { astra: true });
  await session._runAutoCompaction("threshold", false);
  assert.match(requests[0], /Additional focus: Rewrite a short working checkpoint/);
  assert.doesNotMatch(requests[0], /N more characters truncated/);
  assert.match(requests[0], /Check the build.*Build guide.*Build passed/s);
  assert.equal(requests.length, 1);
  assert.equal(summaries()[0].firstKeptEntryId, cut);
});

async function idleSession(t, { id = opus, config, before, working = false } = {}) {
  const attempts = [];
  const host = await offlineSession(t, bridge, event => {
    attempts.push(event.reason);
    return before?.(event);
  }, {
    model: model(id), reserve: 600_000, config,
    peers: [opus, "claude-sonnet-5-6"].filter(other => id !== other).map(model),
    providers: { "openai-codex": [{ id: "gpt-6.3-astra", contextWindow: 272_000 }] },
  });
  const { session, faux, reply } = host;
  const drafts = [];
  const release = Promise.withResolvers();
  t.after(() => release.resolve());
  faux.setResponses([reply("start"), reply("waiting"), async (_, opts, _state, selected) => {
    drafts.push({ signal: opts.signal, id: selected.id });
    const failure = await release.promise;
    return failure ? reply("partial", { stopReason: "error", errorMessage: "failed" }) : reply("background");
  }]);
  await session.prompt("decision " + "past".repeat(working ? 340_000 : 276_000));
  await session.prompt("retain " + "tail".repeat(32_000));
  await setImmediate();
  const tokens = session.getContextUsage().tokens;
  assert.ok(working ? tokens >= 360_000 && tokens < 400_000 : tokens > 300_000 && tokens < 360_000, String(tokens));
  assert.equal(drafts.length, Number(working));
  const finish = async failure => { release.resolve(failure); await setImmediate(); };
  return { ...host, attempts, drafts, finish };
}

for (const id of [opus, "claude-opus-5-5", "claude-sonnet-5-6", "claude-sonnet-5-5"]) {
  test(`${id}: idle drafts at 300,001, still usable after 200 seconds, one saved summary`, async t => {
    const { session, drafts, finish, attempts, summaries, faux } = await idleSession(t, { id });
    let tokens = 300_000;
    t.mock.method(session, "getContextUsage", () => ({ tokens, contextWindow: 1_000_000 }));
    await tick(t);
    assert.equal(faux.state.callCount, 2);
    tokens++;
    await settle(session);
    await tick(t);
    await tick(t, 200_000);
    assert.deepEqual(attempts, [], "no foreground call while drafting");
    assert.ok(session.isIdle);
    assert.deepEqual(drafts.map(d => [d.id, d.signal.aborted]), [[opus, false]]);
    await finish();
    await tick(t);
    await tick(t, 400_000);
    assert.deepEqual(attempts, ["manual"]);
    assert.deepEqual(summaries().map(e => [e.summary, e.fromHook]), [["background", true]]);
    assert.equal(faux.state.callCount, 3);
  });
}

for (const when of ["during turn", "after turn", "at threshold", "working draft", "queued"]) {
  test(`Claude: apply a draft once, keeping a later message (${when})`, { timeout: 5000 }, async t => {
    const { session, faux, reply, drafts, finish, attempts, summaries } = await idleSession(t, { working: when === "working draft" });
    await tick(t);
    assert.ok(session.isIdle && !attempts.length);
    const threshold = when === "at threshold";
    const marker = "child result arrived mid-draft";
    const content = marker + "data".repeat(threshold ? 100_000 : 25_000);
    let pending = false;
    if (when === "queued") {
      t.mock.getter(session, "pendingMessageCount", () => Number(pending));
      pending = true;
      await finish();
      await tick(t);
      assert.deepEqual(attempts, []);
      pending = false;
    }
    faux.setResponses([async () => {
      if (when === "during turn" || threshold) {
        await finish();
        await tick(t);
      }
      return reply("acknowledged");
    }, reply("unexpected foreground")]);
    if (when === "during turn") await session.prompt(content);
    else await session.sendCustomMessage({ customType: "subagent_result", content, display: true }, { triggerTurn: true });
    await session.waitForIdle();
    assert.equal(session.getLastAssistantText(), "acknowledged");
    if (!threshold) {
      assert.deepEqual(attempts, []);
      await tick(t);
      await finish();
    }
    await tick(t);
    await tick(t, 400_000);
    assert.deepEqual(attempts, [threshold ? "threshold" : "manual"]);
    assert.deepEqual(summaries().map(e => [e.summary, e.fromHook]), [["background", true]]);
    const projection = JSON.stringify(session.sessionManager.buildSessionProjection().messages);
    assert.equal(projection.split(marker).length, 2, "later message retained once");
    assert.equal(drafts.length, 1);
    assert.equal(faux.state.callCount, 4);
  });
}

for (const mode of ["failed", "timeout", "filtered", "unavailable"]) {
  test(`Claude: ${mode} idle draft never falls through to a foreground summary or spins`, async t => {
    const { session, faux, drafts, finish, attempts, summaries } = await idleSession(t, {
      config: mode === "unavailable" ? { models: ["missing/provider"] } : undefined,
      before: e => { if (mode === "filtered") e.preparation.messagesToSummarize.shift(); },
    });
    await tick(t);
    assert.deepEqual(attempts, []);
    if (mode === "timeout") {
      await tick(t, 400_000);
      assert.ok(drafts[0].signal.aborted);
    }
    await finish(mode === "failed");
    await tick(t);
    if (mode === "filtered") {
      assert.deepEqual(attempts, ["manual"], "the live preparation must be checked");
    } else {
      for (let i = 0; i < 3; i++) { await settle(session); await tick(t); }
      assert.deepEqual(attempts, []);
    }
    await tick(t, 3_600_000);
    assert.equal(faux.state.callCount, mode === "unavailable" ? 2 : 3);
    assert.deepEqual(summaries(), []);
    assert.ok(session.isIdle);
  });
}

for (const mode of ["manual", "manual focus", "shutdown", "switch", "model", "threshold"]) {
  test(`Claude: ${mode} cancels the idle job, including a late result`, async t => {
    const { session, background, faux, reply, drafts, finish, attempts, summaries } = await idleSession(t);
    await tick(t);
    assert.deepEqual(attempts, []);
    faux.setResponses([reply("native")]);
    if (mode.startsWith("manual")) await session.compact(mode === "manual" ? undefined : "Preserve decisions");
    if (mode === "shutdown" || mode === "switch") {
      await session.extensionRunner.emit({ type: "session_shutdown", reason: mode === "switch" ? "resume" : "quit" });
    }
    if (mode === "model") await session.setModel(background["openai-codex"].getModel());
    if (mode === "threshold") await session._runAutoCompaction("threshold", false);
    assert.ok(drafts[0].signal.aborted);
    await finish();
    await tick(t, 400_000);
    const native = mode.startsWith("manual") || mode === "threshold";
    assert.deepEqual(summaries().map(e => e.summary), native ? ["native"] : []);
    assert.equal(faux.state.callCount, 3 + Number(native));
  });
}

for (const failure of ["error", "timeout"]) {
  for (const succeeds of [true, false]) {
    test(`Claude: an idle ${failure} still allows exactly one working attempt (success: ${succeeds})`, async t => {
      const { session, drafts, faux, reply, finish, summaries, attempts } = await idleSession(t);
      await tick(t);
      if (failure === "timeout") await tick(t, 360_000);
      await finish(failure === "error");
      await settle(session);
      await tick(t);
      assert.equal(faux.state.callCount, 3);
      const failed = reply("partial", { stopReason: "error", errorMessage: "overloaded" });
      faux.setResponses([reply("work"), succeeds ? reply("working draft") : failed]);
      await session.prompt("work " + "data".repeat(54_000));
      await setImmediate();
      assert.ok(session.getContextUsage().tokens > 360_000);
      assert.equal(faux.state.callCount, 5, "working turn starts the second attempt without an idle tick");
      await tick(t);
      if (succeeds) {
        assert.deepEqual(summaries().map(e => [e.summary, e.fromHook]), [["working draft", true]]);
        return;
      }
      for (let i = 0; i < 2; i++) {
        faux.setResponses([reply("continue"), failed]);
        await session.prompt("more " + "data".repeat(15_000));
        await tick(t);
        await settle(session);
        await tick(t);
      }
      assert.equal(faux.state.callCount, 7);
      assert.deepEqual(attempts, []);
      faux.setResponses([reply("done"), reply("native")]);
      await session.prompt("cross " + "data".repeat(60_000));
      await tick(t);
      assert.deepEqual(attempts, ["threshold"]);
      assert.deepEqual(summaries().map(e => e.summary), ["native"]);
      assert.ok(drafts[0].signal.aborted);
    });
  }
}

test("Claude: a failed idle draft after reload above 360K leaves one working attempt", async t => {
  const { session, faux, reply, finish, attempts } = await idleSession(t, { working: true });
  await session.reload();
  await finish();
  const failed = reply("partial", { stopReason: "error", errorMessage: "overloaded" });
  faux.setResponses([failed]);
  await tick(t);
  assert.equal(faux.state.callCount, 4, "the reload starts an idle draft");
  for (let i = 0; i < 3; i++) {
    faux.setResponses([reply("continue"), failed]);
    await session.prompt("more " + "data".repeat(5_000));
    await setImmediate();
    assert.equal(faux.state.callCount, 6 + i, "only the first turn starts a working draft");
    await tick(t);
    assert.equal(faux.state.callCount, 6 + i, "settlement does not retry");
  }
  assert.deepEqual(attempts, []);
});

for (const ready of [false, true]) {
  test(`Claude: aborting a later turn keeps the ${ready ? "ready" : "pending"} draft and the new prompt`, { timeout: 5000 }, async t => {
    const { session, drafts, faux, reply, finish, summaries } = await idleSession(t);
    await tick(t);
    const started = Promise.withResolvers();
    faux.setResponses([async (_, { signal }) => {
      started.resolve();
      await new Promise(resolve => signal.addEventListener("abort", resolve, { once: true }));
      return reply("partial", { stopReason: "aborted", errorMessage: "aborted" });
    }, reply("second draft")]);
    const run = session.prompt("interrupted-question");
    await started.promise;
    if (ready) await finish();
    await session.abort();
    await run;
    assert.equal(drafts[0].signal.aborted, false);
    await tick(t);
    if (!ready) await finish();
    await tick(t);
    assert.equal(faux.state.callCount, 4);
    assert.deepEqual(summaries().map(e => e.summary), ["background"]);
    assert.equal(JSON.stringify(session.sessionManager.buildSessionProjection().messages).split("interrupted-question").length, 2);
  });
}

// Interleave settlement notifications, queue changes and long sleeps around
// the deadline. A pending message must keep even a complete draft off the UI.
for (const seed of [17, 73, 101, 211]) {
  test(`Claude: one draft, at most one checkpoint across repeated idle checks (seed ${seed})`, async t => {
    const { session, faux, finish, attempts, summaries } = await idleSession(t);
    let state = seed;
    const random = n => ((state = (Math.imul(1664525, state) + 1013904223) >>> 0) % n);
    let pending = false;
    t.mock.getter(session, "pendingMessageCount", () => Number(pending));
    await tick(t);
    let elapsed = 0;
    for (let i = 0; i < 12; i++) {
      pending = random(3) === 0;
      await settle(session);
      const ms = random(60_000);
      elapsed += ms;
      await tick(t, ms);
      assert.deepEqual(attempts, []);
      assert.equal(faux.state.callCount, 3);
    }
    pending = true;
    await finish();
    await tick(t, 3_600_000);
    assert.deepEqual(attempts, []);
    pending = false;
    await settle(session);
    await tick(t);
    assert.deepEqual(summaries().map(e => e.summary), elapsed < 360_000 ? ["background"] : []);
    assert.equal(faux.state.callCount, 3);
  });
}

test("Claude: a failed idle preparation cannot throw out of the timer or launch a foreground call", async t => {
  const { session, attempts, faux } = await idleSession(t);
  t.mock.method(session.extensionRunner.modelRegistry, "getAvailable", () => { throw new Error("registry unavailable"); });
  await tick(t);
  await tick(t, 400_000);
  assert.deepEqual(attempts, []);
  assert.equal(faux.state.callCount, 2);
});

for (const threshold of [false, true]) {
  test(`Claude: a child arrives inside the idle hook (crosses threshold: ${threshold})`, { timeout: 5000 }, async t => {
    const release = Promise.withResolvers();
    const { session, faux, reply, finish, attempts, summaries } = await idleSession(t, {
      before: e => { if (e.reason === "manual" && attempts.length === 1) return release.promise; },
    });
    await tick(t);
    await finish();
    await tick(t);
    assert.deepEqual(attempts, ["manual"]);
    faux.setResponses([reply("received"), reply("unexpected foreground")]);
    try {
      await session.sendCustomMessage({
        customType: "subagent_result", content: "child-result " + "data".repeat(threshold ? 100_000 : 25_000), display: true,
      }, { triggerTurn: true });
    } finally { release.resolve(); }
    await session.waitForIdle();
    await tick(t);
    await tick(t, 400_000);
    assert.deepEqual(summaries().map(e => [e.summary, e.fromHook]), [["background", true]]);
    assert.equal(JSON.stringify(session.sessionManager.buildSessionProjection().messages).split("child-result").length, 2);
    assert.equal(faux.state.callCount, 4);
  });
}

test("Claude: a child crossing 400K after the idle hook accepted a draft cannot start a second summary", { timeout: 5000 }, async t => {
  const { session, faux, reply, finish, summaries } = await idleSession(t);
  const release = Promise.withResolvers();
  const last = session.extensionRunner.extensions.at(-1);
  last.handlers.get("session_before_compact").push(e => e.reason === "manual" ? release.promise : undefined);
  await tick(t);
  await finish();
  assert.ok(session.isCompacting);
  faux.setResponses([reply("child received"), reply("unexpected foreground")]);
  try {
    await session.sendCustomMessage({
      customType: "subagent_result", content: "child-result " + "data".repeat(100_000), display: true,
    }, { triggerTurn: true });
  } finally { release.resolve(); }
  await session.waitForIdle();
  await tick(t);
  assert.deepEqual(summaries().map(e => e.summary), ["background"]);
  assert.equal(JSON.stringify(session.sessionManager.buildSessionProjection().messages).split("child-result").length, 2);
  assert.equal(faux.state.callCount, 4);
});

test("Claude: a child still streaming when the draft commits cannot trigger another draft from old usage", { timeout: 5000 }, async t => {
  const { session, faux, reply, finish, summaries } = await idleSession(t);
  const hold = Promise.withResolvers();
  const started = Promise.withResolvers();
  const respond = Promise.withResolvers();
  session.extensionRunner.extensions.at(-1).handlers.get("session_before_compact").push(() => hold.promise);
  await tick(t);
  await finish();
  faux.setResponses([async () => { started.resolve(); await respond.promise; return reply("ack"); }, reply("second")]);
  const run = session.sendCustomMessage({ customType: "result", content: "data".repeat(25_000), display: true }, { triggerTurn: true });
  await started.promise;
  hold.resolve();
  await setImmediate();
  assert.equal(summaries().length, 1);
  respond.resolve();
  await run;
  await tick(t);
  await tick(t);
  assert.deepEqual(summaries().map(e => e.summary), ["background"]);
  assert.equal(faux.state.callCount, 4);
});

test("Claude: a child reply spanning /compact reports stale usage only until the next turn", { timeout: 5000 }, async t => {
  const { session, faux, reply, summaries } = await idleSession(t);
  const manual = Promise.withResolvers();
  const child = Promise.withResolvers();
  const started = Promise.withResolvers();
  const streaming = Promise.withResolvers();
  faux.setResponses([
    async () => { started.resolve(); await manual.promise; return reply("user summary"); },
    async () => { streaming.resolve(); await child.promise; return reply("received"); },
    reply("unexpected second summary"),
  ]);
  const compacting = session.compact("Preserve decisions");
  await started.promise;
  const run = session.sendCustomMessage({
    customType: "subagent_result", content: "data".repeat(25_000), display: true,
  }, { triggerTurn: true });
  await streaming.promise;
  manual.resolve();
  await compacting;
  child.resolve();
  await run;
  await tick(t);
  assert.deepEqual(summaries().map(e => e.summary), ["user summary"]);
  assert.equal(faux.state.callCount, 4);

  faux.setResponses([reply("next"), reply("new draft")]);
  await session.prompt("new work " + "data".repeat(250_000));
  assert.ok(session.getContextUsage().tokens > 300_000);
  await tick(t);
  assert.deepEqual(summaries().map(e => e.summary), ["user summary", "new draft"]);
  assert.equal(faux.state.callCount, 6);
});

test("a late settlement cannot arm an idle check after shutdown", async t => {
  const { session, faux } = await idleSession(t);
  await session.extensionRunner.emit({ type: "session_shutdown", reason: "quit" });
  await settle(session);
  await tick(t);
  assert.equal(faux.state.callCount, 2);
});

for (const config of [{ enabled: false }, { models: [] }, { models: ["bad"] }]) {
  test(`Claude: ${JSON.stringify(config)} keeps native idle compaction`, async t => {
    const { faux, reply, attempts, summaries } = await idleSession(t, { config });
    faux.setResponses([reply("native")]);
    await tick(t);
    assert.deepEqual(attempts, ["manual"]);
    assert.deepEqual(summaries().map(e => [e.summary, !!e.fromHook]), [["native", false]]);
  });
}
