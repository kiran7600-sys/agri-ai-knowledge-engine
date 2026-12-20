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
    <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between border-b border-slate-200 bg-white/95 px-4 backdrop-blur sm:px-6">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 hover:text-slate-900 lg:hidden"
          aria-label="Open navigation menu"
        >
          <Menu className="h-5 w-5" />
        </button>
        <div>
          <p className="text-sm font-semibold text-slate-900 sm:text-base">{activeItem.label}</p>
          <p className="hidden text-xs text-slate-500 sm:block">{activeItem.description}</p>
        </div>
      </div>

      <div className="flex items-center gap-2">
        <StatusBadge label="v0.1.0 Skeleton" tone="neutral" />
      </div>
    </header>
  );
}
