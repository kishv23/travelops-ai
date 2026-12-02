import { motion } from 'framer-motion';
import { useMemo, useState } from 'react';
import { AIRLINES, AIRPORTS, arcPath, project, VIEW } from '../lib/geo';
import { landDots } from '../lib/land';
import { hhmm } from '../lib/format';

type F = {
  flight_number: string;
  airline_code: string;
  origin: string;
  destination: string;
  departure_time: string;
  arrival_time: string;
  status: string;
  airborne: boolean;
  progress: number | null;
  disruption: { id: string; severity: string; event_type: string } | null;
};

const W = 1000;
const H = 420;
const LAND = landDots(VIEW.lon0, VIEW.lon1, VIEW.lat0, VIEW.lat1, 1.9);
const sevColor: Record<string, string> = { CRITICAL: 'rgb(var(--bad))', HIGH: 'rgb(var(--warn))', MEDIUM: 'rgb(var(--info))', LOW: 'rgb(var(--muted))' };

/** Point on a quadratic Bézier — used to place airborne aircraft along their arc. */
function bez(a: { x: number; y: number }, b: { x: number; y: number }, t: number) {
  const c = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 - Math.hypot(b.x - a.x, b.y - a.y) * 0.28 };
  const x = (1 - t) ** 2 * a.x + 2 * (1 - t) * t * c.x + t ** 2 * b.x;
  const y = (1 - t) ** 2 * a.y + 2 * (1 - t) * t * c.y + t ** 2 * b.y;
  const dx = 2 * (1 - t) * (c.x - a.x) + 2 * t * (b.x - c.x);
  const dy = 2 * (1 - t) * (c.y - a.y) + 2 * t * (b.y - c.y);
  return { x, y, angle: (Math.atan2(dy, dx) * 180) / Math.PI };
}

