import { Upload } from "lucide-react";
import { ModulePlaceholder } from "@/components/ui/ModulePlaceholder";

export default function DocumentUploadPage() {
  return (
    <ModulePlaceholder
      title="Document Upload"
      description="Upload agricultural PDFs, books, research papers, technical publications, and supporting files while preserving originals."
      icon={Upload}
      stepNote="Supabase Storage and upload validation endpoints will be implemented in a later step"
      plannedFeatures={[
        "Multi-file upload with file type and size validation",
        "Capture source metadata (title, author, publisher, year, crop/topic)",
        "Duplicate detection using SHA-256 content hashes",
        "Immutable preservation of original uploaded files",
      ]}
    />
  );
}
