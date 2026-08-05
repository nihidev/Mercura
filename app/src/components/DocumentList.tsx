import type { Document } from '../lib/types'
import { stageLabel } from '../lib/progressCopy'
import { ElapsedTimer } from './ElapsedTimer'
import { ProgressBar } from './ProgressBar'
import { StatusBadge } from './StatusBadge'

interface Props {
  documents: Document[]
  selectedId: string | null
  onSelect: (id: string) => void
  isLoading: boolean
  isError: boolean
}

export function DocumentList({ documents, selectedId, onSelect, isLoading, isError }: Props) {
  if (isLoading) {
    return (
      <div className="state-block">
        <p className="muted">Loading documents…</p>
        <div className="skeleton-rows" aria-hidden>
          <div className="skeleton" />
          <div className="skeleton" />
          <div className="skeleton" />
        </div>
      </div>
    )
  }
  if (isError) {
    return <p className="error">Could not load documents. Is the API running?</p>
  }
  if (!documents.length) {
    return (
      <div className="state-block empty-state">
        <p>No documents yet</p>
        <p className="muted">Upload one or more construction-spec PDFs to start extraction.</p>
      </div>
    )
  }

  return (
    <div className="doc-list-inner">
      <table>
        <thead>
          <tr>
            <th>File</th>
            <th>Status</th>
            <th>Progress</th>
            <th>Project</th>
            <th>Time</th>
          </tr>
        </thead>
        <tbody>
          {documents.map((doc) => {
            const indeterminate = doc.status === 'pending' && (doc.progress_pct ?? 0) === 0
            return (
              <tr
                key={doc.id}
                className={doc.id === selectedId ? 'selected' : undefined}
                onClick={() => onSelect(doc.id)}
              >
                <td className="doc-filename">{doc.original_filename}</td>
                <td>
                  <StatusBadge status={doc.status} />
                </td>
                <td className="doc-progress-cell">
                  <ProgressBar
                    value={doc.progress_pct ?? 0}
                    indeterminate={indeterminate}
                    label={stageLabel(doc.progress_stage, doc.progress_message)}
                    compact
                  />
                  <span className="doc-stage muted">
                    {stageLabel(doc.progress_stage, doc.progress_message)}
                    {!indeterminate && doc.status !== 'completed' ? ` · ${doc.progress_pct ?? 0}%` : ''}
                  </span>
                </td>
                <td>{doc.project_name ?? '—'}</td>
                <td>
                  <ElapsedTimer
                    status={doc.status}
                    startedAt={doc.processing_started_at}
                    completedAt={doc.processing_completed_at}
                    createdAt={doc.created_at}
                  />
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
