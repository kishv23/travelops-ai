import type React from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Bot, Hammer, Siren, Sparkles } from 'lucide-react';
import { useEffect, useState } from 'react';
import { BrowserRouter, Route, Routes } from 'react-router-dom';
import { ErrorBoundary } from './components/ErrorBoundary';
import Shell from './components/Shell';
import { VoiceDock } from './components/VoiceConsole';
import { VoiceProvider } from './lib/voice';
import { ToastProvider } from './components/ui';
import { AppProvider, useApp } from './lib/app-context';
import Audit from './pages/Audit';
import CommandCenter from './pages/CommandCenter';
import Copilot from './pages/Copilot';
import Disruptions from './pages/Disruptions';
import Forge from './pages/Forge';
import GraphPage from './pages/Graph';
import Login from './pages/Login';
import Models from './pages/Models';
import Settings from './pages/Settings';

function Welcome() {
  const { me } = useApp();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    try {
      if (!localStorage.getItem('travelops.welcomed')) setOpen(true);
    } catch {
      /* ignore */
    }
  }, []);
  const close = () => {
    setOpen(false);
    try {
      localStorage.setItem('travelops.welcomed', '1');
    } catch {
      /* ignore */
    }
  };
  const first = (me?.user.full_name || '').split(' ')[0];
  const items = [
    { icon: <Bot className="h-5 w-5" />, t: 'A copilot that knows travel', b: 'Search, fare rules with citations, rebooking — powered by our own TravelOps-LM.' },
    { icon: <Siren className="h-5 w-5" />, t: 'Disruptions, handled', b: 'Delays and cancellations are triaged and rebooked in seconds. You just approve.' },
    { icon: <Hammer className="h-5 w-5" />, t: 'Forge, your AI engineer', b: 'Retrains, re-indexes and evaluates the AI stack — and asks before it ships.' },
  ];
  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-[90] grid place-items-center p-4">
          <motion.div className="absolute inset-0 bg-black/60 backdrop-blur-md" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />
          <motion.div initial={{ opacity: 0, y: 20, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, scale: 0.96 }} transition={{ type: 'spring', stiffness: 260, damping: 24 }} className="aurora relative w-full max-w-2xl overflow-hidden rounded-3xl border border-line bg-surface p-8 shadow-2xl">
            <motion.div initial={{ rotate: -20, scale: 0.6 }} animate={{ rotate: 0, scale: 1 }} transition={{ delay: 0.15, type: 'spring' }} className="mb-5 grid h-14 w-14 place-items-center rounded-2xl bg-gradient-to-br from-accent to-accent2 text-white shadow-glow">
              <Sparkles className="h-7 w-7" />
            </motion.div>
            <h2 className="font-display text-3xl font-semibold tracking-tight">
              Welcome{first ? `, ${first}` : ''}. <span className="gradient-text">Your operations just got a co-pilot.</span>
            </h2>
            <p className="mt-2 text-muted">TravelOps AI watches your network around the clock, fixes what breaks, and keeps improving itself — while you stay in control of every decision that matters.</p>
            <div className="mt-6 grid gap-3 md:grid-cols-3">
              {items.map((it, i) => (
                <motion.div key={it.t} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.25 + i * 0.08 }} className="card-raised p-4">
                  <div className="mb-2 text-accent">{it.icon}</div>
                  <div className="text-sm font-semibold">{it.t}</div>
                  <div className="mt-1 text-xs text-muted">{it.b}</div>
                </motion.div>
              ))}
            </div>
            <div className="mt-7 flex flex-wrap items-center justify-between gap-3">
              <span className="text-xs text-faint">
                Tip: press <span className="kbd">Ctrl</span> <span className="kbd">K</span> anywhere to ask or act.
              </span>
              <button className="btn-primary px-5" onClick={close}>
                Take me to the command center
              </button>
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}

function Gate({ children }: { children: React.ReactNode }) {
  const { me, authRequired, ready } = useApp();
  if (!ready) return <div className="grid h-full place-items-center"><span className="skeleton h-10 w-10 rounded-full" /></div>;
  if (authRequired && !me) return <Login />;
  return <>{children}</>;
}

export default function App() {
  return (
    <ErrorBoundary>
      <AppProvider>
        <ToastProvider>
          <Gate>
          <BrowserRouter>
            <VoiceProvider>
            <Shell>
              <Routes>
                <Route path="/" element={<CommandCenter />} />
                <Route path="/copilot" element={<Copilot />} />
                <Route path="/disruptions" element={<Disruptions />} />
                <Route path="/forge" element={<Forge />} />
                <Route path="/models" element={<Models />} />
                <Route path="/graph" element={<GraphPage />} />
                <Route path="/audit" element={<Audit />} />
                <Route path="/settings" element={<Settings />} />
                <Route path="*" element={<CommandCenter />} />
              </Routes>
            </Shell>
            <VoiceDock />
            <Welcome />
            </VoiceProvider>
          </BrowserRouter>
          </Gate>
        </ToastProvider>
      </AppProvider>
    </ErrorBoundary>
  );
}
