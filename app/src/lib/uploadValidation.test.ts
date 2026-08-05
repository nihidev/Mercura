import { describe, expect, it } from 'vitest'
import { filterUploadFiles, isPdfFile } from './uploadValidation'

function file(name: string, size: number, type = 'application/pdf'): File {
  const blob = new Blob([new Uint8Array(Math.min(size, 8) || 1)])
  const f = new File([blob], name, { type })
  Object.defineProperty(f, 'size', { value: size })
  return f
}

describe('isPdfFile', () => {
  it('accepts pdf mime or extension', () => {
    expect(isPdfFile(file('a.pdf', 10))).toBe(true)
    expect(isPdfFile(file('a.PDF', 10, ''))).toBe(true)
    expect(isPdfFile(file('a.txt', 10, 'text/plain'))).toBe(false)
  })
})

describe('filterUploadFiles', () => {
  it('rejects non-pdf, empty, and oversize files', () => {
    const max = 1000
    const ok = file('ok.pdf', 50)
    const { accepted, errors } = filterUploadFiles(
      [file('note.txt', 10, 'text/plain'), file('empty.pdf', 0), file('big.pdf', 2000), ok],
      max,
    )
    expect(accepted).toEqual([ok])
    expect(errors).toHaveLength(3)
    expect(errors[0]).toContain('Not PDF')
    expect(errors[1]).toContain('Empty')
    expect(errors[2]).toContain('Over 100MB')
  })

  it('returns no errors when all files are valid', () => {
    const { accepted, errors } = filterUploadFiles([file('a.pdf', 10), file('b.pdf', 20)])
    expect(accepted).toHaveLength(2)
    expect(errors).toHaveLength(0)
  })
})
