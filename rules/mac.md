# Mac

- **Load and long waits**: read `pmset -g log` for sleep first. A closed lid sleeps the Mac even on power with `caffeinate`, and the hours asleep show up as load and waiting time.
- **Frozen terminal**: the Herdr server runs in a session of its own. Force-quit the terminal app, open it again and run `herdr`; panes and pi sessions are still there.
- **Keyboard or menu bar dead after `launchservicesd` was killed for too many ports**: quit the apps that depend on it instead of rebooting.
- **UTM lost a VM after a reboot**: `open -g -a UTM <bundle>` registers it again.
- **WeasyPrint** needs Homebrew's glib and pango: `uv sync --python /opt/homebrew/bin/python3.14`; a Python installed by uv cannot load them.
- **LibreOffice headless** finds no system fonts and leaves CJK text blank: point `FONTCONFIG_FILE` at a file that lists `/System/Library/Fonts`, `/Library/Fonts` and `~/Library/Fonts`.
