export type DocumentType =
  | "book"
  | "research_paper"
  | "technical_publication"
  | "article"
  | "manual"
  | "report"
  | "dataset"
  | "image_diagram"
  | "other";

export type DocumentStatus =
  | "uploaded"
  | "queued"
  | "processing"
  | "processed"
  | "failed"
  | "archived";

export interface IntegrationStatus {
  database_configured: boolean;
  storage_configured: boolean;
  ai_provider_configured: boolean;
  embedding_provider_configured: boolean;
  docling_pipeline_enabled: boolean;
  supabase_project_ref: string | null;
  storage_bucket: string;
  max_upload_size_mb: number;
  allowed_upload_extensions: string[];
}

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
}

export interface SystemInfoResponse {
  service: string;
  version: string;
  environment: string;
  api_prefix: string;
  integrations: IntegrationStatus;
}

export interface TestConnectionResponse {
  connected: boolean;
  message: string;
  service: string;
  version: string;
  environment: string;
  timestamp: string;
  integrations: IntegrationStatus;
}

export interface LiveCheckResult {
  configured: boolean;
  connected: boolean;
  message: string;
}

export interface IntegrationCheckResponse {
  checked_at: string;
  database: LiveCheckResult;
  storage: LiveCheckResult;
}

export interface SourceDocument {
  id: string;
  title: string;
  author: string | null;
  publisher: string | null;
  publication_year: number | null;
  edition: string | null;
  document_type: DocumentType;
  language: string;
  description: string | null;
  file_name: string;
  mime_type: string;
  file_size_bytes: number;
  sha256_hash: string;
  storage_bucket: string;
  storage_path: string;
  page_count: number | null;
  status: DocumentStatus;
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface SourceDocumentListResponse {
  items: SourceDocument[];
  total: number;
  limit: number;
  offset: number;
}

export interface SourceDocumentUpdatePayload {
  title?: string;
  author?: string | null;
  publisher?: string | null;
  publication_year?: number | null;
  edition?: string | null;
  document_type?: DocumentType;
  language?: string;
  description?: string | null;
}

export interface SignedDownloadUrlResponse {
  document_id: string;
  file_name: string;
  download_url: string;
  expires_in_seconds: number;
}

export interface SignedUploadUrlPayload {
  file_name: string;
  file_size_bytes: number;
  mime_type?: string | null;
  sha256_hash: string;
}

export interface SignedUploadUrlResponse {
  document_id: string;
  storage_bucket: string;
  storage_path: string;
  upload_url: string;
  mime_type: string;
  file_name: string;
}

export interface RegisterUploadedDocumentPayload {
  document_id: string;
  storage_path: string;
  file_name: string;
  file_size_bytes: number;
  mime_type?: string | null;
  sha256_hash: string;
  title: string;
  document_type: DocumentType;
  author?: string | null;
  publisher?: string | null;
  publication_year?: number | null;
  edition?: string | null;
  language: string;
  description?: string | null;
}

export interface ApiErrorBody {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
  };
  request_id?: string;
}

export const DOCUMENT_TYPE_LABELS: Record<DocumentType, string> = {
  book: "Book",
  research_paper: "Research Paper",
  technical_publication: "Technical Publication",
  article: "Article",
  manual: "Manual / Guide",
  report: "Report",
  dataset: "Dataset / Table",
  image_diagram: "Image / Diagram",
  other: "Other",
};

export type JobStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export type LogLevel = "DEBUG" | "INFO" | "WARNING" | "ERROR";
export type RecordType = "chunk" | "table" | "figure_caption" | "fact";
export type ReviewStatus = "pending" | "approved" | "rejected" | "needs_edit";

export interface ProcessingJob {
  id: string;
  source_document_id: string;
  job_status: JobStatus;
  current_stage: string;
  attempt_count: number;
  progress_percent: number;
  pipeline_version: string | null;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  source_title: string | null;
  source_file_name: string | null;
  source_document_type: string | null;
}

