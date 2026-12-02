import { motion } from 'framer-motion';
import { ArrowRight, BrainCircuit, CheckCircle2, Clock3, CloudLightning, Hammer, IndianRupee, Plane, ShieldCheck, Siren, Sparkles, Users, Zap } from 'lucide-react';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import ActivityFeed from '../components/ActivityFeed';
import NetworkMap from '../components/NetworkMap';
import { Badge, Burst, Empty, LiveDot, SectionTitle, SeverityBadge, Skeleton, Stat, useToast } from '../components/ui';
import { api, useApi, useEventStream } from '../lib/api';
import { useApp } from '../lib/app-context';
import { ago, dayTime, greeting, inr, num, pct, plural } from '../lib/format';
import { AIRPORTS } from '../lib/geo';

export default function CommandCenter() {
  const { me } = useApp();
  const nav = useNavigate();
  const toast = useToast();
  const { data: ov, reload: reloadOv } = useApi<any>('activity/overview', { poll: 30000 });
  const { data: net, reload: reloadNet } = useApi<any>('activity/network', { poll: 45000 });
  const { data: queue, reload: reloadQueue } = useApi<any[]>('disruptions?limit=30', { poll: 30000 });
  const [busy, setBusy] = useState<string | null>(null);
  const [celebrate, setCelebrate] = useState(0);

  useEventStream('/api/v1/disruptions/stream?replay=0', () => {
    reloadOv();
    reloadNet();
    reloadQueue();
  });

  const pending = (queue || [])
    .flatMap((d) => (d.proposals || []).filter((p: any) => p.status === 'PENDING').map((p: any) => ({ ...p, d })))
    .slice(0, 5);
  const ds = ov?.disruptions;
  const first = (me?.user.full_name || 'there').split(' ')[0];

  const decide = async (p: any, approve: boolean) => {
    setBusy(p.id);
    try {
      await api(`disruptions/proposals/${p.id}/${approve ? 'approve' : 'reject'}`, { method: 'POST', json: { operator_id: me?.user.email || 'operator' } });
      if (approve) {
        setCelebrate((c) => c + 1);
        toast.push({ tone: 'ok', title: `${p.traveler_name} is rebooked`, body: `${p.booking_reference} → ${p.option.flight_number}. Revenue protected.` });
      }
      reloadQueue();
      reloadOv();
    } catch (e: any) {
      toast.push({ tone: 'bad', title: 'Action failed', body: e.message });
    } finally {
      setBusy(null);
    }
  };

  const drill = async () => {
    setBusy('drill');
    try {
      const r = await api<any[]>('disruptions/simulate', { method: 'POST', json: { scenario: 'storm_dxb', count: 3 } });
      toast.push({ tone: 'warn', title: `Sandstorm drill: ${r.length} flights hit`, body: 'Watch the copilot triage and draft rebookings in real time.' });
      reloadOv();
      reloadNet();
      reloadQueue();
    } finally {
      setBusy(null);
    }
  };

  const narrative = ov ? (
    <>
      Your network is flying <b className="text-ink">{num(net?.airborne ?? 0)} aircraft</b> right now across <b className="text-ink">{Object.keys(net?.hubs || {}).length} airports</b>.{' '}
      {ds?.active ? (
        <>
          <b className="text-bad">{ds.active} disruption{ds.active === 1 ? '' : 's'}</b> {ds.active === 1 ? 'is' : 'are'} touching {num(ds.passengers_affected)} travelers — the copilot has already drafted{' '}
          <b className="text-ink">{ds.proposals_pending} rebooking{ds.proposals_pending === 1 ? '' : 's'}</b> for you to approve.
        </>
      ) : (
        <>No active disruptions. Everything is on schedule.</>
      )}
    </>
  ) : (
    <span className="skeleton inline-block h-5 w-[480px] max-w-full" />
  );

  return (
    <div className="space-y-6">
      <Burst trigger={celebrate} />
      {/* hero */}
      <section className="aurora card overflow-hidden p-6 md:p-8">
        <div className="flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
          <div className="max-w-2xl">
            <div className="mb-3 flex items-center gap-2 text-xs text-muted">
              <LiveDot />
              <span>Live · {new Date().toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' })}</span>
            </div>
            <h1 className="font-display text-3xl font-semibold tracking-tight md:text-[40px] md:leading-[1.1]">
              {greeting()}, <span className="gradient-text">{first}</span>.
            </h1>
            <p className="mt-3 text-[15px] leading-relaxed text-muted">{narrative}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary" onClick={() => nav('/disruptions')}>
              <Siren className="h-4 w-4" /> Review disruptions
              {!!ds?.proposals_pending && <span className="rounded-md bg-white/20 px-1.5 text-xs">{ds.proposals_pending}</span>}
            </button>
            <button className="btn-outline" onClick={drill} disabled={busy === 'drill'}>
              <CloudLightning className="h-4 w-4" /> Run a sandstorm drill
            </button>
            <button className="btn-outline" onClick={() => nav('/copilot')}>
              <Sparkles className="h-4 w-4" /> Ask Copilot
            </button>
          </div>
        </div>
      </section>

      {/* KPIs */}
      <section className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="Revenue protected" value={ds?.revenue_protected ?? (ov ? 0 : null)} format={(n) => inr(n, true)} icon={<ShieldCheck className="h-4 w-4" />} tone="ok" sub={<>{plural(ds?.travelers_rebooked, 'traveler')} rebooked</>} />
        <Stat label="Revenue at risk" value={ds?.revenue_at_risk ?? null} format={(n) => inr(n, true)} icon={<IndianRupee className="h-4 w-4" />} tone="bad" sub={<>{num(ds?.active ?? 0)} open events</>} />
        <Stat label="Travelers affected" value={ds?.passengers_affected ?? null} icon={<Users className="h-4 w-4" />} tone="warn" sub={<>{num(ds?.critical ?? 0)} critical</>} />
        <Stat label="Ops hours saved" value={ds?.ops_hours_saved ?? null} format={(n) => n.toFixed(1)} icon={<Clock3 className="h-4 w-4" />} tone="cyan" sub="vs. manual rebooking" />
        <Stat label="Booked revenue" value={ov?.operations.booked_revenue ?? null} format={(n) => inr(n, true)} icon={<Plane className="h-4 w-4" />} tone="info" sub={<>{num(ov?.operations.bookings)} bookings</>} />
        <Stat
          label="Model latency p50"
          value={ov?.lm.latency_p50_ms ?? ov?.lm.runtime?.avg_latency_ms ?? (ov ? 0 : null)}
          format={(n) => `${n.toFixed(0)} ms`}
          icon={<Zap className="h-4 w-4" />}
          tone="accent"
          sub={<>TravelOps-LM · {ov?.lm.status === 'loaded' ? 'on-prem' : 'rule engine'}</>}
        />
      </section>

      {/* map + feed */}
      <section className="grid gap-4 xl:grid-cols-3">
        <div className="card p-4 xl:col-span-2">
          <SectionTitle
            icon={<Plane className="h-4 w-4" />}
            right={
              <div className="flex items-center gap-3 text-[11px] text-muted">
                <span className="flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-accent2" /> on schedule
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-warn" /> delayed
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-bad" /> critical
                </span>
              </div>
            }
          >
            Live network
          </SectionTitle>
          {net ? <NetworkMap flights={net.flights} hubs={net.hubs} onSelect={(f) => f.disruption && nav(`/disruptions?id=${f.disruption.id}`)} /> : <Skeleton className="aspect-[1000/420] w-full" />}
        </div>
        <div className="card flex max-h-[520px] flex-col p-4">
          <SectionTitle icon={<Zap className="h-4 w-4" />} right={<LiveDot />}>
            Live activity
          </SectionTitle>
          <div className="-mx-2 flex-1 overflow-y-auto">
            <ActivityFeed limit={18} />
          </div>
        </div>
      </section>

      {/* attention + agents */}
      <section className="grid gap-4 xl:grid-cols-3">
        <div className="card p-4 xl:col-span-2">
          <SectionTitle icon={<Sparkles className="h-4 w-4" />} right={<Link to="/disruptions" className="text-xs text-accent hover:underline">Open board →</Link>}>
            Needs your decision
          </SectionTitle>
          {!queue ? (
            <div className="space-y-2">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="h-16 w-full" />
              ))}
            </div>
          ) : pending.length === 0 ? (
            <Empty icon={<CheckCircle2 className="h-5 w-5" />} title="Inbox zero" body="Every rebooking the copilot proposed has been handled. Run a drill to see it work." />
          ) : (
            <ul className="space-y-2">
              {pending.map((p: any, i: number) => (
                <motion.li style={{ animationDelay: `${i * 0.04}s` }} key={p.id} className="enter card-raised flex flex-col gap-3 p-3 md:flex-row md:items-center">
                  <div className="flex min-w-0 flex-1 items-center gap-3">
                    <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent/12 font-mono text-[11px] font-semibold text-accent">{p.d.flight_number.slice(0, 2)}</div>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2 text-sm font-medium">
                        {p.traveler_name}
                        <span className="font-mono text-xs text-faint">{p.booking_reference}</span>
                        <SeverityBadge severity={p.d.severity} />
                      </div>
                      <div className="mt-0.5 truncate text-xs text-muted">
                        {p.d.flight_number} {p.d.event_type.toLowerCase()} · move to <b className="text-ink">{p.option.flight_number}</b> {dayTime(p.option.departure_time)} ·{' '}
                        {p.cost_delta ? `fare diff ${inr(p.cost_delta)}` : 'no extra cost'}
                      </div>
                    </div>
                  </div>
                  <div className="flex shrink-0 gap-2">
                    <button className="btn-ghost text-xs" onClick={() => decide(p, false)} disabled={busy === p.id}>
                      Decline
                    </button>
                    <button className="btn-ok text-xs" onClick={() => decide(p, true)} disabled={busy === p.id}>
                      <CheckCircle2 className="h-3.5 w-3.5" /> Approve
                    </button>
                  </div>
                </motion.li>
              ))}
            </ul>
          )}
        </div>
        <div className="space-y-4">
          <div className="card p-4">
            <SectionTitle icon={<Hammer className="h-4 w-4" />} right={<Badge tone="accent">AI engineer</Badge>}>
              Forge
            </SectionTitle>
            {ov?.forge.last_run ? (
              <div className="text-sm">
                <div className="truncate text-muted">“{ov.forge.last_run.goal}”</div>
                <div className="mt-1 flex items-center gap-2 text-xs text-faint">
                  <Badge tone={ov.forge.last_run.status === 'DONE' ? 'ok' : ov.forge.last_run.status === 'RUNNING' ? 'accent' : 'warn'}>{ov.forge.last_run.status.toLowerCase().replace(/_/g, ' ')}</Badge>
                  {ago(ov.forge.last_run.finished_at)} · {ov.forge.runs} runs total
                </div>
              </div>
            ) : (
              <p className="text-sm text-muted">Forge hasn't run yet. Let it audit, retrain and evaluate your AI stack.</p>
            )}
            {!!ov?.forge.proposals_pending && <div className="mt-3 rounded-xl bg-accent/10 px-3 py-2 text-xs text-accent">{ov.forge.proposals_pending} improvement proposal(s) waiting for approval</div>}
            <button className="btn-outline mt-3 w-full" onClick={() => nav('/forge')}>
              Open Forge <ArrowRight className="h-4 w-4" />
            </button>
          </div>
          <div className="card p-4">
            <SectionTitle icon={<BrainCircuit className="h-4 w-4" />} right={<Badge tone={ov?.lm.status === 'loaded' ? 'ok' : 'warn'} dot>{ov?.lm.status === 'loaded' ? 'serving' : 'rules'}</Badge>}>
              TravelOps-LM
            </SectionTitle>
            <div className="grid grid-cols-3 gap-2 text-center">
              {[
                ['Params', ov?.lm.parameters ? `${(ov.lm.parameters / 1e6).toFixed(1)}M` : '—'],
                ['Exact match', pct(ov?.lm.exact_match, 0)],
                ['Entity F1', pct(ov?.lm.entity_f1, 0)],
              ].map(([k, v]) => (
                <div key={k} className="rounded-xl bg-raised px-2 py-2.5">
                  <div className="font-display text-lg font-semibold tabular-nums">{v}</div>
                  <div className="text-[10.5px] text-faint">{k}</div>
                </div>
              ))}
            </div>
            <button className="btn-outline mt-3 w-full" onClick={() => nav('/models')}>
              Model card & playground <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      </section>
      <div className="pb-4 text-center text-[11px] text-faint">
        {Object.keys(AIRPORTS).length} airports · {num(ov?.operations.upcoming_flights)} upcoming flights · updated {ago(ov?.generated_at)}
      </div>
    </div>
  );
}
