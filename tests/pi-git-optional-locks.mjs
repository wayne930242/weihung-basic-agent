import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync, statSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import gitOptionalLocks from "../pi/extensions/git-optional-locks.ts";

const repo = mkdtempSync(join(tmpdir(), "git-optional-locks-"));
// No `env`, as pi-open-tui's footer and pi-anchorloop call git: the child takes process.env.
const git = (...args) => execFileSync("git", ["-c", "user.name=t", "-c", "user.email=t@example.com", ...args], { cwd: repo, encoding: "utf8" });
const file = join(repo, "file");
const indexInode = () => statSync(join(repo, ".git/index")).ino;
let stamp = 1_000_000_000;
/** Whether `git status` on a stale index replaced the index file, which it does through index.lock. */
const statusRewritesIndex = () => {
  utimesSync(file, stamp, stamp++);
  const before = indexInode();
  git("status", "--porcelain=v1", "--branch");
  return indexInode() !== before;
};

try {
  git("init", "-q");
  writeFileSync(file, "one\n");
  git("add", "file");
  git("commit", "-qm", "one");

  delete process.env.GIT_OPTIONAL_LOCKS;
  assert.equal(statusRewritesIndex(), true, "without the extension, status takes index.lock");

  gitOptionalLocks();
  assert.equal(process.env.GIT_OPTIONAL_LOCKS, "0");
  for (let i = 0; i < 20; i++) assert.equal(statusRewritesIndex(), false, "with it, status leaves the index alone");

  writeFileSync(file, "two\n");
  git("add", "file");
  git("commit", "-qm", "two");
  assert.equal(git("log", "--format=%s", "-1").trim(), "two", "add and commit still take their required locks");

  process.env.GIT_OPTIONAL_LOCKS = "1";
  gitOptionalLocks();
  assert.equal(process.env.GIT_OPTIONAL_LOCKS, "1", "a value the user set is kept");
} finally {
  rmSync(repo, { recursive: true, force: true });
}
