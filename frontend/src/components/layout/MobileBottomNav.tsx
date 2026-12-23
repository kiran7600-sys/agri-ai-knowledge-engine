"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  FileText,
  FlaskConical,
  LayoutDashboard,
  Menu,
  Upload,
} from "lucide-react";

interface MobileBottomNavProps {
  onOpenMore: () => void;
}

const PRIMARY_ITEMS = [
  { label: "Home", href: "/", icon: LayoutDashboard },
  { label: "AI Test", href: "/testing", icon: FlaskConical },
  { label: "Sources", href: "/sources", icon: FileText },
  { label: "Upload", href: "/upload", icon: Upload },
];

export function MobileBottomNav({ onOpenMore }: MobileBottomNavProps) {
  const pathname = usePathname();

  return (
    <nav
      aria-label="Mobile navigation"
      className="pb-safe fixed inset-x-0 bottom-0 z-30 border-t border-slate-200 bg-white/95 backdrop-blur lg:hidden"
    >
      <div className="grid h-16 grid-cols-5 items-center">
        {PRIMARY_ITEMS.map((item) => {
          const isActive =
            item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`flex h-full flex-col items-center justify-center gap-0.5 text-[11px] font-medium transition-colors ${
                isActive ? "text-orange-600" : "text-slate-500 active:text-slate-800"
              }`}
            >
              <Icon className="h-5 w-5" aria-hidden="true" />
              <span className="truncate">{item.label}</span>
            </Link>
          );
        })}

        <button
          type="button"
          onClick={onOpenMore}
          className="flex h-full flex-col items-center justify-center gap-0.5 text-[11px] font-medium text-slate-500 transition-colors active:text-slate-800"
          aria-label="Open full menu"
        >
          <Menu className="h-5 w-5" aria-hidden="true" />
          <span>More</span>
        </button>
      </div>
    </nav>
  );
}
