export interface IntegrationStatus {
  database_configured: boolean;
  storage_configured: boolean;
  ai_provider_configured: boolean;
  docling_pipeline_enabled: boolean;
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

export interface ApiErrorBody {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
  };
  request_id?: string;
}
