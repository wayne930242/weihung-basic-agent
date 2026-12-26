import { readFileSync } from "node:fs";
import { join } from "node:path";
import { getAgentDir } from "@earendil-works/pi-coding-agent";
import type { Model } from "./rewrite.ts";

// Read on every factory invocation, including a cached /reload. A project setting
// must never decide which other provider receives the conversation.
export function backgroundRoutes(): string[] | undefined {
  try {
    const config: unknown = JSON.parse(readFileSync(join(getAgentDir(), "astra-compaction.json"), "utf8"));
    if (!config || typeof config !== "object" || Array.isArray(config)
      || Object.keys(config).some(key => key !== "enabled" && key !== "models")
      || ("enabled" in config && config.enabled !== true)) return [];
    if (!("models" in config)) return undefined;
    const models: unknown = config.models;
    if (!Array.isArray(models) || !models.every(id => typeof id === "string" && /^[^/\s]+\/\S+$/.test(id))) return [];
    return [...new Set<string>(models)];
  } catch (error) {
    // Only a missing file selects defaults. A broken override disables side calls.
    return (error as NodeJS.ErrnoException).code === "ENOENT" ? undefined : [];
  }
}

export function modelKey(model: Model): string {
  return `${model.provider}/${model.id}`;
}

const opus = "claude-bridge/claude-opus-5-6";
const million = new Set([
  opus, "claude-bridge/claude-opus-5-5",
  "claude-bridge/claude-sonnet-5-6", "claude-bridge/claude-sonnet-5-5",
]);

export function isMillionClaude(model: Model | undefined): model is Model {
  return model?.contextWindow === 1_000_000 && model.api !== "pi-virtual" && million.has(modelKey(model));
}

// The session chooses the summary policy, even when the user overrides the provider.
const claude = {
  startTokens: 360_000, timeoutMs: 360_000, cap: null, prompt: "native", thinking: "session", routes: [opus],
} as const;
const astra = {
  startTokens: 200_000, timeoutMs: 90_000, cap: 4096, prompt: "rewrite", thinking: "off", routes: undefined,
} as const;
export type DraftProfile = typeof claude | typeof astra;

export function draftProfile(model: Model): DraftProfile {
  return isMillionClaude(model) ? claude : astra;
}

export function candidates(available: Model[], routes: readonly string[] | undefined): Model[] {
  const physical = available.filter(model => model.api !== "pi-virtual");
  if (routes) {
    const byName = new Map(physical.map(model => [modelKey(model), model]));
    return routes.flatMap(name => byName.get(name) ?? []);
  }
  const latest = (provider: string, family: RegExp) => physical
    .filter(model => model.provider === provider && family.test(model.id))
    .sort((a, b) => b.id.localeCompare(a.id, "en", { numeric: true }))[0];
  return [
    latest("claude-bridge", /^claude-haiku-\d+(?:-\d+)*$/),
    latest("openai-codex", /^gpt-\d+(?:\.\d+)*-luna$/),
  ].filter(Boolean);
}
