import { AnimatePresence, motion } from 'framer-motion';
import { ArrowRight, BellRing, Check, CheckCircle2, CloudLightning, Clock3, IndianRupee, Link2, Mail, MessageSquare, Plane, RefreshCw, ShieldCheck, Siren, Sparkles, Users, Wand2, X } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Badge, Burst, Drawer, Empty, PageHeader, ProviderBadge, SectionTitle, SeverityBadge, Skeleton, Stat, statusTone, Tabs, useToast } from '../components/ui';
import { api, useApi, useEventStream } from '../lib/api';
import { useApp } from '../lib/app-context';
import { ago, cx, dayTime, inr, num, plural } from '../lib/format';
import { AIRLINES } from '../lib/geo';

const SCENARIOS: { id: string; label: string; emoji: string }[] = [
  { id: 'storm_dxb', label: 'Sandstorm · DXB', emoji: '🌪️' },
  { id: 'strike_lhr', label: 'Strike · LHR', emoji: '✊' },
  { id: 'fog_del', label: 'Fog · DEL', emoji: '🌫️' },
  { id: 'crew_ai', label: 'Crew shortage · AI', emoji: '👩‍✈️' },
  { id: 'random', label: 'Random event', emoji: '🎲' },
];

const sevBar: Record<string, string> = { CRITICAL: 'bg-bad', HIGH: 'bg-warn', MEDIUM: 'bg-info', LOW: 'bg-faint' };

function DisruptionCard({ d, onOpen, i }: { d: any; onOpen: () => void; i: number }) {
  const pending = (d.proposals || []).filter((p: any) => p.status === 'PENDING').length;
  const approved = (d.proposals || []).filter((p: any) => p.status === 'APPROVED').length;
  return (
    <motion.button style={{ animationDelay: `${Math.min(i, 8) * 0.03}s` }} layout onClick={onOpen} className="enter card group relative w-full overflow-hidden p-4 text-left transition hover:-translate-y-0.5 hover:border-accent/40">
      <span className={cx('absolute inset-y-0 left-0 w-1', sevBar[d.severity])} />
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="grid h-10 w-10 place-items-center rounded-xl text-[11px] font-bold text-white" style={{ background: AIRLINES[d.airline_code]?.color || 'rgb(var(--accent))' }}>
            {d.airline_code}
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-mono text-sm font-semibold">{d.flight_number}</span>
              <SeverityBadge severity={d.severity} />
            </div>
            <div className="text-xs text-muted">
              {d.origin_city} → {d.destination_city}
            </div>
          </div>
        </div>
        <Badge tone={statusTone(d.status)}>{d.status.toLowerCase()}</Badge>
      </div>
      <div className="mt-3 text-sm">
        <span className="font-medium">{d.event_type.toLowerCase().replace('_', ' ')}</span>
        {d.delay_minutes ? <span className="text-muted"> · {d.delay_minutes} min</span> : null}
        {d.reason && <div className="mt-0.5 truncate text-xs text-faint">{d.reason}</div>}
      </div>
      <div className="mt-3 grid grid-cols-3 gap-2 text-center">
        <div className="rounded-lg bg-raised py-1.5">
          <div className="text-sm font-semibold tabular-nums">{num(d.impact?.passengers)}</div>
          <div className="text-[10px] text-faint">travelers</div>
        </div>
        <div className="rounded-lg bg-raised py-1.5">
          <div className="text-sm font-semibold tabular-nums">{inr(d.impact?.revenue_at_risk, true)}</div>
          <div className="text-[10px] text-faint">at risk</div>
        </div>
        <div className="rounded-lg bg-raised py-1.5">
          <div className="text-sm font-semibold tabular-nums">{num(d.impact?.missed_connections)}</div>
          <div className="text-[10px] text-faint">connections</div>
        </div>
      </div>
      <div className="mt-3 flex items-center justify-between text-[11px] text-faint">
        <span>
          {pending ? <span className="text-warn">{pending} awaiting approval</span> : approved ? <span className="text-ok">{approved} rebooked</span> : d.recommended_action.toLowerCase()} · {ago(d.detected_at)}
        </span>
        <ArrowRight className="h-3.5 w-3.5 opacity-0 transition group-hover:translate-x-0.5 group-hover:opacity-100" />
      </div>
    </motion.button>
  );
}

