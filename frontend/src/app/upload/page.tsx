"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { AlertCircle, CheckCircle2, FileUp, Info, Upload } from "lucide-react";
import {
  ApiClientError,
  fetchSystemInfo,
  uploadDocumentDirect,
} from "@/lib/api-client";
import {
  DOCUMENT_TYPE_LABELS,
  type DocumentType,
  type SourceDocument,
  type SystemInfoResponse,
} from "@/types/api";
import { StatusBadge } from "@/components/ui/StatusBadge";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function DocumentUploadPage() {
  const [sysInfo, setSysInfo] = useState<SystemInfoResponse | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [documentType, setDocumentType] = useState<DocumentType>("research_paper");
  const [author, setAuthor] = useState("");
  const [publisher, setPublisher] = useState("");
  const [publicationYear, setPublicationYear] = useState("");
  const [edition, setEdition] = useState("");
  const [language, setLanguage] = useState("en");
  const [description, setDescription] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [uploadStage, setUploadStage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploadedDoc, setUploadedDoc] = useState<SourceDocument | null>(null);

  useEffect(() => {
    fetchSystemInfo()
      .then(setSysInfo)
      .catch(() => setSysInfo(null));
  }, []);

  const maxSizeMb = sysInfo?.integrations.max_upload_size_mb ?? 50;
  const allowedExts = sysInfo?.integrations.allowed_upload_extensions ?? [
    ".csv",
    ".docx",
    ".jpeg",
    ".jpg",
    ".md",
    ".pdf",
    ".png",
    ".txt",
    ".webp",
    ".xlsx",
  ];
  const backendReady =
    sysInfo === null
      ? null
      : sysInfo.integrations.database_configured && sysInfo.integrations.storage_configured;

  function handleFileChange(selected: File | null) {
    setFile(selected);
    setError(null);
    if (selected && !title.trim()) {
      const base = selected.name.replace(/\.[^/.]+$/, "").replace(/[_-]+/g, " ").trim();
      setTitle(base);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setUploadedDoc(null);

    if (!file) {
      setError("Please select a document file to upload.");
      return;
    }
    if (!title.trim()) {
      setError("Please enter a document title.");
      return;
    }

    setSubmitting(true);
    setUploadStage("Preparing upload...");
    try {
      const parsedYear = publicationYear.trim() ? Number(publicationYear.trim()) : null;
      const created = await uploadDocumentDirect(
        file,
        {
          title: title.trim(),
          document_type: documentType,
          language: language.trim() || "en",
          author: author.trim() || null,
          publisher: publisher.trim() || null,
          publication_year: parsedYear && Number.isFinite(parsedYear) ? parsedYear : null,
          edition: edition.trim() || null,
          description: description.trim() || null,
        },
        setUploadStage
      );
      setUploadedDoc(created);
      setFile(null);
      setTitle("");
      setAuthor("");
      setPublisher("");
      setPublicationYear("");
      setEdition("");
      setDescription("");
    } catch (err) {
      if (err instanceof ApiClientError) {
        setError(err.message);
      } else {
        setError(err instanceof Error ? err.message : "Upload failed.");
      }
    } finally {
      setSubmitting(false);
      setUploadStage(null);
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-orange-50 text-orange-600">
              <Upload className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-slate-900">Document Upload</h1>
              <p className="mt-0.5 text-sm text-slate-600">
                Upload original agricultural documents to private Supabase Storage and register
                their metadata. Original files are preserved intact and deduplicated by SHA-256 hash.
              </p>
            </div>
          </div>
          <StatusBadge
            label={backendReady ? "Storage & DB Ready" : "Setup Required"}
            tone={backendReady ? "success" : "warning"}
          />
        </div>

        {backendReady === false ? (
          <div className="mt-5 flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            <Info className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" aria-hidden="true" />
            <div>
              <p className="font-medium">Supabase credentials still needed for live uploads</p>
              <p className="mt-0.5 text-xs text-amber-800">
                Add <code className="rounded bg-white px-1 py-0.5">DATABASE_URL</code> and{" "}
                <code className="rounded bg-white px-1 py-0.5">SUPABASE_SERVICE_ROLE_KEY</code> in{" "}
                <code className="rounded bg-white px-1 py-0.5">backend/.env</code>, apply the SQL
                migrations in <code className="rounded bg-white px-1 py-0.5">supabase/migrations/</code>,
                and restart the backend. Check status anytime in{" "}
                <Link href="/settings" className="font-medium underline hover:text-amber-950">
                  Settings
                </Link>
                .
              </p>
            </div>
          </div>
        ) : null}
      </section>

      {uploadedDoc ? (
        <div className="flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" aria-hidden="true" />
          <div className="space-y-1">
            <p className="font-semibold">Document uploaded and registered</p>
            <p className="text-xs text-emerald-800">
              <span className="font-medium">{uploadedDoc.title}</span> ({uploadedDoc.file_name},{" "}
              {formatBytes(uploadedDoc.file_size_bytes)}) saved to{" "}
              <code className="break-all rounded bg-white px-1 py-0.5">{uploadedDoc.storage_path}</code>.
            </p>
            <Link
              href="/sources"
              className="inline-block pt-1 text-xs font-medium text-emerald-900 underline hover:text-emerald-700"
            >
              View in Source Library →
            </Link>
          </div>
        </div>
      ) : null}

      {error ? (
        <div className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" aria-hidden="true" />
          <p>{error}</p>
        </div>
      ) : null}

      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="space-y-6 rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-6"
      >
        <div>
          <label className="block text-sm font-medium text-slate-900">
            Select Document <span className="text-red-500">*</span>
          </label>
          <label className="mt-2 flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50/70 px-6 py-8 text-center transition-colors hover:border-orange-400 hover:bg-orange-50/30">
            <FileUp className="h-8 w-8 text-orange-500" aria-hidden="true" />
            <span className="mt-2 text-sm font-medium text-slate-800">
              {file ? file.name : "Click to choose a file"}
            </span>
            <span className="mt-1 text-xs text-slate-500">
              {file
                ? `${formatBytes(file.size)} · Click to replace`
                : `Allowed: ${allowedExts.join(", ")} · Max ${maxSizeMb} MB`}
            </span>
            <input
              type="file"
              accept={allowedExts.join(",")}
              className="sr-only"
              onChange={(e) => handleFileChange(e.target.files?.[0] ?? null)}
            />
          </label>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label htmlFor="doc-title" className="block text-sm font-medium text-slate-700">
              Document Title <span className="text-red-500">*</span>
            </label>
            <input
              id="doc-title"
              type="text"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Rice Integrated Pest Management Handbook"
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-base text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2 sm:text-sm"
            />
          </div>

          <div>
            <label htmlFor="doc-type" className="block text-sm font-medium text-slate-700">
              Document Type
            </label>
            <select
              id="doc-type"
              value={documentType}
              onChange={(e) => setDocumentType(e.target.value as DocumentType)}
              className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-base text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2 sm:text-sm"
            >
              {Object.entries(DOCUMENT_TYPE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="doc-language" className="block text-sm font-medium text-slate-700">
              Language Code
            </label>
            <input
              id="doc-language"
              type="text"
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              placeholder="en"
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-base text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2 sm:text-sm"
            />
          </div>

          <div>
            <label htmlFor="doc-author" className="block text-sm font-medium text-slate-700">
              Author(s)
            </label>
            <input
              id="doc-author"
              type="text"
              value={author}
              onChange={(e) => setAuthor(e.target.value)}
              placeholder="e.g., FAO, ICAR, or researcher name"
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-base text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2 sm:text-sm"
            />
          </div>

          <div>
            <label htmlFor="doc-publisher" className="block text-sm font-medium text-slate-700">
              Publisher / Institution
            </label>
            <input
              id="doc-publisher"
              type="text"
              value={publisher}
              onChange={(e) => setPublisher(e.target.value)}
              placeholder="e.g., Ministry of Agriculture"
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-base text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2 sm:text-sm"
            />
          </div>

          <div>
            <label htmlFor="doc-year" className="block text-sm font-medium text-slate-700">
              Publication Year
            </label>
            <input
              id="doc-year"
              type="number"
              min={1800}
              max={2200}
              value={publicationYear}
              onChange={(e) => setPublicationYear(e.target.value)}
              placeholder="e.g., 2024"
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-base text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2 sm:text-sm"
            />
          </div>

          <div>
            <label htmlFor="doc-edition" className="block text-sm font-medium text-slate-700">
              Edition / Version
            </label>
            <input
              id="doc-edition"
              type="text"
              value={edition}
              onChange={(e) => setEdition(e.target.value)}
              placeholder="e.g., 2nd Edition"
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-base text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2 sm:text-sm"
            />
          </div>

          <div className="sm:col-span-2">
            <label htmlFor="doc-desc" className="block text-sm font-medium text-slate-700">
              Summary / Notes
            </label>
            <textarea
              id="doc-desc"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional description of crops, regions, or topics covered..."
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-base text-slate-900 focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-500/20 sm:py-2 sm:text-sm"
            />
          </div>
        </div>

        <div className="flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-xs text-slate-500">
            Note: Docling parsing and AI indexing run in a later step. This step stores and
            registers the original document safely.
          </p>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-orange-600 px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-orange-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Upload className="h-4 w-4" aria-hidden="true" />
            {submitting ? (uploadStage ?? "Uploading...") : "Upload Document"}
          </button>
        </div>
      </form>
    </div>
  );
}
