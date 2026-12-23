import { Compass } from "lucide-react";
import { Link } from "react-router-dom";

import { PageHeader } from "@/components/layout/PageHeader";
import { buttonClass, EmptyState } from "@/components/ui";

export function NotFoundPage() {
  return (
    <div className="mx-auto max-w-2xl space-y-6 animate-rise">
      <PageHeader title="Page not found" description="That route does not exist in this build." />
      <EmptyState
        icon={<Compass className="h-5 w-5" aria-hidden="true" />}
        title="Nothing lives at this address"
        description="Check the link, or head back to the dashboard."
        action={
          <Link to="/" className={buttonClass("primary")}>
            Back to dashboard
          </Link>
        }
      />
    </div>
  );
}
