// One motion system for every chart (MASTER RUN 4, 1.8). Recharts' own entrance (bars grow, lines draw, pies sweep,
// radar expands) plays once with the shared timing; nothing moves when the user turned animations off, a chart never
// replays when its data updates (no replay while a response streams), and series above 200 points use useChartAnim().
import { Area, Bar, Line, Pie, Radar, Scatter } from 'recharts';
import { MOTION } from './v1Data.mjs';

const QUERY = '(prefers-reduced-motion: reduce)';

export function applyChartMotion() {
  const reduced = typeof window !== 'undefined' && !!window.matchMedia?.(QUERY).matches;
  for (const C of [Area, Bar, Line, Pie, Radar, Scatter]) {
    if (!C?.defaultProps) continue;
    Object.assign(C.defaultProps, { isAnimationActive: !reduced, animationDuration: MOTION.duration, animationEasing: 'ease-out', animationBegin: 0 });
    if ('animateNewValues' in C.defaultProps) C.defaultProps.animateNewValues = false;
  }
}

applyChartMotion();
if (typeof window !== 'undefined') window.matchMedia?.(QUERY).addEventListener?.('change', applyChartMotion);
