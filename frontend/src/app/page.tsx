import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { BackendStatusCard } from "@/components/system/BackendStatusCard";
import { DashboardMetricsStrip } from "@/components/system/DashboardMetricsStrip";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { NAVIGATION_ITEMS } from "@/config/navigation";

export default function DashboardPage() {
  const modules = NAVIGATION_ITEMS.filter((item) => item.href !== "/");

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs sm:p-8">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Agri AI Knowledge Engine
            </h1>
            <p className="mt-1.5 max-w-2xl text-sm text-slate-600">
              Central workspace for collecting, processing, reviewing, and organising
              agricultural books, research papers, technical publications, tables, and diagrams.
            </p>
          </div>
          <StatusBadge label="Step 5 · AI Testing Ready" tone="brand" />
        </div>
      </section>

      <DashboardMetricsStrip />

      <BackendStatusCard />

      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
            System Modules
          </h2>
          <span className="text-xs text-slate-500">
            Live counts loaded directly from Supabase PostgreSQL
          </span>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {modules.map((item) => {
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className="group rounded-xl border border-slate-200 bg-white p-5 transition-colors hover:border-orange-300 hover:bg-orange-50/20"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-orange-50 text-orange-600">
                    <Icon className="h-5 w-5" aria-hidden="true" />
                  </div>
                  <ArrowRight
                    className="h-4 w-4 text-slate-300 transition-transform group-hover:translate-x-0.5 group-hover:text-orange-500"
                    aria-hidden="true"
                  />
                </div>
                <h3 className="mt-4 text-sm font-semibold text-slate-900">{item.label}</h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">{item.description}</p>
              </Link>
            );
          })}
        </div>
      </section>
    </div>
  );
}
