/** Compact live KPI bar for the journal. */

import { useSessionStore } from "../../store/sessionStore";
import { useJournalStore } from "../../store/journalStore";
import { formatMoney } from "../../lib/format";
import {
  formatPercent,
  formatProfitFactor,
  formatR,
  pnlColorClass,
  signedMoney,
} from "../../lib/journalFormat";

function Kpi({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="flex flex-col">
      <span className="text-[9px] uppercase tracking-wider text-slate-500">
        {label}
      </span>
      <span className={`font-mono text-[11px] tabular-nums ${tone ?? "text-slate-200"}`}>
        {value}
      </span>
    </div>
  );
}

export function MetricsBar() {
  const account = useSessionStore((state) => state.account);
  const stats = useJournalStore((state) => state.stats);

  return (
    <div className="grid grid-cols-4 gap-x-3 gap-y-1 rounded border border-slate-800 bg-slate-950/50 px-2 py-1.5 md:grid-cols-8">
      <Kpi label="Trades" value={String(stats?.trades ?? 0)} />
      <Kpi
        label="Win rate"
        value={formatPercent((stats?.win_rate ?? 0) * 100)}
        tone={pnlColorClass((stats?.win_rate ?? 0) - 0.5)}
      />
      <Kpi
        label="Net PnL"
        value={formatMoney(stats?.net_pnl)}
        tone={pnlColorClass(stats?.net_pnl ?? 0)}
      />
      <Kpi label="PF" value={formatProfitFactor(stats?.profit_factor)} />
      <Kpi label="Expectancy" value={formatMoney(stats?.expectancy)} />
      <Kpi label="Avg R" value={formatR(stats?.avg_r)} />
      <Kpi label="Best" value={signedMoney(stats?.best_trade)} tone="text-emerald-300" />
      <Kpi label="Worst" value={signedMoney(stats?.worst_trade)} tone="text-red-300" />
      <Kpi label="Max DD" value={formatMoney(stats?.max_drawdown_abs)} />
      <Kpi
        label="Max DD %"
        value={formatPercent(stats?.max_drawdown_pct)}
      />
      <Kpi label="Streak W/L" value={`${stats?.max_consecutive_wins ?? 0}/${stats?.max_consecutive_losses ?? 0}`} />
      <Kpi label="Avg bars" value={(stats?.avg_bars_held ?? 0).toFixed(1)} />
      <Kpi
        label="Floating"
        value={formatMoney(account?.floating_pnl)}
        tone={pnlColorClass(account?.floating_pnl ?? 0)}
      />
      <Kpi label="Equity" value={formatMoney(account?.equity)} />
      <Kpi
        label="Long"
        value={`${stats?.long_stats.trades ?? 0} · ${formatPercent((stats?.long_stats.win_rate ?? 0) * 100)} · ${formatMoney(stats?.long_stats.net_pnl ?? 0)}`}
      />
      <Kpi
        label="Short"
        value={`${stats?.short_stats.trades ?? 0} · ${formatPercent((stats?.short_stats.win_rate ?? 0) * 100)} · ${formatMoney(stats?.short_stats.net_pnl ?? 0)}`}
      />
    </div>
  );
}
