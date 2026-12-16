import React, { useEffect, useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { CheckCircle2, Cpu, PlugZap, RefreshCw, Search, X, XCircle } from 'lucide-react';
import { api } from '../lib/api';

interface Props {
  open: boolean;
  onClose: () => void;
  onSaved?: () => void;
}

const FALLBACK_PRESETS = [
  {
    id: 'default',
    label: '默认配置（NVIDIA NIM / 服务端密钥）',
    base_url: 'https://integrate.api.nvidia.com/v1',
    model: 'nvidia/nemotron-3.5-lightning-30b-a3b',
    hint: '默认走 NVIDIA NIM 官方接口，使用 .secrets/nvidia.key（支持多模型热切换）',
  },
  {
    id: 'freellmapi',
    label: 'FreeLLMAPI 本地免费聚合网关',
    base_url: 'http://localhost:3001/v1',
    model: 'auto',
    hint: '配合 tashfeenahmed/freellmapi 本地容器使用，自动聚合多厂免费额度与 429 故障转移',
  },
  {
    id: 'custom',
    label: '自定义 OpenAI 兼容端点',
    base_url: 'https://api.openai.com/v1',
    model: 'gpt-4o-mini',
    hint: '兼容 Groq / OpenRouter / DeepSeek / 硅基流动 / Ollama 等标准 /v1 接口',
  },
];

export const ModelSettingsModal: React.FC<Props> = ({ open, onClose, onSaved }) => {
  const [presets, setPresets] = useState<any[]>(FALLBACK_PRESETS);
  const [preset, setPreset] = useState<string>('default');
  const [baseUrl, setBaseUrl] = useState<string>('');
  const [model, setModel] = useState<string>('');
  const [apiKey, setApiKey] = useState<string>('');
  const [maskedKey, setMaskedKey] = useState<string>('服务端内置密钥');
  const [hasEffectiveKey, setHasEffectiveKey] = useState<boolean>(true);
  const [testing, setTesting] = useState<boolean>(false);
  const [saving, setSaving] = useState<boolean>(false);
  const [testResult, setTestResult] = useState<any>(null);
  const [modelFilter, setModelFilter] = useState<string>('');

  useEffect(() => {
    if (!open) return;
    setTestResult(null);
    setModelFilter('');
    api
      .getLlmConfig()
      .then((cfg) => {
        if (cfg.presets?.length) setPresets(cfg.presets);
        setPreset(cfg.preset || 'default');
        setBaseUrl(cfg.base_url || '');
        setModel(cfg.model || '');
        setMaskedKey(cfg.masked_key || '服务端内置密钥');
        setHasEffectiveKey(cfg.has_effective_key !== false);
        setApiKey('');
        if (Array.isArray(cfg.cached_models) && cfg.cached_models.length > 0) {
          setTestResult({
            ok: true,
            sample_models: cfg.cached_models,
            message: `已缓存 ${cfg.cached_models.length} 个可用模型（可直接点击切换，或点下方重新拉取）`,
          });
        }
      })
      .catch(() => {
        setPresets(FALLBACK_PRESETS);
      });
  }, [open]);

  const discoveredModels: string[] = useMemo(() => {
    const raw: string[] = testResult?.sample_models || [];
    const q = modelFilter.trim().toLowerCase();
    if (!q) return raw;
    return raw.filter((m) => m.toLowerCase().includes(q));
  }, [testResult, modelFilter]);

  const applyPreset = (p: any) => {
    setPreset(p.id);
    setBaseUrl(p.base_url);
    setModel(p.model);
    setTestResult(null);
    setModelFilter('');
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    setModelFilter('');
    try {
      const res = await api.testLlmConfig({ base_url: baseUrl, model, api_key: apiKey || undefined });
      setTestResult(res);
    } catch (e: any) {
      setTestResult({ ok: false, message: e.message });
    } finally {
      setTesting(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const res = await api.saveLlmConfig({
        preset,
        base_url: baseUrl,
        model,
        api_key: apiKey || undefined,
        clear_custom_key: false,
        cached_models: Array.isArray(testResult?.sample_models) ? testResult.sample_models : undefined,
      });
      setMaskedKey(res.masked_key || '已保存');
      setHasEffectiveKey(res.has_effective_key !== false);
      setApiKey('');
      onSaved?.();
      onClose();
    } catch (e: any) {
      alert(`保存失败：${e.message}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={onClose}
        >
          <motion.div
            initial={{ scale: 0.95, y: 10 }}
            animate={{ scale: 1, y: 0 }}
            exit={{ scale: 0.96, y: 8 }}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-xl max-h-[90vh] flex flex-col rounded-2xl bg-white border border-slate-200 shadow-2xl overflow-hidden"
          >
            <div className="px-5 py-4 bg-slate-50 border-b border-slate-200 flex items-center justify-between shrink-0">
              <div className="flex items-center gap-2.5">
                <div className="p-2 rounded-xl bg-sky-100 text-sky-700">
                  <Cpu className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-slate-900">模型 API 网关热切换（支持 FreeLLMAPI）</h3>
                  <p className="text-[11px] text-slate-500">无需重启服务，实时切换任意 OpenAI 兼容 /v1 端点</p>
                </div>
              </div>
              <button onClick={onClose} className="text-slate-400 hover:text-slate-800">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 space-y-4 text-xs overflow-y-auto flex-1">
              {/* 3 Quick Presets */}
              <div className="grid grid-cols-1 gap-2">
                {presets.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => applyPreset(p)}
                    className={`text-left p-3 rounded-xl border transition ${
                      preset === p.id
                        ? 'bg-sky-50 border-sky-400 ring-1 ring-sky-200'
                        : 'bg-white border-slate-200 hover:border-slate-300'
                    }`}
                  >
                    <div className="font-bold text-slate-900">{p.label}</div>
                    <div className="text-[11px] text-slate-500 mt-0.5">{p.hint}</div>
                  </button>
                ))}
              </div>

              <div className="space-y-3 pt-1">
                <div>
                  <label className="text-slate-600 font-semibold block mb-1">OpenAI 兼容 Base URL</label>
                  <input
                    value={baseUrl}
                    onChange={(e) => setBaseUrl(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono text-slate-800 focus:outline-none focus:border-sky-500"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="text-slate-600 font-semibold block mb-1">模型名称 (Model)</label>
                    <input
                      value={model}
                      onChange={(e) => setModel(e.target.value)}
                      placeholder="auto / gpt-4o-mini / ..."
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono text-slate-800 focus:outline-none focus:border-sky-500"
                    />
                  </div>
                  <div>
                    <label className="text-slate-600 font-semibold block mb-1">
                      API Key{' '}
                      <span className={hasEffectiveKey ? 'text-emerald-600 font-medium' : 'text-amber-600 font-medium'}>
                        ({hasEffectiveKey ? `✅ ${maskedKey}` : maskedKey})
                      </span>
                    </label>
                    <input
                      type="password"
                      value={apiKey}
                      onChange={(e) => setApiKey(e.target.value)}
                      placeholder={hasEffectiveKey ? '服务端已保存密钥，留空即可直接使用' : '请输入 API Key'}
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono text-slate-800 focus:outline-none focus:border-sky-500"
                    />
                    {hasEffectiveKey && !apiKey && (
                      <div className="text-[10.5px] text-emerald-700 mt-1">
                        密钥托管在服务端，换电脑/换浏览器也无需重复填写。
                      </div>
                    )}
                  </div>
                </div>
              </div>

              {preset === 'freellmapi' && (
                <div className="p-3 rounded-xl bg-indigo-50/70 border border-indigo-200 text-[11px] text-indigo-900 space-y-1">
                  <div className="font-bold">💡 FreeLLMAPI 本地聚合网关用法</div>
                  <div>
                    在本地启动 <code className="px-1 py-0.5 rounded bg-white font-mono">tashfeenahmed/freellmapi</code> 后，在其控制台填入各厂免费 Key 并生成统一 Key，粘贴到上方即可自动享有多模型 429 故障转移。
                  </div>
                </div>
              )}

              {testResult && (
                <div
                  className={`p-3 rounded-xl border flex items-start gap-2.5 ${
                    testResult.ok
                      ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                      : 'bg-rose-50 border-rose-200 text-rose-900'
                  }`}
                >
                  {testResult.ok ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  ) : (
                    <XCircle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
                  )}
                  <div className="flex-1 min-w-0 font-mono text-[11px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-bold">{testResult.message}</span>
                      {testResult.sample_models?.length > 0 && (
                        <span className="text-[10px] text-emerald-700 font-sans">
                          点击任意模型卡片即可填入（共 {testResult.sample_models.length} 个）
                        </span>
                      )}
                    </div>

                    {testResult.sample_models?.length > 8 && (
                      <div className="mt-2 relative">
                        <Search className="w-3.5 h-3.5 text-emerald-600/70 absolute left-2.5 top-1/2 -translate-y-1/2" />
                        <input
                          value={modelFilter}
                          onChange={(e) => setModelFilter(e.target.value)}
                          placeholder="快速过滤模型名称（如 deepseek / qwen / llama / gemma / kimi）..."
                          className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-white border border-emerald-200 text-[11px] font-sans text-slate-800 placeholder:text-slate-400 focus:outline-none focus:border-emerald-500"
                        />
                      </div>
                    )}

                    {testResult.sample_models?.length > 0 && (
                      <div className="mt-2 max-h-44 overflow-y-auto pr-1 flex flex-wrap gap-1.5">
                        {discoveredModels.length > 0 ? (
                          discoveredModels.map((m: string) => {
                            const selected = m === model;
                            return (
                              <button
                                key={m}
                                type="button"
                                onClick={() => setModel(m)}
                                className={`px-2 py-1 rounded-md border transition text-left ${
                                  selected
                                    ? 'bg-emerald-600 border-emerald-600 text-white font-bold shadow-xs'
                                    : 'bg-white border-emerald-200 text-emerald-800 hover:bg-emerald-100'
                                }`}
                              >
                                {m}
                              </button>
                            );
                          })
                        ) : (
                          <span className="text-slate-500 font-sans py-1">没有匹配 “{modelFilter}” 的模型</span>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>

            <div className="px-5 py-3.5 bg-slate-50 border-t border-slate-200 flex items-center justify-between shrink-0">
              <button
                onClick={handleTest}
                disabled={testing || !baseUrl}
                className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-white hover:bg-slate-100 border border-slate-300 text-slate-700 text-xs font-semibold"
              >
                {testing ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <PlugZap className="w-3.5 h-3.5 text-sky-600" />}
                测试连通性
              </button>
              <div className="flex items-center gap-2">
                <button onClick={onClose} className="px-3.5 py-1.5 rounded-xl border border-slate-200 bg-white text-slate-600 text-xs">
                  取消
                </button>
                <button
                  onClick={handleSave}
                  disabled={saving}
                  className="px-4 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold"
                >
                  {saving ? '生效中...' : '保存并立即热生效'}
                </button>
              </div>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
};
