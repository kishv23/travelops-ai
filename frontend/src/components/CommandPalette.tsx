import { AnimatePresence, motion } from 'framer-motion';
import { ArrowRight, Bot, CloudLightning, Hammer, Mic, Moon, Search, Sparkles } from 'lucide-react';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../lib/api';
import { useApp } from '../lib/app-context';
import { useVoice } from '../lib/voice';
import { cx } from '../lib/format';
import { NAV } from './Shell';
import { useToast } from './ui';

type Item = { id: string; label: string; hint?: string; group: string; icon: React.ReactNode; run: () => void | Promise<void>; keywords?: string };

export default function CommandPalette() {
  const { paletteOpen: open, setPaletteOpen: setOpen, toggleTheme } = useApp();
  const [q, setQ] = useState('');
  const [idx, setIdx] = useState(0);
  const nav = useNavigate();
  const toast = useToast();
  const voice = useVoice();
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setQ('');
      setIdx(0);
      window.setTimeout(() => inputRef.current?.focus(), 30);
    }
  }, [open]);

  const items: Item[] = useMemo(() => {
    const close = () => setOpen(false);
    const base: Item[] = [
      ...NAV.map((n) => ({ id: `nav-${n.to}`, label: `Go to ${n.label}`, hint: `G then ${n.key.toUpperCase()}`, group: 'Navigate', icon: <n.icon className="h-4 w-4" />, run: () => (nav(n.to), close()) })),
      ...[
        ['storm_dxb', 'Simulate sandstorm over Dubai'],
        ['strike_lhr', 'Simulate Heathrow ground-staff strike'],
        ['fog_del', 'Simulate dense fog in Delhi'],
        ['crew_ai', 'Simulate Air India crew shortage'],
      ].map(([id, label]) => ({
        id: `sim-${id}`,
        label,
        group: 'Disruption drills',
        keywords: 'simulate disruption drill scenario',
        icon: <CloudLightning className="h-4 w-4" />,
        run: async () => {
          close();
          try {
            const r = await api<any[]>('disruptions/simulate', { method: 'POST', json: { scenario: id, count: 3 } });
            toast.push({ tone: 'warn', title: `${r.length} disruptions injected`, body: 'Copilot is triaging and drafting rebookings now.' });
            nav('/disruptions');
          } catch (e: any) {
            toast.push({ tone: 'bad', title: 'Simulation failed', body: e.message });
          }
        },
      })),
      ...[
        ['Run the full AI lifecycle and tell me what to improve', 'Full AI lifecycle'],
        ['Platform health check', 'Health check'],
        ['Retrain the ranking model and compare it to production', 'Retrain ranker'],
        ['Check fare drift and latency', 'Drift & latency watch'],
      ].map(([goal, label]) => ({
        id: `forge-${label}`,
        label: `Forge: ${label}`,
        group: 'Forge agent',
        keywords: 'forge agent run engineer retrain evaluate',
        icon: <Hammer className="h-4 w-4" />,
        run: async () => {
          close();
          try {
            const r = await api<any>('forge/runs', { method: 'POST', json: { goal } });
            nav(`/forge?run=${r.id}`);
          } catch (e: any) {
            toast.push({ tone: 'bad', title: 'Could not start Forge', body: e.message });
          }
        },
      })),
      { id: 'voice', label: 'Talk to Forge (voice)', hint: 'V', group: 'Forge agent', keywords: 'voice speak talk microphone mic', icon: <Mic className="h-4 w-4" />, run: () => (close(), voice.setDockOpen(true), voice.listen()) },
      { id: 'theme', label: 'Toggle light / dark theme', group: 'Preferences', icon: <Moon className="h-4 w-4" />, run: () => (toggleTheme(), close()) },
    ];
    return base;
  }, [nav, setOpen, toast, toggleTheme, voice]);

  const filtered = useMemo(() => {
    const s = q.trim().toLowerCase();
    const list = s ? items.filter((i) => `${i.label} ${i.group} ${i.keywords || ''}`.toLowerCase().includes(s)) : items;
    const ask: Item[] = s.length > 2 ? [{ id: 'ask', label: `Ask Copilot: “${q.trim()}”`, group: 'Copilot', icon: <Bot className="h-4 w-4" />, run: () => (nav(`/copilot?q=${encodeURIComponent(q.trim())}`), setOpen(false)) }] : [];
    return [...ask, ...list];
  }, [q, items, nav, setOpen]);

  useEffect(() => setIdx(0), [q]);

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setIdx((i) => Math.min(filtered.length - 1, i + 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setIdx((i) => Math.max(0, i - 1));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      filtered[idx]?.run();
    } else if (e.key === 'Escape') setOpen(false);
  };

  let lastGroup = '';
  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-[80] flex items-start justify-center p-4 pt-[12vh]">
          <motion.div className="absolute inset-0 bg-black/55 backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setOpen(false)} />
          <motion.div initial={{ opacity: 0, y: -8, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -8, scale: 0.98 }} transition={{ duration: 0.16 }} className="relative w-full max-w-xl overflow-hidden rounded-2xl border border-line bg-surface shadow-2xl">
            <div className="flex items-center gap-3 border-b border-line px-4">
              <Search className="h-4 w-4 text-faint" />
              <input ref={inputRef} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} placeholder="Ask the copilot, run an agent, simulate a disruption…" className="h-14 flex-1 bg-transparent text-[15px] outline-none placeholder:text-faint" />
              <span className="kbd">Esc</span>
            </div>
            <div className="max-h-[55vh] overflow-y-auto p-2">
              {filtered.length === 0 && <div className="px-3 py-8 text-center text-sm text-muted">No matches. Type a question to ask the Copilot.</div>}
              {filtered.map((it, i) => {
                const header = it.group !== lastGroup ? it.group : null;
                lastGroup = it.group;
                return (
                  <React.Fragment key={it.id}>
                    {header && <div className="px-3 pb-1 pt-3 text-[10.5px] font-semibold uppercase tracking-wider text-faint">{header}</div>}
                    <button onMouseEnter={() => setIdx(i)} onClick={() => it.run()} className={cx('flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm transition', i === idx ? 'bg-raised text-ink' : 'text-muted')}>
                      <span className={cx('grid h-8 w-8 place-items-center rounded-lg', i === idx ? 'bg-accent/15 text-accent' : 'bg-raised')}>{it.icon}</span>
                      <span className="flex-1 truncate">{it.label}</span>
                      {it.hint && <span className="text-[11px] text-faint">{it.hint}</span>}
                      {i === idx && <ArrowRight className="h-4 w-4 text-accent" />}
                    </button>
                  </React.Fragment>
                );
              })}
            </div>
            <div className="flex items-center gap-4 border-t border-line px-4 py-2.5 text-[11px] text-faint">
              <span className="flex items-center gap-1">
                <Sparkles className="h-3 w-3 text-accent" /> Understood by TravelOps-LM
              </span>
              <span className="ml-auto flex items-center gap-1">
                <span className="kbd">↑</span>
                <span className="kbd">↓</span> navigate <span className="kbd ml-2">↵</span> run
              </span>
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}
