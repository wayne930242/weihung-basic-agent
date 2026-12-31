import type { ExtensionAPI, ExtensionContext, SessionBeforeCompactEvent } from "@earendil-works/pi-coding-agent";
import { background } from "../compaction/background.ts";
import idleCompaction from "./idle-compaction.ts";
import { keepWarm } from "./keep-warm.ts";
import { isMillionClaude } from "../compaction/models.ts";
import { carryIndex, history, measurement, requestKey, rewrite, wholeConversation, type Model } from "../compaction/rewrite.ts";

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

interface Marker {
  position: number;
  timestamp: number;
}

function advisory(ctx: ExtensionContext): Marker | "new" | undefined {
  const branch = ctx.sessionManager.getBranch();
  let successes = 0;
  let marker: Marker | undefined;
  for (let i = branch.length - 1; i >= 0; i--) {
    const entry = branch[i];
    if (entry.type === "model_change") return;
    if (!successes && entry.type === "custom" && entry.customType === telemetry) {
      const data = entry.data;
      if (data && typeof data === "object" && "phase" in data && data.phase === "advisory"
        && "position" in data && typeof data.position === "number" && Number.isSafeInteger(data.position)
        && "timestamp" in data && typeof data.timestamp === "number") {
        marker = { position: data.position, timestamp: data.timestamp };
      }
    }
    if (entry.type !== "compaction") continue;
    const elapsed = measurement(entry)?.elapsedMs;
    if (elapsed === undefined || !Number.isFinite(elapsed) || elapsed < slow) return;
    if (++successes === 2) {
      if (marker) return marker;
      const tokens = ctx.getContextUsage()?.tokens;
      return tokens != null && Number.isFinite(tokens) && tokens > 200_000 ? "new" : undefined;
    }
  }
}

export default function astraCompaction(pi: ExtensionAPI): void {
  let active: { cancel: AbortController; done: Promise<void> } | undefined;
  let lastAttempt: string | undefined;
  let native = 0;
  const drafts = background(pi);
  const idle = idleCompaction(pi, drafts);
  if (idle.keepWarm) keepWarm(pi, () => !!active || native > 0 || idle.busy() || drafts.busy());

  pi.on("turn_end", (event, ctx) => {
    if (active || native || idle.applying() || !(isAstra(ctx.model) || isMillionClaude(ctx.model))) return drafts.discard();
    if (isMillionClaude(ctx.model) && idle.staleUsage()) return;
    drafts.turn(event, ctx, ctx.model);
  });
  pi.on("model_select", drafts.discard);
  pi.on("session_tree", drafts.discard);
  pi.on("agent_settled", (event, ctx) => {
    // An interrupted Claude turn only extends the draft's retained tail.
    if (event.aborted && !isMillionClaude(ctx.model)) drafts.discard();
    // Overlapping manual compactions can lose an end event. Only idle proves both finished.
    if (ctx.isIdle()) native = 0;
  });

  pi.on("session_before_compact", async (event, ctx) => {
    const { reason, signal, preparation } = event;
    const model = ctx.model;
    // A custom message can cross the threshold while later hooks still hold
    // an accepted idle draft. Let Pi finish writing that checkpoint once.
    if (reason === "threshold" && idle.applying() && isMillionClaude(model)) return { cancel: true };
    if (idle.claim(event)) {
      // A stale cut, a competing compaction or a filter may invalidate the
      // draft after the idle check. Never let Pi generate a manual fallback.
      try {
        if (!active && !native && !signal.aborted && !ctx.hasPendingMessages()
          && isMillionClaude(model) && current(event, ctx)) {
          const ready = drafts.take(ctx, model, event);
          if (ready) return { compaction: ready };
        }
      } catch { /* The session may have been replaced. */ }
      return { cancel: true };
    }
    carryIndex(event);
    if (isMillionClaude(model)) {
      if (reason === "threshold" && !signal.aborted && current(event, ctx)) {
        const ready = drafts.take(ctx, model, event);
        if (ready) return { compaction: ready };
      } else {
        drafts.discard();
        if (reason !== "threshold") native++;
      }
      // Pi reuses this preparation but takes instructions from the original
      // caller. Leave generation, cancellation and failure handling with Pi.
      if (preparation.isSplitTurn) Object.assign(preparation, wholeConversation(preparation));
      return;
    }
    if (reason !== "threshold" || !isAstra(model)) {
      drafts.discard();
      if (isAstra(model)) {
        native++;
        // Recovery owns its own cut and retry. Yield to it, never cancel it.
        active?.cancel.abort();
        if (active) await active.done;
      }
      return;
    }
    if (active || native || signal.aborted) {
      drafts.discard();
      return { cancel: true };
    }
    const started = performance.now();
    const cancel = new AbortController();
    let finish!: () => void;
    const done = new Promise<void>((resolve) => { finish = resolve; });
    active = { cancel, done };
    const combined = AbortSignal.any([signal, cancel.signal]);
    const metrics = () => ({ v: 1, reason, elapsedMs: Math.floor(performance.now() - started), tokensBefore: preparation.tokensBefore });
    try {
      if (!current(event, ctx)) {
        drafts.discard();
        return { cancel: true };
      }
      const ready = drafts.take(ctx, model, event);
      if (ready) return { compaction: ready };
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
    drafts.discard();
    if (event.reason !== "threshold" && native) native--;
    lastAttempt = undefined;
  });
  pi.on("session_compact_failed", (event) => {
    if (event.reason !== "threshold" && native) native--;
  });
  pi.on("session_shutdown", () => {
    drafts.discard();
    active?.cancel.abort();
  });

  // Persist one position, not the text. Re-project it until the next boundary
  // so the main can still see it at a safe pause several tools later.
  pi.on("context_with_system", ({ messages }, ctx) => {
    if (!isAstra(ctx.model)) return;
    const notice = advisory(ctx);
    if (!notice) return;
    const answers: boolean[] = [];
    pi.events.emit("straw-boss:rotation-advisory", {
      v: 1, sessionId: ctx.sessionManager.getSessionId(), reply: (eligible: boolean) => answers.push(eligible),
    });
    if (answers.length !== 1 || answers[0] !== true) return;
    const marker = notice === "new" ? { position: messages.length, timestamp: messages.at(-1)?.timestamp ?? Date.now() } : notice;
    if (notice === "new") pi.appendEntry(telemetry, { v: 1, reason: "threshold", phase: "advisory", ...marker });
    // Preserve the cached prefix when possible. If a context filter changed it,
    // append safely rather than inserting between a tool call and its results.
    const anchor = messages[marker.position - 1];
    const index = anchor?.timestamp === marker.timestamp && anchor.role !== "assistant"
      && messages[marker.position]?.role !== "toolResult" ? marker.position : messages.length;
    return { messages: [...messages.slice(0, index), {
      role: "custom", customType: "rotation-advisory", display: false, timestamp: marker.timestamp,
      content: "Advisory only: the last two automatic summaries each took at least five minutes. At a safe task boundary, consider a short handoff with boss_rotate if useful. Respect requests to stay. This advice expires on compaction, model change or rotation.",
    }, ...messages.slice(index)] };
  });
}
