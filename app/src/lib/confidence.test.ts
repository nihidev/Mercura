import { describe, expect, it } from 'vitest'
import { confidenceFromRaw, normalizeConfidence } from './confidence'

describe('confidenceFromRaw', () => {
  it('reads final.confidence', () => {
    expect(confidenceFromRaw({ final: { confidence: 'low' } })).toBe('low')
    expect(confidenceFromRaw({ final: { confidence: 'HIGH' } })).toBe('high')
  })

  it('returns null when missing', () => {
    expect(confidenceFromRaw(null)).toBeNull()
    expect(confidenceFromRaw({ path: 'agentic' })).toBeNull()
  })
})

describe('normalizeConfidence', () => {
  it('normalizes list field values', () => {
    expect(normalizeConfidence('low')).toBe('low')
    expect(normalizeConfidence('maybe')).toBeNull()
  })
})
