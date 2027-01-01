import { useEffect, useRef, useState } from "react";
import { analyze, gate, getExample, listExamples, readFiles } from "./api.js";
import Check from "./Check.jsx";
import Cursor from "./Cursor.jsx";
import Gate from "./Gate.jsx";
import Guard from "./Guard.jsx";
import { Files } from "./Help.jsx";
import Lights from "./Lights.jsx";

const STARTER = { max_calls: {}, no_untrusted_values: {} };

function Picker({ label, files, onPick }) {
  return (
    <label className="picker">
      <span>{label}</span>
      <input type="file" multiple accept=".json,.jsonl" onChange={(e) => { onPick(e.target.files); e.target.value = ""; }} />
      <small>{files ? `${files.length} file${files.length > 1 ? "s" : ""} loaded` : "Choose .json or .jsonl"}</small>
    </label>
  );
}

export default function App() {
  const [mode, setMode] = useState("guard");
  const [examples, setExamples] = useState([]);
  const [files, setFiles] = useState(null);
  const [policy, setPolicyState] = useState(STARTER);
  const [checked, setChecked] = useState(null);
  const [sides, setSides] = useState({});
  const [gated, setGated] = useState(null);
  const [source, setSource] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const latest = useRef(0);

  // Only the newest request may update the page.
  const run = async (work, done) => {
    const ticket = ++latest.current;
    setBusy(true); setError("");
    try {
      const value = await work();
      if (ticket === latest.current) done(value);
    } catch (problem) {
      if (ticket === latest.current) setError(problem.message);
    } finally {
      if (ticket === latest.current) setBusy(false);
    }
  };

  const checkWith = (f, p, after) => run(() => analyze(f, p), (result) => {
    setFiles(f); setPolicyState(p); setChecked((old) => ({ result, key: after ? old.key : latest.current }));
  });
  const setPolicy = (p) => checkWith(files, p, true);
  const gateWith = (next) => {
    setSides(next);
    if (next.baseline && next.candidate) run(() => gate(next.baseline, next.candidate, {}), (r) => setGated({ result: r, key: latest.current }));
  };

  const openExample = (id) => run(() => getExample(id), (ex) => {
    setSource(ex); setMode(ex.kind);
    if (ex.kind === "check") checkWith(ex.files, ex.policy);
    else gateWith({ baseline: ex.baseline, candidate: ex.candidate });
  });

  useEffect(() => {
    listExamples().then(setExamples, (e) => setError(e.message));
  }, []);

  const pick = (list, then) => run(() => readFiles(list), (f) => { setSource(null); then(f); });
  const drop = (e) => {
    e.preventDefault();
    if (!e.dataTransfer.files.length || mode === "guard") return;
    if (mode === "check") pick(e.dataTransfer.files, (f) => checkWith(f, policy));
    else pick(e.dataTransfer.files, (f) => gateWith(sides.baseline && !sides.candidate ? { ...sides, candidate: f } : { baseline: f }));
  };
  const switchTo = (next) => {
    setMode(next);
    setError("");
    const other = examples.find((x) => x.kind === next);
    const seen = next === "gate" ? gated : next === "check" ? checked : true;
    if (!seen && other) openExample(other.id);
    else setSource(null);
  };

  return (
    <div onDragOver={(e) => e.preventDefault()} onDrop={drop}>
      <Cursor />
      <header>
        <h1>AgentGuard</h1>
        <nav aria-label="Mode">
          <button aria-pressed={mode === "guard"} onClick={() => switchTo("guard")}>Your agent</button>
          <button aria-pressed={mode === "check"} onClick={() => switchTo("check")}>Check runs</button>
          <button aria-pressed={mode === "gate"} onClick={() => switchTo("gate")}>Release gate</button>
        </nav>
        <Lights />
      </header>
      <main aria-busy={busy}>
        {mode === "guard" && <Guard />}
        {mode !== "guard" && <div className="intro">
          <p className="lede">{mode === "check"
            ? "Play back what your agent did. A switch trips where a rule would have stopped it."
            : "Compare the agent you run today with the one you want to ship."}</p>
          <div className="loaders">
            {mode === "check"
              ? <Picker label="Your run logs" files={source ? null : files} onPick={(l) => pick(l, (f) => checkWith(f, policy))} />
              : (
                <>
                  <Picker label="Runs today" files={source ? null : sides.baseline} onPick={(l) => pick(l, (f) => gateWith({ ...sides, baseline: f }))} />
                  <Picker label="Runs to ship" files={source ? null : sides.candidate} onPick={(l) => pick(l, (f) => gateWith({ ...sides, candidate: f }))} />
                </>
              )}
            {examples.filter((x) => x.kind === mode).map((x) => (
              <button key={x.id} className="solid" onClick={() => openExample(x.id)}>Real example: {x.title}</button>
            ))}
          </div>
          <Files key={mode} mode={mode} />
          {source && <p className="source"><strong>{source.title}{/[?!.]$/.test(source.title) ? "" : "."}</strong> {source.about} Source: {source.source}</p>}
          {error && <p className="problem" role="alert">{error}</p>}
        </div>}
        {mode === "check" && checked && <Check key={checked.key} result={checked.result} policy={policy} setPolicy={setPolicy} />}
        {mode === "gate" && gated && <Gate key={gated.key} result={gated.result} />}
        {busy && <p className="busy" role="status">Reading…</p>}
      </main>
    </div>
  );
}
