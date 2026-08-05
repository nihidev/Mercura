import { useRef, useState } from 'react'
import { useUploadDocuments } from '../hooks/useDocuments'
import { ProgressBar } from './ProgressBar'

// Keep in sync with server MAX_UPLOAD_SIZE_BYTES (default 100 MiB).
const MAX_UPLOAD_BYTES =
  Number(import.meta.env.VITE_MAX_UPLOAD_SIZE_BYTES) || 104_857_600

function isPdfFile(file: File): boolean {
  return file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')
}

export function UploadPanel() {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragOver, setDragOver] = useState(false)
  const [clientError, setClientError] = useState<string | null>(null)
  const [uploadPct, setUploadPct] = useState<number | null>(null)
  const upload = useUploadDocuments()

  async function handleFiles(fileList: FileList | null) {
    if (!fileList?.length) return
    setClientError(null)
    setUploadPct(0)

    const all = Array.from(fileList)
    const rejectedType = all.filter((f) => !isPdfFile(f))
    const rejectedSize = all.filter((f) => isPdfFile(f) && f.size > MAX_UPLOAD_BYTES)
    const rejectedEmpty = all.filter((f) => isPdfFile(f) && f.size === 0)
    const files = all.filter((f) => isPdfFile(f) && f.size > 0 && f.size <= MAX_UPLOAD_BYTES)

    const messages: string[] = []
    if (rejectedType.length) {
      messages.push(`Not PDF: ${rejectedType.map((f) => f.name).join(', ')}`)
    }
    if (rejectedEmpty.length) {
      messages.push(`Empty: ${rejectedEmpty.map((f) => f.name).join(', ')}`)
    }
    if (rejectedSize.length) {
      messages.push(`Over 100MB: ${rejectedSize.map((f) => f.name).join(', ')}`)
    }
    if (messages.length) setClientError(messages.join(' · '))
    if (!files.length) {
      setUploadPct(null)
      return
    }

    try {
      await upload.mutateAsync({
        files,
        onProgress: (loaded, total) => {
          setUploadPct(total > 0 ? Math.round((loaded / total) * 100) : 0)
        },
      })
      setUploadPct(100)
      window.setTimeout(() => setUploadPct(null), 800)
    } catch (err) {
      setClientError(err instanceof Error ? err.message : 'Upload failed')
      setUploadPct(null)
    }
  }

  return (
    <section
      className={`upload-panel ${dragOver ? 'drag-over' : ''}`}
      onDragOver={(e) => {
        e.preventDefault()
        setDragOver(true)
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        setDragOver(false)
        void handleFiles(e.dataTransfer.files)
      }}
    >
      <div className="upload-copy">
        <h2>Upload specification PDFs</h2>
        <p>Drop one or more PDFs, or choose files. Processing runs in the background.</p>
        {clientError && <p className="error upload-error">{clientError}</p>}
        {uploadPct != null && (
          <div className="upload-progress">
            <ProgressBar
              value={uploadPct}
              label={uploadPct < 100 ? 'Uploading files…' : 'Upload complete — queued for extraction'}
            />
          </div>
        )}
        {upload.isPending && uploadPct == null && (
          <p className="muted">Uploading — you can keep using the app…</p>
        )}
      </div>
      <div className="upload-actions">
        <button type="button" onClick={() => inputRef.current?.click()} disabled={upload.isPending}>
          {upload.isPending ? 'Uploading…' : 'Choose PDFs'}
        </button>
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          hidden
          onChange={(e) => {
            void handleFiles(e.target.files)
            e.target.value = ''
          }}
        />
      </div>
    </section>
  )
}
