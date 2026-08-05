import { stageLabel } from '../lib/progressCopy'

interface TraceItem {
  tool?: string
  args?: Record<string, unknown>
  result_summary?: string
}

interface Props {
  /** Live stage message while processing */
  liveMessage?: string | null
  /** Completed agent trace from raw_gemini_output */
  rawOutput?: unknown
}

function extractTrace(raw: unknown): TraceItem[] {
  if (!raw || typeof raw !== 'object') return []
  const trace = (raw as { trace?: unknown }).trace
  if (!Array.isArray(trace)) return []
  return trace.filter((t) => t && typeof t === 'object') as TraceItem[]
}

export function ActivityTimeline({ liveMessage, rawOutput }: Props) {
  const trace = extractTrace(rawOutput)
  const path =
    rawOutput && typeof rawOutput === 'object'
      ? String((rawOutput as { path?: string }).path ?? '')
      : ''

  if (!liveMessage && !trace.length) return null

  return (
    <div className="activity-timeline">
      <h3>Activity</h3>
      {path && <p className="muted activity-path">Path: {path}</p>}
      <ul>
        {liveMessage && (
          <li className="activity-live">
            <span className="activity-dot" aria-hidden />
            {liveMessage}
          </li>
        )}
        {trace.map((item, i) => (
          <li key={`${item.tool}-${i}`}>
            <span className="muted">{item.tool ?? 'step'}</span>
            <p>{item.result_summary ?? stageLabel(item.tool ?? null)}</p>
          </li>
        ))}
      </ul>
    </div>
  )
}
