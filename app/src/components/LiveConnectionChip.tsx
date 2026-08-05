import type { LiveConnectionState } from '../lib/types'

const LABELS: Record<LiveConnectionState, string> = {
  connecting: 'Connecting…',
  connected: 'Live',
  reconnecting: 'Reconnecting…',
  polling: 'Polling fallback',
}

export function LiveConnectionChip({ state }: { state: LiveConnectionState }) {
  return (
    <span className={`live-chip live-chip-${state}`} title="Document status stream">
      <span className="live-chip-dot" aria-hidden />
      {LABELS[state]}
    </span>
  )
}
