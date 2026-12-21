/** Global keyboard shortcuts with a single rebindable combo map. */

import { useEffect, useRef } from "react";

export type HotkeyAction =
  | "stepOne"
  | "stepView"
  | "stepTen"
  | "playPause"
  | "speedUp"
  | "speedDown"
  | "buy"
  | "sell"
  | "place"
  | "discard"
  | "closeAll"
  | "help"
  | "tf1"
  | "tf2"
  | "tf3"
  | "tf4"
  | "tf5"
  | "tf6";

/** Single source of truth for key bindings; rebind by editing this map. */
export const HOTKEY_BINDINGS: Readonly<Record<HotkeyAction, string>> = {
  stepOne: "ArrowRight",
  stepView: "Shift+ArrowRight",
  stepTen: "Ctrl+ArrowRight",
  playPause: "Space",
  speedUp: "ArrowUp",
  speedDown: "ArrowDown",
  buy: "b",
  sell: "s",
  place: "Enter",
  discard: "Escape",
  closeAll: "x",
  help: "?",
  tf1: "1",
  tf2: "2",
  tf3: "3",
  tf4: "4",
  tf5: "5",
  tf6: "6",
};

export const HOTKEY_HELP: readonly { action: HotkeyAction; description: string }[] = [
  { action: "stepOne", description: "Step 1 base bar (hold to repeat)" },
  { action: "stepView", description: "Step to next view-tf candle close" },
  { action: "stepTen", description: "Step 10 base bars" },
  { action: "playPause", description: "Play / pause autoplay" },
  { action: "speedUp", description: "Speed up playback" },
  { action: "speedDown", description: "Slow down playback" },
  { action: "buy", description: "New BUY draft" },
  { action: "sell", description: "New SELL draft" },
  { action: "place", description: "Place draft order" },
  { action: "discard", description: "Discard draft" },
  { action: "closeAll", description: "Close all open positions" },
  { action: "tf1", description: "Timeframe 1m" },
  { action: "tf2", description: "Timeframe 5m" },
  { action: "tf3", description: "Timeframe 15m" },
  { action: "tf4", description: "Timeframe 1h" },
  { action: "tf5", description: "Timeframe 4h" },
  { action: "tf6", description: "Timeframe 1D" },
  { action: "help", description: "Toggle hotkey help" },
];

const NAMED_KEYS: Readonly<Record<string, string>> = {
  " ": "Space",
  Spacebar: "Space",
  Space: "Space",
  Esc: "Escape",
  Escape: "Escape",
  Enter: "Enter",
  ArrowUp: "ArrowUp",
  ArrowDown: "ArrowDown",
  ArrowLeft: "ArrowLeft",
  ArrowRight: "ArrowRight",
};

const REPEATABLE: ReadonlySet<HotkeyAction> = new Set<HotkeyAction>([
  "stepOne",
  "stepView",
  "stepTen",
]);

export const HOTKEY_REPEAT_INTERVAL_MS = 50;

export interface KeyComboEvent {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  altKey: boolean;
  shiftKey: boolean;
}

export function comboFromEvent(event: KeyComboEvent): string {
  const named = NAMED_KEYS[event.key];
  const raw = named ?? event.key.toLowerCase();
  const key = raw === "?" ? "?" : raw;
  const parts: string[] = [];
  if (event.ctrlKey || event.metaKey) parts.push("Ctrl");
  if (event.altKey) parts.push("Alt");
  if (event.shiftKey && key !== "?") parts.push("Shift");
  parts.push(key);
  return parts.join("+");
}

export function matchHotkey(
  event: KeyComboEvent,
  bindings: Readonly<Record<HotkeyAction, string>> = HOTKEY_BINDINGS,
): HotkeyAction | null {
  const combo = comboFromEvent(event);
  for (const action of Object.keys(bindings) as HotkeyAction[]) {
    if (bindings[action] === combo) return action;
  }
  return null;
}

export function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  return target.isContentEditable;
}

function keyToken(event: KeyComboEvent): string {
  const named = NAMED_KEYS[event.key];
  return named ?? event.key.toLowerCase();
}

interface ActiveRepeat {
  key: string;
  timer: number;
}

export function useHotkeys(
  handlers: Partial<Record<HotkeyAction, () => void>>,
  enabled = true,
): void {
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;

  useEffect(() => {
    if (!enabled) return;
    let repeat: ActiveRepeat | null = null;

    const stopRepeat = (): void => {
      if (!repeat) return;
      window.clearInterval(repeat.timer);
      repeat = null;
    };

    const startRepeat = (action: HotkeyAction, key: string): void => {
      stopRepeat();
      const timer = window.setInterval(() => {
        handlersRef.current[action]?.();
      }, HOTKEY_REPEAT_INTERVAL_MS);
      repeat = { key, timer };
    };

    const onKeyDown = (event: KeyboardEvent): void => {
      if (isEditableTarget(event.target)) return;
      const action = matchHotkey(event);
      if (!action) return;
      const handler = handlersRef.current[action];
      if (!handler) return;
      event.preventDefault();
      if (event.repeat) return;
      handler();
      if (REPEATABLE.has(action)) startRepeat(action, keyToken(event));
    };

    const onKeyUp = (event: KeyboardEvent): void => {
      if (!repeat) return;
      if (keyToken(event) === repeat.key) stopRepeat();
    };

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", stopRepeat);
    return () => {
      stopRepeat();
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", stopRepeat);
    };
  }, [enabled]);
}
