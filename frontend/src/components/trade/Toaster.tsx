/** Non-blocking toast stack for fills, exits and API errors. */

import { useEffect } from "react";

import type { Toast, ToastTone } from "../../store/tradeStore";
import { useTradeStore } from "../../store/tradeStore";

const TOAST_TTL_MS = 4_500;

const TONE_STYLES: Record<ToastTone, string> = {
  info: "border-slate-600 bg-slate-900/95 text-slate-100",
  success: "border-emerald-700 bg-emerald-950/95 text-emerald-100",
  error: "border-red-700 bg-red-950/95 text-red-100",
  warn: "border-amber-700 bg-amber-950/95 text-amber-100",
};

function ToastItem({ toast }: { toast: Toast }) {
  const dismiss = useTradeStore((state) => state.dismissToast);
  useEffect(() => {
    const timer = window.setTimeout(() => dismiss(toast.id), TOAST_TTL_MS);
    return () => window.clearTimeout(timer);
  }, [dismiss, toast.id]);

  return (
    <div
      role="status"
      className={`pointer-events-auto flex items-center gap-2 rounded-md border px-3 py-1.5 text-xs shadow-lg ${TONE_STYLES[toast.tone]}`}
    >
      <span>{toast.text}</span>
      <button
        type="button"
        aria-label="Dismiss notification"
        onClick={() => dismiss(toast.id)}
        className="text-[10px] opacity-60 hover:opacity-100"
      >
        ×
      </button>
    </div>
  );
}

export function Toaster() {
  const toasts = useTradeStore((state) => state.toasts);
  if (toasts.length === 0) return null;
  return (
    <div className="pointer-events-none fixed bottom-10 right-3 z-50 flex max-w-xs flex-col items-end gap-1.5">
      {toasts.map((toast) => (
        <ToastItem key={toast.id} toast={toast} />
      ))}
    </div>
  );
}
