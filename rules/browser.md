# Browser

- During development, use Orca's built-in browser when the `orca-cli` skill is installed and the browser is available. Follow its `references/browser.md`, pin each tab with `--page`, and close your tabs afterward. Otherwise use headless `agent-browser` for session-free UI checks or checks that bypass authentication.
- For full end-to-end tests or the user's existing Chrome session, use Playwriter. The next four rules apply only to Playwriter.
- Read `playwriter skill` once per session. Use installed `playwriter`, never `npx playwriter@latest`: version mismatches restart the relay.
- Pi starts the relay at `127.0.0.1:19988`. If disconnected, ask the user to open Chrome or reload the extension; never relaunch Chrome or use `--remote-debugging-port`.
- Run `playwriter session new --tab-group <task> --tab-group-color <color>` per task. Pass `-s <id>` throughout. Open `state.page = await context.newPage()` separately before navigation or pass `--timeout 30000`. Keep your pages in `state`. `context.pages()` also lists tabs the user shared via the extension icon. Act on a shared tab only when the user asks; never navigate, type into, or close the user's other tabs.
- Close your pages, then run `playwriter session delete <id>`. Relay restarts reset IDs but leave tabs open; close yours by URL.
- Before a submit that saves, deletes, pays, grants access, or publishes in a real account or shared environment, stop and show the user what will change. On a local or isolated test stack the brief names, act freely.
- Log in yourself with credentials the brief or a file it names supplies, such as test accounts on a local or isolated stack. Hand the user only logins to his real accounts (his Chrome profile, production, third-party sites), CAPTCHAs, and two-factor prompts.
