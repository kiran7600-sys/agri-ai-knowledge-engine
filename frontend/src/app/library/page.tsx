"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  FileText,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { fetchKnowledgeRecords } from "@/lib/api-client";
import {
  RECORD_TYPE_LABELS,
  REVIEW_STATUS_LABELS,
  type KnowledgeRecord,
  type RecordType,
  type ReviewStatus,
} from "@/types/api";
import { StatusBadge } from "@/components/ui/StatusBadge";

function formatPageRef(start: number | null, end: number | null): string {
  if (start === null && end === null) return "Page n/a";
  if (start !== null && (end === null || end === start)) return `p. ${start}`;
  return `pp. ${start ?? "?"}–${end ?? "?"}`;
}

function reviewTone(status: ReviewStatus): "neutral" | "success" | "warning" | "error" | "brand" {
  switch (status) {
    case "approved":
      return "success";
    case "rejected":
      return "error";
    case "needs_edit":
      return "warning";
    default:
      return "brand";
  }
}

export default function KnowledgeLibraryPage() {
  const [items, setItems] = useState<KnowledgeRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const [recordType, setRecordType] = useState("");
  const [reviewStatus, setReviewStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<KnowledgeRecord | null>(null);

  const loadRecords = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchKnowledgeRecords({
        search: search || undefined,
        recordType: recordType || undefined,
        reviewStatus: reviewStatus || undefined,
        limit: 50,
        offset: 0,
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load knowledge records.");
      setItems([]);
      setTotal(0);
    } finally {
      setLoading(false);
    }
  }, [search, recordType, reviewStatus]);

  useEffect(() => {
    void loadRecords();
  }, [loadRecords]);

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-orange-50 text-orange-600">
              <BookOpen className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-slate-900">Knowledge Library</h1>
              <p className="mt-0.5 text-sm text-slate-600">
                Extracted text chunks, tables, and figure captions linked back to their original
                source document and page numbers.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => void loadRecords()}
            disabled={loading}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
            Refresh
          </button>
        </div>

        <div className="mt-5 flex flex-col gap-3 sm:flex-row">
          <div className="relative flex-1">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search extracted knowledge, headings, or source titles..."
              className="w-full rounded-lg border border-slate-300 py-2.5 pl-9 pr-3 text-base text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2 sm:text-sm"
            />
          </div>

          <div className="grid grid-cols-2 gap-2 sm:flex sm:gap-3">
            <select
              value={recordType}
              onChange={(e) => setRecordType(e.target.value)}
              aria-label="Filter by record type"
              className="min-w-0 rounded-lg border border-slate-300 bg-white px-2.5 py-2.5 text-sm text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:px-3 sm:py-2"
            >
              <option value="">All types</option>
              {Object.entries(RECORD_TYPE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>

            <select
              value={reviewStatus}
              onChange={(e) => setReviewStatus(e.target.value)}
              aria-label="Filter by review status"
              className="min-w-0 rounded-lg border border-slate-300 bg-white px-2.5 py-2.5 text-sm text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:px-3 sm:py-2"
            >
              <option value="">All statuses</option>
              {Object.entries(REVIEW_STATUS_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </section>

      {error ? (
        <div className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" aria-hidden="true" />
          <p>{error}</p>
        </div>
      ) : null}

      <section className="space-y-3">
        <p className="text-xs font-medium text-slate-600">
          {loading ? "Loading..." : `${total} extracted record${total === 1 ? "" : "s"}`}
        </p>

        {!loading && !error && items.length === 0 ? (
          <div className="rounded-xl border border-slate-200 bg-white px-6 py-12 text-center shadow-xs">
            <BookOpen className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
            <p className="mt-3 text-sm font-medium text-slate-900">No extracted knowledge yet</p>
            <p className="mt-1 text-xs text-slate-500">
              Upload a document and click <strong>Process</strong> in the{" "}
              <Link href="/sources" className="font-medium text-orange-600 underline">
                Source Library
              </Link>{" "}
              to extract chunks, tables, and captions.
            </p>
          </div>
        ) : null}

        <div className="grid gap-4">
          {items.map((rec) => (
            <article
              key={rec.id}
              onClick={() => setSelected(rec)}
              className="cursor-pointer rounded-xl border border-slate-200 bg-white p-5 shadow-xs transition-colors hover:border-orange-300"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                  <StatusBadge
                    label={RECORD_TYPE_LABELS[rec.record_type as RecordType] ?? rec.record_type}
                    tone="neutral"
                  />
                  <StatusBadge
                    label={
                      REVIEW_STATUS_LABELS[rec.review_status as ReviewStatus] ?? rec.review_status
                    }
                    tone={reviewTone(rec.review_status)}
                  />
                  <span className="inline-flex items-center gap-1 font-medium text-slate-700">
                    <FileText className="h-3.5 w-3.5 text-orange-500" aria-hidden="true" />
                    {rec.source_title ?? rec.source_file_name ?? "Source document"}
                  </span>
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-700">
                    {formatPageRef(rec.page_start, rec.page_end)}
                  </span>
                </div>
                <span className="text-[11px] text-slate-400">v{rec.version}</span>
              </div>

              {rec.section_heading || rec.title ? (
                <h2 className="mt-3 text-sm font-semibold text-slate-900">
                  {rec.title ?? rec.section_heading}
                </h2>
              ) : null}

              <p className="mt-1.5 line-clamp-4 whitespace-pre-wrap text-sm leading-relaxed text-slate-700">
                {rec.content}
              </p>
            </article>
          ))}
        </div>
      </section>

      {selected ? (
        <div className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/40 p-0 sm:items-center sm:p-4">
          <div className="pb-safe flex max-h-[88vh] w-full max-w-3xl flex-col rounded-t-2xl bg-white shadow-xl sm:rounded-xl">
            <div className="flex items-start justify-between border-b border-slate-200 px-4 py-3.5 sm:px-6 sm:py-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  {selected.title ?? selected.section_heading ?? "Knowledge Record"}
                </h2>
                <p className="mt-1 text-xs text-slate-600">
                  Source: <strong>{selected.source_title ?? selected.source_file_name}</strong> ·{" "}
                  {formatPageRef(selected.page_start, selected.page_end)} ·{" "}
                  {RECORD_TYPE_LABELS[selected.record_type]}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
                aria-label="Close detail dialog"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="flex-1 space-y-4 overflow-y-auto p-6">
              {selected.structured_json?.headers && selected.structured_json?.rows ? (
                <div className="overflow-x-auto rounded-lg border border-slate-200">
                  <table className="min-w-full divide-y divide-slate-200 text-xs">
                    <thead className="bg-slate-50 text-left font-semibold text-slate-700">
                      <tr>
                        {selected.structured_json.headers.map((h, idx) => (
                          <th key={idx} className="px-3 py-2">
                            {h}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {selected.structured_json.rows.slice(0, 100).map((row, rIdx) => (
                        <tr key={rIdx}>
                          {row.map((cell, cIdx) => (
                            <td key={cIdx} className="px-3 py-2 text-slate-700">
                              {cell}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-slate-800">
                  {selected.content}
                </pre>
              )}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
