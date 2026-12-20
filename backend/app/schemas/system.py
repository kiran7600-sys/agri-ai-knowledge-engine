from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str
    timestamp: datetime


class IntegrationStatus(BaseModel):
    database_configured: bool
    storage_configured: bool
    ai_provider_configured: bool
    docling_pipeline_enabled: bool


class SystemInfoResponse(BaseModel):
    service: str
    version: str
    environment: str
    api_prefix: str
    integrations: IntegrationStatus


class TestConnectionResponse(BaseModel):
    connected: bool
    message: str
    service: str
    version: str
    environment: str
    timestamp: datetime
    integrations: IntegrationStatus
