/** Order ticket: side buttons, editable draft levels, risk/RR prefs and preview. */

import { useEffect, useState } from "react";

import type { OrderType, Side, SymbolSpec } from "../../api/types";
import { formatMoney } from "../../lib/format";
import { useTradeStore } from "../../store/tradeStore";

type DraftField = "entry" | "sl" | "tp";

const inputClass =
  "h-6 w-full rounded border border-slate-700 bg-slate-950/70 px-1 font-mono text-[11px] text-slate-200 outline-none focus:border-sky-500 disabled:opacity-50";

function displayNumber(value: number | null | undefined): string {
  return value === null || value === undefined || !Number.isFinite(value) ? "" : String(value);
}

interface NumFieldProps {
  label: string;
  value: number | null | undefined;
  step: number;
  disabled?: boolean;
  title?: string;
  onCommit: (value: number) => void;
}

function NumField({ label, value, step, disabled, title, onCommit }: NumFieldProps) {
  const [text, setText] = useState(() => displayNumber(value));
  useEffect(() => {
    setText(displayNumber(value));
  }, [value]);

  const commit = (): void => {
    const parsed = Number(text);
    if (text.trim() !== "" && Number.isFinite(parsed) && parsed > 0) onCommit(parsed);
    else setText(displayNumber(value));
  };

  return (
    <label className="flex items-center justify-between gap-2" title={title}>
      <span className="w-16 shrink-0 text-slate-500">{label}</span>
      <input
        type="number"
        step={step}
        min="0"
        disabled={disabled}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") event.currentTarget.blur();
          if (event.key === "Escape") {
            setText(displayNumber(value));
            event.currentTarget.blur();
          }
        }}
        className={inputClass}
      />
    </label>
  );
}

function SideButtons({
  onCreate,
  onSwitch,
  active,
}: {
  onCreate?: (side: Side) => void;
  onSwitch?: (side: Side) => void;
  active?: Side;
}) {
  const pick = (side: Side): void => {
    if (onSwitch) onSwitch(side);
    else onCreate?.(side);
  };
  return (
    <div className="grid grid-cols-2 gap-2">
      <button
        type="button"
        onClick={() => pick("long")}
        className={`h-8 rounded border text-xs font-semibold transition-colors ${
          active === "long"
            ? "border-emerald-500 bg-emerald-600/80 text-white"
            : "border-emerald-800 bg-emerald-950/50 text-emerald-300 hover:bg-emerald-900/70"
        }`}
      >
        BUY (B)
      </button>
      <button
        type="button"
        onClick={() => pick("short")}
        className={`h-8 rounded border text-xs font-semibold transition-colors ${
          active === "short"
            ? "border-red-500 bg-red-600/80 text-white"
            : "border-red-800 bg-red-950/50 text-red-300 hover:bg-red-900/70"
        }`}
      >
        SELL (S)
      </button>
    </div>
  );
}

function PreferenceFields({
  tick,
  riskPct,
  defaultRR,
}: {
  tick: number;
  riskPct: number;
  defaultRR: number;
}) {
  const setRiskPct = useTradeStore((state) => state.setRiskPct);
  const setDefaultRR = useTradeStore((state) => state.setDefaultRR);
  return (
    <div className="mt-3 space-y-1.5 border-t border-slate-800 pt-2">
      <NumField label="Risk %" value={riskPct} step={0.05} onCommit={setRiskPct} />
      <NumField
        label="Default RR"
        value={defaultRR}
        step={0.1}
        onCommit={(value) => setDefaultRR(value, tick)}
      />
    </div>
  );
}

function PreviewBlock() {
  const preview = useTradeStore((state) => state.preview);
  const previewLoading = useTradeStore((state) => state.previewLoading);
  const previewError = useTradeStore((state) => state.previewError);

  if (previewError) {
    return <p className="mt-2 rounded bg-red-950/60 px-2 py-1 text-[11px] text-red-300">{previewError}</p>;
  }
  if (previewLoading && !preview) {
    return <p className="mt-2 text-[11px] text-slate-500">Calculating preview…</p>;
  }
  if (!preview) {
    return <p className="mt-2 text-[11px] text-slate-500">Adjust levels to preview sizing.</p>;
  }
  return (
    <div className="mt-2 space-y-0.5 rounded border border-slate-800 bg-slate-950/60 px-2 py-1.5 font-mono text-[11px]">
      <div className="flex justify-between"><span className="text-slate-500">Qty</span><span className="text-slate-200">{preview.qty.toFixed(2)} lots</span></div>
      <div className="flex justify-between"><span className="text-slate-500">Risk</span><span className="text-red-300">{formatMoney(preview.risk_amount)}</span></div>
      <div className="flex justify-between"><span className="text-slate-500">Reward</span><span className="text-emerald-300">{preview.reward_amount === null ? "-" : formatMoney(preview.reward_amount)}</span></div>
      <div className="flex justify-between"><span className="text-slate-500">RR</span><span className="text-slate-200">{preview.rr === null ? "-" : preview.rr.toFixed(2)}</span></div>
      <div className="flex justify-between"><span className="text-slate-500">Margin</span><span className="text-slate-300">{formatMoney(preview.margin)}</span></div>
      {!preview.valid ? (
        <p className="pt-1 text-red-300">{preview.reason ?? "Order is not valid."}</p>
      ) : null}
    </div>
  );
}

