/**
 * Forge voice engine.
 *
 * Listening: Web Speech API (Chrome / Edge). Speaking: the on-prem neural voice (Piper) when the
 * backend has one installed, otherwise the device's best voice tuned to the Forge persona.
 * Conversation turns go to /voice/converse; live Forge runs are narrated from the SSE stream.
 */
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from './api';

export type VoiceStatus = 'idle' | 'listening' | 'thinking' | 'speaking';
export type Turn = { id: string; who: 'you' | 'forge'; text: string; display?: string; intent?: string; at: number };
type Persona = { name: string; style: { rate: number; pitch: number; volume: number }; preferred_voices: string[] };
type QueueItem = { text: string; priority: 'high' | 'low'; onDone?: () => void };

const LS = {
  get: (k: string, d: string) => {
    try {
      return localStorage.getItem(`travelops.voice.${k}`) ?? d;
    } catch {
      return d;
    }
  },
  set: (k: string, v: string) => {
    try {
      localStorage.setItem(`travelops.voice.${k}`, v);
    } catch {
      /* ignore */
    }
  },
};

const STEP_LINES: Record<string, string> = {
  audit_data: 'Auditing the data.',
  rebuild_rag_index: 'Rebuilding the search index.',
  sync_graph: 'Syncing the knowledge graph.',
  evaluate_rag: 'Checking retrieval quality.',
  retrain_ranker: 'Retraining the ranking model.',
  evaluate_ranking: 'Scoring the ranking model.',
  evaluate_agents: 'Testing the agents.',
  evaluate_lm: 'Evaluating TravelOps-LM. This one takes a few seconds.',
  benchmark_latency: 'Benchmarking latency.',
  drift_check: 'Checking fare drift.',
  generate_report: 'Writing the report.',
  propose_improvements: 'Deciding what to recommend.',
};

/* --------------------------------------------------------------- earcons */
let audioCtx: AudioContext | null = null;
function ctx() {
  if (!audioCtx) {
    const AC = (window as any).AudioContext || (window as any).webkitAudioContext;
    if (AC) audioCtx = new AC();
  }
  return audioCtx;
}
export function earcon(kind: 'listen' | 'stop' | 'success' | 'alert' | 'think') {
  const c = ctx();
  if (!c) return;
  if (c.state === 'suspended') c.resume().catch(() => {});
  const seq: Record<string, [number, number][]> = {
    listen: [[660, 0], [990, 0.07]],
    stop: [[880, 0], [587, 0.07]],
    success: [[523, 0], [659, 0.08], [784, 0.16]],
    alert: [[440, 0], [440, 0.16]],
    think: [[740, 0]],
  };
  const now = c.currentTime;
  seq[kind].forEach(([f, t]) => {
    const o = c.createOscillator();
    const g = c.createGain();
    o.type = 'sine';
    o.frequency.value = f;
    g.gain.setValueAtTime(0.0001, now + t);
    g.gain.exponentialRampToValueAtTime(0.09, now + t + 0.015);
    g.gain.exponentialRampToValueAtTime(0.0001, now + t + 0.16);
    o.connect(g).connect(c.destination);
    o.start(now + t);
    o.stop(now + t + 0.18);
  });
}

