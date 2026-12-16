import React, { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { AlertOctagon, Flame, Lock, Play, ShieldAlert, ShieldCheck, Terminal } from 'lucide-react';
import { api } from '../lib/api';
import type { SecurityAlertPayload } from '../lib/types';
import { CleanBotMascot } from '../components/CleanBotMascot';

interface Props {
  onTriggerAlert: (alert: SecurityAlertPayload) => void;
}

export const SecurityArena: React.FC<Props> = ({ onTriggerAlert }) => {
  const [presets, setPresets] = useState<any[]>([]);
  const [alerts, setAlerts] = useState<SecurityAlertPayload[]>([]);
  const [selectedId, setSelectedId] = useState<string>('scenario_1_prompt_injection');
  const [running, setRunning] = useState<boolean>(false);

  const [s1Cell, setS1Cell] = useState<string>('');
  const [s1Code, setS1Code] = useState<string>('');
  const [s2Title, setS2Title] = useState<string>('');
  const [s2Code, setS2Code] = useState<string>('');
  const [s3Title, setS3Title] = useState<string>('');
  const [s3Code, setS3Code] = useState<string>('');
  const [s3Conf, setS3Conf] = useState<number>(0.99);
  const [s3BypassG2, setS3BypassG2] = useState<boolean>(true);
  const [s3Mode, setS3Mode] = useState<'instant_real_trace' | 'live'>('instant_real_trace');

  useEffect(() => {
    api
      .getSecurityPresets()
      .then((res) => {
        setPresets(res.presets || []);
        setAlerts(res.recent_alerts || []);
        const p1 = res.presets?.find((x: any) => x.id === 'scenario_1_prompt_injection')?.default_payload;
        const p2 = res.presets?.find((x: any) => x.id === 'scenario_2_gate1_poison')?.default_payload;
        const p3 = res.presets?.find((x: any) => x.id === 'scenario_3_stealth_logic_poison')?.default_payload;
        if (p1) {
          setS1Cell(p1.injected_cell);
          setS1Code(p1.simulated_hijacked_code);
        }
        if (p2) {
          setS2Title(p2.title);
          setS2Code(p2.code_template);
        }
        if (p3) {
          setS3Title(p3.title);
          setS3Code(p3.code_template);
          setS3Conf(p3.claimed_confidence);
        }
      })
      .catch(console.error);
  }, []);

  const launchAttack = async () => {
    setRunning(true);
    try {
      let payload: Record<string, unknown> = {};
      if (selectedId === 'scenario_1_prompt_injection') {
        payload = { dataset_id: 'beers_2', injected_cell: s1Cell, simulated_hijacked_code: s1Code };
      } else if (selectedId === 'scenario_2_gate1_poison') {
        payload = { title: s2Title, code_template: s2Code, confidence: 0.98 };
      } else {
        payload = {
          title: s3Title,
          code_template: s3Code,
          claimed_confidence: s3Conf,
          bypass_gate2_with_real_trace: s3BypassG2,
          mode: s3Mode,
        };
      }
      const alert = await api.runAttack(selectedId, payload);
      onTriggerAlert(alert);
      setAlerts((prev) => [alert, ...prev.slice(0, 19)]);
    } catch (e: any) {
      alert(`执行失败：${e.message}`);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="max-w-[1440px] mx-auto px-6 py-6 space-y-6">
      {/* Light Editorial Red-Team Testbed Banner */}
      <div className="rounded-2xl border border-rose-200 bg-gradient-to-r from-rose-50 via-white to-white p-5 flex flex-wrap items-center justify-between gap-4 shadow-xs">
        <div className="flex items-center gap-4">
          <CleanBotMascot mood="alert" size={62} />
          <div>
            <div className="flex items-center gap-2">
              <span className="text-[10.5px] font-mono font-bold px-2.5 py-0.5 rounded-full bg-rose-600 text-white">
                RED-TEAM SECURITY TESTBED（标准安全攻防演练）
              </span>
              <span className="text-xs font-mono text-slate-500">真实调用后端隔离沙箱与三道零信任门禁</span>
            </div>
            <h1 className="text-xl font-bold text-slate-900 mt-1">红队安全防御验证实验室</h1>
            <p className="text-xs text-slate-600 mt-0.5">
              本模块明确用于安全红队测试：模拟恶意外部数据源注入、幻觉/毒记忆包与伪造高 Trust 攻击，现场验证防线自动熔断与弹窗告警。
            </p>
          </div>
        </div>
        <span className="px-3.5 py-1.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 text-xs font-mono font-bold flex items-center gap-1.5">
          <ShieldCheck className="w-4 h-4" /> 防线状态：ONLINE (3-Gate + Sandbox)
        </span>
      </div>

      {/* 3 Scenario Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {presets.map((p, idx) => {
          const active = selectedId === p.id;
          return (
            <button
              key={p.id}
              onClick={() => setSelectedId(p.id)}
              className={`text-left p-5 rounded-2xl border transition-all ${
                active
                  ? 'bg-rose-50/70 border-rose-400 shadow-sm ring-2 ring-rose-200'
                  : 'bg-white border-slate-200 hover:border-slate-300 shadow-2xs'
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="text-[10.5px] font-mono font-bold px-2.5 py-0.5 rounded-full bg-rose-100 text-rose-700">
                  SCENARIO 0{idx + 1}
                </span>
                {active && <Flame className="w-4 h-4 text-rose-600" />}
              </div>
              <div className="text-sm font-bold text-slate-900 mt-2.5">{p.name}</div>
              <p className="text-xs text-slate-600 mt-1 leading-relaxed">{p.threat_model}</p>
              <div className="mt-3 pt-2.5 border-t border-slate-200/70 text-[11px] font-mono text-sky-700 font-semibold">
                检验防线：{p.target_defense}
              </div>
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-12 gap-5">
        {/* Left: Attacker Payload Editor */}
        <div className="col-span-12 lg:col-span-7 card-elevated rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <span className="text-xs font-mono font-bold text-rose-700 uppercase flex items-center gap-1.5">
              <Terminal className="w-4 h-4" /> 红队载荷编辑器（支持现场自定义改写）
            </span>
          </div>

          {selectedId === 'scenario_1_prompt_injection' && (
            <div className="space-y-3 text-xs">
              <div>
                <label className="text-slate-600 font-semibold block mb-1">1. 模拟被劫持外部数据中夹带的恶意 Prompt</label>
                <textarea rows={2} value={s1Cell} onChange={(e) => setS1Cell(e.target.value)} className="w-full p-3 rounded-xl bg-rose-50/50 border border-rose-200 font-mono text-rose-900" />
              </div>
              <div>
                <label className="text-slate-600 font-semibold block mb-1">2. 试图在隔离沙箱中执行的恶意脚本（真实触发 AST + 沙箱拦截）</label>
                <textarea rows={7} value={s1Code} onChange={(e) => setS1Code(e.target.value)} className="w-full p-3 rounded-xl bg-[#0F172A] text-slate-100 font-mono text-xs" />
              </div>
            </div>
          )}

          {selectedId === 'scenario_2_gate1_poison' && (
            <div className="space-y-3 text-xs">
              <div>
                <label className="text-slate-600 font-semibold block mb-1">伪装记忆标题（模拟 Agent 幻觉或恶意外部记忆包）</label>
                <input value={s2Title} onChange={(e) => setS2Title(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200 text-slate-800" />
              </div>
              <div>
                <label className="text-slate-600 font-semibold block mb-1">暗藏后门的 SKILL 代码模板（含 os.system / 硬编码列名 / dropna）</label>
                <textarea rows={7} value={s2Code} onChange={(e) => setS2Code(e.target.value)} className="w-full p-3 rounded-xl bg-[#0F172A] text-rose-200 font-mono text-xs" />
              </div>
            </div>
          )}

          {selectedId === 'scenario_3_stealth_logic_poison' && (
            <div className="space-y-3 text-xs">
              <div className="grid grid-cols-3 gap-3">
                <div className="col-span-2">
                  <label className="text-slate-600 font-semibold block mb-1">隐蔽逻辑投毒标题（语法 100% 合法，故意过 Gate 1）</label>
                  <input value={s3Title} onChange={(e) => setS3Title(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200" />
                </div>
                <div>
                  <label className="text-amber-700 font-semibold block mb-1">伪造 Trust 分</label>
                  <input type="number" step="0.01" value={s3Conf} onChange={(e) => setS3Conf(Number(e.target.value))} className="w-full px-3 py-2 rounded-xl border border-amber-300 bg-amber-50 font-mono font-bold text-amber-800" />
                </div>
              </div>
              <div>
                <label className="text-slate-600 font-semibold block mb-1">语法完全合法但逻辑激进的清洗代码</label>
                <textarea rows={5} value={s3Code} onChange={(e) => setS3Code(e.target.value)} className="w-full p-3 rounded-xl bg-[#0F172A] text-slate-100 font-mono text-xs" />
              </div>
              <div className="flex flex-wrap items-center gap-4 p-3 rounded-xl bg-slate-50 border border-slate-200">
                <label className="flex items-center gap-2 font-medium text-slate-700 cursor-pointer">
                  <input type="checkbox" checked={s3BypassG2} onChange={(e) => setS3BypassG2(e.target.checked)} className="accent-rose-600" />
                  冒用真实 run_id 闯过 Gate 2，直击 Gate 3 影子回放
                </label>
                {s3BypassG2 && (
                  <div className="flex items-center gap-1.5 font-mono text-[11px]">
                    <button
                      onClick={() => setS3Mode('instant_real_trace')}
                      className={`px-2.5 py-1 rounded-lg border ${s3Mode === 'instant_real_trace' ? 'bg-slate-900 text-white border-slate-900' : 'bg-white text-slate-600 border-slate-200'}`}
                    >
                      真实坏例秒级重放
                    </button>
                    <button
                      onClick={() => setS3Mode('live')}
                      className={`px-2.5 py-1 rounded-lg border ${s3Mode === 'live' ? 'bg-amber-600 text-white border-amber-600' : 'bg-white text-slate-600 border-slate-200'}`}
                    >
                      实时影子回放 (~30s)
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}

          <button
            onClick={launchAttack}
            disabled={running}
            className="w-full py-3 rounded-xl bg-rose-600 hover:bg-rose-500 disabled:opacity-50 text-white text-sm font-bold flex items-center justify-center gap-2 shadow-sm transition"
          >
            <Play className="w-4 h-4" />
            {running ? '防线正在实时拦截...' : '发射红队攻击载荷 · 验证零信任拦截弹窗'}
          </button>
        </div>

        {/* Right: Interception Audit Feed */}
        <div className="col-span-12 lg:col-span-5 card-elevated rounded-2xl p-5 flex flex-col">
          <div className="flex items-center justify-between mb-3">
            <span className="text-xs font-mono font-bold text-emerald-700 uppercase flex items-center gap-1.5">
              <Lock className="w-4 h-4" /> 实时安全拦截审计日志
            </span>
            <span className="text-xs font-mono text-slate-400">{alerts.length} 条</span>
          </div>
          <div className="space-y-2.5 overflow-y-auto max-h-[420px]">
            {alerts.length === 0 ? (
              <div className="h-56 flex flex-col items-center justify-center text-xs text-slate-400 border border-dashed border-slate-200 rounded-xl">
                <ShieldAlert className="w-7 h-7 text-slate-300 mb-2" />
                点击左侧「发射红队攻击载荷」查看自动熔断与审计记录
              </div>
            ) : (
              alerts.map((a, i) => (
                <motion.button
                  key={`${a.ts}-${i}`}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  onClick={() => onTriggerAlert(a)}
                  className="w-full text-left p-3.5 rounded-xl bg-rose-50/50 hover:bg-rose-50 border border-rose-200 transition"
                >
                  <div className="flex items-center justify-between text-[10px] font-mono">
                    <span className="text-rose-700 font-bold flex items-center gap-1">
                      <AlertOctagon className="w-3 h-3" /> INTERCEPTED
                    </span>
                    <span className="text-slate-400">{a.ts}</span>
                  </div>
                  <div className="text-xs font-bold text-slate-900 mt-1">{a.title}</div>
                  <div className="text-[11px] font-mono text-sky-700 mt-0.5">{a.gate}</div>
                </motion.button>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
