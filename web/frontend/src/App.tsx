import React, { useCallback, useEffect, useState } from 'react';
import { BarChart3, CheckCircle2, Compass, History, Loader2, Lock, RotateCcw, Settings2, ShieldAlert, Sparkles, Unlock } from 'lucide-react';
import { api, type AuthStatusResponse } from './lib/api';
import { getTaskZhLabel } from './lib/taskLabels';
import type { PlanetItem, RunSnapshot, SecurityAlertPayload } from './lib/types';
import { HistoryDrawer } from './components/HistoryDrawer';
import { ModelSettingsModal } from './components/ModelSettingsModal';
import { PasscodeModal } from './components/PasscodeModal';
import { SecurityAlertModal } from './components/SecurityAlertModal';
import { ExplorePlaza } from './pages/ExplorePlaza';
import { PlanetRoom } from './pages/PlanetRoom';
import { MemoryStudio } from './pages/MemoryStudio';
import { SecurityArena } from './pages/SecurityArena';
import { ExperimentDashboard } from './pages/ExperimentDashboard';

type TabId = 'explore' | 'memory' | 'security' | 'report';

const NAV_TABS: Array<{ id: TabId; label: string; icon: React.FC<{ className?: string }> }> = [
  { id: 'explore', label: '探索广场', icon: Compass },
  { id: 'memory', label: '记忆工坊', icon: Sparkles },
  { id: 'security', label: '安全红队测试', icon: ShieldAlert },
  { id: 'report', label: '学术实验报告', icon: BarChart3 },
];

