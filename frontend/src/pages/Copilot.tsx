import { AnimatePresence, motion } from 'framer-motion';
import { ArrowUp, BedDouble, Bot, BrainCircuit, Check, CheckCircle2, Clock, FileText, GitBranch, Luggage, Plane, Plus, ShieldAlert, Sparkles, Star, User, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { useSearchParams } from 'react-router-dom';
import { Badge, Burst, ProviderBadge, useToast } from '../components/ui';
import { api } from '../lib/api';
import { useApp } from '../lib/app-context';
import { cx, dur, greeting, hhmm, inr, wallClock } from '../lib/format';
import { AIRLINES } from '../lib/geo';

type Msg = { id: string; role: 'user' | 'assistant'; content: string; data?: any; understanding?: any; at: number; latency?: number };

const SUGGESTIONS = [
  { icon: <Plane className="h-4 w-4" />, title: 'Find flights', q: 'Find business class flights from Mumbai to Dubai next week' },
  { icon: <FileText className="h-4 w-4" />, title: 'Explain a policy', q: 'What is the cancellation penalty for Air India?' },
  { icon: <ShieldAlert className="h-4 w-4" />, title: 'Handle a disruption', q: 'My flight AI915 got cancelled, rebook me' },
  { icon: <BedDouble className="h-4 w-4" />, title: 'Book a stay', q: 'Hotels in Dubai with breakfast next week' },
  { icon: <Luggage className="h-4 w-4" />, title: 'Baggage rules', q: 'What is the Emirates baggage allowance in economy?' },
  { icon: <Clock className="h-4 w-4" />, title: 'Status check', q: 'Is EK505 on time?' },
];

/** Reveal text progressively for a natural, "thinking out loud" feel. */
function useTypewriter(text: string, enabled: boolean, speed = 4) {
  const [n, setN] = useState(enabled ? 0 : text.length);
  useEffect(() => {
    if (!enabled) {
      setN(text.length);
      return;
    }
    setN(0);
    let i = 0;
    const step = Math.max(2, Math.ceil(text.length / 160));
    const t = window.setInterval(() => {
      i += step;
      setN(Math.min(text.length, i));
      if (i >= text.length) window.clearInterval(t);
    }, speed * 4);
    return () => window.clearInterval(t);
  }, [text, enabled, speed]);
  return { shown: text.slice(0, n), done: n >= text.length };
}

function FlightCard({ r, i }: { r: any; i: number }) {
  const o = r.offer;
  const al = AIRLINES[o.airline_code];
  return (
    <motion.div style={{ animationDelay: `${0.08 * i}s` }} className={cx('enter', 'card-raised relative overflow-hidden p-4', i === 0 && 'ring-1 ring-accent/40')}>
      {i === 0 && <div className="absolute right-0 top-0 rounded-bl-xl bg-gradient-to-r from-accent to-accent2 px-2.5 py-1 text-[10px] font-semibold text-white">BEST MATCH</div>}
      <div className="flex items-center gap-3">
        <div className="grid h-10 w-10 place-items-center rounded-xl text-[11px] font-bold text-white" style={{ background: al?.color || 'rgb(var(--accent))' }}>
          {o.airline_code}
        </div>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold">{o.airline_name}</div>
          <div className="font-mono text-[11px] text-faint">
            {o.flight_number} · {o.aircraft_type}
          </div>
        </div>
        <div className="text-right">
          <div className="font-display text-lg font-semibold">{inr(o.total_price)}</div>
          <div className="text-[10.5px] text-faint">{o.is_refundable ? 'refundable' : 'non-refundable'}</div>
        </div>
      </div>
      <div className="mt-4 flex items-center gap-3">
        <div>
          <div className="font-display text-xl font-semibold">{wallClock(o.departure_time)}</div>
          <div className="text-xs text-muted">{o.origin_airport}</div>
        </div>
        <div className="flex-1">
          <div className="relative">
            <div className="h-px w-full bg-gradient-to-r from-line via-accent/60 to-line" />
            <Plane className="absolute left-1/2 top-1/2 h-3.5 w-3.5 -translate-x-1/2 -translate-y-1/2 rotate-45 bg-raised text-accent" />
          </div>
          <div className="mt-2.5 text-center text-[10.5px] text-faint">
            {dur(o.duration_minutes)} · {o.stops === 0 ? 'non-stop' : `${o.stops} stop`}
          </div>
        </div>
        <div className="text-right">
          <div className="font-display text-xl font-semibold">{wallClock(o.arrival_time)}</div>
          <div className="text-xs text-muted">{o.destination_airport}</div>
        </div>
      </div>
      <div className="mt-4">
        <div className="mb-1 flex items-center justify-between text-[11px]">
          <span className="text-muted">AI match score</span>
          <span className="font-semibold tabular-nums text-accent">{Math.round(r.score)}/100</span>
        </div>
        <div className="h-1.5 overflow-hidden rounded-full bg-line/60">
          <div className="bar-grow h-full rounded-full bg-gradient-to-r from-accent to-accent2" style={{ width: `${Math.min(100, r.score)}%` }} />
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {(r.score_breakdown || []).slice(0, 3).map((b: any) => (
            <span key={b.feature} title={b.explanation} className="rounded-md bg-surface px-1.5 py-0.5 text-[10.5px] text-muted">
              {({ Stops: 'non-stop', 'Fare Price': 'price', 'Departure Schedule': 'schedule', Refundability: 'refundable', 'Airline Reputation': 'airline', 'Travel Duration': 'duration', 'Preference Match': 'your preference' } as Record<string, string>)[b.feature] || b.feature.toLowerCase()}{' '}
              <span className={b.impact >= 0 ? 'text-ok' : 'text-bad'}>
                {b.impact > 0 ? '+' : ''}
                {b.impact}
              </span>
            </span>
          ))}
        </div>
      </div>
    </motion.div>
  );
}

function HotelCard({ h, i }: { h: any; i: number }) {
  return (
    <motion.div style={{ animationDelay: `${0.08 * i}s` }} className="enter card-raised overflow-hidden">
      <div className="relative h-24 bg-gradient-to-br from-accent/30 via-accent2/20 to-transparent">
        <BedDouble className="absolute bottom-3 left-3 h-6 w-6 text-white/80" />
        <div className="absolute right-3 top-3 flex items-center gap-0.5 rounded-full bg-black/40 px-2 py-0.5 text-[11px] text-white">
          <Star className="h-3 w-3 fill-current text-warn" /> {h.star_rating}
        </div>
      </div>
      <div className="p-3.5">
        <div className="text-sm font-semibold">{h.name}</div>
        <div className="truncate text-xs text-muted">{h.address}</div>
        <div className="mt-2 flex flex-wrap gap-1">
          {(h.amenities || []).slice(0, 4).map((a: string) => (
            <span key={a} className="rounded-md bg-surface px-1.5 py-0.5 text-[10.5px] text-muted">
              {a}
            </span>
          ))}
        </div>
        <div className="mt-3 flex items-end justify-between">
          <div>
            <div className="font-display text-lg font-semibold">{inr(h.price_per_night)}</div>
            <div className="text-[10.5px] text-faint">per night · {inr(h.total_price)} total</div>
          </div>
          {h.free_cancellation && <Badge tone="ok">Free cancellation</Badge>}
        </div>
      </div>
    </motion.div>
  );
}

function ApprovalCard({ action, onDone }: { action: any; onDone: (approved: boolean) => void }) {
  const { me } = useApp();
  const toast = useToast();
  const [state, setState] = useState<'idle' | 'busy' | 'approved' | 'rejected'>('idle');
  const go = async (approve: boolean) => {
    setState('busy');
    try {
      if (approve) await api(`agents/hitl/actions/${action.action_id}/confirm`, { method: 'POST', json: { operator_id: me?.user.email || 'operator', notes: 'Approved in Copilot', waiver_override: false } });
      else await api(`agents/hitl/actions/${action.action_id}/reject`, { method: 'POST', json: { operator_id: me?.user.email || 'operator', reason: 'Declined in Copilot' } });
      setState(approve ? 'approved' : 'rejected');
      onDone(approve);
    } catch (e: any) {
      setState('idle');
      toast.push({ tone: 'bad', title: 'Could not complete', body: e.message });
    }
  };
  return (
    <div className={cx('rounded-2xl border p-4', state === 'approved' ? 'border-ok/40 bg-ok/5' : state === 'rejected' ? 'border-line bg-raised' : 'border-warn/40 bg-warn/5')}>
      <div className="flex items-start gap-3">
        <div className={cx('grid h-9 w-9 shrink-0 place-items-center rounded-xl', state === 'approved' ? 'bg-ok/15 text-ok' : 'bg-warn/15 text-warn')}>{state === 'approved' ? <CheckCircle2 className="h-5 w-5" /> : <ShieldAlert className="h-5 w-5" />}</div>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold">{state === 'approved' ? 'Approved and executed' : state === 'rejected' ? 'Declined' : 'Your approval is required'}</div>
          <div className="mt-0.5 text-sm text-muted">{action.summary}</div>
          <div className="mt-2 flex flex-wrap gap-2 text-[11px]">
            <Badge tone={action.risk_level === 'HIGH' ? 'warn' : 'neutral'}>risk {action.risk_level?.toLowerCase()}</Badge>
            <Badge tone="ok">{action.financial_impact?.amount ? inr(action.financial_impact.amount) : 'no extra cost'}</Badge>
            <Badge>expires {hhmm(action.expires_at)}</Badge>
          </div>
        </div>
      </div>
      {state !== 'approved' && state !== 'rejected' && (
        <div className="mt-3 flex justify-end gap-2">
          <button className="btn-ghost text-sm" disabled={state === 'busy'} onClick={() => go(false)}>
            <X className="h-4 w-4" /> Decline
          </button>
          <button className="btn-ok text-sm" disabled={state === 'busy'} onClick={() => go(true)}>
            <Check className="h-4 w-4" /> Approve rebooking
          </button>
        </div>
      )}
    </div>
  );
}

function condense(m: Msg): string {
  const d = m.data || {};
  if (d.flight_results?.length || d.hotel_results?.length) {
    const head = m.content.split(/\n\s*\n|\*\*#1/)[0].trim();
    return `${head}\n\nRanked by our ML engine — tap a card to compare. Want me to hold one?`;
  }
  return m.content;
}

function AssistantMessage({ m, latest, onApproved }: { m: Msg; latest: boolean; onApproved: () => void }) {
  const text = useMemo(() => condense(m), [m]);
  const { shown, done } = useTypewriter(text, latest);
  const d = m.data || {};
  return (
    <div className="flex gap-3">
      <div className="mt-1 grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-accent to-accent2 text-white shadow-glow">
        <Sparkles className="h-4 w-4" />
      </div>
      <div className="min-w-0 flex-1 space-y-3">
        <div className="prose-ops text-[14.5px] text-ink/90">
          <ReactMarkdown>{shown}</ReactMarkdown>
          {!done && <span className="ml-0.5 inline-block h-4 w-[2px] translate-y-0.5 animate-blink bg-accent" />}
        </div>
        {done && (
          <>
            {!!d.flight_results?.length && (
              <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
                {d.flight_results.slice(0, 3).map((r: any, i: number) => (
                  <FlightCard key={r.offer.id} r={r} i={i} />
                ))}
              </div>
            )}
            {!!d.hotel_results?.length && (
              <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
                {d.hotel_results.slice(0, 3).map((h: any, i: number) => (
                  <HotelCard key={h.id || h.hotel_id} h={h} i={i} />
                ))}
              </div>
            )}
            {d.pending_action && d.requires_human_confirmation && <ApprovalCard action={d.pending_action} onDone={(ok) => ok && onApproved()} />}
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-faint">
              {m.understanding && <ProviderBadge provider={m.understanding.provider} confidence={m.understanding.confidence} />}
              {d.workflow && <Badge>{String(d.workflow).toLowerCase().replace(/_/g, ' ')}</Badge>}
              {m.latency !== undefined && <span>{m.latency} ms end-to-end</span>}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

function TracePanel({ m }: { m?: Msg }) {
  if (!m?.data)
    return (
      <div className="flex h-full flex-col items-center justify-center p-6 text-center text-sm text-muted">
        <GitBranch className="mb-3 h-6 w-6 text-faint" />
        Every answer shows its reasoning here — which agent handled it, what the model understood, and what it grounded on.
      </div>
    );
  const u = m.understanding;
  const steps: string[] = m.data.trace || [];
  const facts: string[] = m.data.policy_response?.facts || [];
  return (
    <div className="space-y-5 p-4">
      <div>
        <div className="label mb-2">Understanding</div>
        <div className="card-raised p-3">
          <div className="flex items-center justify-between">
            <span className="font-mono text-xs text-accent">{u?.intent || m.data.workflow}</span>
            <ProviderBadge provider={u?.provider} latency={u?.latency_ms} />
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {Object.entries(u?.entities || {}).map(([k, v]) => (
              <span key={k} className="rounded-md border border-line bg-surface px-1.5 py-0.5 font-mono text-[10.5px]">
                <span className="text-faint">{k}:</span> <span className="text-ink">{String(v)}</span>
              </span>
            ))}
            {!Object.keys(u?.entities || {}).length && <span className="text-xs text-faint">no entities</span>}
          </div>
          {u?.grounding && (
            <div className="mt-2 border-t border-line/70 pt-2 text-[11px] text-muted">
              <span className="text-ok">✓ grounding guard</span> verified every entity against the travel lexicon
              {u.grounding.corrected?.map((c: any) => (
                <div key={c.field} className="mt-1 font-mono text-[10.5px]">
                  {c.field}: <span className="text-bad line-through">{String(c.model)}</span> → <span className="text-ok">{c.grounded ?? 'dropped'}</span>
                </div>
              ))}
              {!!u.grounding.added?.length && <div className="mt-1 font-mono text-[10.5px]">added: {u.grounding.added.join(', ')}</div>}
            </div>
          )}
        </div>
      </div>
      <div>
        <div className="label mb-2">Agent path</div>
        <ol className="relative space-y-3 border-l border-line pl-4">
          {steps.map((s, i) => {
            const [who, ...rest] = s.split(':');
            return (
              <motion.li style={{ animationDelay: `${i * 0.12}s` }} key={i} className="enter relative">
                <span className="absolute -left-[21px] top-1 grid h-3 w-3 place-items-center rounded-full border-2 border-accent bg-bg" />
                <div className="font-mono text-[11px] font-semibold text-accent">{who}</div>
                <div className="text-xs leading-relaxed text-muted">{rest.join(':').trim()}</div>
              </motion.li>
            );
          })}
        </ol>
      </div>
      {!!facts.length && (
        <div>
          <div className="label mb-2">Grounding</div>
          <ul className="space-y-1.5">
            {facts.map((f, i) => (
              <li key={i} className="flex gap-2 text-xs text-muted">
                <span className="grid h-4 w-4 shrink-0 place-items-center rounded bg-accent/15 font-mono text-[9px] text-accent">{i + 1}</span>
                {f}
              </li>
            ))}
          </ul>
        </div>
      )}
      {m.data.pending_action && (
        <div className="rounded-xl border border-warn/30 bg-warn/5 p-3 text-xs text-muted">
          <ShieldAlert className="mb-1 h-4 w-4 text-warn" />
          Booking changes are never executed by the AI alone — the HITL safety barrier requires an operator approval, recorded in the audit trail.
        </div>
      )}
    </div>
  );
}

export default function Copilot() {
  const { me } = useApp();
  const [params, setParams] = useSearchParams();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState('');
  const [thinking, setThinking] = useState(false);
  const [thread, setThread] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [celebrate, setCelebrate] = useState(0);
  const scroller = useRef<HTMLDivElement>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);
  const toast = useToast();

  const send = async (text: string) => {
    const q = text.trim();
    if (!q || thinking) return;
    setInput('');
    const um: Msg = { id: `u${Date.now()}`, role: 'user', content: q, at: Date.now() };
    setMsgs((m) => [...m, um]);
    setThinking(true);
    const t0 = performance.now();
    try {
      const [res, und] = await Promise.all([
        api<any>('agents/chat', { method: 'POST', json: { query: q, thread_id: thread } }),
        api<any>('lm/understand', { method: 'POST', json: { text: q } }).catch(() => null),
      ]);
      setThread(res.thread_id);
      const am: Msg = { id: `a${Date.now()}`, role: 'assistant', content: res.response_message || '…', data: res, understanding: und, at: Date.now(), latency: Math.round(performance.now() - t0) };
      setMsgs((m) => [...m, am]);
      setSelected(am.id);
    } catch (e: any) {
      toast.push({ tone: 'bad', title: 'Copilot error', body: e.message });
      setMsgs((m) => [...m, { id: `e${Date.now()}`, role: 'assistant', content: `I hit a problem reaching the agent runtime: _${e.message}_`, at: Date.now() }]);
    } finally {
      setThinking(false);
      window.setTimeout(() => taRef.current?.focus(), 50);
    }
  };

  useEffect(() => {
    const q = params.get('q');
    if (q) {
      setParams({}, { replace: true });
      send(q);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: 'smooth' });
  }, [msgs, thinking]);

  const selectedMsg = useMemo(() => msgs.find((m) => m.id === selected) || [...msgs].reverse().find((m) => m.role === 'assistant'), [msgs, selected]);
  const lastAssistant = [...msgs].reverse().find((m) => m.role === 'assistant')?.id;
  const first = (me?.user.full_name || '').split(' ')[0];

  return (
    <div className="-my-6 flex h-[calc(100vh-4rem)] gap-4 md:-my-8">
      <Burst trigger={celebrate} />
      <div className="flex min-w-0 flex-1 flex-col">
        <div ref={scroller} className="flex-1 overflow-y-auto py-6">
          {msgs.length === 0 ? (
            <div className="mx-auto flex max-w-3xl flex-col items-center px-2 pt-[6vh] text-center">
              <motion.div className="enter mb-5 grid h-14 w-14 place-items-center rounded-2xl bg-gradient-to-br from-accent to-accent2 text-white shadow-glow">
                <Sparkles className="h-7 w-7" />
              </motion.div>
              <h1 className="font-display text-3xl font-semibold tracking-tight md:text-4xl">
                {greeting()}
                {first ? `, ${first}` : ''}. <span className="gradient-text">Where are we flying?</span>
              </h1>
              <p className="mt-3 max-w-lg text-muted">Search, explain fare rules with citations, handle disruptions and rebook — every action you'd trust a senior travel agent with, with you in control.</p>
              <div className="mt-8 grid w-full gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {SUGGESTIONS.map((s, i) => (
                  <motion.button style={{ animationDelay: `${0.05 * i}s` }} key={s.q} onClick={() => send(s.q)} className="enter card group p-4 text-left transition hover:-translate-y-0.5 hover:border-accent/50">
                    <div className="mb-2 flex items-center gap-2 text-sm font-medium">
                      <span className="grid h-7 w-7 place-items-center rounded-lg bg-accent/12 text-accent transition group-hover:bg-accent group-hover:text-white">{s.icon}</span>
                      {s.title}
                    </div>
                    <div className="text-xs text-muted">{s.q}</div>
                  </motion.button>
                ))}
              </div>
            </div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-7 px-1">
              {msgs.map((m) =>
                m.role === 'user' ? (
                  <motion.div key={m.id} className="enter flex justify-end gap-3">
                    <div className="max-w-[80%] rounded-2xl rounded-tr-md bg-accent px-4 py-2.5 text-[14.5px] text-white shadow-[0_8px_24px_-12px_rgb(var(--accent)/0.9)]">{m.content}</div>
                    <div className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-raised text-muted">
                      <User className="h-4 w-4" />
                    </div>
                  </motion.div>
                ) : (
                  <div key={m.id} onClick={() => setSelected(m.id)} className={cx('cursor-default rounded-2xl transition', selected === m.id && 'xl:bg-transparent')}>
                    <AssistantMessage
                      m={m}
                      latest={m.id === lastAssistant}
                      onApproved={() => {
                        setCelebrate((c) => c + 1);
                        toast.push({ tone: 'ok', title: 'Rebooking executed', body: 'Traveler will be notified automatically.' });
                      }}
                    />
                  </div>
                ),
              )}
              {thinking && (
                <div className="flex items-center gap-3">
                  <div className="grid h-8 w-8 place-items-center rounded-xl bg-gradient-to-br from-accent to-accent2 text-white">
                    <Bot className="h-4 w-4" />
                  </div>
                  <div className="flex items-center gap-2 text-sm text-muted">
                    <span className="flex gap-1">
                      {[0, 1, 2].map((i) => (
                        <motion.span key={i} className="h-1.5 w-1.5 rounded-full bg-accent" animate={{ opacity: [0.2, 1, 0.2], y: [0, -3, 0] }} transition={{ duration: 0.9, repeat: Infinity, delay: i * 0.15 }} />
                      ))}
                    </span>
                    Understanding · routing to the right agent · grounding…
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
        <div className="pb-5">
          <div className="mx-auto max-w-3xl">
            <div className="card flex items-end gap-2 p-2 focus-within:border-accent/60 focus-within:ring-4 focus-within:ring-accent/10">
              <button className="btn-ghost h-10 w-10 shrink-0 p-0" title="New conversation" onClick={() => (setMsgs([]), setThread(null))}>
                <Plus className="h-4 w-4" />
              </button>
              <textarea
                ref={taRef}
                rows={1}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    send(input);
                  }
                }}
                placeholder="Ask about flights, fare rules, disruptions, hotels…"
                className="max-h-40 min-h-[40px] flex-1 resize-none bg-transparent px-1 py-2.5 text-[15px] outline-none placeholder:text-faint"
              />
              <button className="btn-primary h-10 w-10 shrink-0 p-0" disabled={!input.trim() || thinking} onClick={() => send(input)} aria-label="Send">
                <ArrowUp className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-2 flex items-center justify-center gap-1.5 text-[11px] text-faint">
              <BrainCircuit className="h-3 w-3" /> Understood by TravelOps-LM · grounded by GraphRAG · booking changes always need your approval
            </div>
          </div>
        </div>
      </div>
      <aside className="hidden w-[340px] shrink-0 flex-col border-l border-line/70 xl:flex">
        <div className="flex h-12 items-center gap-2 border-b border-line/70 px-4 text-sm font-semibold">
          <GitBranch className="h-4 w-4 text-accent" /> How I answered
        </div>
        <div className="flex-1 overflow-y-auto">
          <AnimatePresence mode="wait">
            <motion.div className="enter" key={selectedMsg?.id || 'none'}>
              <TracePanel m={selectedMsg} />
            </motion.div>
          </AnimatePresence>
        </div>
      </aside>
    </div>
  );
}

