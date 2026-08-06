import type { Document, DocumentEvent } from './types'

const TERMINAL = new Set(['completed', 'error'])

/**
 * Apply an SSE document patch without regressing terminal status or progress %.
 * Out-of-order NOTIFY (concurrent progress writes) otherwise can show
 * "Downloading" after a job has already completed.
 */
export function patchDocumentFields(doc: Document, event: DocumentEvent): Document {
  if (TERMINAL.has(doc.status)) {
    // Completed/error docs only accept terminal status events — ignore late progress.
    if (event.status == null || !TERMINAL.has(event.status)) {
      return doc
    }
  }

  const incomingStatus = event.status ?? doc.status
  if (
    doc.status === 'processing' &&
    incomingStatus === 'processing' &&
    event.progress_pct != null &&
    event.progress_pct < (doc.progress_pct ?? 0)
  ) {
    return doc
  }

  return {
    ...doc,
    ...(event.status != null ? { status: event.status } : {}),
    ...(event.progress_pct != null ? { progress_pct: event.progress_pct } : {}),
    ...(event.progress_stage !== undefined ? { progress_stage: event.progress_stage } : {}),
    ...(event.progress_message !== undefined
      ? { progress_message: event.progress_message }
      : {}),
  }
}
