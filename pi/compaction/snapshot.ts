import { createHash } from "node:crypto";
import { getCurrentSystemMessage } from "@earendil-works/pi-ai";
import {
  estimateTokens, findCutPoint, getLatestCompactionEntry,
  type ExtensionContext, type ProjectedSessionEntry, type SessionMessageEntry,
} from "@earendil-works/pi-coding-agent";
import type { DraftProfile } from "./models.ts";
import { carryIndex, history, type Preparation } from "./rewrite.ts";

// findCutPoint is public; prepareCompaction is not. Give the cut finder only
// visible conversation messages, keeping each one's real, branch-local ID.
function conversation(entries: ProjectedSessionEntry[]): SessionMessageEntry[] {
  return entries.flatMap(({ sourceEntry, messages }) => sourceEntry.type === "compaction" ? [] :
    messages.filter(message => message.role !== "system").map(message => ({
      type: "message" as const, id: sourceEntry.id, timestamp: sourceEntry.timestamp, parentId: sourceEntry.parentId, message,
    })));
}

function fileIndex(messages: Preparation["messagesToSummarize"]): Preparation["fileOps"] {
  const ops: Preparation["fileOps"] = { read: new Set(), edited: new Set(), written: new Set() };
  for (const message of messages) {
    const calls = message.role === "assistant" ? message.content.filter(block => block.type === "toolCall") :
      message.role === "toolResult" ? message.nestedCalls?.calls ?? [] : [];
    for (const call of calls) {
      const path = call.arguments?.path;
      if (typeof path !== "string" || !path) continue;
      if (call.name === "read") ops.read.add(path);
      if (call.name === "edit") ops.edited.add(path);
      if (call.name === "write") ops.written.add(path);
    }
  }
  return ops;
}

function fingerprint(previous: string | undefined, messages: Preparation["messagesToSummarize"]) {
  return createHash("sha256").update(JSON.stringify([previous, messages])).digest("hex");
}

function tailTokens(entries: SessionMessageEntry[], end: number) {
  return entries.slice(end).reduce((sum, entry) => sum + estimateTokens(entry.message), 0);
}

export function snapshot(ctx: ExtensionContext, settings: Preparation["settings"], tokens: number, profile: DraftProfile) {
  const branchEntries = ctx.sessionManager.getBranch();
  const entries = conversation(ctx.sessionManager.buildSessionProjection().entries);
  const cut = findCutPoint(entries, 0, entries.length, settings.keepRecentTokens);
  const end = cut.firstKeptEntryIndex;
  // A single oversized last turn would leave us in the start window even
  // before the next result arrives. Wait for a useful cut instead.
  if (!end || !entries[end] || tailTokens(entries, end) >= profile.startTokens) return;
  const prefix = entries.slice(0, end).map(entry => entry.message);
  const split = cut.isSplitTurn ? cut.turnStartIndex : end;
  const preparation: Preparation = {
    settings, tokensBefore: tokens, firstKeptEntryId: entries[end].id,
    messagesToSummarize: prefix.slice(0, split), turnPrefixMessages: prefix.slice(split), isSplitTurn: cut.isSplitTurn,
    previousSummary: getLatestCompactionEntry(branchEntries)?.summary, fileOps: fileIndex(prefix),
  };
  const source = { branchEntries, preparation };
  carryIndex(source);
  return {
    input: profile.prompt === "native" ? preparation : history(source),
    digest: fingerprint(preparation.previousSummary, prefix),
    leaf: branchEntries.at(-1)!.id, length: branchEntries.length,
  };
}

export type Snapshot = NonNullable<ReturnType<typeof snapshot>>;

// A later native cut can move forward or split a different turn. Only hand
// over the old cut when the exact input is still a prefix of both projections.
export function fits(snap: Snapshot, entries: ProjectedSessionEntry[], summary: string, limit: number, native: Preparation) {
  const visible = conversation(entries);
  const end = visible.findIndex(entry => entry.id === snap.input.firstKeptEntryId);
  if (end <= 0) return false;
  const previous = entries[0]?.sourceEntry;
  if (fingerprint(previous?.type === "compaction" ? previous.summary : undefined,
    visible.slice(0, end).map(entry => entry.message)) !== snap.digest) return false;
  if (fingerprint(native.previousSummary,
    [...native.messagesToSummarize, ...native.turnPrefixMessages].slice(0, end)) !== snap.digest) return false;
  // One very large retained message or child result can erase all the savings.
  // Let the live cut handle that case rather than immediately compacting twice.
  const system = getCurrentSystemMessage(entries.flatMap(entry => entry.messages).filter(message => message.role === "system"));
  return tailTokens(visible, end) + (system ? estimateTokens(system) : 0) + Math.ceil(summary.length / 4) < limit;
}
