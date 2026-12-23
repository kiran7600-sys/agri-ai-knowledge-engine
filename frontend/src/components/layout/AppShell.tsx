"use client";

import { useState, type ReactNode } from "react";
import { AdminAuthGate } from "@/components/auth/AdminAuthGate";
import { Header } from "@/components/layout/Header";
import { MobileBottomNav } from "@/components/layout/MobileBottomNav";
import { Sidebar } from "@/components/layout/Sidebar";

interface AppShellProps {
  children: ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  return (
    <AdminAuthGate>
      <div className="flex min-h-screen bg-slate-50/50">
        <Sidebar
          mobileOpen={mobileMenuOpen}
          onCloseMobile={() => setMobileMenuOpen(false)}
        />
        <div className="flex min-w-0 flex-1 flex-col">
          <Header onOpenMobileMenu={() => setMobileMenuOpen(true)} />
          <main className="mx-auto w-full max-w-6xl flex-1 p-3.5 pb-24 sm:p-6 sm:pb-24 lg:p-8 lg:pb-8">
            {children}
          </main>
        </div>
        <MobileBottomNav onOpenMore={() => setMobileMenuOpen(true)} />
      </div>
    </AdminAuthGate>
  );
}
