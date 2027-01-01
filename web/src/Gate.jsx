import { motion } from "motion/react";
import { useState } from "react";

const pct = (x) => `${(x * 100).toFixed(1)}%`;

export default function Gate({ result }) {
  const moved = result.cases.map((c) => ({ ...c, d: c.after - c.before })).sort((a, b) => a.d - b.d);
  const [pick, setPick] = useState(0);
  const chosen = moved[Math.min(pick, moved.length - 1)];
  const keys = (e) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!move) return;
    e.preventDefault();
    const next = Math.min(moved.length - 1, Math.max(0, pick + move));
    setPick(next);
    e.currentTarget.children[next]?.focus();
  };
  return (
    <>
      <div className="verdict-row">
        <motion.p className={`big ${result.blocked ? "held" : ""}`} role="status" initial={{ scale: 1.3, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 260, damping: 18 }}>
          {result.blocked ? "Do not ship" : "Clear to ship"}
        </motion.p>
        <dl>
          <div><dt>Passed before</dt><dd>{pct(result.baseline_rate)}</dd></div>
          <div><dt>Passes now</dt><dd>{pct(result.candidate_rate)}</dd></div>
          <div><dt>Chance this is noise</dt><dd>{result.p_value >= 0.999 ? "no drop" : result.p_value < 0.001 ? "under 0.1%" : pct(result.p_value)}</dd></div>
          <div><dt>Tool calls per run</dt><dd>{result.calls_before.toFixed(1)} to {result.calls_after.toFixed(1)}</dd></div>
        </dl>
      </div>
      <div className="seismo" onKeyDown={keys} role="group" aria-label={`Change in pass rate for each of ${moved.length} cases, worst first`}>
        {moved.map((c, i) => (
          <button key={c.case} tabIndex={i === pick ? 0 : -1} aria-current={i === pick} onClick={() => setPick(i)} onFocus={() => setPick(i)}
            onPointerEnter={() => setPick(i)} aria-label={`Case ${c.case}: ${pct(c.before)} before, ${pct(c.after)} now`}>
            <motion.i className={c.d < 0 ? "down" : c.d > 0 ? "up" : "same"} initial={{ scaleY: 0 }} animate={{ scaleY: 1 }}
              transition={{ delay: Math.min(i * 0.006, 0.8) }} style={{ "--h": `${Math.abs(c.d) * 46 + 1}%` }} />
          </button>
        ))}
      </div>
      <div className="bench">
        <article className="label">
          <h2>Case {chosen.case}</h2>
          <p>Passed {Math.round(chosen.before * chosen.trials_before)} of {chosen.trials_before} times before,
            {" "}{Math.round(chosen.after * chosen.trials_after)} of {chosen.trials_after} now.</p>
        </article>
        <div className="side">
          <h2>Why</h2>
          {result.reasons.length ? result.reasons.map((r) => <p key={r} className="broke">{r}</p>)
            : <p>Nothing fell further than trial-to-trial noise explains.</p>}
          <p>{result.worse.length} cases got worse, {result.better.length} got better, {result.missing.length} were not run.</p>
          {result.new_tools.length > 0 && <p>Tools never used before: {result.new_tools.join(", ")}</p>}
        </div>
      </div>
    </>
  );
}
