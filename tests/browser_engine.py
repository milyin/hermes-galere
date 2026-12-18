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


def drag_text(element, text):
    """Select visible text with the mouse, including text on clickable controls."""
    element.scroll_into_view_if_needed()
    left, right, y = element.evaluate(
        """(el, text) => {
            const nodes = document.createTreeWalker(el, NodeFilter.SHOW_TEXT)
            while (nodes.nextNode()) {
                const node = nodes.currentNode
                const i = node.data.indexOf(text)
                if (i < 0) continue
                const range = document.createRange()
                range.setStart(node, i)
                range.setEnd(node, i + text.length)
                const box = range.getBoundingClientRect()
                return [box.left + 1, box.right - 1, box.top + box.height / 2]
            }
            throw new Error('Missing text: ' + text)
        }""",
        text,
    )
    page = element.page
    page.evaluate("window.getSelection().removeAllRanges()")
    page.mouse.move(left, y)
    page.mouse.down()
    page.mouse.move(right, y, steps=8)
    page.mouse.up()
    return page.evaluate("window.getSelection().toString()")
