import { ButtonLink } from "./Button";
import { PageHeader } from "./PageHeader";

export function NotFoundPage() {
  return (
    <section className="space-y-6 border-t border-axis py-6">
      <PageHeader title="Page not found" subtitle="This address does not belong to the app." />
      <ButtonLink to="/">Back to the start page</ButtonLink>
    </section>
  );
}
