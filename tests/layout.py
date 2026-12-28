"""Stress keyboard navigation and reflow in short WebApp windows, offline."""

import json

from playwright.sync_api import expect

from .gallery import example
from .test_github import key
from .usability import run_browser_tasks


def tab_through(w, *, dialog=False):
    """Catch focused fields hidden under fixed headers/footers or outside the panel."""
    start = ".gl-overlay:not([inert]) .gl-sheet-top button" if dialog else ".gl-nav button:last-child"
    w.root.locator(start).first.focus()
    # Headless Firefox can return to the last button after Tab leaves the window.
    # Treat a real window blur as exiting the page, including for the modal trap.
    w.page.evaluate("""() => {
        window.tabLeftPage = false
        window.onblur = () => { window.tabLeftPage = true }
    }""")
    seen = set()
    for _ in range(120):
        w.page.keyboard.press("Tab")
        focus = w.page.evaluate("""() => {
            const e = document.activeElement
            if (window.tabLeftPage || !e.closest('.gl-root')) return null
            const box = e.getBoundingClientRect()
            const hit = document.elementFromPoint(box.x + box.width/2, box.y + box.height/2)
            return {
                id: [...document.querySelectorAll("*")].indexOf(e),
                name: e.getAttribute("aria-label") || e.id || e.textContent.slice(0,40),
                dialog: !!e.closest('.gl-sheet'),
                label: e.labels?.[0]?.textContent.slice(0,80),
                rect: [box.x,box.y,box.width,box.height],
                hit: hit?.tagName + " " + hit?.className,
                panel: e.closest('.gl-sheet-body')?.getBoundingClientRect()?.toJSON(),
                covered: box.height < innerHeight && !e.contains(hit)
            }
        }""")
        if not focus:
            assert not dialog, "Tab left the modal"
            break
        assert not focus["covered"], focus
        assert focus["dialog"] == dialog, focus
        if focus["id"] in seen:
            assert dialog, focus
            break
        seen.add(focus["id"])
    assert seen
    if dialog:
        assert len(seen) < 120, "Missing focus wrap"


def setup(w, width, height):
    w.page.set_viewport_size(dict(width=width, height=height))
    if width == 840:
        w.home.secret = json.dumps({"1": key()[1]})
        w.click("Check again")
        w.contains("Ready to connect.")
        for size in (320, 640, 740, 840):
            w.page.set_viewport_size(dict(width=size, height=height))
            w.audit(f"prerequisites-{size}")
            tab_through(w)
    w.click("Connect a project" if width == 840 else "Add project")
    w.field("Repository").wait_for()

    def check(step):
        w.audit(f"{width}-{step}")
        tab_through(w, dialog=True)

    check("repository")
    w.field("Repository").fill("my-organization/" + "a" * 98)
    w.field("Operator account").fill("operator")
    w.click("Set up another App")
    w.click("Register a new App")
    check("register")
    w.field("App ID").fill("987654")
    w.click("Continue to access")
    check("access")
    w.click("Check App")
    w.contains("Import the private key for App")
    w.close()
    w.click("Discard changes")
    w.field("Enter App details manually").check()
    check("manual")
    w.click("Verify access")
    w.field("App slug").fill("abc")
    w.field("Installation ID").fill("9876")
    w.click("Verify access")
    w.contains("GitHub reports the App slug")
    expect(w.button("Create project")).to_be_disabled()
    check("project-prerequisites")
    w.click("Back")
    # Editing one character after a validation failure used to steal focus.
    w.field("App slug").focus()
    w.page.keyboard.press("End")
    w.page.keyboard.type("more")
    expect(w.field("App slug")).to_have_value("abcmore")
    w.close()
    w.click("Discard changes")


def navigation_widths(w):
    """Hermes' sidebar, split views and browser zoom can leave any width."""
    clipped = w.root.evaluate("""root => {
        const nav = root.querySelector('.gl-nav')
        const original = root.style.width
        const errors = []
        const widths = new Set([520, 521, 730, 731, 930, 931])
        for (let n = 320; n <= 1200; n += 10) widths.add(n)
        try {
            for (const n of widths) {
                root.style.width = n + 'px'
                if (nav.scrollWidth > nav.clientWidth + 1) errors.push([n, nav.scrollWidth - nav.clientWidth])
            }
        } finally {
            root.style.width = original
        }
        return errors
    }""")
    assert not clipped, clipped


def layout(w):
    setup(w, 840, 470)
    example(
        w.home,
        extra_resources=[
            dict(type="github_repository", name="b" * 34 + "/" + "k" * 93, branch="release/" + "l" * 140)
        ],
        label="xyz" * 15,
    )
    project = w.home.overview()["project"]
    cfg = project["config"]
    cfg["name"] = "A" * 100
    cfg["workers"]["B" * 48] = dict(role="Custom")
    cfg["schedules"]["T" * 48] = dict(agent="B" * 48, cron="0 8 * * 1-5", enabled=False)
    w.home.service.projects.save(project["id"], cfg, project["revision"])
    w.home.service.operator(
        "card.create",
        dict(
            project=project["id"],
            title="Problem" + "c" * 242,
            name="long" * 16,
            links={"task": "https://example.test/" + "abcdef" * 260},
        ),
    )
    w.click("Refresh")
    w.contains("A" * 65)
    w.nav("Overview")
    subtitle = w.root.locator(".gl-heading p")
    for repo in cfg["resources"]:
        link = subtitle.get_by_role("link", name=repo["name"], exact=True)
        expect(link).to_have_attribute("href", f"https://github.com/{repo['name']}")
        expect(subtitle).to_contain_text(f"{repo['name']} · {repo['branch']}")
    navigation_widths(w)
    for name in (
        "Projects",
        "Overview",
        "Cards",
        "Team",
        "Schedules",
        "Stats",
        "Settings",
        "Services",
        "GitHub",
        "Repairs",
        "Project",
        "Runs",
        "Forum",
        "Pipelines",
        "workflow.yaml",
        "project.yaml",
    ):
        w.nav(name)
        if name == "Project":
            w.field("Project name").fill("draft")
        for width, height in ((320, 560), (640, 426), (840, 470)):
            w.page.set_viewport_size(dict(width=width, height=height))
            w.audit(f"{name}-{width}")
            clipped = w.page.evaluate("""() => [...document.querySelectorAll(
                '.gl-nav,.gl-subtabs,.gl-sheet-body,.gl-overlay,.gl-card-table,.gl-setup-progress,.gl-form'
            )].filter(e => e.offsetWidth > 0 && e.scrollWidth > e.clientWidth+1).map(e => e.className)""")
            assert not clipped, (name, width, clipped)
        tab_through(w)
        if name == "Project":
            w.click("Discard")
            w.click("Discard changes")
    w.nav("Projects")
    setup(w, 320, 320)


if __name__ == "__main__":
    run_browser_tasks(layout, __doc__)
