# Python

- Use type hints on all function signatures. Return type required.
- Prefer `pathlib.Path` over `os.path`. Prefer f-strings over `.format()`.
- Use `uv` for package management when available, fallback to `pip`.
- Prefer `raise ValueError("reason")` over bare `raise` or `assert` for validation.
- Hold an `flock` in the parent and run the command with `subprocess.call`: Python file descriptors are close-on-exec, so `os.open`, `flock`, then `execvp` drops the lock.
- `Popen` children inherit a blocked signal mask: instead of blocking signals around the launch, record them until the child exists, then forward them.
- `subprocess.run(timeout=...)` around `ssh` can hang on pipes that grandchildren hold open: use `Popen(start_new_session=True)` and `os.killpg` on timeout.
