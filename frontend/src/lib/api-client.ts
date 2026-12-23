import type {
  AIStatusResponse,
  ApiErrorBody,
  DashboardMetrics,
  HealthResponse,
  IndexEmbeddingsResponse,
  IntegrationCheckResponse,
  KnowledgeRecordListResponse,
  KnowledgeReviewActionResponse,
  KnowledgeReviewHistoryResponse,
  KnowledgeReviewRequest,
  ProcessingJob,
  ProcessingJobDetail,
  ProcessingJobListResponse,
  RegisterUploadedDocumentPayload,
  RetrievalTestLogListResponse,
  RetrievalTestRequest,
  RetrievalTestResponse,
  SignedDownloadUrlResponse,
  SignedUploadUrlPayload,
  SignedUploadUrlResponse,
  SourceDocument,
  SourceDocumentListResponse,
  SourceDocumentUpdatePayload,
  SystemInfoResponse,
  TestConnectionResponse,
} from "@/types/api";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/$/, "");

const SESSION_TOKEN_KEY = "agri_ai_session_token";
type UnauthorizedListener = () => void;
const unauthorizedListeners = new Set<UnauthorizedListener>();

export function getStoredSessionToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(SESSION_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setStoredSessionToken(token: string): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(SESSION_TOKEN_KEY, token);
  } catch {
    // Ignore storage quota/privacy mode errors
  }
}

export function clearStoredSessionToken(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(SESSION_TOKEN_KEY);
  } catch {
    // Ignore
  }
}

export function subscribeUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener);
  return () => {
    unauthorizedListeners.delete(listener);
  };
}

function notifyUnauthorized(): void {
  clearStoredSessionToken();
  for (const listener of unauthorizedListeners) {
    listener();
  }
}

export interface AuthStatusResponse {
  auth_required: boolean;
  configured: boolean;
}

export interface LoginResponse {
  session_token: string;
  expires_at: number;
  role: string;
}

export class ApiClientError extends Error {
  status: number;
  code: string;
  requestId?: string;
  details?: unknown;

  constructor(
    message: string,
    status: number,
    code = "API_ERROR",
    requestId?: string,
    details?: unknown
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }
}

export function getApiBaseUrl(): string {
  return API_BASE_URL;
}

async function apiFetch<T>(
  path: string,
  init?: RequestInit,
  options?: { skipAuthEvent?: boolean }
): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  const token = getStoredSessionToken();
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (token && !headers.Authorization) {
    headers.Authorization = `Bearer ${token}`;
  }

  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers,
      cache: "no-store",
    });
  } catch (err) {
    const reason = err instanceof Error ? err.message : "Network error";
    throw new ApiClientError(
      `Unable to reach backend at ${API_BASE_URL} (${reason}). Confirm the FastAPI server is running.`,
      0,
      "NETWORK_ERROR"
    );
  }

  if (!response.ok) {
    let body: ApiErrorBody | null = null;
    try {
      body = (await response.json()) as ApiErrorBody;
    } catch {
      body = null;
    }

    if (response.status === 401 && !options?.skipAuthEvent) {
      notifyUnauthorized();
    }

    throw new ApiClientError(
      body?.error?.message ?? `Backend returned HTTP ${response.status}`,
      response.status,
      body?.error?.code ?? `HTTP_${response.status}`,
      body?.request_id,
      body?.error?.details
    );
  }

  return (await response.json()) as T;
}

export function fetchAuthStatus(): Promise<AuthStatusResponse> {
  return apiFetch<AuthStatusResponse>("/api/v1/auth/status", undefined, {
    skipAuthEvent: true,
  });
}

export function loginAdmin(password: string): Promise<LoginResponse> {
  return apiFetch<LoginResponse>(
    "/api/v1/auth/login",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password }),
    },
    { skipAuthEvent: true }
  );
}

export function verifyAdminSession(): Promise<{ authenticated: boolean; role: string }> {
  return apiFetch<{ authenticated: boolean; role: string }>("/api/v1/auth/me", undefined, {
    skipAuthEvent: true,
  });
}

