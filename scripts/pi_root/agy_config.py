"""Antigravity CLI (agy) reads this agent system through its own customization folder, ~/.gemini/config.

Only files agy documents as customization are written (https://antigravity.google/docs/customization-discovery): no system
prompt override, nothing inside agy, and never its login or tokens.

- AGENTS.md: the global rules, generated from the same instructions as ~/.pi/agent/AGENTS.md minus what only pi can do.
  agy loads every global rules file it finds, so this install writes AGENTS.md and never GEMINI.md beside it.
- skills.json: a discovery manifest naming ~/.agents/skills and anchorloop's skills, scanned one level deep like
  ~/.gemini/config/skills/. The CLI-only folders ~/.gemini/skills and ~/.gemini/antigravity-cli/skills stay untouched:
  a skill there would override ours of the same name.
- hooks.json: Maestro's Stop and SessionStart commands, tracked as one group beside the user's own hook groups.
- mcp_config.json: the servers of ~/.pi/agent/mcp-adapter.json in agy's format, merged beside the user's own. A server that
  takes a credential is left out, whether pi resolves it at runtime (an env reference or `!command`, a bearer token or its
  store, a header command, headers) or it is written literally (see agy_server), so no secret is copied into a second file.

The two generated files are recorded like every ported resource: a reinstall replaces them, and a hand edit stops the
install until --force backs it up. Servers are recorded one by one, as the overlay's servers in mcp-adapter.json are: a
hand-edited server also stops the install, and --force replaces it without a backup; uninstall gives back the value each
server had before the first install. Only the default profile writes them, on a machine with agy on PATH; uninstall removes
the ~/.gemini folders install created once they are empty.
"""

import hashlib
import json
import re
import shlex
import sys
from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path

from . import agy, browser, resources, unattended
from .configs import mcp_config_path, write_or_remove
from .context import Context
from .instructions import instructions
from .jsonfile import read_json
from .managed import restore_value
from .packages import npm_name
from .paths import ROOT, overlay_root
from .unattended import instructions_template

CONFIG = Path(".gemini/config")
RULES = CONFIG / "AGENTS.md"
SKILLS_MANIFEST = CONFIG / "skills.json"
MCP_CONFIG = CONFIG / "mcp_config.json"
MAESTRO_HOOK = Path("npm/node_modules/@weihung1017/maestro/dist/maestro/adapters/agy/stop-hook.js")
HOOK_RECORD = "agy_maestro_hook"
# agy truncates a rules file past 24,000 bytes.
RULE_FILE_LIMIT = 24_000

# pi wording with an agy counterpart, applied before the filter below; tests/pi_agy.py checks each still matches the template.
REPLACEMENTS = (
    ("# Pi user instructions", "# User instructions"),
    ("via `ask_user_question` with context and a recommendation, not in chat.",
     "in one message with context and a recommendation."),
    ("Start processes that outlive the command (servers, watchers) with `MonitorCreate`, never bash `&` or `nohup`. "
     "Record PID and port; finish with `MonitorStop` and check both for leftovers.",
     "Start processes that outlive the command (servers, watchers) as background tasks of the terminal tool, never shell `&` "
     "or `nohup`. Record PID and port; stop them when done and check both for leftovers."),
    ("server via `mcp` before grepping", "server before grepping"),
    ("open it with `show_doc` (Markdown page per `presenting.md`, or the document they edit)",
     "write it as a Markdown document per `presenting.md` and give its path"),
)
# agy has neither pi-straw-boss's subagent roles nor pi's memory tools.
DROPPED_SECTIONS = ("Model and dispatch", "AI pretraining", "Memory")
# A paragraph or list item that still names a pi-only tool or the subagent host goes.
PI_ONLY = re.compile(r"`(?:todo|subagent\w*|Monitor\w+|Loop\w+|robot_hand|secret_drop|ask_user_question|show_doc|intercom"
                     r"|memory_\w+|team_work|flow|mcp)\b|pi-straw-boss|solutionSpace|herdr-agents/|`task:")


