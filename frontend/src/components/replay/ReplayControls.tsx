/** Replay transport controls: play/pause, step, speed, pause-on-fill and help. */

import { SPEED_OPTIONS } from "../../hooks/replayControllerCore";
import type { ReplayController } from "../../hooks/useReplayController";
import { useSessionStore } from "../../store/sessionStore";
import { useTradeStore } from "../../store/tradeStore";

const buttonBase =
  "inline-flex h-7 items-center justify-center rounded border px-2 text-[11px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40";

interface ReplayControlsProps {
  controller: ReplayController;
  onHelp: () => void;
}

function speedChoices(current: number): number[] {
  const merged = new Set<number>([...SPEED_OPTIONS, current]);
  return Array.from(merged).sort((a, b) => a - b);
}

export function ReplayControls({ controller, onHelp }: ReplayControlsProps) {
  const sessionId = useSessionStore((state) => state.sessionId);
  const loading = useSessionStore((state) => state.loading);
  const playing = useSessionStore((state) => state.playing);
  const finished = useSessionStore((state) => state.finished);
  const speed = useSessionStore((state) => state.speed);
  const inFlight = useSessionStore((state) => state.inFlight);
  const pauseOnFill = useTradeStore((state) => state.pauseOnFill);
  const setPauseOnFill = useTradeStore((state) => state.setPauseOnFill);

  const hasSession = sessionId !== null;
  const canPlay = hasSession && !loading && !finished;
  const playDisabled = playing ? !hasSession || loading : !canPlay;
  const stepDisabled = !canPlay || playing || inFlight;
  const playStyle = playing
    ? "border-amber-700 bg-amber-950/70 text-amber-200 hover:bg-amber-900"
    : "border-emerald-700 bg-emerald-950/60 text-emerald-200 hover:bg-emerald-900";

  return (
    <div className="ml-auto flex shrink-0 items-center gap-1.5 sm:gap-2">
      <button
        type="button"
        disabled={playDisabled}
        onClick={() => controller.togglePlay()}
        className={`${buttonBase} ${playStyle}`}
        title="Play / pause (Space)"
      >
        {playing ? "Pause" : "Play"}
      </button>
      <button
        type="button"
        disabled={stepDisabled}
        onClick={() => { controller.stepOne(); }}
        className={`${buttonBase} border-slate-700 bg-slate-800 text-slate-200 hover:bg-slate-700`}
        title="Step 1 base bar (ArrowRight)"
      >
        Step
      </button>
      <button
        type="button"
        disabled={stepDisabled}
        onClick={() => { controller.stepN(10); }}
        className={`${buttonBase} border-slate-700 bg-slate-800 text-slate-200 hover:bg-slate-700`}
        title="Step 10 base bars (Ctrl+ArrowRight)"
      >
        +10
      </button>
      <label className="flex items-center gap-1 text-[10px] text-slate-400">
        <span className="sr-only">Playback speed</span>
        <select
          aria-label="Playback speed"
          value={speed}
          onChange={(event) => controller.setSpeed(Number(event.target.value))}
          className="h-7 rounded border border-slate-700 bg-slate-800 px-1 text-[11px] text-slate-200 outline-none focus:border-sky-500"
        >
          {speedChoices(speed).map((value) => (
            <option key={value} value={value}>{value} bar/s</option>
          ))}
        </select>
      </label>
      <label
        className="flex cursor-pointer items-center gap-1 text-[10px] text-slate-400"
        title="Pause autoplay on fills and closes"
      >
        <input
          type="checkbox"
          checked={pauseOnFill}
          onChange={(event) => setPauseOnFill(event.target.checked)}
          className="h-3.5 w-3.5 accent-sky-500"
        />
        <span className="hidden sm:inline">Pause on fill</span>
      </label>
      {finished ? (
        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-medium text-slate-400">
          Finished
        </span>
      ) : null}
      <button
        type="button"
        onClick={onHelp}
        title="Hotkey help (?)"
        className={`${buttonBase} border-slate-700 bg-slate-800 text-slate-300 hover:bg-slate-700`}
      >
        ?
      </button>
    </div>
  );
}
