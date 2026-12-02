import { AnimatePresence, motion } from 'framer-motion';
import {
  Bell,
  Bot,
  BrainCircuit,
  ChevronsLeft,
  ChevronsRight,
  Command,
  Hammer,
  LayoutDashboard,
  Menu,
  Moon,
  Network,
  ScrollText,
  Settings,
  Siren,
  Sun,
  X,
} from 'lucide-react';
import React, { useEffect, useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useApi, useEventStream } from '../lib/api';
import { useApp } from '../lib/app-context';
import { cx, plural } from '../lib/format';
import CommandPalette from './CommandPalette';
import { LiveDot, useToast } from './ui';

export const NAV = [
  { to: '/', label: 'Command Center', icon: LayoutDashboard, key: 'h' },
  { to: '/copilot', label: 'Copilot', icon: Bot, key: 'c' },
  { to: '/disruptions', label: 'Disruptions', icon: Siren, key: 'd' },
  { to: '/forge', label: 'Forge', icon: Hammer, key: 'f', tag: 'Agent' },
  { to: '/models', label: 'TravelOps-LM', icon: BrainCircuit, key: 'm' },
  { to: '/graph', label: 'Knowledge Graph', icon: Network, key: 'g' },
  { to: '/audit', label: 'Audit Trail', icon: ScrollText, key: 'a' },
  { to: '/settings', label: 'Settings', icon: Settings, key: 's' },
];

function Logo({ compact }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <div className="relative grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-accent to-accent2 shadow-glow">
        <svg viewBox="0 0 24 24" className="h-5 w-5 text-white" fill="currentColor">
          <path d="M3 14.5 21 7.5l-4.5 11-3.5-3.5-4 3 1-4.5z" />
        </svg>
      </div>
      {!compact && (
        <div className="leading-tight">
          <div className="font-display text-[15px] font-semibold tracking-tight">TravelOps AI</div>
          <div className="text-[10.5px] text-faint">Autonomous travel operations</div>
        </div>
      )}
    </div>
  );
}

