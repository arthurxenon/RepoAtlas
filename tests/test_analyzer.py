import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from repotrellis.analyzer import analyze, strongly_connected


class AnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def write(self, path, source):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf-8")

    def test_python_relative_imports_cycles_and_calls(self):
        self.write("src/pkg/__init__.py", "")
        self.write("src/pkg/a.py", "from .b import helper as h\nimport os\n\ndef run(x):\n    if x and x > 1:\n        return h(x)\n    return 0\n")
        self.write("src/pkg/b.py", "from . import a\n\ndef helper(x):\n    return a.run(x)\n")
        result = analyze(self.root)
        nodes = {n['id']: n for n in result['nodes']}
        self.assertIn(['src/pkg/a.py','src/pkg/b.py'], result['cycles'])
        self.assertEqual(nodes['src/pkg/a.py']['symbols'][0]['complexity'], 3)
        self.assertIn('os', nodes['src/pkg/a.py']['external'])
        self.assertEqual(nodes['src/pkg/a.py']['calls'][0]['target'], {'file':'src/pkg/b.py','symbol':'helper'})
        self.assertEqual(nodes['src/pkg/b.py']['calls'][0]['target'], {'file':'src/pkg/a.py','symbol':'run'})

    def test_javascript_resolution_and_comments(self):
        self.write("src/index.ts", "// import './fake'\nconst text = \"import './bad'\";\nimport { api } from './api.js';\nexport * from './tools';\nconst z = require('package');\nimport('./api');\nimport './missing';\n")
        self.write("src/api.ts", "export function api() { return 1; }")
        self.write("src/tools/index.js", "export class Tool {}")
        result = analyze(self.root)
        nodes = {n['id']:n for n in result['nodes']}
        self.assertEqual({e['target'] for e in result['edges']}, {'src/api.ts','src/tools/index.js'})
        self.assertEqual(nodes['src/index.ts']['external'], ['package'])
        self.assertEqual(nodes['src/index.ts']['unresolved'], ['./missing'])
        self.assertEqual(nodes['src/api.ts']['symbols'][0]['name'], 'api')
        self.assertEqual(next(e for e in result['edges'] if e['target']=='src/api.ts')['count'], 2)

    def test_parse_error_and_no_execution(self):
        self.write("bad.py", "def invalid(\n")
        self.write("danger.py", "raise RuntimeError('MUST NOT RUN')\n")
        self.write("node_modules/pkg/index.js", "export const x = 1;")
        result = analyze(self.root)
        self.assertEqual(result['stats']['files'],2)
        self.assertEqual(len(result['diagnostics']),1)
        self.assertEqual(result['diagnostics'][0]['path'],'bad.py')

    def test_nested_calls_and_unresolved_import(self):
        self.write("pkg/__init__.py", "")
        self.write("pkg/main.py", "from .missing import x\nclass Thing:\n    def one(self):\n        return self.two()\n    def two(self):\n        return 2\n")
        result=analyze(self.root)
        node=next(n for n in result['nodes'] if n['id']=='pkg/main.py')
        self.assertEqual(node['calls'][0]['target']['symbol'],'Thing.two')
        self.assertIn('.missing:x',node['unresolved'])

    def test_file_limit(self):
        self.write("a.py", "")
        self.write("b.py", "")
        result=analyze(self.root,max_files=1)
        self.assertTrue(result['truncated'])
        self.assertEqual(result['stats']['files'],1)

    @unittest.skipUnless(shutil.which('git'), 'Git not installed')
    def test_gitignore(self):
        subprocess.run(['git','-C',str(self.root),'init','-q'],check=True,capture_output=True)
        self.write('.gitignore','secret.py\n')
        self.write('secret.py','')
        self.write('visible.py','')
        self.assertEqual([n['id'] for n in analyze(self.root)['nodes']],['visible.py'])

    def test_cli_json(self):
        self.write('main.py','print(1)\n')
        output=subprocess.check_output([sys.executable,'-m','repotrellis','scan',str(self.root)],text=True)
        self.assertEqual(json.loads(output)['stats']['files'],1)

    def test_iterative_graph_large_cycle(self):
        nodes=[str(i) for i in range(2000)]
        edges=[(node,nodes[(i+1)%len(nodes)]) for i,node in enumerate(nodes)]
        cycles=strongly_connected(nodes,edges)
        self.assertEqual(len(cycles),1)
        self.assertEqual(len(cycles[0]),2000)


if __name__=='__main__':
    unittest.main()
