import { motion } from "motion/react";
import { useEffect, useRef } from "react";

/* One run as a bus of switches, one per call. A call that breaks a rule is thrown. */
export default function Tape({ run, step, onStep }) {
  const strip = useRef(null);
  const broken = new Map();
  run.violations.forEach((v) => v.step && broken.set(v.step - 1, v.message));

  useEffect(() => {
    const box = strip.current;
    const seg = box?.querySelector(`[data-step="${step}"]`);
    if (seg) box.scrollTo({ left: seg.offsetLeft - box.clientWidth / 2 + seg.clientWidth / 2, behavior: "smooth" });
  }, [step, run]);

  const keys = (e) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!move) return;
    e.preventDefault();
    const next = Math.min(run.steps.length - 1, Math.max(0, step + move));
    onStep(next);
    strip.current.querySelector(`[data-step="${next}"]`)?.focus({ preventScroll: true });
  };

  return (
    <div className="deck">
      <div className="strip" ref={strip} onKeyDown={keys}>
        {!run.steps.length && <p className="blank">No load: this run made no tool calls.</p>}
        <motion.ol key={`${run.case}#${run.trial}`} initial={{ x: 240, opacity: 0 }} animate={{ x: 0, opacity: 1 }}
          transition={{ type: "spring", stiffness: 120, damping: 20 }}>
          {run.steps.map((s, i) => (
            <li key={i} className={broken.has(i) ? "broken" : ""}>
              <button data-step={i} aria-current={i === step} onClick={() => onStep(i)}>
                <span className="case" aria-hidden="true"><span className="handle" /></span>
                <span className="tool">{s.tool}</span>
                <span className="note">{broken.has(i) ? "Breaks a rule" : s.error ? "Failed" : `Call ${i + 1}`}</span>
              </button>
            </li>
          ))}
        </motion.ol>
      </div>
    </div>
  );
}

export function MiniTape({ run }) {
  const broken = new Set(run.violations.map((v) => v.step - 1));
  return (
    <span className="mini" aria-hidden="true">
      {run.steps.slice(0, 40).map((_, i) => <i key={i} className={broken.has(i) ? "snap" : ""} />)}
    </span>
  );
}
