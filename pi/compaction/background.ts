import {
  SettingsManager, type ExtensionAPI, type ExtensionContext, type SessionBeforeCompactEvent, type TurnEndEvent,
} from "@earendil-works/pi-coding-agent";
import { backgroundRoutes, candidates, draftProfile, isMillionClaude, modelKey, type DraftProfile } from "./models.ts";
import { rewrite, type Model, type Preparation } from "./rewrite.ts";
import { fits, snapshot, type Snapshot } from "./snapshot.ts";

interface Job {
  origin: "idle" | "turn";
  cancel: AbortController;
  session: string;
  model: string;
  snap: Snapshot;
  onReady?: () => void;
  exhausted?: true;
  ready?: { result: Awaited<ReturnType<typeof rewrite>>; backgroundModel: string; elapsedMs: number };
}

function current(job: Job, ctx: ExtensionContext, settings: Preparation["settings"]) {
  if (job.cancel.signal.aborted || !ctx.model || modelKey(ctx.model) !== job.model
    || ctx.sessionManager.getSessionId() !== job.session) return false;
  const { length, leaf, input } = job.snap;
  const branch = ctx.sessionManager.getBranch();
  if (!settings.enabled || settings.reserveTokens !== input.settings.reserveTokens
    || settings.keepRecentTokens !== input.settings.keepRecentTokens || branch[length - 1]?.id !== leaf) return false;
  const suffix = branch.slice(length);
  return !suffix.some(entry => {
    if (entry.type !== "context_edit") return ["compaction", "model_change", "branch_summary"].includes(entry.type);
    // Pi omits a failed attempt before retrying. An omission entirely after
    // the snapshot changes neither the summary nor the snapshot's kept tail.
    return entry.replacement !== null || !suffix.some(target => target.id === entry.targetId);
  });
}

async function generate(pi: ExtensionAPI, ctx: ExtensionContext, job: Job, models: Model[], profile: DraftProfile) {
  const started = performance.now();
  for (const model of models) {
    if (!current(job, ctx, job.snap.input.settings)) return;
    const timeout = new AbortController();
    const signal = AbortSignal.any([job.cancel.signal, timeout.signal]);
    const timer = setTimeout(() => timeout.abort(), profile.timeoutMs);
    try {
      // A provider may ignore abort. Never wait for a stale call or allow a
      // late response to replace the next candidate's completed checkpoint.
      const result = await Promise.race([
        rewrite(pi, ctx, job.snap.input, model, signal, profile),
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
  // Leave the exhausted job in the slot so repeated idle checks do not retry.
  job.exhausted = true;
}

export function background(pi: ExtensionAPI) {
  const routes = backgroundRoutes();
  let job: Job | undefined;

  function discard() {
    job?.cancel.abort();
    job = undefined;
  }

  function take(ctx: ExtensionContext, model: Model, { preparation, reason }: SessionBeforeCompactEvent) {
    const pending = job;
    try {
      const { settings, tokensBefore } = preparation;
      if (!pending?.ready || !current(pending, ctx, settings)) return;
      const entries = ctx.sessionManager.buildSessionProjection().entries;
      const { result, elapsedMs, backgroundModel } = pending.ready;
      if (!fits(pending.snap, entries, result.summary, model.contextWindow - settings.reserveTokens, preparation)) return;
      const astraRewrite = {
        v: 1, reason: reason === "manual" ? "idle" : reason, phase: "complete", elapsedMs, backgroundModel, tokensBefore,
        ...(draftProfile(model).prompt === "native" ? { nativePrompt: true } : {}),
        summaryChars: result.summary.length, inputTokens: result.usage?.input,
      };
      return { ...result, tokensBefore, details: { ...result.details, astraRewrite } };
    } catch {
      return; // A failed draft check must not prevent the ordinary threshold rewrite.
    } finally {
      discard();
    }
  }

  // Only prepare here. Writing a compaction entry at turn_end would bypass
  // pre-compaction guards and session_compact listeners on continuing turns.
  function turn(event: TurnEndEvent, ctx: ExtensionContext, model: Model): void {
    if ((event.outcome === "aborted" && !isMillionClaude(model)) || (event.message.role === "assistant" && event.message.stopReason === "length")
      || event.entries.some(e => e.type === "context_edit" || e.type === "compaction")) return discard();
    if (event.outcome !== "completed" || routes?.length === 0) return;
    const tokens = ctx.getContextUsage()?.tokens;
    const { startTokens } = draftProfile(model);
    if (tokens == null || !Number.isFinite(tokens) || tokens < startTokens) return;
    // A reload can start an idle draft even above the working threshold.
    if (job?.exhausted && job.origin === "idle") discard();
    start("turn", ctx, model, tokens, SettingsManager.inMemory(pi.getSettings()).getCompactionSettings(model));
  }

  function start(origin: Job["origin"], ctx: ExtensionContext, model: Model, tokens: number, settings: Preparation["settings"]) {
    const profile = draftProfile(model);
    if (job && !current(job, ctx, settings)) discard();
    if (job || !settings.enabled || tokens > model.contextWindow - settings.reserveTokens) return;
    const models = candidates(ctx.modelRegistry.getAvailable(), routes ?? profile.routes);
    if (!models.length) return;
    const snap = snapshot(ctx, settings, tokens, profile);
    if (!snap) return;
    const started: Job = {
      origin, cancel: new AbortController(), snap, model: modelKey(model), session: ctx.sessionManager.getSessionId(),
    };
    job = started;
    void generate(pi, ctx, started, models, profile).then(() => {
      if (job === started && started.ready) started.onReady?.();
    }).catch(() => { /* Disposed context: no draft. */ });
  }

  function idle(ctx: ExtensionContext, model: Model, tokens: number, onReady: () => void) {
    if (!isMillionClaude(model) || routes?.length === 0) return "native";
    try {
      const settings = SettingsManager.inMemory(pi.getSettings()).getCompactionSettings(model);
      if (!settings.enabled) return "native";
      start("idle", ctx, model, tokens, settings);
      if (job?.ready) return "ready";
      if (tokens > model.contextWindow - settings.reserveTokens) return "native";
      // An exhausted job stays in the slot. Only success wakes an idle check.
      if (job) job.onReady = onReady;
    } catch { /* Preparation is speculative, even when the registry is unavailable. */ }
    return "defer";
  }

  return { turn, idle, discard, take, busy: () => !!job && !job.ready && !job.exhausted };
}
