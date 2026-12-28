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

const goals = new Set(["goal_wait", "goal_blocked", "goal_complete"]);
const artifacts = "codex_list_image_artifacts";
const sources = "source_check";
const imageSkill = /(?:^|[\\/])imagegen[\\/]SKILL\.md$/;

function sessionTools(pi: ExtensionAPI) {
  let enabled = false, first = true;
  const pending = new Set<string>();
  function load(name: string) {
    if (!pending.delete(name)) return;
    const active = pi.getActiveTools();
    if (!active.includes(name)) pi.setActiveTools([...active, name]);
  }
  pi.on("session_start", () => { enabled = false; first = true; pending.clear(); });
  pi.on("before_agent_start", (event, ctx) => {
    if (first) {
      first = false;
      const tools = pi.getAllTools?.() ?? [];
      enabled = tools.some(t => t.name === "tool_search" && t.reachesTools && t.exposure && t.exposure !== "hidden");
      if (!enabled) return;
      // Wait for the web extension to finish selecting its own tools. Preserve a previous activation on reload.
      const active = pi.getActiveTools();
      const used = new Set<string>();
      for (const e of ctx.sessionManager.getBranch()) {
        if (e.type !== "message") continue;
        if (e.message.role === "toolResult" && !e.message.isError) used.add(e.message.toolName);
        if (e.message.role === "system") {
          for (const t of e.message.toolsRemoved ?? []) used.delete(t.name);
          for (const t of e.message.toolsAdded ?? []) used.add(t.name);
        }
      }
      if (active.includes(sources) && !used.has(sources)) pending.add(sources);
      if (active.includes(artifacts) && !used.has(artifacts)) pending.add(artifacts);
      if (pending.size) {
        const kept = active.filter(name => !pending.has(name));
        if (pending.has(sources) && !kept.includes("web_enable") && tools.some(t => t.name === "web_enable" && t.exposure !== "hidden")) kept.push("web_enable");
        pi.setActiveTools(kept);
      }
    }
    if ("prompt" in event && event.prompt.startsWith('<skill name="imagegen"')) load(artifacts);
  });
  pi.on("tool_result", e => {
    // The native index contains deferred tools, not other packages' inactive direct tools.
    if (e.toolName === "tool_search" && !e.isError) {
      const name = String(e.input?.query).trim();
      if (!pending.has(name)) return;
      load(name);
      if (!pi.getActiveTools().includes(name)) return;
      const loaded = (e.details as { loaded?: string[] } | undefined)?.loaded ?? [];
      const text = `${name} is available from the next call.`;
      return { content: [...(loaded.length ? e.content : []), { type: "text" as const, text }], details: { loaded: [...loaded, name] } };
    }
    if (e.toolName === "codex_generate_image" || e.toolName === "codex_generate_image_artifact" ||
      (e.toolName === "read" && !e.isError && imageSkill.test(String(e.input?.path)))) load(artifacts);
    if (!e.isError && e.toolName === "web_enable") load(sources);
  });
  // pi-goal checks getActiveTools *before* /goal starts or resumes. Keep its model-only tools selected
  // and omit their declarations only from requests without a live contract (including mid-run changes).
  pi.on("context_with_system", ({ messages }, ctx) => {
    if (!enabled) return;
    const contract = messages.findLast(m => m.role === "custom" && m.customType === "goal-contract");
    if (contract?.role === "custom" && (contract.details as { state?: string } | undefined)?.state === "active") return;
    const saved = ctx.sessionManager.getBranch().findLast(e => e.type === "custom" && e.customType === "goal-state");
    const status = saved?.type === "custom" && (saved.data as { goal?: { status?: string } } | undefined)?.goal?.status;
    if (status === "active" || status === "budget_limited") return;
    // A newer goal extension may change both marker names. Keep its controls with the contract.
    if (!contract && !saved && messages.some(m => {
      if (!("content" in m)) return false;
      const content = m.content;
      return typeof content === "string" ? content.includes("<goal_id>") :
        Array.isArray(content) && content.some(c => c.type === "text" && c.text.includes("<goal_id>"));
    })) return;
    return { messages: messages.map(m => m.role === "system" && m.toolsAdded?.some(t => goals.has(t.name))
      ? { ...m, toolsAdded: m.toolsAdded.filter(t => !goals.has(t.name)) } : m) };
  });
}

export default function childTools(pi: ExtensionAPI, env: NodeJS.ProcessEnv = process.env, argv: readonly string[] = process.argv): void {
  const ownTools = argv.some((arg) => /^(?:-t|-xt|--(?:exclude-)?tools(?:=.*)?)$/.test(arg));
  if (!ownTools) sessionTools(pi);
  if (env.PI_SUBAGENT_AUTO_EXIT !== "1") return;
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
    task ??= firstTask(ctx.sessionManager.getBranch() as readonly Entry[]) ?? ("prompt" in event ? event.prompt : "");
    const words = task, options = event.systemPromptOptions;
    options.skills = options.skills?.filter(({ name }) => !UNREAD_SKILLS.has(name) || new RegExp(`(?<![\\w-])${name}(?![\\w-])`).test(words));
  });
}
