import { useEffect, useMemo, useRef, useState } from 'react'
import type { Document } from '../lib/types'
import { normalizeConfidence } from '../lib/confidence'
import { displayProgress } from '../lib/progressCopy'
import { useDeleteDocuments } from '../hooks/useDocuments'
import { ConfidenceCallout } from './ConfidenceCallout'
import { ElapsedTimer } from './ElapsedTimer'
import { ProgressBar } from './ProgressBar'
import { StatusBadge } from './StatusBadge'

interface Props {
  documents: Document[]
  selectedId: string | null
  onSelect: (id: string) => void
  onDeletedIds?: (ids: string[]) => void
  isLoading: boolean
  isError: boolean
}

export function DocumentList({
  documents,
  selectedId,
  onSelect,
  onDeletedIds,
  isLoading,
  isError,
}: Props) {
  const [selecting, setSelecting] = useState(false)
  const [checkedIds, setCheckedIds] = useState<Set<string>>(() => new Set())
  const selectAllRef = useRef<HTMLInputElement>(null)
  const removeMany = useDeleteDocuments()

  const documentIds = useMemo(() => new Set(documents.map((d) => d.id)), [documents])
  const allChecked = documents.length > 0 && documents.every((d) => checkedIds.has(d.id))
  const someChecked = documents.some((d) => checkedIds.has(d.id))
  const checkedCount = checkedIds.size

  useEffect(() => {
    setCheckedIds((prev) => {
      let changed = false
      const next = new Set<string>()
      for (const id of prev) {
        if (documentIds.has(id)) next.add(id)
        else changed = true
      }
      return changed ? next : prev
    })
  }, [documentIds])

  useEffect(() => {
    if (!selecting) return
    if (selectAllRef.current) {
      selectAllRef.current.indeterminate = someChecked && !allChecked
    }
  }, [selecting, someChecked, allChecked])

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

  function exitSelecting() {
    setSelecting(false)
    setCheckedIds(new Set())
  }

  function toggleOne(id: string, checked: boolean) {
    setCheckedIds((prev) => {
      const next = new Set(prev)
      if (checked) next.add(id)
      else next.delete(id)
      return next
    })
  }

  function toggleAll(checked: boolean) {
    setCheckedIds(checked ? new Set(documents.map((d) => d.id)) : new Set())
  }

  async function onBulkDelete() {
    const ids = [...checkedIds]
    if (!ids.length) return
    const label = ids.length === 1 ? '1 document' : `${ids.length} documents`
    if (
      !window.confirm(
        `Delete ${label}? This removes the PDFs and their extraction data.`,
      )
    ) {
      return
    }
    try {
      const { deleted, failed } = await removeMany.mutateAsync(ids)
      onDeletedIds?.(deleted)
      if (failed.length) {
        setCheckedIds(new Set(failed))
        alert(
          `Deleted ${deleted.length}, but ${failed.length} failed. Try again for the remaining files.`,
        )
        return
      }
      exitSelecting()
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Delete failed')
    }
  }

  return (
    <div className="doc-list-inner">
      <div className="doc-list-toolbar">
        <span className="muted">
          {selecting
            ? checkedCount
              ? `${checkedCount} selected`
              : 'Select documents to delete'
            : `${documents.length} documents`}
        </span>
        <div className="doc-list-toolbar-actions">
          {selecting ? (
            <>
              <button
                type="button"
                className="btn-secondary"
                disabled={removeMany.isPending}
                onClick={exitSelecting}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-danger"
                disabled={!checkedCount || removeMany.isPending}
                onClick={() => {
                  void onBulkDelete()
                }}
              >
                {removeMany.isPending ? 'Deleting…' : 'Delete selected'}
              </button>
            </>
          ) : (
            <button type="button" className="btn-danger" onClick={() => setSelecting(true)}>
              Delete
            </button>
          )}
        </div>
      </div>
      <table>
        <thead>
          <tr>
            {selecting ? (
              <th className="doc-check-col">
                <input
                  ref={selectAllRef}
                  type="checkbox"
                  checked={allChecked}
                  onChange={(e) => toggleAll(e.target.checked)}
                  aria-label="Select all documents"
                />
              </th>
            ) : null}
            <th>File</th>
            <th>Status</th>
            <th>Progress</th>
            <th>Project</th>
            <th>Time</th>
          </tr>
        </thead>
        <tbody>
          {documents.map((doc) => {
            const progress = displayProgress(doc)
            const confidence = normalizeConfidence(doc.extraction_confidence)
            const needsReview = doc.status === 'completed' && confidence === 'low'
            const isChecked = checkedIds.has(doc.id)
            return (
              <tr
                key={doc.id}
                className={[
                  doc.id === selectedId ? 'selected' : undefined,
                  needsReview ? 'needs-review' : undefined,
                  selecting && isChecked ? 'checked' : undefined,
                ]
                  .filter(Boolean)
                  .join(' ') || undefined}
                onClick={() => onSelect(doc.id)}
              >
                {selecting ? (
                  <td
                    className="doc-check-col"
                    onClick={(e) => e.stopPropagation()}
                    onKeyDown={(e) => e.stopPropagation()}
                  >
                    <input
                      type="checkbox"
                      checked={isChecked}
                      onChange={(e) => toggleOne(doc.id, e.target.checked)}
                      aria-label={`Select ${doc.original_filename}`}
                    />
                  </td>
                ) : null}
                <td className="doc-filename">
                  <span className="doc-filename-row">
                    {doc.original_filename}
                    <ConfidenceCallout confidence={confidence} compact />
                  </span>
                </td>
                <td>
                  <StatusBadge status={doc.status} />
                </td>
                <td className="doc-progress-cell">
                  <ProgressBar
                    value={progress.pct}
                    indeterminate={progress.indeterminate}
                    label={progress.message}
                    compact
                  />
                  <span className="doc-stage muted">
                    {progress.message}
                    {!progress.indeterminate ? ` · ${progress.pct}%` : ''}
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

