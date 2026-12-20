import { ListTodo } from "lucide-react";
import { ModulePlaceholder } from "@/components/ui/ModulePlaceholder";

export default function ProcessingQueuePage() {
  return (
    <ModulePlaceholder
      title="Processing Queue"
      description="Track background document ingestion jobs from upload through Docling parsing, chunking, and vector indexing."
      icon={ListTodo}
      stepNote="The Docling pipeline and persistent job queue will be added in a later step"
      plannedFeatures={[
        "Live status per job (queued, parsing, chunking, embedding, completed, failed)",
        "Stage-by-stage progress and execution timestamps",
        "Explicit error details with safe retry controls",
        "Pipeline version tracking for reproducible reprocessing",
      ]}
    />
  );
}
