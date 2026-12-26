# Work on this site

The [Galère home page](https://milyin.github.io/hermes-galere/) and documentation are static HTML. You can preview them without a Hermes installation, agent accounts or a live project. Use Node.js 22 or later, npm and Python 3 for the local server.

## Run locally

From the repository root, install the site’s locked dependencies and run the checks.

```sh
npm ci --prefix site --ignore-scripts
npm test --prefix site
npm run build --prefix site -- --base=/
python3 -m http.server 8080 --bind 127.0.0.1 --directory dist/site
```

Open [the local home page](http://127.0.0.1:8080/). Follow **Get started**, open the guide to Staff and Workers, and search for `approval`. Check both a phone-sized window and a wide one. Stop the server with Ctrl+C. Repeat the build after editing a file.

## Test the site in a browser

Install the [browser test prerequisites](TESTING.md#operator-tasks-and-accessibility) and the site dependencies above. The browser test renders both the public layout and a PR preview in a temporary directory, intercepts every request and requires no running server.

```sh
python -m tests.site --chrome /absolute/path/to/chrome
python -m tests.site --firefox
```

The walk checks every page for accessibility findings and horizontal overflow, then tests mobile navigation, search by keyboard, the screenshot switcher, code copying and deep links inside the preview.

## Edit documentation

Use the Markdown files in [docs](../docs/README.md). Write for a reader with a particular question. Spell out what to do, what to expect and how to recover. Verify names and behavior against the plugin and its tests. Keep real credentials, user data and private projects out of examples and screenshots.

- Use one first-level title. Use descriptive section headings as stable link targets. Link to other sources using relative Markdown paths, for example `[Worker memory](PIPELINES.md#worker-memory)`.
- Register a new page in [the navigation](../site/content.mjs). The numbered sections of [the setup guide](SETUP.md) become separate pages with the original heading IDs.
- When changing a term in Hermes, update [WebApp documentation links](../ui/docs.mjs) and rebuild the shipped plugin with `npm run build --prefix ui`. Test that opening help preserves the current form.
- Keep the [0.1.0](../site/help-0.1.0.txt), [0.1.1](../site/help-0.1.1.txt), [0.1.2](../site/help-0.1.2.txt), [0.1.3](../site/help-0.1.3.txt), [0.1.4](../site/help-0.1.4.txt), [0.1.5](../site/help-0.1.5.txt), [0.1.6](../site/help-0.1.6.txt), [0.1.7](../site/help-0.1.7.txt), [0.1.8](../site/help-0.1.8.txt), [0.2.0](../site/help-0.2.0.txt), [0.3.0](../site/help-0.3.0.txt), [0.4.0](../site/help-0.4.0.txt), [0.5.0](../site/help-0.5.0.txt), [0.6.0](../site/help-0.6.0.txt) [0.7.0](../site/help-0.7.0.txt) and [0.9.0](../site/help-0.9.0.txt) help links working for installed copies. Keep the existing heading or give the old link an alias. When shipping new links, add a separate `site/help-VERSION.txt` for that release. The site tests check each list.
- Run the site tests again. Check links to third-party services separately. Regenerate product images only with [the simulated gallery and browser tasks](TESTING.md#operator-tasks-and-accessibility).

## Main site and PR previews

[The Pages workflow](../.github/workflows/pages.yml) publishes the build from `main` to the root of `gh-pages`. GitHub Pages serves that branch from `/`. The build files stay out of the source branch. This workflow also checks the committed WebApp bundle and runs a separate [installation and upgrade test](TESTING.md#live-installs-and-upgrades) against a pinned Hermes checkout.

Each same-repository pull request gets its own directory, for example `/hermes-galere/pr-preview/pr-42/`. The workflow posts the link on the PR. Additional commits replace that preview. Closing the PR removes it. Publishing the main site preserves other previews. Fork and Dependabot pull requests run the read-only build checks and cannot publish to this repository.

Preview pages identify the PR, link to the public site and tell search engines to skip indexing. Previews are public. The installed plugin always opens the published documentation. For a local check of the nested paths, run `npm run build --prefix site -- --pr=42` and inspect the links in `dist/site`.