function DraftEditor({ spec }: { spec: SymbolSpec | null }) {
  const draft = useTradeStore((state) => state.draft);
  const preview = useTradeStore((state) => state.preview);
  const placing = useTradeStore((state) => state.placing);
  if (!draft) return null;
  const tick = spec?.tick_size ?? 0.01;
  const store = useTradeStore.getState();
  const commitField = (field: DraftField, price: number): void => {
    store.setDraftField(field, price, tick);
    useTradeStore.getState().requestPreview();
  };
  const market = draft.type === "market";
  const placeDisabled = placing || preview === null || !preview.valid;

  return (
    <div className="mt-2 space-y-2">
      <SideButtons active={draft.side} onSwitch={(side) => store.setDraftSide(side, tick)} />
      <label className="flex items-center justify-between gap-2 text-[11px]">
        <span className="w-16 shrink-0 text-slate-500">Type</span>
        <select
          aria-label="Order type"
          value={draft.type}
          onChange={(event) => store.setDraftType(event.target.value as OrderType, tick)}
          className="h-6 flex-1 rounded border border-slate-700 bg-slate-950/70 px-1 text-[11px] text-slate-200 outline-none focus:border-sky-500"
        >
          <option value="market">Market (follows close)</option>
          <option value="limit">Limit (inferred)</option>
          <option value="stop">Stop (inferred)</option>
        </select>
      </label>
      <NumField
        label={market ? "Entry (mkt)" : "Entry"}
        value={draft.entry}
        step={tick}
        disabled={market}
        title={market ? "Market entry follows the current close" : "Drag the blue line or type a price"}
        onCommit={(value) => commitField("entry", value)}
      />
      <NumField label="SL" value={draft.sl} step={tick} onCommit={(value) => commitField("sl", value)} />
      <NumField label="TP" value={draft.tp} step={tick} onCommit={(value) => commitField("tp", value)} />
      <p className="text-[10px] text-slate-500">
        {market ? "Market order fills at current price." : `Pending ${draft.type} order; drag lines to adjust.`}
      </p>
      <PreviewBlock />
      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          disabled={placeDisabled}
          onClick={() => { void useTradeStore.getState().placeDraft(); }}
          className="h-8 rounded border border-emerald-700 bg-emerald-900/60 text-[11px] font-semibold text-emerald-100 hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {placing ? "Placing…" : "Place (Enter)"}
        </button>
        <button
          type="button"
          onClick={() => store.discardDraft()}
          className="h-8 rounded border border-slate-700 bg-slate-800 text-[11px] font-medium text-slate-300 hover:bg-slate-700"
        >
          Discard (Esc)
        </button>
      </div>
    </div>
  );
}

export function OrderTicket({
  spec,
  onCreateDraft,
}: {
  spec: SymbolSpec | null;
  onCreateDraft: (side: Side) => void;
}) {
  const draft = useTradeStore((state) => state.draft);
  const riskPct = useTradeStore((state) => state.riskPct);
  const defaultRR = useTradeStore((state) => state.defaultRR);
  const tick = spec?.tick_size ?? 0.01;

  return (
    <section>
      <h2 className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
        Order ticket
      </h2>
      <div className="rounded border border-slate-800 bg-slate-950/50 p-2">
        {draft ? <DraftEditor spec={spec} /> : (
          <>
            <SideButtons onCreate={onCreateDraft} />
            <p className="mt-2 text-[10px] text-slate-500">
              Press B or S to draft at the current price; SL defaults to 1×ATR(14) and TP to 2R.
            </p>
          </>
        )}
        <PreferenceFields tick={tick} riskPct={riskPct} defaultRR={defaultRR} />
      </div>
    </section>
  );
}
