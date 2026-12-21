/** Modal listing the rebindable hotkey map. */

import { useEffect } from "react";

import { HOTKEY_BINDINGS, HOTKEY_HELP } from "../../hooks/useHotkeys";

function displayCombo(combo: string): string {
  return combo
    .split("+")
    .map((part) => (part === "ArrowRight" ? "→" : part === "ArrowUp" ? "↑" : part === "ArrowDown" ? "↓" : part))
    .join(" + ");
}

export function HotkeyHelp({ open, onClose }: { open: boolean; onClose: () => void }) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === "Escape" || event.key === "?") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Hotkey help"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-lg border border-slate-700 bg-slate-900 p-4 shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-100">Hotkeys</h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-slate-700"
          >
            Close (Esc)
          </button>
        </div>
        <ul className="max-h-[60vh] space-y-1 overflow-y-auto text-xs">
          {HOTKEY_HELP.map((item) => (
            <li
              key={item.action}
              className="flex items-center justify-between gap-3 border-b border-slate-800/60 py-1.5 last:border-b-0"
            >
              <span className="text-slate-300">{item.description}</span>
              <kbd className="shrink-0 rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 font-mono text-[10px] text-sky-200">
                {displayCombo(HOTKEY_BINDINGS[item.action])}
              </kbd>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-[10px] text-slate-500">
          Shortcuts are ignored while typing in a field. Bindings live in HOTKEY_BINDINGS.
        </p>
      </div>
    </div>
  );
}