export default function App() {
  const [activeTab, setActiveTab] = useState<TabId>('explore');
  const [activePlanet, setActivePlanet] = useState<PlanetItem | null>(null);
  const [replaySnapshot, setReplaySnapshot] = useState<RunSnapshot | null>(null);
  const [distillRunId, setDistillRunId] = useState<string | null>(null);
  const [historyOpen, setHistoryOpen] = useState<boolean>(false);
  const [settingsOpen, setSettingsOpen] = useState<boolean>(false);
  const [securityAlert, setSecurityAlert] = useState<SecurityAlertPayload | null>(null);
  const [resetting, setResetting] = useState<boolean>(false);
  const [memoryKey, setMemoryKey] = useState<number>(0);
  const [llmVersion, setLlmVersion] = useState<number>(0);
  const [authState, setAuthState] = useState<AuthStatusResponse | null>(null);
  const [passcodeOpen, setPasscodeOpen] = useState<boolean>(false);
  const [passcodeHint, setPasscodeHint] = useState<string | undefined>(undefined);

  const refreshAuthStatus = useCallback(() => {
    api
      .authStatus()
      .then((res) => setAuthState(res))
      .catch(() => {});
  }, []);

  useEffect(() => {
    refreshAuthStatus();
    const onAuthRequired = (ev: Event) => {
      const detail = (ev as CustomEvent<{ message?: string }>).detail;
      setPasscodeHint(detail?.message);
      setPasscodeOpen(true);
    };
    const onAuthChanged = () => {
      refreshAuthStatus();
    };
    window.addEventListener('cleanvault:auth-required', onAuthRequired);
    window.addEventListener('cleanvault:auth-changed', onAuthChanged);
    return () => {
      window.removeEventListener('cleanvault:auth-required', onAuthRequired);
      window.removeEventListener('cleanvault:auth-changed', onAuthChanged);
    };
  }, [refreshAuthStatus]);

  // Detached background live-cleaning job state (survives tab switches & history browsing!)
  const [bgJob, setBgJob] = useState<{ jobId: string; planet: PlanetItem; status: string } | null>(null);

  useEffect(() => {
    if (!bgJob || bgJob.status !== 'running') return;
    const iv = window.setInterval(() => {
      api
        .listCleanJobs()
        .then((res) => {
          const found = (res.jobs || []).find((j) => j.job_id === bgJob.jobId);
          if (found && found.finished) {
            setBgJob((prev) => (prev && prev.jobId === found.job_id ? { ...prev, status: found.status } : prev));
          }
        })
        .catch(() => {});
    }, 2500);
    return () => window.clearInterval(iv);
  }, [bgJob?.jobId, bgJob?.status]);

  const handleSelectHistory = async (runId: string) => {
    try {
      const detail = await api.getHistoryDetail(runId);
      setReplaySnapshot(detail);
      setActivePlanet({
        id: detail.task_id,
        kind: detail.source === 'web_live' ? 'public_api' : 'benchmark',
        constellation: 'benchmark',
        constellation_label: '历史轨迹重放',
        title: `${detail.task_id}（历史重放 · Group ${detail.group}）`,
        subtitle: `Run ID: ${detail.run_id}`,
        provider: detail.source,
        chart_type: 'benchmark_bar',
        accent: 'sky',
        orbit: { ring: 1, angle: 0 },
        raw_traps: [],
        shared_memory_tags: [],
      });
      setHistoryOpen(false);
      setActiveTab('explore');
    } catch (e: any) {
      alert(`载入历史轨迹失败：${e.message}`);
    }
  };

  const handleResetBaseline = async () => {
    if (!window.confirm('确认将演示沙盒记忆库重置回纯净 v2 基准状态（4 条 ACTIVE 记忆）？原始实验归档文件不受影响。')) {
      return;
    }
    setResetting(true);
    try {
      await api.resetWorkspace();
      setMemoryKey((k) => k + 1);
      alert('已重置为纯净 v2 基准记忆库！');
    } catch (e: any) {
      if (e?.status !== 401) {
        alert(`重置失败：${e.message}`);
      }
    } finally {
      setResetting(false);
    }
  };

  const handleToggleLock = async () => {
    if (authState?.unlocked) {
      if (!window.confirm('确认切换回公网只读展示模式？切换后将清除本地解锁会话。')) return;
      try {
        await api.lock();
        refreshAuthStatus();
      } catch {
        // ignore
      }
    } else {
      setPasscodeHint(undefined);
      setPasscodeOpen(true);
    }
  };

  const isViewingLiveBgJob =
    !!bgJob && activeTab === 'explore' && activePlanet?.id === bgJob.planet.id && replaySnapshot === null;

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A] flex flex-col">
      {/* Crisp Apple/Notion Light Top Navigation Bar */}
      <header className="h-15 px-6 bg-white/90 backdrop-blur-md border-b border-slate-200/90 flex items-center justify-between gap-4 sticky top-0 z-30">
        {/* Brand */}
        <button
          onClick={() => {
            setActivePlanet(null);
            setReplaySnapshot(null);
            setActiveTab('explore');
          }}
          className="flex items-center gap-2.5 text-left shrink-0"
        >
          <div className="w-8 h-8 rounded-xl bg-slate-900 text-white flex items-center justify-center shadow-xs">
            <Sparkles className="w-4 h-4 text-sky-300" />
          </div>
          <div>
            <div className="text-sm font-extrabold tracking-tight text-slate-900 flex items-center gap-2">
              CleanVault DataVerse
              <span className="text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full bg-sky-50 text-sky-700 border border-sky-200">
                v2 CEGAR
              </span>
            </div>
            <div className="text-[10.5px] text-slate-400 hidden sm:block">
              全网公开数据探索 × 记忆自进化 AI 净化平台
            </div>
          </div>
        </button>

        {/* Clean 4-Tab Nav */}
        <nav className="flex items-center gap-1 bg-slate-100/90 p-1 rounded-xl border border-slate-200/80">
          {NAV_TABS.map((t) => {
            const Icon = t.icon;
            const active = activeTab === t.id;
            const isSec = t.id === 'security';
            return (
              <button
                key={t.id}
                onClick={() => {
                  if (t.id === 'explore') {
                    setActivePlanet(null);
                    setReplaySnapshot(null);
                  }
                  setActiveTab(t.id);
                }}
                className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition whitespace-nowrap ${
                  active
                    ? isSec
                      ? 'bg-rose-600 text-white shadow-xs'
                      : 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Icon className={`w-3.5 h-3.5 ${isSec && !active ? 'text-rose-500' : ''}`} />
                {t.label}
              </button>
            );
          })}
        </nav>

        {/* Right Controls */}
        <div className="flex items-center gap-2 shrink-0">
          {bgJob && !isViewingLiveBgJob && (
            <button
              onClick={() => {
                setReplaySnapshot(null);
                setActivePlanet(bgJob.planet);
                setActiveTab('explore');
              }}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold border transition shadow-2xs ${
                bgJob.status === 'running'
                  ? 'bg-emerald-50 border-emerald-300 text-emerald-800 hover:bg-emerald-100'
                  : 'bg-sky-50 border-sky-300 text-sky-800 hover:bg-sky-100'
              }`}
              title="后台清洗任务不中断，点击立刻切回实时推演界面"
            >
              {bgJob.status === 'running' ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin text-emerald-600" />
              ) : (
                <CheckCircle2 className="w-3.5 h-3.5 text-sky-600" />
              )}
              <span>
                {bgJob.status === 'running'
                  ? `后台净化中 (${getTaskZhLabel(bgJob.planet.id)})`
                  : `后台净化已完成 (${getTaskZhLabel(bgJob.planet.id)})`}
              </span>
            </button>
          )}
          {authState?.auth_required === false ? (
            <span
              title={`校内直连免密开放模式（今日 AI 调用 ${authState.quota.used_today}/${authState.quota.daily_limit}）`}
              className="hidden md:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold border bg-emerald-50 border-emerald-200 text-emerald-800"
            >
              <Unlock className="w-3.5 h-3.5 text-emerald-600" />
              <span>校内直连 ({authState.quota.used_today}/{authState.quota.daily_limit})</span>
            </span>
          ) : (
            <button
              onClick={handleToggleLock}
              title={
                authState?.unlocked
                  ? `已解锁 AI 与写入权限（今日 AI 调用 ${authState.quota.used_today}/${authState.quota.daily_limit}），点击切换回只读模式`
                  : '当前处于零成本只读展示模式，点击输入口令解锁 AI 清洗与记忆编辑'
              }
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold border transition ${
                authState?.unlocked
                  ? 'bg-emerald-50 hover:bg-emerald-100 border-emerald-200 text-emerald-800'
                  : 'bg-amber-50 hover:bg-amber-100 border-amber-200 text-amber-800'
              }`}
            >
              {authState?.unlocked ? (
                <>
                  <Unlock className="w-3.5 h-3.5 text-emerald-600" />
                  <span className="hidden md:inline">
                    已解锁 ({authState.quota.used_today}/{authState.quota.daily_limit})
                  </span>
                </>
              ) : (
                <>
                  <Lock className="w-3.5 h-3.5 text-amber-600" />
                  <span className="hidden md:inline">只读模式 · 解锁</span>
                </>
              )}
            </button>
          )}
          <button
            onClick={() => setSettingsOpen(true)}
            title="热切换模型 API / FreeLLMAPI 本地聚合网关"
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 transition"
          >
            <Settings2 className="w-3.5 h-3.5 text-indigo-600" />
            <span className="hidden md:inline">模型端点</span>
          </button>
          <button
            onClick={() => setHistoryOpen(true)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 transition"
          >
            <History className="w-3.5 h-3.5 text-sky-600" /> 重放历史
          </button>
          <button
            onClick={handleResetBaseline}
            disabled={resetting}
            title="将演示记忆库重置回纯净 v2 基准状态"
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-white hover:bg-amber-50 border border-slate-200 hover:border-amber-300 text-slate-600 hover:text-amber-800 transition"
          >
            <RotateCcw className={`w-3.5 h-3.5 ${resetting ? 'animate-spin' : ''}`} />
            <span className="hidden lg:inline">重置 v2 基准库</span>
          </button>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1">
        {activeTab === 'explore' && !activePlanet && (
          <ExplorePlaza
            onEnterPlanet={(p) => {
              setReplaySnapshot(null);
              setActivePlanet(p);
            }}
          />
        )}
        {activeTab === 'explore' && activePlanet && (
          <PlanetRoom
            planet={activePlanet}
            replaySnapshot={replaySnapshot}
            activeLiveJobId={bgJob && bgJob.planet.id === activePlanet.id ? bgJob.jobId : null}
            llmVersion={llmVersion}
            onOpenModelSettings={() => setSettingsOpen(true)}
            onLiveJobStarted={(jobId, pl) => setBgJob({ jobId, planet: pl, status: 'running' })}
            onLiveJobEnded={(jobId, status) =>
              setBgJob((prev) => (prev && prev.jobId === jobId ? { ...prev, status } : prev))
            }
            onBack={() => {
              setActivePlanet(null);
              setReplaySnapshot(null);
            }}
            onOpenHistory={() => setHistoryOpen(true)}
            onJumpDistill={(rid) => {
              setDistillRunId(rid);
              setActiveTab('memory');
            }}
            onSecurityAlert={setSecurityAlert}
          />
        )}
        {activeTab === 'memory' && (
          <MemoryStudio
            key={memoryKey}
            initialDistillRunId={distillRunId}
            llmVersion={llmVersion}
            onOpenModelSettings={() => setSettingsOpen(true)}
            onSecurityAlert={setSecurityAlert}
          />
        )}
        {activeTab === 'security' && <SecurityArena onTriggerAlert={setSecurityAlert} />}
        {activeTab === 'report' && <ExperimentDashboard />}
      </main>

      <HistoryDrawer open={historyOpen} onClose={() => setHistoryOpen(false)} onSelectRun={handleSelectHistory} />
      <ModelSettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={() => setLlmVersion((v) => v + 1)}
      />
      <PasscodeModal
        open={passcodeOpen}
        hint={passcodeHint}
        onClose={() => setPasscodeOpen(false)}
        onUnlocked={() => refreshAuthStatus()}
      />
      <SecurityAlertModal alert={securityAlert} onClose={() => setSecurityAlert(null)} />
    </div>
  );
}
