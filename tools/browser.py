"""Local acceptance test. Pass source directory and repository as arguments."""
import subprocess
import tempfile
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright


def check(browser, source, root):
    proc = subprocess.Popen([sys.executable, '-B', '-m', 'repotrellis', 'serve', str(root.resolve()),
                             '--no-browser', '--port', '0'], cwd=source, stdout=subprocess.PIPE, text=True)
    try:
        url = proc.stdout.readline().split()[-1]
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.set_default_timeout(120000)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url)
        page.wait_for_selector('.file-row')
        print(source, root.resolve().name, page.inner_text('#graph-caption'), page.inner_text('#stats').split())
        page.click('[data-mode="all"]')
        page.locator('.file-row').first.click()
        assert page.is_enabled('#neighbors')
        for mode in ('overview','all','hierarchy','matrix','focus'):
            page.click(f'[data-mode="{mode}"]')
            print(mode, page.inner_text('#graph-caption')[:40], page.evaluate("""() => {
                const t = performance.now();
                for(let i=0;i<3;i++) rebuildGraph();
                return Math.round((performance.now()-t)*10/3)/10;
            }"""))
            if mode == 'hierarchy':
                print('crossings', page.evaluate("""() => {
                  function dir(a,b,c){return (b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x)}
                  let count=0;
                  const lines=graphEdges.map(e=>[points.get(e.source),points.get(e.target)]);
                  lines.forEach(([a,b],i)=>{for(let j=0;j<i;j++){
                    const [c,d]=lines[j];
                    if(dir(a,b,c)*dir(a,b,d)<0 && dir(c,d,a)*dir(c,d,b)<0) count++;
                  }});
                  return count;
                }"""))
        page.click('[data-mode="overview"]')
        if page.locator('#reset').count():
            canvas = page.locator('#graph')
            point = page.evaluate('''() => {
                const group = visible.find(n=>n.members);
                return group && screen(points.get(group.id));
            }''')
            if point:
                canvas.click(position=point)
                assert 'internal imports' in page.inner_text('#detail')
                page.click('[data-mode="matrix"]')
                assert page.is_checked('#groups')
                page.click('[data-mode="overview"]')
                page.get_by_text('Collapse group', exact=True).click()
            page.click('#zoom-in')
            page.click('#fit-button')
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            page.set_viewport_size({"width": 1366, "height": 768})
        page.check('#hide-tests')
        page.check('#hide-type-only')
        page.click('#scan-button')
        page.wait_for_selector('#scan-button:enabled')
        print('retained',page.is_checked('#hide-tests'),page.is_checked('#hide-type-only'))
        if page.locator('#reset').count():
            assert page.is_checked('#hide-tests') and page.is_checked('#hide-type-only')
            page.reload()
            page.wait_for_selector('.file-row')
            assert page.is_checked('#hide-tests') and page.is_checked('#hide-type-only')
            page.click('#reset')
            page.click('#clear-history')
            assert not page.is_checked('#hide-tests')
            assert not page.locator('#recent option').count()
        assert not errors, errors
        page.close()
    finally:
        proc.terminate()
        proc.wait()


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome')
        for root in sys.argv[2:]:
            if root == '--synthetic':
                from tools.bench import generate
                for n in (30, 100, 500, 1000, 3000):
                    with tempfile.TemporaryDirectory() as tmp:
                        generate(Path(tmp), n)
                        check(browser, sys.argv[1], Path(tmp))
            else:
                check(browser, sys.argv[1], Path(root))
        browser.close()
