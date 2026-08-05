/** Client-side upload filters — keep limits in sync with server MAX_UPLOAD_SIZE_BYTES. */

export const DEFAULT_MAX_UPLOAD_BYTES = 104_857_600 // 100 MiB

export function isPdfFile(file: File): boolean {
  return file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')
}

export function filterUploadFiles(
  files: File[],
  maxBytes: number = DEFAULT_MAX_UPLOAD_BYTES,
): { accepted: File[]; errors: string[] } {
  const rejectedType = files.filter((f) => !isPdfFile(f))
  const rejectedSize = files.filter((f) => isPdfFile(f) && f.size > maxBytes)
  const rejectedEmpty = files.filter((f) => isPdfFile(f) && f.size === 0)
  const accepted = files.filter((f) => isPdfFile(f) && f.size > 0 && f.size <= maxBytes)

  const errors: string[] = []
  if (rejectedType.length) {
    errors.push(`Not PDF: ${rejectedType.map((f) => f.name).join(', ')}`)
  }
  if (rejectedEmpty.length) {
    errors.push(`Empty: ${rejectedEmpty.map((f) => f.name).join(', ')}`)
  }
  if (rejectedSize.length) {
    errors.push(`Over 100MB: ${rejectedSize.map((f) => f.name).join(', ')}`)
  }
  return { accepted, errors }
}
