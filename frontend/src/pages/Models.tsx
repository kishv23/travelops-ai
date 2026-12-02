import { motion } from 'framer-motion';
import { BrainCircuit, CheckCircle2, CircleSlash, Cpu, FlaskConical, Layers, Loader2, Lock, Play, Route, Sparkles, Timer, Wallet } from 'lucide-react';
import { useState } from 'react';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Badge, PageHeader, ProviderBadge, SectionTitle, Skeleton, Tabs, useToast } from '../components/ui';
import { api, useApi } from '../lib/api';
import { cx, num, pct } from '../lib/format';

const PRESETS: Record<string, string> = {
  understand: 'need a nonstop from bangalore to singapore next monday in business for 2 people',
  triage: JSON.stringify({ event_type: 'DELAY', flight_number: 'EK505', origin: 'BOM', destination: 'DXB', delay_minutes: 140, affected_passengers: 180, hours_to_departure: 2, missed_connections: 14 }, null, 2),
  tool_call: 'retrain the ranking model',
  policy: JSON.stringify({ question: 'how much does emirates charge for a date change?', facts: ['Emirates date change fee: AED 300 plus fare difference', 'Emirates changes permitted up to 24h before departure'] }, null, 2),
};

function Playground() {
  const toast = useToast();
  const [task, setTask] = useState<'understand' | 'triage' | 'tool_call' | 'policy'>('understand');
  const [text, setText] = useState(PRESETS.understand);
  const [out, setOut] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try {
      let r;
      if (task === 'understand') r = await api('lm/understand', { method: 'POST', json: { text } });
      else if (task === 'tool_call') r = await api('lm/tool-call', { method: 'POST', json: { text } });
      else if (task === 'triage') r = await api('lm/triage', { method: 'POST', json: { event: JSON.parse(text) } });
      else r = await api('lm/policy', { method: 'POST', json: JSON.parse(text) });
      setOut(r);
    } catch (e: any) {
      toast.push({ tone: 'bad', title: 'Playground error', body: e.message });
    } finally {
      setBusy(false);
    }
  };
  const { provider, confidence, latency_ms, ...rest } = out || {};
  return (
    <div className="card p-4">
      <SectionTitle icon={<Play className="h-4 w-4" />}>Playground</SectionTitle>
      <Tabs
        value={task}
        onChange={(t) => {
          setTask(t);
          setText(PRESETS[t]);
          setOut(null);
        }}
        items={[
          { id: 'understand', label: 'Understand' },
          { id: 'triage', label: 'Triage' },
          { id: 'tool_call', label: 'Tool call' },
          { id: 'policy', label: 'Grounded policy' },
        ]}
      />
      <div className="mt-3 grid gap-3 lg:grid-cols-2">
        <div>
          <textarea className="input h-44 resize-none font-mono text-[12.5px]" value={text} onChange={(e) => setText(e.target.value)} />
          <button className="btn-primary mt-2 w-full" onClick={run} disabled={busy}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />} Run on TravelOps-LM
          </button>
        </div>
        <div className="relative h-[220px] overflow-auto rounded-xl border border-line bg-[#05070c] p-3 font-mono text-[12px] leading-relaxed text-[#b8c0d8]">
          {out ? (
            <>
              <div className="mb-2">
                <ProviderBadge provider={provider} confidence={confidence} latency={latency_ms} />
              </div>
              <pre className="whitespace-pre-wrap">{JSON.stringify(rest, null, 2)}</pre>
            </>
          ) : (
            <div className="text-[#5c647e]">// output appears here — structured JSON, validated, with confidence</div>
          )}
        </div>
      </div>
    </div>
  );
}

