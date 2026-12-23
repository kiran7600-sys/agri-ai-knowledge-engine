"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  ListTodo,
  RefreshCw,
  RotateCcw,
  ScrollText,
  X,
} from "lucide-react";
import {
  fetchProcessingJobDetail,
  fetchProcessingJobs,
  retryProcessingJob,
} from "@/lib/api-client";
import type {
  JobStatus,
  ProcessingJob,
  ProcessingJobDetail,
} from "@/types/api";
import { StatusBadge } from "@/components/ui/StatusBadge";

function jobTone(status: JobStatus): "neutral" | "success" | "warning" | "error" | "brand" {
  switch (status) {
    case "completed":
      return "success";
    case "running":
    case "queued":
      return "brand";
    case "failed":
      return "error";
    default:
      return "neutral";
  }
}

export default function ProcessingQueuePage() {
  const [jobs, setJobs] = useState<ProcessingJob[]>([]);
  const [total, setTotal] = useState(0);
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [selectedJob, setSelectedJob] = useState<ProcessingJobDetail | null>(null);
  const [loadingLogs, setLoadingLogs] = useState(false);

  const loadJobs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchProcessingJobs({
        status: statusFilter || undefined,
        limit: 50,
        offset: 0,
      });
      setJobs(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load processing queue.");
      setJobs([]);
      setTotal(0);
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadJobs();
  }, [loadJobs]);

  // Poll automatically while any job is queued or running
  const hasActiveJobs = jobs.some((j) => j.job_status === "queued" || j.job_status === "running");
  useEffect(() => {
    if (!hasActiveJobs) return;
    const timer = setInterval(() => {
      void loadJobs();
    }, 3000);
    return () => clearInterval(timer);
  }, [hasActiveJobs, loadJobs]);

  async function openLogs(jobId: string) {
    setLoadingLogs(true);
    try {
      const detail = await fetchProcessingJobDetail(jobId);
      setSelectedJob(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load job logs.");
    } finally {
      setLoadingLogs(false);
    }
  }

  async function handleRetry(jobId: string) {
    setRetryingId(jobId);
    setError(null);
    try {
      await retryProcessingJob(jobId);
      await loadJobs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Retry failed.");
    } finally {
      setRetryingId(null);
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-orange-50 text-orange-600">
              <ListTodo className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-slate-900">Processing Queue</h1>
              <p className="mt-0.5 text-sm text-slate-600">
                Track Docling parsing, table extraction, chunking, and storage jobs with full
                stage logs.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 sm:flex sm:items-center">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter jobs by status"
              className="rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2"
            >
              <option value="">All statuses</option>
              <option value="queued">Queued</option>
              <option value="running">Running</option>
              <option value="completed">Completed</option>
              <option value="failed">Failed</option>
            </select>
            <button
              type="button"
              onClick={() => void loadJobs()}
              disabled={loading}
              className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60 sm:py-2"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
              Refresh
            </button>
          </div>
        </div>
      </section>

      {error ? (
        <div className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" aria-hidden="true" />
          <p>{error}</p>
        </div>
      ) : null}

      <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-3.5">
          <p className="text-xs font-medium text-slate-600">
            {loading ? "Loading..." : `${total} job${total === 1 ? "" : "s"}`}
            {hasActiveJobs ? " · Auto-refreshing every 3s" : ""}
          </p>
        </div>

        {!loading && !error && jobs.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <ListTodo className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
            <p className="mt-3 text-sm font-medium text-slate-900">No processing jobs yet</p>
            <p className="mt-1 text-xs text-slate-500">
              Open the{" "}
              <Link href="/sources" className="font-medium text-orange-600 underline">
                Source Library
              </Link>{" "}
              and click <strong>Process</strong> on any uploaded document.
            </p>
          </div>
        ) : null}

        {jobs.length > 0 ? (
          <>
            {/* Mobile card layout */}
            <ul className="divide-y divide-slate-100 md:hidden">
              {jobs.map((job) => (
                <li key={job.id} className="space-y-3 p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="break-words text-sm font-semibold text-slate-900">
                        {job.source_title ?? "Untitled document"}
                      </p>
                      <p className="mt-0.5 break-all text-xs text-slate-500">
                        {job.source_file_name ?? job.source_document_id}
                      </p>
                    </div>
                    <div className="shrink-0">
                      <StatusBadge label={job.job_status} tone={jobTone(job.job_status)} />
                    </div>
                  </div>

                  <div>
                    <div className="flex items-center justify-between text-xs text-slate-600">
                      <span>{job.current_stage}</span>
                      <span>
                        {job.progress_percent}% · Attempt {job.attempt_count}
                      </span>
                    </div>
                    <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-slate-200">
                      <div
                        className={`h-full rounded-full transition-all ${
                          job.job_status === "failed" ? "bg-red-500" : "bg-orange-500"
                        }`}
                        style={{ width: `${job.progress_percent}%` }}
                      />
                    </div>
                  </div>

                  {job.error_message ? (
                    <p className="break-words rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                      {job.error_code ? `${job.error_code}: ` : ""}
                      {job.error_message}
                    </p>
                  ) : null}

                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => void openLogs(job.id)}
                      disabled={loadingLogs}
                      className="inline-flex min-h-[40px] flex-1 items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:border-orange-300 hover:text-orange-700"
                    >
                      <ScrollText className="h-3.5 w-3.5" aria-hidden="true" />
                      Logs
                    </button>
                    {job.job_status === "failed" || job.job_status === "cancelled" ? (
                      <button
                        type="button"
                        onClick={() => void handleRetry(job.id)}
                        disabled={retryingId === job.id}
                        className="inline-flex min-h-[40px] flex-1 items-center justify-center gap-1.5 rounded-lg bg-orange-600 px-3 py-2 text-xs font-medium text-white hover:bg-orange-700 disabled:opacity-60"
                      >
                        <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                        Retry
                      </button>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>

            {/* Desktop table layout */}
            <div className="hidden overflow-x-auto md:block">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-6 py-3">Document</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Stage / Progress</th>
                    <th className="px-4 py-3">Attempts</th>
                    <th className="px-4 py-3">Pipeline</th>
                    <th className="px-6 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {jobs.map((job) => (
                    <tr key={job.id} className="hover:bg-slate-50/70">
                      <td className="px-6 py-4">
                        <p className="font-medium text-slate-900">
                          {job.source_title ?? "Untitled document"}
                        </p>
                        <p className="mt-0.5 text-xs text-slate-500">
                          {job.source_file_name ?? job.source_document_id}
                        </p>
                        {job.error_message ? (
                          <p className="mt-1 max-w-md truncate text-xs text-red-600">
                            {job.error_code ? `${job.error_code}: ` : ""}
                            {job.error_message}
                          </p>
                        ) : null}
                      </td>
                      <td className="px-4 py-4">
                        <StatusBadge label={job.job_status} tone={jobTone(job.job_status)} />
                      </td>
                      <td className="px-4 py-4">
                        <div className="w-36">
                          <div className="flex items-center justify-between text-xs text-slate-600">
                            <span>{job.current_stage}</span>
                            <span>{job.progress_percent}%</span>
                          </div>
                          <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                            <div
                              className={`h-full rounded-full transition-all ${
                                job.job_status === "failed" ? "bg-red-500" : "bg-orange-500"
                              }`}
                              style={{ width: `${job.progress_percent}%` }}
                            />
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-4 text-xs text-slate-600">{job.attempt_count}</td>
                      <td className="px-4 py-4 text-xs text-slate-600">
                        {job.pipeline_version ?? "—"}
                      </td>
                      <td className="px-6 py-4 text-right">
                        <div className="inline-flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => void openLogs(job.id)}
                            disabled={loadingLogs}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:border-orange-300 hover:text-orange-700"
                          >
                            <ScrollText className="h-3.5 w-3.5" aria-hidden="true" />
                            Logs
                          </button>
                          {job.job_status === "failed" || job.job_status === "cancelled" ? (
                            <button
                              type="button"
                              onClick={() => void handleRetry(job.id)}
                              disabled={retryingId === job.id}
                              className="inline-flex items-center gap-1.5 rounded-lg bg-orange-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-orange-700 disabled:opacity-60"
                            >
                              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                              Retry
                            </button>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : null}
      </section>

      {selectedJob ? (
        <div className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/40 p-0 sm:items-center sm:p-4">
          <div className="pb-safe flex max-h-[88vh] w-full max-w-2xl flex-col rounded-t-2xl bg-white shadow-xl sm:rounded-xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3.5 sm:px-6 sm:py-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Job Logs · {selectedJob.source_title ?? selectedJob.id.slice(0, 8)}
                </h2>
                <p className="text-xs text-slate-500">
                  Status: {selectedJob.job_status} · Stage: {selectedJob.current_stage} (
                  {selectedJob.progress_percent}%)
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedJob(null)}
                className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
                aria-label="Close logs dialog"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="flex-1 space-y-2.5 overflow-y-auto p-6">
              {selectedJob.logs.length === 0 ? (
                <p className="text-sm text-slate-500">No logs recorded yet.</p>
              ) : (
                selectedJob.logs.map((log) => (
                  <div
                    key={log.id}
                    className={`rounded-lg border px-4 py-2.5 text-xs ${
                      log.level === "ERROR"
                        ? "border-red-200 bg-red-50 text-red-900"
                        : log.level === "WARNING"
                          ? "border-amber-200 bg-amber-50 text-amber-900"
                          : "border-slate-200 bg-slate-50 text-slate-800"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 font-medium">
                      <span>
                        [{log.level}] {log.stage}
                      </span>
                      <span className="text-[11px] font-normal text-slate-500">
                        {new Date(log.created_at).toLocaleString()}
                      </span>
                    </div>
                    <p className="mt-1 whitespace-pre-wrap">{log.message}</p>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
