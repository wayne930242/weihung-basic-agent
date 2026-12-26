"""Browser choice is independent of the machine profile and the one-run Orca opt-in."""

from .context import State

EGO = "ego-lite"
PLAYWRITER = "playwriter"
SHUTTLE = "shuttle"
CHOICES = (EGO, PLAYWRITER, SHUTTLE)


def selected(state: State, override: str | None = None) -> str:
    # Older installs may own a Playwriter CLI. Ownership is not an opt-in.
    value = state.get("browser", EGO) if override is None else override
    if value not in CHOICES:
        raise ValueError(f"unknown browser {value!r}; pass --browser {' or --browser '.join(CHOICES)}")
    return value


def configure(state: State, override: str | None, keep_playwriter_cli: bool | None) -> None:
    """Resolve both options before the first marker save. Retention never changes CLI ownership."""
    choice = selected(state, override)
    if choice != EGO and keep_playwriter_cli is not None:
        raise ValueError("--keep-playwriter-cli and --release-playwriter-cli require --browser ego-lite")
    state["browser"] = choice
    if choice == PLAYWRITER or keep_playwriter_cli is False:
        state.pop("keep_playwriter_cli", None)
    elif keep_playwriter_cli is True:
        state["keep_playwriter_cli"] = True
