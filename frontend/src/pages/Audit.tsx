import { AnimatePresence, motion } from 'framer-motion';
import { Bot, Download, Filter, ScrollText, User, Wrench } from 'lucide-react';
import React, { useMemo, useState } from 'react';
import { Badge, Empty, PageHeader, Skeleton } from '../components/ui';
import { useApi, useEventStream } from '../lib/api';
import { ago, cx } from '../lib/format';

const ACTOR_ICON: Record<string, React.ReactNode> = { USER: <User className="h-3.5 w-3.5" />, AGENT: <Bot className="h-3.5 w-3.5" />, SYSTEM: <Wrench className="h-3.5 w-3.5" />, API_KEY: <Wrench className="h-3.5 w-3.5" /> };
const FILTERS = [
  { id: '', label: 'Everything' },
  { id: 'disruption', label: 'Disruptions' },
  { id: 'forge', label: 'Forge' },
  { id: 'api_key', label: 'API keys' },
  { id: 'billing', label: 'Billing' },
  { id: 'auth', label: 'Auth' },
];

export default function Audit() {
  const [f, setF] = useState('');
  const { data, reload } = useApi<any[]>(`audit?limit=200${f ? `&action=${f}` : ''}`, { deps: [f] });
  useEventStream('/api/v1/activity/stream?replay=0', (e) => e.channel === 'audit' && window.setTimeout(reload, 3500));
  const [open, setOpen] = useState<string | null>(null);

  const csv = useMemo(() => {
    if (!data) return '';
    const rows = [['time', 'actor', 'actor_type', 'action', 'resource_type', 'resource_id', 'severity'], ...data.map((r) => [r.created_at, r.actor, r.actor_type, r.action, r.resource_type || '', r.resource_id || '', r.severity])];
    return rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(',')).join('\n');
  }, [data]);

  return (
    <div>
      <PageHeader
        eyebrow={<Badge tone="ok" dot>Immutable · exportable</Badge>}
        title="Audit trail"
        subtitle="Every action a human, an agent or an API key takes — who, what, when, and why. Built for SOC 2 and IATA NDC compliance reviews."
        actions={
          <a className="btn-outline" download={`travelops-audit-${new Date().toISOString().slice(0, 10)}.csv`} href={`data:text/csv;charset=utf-8,${encodeURIComponent(csv)}`}>
            <Download className="h-4 w-4" /> Export CSV
          </a>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Filter className="h-4 w-4 text-faint" />
        {FILTERS.map((x) => (
          <button key={x.id} onClick={() => setF(x.id)} className={cx('rounded-full border px-3 py-1 text-xs transition', f === x.id ? 'border-accent bg-accent/10 text-accent' : 'border-line text-muted hover:text-ink')}>
            {x.label}
          </button>
        ))}
      </div>
      <div className="card overflow-hidden">
        {!data ? (
          <div className="space-y-2 p-4">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-10 w-full" />
            ))}
          </div>
        ) : data.length === 0 ? (
          <div className="p-6">
            <Empty icon={<ScrollText className="h-5 w-5" />} title="Nothing recorded yet" body="Approve a rebooking or run Forge — it will appear here instantly." />
          </div>
        ) : (
          <ul className="divide-y divide-line/60">
            <AnimatePresence initial={false}>
              {data.map((r) => (
                <motion.li className="enter" key={r.id} layout>
                  <button className="flex w-full items-center gap-3 px-4 py-3 text-left transition hover:bg-raised/50" onClick={() => setOpen(open === r.id ? null : r.id)}>
                    <span className={cx('grid h-7 w-7 shrink-0 place-items-center rounded-lg', r.actor_type === 'AGENT' ? 'bg-accent/12 text-accent' : 'bg-raised text-muted')}>{ACTOR_ICON[r.actor_type]}</span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2 text-sm">
                        <span className="font-mono text-[12.5px] text-ink">{r.action}</span>
                        {r.severity !== 'INFO' && <Badge tone={r.severity === 'WARN' ? 'warn' : 'info'}>{r.severity.toLowerCase()}</Badge>}
                      </div>
                      <div className="truncate text-xs text-muted">
                        {r.actor} · {r.resource_type} {r.resource_id && <span className="font-mono">{String(r.resource_id).slice(0, 12)}</span>}
                      </div>
                    </div>
                    <span className="shrink-0 text-[11px] tabular-nums text-faint" title={r.created_at}>
                      {ago(r.created_at)}
                    </span>
                  </button>
                  <AnimatePresence>
                    {open === r.id && (
                      <motion.pre className="enter mx-4 mb-3 overflow-x-auto rounded-xl border border-line bg-bg p-3 font-mono text-[11px] text-muted">
                        {JSON.stringify(r.details, null, 2)}
                      </motion.pre>
                    )}
                  </AnimatePresence>
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
        )}
      </div>
    </div>
  );
}
