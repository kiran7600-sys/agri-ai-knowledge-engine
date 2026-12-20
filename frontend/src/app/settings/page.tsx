"use client";

import { useEffect, useState } from "react";
import { AlertCircle, ShieldCheck } from "lucide-react";
import { fetchSystemInfo, getApiBaseUrl } from "@/lib/api-client";
import type { SystemInfoResponse } from "@/types/api";
import { StatusBadge } from "@/components/ui/StatusBadge";

export default function SettingsPage() {
  const [info, setInfo] = useState<SystemInfoResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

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

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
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
              (currently <code className="rounded bg-white px-1 py-0.5">{getApiBaseUrl()}</code>).
            </p>
          </div>
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">Backend Integration Status</h2>

        {loading ? (
          <p className="mt-4 text-sm text-slate-500">Loading status from backend...</p>
        ) : null}

        {error ? (
          <div className="mt-4 flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" aria-hidden="true" />
            <p>{error}</p>
          </div>
        ) : null}

        {info ? (
          <dl className="mt-4 divide-y divide-slate-100 text-sm">
            <SettingRow label="Service Name" value={info.service} />
            <SettingRow label="Version" value={`v${info.version}`} />
            <SettingRow label="Environment" value={info.environment} />
            <SettingRow label="API Prefix" value={info.api_prefix} />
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
              label="Docling Document Processing"
              configured={info.integrations.docling_pipeline_enabled}
            />
          </dl>
        ) : null}
      </section>
    </div>
  );
}

function SettingRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-4 py-3">
      <dt className="text-slate-600">{label}</dt>
      <dd className="font-medium text-slate-900">{value}</dd>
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