function DetailPanel({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { me } = useApp();
  const toast = useToast();
  const { data: d, reload } = useApi<any>(`disruptions/${id}`);
  const [busy, setBusy] = useState<string | null>(null);
  const [draft, setDraft] = useState<any>(null);
  const [celebrate, setCelebrate] = useState(0);
  const [channel, setChannel] = useState<'email' | 'sms' | 'whatsapp'>('email');

  useEventStream(`/api/v1/disruptions/stream?replay=0`, (e) => {
    if (e.payload?.disruption_id === id || e.payload?.id === id) reload();
  });

  const run = async (key: string, fn: () => Promise<any>, ok: string, body?: string) => {
    setBusy(key);
    try {
      await fn();
      toast.push({ tone: 'ok', title: ok, body });
      reload();
      onChanged();
    } catch (e: any) {
      toast.push({ tone: 'bad', title: 'Action failed', body: e.message });
    } finally {
      setBusy(null);
    }
  };

  if (!d)
    return (
      <div className="space-y-3 p-6">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );

  const pending = d.proposals.filter((p: any) => p.status === 'PENDING');
  const operator = me?.user.email || 'operator';

  return (
    <div className="p-6">
      <Burst trigger={celebrate} />
      <div className="flex items-center gap-3 pr-10">
        <div className="grid h-12 w-12 place-items-center rounded-2xl text-xs font-bold text-white" style={{ background: AIRLINES[d.airline_code]?.color || 'rgb(var(--accent))' }}>
          {d.airline_code}
        </div>
        <div>
          <div className="flex items-center gap-2">
            <h2 className="font-display text-2xl font-semibold">{d.flight_number}</h2>
            <SeverityBadge severity={d.severity} />
            <Badge tone={statusTone(d.status)}>{d.status.toLowerCase()}</Badge>
          </div>
          <div className="text-sm text-muted">
            {d.airline_name} · {d.origin_city} → {d.destination_city} · scheduled {dayTime(d.scheduled_departure)}
          </div>
        </div>
      </div>

      <div className="mt-5 rounded-2xl border border-line bg-surface p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm">
            <span className="font-semibold">{d.event_type.replace('_', ' ')}</span>
            {d.delay_minutes ? ` · ${d.delay_minutes} min` : ''} <span className="text-muted">— {d.reason || 'operational'}</span>
          </div>
          <span className="text-xs text-faint">detected {ago(d.detected_at)} via {d.source}</span>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
          <span className="text-muted">AI triage:</span>
          <Badge tone="accent">{d.triage?.priority}</Badge>
          <Badge tone="warn">{d.recommended_action}</Badge>
          {d.triage?.needs_human_approval && <Badge tone="neutral">human approval required</Badge>}
          <ProviderBadge provider={d.triage?.provider} confidence={d.triage?.confidence} latency={d.triage?.latency_ms} />
          {d.triage?.policy_guard?.escalated_from && <Badge tone="warn">raised to policy floor (model said {d.triage.policy_guard.escalated_from.severity})</Badge>}
        </div>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        {[
          ['Travelers', num(d.impact?.passengers), <Users key="u" className="h-4 w-4" />],
          ['Revenue at risk', inr(d.impact?.revenue_at_risk, true), <IndianRupee key="i" className="h-4 w-4" />],
          ['Connections', num(d.impact?.missed_connections), <Link2 key="l" className="h-4 w-4" />],
          ['VIP travelers', num(d.impact?.vip_travelers), <Sparkles key="s" className="h-4 w-4" />],
        ].map(([k, v, ic]) => (
          <div key={k as string} className="card-raised p-3">
            <div className="flex items-center gap-1.5 text-[11px] text-faint">
              {ic}
              {k}
            </div>
            <div className="mt-1 font-display text-lg font-semibold">{v}</div>
          </div>
        ))}
      </div>
      {!!d.impact?.corporate_accounts?.length && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-faint">Corporate accounts:</span>
          {d.impact.corporate_accounts.map((c: string) => (
            <Badge key={c}>{c}</Badge>
          ))}
          {d.impact.eu261_exposure && <Badge tone="bad">EU261 exposure</Badge>}
        </div>
      )}

      <div className="mt-6">
        <SectionTitle
          icon={<Wand2 className="h-4 w-4" />}
          right={
            pending.length > 1 && (
              <button
                className="btn-ok text-xs"
                disabled={!!busy}
                onClick={() =>
                  run(
                    'all',
                    async () => {
                      for (const p of pending) await api(`disruptions/proposals/${p.id}/approve`, { method: 'POST', json: { operator_id: operator, notes: 'Bulk approved' } });
                      setCelebrate((c) => c + 1);
                    },
                    `${plural(pending.length, 'traveler')} rebooked`,
                    'Revenue protected and travelers taken care of.',
                  )
                }
              >
                <CheckCircle2 className="h-3.5 w-3.5" /> Approve all {pending.length}
              </button>
            )
          }
        >
          Rebooking proposals
        </SectionTitle>
        {d.proposals.length === 0 ? (
          <Empty
            icon={<Plane className="h-5 w-5" />}
            title={d.impact?.bookings ? 'No proposals yet' : 'No bookings on this flight'}
            body={d.impact?.bookings ? 'Ask the copilot to find the best alternatives for each traveler.' : 'Nothing to rebook — monitor and notify only.'}
            action={
              !!d.impact?.bookings && (
                <button className="btn-primary" disabled={busy === 'propose'} onClick={() => run('propose', () => api(`disruptions/${id}/propose`, { method: 'POST' }), 'Proposals drafted')}>
                  <Sparkles className="h-4 w-4" /> Draft rebookings
                </button>
              )
            }
          />
        ) : (
          <ul className="space-y-2">
            {d.proposals.map((p: any) => (
              <li key={p.id} className={cx('rounded-2xl border p-3.5', p.status === 'APPROVED' ? 'border-ok/30 bg-ok/5' : p.status === 'REJECTED' ? 'border-line bg-raised/50 opacity-70' : 'border-line bg-surface')}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2 text-sm font-medium">
                      {p.traveler_name} <span className="font-mono text-xs text-faint">{p.booking_reference}</span>
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                      <span className="font-mono">{d.flight_number}</span>
                      <ArrowRight className="h-3 w-3" />
                      <span className="font-mono font-semibold text-ink">{p.option.flight_number}</span>
                      <span>· {dayTime(p.option.departure_time)}</span>
                      <span>· +{p.option.wait_hours}h</span>
                      <span>· {p.cost_delta ? inr(p.cost_delta) : 'no fare difference'}</span>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="rounded-lg bg-accent/10 px-2 py-1 text-[11px] font-semibold tabular-nums text-accent">score {Math.round(p.score)}</span>
                    {p.status === 'PENDING' ? (
                      <>
                        <button className="btn-ghost h-8 px-2 text-xs" disabled={!!busy} onClick={() => run(p.id, () => api(`disruptions/proposals/${p.id}/reject`, { method: 'POST', json: { operator_id: operator } }), 'Proposal declined')}>
                          <X className="h-3.5 w-3.5" />
                        </button>
                        <button
                          className="btn-ok h-8 px-3 text-xs"
                          disabled={!!busy}
                          onClick={() =>
                            run(
                              p.id,
                              async () => {
                                await api(`disruptions/proposals/${p.id}/approve`, { method: 'POST', json: { operator_id: operator } });
                                setCelebrate((c) => c + 1);
                              },
                              `${p.traveler_name.split(' ')[0]} is rebooked on ${p.option.flight_number}`,
                            )
                          }
                        >
                          <Check className="h-3.5 w-3.5" /> Approve
                        </button>
                      </>
                    ) : (
                      <Badge tone={statusTone(p.status)}>{p.status.toLowerCase()}</Badge>
                    )}
                  </div>
                </div>
                {p.rationale && <div className="mt-2 rounded-lg bg-raised/60 px-2.5 py-1.5 text-xs leading-relaxed text-muted">💡 {p.rationale}</div>}
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="mt-6">
        <SectionTitle icon={<BellRing className="h-4 w-4" />}>Traveler communication</SectionTitle>
        <div className="card-raised p-4">
          <div className="flex flex-wrap items-center gap-2">
            <Tabs value={channel} onChange={(v) => setChannel(v)} items={[{ id: 'email', label: <><Mail className="h-3.5 w-3.5" /> Email</> }, { id: 'sms', label: <><MessageSquare className="h-3.5 w-3.5" /> SMS</> }, { id: 'whatsapp', label: 'WhatsApp' }]} />
            <button className="btn-outline text-xs" disabled={busy === 'draft'} onClick={async () => {
              setBusy('draft');
              try { setDraft(await api(`disruptions/${id}/traveler-message`)); } finally { setBusy(null); }
            }}>
              <Sparkles className="h-3.5 w-3.5" /> Draft with AI
            </button>
            <button className="btn-primary ml-auto text-xs" disabled={busy === 'notify'} onClick={() => run('notify', () => api(`disruptions/${id}/notify`, { method: 'POST', json: { channel } }), 'Travelers notified', `Personalised ${channel} sent to everyone on ${d.flight_number}`)}>
              <BellRing className="h-3.5 w-3.5" /> Notify {num(d.impact?.bookings)} bookings
            </button>
          </div>
          <AnimatePresence>
            {draft && (
              <motion.div className="enter mt-3 rounded-xl border border-line bg-surface p-3 text-sm leading-relaxed">
                {draft.text}
                <div className="mt-2 text-[11px] text-faint">via {draft.provider}</div>
              </motion.div>
            )}
          </AnimatePresence>
          {!!d.notifications.length && (
            <ul className="mt-3 space-y-1.5">
              {d.notifications.slice(0, 4).map((n: any) => (
                <li key={n.id} className="rounded-xl bg-surface px-3 py-2 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-medium">{n.subject}</span>
                    <Badge tone="ok">{n.status.toLowerCase()} · {n.channel}</Badge>
                  </div>
                  <div className="mt-0.5 truncate text-muted">{n.body}</div>
                </li>
              ))}
              {d.notifications.length > 4 && <li className="text-center text-[11px] text-faint">+{d.notifications.length - 4} more</li>}
            </ul>
          )}
        </div>
      </div>

      {d.status !== 'RESOLVED' && (
        <div className="mt-6 flex justify-end">
          <button className="btn-outline" disabled={busy === 'resolve'} onClick={() => run('resolve', () => api(`disruptions/${id}/resolve`, { method: 'POST', json: { operator_id: operator } }), 'Disruption resolved', 'Nice work. Logged to the audit trail.')}>
            <ShieldCheck className="h-4 w-4" /> Mark resolved
          </button>
        </div>
      )}
    </div>
  );
}

export default function Disruptions() {
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState<'active' | 'PROPOSED' | 'RESOLVED' | 'all'>('active');
  const { data: list, reload } = useApi<any[]>('disruptions?limit=100', { poll: 30000 });
  const { data: stats, reload: reloadStats } = useApi<any>('disruptions/stats', { poll: 30000 });
  const [busy, setBusy] = useState<string | null>(null);
  const openId = params.get('id');

  useEventStream('/api/v1/disruptions/stream?replay=0', () => {
    reload();
    reloadStats();
  });

  const filtered = useMemo(() => {
    const xs = list || [];
    if (tab === 'all') return xs;
    if (tab === 'active') return xs.filter((d) => d.status !== 'RESOLVED');
    return xs.filter((d) => d.status === tab);
  }, [list, tab]);

  const sorted = useMemo(() => {
    const rank: Record<string, number> = { CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3 };
    return [...filtered].sort((a, b) => (a.status === 'RESOLVED' ? 1 : 0) - (b.status === 'RESOLVED' ? 1 : 0) || rank[a.severity] - rank[b.severity] || +new Date(b.detected_at) - +new Date(a.detected_at));
  }, [filtered]);

  const simulate = async (scenario: string) => {
    setBusy(scenario);
    try {
      const r = await api<any[]>('disruptions/simulate', { method: 'POST', json: { scenario, count: 3 } });
      toast.push({ tone: 'warn', title: `${r.length} new disruptions`, body: 'Triaged by TravelOps-LM; rebookings drafted where needed.' });
      reload();
      reloadStats();
    } catch (e: any) {
      toast.push({ tone: 'bad', title: 'Simulation failed', body: e.message });
    } finally {
      setBusy(null);
    }
  };

  useEffect(() => {
    document.title = `${stats?.active ? `(${stats.active}) ` : ''}Disruptions · TravelOps AI`;
    return () => {
      document.title = 'TravelOps AI — Autonomous Travel Operations';
    };
  }, [stats?.active]);

  return (
    <div>
      <PageHeader
        eyebrow={<Badge tone="bad" dot>Disruption Copilot</Badge>}
        title="Every disruption, handled before the traveler notices."
        subtitle="Detect → triage → quantify impact → draft rebookings → you approve → travelers are informed. All in seconds, all audited."
        actions={
          <button className="btn-ghost" onClick={() => (reload(), reloadStats())}>
            <RefreshCw className="h-4 w-4" /> Refresh
          </button>
        }
      />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
        <Stat label="Active" value={stats?.active ?? null} icon={<Siren className="h-4 w-4" />} tone="bad" sub={<>{num(stats?.critical)} critical</>} />
        <Stat label="Travelers affected" value={stats?.passengers_affected ?? null} icon={<Users className="h-4 w-4" />} tone="warn" />
        <Stat label="Revenue at risk" value={stats?.revenue_at_risk ?? null} format={(n) => inr(n, true)} icon={<IndianRupee className="h-4 w-4" />} tone="bad" />
        <Stat label="Awaiting approval" value={stats?.proposals_pending ?? null} icon={<Clock3 className="h-4 w-4" />} tone="accent" />
        <Stat label="Revenue protected" value={stats?.revenue_protected ?? null} format={(n) => inr(n, true)} icon={<ShieldCheck className="h-4 w-4" />} tone="ok" sub={<>{num(stats?.travelers_rebooked)} rebooked</>} />
        <Stat label="Time to proposal" value={stats?.avg_time_to_proposal_s ?? (stats ? 0 : null)} format={(n) => (n < 1 ? `${Math.max(1, Math.round(n * 1000))} ms` : `${n.toFixed(1)} s`)} icon={<Sparkles className="h-4 w-4" />} tone="cyan" sub="vs ~25 min manual" />
      </div>

      <div className="card mt-4 flex flex-col gap-3 p-4 md:flex-row md:items-center">
        <div className="flex shrink-0 items-center gap-2 whitespace-nowrap text-sm font-medium">
          <CloudLightning className="h-4 w-4 text-warn" /> Run a drill
        </div>
        <div className="flex flex-wrap gap-2">
          {SCENARIOS.map((s) => (
            <button key={s.id} className="btn-outline text-xs" disabled={!!busy} onClick={() => simulate(s.id)}>
              <span>{s.emoji}</span> {s.label}
            </button>
          ))}
        </div>
        <div className="text-xs text-faint md:ml-auto">Injects real events on the live schedule — the copilot reacts exactly as in production.</div>
      </div>

      <div className="mt-6 flex items-center justify-between">
        <Tabs
          value={tab}
          onChange={setTab}
          items={[
            { id: 'active', label: 'Active', count: (list || []).filter((d) => d.status !== 'RESOLVED').length },
            { id: 'PROPOSED', label: 'Awaiting approval', count: (list || []).filter((d) => d.status === 'PROPOSED').length },
            { id: 'RESOLVED', label: 'Resolved', count: (list || []).filter((d) => d.status === 'RESOLVED').length },
            { id: 'all', label: 'All' },
          ]}
        />
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {!list &&
          Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-[210px] w-full rounded-2xl" />
          ))}
        <AnimatePresence>
          {sorted.map((d, i) => (
            <DisruptionCard key={d.id} d={d} i={i} onOpen={() => setParams({ id: d.id })} />
          ))}
        </AnimatePresence>
      </div>
      {list && sorted.length === 0 && (
        <div className="mt-4">
          <Empty icon={<CheckCircle2 className="h-5 w-5" />} title="All clear" body="No disruptions in this view. Run a drill above to see the copilot in action." />
        </div>
      )}

      <Drawer open={!!openId} onClose={() => setParams({})}>
        {openId && <DetailPanel id={openId} onChanged={() => (reload(), reloadStats())} />}
      </Drawer>
    </div>
  );
}