export async function logoutAdmin(): Promise<void> {
  try {
    await apiFetch<{ ok: boolean }>("/api/v1/auth/logout", { method: "POST" }, {
      skipAuthEvent: true,
    });
  } catch {
    // Clearing local session token is sufficient for stateless HMAC sessions
  } finally {
    clearStoredSessionToken();
  }
}

export function fetchHealth(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>("/api/v1/health");
}

export function fetchTestConnection(): Promise<TestConnectionResponse> {
  return apiFetch<TestConnectionResponse>("/api/v1/system/test-connection");
}

export function fetchSystemInfo(): Promise<SystemInfoResponse> {
  return apiFetch<SystemInfoResponse>("/api/v1/system/info");
}

export function checkSystemIntegrations(): Promise<IntegrationCheckResponse> {
  return apiFetch<IntegrationCheckResponse>("/api/v1/system/integrations/check");
}

export function uploadSourceDocument(formData: FormData): Promise<SourceDocument> {
  return apiFetch<SourceDocument>("/api/v1/documents/upload", {
    method: "POST",
    body: formData,
  });
}

async function computeFileSha256Hex(file: File): Promise<string> {
  const buffer = await file.arrayBuffer();
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  const bytes = new Uint8Array(digest);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function requestSignedUploadUrl(
  payload: SignedUploadUrlPayload
): Promise<SignedUploadUrlResponse> {
  return apiFetch<SignedUploadUrlResponse>("/api/v1/documents/upload-url", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function registerUploadedDocument(
  payload: RegisterUploadedDocumentPayload
): Promise<SourceDocument> {
  return apiFetch<SourceDocument>("/api/v1/documents/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function uploadDocumentDirect(
  file: File,
  metadata: {
    title: string;
    document_type: RegisterUploadedDocumentPayload["document_type"];
    language: string;
    author?: string | null;
    publisher?: string | null;
    publication_year?: number | null;
    edition?: string | null;
    description?: string | null;
  },
  onStage?: (stageLabel: string) => void
): Promise<SourceDocument> {
  onStage?.("Checking file...");
  const sha256Hash = await computeFileSha256Hex(file);

  onStage?.("Preparing secure upload...");
  const signed = await requestSignedUploadUrl({
    file_name: file.name,
    file_size_bytes: file.size,
    mime_type: file.type || null,
    sha256_hash: sha256Hash,
  });

  onStage?.("Uploading to storage...");
  let putResponse: Response;
  try {
    putResponse = await fetch(signed.upload_url, {
      method: "PUT",
      headers: {
        "Content-Type": signed.mime_type,
      },
      body: file,
    });
  } catch (err) {
    const reason = err instanceof Error ? err.message : "Network error";
    throw new ApiClientError(
      `Direct upload to Supabase Storage failed (${reason}). Check your connection and try again.`,
      0,
      "STORAGE_UPLOAD_NETWORK_ERROR"
    );
  }

  if (!putResponse.ok) {
    throw new ApiClientError(
      `Supabase Storage rejected the direct upload (HTTP ${putResponse.status}).`,
      putResponse.status,
      "STORAGE_UPLOAD_FAILED"
    );
  }

  onStage?.("Registering document...");
  return registerUploadedDocument({
    document_id: signed.document_id,
    storage_path: signed.storage_path,
    file_name: signed.file_name,
    file_size_bytes: file.size,
    mime_type: signed.mime_type,
    sha256_hash: sha256Hash,
    ...metadata,
  });
}

export interface ListDocumentsParams {
  search?: string;
  documentType?: string;
  status?: string;
  limit?: number;
  offset?: number;
}

export function fetchSourceDocuments(
  params: ListDocumentsParams = {}
): Promise<SourceDocumentListResponse> {
  const query = new URLSearchParams();
  if (params.search?.trim()) query.set("search", params.search.trim());
  if (params.documentType) query.set("document_type", params.documentType);
  if (params.status) query.set("status", params.status);
  if (params.limit !== undefined) query.set("limit", String(params.limit));
  if (params.offset !== undefined) query.set("offset", String(params.offset));
  const qs = query.toString();
  return apiFetch<SourceDocumentListResponse>(`/api/v1/documents${qs ? `?${qs}` : ""}`);
}

export function updateSourceDocument(
  documentId: string,
  payload: SourceDocumentUpdatePayload
): Promise<SourceDocument> {
  return apiFetch<SourceDocument>(`/api/v1/documents/${documentId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function fetchDocumentDownloadUrl(
  documentId: string
): Promise<SignedDownloadUrlResponse> {
  return apiFetch<SignedDownloadUrlResponse>(`/api/v1/documents/${documentId}/download-url`);
}

export function triggerDocumentProcessing(documentId: string): Promise<ProcessingJob> {
  return apiFetch<ProcessingJob>(`/api/v1/documents/${documentId}/process`, {
    method: "POST",
  });
}

export function fetchProcessingJobs(
  params: { status?: string; limit?: number; offset?: number } = {}
): Promise<ProcessingJobListResponse> {
  const query = new URLSearchParams();
  if (params.status) query.set("status", params.status);
  if (params.limit !== undefined) query.set("limit", String(params.limit));
  if (params.offset !== undefined) query.set("offset", String(params.offset));
  const qs = query.toString();
  return apiFetch<ProcessingJobListResponse>(`/api/v1/jobs${qs ? `?${qs}` : ""}`);
}

export function fetchProcessingJobDetail(jobId: string): Promise<ProcessingJobDetail> {
  return apiFetch<ProcessingJobDetail>(`/api/v1/jobs/${jobId}`);
}

export function retryProcessingJob(jobId: string): Promise<ProcessingJob> {
  return apiFetch<ProcessingJob>(`/api/v1/jobs/${jobId}/retry`, {
    method: "POST",
  });
}

export interface ListKnowledgeParams {
  search?: string;
  recordType?: string;
  reviewStatus?: string;
  sourceDocumentId?: string;
  limit?: number;
  offset?: number;
}

export function fetchKnowledgeRecords(
  params: ListKnowledgeParams = {}
): Promise<KnowledgeRecordListResponse> {
  const query = new URLSearchParams();
  if (params.search?.trim()) query.set("search", params.search.trim());
  if (params.recordType) query.set("record_type", params.recordType);
  if (params.reviewStatus) query.set("review_status", params.reviewStatus);
  if (params.sourceDocumentId) query.set("source_document_id", params.sourceDocumentId);
  if (params.limit !== undefined) query.set("limit", String(params.limit));
  if (params.offset !== undefined) query.set("offset", String(params.offset));
  const qs = query.toString();
  return apiFetch<KnowledgeRecordListResponse>(`/api/v1/knowledge${qs ? `?${qs}` : ""}`);
}

export function submitKnowledgeReview(
  recordId: string,
  payload: KnowledgeReviewRequest
): Promise<KnowledgeReviewActionResponse> {
  return apiFetch<KnowledgeReviewActionResponse>(`/api/v1/knowledge/${recordId}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function fetchKnowledgeReviewHistory(
  recordId: string
): Promise<KnowledgeReviewHistoryResponse> {
  return apiFetch<KnowledgeReviewHistoryResponse>(`/api/v1/knowledge/${recordId}/reviews`);
}

export function fetchDashboardMetrics(): Promise<DashboardMetrics> {
  return apiFetch<DashboardMetrics>("/api/v1/system/metrics");
}

export function fetchAIStatus(): Promise<AIStatusResponse> {
  return apiFetch<AIStatusResponse>("/api/v1/ai/status");
}

export function indexMissingEmbeddings(payload: {
  approved_only: boolean;
  limit?: number;
}): Promise<IndexEmbeddingsResponse> {
  return apiFetch<IndexEmbeddingsResponse>("/api/v1/ai/embeddings/index", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function runRetrievalTest(
  payload: RetrievalTestRequest
): Promise<RetrievalTestResponse> {
  return apiFetch<RetrievalTestResponse>("/api/v1/ai/test", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function fetchRetrievalTestLogs(limit = 20): Promise<RetrievalTestLogListResponse> {
  return apiFetch<RetrievalTestLogListResponse>(`/api/v1/ai/logs?limit=${limit}`);
}
