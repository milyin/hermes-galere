export function matchesSearch(query, ...values) {
  return values.join(' ').toLowerCase().includes(query.trim().toLowerCase())
}
