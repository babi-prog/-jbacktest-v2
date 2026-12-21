/** Tab container for positions, journal and equity. */

import { useState } from "react";

import type { SymbolSpec } from "../../api/types";
import { PositionsPanel } from "../trade/PositionsPanel";
import { useSessionStore } from "../../store/sessionStore";
import { useJournalStore } from "../../store/journalStore";
import { useJournal } from "../../hooks/useJournal";
import { MetricsBar } from "./MetricsBar";
import { TradeTable } from "./TradeTable";
import { TradeDetailDrawer } from "./TradeDetailDrawer";
import { EquityCurve } from "./EquityCurve";
import { ExportButton } from "./ExportButton";

type Tab = "positions" | "journal" | "equity";

interface JournalTabProps {
  spec: SymbolSpec | null;
  onGoToTrade?: (entryTs: number) => void;
}

export function JournalTab({ spec, onGoToTrade }: JournalTabProps) {
  const [tab, setTab] = useState<Tab>("positions");
  const activeSessionId = useSessionStore((state) => state.sessionId);
  const sessions = useJournalStore((state) => state.sessions);
  const viewSessionId = useJournalStore((state) => state.viewSessionId);
  const setViewSession = useJournalStore((state) => state.setViewSession);
  const selectedTrade = useJournalStore((state) => state.selectedTrade);
  const selectTrade = useJournalStore((state) => state.selectTrade);

  useJournal({
    active: tab !== "positions",
    activeSessionId,
  });

  const showLive = viewSessionId !== null && viewSessionId === activeSessionId;

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      <div className="flex items-center gap-1 border-b border-slate-800 pb-1">
        {(["positions", "journal", "equity"] as Tab[]).map((item) => (
          <button
            key={item}
            type="button"
            onClick={() => setTab(item)}
            className={`rounded px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
              tab === item
                ? "bg-sky-600 text-white"
                : "text-slate-400 hover:bg-slate-800"
            }`}
          >
            {item}
          </button>
        ))}
        <div className="ml-auto flex items-center gap-2">
          <select
            value={viewSessionId ?? ""}
            onChange={(event) => setViewSession(event.target.value || null)}
            className="h-6 rounded border border-slate-700 bg-slate-950 px-1 text-[10px] text-slate-200"
          >
            {activeSessionId ? (
              <option value={activeSessionId}>Current session</option>
            ) : null}
            {sessions
              .filter((session) => session.id !== activeSessionId)
              .map((session) => (
                <option key={session.id} value={session.id}>
                  {session.symbol} {new Date(session.created_at * 1000)
                    .toISOString()
                    .slice(0, 16)}{" "}
                  UTC
                </option>
              ))}
          </select>
          <ExportButton sessionId={viewSessionId} />
        </div>
      </div>

      {tab === "positions" ? (
        <PositionsPanel spec={spec} />
      ) : (
        <>
          <MetricsBar />
          {tab === "journal" ? (
            <TradeTable onSelectTrade={selectTrade} />
          ) : (
            <div className="min-h-0 flex-1" style={{ minHeight: 180 }}>
              <EquityCurve />
              {!showLive ? (
                <p className="mt-1 text-[10px] text-slate-500">
                  Read-only session: equity is historical.
                </p>
              ) : null}
            </div>
          )}
        </>
      )}

      <TradeDetailDrawer
        trade={selectedTrade}
        onClose={() => selectTrade(null)}
        onGoToTrade={onGoToTrade}
      />
    </div>
  );
}
