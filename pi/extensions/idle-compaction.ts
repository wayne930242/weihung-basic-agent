import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import type { ExtensionAPI, ExtensionContext, SessionBeforeCompactEvent } from "@earendil-works/pi-coding-agent";
import type { background } from "../compaction/background.ts";
import type policySchema from "../compaction.json";

interface DraftRequest {
  id: string;
  applying: boolean;
  settled?: ExtensionContext;
}

export default function idleCompaction(pi: ExtensionAPI, drafts?: Pick<ReturnType<typeof background>, "idle">) {
  // Pi can reuse this factory, and /reload leaves imported JSON in Node's module cache.
  const policy: typeof policySchema = JSON.parse(readFileSync(new URL("../compaction.json", import.meta.url), "utf8"));
  const models = new Map(Object.entries(policy.models));
  let request: DraftRequest | "native" | undefined;
  let pending: ReturnType<typeof setTimeout> | undefined;
  let closed = false;
  let staleUsage = false;
  let overflows = { model: "", count: 0 };
  const hinted = new Set<string>();

  const idleDefault = (window: number | undefined): number | null => {
    const { percent, maxTokens, minWindow } = policy.idleDefault;
    // In a small window the system prompt and pi's kept tail alone reach the threshold: compacting fails or repeats.
    if (typeof window !== "number" || !Number.isSafeInteger(window) || window < minWindow) return null;
    return Math.min(Math.floor(window * percent / 100), maxTokens);
  };

  // Two overflows in a row, with nothing else compacting in between, point at a configured window above the real one.
  const countOverflow = (reason: string, ctx: ExtensionContext): void => {
    const model = ctx.model;
    if (reason !== "overflow" || !model) {
      overflows = { model: "", count: 0 };
      return;
    }
    const key = `${model.provider}/${model.id}`;
    overflows = { model: key, count: overflows.model === key ? overflows.count + 1 : 1 };
    if (overflows.count < 2 || hinted.has(key) || !ctx.hasUI) return;
    hinted.add(key);
    const row = models.has(key) ? " Its row in weihung-basic-agent's pi/compaction.json needs the same correction." : "";
    ctx.ui.notify(`Context overflowed twice in a row on ${key}: its real context window may be smaller than the configured `
      + `${model.contextWindow?.toLocaleString("en-US")} tokens. Correct the model's contextWindow in ~/.pi/agent/models.json `
      + `(providers.${model.provider}.modelOverrides["${model.id}"], or its entry under models).${row}`, "warning");
  };

  const clear = () => {
    clearTimeout(pending);
    pending = undefined;
    if (request && request !== "native") request.settled = undefined;
  };
  const done = () => {
    const settled = request !== "native" && request?.settled;
    request = undefined;
    if (settled) schedule(settled);
  };

  const check = (ctx: ExtensionContext): void => {
    pending = undefined;
    // Until a turn follows a compaction, compacting again would only summarize the same history.
    if (closed || request || staleUsage || !ctx.isIdle() || ctx.hasPendingMessages()) return;
    const model = ctx.model;
    const rule = model && models.get(`${model.provider}/${model.id}`);
    const threshold = rule && "idleTokens" in rule ? rule.idleTokens : idleDefault(model?.contextWindow);
    if (threshold === null) return;
    const tokens = ctx.getContextUsage()?.tokens;
    if (tokens == null || !Number.isFinite(tokens) || tokens <= threshold) return;
    if (drafts && model && rule && "idleDraft" in rule && rule.idleDraft) {
      const action = drafts.idle(ctx, model, tokens, () => {
        if (!pending) check(ctx); // A newly settled run already scheduled its own check.
      });
      if (action === "defer") return;
      // Both /compact and ctx.compact() enter Pi as manual. Tag only our own
      // ready draft so concurrent user instructions always reach Pi unchanged.
      if (action === "ready") request = { id: randomUUID(), applying: false };
    }
    request ??= "native";
    ctx.compact({ customInstructions: request === "native" ? undefined : request.id, onComplete: done, onError: done });
  };

  const schedule = (ctx: ExtensionContext): void => {
    if (closed) return;
    // A child can start and finish while another before-compact hook runs.
    // If its turn invalidates that preparation, keep the new idle boundary.
    if (request && request !== "native") {
      request.settled = ctx;
      return;
    }
    clearTimeout(pending);
    pending = setTimeout(() => check(ctx), 100);
  };

  pi.on("session_start", (_event, ctx) => schedule(ctx));
  pi.on("agent_settled", (_event, ctx) => schedule(ctx));
  pi.on("model_select", (_event, ctx) => {
    overflows = { model: "", count: 0 };
    schedule(ctx);
  });
  pi.on("session_shutdown", () => { closed = true; clear(); });

  // A child response still streaming when Pi writes our checkpoint reports
  // usage for the old prefix. Only the next turn sees the shorter history.
  const applying = () => request !== "native" && request?.applying === true;
  pi.on("session_compact", (event, ctx) => {
    staleUsage = true;
    countOverflow(event.reason, ctx);
  });
  pi.on("turn_start", () => { staleUsage = false; });

  function claim(event: SessionBeforeCompactEvent) {
    if (event.reason === "manual" && request && request !== "native" && event.customInstructions === request.id) {
      request.applying = true;
      return true;
    }
    clear();
    return false;
  }
  return { claim, applying, staleUsage: () => staleUsage, busy: () => !!request, keepWarm: policy.keepWarm === true };
}
