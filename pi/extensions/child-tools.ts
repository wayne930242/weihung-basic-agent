import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// Every request of a session rereads the description of every tool it has. A subagent that ends by itself never uses these (one week of 12/2026:
// 5,717 subagents, at most a handful of uses each), so it starts without them. A role that names its own `tools:` keeps exactly those.

export const UNUSED = new Set([
  "team_work", "show_doc", "codex_generate_image", "codex_list_image_artifacts", "secret_drop", "scoped_check",
  "goal_wait", "goal_blocked", "goal_complete", "evals_query", "evals_label", "link_job", "link_request",
  "memory_write", "memory_forget", "memory_restore",
]);

/** Skills no more than five of those subagents read; the list of skills is reread the same way. One the task names stays. */
export const UNREAD_SKILLS = new Set([
  "gccli", "gdcli", "gmcli", "transcribe", "vscode", "youtube-transcript", "find-skills", "orchestrate", "recording-with-obs", "analyzing-evals", "answering",
  "agent-desktop", "briefing-gpt-agents", "running-on-colab", "triaging-security-advisories", "imagegen", "grilling", "grill-my-thought",
  "publishing-pi-extensions", "maintaining-pi-setup", "memory", "team-work", "deploying", "integrating",
]);

type Entry = { type: string; message?: { role: string; content?: string | readonly { type: string; text?: string }[] } };
/** The words the session began with, also after a reload or a resume. */
function firstTask(entries: readonly Entry[]): string | undefined {
  const content = entries.find((entry) => entry.type === "message" && entry.message?.role === "user")?.message?.content;
  return typeof content === "string" ? content : content?.map((part) => part.text ?? "").join("\n");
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
  // The first task decides for the whole session, and the options are edited rather than a prompt returned: pi forces a returned prompt whole,
  // and a prompt that differs between two runs costs the cached conversation.
  let task: string | undefined;
  pi.on("before_agent_start", (event, ctx) => {
    task ??= firstTask(ctx.sessionManager.getBranch() as readonly Entry[]) ?? event.prompt ?? "";
    const words = task, options = event.systemPromptOptions;
    options.skills = options.skills?.filter(({ name }) => !UNREAD_SKILLS.has(name) || new RegExp(`(?<![\\w-])${name}(?![\\w-])`).test(words));
  });
}
