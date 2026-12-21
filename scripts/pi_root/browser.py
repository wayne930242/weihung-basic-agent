"""Browser choice is independent of the machine profile and the one-run Orca opt-in."""

from .context import State

EGO = "ego-lite"
PLAYWRITER = "playwriter"
CHOICES = (EGO, PLAYWRITER)


def selected(state: State, override: str | None = None) -> str:
    # Older installs may own a Playwriter CLI. Ownership is not an opt-in.
    value = state.get("browser", EGO) if override is None else override
    if value not in CHOICES:
        raise ValueError(f"unknown browser {value!r}; pass --browser {EGO} or --browser {PLAYWRITER}")
    return value
