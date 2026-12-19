import { readFileSync } from "node:fs";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import type policySchema from "../compaction.json";

export default function idleCompaction(pi: ExtensionAPI): void {
  // Pi can reuse this factory, and /reload leaves imported JSON in Node's module cache.
  const policy: typeof policySchema = JSON.parse(readFileSync(new URL("../compaction.json", import.meta.url), "utf8"));
  const models = new Map(Object.entries(policy.models));
  let compacting = false;
  let pending: ReturnType<typeof setTimeout> | undefined;

  const check = (ctx: ExtensionContext): void => {
    pending = undefined;
    if (compacting || !ctx.isIdle() || ctx.hasPendingMessages()) return;
    const model = ctx.model;
    const rule = model && models.get(`${model.provider}/${model.id}`);
    const threshold = rule ? rule.idleTokens : policy.defaultIdleTokens;
    if (threshold === null) return;
    const tokens = ctx.getContextUsage()?.tokens;
    if (tokens == null || !Number.isFinite(tokens) || tokens <= threshold) return;
    compacting = true;
    ctx.compact({
      onComplete: () => { compacting = false; },
      onError: () => { compacting = false; },
    });
  };

  const schedule = (ctx: ExtensionContext): void => {
    if (pending) clearTimeout(pending);
    pending = setTimeout(() => check(ctx), 100);
  };

  pi.on("session_start", (_event, ctx) => schedule(ctx));
  pi.on("agent_settled", (_event, ctx) => schedule(ctx));
  pi.on("model_select", (_event, ctx) => schedule(ctx));
  pi.on("session_shutdown", () => {
    if (pending) clearTimeout(pending);
    pending = undefined;
  });
}
