import { Component, Suspense, type ReactNode } from "react";
import { Button } from "./layout.tsx";

/** Keeps a failure inside one page, so the menu and the rest of the dashboard go on working. */
class Boundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main role="alert" className="p-6">
        <h1 className="wide text-xl font-semibold">This page could not be shown</h1>
        <p className="mt-2 max-w-prose text-muted">It did not load, or it stopped working. The simulation is not affected, and the other pages still work.</p>
        <Button className="mt-4" onClick={() => window.location.reload()}>Reload</Button>
      </main>
    );
  }
}

/** For a page whose code is fetched only when it is opened. */
export function Lazy({ children }: { children: ReactNode }) {
  return <Boundary><Suspense fallback={<p className="p-6 text-muted">Loading</p>}>{children}</Suspense></Boundary>;
}
