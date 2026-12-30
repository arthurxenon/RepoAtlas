const openDirectories = new Set(), openCycles = new Set();
let expanded = openDirectories;
let projection, selectedNode = null, selectedGroup = null;
function filteredGraph() {
  return Views.filter(report,{
    query:$('file-search').value.trim().toLowerCase(), language:$('language').value,
    directory:$('directory').value, cycles:$('cycles-only').checked,
    tests:$('hide-tests').checked, config:$('hide-config').checked, types:hideTypeOnly()
  });
}

function activate(id) {
  const node = projection.nodes.find(n=>n.id===id);
  if (!node?.members) return select(id);
  selectedGroup=mode==='hierarchy'?null:node;
  if(mode!=='matrix') expanded.add(id);
  rebuildGraph();
  if(!selectedGroup) showGroup(node);
}

function showGroup(node) {
  const id=node.id;
  const block = section(node.directory,node.members.length);
  block.append(el('p',node.internal+' internal imports · '+node.incoming+' incoming · '+node.outgoing+' outgoing','metric-note'));
  if(mode==='overview'||mode==='hierarchy') {
    const back=el('button','Collapse group','detail-link');
    back.onclick=()=>{selectedGroup=null;expanded.delete(id);renderInspector();rebuildGraph();};
    block.append(back);
  }
  for (const member of node.members) block.append(fileLink(member));
  $('detail').replaceChildren(block);
  $('clear-selection').hidden=false;
}

function rebuildGraph() {
  if (!report) return;
  hovered=null;
  canvas.title='';
  saveSettings();
  const matrix=mode==='matrix', overview=mode==='overview', hierarchy=mode==='hierarchy';
  expanded=hierarchy ? openCycles : openDirectories;
  const grouped=overview || (matrix && $('groups').checked);
  const depth=Math.max(1,Math.min(99,+$('depth').value||1));
  for (const button of $('modes').children) button.classList.toggle('active',button.dataset.mode===mode);
  $('matrix').hidden=!matrix;
  $('canvas-wrap').hidden=matrix;
  document.querySelector('.graph-footer').hidden=matrix;
  $('groups-label').hidden=$('sort').hidden=!matrix;
  $('depth-label').hidden=!grouped;
  $('depth').value=depth;
  $('collapse').hidden=!(overview||hierarchy);
  $('hops-label').hidden=$('direction').hidden=mode!=='focus';
  $('neighbors-label').hidden=mode!=='all';
  $('neighbors').disabled=!selection;
  $('layout-free').hidden=$('layout-dirs').hidden=!['all','focus'].includes(mode);
  $('labels-toggle').hidden=$('fit-button').hidden=matrix;
  $('layout-free').classList.toggle('active',layoutMode==='free');
  $('layout-dirs').classList.toggle('active',layoutMode==='directories');

  let graph=filteredGraph();
  if (selection && (mode==='focus' || (mode==='all' && $('neighbors').checked))) {
    graph=Views.focus(graph,selection,mode==='focus'?+$('hops').value:1,mode==='focus'?$('direction').value:'both');
  }
  projection=grouped ? Views.directories(graph,depth,matrix?new Set():expanded,matrix)
    : hierarchy ? Views.condense(graph,expanded) : Views.aggregate(graph,n=>n.id);
  selectedNode=projection.owners.get(selection);
  if(grouped && selectedGroup) {
    showGroup(selectedGroup);
    if(!expanded.has(selectedGroup.id)||matrix) selectedNode=selectedGroup.id;
  }
  if (matrix) {
    const sort=$('sort').value;
    projection.nodes.sort((a,b)=> (sort==='Degree' ? b.in_degree+b.out_degree-a.in_degree-a.out_degree :
      sort==='Name' ? a.name.localeCompare(b.name) : a.directory.localeCompare(b.directory)) || a.id.localeCompare(b.id));
    $('graph-caption').textContent=projection.nodes.length+' rows · importer → column · mint runtime candidate / violet type / gold mixed · click a cell';
    paintMatrix();
    const index=projection.nodes.findIndex(n=>n.id===selectedNode);
    if(index>=0) {
      matrixBox.scrollTop=Math.max(0,index*cell-matrixBox.clientHeight/3);
      matrixBox.scrollLeft=Math.max(0,index*cell-matrixBox.clientWidth/3);
    }
    return;
  }
  const total=projection.nodes.length;
  visible=projection.nodes;
  if(total>MAX_GRAPH) {
    visible=[...visible].sort((a,b)=>Number(b.id===selectedNode)-Number(a.id===selectedNode) ||
      b.in_degree+b.out_degree-a.in_degree-a.out_degree).slice(0,MAX_GRAPH);
  }
  const ids=new Set(visible.map(n=>n.id));
  graphEdges=projection.edges.filter(e=>ids.has(e.source)&&ids.has(e.target));
  $('graph-caption').textContent=visible.length+(total>MAX_GRAPH?' of '+total+' · filter or use Matrix':'')+
    ' nodes · '+graphEdges.length+' links'+(overview?' · click to expand · nodes count files · arrows count imports':
    hierarchy?' · importer above dependency · click cycles to expand':'')+(hideTypeOnly()?' · type-only hidden':'');
  $('graph-empty').hidden=visible.length>0;
  groupBoxes=[];
  if (hierarchy) points=Views.layered({...projection,nodes:visible,edges:graphEdges});
  else layout();
  resize();
  fit();
}

