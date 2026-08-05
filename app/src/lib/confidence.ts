/** Extract agent confidence from raw Gemini/OpenAI payload. */

export type ExtractionConfidence = 'high' | 'low'

export function confidenceFromRaw(raw: unknown): ExtractionConfidence | null {
  if (!raw || typeof raw !== 'object') return null
  const final = (raw as { final?: { confidence?: string } }).final
  const value = final?.confidence?.toLowerCase()
  if (value === 'high' || value === 'low') return value
  return null
}

export function normalizeConfidence(
  value: string | null | undefined,
): ExtractionConfidence | null {
  if (!value) return null
  const v = value.toLowerCase()
  if (v === 'high' || v === 'low') return v
  return null
}
