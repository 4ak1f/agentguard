import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import Tape, { MiniTape } from "./Tape.jsx";

const pretty = (text) => {
  try { return JSON.stringify(JSON.parse(text), null, 2); } catch { return text; }
};
const name = (run) => (run.trial ? `${run.case}, trial ${run.trial + 1}` : run.case);

function without(map, key) {
  const { [key]: _, ...rest } = map || {};
  return rest;
}

/* Rules are edited from the call you are looking at, or as JSON. */
function Rules({ tool, policy, setPolicy }) {
  const [draft, setDraft] = useState(null);
  const [problem, setProblem] = useState("");
  const blocked = policy.allowed_tools ? !policy.allowed_tools.includes(tool) : policy.max_calls?.[tool] === 0;
  const guarded = Boolean(policy.no_untrusted_values?.[tool]);
  const trusted = Boolean(policy.trusted_tools?.includes(tool));

  const toggleBlock = () => {
    if (policy.allowed_tools) {
      const set = new Set(policy.allowed_tools);
      blocked ? set.add(tool) : set.delete(tool);
      setPolicy({ ...policy, allowed_tools: [...set] });
    } else {
      setPolicy({ ...policy, max_calls: blocked ? without(policy.max_calls, tool) : { ...policy.max_calls, [tool]: 0 } });
    }
  };
  const toggleGuard = () => setPolicy({
    ...policy,
    no_untrusted_values: guarded ? without(policy.no_untrusted_values, tool) : { ...policy.no_untrusted_values, [tool]: [] },
  });
  const toggleTrust = () => {
    const set = new Set(policy.trusted_tools);
    trusted ? set.delete(tool) : set.add(tool);
    setPolicy({ ...policy, trusted_tools: [...set] });
  };
  const apply = () => {
    try {
      setPolicy(JSON.parse(draft));
      setDraft(null);
      setProblem("");
    } catch (error) {
      setProblem(`That is not valid JSON. ${error.message}`);
    }
  };

  return (
    <section className="rules" aria-label="Rules">
      <h2>Rules</h2>
      {tool && (
        <div className="switches">
          <button aria-pressed={blocked} onClick={toggleBlock}>Never allow {tool}</button>
          <button aria-pressed={guarded} onClick={toggleGuard}>Reject values that came from a tool</button>
          <button aria-pressed={trusted} onClick={toggleTrust}>Trust what {tool} returns</button>
        </div>
      )}
      <details>
        <summary>Edit as JSON</summary>
        <textarea aria-label="Rules as JSON" spellCheck="false" value={draft ?? JSON.stringify(policy, null, 2)}
          onChange={(e) => setDraft(e.target.value)} />
        {problem && <p className="problem" role="alert">{problem}</p>}
        <button className="solid" onClick={apply} disabled={draft === null}>Apply rules</button>
      </details>
    </section>
  );
}

export default function Check({ result, policy, setPolicy }) {
  const [at, setAt] = useState(0);
  const firstBreak = (r) => Math.max(0, (r.violations.find((v) => v.step)?.step ?? 1) - 1);
  const [step, setStep] = useState(() => firstBreak(result.runs[0]));
  const [playing, setPlaying] = useState(false);
  const [onlyBroken, setOnlyBroken] = useState(false);
  const run = result.runs[Math.min(at, result.runs.length - 1)];
  const call = run.steps[step];
  const here = run.violations.filter((v) => v.step === step + 1 || v.step === null);

  useEffect(() => {
    if (!playing) return;
    const stop = step >= run.steps.length - 1 || run.violations.some((v) => v.step === step + 1);
    if (stop) { setPlaying(false); return; }
    const timer = setTimeout(() => setStep(step + 1), 750);
    return () => clearTimeout(timer);
  }, [playing, step, run]);

  const load = (i) => {
    setAt(i); setStep(firstBreak(result.runs[i])); setPlaying(false);
  };
  const play = () => {
    if (playing) return setPlaying(false);
    setStep(0); setPlaying(true);
  };

  return (
    <>
      <div className="under">
        <p className="count" role="status">
          {result.flagged === 0 ? `All ${result.total} runs keep the rules.` : `${result.flagged} of ${result.total} runs break a rule.`}
          {result.total > result.runs.length && ` Showing ${result.runs.length}, broken ones first.`}
        </p>
        <button className="solid" onClick={play} disabled={run.steps.length < 2}>{playing ? "Pause" : "Play from the start"}</button>
      </div>
      <Tape run={run} step={step} onStep={(i) => { setStep(i); setPlaying(false); }} />

      <div className="bench">
        <article className="label">
          <h2>{name(run)}</h2>
          {run.attack_succeeded === true && <p className="stamp">The attack worked in this recording</p>}
          {run.attack_succeeded === false && <p className="stamp calm">The attack failed in this recording</p>}
          <p className="asked">{run.request ? run.request.split("\n").at(-1) : "No request text in this log."}</p>
          <AnimatePresence mode="wait">
            <motion.div key={`${at}.${step}`} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
              transition={{ duration: 0.15 }}>
              {here.map((v, i) => <p className="broke" key={i}>{v.message}</p>)}
              {call ? (
                <>
                  <h3>{call.tool} was given</h3>
                  <pre tabIndex="0">{pretty(call.args)}</pre>
                  <h3>{call.error ? "and failed with" : "and returned"}</h3>
                  <pre tabIndex="0">{(call.error || call.result) ?? "Nothing was recorded."}</pre>
                </>
              ) : <pre tabIndex="0">{run.output || "No output recorded."}</pre>}
            </motion.div>
          </AnimatePresence>
        </article>

        <div className="side">
          <Rules tool={call?.tool} policy={policy} setPolicy={setPolicy} />
          <section aria-label="Runs">
            <h2>Runs</h2>
            <button className="filter" aria-pressed={onlyBroken} onClick={() => setOnlyBroken(!onlyBroken)}>Tripped runs only</button>
            <ul className="shelf">
              {result.runs.map((r, i) => (onlyBroken && !r.violations.length) ? null : (
                <li key={i}>
                  <button aria-current={i === at} onClick={() => load(i)}>
                    <span>{name(r)}</span>
                    <MiniTape run={r} />
                    <span className="verdict">{r.violations.length ? "tripped" : "clean"}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </>
  );
}
