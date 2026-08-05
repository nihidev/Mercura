import type { Document } from '../lib/types'

interface Props {
  documents: Document[]
}

export function BatchPulse({ documents }: Props) {
  if (!documents.length) return null

  const pending = documents.filter((d) => d.status === 'pending').length
  const processing = documents.filter((d) => d.status === 'processing').length
  const completed = documents.filter((d) => d.status === 'completed').length
  const errors = documents.filter((d) => d.status === 'error').length
  const active = documents.filter(
    (d) => d.status === 'pending' || d.status === 'processing',
  )
  const avgPct =
    active.length > 0
      ? Math.round(active.reduce((sum, d) => sum + (d.progress_pct ?? 0), 0) / active.length)
      : completed === documents.length
        ? 100
        : 0

  const parts: string[] = []
  if (processing) parts.push(`${processing} processing`)
  if (pending) parts.push(`${pending} queued`)
  if (completed) parts.push(`${completed} done`)
  if (errors) parts.push(`${errors} error${errors === 1 ? '' : 's'}`)

  return (
    <div className="batch-pulse" aria-live="polite">
      <div className="batch-pulse-summary">
        <strong>{documents.length}</strong> document{documents.length === 1 ? '' : 's'}
        <span className="muted"> · {parts.join(' · ') || 'idle'}</span>
      </div>
      {(pending > 0 || processing > 0) && (
        <div className="batch-pulse-bar-wrap">
          <div
            className="progress-bar"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={avgPct}
            aria-valuetext={`Batch average ${avgPct}%`}
          >
            <div className="progress-bar-fill" style={{ width: `${avgPct}%` }} />
          </div>
          <span className="progress-pct">{avgPct}%</span>
        </div>
      )}
    </div>
  )
}