def filter_block(block: str) -> str | None:
    """A paragraph without pi-only names, or a list without its pi-only items."""
    if not block.startswith("- "):
        return None if PI_ONLY.search(block) else block
    items: list[list[str]] = []
    for line in block.splitlines():
        if line.startswith("- ") or not items:
            items.append([line])
        else:
            items[-1].append(line)
    kept = ["\n".join(item) for item in items if not PI_ONLY.search("\n".join(item))]
    return "\n".join(kept) or None


def agy_markdown(text: str) -> str:
    for pi_text, agy_text in REPLACEMENTS:
        text = text.replace(pi_text, agy_text)
    sections = []
    for section in re.split(r"(?m)^(?=## )", text):
        blocks = [block for block in section.strip("\n").split("\n\n") if block.strip()]
        heading = blocks[0] if blocks and blocks[0].startswith("## ") else None
        if heading and heading.removeprefix("## ").strip() in DROPPED_SECTIONS:
            continue
        kept = [kept for block in blocks if (kept := filter_block(block)) is not None]
        if kept and not (heading and kept == [heading]):
            sections.append("\n\n".join(kept))
    return "\n\n".join(sections) + "\n"


def rules_text(profile: str | None, browser_choice: str = browser.EGO) -> str:
    template = instructions_template(ROOT, profile).relative_to(ROOT)
    overlay = overlay_root()
    sources = f"{template}" + (" and the overlay's pi/AGENTS.append.md" if overlay and (overlay / "pi/AGENTS.append.md").is_file() else "")
    note = (f"<!-- Generated by weihung-basic-agent's installer from {sources}, without what only pi can do. "
            "A reinstall replaces this file; change the sources instead. -->")
    return note + "\n\n" + agy_markdown(instructions(profile, browser_choice=browser_choice))


def skill_folders(ctx: Context) -> list[Path]:
    folders = [ctx.home / ".agents/skills"]
    source = ctx.state.get("anchorloop")
    if source and source.startswith("npm:"):
        folders.append(ctx.agent_dir / "npm/node_modules" / npm_name(source.removeprefix("npm:")) / "skills")
    elif source:
        folders.append(Path(source).expanduser() / "skills")
    return folders


def skills_manifest(ctx: Context) -> str:
    # agy expands no `~` in a manifest, so every path is absolute.
    return json.dumps({"entries": [{"path": str(folder)} for folder in skill_folders(ctx)]}, indent=2) + "\n"


# Environment references pi-mcp-adapter interpolates when it starts a server: ${NAME}, ${NAME:-default}, $env:NAME, {env:NAME}.
ENV_REFERENCE = re.compile(r"\$\{\w+(?::-[^}]*)?\}|\$env:\w+|\{env:\w+\}")
# A literal credential in arguments, a URL or an env value; agy's file would be a second copy of it.
CREDENTIAL_WORD = re.compile(r"token|secret|passw|api[-_]?key|authori[sz]ation|bearer", re.IGNORECASE)
SECRET_NAME = re.compile(r"token|secret|passw|key(?:$|_)|(?:^|_)pat(?:$|_)|auth|credential|cookie|session|private", re.IGNORECASE)
URL_USERINFO = re.compile(r"://[^/@\s]+@")
# A URL with a query string (signed links, `?key=`) in an argument or env value.
URL_QUERY = re.compile(r"://[^\s?]*\?")
RUNTIME_CREDENTIALS = ("bearerToken", "bearerTokenEnv", "bearerTokenStore", "requestHeadersCommand", "headers", "oauth")


