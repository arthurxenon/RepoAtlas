"""Run with python -m tools.browser_impact . <second repository>."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

from repotrellis.symbol_api import Snapshot


def check(browser, root, fixture=False):
    snapshot = Snapshot(root.resolve(), 3000)
    edge = next(e for e in snapshot.analysis.resolved["file"].edges
                if not snapshot.analysis.files[e["source"]]["is_test"] or fixture)
    source, target = edge["source"], edge["target"]
    proc = subprocess.Popen([sys.executable, "-m", "repotrellis", "serve", str(root),
                             "--no-browser", "--port", "0"], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    page = browser.new_page()
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        page.goto(proc.stdout.readline().split()[-1])
        page.wait_for_selector("#file-list .file-row")
        page.uncheck("#hide-tests")
        page.uncheck("#hide-config")
        page.fill("#file-search", source)
        page.locator("#file-list .file-row").first.click()
        page.locator("#detail button").filter(has_text="Impact Analysis").click()
        page.select_option("#a-mode", "path")
        page.fill("#a-query", target)
        page.select_option("#a-end", target)
        page.click("#analysis-form .primary")
        page.click(".witness .text-button")
        page.wait_for_selector("#source-code .current")
        page.keyboard.press("Escape")
        with page.expect_download() as download:
            page.get_by_text("Export all JSON").click()
        assert json.loads(download.value.path().read_text())["items"][0]["path"] == [source, target]
        page.locator(".witness .detail-link").last.click()
        assert page.inner_text("#detail .detail-path") == target
        page.locator("#detail button").filter(has_text="Impact Analysis").click()
        page.select_option("#a-mode", "impact")
        page.click("#analysis-form .primary")
        page.wait_for_selector("#a-output summary")
        page.select_option('[aria-label="Display category"]', "test")
        if fixture:
            assert "test_client.py" in page.inner_text("#a-output")
        page.click("#analysis-close")
        page.click("#diagnostic-button")
        page.get_by_text("Connectivity & recursion").click()
        page.get_by_text("calls · top fanIn").click()
        page.locator("#a-output details").nth(2).locator("button").first.click()
        page.wait_for_selector("#sym-stage svg")
        page.check("#sym-is_test")
        page.check("#sym-is_config")
        page.wait_for_selector("#sym-stage svg")
        if fixture:
            page.fill("#sym-q", "root")
            page.locator("#sym-list button").filter(has_text="root").first.click()
            page.locator("#sym-detail h2").filter(has_text="root").wait_for()
        page.locator("#sym-detail button").filter(has_text="Impact Analysis").click()
        page.select_option("#a-direction", "downstream")
        page.click("#analysis-form .primary")
        page.get_by_text("Export all JSON").wait_for()
        if fixture:
            page.select_option("#a-mode", "path")
            page.fill("#a-query", "tail")
            page.wait_for_selector("#a-end option", state="attached")
            page.click("#analysis-form .primary")
            page.get_by_text("No path found", exact=False).wait_for()
            page.check("#a-candidates")
            page.click("#analysis-form .primary")
            page.wait_for_selector(".witness .candidate")
            page.click(".witness .text-button")
            assert "alt()" in page.inner_text("#source-code .current")
            page.keyboard.press("Escape")
            page.locator(".witness .detail-link").last.click()
            page.locator("#sym-detail h2").filter(has_text="tail").wait_for()
        assert not errors, errors
        print(root.name, "passed")
    except Exception:
        print(errors, page.inner_text("#a-output")[:300])
        raise
    finally:
        page.close()
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
        browser = pw.chromium.launch(channel="chrome")
        root = Path(tmp)
        (root / "test_client.py").write_text("import lib\ndef test_it(): pass\n")
        (root / "lib.py").write_text("def tail(): pass\ndef alt(): tail()\ndef alt(): pass\n"
                                    "def root(): alt()\n")
        check(browser, root, True)
        for arg in sys.argv[1:]:
            check(browser, Path(arg))
        browser.close()
