import { useEffect, useRef } from "react";

/* The one Escape order of the app (the Bible's dialogs, 7): one listener on the document, and each thing Escape closes a
   layer of it, the innermost first, the first that takes the key stopping the rest. An open menu or completion popup
   (a popup that took the key itself, its default prevented, is left alone), then a modal (the panel editor), then a
   send box with words in it (blurred, the draft kept), then the dialog, then the side panel. Before this, three
   listeners each closed their own on one key. */

export const ESCAPE = { menu: 50, modal: 40, send: 30, dialog: 20, detail: 10 } as const;

type Layer = { rank: number; take: () => boolean };
const layers = new Set<Layer>();

/** A send box (C18's `send:`) holding words, focused: Escape blurs it and keeps them (a second Escape goes on). */
function sendBox(): boolean {
  const el = document.activeElement as HTMLTextAreaElement | null;
  if (!el || el.tagName !== "TEXTAREA" || !el.closest("[data-send]") || !el.value.trim()) return false;
  el.blur();
  return true;
}
layers.add({ rank: ESCAPE.send, take: sendBox });

let installed = false;
function install() {
  if (installed || typeof document === "undefined") return;
  installed = true;
  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape" || ev.defaultPrevented) return;
    for (const l of [...layers].sort((a, b) => b.rank - a.rank)) {
      if (l.take()) { ev.preventDefault(); ev.stopPropagation(); return; }
    }
  });
}

/** Escape closes this while `active`: `close` is called when no layer inside it took the key first. */
export function useEscape(rank: number, close: () => void, active = true) {
  const fn = useRef(close);
  fn.current = close;
  useEffect(() => {
    install();
    if (!active) return;
    const l: Layer = { rank, take: () => { fn.current(); return true; } };
    layers.add(l);
    return () => { layers.delete(l); };
  }, [rank, active]);
}
