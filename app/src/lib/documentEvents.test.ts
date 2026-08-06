import { describe, expect, it } from 'vitest'
import { patchDocumentFields } from './documentEvents'
import type { Document, DocumentEvent } from './types'

function doc(overrides: Partial<Document> = {}): Document {
  return {
    id: 'doc-1',
    original_filename: 'spec.pdf',
    status: 'processing',
    project_id: null,
    project_name: null,
    error_message: null,
    created_at: '2026-08-06T00:00:00Z',
    updated_at: '2026-08-06T00:00:00Z',
    progress_pct: 5,
    progress_stage: 'downloading',
    progress_message: 'Downloading PDF',
    ...overrides,
  }
}

describe('patchDocumentFields', () => {
  it('applies forward progress while processing', () => {
    const next = patchDocumentFields(doc(), {
      id: 'doc-1',
      status: 'processing',
      progress_pct: 40,
      progress_stage: 'analyzing',
      progress_message: 'Analyzing document',
    })
    expect(next.progress_pct).toBe(40)
    expect(next.progress_stage).toBe('analyzing')
  })

  it('ignores out-of-order progress regressions', () => {
    const current = doc({
      progress_pct: 70,
      progress_stage: 'analyzing',
      progress_message: 'Analyzing document',
    })
    const next = patchDocumentFields(current, {
      id: 'doc-1',
      status: 'processing',
      progress_pct: 5,
      progress_stage: 'downloading',
      progress_message: 'Downloading PDF',
    })
    expect(next).toBe(current)
  })

  it('never regresses completed back to downloading', () => {
    const completed = doc({
      status: 'completed',
      progress_pct: 100,
      progress_stage: 'completed',
      progress_message: 'Complete',
      project_name: 'Kunsthalle',
    })
    const next = patchDocumentFields(completed, {
      id: 'doc-1',
      status: 'processing',
      progress_pct: 5,
      progress_stage: 'downloading',
      progress_message: 'Downloading PDF',
    } satisfies DocumentEvent)
    expect(next.status).toBe('completed')
    expect(next.progress_stage).toBe('completed')
    expect(next.progress_message).toBe('Complete')
  })

  it('ignores progress-only events after completion', () => {
    const completed = doc({
      status: 'completed',
      progress_pct: 100,
      progress_stage: 'completed',
      progress_message: 'Complete',
    })
    const next = patchDocumentFields(completed, {
      id: 'doc-1',
      progress_pct: 12,
      progress_stage: 'downloading',
      progress_message: 'Downloading PDF',
    })
    expect(next).toBe(completed)
  })

  it('still accepts a real completed event', () => {
    const processing = doc({ progress_pct: 90, progress_stage: 'saving' })
    const next = patchDocumentFields(processing, {
      id: 'doc-1',
      status: 'completed',
      progress_pct: 100,
      progress_stage: 'completed',
      progress_message: 'Complete',
    })
    expect(next.status).toBe('completed')
    expect(next.progress_pct).toBe(100)
  })
})
