"""Shared browser selection for tests. The default native run needs no browser."""

from pathlib import Path


def add_browser_options(parser, *, required):
    engine = parser.add_mutually_exclusive_group(required=required)
    engine.add_argument("--chrome", type=Path, metavar="PATH", help="Local Chromium executable")
    engine.add_argument(
        "--firefox",
        action="store_true",
        help="Use the Firefox build installed by Playwright",
    )


def browser_target(parser, args):
    """Resolve the executable before the installed test switches to an empty HOME."""
    if args.chrome:
        program = args.chrome.absolute()
        engine = "chromium"
    elif args.firefox:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            program = Path(pw.firefox.executable_path)
        engine = "firefox"
    else:
        return None
    if not program.is_file():
        hint = "Run python -m playwright install firefox." if args.firefox else "Check --chrome."
        parser.error(f"Cannot find {program}. {hint}")
    return engine, str(program)


def launch(pw, target):
    engine, executable = target
    if engine == "firefox":
        return pw.firefox.launch(executable_path=executable, headless=True)
    return pw.chromium.launch(executable_path=executable, headless=True, args=["--disable-dev-shm-usage"])
