import { describe, expect, it } from 'vitest'
import {
  displayProgress,
  formatDuration,
  stageLabel,
  stepperIndex,
  STEPPER_STEPS,
} from './progressCopy'

describe('stageLabel', () => {
  it('prefers explicit fallback message', () => {
    expect(stageLabel('searching', 'Custom')).toBe('Custom')
  })

  it('maps known stages and falls back to raw stage', () => {
    expect(stageLabel('downloading')).toBe('Downloading PDF')
    expect(stageLabel('mystery_stage')).toBe('mystery_stage')
    expect(stageLabel(null)).toBe('Waiting…')
  })
})

describe('displayProgress', () => {
  it('forces completed terminal state', () => {
    expect(
      displayProgress({
        status: 'completed',
        progress_pct: 40,
        progress_stage: 'searching',
        progress_message: 'stale',
      }),
    ).toEqual({
      pct: 100,
      stage: 'completed',
      message: 'Complete',
      indeterminate: false,
    })
  })

  it('marks pending zero-progress as indeterminate', () => {
    const result = displayProgress({
      status: 'pending',
      progress_pct: 0,
      progress_stage: 'queued',
    })
    expect(result.indeterminate).toBe(true)
    expect(result.pct).toBe(0)
  })

  it('clamps error progress and keeps stage', () => {
    const result = displayProgress({
      status: 'error',
      progress_pct: 150,
      progress_stage: 'analyzing',
      progress_message: null,
    })
    expect(result.pct).toBe(100)
    expect(result.stage).toBe('analyzing')
    expect(result.indeterminate).toBe(false)
  })
})

describe('stepperIndex', () => {
  it('maps analyze-stage tools to Analyze step', () => {
    const analyzeIdx = STEPPER_STEPS.findIndex((s) => s.key === 'analyze')
    expect(stepperIndex('searching', 'processing')).toBe(analyzeIdx)
    expect(stepperIndex('uploading_to_gemini', 'processing')).toBe(analyzeIdx)
  })

  it('pins completed and queued ends', () => {
    expect(stepperIndex('completed', 'completed')).toBe(STEPPER_STEPS.length - 1)
    expect(stepperIndex('queued', 'pending')).toBe(0)
  })
})

describe('STEPPER_STEPS labels', () => {
  it('labels the final milestone Complete', () => {
    expect(STEPPER_STEPS.at(-1)?.label).toBe('Complete')
  })
})

describe('formatDuration', () => {
  it('formats seconds and minutes', () => {
    expect(formatDuration(4500)).toBe('4s')
    expect(formatDuration(65_000)).toBe('1m 05s')
    expect(formatDuration(-10)).toBe('0s')
  })
})
