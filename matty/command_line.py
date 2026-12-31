"""What Matty can be started with. No Qt, so that the packaged launcher can read it first."""

import argparse
import sys

from . import __version__


def arguments():
    parser = argparse.ArgumentParser(prog="matty-plasma", description="Native Mattermost client for Plasma")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--bigscreen", action="store_true", help="Full-screen remote control layout")
    group.add_argument("--desktop", action="store_true", help="Desktop layout")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--autostart", action="store_true", help="Restore opted-in sessions minimized at login"
    )
    mode.add_argument("--share-text", metavar="TEXT", help="Review shared text before adding to a draft")
    mode.add_argument("--push", action="store_true", help=argparse.SUPPRESS)
    # What the browser starts, at the end of a sign-in for Connected accounts.
    mode.add_argument("--linked", metavar="ADDRESS", help=argparse.SUPPRESS)
    mode.add_argument(
        "--share", metavar="FILE", nargs="+", help="Review local files before uploading to a chat draft"
    )
    mode.add_argument(
        "--template",
        action="store_true",
        help="Offline editor, ignores personal settings and never accesses the wallet",
    )
    mode.add_argument("--demo", action="store_true", help="Open a local sample workspace")
    mode.add_argument(
        "--live-timing", action="store_true", help="Print local live playback counters every ten seconds"
    )
    mode.add_argument(
        "--check-encoding",
        metavar="FILE",
        help="Verify confined GPU upload compression locally. Discard the result without sending it.",
    )
    mode.add_argument(
        "--self-test-selinux",
        action="store_true",
        help="Test the installed RPM in its enforcing SELinux domain with an isolated, offline profile",
    )
    parser.add_argument(
        "--defaults", metavar="PATH", help="Load a public configuration over system defaults"
    )
    parser.add_argument("--validate-config", metavar="PATH", help="Check a defaults file offline and exit")
    parser.add_argument("--version", action="version", version=f"Matty Plasma {__version__}")
    args = parser.parse_args()
    if args.check_encoding and (args.desktop or args.bigscreen or args.defaults or args.validate_config):
        parser.error("Use --check-encoding FILE by itself.")
    if args.autostart and sys.argv[1:] != ["--autostart"]:
        parser.error("Use --autostart by itself.")
    if args.linked is not None and len(sys.argv) != 3:
        parser.error("Use --linked only with the address from the browser.")
    if args.push and len(sys.argv) != 2:
        parser.error("Use --push only with the desktop notification service.")
    if (args.share or args.share_text is not None) and (args.validate_config or args.defaults):
        parser.error("Do not combine a share with a defaults file.")
    if args.self_test_selinux and (args.desktop or args.bigscreen or args.defaults or args.validate_config):
        parser.error("run --self-test-selinux by itself")
    return args


def tv_layout(args):
    """Whether this start is for a remote control, apart from what the session says."""
    if args.bigscreen or args.desktop or args.template or args.self_test_selinux:
        return args.bigscreen
    from .config import Config

    return Config().settings["mode"] == "Bigscreen"


def named_files(args):
    """Every file on the command line. The files helper opens these without asking again."""
    single = (args.check_encoding, args.defaults, args.validate_config)
    return [*(args.share or []), *(name for name in single if name)]
