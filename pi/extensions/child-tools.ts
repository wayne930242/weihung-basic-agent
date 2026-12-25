import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// Every request of a session rereads the description of every tool it has. A subagent that ends by itself never uses these (one week of 12/2026:
// 5,717 subagents, at most a handful of uses each), so it starts without them. A role that names its own `tools:` keeps exactly those.

export const UNUSED = new Set([
  "team_work", "ask_user_question", "show_doc", "codex_generate_image", "codex_list_image_artifacts", "secret_drop", "scoped_check",
  "goal_wait", "goal_blocked", "goal_complete", "evals_query", "evals_label", "link_job", "link_request",
  "memory_write", "memory_forget", "memory_restore", "LoopUpdate",
]);

export default function childTools(pi: ExtensionAPI, env: NodeJS.ProcessEnv = process.env, argv: readonly string[] = process.argv): void {
  if (env.PI_SUBAGENT_AUTO_EXIT !== "1" || argv.some((arg) => /^(?:-t|-xt|--(?:exclude-)?tools(?:=.*)?)$/.test(arg))) return;
  pi.on("session_start", () => {
    const active = pi.getActiveTools();
    const kept = active.filter((name) => !UNUSED.has(name));
    if (kept.length !== active.length) pi.setActiveTools(kept);
  });
}