const matrixBox=$('matrix'), grid=$('grid'), cell=23;
function margins() {
  return [Math.min(190,Math.floor(matrixBox.clientWidth*.38)),Math.min(125,Math.floor(matrixBox.clientHeight*.36))];
}
function paintMatrix() {
  if (matrixBox.hidden || !projection) return;
  const nodes=projection.nodes, [left,top]=margins(), size=nodes.length*cell;
  $('extent').style.width=left+size+'px';
  $('extent').style.height=top+size+'px';
  const w=Math.min(matrixBox.clientWidth,left+size),h=Math.min(matrixBox.clientHeight,top+size);
  const scale=devicePixelRatio||1;
  grid.width=w*scale; grid.height=h*scale;
  grid.style.width=w+'px'; grid.style.height=h+'px';
  const c=grid.getContext('2d');
  c.scale(scale,scale);
  c.font='11px Segoe UI, sans-serif';
  const sx=matrixBox.scrollLeft,sy=matrixBox.scrollTop;
  const label=n=>n.members?n.directory:n.id;
  const startX=Math.floor(sx/cell),startY=Math.floor(sy/cell);
  for(let i=startY;i<nodes.length;i++) {
    const y=top+i*cell-sy;
    if(y>=h) break;
    for(let j=startX;j<nodes.length;j++) {
      const x=left+j*cell-sx;
      if(x>=w) break;
      const edge=projection.cells.get(nodes[i].id+'\0'+nodes[j].id);
      c.fillStyle=edge?(edge.mixed?'#e4bf72':edge.type_only?'#b2a3ef':'#9be0c3'):
        i===j?'#475262':nodes[i].directory===nodes[j].directory?'#273442':'#1f262f';
      c.fillRect(x,y,cell-2,cell-2);
      if(edge && edge.count>1) {c.fillStyle='#14191f';c.fillText(edge.count,x+4,y+14,15);}
    }
  }
  c.fillStyle='#171b21';c.fillRect(0,0,left,h);c.fillRect(0,0,w,top);
  for (const vertical of [false,true]) {
    c.save();
    c.beginPath();
    if(vertical) c.rect(left,0,w-left,top); else c.rect(0,top,left,h-top);
    c.clip();
    for(let i=vertical?startX:startY;i<nodes.length;i++) {
      const pos=i*cell-(vertical?sx:sy);
      if(pos>(vertical?w:h)) break;
      c.save();
      c.fillStyle=nodes[i].id===selectedNode?'#9be0c3':'#c3cfdb';
      if(vertical){c.translate(left+pos+14,top-6);c.rotate(-Math.PI/2);}
      else c.translate(6,top+pos+14);
      const max=vertical?top-10:left-12;
      let text=label(nodes[i]).slice(-48);
      while(text.length>2 && c.measureText(text).width>max) text='…'+text.slice(2);
      c.fillText(text,0,0); c.restore();
    }
    c.restore();
  }
  c.fillStyle='#9be0c3';c.fillText(nodes.length?'From ↓  /  To →':'No files',8,top-10);
}
function matrixHit(e) {
  const [left,top]=margins();
  const a=e.offsetY<top?null:projection.nodes[Math.floor((e.offsetY-top+matrixBox.scrollTop)/cell)];
  const b=e.offsetX<left?null:projection.nodes[Math.floor((e.offsetX-left+matrixBox.scrollLeft)/cell)];
  return {a,b,edge:a&&b&&projection.cells.get(a.id+'\0'+b.id)};
}
grid.onmousemove=e=>{
  const {a,b,edge}=matrixHit(e);
  grid.title=[a,b].filter(Boolean).map(n=>n.id).join(' → ')+(edge?' · '+edge.count+' imports':'');
};
grid.onclick=e=>{
  const {a,b,edge}=matrixHit(e);
  if (!a || !b) {
    const n=a||b;
    if(n) activate(n.id);
    return;
  }
  const block=section(a.id+' → '+b.id,edge?.count||0);
  if(!edge) block.append(el('p','No visible dependency','muted'));
  for(const pair of edge?.parts||[]) {
    block.append(fileLink(pair.source),fileLink(pair.target,' ← target'));
    for(const ref of files.get(pair.source).imports.filter(r=>r.target===pair.target && !(hideTypeOnly() && r.type_only))) {
      block.append(el('p','L'+ref.line+(ref.column?':'+ref.column:'')+' · '+ref.kind+
        (ref.type_only?' type':ref.mixed?' mixed':'')+' · '+'.'.repeat(ref.level)+ref.module+
        (ref.name?' '+ref.name:'')+(ref.alias?' as '+ref.alias:''),'metric-note'));
    }
  }
  $('detail').replaceChildren(block);
  $('clear-selection').hidden=false;
};
matrixBox.onscroll=paintMatrix;
new ResizeObserver(paintMatrix).observe(matrixBox);

