async function call(path, body) {
  let response;
  try {
    response = await fetch(path, body && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("The AgentGuard server is not answering. Start it with: python -m agentguard serve");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `The server answered ${response.status}.`);
  return data;
}

export const listExamples = () => call("api/examples");
export const getExample = (id) => call(`api/examples/${id}`);
export const analyze = (files, policy) => call("api/analyze", { files, policy });
export const gate = (baseline, candidate, options) => call("api/gate", { baseline, candidate, options });

const LIMIT = 60 * 1024 * 1024;

export async function readFiles(list) {
  const files = [...list].filter((f) => /\.jsonl?$/i.test(f.name));
  if (!files.length) throw new Error("Choose .json or .jsonl files.");
  if (files.reduce((sum, f) => sum + f.size, 0) > LIMIT)
    throw new Error("That is over 60 MB. Use the command line for sets this large.");
  return Promise.all(files.map(async (f) => ({ name: f.name, text: await f.text() })));
}

export const getIncidents = () => call("api/incidents");
export const getMeasured = () => call("api/measured");
export const inspectCommand = (command) => call("api/inspect", { command });
export const scanFiles = (files) => call("api/scan", { files });
export const getLocal = () => call("api/local");
export const scanLocal = () => call("api/scan-local", {});
export const getHook = () => call("api/hook");
