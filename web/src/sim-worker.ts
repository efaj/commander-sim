/// <reference lib="webworker" />

const PYODIDE_INDEX_URL = 'https://cdn.jsdelivr.net/pyodide/v0.27.5/full/';

interface PyodideInterface {
  loadPackage(packages: string | string[]): Promise<void>;
  unpackArchive(buffer: ArrayBuffer, format: string): void;
  runPythonAsync(code: string): Promise<unknown>;
  globals: {
    set(key: string, value: unknown): void;
    get(key: string): unknown;
  };
}

type WorkerRequest =
  | { id: number; type: 'init' }
  | { id: number; type: 'parse'; text: string }
  | { id: number; type: 'simulate'; payloadJson: string }
  | { id: number; type: 'simulate_pod'; payloadJson: string };

let pyodideReady: Promise<PyodideInterface> | null = null;

function postStatus(message: string): void {
  self.postMessage({ type: 'status', message });
}

async function ensurePyodide(): Promise<PyodideInterface> {
  if (pyodideReady) return pyodideReady;
  pyodideReady = (async () => {
    postStatus('Loading Python WebAssembly runtime (first run only, ~8 MB cached)...');
    const mod = (await import(/* @vite-ignore */ `${PYODIDE_INDEX_URL}pyodide.mjs`)) as {
      loadPyodide(opts: { indexURL: string }): Promise<PyodideInterface>;
    };
    const py = await mod.loadPyodide({ indexURL: PYODIDE_INDEX_URL });

    postStatus('Loading pydantic package...');
    await py.loadPackage('pydantic');

    postStatus('Loading commander_sim engine...');
    const zipResp = await fetch('/py/commander_sim.zip');
    if (!zipResp.ok) {
      throw new Error(`Failed to fetch /py/commander_sim.zip (HTTP ${zipResp.status})`);
    }
    const zipBuf = await zipResp.arrayBuffer();
    py.unpackArchive(zipBuf, 'zip');
    await py.runPythonAsync(`
import sys
if "." not in sys.path:
    sys.path.insert(0, ".")
from commander_sim.browser_entry import (
    parse_deck_input_json,
    run_browser_pod_simulation_json,
    run_browser_simulation_json,
)
`);
    postStatus('Simulator runtime ready.');
    return py;
  })().catch((err) => {
    pyodideReady = null;
    throw err;
  });
  return pyodideReady;
}

self.addEventListener('message', async (event: MessageEvent<WorkerRequest>) => {
  const msg = event.data;
  try {
    const py = await ensurePyodide();
    if (msg.type === 'init') {
      self.postMessage({ id: msg.id, type: 'result', data: { ready: true } });
      return;
    }
    if (msg.type === 'parse') {
      py.globals.set('_cs_raw_text', msg.text);
      const out = String(await py.runPythonAsync('parse_deck_input_json(_cs_raw_text)'));
      self.postMessage({ id: msg.id, type: 'result', data: JSON.parse(out) });
      return;
    }
    if (msg.type === 'simulate') {
      py.globals.set('_cs_payload_json', msg.payloadJson);
      const out = String(await py.runPythonAsync('run_browser_simulation_json(_cs_payload_json)'));
      self.postMessage({ id: msg.id, type: 'result', data: JSON.parse(out) });
      return;
    }
    if (msg.type === 'simulate_pod') {
      py.globals.set('_cs_payload_json', msg.payloadJson);
      const out = String(await py.runPythonAsync('run_browser_pod_simulation_json(_cs_payload_json)'));
      self.postMessage({ id: msg.id, type: 'result', data: JSON.parse(out) });
      return;
    }
  } catch (err) {
    self.postMessage({
      id: msg.id,
      type: 'error',
      error: err instanceof Error ? err.message : String(err),
    });
  }
});
