import type { LucideIcon } from "lucide-react";
import {
  BookOpen,
  ClipboardCheck,
  FileText,
  FlaskConical,
  LayoutDashboard,
  ListTodo,
  Settings,
  Upload,
} from "lucide-react";

export interface NavItem {
  label: string;
  href: string;
  icon: LucideIcon;
  description: string;
}

export const NAVIGATION_ITEMS: NavItem[] = [
  {
    label: "Dashboard",
    href: "/",
    icon: LayoutDashboard,
    description: "System overview and live backend connectivity status",
  },
  {
    label: "Document Upload",
    href: "/upload",
    icon: Upload,
    description: "Upload agricultural PDFs, books, papers, and technical documents",
  },
  {
    label: "Processing Queue",
    href: "/queue",
    icon: ListTodo,
    description: "Monitor document parsing, extraction, and indexing jobs",
  },
  {
    label: "Knowledge Library",
    href: "/library",
    icon: BookOpen,
    description: "Browse and search extracted knowledge with page references",
  },
  {
    label: "Knowledge Review Centre",
    href: "/review",
    icon: ClipboardCheck,
    description: "Review, edit, approve, or reject extracted knowledge records",
  },
  {
    label: "Source Library",
    href: "/sources",
    icon: FileText,
    description: "Manage original source documents and publication metadata",
  },
  {
    label: "AI Knowledge Testing",
    href: "/testing",
    icon: FlaskConical,
    description: "Test retrieval quality and citation-grounded answers",
  },
  {
    label: "Settings",
    href: "/settings",
    icon: Settings,
    description: "Inspect integration readiness and system configuration",
  },
];
