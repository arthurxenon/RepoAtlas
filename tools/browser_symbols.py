"""Run with python -m tools.browser_symbols . "path/to/Outpost Zero"."""
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from repotrellis.symbol_api import Snapshot


def ambiguity(page):
    page.fill("#sym-q", "invoke")
    page.locator("#sym-list button").filter(has_text="invoke").click()
    page.wait_for_selector("#sym-stage svg")
    assert not page.locator("#sym-stage path[marker-end]").count()
    page.check("#sym-candidates")
    page.wait_for_selector("#sym-stage path[stroke-dasharray='5 4']")
    assert page.locator("#sym-stage path[stroke-dasharray='5 4']").count() == 2
    assert page.locator("#sym-detail .candidate").count() == 1
    targets = page.locator("#sym-detail .candidate button")
    assert targets.count() == 3
    for index in (1, 2):
        targets.nth(index).click()
        page.locator("#sym-detail h2").filter(has_text="duplicate").wait_for()
        assert f":{index}:" in page.locator("#sym-detail .detail-link").first.inner_text()
        page.locator("#sym-list button").filter(has_text="invoke").click()
        page.wait_for_selector("#sym-detail .candidate")
    targets.first.click()
    page.wait_for_selector("#source-code .current")
    assert "duplicate()" in page.inner_text("#source-code .current")
    assert not page.locator("#source-code script").count()
    page.keyboard.press("Escape")
    page.locator("#sym-stage [aria-label^='Expand']").first.press("Enter")
    page.wait_for_selector("#sym-stage svg")
    page.get_by_text("Show in file graph").click()
    assert "active" in page.get_attribute("#all-view", "class")


def check(browser, path):
    root = path.resolve()
    start = time.perf_counter()
    snapshot = Snapshot(root, 3000)
    elapsed = time.perf_counter() - start
    node = max((n for n in snapshot.rows if n.get("line")),
               key=lambda n: snapshot.metrics[n["id"]]["targets"])
    durations = []
    for _ in range(100):
        start = time.perf_counter()
        result = snapshot.neighborhood({"id": node["id"], "depth": 2}, 0)
        durations.append((time.perf_counter() - start) * 1000)
    print(root.name, len(snapshot.rows), len(snapshot.graph.edges), node["qualified"],
          "build s", round(elapsed, 3), "query ms", round(statistics.median(durations), 3),
          len(result["nodes"]), len(result["edges"]), flush=True)
    proc = subprocess.Popen([sys.executable, "-m", "repotrellis", "serve", str(root),
                             "--no-browser", "--port", "0"], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    errors, requests = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: requests.append(r.url))
    page.set_default_timeout(15000)
    try:
        page.goto(proc.stdout.readline().split()[-1])
        page.wait_for_selector(".file-row")
        assert not any("/api/symbols" in r for r in requests)
        page.fill("#file-search", node["file"])
        page.locator("#file-list .file-row").first.click()
        page.click('[data-mode="focus"]')
        page.get_by_text("Explore symbols →").click()
        page.wait_for_selector("#sym-list button")
        page.fill("#sym-q", node["qualified"])
        page.wait_for_timeout(300)
        page.locator("#sym-list button").evaluate_all(
            "(rows,id)=>rows.find(b=>b.dataset.uid===id).click()", node["id"])
        page.wait_for_selector("#sym-stage svg")
        page.click("#sym-detail .detail-link")
        page.wait_for_selector("#source-code .current")
        page.keyboard.press("Escape")
        times = []
        for i in range(10):
            times.append(page.evaluate("""depth=>new Promise(resolve=>{
              const start=performance.now(), stage=document.querySelector('#sym-stage');
              const observer=new MutationObserver(()=>{
                if(stage.querySelector('svg')){
                  observer.disconnect();
                  requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(performance.now()-start)));
                }
              });
              observer.observe(stage,{childList:true});
              const select=document.querySelector('#sym-depth');
              select.value=depth;
              select.dispatchEvent(new Event('change',{bubbles:true}));
            })""", str(1+i%2)))
        print("Chrome median/max ms", round(statistics.median(times),1), round(max(times),1),
              page.inner_text("#sym-count"), flush=True)
        page.check("#sym-candidates")
        page.wait_for_selector("#sym-stage svg")
        page.click("#sym-back")
        assert page.input_value("#file-search") == node["file"]
        assert "active" in page.get_attribute("#focus-view", "class")
        page.click("#scan-button")
        page.wait_for_selector("#scan-button:enabled")
        page.click("#symbol-open")
        assert not page.locator("#sym-candidates").is_checked()
        assert not page.locator("#sym-stage svg").count()
        if node["name"] == "hub":
            page.click("#sym-clear")
            ambiguity(page)
        assert not errors, errors
    finally:
        if errors:
            print(errors)
        page.close()
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for arg in sys.argv[1:]:
            check(browser, Path(arg))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "example.py").write_text("def duplicate(): pass\ndef duplicate(): pass\n"
                                             "def invoke(): duplicate()  # <script>throw 1</script>\n")
            (root / "hub.py").write_text("".join(f"def f{i}(): pass\n" for i in range(4000))
                                         + "def hub():\n" + "".join(f"    f{i}()\n" for i in range(4000)))
            check(browser, root)
        browser.close()
