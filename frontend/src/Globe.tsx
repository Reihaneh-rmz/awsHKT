import { useEffect, useRef } from "react";

export type GlobeState = "IDLE" | "THINKING" | "EXECUTING" | "WAITING_FOR_USER" | "COMPLETED" | "ERROR";
const COLORS: Record<GlobeState, [number, number, number]> = {
  IDLE: [212, 175, 103], THINKING: [245, 222, 172], EXECUTING: [255, 236, 190],
  WAITING_FOR_USER: [143, 116, 70], COMPLETED: [99, 205, 165], ERROR: [232, 109, 120],
};
const SPEED: Record<GlobeState, number> = { IDLE: 0.002, THINKING: 0.009, EXECUTING: 0.014, WAITING_FOR_USER: 0.001, COMPLETED: 0.003, ERROR: 0.0 };
const N = 1200;

export default function Globe({ state, size = 380 }: { state: GlobeState; size?: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const st = useRef(state);
  st.current = state;

  useEffect(() => {
    const cv = ref.current!; const ctx = cv.getContext("2d")!;
    const dpr = window.devicePixelRatio || 1;
    cv.width = size * dpr; cv.height = size * dpr; ctx.scale(dpr, dpr);
    const pts: [number, number, number][] = [];
    const ga = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < N; i++) {
      const y = 1 - (i / (N - 1)) * 2; const r = Math.sqrt(1 - y * y); const t = ga * i;
      pts.push([Math.cos(t) * r, y, Math.sin(t) * r]);
    }
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let ang = 0.6, raf = 0, tick = 0;
    const draw = () => {
      tick++;
      const s = st.current; const [cr, cg, cb] = COLORS[s];
      ctx.clearRect(0, 0, size, size);
      const R = size * 0.4, cx = size / 2, cy = size / 2;
      const g = ctx.createRadialGradient(cx, cy, R * 0.2, cx, cy, R * 1.35);
      g.addColorStop(0, `rgba(${cr},${cg},${cb},0.07)`); g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g; ctx.fillRect(0, 0, size, size);
      const pulse = s === "EXECUTING" ? 0.5 + 0.5 * Math.sin(tick / 6) : s === "THINKING" ? 0.5 + 0.5 * Math.sin(tick / 14) : 0;
      const ca = Math.cos(ang), sa = Math.sin(ang);
      for (const [x, y, z] of pts) {
        const rx = x * ca + z * sa, rz = -x * sa + z * ca; // rotate around Y
        const tilt = 0.35, ty = y * Math.cos(tilt) - rz * Math.sin(tilt), tz = y * Math.sin(tilt) + rz * Math.cos(tilt);
        const depth = (tz + 1) / 2;
        const a = 0.12 + depth * 0.85;
        const rad = 0.6 + depth * 1.3 + pulse * 0.5 * depth;
        ctx.fillStyle = `rgba(${cr},${cg},${cb},${a})`;
        ctx.beginPath(); ctx.arc(cx + rx * R, cy + ty * R, rad, 0, 6.283); ctx.fill();
      }
      ang += SPEED[s];
      if (!reduced) raf = requestAnimationFrame(draw);
    };
    draw();
    return () => cancelAnimationFrame(raf);
  }, [size]);

  return <canvas ref={ref} style={{ width: size, height: size }} aria-label={`globe ${state}`} />;
}
