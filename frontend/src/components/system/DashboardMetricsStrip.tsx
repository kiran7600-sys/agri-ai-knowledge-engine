"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AlertCircle } from "lucide-react";
import { fetchDashboardMetrics } from "@/lib/api-client";
import type { DashboardMetrics } from "@/types/api";

export function DashboardMetricsStrip() {
  const [metrics, setMetrics] = useState<DashboardMetrics | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchDashboardMetrics()
      .then((data) => {
        if (active) {
          setMetrics(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Could not load metrics.");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  if (error) {
    return (
      <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
        <p>Live metrics unavailable: {error}</p>
      </div>
    );
  }

  const cards = [
    {
      label: "Source Documents",
      value: metrics?.source_documents_total,
      sub: metrics
        ? `${metrics.documents_processed} processed · ${metrics.documents_failed} failed`
        : "Loading live count...",
      href: "/sources",
    },
    {
      label: "Active Jobs",
      value: metrics ? metrics.jobs_queued + metrics.jobs_running : undefined,
      sub: metrics
        ? `${metrics.jobs_completed} completed · ${metrics.jobs_failed} failed`
        : "Loading live count...",
      href: "/queue",
    },
    {
      label: "Pending Review",
      value: metrics?.knowledge_pending,
      sub: metrics
        ? `${metrics.knowledge_approved} approved · ${metrics.knowledge_needs_edit} needs edit`
        : "Loading live count...",
      href: "/review",
    },
    {
      label: "Knowledge Records",
      value: metrics?.knowledge_total,
      sub: metrics ? `${metrics.reviews_total} review actions logged` : "Loading live count...",
      href: "/library",
    },
  ];

  return (
    <section aria-label="Live operational summary" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {cards.map((card) => (
        <Link
          key={card.label}
          href={card.href}
          className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs transition-colors hover:border-orange-300"
        >
          <p className="text-xs font-medium text-slate-500">{card.label}</p>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-slate-900">
            {card.value !== undefined ? card.value : "—"}
          </p>
          <p className="mt-1 text-[11px] text-slate-500">{card.sub}</p>
        </Link>
      ))}
    </section>
  );
}
