"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ClipboardCheck,
  Download,
  Flag,
  History,
  RefreshCw,
  Save,
  XCircle,
} from "lucide-react";
import {
  fetchDocumentDownloadUrl,
  fetchKnowledgeRecords,
  fetchKnowledgeReviewHistory,
  submitKnowledgeReview,
} from "@/lib/api-client";
import {
  RECORD_TYPE_LABELS,
  REVIEW_DECISION_LABELS,
  REVIEW_STATUS_LABELS,
  type KnowledgeRecord,
  type KnowledgeReview,
  type ReviewDecision,
  type ReviewStatus,
} from "@/types/api";
import { StatusBadge } from "@/components/ui/StatusBadge";

const FILTER_TABS: Array<{ value: string; label: string }> = [
  { value: "pending", label: "Pending Review" },
  { value: "needs_edit", label: "Needs Edit" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "", label: "All" },
];

function formatPageRef(start: number | null, end: number | null): string {
  if (start === null && end === null) return "Page n/a";
  if (start !== null && (end === null || end === start)) return `p. ${start}`;
  return `pp. ${start ?? "?"}–${end ?? "?"}`;
}

function statusTone(status: ReviewStatus): "neutral" | "success" | "warning" | "error" | "brand" {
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

export default function KnowledgeReviewPage() {
  const [statusFilter, setStatusFilter] = useState("pending");
  const [items, setItems] = useState<KnowledgeRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draftTitle, setDraftTitle] = useState("");
  const [draftContent, setDraftContent] = useState("");
  const [reviewerId, setReviewerId] = useState("");
  const [comments, setComments] = useState("");
  const [submitting, setSubmitting] = useState<ReviewDecision | null>(null);
  const [openingOriginal, setOpeningOriginal] = useState(false);

  const [history, setHistory] = useState<KnowledgeReview[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  const selectedRecord = items.find((i) => i.id === selectedId) ?? null;

  const loadQueue = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchKnowledgeRecords({
        reviewStatus: statusFilter || undefined,
        limit: 50,
        offset: 0,
      });
      setItems(res.items);
      setTotal(res.total);
      setSelectedId((prev) => {
        if (prev && res.items.some((item) => item.id === prev)) return prev;
        return res.items[0]?.id ?? null;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load review queue.");
      setItems([]);
      setTotal(0);
      setSelectedId(null);
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  useEffect(() => {
    if (!selectedRecord) {
      setDraftTitle("");
      setDraftContent("");
      setComments("");
      setHistory([]);
      return;
    }
    setDraftTitle(selectedRecord.title ?? selectedRecord.section_heading ?? "");
    setDraftContent(selectedRecord.content);
    setComments("");

    let active = true;
    setLoadingHistory(true);
    fetchKnowledgeReviewHistory(selectedRecord.id)
      .then((res) => {
        if (active) setHistory(res.items);
      })
      .catch(() => {
        if (active) setHistory([]);
      })
      .finally(() => {
        if (active) setLoadingHistory(false);
      });
    return () => {
      active = false;
    };
  }, [selectedRecord]);

  const isDirty = Boolean(
    selectedRecord &&
      (draftContent !== selectedRecord.content ||
        draftTitle !== (selectedRecord.title ?? selectedRecord.section_heading ?? ""))
  );

  async function handleDecision(decision: ReviewDecision) {
    if (!selectedRecord) return;
    if (!draftContent.trim()) {
      setError("Knowledge record content cannot be empty.");
      return;
    }

    setSubmitting(decision);
    setError(null);
    setNotice(null);
    try {
      const res = await submitKnowledgeReview(selectedRecord.id, {
        decision,
        updated_title: draftTitle.trim() || null,
        updated_content: draftContent,
        comments: comments.trim() || null,
        reviewer_id: reviewerId.trim() || null,
      });
      setNotice(
        `Saved "${REVIEW_DECISION_LABELS[decision]}" for ${selectedRecord.source_title ?? "record"} (${formatPageRef(selectedRecord.page_start, selectedRecord.page_end)}).`
      );
      setComments("");
      setHistory((prev) => [res.review, ...prev]);
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save review decision.");
    } finally {
      setSubmitting(null);
    }
  }

  async function handleOpenOriginal(docId: string) {
    setOpeningOriginal(true);
    try {
      const res = await fetchDocumentDownloadUrl(docId);
      window.open(res.download_url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open original source file.");
    } finally {
      setOpeningOriginal(false);
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-orange-50 text-orange-600">
              <ClipboardCheck className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-slate-900">Knowledge Review Centre</h1>
              <p className="mt-0.5 text-sm text-slate-600">
                Verify extracted text, tables, and captions against the original source document.
                Every edit and decision is recorded in the review audit trail.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => void loadQueue()}
            disabled={loading}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
            Refresh
          </button>
        </div>

        <div className="no-scrollbar mt-5 flex items-center gap-2 overflow-x-auto pb-1 sm:flex-wrap sm:overflow-visible sm:pb-0">
          {FILTER_TABS.map((tab) => {
            const active = statusFilter === tab.value;
            return (
              <button
                key={tab.value || "all"}
                type="button"
                onClick={() => setStatusFilter(tab.value)}
                className={`shrink-0 rounded-lg px-3.5 py-2 text-xs font-medium transition-colors sm:py-1.5 ${
                  active
                    ? "bg-orange-600 text-white"
                    : "border border-slate-200 bg-slate-50 text-slate-700 hover:border-orange-300 hover:text-orange-700"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
          <span className="ml-auto shrink-0 self-center pl-2 text-xs text-slate-500">
            {loading ? "Loading..." : `${total} record${total === 1 ? "" : "s"}`}
          </span>
        </div>
      </section>

      {notice ? (
        <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" aria-hidden="true" />
          <p>{notice}</p>
        </div>
      ) : null}

      {error ? (
        <div className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" aria-hidden="true" />
          <p>{error}</p>
        </div>
      ) : null}

      {!loading && items.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white px-6 py-12 text-center shadow-xs">
          <ClipboardCheck className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
          <p className="mt-3 text-sm font-medium text-slate-900">No records in this review queue</p>
          <p className="mt-1 text-xs text-slate-500">
            Switch filter tabs above, or process a document from the{" "}
            <Link href="/sources" className="font-medium text-orange-600 underline">
              Source Library
            </Link>{" "}
            to generate records for review.
          </p>
        </div>
      ) : null}

      {items.length > 0 ? (
        <div className="grid gap-6 lg:grid-cols-12">
          <aside className="space-y-2.5 lg:col-span-4">
            <div className="max-h-[38vh] space-y-2.5 overflow-y-auto pr-1 lg:max-h-[70vh]">
              {items.map((item) => {
                const active = item.id === selectedId;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedId(item.id)}
                    className={`w-full rounded-xl border p-4 text-left transition-colors ${
                      active
                        ? "border-orange-400 bg-orange-50/40 shadow-xs"
                        : "border-slate-200 bg-white hover:border-orange-200"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <StatusBadge
                        label={REVIEW_STATUS_LABELS[item.review_status]}
                        tone={statusTone(item.review_status)}
                      />
                      <span className="text-[11px] font-medium text-slate-500">
                        {formatPageRef(item.page_start, item.page_end)}
                      </span>
                    </div>
                    <p className="mt-2 truncate text-sm font-semibold text-slate-900">
                      {item.title ?? item.section_heading ?? RECORD_TYPE_LABELS[item.record_type]}
                    </p>
                    <p className="mt-0.5 truncate text-xs text-slate-500">
                      {item.source_title ?? item.source_file_name ?? "Source document"}
                    </p>
                    <p className="mt-1.5 line-clamp-2 text-xs text-slate-600">{item.content}</p>
                  </button>
                );
              })}
            </div>
          </aside>

          <section className="space-y-5 lg:col-span-8">
            {selectedRecord ? (
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6">
                <div className="flex flex-col gap-3 border-b border-slate-100 pb-4 sm:flex-row sm:items-start sm:justify-between">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge
                        label={RECORD_TYPE_LABELS[selectedRecord.record_type]}
                        tone="neutral"
                      />
                      <StatusBadge
                        label={REVIEW_STATUS_LABELS[selectedRecord.review_status]}
                        tone={statusTone(selectedRecord.review_status)}
                      />
                      <span className="text-xs text-slate-500">v{selectedRecord.version}</span>
                      {isDirty ? <StatusBadge label="Unsaved edits" tone="warning" /> : null}
                    </div>
                    <p className="mt-2 text-xs text-slate-600">
                      Source:{" "}
                      <strong className="text-slate-900">
                        {selectedRecord.source_title ?? selectedRecord.source_file_name}
                      </strong>{" "}
                      · {formatPageRef(selectedRecord.page_start, selectedRecord.page_end)}
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={() => void handleOpenOriginal(selectedRecord.source_document_id)}
                    disabled={openingOriginal}
                    className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:border-orange-300 hover:text-orange-700 disabled:opacity-60"
                  >
                    <Download className="h-3.5 w-3.5" aria-hidden="true" />
                    {openingOriginal ? "Opening..." : "Open Original File"}
                  </button>
                </div>

                <div className="mt-5 space-y-4">
                  <div>
                    <label
                      htmlFor="review-title"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Title / Section Heading
                    </label>
                    <input
                      id="review-title"
                      type="text"
                      value={draftTitle}
                      onChange={(e) => setDraftTitle(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="review-content"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Extracted Knowledge Content
                    </label>
                    <textarea
                      id="review-content"
                      rows={10}
                      value={draftContent}
                      onChange={(e) => setDraftContent(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm leading-relaxed text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20"
                    />
                  </div>

                  <div className="grid gap-4 sm:grid-cols-2">
                    <div>
                      <label
                        htmlFor="reviewer-name"
                        className="block text-xs font-medium text-slate-700"
                      >
                        Reviewer Name (optional)
                      </label>
                      <input
                        id="reviewer-name"
                        type="text"
                        value={reviewerId}
                        onChange={(e) => setReviewerId(e.target.value)}
                        placeholder="e.g., Dr. Sharma / Admin"
                        className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="review-comments"
                        className="block text-xs font-medium text-slate-700"
                      >
                        Review Notes / Reason (optional)
                      </label>
                      <input
                        id="review-comments"
                        type="text"
                        value={comments}
                        onChange={(e) => setComments(e.target.value)}
                        placeholder="e.g., Verified table units against page 4"
                        className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2.5 border-t border-slate-100 pt-4 sm:flex sm:flex-wrap">
                    <button
                      type="button"
                      onClick={() => void handleDecision("approved")}
                      disabled={submitting !== null}
                      className="inline-flex min-h-[42px] items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-60 sm:min-h-0"
                    >
                      <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                      {submitting === "approved" ? "Approving..." : "Approve"}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDecision("edited")}
                      disabled={submitting !== null || !isDirty}
                      className="inline-flex min-h-[42px] items-center justify-center gap-1.5 rounded-lg bg-orange-600 px-4 py-2 text-sm font-medium text-white hover:bg-orange-700 disabled:cursor-not-allowed disabled:opacity-50 sm:min-h-0"
                    >
                      <Save className="h-4 w-4" aria-hidden="true" />
                      {submitting === "edited" ? "Saving..." : "Save Edit"}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDecision("needs_edit")}
                      disabled={submitting !== null}
                      className="inline-flex min-h-[42px] items-center justify-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-4 py-2 text-sm font-medium text-amber-900 hover:bg-amber-100 disabled:opacity-60 sm:min-h-0"
                    >
                      <Flag className="h-4 w-4" aria-hidden="true" />
                      Needs Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDecision("rejected")}
                      disabled={submitting !== null}
                      className="inline-flex min-h-[42px] items-center justify-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-100 disabled:opacity-60 sm:min-h-0"
                    >
                      <XCircle className="h-4 w-4" aria-hidden="true" />
                      Reject
                    </button>
                  </div>
                </div>

                <div className="mt-6 border-t border-slate-100 pt-5">
                  <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                    <History className="h-3.5 w-3.5" aria-hidden="true" />
                    Audit History ({history.length})
                  </div>

                  {loadingHistory ? (
                    <p className="mt-2 text-xs text-slate-500">Loading history...</p>
                  ) : history.length === 0 ? (
                    <p className="mt-2 text-xs text-slate-500">No review actions recorded yet.</p>
                  ) : (
                    <ul className="mt-3 space-y-2">
                      {history.map((entry) => (
                        <li
                          key={entry.id}
                          className="rounded-lg border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-xs text-slate-700"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-semibold text-slate-900">
                              {REVIEW_DECISION_LABELS[entry.decision]}
                              {entry.reviewer_id ? ` · ${entry.reviewer_id}` : ""}
                            </span>
                            <span className="text-[11px] text-slate-500">
                              {new Date(entry.reviewed_at).toLocaleString()}
                            </span>
                          </div>
                          {entry.comments ? (
                            <p className="mt-1 text-slate-600">{entry.comments}</p>
                          ) : null}
                          {entry.updated_content ? (
                            <p className="mt-1 text-[11px] text-orange-700">
                              Content updated (previous text preserved in audit history).
                            </p>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            ) : null}
          </section>
        </div>
      ) : null}
    </div>
  );
}
