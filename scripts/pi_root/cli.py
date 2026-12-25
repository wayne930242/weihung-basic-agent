"""The pi-target.py command line."""

import argparse
import os
from pathlib import Path

from . import browser, steps, unattended
from .paths import OVERLAY_VARIABLE, saved_overlay, saved_profile


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("migrate", "install-preflight", "install", "uninstall-preflight", "uninstall", "saved-overlay", "saved-profile", "dropped-skills"))
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--skip-external", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--taken", type=Path, action="append", default=[], help=argparse.SUPPRESS)
    parser.add_argument("--no-overlay", action="store_true", help="install without the overlay the last install recorded")
    parser.add_argument("--profile", choices=unattended.PROFILES, help="install profile; a run without it keeps the recorded one")
    parser.add_argument("--browser", choices=browser.CHOICES, action="append", help="browser for this and later installs (default: ego-lite)")
    retention = parser.add_mutually_exclusive_group()
    retention.add_argument("--keep-playwriter-cli", action="store_true", default=None,
                           help="leave the existing Playwriter CLI untouched on this and later ego lite installs")
    retention.add_argument("--release-playwriter-cli", dest="keep_playwriter_cli", action="store_false",
                           help="resume removing the Basic-installed Playwriter CLI under ego lite")
    herdr = parser.add_mutually_exclusive_group()
    herdr.add_argument("--no-herdr", dest="herdr_enabled", action="store_false", default=None,
                       help="skip Herdr integration and plugins on this and later installs")
    herdr.add_argument("--with-herdr", dest="herdr_enabled", action="store_true",
                       help="resume installing the Herdr integration and plugins (the default)")
    parser.add_argument("--with-orca", action="store_true", help="include Orca guidance in pi for this install")
    rules = parser.add_mutually_exclusive_group()
    rules.add_argument("--no-claude-rules", dest="claude_rules", action="store_false", default=None,
                       help="leave the claude-rules extension (path-scoped ~/.claude/rules docs appended to tool results) out of the pi packages; saved")
    rules.add_argument("--claude-rules", dest="claude_rules", action="store_true", help="install the claude-rules extension again (the default)")
    models = parser.add_mutually_exclusive_group()
    models.add_argument("--models-file", type=Path, metavar="PATH", help="host models file; a run without it keeps the recorded path")
    models.add_argument("--no-models-file", action="store_true", help="clear the recorded models file and use the profile's shared models")
    args = parser.parse_args()
    if (args.browser or args.keep_playwriter_cli is not None) and args.action not in ("install", "install-preflight"):
        parser.error("--browser, --keep-playwriter-cli and --release-playwriter-cli are install options")
    if args.browser and len(set(args.browser)) > 1:
        parser.error("conflicting --browser choices")
    choice = args.browser[0] if args.browser else None
    if (args.models_file or args.no_models_file) and args.action not in ("install", "install-preflight"):
        parser.error("--models-file and --no-models-file are install options")
    if args.herdr_enabled is not None and args.action not in ("install", "install-preflight"):
        parser.error("--with-herdr and --no-herdr are install options")
    if args.with_orca and args.action != "install":
        parser.error("--with-orca is an install option")
    if args.claude_rules is not None and args.action != "install":
        parser.error("--claude-rules and --no-claude-rules are install options")
    home = args.home.expanduser().resolve()
    if args.action == "saved-overlay":
        # install.sh and uninstall.sh ask for the overlay the last install recorded when they are not given one.
        print(saved_overlay(home) or "")
        return
    if args.action in ("saved-profile", "dropped-skills"):
        # install.sh asks which profile applies and which skills it leaves unlinked.
        saved = saved_profile(home)
        if args.action == "saved-profile":
            print(saved or "")
        else:
            print("\n".join(unattended.dropped_skills(args.profile or saved)))
        return
    # A run without --overlay keeps the overlay the last install recorded, so a bare public install or uninstall
    # (the pi-pins auto-update, for one) never drops the layer.
    if args.no_overlay:
        os.environ.pop(OVERLAY_VARIABLE, None)
    elif not os.environ.get(OVERLAY_VARIABLE) and (saved := saved_overlay(home)):
        os.environ[OVERLAY_VARIABLE] = saved
    try:
        if args.action == "install-preflight":
            ctx = steps.context(home, args.skip_external, args.force, args.profile, browser_choice=choice,
                                keep_playwriter_cli=args.keep_playwriter_cli, models_file=args.models_file, no_models_file=args.no_models_file)
            if not args.force:
                steps.preflight(ctx, args.taken)
        elif args.action == "install":
            steps.install(home, args.skip_external, args.force, args.profile, browser_choice=choice,
                          keep_playwriter_cli=args.keep_playwriter_cli, claude_rules=args.claude_rules, with_orca=args.with_orca,
                          herdr_enabled=args.herdr_enabled, models_file=args.models_file, no_models_file=args.no_models_file)
        elif args.action == "uninstall-preflight":
            steps.uninstall_preflight(home, args.skip_external)
        elif args.action == "uninstall":
            steps.uninstall(home, args.skip_external)
    except ValueError as error:
        parser.exit(1, f"Error: {error}\n")
