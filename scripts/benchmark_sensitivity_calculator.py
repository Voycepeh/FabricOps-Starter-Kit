"""Benchmark exact CSV profiling in the actual Pyodide browser Web Worker.

Requires Playwright and Chromium. Inputs and the temporary site stay under work/.
The upload limit is overridden ONLY in this benchmark's worker to test headroom.
"""

import argparse
import json
import shutil
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def make_csv(shape, budget):
    """Return deterministic complete synthetic records near the target byte size."""
    if shape == "tall":
        header, row = "value\n", "1\n"
    elif shape == "wide":
        header = ",".join(f"c{i}" for i in range(500)) + "\n"
        row = ",".join(["12"] * 500) + "\n"
    elif shape == "mixed":
        header, row = "account,balance,active,day\n", "001,1234.56,true,2024-02-29\n"
    elif shape == "long-string":
        header, row = "notes\n", "word " * 20000 + "\n"
    else:
        # Fixed width unique identifiers exercise distinct-set memory.
        count = (budget - len("identifier\n")) // 17
        return "identifier\n" + "".join(f"id-{i:013d}\n" for i in range(count)), count, 1
    count = (budget - len(header)) // len(row)
    return header + row * count, count, 500 if shape == "wide" else 4 if shape == "mixed" else 1


def main():
    """Print browser timing and Wasm linear-memory high-water evidence as JSON."""
    from playwright.sync_api import sync_playwright
    from docs.sensitivity_calculator_bundle import on_post_build

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", default=shutil.which("chromium") or shutil.which("google-chrome"))
    parser.add_argument("--sizes", nargs="+", type=int, default=[2, 4, 8], help="Target MiB per shape")
    parser.add_argument("--output", type=Path, help="Optional JSON result path under work/")
    args = parser.parse_args()
    (ROOT / "work").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "work") as temporary:
        site = Path(temporary)
        (site / "javascripts").mkdir()
        worker = (ROOT / "docs/javascripts/sensitivity-calculator-worker.js").read_text()
        worker += '''
const productionHandler = self.onmessage;
self.onmessage = async event => {
  if (event.data.benchmarkInit) {
    runtime ??= start();
    const python = await runtime;
    python.runPython("import sensitivity_calculator; sensitivity_calculator.MAX_UPLOAD_BYTES = 16 * 1024 * 1024");
    self.postMessage({ready: true, heapBytes: python._module.HEAPU8.buffer.byteLength});
    return;
  }
  const began = performance.now();
  await productionHandler(event);
  const python = await runtime;
  self.postMessage({metrics: {workerMs: performance.now() - began,
    heapBytes: python._module.HEAPU8.buffer.byteLength}});
};
'''
        (site / "javascripts/benchmark-worker.js").write_text(worker)
        (site / "index.html").write_text("<!doctype html><title>Local profiler benchmark</title>")
        on_post_build(SimpleNamespace(site_dir=str(site)))
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(site)))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        results = []
        try:
            with sync_playwright() as runtime:
                browser = runtime.chromium.launch(executable_path=args.browser, headless=True,
                    args=["--no-sandbox", "--disable-dev-shm-usage", "--ignore-certificate-errors"])
                page = browser.new_page()
                page.set_default_timeout(180000)
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                for size in args.sizes:
                    for shape in ("tall", "wide", "mixed", "high-cardinality", "long-string"):
                        text, rows, columns = make_csv(shape, size * 1024 * 1024)
                        # Fresh worker per input: heap growth from prior cases cannot bias results.
                        baseline = page.evaluate('''async () => {
                          window.worker = new Worker("javascripts/benchmark-worker.js");
                          return new Promise((resolve, reject) => {
                            worker.onerror = event => reject(new Error(event.message));
                            worker.onmessage = event => resolve(event.data);
                            worker.postMessage({benchmarkInit: true});
                          });
                        }''')
                        measured = page.evaluate('''text => new Promise((resolve, reject) => {
                          const began = performance.now();
                          const timer = setTimeout(() => { worker.terminate(); reject(new Error("180 s benchmark timeout")); }, 180000);
                          let response;
                          worker.onmessage = ({data}) => {
                            if (!data.metrics) { response = data; return; }
                            clearTimeout(timer);
                            resolve({...data.metrics, roundTripMs: performance.now() - began,
                              profiledRows: response.profile?.profile?.[0]?.row_count,
                              error: response.error || null});
                            worker.terminate();
                          };
                          worker.postMessage({action: "dataset", text});
                        })''', text)
                        result = {"shape": shape, "targetMiB": size, "bytes": len(text.encode()),
                                  "rows": rows, "columns": columns, "baselineHeapBytes": baseline["heapBytes"], **measured}
                        results.append(result)
                        print(json.dumps(result), flush=True)
                        if result["error"] or result["profiledRows"] != rows:
                            raise RuntimeError("Benchmark returned an error or incomplete profile")
                report = {"browser": browser.version, "pyodide": "0.27.7", "results": results,
                          "memoryMetric": "Wasm linear memory after profiling; grows but does not shrink; excludes JS heap and browser overhead"}
                browser.close()
                if args.output:
                    args.output.write_text(json.dumps(report, indent=2) + "\n")
        finally:
            server.shutdown()
            thread.join()
            server.server_close()


if __name__ == "__main__":
    main()
