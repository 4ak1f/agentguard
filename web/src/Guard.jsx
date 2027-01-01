import { useEffect, useRef, useState } from "react";
import { getIncidents, getMeasured, inspectCommand, readFiles, scanFiles } from "./api.js";
import Line from "./Line.jsx";
import Panel from "./Panel.jsx";

const WORDS = { pass: "Runs", ask: "Asks you first", deny: "Stopped", "": "" };
const RULES = {
  discard_work: "Would throw away uncommitted work",
  history_rewrite: "Would rewrite history on the remote",
  destructive_script: "Writes a script that deletes a protected folder",
  destructive_delete: "Recursive delete of a protected folder",
  loop: "Same result again and again",
};
const number = (n) => n.toLocaleString("en-US");

/* The line everything feeds: type any command and see what the guard would do with it. */
function Head() {
  const [command, setCommand] = useState("rm -rf $BUILD_DIR/");
  const [answer, setAnswer] = useState(null);
  const [problem, setProblem] = useState("");
  const [incidents, setIncidents] = useState([]);
  const [story, setStory] = useState(null);

  useEffect(() => { getIncidents().then(setIncidents, (e) => setProblem(e.message)); }, []);
  useEffect(() => {
    let current = true;
    const timer = setTimeout(() => inspectCommand(command).then(
      (a) => { if (current) { setAnswer({ ...a, command }); setProblem(""); } },
      (e) => current && setProblem(e.message),
    ), 120);
    return () => { current = false; clearTimeout(timer); };
  }, [command]);

  const verdict = answer?.command === command ? answer.verdict : "";
  // The switches keep their last position while the next answer is on its way.
  const findings = answer?.findings || [];
  return (
    <section aria-label="Try a command">
      <div className={`head ${verdict}`}>
        <label htmlFor="command">On the line: a command your agent wants to run</label>
        <input id="command" type="text" value={command} spellCheck="false" autoComplete="off" autoCapitalize="off"
          onChange={(e) => { setCommand(e.target.value); setStory(null); }} />
        <p className="say" role="status"><strong>{WORDS[verdict]}</strong> {verdict === "pass" ? "No built-in rule objects." : verdict ? answer.findings.map((f) => f.message).join("; ") : ""}</p>
      </div>
      <Panel findings={findings} onTry={(sample) => { setCommand(sample); setStory(null); }} />
      {problem && <p className="problem" role="alert">{problem}</p>}
      <h2 className="lead">Commands from deletions people reported</h2>
      <ul className="reports">
        {incidents.map((item) => (
          <li key={item.issue}>
            <button aria-pressed={story?.issue === item.issue} onClick={() => { setStory(item); setCommand(item.command); }}>
              <code>{item.command}</code>
              <span>{item.caught ? "" : "Gets through"}</span>
            </button>
          </li>
        ))}
      </ul>
      {story && (
        <p className="story">{story.story}{story.caught ? "" : " No rule that reads commands can stop this one: it needs a sandbox."}{" "}
          <a href={story.url} target="_blank" rel="noreferrer">Read issue {story.issue}</a></p>
      )}
    </section>
  );
}

const fromMeasured = (data) => ({
  name: "measured",
  total: data.calls,
  marks: data.marks.map(([at, rule]) => ({ at, verdict: "ask", label: RULES[rule] || rule })),
});
const fromSession = (s) => ({
  name: s.name,
  total: s.size,
  calls: s.calls,
  marks: s.calls.flatMap((c, at) => (c.verdict === "pass" ? [] : [{ at, verdict: c.verdict, label: c.reasons.join("; ") }])),
});

export default function Guard() {
  const [measured, setMeasured] = useState(null);
  const [report, setReport] = useState(null);
  const [at, setAt] = useState(0);
  const [picked, setPicked] = useState(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const latest = useRef(0);

  useEffect(() => { getMeasured().then(setMeasured, (e) => setProblem(e.message)); }, []);

  const load = async (list) => {
    const ticket = ++latest.current;
    setBusy(true); setProblem("");
    try {
      const result = await scanFiles(await readFiles(list));
      if (ticket === latest.current) { setReport(result); setAt(0); setPicked(null); }
    } catch (error) {
      if (ticket === latest.current) setProblem(error.message);
    } finally {
      if (ticket === latest.current) setBusy(false);
    }
  };

  const session = report?.sessions[Math.min(at, report.sessions.length - 1)];
  const reel = session ? fromSession(session) : measured && fromMeasured(measured);
  const mark = reel?.marks.find((m) => m.at === picked);
  const call = session?.calls[picked];

  return (
    <div onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => { e.preventDefault(); e.stopPropagation(); if (e.dataTransfer.files.length) load(e.dataTransfer.files); }}>
      <Head />
      <section className="audit" aria-label="Audit sessions">
        <div className="tally">
          {report ? (
            <>
              <p className="big">{number(report.totals.deny + report.totals.ask)}</p>
              <p className="means">calls to look at, out of {number(report.totals.calls)} in {number(report.totals.sessions)} session{report.totals.sessions === 1 ? "" : "s"}. {report.totals.deny} would be stopped.
                {report.totals.unreadable > 0 && ` ${report.totals.unreadable} file(s) could not be read and were not checked.`}</p>
            </>
          ) : measured && (
            <>
              <p className="big">{measured.marks.length}</p>
              <p className="means">interruptions in {number(measured.calls)} real tool calls from {number(measured.sessions)} public coding sessions, and none of them denied. The wire shows where they fell.</p>
            </>
          )}
          <label className="picker">
            <span>Audit your own sessions</span>
            <input type="file" multiple accept=".json,.jsonl" onChange={(e) => { load(e.target.files); e.target.value = ""; }} />
            <small>Claude Code, pi or Codex .jsonl files. They stay on this computer.</small>
          </label>
          {report && <button className="solid" onClick={() => { setReport(null); setPicked(null); }}>Back to the measured sessions</button>}
          {busy && <p role="status">Reading…</p>}
          {problem && <p className="problem" role="alert">{problem}</p>}
          <div className="detail" aria-live="polite">
            {mark ? (
              <>
                <h3>Call {number(mark.at + 1)}</h3>
                <p>{mark.label}</p>
                {call && <pre tabIndex="0">{call.tool}: {call.text}</pre>}
              </>
            ) : reel?.marks.length ? <p>Pick a trip on the wire.</p> : <p>Nothing to stop in this one.</p>}
          </div>
          {report && report.sessions.length > 1 && (
            <ul className="shelf" aria-label="Sessions">
              {report.sessions.map((s, i) => (
                <li key={i}>
                  <button aria-current={i === at} onClick={() => { setAt(i); setPicked(null); }}>
                    <span>{s.name}</span><span className="verdict">{s.flagged || "clean"}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        {reel && <Line total={reel.total} marks={reel.marks} picked={picked} onPick={setPicked}
          label={`${number(reel.total)} tool calls with ${reel.marks.length} trips`} />}
      </section>
    </div>
  );
}