export default function Shell({ children }: { children: React.ReactNode }) {
  const { me, theme, toggleTheme, setPaletteOpen, pendingCount, setPendingCount } = useApp();
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem('travelops.sidebar') === '1';
    } catch {
      return false;
    }
  });
  const [mobileOpen, setMobileOpen] = useState(false);
  const loc = useLocation();
  const nav = useNavigate();
  const toast = useToast();
  const { data: dstats, reload: reloadStats } = useApi<any>('disruptions/stats', { poll: 20000 });
  const { data: forgeProps, reload: reloadProps } = useApi<any[]>('forge/proposals', { poll: 30000 });

  useEffect(() => {
    setPendingCount((dstats?.proposals_pending || 0) + (forgeProps?.length || 0));
  }, [dstats, forgeProps, setPendingCount]);

  const connected = useEventStream('/api/v1/activity/stream?replay=0', (e) => {
    if (e.channel === 'audit') return;
    if (e.type === 'disruption.detected') {
      const p = e.payload;
      if (p.severity === 'CRITICAL' || p.severity === 'HIGH')
        toast.push({ tone: p.severity === 'CRITICAL' ? 'bad' : 'warn', title: `${p.flight_number} ${p.event_type.toLowerCase().replace('_', ' ')} · ${p.severity}`, body: `${p.origin_city} → ${p.destination_city} · ${plural(p.impact?.passengers, 'traveler')} affected` });
      reloadStats();
    }
    if (e.type === 'disruption.proposed' || e.type === 'proposal.decided') reloadStats();
    if (e.type === 'proposal' || e.type === 'proposal.applied') reloadProps();
    if (e.type === 'run.done') toast.push({ tone: 'ok', title: 'Forge run finished', body: `${Object.keys(e.payload.metrics || {}).length} metrics measured · ${(e.payload.proposals || []).length} proposals` });
  });

  useEffect(() => {
    try {
      localStorage.setItem('travelops.sidebar', collapsed ? '1' : '0');
    } catch {
      /* ignore */
    }
  }, [collapsed]);

  // keyboard: ⌘K palette, g + key navigation
  useEffect(() => {
    let g = false;
    let gt: number | undefined;
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      const typing = tag === 'INPUT' || tag === 'TEXTAREA' || (e.target as HTMLElement)?.isContentEditable;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen(true);
        return;
      }
      if (typing) return;
      if (e.key === '/') {
        e.preventDefault();
        setPaletteOpen(true);
        return;
      }
      if (g) {
        const item = NAV.find((n) => n.key === e.key.toLowerCase());
        if (item) nav(item.to);
        g = false;
        return;
      }
      if (e.key.toLowerCase() === 'g') {
        g = true;
        gt = window.setTimeout(() => (g = false), 900);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      if (gt) window.clearTimeout(gt);
    };
  }, [nav, setPaletteOpen]);

  useEffect(() => setMobileOpen(false), [loc.pathname]);

  const initials = (me?.user.full_name || 'Ops').split(' ').map((p) => p[0]).slice(0, 2).join('');

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className={cx('flex h-16 items-center px-4', collapsed && 'justify-center px-0')}>
        <Logo compact={collapsed} />
      </div>
      <nav className="flex-1 space-y-0.5 px-3 py-2">
        {NAV.map((n) => {
          const Icon = n.icon;
          const badge = n.to === '/disruptions' ? dstats?.active : n.to === '/forge' ? forgeProps?.length : undefined;
          return (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.to === '/'}
              title={collapsed ? n.label : undefined}
              className={({ isActive }) =>
                cx('group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition', isActive ? 'bg-raised text-ink' : 'text-muted hover:bg-raised/60 hover:text-ink', collapsed && 'justify-center px-0')
              }
            >
              {({ isActive }) => (
                <>
                  {isActive && <motion.span layoutId="nav-active" className="absolute left-0 top-2 bottom-2 w-[3px] rounded-r-full bg-gradient-to-b from-accent to-accent2" />}
                  <Icon className={cx('h-[18px] w-[18px] shrink-0', isActive && 'text-accent')} />
                  {!collapsed && <span className="flex-1 truncate">{n.label}</span>}
                  {!collapsed && n.tag && <span className="rounded-md bg-accent/15 px-1.5 py-0.5 text-[10px] font-semibold text-accent">{n.tag}</span>}
                  {!!badge && (
                    <span className={cx('rounded-full bg-bad/90 px-1.5 text-[10px] font-semibold tabular-nums text-white', collapsed && 'absolute right-1.5 top-1.5')}>{badge}</span>
                  )}
                </>
              )}
            </NavLink>
          );
        })}
      </nav>
      <div className="space-y-2 p-3">
        {!collapsed && (
          <div className="card-raised p-3">
            <div className="flex items-center gap-2 text-xs">
              <LiveDot on={connected} />
              <span className="text-muted">{connected ? 'Live — streaming ops events' : 'Reconnecting…'}</span>
            </div>
            <div className="mt-2 text-[11px] text-faint">
              {me ? (
                <>
                  {me.org.name} · <span className="text-accent">{me.org.plan_name}</span>
                </>
              ) : (
                '—'
              )}
            </div>
          </div>
        )}
        <button onClick={() => setCollapsed((c) => !c)} className="btn-ghost hidden w-full lg:flex" title={collapsed ? 'Expand' : 'Collapse'}>
          {collapsed ? <ChevronsRight className="h-4 w-4" /> : <ChevronsLeft className="h-4 w-4" />}
          {!collapsed && <span className="text-xs">Collapse</span>}
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex h-full">
      <aside className={cx('hidden shrink-0 border-r border-line/70 bg-surface/60 backdrop-blur transition-[width] duration-300 lg:block', collapsed ? 'w-[76px]' : 'w-[248px]')}>{sidebar}</aside>

      <AnimatePresence>
        {mobileOpen && (
          <>
            <motion.div className="fixed inset-0 z-40 bg-black/50 lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setMobileOpen(false)} />
            <motion.aside className="fixed inset-y-0 left-0 z-50 w-[264px] border-r border-line bg-surface lg:hidden" initial={{ x: -280 }} animate={{ x: 0 }} exit={{ x: -280 }} transition={{ type: 'spring', stiffness: 400, damping: 40 }}>
              <button className="btn-ghost absolute right-2 top-3 h-9 w-9 p-0" onClick={() => setMobileOpen(false)}>
                <X className="h-4 w-4" />
              </button>
              {sidebar}
            </motion.aside>
          </>
        )}
      </AnimatePresence>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-line/70 bg-bg/75 px-4 backdrop-blur-xl md:px-6">
          <button className="btn-ghost h-9 w-9 p-0 lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Menu">
            <Menu className="h-5 w-5" />
          </button>
          <button onClick={() => setPaletteOpen(true)} className="group flex h-10 min-w-0 flex-1 items-center gap-3 rounded-xl border border-line bg-surface px-3 text-left text-sm text-faint transition hover:border-accent/50 md:max-w-md">
            <Command className="h-4 w-4" />
            <span className="flex-1 truncate">Ask anything, jump anywhere…</span>
            <span className="hidden items-center gap-1 sm:flex">
              <span className="kbd">Ctrl</span>
              <span className="kbd">K</span>
            </span>
          </button>
          <div className="ml-auto flex shrink-0 items-center gap-0.5 sm:gap-1.5">
            <button onClick={() => nav('/disruptions')} className="btn-ghost relative h-10 w-10 p-0" title="Items awaiting your approval">
              <Bell className="h-[18px] w-[18px]" />
              {pendingCount > 0 && <span className="absolute right-1.5 top-1.5 grid h-4 min-w-[16px] place-items-center rounded-full bg-bad px-1 text-[9px] font-bold text-white">{pendingCount > 99 ? '99+' : pendingCount}</span>}
            </button>
            <button onClick={toggleTheme} className="btn-ghost h-10 w-10 p-0" title="Toggle theme">
              {theme === 'dark' ? <Sun className="h-[18px] w-[18px]" /> : <Moon className="h-[18px] w-[18px]" />}
            </button>
            <button onClick={() => nav('/settings')} className="ml-1 flex items-center gap-2 rounded-xl p-1 pr-2 transition hover:bg-raised" title="Account">
              <span className="grid h-8 w-8 place-items-center rounded-lg bg-gradient-to-br from-accent/80 to-accent2/80 text-xs font-semibold text-white">{initials}</span>
              <span className="hidden text-left leading-tight md:block">
                <span className="block text-[13px] font-medium">{me?.user.full_name || 'Operator'}</span>
                <span className="block text-[11px] text-faint">{me?.user.role?.toLowerCase()}</span>
              </span>
            </button>
          </div>
        </header>
        <main className="min-w-0 flex-1 overflow-y-auto">
          <div key={loc.pathname} className="page-enter mx-auto w-full max-w-[1480px] px-4 py-6 md:px-6 md:py-8">
            {children}
          </div>
        </main>
      </div>
      <CommandPalette />
    </div>
  );
}
