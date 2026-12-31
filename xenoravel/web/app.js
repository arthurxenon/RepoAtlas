'use strict';

const $ = id => document.getElementById(id);
const colors = {Python:'#81b7f4', JavaScript:'#e4bf72', TypeScript:'#b2a3ef'};
const fmt = value => Number(value).toLocaleString('en-US');
const MAX_GRAPH = 180;
let config, report, files = new Map(), selection = null, mode = 'all', visible = [], graphEdges = [];
let scanId = null, callStats = null;
let points = new Map(), view = {x:0,y:0,k:1}, drag = null, hovered = null;
let width = 0, height = 0, layoutMode = 'free', showLabels = true, groupBoxes = [];
const canvas = $('graph'), ctx = canvas.getContext('2d');

function el(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function status(message, error = false) {
  $('status').textContent = message;
  $('status').classList.toggle('error', error);
}

function directoryOf(node) {
  return node.directory || (node.id.includes('/') ? node.id.slice(0, node.id.lastIndexOf('/')) : '.');
}

function subsystemOf(node) {
  const directory = directoryOf(node);
  return directory === '.' ? '.' : directory.split('/')[0];
}

function subsystemColor(name) {
  let hash = 0;
  for (const char of name) hash = (hash * 33 + char.charCodeAt(0)) >>> 0;
  return `hsl(${hash % 360} 32% 46%)`;
}

function hideTypeOnly() {
  return $('hide-type-only').checked;
}

function nodeInCycle(node) {
  return hideTypeOnly() ? node.runtime_cycle != null : node.cycle != null;
}

const controls=['file-search','language','directory','cycles-only','hide-tests','hide-config',
  'hide-type-only','groups','sort','direction','hops','depth','neighbors'];
const storageKey='xenoravel.v1';
let recent=[], settings={}, manualDepth=false;
try {
  const saved=JSON.parse(localStorage.getItem(storageKey) ?? localStorage.getItem('repotrellis.v1') ?? localStorage.getItem('repoatlas.v1'));
  if(Array.isArray(saved?.recent)) recent=saved.recent.filter(v=>typeof v==='string').slice(0,10);
  if(saved?.settings && typeof saved.settings==='object') settings=saved.settings;
} catch {}
function persist(){
  $('recent').replaceChildren(...recent.map(path=>new Option(path,path)));
  try {localStorage.setItem(storageKey,JSON.stringify({recent,settings}));localStorage.removeItem('repotrellis.v1');localStorage.removeItem('repoatlas.v1');}
  catch { $('clear-history').title='Browser storage unavailable. Session only.'; }
}
function saveSettings(){
  if(!report) return;
  const state={mode,selection,layoutMode,showLabels,manualDepth};
  for(const id of controls) state[id]=$(id).type==='checkbox'?$(id).checked:$(id).value;
  if(recent.includes(report.root)) settings[report.root]=state;
  persist();
}
function restoreSettings(){
  selectedGroup=null;
  const state=settings[report.root]||{};
  for(const id of controls) {
    const input=$(id);
    if(input.type==='checkbox') input.checked=state[id]===true;
    else {
      input.value=state[id]??'';
      if(input.tagName==='SELECT' && input.selectedIndex<0) input.selectedIndex=0;
    }
  }
  manualDepth=!!state.manualDepth;
  if(!manualDepth) $('depth').value=Views.autoDepth(report.nodes);
  layoutMode=state.layoutMode==='directories'?'directories':'free';
  showLabels=state.showLabels!==false;
  $('labels-toggle').classList.toggle('active',showLabels);
  $('labels-toggle').setAttribute('aria-pressed',String(showLabels));
  selection=filteredFiles().some(n=>n.id===state.selection)?state.selection:null;
  mode=[...$('modes').children].some(b=>b.dataset.mode && b.dataset.mode===state.mode)?state.mode:
    report.nodes.length>35 || report.edges.length>report.nodes.length*1.4?'overview':'all';
  if(mode==='focus'&&!selection) mode='all';
}
$('clear-history').onclick=()=>{recent=[]; settings={}; persist();};
$('reset').onclick=()=>{
  settings={}; persist();
  if(!report) return;
  openDirectories.clear(); openCycles.clear();
  restoreSettings(); renderList(); renderInspector(); rebuildGraph();
};
persist();

async function start() {
  try {
    const response = await fetch('/api/config');
    if (!response.ok) throw new Error('Local server unavailable');
    config = await response.json();
    $('repository').value = config.root;
    await scan();
  } catch (error) { status(error.message, true); }
}

function parserSummary() {
  return [...new Set((report?.nodes || []).map(n => n.parser).filter(Boolean))].join(' / ');
}

function renderCallStats() {
  const parsers = parserSummary();
  const symbols = report ? `${fmt(report.stats.symbols)} symbols` : '';
  if (!report) {
    $('summary').textContent = 'Static analysis · Local only';
    $('call-stats').textContent = 'Call index not built. Open Symbol Graph or wait for the index to load.';
    return;
  }
  if (!callStats) {
    $('summary').textContent = `${parsers} · ${symbols} · Call index not built · Local only`;
    $('call-stats').textContent = 'Call index not built. Counts appear after the symbol index is ready. Schema scan totals still use legacy Python call heuristics.';
    return;
  }
  const text = `${fmt(callStats.resolved)} resolved · ${fmt(callStats.candidate)} candidate · ${fmt(callStats.unresolved)} unresolved`;
  $('summary').textContent = `${parsers} · ${symbols} · ${text} · Local only`;
  $('call-stats').textContent = `Call index: ${text}. Candidates are not counted as resolved.` +
    (callStats.skipped ? ` ${fmt(callStats.skipped)} files skipped.` : '') +
    (callStats.truncated ? ' Scan truncated.' : '');
}

async function loadCallStats() {
  if (!config || !scanId) return;
  const token = scanId;
  try {
    const response = await fetch('/api/calls', {method:'POST', headers:{'Content-Type':'application/json','X-Xenoravel-Token':config.token}, body:JSON.stringify({scan: token})});
    const data = await response.json();
    if (token !== scanId) return;
    if (!response.ok) throw new Error(data.error || 'Call index unavailable');
    callStats = data;
    renderCallStats();
  } catch (error) {
    if (token !== scanId) return;
    callStats = null;
    $('summary').textContent = `${parserSummary()} · ${fmt(report.stats.symbols)} symbols · Call index unavailable · Local only`;
    $('call-stats').textContent = error.message;
  }
}

function fillSelect(select, values, allLabel, allValue) {
  select.replaceChildren(el('option', allLabel));
  select.firstChild.value = allValue;
  for (const value of values) {
    const option = el('option', value);
    option.value = value;
    select.append(option);
  }
}

function directoryOptions(nodes) {
  const directories = new Set();
  for (const node of nodes) {
    const parts = node.id.split('/');
    if (parts.length === 1) directories.add('.');
    for (let i = 1; i < parts.length; i++) directories.add(parts.slice(0, i).join('/'));
  }
  return [...directories].sort((a, b) => a.localeCompare(b));
}

async function scan() {
  if (!config || $('scan-button').disabled) return;
  const path = $('repository').value.trim();
  if (!path) return;
  $('scan-button').disabled = true;
  $('symbol-open').disabled = true;
  $('scan-button').textContent = 'Analyzing…';
  const started=Date.now();
  const timer=setInterval(()=>status('Analyzing '+path+' · '+Math.floor((Date.now()-started)/1000)+' s elapsed'),1000);
  status('Scanning source files and resolving dependencies…');
  try {
    const response = await fetch('/api/scan', {method:'POST', headers:{'Content-Type':'application/json','X-Xenoravel-Token':config.token}, body:JSON.stringify({path})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Analysis failed');
    const {scan: nextScan, ...fileReport} = data;
    scanId = nextScan;
    report = fileReport;
    callStats = null;
    Impact.reset(scanId);
    Symbols.reset(scanId);
    files = new Map(report.nodes.map(node => [node.id, node]));
    openDirectories.clear(); openCycles.clear();
    matrixBox.scrollTop=matrixBox.scrollLeft=0;
    recent=[report.root,...recent.filter(p=>p!==report.root)].slice(0,10);
    settings=Object.fromEntries(recent.filter(p=>settings[p]).map(p=>[p,settings[p]]));
    fillSelect($('language'), Object.keys(report.stats.languages).sort(), 'All languages', 'all');
    fillSelect($('directory'), directoryOptions(report.nodes), 'All directories', 'all');
    restoreSettings();
    $('repo-name').textContent = report.name || 'Repository';
    $('repo-name').title = report.root;
    $('repository').value = report.root;
    $('metric-files').textContent = fmt(report.stats.files);
    $('metric-lines').textContent = fmt(report.stats.lines);
    $('metric-edges').textContent = fmt(report.stats.dependencies);
    $('metric-cycles').textContent = fmt(report.stats.cycles);
    $('diagnostic-count').textContent = report.diagnostics.length;
    renderCallStats();
    $('export-button').disabled = false;
    renderList(); renderInspector(); rebuildGraph(); renderDiagnostics();
    status(`${report.diagnostics.some(d=>d.message.startsWith('Tree-sitter unavailable'))?'Lexical fallback · see Diagnostics · ':''}${report.truncated ? 'Partial analysis' : 'Analysis complete'} · ${fmt(report.stats.files)} files · ${report.root}`, report.truncated);
    loadCallStats();
  } catch (error) { status(error.message, true); }
  finally { clearInterval(timer); $('symbol-open').disabled = !report; $('scan-button').disabled = false; $('scan-button').textContent = 'Analyze'; }
}

function filteredFiles() {
  return report ? filteredGraph().nodes : [];
}

function renderList() {
  const nodes = filteredFiles();
  $('file-count').textContent = report ? `${fmt(nodes.length)} files` : '';
  const list = $('file-list'); list.replaceChildren();
  if (!nodes.length) { list.append(el('p','No matching files.','empty')); return; }
  const fragment = document.createDocumentFragment();
  let limit=0;
  function appendPage(){
    list.querySelector('.more')?.remove();
    for (const node of nodes.slice(limit,limit+150)) {
      const button = el('button',undefined,'file-row' + (node.id === selection ? ' selected' : ''));
      button.type = 'button'; button.title = node.id;
      button.setAttribute('aria-pressed', String(node.id === selection));
      button.append(el('i',undefined,`dot ${node.language.toLowerCase()} ${nodeInCycle(node) ? 'cycle-dot' : ''}`),el('span',node.id,'filename'),el('span',String(node.in_degree + node.out_degree),'degree'));
      button.addEventListener('click', () => select(node.id));
      fragment.append(button);
    }
    limit+=150;
    list.append(fragment);
    if(limit<nodes.length) {
      const more=el('button','Show more ('+(nodes.length-limit)+' left)','more');
      more.onclick=appendPage;
      list.append(more);
    }
  }
  appendPage();
}

function select(id) {
  if (!files.has(id)) return;
  if (!filteredFiles().some(node => node.id === id)) {
    status('File hidden by active filters: ' + id, true);
    return;
  }
  selection = id;
  selectedGroup=null;
  saveSettings();
  for(const row of $('file-list').querySelectorAll('.file-row')){
    row.classList.toggle('selected',row.title===id);
    row.setAttribute('aria-pressed',String(row.title===id));
  }
  renderInspector();
  if (mode==='matrix' || mode==='focus' || $('neighbors').checked || !points.has(id)) rebuildGraph();
  else { selectedNode=id; draw(); }
}

function section(title, count) {
  const block = el('section',undefined,'detail-section'), heading = el('h3',title);
  if (count !== undefined) heading.append(el('span',String(count)));
  block.append(heading); return block;
}

function fileLink(path, suffix = '') {
  const button = el('button',path + suffix,'detail-link');
  button.type = 'button'; button.addEventListener('click',() => {
    if ($('diagnostics').open) $('diagnostics').close();
    select(path);
  }); return button;
}

function renderInspector() {
  const container = $('detail'); container.replaceChildren();
  $('neighbors').disabled = !selection;
  $('clear-selection').hidden = !selection; $('focus-view').disabled = !selection;
  if (!selection || !files.has(selection)) {
    container.append(el('div','Select a file or a graph node to inspect its imports, symbols and calls.','empty detail-empty')); return;
  }
  const file = files.get(selection);
  container.append(el('p',file.id,'detail-path'));
  const browse = el('button','Explore symbols →','detail-link');
  browse.onclick = () => Symbols.open(file.id);
  container.append(browse, Impact.launch(file));
  const tags = el('div',undefined,'tags'); tags.append(el('span',file.language,'tag'));
  if (file.parser) tags.append(el('span',file.parser,'tag'));
  if(file.parser==='lexical') container.append(el('p','Approximate token scan. Imports and symbols may be incomplete. Syntax unchecked.','error-box'));
  if (file.is_test) tags.append(el('span','Test file','tag'));
  if (file.is_config) tags.append(el('span','Config file','tag'));
  if (file.cycle !== null) tags.append(el('span',`Cycle group ${file.cycle}`,'tag warning'));
  if (file.cycle != null && file.runtime_cycle == null) tags.append(el('span','Type-dependent cycle','tag'));
  if (file.runtime_cycle != null) tags.append(el('span','Potential runtime cycle','tag warning'));
  if (file.parse_error) tags.append(el('span','Check parser diagnostics','tag warning'));
  container.append(tags);
  const metrics = el('div',undefined,'details-grid');
  for (const [label,value] of [['Physical lines',file.lines],['Symbols',file.symbols.length],['Dependencies',file.out_degree],['Dependents',file.in_degree]]) {
    const item = el('div'); item.append(el('span',label),el('strong',fmt(value))); metrics.append(item);
  }
  container.append(metrics);
  if (file.parse_error) container.append(el('p',file.parse_error,'error-box'));
  if (file.cycle !== null) {
    const members = report.cycles[file.cycle-1];
    const group = section(file.cycle_kind === 'type' ? 'Type-dependent cycle group' : 'Cycle group', members.length);
    group.append(el('p','A circular group is a strongly connected component in the static import graph. It is not proof of a runtime error.','metric-note'));
    for (const member of members) group.append(fileLink(member));
    container.append(group);
  }
  for (const [heading,edges,key] of [['Imports',report.edges.filter(e=>e.source===selection),'target'],['Imported by',report.edges.filter(e=>e.target===selection),'source']]) {
    const group = section(heading,edges.length);
    if (!edges.length) group.append(el('div','None','muted'));
    for (const edge of edges) {
      const link = fileLink(edge[key], edge.type_only ? ' · type-only' : '');
      link.title = edge.kinds.join(', ') + ' · line ' + edge.lines.join(', ');
      group.append(link,el('div',`Line ${edge.lines.join(', ')} · ${edge.kinds.join(', ')}${edge.type_only ? ' · type-only' : ''}`,'row-meta'));
    }
    container.append(group);
  }
  const symbols = section('Symbols',file.symbols.length);
  if (!file.symbols.length) symbols.append(el('div','No declarations detected','muted'));
  for (const symbol of file.symbols) {
    const row = el('div',undefined,'symbol-row'); row.append(el('strong',symbol.qualified));
    row.append(el('div',`${symbol.kind} · L${symbol.line}${symbol.end_line ? '–'+symbol.end_line : ''}${symbol.complexity !== null ? ' · complexity '+symbol.complexity : ''}`,'row-meta')); symbols.append(row);
  }
  container.append(symbols);
  if (file.language==='Python') {
    const calls = file.calls.filter(c=>c.target), group = section('Resolved static calls',calls.length);
    for (const call of calls) {
      const row = el('div',undefined,'call-row'); row.append(el('span',`${call.caller} → ${call.target.symbol}`),el('div',`L${call.line}`,'row-meta'));
      if (call.target.file!==file.id) row.append(fileLink(call.target.file));
      group.append(row);
    }
    if (!calls.length) group.append(el('div','No statically resolved calls','muted'));
    group.append(el('div',`${file.calls.length-calls.length} unresolved call sites (including built-ins and external APIs).`,'row-meta')); container.append(group);
  }
  for (const [heading,items] of [['External / absolute imports',file.external],['Unresolved local imports',file.unresolved]]) {
    const group=section(heading,items.length);
    if (!items.length) group.append(el('div','None','muted'));
    for (const value of items) group.append(el('span',value,'external-chip')); container.append(group);
  }
}

function summaryList(title, items, empty, renderItem) {
  const block = section(title, items.length);
  block.append(el('p', report.summary.explanations[title === 'Most incoming dependencies' ? 'top_incoming' : title === 'Most outgoing dependencies' ? 'top_outgoing' : title === 'Cycle groups' ? 'cycles' : 'isolated'], 'metric-note'));
  if (!items.length) block.append(el('div', empty, 'muted'));
  for (const item of items) block.append(renderItem(item));
  return block;
}

function renderDiagnostics() {
  const summary = $('architecture-summary'); summary.replaceChildren();
  const list = $('diagnostic-list'); list.replaceChildren();
  if (!report) {
    summary.append(el('p','Scan a repository to see the architecture summary.','muted'));
    list.append(el('p','No diagnostics reported.','muted'));
    return;
  }
  summary.append(Impact.diagnostics());
  const notes = report.summary || {top_incoming:[], top_outgoing:[], isolated:[], cycle_groups:[], explanations:{top_incoming:'', top_outgoing:'', cycles:'', isolated:''}};
  summary.append(el('h3','Architecture summary','summary-title'));
  summary.append(summaryList('Most incoming dependencies', notes.top_incoming, 'No incoming internal dependencies.', item => {
    const row = el('div',undefined,'summary-row');
    row.append(fileLink(item.id), el('span', `${fmt(item.in_degree)} incoming`, 'muted'));
    return row;
  }));
  summary.append(summaryList('Most outgoing dependencies', notes.top_outgoing, 'No outgoing internal dependencies.', item => {
    const row = el('div',undefined,'summary-row');
    row.append(fileLink(item.id), el('span', `${fmt(item.out_degree)} outgoing`, 'muted'));
    return row;
  }));
  architectureDetails(summary);
  const cycles = section('Cycle groups', notes.cycle_groups.length);
  cycles.append(el('p', notes.explanations.cycles, 'metric-note'));
  if (!notes.cycle_groups.length) cycles.append(el('div','No circular groups detected.','muted'));
  notes.cycle_groups.forEach((group, index) => {
    const block = el('div',undefined,'cycle-summary');
    block.append(el('strong', `Group ${index + 1} · ${group.kind === 'type' ? 'type-dependent' : 'contains potential runtime cycle'} · ${group.files.length} files`));
    for (const member of group.files) block.append(fileLink(member));
    cycles.append(block);
  });
  summary.append(cycles);
  const isolated = section('Files without internal links', notes.isolated.length);
  isolated.append(el('p', notes.explanations.isolated, 'metric-note'));
  if (!notes.isolated.length) isolated.append(el('div','Every analyzed file has at least one internal dependency or dependent.','muted'));
  for (const path of notes.isolated) isolated.append(fileLink(path));
  summary.append(isolated);
  list.append(el('h3','Parse and scan diagnostics','summary-title'));
  if (!report.diagnostics.length) { list.append(el('p','No diagnostics reported.','muted')); return; }
  for (const item of report.diagnostics) {
    const block = el('div',undefined,'diagnostic-item');
    block.append(el('strong',item.path||'Analysis'), el('div',item.message));
    list.append(block);
  }
}

function separateNodes(items, minDistance, iterations) {
  for (let step = 0; step < iterations; step++) {
    for (let i = 0; i < items.length; i++) {
      for (let j = i + 1; j < items.length; j++) {
        const a = items[i], b = items[j];
        let dx = a.x - b.x, dy = a.y - b.y, distance = Math.hypot(dx, dy);
        if (distance < 0.01) { dx = 0.1; dy = 0.1; distance = Math.hypot(dx, dy); }
        if (distance < minDistance) {
          const push = (minDistance - distance) / 2;
          a.x += dx / distance * push; a.y += dy / distance * push;
          b.x -= dx / distance * push; b.y -= dy / distance * push;
        }
      }
    }
  }
}

function layoutFree() {
  groupBoxes = [];
  const connected=new Set(graphEdges.flatMap(e=>[e.source,e.target]));
  const linked=visible.filter(n=>connected.has(n.id)), isolated=visible.filter(n=>!connected.has(n.id));
  const radius=Math.max(125,linked.length*12), rows=Math.max(1,Math.ceil(Math.sqrt(isolated.length))), separation= showLabels ? 118 : 78;
  linked.forEach((n,i)=>{const a=i*2.399963229728653,r=radius*Math.sqrt((i+.5)/linked.length);points.set(n.id,{x:Math.cos(a)*r,y:Math.sin(a)*r,vx:0,vy:0});});
  const ps=linked.map(n=>points.get(n.id));
  for(let iter=0;iter<130;iter++){
    const cooling=1-iter/138;
    for(const p of ps){p.vx=-p.x*.003;p.vy=-p.y*.003;}
    for(let i=0;i<ps.length;i++)for(let j=i+1;j<ps.length;j++){const a=ps[i],b=ps[j],dx=a.x-b.x,dy=a.y-b.y,d2=Math.max(36,dx*dx+dy*dy),f=6800/d2,dist=Math.sqrt(d2);a.vx+=dx/dist*f;a.vy+=dy/dist*f;b.vx-=dx/dist*f;b.vy-=dy/dist*f;}
    for(const e of graphEdges){const a=points.get(e.source),b=points.get(e.target),dx=b.x-a.x,dy=b.y-a.y,d=Math.max(1,Math.hypot(dx,dy)),f=(d-130)*.023;a.vx+=dx/d*f;a.vy+=dy/d*f;b.vx-=dx/d*f;b.vy-=dy/d*f;}
    for(const p of ps){p.x+=Math.max(-20,Math.min(20,p.vx))*cooling;p.y+=Math.max(-20,Math.min(20,p.vy))*cooling;}
  }
  separateNodes(ps, showLabels ? 90 : 40, 24);
  Views.untangle(points,graphEdges);
  const right=linked.length?Math.max(...ps.map(p=>p.x))+180:0;
  isolated.forEach((n,i)=>points.set(n.id,{x:right+(i%rows)*separation,y:(Math.floor(i/rows)-(rows-1)/2)*separation}));
}

function neighborScore(id) {
  let total = 0, count = 0;
  for (const edge of graphEdges) {
    const other = edge.source === id ? edge.target : edge.target === id ? edge.source : null;
    if (!other || !points.has(other)) continue;
    total += points.get(other).x + points.get(other).y;
    count += 1;
  }
  return count ? total / count : 0;
}

function layoutDirectories() {
  const groups = new Map();
  for (const node of visible) {
    const directory = directoryOf(node);
    if (!groups.has(directory)) groups.set(directory, []);
    groups.get(directory).push(node);
  }
  const entries = [...groups.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  const cell = showLabels ? 96 : 58, pad = 26, gap = 34, title = 18;
  const boxes = entries.map(([directory, members]) => {
    members.sort((a, b) => a.id.localeCompare(b.id));
    const cols = Math.max(1, Math.ceil(Math.sqrt(members.length)));
    const rows = Math.ceil(members.length / cols);
    return {directory, members, cols, rows, w: cols * cell + pad * 2, h: rows * cell + pad * 2 + title, subsystem: members[0] ? subsystemOf(members[0]) : directory};
  });
  const area = boxes.reduce((sum, box) => sum + box.w * box.h, 0);
  const maxRow = Math.max(560, Math.ceil(Math.sqrt(area) * 1.55));
  let x = 0, y = 0, rowHeight = 0;
  groupBoxes = [];
  for (const box of boxes) {
    if (x > 0 && x + box.w > maxRow) { x = 0; y += rowHeight + gap; rowHeight = 0; }
    box.x = x; box.y = y;
    box.members.forEach((node, index) => {
      const col = index % box.cols, row = Math.floor(index / box.cols);
      points.set(node.id, {x: box.x + pad + col * cell + cell / 2, y: box.y + pad + title + row * cell + cell / 2});
    });
    groupBoxes.push(box);
    x += box.w + gap;
    rowHeight = Math.max(rowHeight, box.h);
  }
  for (let pass = 0; pass < 3; pass++) {
    for (const box of groupBoxes) {
      box.members.sort((a, b) => neighborScore(a.id) - neighborScore(b.id) || a.id.localeCompare(b.id));
      box.members.forEach((node, index) => {
        const col = index % box.cols, row = Math.floor(index / box.cols);
        const point = points.get(node.id);
        point.x = box.x + pad + col * cell + cell / 2;
        point.y = box.y + pad + title + row * cell + cell / 2;
      });
    }
  }
}

function layout() {
  points=new Map(); groupBoxes = [];
  if(!visible.length)return;
  if (['all','focus'].includes(mode) && layoutMode === 'directories') layoutDirectories();
  else layoutFree();
}

function resize(){const rect=canvas.getBoundingClientRect();width=rect.width;height=rect.height;const dpr=window.devicePixelRatio||1;canvas.width=Math.max(1,Math.round(width*dpr));canvas.height=Math.max(1,Math.round(height*dpr));ctx.setTransform(dpr,0,0,dpr,0,0);draw();}

function fit(){
  if(!points.size||!width||!height){draw();return;}
  const boxes = groupBoxes.length ? groupBoxes.map(box => ({x:box.x, y:box.y, x2:box.x+box.w, y2:box.y+box.h})) : [...points.values()].map(point => ({x:point.x, y:point.y, x2:point.x, y2:point.y}));
  const minX=Math.min(...boxes.map(v=>v.x)), maxX=Math.max(...boxes.map(v=>v.x2)), minY=Math.min(...boxes.map(v=>v.y)), maxY=Math.max(...boxes.map(v=>v.y2));
  view.k=Math.min(1.35,Math.max(.005,Math.min((width-48)/Math.max(130,maxX-minX+120),(height-55)/Math.max(110,maxY-minY+90))));
  view.x=width/2-(minX+maxX)/2*view.k;view.y=height/2-(minY+maxY)/2*view.k;draw();
}
const screen=p=>({x:p.x*view.k+view.x,y:p.y*view.k+view.y});
const nodeRadius=n=>n.members?17:Math.max(5,Math.min(15,(7+Math.sqrt(n.in_degree+n.out_degree)*2)*Math.sqrt(view.k)));

function edgeRole(edge) {
  if (!selectedNode) return 'idle';
  if (edge.source === selectedNode) return 'out';
  if (edge.target === selectedNode) return 'in';
  return 'dim';
}

function drawLabels(linked) {
  if (!showLabels && !hovered && !selectedNode) return;
  const placed = visible.map(n=>{
    const p=screen(points.get(n.id)),r=nodeRadius(n)+2;
    return {x:p.x-r,y:p.y-r,w:2*r,h:2*r};
  });
  const ranked = [...visible].sort((a, b) => {
    const rank = node => (node.id === selectedNode ? 3 : node.id === hovered ? 2 : 0) * 1000 + node.in_degree + node.out_degree;
    return rank(b) - rank(a);
  });
  for (const node of ranked) {
    const active = node.id === selectedNode, hover = node.id === hovered;
    if (!showLabels && !active && !hover) continue;
    if (showLabels && !(active || hover || node.members || view.k >= .58 || visible.length < 14)) continue;
    const p = screen(points.get(node.id)), r = nodeRadius(node);
    const label = node.name.length > 25 ? node.name.slice(0, 9)+String.fromCharCode(8230)+node.name.slice(-13) : node.name;
    ctx.font = `${active ? 600 : 400} ${active ? 12 : 10}px Segoe UI, sans-serif`;
    const widthLabel = ctx.measureText(label).width;
    const box = {x: p.x - widthLabel / 2 - 2, y: p.y + r + 5, w: widthLabel + 4, h: 13};
    const collides = placed.some(other => !(box.x + box.w < other.x || other.x + other.w < box.x || box.y + box.h < other.y || other.y + other.h < box.y));
    if (collides && !active && !hover) continue;
    placed.push(box);
    ctx.globalAlpha = selectedNode && !linked.has(node.id) ? .38 : 1;
    ctx.textAlign = 'center'; ctx.textBaseline = 'top';
    ctx.fillStyle = active ? '#dff7ec' : '#bfcbd8';
    const ink=ctx.fillStyle;
    ctx.fillStyle='#14191f';
    ctx.fillRect(box.x,box.y,box.w,box.h);
    ctx.fillStyle=ink;
    ctx.fillText(label, p.x, p.y + r + 7);
  }
  ctx.globalAlpha = 1;
}

function draw(){
  ctx.clearRect(0,0,width,height);$('zoom-level').textContent=Math.round(view.k*100)+'%';if(!points.size)return;
  const linked=new Set(selectedNode ? [selectedNode] : []);
  for(const edge of graphEdges){if(edge.source===selectedNode)linked.add(edge.target);if(edge.target===selectedNode)linked.add(edge.source);}
  if (['all','focus'].includes(mode) && layoutMode === 'directories') {
    for (const box of groupBoxes) {
      const origin = screen({x: box.x, y: box.y});
      ctx.globalAlpha = .16;
      ctx.fillStyle = subsystemColor(box.subsystem);
      ctx.strokeStyle = subsystemColor(box.subsystem);
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(origin.x, origin.y, box.w * view.k, box.h * view.k, 10);
      else ctx.rect(origin.x, origin.y, box.w * view.k, box.h * view.k);
      ctx.fill(); ctx.globalAlpha = .7; ctx.stroke();
      ctx.globalAlpha = 1;
      ctx.fillStyle = '#c5d0dc';
      ctx.font = '11px Segoe UI, sans-serif';
      ctx.textAlign = 'left'; ctx.textBaseline = 'top';
      ctx.fillText(box.directory, origin.x + 10, origin.y + 7);
    }
  }
  const shown=new Map(visible.map(n=>[n.id,n]));
  const targets = new Map(visible.map(node => [node.id, new Set()]));
  for (const edge of graphEdges) targets.get(edge.source).add(edge.target);
  for(const edge of graphEdges){
    const a=screen(points.get(edge.source)),b=screen(points.get(edge.target)),src=shown.get(edge.source),dst=shown.get(edge.target);
    const dx=b.x-a.x,dy=b.y-a.y,d=Math.hypot(dx,dy);if(d<1)continue;
    const flat=mode==='hierarchy' && Math.abs(dy)<1;
    const vertical=mode==='hierarchy' && Math.abs(dx)<1 && dy>120*view.k;
    const bend=flat ? -Math.sign(dx)*Math.min(60,d*.32) :
      vertical ? Math.min(95,35+dy*.08) : 0;
    const cx=a.x+dx/2+(vertical?bend:0),cy=a.y+dy/2+(flat?bend:0);
    const tangent=Math.hypot(b.x-cx,b.y-cy);
    const ux=(b.x-cx)/tangent,uy=(b.y-cy)/tangent,r=nodeRadius(dst)+3;
    // Separate opposite arrows so both directions remain visible.
    const offset = !bend && targets.get(edge.target).has(edge.source) ? 7 : 0;
    const tip={x:b.x-ux*r-uy*offset,y:b.y-uy*r+ux*offset};
    const loop=hideTypeOnly() ? src.runtime_cycle!=null&&src.runtime_cycle===dst.runtime_cycle : src.cycle!==null&&src.cycle===dst.cycle, role=edgeRole(edge);
    const active = role === 'in' || role === 'out';
    ctx.globalAlpha = role==='dim' ? .12 : active ? .95 : mode==='overview' ? .9 : .56;
    ctx.strokeStyle = role==='out' ? '#9be0c3' : role==='in' ? '#7eb6ff' : loop ? '#f09b91' : '#72869d';
    ctx.fillStyle = ctx.strokeStyle;
    ctx.lineWidth = active ? 1.8 : 1;
    ctx.setLineDash(edge.type_only ? [5, 4] : []);
    ctx.beginPath();
    ctx.moveTo(a.x+(cx-a.x)/tangent*nodeRadius(src)-uy*offset,
               a.y+(cy-a.y)/tangent*nodeRadius(src)+ux*offset);
    if(bend) ctx.quadraticCurveTo(cx,cy,tip.x,tip.y);
    else ctx.lineTo(tip.x,tip.y);
    ctx.stroke();
    ctx.setLineDash([]);
    if ((mode==='overview' && (src.members || dst.members || edge.count>1)) || edge.mixed) {
      const x=bend?(a.x+2*cx+b.x)/4:a.x+dx*.59-uy*offset;
      const y=bend?(a.y+2*cy+b.y)/4:a.y+dy*.59+ux*offset;
      ctx.save();
      ctx.globalAlpha=role==='dim'?.35:1;
      ctx.fillStyle='#14191f';
      ctx.fillRect(x-12,y-8,24,16);
      ctx.fillStyle=edge.mixed?'#e4bf72':edge.type_only?'#b2a3ef':'#d4e2ef';
      ctx.font='bold 11px Segoe UI';ctx.textAlign='center';ctx.textBaseline='middle';
      ctx.fillText(edge.count+(edge.mixed?'*':''),x,y,23);
      ctx.restore();
    }
    const arrow=active?10:8;ctx.beginPath();ctx.moveTo(tip.x,tip.y);ctx.lineTo(tip.x-ux*arrow-uy*arrow*.65,tip.y-uy*arrow+ux*arrow*.65);ctx.lineTo(tip.x-ux*arrow+uy*arrow*.65,tip.y-uy*arrow-ux*arrow*.65);ctx.closePath();ctx.fill();
  }
  ctx.globalAlpha=1;
  const subsystems = new Set(visible.map(subsystemOf));
  for(const node of visible){
    const p=screen(points.get(node.id)),r=nodeRadius(node),active=node.id===selectedNode,hover=node.id===hovered;
    ctx.globalAlpha=selectedNode&&!linked.has(node.id)?.32:1;
    if (subsystems.size > 1) {
      ctx.beginPath(); ctx.arc(p.x,p.y,r+5,0,Math.PI*2);
      ctx.strokeStyle = subsystemColor(subsystemOf(node)); ctx.lineWidth = 1.4; ctx.stroke();
    }
    ctx.beginPath();ctx.arc(p.x,p.y,r,0,Math.PI*2);ctx.fillStyle=colors[node.language]||'#9be0c3';ctx.fill();
    if(node.members){
      ctx.fillStyle='#142920';ctx.font='bold 12px Segoe UI';ctx.textAlign='center';ctx.textBaseline='middle';
      ctx.fillText(node.members.length,p.x,p.y,28);
    }
    const cyclic = hideTypeOnly() ? node.runtime_cycle != null : node.cycle !== null;
    if(cyclic||active||hover){ctx.lineWidth=active?2.5:1.5;ctx.strokeStyle=active?'#9be0c3':(!hideTypeOnly()&&node.runtime_cycle==null)?'#c9b27a':cyclic?'#f09b91':'#e5e9ef';ctx.beginPath();ctx.arc(p.x,p.y,r+3,0,Math.PI*2);ctx.stroke();}
  }
  ctx.globalAlpha=1;
  drawLabels(linked);
}

function hit(x,y){for(const n of [...visible].reverse()){const p=screen(points.get(n.id));if(Math.hypot(x-p.x,y-p.y)<=nodeRadius(n)+5)return n.id;}return null;}
function zoom(factor,x=width/2,y=height/2){const old=view.k;view.k=Math.max(.005,Math.min(5,old*factor));view.x=x-(x-view.x)*view.k/old;view.y=y-(y-view.y)*view.k/old;draw();}
canvas.addEventListener('pointerdown',e=>{if(e.button!==0)return;canvas.setPointerCapture(e.pointerId);drag={x:e.clientX,y:e.clientY,vx:view.x,vy:view.y,moved:false};canvas.classList.add('dragging');});
canvas.addEventListener('pointermove',e=>{if(drag){const dx=e.clientX-drag.x,dy=e.clientY-drag.y;if(Math.hypot(dx,dy)>4)drag.moved=true;if(drag.moved){view.x=drag.vx+dx;view.y=drag.vy+dy;draw();}}else{const rect=canvas.getBoundingClientRect(),id=hit(e.clientX-rect.left,e.clientY-rect.top);if(id!==hovered){hovered=id;const n=projection.nodes.find(n=>n.id===id);
    canvas.title=n?.members?n.name+' · '+n.members.length+' files · '+n.internal+' internal · '+n.incoming+' in · '+n.outgoing+' out':id||'';draw();}}});
canvas.addEventListener('pointerup',e=>{if(!drag)return;const moved=drag.moved;drag=null;canvas.classList.remove('dragging');if(!moved){const rect=canvas.getBoundingClientRect(),id=hit(e.clientX-rect.left,e.clientY-rect.top);if(id)activate(id);}});
canvas.addEventListener('pointercancel',()=>{drag=null;canvas.classList.remove('dragging');});
canvas.addEventListener('pointerleave',()=>{if(!drag){hovered=null;draw();}});
canvas.addEventListener('wheel',e=>{e.preventDefault();const rect=canvas.getBoundingClientRect();zoom(Math.exp(-e.deltaY*.0014),e.clientX-rect.left,e.clientY-rect.top);},{passive:false});
new ResizeObserver(()=>{const empty=!width||!height;resize();if(empty&&points.size)fit();}).observe($('canvas-wrap'));
$('scan-form').addEventListener('submit',e=>{e.preventDefault();scan();});
for (const id of ['file-search','language','cycles-only','directory','hide-tests','hide-config','hide-type-only']) {
  $(id).addEventListener(id==='file-search'?'input':'change',() => {
    selectedGroup=null;
    if (selection && !filteredFiles().some(node => node.id === selection)) {
      selection = null;
      if(mode==='focus') mode = 'all';
    }
    renderList();
    renderInspector();
    rebuildGraph();
  });
}
$('modes').onclick=e=>{
  if(!e.target.dataset.mode) return;
  mode=e.target.dataset.mode;
  if(selectedGroup && mode==='matrix') $('groups').checked=true;
  renderInspector();
  rebuildGraph();
};
for(const id of ['depth','direction','hops','neighbors','sort','groups']) {
  $(id).onchange=()=>{if(id==='depth'){selectedGroup=null;manualDepth=true;openDirectories.clear();}renderInspector();rebuildGraph();};
}
$('collapse').onclick=()=>{selectedGroup=null;expanded.clear();renderInspector();rebuildGraph();};
$('layout-free').addEventListener('click',()=>{layoutMode='free';rebuildGraph();});
$('layout-dirs').addEventListener('click',()=>{layoutMode='directories';rebuildGraph();});
$('labels-toggle').addEventListener('click',()=>{showLabels=!showLabels;saveSettings();$('labels-toggle').classList.toggle('active',showLabels);$('labels-toggle').setAttribute('aria-pressed',String(showLabels));draw();});
$('clear-selection').addEventListener('click',()=>{selectedGroup=null;selection=null;if(mode==='focus')mode='all';renderList();renderInspector();rebuildGraph();});
$('fit-button').addEventListener('click',fit);$('zoom-in').addEventListener('click',()=>zoom(1.25));$('zoom-out').addEventListener('click',()=>zoom(.8));
$('diagnostic-button').addEventListener('click',()=>{$('diagnostics').showModal();});$('close-diagnostics').addEventListener('click',()=>{$('diagnostics').close();});
$('export-button').addEventListener('click',()=>{if(!report)return;const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=`${report.name}-xenoravel.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
