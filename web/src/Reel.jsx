import { motion } from "motion/react";
import { useMemo } from "react";

const SEGMENTS = 1200;
const TURNS = 11;

const point = (t, extra = 0) => {
  const angle = t * TURNS * Math.PI * 2 - Math.PI / 2;
  const radius = 92 + t * 340 + extra;
  return [500 + radius * Math.cos(angle), 500 + radius * Math.sin(angle)];
};
const path = (from, to) => {
  const steps = Math.max(2, Math.ceil((to - from) * TURNS * 90));
  return Array.from({ length: steps + 1 }, (_, i) => point(from + ((to - from) * i) / steps))
    .map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join("");
};

/* Every call of a session (or of many), wound onto one reel. A mark sticks out wherever the guard stopped. */
export default function Reel({ total, marks, picked, onPick, label }) {
  const tape = useMemo(() => path(0, 1), []);
  const slots = useMemo(() => {
    const found = new Map();
    const size = Math.min(SEGMENTS, Math.max(total, 1));
    marks.forEach((m) => {
      const slot = Math.min(size - 1, Math.floor((m.at / Math.max(total, 1)) * size));
      if (!found.has(slot)) found.set(slot, []);
      found.get(slot).push(m);
    });
    return [...found].map(([slot, items]) => ({ t: (slot + 0.5) / size, items }));
  }, [total, marks]);

  return (
    <svg className="spool" viewBox="0 0 1000 1000" role="group" aria-label={label}>
      <circle cx="500" cy="500" r="466" className="flange" />
      <circle cx="500" cy="500" r="64" className="hub" />
      <motion.path key={total} d={tape} className="wound" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }}
        transition={{ duration: 1.1, ease: [0.77, 0, 0.175, 1] }} />
      {slots.map(({ t, items }) => {
        const [x1, y1] = point(t, -13);
        const [x2, y2] = point(t, 13);
        const deny = items.some((i) => i.verdict === "deny");
        const on = items.some((i) => i.at === picked);
        const text = `Call ${items[0].at + 1}: ${items[0].label}`;
        return (
          <g key={t} className={`mark ${deny ? "deny" : "ask"} ${on ? "on" : ""}`} role="button" tabIndex="0"
            aria-label={text} aria-pressed={on} onClick={() => onPick(items[0].at)}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(items[0].at); } }}>
            <title>{text}</title>
            <line x1={x1} y1={y1} x2={x2} y2={y2} className="touch" />
            <line x1={x1} y1={y1} x2={x2} y2={y2} className="cut" />
          </g>
        );
      })}
    </svg>
  );
}
