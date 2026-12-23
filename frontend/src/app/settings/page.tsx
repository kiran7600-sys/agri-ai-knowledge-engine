"use client";

import { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, RefreshCw, ShieldCheck } from "lucide-react";
import {
  checkSystemIntegrations,
  fetchSystemInfo,
  getApiBaseUrl,
} from "@/lib/api-client";
import type { IntegrationCheckResponse, SystemInfoResponse } from "@/types/api";
import { StatusBadge } from "@/components/ui/StatusBadge";

export default function SettingsPage() {
  const [info, setInfo] = useState<SystemInfoResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [checking, setChecking] = useState(false);
  const [liveCheck, setLiveCheck] = useState<IntegrationCheckResponse | null>(null);

  useEffect(() => {
    let active = true;
    fetchSystemInfo()
      .then((data) => {
        if (active) {
          setInfo(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load system info.");
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  async function runLiveCheck() {
    setChecking(true);
    setError(null);
    try {
      const result = await checkSystemIntegrations();
      setLiveCheck(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Live integration check failed.");
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6">
        <h1 className="text-xl font-semibold text-slate-900">Settings</h1>
        <p className="mt-1 text-sm text-slate-600">
          Non-secret overview of backend configuration and integration readiness. Secret API keys
          are stored exclusively in <code className="rounded bg-slate-100 px-1 py-0.5">backend/.env</code> and
          are never sent to the browser.
        </p>

        <div className="mt-5 flex items-start gap-3 rounded-lg border border-orange-200 bg-orange-50/50 p-4 text-sm text-slate-700">
          <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-orange-600" aria-hidden="true" />
          <div>
            <p className="font-medium text-slate-900">Secret isolation active</p>
            <p className="mt-0.5 text-xs text-slate-600">
              Frontend environment exposes only{" "}
              <code className="rounded bg-white px-1 py-0.5">NEXT_PUBLIC_API_BASE_URL</code>{" "}
              (currently <code className="break-all rounded bg-white px-1 py-0.5">{getApiBaseUrl()}</code>).
            </p>
          </div>
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <h2 className="text-base font-semibold text-slate-900">Backend Integration Status</h2>
          <button
            type="button"
            onClick={() => void runLiveCheck()}
            disabled={checking}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-orange-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-orange-700 disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${checking ? "animate-spin" : ""}`} aria-hidden="true" />
            {checking ? "Checking..." : "Check Live Connections"}
          </button>
        </div>

        {loading ? (
          <p className="mt-4 text-sm text-slate-500">Loading status from backend...</p>
        ) : null}

        {error ? (
          <div className="mt-4 flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" aria-hidden="true" />
            <p>{error}</p>
          </div>
        ) : null}

        {liveCheck ? (
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <LiveCheckCard title="PostgreSQL / pgvector" result={liveCheck.database} />
            <LiveCheckCard title="Supabase Storage" result={liveCheck.storage} />
          </div>
        ) : null}

        {info ? (
          <dl className="mt-5 divide-y divide-slate-100 text-sm">
            <SettingRow label="Service Name" value={info.service} />
            <SettingRow label="Version" value={`v${info.version}`} />
            <SettingRow label="Environment" value={info.environment} />
            <SettingRow label="API Prefix" value={info.api_prefix} />
            <SettingRow
              label="Supabase Project Ref"
              value={info.integrations.supabase_project_ref ?? "Not set"}
            />
            <SettingRow label="Storage Bucket" value={info.integrations.storage_bucket} />
            <SettingRow
              label="Max Upload Size"
              value={`${info.integrations.max_upload_size_mb} MB`}
            />
            <SettingStatusRow
              label="Supabase PostgreSQL / pgvector"
              configured={info.integrations.database_configured}
            />
            <SettingStatusRow
              label="Supabase Storage"
              configured={info.integrations.storage_configured}
            />
            <SettingStatusRow
              label="Configurable Hosted AI Provider"
              configured={info.integrations.ai_provider_configured}
            />
            <SettingStatusRow
              label="Configurable Embedding Provider"
              configured={info.integrations.embedding_provider_configured}
            />
            <SettingStatusRow
              label="Docling Document Processing"
              configured={info.integrations.docling_pipeline_enabled}
            />
          </dl>
        ) : null}
      </section>
    </div>
  );
}

function LiveCheckCard({
  title,
  result,
}: {
  title: string;
  result: { configured: boolean; connected: boolean; message: string };
}) {
  const ok = result.connected;
  return (
    <div
      className={`flex items-start gap-2.5 rounded-lg border px-4 py-3 text-xs ${
        ok
          ? "border-emerald-200 bg-emerald-50 text-emerald-900"
          : "border-amber-200 bg-amber-50 text-amber-900"
      }`}
    >
      {ok ? (
        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
      ) : (
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
      )}
      <div>
        <p className="font-semibold">{title}</p>
        <p className="mt-0.5">{result.message}</p>
      </div>
    </div>
  );
}

function SettingRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-0.5 py-3 sm:flex-row sm:items-center sm:justify-between sm:gap-4">
      <dt className="text-slate-600">{label}</dt>
      <dd className="break-all font-medium text-slate-900 sm:text-right">{value}</dd>
    </div>
  );
}

function SettingStatusRow({ label, configured }: { label: string; configured: boolean }) {
  return (
    <div className="flex items-center justify-between gap-4 py-3">
      <dt className="text-slate-600">{label}</dt>
      <dd>
        <StatusBadge
          label={configured ? "Configured" : "Not configured"}
          tone={configured ? "success" : "neutral"}
        />
      </dd>
    </div>
  );
}
