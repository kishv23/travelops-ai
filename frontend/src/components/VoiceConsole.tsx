import { Mic, MicOff, Send, Settings2, Square, Trash2, Volume2, VolumeX, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { useLocation } from 'react-router-dom';
import { cx } from '../lib/format';
import { useVoice } from '../lib/voice';
import { Badge } from './ui';
import VoiceOrb from './VoiceOrb';

const CHIPS = ['Run the full lifecycle', "How's it going?", 'How did the last run go?', 'What do you recommend?', 'Any disruptions?', 'Run a sandstorm drill', 'How good is the model?'];

const STATUS_TEXT = {
  idle: 'Tap the mic or press V',
  listening: 'Listening…',
  thinking: 'Thinking…',
  speaking: 'Speaking — tap to interrupt',
};

function Toggle({ on, onChange, label }: { on: boolean; onChange: (b: boolean) => void; label: string }) {
  return (
    <button onClick={() => onChange(!on)} className="flex items-center gap-2 text-xs text-muted hover:text-ink" aria-pressed={on}>
      <span className={cx('relative h-4 w-7 rounded-full transition', on ? 'bg-accent' : 'bg-line')}>
        <span className={cx('absolute top-0.5 h-3 w-3 rounded-full bg-white transition-all', on ? 'left-3.5' : 'left-0.5')} />
      </span>
      {label}
    </button>
  );
}

export default function VoiceConsole({ variant = 'panel', onClose }: { variant?: 'panel' | 'dock'; onClose?: () => void }) {
  const v = useVoice();
  const [text, setText] = useState('');
  const [showSettings, setShowSettings] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  const dock = variant === 'dock';

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' });
  }, [v.turns, v.interim, v.status]);

  const micAction = () => {
    if (v.status === 'speaking') v.silence();
    else v.toggle();
  };
  const turns = dock ? v.turns.slice(-6) : v.turns;

  return (
    <div className={cx('flex flex-col', dock ? 'h-full' : '')}>
      <div className={cx('flex items-center gap-4', dock ? 'px-4 pt-4' : 'flex-col md:flex-row md:items-center')}>
        <button onClick={micAction} className="relative shrink-0 rounded-full outline-none focus-visible:ring-4 focus-visible:ring-accent/30" aria-label={v.status === 'listening' ? 'Stop listening' : 'Talk to Forge'}>
          <VoiceOrb status={v.status} level={v.level} size={dock ? 96 : 168} />
          <span className="absolute inset-0 grid place-items-center text-white drop-shadow">
            {v.status === 'listening' ? <Square className="h-5 w-5 fill-current" /> : v.status === 'speaking' ? <VolumeX className="h-5 w-5" /> : <Mic className={dock ? 'h-6 w-6' : 'h-8 w-8'} />}
          </span>
        </button>
        <div className={cx('min-w-0 flex-1', !dock && 'text-center md:text-left')}>
          <div className="flex flex-wrap items-center gap-2" style={{ justifyContent: dock ? undefined : 'inherit' }}>
            <span className="font-display text-lg font-semibold">{v.persona?.name || 'Forge'}</span>
            <Badge tone={v.engine === 'piper' ? 'ok' : 'accent'}>{v.engine === 'piper' ? 'on-prem neural voice' : 'device voice'}</Badge>
            {!v.supported.recognition && <Badge tone="warn">typing only in this browser</Badge>}
          </div>
          <div className={cx('mt-1 text-sm', v.status === 'listening' ? 'text-accent2' : 'text-muted')}>{STATUS_TEXT[v.status]}</div>
          {!dock && <p className="mt-2 max-w-xl text-sm text-muted">Talk to your AI engineer. Ask it to run the lifecycle, explain results, apply improvements, or check the network — it narrates runs as they happen and always asks before changing anything.</p>}
          {v.error && <div className="mt-2 rounded-lg bg-warn/10 px-2.5 py-1.5 text-xs text-warn">{v.error}</div>}
        </div>
        {dock && (
          <div className="flex items-center gap-1 self-start">
            <button className="btn-ghost h-8 w-8 p-0" title="Voice settings" onClick={() => setShowSettings((s) => !s)}>
              <Settings2 className="h-4 w-4" />
            </button>
            <button className="btn-ghost h-8 w-8 p-0" title="Close" onClick={onClose}>
              <X className="h-4 w-4" />
            </button>
          </div>
        )}
      </div>

      {(showSettings || !dock) && (
        <div className={cx('flex flex-wrap items-center gap-x-5 gap-y-2 rounded-xl border border-line bg-raised/50 px-3 py-2.5', dock ? 'mx-4 mt-3' : 'mt-5')}>
          <Toggle on={v.narrate} onChange={v.setNarrate} label="Narrate runs" />
          <Toggle on={v.handsFree} onChange={v.setHandsFree} label="Hands-free replies" />
          {v.engine === 'browser' && v.voices.length > 0 && (
            <label className="flex items-center gap-2 text-xs text-muted">
              Voice
              <select className="max-w-[210px] rounded-lg border border-line bg-surface px-2 py-1 text-xs text-ink" value={v.voiceName} onChange={(e) => v.setVoiceName(e.target.value)}>
                <option value="">Forge default</option>
                {v.voices.map((x) => (
                  <option key={x.name} value={x.name}>
                    {x.name.replace(/Microsoft |Online |\(Natural\)/g, '').trim()} · {x.lang}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="flex items-center gap-2 text-xs text-muted">
            Pace
            <input type="range" min={0.8} max={1.3} step={0.05} value={v.rate} onChange={(e) => v.setRate(Number(e.target.value))} className="w-20 accent-[rgb(var(--accent))]" />
          </label>
          <button className="btn-ghost h-7 px-2 text-xs" onClick={() => v.say("Hi, I'm Forge, your AI engineer. Ready when you are.")}>
            <Volume2 className="h-3.5 w-3.5" /> Test voice
          </button>
          {!!v.turns.length && (
            <button className="btn-ghost h-7 px-2 text-xs" onClick={v.clear}>
              <Trash2 className="h-3.5 w-3.5" /> Clear
            </button>
          )}
        </div>
      )}

      <div ref={listRef} className={cx('space-y-3 overflow-y-auto', dock ? 'mt-3 min-h-0 flex-1 px-4' : 'mt-5 max-h-[340px]')}>
        {turns.length === 0 && !v.interim && (
          <div className="rounded-xl border border-dashed border-line px-4 py-5 text-center text-xs text-muted">
            Try saying <span className="text-ink">“Run the full lifecycle”</span> — then just listen.
          </div>
        )}
        {turns.map((t) => (
          <div key={t.id} className={cx('enter flex', t.who === 'you' ? 'justify-end' : 'justify-start')}>
            <div className={cx('max-w-[88%] rounded-2xl px-3.5 py-2 text-[13.5px] leading-relaxed', t.who === 'you' ? 'rounded-tr-md bg-accent text-white' : 'rounded-tl-md border border-line bg-surface')}>
              {t.who === 'forge' ? (
                <div className="prose-ops">
                  <ReactMarkdown>{t.display && t.display !== t.text && t.display.length < 700 ? t.display : t.text}</ReactMarkdown>
                </div>
              ) : (
                t.text
              )}
            </div>
          </div>
        ))}
        {v.interim && (
          <div className="flex justify-end">
            <div className="max-w-[88%] rounded-2xl rounded-tr-md border border-dashed border-accent/50 px-3.5 py-2 text-[13.5px] italic text-muted">{v.interim}…</div>
          </div>
        )}
        {v.status === 'thinking' && (
          <div className="flex gap-1 px-1">
            {[0, 1, 2].map((i) => (
              <span key={i} className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" style={{ animationDelay: `${i * 0.15}s` }} />
            ))}
          </div>
        )}
      </div>

      <div className={cx(dock ? 'p-4 pt-3' : 'mt-4')}>
        <div className="mb-2 flex flex-wrap gap-1.5">
          {CHIPS.slice(0, dock ? 4 : CHIPS.length).map((c) => (
            <button key={c} onClick={() => v.send(c)} className="rounded-full border border-line px-2.5 py-1 text-[11px] text-muted transition hover:border-accent/60 hover:text-ink">
              {c}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <input
            className="input h-10"
            placeholder="…or type to Forge"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && text.trim()) {
                v.send(text);
                setText('');
              }
            }}
          />
          <button className="btn-primary h-10 w-10 shrink-0 p-0" disabled={!text.trim()} onClick={() => (v.send(text), setText(''))} aria-label="Send">
            <Send className="h-4 w-4" />
          </button>
          {v.supported.recognition && (
            <button className={cx('h-10 w-10 shrink-0 p-0', v.status === 'listening' ? 'btn-danger' : 'btn-outline')} onClick={v.toggle} aria-label="Microphone">
              {v.status === 'listening' ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

/** Floating voice button + dock, available on every page. */
export function VoiceDock() {
  const v = useVoice();
  const loc = useLocation();
  if (loc.pathname === '/forge') return null; // Forge page hosts the full console
  return (
    <>
      {v.dockOpen && (
        <div className="enter fixed bottom-24 right-4 z-[55] flex h-[min(560px,calc(100vh-8rem))] w-[min(92vw,400px)] flex-col overflow-hidden rounded-3xl border border-line bg-surface shadow-2xl">
          <VoiceConsole variant="dock" onClose={() => (v.setDockOpen(false), v.silence(), v.stopListening())} />
        </div>
      )}
      <button
        onClick={() => {
          if (!v.dockOpen) v.setDockOpen(true);
          v.toggle();
        }}
        className={cx(
          'fixed bottom-5 right-5 z-[56] grid h-14 w-14 place-items-center rounded-full bg-gradient-to-br from-accent to-accent2 text-white shadow-glow transition hover:scale-105 active:scale-95',
          v.status === 'listening' && 'ring-4 ring-accent2/40',
        )}
        title="Talk to Forge (V)"
        aria-label="Talk to Forge"
      >
        {v.status === 'listening' && <span className="absolute inset-0 animate-pulse-ring rounded-full bg-accent2/50" />}
        {v.status === 'listening' ? <Square className="relative h-5 w-5 fill-current" /> : <Mic className="relative h-6 w-6" />}
      </button>
    </>
  );
}
