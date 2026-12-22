/**
 * Keeps background `git status` calls from blocking commits.
 *
 * `git status` takes index.lock to save refreshed file stats. pi-open-tui's footer runs it after every tool
 * call and pi-anchorloop's close guard runs it too, so a commit running at that moment fails with "Unable to
 * create index.lock: File exists". With GIT_OPTIONAL_LOCKS=0 git skips that save; add, commit and other
 * writes still take the locks they need. Every git started from this pi inherits the variable.
 */
export default function gitOptionalLocks(): void {
	process.env.GIT_OPTIONAL_LOCKS ??= "0";
}
