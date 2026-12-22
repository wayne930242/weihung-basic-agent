import {
  SettingsManager, type ExtensionAPI, type ExtensionContext, type SessionBeforeCompactEvent, type TurnEndEvent,
} from "@earendil-works/pi-coding-agent";
import { backgroundRoutes, candidates, draftProfile, modelKey, type DraftProfile } from "./models.ts";
import { rewrite, type Model, type Preparation } from "./rewrite.ts";
import { fits, snapshot, type Snapshot } from "./snapshot.ts";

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
  // Keep even an exhausted job until the next boundary. No retries per turn.
}

export function background(pi: ExtensionAPI) {
  const routes = backgroundRoutes();
  let job: Job | undefined;

  function discard() {
    job?.cancel.abort();
    job = undefined;
  }

  function take(ctx: ExtensionContext, model: Model, { preparation }: SessionBeforeCompactEvent) {
    const pending = job;
    try {
      const { settings, tokensBefore } = preparation;
      if (!pending?.ready || !current(pending, ctx, settings)) return;
      const entries = ctx.sessionManager.buildSessionProjection().entries;
      const { result, elapsedMs, backgroundModel } = pending.ready;
      if (!fits(pending.snap, entries, result.summary, model.contextWindow - settings.reserveTokens, preparation)) return;
      const astraRewrite = {
        v: 1, reason: "threshold", phase: "complete", elapsedMs, backgroundModel, tokensBefore,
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
    if (event.outcome === "aborted" || (event.message.role === "assistant" && event.message.stopReason === "length")
      || event.entries.some(e => e.type === "context_edit" || e.type === "compaction")) return discard();
    if (event.outcome !== "completed" || routes?.length === 0) return;
    const profile = draftProfile(model);
    const tokens = ctx.getContextUsage()?.tokens;
    if (tokens == null || !Number.isFinite(tokens) || tokens < profile.startTokens) return;
    const settings = SettingsManager.inMemory(pi.getSettings()).getCompactionSettings(model);
    if (job && !current(job, ctx, settings)) discard();
    if (job || !settings.enabled || tokens > model.contextWindow - settings.reserveTokens) return;
    const models = candidates(ctx.modelRegistry.getAvailable(), routes ?? profile.routes);
    if (!models.length) return;
    const snap = snapshot(ctx, settings, tokens, profile);
    if (!snap) return;
    job = { cancel: new AbortController(), snap, model: modelKey(model), session: ctx.sessionManager.getSessionId() };
    void generate(pi, ctx, job, models, profile).catch(() => { /* Disposed context: no draft. */ });
  }

  return { turn, discard, take };
}
