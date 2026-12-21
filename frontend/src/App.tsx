/** Application shell wiring the chart, layout panels and replay feed. */

import { useEffect, useRef, useState } from "react";

import type { SymbolSpec } from "./api/types";
import { ChartViewport } from "./components/chart/ChartViewport";
import type { ChartController } from "./components/chart/useLightweightChart";
import { AppShell } from "./components/layout/AppShell";
import { BottomPanel } from "./components/layout/BottomPanel";
import { SidePanel } from "./components/layout/SidePanel";
import { StatusBar } from "./components/layout/StatusBar";
import { TopBar } from "./components/layout/TopBar";
import { NewSessionDialog } from "./components/session/NewSessionDialog";
import { useCandleFeed } from "./hooks/useCandleFeed";
import { useSessionStore } from "./store/sessionStore";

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

export default function App() {
  const [newSessionOpen, setNewSessionOpen] = useState(false);
  const [sideOpen, setSideOpen] = useState(false);
  const [bottomOpen, setBottomOpen] = useState(true);
  const chartRef = useRef<ChartController | null>(null);
  const feed = useCandleFeed(chartRef);
  const sessionId = useSessionStore((state) => state.sessionId);
  const spec = useSelectedSpec();
  useInitialSymbols();
  const showDialog = newSessionOpen || sessionId === null;
  const closeSide = (): void => setSideOpen(false);

  return (
    <>
      <AppShell
        topBar={
          <TopBar
            onOpenSidePanel={() => setSideOpen(true)}
            onNewSession={() => setNewSessionOpen(true)}
            onPlay={feed.play}
            onPause={feed.pause}
            onStep={feed.step}
            onSpeedChange={feed.setSpeed}
            onSelectTimeframe={feed.changeTimeframe}
          />
        }
        sidePanel={<SidePanel onClose={closeSide} />}
        bottomPanel={
          <BottomPanel open={bottomOpen} onToggle={() => setBottomOpen((open) => !open)} />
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
      <NewSessionDialog
        open={showDialog}
        canClose={sessionId !== null}
        onClose={() => setNewSessionOpen(false)}
      />
    </>
  );
}
