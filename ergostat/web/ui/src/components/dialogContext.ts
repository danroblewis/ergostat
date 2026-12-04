import { createContext, useContext } from "react";

/* The dialog's handle (components/Dialog.tsx draws it), apart so a cell or a side panel's link can open one without
   importing the panels the dialog draws. */

export interface OpenOptions {
  /** what opened it: focus goes back there when it closes */
  opener?: Element | null;
  /** a diagram's part the dialog is about (its `data-id`): panned into view as the canvas narrows */
  reveal?: string | null;
  /** focus its send box (Open its chat, on a wide screen) */
  box?: boolean;
}

export interface DialogApi {
  /** the address's `dialog=`: the page and panel shown, or none */
  value: string | null;
  /** open the panel `PATH#ID` beside the page (B3 with a panel) */
  open: (target: string, o?: OpenOptions) => void;
  close: () => void;
  /** go on without it (a new history entry: Back reopens it): the side panel opened in its place */
  leave: () => void;
}

export const DialogContext = createContext<DialogApi>({ value: null, open: () => {}, close: () => {}, leave: () => {} });
export const useDialog = () => useContext(DialogContext);

/** A click that opens beside unless it asks for the page itself (Cmd, Ctrl, Shift or Alt; not the main button). */
export const asksForPage = (e: { metaKey: boolean; ctrlKey: boolean; shiftKey: boolean; altKey: boolean; button: number }) =>
  e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0;
