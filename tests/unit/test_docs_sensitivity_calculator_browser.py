"""Exercise the real calculator, downloads and Pyodide worker in Chromium."""

import json
import os
import shutil
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def calculator_url(tmp_path_factory):
    """Serve actual page markup, styles, source bundle and static scenarios."""
    from docs.sensitivity_calculator_bundle import on_post_build
    site = tmp_path_factory.mktemp("sensitivity-site")
    docs = ROOT / "docs"
    for directory in ("javascripts", "stylesheets"):
        shutil.copytree(docs / directory, site / directory)
    (site / "assets").mkdir()
    for filename in ("sensitivity-datasets.json", "sensitivity-demo-assessments.json"):
        shutil.copy(docs / "assets" / filename, site / "assets" / filename)
    on_post_build(SimpleNamespace(site_dir=str(site)))
    source = (docs / "reference/data-sensitivity-assessment.md").read_text()
    markup = source[source.index('<div class="sensitivity-calculator"'):source.index('\n<details class="sensitivity-calculator__methodology"')]
    (site / "index.html").write_text(
        '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<link rel="stylesheet" href="stylesheets/brand-tokens.css">'
        '<link rel="stylesheet" href="stylesheets/sensitivity-calculator.css">'
        '<style>html{font:16px Segoe UI,sans-serif}body{margin:16px}.md-button{padding:.5rem}</style>'
        '</head><body>' + markup + '<script src="javascripts/sensitivity-calculator.js"></script></body></html>')
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(site)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    thread.join()
    server.server_close()


@pytest.fixture(scope="module")
def chromium():
    """Use the same installed Chromium-family browser as other repository tests."""
    playwright = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("FABRICOPS_BROWSER") or shutil.which("chromium") or shutil.which("google-chrome")
    if not executable:
        pytest.skip("Install Chromium or set FABRICOPS_BROWSER.")
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=executable, headless=True,
                                          args=["--no-sandbox", "--disable-dev-shm-usage", "--ignore-certificate-errors"])
        yield browser
        browser.close()