def agy_server(entry: object) -> tuple[dict | None, str]:
    """A pi-mcp-adapter server in agy's mcp_config.json format, or None and why it stays out.

    pi-only settings (description, lifecycle, timeouts, tool filters, prefixes) have no counterpart and are dropped.
    """
    if not isinstance(entry, dict):
        return None, "it is not an object"
    if found := [key for key in RUNTIME_CREDENTIALS if key in entry]:
        return None, f"it takes a credential pi resolves at runtime ({', '.join(found)})"
    if entry.get("auth") not in (None, "oauth", False):
        return None, "its auth is a pi bearer token or provider login"
    env = entry.get("env") or {}
    if ENV_REFERENCE.search(json.dumps([entry.get(key) for key in ("command", "args", "env", "cwd", "url")])):
        return None, "it references environment variables pi interpolates at runtime"
    if any(SECRET_NAME.search(key) for key in env):
        return None, "its env holds a secret"
    values = [value for value in env.values() if isinstance(value, str)]
    if any(value.startswith("!") for value in values):
        # pi-mcp-adapter runs a `!command` env value and passes its output.
        return None, "its env runs a command for a secret pi resolves at runtime"
    if any(CREDENTIAL_WORD.search(text) or URL_USERINFO.search(text) or URL_QUERY.search(text)
           for text in [*values, *map(str, entry.get("args") or [])]):
        return None, "its arguments or env carry a literal credential"
    url = entry.get("url")
    if url and ("?" in url or URL_USERINFO.search(url) or CREDENTIAL_WORD.search(url)):
        return None, "its url carries a query or user info, which may hold a credential"
    if command := entry.get("command"):
        server = {"command": command, "args": list(entry.get("args") or [])}
        if env:
            server["env"] = dict(env)
        if entry.get("cwd"):
            server["cwd"] = entry["cwd"]
        return server, ""
    if url:
        # agy runs its own OAuth for a remote server and keeps the token in its own store.
        return {"serverUrl": url}, ""
    return None, "agy has no transport for it (only command or url)"


def agy_servers(ctx: Context) -> dict:
    servers = {}
    for name, entry in read_json(mcp_config_path(ctx.agent_dir)).get("mcpServers", {}).items():
        server, reason = agy_server(entry)
        if server is None:
            print(f"{ctx.home / MCP_CONFIG}: left out MCP server `{name}`: {reason}.", file=sys.stderr)
        else:
            servers[name] = server
    return servers


def merge_servers(ctx: Context, desired: dict) -> None:
    """Write the desired servers beside the user's; one edited since the last install stops the run without --force."""
    path = ctx.home / MCP_CONFIG
    if not desired and not ctx.state.get("installed_agy_servers"):
        return
    config = read_json(path)
    servers = config.get("mcpServers", {})
    previous = ctx.state.setdefault("previous_agy_servers", {})
    installed = ctx.state.get("installed_agy_servers", {})
    for name, entry in desired.items():
        current = servers.get(name)
        if current not in (None, entry, installed.get(name)) and not ctx.force:
            raise ValueError(f"{path} server `{name}` differs from what ~/.pi/agent/mcp-adapter.json gives it; "
                             "rerun with --force to replace it")
        if name not in installed:
            previous.setdefault(name, deepcopy(current))
        servers[name] = deepcopy(entry)
    # A server the pi layer dropped goes back to what it replaced, while it still holds what install wrote.
    for name in installed.keys() - desired.keys():
        restore_value(servers, name, installed[name], previous.pop(name, None))
    if servers:
        config["mcpServers"] = servers
    else:
        config.pop("mcpServers", None)
    write_or_remove(path, config)
    ctx.state["installed_agy_servers"] = deepcopy(desired)
    if not desired:
        ctx.state.pop("installed_agy_servers")
        ctx.state.pop("previous_agy_servers", None)


class InvalidHookGroups(ValueError):
    """Skip Maestro when agy's shared hooks file cannot be read as an object."""


def hook_groups(path: Path) -> dict:
    try:
        groups = read_json(path)
    except ValueError as error:
        raise InvalidHookGroups(str(error)) from error
    if not isinstance(groups, dict):
        raise InvalidHookGroups(f"{path} must contain an object of hook groups")
    return groups


