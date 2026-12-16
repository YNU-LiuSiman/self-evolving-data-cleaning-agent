import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, Cpu, RefreshCw, Search, Settings2 } from 'lucide-react';
import { api } from '../lib/api';

interface Props {
  value: string;
  onChange: (model: string) => void;
  disabled?: boolean;
  label?: string;
  onOpenSettings?: () => void;
  compact?: boolean;
  refreshKey?: number;
}

/** Inline searchable per-run model selector backed by cached_models + live /api/llm/test refresh. */
export const InlineModelPicker: React.FC<Props> = ({
  value,
  onChange,
  disabled = false,
  label = '本次调用模型',
  onOpenSettings,
  compact = false,
  refreshKey = 0,
}) => {
  const [open, setOpen] = useState(false);
  const [models, setModels] = useState<string[]>([]);
  const [defaultModel, setDefaultModel] = useState<string>('');
  const [baseUrl, setBaseUrl] = useState<string>('');
  const [query, setQuery] = useState<string>('');
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const boxRef = useRef<HTMLDivElement | null>(null);

  const loadConfig = async () => {
    try {
      const cfg = await api.getLlmConfig();
      setDefaultModel(cfg.model || '');
      setBaseUrl(cfg.base_url || '');
      setModels(cfg.cached_models || (cfg.model ? [cfg.model] : []));
      if (!value && cfg.model) onChange(cfg.model);
    } catch {
      // keep existing state
    }
  };

  useEffect(() => {
    loadConfig();
  }, [refreshKey]);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, [open]);

  const handleRefreshModels = async (e: React.MouseEvent) => {
    e.stopPropagation();
    setRefreshing(true);
    try {
      const res = await api.testLlmConfig({ base_url: baseUrl, model: value || defaultModel });
      if (res.ok && Array.isArray(res.sample_models) && res.sample_models.length > 0) {
        setModels(res.sample_models);
      }
    } finally {
      setRefreshing(false);
    }
  };

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return models;
    return models.filter((m) => m.toLowerCase().includes(q));
  }, [models, query]);

  const activeModel = value || defaultModel || '默认模型';

  return (
    <div ref={boxRef} className="relative">
      <div
        onClick={() => !disabled && setOpen((o) => !o)}
        className={`flex items-center justify-between gap-2 rounded-xl border bg-white transition cursor-pointer ${
          compact ? 'px-2.5 py-1.5 text-[11px]' : 'px-3.5 py-2 text-xs'
        } ${disabled ? 'opacity-50 cursor-not-allowed' : 'hover:border-sky-300 border-slate-200'}`}
      >
        <div className="flex items-center gap-1.5 min-w-0">
          <Cpu className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
          {label && <span className="text-slate-500 font-medium shrink-0">{label}:</span>}
          <span className="font-mono font-bold text-slate-900 truncate">{activeModel}</span>
          {models.length > 1 && (
            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 shrink-0">
              {models.length}可选
            </span>
          )}
        </div>
        <ChevronDown className={`w-3.5 h-3.5 text-slate-400 shrink-0 transition ${open ? 'rotate-180' : ''}`} />
      </div>

      {open && (
        <div className="absolute right-0 left-0 min-w-[290px] mt-1.5 z-40 rounded-2xl bg-white border border-slate-200 shadow-2xl overflow-hidden">
          <div className="p-2.5 border-b border-slate-100 bg-slate-50 space-y-2">
            <div className="flex items-center justify-between text-[10.5px] font-mono text-slate-500">
              <span className="truncate max-w-[190px]">{baseUrl || '当前端点'}</span>
              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  onClick={handleRefreshModels}
                  disabled={refreshing}
                  className="px-1.5 py-0.5 rounded bg-white border border-slate-200 hover:bg-slate-100 text-slate-700 flex items-center gap-1"
                  title="重新从当前网关拉取 /models"
                >
                  <RefreshCw className={`w-3 h-3 ${refreshing ? 'animate-spin' : ''}`} /> 刷新
                </button>
                {onOpenSettings && (
                  <button
                    type="button"
                    onClick={() => {
                      setOpen(false);
                      onOpenSettings();
                    }}
                    className="px-1.5 py-0.5 rounded bg-white border border-slate-200 hover:bg-slate-100 text-indigo-700 flex items-center gap-1"
                  >
                    <Settings2 className="w-3 h-3" /> 换网关
                  </button>
                )}
              </div>
            </div>
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="搜模型或输入自定义名称回车..."
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && query.trim()) {
                    onChange(query.trim());
                    setOpen(false);
                    setQuery('');
                  }
                }}
                className="w-full pl-8 pr-2.5 py-1.5 rounded-lg bg-white border border-slate-200 text-xs font-mono text-slate-800 focus:outline-none focus:border-indigo-400"
              />
            </div>
          </div>

          <div className="max-h-56 overflow-y-auto p-1.5 space-y-0.5">
            {filtered.map((m) => {
              const sel = m === activeModel;
              return (
                <button
                  key={m}
                  type="button"
                  onClick={() => {
                    onChange(m);
                    setOpen(false);
                  }}
                  className={`w-full text-left px-2.5 py-1.5 rounded-lg text-[11px] font-mono flex items-center justify-between gap-2 transition ${
                    sel ? 'bg-indigo-50 text-indigo-800 font-bold' : 'text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <span className="truncate">{m}</span>
                  {sel && <Check className="w-3.5 h-3.5 text-indigo-600 shrink-0" />}
                </button>
              );
            })}
            {query.trim() && !models.includes(query.trim()) && (
              <button
                type="button"
                onClick={() => {
                  onChange(query.trim());
                  setOpen(false);
                  setQuery('');
                }}
                className="w-full text-left px-2.5 py-1.5 rounded-lg text-[11px] font-mono bg-sky-50 text-sky-800 hover:bg-sky-100"
              >
                + 使用自定义模型 “{query.trim()}”
              </button>
            )}
            {filtered.length === 0 && !query.trim() && (
              <div className="py-4 text-center text-[11px] text-slate-400">暂无缓存模型，点击上方「刷新」拉取 /models</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
