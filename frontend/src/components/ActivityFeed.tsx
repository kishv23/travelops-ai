import { AnimatePresence, motion } from 'framer-motion';
import { Activity, BellRing, Bot, CheckCircle2, CircleDot, Hammer, KeyRound, Siren, Sparkles, XCircle } from 'lucide-react';
import React, { useEffect, useState } from 'react';
import { api, StreamEvent, useEventStream } from '../lib/api';
import { ago, cx, plural } from '../lib/format';
import { Empty } from './ui';

function describe(e: StreamEvent): { icon: React.ReactNode; tone: string; title: string; body?: string } | null {
  if (e.channel === 'audit') return null;
  const p = e.payload || {};
  switch (e.type) {
    case 'disruption.detected':
      return { icon: <Siren className="h-3.5 w-3.5" />, tone: p.severity === 'CRITICAL' ? 'bad' : p.severity === 'HIGH' ? 'warn' : 'info', title: `${p.flight_number} ${String(p.event_type).toLowerCase().replace('_', ' ')}`, body: `${p.origin_city} → ${p.destination_city} · ${plural(p.impact?.passengers, 'traveler')} · triaged ${p.severity}/${p.recommended_action} by ${p.triage?.provider === 'travelops_lm' ? 'TravelOps-LM' : 'rules'}` };
    case 'disruption.proposed':
      return { icon: <Sparkles className="h-3.5 w-3.5" />, tone: 'accent', title: `Copilot drafted ${p.count} rebooking${p.count === 1 ? '' : 's'}`, body: 'Awaiting human approval' };
    case 'proposal.decided':
      return { icon: p.proposal?.status === 'APPROVED' ? <CheckCircle2 className="h-3.5 w-3.5" /> : <XCircle className="h-3.5 w-3.5" />, tone: p.proposal?.status === 'APPROVED' ? 'ok' : 'neutral', title: `${p.proposal?.booking_reference} ${p.proposal?.status?.toLowerCase()}`, body: `${p.proposal?.traveler_name} → ${p.proposal?.option?.flight_number}` };
    case 'disruption.notified':
      return { icon: <BellRing className="h-3.5 w-3.5" />, tone: 'info', title: `${plural(p.count, 'traveler')} notified`, body: 'Personalised updates sent' };
    case 'disruption.resolved':
      return { icon: <CheckCircle2 className="h-3.5 w-3.5" />, tone: 'ok', title: 'Disruption resolved' };
    case 'run.started':
      return { icon: <Hammer className="h-3.5 w-3.5" />, tone: 'accent', title: 'Forge run started', body: p.goal };
    case 'run.done':
      return { icon: <Hammer className="h-3.5 w-3.5" />, tone: p.status === 'DONE' ? 'ok' : 'warn', title: `Forge run ${p.status === 'DONE' ? 'completed' : 'finished with warnings'}`, body: `${Object.keys(p.metrics || {}).length} metrics · ${(p.proposals || []).length} proposals` };
    case 'proposal':
      return { icon: <Sparkles className="h-3.5 w-3.5" />, tone: 'accent', title: 'Forge proposed an improvement', body: p.title };
    case 'proposal.applied':
      return { icon: <CheckCircle2 className="h-3.5 w-3.5" />, tone: 'ok', title: 'Improvement applied', body: p.action };
    case 'chat.completed':
      return { icon: <Bot className="h-3.5 w-3.5" />, tone: 'cyan', title: `Copilot answered (${String(p.workflow).toLowerCase().replace('_', ' ')})`, body: p.query };
    case 'api_key.created':
      return { icon: <KeyRound className="h-3.5 w-3.5" />, tone: 'neutral', title: 'API key created', body: p.details_json?.name };
    default:
      if (e.channel === 'audit') return null;
      return null;
  }
}

const toneCls: Record<string, string> = { bad: 'bg-bad/12 text-bad', warn: 'bg-warn/12 text-warn', info: 'bg-info/12 text-info', ok: 'bg-ok/12 text-ok', accent: 'bg-accent/12 text-accent', cyan: 'bg-accent2/12 text-accent2', neutral: 'bg-raised text-muted' };

export default function ActivityFeed({ limit = 14, compact }: { limit?: number; compact?: boolean }) {
  const [events, setEvents] = useState<StreamEvent[]>([]);
  const [, tick] = useState(0);
  useEffect(() => {
    api<StreamEvent[]>('activity/recent?limit=60')
      .then((r) => setEvents(r.filter((e) => describe(e)).reverse().slice(0, limit)))
      .catch(() => {});
    const t = window.setInterval(() => tick((x) => x + 1), 15000);
    return () => window.clearInterval(t);
  }, [limit]);
  useEventStream('/api/v1/activity/stream?replay=0', (e) => {
    if (!describe(e)) return;
    setEvents((xs) => (xs.some((x) => x.id === e.id) ? xs : [e, ...xs].slice(0, limit)));
  });

  if (!events.length)
    return <Empty icon={<Activity className="h-5 w-5" />} title="Quiet skies" body="Live events from the copilot, disruption engine and Forge will stream here." />;

  return (
    <ol className="relative space-y-1">
      <AnimatePresence initial={false}>
        {events.map((e) => {
          const d = describe(e)!;
          return (
            <motion.li key={e.id} layout className="enter flex gap-3 rounded-xl px-2 py-2 hover:bg-raised/50">
              <span className={cx('mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg', toneCls[d.tone])}>{d.icon || <CircleDot className="h-3.5 w-3.5" />}</span>
              <div className="min-w-0 flex-1">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="truncate text-[13px] font-medium">{d.title}</span>
                  <span className="shrink-0 text-[10.5px] tabular-nums text-faint">{ago(e.ts)}</span>
                </div>
                {!compact && d.body && <div className="truncate text-xs text-muted">{d.body}</div>}
              </div>
            </motion.li>
          );
        })}
      </AnimatePresence>
    </ol>
  );
}