def install_maestro_hook(ctx: Context) -> None:
    hook = ctx.agent_dir / MAESTRO_HOOK
    if not hook.is_file():
        outcome = restore_maestro_hook(ctx)
        print(f"Maestro hook not found at {hook}; {outcome}.", file=sys.stderr)
        return
    command = shlex.join(["node", str(hook.resolve())])
    desired = {event: [{"command": command}] for event in ("Stop", "SessionStart")}
    path, name = ctx.home / agy.HOOKS, agy.MAESTRO_GROUP
    groups = hook_groups(path)
    record = ctx.state.get(HOOK_RECORD)
    if name in groups and groups[name] != desired and (not record or groups[name] != record["installed"]) and not ctx.force:
        raise ValueError(f"{path} group `{name}` differs from the Maestro hook; rerun with --force to replace it")
    if record is None:
        record = ctx.state[HOOK_RECORD] = {"file_present": path.exists()}
        if name in groups:
            record["previous"] = groups[name]
    record["installed"] = desired
    ctx.save()
    if groups.get(name) != desired:
        groups[name] = desired
        agy.write_maestro_groups(ctx, groups, keep_file=True)


def restore_maestro_hook(ctx: Context) -> str:
    record = ctx.state.get(HOOK_RECORD)
    if not record:
        return "skipped the maestro-agy hook group"
    path, name = ctx.home / agy.HOOKS, agy.MAESTRO_GROUP
    groups = hook_groups(path)
    if groups.get(name) == record["installed"]:
        if "previous" in record:
            groups[name] = record["previous"]
            outcome = f"restored the previous {name} group"
        else:
            del groups[name]
            outcome = f"removed the stale {name} group"
        agy.write_maestro_groups(ctx, groups, keep_file=record["file_present"])
    elif name in groups:
        outcome = f"kept the hand-edited {name} group"
    else:
        outcome = f"the {name} group was already absent"
    del ctx.state[HOOK_RECORD]
    return outcome


def conflicts(ctx: Context) -> Iterator[str]:
    """The two generated files; the servers and hook groups are read when the step runs."""
    if unattended.is_unattended(ctx.profile) or not agy.on_path():
        return
    for key, text in ((RULES, rules_text(ctx.profile, browser.selected(ctx.state))), (SKILLS_MANIFEST, skills_manifest(ctx))):
        yield from resources.taken(ctx, str(key), hashlib.sha256(text.encode()).hexdigest())


def apply(ctx: Context) -> None:
    # The profile comes first: a switch to unattended takes the files out whether or not agy is still there.
    if unattended.is_unattended(ctx.profile):
        restore(ctx)
        return
    if not agy.on_path():
        return
    rules = rules_text(ctx.profile, browser.selected(ctx.state))
    if len(rules.encode()) > RULE_FILE_LIMIT:
        raise ValueError(f"the generated {RULES} is {len(rules.encode())} bytes; agy truncates a rules file past {RULE_FILE_LIMIT}")
    agy.note_created_dirs(ctx)
    try:
        install_maestro_hook(ctx)
    except InvalidHookGroups as error:
        print(f"{error}; skipped the maestro-agy hook group.", file=sys.stderr)
    resources.managed_resource(ctx.home, ctx.state, ctx.home / RULES, rules.encode(), ctx.force)
    resources.managed_resource(ctx.home, ctx.state, ctx.home / SKILLS_MANIFEST, skills_manifest(ctx).encode(), ctx.force)
    merge_servers(ctx, agy_servers(ctx))


def restore(ctx: Context) -> None:
    try:
        restore_maestro_hook(ctx)
    except ValueError as error:
        print(f"{error}; left its hook groups in place.", file=sys.stderr)
    try:
        merge_servers(ctx, {})
    except ValueError as error:
        # An unreadable file keeps its servers; the rest of the uninstall goes on.
        print(f"{error}; left its servers in place.", file=sys.stderr)
    records = ctx.state.get("ported_resources", {})
    for key in (str(SKILLS_MANIFEST), str(RULES)):
        if record := records.pop(key, None):
            resources.restore_resource(ctx.home, key, record)
    agy.remove_created_dirs(ctx)
