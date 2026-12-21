/** CSS-grid application shell with responsive side drawer and bottom panel. */

import type { ReactNode } from "react";

interface AppShellProps {
  topBar: ReactNode;
  sidePanel: ReactNode;
  bottomPanel: ReactNode;
  statusBar: ReactNode;
  sideOpen: boolean;
  onCloseSide: () => void;
  children: ReactNode;
}

export function AppShell({
  topBar,
  sidePanel,
  bottomPanel,
  statusBar,
  sideOpen,
  onCloseSide,
  children,
}: AppShellProps) {
  return (
    <div className="grid h-screen w-screen grid-rows-[48px_minmax(0,1fr)_auto] overflow-hidden bg-slate-950 text-slate-100">
      {topBar}
      <div className="relative grid min-h-0 grid-cols-1 lg:grid-cols-[320px_minmax(0,1fr)]">
        {sideOpen ? (
          <button
            type="button"
            aria-label="Close side panel"
            className="fixed inset-0 z-30 bg-black/60 lg:hidden"
            onClick={onCloseSide}
          />
        ) : null}
        <div
          className={`fixed bottom-0 left-0 top-12 z-40 w-[320px] transition-transform duration-150 lg:static lg:z-auto lg:block lg:w-[320px] lg:translate-x-0 ${
            sideOpen ? "translate-x-0" : "-translate-x-full"
          }`}
        >
          {sidePanel}
        </div>
        <main className="grid min-h-0 min-w-0 grid-cols-1 grid-rows-[minmax(0,1fr)_auto] overflow-hidden">
          {children}
          {bottomPanel}
        </main>
      </div>
      {statusBar}
    </div>
  );
}
