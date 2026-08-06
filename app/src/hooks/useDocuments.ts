import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  addComment,
  deleteDocument,
  deleteDocuments,
  getDocument,
  getPipelineStats,
  listDocuments,
  retryDocument,
  updateDocument,
  uploadDocuments,
} from '../lib/apiClient'
import type { Document, DocumentDetail, DocumentUpdate } from '../lib/types'

export function useDocuments() {
  return useQuery({
    queryKey: ['documents'],
    queryFn: listDocuments,
  })
}

export function usePipelineStats() {
  return useQuery({
    queryKey: ['stats'],
    queryFn: getPipelineStats,
    staleTime: 5_000,
  })
}

export function useDocument(id: string | null) {
  const qc = useQueryClient()
  return useQuery({
    // Separate key from ['documents'] so list invalidation does not cancel detail fetches.
    queryKey: ['document', id],
    queryFn: () => getDocument(id!),
    enabled: Boolean(id),
    placeholderData: () => {
      if (!id) return undefined
      const list = qc.getQueryData<Document[]>(['documents'])
      const row = list?.find((d) => d.id === id)
      if (!row) return undefined
      return {
        ...row,
        storage_bucket: '',
        storage_path: '',
        comments: [],
      } satisfies DocumentDetail
    },
  })
}

export function useUploadDocuments() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      files,
      onProgress,
    }: {
      files: File[]
      onProgress?: (loaded: number, total: number) => void
    }) => uploadDocuments(files, onProgress),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['documents'], exact: true })
      void qc.invalidateQueries({ queryKey: ['stats'] })
    },
  })
}

export function useUpdateDocument(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (patch: DocumentUpdate) => updateDocument(id, patch),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['documents'], exact: true })
      void qc.invalidateQueries({ queryKey: ['document', id] })
      void qc.invalidateQueries({ queryKey: ['stats'] })
    },
  })
}

export function useAddComment(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: string) => addComment(id, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['document', id] })
    },
  })
}

export function useRetryDocument() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => retryDocument(id),
    onSuccess: (_data, id) => {
      void qc.invalidateQueries({ queryKey: ['documents'], exact: true })
      void qc.invalidateQueries({ queryKey: ['document', id] })
      void qc.invalidateQueries({ queryKey: ['stats'] })
    },
  })
}

export function useDeleteDocument() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => deleteDocument(id),
    onSuccess: (_data, id) => {
      qc.setQueryData<Document[]>(['documents'], (old) => old?.filter((d) => d.id !== id))
      qc.removeQueries({ queryKey: ['document', id] })
      void qc.invalidateQueries({ queryKey: ['documents'], exact: true })
      void qc.invalidateQueries({ queryKey: ['stats'] })
    },
  })
}

export function useDeleteDocuments() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (ids: string[]) => deleteDocuments(ids),
    onSuccess: ({ deleted }) => {
      if (!deleted.length) return
      const gone = new Set(deleted)
      qc.setQueryData<Document[]>(['documents'], (old) => old?.filter((d) => !gone.has(d.id)))
      for (const id of deleted) {
        qc.removeQueries({ queryKey: ['document', id] })
      }
      void qc.invalidateQueries({ queryKey: ['documents'], exact: true })
      void qc.invalidateQueries({ queryKey: ['stats'] })
    },
  })
}
