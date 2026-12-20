import type { LucideIcon } from "lucide-react";
import { StatusBadge } from "@/components/ui/StatusBadge";

interface ModulePlaceholderProps {
  title: string;
  description: string;
  icon: LucideIcon;
  plannedFeatures: string[];
  stepNote?: string;
}

export function ModulePlaceholder({
  title,
  description,
  icon: Icon,
  plannedFeatures,
  stepNote = "Scheduled for a later implementation step",
}: ModulePlaceholderProps) {
  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs sm:p-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex items-start gap-4">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-orange-50 text-orange-600">
              <Icon className="h-6 w-6" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-slate-900 sm:text-2xl">{title}</h1>
              <p className="mt-1 max-w-2xl text-sm text-slate-600">{description}</p>
            </div>
          </div>
          <StatusBadge label="Step 1 Skeleton" tone="brand" />
        </div>

        <div className="mt-6 rounded-lg border border-dashed border-orange-200 bg-orange-50/40 p-5">
          <p className="text-sm font-medium text-slate-900">No data connected yet</p>
          <p className="mt-1 text-sm text-slate-600">
            This module is intentionally unimplemented in Step 1 so the project stays clean and
            free of placeholder mock data. {stepNote}.
          </p>
        </div>

        <div className="mt-6">
          <h2 className="text-sm font-semibold text-slate-900">Planned Capabilities</h2>
          <ul className="mt-3 grid gap-2.5 sm:grid-cols-2">
            {plannedFeatures.map((feature) => (
              <li
                key={feature}
                className="flex items-start gap-2.5 rounded-lg border border-slate-100 bg-slate-50/60 px-3.5 py-2.5 text-sm text-slate-700"
              >
                <span
                  className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-orange-500"
                  aria-hidden="true"
                />
                <span>{feature}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
