/** 48px header: brand, timeframe switcher, replay controls and session action. */

import { ReplayControls } from "../replay/ReplayControls";
import type { ReplayController } from "../../hooks/useReplayController";
import {
  TIMEFRAMES,
  isTimeframeAllowed,
  timeframeLabelFromSeconds,
  timeframeSeconds,
} from "../../lib/format";
import { useSessionStore } from "../../store/sessionStore";

const buttonBase =
  "inline-flex h-7 items-center justify-center rounded border px-2 text-[11px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40";

interface TopBarProps {
  onOpenSidePanel: () => void;
  onNewSession: () => void;
  replay: ReplayController;
  onSelectTimeframe: (viewTf: string) => Promise<void> | void;
  onHelp: () => void;
}

interface TimeframeProps {
  hasSession: boolean;
  baseTfS: number | null;
  activeViewTf: string | null;
  loading: boolean;
  onSelect: (viewTf: string) => Promise<void> | void;
}

function useTopBarState() {
  const sessionId = useSessionStore((state) => state.sessionId);
  const symbol = useSessionStore((state) => state.symbol);
  const baseTfS = useSessionStore((state) => state.baseTfS);
  const viewTf = useSessionStore((state) => state.viewTf);
  const loading = useSessionStore((state) => state.loading);
  const hasSession = sessionId !== null;
  const activeViewTf =
    viewTf ?? (baseTfS !== null ? timeframeLabelFromSeconds(baseTfS) : null);
  return { symbol, baseTfS, activeViewTf, loading, hasSession };
}

function TimeframeSwitcher({
  hasSession,
  baseTfS,
  activeViewTf,
  loading,
  onSelect,
}: TimeframeProps) {
  return (
    <div
      className="flex shrink-0 items-center gap-1 rounded-md border border-slate-800 bg-slate-950/60 p-0.5"
      role="group"
      aria-label="Chart timeframe"
    >
      {TIMEFRAMES.map((option) => {
        const allowed = baseTfS !== null && isTimeframeAllowed(option.seconds, baseTfS);
        const disabled = !hasSession || loading || !allowed;
        const active = option.label === activeViewTf;
        const title = disabled && hasSession && baseTfS !== null && !allowed
          ? `${option.label} is not a multiple of base ${baseTfS}s`
          : `Switch view to ${option.label}`;
        const currentSeconds = timeframeSeconds(activeViewTf ?? "");
        return (
          <button
            key={option.label}
            type="button"
            title={title}
            aria-pressed={active}
            disabled={disabled}
            onClick={() => { if (option.seconds !== currentSeconds) void onSelect(option.label); }}
            className={`${buttonBase} h-6 border-transparent px-1.5 ${
              active
                ? "bg-sky-600 text-white"
                : "bg-transparent text-slate-400 hover:bg-slate-800 hover:text-slate-200"
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

export function TopBar({
  onOpenSidePanel,
  onNewSession,
  replay,
  onSelectTimeframe,
  onHelp,
}: TopBarProps) {
  const state = useTopBarState();
  return (
    <header className="relative z-50 flex h-12 items-center gap-2 overflow-x-auto border-b border-slate-800 bg-slate-900 px-2 sm:gap-3 sm:px-3">
      <button
        type="button"
        aria-label="Open side panel"
        className={`${buttonBase} border-slate-700 bg-slate-800 text-slate-200 lg:hidden`}
        onClick={onOpenSidePanel}
      >
        ☰
      </button>
      <div className="flex shrink-0 items-baseline gap-2">
        <span className="text-sm font-semibold tracking-tight text-slate-100">
          JBacktest
        </span>
        <span className="rounded bg-slate-800 px-1 text-[10px] font-medium text-slate-400">
          v2
        </span>
      </div>
      <span className="hidden shrink-0 font-mono text-xs text-slate-300 sm:inline">
        {state.symbol ?? "No session"}
        {state.activeViewTf ? ` - ${state.activeViewTf}` : ""}
      </span>
      <TimeframeSwitcher
        hasSession={state.hasSession}
        baseTfS={state.baseTfS}
        activeViewTf={state.activeViewTf}
        loading={state.loading}
        onSelect={onSelectTimeframe}
      />
      <ReplayControls controller={replay} onHelp={onHelp} />
      <button
        type="button"
        onClick={onNewSession}
        className={`${buttonBase} border-sky-800 bg-sky-950/60 text-sky-200 hover:bg-sky-900`}
      >
        New
      </button>
    </header>
  );
}
