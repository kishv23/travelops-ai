import { motion } from 'framer-motion';
import { Building2, Check, Copy, CreditCard, KeyRound, LogIn, LogOut, Plus, Trash2, UserPlus, Users } from 'lucide-react';
import { useState } from 'react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Badge, Empty, PageHeader, SectionTitle, Skeleton, Tabs, useToast } from '../components/ui';
import { api, setToken, useApi } from '../lib/api';
import { useApp } from '../lib/app-context';
import { ago, cx, num } from '../lib/format';

function OrgTab() {
  const { me, refreshMe } = useApp();
  const toast = useToast();
  const { data: org, reload } = useApi<any>('orgs/current');
  const [name, setName] = useState<string | null>(null);
  const save = async () => {
    try {
      await api('orgs/current', { method: 'PATCH', json: { name } });
      toast.push({ tone: 'ok', title: 'Organisation updated' });
      setName(null);
      reload();
      refreshMe();
    } catch (e: any) {
      toast.push({ tone: 'bad', title: 'Update failed', body: e.message });
    }
  };
  if (!org) return <Skeleton className="h-48 w-full" />;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="card p-5">
        <SectionTitle icon={<Building2 className="h-4 w-4" />}>Organisation</SectionTitle>
        <label className="label">Name</label>
        <input className="input mt-1" value={name ?? org.name} onChange={(e) => setName(e.target.value)} />
        <div className="mt-3 grid grid-cols-2 gap-3 text-sm">
          <div>
            <div className="label">Workspace slug</div>
            <div className="mt-1 font-mono">{org.slug}</div>
          </div>
          <div>
            <div className="label">Created</div>
            <div className="mt-1">{new Date(org.created_at).toLocaleDateString()}</div>
          </div>
          <div>
            <div className="label">Members</div>
            <div className="mt-1">{org.members}</div>
          </div>
          <div>
            <div className="label">Active API keys</div>
            <div className="mt-1">{org.api_keys}</div>
          </div>
        </div>
        <div className="mt-4 flex justify-end">
          <button className="btn-primary" disabled={name === null || !name.trim()} onClick={save}>
            Save changes
          </button>
        </div>
      </div>
      <AccountCard />
      <div className="text-xs text-faint lg:col-span-2">Signed in via {me?.auth_method === 'demo' ? 'demo mode (no login required — set AUTH_REQUIRED=true to enforce)' : me?.auth_method}.</div>
    </div>
  );
}

function AccountCard() {
  const { me, refreshMe, logout } = useApp();
  const toast = useToast();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [f, setF] = useState({ email: '', password: '', full_name: '', org_name: '' });
  const submit = async () => {
    try {
      const r = await api<any>(`auth/${mode}`, { method: 'POST', json: mode === 'login' ? { email: f.email, password: f.password } : f });
      setToken(r.token);
      await refreshMe();
      toast.push({ tone: 'ok', title: mode === 'login' ? 'Signed in' : 'Workspace created', body: r.org?.name });
    } catch (e: any) {
      toast.push({ tone: 'bad', title: 'Authentication failed', body: e.message });
    }
  };
  return (
    <div className="card p-5">
      <SectionTitle icon={<LogIn className="h-4 w-4" />}>Account</SectionTitle>
      {me && me.auth_method !== 'demo' ? (
        <div>
          <div className="text-sm">
            Signed in as <b>{me.user.email}</b> · {me.user.role.toLowerCase()}
          </div>
          <button className="btn-outline mt-4" onClick={logout}>
            <LogOut className="h-4 w-4" /> Sign out (back to demo)
          </button>
        </div>
      ) : (
        <div>
          <Tabs value={mode} onChange={setMode} items={[{ id: 'login', label: 'Sign in' }, { id: 'register', label: 'Create workspace' }]} />
          <div className="mt-3 space-y-2">
            {mode === 'register' && (
              <>
                <input className="input" placeholder="Company name" value={f.org_name} onChange={(e) => setF({ ...f, org_name: e.target.value })} />
                <input className="input" placeholder="Your full name" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
              </>
            )}
            <input className="input" placeholder="Work email" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
            <input className="input" placeholder="Password (min 8 chars)" type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} onKeyDown={(e) => e.key === 'Enter' && submit()} />
            <button className="btn-primary w-full" onClick={submit}>
              {mode === 'login' ? 'Sign in' : 'Create workspace'}
            </button>
            {mode === 'login' && <div className="text-center text-[11px] text-faint">Demo account: ops@skyline.demo / demo1234</div>}
          </div>
        </div>
      )}
    </div>
  );
}

