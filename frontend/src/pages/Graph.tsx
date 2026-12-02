import { motion } from 'framer-motion';
import { Building2, FileText, Landmark, MapPin, Network, Plane, Search, ShieldCheck, Ticket } from 'lucide-react';
import React, { useEffect, useMemo, useState } from 'react';
import { Badge, Empty, PageHeader, SectionTitle, Skeleton } from '../components/ui';
import { api } from '../lib/api';
import { inr } from '../lib/format';

type Node = { id: string; label: string; sub?: string; type: string; data: any };
const TYPE_STYLE: Record<string, { color: string; icon: React.ReactNode }> = {
  Flight: { color: 'rgb(var(--accent))', icon: <Plane className="h-3.5 w-3.5" /> },
  Airline: { color: '#f472b6', icon: <Building2 className="h-3.5 w-3.5" /> },
  Airport: { color: 'rgb(var(--accent2))', icon: <MapPin className="h-3.5 w-3.5" /> },
  City: { color: '#60a5fa', icon: <Landmark className="h-3.5 w-3.5" /> },
  Country: { color: '#a3e635', icon: <Landmark className="h-3.5 w-3.5" /> },
  Fare: { color: 'rgb(var(--warn))', icon: <Ticket className="h-3.5 w-3.5" /> },
  Policy: { color: 'rgb(var(--ok))', icon: <ShieldCheck className="h-3.5 w-3.5" /> },
  Document: { color: 'rgb(var(--muted))', icon: <FileText className="h-3.5 w-3.5" /> },
};
const QUICK = ['EK505', 'AI915', 'EK501', '6E1451', 'QR557'];