def test_actual_worker_download_privacy_preview_and_recovery(chromium, calculator_url):
    """Verify uploaded content stays local and the downloaded file is complete."""
    from playwright.sync_api import expect
    expect.set_options(timeout=90000)
    with chromium.new_context(accept_downloads=True, viewport={"width": 1280, "height": 900}) as context:
        requests = []
        context.on("request", lambda request: requests.append((request.url, request.method, request.post_data)))
        page = context.new_page()
        page.set_default_timeout(90000)
        page.add_init_script('''const originalPostMessage = Worker.prototype.postMessage;
            Worker.prototype.postMessage = function(message, ...args) {
                if (message.action === "prepare_assessment" && window.failNextPrepare) {
                    window.failNextPrepare = false;
                    setTimeout(() => this.onmessage({data: {error: "Simulated preparation failure"}}), 0);
                    return;
                }
                return originalPostMessage.call(this, message, ...args);
            };
            Object.defineProperty(navigator, "clipboard", {
            get() { throw new Error("Clipboard must never be accessed"); }
        });''')
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(calculator_url)
        expect(page.locator("#sensitivity-privacy")).to_contain_text("Your data stays in your browser.")
        expect(page.locator("#sensitivity-privacy")).to_contain_text("does not call an AI provider")
        raw = "RAW_PRIVATE_SENTINEL_7281"
        csv = "secret,amount\n" + f"{raw},1\n" * 10 + "LAST_PRIVATE_SENTINEL_192,1001\n"
        upload = page.locator("[data-dataset-file]")
        upload.set_input_files({"name": "private.csv", "mimeType": "text/csv", "buffer": csv.encode()})
        button = page.locator("[data-download-ai-prompt]")
        expect(button).to_have_text("Download assessment prompt (.md)")
        expect(button).to_be_enabled()
        expect(page.locator("[data-sample-rows] tbody tr")).to_have_count(10)
        expect(page.locator("[data-results]")).to_contain_text("11")
        expect(page.locator("[data-results]")).to_contain_text("1001")
        expect(page.locator("[data-results]")).to_contain_text("Types inferred from CSV values")
        # Keyboard activation exercises the native button and focus path.
        button.focus()
        with page.expect_download() as pending:
            page.keyboard.press("Enter")
        download = pending.value
        assert download.suggested_filename == "sensitivity-assessment-prompt.md"
        prompt = Path(download.path()).read_text()
        assert raw not in prompt and "LAST_PRIVATE_SENTINEL_192" not in prompt
        assert csv not in prompt
        for required in ("response_schema", "schema_version", "assessment_id", "Markdown table",
                         "dataset classification summary", "sensitivity-assessment-response.json", "json code block"):
            assert required in prompt
        # Exact equality with canonical request generation proves no instructions/schema were lost.
        from docs._tools.sensitivity_calculator import handle_message
        loaded = json.loads(handle_message(json.dumps({"action": "dataset", "text": csv})))
        exchange = json.loads(handle_message(json.dumps({"action": "prepare_assessment", "profile": loaded["profile"],
            "dataset": "private.csv", "description": "Uploaded CSV; business meaning not supplied.",
            "definitions": {}, "sensitive_linkage": None})))
        # Assessment IDs are freshly generated; compare everything else after normalising the ID.
        import re
        def normalise(text):
            return re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27,}", "ASSESSMENT_ID", text)
        assert normalise(prompt) == normalise(exchange["prompt"])
        # Download failures remain recoverable and do not require permissions.
        page.evaluate('''() => { window.originalCreate = URL.createObjectURL;
            URL.createObjectURL = () => { throw new Error("Simulated download failure"); }; }''')
        button.click()
        expect(page.locator("[data-ai-download-status]")).to_contain_text("Couldn’t download")
        expect(button).to_be_enabled()
        page.evaluate("() => { URL.createObjectURL = window.originalCreate; }")
        with page.expect_download():
            button.click()
        # Readability and isolated table scroll at the required narrow viewport.
        page.set_viewport_size({"width": 320, "height": 800})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        button.focus()
        page.keyboard.press("Tab")
        page.keyboard.press("Shift+Tab")
        expect(button).to_be_focused()
        assert button.evaluate("node => getComputedStyle(node).outlineStyle") != "none"
        # Preparation failures also restore the button and allow a fresh request.
        upload.set_input_files({"name": "retry.csv", "mimeType": "text/csv", "buffer": csv.encode()})
        expect(button).to_be_enabled()
        page.evaluate("window.failNextPrepare = true")
        button.click()
        expect(page.locator("[data-ai-download-status]")).to_contain_text("Couldn’t prepare the assessment prompt. Simulated preparation failure")
        expect(button).to_be_enabled()
        with page.expect_download():
            button.click()
        # A source change in the same event turn must invalidate the pending prompt.
        upload.set_input_files({"name": "before.csv", "mimeType": "text/csv", "buffer": csv.encode()})
        expect(button).to_be_enabled()
        stale_downloads = []
        page.on("download", lambda download: stale_downloads.append(download))
        page.evaluate('''() => {
            document.querySelector("[data-download-ai-prompt]").click();
            const transfer = new DataTransfer();
            transfer.items.add(new File(["fresh_column\\n42\\n"], "after.csv", {type: "text/csv"}));
            const input = document.querySelector("[data-dataset-file]");
            input.files = transfer.files;
            input.dispatchEvent(new Event("change"));
        }''')
        expect(page.locator("[data-profile-name]")).to_have_text("after.csv")
        expect(button).to_be_enabled()
        assert not stale_downloads
        # The profiler accepts wider data than the assessment builder. Report the
        # actual prompt-size limit, rather than blaming download permissions.
        wide_csv = ",".join(f"column_{i}" for i in range(500)) + "\n" + ",".join(["1"] * 500) + "\n"
        upload.set_input_files({"name": "wide.csv", "mimeType": "text/csv", "buffer": wide_csv.encode()})
        expect(button).to_be_enabled()
        button.click()
        expect(page.locator("[data-ai-download-status]")).to_contain_text("200,000-character request limit. No columns were assessed")
        expect(page.locator("[data-ai-download-status]")).not_to_contain_text("browser allows downloads")
        expect(button).to_be_enabled()
        accepted_csv = ",".join(f"column_{i}" for i in range(150)) + "\n" + ",".join(["1"] * 150) + "\n"
        upload.set_input_files({"name": "150-columns.csv", "mimeType": "text/csv", "buffer": accepted_csv.encode()})
        expect(button).to_be_enabled()
        with page.expect_download() as wide_download:
            button.click()
        wide_prompt = Path(wide_download.value.path()).read_text()
        assert all(f'"column_name": "column_{i}"' in wide_prompt for i in range(150))
        # Oversize input is rejected before worker processing; old results cannot be downloaded.
        upload.set_input_files({"name": "too-large.csv", "mimeType": "text/csv", "buffer": b"a\n" + b"x" * (2 * 1024 * 1024)})
        expect(page.locator(".sensitivity-calculator__status")).to_contain_text("2 MiB")
        expect(button).to_be_disabled()
        upload.set_input_files({"name": "bad.csv", "mimeType": "text/csv", "buffer": b"a,b\n1\n"})
        expect(page.locator(".sensitivity-calculator__status")).to_contain_text("Expected 2")
        upload.set_input_files({"name": "encoding.csv", "mimeType": "text/csv", "buffer": b"a\n\xff\n"})
        expect(page.locator(".sensitivity-calculator__status")).to_contain_text("Save it as UTF-8")
        # Existing examples remain usable after upload errors and have fresh prompts.
        page.locator(".sensitivity-calculator__examples summary").click()
        page.get_by_role("button", name="Inspect", exact=False).first.click()
        expect(button).to_be_enabled()
        with page.expect_download() as example_download:
            button.click()
        assert "private.csv" not in Path(example_download.value.path()).read_text()
        assert not errors
        assert all(method == "GET" and body is None for _, method, body in requests)
        assert all(raw not in url and "LAST_PRIVATE_SENTINEL_192" not in url for url, _, _ in requests)
        assert all(url.startswith((calculator_url, "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/")) for url, _, _ in requests)
        assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
