export function tokenReport(run) {
  if ((run.agent_type ?? run.kind) === 'merge') return null
  const { tokens, token_status } = run.metrics || {}
  const pending = run.finish == null && run.metrics?.worker_finished == null && tokens == null
  return { tokens, token_status: token_status ?? (pending ? 'pending' : 'unknown') }
}

// A lane can contain adjacent turns, skips and refusals. Sum whole reports
// once per run, independently of which labels fit inside the blocks.
export function laneTokens(events) {
  let total = null
  for (const event of events) {
    if (event.kind !== 'run') continue
    const report = tokenReport(event)
    if (!report) continue
    if (!total) total = report
    else {
      if (report.tokens != null) total.tokens = (total.tokens ?? 0) + report.tokens
      if (report.token_status !== total.token_status) total.token_status = 'partial'
    }
  }
  return total
}

const number = new Intl.NumberFormat()
export function tokenText(report, unit = '') {
  if (!report?.token_status) return '—'
  const { tokens, token_status: status } = report
  if (tokens == null) {
    const reason = status === 'partial' ? 'partial · no total' : status
    return unit ? 'Tokens ' + reason : reason[0].toUpperCase() + reason.slice(1)
  }
  return number.format(tokens) + unit + (status === 'complete' ? '' : ' · ' + status)
}

export function incompleteTokens(usage) {
  return usage.some((row) => row.token_status && row.token_status !== 'complete')
}

// Timeline entries have a total, not a series of per-call timestamps. Spread
// it across the full run before clipping to the selected interval. Fixed-width
// bins keep short turns visible even in the 30-day view.
export function tokenUsage({ timeline, start, end, now }, bins = end - start < 3600 ? 300 : 360) {
  const width = (end - start) / bins
  const series = new Map()
  const points = Array.from({ length: bins }, (_, i) => [start + (i + 0.5) * width, 0])
  for (const run of timeline) {
    const tokens = run.metrics?.tokens
    if (run.kind !== 'run' || !Number.isFinite(tokens) || tokens < 0) continue
    const finish = run.finish ?? now
    const duration = finish - run.start
    if (duration < 0 || run.start >= end || (duration ? finish <= start : finish < start)) continue
    if (!series.has(run.worker)) series.set(run.worker, new Float64Array(bins))
    const values = series.get(run.worker)
    const first = Math.max(0, Math.floor((run.start - start) / width))
    const last = duration ? Math.min(bins - 1, Math.ceil((finish - start) / width) - 1) : first
    for (let i = first; i <= last; i++) {
      const left = start + i * width
      const overlap = Math.min(finish, left + width) - Math.max(run.start, left)
      const amount = duration ? (tokens * Math.max(0, overlap)) / duration : tokens
      values[i] += amount
      points[i][1] += amount
    }
  }
  return { points: series.size ? points : [], series, width }
}
