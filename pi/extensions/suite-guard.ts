import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// Whole test suites ran on every step although every rule said to test the change only: 47 of them in a day and a half
// found no fault (Skald, 2026-12-24). So the first call that starts one is refused and told how to name the tests. The
// same command sent again runs: that is the one whole run of a release or a train, and a todo's locked check stays
// runnable word for word. A suite that proved short in this session is not asked about again.

const RUNNERS = new Set(["npm", "pnpm", "yarn", "bun"]);
const WRAPPERS = new Set(["env", "nohup", "time", "nice", "exec", "caffeinate", "command", "bunx", "npx", "uvx", "cross-env"]);
/** Flags whose next word is their value, so that value names no test. */
const VALUED = new Set([
  "--maxWorkers", "--minWorkers", "--testTimeout", "--hookTimeout", "--reporter", "--config", "-c", "--bail", "--retry", "--outputFile", "--environment", "--mode", "--pool", "--root",
  "-n", "--numprocesses", "--maxfail", "--tb", "-p", "-o", "--timeout", "--rootdir", "--durations", "--workers", "-j", "--retries",
  "--configuration", "--logger", "-l", "--verbosity", "-v", "--results-directory", "--collect", "-f", "--framework", "--with", "--extra", "--group", "--python",
]);
/** With one of these a run takes a part of the tests, or none. */
const NARROW = /^(?:-t|-k|-m|-g|-w|-C|-run|--(?:doc|no-run|fixtures|markers|init|clearCache|testNamePattern|test-name-pattern|project|shard|changed|onlyChanged|only-changed|related|findRelatedTests|dir|grep|filter|cwd|prefix|workspace|lf|last-failed|collect-only|co|list|list-tests|help|version|package|test|lib))(?:=|$)|^-(?:h|V)$/;
const HEREDOC = /<<-?\s*(["']?)(\w+)\1([^\n]*)\n[\s\S]*?\n\s*\2(?=\n|$)/g;
const TOKEN = /\d*[<>]+&?\s*(?:"[^"]*"|'[^']*'|[^\s;&|()]+)|\n|&&|\|\|?|[;&()]|(?:"(?:\\.|[^"])*"|'[^']*'|\\.|[^\s;&|()<>"'\\])+/g;
const SHORT_MS = 60_000;

/** Drops what stands before a program: assignments, wrappers, `timeout`, `uv run`, `python -m`, and sb's `turn run … --`. */
function unwrap(words: string[]): string[] {
  const turn = words.findIndex((word, i) => word === "turn" && words[i + 1] === "run"), rest = turn >= 0 ? words.indexOf("--", turn) : -1;
  if (rest > 0) return unwrap(words.slice(rest + 1));
  let at = 0;
  for (;;) {
    const word = words[at] ?? "", next = words[at + 1] ?? "", name = word.split("/").at(-1)!;
    if (/^\w+=/.test(word) || WRAPPERS.has(name)) at += 1;
    else if (RUNNERS.has(name) && /^(?:exec|dlx|x|vitest|jest|playwright)$/.test(next)) at += 1;
    else if (RUNNERS.has(name) && next === "run" && /^(?:vitest|jest|playwright)$/.test(words[at + 2] ?? "")) at += 2;
    else if (name === "uv" && next === "run") { at += 2; while (/^-/.test(words[at] ?? "")) at += VALUED.has(words[at]!) ? 2 : 1; }
    else if (/^python[\d.]*$/.test(name) && next === "-m") at += 2;
    else if (/^g?timeout$/.test(name)) { at += 1; while (/^(?:-|\d)/.test(words[at] ?? "")) at += words[at] === "-k" ? 2 : 1; }
    else if (at > 0 && /^(?:-y|--yes|--bun|--|-n|-?\d+|-[dimsu]+)$/.test(word)) at += 1;
    else return words.slice(at);
  }
}

/** The simple commands of a shell text as word lists, without heredoc bodies, comments and redirections. */
function commands(text: string): string[][] {
  const parts: string[][] = [[]];
  for (const [token] of text.replace(HEREDOC, "$3").replace(/\\\n/g, " ").replace(/(^|\s)#[^\n]*/g, "$1").matchAll(TOKEN)) {
    if (/^(?:\n|&&|\|\|?|[;&()])$/.test(token)) parts.push([]);
    else if (!/^\d*[<>]/.test(token)) parts.at(-1)!.push(token.replace(/["']/g, ""));
  }
  return parts.map((words) => unwrap(words.filter((word, i) => !(i === 0 && /^(?:do|then|else|if|while|!|\{)$/.test(word))))).filter((words) => words.length);
}

/** The words that name tests. A path of everything (`.`, a solution file) names none. */
const named = (words: string[]) => words.filter((word, i) => !/^-/.test(word) && !VALUED.has(words[i - 1] ?? "") && !/^\.?\/?$|\.slnx?$|^\.\/\.\.\.$/.test(word));

/** The arguments of a test run, or undefined for any other command. */
function testRun([program = "", ...rest]: string[]): string[] | undefined {
  const name = program.split("/").at(-1)!;
  if (name === "vitest") return /^(?:list|init|related|bench)$/.test(rest[0] ?? "") ? undefined : /^(?:run|watch|dev)$/.test(rest[0] ?? "") ? rest.slice(1) : rest;
  if (name === "jest" || name === "pytest") return rest;
  if (name === "cargo") return rest[0] === "test" ? rest.slice(1).map((word) => (word === "-p" ? "--package" : word)) : undefined;
  if (/^(?:playwright|dotnet|go)$/.test(name) || (name === "bun" && rest[0] === "test")) return rest[0] === "test" ? rest.slice(1) : undefined;
  if (!RUNNERS.has(name)) return undefined;
  const at = rest.findIndex((word) => /^(?:t|test(?::(?:all|ci|unit|unit:ci|coverage|cov|watch))?)$/.test(word)), before = rest.slice(0, at);
  return at >= 0 && before.every((word) => word === "run" || word === "-s" || word === "--silent" || NARROW.test(word)) ? [...before.filter((word) => word !== "run"), ...rest.slice(at + 1)] : undefined;
}

/** A config from elsewhere (a probe's own) says itself which tests run. */
const ownConfig = (words: string[]) => words.some((word, i) => /^(?:-c|--config)(?:=|$)/.test(word) && /[/$]/.test(word.includes("=") ? word : words[i + 1] ?? ""));

/** The first command of `text` that runs every test, or undefined. */
export function wholeSuite(text: string): string | undefined {
  for (const words of commands(text)) {
    const run = testRun(words);
    if (run && !run.some((word) => NARROW.test(word)) && !ownConfig(run) && !named(run).length) return words.join(" ");
  }
}

export const refusal = (command: string): string => [
  `Not started: \`${command}\` runs every test. Name the test files of your change instead.`,
  "To find them: the project's affected-test command if it has one, `vitest related --run <changed files>`, or the tests that import what you changed. After a merge of the base, only the files it brought in count.",
  "The whole suite runs once per release or train, on its final tree. If this is that run, send the same command again.",
].join(" ");

export default function suiteGuard(pi: ExtensionAPI): void {
  /** What the agent wrote: sb rewrites a heavy command in place before this handler sees it. */
  let written = new Map<string, string>();
  const asked = new Set<string>(), short = new Set<string>(), running = new Map<string, { command: string; at: number }>();

  pi.on("message_end", (event) => {
    const message = event.message as { role?: string; content?: unknown };
    if (message.role !== "assistant" || !Array.isArray(message.content)) return;
    written = new Map(message.content.flatMap((part) => (part?.type === "toolCall" && typeof part.arguments?.command === "string" ? [[part.id, part.arguments.command] as const] : [])));
  });

  pi.on("tool_call", (event) => {
    if (event.toolName !== "bash" && event.toolName !== "MonitorCreate") return;
    const input = event.input as { command?: unknown }, command = written.get(event.toolCallId) ?? input.command;
    if (typeof command !== "string") return;
    const suite = wholeSuite(command);
    if (!suite || short.has(command)) return;
    if (!asked.delete(command)) {
      asked.add(command);
      return { block: true, reason: refusal(suite) };
    }
    if (event.toolName === "bash") running.set(event.toolCallId, { command, at: Date.now() });
  });

  pi.on("tool_result", (event) => {
    const run = running.get(event.toolCallId);
    if (run && running.delete(event.toolCallId) && Date.now() - run.at < SHORT_MS) short.add(run.command);
  });
}
