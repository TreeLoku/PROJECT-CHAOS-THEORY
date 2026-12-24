import { useEffect } from "react";

/** The 3D city. This module is loaded only when somebody opens /world, so its libraries stay out of the dashboard. */
export default function World() {
  useEffect(() => {
    document.title = "3D world | Novara";
  }, []);
  return (
    <main className="p-6">
      <h1 className="wide text-xl font-semibold">3D world</h1>
      <p className="mt-2 max-w-prose text-muted">The city is still being built, so there is nothing to explore here yet.</p>
    </main>
  );
}