function TeamTab() {
  const toast = useToast();
  const { data: members, reload } = useApi<any[]>('orgs/current/members');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState('OPERATOR');
  const invite = async () => {
    try {
      await api('orgs/current/members', { method: 'POST', json: { email, role } });
      toast.push({ tone: 'ok', title: 'Invitation sent', body: email });
      setEmail('');
      reload();
    } catch (e: any) {
      toast.push({ tone: 'bad', title: 'Invite failed', body: e.message });
    }
  };
  return (
    <div className="card p-5">
      <SectionTitle icon={<Users className="h-4 w-4" />}>Team</SectionTitle>
      <div className="mb-4 flex flex-col gap-2 md:flex-row">
        <input className="input flex-1" placeholder="colleague@company.com" value={email} onChange={(e) => setEmail(e.target.value)} />
        <select className="input md:w-40" value={role} onChange={(e) => setRole(e.target.value)}>
          <option value="ADMIN">Admin</option>
          <option value="OPERATOR">Operator</option>
          <option value="VIEWER">Viewer</option>
        </select>
        <button className="btn-primary" disabled={!email.includes('@')} onClick={invite}>
          <UserPlus className="h-4 w-4" /> Invite
        </button>
      </div>
      <ul className="divide-y divide-line/60">
        {(members || []).map((m) => (
          <li key={m.id} className="flex items-center gap-3 py-2.5">
            <span className="grid h-8 w-8 place-items-center rounded-lg bg-raised text-xs font-semibold">{m.full_name.split(' ').map((x: string) => x[0]).slice(0, 2).join('')}</span>
            <div className="min-w-0 flex-1">
              <div className="text-sm font-medium">{m.full_name}</div>
              <div className="truncate text-xs text-muted">{m.email}</div>
            </div>
            <Badge tone={m.role === 'OWNER' ? 'accent' : 'neutral'}>{m.role.toLowerCase()}</Badge>
          </li>
        ))}
        {!members && <Skeleton className="h-24 w-full" />}
      </ul>
    </div>
  );
}

