import React, { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Clock, History, Play, Search, X } from 'lucide-react';
import { api } from '../lib/api';
import { getTaskZhLabel } from '../lib/taskLabels';
import type { HistorySummary } from '../lib/types';

interface Props {
  open: boolean;
  onClose: () => void;
  onSelectRun: (runId: string) => void;
}

export const HistoryDrawer: React.FC<Props> = ({ open, onClose, onSelectRun }) => {
  const [runs, setRuns] = useState<HistorySummary[]>([]);
  const [filter, setFilter] = useState<string>('');
  const [scope, setScope] = useState<'all' | 'web_live' | 'benchmark'>('all');
  const [loading, setLoading] = useState<boolean>(false);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    api
      .listHistory(120)
      .then((res) => setRuns(res.runs || []))
      .finally(() => setLoading(false));
  }, [open]);

  const liveCount = runs.filter((r) => r.source === 'web_live').length;

  const filtered = runs.filter((r) => {
    if (scope === 'web_live' && r.source !== 'web_live') return false;
    if (scope === 'benchmark' && r.source === 'web_live') return false;
    if (!filter.trim()) return true;
    const q = filter.toLowerCase();
    return (
      getTaskZhLabel(r.task_id).toLowerCase().includes(q) ||
      r.task_id.toLowerCase().includes(q) ||
      r.run_id.toLowerCase().includes(q) ||
      r.source.toLowerCase().includes(q) ||
      (r.model || '').toLowerCase().includes(q)
    );
  });

  const statusPill = (st: string) => {
    if (st === 'ok') return 'bg-emerald-50 text-emerald-700 border-emerald-200';
    if (st === 'stopped') return 'bg-amber-50 text-amber-800 border-amber-200';
    return 'bg-rose-50 text-rose-700 border-rose-200';
  };

  const statusText = (st: string) => {
    if (st === 'ok') return 'PASS';
    if (st === 'stopped') return '已停止';
    return '异常';
  };

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="fixed inset-0 z-50 bg-slate-900/35 backdrop-blur-[2px] flex justify-end"
          onClick={onClose}
        >
          <motion.div
            initial={{ x: 460 }}
            animate={{ x: 0 }}
            exit={{ x: 460 }}
            transition={{ type: 'spring', stiffness: 320, damping: 30 }}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-lg h-full bg-white border-l border-slate-200 flex flex-col shadow-2xl"
          >
            <div className="px-5 py-4 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
              <div>
                <div className="text-sm font-bold text-slate-900 flex items-center gap-2">
                  <History className="w-4 h-4 text-sky-600" /> 历史运行重放与人工核查
                </div>
                <div className="text-[11px] font-mono text-slate-500 mt-0.5">
                  自动保留每次 LIVE 运行（含成功/手动停止/异常轨迹）+ Benchmark 档案
                </div>
              </div>
              <button onClick={onClose} className="text-slate-400 hover:text-slate-800 p-1">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-3 border-b border-slate-100 space-y-2.5">
              <div className="flex items-center gap-1.5 text-[11px] font-medium">
                {[
                  { id: 'all', label: `全部 (${runs.length})` },
                  { id: 'web_live', label: `我的 LIVE 真跑 (${liveCount})` },
                  { id: 'benchmark', label: `Benchmark (${runs.length - liveCount})` },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    onClick={() => setScope(tab.id as any)}
                    className={`px-2.5 py-1 rounded-lg border transition ${
                      scope === tab.id
                        ? 'bg-slate-900 text-white border-slate-900'
                        : 'bg-white text-slate-600 border-slate-200 hover:bg-slate-50'
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
              <div className="flex items-center gap-2 px-3 py-2 rounded-xl bg-slate-50 border border-slate-200">
                <Search className="w-4 h-4 text-slate-400" />
                <input
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                  placeholder="搜索数据源或模型（api_openmeteo, flights_2, nemotron）..."
                  className="bg-transparent text-xs text-slate-800 flex-1 focus:outline-none"
                />
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-3 space-y-2">
              {loading ? (
                <div className="py-12 text-center text-xs font-mono text-slate-400">正在加载历史轨迹索引...</div>
              ) : filtered.length === 0 ? (
                <div className="py-12 text-center text-xs text-slate-400">暂无匹配记录</div>
              ) : (
                filtered.map((r) => (
                  <button
                    key={r.run_id}
                    onClick={() => onSelectRun(r.run_id)}
                    className="w-full text-left p-3.5 rounded-xl bg-white hover:bg-sky-50/60 border border-slate-200 hover:border-sky-300 transition shadow-2xs group"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span
                          className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded-full ${
                            r.source === 'web_live'
                              ? 'bg-emerald-100 text-emerald-800'
                              : 'bg-sky-100 text-sky-800'
                          }`}
                        >
                          {r.source === 'web_live' ? 'LIVE 真跑' : r.source.replace('benchmark_', '').toUpperCase()}
                        </span>
                        <span className={`text-[10px] font-mono font-bold px-1.5 py-0.5 rounded border ${statusPill(r.status)}`}>
                          {statusText(r.status)}
                        </span>
                        <span className="text-xs font-bold text-slate-900" title={r.task_id}>
                          {getTaskZhLabel(r.task_id)}
                        </span>
                        <span className="text-[10px] font-mono text-slate-400">Grp {r.group}</span>
                      </div>
                      <span className="text-[11px] font-semibold text-sky-600 flex items-center gap-1 shrink-0">
                        <Play className="w-3 h-3" /> 重放
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-3 mt-1.5 text-[11px] font-mono text-slate-500">
                      <span>改动 {r.changed_cells} 格</span>
                      {r.model && <span className="text-indigo-700 truncate max-w-[180px]">{r.model}</span>}
                      {r.precision !== null && <span className="text-sky-700 font-semibold">P={r.precision.toFixed(3)}</span>}
                      {r.edr !== null && (
                        <span className={r.edr >= 0 ? 'text-emerald-700 font-semibold' : 'text-amber-700 font-semibold'}>
                          EDR={r.edr >= 0 ? '+' : ''}
                          {r.edr.toFixed(3)}
                        </span>
                      )}
                      {r.false_edits !== null && <span className="text-rose-600">FP={r.false_edits}</span>}
                      <span className="ml-auto flex items-center gap-1 text-slate-400">
                        <Clock className="w-3 h-3" /> {r.elapsed_s}s
                      </span>
                    </div>
                  </button>
                ))
              )}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
};