export default function GraphPage() {
  const [fn, setFn] = useState('EK505');
  const [q, setQ] = useState('EK505');
  const [data, setData] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<Node | null>(null);

  useEffect(() => {
    setData(null);
    setErr(null);
    setSel(null);
    api(`graph/flight/${fn}`)
      .then(setData)
      .catch((e) => setErr(e.message));
  }, [fn]);

  const { nodes, edges } = useMemo(() => {
    if (!data) return { nodes: [] as (Node & { x: number; y: number })[], edges: [] as { a: string; b: string; rel: string }[] };
    const center: Node = { id: 'flight', label: data.flight_number, sub: 'Flight', type: 'Flight', data };
    const ring: { n: Node; rel: string; parent?: string }[] = [];
    if (data.airline) ring.push({ n: { id: 'airline', label: data.airline.name, sub: data.airline.id, type: 'Airline', data: data.airline }, rel: 'OPERATED_BY' });
    if (data.origin_airport) ring.push({ n: { id: 'org', label: data.origin_airport.id, sub: data.origin_airport.city, type: 'Airport', data: data.origin_airport }, rel: 'DEPARTS_FROM' });
    if (data.destination_airport) ring.push({ n: { id: 'dst', label: data.destination_airport.id, sub: data.destination_airport.city, type: 'Airport', data: data.destination_airport }, rel: 'ARRIVES_AT' });
    (data.fares || []).forEach((f: any, i: number) => ring.push({ n: { id: `fare${i}`, label: f.fare_basis, sub: f.cabin_class, type: 'Fare', data: f }, rel: 'HAS_FARE' }));
    (data.policies || []).forEach((p: any, i: number) => ring.push({ n: { id: `pol${i}`, label: p.policy_type, sub: p.title, type: 'Policy', data: p }, rel: 'GOVERNED_BY' }));
    const outer: { n: Node; rel: string; parent: string }[] = [];
    if (data.origin_city) outer.push({ n: { id: 'ocity', label: data.origin_city.name, type: 'City', data: data.origin_city }, rel: 'IN_CITY', parent: 'org' });
    if (data.destination_city) outer.push({ n: { id: 'dcity', label: data.destination_city.name, type: 'City', data: data.destination_city }, rel: 'IN_CITY', parent: 'dst' });
    if (data.destination_country) outer.push({ n: { id: 'dctry', label: data.destination_country.name, type: 'Country', data: data.destination_country }, rel: 'IN_COUNTRY', parent: 'dcity' });
    (data.documents || []).forEach((d: any, i: number) => outer.push({ n: { id: `doc${i}`, label: d.title || d.id, type: 'Document', data: d }, rel: 'DOCUMENTED_IN', parent: (data.policies || []).length ? 'pol0' : 'airline' }));

    const W = 760, H = 520, cx = W / 2, cy = H / 2;
    const pos: Record<string, { x: number; y: number; angle: number }> = { flight: { x: cx, y: cy, angle: 0 } };
    ring.forEach((r, i) => {
      const a = (i / ring.length) * Math.PI * 2 - Math.PI / 2;
      pos[r.n.id] = { x: cx + Math.cos(a) * 200, y: cy + Math.sin(a) * 150, angle: a };
    });
    const kids: Record<string, number> = {};
    outer.forEach((o) => {
      const p = pos[o.parent] || pos.flight;
      const k = (kids[o.parent] = (kids[o.parent] ?? -1) + 1);
      const a = p.angle + (k === 0 ? 0 : k % 2 ? 0.42 : -0.42);
      const depth = o.parent.startsWith('d') && o.parent !== 'dst' ? 1.18 : 1;
      pos[o.n.id] = { x: cx + Math.cos(a) * 320 * depth, y: cy + Math.sin(a) * 225 * depth, angle: a };
    });
    const all = [center, ...ring.map((r) => r.n), ...outer.map((o) => o.n)].map((n) => ({ ...n, ...pos[n.id] }));
    const es = [...ring.map((r) => ({ a: 'flight', b: r.n.id, rel: r.rel })), ...outer.map((o) => ({ a: o.parent, b: o.n.id, rel: o.rel }))];
    return { nodes: all, edges: es };
  }, [data]);

  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));

  return (
    <div>
      <PageHeader
        eyebrow={<Badge tone="cyan" dot>GraphRAG · Neo4j</Badge>}
        title="Knowledge graph explorer"
        subtitle="The relational memory behind every grounded answer: flights, carriers, airports, fares, policies and the documents they came from — traversed in milliseconds."
      />
      <div className="card mb-4 flex flex-col gap-3 p-3 md:flex-row md:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-faint" />
          <input className="input pl-9 font-mono uppercase" value={q} onChange={(e) => setQ(e.target.value.toUpperCase())} onKeyDown={(e) => e.key === 'Enter' && setFn(q.trim())} placeholder="Flight number, e.g. EK505" />
        </div>
        <div className="flex flex-wrap gap-1.5">
          {QUICK.map((f) => (
            <button key={f} className={`rounded-full border px-3 py-1 font-mono text-xs transition ${f === fn ? 'border-accent bg-accent/10 text-accent' : 'border-line text-muted hover:text-ink'}`} onClick={() => (setQ(f), setFn(f))}>
              {f}
            </button>
          ))}
        </div>
      </div>
      <div className="grid gap-4 xl:grid-cols-[1fr_340px]">
        <div className="card dot-grid overflow-hidden p-2">
          {err ? (
            <div className="p-8">
              <Empty icon={<Network className="h-5 w-5" />} title={`${fn} isn't in the graph`} body="Try one of the quick picks, or run a graph sync from Forge." />
            </div>
          ) : !data ? (
            <Skeleton className="aspect-[760/520] w-full" />
          ) : (
            <svg viewBox="0 0 760 520" className="h-auto w-full">
              {edges.map((e, i) => {
                const a = byId[e.a];
                const b = byId[e.b];
                if (!a || !b) return null;
                return (
                  <g key={i}>
                    <motion.line style={{ animationDelay: `${0.05 * i}s` }} className="enter-svg" x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="rgb(var(--line))" strokeWidth="1.4" />
                    <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 4} textAnchor="middle" fontSize="8.5" fill="rgb(var(--faint))" fontFamily="JetBrains Mono, monospace">
                      {e.rel}
                    </text>
                  </g>
                );
              })}
              {nodes.map((n, i) => {
                const st = TYPE_STYLE[n.type] || TYPE_STYLE.Document;
                const r = n.id === 'flight' ? 34 : n.type === 'Document' || n.type === 'Country' || n.type === 'City' ? 18 : 24;
                return (
                  <motion.g className="enter-svg" key={n.id} style={{ animationDelay: `${0.04 * i}s`,  cursor: 'pointer', transformOrigin: `${n.x}px ${n.y}px` }} onClick={() => setSel(n)}>
                    <circle cx={n.x} cy={n.y} r={r + 6} fill={st.color} opacity={sel?.id === n.id ? 0.25 : 0.08} />
                    <circle cx={n.x} cy={n.y} r={r} fill="rgb(var(--surface))" stroke={st.color} strokeWidth={n.id === 'flight' ? 2.5 : 1.6} />
                    <text x={n.x} y={n.y + (n.id === 'flight' ? 4 : 3)} textAnchor="middle" fontSize={n.id === 'flight' ? 12 : 9} fontWeight={700} fill={st.color} fontFamily="JetBrains Mono, monospace">
                      {n.id === 'flight' || n.type === 'Airport' ? n.label : n.type.slice(0, 3).toUpperCase()}
                    </text>
                    {n.id !== 'flight' && (
                      <text x={n.x} y={n.y + r + 13} textAnchor="middle" fontSize="10" fontWeight={600} fill="rgb(var(--ink))">
                        {n.type === 'Airport' ? n.sub : n.label.length > 22 ? `${n.label.slice(0, 21)}…` : n.label}
                      </text>
                    )}
                    {n.sub && n.type !== 'Airport' && n.id !== 'flight' && (
                      <text x={n.x} y={n.y + r + 25} textAnchor="middle" fontSize="9" fill="rgb(var(--muted))">
                        {n.sub.length > 26 ? `${n.sub.slice(0, 25)}…` : n.sub}
                      </text>
                    )}
                  </motion.g>
                );
              })}
            </svg>
          )}
        </div>
        <div className="space-y-4">
          <div className="card p-4">
            <SectionTitle>Node inspector</SectionTitle>
            {!sel ? (
              <p className="text-sm text-muted">Click any node to inspect its properties.</p>
            ) : (
              <div>
                <div className="mb-2 flex items-center gap-2">
                  <span className="grid h-7 w-7 place-items-center rounded-lg" style={{ background: `${(TYPE_STYLE[sel.type] || TYPE_STYLE.Document).color}`, color: 'white', opacity: 0.9 }}>
                    {(TYPE_STYLE[sel.type] || TYPE_STYLE.Document).icon}
                  </span>
                  <div>
                    <div className="text-sm font-semibold">{sel.label}</div>
                    <div className="text-[11px] text-faint">{sel.type}</div>
                  </div>
                </div>
                <dl className="space-y-1.5 text-xs">
                  {Object.entries(sel.data || {})
                    .filter(([k, v]) => typeof v !== 'object' && k !== 'label')
                    .slice(0, 14)
                    .map(([k, v]) => (
                      <div key={k} className="flex gap-2">
                        <dt className="w-28 shrink-0 text-faint">{k}</dt>
                        <dd className="min-w-0 break-words text-ink">{typeof v === 'number' && k.includes('fee') ? inr(v as number) : String(v)}</dd>
                      </div>
                    ))}
                </dl>
              </div>
            )}
          </div>
          <div className="card p-4">
            <SectionTitle>Legend</SectionTitle>
            <div className="grid grid-cols-2 gap-2 text-xs">
              {Object.entries(TYPE_STYLE).map(([k, v]) => (
                <div key={k} className="flex items-center gap-2 text-muted">
                  <span className="h-2.5 w-2.5 rounded-full" style={{ background: v.color }} />
                  {k}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
