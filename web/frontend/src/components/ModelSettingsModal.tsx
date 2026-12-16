import React, { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { CheckCircle2, Cpu, PlugZap, RefreshCw, X, XCircle } from 'lucide-react';
import { api } from '../lib/api';

interface Props {
  open: boolean;
  onClose: () => void;
}

export const ModelSettingsModal: React.FC<Props> = ({ open, onClose }) => {
  const [presets, setPresets] = useState<any[]>([]);
  const [preset, setPreset] = useState<string>('default');
  const [baseUrl, setBaseUrl] = useState<string>('');
  const [model, setModel] = useState<string>('');
  const [apiKey, setApiKey] = useState<string>('');
  const [maskedKey, setMaskedKey] = useState<string>('');
  const [testing, setTesting] = useState<boolean>(false);
  const [saving, setSaving] = useState<boolean>(false);
  const [testResult, setTestResult] = useState<any>(null);

  useEffect(() => {
    if (!open) return;
    setTestResult(null);
    api.getLlmConfig().then((cfg) => {
      setPresets(cfg.presets || []);
      setPreset(cfg.preset || 'default');
      setBaseUrl(cfg.base_url || '');
      setModel(cfg.model || '');
      setMaskedKey(cfg.masked_key || '');
      setApiKey('');
    });
  }, [open]);

  const applyPreset = (p: any) => {
    setPreset(p.id);
    setBaseUrl(p.base_url);
    setModel(p.model);
    setTestResult(null);
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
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
        clear_custom_key: preset === 'default' && !apiKey,
      });
      setMaskedKey(res.masked_key);
      setApiKey('');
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
            className="w-full max-w-xl rounded-2xl bg-white border border-slate-200 shadow-2xl overflow-hidden"
          >
            <div className="px-5 py-4 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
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

            <div className="p-5 space-y-4 text-xs">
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
                      API Key <span className="text-slate-400 font-normal">({maskedKey})</span>
                    </label>
                    <input
                      type="password"
                      value={apiKey}
                      onChange={(e) => setApiKey(e.target.value)}
                      placeholder="留空则沿用当前密钥"
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono text-slate-800 focus:outline-none focus:border-sky-500"
                    />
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
                  <div className="flex-1 font-mono text-[11px]">
                    <div className="font-bold">{testResult.message}</div>
                    {testResult.sample_models?.length > 0 && (
                      <div className="mt-1 flex flex-wrap gap-1">
                        {testResult.sample_models.slice(0, 6).map((m: string) => (
                          <button
                            key={m}
                            onClick={() => setModel(m)}
                            className="px-1.5 py-0.5 rounded bg-white border border-emerald-200 text-emerald-800 hover:bg-emerald-100"
                          >
                            {m}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>

            <div className="px-5 py-3.5 bg-slate-50 border-t border-slate-200 flex items-center justify-between">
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
