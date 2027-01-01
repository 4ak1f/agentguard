import { motion, useReducedMotion } from "motion/react";
import breakers from "./breakers.json";

const THROW = { deny: 72, ask: 36 };
const STATE = { deny: "Tripped", ask: "Holds" };

/* One breaker for each kind of rule. It throws when the typed command breaks that rule; press one to try it. */
export default function Panel({ findings, onTry }) {
  const still = useReducedMotion();
  return (
    <ul className="panel" aria-label="Rules, one breaker each">
      {breakers.map((b) => {
        const hits = findings.filter((f) => b.rules.includes(f.rule));
        const state = hits.some((f) => f.severity === "block") ? "deny" : hits.length ? "ask" : "";
        return (
          <li key={b.name} className={state}>
            <button onClick={() => onTry(b.sample)} title={`Try ${b.sample}`}>
              <span className="case" aria-hidden="true">
                <motion.span className="handle" initial={false} animate={{ y: `${THROW[state] || 0}%` }}
                  transition={still ? { duration: 0 } : { type: "spring", duration: 0.3, bounce: 0.25 }} />
              </span>
              <span className="what">{b.name}</span>
              {" "}
              <span className="state">{STATE[state] || "On"}</span>
              <span className="unseen">. Try {b.sample}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
