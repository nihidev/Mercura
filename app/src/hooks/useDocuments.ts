import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  addComment,
  getDocument,
  listDocuments,
  retryDocument,
  updateDocument,
  uploadDocuments,
} from '../lib/apiClient'
import type { DocumentUpdate } from '../lib/types'

export function useDocuments() {
  return useQuery({
    queryKey: ['documents'],
    queryFn: listDocuments,
  })
}

export function useDocument(id: string | null) {
  return useQuery({
    queryKey: ['documents', id],
    queryFn: () => getDocument(id!),
    enabled: Boolean(id),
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
      void qc.invalidateQueries({ queryKey: ['documents'] })
    },
  })
}

export function useUpdateDocument(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (patch: DocumentUpdate) => updateDocument(id, patch),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['documents'] })
      void qc.invalidateQueries({ queryKey: ['documents', id] })
    },
  })
}

export function useAddComment(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: string) => addComment(id, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['documents', id] })
    },
  })
}

export function useRetryDocument() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => retryDocument(id),
    onSuccess: (_data, id) => {
      void qc.invalidateQueries({ queryKey: ['documents'] })
      void qc.invalidateQueries({ queryKey: ['documents', id] })
    },
  })
}
