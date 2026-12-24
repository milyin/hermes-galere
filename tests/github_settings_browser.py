"""Manage saved Apps, profile assignments and repair permission through the WebApp."""

import base64

from playwright.sync_api import expect

from .test_github import key
from .usability import run_browser_tasks


def scenarios(w):
    permission = w.field("Allow Repair Service to publish issues and pull requests")
    w.nav("Repairs")
    expect(permission).to_be_disabled()
    expect(w.root.get_by_label("Repair Service App ID")).to_have_count(0)
    w.tab("GitHub")
    w.has("No GitHub Apps saved.")
    w.click("Add App")
    w.click("Use existing App")
    w.field("App ID").fill("1")
    w.click("Continue to access")
    w.upload(base64.b64decode(key()[1]))
    w.has("Key imported for App 1")
    w.click("Check App")
    w.dialog("Set up GitHub App").wait_for(state="hidden")
    w.field("Repair Service").select_option("1")
    expect(w.button("Remove App 1")).to_be_disabled()
    w.tab("Repairs")
    expect(permission).to_be_enabled()
    expect(permission).not_to_be_checked()
    permission.click()
    w.has("Repair publication access verified")
    expect(permission).to_be_checked()
    permission.click()
    w.has("Repair publication disabled")
    w.tab("GitHub")
    expect(w.field("Repair Service")).to_have_value("1")
    w.field("Repair Service").select_option("")
    expect(w.button("Remove App 1")).to_be_enabled()
    w.tab("Repairs")
    expect(permission).to_be_disabled()
    w.tab("GitHub")
    w.click("Remove App 1")
    w.click("Remove App")
    w.has("No GitHub Apps saved.")

    w.home.secret = '{"1":"' + key()[1] + '"}'
    w.home.create(apps={"default": dict(id=1, installation=2, slug="example")})
    w.click("Refresh")
    w.has("System automation")
    w.tab("GitHub")
    w.has("demo/project")
    w.field("GitHub Manager").select_option("1")
    expect(w.field("GitHub Manager")).to_have_value("1")
    w.has("Profile assignment saved to project Git")
    expect(w.button("Remove App 1")).to_be_disabled()
    w.audit("github-settings")
    repo = w.home.overview()["project"]["config"]["repositories"][0]
    assert repo["identities"] == {"GitHubManager": "default"}


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