function KeysTab() {
  const toast = useToast();
  const { data: keys, reload } = useApi<any[]>('orgs/current/api-keys');
  const [name, setName] = useState('');
  const [fresh, setFresh] = useState<any>(null);
  const [copied, setCopied] = useState(false);
  const create = async () => {
    try {
      const k = await api<any>('orgs/current/api-keys', { method: 'POST', json: { name } });
      setFresh(k);
      setName('');
      reload();
    } catch (e: any) {
      toast.push({ tone: 'bad', title: 'Could not create key', body: e.message });
    }
  };
  const revoke = async (id: string) => {
    await api(`orgs/current/api-keys/${id}`, { method: 'DELETE' });
    toast.push({ tone: 'info', title: 'Key revoked' });
    reload();
  };
  return (
    <div className="space-y-4">
      <div className="card p-5">
        <SectionTitle icon={<KeyRound className="h-4 w-4" />}>API keys</SectionTitle>
        <p className="mb-3 text-sm text-muted">Use keys to call TravelOps AI from your booking engine, mid-office or ops tooling. Send them as the <code className="font-mono text-accent2">X-API-Key</code> header.</p>
        <div className="flex gap-2">
          <input className="input flex-1" placeholder="Key name, e.g. booking-engine-prod" value={name} onChange={(e) => setName(e.target.value)} />
          <button className="btn-primary" disabled={name.trim().length < 2} onClick={create}>
            <Plus className="h-4 w-4" /> Create key
          </button>
        </div>
        {fresh && (
          <motion.div className="enter mt-3 rounded-xl border border-ok/40 bg-ok/5 p-3">
            <div className="text-xs font-semibold text-ok">Copy this key now — it won't be shown again.</div>
            <div className="mt-2 flex items-center gap-2">
              <code className="flex-1 truncate rounded-lg bg-bg px-2 py-1.5 font-mono text-xs">{fresh.key}</code>
              <button
                className="btn-outline h-8 px-2 text-xs"
                onClick={() => {
                  navigator.clipboard?.writeText(fresh.key);
                  setCopied(true);
                  window.setTimeout(() => setCopied(false), 1500);
                }}
              >
                {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              </button>
            </div>
          </motion.div>
        )}
      </div>
      <div className="card overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-raised/60 text-left text-xs text-muted">
            <tr>
              <th className="px-4 py-2.5 font-medium">Name</th>
              <th className="px-4 py-2.5 font-medium">Key</th>
              <th className="hidden px-4 py-2.5 font-medium md:table-cell">Scopes</th>
              <th className="px-4 py-2.5 font-medium">Last used</th>
              <th className="px-4 py-2.5" />
            </tr>
          </thead>
          <tbody>
            {(keys || []).map((k) => (
              <tr key={k.id} className={cx('border-t border-line/60', k.revoked && 'opacity-50')}>
                <td className="px-4 py-2.5">{k.name}</td>
                <td className="px-4 py-2.5 font-mono text-xs">{k.prefix}••••</td>
                <td className="hidden px-4 py-2.5 md:table-cell">
                  <div className="flex flex-wrap gap-1">
                    {k.scopes.map((s: string) => (
                      <Badge key={s}>{s}</Badge>
                    ))}
                  </div>
                </td>
                <td className="px-4 py-2.5 text-xs text-muted">{k.revoked ? 'revoked' : k.last_used_at ? ago(k.last_used_at) : 'never'}</td>
                <td className="px-4 py-2.5 text-right">
                  {!k.revoked && (
                    <button className="btn-ghost h-8 w-8 p-0 text-bad" title="Revoke" onClick={() => revoke(k.id)}>
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {keys && !keys.length && (
          <div className="p-6">
            <Empty icon={<KeyRound className="h-5 w-5" />} title="No API keys yet" />
          </div>
        )}
      </div>
    </div>
  );
}

function PlanTab() {
  const toast = useToast();
  const { refreshMe } = useApp();
  const { data: plans } = useApi<any>('plans');
  const { data: usage, reload } = useApi<any>('usage?days=14');
  const change = async (plan: string) => {
    try {
      await api('orgs/current/plan', { method: 'POST', json: { plan } });
      toast.push({ tone: 'ok', title: `You're on ${plans.plans[plan].name}` });
      reload();
      refreshMe();
    } catch (e: any) {
      toast.push({ tone: 'bad', title: 'Plan change failed', body: e.message });
    }
  };
  const series = (usage?.series || []).map((d: any) => ({ day: d.day.slice(5), api: d.api_requests || 0, copilot: d.agent_calls || 0, disruptions: d.disruptions || 0 }));
  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-3">
        {plans &&
          Object.entries(plans.plans).map(([id, p]: any) => {
            const current = usage?.plan === id;
            return (
              <div key={id} className={cx('card relative flex flex-col p-5', current && 'border-accent/60 shadow-glow')}>
                {id === 'pro' && <div className="absolute -top-2.5 left-5 rounded-full bg-gradient-to-r from-accent to-accent2 px-2.5 py-0.5 text-[10px] font-semibold text-white">MOST POPULAR</div>}
                <div className="font-display text-lg font-semibold">{p.name}</div>
                <div className="text-xs text-muted">{p.tagline}</div>
                <div className="mt-3 font-display text-3xl font-semibold">
                  {p.price_monthly_usd === null ? 'Custom' : p.price_monthly_usd === 0 ? 'Free' : `$${p.price_monthly_usd.toLocaleString()}`}
                  {!!p.price_monthly_usd && <span className="text-sm font-normal text-muted">/mo</span>}
                </div>
                <ul className="mt-4 flex-1 space-y-1.5 text-sm">
                  {p.features.map((f: string) => (
                    <li key={f} className="flex gap-2 text-muted">
                      <Check className="mt-0.5 h-4 w-4 shrink-0 text-ok" /> {f}
                    </li>
                  ))}
                </ul>
                <button className={cx('mt-5', current ? 'btn-outline' : 'btn-primary')} disabled={current} onClick={() => change(id)}>
                  {current ? 'Current plan' : id === 'enterprise' ? 'Talk to us' : `Switch to ${p.name}`}
                </button>
              </div>
            );
          })}
      </div>
      <div className="grid gap-4 xl:grid-cols-3">
        <div className="card p-5 xl:col-span-2">
          <SectionTitle icon={<CreditCard className="h-4 w-4" />}>Usage — last 14 days</SectionTitle>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={series} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                <CartesianGrid stroke="rgb(var(--line))" strokeDasharray="3 6" vertical={false} />
                <XAxis dataKey="day" tick={{ fill: 'rgb(var(--faint))', fontSize: 11 }} tickLine={false} axisLine={false} />
                <YAxis tick={{ fill: 'rgb(var(--faint))', fontSize: 11 }} tickLine={false} axisLine={false} />
                <Tooltip cursor={{ fill: 'rgb(var(--raised))' }} contentStyle={{ background: 'rgb(var(--surface))', border: '1px solid rgb(var(--line))', borderRadius: 12, fontSize: 12 }} />
                <Bar dataKey="api" name="API requests" stackId="a" fill="rgb(124 108 255)" radius={[0, 0, 0, 0]} />
                <Bar dataKey="copilot" name="Copilot" stackId="a" fill="rgb(34 211 238)" />
                <Bar dataKey="disruptions" name="Disruptions" stackId="a" fill="rgb(251 191 36)" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="card p-5">
          <SectionTitle>Plan limits</SectionTitle>
          <ul className="space-y-3">
            {(usage?.metrics || []).map((m: any) => (
              <li key={m.metric}>
                <div className="flex justify-between text-xs">
                  <span className="text-muted">{m.label}</span>
                  <span className="tabular-nums">
                    {num(m.used)} / {m.limit ? num(m.limit) : '∞'}
                  </span>
                </div>
                <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-line/60">
                  <div className={cx('h-full rounded-full', (m.pct || 0) > 80 ? 'bg-bad' : 'bg-gradient-to-r from-accent to-accent2')} style={{ width: `${Math.max(2, Math.min(100, m.pct || 0))}%` }} />
                </div>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

export default function Settings() {
  const [tab, setTab] = useState<'org' | 'team' | 'keys' | 'plan'>('org');
  return (
    <div>
      <PageHeader title="Settings" subtitle="Workspace, team, API access, and your subscription." />
      <div className="mb-5">
        <Tabs
          value={tab}
          onChange={setTab}
          items={[
            { id: 'org', label: 'Workspace' },
            { id: 'team', label: 'Team' },
            { id: 'keys', label: 'API keys' },
            { id: 'plan', label: 'Plan & usage' },
          ]}
        />
      </div>
      {tab === 'org' && <OrgTab />}
      {tab === 'team' && <TeamTab />}
      {tab === 'keys' && <KeysTab />}
      {tab === 'plan' && <PlanTab />}
    </div>
  );
}
