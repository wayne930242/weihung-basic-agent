import assert from "node:assert/strict";
import test from "node:test";
import idleCompaction from "../pi/extensions/idle-compaction.ts";

const astra = { provider: "openai-codex", id: "gpt-6.3-astra", contextWindow: 272_000 };
const sol = { provider: "openai-codex", id: "gpt-6.2-sol", contextWindow: 500_000 };
const opus = { provider: "claude-bridge", id: "claude-opus-5-6", contextWindow: 1_000_000 };

function session(t, model, tokens, { hasUI = true } = {}) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const handlers = new Map();
  idleCompaction({ on(event, handler) { handlers.set(event, handler); } });
  const calls = [];
  const notices = [];
  const ctx = {
    model,
    hasUI,
    ui: { notify: (message, type) => notices.push({ message, type }) },
    isIdle: () => true,
    hasPendingMessages: () => false,
    getContextUsage: () => ({ tokens, contextWindow: ctx.model?.contextWindow }),
    compact: (options) => calls.push(options),
  };
  const emit = (name, context = ctx, event = {}) => handlers.get(name)?.({ model: context.model, ...event }, context);
  const tick = () => t.mock.timers.tick(100);
  const compacted = (reason) => emit("session_compact", ctx, { reason });
  return { ctx, calls, notices, emit, tick, compacted };
}

for (const provider of ["openai-codex", "openai"]) {
  test(`${provider}/${astra.id}: idle compaction is disabled, not inherited`, (t) => {
    const { ctx, calls, emit, tick } = session(t, { ...astra, provider }, 200_001);
    for (const tokens of [200_001, 244_800, 244_801, 300_001]) {
      ctx.getContextUsage = () => ({ tokens, contextWindow: astra.contextWindow });
      for (const event of ["session_start", "agent_settled", "model_select"]) {
        emit(event);
        tick();
        assert.equal(calls.length, 0, `${event} at ${tokens}`);
      }
    }
  });
}

const bridge = (id, contextWindow = 1_000_000) => ({ provider: "claude-bridge", id, contextWindow });
const unlisted = (contextWindow) => ({ provider: "other", id: "model", contextWindow });

for (const [model, threshold] of [
  [opus, 300_000],
  [bridge("claude-opus-5-5"), 300_000],
  [bridge("claude-sonnet-5-6"), 300_000],
  [bridge("claude-sonnet-5-5"), 300_000],
  [bridge("claude-haiku-5-5"), 300_000],
  [bridge("claude-fable-5-2"), 300_000],
  [sol, 300_000],
  [{ provider: "openai", id: "gpt-6.2-sol", contextWindow: 272_000 }, 163_200],
  [unlisted(100_000), 60_000],
  [unlisted(200_000), 120_000],
  [unlisted(272_000), 163_200],
  [unlisted(500_000), 300_000],
  [unlisted(1_000_000), 300_000],
  [{ ...astra, id: "gpt-6.3-astra-preview" }, 163_200],
]) {
  test(`${model.provider}/${model.id} ${model.contextWindow}: idle threshold is exclusive at ${threshold}`, (t) => {
    const { ctx, calls, emit, tick } = session(t, model, threshold);
    emit("session_start");
    tick();
    assert.equal(calls.length, 0);
    ctx.getContextUsage = () => ({ tokens: threshold + 1, contextWindow: model.contextWindow });
    emit("agent_settled");
    tick();
    assert.equal(calls.length, 1);
  });
}

test("a model without a row and with a tiny or invalid window is never compacted when idle", (t) => {
  const { ctx, calls, emit, tick } = session(t, undefined, 900_000);
  for (const model of [undefined, ...[undefined, null, 0, -1, NaN, Infinity, 100_000.5, "200000", 1, 1000, 65_536, 99_999].map(unlisted)]) {
    ctx.model = model;
    emit("agent_settled");
    tick();
    assert.equal(calls.length, 0, `${model?.contextWindow}`);
  }
});

test("an idle session does not compact again until a turn follows the compaction", (t) => {
  const { calls, emit, tick, compacted } = session(t, unlisted(100_000), 70_000);
  emit("agent_settled");
  tick();
  assert.equal(calls.length, 1);
  compacted("manual");
  calls[0].onComplete({});
  for (const event of ["session_start", "agent_settled", "model_select"]) {
    emit(event);
    tick();
  }
  assert.equal(calls.length, 1);
  emit("turn_start");
  emit("agent_settled");
  tick();
  assert.equal(calls.length, 2);
});

