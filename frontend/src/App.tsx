/** Application shell wiring chart, panels, replay controller, hotkeys and trading. */

import { useEffect, useRef, useState } from "react";

import type { Side, SymbolSpec } from "./api/types";
import { ChartViewport } from "./components/chart/ChartViewport";
import type { ChartController } from "./components/chart/useLightweightChart";
import { AppShell } from "./components/layout/AppShell";
import { BottomPanel } from "./components/layout/BottomPanel";
import { SidePanel } from "./components/layout/SidePanel";
import { StatusBar } from "./components/layout/StatusBar";
import { TopBar } from "./components/layout/TopBar";
import { NewSessionDialog } from "./components/session/NewSessionDialog";
import { ConfirmDialog } from "./components/trade/ConfirmDialog";
import { HotkeyHelp } from "./components/trade/HotkeyHelp";
import { Toaster } from "./components/trade/Toaster";
import { useAppHotkeys } from "./hooks/useAppHotkeys";
import { useCandleFeed } from "./hooks/useCandleFeed";
import { usePreview } from "./hooks/usePreview";
import { useReplayController } from "./hooks/useReplayController";
import { useSessionStore } from "./store/sessionStore";
import { useTradeStore } from "./store/tradeStore";

interface AppModalsProps {
  newSessionOpen: boolean;
  canCloseSession: boolean;
  closeNewSession: () => void;
  helpOpen: boolean;
  closeHelp: () => void;
  confirmCloseAll: boolean;
  setConfirmCloseAll: (open: boolean) => void;
}

function AppModals(props: AppModalsProps) {
  const { confirmCloseAll, setConfirmCloseAll } = props;
  return (
    <>
      <NewSessionDialog
        open={props.newSessionOpen}
        canClose={props.canCloseSession}
        onClose={props.closeNewSession}
      />
      <HotkeyHelp open={props.helpOpen} onClose={props.closeHelp} />
      <ConfirmDialog
        open={confirmCloseAll}
        title="Close all positions"
        message="Market-close every open position at the current price?"
        confirmLabel="Close all"
        onConfirm={() => {
          setConfirmCloseAll(false);
          void useTradeStore.getState().closeAllPositions();
        }}
        onCancel={() => setConfirmCloseAll(false)}
      />
      <Toaster />
    </>
  );
}

function useSelectedSpec(): SymbolSpec | null {
  return useSessionStore((state) => {
    if (!state.symbol) return null;
    const info = state.symbols.find((item) => item.symbol === state.symbol);
    return info ? info.spec : null;
  });
}

function useInitialSymbols(): void {
  useEffect(() => {
    void useSessionStore.getState().loadSymbols();
  }, []);
}

function findSelectedSpec(): SymbolSpec | null {
  const session = useSessionStore.getState();
  if (!session.symbol) return null;
  return session.symbols.find((item) => item.symbol === session.symbol)?.spec ?? null;
}

export default function App() {
  const [newSessionOpen, setNewSessionOpen] = useState(false);
  const [sideOpen, setSideOpen] = useState(false);
  const [bottomOpen, setBottomOpen] = useState(true);
  const [helpOpen, setHelpOpen] = useState(false);
  const [confirmCloseAll, setConfirmCloseAll] = useState(false);
  const chartRef = useRef<ChartController | null>(null);
  const feed = useCandleFeed(chartRef);
  const replay = useReplayController(feed);
  const sessionId = useSessionStore((state) => state.sessionId);
  const spec = useSelectedSpec();
  useInitialSymbols();
  usePreview();

  const createDraft = (side: Side): void => {
    const candles = feed.getDraftCandles(14);
    useTradeStore.getState().createDraft(side, candles, findSelectedSpec());
  };
  const requestCloseAll = (): void => {
    if (useTradeStore.getState().positions.length > 0) setConfirmCloseAll(true);
  };
  const goToTrade = (entryTs: number): void => {
    feed.goToTrade(entryTs);
  };
  const showDialog = newSessionOpen || sessionId === null;
  useAppHotkeys({
    replay,
    feed,
    enabled: !helpOpen && !confirmCloseAll && !showDialog,
    onCreateDraft: createDraft,
    onRequestCloseAll: requestCloseAll,
    onToggleHelp: () => setHelpOpen((open) => !open),
  });

  const closeSide = (): void => setSideOpen(false);

  return (
    <>
      <AppShell
        topBar={
          <TopBar
            onOpenSidePanel={() => setSideOpen(true)}
            onNewSession={() => setNewSessionOpen(true)}
            replay={replay}
            onSelectTimeframe={feed.changeTimeframe}
            onHelp={() => setHelpOpen(true)}
          />
        }
        sidePanel={
          <SidePanel
            onClose={closeSide}
            onCreateDraft={createDraft}
          />
        }
        bottomPanel={
          <BottomPanel
            open={bottomOpen}
            onToggle={() => setBottomOpen((open) => !open)}
            spec={spec}
            onRequestCloseAll={requestCloseAll}
            onGoToTrade={goToTrade}
          />
        }
        statusBar={<StatusBar />}
        sideOpen={sideOpen}
        onCloseSide={closeSide}
      >
        <ChartViewport
          controllerRef={chartRef}
          spec={spec}
          onVisibleLogicalRangeChange={feed.onVisibleLogicalRangeChange}
        />
      </AppShell>
      <AppModals
        newSessionOpen={showDialog}
        canCloseSession={sessionId !== null}
        closeNewSession={() => setNewSessionOpen(false)}
        helpOpen={helpOpen}
        closeHelp={() => setHelpOpen(false)}
        confirmCloseAll={confirmCloseAll}
        setConfirmCloseAll={setConfirmCloseAll}
      />
    </>
  );
}
