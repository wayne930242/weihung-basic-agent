import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// Every request of a session rereads the description of every tool it has. A subagent that ends by itself never uses these (one week of 12/2026:
// 5,717 subagents, at most a handful of uses each), so it starts without them. A role that names its own `tools:` keeps exactly those.

export const UNUSED = new Set([
  "team_work", "ask_user_question", "show_doc", "codex_generate_image", "codex_list_image_artifacts", "secret_drop", "scoped_check",
  "goal_wait", "goal_blocked", "goal_complete", "evals_query", "evals_label", "link_job", "link_request",
  "memory_write", "memory_forget", "memory_restore", "LoopUpdate",
]);

/** Skills no more than five of those subagents read; the list of skills is reread the same way. One the task names stays. */
export const UNREAD_SKILLS = new Set([
  "gccli", "gdcli", "gmcli", "transcribe", "vscode", "youtube-transcript", "find-skills", "orchestrate", "recording-with-obs", "analyzing-evals", "answering",
  "agent-desktop", "briefing-gpt-agents", "running-on-colab", "triaging-security-advisories", "imagegen", "grilling", "grill-my-thought",
  "publishing-pi-extensions", "maintaining-pi-setup", "memory", "team-work", "deploying", "integrating",
]);

/** The prompt without the entries of `UNREAD_SKILLS`, but for those `task` names. */
export function withoutUnread(systemPrompt: string, task: string): string {
  return systemPrompt.replace(/[ \t]*<skill>\s*<name>([^<]+)<\/name>[^]*?<\/skill>\n?/g, (entry, name: string) =>
    UNREAD_SKILLS.has(name) && !new RegExp(`(?<![\\w-])${name}(?![\\w-])`).test(task) ? "" : entry);
}

export default function childTools(pi: ExtensionAPI, env: NodeJS.ProcessEnv = process.env, argv: readonly string[] = process.argv): void {
  if (env.PI_SUBAGENT_AUTO_EXIT !== "1") return;
  const ownTools = argv.some((arg) => /^(?:-t|-xt|--(?:exclude-)?tools(?:=.*)?)$/.test(arg));
  pi.on("session_start", () => {
    if (ownTools) return;
    const active = pi.getActiveTools();
    const kept = active.filter((name) => !UNUSED.has(name));
    if (kept.length !== active.length) pi.setActiveTools(kept);
  });
  // The first task decides for the whole session: a list that changed between turns would cost the cached conversation.
  let task: string | undefined;
  pi.on("before_agent_start", (event) => {
    task ??= event.prompt;
    const systemPrompt = withoutUnread(event.systemPrompt, task);
    return systemPrompt === event.systemPrompt ? undefined : { systemPrompt };
  });
}
