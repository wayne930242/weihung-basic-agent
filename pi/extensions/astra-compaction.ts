import type { ExtensionAPI, ExtensionContext, SessionBeforeCompactEvent } from "@earendil-works/pi-coding-agent";
import { carryIndex, history, measurement, requestKey, rewrite, type Model } from "../compaction/rewrite.ts";

const telemetry = "astra-compaction";
const slow = 5 * 60 * 1000;

function isAstra(model: ExtensionContext["model"]): model is Model {
  return model?.api !== "pi-virtual" && model?.id === "gpt-6.3-astra"
    && (model.provider === "openai" || model.provider === "openai-codex");
}

function current(event: SessionBeforeCompactEvent, ctx: ExtensionContext): boolean {
  const { branchEntries: original, preparation } = event;
  const branch = ctx.sessionManager.getBranch();
  // The original leaf proves ancestry. Bookkeeping can arrive during the call;
  // a different projection, newer checkpoint or different branch invalidates it.
  return !!original.length && branch[original.length - 1]?.id === original.at(-1)?.id
    && original.some((entry) => entry.id === preparation.firstKeptEntryId)
    && branch.slice(original.length).every((entry) =>
      ["custom", "label", "session_info", "usage", "thinking_level_change"].includes(entry.type));
}

function due(ctx: ExtensionContext): boolean {
  const tokens = ctx.getContextUsage()?.tokens;
  if (tokens == null || !Number.isFinite(tokens) || tokens <= 200_000) return false;
  const branch = ctx.sessionManager.getBranch();
  let successes = 0;
  for (let i = branch.length - 1; i >= 0; i--) {
    const entry = branch[i];
    if (entry.type === "model_change") return false;
    if (!successes && entry.type === "custom" && entry.customType === telemetry && entry.data
      && typeof entry.data === "object" && "phase" in entry.data && entry.data.phase === "advisory") return false;
    if (entry.type !== "compaction") continue;
    const elapsed = measurement(entry)?.elapsedMs;
    if (elapsed === undefined || !Number.isFinite(elapsed) || elapsed < slow) return false;
    if (++successes === 2) return true;
  }
  return false;
}

export default function astraCompaction(pi: ExtensionAPI): void {
  let active: { cancel: AbortController; done: Promise<void> } | undefined;
  let lastAttempt: string | undefined;
  let native = 0;

  pi.on("session_before_compact", async (event, ctx) => {
    const { reason, signal, preparation } = event;
    const model = ctx.model;
    carryIndex(event);
    if (reason !== "threshold" || !isAstra(model)) {
      if (isAstra(model)) {
        native++;
        // Recovery owns its own cut and retry. Yield to it, never cancel it.
        active?.cancel.abort();
        if (active) await active.done;
      }
      return;
    }
    if (active || native || signal.aborted) return { cancel: true };
    const started = performance.now();
    const cancel = new AbortController();
    let finish!: () => void;
    const done = new Promise<void>((resolve) => { finish = resolve; });
    active = { cancel, done };
    const combined = AbortSignal.any([signal, cancel.signal]);
    const metrics = () => ({ v: 1, reason, elapsedMs: Math.floor(performance.now() - started), tokensBefore: preparation.tokensBefore });
    try {
      if (!current(event, ctx)) return { cancel: true };
      const input = history(event);
      const key = requestKey(input, model);
      if (key === lastAttempt) return { cancel: true };
      lastAttempt = key;
      const result = await rewrite(pi, ctx, input, model, combined);
      if (combined.aborted || !current(event, ctx)) return { cancel: true };
      const astraRewrite = {
        ...metrics(), phase: "complete", summaryChars: result.summary.length, inputTokens: result.usage?.input,
      };
      return { compaction: { ...result, details: { ...result.details, astraRewrite } } };
    } catch {
      // Throwing from a hook lets Pi run the default generator a second time.
      try {
        if (current(event, ctx)) pi.appendEntry(telemetry, { ...metrics(), phase: combined.aborted ? "aborted" : "failed" });
      } catch { /* A disposed session cannot accept telemetry. */ }
      return { cancel: true };
    } finally {
      active = undefined;
      finish();
    }
  });
  pi.on("session_compact", (event) => {
    if (event.reason !== "threshold" && native) native--;
    lastAttempt = undefined;
  });
  pi.on("session_compact_failed", (event) => {
    if (event.reason !== "threshold" && native) native--;
  });
  pi.on("session_shutdown", () => active?.cancel.abort());

  // Request-local only: neither an idle wake nor a message replayed as user intent.
  pi.on("context_with_system", (event, ctx) => {
    if (!isAstra(ctx.model) || !due(ctx)) return;
    const answers: boolean[] = [];
    pi.events.emit("straw-boss:rotation-advisory", {
      v: 1, sessionId: ctx.sessionManager.getSessionId(), reply: (eligible: boolean) => answers.push(eligible),
    });
    if (answers.length !== 1 || answers[0] !== true) return;
    pi.appendEntry(telemetry, { v: 1, reason: "threshold", phase: "advisory" });
    return { messages: [...event.messages, {
      role: "custom", customType: "rotation-advisory", display: false, timestamp: Date.now(),
      content: "Advisory only: the last two automatic summaries each took at least five minutes. At a safe task boundary, consider a short handoff with boss_rotate if useful. Respect requests to stay. This advice expires on compaction, model change or rotation.",
    }] };
  });
}
