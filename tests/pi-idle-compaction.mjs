import assert from "node:assert/strict";
import test from "node:test";
import idleCompaction from "../pi/extensions/idle-compaction.ts";

const astra = { provider: "openai-codex", id: "gpt-6.3-astra", contextWindow: 272_000 };
const sol = { provider: "openai-codex", id: "gpt-6.2-sol", contextWindow: 500_000 };
const opus = { provider: "claude-bridge", id: "claude-opus-5-6", contextWindow: 1_000_000 };

function session(t, model, tokens) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const handlers = new Map();
  idleCompaction({ on(event, handler) { handlers.set(event, handler); } });
  const calls = [];
  const ctx = {
    model,
    isIdle: () => true,
    hasPendingMessages: () => false,
    getContextUsage: () => ({ tokens, contextWindow: ctx.model?.contextWindow }),
    compact: (options) => calls.push(options),
  };
  const emit = (name, context = ctx) => handlers.get(name)?.({ model: context.model }, context);
  const tick = () => t.mock.timers.tick(100);
  return { ctx, calls, emit, tick };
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

for (const model of [
  sol, { ...sol, provider: "openai", contextWindow: 272_000 }, opus,
  { ...opus, id: "claude-sonnet-5-6" }, { ...opus, id: "claude-sonnet-5-5" },
  { ...astra, provider: "other" }, { ...astra, id: "gpt-6.3-astra-preview" }, undefined,
]) {
  const threshold = 300_000;
  test(`${model?.provider}/${model?.id}: idle threshold is exclusive at ${threshold}`, (t) => {
    const { ctx, calls, emit, tick } = session(t, model, threshold);
    emit("session_start");
    tick();
    assert.equal(calls.length, 0);
    ctx.getContextUsage = () => ({ tokens: threshold + 1, contextWindow: model?.contextWindow });
    emit("agent_settled");
    tick();
    assert.equal(calls.length, 1);
  });
}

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
