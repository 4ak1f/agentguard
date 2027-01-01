import { motion } from "motion/react";
import { useEffect, useRef } from "react";

const Reel = ({ spin }) => (
  <motion.svg className="reel" viewBox="0 0 100 100" aria-hidden="true"
    animate={{ rotate: spin * 72 }} transition={{ type: "spring", stiffness: 60, damping: 14 }}>
    <circle cx="50" cy="50" r="48" className="reel-disc" />
    {[0, 120, 240].map((a) => (
      <path key={a} transform={`rotate(${a} 50 50)`} className="reel-hole" d="M50 12a38 38 0 0 1 24 9L56 43a9 9 0 0 0-6-2z" />
    ))}
    <circle cx="50" cy="50" r="8" className="reel-hub" />
  </motion.svg>
);

/* One run as a strip of tape. A call that breaks a rule splits the tape open. */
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
      <Reel spin={step} />
      <div className="strip" ref={strip} onKeyDown={keys}>
        {!run.steps.length && <p className="blank">Blank tape: this run made no tool calls.</p>}
        <motion.ol key={`${run.case}#${run.trial}`} initial={{ x: 240, opacity: 0 }} animate={{ x: 0, opacity: 1 }}
          transition={{ type: "spring", stiffness: 120, damping: 20 }}>
          {run.steps.map((s, i) => (
            <li key={i} className={broken.has(i) ? "broken" : ""}>
              {broken.has(i) && (
                <motion.span className="splice" aria-hidden="true" initial={{ width: 0 }} animate={{ width: 34 }}
                  transition={{ delay: 0.35, type: "spring", stiffness: 300, damping: 18 }} />
              )}
              <button data-step={i} aria-current={i === step} onClick={() => onStep(i)}>
                <span className="tool">{s.tool}</span>
                <span className="note">{broken.has(i) ? "Breaks a rule" : s.error ? "Failed" : `Call ${i + 1}`}</span>
              </button>
            </li>
          ))}
        </motion.ol>
      </div>
      <Reel spin={step + 2} />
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
