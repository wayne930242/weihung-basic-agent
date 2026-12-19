import {
  SettingsManager, type ExtensionAPI, type ExtensionContext, type SessionBeforeCompactEvent, type TurnEndEvent,
} from "@earendil-works/pi-coding-agent";
import { backgroundRoutes, candidates, modelKey } from "./models.ts";
import { rewrite, type Model, type Preparation } from "./rewrite.ts";
import { fits, snapshot, type Snapshot } from "./snapshot.ts";

const startTokens = 200_000;
const timeoutMs = 90_000;

interface Job {
  cancel: AbortController;
  session: string;
  model: string;
  snap: Snapshot;
  ready?: { result: Awaited<ReturnType<typeof rewrite>>; backgroundModel: string; elapsedMs: number };
}

function current(job: Job, ctx: ExtensionContext, settings: Preparation["settings"]) {
  if (job.cancel.signal.aborted || !ctx.model || modelKey(ctx.model) !== job.model
    || ctx.sessionManager.getSessionId() !== job.session) return false;
  const { length, leaf, input } = job.snap;
  const branch = ctx.sessionManager.getBranch();
  return settings.enabled && settings.reserveTokens === input.settings.reserveTokens
    && settings.keepRecentTokens === input.settings.keepRecentTokens && branch[length - 1]?.id === leaf
    && !branch.slice(length).some(entry => ["context_edit", "compaction", "model_change", "branch_summary"].includes(entry.type));
}

async function generate(pi: ExtensionAPI, ctx: ExtensionContext, job: Job, models: Model[]) {
  const started = performance.now();
  for (const model of models) {
    if (!current(job, ctx, job.snap.input.settings)) return;
    const timeout = new AbortController();
    const signal = AbortSignal.any([job.cancel.signal, timeout.signal]);
    const timer = setTimeout(() => timeout.abort(), timeoutMs);
    try {
      // A provider may ignore abort. Never wait for a stale call or allow a
      // late response to replace the next candidate's completed checkpoint.
      const result = await Promise.race([
        rewrite(pi, ctx, job.snap.input, model, signal, "background"),
        new Promise<never>((_, reject) => signal.addEventListener("abort", () => reject(signal.reason), { once: true })),
      ]);
      if (!signal.aborted && current(job, ctx, job.snap.input.settings)) {
        job.ready = { result, backgroundModel: modelKey(model), elapsedMs: Math.floor(performance.now() - started) };
      }
      return;
    } catch {
      if (job.cancel.signal.aborted) return;
    } finally {
      clearTimeout(timer);
    }
  }
  // Keep even an exhausted job until the next boundary. No retries per turn.
}

export function background(pi: ExtensionAPI) {
  const routes = backgroundRoutes();
  let job: Job | undefined;

  function discard() {
    job?.cancel.abort();
    job = undefined;
  }

  function take(ctx: ExtensionContext, model: Model, tokensBefore: number, source: TurnEndEvent | SessionBeforeCompactEvent) {
    const pending = job;
    try {
      if (!pending?.ready) return;
      const native = source.type === "session_before_compact" ? source.preparation : undefined;
      const settings = native?.settings ?? SettingsManager.inMemory(pi.getSettings()).getCompactionSettings(model);
      if (!current(pending, ctx, settings)) return;
      const entries = source.type === "turn_end" ? source.context.contextEntries : ctx.sessionManager.buildSessionProjection().entries;
      const { result, elapsedMs, backgroundModel } = pending.ready;
      if (!fits(pending.snap, entries, result.summary, model.contextWindow - settings.reserveTokens, native)) return;
      const astraRewrite = {
        v: 1, reason: "threshold", phase: "complete", elapsedMs, backgroundModel, tokensBefore,
        summaryChars: result.summary.length, inputTokens: result.usage?.input,
      };
      return { ...result, tokensBefore, details: { ...result.details, astraRewrite } };
    } catch {
      return; // A failed draft check must not prevent the ordinary threshold rewrite.
    } finally {
      discard();
    }
  }

  function turn(event: TurnEndEvent, ctx: ExtensionContext, model: Model) {
    if (event.outcome !== "completed" || (event.message.role === "assistant" && event.message.stopReason === "length")
      || event.entries.some(e => e.type === "context_edit" || e.type === "compaction")) {
      return discard();
    }
    const tokens = ctx.getContextUsage()?.tokens;
    if (tokens == null || !Number.isFinite(tokens) || tokens < startTokens || routes?.length === 0) return;
    const settings = SettingsManager.inMemory(pi.getSettings()).getCompactionSettings(model);
    if (job && !current(job, ctx, settings)) discard();
    if (!settings.enabled) return;
    if (tokens > model.contextWindow - settings.reserveTokens) {
      // Do not force an idle compaction. A terminating turn goes through Pi's
      // usual threshold check; a continuing turn can commit directly here.
      if (event.toolResults.length || event.continue || ctx.hasPendingMessages()) {
        const result = take(ctx, model, tokens, event);
        if (result) return { entries: [...event.entries, { type: "compaction" as const, ...result }] };
      }
      return;
    }
    if (job) return;
    const models = candidates(ctx.modelRegistry.getAvailable(), routes);
    if (!models.length) return;
    const snap = snapshot(ctx, settings, tokens, startTokens);
    if (!snap) return;
    job = { cancel: new AbortController(), snap, model: modelKey(model), session: ctx.sessionManager.getSessionId() };
    void generate(pi, ctx, job, models).catch(() => { /* Disposed context: no draft. */ });
  }

  return { turn, discard, take };
}
