// Issue numbers can collide across repositories, even when one card is hidden.
function cardReferences(cards, rank) {
  const refs = new Map()
  const issues = new Map()
  const sources = new Map()
  for (const row of cards) {
    const ref = { row, hidden: !rank.has(row.id) }
    if (row.source) {
      if (!sources.has(row.project)) sources.set(row.project, new Map())
      sources.get(row.project).set(row.source, ref)
    }
    const issue = row.source?.match(/^https:\/\/github\.com\/(.+)\/issues\/(\d+)$/)
    if (issue) {
      const [, repo, number] = issue
      const previous = issues.get(number)
      if (previous) previous.label = previous.repo + '#' + number
      ref.repo = repo
      ref.label = (previous ? repo : '') + '#' + number
      issues.set(number, ref)
    }
    refs.set(row.id, ref)
  }
  return { refs, sources }
}

// A plan points down to its members, but a prerequisite points down to
// its dependents. Even an acyclic board can therefore loop on screen.
// Join only separate branches, keeping every other edge as a reference.
function branchRoot(roots, id) {
  while (roots.has(id)) {
    const parent = roots.get(id)
    if (roots.has(parent)) roots.set(id, roots.get(parent))
    id = parent
  }
  return id
}

export function cardTree(cards, visible) {
  const rank = new Map(visible.map((row, i) => [row.id, i]))
  const { refs, sources } = cardReferences(cards, rank)
  const nodes = new Map()
  for (const row of visible) {
    const needs = row.dependencies.map((key) => refs.get(key)).filter(Boolean)
    nodes.set(row.id, {
      row,
      label: refs.get(row.id).label,
      needs,
      umbrellas: [],
      sharedItems: [],
      filteredItems: [],
      children: [],
      shared: [],
      filtered: [],
      depth: 0,
      guides: [],
    })
  }

  const roots = new Map()
  function attach(parent, child) {
    if (roots.has(child.row.id)) return false
    const root = branchRoot(roots, parent.row.id)
    if (root === child.row.id) return false
    roots.set(child.row.id, root)
    parent.children.push(child)
    return true
  }

  // Read the checklist itself. Scheduling positions can be inherited from
  // other cards, and held or closed plans no longer contribute to priority.
  const plans = cards.filter((row) => row.plan?.children?.length)
  const priority = (row) => row.closed || row.hold ? 0 : row.plan.priority
  const order = (row) => rank.get(row.id) ?? cards.length
  plans.sort((a, b) => priority(b) - priority(a) || order(a) - order(b))
  for (const umbrella of plans) {
    const parent = nodes.get(umbrella.id)
    for (const [index, url] of umbrella.plan.children.entries()) {
      const item = sources.get(umbrella.project)?.get(url)
      if (!item) continue // No card in this project yet.
      const child = nodes.get(item.row.id)
      child?.umbrellas.push(refs.get(umbrella.id))
      if (!parent) continue
      if (!child) parent.filteredItems.push(item)
      else if (attach(parent, child)) child.planItem = { position: index + 1, umbrella }
      else parent.sharedItems.push(item)
    }
  }

  for (const node of nodes.values()) {
    const parents = node.needs
      .filter((ref) => !ref.hidden)
      .sort((a, b) => rank.get(a.row.id) - rank.get(b.row.id))
    for (const ref of parents) {
      const parent = nodes.get(ref.row.id)
      if (!attach(parent, node)) parent.shared.push(refs.get(node.row.id))
    }
  }
  for (const ref of refs.values()) {
    if (!ref.hidden) continue
    for (const key of ref.row.dependencies) nodes.get(key)?.filtered.push(ref)
  }

  // Walk iteratively so long chains don't consume the browser call stack.
  const result = []
  const stack = [...nodes.values()].filter((node) => !roots.has(node.row.id)).reverse()
  while (stack.length) {
    const node = stack.pop()
    result.push(node)
    for (let i = node.children.length - 1; i >= 0; i--) {
      const child = node.children[i]
      child.depth = node.depth + 1
      // Continue each vertical line through the subtree until its last sibling.
      child.guides = i === node.children.length - 1 ? node.guides : [...node.guides, child.depth]
      stack.push(child)
    }
  }
  return result
}
