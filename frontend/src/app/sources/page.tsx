"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Download,
  FileText,
  Play,
  RefreshCw,
  Search,
  Upload,
} from "lucide-react";
import {
  ApiClientError,
  fetchDocumentDownloadUrl,
  fetchSourceDocuments,
  triggerDocumentProcessing,
} from "@/lib/api-client";
import {
  DOCUMENT_TYPE_LABELS,
  type DocumentStatus,
  type DocumentType,
  type SourceDocument,
} from "@/types/api";
import { StatusBadge } from "@/components/ui/StatusBadge";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function statusTone(status: DocumentStatus): "neutral" | "success" | "warning" | "error" | "brand" {
  switch (status) {
    case "processed":
      return "success";
    case "processing":
    case "queued":
      return "brand";
    case "failed":
      return "error";
    case "archived":
      return "neutral";
    default:
      return "warning";
  }
}

export default function SourceLibraryPage() {
  const [items, setItems] = useState<SourceDocument[]>([]);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const [docType, setDocType] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ message: string; notConfigured: boolean } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [processingId, setProcessingId] = useState<string | null>(null);

  const loadDocuments = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchSourceDocuments({
        search: search || undefined,
        documentType: docType || undefined,
        limit: 50,
        offset: 0,
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setError({
          message: err.message,
          notConfigured: err.code === "DATABASE_NOT_CONFIGURED" || err.status === 503,
        });
      } else {
        setError({
          message: err instanceof Error ? err.message : "Failed to load source documents.",
          notConfigured: false,
        });
      }
      setItems([]);
      setTotal(0);
    } finally {
      setLoading(false);
    }
  }, [search, docType]);

  useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  async function handleDownload(docId: string) {
    setDownloadingId(docId);
    try {
      const res = await fetchDocumentDownloadUrl(docId);
      window.open(res.download_url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setError({
        message: err instanceof Error ? err.message : "Could not generate download link.",
        notConfigured: false,
      });
    } finally {
      setDownloadingId(null);
    }
  }

  async function handleProcess(doc: SourceDocument) {
    setProcessingId(doc.id);
    setError(null);
    setNotice(null);
    try {
      const job = await triggerDocumentProcessing(doc.id);
      setNotice(`Queued "${doc.title}" for processing (job ${job.id.slice(0, 8)}).`);
      await loadDocuments();
    } catch (err) {
      setError({
        message: err instanceof Error ? err.message : "Could not start processing job.",
        notConfigured: false,
      });
    } finally {
      setProcessingId(null);
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-orange-50 text-orange-600">
              <FileText className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-slate-900">Source Library</h1>
              <p className="mt-0.5 text-sm text-slate-600">
                Registry of preserved original agricultural documents stored in Supabase.
              </p>
            </div>
          </div>

          <Link
            href="/upload"
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-orange-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-orange-700"
          >
            <Upload className="h-4 w-4" aria-hidden="true" />
            Upload Document
          </Link>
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
              placeholder="Search by title, author, publisher, or filename..."
              className="w-full rounded-lg border border-slate-300 py-2.5 pl-9 pr-3 text-base text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2 sm:text-sm"
            />
          </div>

          <div className="grid grid-cols-2 gap-2 sm:flex sm:gap-3">
            <select
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
              aria-label="Filter by document type"
              className="min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2"
            >
              <option value="">All types</option>
              {Object.entries(DOCUMENT_TYPE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => void loadDocuments()}
              disabled={loading}
              className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50 disabled:opacity-60 sm:py-2"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
              Refresh
            </button>
          </div>
        </div>
      </section>

      {notice ? (
        <div className="flex flex-col gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-2.5">
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" aria-hidden="true" />
            <p>{notice}</p>
          </div>
          <Link href="/queue" className="text-xs font-semibold text-emerald-900 underline">
            Open Processing Queue →
          </Link>
        </div>
      ) : null}

      {error ? (
        <div
          className={`flex items-start gap-3 rounded-xl border p-4 text-sm ${
            error.notConfigured
              ? "border-amber-200 bg-amber-50 text-amber-900"
              : "border-red-200 bg-red-50 text-red-900"
          }`}
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          <div>
            <p className="font-medium">
              {error.notConfigured ? "Supabase database not configured yet" : "Action failed"}
            </p>
            <p className="mt-0.5 text-xs">{error.message}</p>
          </div>
        </div>
      ) : null}

      <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-3.5">
          <p className="text-xs font-medium text-slate-600">
            {loading ? "Loading..." : `${total} document${total === 1 ? "" : "s"}`}
          </p>
        </div>

        {!loading && !error && items.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <FileText className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
            <p className="mt-3 text-sm font-medium text-slate-900">No source documents yet</p>
            <p className="mt-1 text-xs text-slate-500">
              Upload your first agricultural book, research paper, or technical document to populate
              the library.
            </p>
          </div>
        ) : null}

        {items.length > 0 ? (
          <>
            {/* Mobile card layout */}
            <ul className="divide-y divide-slate-100 md:hidden">
              {items.map((doc) => {
                const isBusy = doc.status === "queued" || doc.status === "processing";
                return (
                  <li key={doc.id} className="space-y-3 p-4">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="break-words text-sm font-semibold text-slate-900">
                          {doc.title}
                        </p>
                        <p className="mt-0.5 break-all text-xs text-slate-500">
                          {doc.file_name}
                          {doc.author ? ` · ${doc.author}` : ""}
                          {doc.publication_year ? ` (${doc.publication_year})` : ""}
                        </p>
                      </div>
                      <div className="shrink-0">
                        <StatusBadge label={doc.status} tone={statusTone(doc.status)} />
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600">
                      <span>
                        {DOCUMENT_TYPE_LABELS[doc.document_type as DocumentType] ??
                          doc.document_type}
                      </span>
                      <span>· {doc.page_count ?? "—"} pages</span>
                      <span>· {formatBytes(doc.file_size_bytes)}</span>
                    </div>

                    <div className="grid grid-cols-2 gap-2">
                      <button
                        type="button"
                        onClick={() => void handleProcess(doc)}
                        disabled={isBusy || processingId === doc.id}
                        className="inline-flex min-h-[40px] items-center justify-center gap-1.5 rounded-lg bg-orange-600 px-3 py-2 text-xs font-medium text-white transition-colors hover:bg-orange-700 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        <Play className="h-3.5 w-3.5" aria-hidden="true" />
                        {processingId === doc.id
                          ? "Queueing..."
                          : doc.status === "processed"
                            ? "Reprocess"
                            : isBusy
                              ? "In Queue"
                              : "Process"}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDownload(doc.id)}
                        disabled={downloadingId === doc.id}
                        className="inline-flex min-h-[40px] items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition-colors hover:border-orange-300 hover:text-orange-700 disabled:opacity-60"
                      >
                        <Download className="h-3.5 w-3.5" aria-hidden="true" />
                        {downloadingId === doc.id ? "Opening..." : "Original"}
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>

            {/* Desktop table layout */}
            <div className="hidden overflow-x-auto md:block">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-6 py-3">Document</th>
                    <th className="px-4 py-3">Type</th>
                    <th className="px-4 py-3">Pages</th>
                    <th className="px-4 py-3">Size</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-6 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {items.map((doc) => {
                    const isBusy = doc.status === "queued" || doc.status === "processing";
                    return (
                      <tr key={doc.id} className="hover:bg-slate-50/70">
                        <td className="px-6 py-4">
                          <p className="font-medium text-slate-900">{doc.title}</p>
                          <p className="mt-0.5 text-xs text-slate-500">
                            {doc.file_name}
                            {doc.author ? ` · ${doc.author}` : ""}
                            {doc.publication_year ? ` (${doc.publication_year})` : ""}
                          </p>
                        </td>
                        <td className="px-4 py-4 text-xs text-slate-700">
                          {DOCUMENT_TYPE_LABELS[doc.document_type as DocumentType] ??
                            doc.document_type}
                        </td>
                        <td className="px-4 py-4 text-xs text-slate-600">
                          {doc.page_count ?? "—"}
                        </td>
                        <td className="px-4 py-4 text-xs text-slate-600">
                          {formatBytes(doc.file_size_bytes)}
                        </td>
                        <td className="px-4 py-4">
                          <StatusBadge label={doc.status} tone={statusTone(doc.status)} />
                        </td>
                        <td className="px-6 py-4 text-right">
                          <div className="inline-flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => void handleProcess(doc)}
                              disabled={isBusy || processingId === doc.id}
                              className="inline-flex items-center gap-1.5 rounded-lg bg-orange-600 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-orange-700 disabled:cursor-not-allowed disabled:opacity-50"
                            >
                              <Play className="h-3.5 w-3.5" aria-hidden="true" />
                              {processingId === doc.id
                                ? "Queueing..."
                                : doc.status === "processed"
                                  ? "Reprocess"
                                  : isBusy
                                    ? "In Queue"
                                    : "Process"}
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleDownload(doc.id)}
                              disabled={downloadingId === doc.id}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:border-orange-300 hover:text-orange-700 disabled:opacity-60"
                            >
                              <Download className="h-3.5 w-3.5" aria-hidden="true" />
                              {downloadingId === doc.id ? "Opening..." : "Original"}
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        ) : null}
      </section>
    </div>
  );
}
