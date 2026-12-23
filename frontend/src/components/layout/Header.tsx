"use client";

import { usePathname } from "next/navigation";
import { Menu } from "lucide-react";
import { NAVIGATION_ITEMS } from "@/config/navigation";
import { StatusBadge } from "@/components/ui/StatusBadge";

interface HeaderProps {
  onOpenMobileMenu: () => void;
}

export function Header({ onOpenMobileMenu }: HeaderProps) {
  const pathname = usePathname();
  const activeItem =
    NAVIGATION_ITEMS.find((item) =>
      item.href === "/" ? pathname === "/" : pathname.startsWith(item.href)
    ) ?? NAVIGATION_ITEMS[0];

  return (
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center justify-between gap-2 border-b border-slate-200 bg-white/95 px-3 backdrop-blur sm:h-16 sm:px-6">
      <div className="flex min-w-0 items-center gap-2 sm:gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="-ml-1 shrink-0 rounded-lg p-2 text-slate-600 hover:bg-slate-100 hover:text-slate-900 lg:hidden"
          aria-label="Open navigation menu"
        >
          <Menu className="h-5 w-5" />
        </button>
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-slate-900 sm:text-base">
            {activeItem.label}
          </p>
          <p className="hidden truncate text-xs text-slate-500 sm:block">
            {activeItem.description}
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2">
        <StatusBadge label="v0.5.0" tone="neutral" />
      </div>
    </header>
  );
}
