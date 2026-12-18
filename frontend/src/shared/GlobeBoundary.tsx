import { Component, Suspense, type ReactNode } from "react";
import { EmptyState } from "./EmptyState";

export class GlobeBoundary extends Component<{ children: ReactNode }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) {
      return <EmptyState title="Globe unavailable">The other controls are still available.</EmptyState>;
    }
    return (
      <Suspense fallback={<p role="status" className="text-sm text-muted">Loading globe…</p>}>
        {this.props.children}
      </Suspense>
    );
  }
}
