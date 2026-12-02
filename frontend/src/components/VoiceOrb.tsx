import { useEffect, useRef } from 'react';
import type { VoiceStatus } from '../lib/voice';

/** Living orb: breathes when idle, follows your voice while listening, swirls while thinking,
 * and pulses with Forge's speech. Drawn on canvas so it never blocks page content. */
export default function VoiceOrb({ status, level, size = 160 }: { status: VoiceStatus; level: React.MutableRefObject<number>; size?: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const statusRef = useRef(status);
  statusRef.current = status;

  useEffect(() => {
    const cv = ref.current;
    if (!cv) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    cv.width = size * dpr;
    cv.height = size * dpr;
    const g = cv.getContext('2d');
    if (!g) return;
    g.scale(dpr, dpr);
    const css = getComputedStyle(document.documentElement);
    const rgb = (v: string) => css.getPropertyValue(v).trim().split(/\s+/).join(',');
    const A = rgb('--accent') || '124,108,255';
    const C = rgb('--accent2') || '34,211,238';
    let smooth = 0;
    let raf = 0;
    const t0 = performance.now();

    const draw = (now: number) => {
      const t = (now - t0) / 1000;
      const st = statusRef.current;
      const target = st === 'listening' || st === 'speaking' ? level.current : st === 'thinking' ? 0.35 + 0.15 * Math.sin(t * 6) : 0.12 + 0.06 * Math.sin(t * 1.6);
      smooth += (target - smooth) * 0.18;
      const R = size * 0.28 * (1 + smooth * 0.35);
      const cx = size / 2;
      const cy = size / 2;
      g.clearRect(0, 0, size, size);

      // halo
      const halo = g.createRadialGradient(cx, cy, R * 0.6, cx, cy, size / 2);
      const hc = st === 'listening' ? C : A;
      halo.addColorStop(0, `rgba(${hc},${0.28 + smooth * 0.3})`);
      halo.addColorStop(1, `rgba(${hc},0)`);
      g.fillStyle = halo;
      g.fillRect(0, 0, size, size);

      // morphing blob
      const pts = 64;
      g.beginPath();
      for (let i = 0; i <= pts; i++) {
        const a = (i / pts) * Math.PI * 2;
        const wob =
          Math.sin(a * 3 + t * (st === 'thinking' ? 4 : 1.4)) * 0.06 +
          Math.sin(a * 5 - t * 2.1) * 0.04 * (0.4 + smooth) +
          Math.sin(a * 2 + t * 0.7) * 0.03;
        const r = R * (1 + wob * (0.6 + smooth * 1.6));
        const x = cx + Math.cos(a) * r;
        const y = cy + Math.sin(a) * r;
        i ? g.lineTo(x, y) : g.moveTo(x, y);
      }
      g.closePath();
      const rot = t * (st === 'thinking' ? 2.2 : 0.4);
      const grad = g.createLinearGradient(cx + Math.cos(rot) * R, cy + Math.sin(rot) * R, cx - Math.cos(rot) * R, cy - Math.sin(rot) * R);
      grad.addColorStop(0, `rgba(${A},0.95)`);
      grad.addColorStop(1, `rgba(${C},0.95)`);
      g.fillStyle = grad;
      g.shadowColor = `rgba(${hc},0.65)`;
      g.shadowBlur = 24 + smooth * 30;
      g.fill();
      g.shadowBlur = 0;

      // glossy highlight
      const hl = g.createRadialGradient(cx - R * 0.35, cy - R * 0.4, 0, cx - R * 0.35, cy - R * 0.4, R * 0.9);
      hl.addColorStop(0, 'rgba(255,255,255,0.45)');
      hl.addColorStop(1, 'rgba(255,255,255,0)');
      g.fillStyle = hl;
      g.fill();

      // listening ring
      if (st === 'listening') {
        g.strokeStyle = `rgba(${C},${0.5 + smooth * 0.5})`;
        g.lineWidth = 2;
        g.beginPath();
        g.arc(cx, cy, R * 1.25 + smooth * 10, 0, Math.PI * 2);
        g.stroke();
      }
      raf = requestAnimationFrame(draw);
    };
    draw(performance.now()); // paint a first frame synchronously
    return () => cancelAnimationFrame(raf);
  }, [size, level]);

  return <canvas ref={ref} style={{ width: size, height: size }} aria-hidden />;
}
