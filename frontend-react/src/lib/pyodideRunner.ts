import { apiFetch } from './api';

export interface CodeTestCase {
  input: string;
  expected: string;
  hidden?: boolean;
  points?: number;
}

export interface CodeRunResult {
  status: string;
  total_tests: number;
  passed_tests: number;
  score_earned: number;
  max_score: number;
  percentage: number;
  results: {
    test_number: number;
    input: string;
    expected: string;
    actual?: string;
    passed: boolean;
    error?: string;
  }[];
  error_message?: string;
  engine?: 'pyodide_wasm' | 'server_ast';
}

const WORKER_SCRIPT = `
let pyodideReadyPromise = null;
async function ensurePyodide() {
  if (!pyodideReadyPromise) {
    importScripts('https://cdn.jsdelivr.net/pyodide/v0.27.4/full/pyodide.js');
    pyodideReadyPromise = loadPyodide({ indexURL: 'https://cdn.jsdelivr.net/pyodide/v0.27.4/full/' });
  }
  return pyodideReadyPromise;
}

self.onmessage = async (event) => {
  const { code, tests } = event.data;
  try {
    const pyodide = await ensurePyodide();
    await pyodide.runPythonAsync(code);
    const out = [];
    for (let i = 0; i < tests.length; i++) {
      const tc = tests[i];
      try {
        const val = await pyodide.runPythonAsync(tc.input);
        const actual = String(val).trim();
        out.push({
          test_number: i + 1,
          input: tc.input,
          expected: String(tc.expected).trim(),
          actual,
          passed: actual === String(tc.expected).trim(),
        });
      } catch (err) {
        out.push({
          test_number: i + 1,
          input: tc.input,
          expected: String(tc.expected).trim(),
          actual: '',
          passed: false,
          error: String(err),
        });
      }
    }
    self.postMessage({ ok: true, results: out });
  } catch (err) {
    self.postMessage({ ok: false, error: String(err) });
  }
};
`;

async function runInPyodideWorker(code: string, tests: CodeTestCase[], timeoutMs = 4500): Promise<CodeRunResult> {
  return new Promise((resolve, reject) => {
    const blob = new Blob([WORKER_SCRIPT], { type: 'application/javascript' });
    const url = URL.createObjectURL(blob);
    const worker = new Worker(url);

    const timer = setTimeout(() => {
      worker.terminate();
      URL.revokeObjectURL(url);
      reject(new Error('Pyodide timeout: infinite loop or CDN unreachable'));
    }, timeoutMs);

    worker.onmessage = evt => {
      clearTimeout(timer);
      worker.terminate();
      URL.revokeObjectURL(url);
      if (!evt.data?.ok) {
        reject(new Error(evt.data?.error || 'Pyodide execution error'));
        return;
      }
      const results = evt.data.results || [];
      const passedCount = results.filter((r: any) => r.passed).length;
      const maxScore = tests.reduce((a, t) => a + (t.points || 10), 0);
      const earned = results.reduce((a: number, r: any, i: number) => a + (r.passed ? tests[i]?.points || 10 : 0), 0);
      resolve({
        status: 'success',
        total_tests: tests.length,
        passed_tests: passedCount,
        score_earned: earned,
        max_score: maxScore,
        percentage: maxScore > 0 ? Math.round((earned / maxScore) * 100) : 0,
        results,
        engine: 'pyodide_wasm',
      });
    };

    worker.onerror = () => {
      clearTimeout(timer);
      worker.terminate();
      URL.revokeObjectURL(url);
      reject(new Error('Pyodide Worker failed'));
    };

    worker.postMessage({ code, tests });
  });
}

export async function runPythonSampleTests(
  code: string,
  testCases: CodeTestCase[],
  tenantSlugOrId?: string | null
): Promise<CodeRunResult> {
  const visible = testCases.filter(t => !t.hidden);
  const sampleTests = visible.length > 0 ? visible : testCases.slice(0, 1);

  try {
    return await runInPyodideWorker(code, sampleTests, 5000);
  } catch {
    // Fallback to backend AST sandbox if offline or Pyodide CDN blocked
    const serverRes = await apiFetch<CodeRunResult>('/api/v1/coding/run', {
      method: 'POST',
      tenantSlugOrId: tenantSlugOrId || undefined,
      body: JSON.stringify({
        code,
        language: 'python',
        test_cases: sampleTests,
        run_hidden: false,
      }),
    });
    return { ...serverRes, engine: 'server_ast' };
  }
}
