import { useEffect, useState } from 'react'
import { formatDuration } from '../lib/progressCopy'

interface Props {
  startedAt?: string | null
  completedAt?: string | null
  /** While pending, count wait time from created_at */
  createdAt?: string | null
  status: string
}

export function ElapsedTimer({ startedAt, completedAt, createdAt, status }: Props) {
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (status === 'completed' || status === 'error') return
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [status])

  if (status === 'completed' && startedAt && completedAt) {
    const ms = new Date(completedAt).getTime() - new Date(startedAt).getTime()
    return <span className="elapsed">Took {formatDuration(ms)}</span>
  }

  if (status === 'processing' && startedAt) {
    const ms = now - new Date(startedAt).getTime()
    return <span className="elapsed">Elapsed {formatDuration(ms)}</span>
  }

  if (status === 'pending' && createdAt) {
    const ms = now - new Date(createdAt).getTime()
    return <span className="elapsed">Queued {formatDuration(ms)}</span>
  }

  if (status === 'error' && startedAt && completedAt) {
    const ms = new Date(completedAt).getTime() - new Date(startedAt).getTime()
    return <span className="elapsed">Failed after {formatDuration(ms)}</span>
  }

  return null
}
