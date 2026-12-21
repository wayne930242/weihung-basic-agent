"""Filter inactive skills in pi. Other tools still see the original files."""

from . import browser
from .context import Context
from .jsonfile import read_json, write_json

ORCA = ("orca-cli", "orca-computer-use", "orchestration")


def exclusions(ctx: Context) -> list[str]:
    patterns = [] if ctx.with_orca else [f"-~/.agents/skills/{name}/SKILL.md" for name in ORCA]
    if browser.selected(ctx.state) == browser.EGO:
        inactive = ("agent-browser", "playwriter", "browser-tools")
        patterns.append("-skills/pi-skills/browser-tools/SKILL.md")
    else:
        inactive = ("ego-browser",)
    return patterns + [f"-{root}/{name}/SKILL.md" for root in ("~/.agents/skills", "skills") for name in inactive]


def apply(ctx: Context) -> None:
    settings = read_json(ctx.settings_path)
    skills = settings.get("skills", [])
    if not isinstance(skills, list):
        raise ValueError(f"{ctx.settings_path}: skills must be an array")
    # A single owner remembers whether the array itself predates either set of filters.
    old = ctx.state.pop("orca_skill_filters", None)
    record = ctx.state.setdefault("skill_filters", old or {"created": "skills" not in settings, "added": []})
    wanted = exclusions(ctx)
    for pattern in record["added"]:
        if pattern not in wanted and pattern in skills:
            skills.remove(pattern)
    for pattern in wanted:
        if pattern not in skills:
            skills.append(pattern)
            if pattern not in record["added"]:
                record["added"].append(pattern)
    # Keep both sets recorded until the write succeeds, so a retry can finish the switch.
    ctx.save()
    settings["skills"] = skills
    write_json(ctx.settings_path, settings)
    record["added"] = [pattern for pattern in record["added"] if pattern in wanted]


def restore(ctx: Context) -> None:
    record = ctx.state.get("skill_filters") or ctx.state.get("orca_skill_filters")
    if not record:
        return
    settings = read_json(ctx.settings_path)
    skills = settings.get("skills")
    if isinstance(skills, list):
        for pattern in record["added"]:
            if pattern in skills:
                skills.remove(pattern)
        if not skills and record["created"]:
            del settings["skills"]
        write_json(ctx.settings_path, settings)
    ctx.state.pop("skill_filters", None)
    ctx.state.pop("orca_skill_filters", None)
