/** Refetch journal data on tab open and trade-close events (never per step). */

import { useEffect, useRef } from "react";

import { useSessionStore } from "../store/sessionStore";
import { useJournalStore } from "../store/journalStore";

export interface UseJournalOptions {
  active: boolean;
  activeSessionId: string | null;
}

export function useJournal(options: UseJournalOptions): void {
  const { active, activeSessionId } = options;
  const viewSessionId = useJournalStore((state) => state.viewSessionId);
  const closeVersion = useJournalStore((state) => state.closeVersion);
  const setViewSession = useJournalStore((state) => state.setViewSession);
  const loadSessions = useJournalStore((state) => state.loadSessions);
  const loadStats = useJournalStore((state) => state.loadStats);
  const loadTrades = useJournalStore((state) => state.loadTrades);
  const loadEquity = useJournalStore((state) => state.loadEquity);

  const previousActiveRef = useRef<string | null>(null);

  useEffect(() => {
    if (!active) return;
    void loadSessions();
  }, [active, loadSessions]);

  useEffect(() => {
    if (!active) return;
    const previous = previousActiveRef.current;
    if (
      activeSessionId &&
      (viewSessionId === null || viewSessionId === previous)
    ) {
      setViewSession(activeSessionId);
    }
    previousActiveRef.current = activeSessionId;
  }, [active, activeSessionId, viewSessionId, setViewSession]);

  useEffect(() => {
    if (!active || !viewSessionId) return;
    void loadStats();
    void loadTrades(0);
    void loadEquity();
  }, [active, viewSessionId, closeVersion, loadStats, loadTrades, loadEquity]);

  const lastAppendRef = useRef(0);
  const account = useSessionStore((state) => state.account);
  const cursorTs = useSessionStore((state) => state.cursorTs);

  useEffect(() => {
    if (!active || viewSessionId !== activeSessionId || !cursorTs || !account) {
      return;
    }
    const now = Date.now();
    if (now - lastAppendRef.current < 1000) return;
    lastAppendRef.current = now;
    useJournalStore.getState().appendLivePoint(cursorTs, account.equity);
  }, [active, viewSessionId, activeSessionId, cursorTs, account]);

  useEffect(() => {
    if (!active || viewSessionId !== activeSessionId || closeVersion === 0) {
      return;
    }
    const state = useSessionStore.getState();
    if (state.cursorTs && state.account) {
      lastAppendRef.current = Date.now();
      useJournalStore.getState().appendLivePoint(state.cursorTs, state.account.equity);
    }
  }, [closeVersion, active, viewSessionId, activeSessionId]);
}
