import { ClipboardCheck } from "lucide-react";
import { ModulePlaceholder } from "@/components/ui/ModulePlaceholder";

export default function KnowledgeReviewPage() {
  return (
    <ModulePlaceholder
      title="Knowledge Review Centre"
      description="Human-in-the-loop quality control for reviewing, correcting, approving, or rejecting extracted knowledge records."
      icon={ClipboardCheck}
      stepNote="Review workflows and audit history tables will be connected in a later step"
      plannedFeatures={[
        "Side-by-side comparison of extracted content and source page reference",
        "Approve, request edits, or reject extracted knowledge records",
        "Full audit trail of edits, reviewer notes, and decisions",
        "Bulk filtering for pending or flagged items",
      ]}
    />
  );
}
