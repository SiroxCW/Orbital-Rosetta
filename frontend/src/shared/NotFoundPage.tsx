import { ButtonLink } from "./Button";
import { PageHeader } from "./PageHeader";

export function NotFoundPage() {
  return (
    <section>
      <PageHeader title="Page not found" subtitle="This address does not belong to the app." />
      <ButtonLink to="/">Back to the start page</ButtonLink>
    </section>
  );
}
