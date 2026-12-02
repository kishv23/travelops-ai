import { AnimatePresence, motion } from 'framer-motion';
import { ArrowRight, Boxes, Check, CheckCircle2, ChevronRight, CircleDashed, Cpu, Database, FileText, FlaskConical, Gauge, Hammer, Loader2, Play, Rocket, ShieldCheck, Sparkles, Terminal, TrendingUp, X, XCircle } from 'lucide-react';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { useSearchParams } from 'react-router-dom';
import { Badge, Burst, Empty, PageHeader, SectionTitle, Skeleton, statusTone, Tabs, useToast } from '../components/ui';
import VoiceConsole from '../components/VoiceConsole';
import { api, useApi, useEventStream } from '../lib/api';
import { useApp } from '../lib/app-context';
import { ago, cx } from '../lib/format';

const CAT_ICON: Record<string, React.ReactNode> = {
  data: <Database className="h-3.5 w-3.5" />,
  retrieval: <Boxes className="h-3.5 w-3.5" />,
  evaluation: <FlaskConical className="h-3.5 w-3.5" />,
  ml: <Cpu className="h-3.5 w-3.5" />,
  performance: <Gauge className="h-3.5 w-3.5" />,
  reporting: <FileText className="h-3.5 w-3.5" />,
  governance: <ShieldCheck className="h-3.5 w-3.5" />,
};

const GOALS = [
  'Run the full AI lifecycle and tell me what to improve',
  'Retrain the ranking model and compare it to production',
  'Evaluate every AI component for regressions',
  'Rebuild the retrieval layer and re-check RAG quality',
  'Check fare drift and latency',
];

function StepIcon({ status }: { status: string }) {
  if (status === 'RUNNING') return <Loader2 className="h-4 w-4 animate-spin text-accent" />;
  if (status === 'DONE') return <CheckCircle2 className="h-4 w-4 text-ok" />;
  if (status === 'FAILED') return <XCircle className="h-4 w-4 text-bad" />;
  return <CircleDashed className="h-4 w-4 text-faint" />;
}

const RATIO = /(precision|recall|mrr|faithfulness|ndcg|accuracy|exact_match|f1|compliance)/;
function metricFmt(k: string, v: any) {
  if (typeof v !== 'number') return String(v);
  if (k.includes('_ms')) return `${v.toFixed(1)} ms`;
  if (RATIO.test(k) && v <= 1) return `${(v * 100).toFixed(1)}%`;
  return v.toLocaleString();
}

