"""Filter Orca's shared skills in Pi alone. Other tools read the original files."""

from .context import Context
from .jsonfile import read_json, write_json

EXCLUSIONS = tuple(f"-~/.agents/skills/{name}/SKILL.md" for name in ("orca-cli", "orca-computer-use", "orchestration"))


def apply(ctx: Context) -> None:
    if ctx.with_orca:
        restore(ctx)
        return
    settings = read_json(ctx.settings_path)
    skills = settings.get("skills", [])
    if not isinstance(skills, list):
        raise ValueError(f"{ctx.settings_path}: skills must be an array")
    record = ctx.state.setdefault("orca_skill_filters", {"created": "skills" not in settings, "added": []})
    for pattern in EXCLUSIONS:
        if pattern not in skills:
            skills.append(pattern)
            if pattern not in record["added"]:
                record["added"].append(pattern)
    # Record ownership first so a retry never mistakes our filters for the user's.
    ctx.save()
    settings["skills"] = skills
    write_json(ctx.settings_path, settings)


def restore(ctx: Context) -> None:
    record = ctx.state.get("orca_skill_filters")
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
    del ctx.state["orca_skill_filters"]
