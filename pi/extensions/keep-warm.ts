import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

interface Usage {
  ok: boolean;
  cacheRead: number;
  cacheWrite: number;
  at: number;
}
interface Prefix {
  v: 1;
  sessionId: string;
  modelId: string;
  tokens: number;
  at: number;
  ping(signal: AbortSignal): Promise<Usage | undefined>;
}

// pi-todo-monitor publishes monitor starts and finishes, but no loop snapshot
// event. Read its session-scoped store only when a ping is due.
function activeLoop(id: string): boolean {
  if (!/^[a-zA-Z0-9_-]+$/.test(id)) return false;
  try {
    const path = join(homedir(), ".pi", "loops", `loops-${id}.json`);
    const { loops } = JSON.parse(readFileSync(path, "utf8"));
    return Array.isArray(loops) && loops.some(loop => loop?.status === "active" && loop.expiresAt > Date.now());
  } catch { return false; }
}

export function keepWarm(pi: ExtensionAPI, compacting: () => boolean, intervalMs = 50 * 60_000) {
  if (process.env.PI_SUBAGENT_AUTO_EXIT === "1") return;
  const monitors = new Set<string>();
  const openTodos = new Set<string>();
  let offered: Prefix | undefined;
  let pending: ReturnType<typeof setTimeout> | undefined;
  let running: AbortController | undefined;
  let closed = false;

  pi.events.on("todo:changed", data => {
    const change = data as { v?: number; sessionId?: string; tasks?: unknown };
    if (change?.v !== 1 || !change.sessionId || !Array.isArray(change.tasks)) return;
    if (change.tasks.some(task => task?.status === "pending" || task?.status === "in_progress")) openTodos.add(change.sessionId);
    else openTodos.delete(change.sessionId);
  });
  pi.events.on("monitor:started", data => {
    const id = (data as { monitorId?: string })?.monitorId;
    if (id) monitors.add(id);
  });
  pi.events.on("monitor:finished", data => {
    const id = (data as { monitorId?: string })?.monitorId;
    if (id) monitors.delete(id);
  });

  function stop() {
    offered = undefined;
    clearTimeout(pending);
    running?.abort();
    running = undefined;
  }
  pi.on("agent_start", stop);
  pi.on("model_select", stop);
  pi.on("session_tree", stop);
  pi.on("session_before_compact", stop);
  pi.on("session_compact", stop);
  pi.on("session_shutdown", () => { closed = true; stop(); });
  pi.events.on("claude-bridge:cache-ready", data => {
    const prefix = data as Prefix;
    if (prefix?.v === 1 && Number.isFinite(prefix.tokens) && prefix.tokens >= 50_000
      && Number.isFinite(prefix.at) && typeof prefix.ping === "function") offered = prefix;
  });
  pi.on("agent_settled", (event, ctx) => {
    const prefix = offered;
    offered = undefined;
    if (!prefix || event.aborted || closed || prefix.sessionId !== ctx.sessionManager.getSessionId()) return;
    stop();
    const cancel = running = new AbortController();
    schedule(ctx, prefix, cancel.signal, prefix.at, 0);
  });

  function schedule(ctx: ExtensionContext, prefix: Prefix, signal: AbortSignal, at: number, count: number) {
    const delay = Math.max(0, at + intervalMs - Date.now());
    pending = setTimeout(() => { void check().catch(() => { /* A disposed session cannot accept telemetry. */ }); }, delay);
    pending.unref?.();
    async function check() {
      const ms = Date.now() - at;
      // The wall clock can run behind the timer's; wait out the rest.
      if (!signal.aborted && ms < intervalMs) return schedule(ctx, prefix, signal, at, count);
      const model = ctx.model;
      if (signal.aborted || ms >= 60 * 60_000 || !ctx.isIdle() || ctx.hasPendingMessages() || compacting()
        || model?.provider !== "claude-bridge" || model.api === "pi-virtual" || model.contextWindow !== 1_000_000
        || model.id !== prefix.modelId || ctx.sessionManager.getSessionId() !== prefix.sessionId
        || !(openTodos.has(prefix.sessionId) || monitors.size || activeLoop(prefix.sessionId))) return;
      const started = performance.now();
      let result: Usage | undefined;
      try { result = await prefix.ping(signal); }
      catch { result = { ok: false, cacheRead: 0, cacheWrite: 0, at: Date.now() }; }
      // No query was launched (e.g. a different account), or its journal was replaced.
      if (!result || closed || ctx.sessionManager.getSessionId() !== prefix.sessionId) return;
      const { cacheRead, cacheWrite } = result;
      const ok = !signal.aborted && result.ok && cacheRead >= prefix.tokens / 2;
      pi.appendEntry("claude-cache-warm", { v: 1, ok, cacheRead, cacheWrite, elapsedMs: Math.floor(performance.now() - started) });
      if (ok && count < 3) schedule(ctx, prefix, signal, result.at, count + 1);
    }
  }
}
