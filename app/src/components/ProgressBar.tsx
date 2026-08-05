interface Props {
  value: number
  indeterminate?: boolean
  label?: string | null
  compact?: boolean
}

export function ProgressBar({ value, indeterminate = false, label, compact = false }: Props) {
  const pct = Math.max(0, Math.min(100, Math.round(value)))
  return (
    <div className={`progress-block ${compact ? 'progress-block-compact' : ''}`}>
      <div
        className={`progress-bar ${indeterminate ? 'progress-bar-indeterminate' : ''}`}
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={indeterminate ? undefined : pct}
        aria-valuetext={label ?? (indeterminate ? 'Waiting' : `${pct}%`)}
      >
        <div
          className="progress-bar-fill"
          style={indeterminate ? undefined : { width: `${pct}%` }}
        />
      </div>
      {!compact && (
        <div className="progress-meta-row">
          <span className="progress-label" aria-live="polite">
            {label ?? (indeterminate ? 'Waiting…' : 'Working…')}
          </span>
          {!indeterminate && <span className="progress-pct">{pct}%</span>}
        </div>
      )}
    </div>
  )
}