export default function NetworkMap({ flights, hubs, onSelect }: { flights: F[]; hubs: Record<string, number>; onSelect?: (f: F) => void }) {
  const [hover, setHover] = useState<F | null>(null);
  const pts = useMemo(() => Object.fromEntries(Object.entries(AIRPORTS).map(([k, a]) => [k, project(a.lat, a.lon, W, H)])), []);
  const routes = useMemo(() => {
    const seen = new Map<string, F>();
    flights.forEach((f) => {
      const key = [f.origin, f.destination].sort().join('-');
      const prev = seen.get(key);
      if (!prev || (f.disruption && !prev.disruption) || (f.airborne && !prev.airborne)) seen.set(key, f);
    });
    return [...seen.values()].filter((f) => pts[f.origin] && pts[f.destination]);
  }, [flights, pts]);
  const airborne = flights.filter((f) => f.airborne && f.progress !== null && pts[f.origin] && pts[f.destination]);
  const disrupted = flights.filter((f) => f.disruption && pts[f.origin]);
  const maxHub = Math.max(1, ...Object.values(hubs));
  const labelled = useMemo(() => {
    const placed: { x: number; y: number }[] = [];
    const keep = new Set<string>();
    Object.entries(hubs)
      .sort((a, b) => b[1] - a[1])
      .forEach(([code]) => {
        const p = pts[code];
        if (!p) return;
        if (placed.every((q) => Math.hypot(q.x - p.x, q.y - p.y) > 26)) {
          placed.push(p);
          keep.add(code);
        }
      });
    return keep;
  }, [hubs, pts]);

  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="Live flight network">
        <defs>
          <linearGradient id="arc" x1="0" x2="1">
            <stop offset="0" stopColor="rgb(var(--accent))" stopOpacity="0.15" />
            <stop offset="0.5" stopColor="rgb(var(--accent2))" stopOpacity="0.55" />
            <stop offset="1" stopColor="rgb(var(--accent))" stopOpacity="0.15" />
          </linearGradient>
          <radialGradient id="hubglow">
            <stop offset="0" stopColor="rgb(var(--accent2))" stopOpacity="0.55" />
            <stop offset="1" stopColor="rgb(var(--accent2))" stopOpacity="0" />
          </radialGradient>
        </defs>
        {LAND.map(([lon, lat], i) => {
          const p = project(lat, lon, W, H);
          return <circle key={i} cx={p.x} cy={p.y} r="1.55" fill="rgb(var(--muted))" opacity="0.22" />;
        })}
        {/* latitude guides */}
        {[0, 23.4, -23.4, 45].map((lat) => {
          const y = project(lat, 0, W, H).y;
          return <line key={lat} x1="0" x2={W} y1={y} y2={y} stroke="rgb(var(--line))" strokeOpacity={lat === 0 ? 0.6 : 0.3} strokeDasharray="2 6" />;
        })}

        {/* routes */}
        {routes.map((f, i) => {
          const a = pts[f.origin];
          const b = pts[f.destination];
          const d = arcPath(a, b);
          const col = f.disruption ? sevColor[f.disruption.severity] : 'url(#arc)';
          return (
            <g key={`${f.flight_number}-${i}`}>
              <motion.path style={{ animationDelay: `${i * 0.02}s` }} className="enter-svg" d={d} fill="none" stroke={col} strokeWidth={f.disruption ? 1.8 : 1.1} strokeOpacity={f.disruption ? 0.85 : 1} strokeDasharray={f.disruption?.event_type === 'CANCELLATION' ? '4 4' : undefined} />
              {!f.disruption && (
                <circle r="1.8" fill="rgb(var(--accent2))">
                  <animateMotion dur={`${6 + (i % 5)}s`} repeatCount="indefinite" path={d} begin={`${(i % 7) * 0.6}s`} />
                </circle>
              )}
            </g>
          );
        })}

        {/* hubs */}
        {Object.entries(pts).map(([code, p]) => {
          const n = hubs[code] || 0;
          if (!n) return null;
          const r = 3 + (n / maxHub) * 7;
          return (
            <g key={code}>
              <circle cx={p.x} cy={p.y} r={r * 3} fill="url(#hubglow)" />
              <circle cx={p.x} cy={p.y} r={r * 0.55} fill="rgb(var(--surface))" stroke="rgb(var(--accent2))" strokeWidth="1.5" />
              {labelled.has(code) && (
                <text x={p.x + r + 3} y={p.y + 3.5} fontSize="10.5" fontFamily="JetBrains Mono, monospace" fill="rgb(var(--muted))">
                  {code}
                </text>
              )}
            </g>
          );
        })}

        {/* disruptions pulse at origin */}
        {disrupted.map((f) => {
          const p = pts[f.origin];
          const c = sevColor[f.disruption!.severity];
          return (
            <g key={`d-${f.flight_number}`} style={{ cursor: 'pointer' }} onClick={() => onSelect?.(f)} onMouseEnter={() => setHover(f)} onMouseLeave={() => setHover(null)}>
              <circle cx={p.x} cy={p.y} r="6" fill="none" stroke={c} strokeWidth="2">
                <animate attributeName="r" from="5" to="22" dur="1.8s" repeatCount="indefinite" />
                <animate attributeName="opacity" from="0.9" to="0" dur="1.8s" repeatCount="indefinite" />
              </circle>
              <circle cx={p.x} cy={p.y} r="4" fill={c} />
            </g>
          );
        })}

        {/* airborne aircraft */}
        {airborne.map((f) => {
          const pos = bez(pts[f.origin], pts[f.destination], f.progress || 0);
          const col = f.disruption ? sevColor[f.disruption.severity] : AIRLINES[f.airline_code]?.color || 'rgb(var(--ink))';
          return (
            <g key={`p-${f.flight_number}`} transform={`translate(${pos.x},${pos.y}) rotate(${pos.angle})`} style={{ cursor: 'pointer' }} onMouseEnter={() => setHover(f)} onMouseLeave={() => setHover(null)} onClick={() => onSelect?.(f)}>
              <circle r="9" fill="rgb(var(--bg))" opacity="0.7" />
              <path d="M7 0 L-5 -5 L-3 0 L-5 5 Z" fill="rgb(var(--ink))" stroke={col} strokeWidth="1.2" />
            </g>
          );
        })}
      </svg>
      {hover && (
        <div className="pointer-events-none absolute left-3 top-3 card px-3 py-2 text-xs">
          <div className="font-mono font-semibold">{hover.flight_number}</div>
          <div className="text-muted">
            {AIRPORTS[hover.origin]?.city} → {AIRPORTS[hover.destination]?.city}
          </div>
          <div className="text-faint">
            {hhmm(hover.departure_time)} – {hhmm(hover.arrival_time)} · {hover.disruption ? `${hover.disruption.event_type} (${hover.disruption.severity})` : hover.airborne ? 'airborne' : hover.status.toLowerCase()}
          </div>
        </div>
      )}
    </div>
  );
}
