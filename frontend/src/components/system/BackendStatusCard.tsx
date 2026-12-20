"use client";

import { useCallback, useEffect, useState } from "react";
import { Activity, AlertCircle, CheckCircle2, RefreshCw } from "lucide-react";
import { fetchTestConnection, getApiBaseUrl } from "@/lib/api-client";
import type { TestConnectionResponse } from "@/types/api";
import { StatusBadge } from "@/components/ui/StatusBadge";

type ConnectionState =
  | { status: "loading" }
  | { status: "connected"; data: TestConnectionResponse }
  | { status: "error"; message: string };

export function BackendStatusCard() {
  const [state, setState] = useState<ConnectionState>({ status: "loading" });
  const [checking, setChecking] = useState(false);

  const checkConnection = useCallback(async () => {
    setChecking(true);
    try {
      const data = await fetchTestConnection();
      setState({ status: "connected", data });
    } catch (err) {
      setState({
        status: "error",
        message: err instanceof Error ? err.message : "Failed to connect to backend.",
      });
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    void checkConnection();
  }, [checkConnection]);

  const apiBaseUrl = getApiBaseUrl();

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-orange-50 text-orange-600">
            <Activity className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Backend API Connectivity
            </h2>
            <p className="text-xs text-slate-500">
              Testing <code className="rounded bg-slate-100 px-1 py-0.5">{apiBaseUrl}/api/v1/system/test-connection</code>
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => void checkConnection()}
          disabled={checking}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-orange-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-orange-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <RefreshCw className={`h-4 w-4 ${checking ? "animate-spin" : ""}`} aria-hidden="true" />
          {checking ? "Testing..." : "Test Connection"}
        </button>
      </div>

      <div className="mt-5">
        {state.status === "loading" ? (
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
            Checking connection to FastAPI backend...
          </div>
        ) : null}

        {state.status === "error" ? (
          <div className="flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" aria-hidden="true" />
            <div>
              <p className="font-medium">Backend unreachable</p>
              <p className="mt-0.5 text-red-700">{state.message}</p>
            </div>
          </div>
        ) : null}

        {state.status === "connected" ? (
          <div className="space-y-4">
            <div className="flex items-start gap-3 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
              <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" aria-hidden="true" />
              <div>
                <p className="font-medium">{state.data.message}</p>
                <p className="mt-0.5 text-xs text-emerald-800">
                  {state.data.service} · v{state.data.version} · {state.data.environment} · Last checked{" "}
                  {new Date(state.data.timestamp).toLocaleTimeString()}
                </p>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <IntegrationTile
                label="Database (PostgreSQL)"
                configured={state.data.integrations.database_configured}
              />
              <IntegrationTile
                label="Object Storage"
                configured={state.data.integrations.storage_configured}
              />
              <IntegrationTile
                label="Hosted AI Provider"
                configured={state.data.integrations.ai_provider_configured}
              />
              <IntegrationTile
                label="Docling Pipeline"
                configured={state.data.integrations.docling_pipeline_enabled}
              />
            </div>
          </div>
        ) : null}
      </div>
    </section>
  );
}

function IntegrationTile({ label, configured }: { label: string; configured: boolean }) {
  return (
    <div className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50/70 px-3.5 py-2.5">
      <span className="text-xs font-medium text-slate-700">{label}</span>
      <StatusBadge
        label={configured ? "Configured" : "Not configured"}
        tone={configured ? "success" : "neutral"}
      />
    </div>
  );
}
