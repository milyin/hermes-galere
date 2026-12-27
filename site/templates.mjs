export const repository = 'https://github.com/milyin/hermes-galere'
export const origin = 'https://milyin.github.io'
export const production = '/hermes-galere/'

const escape = (text) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;')
const shapes = {
  search: 'M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0Zm-2.5 5.5L22 22',
  arrow: 'M4 12h16m-7-7 7 7-7 7',
  outside: 'M6 18 18 6M6 6h12v12',
  close: 'M5 5l14 14m0-14L5 19',
  down: 'M6 9l6 6 6-6',
  book: 'M12 6C8 3 6 4 2 4v14c4 0 6-1 10 2 4-3 6-2 10-2V4c-4 0-6-1-10 2v14',
  menu: 'M3 5h18M3 12h18M3 19h18',
}
function icon(name, size = 18) {
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="${shapes[name]}"/></svg>`
}

export function layout({ base, pr, version }, { path = '', title, description, body }) {
  const home = !path
  const canonical = origin + production + path
  const badge = `<a class="brand" href="${base}"><img width="34" height="34" src="${base}assets/galere.svg" alt="">Galère</a>`
  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escape(title)}${home ? '' : ' · Galère'}</title>
  <meta name="description" content="${escape(description)}">
  <meta name="theme-color" content="#105d55">
  ${pr ? '<meta name="robots" content="noindex,nofollow">' : ''}
  <link rel="canonical" href="${canonical}">
  <meta property="og:url" content="${canonical}">
  <meta property="og:title" content="${escape(title)}">
  <meta property="og:description" content="${escape(description)}">
  <meta property="og:site_name" content="Galère">
  <meta property="og:type" content="${home ? 'website' : 'article'}">
  <meta property="og:image" content="${origin + production}docs/images/overview.png">
  <meta property="og:image:alt" content="Galère project overview in Hermes with simulated work">
  <link rel="icon" type="image/svg+xml" href="${base}assets/galere.svg">
  <link rel="preload" href="${base}assets/dm-sans.woff2" as="font" type="font/woff2" crossorigin>
  <link rel="stylesheet" href="${base}assets/site.css">
  <script defer src="${base}assets/site.js"></script>
</head>
<body class="${home ? 'home' : 'guide'}" data-base="${base}">
  <a class="skip" href="#content">Skip to content</a>
  ${pr ? `<div class="preview">Preview of <a href="${repository}/pull/${pr}">PR #${pr}</a><span aria-hidden="true"> · </span><a href="${production}">Go to the published site</a></div>` : ''}
  <header class="masthead">
    <div class="wrap bar">
      ${badge}
      <nav aria-label="Main">
        <a class="tour" href="${base}#how-it-works">How it works</a>
        <a href="${base}docs/" ${home ? '' : 'aria-current="true"'}>Docs</a>
        <a href="${repository}">GitHub ${icon('outside', 16)}</a>
      </nav>
      <button class="open-search" type="button" aria-haspopup="dialog" aria-keyshortcuts="Control+k Meta+k" hidden>
        ${icon('search', 17)}<span>Search documentation</span><kbd>⌘ K</kbd>
      </button>
    </div>
  </header>
  ${body}
  <footer>
    <div class="wrap">
      ${badge}
      <span>v${version} · A plugin for <a href="https://github.com/NousResearch/hermes-agent">Hermes Agent</a></span>
      <nav aria-label="More resources">
        <a href="${base}docs/troubleshooting/">Troubleshooting</a>
        <a href="${repository}/issues">Report an issue ${icon('outside', 15)}</a>
        <a href="${repository}/blob/main/README.fr.md" lang="fr">Français</a>
        <a href="${repository}/blob/main/README.ru.md" lang="ru">Русский</a>
      </nav>
    </div>
  </footer>
  <dialog aria-label="Search documentation" id="search">
    <div class="search-bar">
      ${icon('search', 22)}
      <input type="search" aria-label="Search documentation" placeholder="Search the documentation" autocomplete="off" spellcheck="false">
      <button type="button" aria-label="Close search">${icon('close', 20)}</button>
    </div>
    <p role="status"></p>
    <ul></ul>
    <div class="hints"><span>↑ ↓ Navigate</span><span>Enter Open</span><span>Esc Close</span></div>
  </dialog>
</body>
</html>
`
}

export function article(options, pages, page) {
  const { base, source } = options
  const at = pages.indexOf(page)
  const neighbor = (other, phrase) =>
    other
      ? `<a href="${base + other.path}"><span>${phrase}</span>${escape(other.label)}</a>`
      : '<span></span>'
  const items = page.headings.slice(1)
  const nav = pages
    .map(
      (p, i) => `
    ${pages[i - 1]?.group !== p.group ? `<p>${p.group}</p>` : ''}
    <a href="${base + p.path}" ${page === p ? 'aria-current="page"' : ''}>${escape(p.label)}</a>`,
    )
    .join('')
  const contents = items
    .map(({ level, id, text }) => `<a class="${level}" href="#${id}">${escape(text)}</a>`)
    .join('')
  return layout(options, {
    ...page,
    body: `
    <div class="docs-layout">
      <div class="sidebar">
        <button type="button" class="topics" aria-controls="topics" aria-expanded="false" hidden>${icon('menu')} Browse docs ${icon('down')}</button>
        <nav id="topics" aria-label="Documentation">${nav}</nav>
      </div>
      <main id="content" tabindex="-1">
        <div class="crumb"><a href="${base}docs/">${icon('book', 16)} Docs</a> <span>/</span> ${page.group}</div>
        <article class="${at === 0 ? 'index' : ''}">${page.html}</article>
        <a class="source" href="${source + page.source}">View this page on GitHub ${icon('outside', 16)}</a>
        <nav class="neighbors" aria-label="Adjacent pages">
          ${neighbor(pages[at - 1], 'Previous')}${neighbor(pages[at + 1], 'Next')}
        </nav>
      </main>
      <aside>${items.length ? `<nav aria-label="On this page"><p>On this page</p>${contents}</nav>` : ''}</aside>
    </div>`,
  })
}

export function homepage(options) {
  const { base, version, screenshots } = options
  const docs = base + 'docs/'
  const roles = [
    [
      '01',
      'You label an issue',
      'Describe the change and how to check it. The GitHub Manager creates a card that tracks the task in Hermes.',
      'cards/#intake-label',
      'How issues become cards',
    ],
    [
      '02',
      'A Developer opens a pull request',
      'A Codex or GitHub Copilot agent reads the issue, edits its own checkout, runs tests and publishes the change under your GitHub App.',
      'team/#workers',
      'What Workers can do',
    ],
    [
      '03',
      'A Reviewer checks the change',
      'A second agent tests the proposed revision in its own checkout. It can send the work back for changes.',
      'pipelines/',
      'How to change the pipeline',
    ],
    [
      '04',
      'You decide when to merge',
      'Approve the reviewed revision on GitHub. The merge queue checks dependencies and integrates the approved head. The GitHub Manager verifies delivery before closing the issue.',
      'cards/#approval-and-delivery',
      'How approval works',
    ],
  ]
  const screens = [
    [
      'overview',
      'Overview',
      'See what needs your decision and which agents are running.',
      'webapp/',
      'Take the WebApp tour',
    ],
    [
      'planning',
      'Planning',
      'See which goals come first, what remains and why the Architect chose this order.',
      'cards/#umbrella-issues',
      'Track a project goal',
    ],
    [
      'cards',
      'Cards',
      'Follow a task, read its session or take control to ask the Worker a question.',
      'cards/#talk-to-a-worker',
      'Talk to a Worker',
    ],
    [
      'forum',
      'Forum',
      'Ask Staff about a card and follow a handoff through to its resolution.',
      'forum/',
      'Start a discussion',
    ],
    [
      'stats',
      'Stats',
      'Compare work, waits and missed starts on a shared timeline.',
      'schedules/#activity-and-stats',
      'Read the timeline',
    ],
  ]
  return layout(options, {
    title: 'Galère · A development team for Hermes Agent',
    description:
      'Turn labeled GitHub issues into tested, reviewed pull requests with Codex or GitHub Copilot in Hermes Agent. You decide when to merge.',
    body: `
      <main id="content" tabindex="-1">
        <section class="wrap hero" aria-labelledby="headline">
          <div class="pitch">
            <p class="kicker"><span></span> A plugin for Hermes Agent</p>
            <h1 id="headline">You set the task.<br><em>Galère runs the team.</em></h1>
            <p class="intro">Give Galère a goal on GitHub. The Architect orders the work, coding agents implement and review each change, and you decide when to merge.</p>
            <div class="actions">
              <a class="button" href="${docs}setup/">Get started ${icon('arrow')}</a>
              <a class="button outline" href="${docs}">${icon('book')} Documentation</a>
            </div>
          </div>
          <img class="ship" src="${base}assets/ship.svg" width="660" height="510" alt="">
        </section>
        <div class="wrap">
          <section aria-label="Install Galère" class="install">
            <div><p>Install in Hermes</p><a href="${docs}setup/#prerequisites">Requirements and sign-in ${icon('arrow', 15)}</a></div>
            <pre><code>hermes plugins install milyin/hermes-galere --enable</code></pre>
          </section>
        </div>
        <section class="wrap process" id="how-it-works">
          <p class="kicker">How it works</p>
          <h2>One issue, from label to merge.</h2>
          <ol>${roles
            .map(
              ([number, title, copy, link, more]) => `
            <li><span aria-hidden="true">${number}</span><h3>${title}</h3><p>${copy}</p>
              <a class="more" href="${docs + link}">${more} ${icon('arrow', 16)}</a></li>`,
            )
            .join('')}
          </ol>
          <p>For a larger goal, add <code>umbrella</code> alongside your intake label.
            The Architect keeps an ordered plan and opens follow-up issues when evidence reveals gaps.
            An independent Reviewer tests the entire goal on the integrated project before you decide whether the goal is complete.
            <a class="more" href="${docs}cards/#umbrella-issues">Set up an umbrella issue ${icon('arrow', 16)}</a></p>
        </section>
        <section class="showcase" aria-label="Galère in the Hermes WebApp">
          <div class="wrap">
            <p class="kicker">Inside Hermes</p>
            <h2>Follow the work as it happens.</h2>
            <div class="screens">
              <div class="views" aria-label="Example screen" role="group" hidden>
                ${screens.map(([slug, name], i) => `<button aria-pressed="${!i}" aria-controls="screen-${slug}" type="button">${name}</button>`).join('')}
              </div>
              ${screens
                .map(([slug, name, description, link, more], i) => {
                  const path = 'docs/images/' + slug + '.png'
                  const { width, height } = screenshots.get(path)
                  return `
              <figure id="screen-${slug}" ${i ? 'hidden' : ''}>
                <figcaption>${description} <a class="more" href="${docs + link}">${more} ${icon('arrow', 16)}</a></figcaption>
                <a class="shot" href="${base + path}"><img width="${width}" height="${height}" loading="lazy" src="${base + path}" alt="Enlarge the Galère ${name} screen with a simulated project"></a>
              </figure>`
                })
                .join('')}
              <p class="caption">Example project · Galère ${version}</p>
            </div>
          </div>
        </section>
        <section class="wrap closer">
          <div>
            <h2>Start with one small change.</h2>
            <p>Use a trusted repository. Agents can run code, publish on GitHub and use model credits. Your project starts paused.</p>
          </div>
          <a class="button" href="${docs}first-issue/">Follow your first issue ${icon('arrow')}</a>
        </section>
      </main>`,
  })
}
