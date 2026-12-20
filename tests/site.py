"""Walk the published site layout and one nested PR preview without network access."""

import argparse
import mimetypes
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from .browser_engine import add_browser_options, browser_target, launch

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://milyin.github.io"
BASE = "/hermes-galere/"
PREVIEW = BASE + "pr-preview/pr-42/"


def render(destination):
    subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            "import {build} from './build.mjs'; build(process.argv[1]); build(process.argv[2], {pr:'42'})",
            str(destination / BASE[1:]),
            str(destination / PREVIEW[1:]),
        ],
        cwd=ROOT / "site",
        check=True,
    )


def check(browser, directory):
    errors = []

    def serve(route):
        url = urlparse(route.request.url)
        path = (directory / url.path.lstrip("/")).resolve()
        if path.is_dir():
            path /= "index.html"
        if not (
            route.request.url.startswith(ORIGIN + BASE) and path.is_relative_to(directory) and path.is_file()
        ):
            errors.append("Unexpected request to " + url.path)
            route.abort()
            return
        route.fulfill(path=path, content_type=mimetypes.guess_type(path)[0] or "application/octet-stream")

    context = browser.new_context()
    context.route("**/*", serve)
    page = context.new_page()
    page.set_default_timeout(6000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
        value: {writeText: async text => {window.copied=text}}
    })""")

    def audit(name):
        page.evaluate("document.fonts.ready")
        page.add_script_tag(path=str(ROOT / "ui/node_modules/axe-core/axe.min.js"))
        violations = page.evaluate("""async () => {
            const tags = ['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']
            const r = await axe.run(document, {runOnly:{type:'tag',values:tags}})
            return r.violations.map(v=>[v.id,v.nodes.slice(0,2).map(n=>n.target)])
        }""")
        if violations:
            errors.append([name, violations])
        for width in (320, 390, 768, 1024, 1440):
            page.set_viewport_size(dict(width=width, height=800))
            if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
                errors.append([name, width, "overflow"])

    main = directory / BASE[1:]
    for file in [main / "index.html", *sorted((main / "docs").rglob("index.html"))]:
        url = file.parent.relative_to(directory).as_posix()
        page.goto(ORIGIN + "/" + url + "/")
        audit(url)

    page.emulate_media(color_scheme="dark")
    page.goto(ORIGIN + PREVIEW)
    expect(page.locator(".preview")).to_contain_text("PR #42")
    page.get_by_role("button", name="Copy", exact=True).click()
    assert page.evaluate("window.copied") == "hermes plugins install milyin/hermes-galere --enable"
    for tab in ("Stats", "Forum", "Cards", "Planning", "Overview"):
        page.get_by_role("button", name=tab, exact=True).click()
        screen = page.locator("figure:visible img")
        screen.scroll_into_view_if_needed()
        expect(screen).to_have_attribute("src", PREVIEW + "docs/images/" + tab.lower() + ".png")
        expect(screen).to_have_js_property("complete", True)
        assert screen.evaluate("img => img.naturalWidth > 0")
    page.get_by_role("link", name="Get started", exact=True).click()
    expect(page).to_have_url(ORIGIN + PREVIEW + "docs/setup/")
    article = page.locator("article")
    article.get_by_role("link", name="Check prerequisites", exact=True).first.click()
    expect(page).to_have_url(ORIGIN + PREVIEW + "docs/setup/#prerequisites")
    assert (
        page.locator("#prerequisites").bounding_box()["y"] >= page.locator("header").bounding_box()["height"]
    )
    article.get_by_role("link", name="Register a bot", exact=True).first.click()
    expect(page).to_have_url(ORIGIN + PREVIEW + "docs/github-app/#register-the-bot")
    # Hold the index until after the keyboard sequence, even on fast machines.
    waiting = []
    page.route("**/search.json", waiting.append, times=2)
    with page.expect_request("**/search.json"):
        page.keyboard.press("Control+k")
    page.get_by_role("searchbox").fill("Staff")
    expect(page.get_by_role("status")).to_contain_text("Loading topics")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    serve(waiting.pop())
    expect(page).to_have_url(ORIGIN + PREVIEW + "docs/team/#staff")
    assert page.locator("#staff").bounding_box()["y"] >= page.locator("header").bounding_box()["height"]
    with page.expect_request("**/search.json"):
        page.keyboard.press("Control+k")
    expect(page.get_by_role("searchbox")).to_be_focused()
    page.get_by_role("searchbox").fill("Operator")
    page.keyboard.press("Enter")
    page.get_by_role("searchbox").fill("Workers")
    serve(waiting.pop())
    expect(page.locator("dialog a strong").first).to_have_text("Workers")
    expect(page.get_by_role("searchbox")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(page.locator("dialog a").first).to_be_focused()
    page.keyboard.press("Enter")
    expect(page).to_have_url(ORIGIN + PREVIEW + "docs/team/#workers")
    expect(page.get_by_role("dialog")).to_have_count(0)
    audit("roles in dark mode")
    page.set_viewport_size(dict(width=360, height=680))
    page.get_by_role("button", name="Browse docs").click()
    page.locator("#topics").get_by_text("Import a private key").click()
    expect(page).to_have_url(ORIGIN + PREVIEW + "docs/keys/")
    page.get_by_role("button", name="Search documentation").click()
    page.get_by_role("searchbox").fill("unknownword")
    expect(page.get_by_role("status")).to_contain_text("No results")
    page.keyboard.press("Escape")
    expect(page.get_by_role("button", name="Search documentation")).to_be_focused()
    page.get_by_role("button", name="Search documentation").click()
    page.get_by_role("searchbox").fill("App ID")
    expect(page.locator("dialog a").first).to_be_visible()
    audit("search")
    assert not errors, errors
    context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_browser_options(parser, required=True)
    target = browser_target(parser, parser.parse_args())
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        directory = Path(tmp).resolve()
        render(directory)
        browser = launch(pw, target)
        try:
            check(browser, directory)
        finally:
            browser.close()
    print("PASS site accessibility, responsive layouts, PR navigation, screenshots, clipboard and search")


if __name__ == "__main__":
    main()
