// Issue numbers can collide across repositories, even when one card is hidden.
function cardReferences(cards, rank) {
  const refs = new Map()
  const issues = new Map()
  for (const row of cards) {
    const ref = { row, hidden: !rank.has(row.id) }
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
  return refs
}

// The board guarantees an acyclic graph. Use the first visible prerequisite
// in priority order as the parent and link to shared children everywhere else.
export function cardTree(cards, visible) {
  const rank = new Map(visible.map((row, i) => [row.id, i]))
  const refs = cardReferences(cards, rank)
  const nodes = new Map()
  for (const row of visible) {
    const needs = row.dependencies.map((key) => refs.get(key)).filter(Boolean)
    nodes.set(row.id, {
      row,
      label: refs.get(row.id).label,
      needs,
      children: [],
      shared: [],
      filtered: [],
      depth: 0,
      guides: [],
    })
  }

  const roots = []
  for (const node of nodes.values()) {
    const parents = node.needs
      .filter((ref) => !ref.hidden)
      .sort((a, b) => rank.get(a.row.id) - rank.get(b.row.id))
    if (!parents.length) roots.push(node)
    else nodes.get(parents[0].row.id).children.push(node)
    for (const parent of parents.slice(1)) nodes.get(parent.row.id).shared.push(refs.get(node.row.id))
  }
  for (const ref of refs.values()) {
    if (!ref.hidden) continue
    for (const key of ref.row.dependencies) nodes.get(key)?.filtered.push(ref)
  }

  // Walk iteratively so long chains don't consume the browser call stack.
  const result = []
  const stack = roots.reverse()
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