export default function Models() {
  const toast = useToast();
  const { data: card, reload } = useApi<any>('lm/model-card');
  const { data: prov } = useApi<any>('lm/providers');
  const [running, setRunning] = useState(false);

  const cfg = card?.config || {};
  const tr = card?.training || {};
  const ev = card?.evaluation;
  const loss = (() => {
    let ema: number | null = null;
    return (tr.loss_curve || []).map((r: any) => {
      ema = ema === null ? r.loss : 0.8 * ema + 0.2 * r.loss;
      return { step: r.step, loss: Number((ema as number).toFixed(4)) };
    });
  })();
  const perTask = ev ? Object.entries(ev.per_task || {}).map(([k, v]: any) => ({ task: k, exact: Math.round(v.exact_match * 100), field: Math.round((v.field_accuracy ?? v.exact_match) * 100) })) : [];

  const runEval = async () => {
    setRunning(true);
    try {
      await api('lm/eval/run', { method: 'POST' });
      toast.push({ tone: 'info', title: 'Evaluation started', body: 'Results refresh automatically in ~30s.' });
      window.setTimeout(() => {
        reload();
        setRunning(false);
      }, 30000);
    } catch (e: any) {
      setRunning(false);
      toast.push({ tone: 'bad', title: 'Could not start eval', body: e.message });
    }
  };

  return (
    <div>
      <PageHeader
        eyebrow={<Badge tone="accent" dot>Owned model · trained in-house</Badge>}
        title={
          <>
            TravelOps-LM <span className="text-muted">{card?.version ? `v${card.version}` : ''}</span>
          </>
        }
        subtitle="A domain language model we built end-to-end — tokenizer, architecture, training data, weights and evals. It handles every structured decision in the platform on your own hardware, in milliseconds, with zero per-call API cost."
        actions={
          <button className="btn-outline" onClick={runEval} disabled={running || card?.status !== 'loaded'}>
            {running ? <Loader2 className="h-4 w-4 animate-spin" /> : <FlaskConical className="h-4 w-4" />} Re-run evaluation
          </button>
        }
      />

      {/* why */}
      <div className="grid gap-3 md:grid-cols-4">
        {[
          { icon: <Lock className="h-4 w-4" />, t: 'Data never leaves', b: 'Traveler PII and PNRs are understood on-prem.' },
          { icon: <Wallet className="h-4 w-4" />, t: '$0 per inference', b: 'No per-token bill for intent, triage or tool-calls.' },
          { icon: <Timer className="h-4 w-4" />, t: `${ev?.latency_ms?.p50 ?? '—'} ms p50`, b: 'Fast enough to sit in every request path.' },
          { icon: <Route className="h-4 w-4" />, t: 'Graceful by design', b: 'Low confidence? A deterministic engine answers instead.' },
        ].map((x, i) => (
          <motion.div style={{ animationDelay: `${i * 0.05}s` }} key={x.t} className="enter card p-4">
            <div className="mb-2 grid h-8 w-8 place-items-center rounded-lg bg-accent/12 text-accent">{x.icon}</div>
            <div className="font-semibold">{x.t}</div>
            <div className="mt-0.5 text-xs text-muted">{x.b}</div>
          </motion.div>
        ))}
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <div className="card p-4">
          <SectionTitle icon={<Layers className="h-4 w-4" />} right={<Badge tone={card?.status === 'loaded' ? 'ok' : 'warn'} dot>{card?.status === 'loaded' ? 'serving' : card?.status || '…'}</Badge>}>
            Architecture
          </SectionTitle>
          {!card ? (
            <Skeleton className="h-64 w-full" />
          ) : (
            <>
              <div className="flex flex-col items-center gap-1.5 py-2">
                <div className="w-[70%] rounded-lg border border-line bg-raised py-1.5 text-center text-[11px] text-muted">tokens · byte-BPE vocab {num(card.tokenizer?.vocab_size)}</div>
                <div className="h-3 w-px bg-line" />
                <div className="w-[80%] rounded-lg border border-accent2/40 bg-accent2/10 py-1.5 text-center text-[11px]">embedding {cfg.d_model}d + positions ({cfg.n_ctx})</div>
                {Array.from({ length: cfg.n_layer || 0 }).map((_, i) => (
                  <motion.div style={{ animationDelay: `${0.1 * i}s` }} key={i} className="enter w-[90%] rounded-lg border border-accent/40 bg-gradient-to-r from-accent/15 to-accent2/10 px-3 py-2 text-[11px]">
                    <div className="flex justify-between">
                      <span className="font-semibold">block {i + 1}</span>
                      <span className="text-muted">
                        {cfg.n_head}-head attention · MLP {cfg.d_model * 4}
                      </span>
                    </div>
                  </motion.div>
                ))}
                <div className="w-[80%] rounded-lg border border-line bg-raised py-1.5 text-center text-[11px] text-muted">layer-norm → tied LM head</div>
              </div>
              <div className="mt-3 grid grid-cols-3 gap-2 text-center">
                {[
                  ['parameters', card.parameters ? `${(card.parameters / 1e6).toFixed(2)}M` : '—'],
                  ['context', cfg.n_ctx],
                  ['heads', cfg.n_head],
                ].map(([k, v]) => (
                  <div key={k as string} className="rounded-xl bg-raised py-2">
                    <div className="font-display text-lg font-semibold">{v}</div>
                    <div className="text-[10.5px] text-faint">{k}</div>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>

        <div className="card p-4 xl:col-span-2">
          <SectionTitle icon={<Cpu className="h-4 w-4" />} right={<span className="text-[11px] text-faint">{tr.hardware} · {tr.wall_clock_minutes} min · {num(tr.steps)} steps</span>}>
            Training run
          </SectionTitle>
          {loss.length ? (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={loss} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                  <defs>
                    <linearGradient id="lossg" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="rgb(124 108 255)" stopOpacity={0.45} />
                      <stop offset="100%" stopColor="rgb(124 108 255)" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="rgb(var(--line))" strokeDasharray="3 6" vertical={false} />
                  <XAxis dataKey="step" tick={{ fill: 'rgb(var(--faint))', fontSize: 11 }} tickLine={false} axisLine={false} />
                  <YAxis scale="log" domain={['auto', 'auto']} tick={{ fill: 'rgb(var(--faint))', fontSize: 11 }} tickLine={false} axisLine={false} allowDataOverflow />
                  <Tooltip contentStyle={{ background: 'rgb(var(--surface))', border: '1px solid rgb(var(--line))', borderRadius: 12, fontSize: 12 }} labelFormatter={(l) => `step ${l}`} />
                  <Area type="monotone" dataKey="loss" stroke="rgb(124 108 255)" strokeWidth={2} fill="url(#lossg)" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <Skeleton className="h-56 w-full" />
          )}
          <div className="mt-3 grid grid-cols-2 gap-2 md:grid-cols-4">
            {[
              ['train examples', num(card?.data?.train_examples)],
              ['target tokens', num(tr.target_tokens)],
              ['final train loss', tr.final_train_loss ?? '—'],
              ['eval perplexity', tr.eval_perplexity ?? '—'],
            ].map(([k, v]) => (
              <div key={k as string} className="rounded-xl bg-raised px-3 py-2">
                <div className="text-[10.5px] text-faint">{k}</div>
                <div className="font-display text-base font-semibold tabular-nums">{v}</div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <div className="card p-4 xl:col-span-2">
          <SectionTitle icon={<FlaskConical className="h-4 w-4" />} right={ev && <span className="text-[11px] text-faint">{ev.examples} held-out examples</span>}>
            Evaluation
          </SectionTitle>
          {!ev ? (
            <div className="rounded-xl border border-dashed border-line p-6 text-center text-sm text-muted">No evaluation yet — run it to score exact-match, entity F1 and latency.</div>
          ) : (
            <div className="grid gap-4 md:grid-cols-[220px_1fr]">
              <div className="space-y-2">
                {[
                  ['Exact match', pct(ev.overall_exact_match)],
                  ['Entity F1', pct(ev.entity_f1)],
                  ['Latency p50 / p95', `${ev.latency_ms?.p50} / ${ev.latency_ms?.p95} ms`],
                ].map(([k, v]) => (
                  <div key={k} className="rounded-xl bg-raised px-3 py-2.5">
                    <div className="text-[10.5px] text-faint">{k}</div>
                    <div className="font-display text-xl font-semibold tabular-nums">{v}</div>
                  </div>
                ))}
              </div>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={perTask} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                    <CartesianGrid stroke="rgb(var(--line))" strokeDasharray="3 6" vertical={false} />
                    <XAxis dataKey="task" tick={{ fill: 'rgb(var(--muted))', fontSize: 11 }} tickLine={false} axisLine={false} />
                    <YAxis domain={[0, 100]} tick={{ fill: 'rgb(var(--faint))', fontSize: 11 }} tickLine={false} axisLine={false} unit="%" />
                    <Tooltip cursor={{ fill: 'rgb(var(--raised))' }} contentStyle={{ background: 'rgb(var(--surface))', border: '1px solid rgb(var(--line))', borderRadius: 12, fontSize: 12 }} />
                    <Bar dataKey="exact" name="exact match" fill="rgb(124 108 255)" radius={[6, 6, 0, 0]} />
                    <Bar dataKey="field" name="field accuracy" fill="rgb(34 211 238)" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
          {!!card?.evaluation_samples?.length && (
            <div className="mt-4">
              <div className="label mb-2">Sample predictions</div>
              <div className="grid gap-2 md:grid-cols-2">
                {card.evaluation_samples.slice(0, 4).map((s: any, i: number) => (
                  <div key={i} className="rounded-xl border border-line bg-surface p-3 text-[11.5px]">
                    <div className="mb-1 flex items-center justify-between">
                      <Badge tone="accent">{s.task}</Badge>
                      {s.prediction.trim() === s.target.trim() ? <CheckCircle2 className="h-4 w-4 text-ok" /> : <CircleSlash className="h-4 w-4 text-warn" />}
                    </div>
                    <div className="truncate text-muted">{s.prompt}</div>
                    <div className="mt-1 truncate font-mono text-accent2">{s.prediction}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
        <div className="card p-4">
          <SectionTitle icon={<Route className="h-4 w-4" />}>Model router</SectionTitle>
          <p className="mb-3 text-xs text-muted">Structured decisions always run on TravelOps-LM. Long-form writing cascades to the first available larger model.</p>
          <ol className="space-y-2">
            {(prov?.providers || []).map((p: any, i: number) => (
              <li key={p.name} className={cx('flex items-center gap-3 rounded-xl border px-3 py-2', p.available ? 'border-ok/30 bg-ok/5' : 'border-line bg-raised/50')}>
                <span className="grid h-6 w-6 place-items-center rounded-md bg-surface font-mono text-[10px] text-muted">{i + 1}</span>
                <div className="min-w-0 flex-1">
                  <div className="text-[13px] font-medium">{p.name === 'travelops_lm' ? 'TravelOps-LM' : p.name}</div>
                  <div className="truncate text-[10.5px] text-faint">
                    {p.role} · {p.detail}
                  </div>
                </div>
                <span className={cx('h-2 w-2 rounded-full', p.available ? 'bg-ok' : 'bg-faint')} />
              </li>
            ))}
            {!prov && <Skeleton className="h-40 w-full" />}
          </ol>
          <div className="mt-3 rounded-xl bg-raised px-3 py-2 text-[11px] text-muted">
            <BrainCircuit className="mr-1 inline h-3 w-3 text-accent" /> Want a bigger owned model? <span className="font-mono text-ink">scripts/finetune_lora.py</span> fine-tunes Qwen-2.5 on the same corpus with LoRA.
          </div>
        </div>
      </div>

      {!!card?.safety_layers?.length && (
        <div className="card mt-4 p-4">
          <SectionTitle icon={<Lock className="h-4 w-4" />}>Safety layers around the model</SectionTitle>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
            {card.safety_layers.map((l: any, i: number) => (
              <motion.div style={{ animationDelay: `${i * 0.05}s` }} key={l.name} className="enter rounded-xl border border-line bg-raised/60 p-3">
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <span className="grid h-5 w-5 place-items-center rounded-md bg-ok/15 font-mono text-[10px] text-ok">{i + 1}</span>
                  {l.name}
                </div>
                <div className="mt-1 text-xs leading-relaxed text-muted">{l.detail}</div>
              </motion.div>
            ))}
          </div>
        </div>
      )}

      <div className="mt-4">
        <Playground />
      </div>
    </div>
  );
}
