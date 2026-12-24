import { useEffect } from "react";
import { actions, getView } from "../store.ts";

/** Keys pressed in a field belong to that field. */
export const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLElement && (target.isContentEditable || target.matches("input, textarea, select"));

/** Escape undoes one thing at a time: following, then the street, then the selection. */
export function useEscape() {
  useEffect(() => {
    const undo = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || isTyping(event.target)) return;
      const view = getView();
      if (view.follow) actions.stopFollowing();
      else if (view.mode === "street") actions.setMode("city");
      else if (view.selected) actions.select(null);
    };
    window.addEventListener("keydown", undo);
    return () => window.removeEventListener("keydown", undo);
  }, []);
}
