"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Database,
  Download,
  FileText,
  FlaskConical,
  History,
  Info,
  Search,
  Sparkles,
} from "lucide-react";
import {
  fetchAIStatus,
  fetchDocumentDownloadUrl,
  fetchRetrievalTestLogs,
  indexMissingEmbeddings,
  runRetrievalTest,
} from "@/lib/api-client";
import {
  RECORD_TYPE_LABELS,
  REVIEW_STATUS_LABELS,
  type AIStatusResponse,
  type RetrievalMode,
  type RetrievalTestLogItem,
  type RetrievalTestResponse,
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

export default function AiTestingPage() {
  const [aiStatus, setAiStatus] = useState<AIStatusResponse | null>(null);
  const [logs, setLogs] = useState<RetrievalTestLogItem[]>([]);
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<RetrievalMode>("auto");
  const [approvedOnly, setApprovedOnly] = useState(false);
  const [topK, setTopK] = useState(5);
  const [generateAnswer, setGenerateAnswer] = useState(true);

  const [running, setRunning] = useState(false);
  const [indexing, setIndexing] = useState(false);
  const [openingDocId, setOpeningDocId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [result, setResult] = useState<RetrievalTestResponse | null>(null);
  const [showRejected, setShowRejected] = useState(false);

  const loadMetadata = useCallback(async () => {
    try {
      const [statusData, logsData] = await Promise.all([
        fetchAIStatus(),
        fetchRetrievalTestLogs(15),
      ]);
      setAiStatus(statusData);
      setLogs(logsData.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load AI configuration status.");
    }
  }, []);

  useEffect(() => {
    void loadMetadata();
  }, [loadMetadata]);

  async function handleIndexEmbeddings() {
    setIndexing(true);
    setError(null);
    setNotice(null);
    try {
      const res = await indexMissingEmbeddings({ approved_only: approvedOnly, limit: 50 });
      setNotice(
        res.message ??
          `Indexed ${res.indexed_count} record(s) using ${res.provider} / ${res.model} (${res.dimensions} dims).`
      );
      await loadMetadata();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Embedding indexing failed.");
    } finally {
      setIndexing(false);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!query.trim()) {
      setError("Enter an agricultural question or keyword to test retrieval.");
      return;
    }
    setRunning(true);
    setError(null);
    setNotice(null);
    try {
      const res = await runRetrievalTest({
        query: query.trim(),
        mode,
        approved_only: approvedOnly,
        top_k: topK,
        generate_answer: generateAnswer,
      });
      setResult(res);
      await loadMetadata();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Knowledge test query failed.");
    } finally {
      setRunning(false);
    }
  }

  async function handleOpenOriginal(docId: string) {
    setOpeningDocId(docId);
    try {
      const res = await fetchDocumentDownloadUrl(docId);
      window.open(res.download_url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open original document.");
    } finally {
      setOpeningDocId(null);
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-orange-50 text-orange-600">
              <FlaskConical className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-slate-900">AI Knowledge Testing</h1>
              <p className="mt-0.5 text-sm text-slate-600">
                Test keyword, vector (`pgvector`), and hybrid retrieval plus citation-grounded LLM
                answers against your agricultural knowledge base.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => void handleIndexEmbeddings()}
            disabled={indexing || !aiStatus?.embedding_configured}
            className="inline-flex shrink-0 items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:border-orange-300 hover:text-orange-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Database className="h-4 w-4" aria-hidden="true" />
            {indexing ? "Indexing..." : "Index Embeddings"}
          </button>
        </div>

        {aiStatus ? (
          <div className="mt-5 grid gap-3 sm:grid-cols-3">
            <div className="rounded-lg border border-slate-200 bg-slate-50/70 px-4 py-3 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-slate-700">Hosted LLM</span>
                <StatusBadge
                  label={aiStatus.llm_configured ? "Configured" : "Not configured"}
                  tone={aiStatus.llm_configured ? "success" : "neutral"}
                />
              </div>
              <p className="mt-1 text-slate-500">
                {aiStatus.llm_configured
                  ? `${aiStatus.llm_provider} · ${aiStatus.llm_model}`
                  : `Supports: ${aiStatus.supported_llm_providers.join(", ")}`}
              </p>
            </div>

            <div className="rounded-lg border border-slate-200 bg-slate-50/70 px-4 py-3 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-slate-700">Embeddings</span>
                <StatusBadge
                  label={aiStatus.embedding_configured ? "Configured" : "Not configured"}
                  tone={aiStatus.embedding_configured ? "success" : "neutral"}
                />
              </div>
              <p className="mt-1 text-slate-500">
                {aiStatus.embedding_configured
                  ? `${aiStatus.embedding_provider} · ${aiStatus.embedding_model} (${aiStatus.embedding_dimensions}d)`
                  : `Supports: ${aiStatus.supported_embedding_providers.join(", ")}`}
              </p>
            </div>

            <div className="rounded-lg border border-slate-200 bg-slate-50/70 px-4 py-3 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-slate-700">Vector Index</span>
                <StatusBadge
                  label={`${aiStatus.schema_vector_dimensions} dims`}
                  tone="brand"
                />
              </div>
              <p className="mt-1 text-slate-500">
                {aiStatus.indexed_embeddings_count} indexed / {aiStatus.eligible_records_count}{" "}
                eligible ({aiStatus.approved_records_count} approved)
              </p>
            </div>
          </div>
        ) : null}

        {aiStatus &&
        aiStatus.embedding_configured &&
        aiStatus.indexed_embeddings_count === 0 &&
        aiStatus.eligible_records_count > 0 ? (
          <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-orange-200 bg-orange-50 px-4 py-3 text-xs text-orange-950">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-orange-600" aria-hidden="true" />
            <p>
              <strong>{aiStatus.eligible_records_count} knowledge record(s) are not indexed yet.</strong>{" "}
              {approvedOnly && aiStatus.approved_records_count === 0
                ? "All of them are pending review — uncheck 'Approved records only' or approve them in Knowledge Review Centre, then click "
                : "Click "}
              <strong>Index Embeddings</strong> above to enable semantic <code className="rounded bg-white px-1 py-0.5">pgvector</code> &amp; hybrid search.
            </p>
          </div>
        ) : null}

        {aiStatus && (!aiStatus.llm_configured || !aiStatus.embedding_configured) ? (
          <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
            <p>
              <strong>Keyword retrieval works right now without AI keys.</strong> To enable semantic{" "}
              <code className="rounded bg-white px-1 py-0.5">pgvector</code> search and grounded AI
              answers, set <code className="rounded bg-white px-1 py-0.5">AI_PROVIDER</code>,{" "}
              <code className="rounded bg-white px-1 py-0.5">AI_API_KEY</code>,{" "}
              <code className="rounded bg-white px-1 py-0.5">AI_MODEL</code> (and{" "}
              <code className="rounded bg-white px-1 py-0.5">EMBEDDING_*</code>) in{" "}
              <code className="rounded bg-white px-1 py-0.5">backend/.env</code> and restart the
              backend.
            </p>
          </div>
        ) : null}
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

      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6"
      >
        <div>
          <label htmlFor="test-query" className="block text-sm font-medium text-slate-900">
            Test Question or Search Query
          </label>
          <div className="mt-2 flex flex-col gap-3 sm:flex-row">
            <div className="relative flex-1">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
                aria-hidden="true"
              />
              <input
                id="test-query"
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="e.g., How does Alternate Wetting and Drying affect rice water usage?"
                className="w-full rounded-lg border border-slate-300 py-3 pl-9 pr-3 text-base text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2.5 sm:text-sm"
              />
            </div>
            <button
              type="submit"
              disabled={running}
              className="inline-flex min-h-[44px] items-center justify-center gap-2 rounded-lg bg-orange-600 px-5 py-2.5 text-sm font-medium text-white hover:bg-orange-700 disabled:opacity-60 sm:min-h-0"
            >
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              {running ? "Running..." : "Run Test"}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3 text-xs text-slate-700 sm:flex sm:flex-wrap sm:items-center sm:gap-4">
          <label className="flex flex-col gap-1 sm:flex-row sm:items-center sm:gap-2">
            <span>Mode</span>
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as RetrievalMode)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-900 focus:border-orange-500 focus:outline-none sm:py-1.5 sm:text-xs"
            >
              <option value="auto">Auto (Hybrid / Keyword)</option>
              <option value="keyword">Keyword Only</option>
              <option value="hybrid">Hybrid (Vector + Keyword)</option>
              <option value="vector">Vector Only</option>
            </select>
          </label>

          <label className="flex flex-col gap-1 sm:flex-row sm:items-center sm:gap-2">
            <span>Top K</span>
            <select
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-900 focus:border-orange-500 focus:outline-none sm:py-1.5 sm:text-xs"
            >
              {[3, 5, 8, 10].map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
            </select>
          </label>

          <label className="col-span-2 flex min-h-[32px] items-center gap-2 sm:col-span-1">
            <input
              type="checkbox"
              checked={approvedOnly}
              onChange={(e) => setApprovedOnly(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-orange-600 focus:ring-orange-500"
            />
            <span>Approved records only</span>
          </label>

          <label className="col-span-2 flex min-h-[32px] items-center gap-2 sm:col-span-1">
            <input
              type="checkbox"
              checked={generateAnswer}
              onChange={(e) => setGenerateAnswer(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-orange-600 focus:ring-orange-500"
            />
            <span>Generate grounded AI answer</span>
          </label>
        </div>
      </form>

      {result ? (
        <div className="space-y-5">
          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-slate-900">Response</h2>
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                <StatusBadge
                  label={
                    result.status === "insufficient_evidence"
                      ? "Insufficient Evidence"
                      : result.status === "partial_evidence"
                        ? "Partial Evidence"
                        : result.status === "answered"
                          ? "Grounded Answer"
                          : "Retrieval Only"
                  }
                  tone={
                    result.status === "insufficient_evidence" ||
                    result.status === "partial_evidence"
                      ? "warning"
                      : result.status === "answered"
                        ? "success"
                        : "neutral"
                  }
                />
                <StatusBadge label={`Mode: ${result.mode_used}`} tone="brand" />
                <span>{result.latency_ms} ms</span>
                {result.candidate_count ? (
                  <span>· {result.candidate_count} candidate(s) evaluated</span>
                ) : null}
                {result.answer_provider ? (
                  <span>
                    · {result.answer_provider} / {result.answer_model}
                  </span>
                ) : null}
              </div>
            </div>

            {result.concepts_evaluated && result.concepts_evaluated.length > 0 ? (
              <div className="mt-4 grid gap-2 sm:grid-cols-2">
                {result.concepts_evaluated.map((ce) => (
                  <div
                    key={ce.concept}
                    className={`rounded-lg border px-3.5 py-2.5 text-xs ${
                      ce.supported
                        ? "border-emerald-200 bg-emerald-50/70 text-emerald-900"
                        : "border-amber-200 bg-amber-50 text-amber-900"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 font-medium">
                      <span>{ce.concept}</span>
                      <StatusBadge
                        label={ce.supported ? "Supported" : "Missing Evidence"}
                        tone={ce.supported ? "success" : "warning"}
                      />
                    </div>
                    {ce.missing_note ? (
                      <p className="mt-1 text-[11px]">{ce.missing_note}</p>
                    ) : (
                      <p className="mt-1 text-[11px] text-emerald-800">
                        {ce.supporting_record_ids.length} supporting passage(s)
                      </p>
                    )}
                  </div>
                ))}
              </div>
            ) : null}

            {result.answer ? (
              <div className="mt-4 break-words whitespace-pre-wrap rounded-lg border border-orange-100 bg-orange-50/40 p-3.5 text-sm leading-relaxed text-slate-900 sm:p-4">
                {result.answer}
              </div>
            ) : null}

            {result.answer_status_note ? (
              <p
                className={`mt-3 rounded-lg border px-4 py-3 text-xs ${
                  result.status === "insufficient_evidence" ||
                  result.status === "partial_evidence"
                    ? "border-amber-200 bg-amber-50 text-amber-900"
                    : "border-slate-200 bg-slate-50 text-slate-600"
                }`}
              >
                {result.answer_status_note}
              </p>
            ) : null}

            {result.retrieval_query ? (
              <p className="mt-3 rounded-lg border border-blue-200 bg-blue-50/70 px-4 py-2.5 text-xs text-blue-900">
                Cross-lingual search query (English):{" "}
                <strong className="font-medium">{result.retrieval_query}</strong>
              </p>
            ) : null}

            {result.retrieval_note && !result.retrieval_query ? (
              <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
                {result.retrieval_note}
              </p>
            ) : null}
          </section>

          <section className="space-y-3">
            <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
              Selected Supporting Citations ({result.citations.length})
            </h2>

            {result.citations.length === 0 ? (
              <div className="rounded-xl border border-slate-200 bg-white px-6 py-8 text-center text-sm text-slate-500">
                {result.status === "insufficient_evidence"
                  ? "No sufficiently relevant supporting citations — unrelated candidates were excluded."
                  : "No matching knowledge records found for this query."}
              </div>
            ) : (
              result.citations.map((ch, idx) => (
                <article
                  key={ch.knowledge_record_id}
                  className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-orange-100 text-[11px] font-semibold text-orange-700">
                        {idx + 1}
                      </span>
                      <StatusBadge label={ch.match_method} tone="neutral" />
                      {ch.used_in_answer ? (
                        <StatusBadge label="Supports Answer" tone="success" />
                      ) : null}
                      <StatusBadge
                        label={REVIEW_STATUS_LABELS[ch.review_status]}
                        tone={reviewTone(ch.review_status)}
                      />
                      <StatusBadge
                        label={RECORD_TYPE_LABELS[ch.record_type]}
                        tone="neutral"
                      />
                      <span className="inline-flex items-center gap-1 font-medium text-slate-800">
                        <FileText className="h-3.5 w-3.5 text-orange-500" aria-hidden="true" />
                        {ch.source_title ?? ch.source_file_name ?? "Source document"}
                      </span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-700">
                        {formatPageRef(ch.page_start, ch.page_end)}
                      </span>
                      <span className="text-slate-500">
                        score {ch.score}
                        {ch.vector_score !== null && ch.vector_score !== undefined
                          ? ` · vec ${ch.vector_score}`
                          : ""}
                      </span>
                    </div>

                    <button
                      type="button"
                      onClick={() => void handleOpenOriginal(ch.source_document_id)}
                      disabled={openingDocId === ch.source_document_id}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:border-orange-300 hover:text-orange-700 disabled:opacity-60"
                    >
                      <Download className="h-3 w-3" aria-hidden="true" />
                      Original
                    </button>
                  </div>

                  {ch.title || ch.section_heading ? (
                    <h3 className="mt-3 text-sm font-semibold text-slate-900">
                      {ch.title ?? ch.section_heading}
                    </h3>
                  ) : null}

                  {ch.supporting_passage ? (
                    <blockquote className="mt-2.5 border-l-2 border-orange-400 bg-orange-50/40 px-3 py-2 text-xs italic text-slate-800">
                      &ldquo;{ch.supporting_passage}&rdquo;
                    </blockquote>
                  ) : null}

                  <p className="mt-2 line-clamp-4 whitespace-pre-wrap text-xs leading-relaxed text-slate-600">
                    {ch.content}
                  </p>
                </article>
              ))
            )}
          </section>

          {result.rejected_candidates && result.rejected_candidates.length > 0 ? (
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <button
                type="button"
                onClick={() => setShowRejected((prev) => !prev)}
                className="flex w-full items-center justify-between text-left text-xs font-semibold uppercase tracking-wide text-slate-500 hover:text-slate-800"
              >
                <span>Filtered / Rejected Candidates ({result.rejected_candidates.length})</span>
                <span>{showRejected ? "Hide" : "Show"}</span>
              </button>
              {showRejected ? (
                <ul className="mt-3 divide-y divide-slate-100 text-xs">
                  {result.rejected_candidates.map((rej) => (
                    <li key={rej.knowledge_record_id} className="space-y-1 py-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium text-slate-800">
                          {rej.source_title ?? "Source"} · {formatPageRef(rej.page_start, rej.page_end)}
                        </span>
                        <span className="text-[11px] text-slate-500">
                          score {rej.score}
                          {rej.vector_score !== null && rej.vector_score !== undefined
                            ? ` · vec ${rej.vector_score}`
                            : ""}
                        </span>
                      </div>
                      <p className="text-[11px] font-medium text-amber-800">{rej.reason}</p>
                      <p className="line-clamp-2 text-[11px] text-slate-500">{rej.preview}</p>
                    </li>
                  ))}
                </ul>
              ) : null}
            </section>
          ) : null}
        </div>
      ) : null}

      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
          <History className="h-3.5 w-3.5" aria-hidden="true" />
          Recent Retrieval Test Logs ({logs.length})
        </div>

        {logs.length === 0 ? (
          <p className="mt-3 text-xs text-slate-500">No retrieval test queries logged yet.</p>
        ) : (
          <ul className="mt-3 divide-y divide-slate-100 text-xs">
            {logs.map((item) => (
              <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <div>
                  <p className="font-medium text-slate-900">{item.query_text}</p>
                  <p className="text-[11px] text-slate-500">
                    {item.retrieved_count} citation{item.retrieved_count === 1 ? "" : "s"}
                    {item.provider ? ` · ${item.provider}` : ""}
                    {item.model_name ? ` / ${item.model_name}` : ""}
                    {item.latency_ms !== null ? ` · ${item.latency_ms} ms` : ""}
                  </p>
                </div>
                <span className="text-[11px] text-slate-400">
                  {new Date(item.created_at).toLocaleString()}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
