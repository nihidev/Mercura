import { useEffect, useState, type FormEvent } from 'react'
import { getFileUrl } from '../lib/apiClient'
import { confidenceFromRaw, normalizeConfidence } from '../lib/confidence'
import { displayProgress, stageLabel } from '../lib/progressCopy'
import {
  useAddComment,
  useDeleteDocument,
  useDocument,
  useRetryDocument,
  useUpdateDocument,
} from '../hooks/useDocuments'
import { ActivityTimeline } from './ActivityTimeline'
import { ConfidenceCallout } from './ConfidenceCallout'
import { ElapsedTimer } from './ElapsedTimer'
import { ProgressBar } from './ProgressBar'
import { StageStepper } from './StageStepper'
import { StatusBadge } from './StatusBadge'

interface Props {
  documentId: string | null
  onDeleted?: (id: string) => void
}

export function DocumentDetailPanel({ documentId, onDeleted }: Props) {
  const { data, isPending, isFetching, isPlaceholderData, error, isError } = useDocument(documentId)
  const update = useUpdateDocument(documentId ?? '')
  const comment = useAddComment(documentId ?? '')
  const retry = useRetryDocument()
  const remove = useDeleteDocument()

  const [projectId, setProjectId] = useState('')
  const [projectName, setProjectName] = useState('')
  const [commentBody, setCommentBody] = useState('')
  const [editing, setEditing] = useState(false)

  useEffect(() => {
    if (!data) return
    if (editing) return
    setProjectId(data.project_id ?? '')
    setProjectName(data.project_name ?? '')
  }, [data, editing])

  if (!documentId) {
    return (
      <div className="state-block empty-state">
        <p>No document selected</p>
        <p className="muted">Choose a row to view extraction results, edit fields, and add comments.</p>
      </div>
    )
  }

  // List-row placeholder covers the gap; only block when we have nothing to show.
  if (isPending && !data) return <p className="muted">Loading detail…</p>
  if ((isError || !data) && !isPlaceholderData) {
    return <p className="error">{(error as Error)?.message ?? 'Not found'}</p>
  }
  if (!data) return <p className="muted">Loading detail…</p>

  // Narrow for nested handlers (TS does not carry control-flow into closures).
  const doc = data

  async function onSave(e: FormEvent) {
    e.preventDefault()
    try {
      await update.mutateAsync({
        project_id: projectId || null,
        project_name: projectName || null,
      })
      setEditing(false)
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Save failed')
    }
  }

  function onCancelEdit() {
    setProjectId(doc.project_id ?? '')
    setProjectName(doc.project_name ?? '')
    setEditing(false)
  }

  async function onComment(e: FormEvent) {
    e.preventDefault()
    if (!commentBody.trim()) return
    try {
      await comment.mutateAsync(commentBody.trim())
      setCommentBody('')
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Comment failed')
    }
  }

  async function onDelete() {
    const label = doc.original_filename
    if (!window.confirm(`Delete “${label}”? This removes the PDF and its extraction data.`)) {
      return
    }
    try {
      await remove.mutateAsync(doc.id)
      onDeleted?.(doc.id)
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Delete failed')
    }
  }

  const progress = displayProgress(doc)
  const confidence =
    confidenceFromRaw(doc.raw_gemini_output) ?? normalizeConfidence(doc.extraction_confidence)
  const meta = doc.progress_meta
  const showProgress =
    doc.status === 'pending' || doc.status === 'processing' || doc.status === 'error'

  return (
    <section className="detail-panel">
      <header>
        <div>
          <h2>{doc.original_filename}</h2>
          {isFetching && isPlaceholderData && (
            <p className="muted detail-loading-hint">Refreshing detail…</p>
          )}
        </div>
        <div className="detail-header-actions">
          <StatusBadge status={doc.status} />
          <button
            type="button"
            className="btn-danger"
            onClick={() => {
              void onDelete()
            }}
            disabled={remove.isPending}
          >
            {remove.isPending ? 'Deleting…' : 'Delete'}
          </button>
        </div>
      </header>

      {doc.status === 'completed' && <ConfidenceCallout confidence={confidence} />}

      {showProgress && (
        <div className="progress-hero">
          <StageStepper stage={progress.stage} status={doc.status} />
          <ProgressBar
            value={progress.pct}
            indeterminate={progress.indeterminate}
            label={progress.message}
          />
          <div className="progress-hero-meta">
            <ElapsedTimer
              status={doc.status}
              startedAt={doc.processing_started_at}
              completedAt={doc.processing_completed_at}
              createdAt={doc.created_at}
            />
            {meta?.pages != null && <span className="meta-chip">{meta.pages} pages</span>}
            {meta?.path && <span className="meta-chip">{String(meta.path)}</span>}
            {meta?.tool_calls != null && meta?.max_tool_calls != null && (
              <span className="meta-chip">
                Tool {meta.tool_calls}/{meta.max_tool_calls}
              </span>
            )}
          </div>
        </div>
      )}

      {doc.status === 'completed' && (
        <div className="progress-hero progress-hero-done">
          <StageStepper stage="completed" status="completed" />
          <ProgressBar value={100} label={progress.message} />
          <div className="progress-hero-meta">
            <ElapsedTimer
              status={doc.status}
              startedAt={doc.processing_started_at}
              completedAt={doc.processing_completed_at}
              createdAt={doc.created_at}
            />
            {confidence && (
              <span className={`meta-chip ${confidence === 'low' ? 'meta-chip-warn' : ''}`}>
                Confidence: {confidence}
              </span>
            )}
            {meta?.path && <span className="meta-chip">{String(meta.path)}</span>}
          </div>
        </div>
      )}

      {doc.status === 'error' && (
        <div className="error-box">
          <p>{doc.error_message ?? 'Processing failed'}</p>
          <button
            type="button"
            onClick={() => {
              void retry.mutateAsync(doc.id).catch((err: unknown) => {
                alert(err instanceof Error ? err.message : 'Retry failed')
              })
            }}
            disabled={retry.isPending}
          >
            Retry
          </button>
        </div>
      )}

      <form
        className={`field-form ${doc.status === 'completed' ? 'fields-highlight' : ''} ${editing ? 'field-form-editing' : 'field-form-readonly'} ${confidence === 'low' ? 'fields-needs-review' : ''}`}
        onSubmit={onSave}
      >
        <div className="field-form-header">
          <h3>Extracted fields</h3>
          {!editing ? (
            <button type="button" className="btn-secondary" onClick={() => setEditing(true)}>
              Edit
            </button>
          ) : null}
        </div>
        <label>
          Project ID
          <input
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            readOnly={!editing}
            aria-readonly={!editing}
          />
        </label>
        <label>
          Project Name
          <input
            value={projectName}
            onChange={(e) => setProjectName(e.target.value)}
            readOnly={!editing}
            aria-readonly={!editing}
          />
        </label>
        {editing ? (
          <div className="field-form-actions">
            <button type="submit" disabled={update.isPending}>
              {update.isPending ? 'Saving…' : 'Save fields'}
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={onCancelEdit}
              disabled={update.isPending}
            >
              Cancel
            </button>
          </div>
        ) : null}
      </form>

      <p>
        <button
          type="button"
          className="linkish"
          onClick={() => {
            void getFileUrl(doc.id)
              .then(({ url }) => window.open(url, '_blank', 'noopener,noreferrer'))
              .catch((err: unknown) => alert(err instanceof Error ? err.message : 'Preview failed'))
          }}
        >
          Open PDF
        </button>
      </p>

      <ActivityTimeline
        liveMessage={
          doc.status === 'processing' || doc.status === 'pending'
            ? stageLabel(doc.progress_stage, doc.progress_message)
            : null
        }
        rawOutput={doc.raw_gemini_output}
      />

      <div className="comments">
        <h3>Comments</h3>
        <ul>
          {doc.comments.map((c) => (
            <li key={c.id}>
              <span className="muted">{new Date(c.created_at).toLocaleString()}</span>
              <p>{c.body}</p>
            </li>
          ))}
          {!doc.comments.length && <li className="muted">No comments yet.</li>}
        </ul>
        <form onSubmit={onComment}>
          <textarea
            value={commentBody}
            onChange={(e) => setCommentBody(e.target.value)}
            rows={3}
            placeholder="Add a comment"
          />
          <button type="submit" disabled={comment.isPending || !commentBody.trim()}>
            Add comment
          </button>
        </form>
      </div>
    </section>
  )
}
