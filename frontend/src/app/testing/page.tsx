import { FlaskConical } from "lucide-react";
import { ModulePlaceholder } from "@/components/ui/ModulePlaceholder";

export default function AiTestingPage() {
  return (
    <ModulePlaceholder
      title="AI Knowledge Testing"
      description="Validate retrieval accuracy and citation-grounded answers using your configurable hosted LLM provider."
      icon={FlaskConical}
      stepNote="Vector retrieval and provider-agnostic LLM testing are deferred to a later step"
      plannedFeatures={[
        "Run test queries against approved knowledge records",
        "Inspect retrieved chunks, similarity scores, and page citations",
        "Switch or compare configured AI providers without code changes",
        "Log test evaluations to monitor knowledge quality over time",
      ]}
    />
  );
}