function RunView({ runId, onFinished }: { runId: string; onFinished: () => void }) {
  const { me } = useApp();
  const toast = useToast();
  const { data: run, reload, setData } = useApi<any>(`forge/runs/${runId}`);
  const [logs, setLogs] = useState<string[]>([]);
  const [tab, setTab] = useState<'live' | 'report' | 'results'>('live');
  const [decided, setDecided] = useState<Record<string, 'approved' | 'rejected'>>({});
  const [celebrate, setCelebrate] = useState(0);
  const consoleRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setLogs([]);
    setTab('live');
  }, [runId]);

  useEffect(() => {
    if (run && run.steps && logs.length === 0) setLogs(run.steps.flatMap((s: any) => s.logs || []));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run?.id]);

  useEventStream(`/api/v1/forge/runs/${runId}/stream?replay=0`, (e) => {
    if (e.type === 'step.log') setLogs((l) => [...l, e.payload.line]);
    if (e.type === 'step.start' || e.type === 'step.done' || e.type === 'metric') {
      setData((r: any) => {
        if (!r) return r;
        const steps = [...(r.steps || [])];
        if (e.type === 'step.start' && steps[e.payload.index]) steps[e.payload.index] = { ...steps[e.payload.index], status: 'RUNNING' };
        if (e.type === 'step.done' && steps[e.payload.index]) steps[e.payload.index] = { ...steps[e.payload.index], status: e.payload.status, duration_ms: e.payload.duration_ms, result: e.payload.result, error: e.payload.error };
        const metrics = e.type === 'metric' ? { ...r.metrics, [e.payload.name]: e.payload.value } : r.metrics;
        return { ...r, steps, metrics, progress: { done: steps.filter((s: any) => s.status === 'DONE' || s.status === 'FAILED').length, total: steps.length } };
      });
    }
    if (e.type === 'run.done') {
      reload();
      onFinished();
      setTab('results');
    }
  });

  useEffect(() => {
    if (run?.status !== 'RUNNING') return;
    const t = window.setInterval(reload, 3000);
    return () => window.clearInterval(t);
  }, [run?.status, reload]);

  useEffect(() => {
    consoleRef.current?.scrollTo({ top: consoleRef.current.scrollHeight });
  }, [logs]);

  if (!run) return <Skeleton className="h-[480px] w-full rounded-2xl" />;

  const proposals = run.artifacts?.proposals || [];
  const pct = run.progress.total ? Math.round((run.progress.done / run.progress.total) * 100) : 0;
  const metricEntries = Object.entries(run.metrics || {}).filter(([, v]) => typeof v === 'number');

  const decide = async (p: any, approve: boolean) => {
    try {
      await api(`forge/proposals/${p.hitl_action_id}/${approve ? 'approve' : 'reject'}`, { method: 'POST', json: { operator_id: me?.user.email || 'operator' } });
      setDecided((d) => ({ ...d, [p.hitl_action_id]: approve ? 'approved' : 'rejected' }));
      if (approve) {
        setCelebrate((c) => c + 1);
        toast.push({ tone: 'ok', title: 'Improvement applied', body: p.title });
      }
    } catch (e: any) {
      toast.push({ tone: 'bad', title: 'Could not apply', body: e.message });
    }
  };

  return (
    <div className="card overflow-hidden">
      <Burst trigger={celebrate} />
      <div className="aurora border-b border-line/70 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Badge tone={statusTone(run.status)} dot>
                {run.status.toLowerCase().replace(/_/g, ' ')}
              </Badge>
              {run.playbook?.playbook && <Badge tone="accent">{run.playbook.playbook.replace('_', ' ')}</Badge>}
              <span className="text-xs text-faint">{ago(run.created_at)}</span>
            </div>
            <h3 className="mt-2 font-display text-xl font-semibold">“{run.goal}”</h3>
            <p className="mt-1 text-xs text-muted">{run.playbook?.rationale}</p>
          </div>
          <div className="text-right">
            <div className="font-display text-3xl font-semibold tabular-nums">{pct}%</div>
            <div className="text-[11px] text-faint">
              {run.progress.done}/{run.progress.total} steps
            </div>
          </div>
        </div>
        <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-line/60">
          <motion.div className="h-full rounded-full bg-gradient-to-r from-accent to-accent2" animate={{ width: `${pct}%` }} transition={{ duration: 0.5 }} />
        </div>
      </div>

      <div className="grid lg:grid-cols-[300px_1fr]">
        <ol className="border-b border-line/70 p-4 lg:border-b-0 lg:border-r">
          {(run.steps || []).map((s: any, i: number) => (
            <motion.li key={i} layout className={cx('flex items-center gap-3 rounded-xl px-2.5 py-2', s.status === 'RUNNING' && 'bg-accent/8')}>
              <StepIcon status={s.status} />
              <div className="min-w-0 flex-1">
                <div className={cx('truncate font-mono text-[12px]', s.status === 'PENDING' ? 'text-faint' : 'text-ink')}>{s.tool}</div>
                {s.error && <div className="truncate text-[10.5px] text-bad">{s.error}</div>}
              </div>
              <span className="text-faint">{CAT_ICON[s.category]}</span>
              {s.duration_ms !== undefined && <span className="w-12 text-right text-[10.5px] tabular-nums text-faint">{s.duration_ms < 1000 ? `${s.duration_ms}ms` : `${(s.duration_ms / 1000).toFixed(1)}s`}</span>}
            </motion.li>
          ))}
        </ol>
        <div className="min-w-0 p-4">
          <div className="mb-3 flex items-center justify-between">
            <Tabs
              value={tab}
              onChange={setTab}
              items={[
                { id: 'live', label: <><Terminal className="h-3.5 w-3.5" /> Live</> },
                { id: 'results', label: <><TrendingUp className="h-3.5 w-3.5" /> Results</>, count: metricEntries.length },
                { id: 'report', label: <><FileText className="h-3.5 w-3.5" /> Report</> },
              ]}
            />
          </div>
          {tab === 'live' && (
            <div ref={consoleRef} className="h-[360px] overflow-y-auto rounded-xl border border-line bg-[#05070c] p-3 font-mono text-[11.5px] leading-relaxed text-[#b8c0d8]">
              {logs.length === 0 && <div className="text-[#5c647e]">waiting for the agent…</div>}
              {logs.map((l, i) => (
                <motion.div key={i} className={cx('enter', l.includes('✖') && 'text-[#f8576d]', l.includes('MEDIUM') && 'text-[#fbbf24]')}>
                  <span className="text-[#5c647e]">{l.slice(0, 10)}</span>
                  {l.slice(10)}
                </motion.div>
              ))}
              {run.status === 'RUNNING' && <span className="inline-block h-3.5 w-2 animate-blink bg-[#22d3ee]" />}
            </div>
          )}
          {tab === 'results' && (
            <div className="space-y-4">
              {metricEntries.length === 0 ? (
                <Empty title="No metrics yet" body="Metrics appear here the moment each tool measures them." />
              ) : (
                <div className="grid grid-cols-2 gap-2 md:grid-cols-3 2xl:grid-cols-4">
                  {metricEntries.map(([k, v]) => {
                    const [area, name] = k.split('.');
                    return (
                      <motion.div key={k} className="enter card-raised p-3">
                        <div className="text-[10px] uppercase tracking-wider text-faint">{area}</div>
                        <div className="truncate text-xs text-muted">{name?.replace(/_/g, ' ')}</div>
                        <div className="mt-1 font-display text-lg font-semibold tabular-nums">{metricFmt(k, v)}</div>
                      </motion.div>
                    );
                  })}
                </div>
              )}
              {!!proposals.length && (
                <div>
                  <SectionTitle icon={<Sparkles className="h-4 w-4" />}>Forge recommends</SectionTitle>
                  <ul className="space-y-2">
                    {proposals.map((p: any, i: number) => {
                      const state = p.hitl_action_id ? decided[p.hitl_action_id] : 'noop';
                      return (
                        <li key={i} className={cx('rounded-2xl border p-4', state === 'approved' ? 'border-ok/30 bg-ok/5' : 'border-line bg-surface')}>
                          <div className="flex flex-wrap items-start justify-between gap-3">
                            <div className="min-w-0 flex-1">
                              <div className="flex items-center gap-2 text-sm font-semibold">
                                <Rocket className="h-4 w-4 text-accent" /> {p.title}
                              </div>
                              <div className="mt-1 text-xs text-muted">{p.why}</div>
                              <div className="mt-1 text-xs text-ok">Impact: {p.impact}</div>
                            </div>
                            {p.hitl_action_id && !state && (
                              <div className="flex gap-2">
                                <button className="btn-ghost h-8 px-2 text-xs" onClick={() => decide(p, false)}>
                                  <X className="h-3.5 w-3.5" />
                                </button>
                                <button className="btn-ok h-8 px-3 text-xs" onClick={() => decide(p, true)}>
                                  <Check className="h-3.5 w-3.5" /> Apply
                                </button>
                              </div>
                            )}
                            {state && state !== 'noop' && <Badge tone={state === 'approved' ? 'ok' : 'neutral'}>{state}</Badge>}
                            {p.risk && <Badge tone={p.risk === 'HIGH' ? 'bad' : p.risk === 'MEDIUM' ? 'warn' : 'neutral'}>risk {p.risk.toLowerCase()}</Badge>}
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}
            </div>
          )}
          {tab === 'report' && (
            <div className="prose-ops max-h-[520px] overflow-y-auto rounded-xl border border-line bg-surface p-4 text-sm">
              {run.report_md ? <ReactMarkdown>{run.report_md}</ReactMarkdown> : <div className="text-muted">The report is generated at the end of the run.</div>}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default function Forge() {
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const runId = params.get('run');
  const [goal, setGoal] = useState('');
  const [plan, setPlan] = useState<any>(null);
  const [starting, setStarting] = useState(false);
  const { data: runs, reload: reloadRuns } = useApi<any[]>('forge/runs?limit=15', { poll: 15000 });
  const { data: caps } = useApi<any>('forge/capabilities');
  const { data: registry, reload: reloadReg } = useApi<any[]>('forge/registry');

  useEffect(() => {
    if (!runId && runs && runs.length) setParams({ run: runs[0].id }, { replace: true });
  }, [runId, runs, setParams]);

  useEffect(() => {
    if (!goal.trim()) {
      setPlan(null);
      return;
    }
    const t = window.setTimeout(() => {
      api('forge/plan', { method: 'POST', json: { goal } }).then(setPlan).catch(() => setPlan(null));
    }, 350);
    return () => window.clearTimeout(t);
  }, [goal]);

  const start = async (g: string) => {
    if (!g.trim()) return;
    setStarting(true);
    try {
      const r = await api<any>('forge/runs', { method: 'POST', json: { goal: g } });
      setGoal('');
      setParams({ run: r.id });
      reloadRuns();
      toast.push({ tone: 'info', title: 'Forge is on it', body: `${r.steps.length} steps planned · ~${r.playbook?.est_seconds ?? '?'}s` });
    } catch (e: any) {
      toast.push({ tone: 'bad', title: 'Could not start', body: e.message });
    } finally {
      setStarting(false);
    }
  };

  const tools = caps?.tools || [];
  const toolsByCat = useMemo(() => {
    const m: Record<string, any[]> = {};
    tools.forEach((t: any) => (m[t.category] = [...(m[t.category] || []), t]));
    return m;
  }, [tools]);

  return (
    <div>
      <PageHeader
        eyebrow={<Badge tone="accent" dot>Forge · autonomous AI engineer</Badge>}
        title={
          <>
            Your AI engineer for travel tech. <span className="gradient-text">It never sleeps.</span>
          </>
        }
        subtitle="Tell Forge a goal in plain English. It plans, audits data, rebuilds indexes, retrains and compares models, runs every eval, writes the report — and asks you before shipping anything."
      />

      <div className="aurora card mb-4 p-5 md:p-6">
        <VoiceConsole variant="panel" />
      </div>

      <div className="card p-4">
        <div className="flex flex-col gap-3 md:flex-row">
          <div className="relative flex-1">
            <Hammer className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-accent" />
            <input className="input h-12 pl-10 text-[15px]" value={goal} onChange={(e) => setGoal(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && start(goal)} placeholder="e.g. “Make sure our ranking model is still the best we can ship”" />
          </div>
          <button className="btn-primary h-12 px-5" disabled={!goal.trim() || starting} onClick={() => start(goal)}>
            {starting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />} Run Forge
          </button>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {GOALS.map((g) => (
            <button key={g} className="rounded-full border border-line px-3 py-1 text-xs text-muted transition hover:border-accent/60 hover:text-ink" onClick={() => setGoal(g)}>
              {g}
            </button>
          ))}
        </div>
        <AnimatePresence>
          {plan && (
            <motion.div className="enter overflow-hidden">
              <div className="mt-4 rounded-xl border border-dashed border-accent/40 bg-accent/5 p-3">
                <div className="mb-2 flex items-center gap-2 text-xs text-muted">
                  <Sparkles className="h-3.5 w-3.5 text-accent" /> Plan preview · {plan.rationale} · ~{plan.est_seconds}s
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {plan.steps.map((s: any, i: number) => (
                    <React.Fragment key={i}>
                      <span className="inline-flex items-center gap-1 rounded-lg bg-surface px-2 py-1 font-mono text-[11px]">
                        <span className="text-faint">{CAT_ICON[s.category]}</span>
                        {s.tool}
                      </span>
                      {i < plan.steps.length - 1 && <ChevronRight className="h-3 w-3 text-faint" />}
                    </React.Fragment>
                  ))}
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      <div className="mt-6 grid gap-4 xl:grid-cols-[1fr_320px]">
        <div className="min-w-0">
          {runId ? (
            <RunView runId={runId} onFinished={() => (reloadRuns(), reloadReg())} />
          ) : runs && runs.length === 0 ? (
            <Empty icon={<Hammer className="h-5 w-5" />} title="Forge hasn't run yet" body="Pick a goal above — try the full AI lifecycle." action={<button className="btn-primary" onClick={() => start(GOALS[0])}>Run the full lifecycle</button>} />
          ) : (
            <Skeleton className="h-[480px] w-full rounded-2xl" />
          )}
        </div>
        <div className="space-y-4">
          <div className="card p-4">
            <SectionTitle>Run history</SectionTitle>
            <ul className="-mx-1 space-y-1">
              {(runs || []).map((r) => (
                <li key={r.id}>
                  <button onClick={() => setParams({ run: r.id })} className={cx('w-full rounded-xl px-2.5 py-2 text-left transition', r.id === runId ? 'bg-raised' : 'hover:bg-raised/60')}>
                    <div className="flex items-center gap-2">
                      <StepIcon status={r.status === 'RUNNING' ? 'RUNNING' : r.status === 'DONE' ? 'DONE' : r.status === 'DONE_WITH_ERRORS' ? 'FAILED' : 'PENDING'} />
                      <span className="flex-1 truncate text-[13px]">{r.goal}</span>
                    </div>
                    <div className="ml-6 mt-0.5 flex items-center gap-2 text-[10.5px] text-faint">
                      {r.progress.done}/{r.progress.total} steps · {ago(r.created_at)}
                    </div>
                  </button>
                </li>
              ))}
              {runs && !runs.length && <li className="px-2 text-xs text-muted">No runs yet.</li>}
            </ul>
          </div>
          <div className="card p-4">
            <SectionTitle icon={<Boxes className="h-4 w-4" />}>Model registry</SectionTitle>
            <ul className="space-y-2">
              {(registry || []).slice(0, 6).map((m) => (
                <li key={m.id} className="rounded-xl bg-raised px-3 py-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-mono text-[12px]">{m.model_name}</span>
                    <Badge tone={statusTone(m.stage)}>{m.stage}</Badge>
                  </div>
                  <div className="mt-0.5 flex items-center justify-between text-[10.5px] text-faint">
                    <span>v{m.version}</span>
                    {m.metrics?.ndcg_at_3 !== undefined && <span>NDCG@3 {Number(m.metrics.ndcg_at_3).toFixed(3)}</span>}
                    {m.metrics?.eval_perplexity !== undefined && <span>ppl {m.metrics.eval_perplexity}</span>}
                  </div>
                </li>
              ))}
              {!registry && <Skeleton className="h-20 w-full" />}
            </ul>
          </div>
          <div className="card p-4">
            <SectionTitle icon={<Cpu className="h-4 w-4" />} right={<span className="text-[11px] text-faint">{tools.length} tools</span>}>
              Toolbelt
            </SectionTitle>
            <div className="space-y-3">
              {Object.entries(toolsByCat).map(([cat, ts]) => (
                <div key={cat}>
                  <div className="mb-1 flex items-center gap-1.5 text-[10.5px] uppercase tracking-wider text-faint">
                    {CAT_ICON[cat]} {cat}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {ts.map((t: any) => (
                      <span key={t.name} title={t.description} className={cx('rounded-md border px-1.5 py-0.5 font-mono text-[10.5px]', t.requires_approval ? 'border-warn/40 text-warn' : 'border-line text-muted')}>
                        {t.name}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
            <div className="mt-3 flex items-center gap-1.5 text-[10.5px] text-faint">
              <ShieldCheck className="h-3 w-3 text-warn" /> amber tools only run after human approval
            </div>
          </div>
        </div>
      </div>
      <div className="mt-6 flex items-center justify-center gap-2 text-[11px] text-faint">
        Forge is planned by TravelOps-LM's tool-call head <ArrowRight className="h-3 w-3" /> executed by a durable step engine <ArrowRight className="h-3 w-3" /> governed by HITL
      </div>
    </div>
  );
}
