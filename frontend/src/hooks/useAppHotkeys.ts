/** Wires global replay/trading hotkeys to the app's controller and actions. */

import type { Side } from "../api/types";
import type { CandleFeed } from "./useCandleFeed";
import { useHotkeys, type HotkeyAction } from "./useHotkeys";
import type { ReplayController } from "./useReplayController";
import { useTradeStore } from "../store/tradeStore";

const TIMEFRAME_HOTKEYS: readonly [HotkeyAction, string][] = [
  ["tf1", "1m"],
  ["tf2", "5m"],
  ["tf3", "15m"],
  ["tf4", "1h"],
  ["tf5", "4h"],
  ["tf6", "1D"],
];

export interface AppHotkeyDeps {
  replay: ReplayController;
  feed: CandleFeed;
  enabled: boolean;
  onCreateDraft: (side: Side) => void;
  onRequestCloseAll: () => void;
  onToggleHelp: () => void;
}

export function useAppHotkeys(deps: AppHotkeyDeps): void {
  const { replay, feed, enabled, onCreateDraft, onRequestCloseAll, onToggleHelp } = deps;
  const handlers: Partial<Record<HotkeyAction, () => void>> = {
    stepOne: () => { replay.stepOne(); },
    stepView: () => { replay.stepView(); },
    stepTen: () => { replay.stepN(10); },
    playPause: () => replay.togglePlay(),
    speedUp: () => replay.speedUp(),
    speedDown: () => replay.speedDown(),
    buy: () => onCreateDraft("long"),
    sell: () => onCreateDraft("short"),
    place: () => { void useTradeStore.getState().placeDraft(); },
    discard: () => useTradeStore.getState().discardDraft(),
    closeAll: onRequestCloseAll,
    help: onToggleHelp,
  };
  for (const [action, label] of TIMEFRAME_HOTKEYS) {
    handlers[action] = () => { void feed.changeTimeframe(label); };
  }
  useHotkeys(handlers, enabled);
}
