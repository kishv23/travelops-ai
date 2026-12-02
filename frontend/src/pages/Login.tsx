import { ArrowRight, Loader2, Lock } from 'lucide-react';
import { useState } from 'react';
import { api, setToken } from '../lib/api';
import { useApp } from '../lib/app-context';

export default function Login() {
  const { refreshMe } = useApp();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      const r = await api<any>('auth/login', { method: 'POST', json: { email, password } });
      setToken(r.token);
      await refreshMe();
    } catch (e: any) {
      setErr(e.message || 'Sign in failed');
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="aurora grid min-h-full place-items-center p-4">
      <div className="enter w-full max-w-sm rounded-3xl border border-line bg-surface p-7 shadow-2xl">
        <div className="mb-6 flex items-center gap-3">
          <div className="grid h-11 w-11 place-items-center rounded-2xl bg-gradient-to-br from-accent to-accent2 shadow-glow">
            <svg viewBox="0 0 24 24" className="h-5 w-5 text-white" fill="currentColor"><path d="M3 14.5 21 7.5l-4.5 11-3.5-3.5-4 3 1-4.5z" /></svg>
          </div>
          <div>
            <div className="font-display text-lg font-semibold">TravelOps AI</div>
            <div className="text-xs text-faint">Autonomous travel operations</div>
          </div>
        </div>
        <h1 className="font-display text-2xl font-semibold tracking-tight">Welcome back</h1>
        <p className="mt-1 text-sm text-muted">Sign in to your operations workspace.</p>
        <div className="mt-5 space-y-2.5">
          <input className="input" type="email" autoComplete="username" placeholder="Work email" value={email} onChange={(e) => setEmail(e.target.value)} />
          <input className="input" type="password" autoComplete="current-password" placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && submit()} />
          {err && <div className="rounded-lg bg-bad/10 px-3 py-2 text-xs text-bad">{err}</div>}
          <button className="btn-primary h-11 w-full" disabled={busy || !email || !password} onClick={submit}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowRight className="h-4 w-4" />} Sign in
          </button>
        </div>
        <div className="mt-5 flex items-center justify-center gap-1.5 text-[11px] text-faint">
          <Lock className="h-3 w-3" /> Encrypted connection · access is logged
        </div>
      </div>
    </div>
  );
}
