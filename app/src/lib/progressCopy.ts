import type { ProgressStage } from './types'

export const STAGE_LABELS: Record<string, string> = {
  queued: 'Waiting in queue',
  downloading: 'Downloading PDF',
  extracting_text: 'Reading PDF text',
  choosing_path: 'Choosing extraction path',
  searching: 'Searching for project metadata',
  submitting: 'Finalizing extraction',
  uploading_to_gemini: 'Uploading scan to Gemini',
  waiting_gemini: 'Gemini preparing file',
  analyzing: 'Analyzing document',
  saving: 'Saving results',
  completed: 'Complete',
  error: 'Failed',
}

/** Coarse milestone steps shown in the StageStepper. */
export const STEPPER_STEPS: { key: string; label: string; stages: ProgressStage[] }[] = [
  { key: 'queued', label: 'Queued', stages: ['queued'] },
  { key: 'download', label: 'Download', stages: ['downloading'] },
  {
    key: 'extract',
    label: 'Extract',
    stages: ['extracting_text', 'choosing_path'],
  },
  {
    key: 'analyze',
    label: 'Analyze',
    stages: [
      'searching',
      'submitting',
      'uploading_to_gemini',
      'waiting_gemini',
      'analyzing',
    ],
  },
  { key: 'save', label: 'Save', stages: ['saving'] },
  { key: 'done', label: 'Complete', stages: ['completed'] },
]

export function stageLabel(stage: string | null | undefined, fallback?: string | null): string {
  if (fallback) return fallback
  if (!stage) return 'Waiting…'
  return STAGE_LABELS[stage] ?? stage
}

/** Prefer terminal status over stale progress columns (e.g. completed before progress backfill). */
export function displayProgress(doc: {
  status: string
  progress_pct?: number | null
  progress_stage?: string | null
  progress_message?: string | null
}): { pct: number; stage: string | null; message: string; indeterminate: boolean } {
  if (doc.status === 'completed') {
    return {
      pct: 100,
      stage: 'completed',
      message: STAGE_LABELS.completed,
      indeterminate: false,
    }
  }
  if (doc.status === 'error') {
    return {
      pct: Math.max(0, Math.min(100, doc.progress_pct ?? 0)),
      stage: doc.progress_stage ?? 'error',
      message: stageLabel(doc.progress_stage, doc.progress_message) || STAGE_LABELS.error,
      indeterminate: false,
    }
  }
  const pct = Math.max(0, Math.min(100, doc.progress_pct ?? 0))
  const indeterminate = doc.status === 'pending' && pct === 0
  return {
    pct,
    stage: doc.progress_stage ?? null,
    message: stageLabel(doc.progress_stage, doc.progress_message),
    indeterminate,
  }
}

export function stepperIndex(stage: string | null | undefined, status: string): number {
  if (status === 'completed' || stage === 'completed') return STEPPER_STEPS.length - 1
  if (status === 'error' || stage === 'error') {
    // Highlight last known non-terminal step if possible
    for (let i = STEPPER_STEPS.length - 2; i >= 0; i--) {
      if (STEPPER_STEPS[i].stages.includes(stage ?? '')) return i
    }
    return 0
  }
  if (!stage || stage === 'queued') return 0
  const idx = STEPPER_STEPS.findIndex((s) => s.stages.includes(stage))
  return idx >= 0 ? idx : 0
}

export function formatDuration(ms: number): string {
  if (ms < 0) ms = 0
  const totalSec = Math.floor(ms / 1000)
  const m = Math.floor(totalSec / 60)
  const s = totalSec % 60
  if (m <= 0) return `${s}s`
  return `${m}m ${s.toString().padStart(2, '0')}s`
}
