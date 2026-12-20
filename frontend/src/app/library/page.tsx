import { BookOpen } from "lucide-react";
import { ModulePlaceholder } from "@/components/ui/ModulePlaceholder";

export default function KnowledgeLibraryPage() {
  return (
    <ModulePlaceholder
      title="Knowledge Library"
      description="Explore extracted agricultural text chunks, tables, figures, and structured facts linked to their original source pages."
      icon={BookOpen}
      stepNote="Knowledge search and pgvector indexing will be implemented after database setup"
      plannedFeatures={[
        "Keyword and semantic search across thousands of documents",
        "Filter by crop, topic, document type, and review status",
        "View source document title and exact page numbers on every record",
        "Inspect extracted tables and image/diagram captions",
      ]}
    />
  );
}
