import { formatDuration } from '../lib/progressCopy'
import { usePipelineStats } from '../hooks/useDocuments'

function pct(rate: number | null): string {
  if (rate == null) return '—'
  return `${Math.round(rate * 100)}%`
}

export function StatsPanel() {
  const { data, isLoading, isError } = usePipelineStats()

  if (isLoading && !data) {
    return (
      <section className="stats-panel" aria-busy="true">
        <h2>Pipeline</h2>
        <p className="muted">Loading stats…</p>
      </section>
    )
  }

  if (isError || !data) {
    return null
  }

  if (data.total === 0) {
    return null
  }

  const paths = [
    { key: 'agentic', label: 'Gemini agentic', value: data.by_path.agentic },
    { key: 'file_api', label: 'Gemini File API', value: data.by_path.file_api_fallback },
    { key: 'openai', label: 'OpenAI backup', value: data.by_path.openai },
    { key: 'other', label: 'Other / unknown', value: data.by_path.other },
  ].filter((p) => p.value > 0)

  return (
    <section className="stats-panel" aria-label="Pipeline statistics">
      <h2>Pipeline</h2>
      <div className="stats-grid">
        <div>
          <span className="stats-label">Success rate</span>
          <strong>{pct(data.success_rate)}</strong>
          <span className="muted stats-sub">
            {data.completed} ok · {data.error} error
          </span>
        </div>
        <div>
          <span className="stats-label">Avg processing</span>
          <strong>
            {data.avg_processing_ms != null
              ? formatDuration(Math.round(data.avg_processing_ms))
              : '—'}
          </strong>
          <span className="muted stats-sub">start → complete</span>
        </div>
        <div>
          <span className="stats-label">In flight</span>
          <strong>{data.pending + data.processing}</strong>
          <span className="muted stats-sub">
            {data.processing} processing · {data.pending} queued
          </span>
        </div>
        <div>
          <span className="stats-label">Extraction path</span>
          <strong>{data.completed} completed</strong>
          <span className="muted stats-sub">
            {paths.map((p) => `${p.value} ${p.label}`).join(' · ') || '—'}
          </span>
        </div>
      </div>
    </section>
  )
}
