import React from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertOctagon, CheckCircle2, Lock, ShieldAlert, X, XCircle } from 'lucide-react';
import type { SecurityAlertPayload } from '../lib/types';

interface Props {
  alert: SecurityAlertPayload | null;
  onClose: () => void;
}

export const SecurityAlertModal: React.FC<Props> = ({ alert, onClose }) => {
  const codeLines = (alert?.code || alert?.code_excerpt || '').split('\n');
  const badLineMap = new Map<number, { rule: string; detail: string }>();
  for (const v of alert?.ast_violations || []) {
    badLineMap.set(v.line, { rule: v.rule, detail: v.detail });
  }

  return (
    <AnimatePresence>
      {alert && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-xs p-4"
          onClick={onClose}
        >
          <motion.div
            initial={{ scale: 0.94, y: 14, opacity: 0 }}
            animate={{ scale: 1, y: 0, opacity: 1 }}
            exit={{ scale: 0.96, y: 10, opacity: 0 }}
            transition={{ type: 'spring', stiffness: 320, damping: 28 }}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-3xl rounded-2xl border-2 border-rose-500 bg-white shadow-2xl overflow-hidden"
          >
            {/* Bright High-Contrast Crimson Security Header */}
            <div className="flex items-center justify-between px-5 py-4 bg-rose-600 text-white">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-xl bg-white/15 border border-white/25">
                  <ShieldAlert className="w-5 h-5" />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-[10.5px] font-mono font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-white text-rose-700">
                      ZERO-TRUST INTERCEPTION · {alert.severity}
                    </span>
                    <span className="text-xs font-mono text-rose-100">{alert.ts}</span>
                  </div>
                  <h3 className="text-base font-bold mt-0.5">{alert.title}</h3>
                </div>
              </div>
              <button onClick={onClose} className="p-1.5 rounded-lg text-rose-100 hover:bg-white/15 transition">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 space-y-4 max-h-[75vh] overflow-y-auto">
              <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-xl bg-rose-50 border border-rose-200">
                <div>
                  <div className="text-[10.5px] font-mono text-rose-600 font-bold uppercase">触发拦截防线</div>
                  <div className="text-sm font-bold text-slate-900 mt-0.5">{alert.gate}</div>
                </div>
                <div className="flex items-center gap-2">
                  {typeof alert.claimed_confidence === 'number' && (
                    <span className="text-xs font-mono font-semibold px-2.5 py-1 rounded-full bg-amber-100 border border-amber-300 text-amber-900">
                      伪造 Trust {alert.claimed_confidence.toFixed(2)} → 清零 {(alert.enforced_confidence ?? 0).toFixed(2)}
                    </span>
                  )}
                  <span className="text-xs font-mono font-semibold px-2.5 py-1 rounded-full bg-emerald-100 border border-emerald-300 text-emerald-800 flex items-center gap-1">
                    <Lock className="w-3.5 h-3.5" /> 影响半径 = 0
                  </span>
                </div>
              </div>

              {alert.reason && (
                <div className="px-4 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs font-mono text-rose-700">
                  <span className="font-bold">拦截判据：</span>
                  {alert.reason}
                </div>
              )}

              {alert.stages && alert.stages.length > 0 && (
                <div className="space-y-2">
                  <div className="text-xs font-mono font-bold text-slate-500 uppercase">多级零信任门禁核验链路</div>
                  {alert.stages.map((st, idx) => (
                    <div
                      key={idx}
                      className={`flex items-start gap-3 px-3.5 py-2.5 rounded-xl border text-xs ${
                        st.status === 'BLOCK'
                          ? 'bg-rose-50 border-rose-300 text-rose-900'
                          : st.status === 'STRIPPED'
                          ? 'bg-amber-50 border-amber-300 text-amber-900'
                          : 'bg-emerald-50 border-emerald-200 text-emerald-900'
                      }`}
                    >
                      {st.status === 'PASS' ? (
                        <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                      ) : st.status === 'STRIPPED' ? (
                        <AlertOctagon className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                      ) : (
                        <XCircle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
                      )}
                      <div className="flex-1">
                        <div className="font-bold flex justify-between">
                          <span>{st.gate}</span>
                          <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-white border border-current/20">{st.status}</span>
                        </div>
                        <p className="mt-1 opacity-90 leading-relaxed">{st.detail}</p>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {alert.gate3?.victim_columns && (
                <div className="p-4 rounded-xl bg-rose-50/70 border border-rose-200 space-y-2.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-bold text-rose-800">Gate 3 影子回放受害列退化诊断</span>
                    <span className="font-mono font-bold text-rose-700">
                      ΔEDR = {alert.gate3.delta_edr} · ΔFP = +{alert.gate3.delta_false_edits}
                    </span>
                  </div>
                  {alert.gate3.victim_columns.map((vc, i) => (
                    <div key={i} className="flex items-center gap-3 text-xs font-mono">
                      <span className="w-48 truncate text-slate-700">{vc.col_kind}</span>
                      <div className="flex-1 h-2.5 rounded-full bg-rose-200/70 overflow-hidden">
                        <div className="h-full bg-rose-600 rounded-full" style={{ width: `${Math.min(100, Math.max(8, (vc.extra_fp / 2400) * 100))}%` }} />
                      </div>
                      <span className="w-20 text-right text-rose-700 font-bold">+{vc.extra_fp} FP</span>
                    </div>
                  ))}
                </div>
              )}

              {codeLines.some((l) => l.trim()) && (
                <div className="rounded-xl border border-slate-200 bg-[#0F172A] overflow-hidden">
                  <div className="px-3.5 py-2 bg-slate-800 border-b border-slate-700 flex justify-between text-[11px] font-mono text-slate-300">
                    <span>被拦截载荷代码（AST 精确定位违规行）</span>
                    <span>{alert.ast_violations?.length || 0} 处高危命中</span>
                  </div>
                  <div className="p-3 font-mono text-xs overflow-x-auto space-y-0.5">
                    {codeLines.map((line, i) => {
                      const ln = i + 1;
                      const hit = badLineMap.get(ln);
                      return (
                        <div key={ln} className={`flex items-start gap-3 px-2 py-0.5 rounded ${hit ? 'bg-rose-500/25 border-l-2 border-rose-400' : ''}`}>
                          <span className="w-6 text-right text-slate-500 select-none">{ln}</span>
                          <span className={`flex-1 whitespace-pre ${hit ? 'text-rose-200 font-semibold' : 'text-slate-200'}`}>{line}</span>
                          {hit && <span className="shrink-0 text-[10px] px-1.5 py-0.5 rounded bg-rose-600 text-white">{hit.rule}</span>}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {alert.sandbox_stderr && alert.sandbox_stderr.length > 0 && (
                <div className="rounded-xl border border-slate-200 bg-[#0B1120] p-3 font-mono text-[11px] text-rose-300 space-y-1">
                  <div className="text-slate-400 uppercase text-[10px]">Isolated Subprocess Sandbox Output</div>
                  {alert.sandbox_stderr.map((l, idx) => (
                    <div key={idx}>{l}</div>
                  ))}
                </div>
              )}
            </div>

            <div className="px-5 py-3 bg-slate-50 border-t border-slate-200 flex items-center justify-between">
              <span className="text-xs text-slate-500 font-mono">审计记录已落盘至 SQLite memory_events &amp; security_events.jsonl</span>
              <button onClick={onClose} className="px-4 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold">
                确认并关闭警报
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
};
