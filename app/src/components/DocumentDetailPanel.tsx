import { useEffect, useState, type FormEvent } from 'react'
import { getFileUrl } from '../lib/apiClient'
import { stageLabel } from '../lib/progressCopy'
import {
  useAddComment,
  useDocument,
  useRetryDocument,
  useUpdateDocument,
} from '../hooks/useDocuments'
import { ActivityTimeline } from './ActivityTimeline'
import { ElapsedTimer } from './ElapsedTimer'
import { ProgressBar } from './ProgressBar'
import { StageStepper } from './StageStepper'
import { StatusBadge } from './StatusBadge'

interface Props {
  documentId: string | null
}

function confidenceFromRaw(raw: unknown): string | null {
  if (!raw || typeof raw !== 'object') return null
  const final = (raw as { final?: { confidence?: string } }).final
  return final?.confidence ?? null
}

export function DocumentDetailPanel({ documentId }: Props) {
  const { data, isLoading, error } = useDocument(documentId)
  const update = useUpdateDocument(documentId ?? '')
  const comment = useAddComment(documentId ?? '')
  const retry = useRetryDocument()

  const [projectId, setProjectId] = useState('')
  const [projectName, setProjectName] = useState('')
  const [commentBody, setCommentBody] = useState('')

  useEffect(() => {
    if (!data) return
    setProjectId(data.project_id ?? '')
    setProjectName(data.project_name ?? '')
  }, [data])

  if (!documentId) {
    return (
      <div className="state-block empty-state">
        <p>No document selected</p>
        <p className="muted">Choose a row to view extraction results, edit fields, and add comments.</p>
      </div>
    )
  }
  if (isLoading) return <p className="muted">Loading detail…</p>
  if (error || !data) return <p className="error">{(error as Error)?.message ?? 'Not found'}</p>

  async function onSave(e: FormEvent) {
    e.preventDefault()
    try {
      await update.mutateAsync({
        project_id: projectId || null,
        project_name: projectName || null,
      })
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Save failed')
    }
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

  const indeterminate = data.status === 'pending' && (data.progress_pct ?? 0) === 0
  const confidence = confidenceFromRaw(data.raw_gemini_output)
  const meta = data.progress_meta
  const showProgress = data.status === 'pending' || data.status === 'processing' || data.status === 'error'

  return (
    <section className="detail-panel">
      <header>
        <h2>{data.original_filename}</h2>
        <StatusBadge status={data.status} />
      </header>

      {showProgress && (
        <div className="progress-hero">
          <StageStepper stage={data.progress_stage} status={data.status} />
          <ProgressBar
            value={data.progress_pct ?? 0}
            indeterminate={indeterminate}
            label={stageLabel(data.progress_stage, data.progress_message)}
          />
          <div className="progress-hero-meta">
            <ElapsedTimer
              status={data.status}
              startedAt={data.processing_started_at}
              completedAt={data.processing_completed_at}
              createdAt={data.created_at}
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

      {data.status === 'completed' && (
        <div className="progress-hero progress-hero-done">
          <StageStepper stage="completed" status="completed" />
          <div className="progress-hero-meta">
            <ElapsedTimer
              status={data.status}
              startedAt={data.processing_started_at}
              completedAt={data.processing_completed_at}
              createdAt={data.created_at}
            />
            {confidence && <span className="meta-chip">Confidence: {confidence}</span>}
            {meta?.path && <span className="meta-chip">{String(meta.path)}</span>}
          </div>
        </div>
      )}

      {data.status === 'error' && (
        <div className="error-box">
          <p>{data.error_message ?? 'Processing failed'}</p>
          <button
            type="button"
            onClick={() => {
              void retry.mutateAsync(data.id).catch((err: unknown) => {
                alert(err instanceof Error ? err.message : 'Retry failed')
              })
            }}
            disabled={retry.isPending}
          >
            Retry
          </button>
        </div>
      )}

      <form className={`field-form ${data.status === 'completed' ? 'fields-highlight' : ''}`} onSubmit={onSave}>
        <label>
          Project ID
          <input value={projectId} onChange={(e) => setProjectId(e.target.value)} />
        </label>
        <label>
          Project Name
          <input value={projectName} onChange={(e) => setProjectName(e.target.value)} />
        </label>
        <button type="submit" disabled={update.isPending}>
          {update.isPending ? 'Saving…' : 'Save fields'}
        </button>
      </form>

      <p>
        <button
          type="button"
          className="linkish"
          onClick={() => {
            void getFileUrl(data.id)
              .then(({ url }) => window.open(url, '_blank', 'noopener,noreferrer'))
              .catch((err: unknown) => alert(err instanceof Error ? err.message : 'Preview failed'))
          }}
        >
          Open PDF
        </button>
      </p>

      <ActivityTimeline
        liveMessage={
          data.status === 'processing' || data.status === 'pending'
            ? stageLabel(data.progress_stage, data.progress_message)
            : null
        }
        rawOutput={data.raw_gemini_output}
      />

      <div className="comments">
        <h3>Comments</h3>
        <ul>
          {data.comments.map((c) => (
            <li key={c.id}>
              <span className="muted">{new Date(c.created_at).toLocaleString()}</span>
              <p>{c.body}</p>
            </li>
          ))}
          {!data.comments.length && <li className="muted">No comments yet.</li>}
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
