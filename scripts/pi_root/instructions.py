"""The generated ~/.pi/agent/AGENTS.md."""

import hashlib
import re
import shutil
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from . import browser, unattended
from .context import Context
from .paths import ROOT, overlay_root
from .unattended import instructions_template


def merge_sections(text: str, addition: str) -> str:
    """Append an overlay's `## ` sections; one whose heading `text` already has replaces that section, so the two never disagree."""
    for section in re.split(r"(?m)^(?=## )", addition.strip()):
        heading = section.partition("\n")[0].strip()
        old = re.search(rf"(?ms)^{re.escape(heading)}[ \t]*\n.*?(?=^## |\Z)", text) if heading.startswith("## ") else None
        if old:
            text = f"{text[:old.start()]}{section.strip()}\n\n{text[old.end():]}".rstrip() + "\n"
        elif section.strip():
            text += "\n" + section.strip() + "\n"
    return text


def instructions(profile: str | None = None, *, browser_choice: str = browser.EGO, with_orca: bool = False) -> str:
    """The profile, browser, optional Orca guidance, then the overlay's pi/AGENTS.append.md, whose sections replace those of the same heading."""
    text = instructions_template(ROOT, profile).read_text().rstrip() + "\n"
    if browser_choice == browser.PLAYWRITER and unattended.is_unattended(profile):
        text += "\n## Browser\n\nUse headless `agent-browser`. Close only your session with `agent-browser --session <name> close`.\n"
    else:
        text += "\n" + (ROOT / f"pi/AGENTS.{browser_choice}.md.in").read_text().rstrip() + "\n"
    if with_orca:
        text += "\n" + (ROOT / "pi/AGENTS.orca.md.in").read_text().rstrip() + "\n"
    overlay = overlay_root()
    if overlay and (overlay / "pi/AGENTS.append.md").is_file():
        text = merge_sections(text, (overlay / "pi/AGENTS.append.md").read_text())
    return text


def digest(content: str) -> str:
    return hashlib.sha256(content.encode()).hexdigest()


def path(home: Path) -> Path:
    return home / ".pi/agent/AGENTS.md"


def user_owned(ctx: Context) -> bool:
    """Whether the file there is not what the last install wrote."""
    target = path(ctx.home)
    return target.exists() and (ctx.first_install or hashlib.sha256(target.read_bytes()).hexdigest() != ctx.state.get("instructions_hash"))


def conflicts(ctx: Context) -> Iterator[str]:
    if user_owned(ctx):
        yield f"{path(ctx.home)} exists and is not what the last install wrote; use --force to back it up"


def apply(ctx: Context) -> None:
    """Write the generated file, backing up a user-owned one only with --force."""
    ctx.refuse(conflicts(ctx))
    state = ctx.state
    target = path(ctx.home)
    content = instructions(ctx.profile, browser_choice=browser.selected(state), with_orca=ctx.with_orca)
    if user_owned(ctx):
        backup = ctx.home / ".local/state/weihung-agent-root/backups" / datetime.now().astimezone().strftime("%Y%m%d-%H%M%S") / ".pi/agent/AGENTS.md"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(target, backup)
        state["instructions_backup"] = str(backup)
        ctx.save()
    ctx.agent_dir.mkdir(parents=True, exist_ok=True)
    if not target.exists() or target.read_text() != content:
        target.write_text(content)
    state["instructions_hash"] = digest(content)
    # A rerun after a later failure must recognize this file as ours, not back it up over the user's.
    ctx.save()


def restore(ctx: Context) -> None:
    target = path(ctx.home)
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == ctx.state.get("instructions_hash"):
        target.unlink()
    backup = ctx.state.get("instructions_backup")
    if backup and Path(backup).exists() and not target.exists():
        shutil.move(backup, target)

