import { AnimatePresence, motion } from 'framer-motion';
import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle } from 'lucide-react';
import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { cx } from '../lib/format';

/* ------------------------------------------------------------------ badges */
const TONES: Record<string, string> = {
  neutral: 'bg-raised text-muted border-line',
  accent: 'bg-accent/12 text-accent border-accent/30',
  cyan: 'bg-accent2/10 text-accent2 border-accent2/30',
  ok: 'bg-ok/10 text-ok border-ok/30',
  warn: 'bg-warn/10 text-warn border-warn/30',
  bad: 'bg-bad/10 text-bad border-bad/30',
  info: 'bg-info/10 text-info border-info/30',
};

export function Badge({ tone = 'neutral', children, className, dot }: { tone?: keyof typeof TONES | string; children: React.ReactNode; className?: string; dot?: boolean }) {
  return (
    <span className={cx('inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium', TONES[tone] || TONES.neutral, className)}>
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}

export const severityTone = (s?: string) => ({ CRITICAL: 'bad', HIGH: 'warn', MEDIUM: 'info', LOW: 'neutral' } as Record<string, string>)[s || ''] || 'neutral';
export const statusTone = (s?: string) =>
  ({ OPEN: 'bad', PROPOSED: 'warn', NOTIFIED: 'info', RESOLVED: 'ok', PENDING: 'warn', APPROVED: 'ok', REJECTED: 'neutral', RUNNING: 'accent', DONE: 'ok', DONE_WITH_ERRORS: 'warn', FAILED: 'bad', PLANNED: 'neutral', CANCELLED: 'neutral', production: 'ok', candidate: 'accent', archived: 'neutral' } as Record<string, string>)[s || ''] || 'neutral';

export function SeverityBadge({ severity }: { severity: string }) {
  return (
    <Badge tone={severityTone(severity)} dot>
      {severity}
    </Badge>
  );
}

export function ProviderBadge({ provider, confidence, latency }: { provider?: string; confidence?: number; latency?: number }) {
  if (!provider) return null;
  const owned = provider === 'travelops_lm';
  return (
    <Badge tone={owned ? 'accent' : provider === 'rules' ? 'neutral' : 'cyan'}>
      {owned ? 'TravelOps-LM' : provider === 'rules' ? 'Rule engine' : provider}
      {confidence !== undefined && <span className="opacity-70">· {(confidence * 100).toFixed(0)}%</span>}
      {latency !== undefined && <span className="opacity-70">· {latency} ms</span>}
    </Badge>
  );
}

export function LiveDot({ on = true, className }: { on?: boolean; className?: string }) {
  return (
    <span className={cx('relative inline-flex h-2 w-2', className)}>
      {on && <span className="absolute inline-flex h-full w-full animate-pulse-ring rounded-full bg-ok" />}
      <span className={cx('relative inline-flex h-2 w-2 rounded-full', on ? 'bg-ok' : 'bg-faint')} />
    </span>
  );
}

/* ---------------------------------------------------------------- numbers */
export function CountUp({ value, format = (n: number) => Math.round(n).toLocaleString('en-IN'), duration = 900 }: { value: number; format?: (n: number) => string; duration?: number }) {
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    const start = performance.now();
    const a = from.current;
    const b = value;
    let raf = 0;
    const step = (t: number) => {
      const p = Math.min(1, (t - start) / duration);
      const e = 1 - Math.pow(1 - p, 3);
      setShown(a + (b - a) * e);
      if (p < 1) raf = requestAnimationFrame(step);
      else from.current = b;
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);
  return <>{format(shown)}</>;
}

export function Stat({ label, value, sub, icon, tone = 'accent', format, trend }: { label: string; value: number | null | undefined; sub?: React.ReactNode; icon?: React.ReactNode; tone?: string; format?: (n: number) => string; trend?: React.ReactNode }) {
  const ring: Record<string, string> = { accent: 'text-accent bg-accent/10', cyan: 'text-accent2 bg-accent2/10', ok: 'text-ok bg-ok/10', warn: 'text-warn bg-warn/10', bad: 'text-bad bg-bad/10', info: 'text-info bg-info/10' };
  return (
    <div className="card group relative overflow-hidden p-4 transition hover:border-accent/40">
      <div className="flex items-start justify-between">
        <span className="label">{label}</span>
        {icon && <span className={cx('grid h-8 w-8 place-items-center rounded-lg', ring[tone])}>{icon}</span>}
      </div>
      <div className="mt-2 font-display text-[28px] font-semibold leading-none tracking-tight tabular-nums">
        {value === null || value === undefined ? <span className="skeleton inline-block h-7 w-20" /> : <CountUp value={value} format={format} />}
      </div>
      <div className="mt-2 flex items-center gap-2 text-xs text-muted">
        {trend}
        {sub}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ layout */
export function PageHeader({ title, subtitle, actions, eyebrow }: { title: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode; eyebrow?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
      <div>
        {eyebrow && <div className="mb-1.5">{eyebrow}</div>}
        <h1 className="font-display text-[26px] font-semibold tracking-tight md:text-[30px]">{title}</h1>
        {subtitle && <p className="mt-1 max-w-2xl text-sm text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function SectionTitle({ children, right, icon }: { children: React.ReactNode; right?: React.ReactNode; icon?: React.ReactNode }) {
  return (
    <div className="mb-3 flex items-center justify-between gap-3">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-ink">
        {icon && <span className="text-muted">{icon}</span>}
        {children}
      </h2>
      {right}
    </div>
  );
}

export function Empty({ icon, title, body, action }: { icon?: React.ReactNode; title: string; body?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-line px-6 py-12 text-center">
      {icon && <div className="mb-3 grid h-12 w-12 place-items-center rounded-2xl bg-raised text-muted">{icon}</div>}
      <div className="font-medium">{title}</div>
      {body && <div className="mt-1 max-w-sm text-sm text-muted">{body}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx('skeleton', className)} />;
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cx('h-4 w-4 animate-spin', className)} />;
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { id: T; label: React.ReactNode; count?: number }[] }) {
  return (
    <div className="inline-flex rounded-xl border border-line bg-surface p-1">
      {items.map((it) => (
        <button key={it.id} onClick={() => onChange(it.id)} className={cx('relative rounded-lg px-3 py-1.5 text-sm transition', value === it.id ? 'text-ink' : 'text-muted hover:text-ink')}>
          {value === it.id && <motion.span layoutId={`tab-${items.map((i) => i.id).join('')}`} className="absolute inset-0 rounded-lg bg-raised shadow-sm" transition={{ type: 'spring', stiffness: 500, damping: 40 }} />}
          <span className="relative flex items-center gap-1.5">
            {it.label}
            {it.count !== undefined && <span className="rounded-md bg-line/70 px-1.5 text-[10px] tabular-nums text-muted">{it.count}</span>}
          </span>
        </button>
      ))}
    </div>
  );
}

export function Drawer({ open, onClose, children, width = 'max-w-2xl' }: { open: boolean; onClose: () => void; children: React.ReactNode; width?: string }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [onClose]);
  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div className="fixed inset-0 z-40 bg-black/50 backdrop-blur-[2px]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} />
          <motion.aside
            className={cx('fixed inset-y-0 right-0 z-50 flex w-full flex-col border-l border-line bg-bg shadow-2xl', width)}
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ type: 'spring', stiffness: 380, damping: 40 }}
          >
            <button onClick={onClose} className="btn-ghost absolute right-3 top-3 z-10 h-9 w-9 p-0" aria-label="Close">
              <X className="h-4 w-4" />
            </button>
            <div className="flex-1 overflow-y-auto">{children}</div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}

/* ------------------------------------------------------------------ toasts */
type Toast = { id: number; tone: 'ok' | 'bad' | 'info' | 'warn'; title: string; body?: string };
const ToastCtx = createContext<{ push: (t: Omit<Toast, 'id'>) => void }>({ push: () => {} });
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((t: Omit<Toast, 'id'>) => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x.slice(-3), { ...t, id }]);
    window.setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), 4800);
  }, []);
  const icon = { ok: <CheckCircle2 className="h-4 w-4 text-ok" />, bad: <XCircle className="h-4 w-4 text-bad" />, info: <Info className="h-4 w-4 text-info" />, warn: <AlertTriangle className="h-4 w-4 text-warn" /> };
  return (
    <ToastCtx.Provider value={{ push }}>
      {children}
      <div className="pointer-events-none fixed bottom-24 right-4 z-[60] flex w-[min(92vw,380px)] flex-col gap-2">
        <AnimatePresence>
          {items.map((t) => (
            <motion.div key={t.id} layout initial={{ opacity: 0, y: 16, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, x: 40 }} className="pointer-events-auto card flex gap-3 p-3.5 backdrop-blur">
              <div className="mt-0.5">{icon[t.tone]}</div>
              <div className="min-w-0">
                <div className="text-sm font-medium">{t.title}</div>
                {t.body && <div className="mt-0.5 text-xs text-muted">{t.body}</div>}
              </div>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastCtx.Provider>
  );
}

/* -------------------------------------------------------------- celebrate */
export function Burst({ trigger }: { trigger: number }) {
  const [key, setKey] = useState(0);
  useEffect(() => {
    if (trigger) setKey((k) => k + 1);
  }, [trigger]);
  if (!key) return null;
  const colors = ['rgb(var(--accent))', 'rgb(var(--accent2))', 'rgb(var(--ok))', 'rgb(var(--warn))'];
  return (
    <div key={key} className="pointer-events-none fixed inset-0 z-[70] overflow-hidden">
      {Array.from({ length: 28 }).map((_, i) => {
        const angle = (i / 28) * Math.PI * 2;
        const dist = 120 + Math.random() * 160;
        return (
          <motion.span
            key={i}
            className="absolute left-1/2 top-1/2 h-2 w-2 rounded-sm"
            style={{ background: colors[i % colors.length] }}
            initial={{ x: 0, y: 0, opacity: 1, rotate: 0 }}
            animate={{ x: Math.cos(angle) * dist, y: Math.sin(angle) * dist + 80, opacity: 0, rotate: 360 }}
            transition={{ duration: 1.2, ease: [0.2, 0.7, 0.2, 1] }}
          />
        );
      })}
    </div>
  );
}
