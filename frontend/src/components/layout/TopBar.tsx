/** 48px header: brand, timeframe switcher and replay transport controls. */

import {
  TIMEFRAMES,
  isTimeframeAllowed,
  timeframeLabelFromSeconds,
  timeframeSeconds,
} from "../../lib/format";
import { useSessionStore } from "../../store/sessionStore";

const SPEEDS = [1, 5, 10, 30, 60] as const;

const buttonBase =
  "inline-flex h-7 items-center justify-center rounded border px-2 text-[11px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40";

interface TopBarProps {
  onOpenSidePanel: () => void;
  onNewSession: () => void;
  onPlay: () => void;
  onPause: () => void;
  onStep: () => Promise<void> | void;
  onSpeedChange: (barsPerSec: number) => void;
  onSelectTimeframe: (viewTf: string) => Promise<void> | void;
}

interface TimeframeProps {
  hasSession: boolean;
  baseTfS: number | null;
  activeViewTf: string | null;
  loading: boolean;
  onSelect: (viewTf: string) => Promise<void> | void;
}

interface TransportProps {
  hasSession: boolean;
  loading: boolean;
  playing: boolean;
  finished: boolean;
  canPlay: boolean;
  canStep: boolean;
  speed: number;
  onPlay: () => void;
  onPause: () => void;
  onStep: () => Promise<void> | void;
  onSpeedChange: (barsPerSec: number) => void;
}

function useTopBarState() {
  const sessionId = useSessionStore((state) => state.sessionId);
  const symbol = useSessionStore((state) => state.symbol);
  const baseTfS = useSessionStore((state) => state.baseTfS);
  const viewTf = useSessionStore((state) => state.viewTf);
  const loading = useSessionStore((state) => state.loading);
  const playing = useSessionStore((state) => state.playing);
  const finished = useSessionStore((state) => state.finished);
  const speed = useSessionStore((state) => state.speed);
  const hasSession = sessionId !== null;
  const activeViewTf =
    viewTf ?? (baseTfS !== null ? timeframeLabelFromSeconds(baseTfS) : null);
  const canPlay = hasSession && !loading && !finished;
  return {
    symbol, baseTfS, activeViewTf, loading, playing, finished, speed,
    hasSession, canPlay, canStep: canPlay && !playing,
  };
}

function TimeframeSwitcher({
  hasSession, baseTfS, activeViewTf, loading, onSelect,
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

function SpeedSelect({
  speed, onSpeedChange,
}: { speed: number; onSpeedChange: (barsPerSec: number) => void }) {
  return (
    <label className="flex items-center gap-1 text-[10px] text-slate-400">
      <span className="sr-only">Playback speed</span>
      <select
        aria-label="Playback speed"
        value={speed}
        onChange={(event) => onSpeedChange(Number(event.target.value))}
        className="h-7 rounded border border-slate-700 bg-slate-800 px-1 text-[11px] text-slate-200 outline-none focus:border-sky-500"
      >
        {SPEEDS.map((value) => (
          <option key={value} value={value}>{value} bar/s</option>
        ))}
      </select>
    </label>
  );
}

function TransportControls(props: TransportProps) {
  const {
    hasSession, loading, playing, finished, canPlay, canStep, speed,
    onPlay, onPause, onStep, onSpeedChange,
  } = props;
  const playDisabled = playing ? !hasSession || loading : !canPlay;
  const playStyle = playing
    ? "border-amber-700 bg-amber-950/70 text-amber-200 hover:bg-amber-900"
    : "border-emerald-700 bg-emerald-950/60 text-emerald-200 hover:bg-emerald-900";
  return (
    <div className="ml-auto flex shrink-0 items-center gap-1.5 sm:gap-2">
      <button
        type="button"
        disabled={playDisabled}
        onClick={playing ? onPause : onPlay}
        className={`${buttonBase} ${playStyle}`}
      >
        {playing ? "Pause" : "Play"}
      </button>
      <button
        type="button"
        disabled={!canStep}
        onClick={() => { void onStep(); }}
        className={`${buttonBase} border-slate-700 bg-slate-800 text-slate-200 hover:bg-slate-700`}
      >
        Step
      </button>
      <SpeedSelect speed={speed} onSpeedChange={onSpeedChange} />
      {finished ? (
        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-medium text-slate-400">
          Finished
        </span>
      ) : null}
    </div>
  );
}

export function TopBar({
  onOpenSidePanel, onNewSession, onPlay, onPause, onStep,
  onSpeedChange, onSelectTimeframe,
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
        {state.activeViewTf ? ` · ${state.activeViewTf}` : ""}
      </span>
      <TimeframeSwitcher
        hasSession={state.hasSession}
        baseTfS={state.baseTfS}
        activeViewTf={state.activeViewTf}
        loading={state.loading}
        onSelect={onSelectTimeframe}
      />
      <TransportControls
        hasSession={state.hasSession}
        loading={state.loading}
        playing={state.playing}
        finished={state.finished}
        canPlay={state.canPlay}
        canStep={state.canStep}
        speed={state.speed}
        onPlay={onPlay}
        onPause={onPause}
        onStep={onStep}
        onSpeedChange={onSpeedChange}
      />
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
