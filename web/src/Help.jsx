import { useEffect, useState } from "react";
import { getHook } from "./api.js";
import samples from "./samples.json";

const WINDOWS = navigator.userAgent.includes("Windows");
const FOLDERS = [
  ["Claude Code", ".claude/projects"],
  ["pi", ".pi/agent/sessions"],
  ["Codex", ".codex/sessions"],
];
const where = (path, windows) => (windows ? `%USERPROFILE%\\${path.replaceAll("/", "\\")}` : `~/${path}`);

export function Copy({ text, what }) {
  const [said, setSaid] = useState("Copy");
  const copy = () => navigator.clipboard.writeText(text).then(() => setSaid("Copied"), () => setSaid("Select the text and copy it"));
  return <button className="copy" onClick={copy} onBlur={() => setSaid("Copy")} aria-label={`${said} ${what}`}>{said}</button>;
}

export function Start() {
  return (
    <div className="start">
      <p className="lede">Stop your coding agent before it deletes something you need.</p>
      <p>AgentGuard reads the commands an AI agent wants to run and trips on the dangerous ones. It runs on your computer and sends nothing anywhere.</p>
      <ol aria-label="What to do here">
        <li><a href="#try"><strong>Try a command</strong><span>Type one and watch the breakers.</span></a></li>
        <li><a href="#audit"><strong>Check what your agent already did</strong><span>One button. No files to find.</span></a></li>
        <li><a href="#protect"><strong>Protect it from now on</strong><span>Copy one setting into your agent.</span></a></li>
      </ol>
    </div>
  );
}

/* For anyone who would rather pick files by hand. */
export function Where() {
  const [windows, setWindows] = useState(WINDOWS);
  return (
    <details className="where">
      <summary>Where are these files?</summary>
      <div className="systems">
        <button aria-pressed={windows} onClick={() => setWindows(true)}>Windows</button>
        <button aria-pressed={!windows} onClick={() => setWindows(false)}>Mac or Linux</button>
      </div>
      <dl>
        {FOLDERS.map(([agent, path]) => (
          <div key={agent}>
            <dt>{agent}</dt>
            <dd><code>{where(path, windows)}</code> <Copy text={where(path, windows)} what={`the ${agent} folder`} /></dd>
          </div>
        ))}
      </dl>
      <p>{windows ? "In the file window, paste the folder into the address bar and press Enter." : "In the file window, press Cmd+Shift+G on a Mac, or Ctrl+L on Linux, and paste the folder."} Pick the .jsonl files inside.</p>
    </details>
  );
}

export function Protect() {
  const [agents, setAgents] = useState([]);
  const [picked, setPicked] = useState("claude");
  useEffect(() => { getHook().then((h) => setAgents(h.agents), () => {}); }, []);
  const agent = agents.find((a) => a.id === picked);
  const file = agent && where(agent.file, WINDOWS);
  const inspect = 'python -m agentguard inspect "git reset --hard"';
  return (
    <section id="protect" className="protect" aria-labelledby="protect-title">
      <h2 id="protect-title">3. Protect it from now on</h2>
      <p>Your agent then asks AgentGuard before it runs a command. Which agent do you use?</p>
      <div className="agents" role="group" aria-label="Agent">
        {agents.map((a) => <button key={a.id} aria-pressed={a.id === picked} onClick={() => setPicked(a.id)}>{a.name}</button>)}
      </div>
      {agent && (
        <>
          <ol>
            <li>Open <code>{file}</code> <Copy text={file} what="the settings file path" />. Create it if it is not there.</li>
            <li>Paste this in. If the file already has settings, add only the <code>hooks</code> part. <Copy key={agent.id} text={agent.settings} what="the settings" />
              <pre tabIndex="0">{agent.settings}</pre></li>
            <li>{agent.after}</li>
          </ol>
          <p className="warn">{agent.note} To undo it, remove what you pasted.</p>
        </>
      )}
      <details className="other">
        <summary>A different agent or script?</summary>
        <p>Ask before each command. It exits with 0 to run, 1 to ask you first and 2 to block.</p>
        <pre tabIndex="0">{inspect}</pre>
      </details>
    </section>
  );
}

const HELP = {
  check: {
    title: "What do I put here?",
    lines: [
      "A record of what your agent did, as a .json or .jsonl file.",
      "Using Claude Code, pi or Codex? Their saved sessions work as they are.",
      "Built your own agent with the OpenAI or Anthropic library? Save its message list to a .json file.",
    ],
  },
  gate: {
    title: "What do I put here?",
    lines: [
      "Two sets of test results: one from the agent you run today, one from the agent you want to ship.",
      "Each result needs a pass or fail mark. Run the same test tasks with both agents.",
      "Each line of the sample is one task. Results from tau-bench, tau2 and AgentDojo work as they are.",
    ],
  },
};

export function Files({ mode }) {
  const help = HELP[mode];
  const sample = samples[mode];
  return (
    <details className="where">
      <summary>{help.title}</summary>
      {help.lines.map((line) => <p key={line}>{line}</p>)}
      {mode === "check" && <Where />}
      <p><a className="solid" download={sample.file} href={`data:application/json;charset=utf-8,${encodeURIComponent(sample.text)}`}>Download a sample file</a></p>
      <pre tabIndex="0">{sample.text}</pre>
    </details>
  );
}