function architectureDetails(summary) {
  const dirs=Views.directories(report,Infinity);
  const cycles=Views.condense(dirs).components;
  const coupling=section('Directory coupling',dirs.edges.length);
  coupling.append(el('p','Ordered directory pairs. Counts show file pairs and import references across the boundary.','metric-note'));
  for (const edge of dirs.edges.sort((a,b)=>b.count-a.count)) {
    coupling.append(el('div',edge.source.slice(1)+' → '+edge.target.slice(1)+' · '+edge.parts.length+' pairs · '+edge.count+' imports','symbol-row'));
  }
  const groups=section('Directory cycles',cycles.length);
  groups.append(el('p','Mutually reachable directories. Different files can provide each direction even without a file cycle.','metric-note'));
  for (const group of cycles) groups.append(el('p',group.map(id=>id.slice(1)).join(' · '),'symbol-row'));
  const degree=n=>n.in_degree+n.out_degree;
  const top=section('Highest combined degree');
  top.append(el('p','Top ten by incoming plus outgoing file links. Review in context. High counts alone establish no defect.','metric-note'));
  for (const n of report.nodes.filter(degree).sort((a,b)=>degree(b)-degree(a)).slice(0,10)) top.append(fileLink(n.id,' · '+degree(n)));
  const missing=section('Unresolved imports');
  missing.append(el('p','Local references without an indexed target. Check configuration, ignored files and scan limits.','metric-note'));
  for (const n of report.nodes) if(n.unresolved.length) missing.append(fileLink(n.id,' · '+n.unresolved.join(', ')));
  summary.append(top,coupling,groups,missing);
}

start();
