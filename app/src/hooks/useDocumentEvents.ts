import { useCallback, useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { eventsUrl, listDocuments } from '../lib/apiClient'
import type { Document, DocumentDetail, DocumentEvent, LiveConnectionState } from '../lib/types'

const INVALIDATION_DEBOUNCE_MS = 300
const SSE_FAIL_FALLBACK_MS = 8000
const POLL_INTERVAL_MS = 7000

function patchDocumentFields(doc: Document, event: DocumentEvent): Document {
  return {
    ...doc,
    ...(event.status != null ? { status: event.status } : {}),
    ...(event.progress_pct != null ? { progress_pct: event.progress_pct } : {}),
    ...(event.progress_stage !== undefined ? { progress_stage: event.progress_stage } : {}),
    ...(event.progress_message !== undefined
      ? { progress_message: event.progress_message }
      : {}),
  }
}

export function useDocumentEvents(enabled = true) {
  const qc = useQueryClient()
  const pendingIds = useRef<Set<string>>(new Set())
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const failTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const pollTimer = useRef<ReturnType<typeof setInterval> | null>(null)
  const [connectionState, setConnectionState] = useState<LiveConnectionState>('connecting')

  const stopPolling = useCallback(() => {
    if (pollTimer.current != null) {
      clearInterval(pollTimer.current)
      pollTimer.current = null
    }
  }, [])

  const startPolling = useCallback(() => {
    if (pollTimer.current != null) return
    setConnectionState('polling')
    pollTimer.current = setInterval(() => {
      void qc.invalidateQueries({ queryKey: ['documents'], exact: true })
    }, POLL_INTERVAL_MS)
  }, [qc])

  useEffect(() => {
    if (!enabled) return

    function flush() {
      timer.current = null
      const ids = [...pendingIds.current]
      pendingIds.current.clear()
      void qc.invalidateQueries({ queryKey: ['documents'], exact: true })
      for (const id of ids) {
        void qc.invalidateQueries({ queryKey: ['document', id] })
      }
      void qc.invalidateQueries({ queryKey: ['stats'] })
    }

    function scheduleInvalidation(id?: string) {
      if (id) pendingIds.current.add(id)
      if (timer.current != null) return
      timer.current = setTimeout(flush, INVALIDATION_DEBOUNCE_MS)
    }

    function applyOptimisticPatch(event: DocumentEvent) {
      if (!event.id) return
      qc.setQueryData<Document[]>(['documents'], (old) => {
        if (!old) return old
        return old.map((doc) => (doc.id === event.id ? patchDocumentFields(doc, event) : doc))
      })
      qc.setQueryData<DocumentDetail>(['document', event.id], (old) => {
        if (!old) return old
        return patchDocumentFields(old, event) as DocumentDetail
      })
    }

    const source = new EventSource(eventsUrl())

    source.onopen = () => {
      setConnectionState('connected')
      stopPolling()
      if (failTimer.current != null) {
        clearTimeout(failTimer.current)
        failTimer.current = null
      }
      void qc.invalidateQueries({ queryKey: ['documents'], exact: true })
    }

    source.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data) as DocumentEvent
        applyOptimisticPatch(data)
        scheduleInvalidation(data.id)
      } catch {
        scheduleInvalidation()
      }
    }

    source.onerror = () => {
      setConnectionState((prev) => (prev === 'polling' ? prev : 'reconnecting'))
      if (failTimer.current == null) {
        failTimer.current = setTimeout(() => {
          failTimer.current = null
          void listDocuments()
            .then((docs) => {
              const active = docs.some(
                (d) => d.status === 'pending' || d.status === 'processing',
              )
              if (active || source.readyState !== EventSource.OPEN) {
                startPolling()
              }
            })
            .catch(() => startPolling())
        }, SSE_FAIL_FALLBACK_MS)
      }
    }

    return () => {
      source.close()
      stopPolling()
      if (timer.current != null) {
        clearTimeout(timer.current)
        timer.current = null
      }
      if (failTimer.current != null) {
        clearTimeout(failTimer.current)
        failTimer.current = null
      }
    }
  }, [enabled, qc, startPolling, stopPolling])

  return { connectionState }
}