/* ------------------------------------------------------------- recognition */
const SR: any = typeof window !== 'undefined' ? (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition : null;

type Ctx = {
  supported: { recognition: boolean; synthesis: boolean };
  status: VoiceStatus;
  interim: string;
  turns: Turn[];
  level: React.MutableRefObject<number>;
  engine: 'piper' | 'browser';
  persona: Persona | null;
  voices: SpeechSynthesisVoice[];
  voiceName: string;
  setVoiceName: (v: string) => void;
  rate: number;
  setRate: (r: number) => void;
  narrate: boolean;
  setNarrate: (b: boolean) => void;
  handsFree: boolean;
  setHandsFree: (b: boolean) => void;
  dockOpen: boolean;
  setDockOpen: (b: boolean) => void;
  error: string | null;
  listen: () => void;
  stopListening: () => void;
  toggle: () => void;
  send: (text: string) => Promise<void>;
  say: (text: string, priority?: 'high' | 'low') => void;
  silence: () => void;
  clear: () => void;
};

const VoiceCtx = createContext<Ctx>({} as Ctx);
export const useVoice = () => useContext(VoiceCtx);

export function VoiceProvider({ children }: { children: React.ReactNode }) {
  const nav = useNavigate();
  const [status, setStatus] = useState<VoiceStatus>('idle');
  const [interim, setInterim] = useState('');
  const [turns, setTurns] = useState<Turn[]>([]);
  const [persona, setPersona] = useState<Persona | null>(null);
  const [engine, setEngine] = useState<'piper' | 'browser'>('browser');
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [voiceName, setVoiceNameState] = useState(LS.get('name', ''));
  const [rate, setRateState] = useState(Number(LS.get('rate', '1.03')));
  const [narrate, setNarrateState] = useState(LS.get('narrate', '1') === '1');
  const [handsFree, setHandsFreeState] = useState(LS.get('handsfree', '0') === '1');
  const [dockOpen, setDockOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const level = useRef(0);
  const queue = useRef<QueueItem[]>([]);
  const speaking = useRef(false);
  const rec = useRef<any>(null);
  const session = useRef<string | null>(null);
  const micStream = useRef<MediaStream | null>(null);
  const micRaf = useRef<number | null>(null);
  const audioEl = useRef<HTMLAudioElement | null>(null);
  const expectReply = useRef(false);
  const statusRef = useRef<VoiceStatus>('idle');
  const metrics = useRef<Record<string, number>>({});
  statusRef.current = status;

  const supported = useMemo(() => ({ recognition: !!SR, synthesis: typeof window !== 'undefined' && 'speechSynthesis' in window }), []);

  const setVoiceName = (v: string) => (setVoiceNameState(v), LS.set('name', v));
  const setRate = (r: number) => (setRateState(r), LS.set('rate', String(r)));
  const setNarrate = (b: boolean) => (setNarrateState(b), LS.set('narrate', b ? '1' : '0'));
  const setHandsFree = (b: boolean) => (setHandsFreeState(b), LS.set('handsfree', b ? '1' : '0'));

  // ---- persona & engines
  useEffect(() => {
    api<any>('voice/config')
      .then((c) => {
        setPersona(c.persona);
        setEngine(c.engines.active_synthesis === 'piper' ? 'piper' : 'browser');
      })
      .catch(() => {});
    if (!supported.synthesis) return;
    const load = () => setVoices(window.speechSynthesis.getVoices().filter((v) => v.lang?.toLowerCase().startsWith('en')));
    load();
    window.speechSynthesis.onvoiceschanged = load;
    return () => {
      window.speechSynthesis.onvoiceschanged = null;
    };
  }, [supported.synthesis]);

  const pickVoice = useCallback((): SpeechSynthesisVoice | undefined => {
    if (!voices.length) return undefined;
    if (voiceName) {
      const v = voices.find((x) => x.name === voiceName);
      if (v) return v;
    }
    for (const want of persona?.preferred_voices || []) {
      const v = voices.find((x) => x.name.toLowerCase().includes(want.toLowerCase()));
      if (v) return v;
    }
    return voices.find((v) => /en-GB/i.test(v.lang)) || voices.find((v) => /en-US/i.test(v.lang)) || voices[0];
  }, [voices, voiceName, persona]);

  // ---- speaking
  const pump = useCallback(() => {
    if (speaking.current) return;
    const item = queue.current.shift();
    if (!item) {
      if (statusRef.current === 'speaking') setStatus('idle');
      level.current = 0;
      return;
    }
    speaking.current = true;
    setStatus('speaking');
    const done = () => {
      speaking.current = false;
      level.current = 0;
      item.onDone?.();
      pump();
    };
    const browserSpeak = () => {
      if (!supported.synthesis) return done();
      const u = new SpeechSynthesisUtterance(item.text);
      const v = pickVoice();
      if (v) u.voice = v;
      u.rate = rate;
      u.pitch = persona?.style.pitch ?? 0.92;
      u.volume = persona?.style.volume ?? 1;
      let pulse: number | undefined;
      u.onstart = () => {
        pulse = window.setInterval(() => (level.current = 0.25 + Math.random() * 0.55), 90);
      };
      u.onboundary = () => (level.current = 0.85);
      const end = () => {
        if (pulse) window.clearInterval(pulse);
        done();
      };
      u.onend = end;
      u.onerror = end;
      window.speechSynthesis.speak(u);
    };
    if (engine === 'piper') {
      fetch('/api/v1/voice/speak', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: item.text }) })
        .then((r) => (r.ok ? r.blob() : Promise.reject(new Error(String(r.status)))))
        .then((blob) => {
          const a = new Audio(URL.createObjectURL(blob));
          audioEl.current = a;
          const c = ctx();
          let raf = 0;
          if (c) {
            try {
              const src = c.createMediaElementSource(a);
              const an = c.createAnalyser();
              an.fftSize = 256;
              src.connect(an).connect(c.destination);
              const buf = new Uint8Array(an.frequencyBinCount);
              const tick = () => {
                an.getByteTimeDomainData(buf);
                let peak = 0;
                for (const x of buf) peak = Math.max(peak, Math.abs(x - 128));
                level.current = Math.min(1, peak / 60);
                raf = requestAnimationFrame(tick);
              };
              tick();
            } catch {
              /* analyser optional */
            }
          }
          a.onended = () => (cancelAnimationFrame(raf), done());
          a.onerror = () => (cancelAnimationFrame(raf), done());
          a.play().catch(() => (cancelAnimationFrame(raf), browserSpeak()));
        })
        .catch(() => {
          setEngine('browser');
          browserSpeak();
        });
    } else browserSpeak();
  }, [engine, pickVoice, persona, rate, supported.synthesis]);

  const say = useCallback(
    (text: string, priority: 'high' | 'low' = 'high', onDone?: () => void) => {
      if (!text) return;
      const lows = queue.current.filter((q) => q.priority === 'low').length;
      if (priority === 'low' && (lows >= 1 || queue.current.length >= 3 || statusRef.current === 'thinking')) return; // never let narration lag far behind
      if (priority === 'high') queue.current = queue.current.filter((q) => q.priority === 'high');
      queue.current.push({ text, priority, onDone });
      pump();
    },
    [pump],
  );

  const silence = useCallback(() => {
    queue.current = [];
    if (supported.synthesis) window.speechSynthesis.cancel();
    audioEl.current?.pause();
    speaking.current = false;
    level.current = 0;
    if (statusRef.current === 'speaking') setStatus('idle');
  }, [supported.synthesis]);

  // ---- mic level meter (drives the orb while listening)
  const startMeter = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      micStream.current = stream;
      const c = ctx();
      if (!c) return;
      const src = c.createMediaStreamSource(stream);
      const an = c.createAnalyser();
      an.fftSize = 512;
      src.connect(an);
      const buf = new Uint8Array(an.frequencyBinCount);
      const tick = () => {
        an.getByteTimeDomainData(buf);
        let sum = 0;
        for (const x of buf) sum += (x - 128) ** 2;
        level.current = Math.min(1, Math.sqrt(sum / buf.length) / 22);
        micRaf.current = requestAnimationFrame(tick);
      };
      tick();
    } catch {
      /* meter is cosmetic */
    }
  };
  const stopMeter = () => {
    if (micRaf.current) cancelAnimationFrame(micRaf.current);
    micStream.current?.getTracks().forEach((t) => t.stop());
    micStream.current = null;
    level.current = 0;
  };

  // ---- conversation
  const handleAction = useCallback(
    (a: any) => {
      if (!a) return;
      if (a.type === 'run_started' || a.type === 'show_run') nav(`/forge?run=${a.run_id}`);
      else if (a.type === 'navigate' && a.to) nav(a.to);
      else if (a.type === 'show_proposals') nav('/forge');
      if (a.type === 'applied' || a.type === 'rebooked') earcon('success');
    },
    [nav],
  );

  const listenRef = useRef<() => void>(() => {});

  const send = useCallback(
    async (text: string) => {
      const t = text.trim();
      if (!t) return;
      silence();
      setTurns((x) => [...x, { id: `u${Date.now()}`, who: 'you', text: t, at: Date.now() }]);
      setStatus('thinking');
      setError(null);
      try {
        const r = await api<any>('voice/converse', { method: 'POST', json: { text: t, session_id: session.current } });
        session.current = r.session_id;
        setTurns((x) => [...x, { id: `f${Date.now()}`, who: 'forge', text: r.say, display: r.display, intent: r.intent, at: Date.now() }]);
        expectReply.current = !!r.expect_reply;
        handleAction(r.action);
        setStatus('idle');
        say(r.say, 'high', () => {
          if (expectReply.current && handsFreeRef.current && supported.recognition) window.setTimeout(() => listenRef.current(), 250);
        });
      } catch (e: any) {
        setStatus('idle');
        setError(e?.message || 'Forge is unreachable');
        say("I can't reach the platform right now.", 'high');
      }
    },
    [handleAction, say, silence, supported.recognition],
  );

  const handsFreeRef = useRef(handsFree);
  handsFreeRef.current = handsFree;

  const stopListening = useCallback(() => {
    try {
      rec.current?.stop();
    } catch {
      /* ignore */
    }
  }, []);

  const listen = useCallback(() => {
    if (!SR) {
      setError('Voice input needs Chrome or Edge. You can still type to Forge.');
      return;
    }
    silence();
    setError(null);
    setInterim('');
    const r = new SR();
    rec.current = r;
    r.lang = navigator.language?.startsWith('en') ? navigator.language : 'en-US';
    r.interimResults = true;
    r.continuous = false;
    r.maxAlternatives = 1;
    let finalText = '';
    r.onstart = () => {
      setStatus('listening');
      earcon('listen');
      startMeter();
    };
    r.onresult = (e: any) => {
      let s = '';
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        if (res.isFinal) finalText += res[0].transcript;
        else s += res[0].transcript;
      }
      setInterim(finalText + s);
    };
    r.onerror = (e: any) => {
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') setError('Microphone access is blocked. Allow it in the address bar, then try again.');
      else if (e.error === 'network') setError('Speech recognition needs an internet connection in this browser.');
      else if (e.error !== 'no-speech' && e.error !== 'aborted') setError(`Voice input error: ${e.error}`);
    };
    r.onend = () => {
      stopMeter();
      rec.current = null;
      setInterim('');
      if (finalText.trim()) {
        earcon('think');
        send(finalText);
      } else {
        setStatus((s) => (s === 'listening' ? 'idle' : s));
      }
    };
    try {
      r.start();
    } catch {
      /* already started */
    }
  }, [send, silence]);
  listenRef.current = listen;

  const toggle = useCallback(() => {
    if (statusRef.current === 'listening') stopListening();
    else listen();
  }, [listen, stopListening]);

  const clear = useCallback(() => {
    setTurns([]);
    session.current = null;
  }, []);

  // ---- live narration of Forge runs
  useEffect(() => {
    if (!narrate) return;
    const es = new EventSource('/api/v1/forge/stream?replay=0');
    const on = (type: string, fn: (p: any) => void) =>
      es.addEventListener(type, (m: MessageEvent) => {
        try {
          fn(JSON.parse(m.data).payload || {});
        } catch {
          /* ignore */
        }
      });
    on('run.started', (p) => {
      metrics.current = {};
      // when the run was started by voice, Forge's own reply already announces it
      if (statusRef.current !== 'thinking') say(`Starting the run. ${p.steps} steps.`, 'high');
    });
    on('step.start', (p) => STEP_LINES[p.tool] && say(STEP_LINES[p.tool], p.tool === 'evaluate_lm' || p.tool === 'retrain_ranker' ? 'high' : 'low'));
    on('metric', (p) => (metrics.current[p.name] = p.value));
    on('step.done', (p) => {
      const m = metrics.current;
      if (p.status === 'FAILED') return say(`${(p.tool || 'A step').replace(/_/g, ' ')} failed. I'll carry on.`, 'high');
      if (p.tool === 'evaluate_lm' && m['lm.exact_match'] !== undefined) say(`TravelOps-LM scored ${Math.round(m['lm.exact_match'] * 100)} percent exact match.`, 'high');
      if (p.tool === 'retrain_ranker' && m['ranker.candidate_ndcg_at_3'] !== undefined) {
        const c = m['ranker.candidate_ndcg_at_3'];
        const pr = m['ranker.production_ndcg_at_3'] ?? c;
        say(`The new ranker ${Math.abs(c - pr) < 1e-6 ? 'matches' : c > pr ? 'beats' : 'trails'} production.`, 'high');
      }
      if (p.tool === 'drift_check' && m['drift.routes_drifting']) say(`${m['drift.routes_drifting']} routes are drifting.`, 'low');
    });
    on('run.done', (p) => {
      const n = (p.proposals || []).filter((x: any) => x.hitl_action_id).length;
      expectReply.current = n > 0;
      earcon(p.status === 'DONE' ? 'success' : 'alert');
      say(
        `All done${p.status === 'DONE' ? '' : ', with some warnings'}. ${n ? `I have ${n} recommendation${n === 1 ? '' : 's'}. Say "what do you recommend" to hear ${n === 1 ? 'it' : 'them'}.` : 'Nothing needs your attention.'}`,
        'high',
        () => {
          if (n && handsFreeRef.current && supported.recognition) window.setTimeout(() => listenRef.current(), 250);
        },
      );
    });
    return () => es.close();
  }, [narrate, say, supported.recognition]);

  // ---- keyboard: V toggles the mic, Esc silences
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || (e.target as HTMLElement)?.isContentEditable || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key.toLowerCase() === 'v') {
        e.preventDefault();
        setDockOpen(true);
        toggle();
      } else if (e.key === 'Escape' && (statusRef.current === 'speaking' || statusRef.current === 'listening')) {
        silence();
        stopListening();
      }
    };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [toggle, silence, stopListening]);

  useEffect(() => () => silence(), [silence]);

  return (
    <VoiceCtx.Provider
      value={{ supported, status, interim, turns, level, engine, persona, voices, voiceName, setVoiceName, rate, setRate, narrate, setNarrate, handsFree, setHandsFree, dockOpen, setDockOpen, error, listen, stopListening, toggle, send, say: (t, p) => say(t, p), silence, clear }}
    >
      {children}
    </VoiceCtx.Provider>
  );
}
