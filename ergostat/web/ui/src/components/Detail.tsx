import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { ESCAPE, useEscape } from "../lib/escape";
import { useDialog } from "./dialogContext";

/* The side panel (aside.detail): what a click on a diagram's part, a row or a goal opens beside the page. One at a
   time, for the whole app (a dialog, components/Dialog.tsx, takes its place while open); closed by Escape, its close button, or going to another page. A page opens it with
   ``useDetail().open(key, <Content/>)``; ``key`` says what is shown, so the page can mark it selected. */

interface DetailApi {
  key: string | null;
  open: (key: string, content: ReactNode) => void;
  close: () => void;
}

const DetailContext = createContext<DetailApi>({ key: null, open: () => {}, close: () => {} });

export function DetailProvider({ children }: { children: ReactNode }) {
  const [shown, setShown] = useState<{ key: string; content: ReactNode } | null>(null);
  const close = useCallback(() => setShown(null), []);
  const dialog = useDialog();
  const leave = dialog.value ? dialog.leave : null;
  // one thing at the right edge: a dialog open takes the side panel's place; a part clicked while one is open opens
  // its side panel in the dialog's place (Back reopens the dialog)
  const open = useCallback((key: string, content: ReactNode) => { leave?.(); setShown({ key, content }); }, [leave]);
  useEffect(() => { if (dialog.value) setShown(null); }, [dialog.value]);
  const { pathname } = useLocation();

  useEffect(() => close(), [pathname, close]);
  useEscape(ESCAPE.detail, close, !!shown);           // (the last of the app's one Escape order: lib/escape.ts)

  return (
    <DetailContext.Provider value={{ key: shown?.key ?? null, open, close }}>
      {children}
      <aside id="detail" className="detail" hidden={!shown}>
        {shown && (
          <>
            <button type="button" className="ghost close" aria-label="Close" onClick={close}>×</button>
            {shown.content}
          </>
        )}
      </aside>
    </DetailContext.Provider>
  );
}

export const useDetail = () => useContext(DetailContext);
