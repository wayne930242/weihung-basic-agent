import assert from "node:assert/strict";
import { test } from "node:test";
import suiteGuard, { wholeSuite } from "../pi/extensions/suite-guard.ts";

const blocks = [
  "cd apps/web && bunx vitest run", "bunx vitest run --maxWorkers=4 > /tmp/all.log 2>&1", "timeout -k 10s 900 bun run test", "cd apps/web && bunx vitest", "pnpm vitest run --maxWorkers=2",
  "npx --yes vitest run", "pnpm exec vitest run", "npm test", "bun run vitest run", "bunx vitest run --bail 1", "vitest run --config vitest.config.mts", "env CI=1 bunx vitest run", "cd apps/web && bun run test:coverage",
  "pytest", "python3 -m pytest -q", "uv run --with pytest pytest -q 2>&1 | tail -5", "pytest -q -n 4 .", "npx playwright test --workers 2", "dotnet test", "dotnet test App.sln -c Release --no-build", "bun test", "go test ./...", "cargo test",
  "pnpm -s test 2>&1 | tail", "npm run test:unit:ci", "node cli.mjs turn run --line mac --est 5-10m --what x -- npm test", "for i in 1 2; do npm test; done", "npm test -- --silent",
];
const allows = [
  "bunx vitest run tests/unit/a.test.ts 2>&1 | tail -5", "bunx vitest run $F --testTimeout 30000 > $O/green.log 2>&1", "bunx vitest run --changed origin/main", "bunx vitest run --project unit", "bunx vitest related lib/a.ts --run",
  "vitest run --config \"$D/vitest.config.ts\"", "vitest run --config=/tmp/x/vitest.config.ts --maxWorkers=1", "bunx vitest --version", "bunx vitest list --filesOnly", "bun run scripts/seed.ts test", "cat > notes.md <<'EOF'\nbunx vitest run\nEOF", "grep -n \"npm test\" package.json", "echo 'npm test'", "ssh box 'cd /a && npm test'",
  "npm run test:one -- tests/a.test.ts", "npm test -- tests/a.test.ts", "pnpm --filter @a/dice test", "bun test packages/dice", "pytest -q tests/test_a.py", "pytest -k parser", "python -m pytest --collect-only -q", "uv run --with pytest pytest -q tests/test_a.py::test_b",
  "dotnet test --filter FullyQualifiedName~A", "dotnet test tests/Unit/Unit.csproj", "npx playwright test tests/e2e/a.spec.ts", "go test ./pkg/a", "cargo test parser", "go test -run=TestX ./...", "cargo test -p foo", "cargo test --doc", "cargo test --no-run", "pytest --fixtures", "pytest --markers", "npx jest --init", "npx jest --clearCache", "bun run test:affected --base origin/develop", "npm run test:e2e:ci", "git commit -m 'npm test'", "npm test --help",
];
for (const command of blocks) test(`whole: ${command}`, () => assert.ok(wholeSuite(command)));
for (const command of allows) test(`part: ${command}`, () => assert.equal(wholeSuite(command), undefined));

function harness() {
  const handlers = new Map();
  suiteGuard({ on: (event, handler) => handlers.set(event, handler) });
  let n = 0;
  return (command, { tool = "bash", seen = command, ms = 0 } = {}) => {
    const id = `c${n++}`, now = Date.now;
    handlers.get("message_end")({ message: { role: "assistant", content: [{ type: "toolCall", id, name: tool, arguments: { command } }] } });
    const out = handlers.get("tool_call")({ toolName: tool, toolCallId: id, input: { command: seen } });
    if (!out) { Date.now = () => now() + ms; try { handlers.get("tool_result")({ toolCallId: id }); } finally { Date.now = now; } }
    return out?.reason;
  };
}

test("the first whole run is refused and told how to name the tests; the same command sent again runs, once", () => {
  const call = harness();
  assert.match(call("npm test"), /runs every test.*send the same command again/s);
  assert.equal(call("npm test", { ms: 120_000 }), undefined);
  assert.match(call("npm test"), /runs every test/);
  assert.match(call("npx vitest run", { tool: "MonitorCreate" }), /runs every test/);
});

test("a suite that took less than a minute is not asked about again", () => {
  const call = harness();
  call("pytest");
  assert.equal(call("pytest", { ms: 20_000 }), undefined);
  assert.equal(call("pytest"), undefined);
});

test("what the agent wrote counts, not the form sb rewrote it to; other tools pass", () => {
  const call = harness();
  assert.match(call("npm test", { seen: "sb-heavy run -- 'npm test'" }), /runs every test/);
  assert.equal(call("npm test", { tool: "todo" }), undefined);
});
