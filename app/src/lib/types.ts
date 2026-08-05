export type DocumentStatus = 'pending' | 'processing' | 'completed' | 'error'

export type ProgressStage =
  | 'queued'
  | 'downloading'
  | 'extracting_text'
  | 'choosing_path'
  | 'searching'
  | 'submitting'
  | 'uploading_to_gemini'
  | 'waiting_gemini'
  | 'analyzing'
  | 'saving'
  | 'completed'
  | 'error'
  | string

export interface ProgressMeta {
  tool_calls?: number
  max_tool_calls?: number
  pages?: number
  path?: 'agentic' | 'file_api_fallback' | 'openai' | string
  chars?: number
  [key: string]: unknown
}

export type ExtractionConfidence = 'high' | 'low'

export interface Document {
  id: string
  original_filename: string
  status: DocumentStatus
  project_id: string | null
  project_name: string | null
  error_message: string | null
  created_at: string
  updated_at: string
  processing_started_at?: string | null
  processing_completed_at?: string | null
  progress_pct: number
  progress_stage: ProgressStage | null
  progress_message: string | null
  progress_meta?: ProgressMeta | null
  /** From raw_gemini_output.final.confidence when present. */
  extraction_confidence?: ExtractionConfidence | string | null
}

export interface PipelineStats {
  total: number
  pending: number
  processing: number
  completed: number
  error: number
  success_rate: number | null
  avg_processing_ms: number | null
  by_path: {
    agentic: number
    file_api_fallback: number
    openai: number
    other: number
  }
}

export interface Comment {
  id: string
  document_id: string
  body: string
  created_at: string
}

export interface DocumentDetail extends Document {
  storage_bucket: string
  storage_path: string
  raw_gemini_output?: unknown
  comments: Comment[]
}

export interface DocumentUpdate {
  project_id?: string | null
  project_name?: string | null
}

export interface UploadResponse {
  documents: Document[]
}

export interface DocumentEvent {
  id: string
  op?: string
  status?: DocumentStatus
  progress_pct?: number
  progress_stage?: ProgressStage | null
  progress_message?: string | null
}

export type LiveConnectionState = 'connecting' | 'connected' | 'reconnecting' | 'polling'