test("two overflow compactions in a row show one notice per model", (t) => {
  const small = { provider: "claude-bridge", id: "claude-opus-4-8", contextWindow: 1_000_000 };
  const { ctx, calls, notices, emit, compacted } = session(t, small, 0);
  compacted("overflow");
  assert.equal(notices.length, 0);
  emit("turn_start");
  compacted("overflow");
  assert.equal(notices.length, 1);
  const [{ message, type }] = notices;
  assert.equal(type, "warning");
  for (const part of ["claude-bridge/claude-opus-4-8", "1,000,000", "contextWindow", "~/.pi/agent/models.json"]) {
    assert.ok(message.includes(part), `${part} in ${message}`);
  }
  assert.ok(!message.includes("pi/compaction.json"), "an unlisted model has no row to correct");
  compacted("overflow");
  compacted("overflow");
  assert.equal(notices.length, 1, "once per model");
  ctx.model = sol;
  emit("model_select");
  compacted("overflow");
  compacted("overflow");
  assert.equal(notices.length, 2);
  assert.ok(notices[1].message.includes("openai-codex/gpt-6.2-sol"));
  assert.ok(notices[1].message.includes("500,000"));
  assert.ok(notices[1].message.includes("pi/compaction.json"), "a listed model also has a row to correct");
  ctx.model = small;
  emit("model_select");
  compacted("overflow");
  compacted("overflow");
  assert.equal(notices.length, 2, "switching back does not repeat the notice");
  assert.equal(calls.length, 0);
});

for (const [name, between] of [
  ["a threshold compaction", ({ compacted }) => compacted("threshold")],
  ["a manual compaction", ({ compacted }) => compacted("manual")],
  ["a model change", ({ emit }) => emit("model_select")],
  ["a model switched without an event", ({ ctx }) => { ctx.model = sol; }],
]) {
  test(`${name} resets the overflow count`, (t) => {
    const s = session(t, opus, 0);
    s.compacted("overflow");
    between(s);
    s.compacted("overflow");
    assert.equal(s.notices.length, 0);
    s.compacted("overflow");
    assert.equal(s.notices.length, 1);
  });
}

test("a session without a UI gets no overflow notice", (t) => {
  const { notices, compacted } = session(t, opus, 0, { hasUI: false });
  compacted("overflow");
  compacted("overflow");
  assert.equal(notices.length, 0);
});

test("switching away from Astra rechecks the idle threshold without another turn", (t) => {
  const { ctx, calls, emit, tick } = session(t, astra, 310_000);
  emit("session_start");
  tick();
  assert.equal(calls.length, 0);
  ctx.model = opus;
  emit("model_select");
  tick();
  assert.equal(calls.length, 1);
});

test("a switch to Astra cancels the pending check and the timer reads the live model", (t) => {
  const { ctx, calls, emit, tick } = session(t, sol, 310_000);
  emit("agent_settled");
  emit("model_select", { ...ctx, model: astra });
  tick();
  assert.equal(calls.length, 0, "the old context must not compact");
  emit("agent_settled");
  ctx.model = astra;
  tick();
  assert.equal(calls.length, 0, "the scheduled model is no longer active");
});

test("busy, queued, unknown usage and shutdown skip compaction", (t) => {
  const { ctx, calls, emit, tick } = session(t, sol, 310_000);
  emit("agent_end");
  tick();
  emit("model_select", { ...ctx, isIdle: () => false });
  tick();
  emit("agent_settled", { ...ctx, hasPendingMessages: () => true });
  tick();
  for (const usage of [undefined, { tokens: null }, { tokens: NaN }, { tokens: Infinity }]) {
    emit("session_start", { ...ctx, getContextUsage: () => usage });
    tick();
  }
  emit("session_start");
  emit("session_shutdown");
  tick();
  assert.equal(calls.length, 0);
});

test("only one compaction runs until completion or error, even across a switch", (t) => {
  const { ctx, calls, emit, tick } = session(t, opus, 310_000);
  emit("session_start");
  tick();
  assert.equal(calls.length, 1);
  ctx.model = sol;
  emit("model_select");
  tick();
  emit("agent_settled");
  tick();
  assert.equal(calls.length, 1);
  calls[0].onComplete({});
  emit("agent_settled");
  tick();
  calls[1].onError(new Error("test failure"));
  emit("agent_settled");
  tick();
  assert.equal(calls.length, 3);
});
