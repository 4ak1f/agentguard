import { motion } from "motion/react";
import { useMemo } from "react";

const ROWS = 9;
const SLOTS = 1200;
const LEFT = 40;
const WIDTH = 920;
const GAP = 82;

const point = (t) => {
  const row = Math.min(ROWS - 1, Math.floor(t * ROWS));
  const along = t * ROWS - row;
  return [LEFT + WIDTH * (row % 2 ? 1 - along : along), 52 + row * GAP];
};
const WIRE = Array.from({ length: ROWS }, (_, row) => {
  const y = 52 + row * GAP;
  const [from, to] = row % 2 ? [LEFT + WIDTH, LEFT] : [LEFT, LEFT + WIDTH];
  return `${row ? "L" : "M"}${from} ${y}L${to} ${y}`;
}).join("");

/* Every call of a session (or of many) along one wire. A trip stands out wherever the guard stopped. */
export default function Line({ total, marks, picked, onPick, label }) {
  const slots = useMemo(() => {
    const found = new Map();
    const size = Math.min(SLOTS, Math.max(total, 1));
    marks.forEach((m) => {
      const slot = Math.min(size - 1, Math.floor((m.at / Math.max(total, 1)) * size));
      if (!found.has(slot)) found.set(slot, []);
      found.get(slot).push(m);
    });
    return [...found].map(([slot, items]) => ({ t: (slot + 0.5) / size, items }));
  }, [total, marks]);

  return (
    <svg className="line" viewBox="0 0 1000 760" role="group" aria-label={label}>
      <motion.path key={total} d={WIRE} className="wire" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }}
        transition={{ duration: 1.1, ease: [0.77, 0, 0.175, 1] }} />
      {slots.map(({ t, items }) => {
        const [x, y] = point(t);
        const deny = items.some((i) => i.verdict === "deny");
        const on = items.some((i) => i.at === picked);
        const text = `Call ${items[0].at + 1}: ${items[0].label}`;
        return (
          <g key={t} className={`mark ${deny ? "deny" : "ask"} ${on ? "on" : ""}`} role="button" tabIndex="0"
            aria-label={text} aria-pressed={on} onClick={() => onPick(items[0].at)}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(items[0].at); } }}>
            <title>{text}</title>
            <line x1={x - 7} y1={y + 26} x2={x + 7} y2={y - 26} className="touch" />
            <line x1={x - 6} y1={y + 22} x2={x + 6} y2={y - 22} className="cut" />
          </g>
        );
      })}
    </svg>
  );
}
