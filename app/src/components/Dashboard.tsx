import { useState } from 'react'
import { useDocumentEvents } from '../hooks/useDocumentEvents'
import { useDocuments } from '../hooks/useDocuments'
import { BatchPulse } from './BatchPulse'
import { DocumentDetailPanel } from './DocumentDetailPanel'
import { DocumentList } from './DocumentList'
import { LiveConnectionChip } from './LiveConnectionChip'
import { StatsPanel } from './StatsPanel'
import { UploadPanel } from './UploadPanel'

export function Dashboard() {
  const { data = [], isLoading, error, isError } = useDocuments()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const { connectionState } = useDocumentEvents(true)

  return (
    <div className="dashboard">
      <header className="app-header">
        <div className="app-header-row">
          <h1>Mercura Spec Extractor</h1>
          <LiveConnectionChip state={connectionState} />
        </div>
        <p>Upload construction PDFs, extract project metadata with Gemini, review and correct results.</p>
      </header>

      <BatchPulse documents={data} />
      <UploadPanel />
      <StatsPanel />

      {error && <p className="error">{(error as Error).message}</p>}

      <div className="workspace">
        <section className="doc-list">
          <DocumentList
            documents={data}
            selectedId={selectedId}
            onSelect={setSelectedId}
            isLoading={isLoading}
            isError={isError}
          />
        </section>
        <DocumentDetailPanel documentId={selectedId} />
      </div>
    </div>
  )
}
