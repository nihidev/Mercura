import type { Comment, Document, DocumentDetail, DocumentUpdate, PipelineStats, UploadResponse } from './types'

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init)
  if (!res.ok) {
    let detail: unknown = res.statusText
    try {
      const body = await res.json()
      detail = body.detail ?? body
    } catch {
      /* ignore */
    }
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export async function listDocuments(): Promise<Document[]> {
  return request<Document[]>('/api/documents')
}

export async function getDocument(id: string): Promise<DocumentDetail> {
  return request<DocumentDetail>(`/api/documents/${id}`)
}

export async function uploadDocuments(
  files: File[],
  onProgress?: (loaded: number, total: number) => void,
): Promise<UploadResponse> {
  const form = new FormData()
  for (const file of files) form.append('files', file)

  if (!onProgress) {
    return request<UploadResponse>('/api/documents', { method: 'POST', body: form })
  }

  return new Promise<UploadResponse>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${API_BASE}/api/documents`)
    xhr.responseType = 'json'
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded, e.total)
    }
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(xhr.response as UploadResponse)
        return
      }
      const detail =
        (xhr.response && (xhr.response.detail ?? xhr.response)) || xhr.statusText
      reject(new Error(typeof detail === 'string' ? detail : JSON.stringify(detail)))
    }
    xhr.onerror = () => reject(new Error('Upload network error'))
    xhr.send(form)
  })
}

export async function updateDocument(id: string, patch: DocumentUpdate): Promise<Document> {
  return request<Document>(`/api/documents/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
  })
}

export async function deleteDocument(id: string): Promise<void> {
  await request<void>(`/api/documents/${id}`, { method: 'DELETE' })
}

export async function deleteDocuments(ids: string[]): Promise<{ deleted: string[]; failed: string[] }> {
  const unique = [...new Set(ids)]
  const results = await Promise.allSettled(unique.map((id) => deleteDocument(id)))
  const deleted: string[] = []
  const failed: string[] = []
  results.forEach((result, i) => {
    const id = unique[i]!
    if (result.status === 'fulfilled') deleted.push(id)
    else failed.push(id)
  })
  return { deleted, failed }
}

export async function addComment(id: string, body: string): Promise<Comment> {
  return request<Comment>(`/api/documents/${id}/comments`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ body }),
  })
}

export async function retryDocument(id: string): Promise<Document> {
  return request<Document>(`/api/documents/${id}/retry`, { method: 'POST' })
}

export async function getFileUrl(id: string): Promise<{ url: string; expires_in_seconds: number }> {
  return request(`/api/documents/${id}/file`)
}

export function eventsUrl(): string {
  return `${API_BASE}/api/events/stream`
}

export async function getPipelineStats(): Promise<PipelineStats> {
  return request<PipelineStats>('/api/stats')
}
