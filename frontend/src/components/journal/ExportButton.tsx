/** CSV export link. */

import { journalExportUrl } from "../../api/client";

export function ExportButton({ sessionId }: { sessionId: string | null }) {
  return (
    <a
      href={journalExportUrl(sessionId ?? undefined)}
      download="journal.csv"
      className="rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[10px] font-semibold text-slate-200 hover:bg-slate-700"
    >
      Export CSV
    </a>
  );
}
