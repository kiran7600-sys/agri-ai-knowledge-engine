import { FileText } from "lucide-react";
import { ModulePlaceholder } from "@/components/ui/ModulePlaceholder";

export default function SourceLibraryPage() {
  return (
    <ModulePlaceholder
      title="Source Library"
      description="Manage the catalogue of original agricultural documents, publication metadata, versions, and preserved source files."
      icon={FileText}
      stepNote="Source catalogue persistence and original file downloads will be added later"
      plannedFeatures={[
        "Master registry of all original uploaded documents",
        "Author, publisher, edition, language, and publication year metadata",
        "Secure download/preview links for immutable original files",
        "Count of extracted knowledge records linked to each source",
      ]}
    />
  );
}