export interface ProcessingJobLog {
  id: number;
  processing_job_id: string;
  stage: string;
  level: LogLevel;
  message: string;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface ProcessingJobDetail extends ProcessingJob {
  logs: ProcessingJobLog[];
}

export interface ProcessingJobListResponse {
  items: ProcessingJob[];
  total: number;
  limit: number;
  offset: number;
}

export interface KnowledgeRecord {
  id: string;
  source_document_id: string;
  processing_job_id: string | null;
  record_type: RecordType;
  title: string | null;
  content: string;
  structured_json: {
    headers?: string[];
    rows?: string[][];
    row_count?: number;
  } | null;
  page_start: number | null;
  page_end: number | null;
  section_heading: string | null;
  bounding_box_json: Record<string, unknown> | null;
  review_status: ReviewStatus;
  version: number;
  created_at: string;
  updated_at: string;
  source_title: string | null;
  source_file_name: string | null;
  source_document_type: string | null;
}

export interface KnowledgeRecordListResponse {
  items: KnowledgeRecord[];
  total: number;
  limit: number;
  offset: number;
}

export const RECORD_TYPE_LABELS: Record<RecordType, string> = {
  chunk: "Text Chunk",
  table: "Table",
  figure_caption: "Figure Caption",
  fact: "Fact",
};

export const REVIEW_STATUS_LABELS: Record<ReviewStatus, string> = {
  pending: "Pending Review",
  approved: "Approved",
  rejected: "Rejected",
  needs_edit: "Needs Edit",
};

export type ReviewDecision = "approved" | "rejected" | "needs_edit" | "edited";

export interface KnowledgeReview {
  id: string;
  knowledge_record_id: string;
  reviewer_id: string | null;
  decision: ReviewDecision;
  previous_content: string | null;
  updated_content: string | null;
  comments: string | null;
  reviewed_at: string;
}

export interface KnowledgeReviewRequest {
  decision: ReviewDecision;
  updated_title?: string | null;
  updated_content?: string;
  comments?: string | null;
  reviewer_id?: string | null;
}

export interface KnowledgeReviewActionResponse {
  record: KnowledgeRecord;
  review: KnowledgeReview;
}

export interface KnowledgeReviewHistoryResponse {
  knowledge_record_id: string;
  items: KnowledgeReview[];
  total: number;
}

export interface DashboardMetrics {
  source_documents_total: number;
  documents_uploaded: number;
  documents_processing: number;
  documents_processed: number;
  documents_failed: number;
  jobs_queued: number;
  jobs_running: number;
  jobs_completed: number;
  jobs_failed: number;
  knowledge_total: number;
  knowledge_pending: number;
  knowledge_approved: number;
  knowledge_rejected: number;
  knowledge_needs_edit: number;
  reviews_total: number;
}

export const REVIEW_DECISION_LABELS: Record<ReviewDecision, string> = {
  approved: "Approved",
  rejected: "Rejected",
  needs_edit: "Needs Edit",
  edited: "Content Edited",
};

export type RetrievalMode = "auto" | "hybrid" | "vector" | "keyword";
export type MatchMethod = "vector" | "keyword" | "hybrid";
export type TestResponseStatus = "answered" | "partial_evidence" | "retrieval_only" | "insufficient_evidence";

export interface AIStatusResponse {
  llm_configured: boolean;
  llm_provider: string | null;
  llm_model: string | null;
  embedding_configured: boolean;
  embedding_provider: string | null;
  embedding_model: string | null;
  embedding_dimensions: number;
  schema_vector_dimensions: number;
  indexed_embeddings_count: number;
  approved_records_count: number;
  eligible_records_count: number;
  supported_llm_providers: string[];
  supported_embedding_providers: string[];
}

export interface IndexEmbeddingsResponse {
  indexed_count: number;
  skipped_count: number;
  provider: string;
  model: string;
  dimensions: number;
  message?: string | null;
}

export interface RetrievalTestRequest {
  query: string;
  mode: RetrievalMode;
  approved_only: boolean;
  top_k: number;
  generate_answer: boolean;
}

export interface RetrievedChunk {
  knowledge_record_id: string;
  source_document_id: string;
  source_title: string | null;
  source_file_name: string | null;
  record_type: RecordType;
  title: string | null;
  section_heading: string | null;
  content: string;
  supporting_passage?: string | null;
  page_start: number | null;
  page_end: number | null;
  review_status: ReviewStatus;
  match_method: MatchMethod;
  score: number;
  vector_score?: number | null;
  keyword_score?: number | null;
  term_coverage?: number | null;
  used_in_answer?: boolean;
}

export interface RejectedCandidate {
  knowledge_record_id: string;
  source_document_id: string;
  source_title: string | null;
  page_start: number | null;
  page_end: number | null;
  section_heading: string | null;
  preview: string;
  score: number;
  vector_score?: number | null;
  keyword_score?: number | null;
  reason: string;
}

export interface ConceptEvidence {
  concept: string;
  supported: boolean;
  supporting_record_ids: string[];
  missing_note?: string | null;
}

export interface RetrievalTestResponse {
  query: string;
  retrieval_query?: string | null;
  status: TestResponseStatus;
  query_type?: "single" | "comparative" | "compound";
  mode_used: string;
  answer: string | null;
  answer_provider: string | null;
  answer_model: string | null;
  answer_status_note: string | null;
  retrieval_note?: string | null;
  candidate_count?: number;
  concepts_evaluated?: ConceptEvidence[];
  citations: RetrievedChunk[];
  rejected_candidates?: RejectedCandidate[];
  latency_ms: number;
  log_id: string | null;
}

export interface RetrievalTestLogItem {
  id: string;
  query_text: string;
  provider: string | null;
  model_name: string | null;
  retrieved_count: number;
  response_text: string | null;
  latency_ms: number | null;
  created_at: string;
}

export interface RetrievalTestLogListResponse {
  items: RetrievalTestLogItem[];
  total: number;
}
