import type { ExtractionConfidence } from '../lib/confidence'

interface Props {
  confidence: ExtractionConfidence | null
  compact?: boolean
}

export function ConfidenceCallout({ confidence, compact = false }: Props) {
  if (confidence !== 'low') return null

  if (compact) {
    return (
      <span
        className="confidence-flag"
        title="Low extraction confidence — double-check these fields"
        aria-label="Low confidence"
      >
        Review
      </span>
    )
  }

  return (
    <div className="confidence-warning" role="status">
      <strong>Low confidence extraction</strong>
      <p>
        The model is unsure about these values. Double-check Project ID and Name before relying on
        them — you are the final authority.
      </p>
    </div>
  )
}
