'use strict';

function shortSymbol(label) {
  const chars=Array.from(label);
  return chars.length>17?chars.slice(0,6).join('')+'…'+chars.slice(-10).join(''):label;
}

function symbolLayout(nodes) {
  const columns = new Map(), points = new Map();
  for (const node of nodes) {
    if (!columns.has(node.rank)) columns.set(node.rank, []);
    columns.get(node.rank).push(node);
  }
  for (const [rank, items] of columns) {
    items.forEach((node, i) => points.set(node.id, {
      x:rank * 285, y:(i - (items.length - 1)/2) * 94
    }));
  }
  return points;
}

if (typeof module !== 'undefined') module.exports = {symbolLayout,shortSymbol};

const Symbols = typeof document === 'undefined' ? null : (() => {
  const dialog = $('symbols'), stage = $('sym-stage'), detail = $('sym-detail');
  const palette = {call:'#9be0c3',new:'#81b7f4',member_of:'#e4bf72',inherits:'#bf9ffa',
    implements:'#ffa393',extends_type:'#df94cc',read:'#72dce8',write:'#ffb470'};
  const fields = ['q','directory','file','language','kind'];
  const pending = new Map();
  let active, expanded, timer, previousFile, lastGraph, scanId, section='calls';
  const input = key => $('sym-'+key);
  const button = (label, action, style='') => {
    const b = el('button',label,style);
    b.onclick = action;
    return b;
  };
  const name = n => n.qualified || n.name;
  const kind = n => n.synthetic ? 'synthetic '+n.kind : n.kind;
  const location = n => n.file + (n.line ? ':'+n.line+':'+n.column : '');
  const link = n => button(name(n)+' · '+kind(n)+' · '+location(n),()=>choose(n),'detail-link');

  async function request(route, data, render) {
    pending.get(route)?.abort();
    const controller = new AbortController();
    pending.set(route,controller);
    const status = input('status');
    status.className = '';
    status.textContent = 'Loading…';
    try {
      const response = await fetch('/api/'+route,{method:'POST',signal:controller.signal,
        headers:{'Content-Type':'application/json','X-RepoTrellis-Token':config.token},
        body:JSON.stringify({...data,scan:scanId})});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      if (!controller.signal.aborted) render(result);
    } catch (error) {
      if (!controller.signal.aborted) {
        status.className = 'error';
        status.textContent = error.message;
        if (route==='source') $('source-code').textContent = error.message;
      }
    } finally {
      if (pending.get(route)===controller) pending.delete(route);
      if (!pending.size && !status.className) status.textContent = active ?
        'Select a node to center it · + expands one branch · Drag to pan' : 'Select a symbol to explore its neighborhood.';
    }
  }

  function pager(box,offset,result,load) {
    const end = offset + result.items.length;
    const prev = button('←',()=>load(offset-40)), next = button('→',()=>load(end));
    prev.disabled = !offset;
    next.disabled = end >= result.total;
    prev.title='Previous page';
    next.title='Next page';
    box.replaceChildren(prev,el('span',(end ? offset+1+'–'+end+' / ' : '')+result.total),next);
  }

  const exclude = () => ['is_test','is_config'].filter(k=>input(k).checked);
  function search(offset=0) {
    clearTimeout(timer);
    const filters = Object.fromEntries(fields.map(k=>[k,input(k).value]));
    const recommend = input('recommend').checked && !filters.kind;
    request('symbols',{...filters,offset,exclude:exclude(),recommend},result=>{
      if (!input('kind').options.length) fillSelect(input('kind'),result.types,'All kinds','');
      pager(input('pages'),offset,result,search);
      input('coverage').textContent = result.skipped+' files skipped'+(result.truncated?' · Scan truncated':'')+
        (result.recommended?' · Recommended functions, classes and methods':'');
      const list = input('list');
      list.replaceChildren();
      if (!result.total) {
        const file = input('file').value;
        let message = 'No matches. Try clearing filters.';
        if (recommend && file) message = 'No recommended functions, classes or methods in this file. Uncheck Recommended symbols to browse imports, parameters and variables.';
        else if (recommend) message = 'No recommended functions, classes or methods match. Uncheck Recommended symbols to browse every declaration kind.';
        else if (file) message = 'No symbols in this file match the current filters. The file may have been skipped by the symbol index.';
        list.append(el('p',message,'empty'));
      }
      for (const n of result.items) {
        const row = button((n.level?'↳ ':'')+name(n),()=>choose(n),'file-row');
        row.dataset.uid = n.id;
        row.style.paddingLeft = (6+Math.min(n.level,5)*10)+'px';
        const links = n.resolved_links ? ' · '+n.resolved_links+' resolved links' : '';
        row.append(el('small',kind(n)+' · '+location(n)+links));
        list.append(row);
      }
      list.scrollTop=0;
      highlight();
    });
  }

  function highlight() {
    for (const b of input('list').children) b.classList.toggle('selected',b.dataset.uid===active?.id);
  }

  function scope(file='',directory='') {
    for (const key of fields) input(key).value='';
    input('file').value=file;
    input('directory').value=directory;
    search();
  }

  function crumbs(file, node) {
    const nav = $('crumbs');
    nav.replaceChildren(button(report.name,()=>scope(),'text-button'));
    if (!file) return;
    const parts = file.split('/');
    parts.forEach((part,i)=>{
      const dir = parts.slice(0,i+1).join('/');
      nav.append(' › ',button(part,()=>i===parts.length-1?scope(file):scope('',dir),'text-button'));
    });
    if (node) nav.append(' › '+name(node));
  }

  function choose(node) {
    active=node;
    expanded=new Set();
    crumbs(node.file,node);
    highlight();
    graph();
  }

  function graph(offset=0, pageOnly=false) {
    if (!active) return;
    const kinds = [...input('kinds').querySelectorAll(':checked')].map(b=>b.value);
    const nodes = +input('limit').value;
    if (!pageOnly) {
      lastGraph=null;
      stage.replaceChildren();
      detail.replaceChildren();
      input('count').textContent='';
    }
    request('neighborhood',{id:active.id,exclude:exclude(),depth:+input('depth').value,direction:input('direction').value,
      nodes,edges:nodes===15?32:80,kinds,candidates:input('candidates').checked,expand:[...expanded],offset,section},r=>{
      lastGraph=r;
      if (!pageOnly) drawGraph(r);
      inspect(r,offset);
    });
  }

  function source(n,line=n.line||1) {
    if (!$('source').open) $('source').showModal();
    const code=$('source-code');
    code.textContent='Loading…';
    $('source-name').textContent=location(n);
    request('source',{file:n.file,line},r=>{
      code.replaceChildren();
      if(r.start>1) code.append(button('↑ Earlier',()=>source(n,Math.max(1,r.start-50))));
      r.lines.forEach((text,i)=>{
        const number=r.start+i;
        const row=el('div',undefined,number===n.line?'current':'');
        row.append(el('span',number),text);
        code.append(row);
      });
      if(r.start+r.lines.length<=r.total) code.append(button('↓ Later',()=>source(n,r.start+r.lines.length+50>r.total?r.total:r.start+r.lines.length+50)));
      if(r.clipped) code.append(el('p','Long lines clipped at 2,000 characters.'));
      code.scrollTop=0;
      code.querySelector('.current')?.scrollIntoView({block:'center'});
    });
  }

  function inspect(r,offset) {
    const n=r.nodes[0], m=r.metrics;
    detail.replaceChildren(el('h2',n.name),el('div',name(n)+' · '+kind(n)),
      button(location(n),()=>source(n),'detail-link'),
      button('Show in file graph',()=>{
        if (!files.has(n.file)) return input('status').textContent='File changed. Analyze again.';
        if (!filteredFiles().some(f=>f.id===n.file)) {
          $('file-search').value='';
          for(const key of ['language','directory']) $(key).value='all';
          for(const key of ['hide-tests','hide-config','cycles-only']) $(key).checked=false;
          renderList();
        }
        dialog.close();
        mode='all';
        select(n.file);
        rebuildGraph();
      }));
    detail.append(Impact.launch(n));
    if (!r.edges.length) detail.append(el('p', input('candidates').checked ?
      'No visible links in this neighborhood. Dynamic calls, skipped files and excluded relation types can hide real connections.' :
      'No resolved links in this neighborhood. Enable Candidates to inspect uncertain targets, or check direction and relation types. Missing edges are not proof that a call cannot occur.','metric-note'));
    if (r.parent) detail.append(el('p','Parent scope · '+n.scope),link(r.parent));
    detail.append(el('p',m.callers+' resolved callers · '+m.targets+' unique resolved targets'),
      el('p',m.calls+' call sites · '+(m.calls-m.ambiguous-m.unresolved_calls)+' resolved · '+m.ambiguous+' candidate · '+m.unresolved_calls+' unresolved'),
      el('h3','Inspector · '+r.total));
    const filter=el('select');
    filter.setAttribute('aria-label','Inspector relations');
    for(const [value,label] of Object.entries({calls:'Calls',all:'All relations',in:'Incoming',out:'Outgoing',
      candidate:'Candidates',missing:'Unresolved calls'})) filter.add(new Option(label,value));
    filter.value=section;
    filter.onchange=()=>{section=filter.value;graph(0,true);};
    detail.append(filter);
    const pages=el('div',undefined,'sym-bar');
    if(r.total>40) {
      pager(pages,offset,r,i=>graph(i,true));
      detail.append(pages);
    }
    for (const item of r.items) {
      const box=el('div',undefined,'symbol-row '+item.status);
      box.append(el('strong',(item.side==='in'?'Incoming':'Outgoing')+' · '+item.relation+' · '+item.status));
      if(item.line) box.append(button('#'+item.site+' '+item.name+' · '+location(item),()=>source(item),'detail-link'));
      if(item.side==='in') box.append(link(item.caller));
      if(item.targets.length>1) box.append(el('small','Alternatives at this site'));
      if(item.side==='out'||item.targets.length>1) for(const target of item.targets) box.append(link(target));
      detail.append(box);
    }
    detail.scrollTop=0;
    if(offset) detail.scrollTop=pages.getBoundingClientRect().top-detail.getBoundingClientRect().top;
  }

  function svg(parent,tag,attrs={},text) {
    const e=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [key,value] of Object.entries(attrs)) e.setAttribute(key,value);
    if(text!==undefined) e.textContent=text;
    parent.append(e);
    return e;
  }

  function drawGraph(r) {
    const points=symbolLayout(r.nodes);
    const positions=[...points.values()];
    const xs=positions.map(p=>p.x), ys=positions.map(p=>p.y);
    stage.replaceChildren();
    const scene=svg(stage,'svg'), group=svg(scene,'g');
    let x,y,k;
    function transform() {
      group.setAttribute('transform','translate('+x+' '+y+') scale('+k+')');
    }
    function fit(min=0) {
      const left=Math.min(...xs), right=Math.max(...xs), top=Math.min(...ys), bottom=Math.max(...ys);
      k=Math.max(min,Math.min(1.2,stage.clientWidth/(right-left+270),stage.clientHeight/(bottom-top+145)));
      x=(stage.clientWidth-(right+left)*k)/2;
      y=(stage.clientHeight-(bottom+top)*k)/2;
      transform();
    }
    function zoom(factor,cx=stage.clientWidth/2,cy=stage.clientHeight/2) {
      const next=Math.min(3,Math.max(.05,k*factor));
      x=cx+(x-cx)*next/k;
      y=cy+(y-cy)*next/k;
      k=next;
      transform();
    }
    input('fit').onclick=()=>fit();
    input('minus').onclick=()=>zoom(.8);
    input('plus').onclick=()=>zoom(1.25);
    stage.onwheel=e=>{
      e.preventDefault();
      const rect=stage.getBoundingClientRect();
      zoom(e.deltaY>0?.9:1.1,e.clientX-rect.left,e.clientY-rect.top);
    };
    stage.onpointerdown=e=>{
      if(e.target.closest('[role=button]')) return;
      stage.setPointerCapture(e.pointerId);
      stage.onpointermove=ev=>{x+=ev.movementX;y+=ev.movementY;transform();};
      stage.onlostpointercapture=()=>stage.onpointermove=null;
    };
    stage.onkeydown=e=>{
      if(e.key==='+'||e.key==='=') zoom(1.25);
      else if(e.key==='-') zoom(.8);
      else if(e.key.startsWith('Arrow')){
        e.preventDefault();
        x+=({ArrowLeft:40,ArrowRight:-40}[e.key]||0);
        y+=({ArrowUp:40,ArrowDown:-40}[e.key]||0);
        transform();
      }
    };
    const defs=svg(scene,'defs');
    for(const [key,color] of Object.entries(palette)){
      const marker=svg(defs,'marker',{id:'tip-'+key,markerWidth:7,markerHeight:7,refX:6,refY:3,orient:'auto'});
      svg(marker,'path',{d:'M0 0 L6 3 L0 6 Z',fill:color});
    }
    const lanes=new Map();
    for(const edge of r.edges){
      const a=points.get(edge.source), b=points.get(edge.target);
      const laneKey=JSON.stringify([edge.source,edge.target].sort());
      const lane=lanes.get(laneKey)||0;
      lanes.set(laneKey,lane+1);
      const sign=Math.sign(b.x-a.x);
      const shift=(lane%2?-1:1)*Math.ceil(lane/2)*9;
      const mid=(a.x+b.x)/2;
      const d=a===b ? `M${a.x-35} ${a.y-29} c-35 -65 105 -65 70 0` :
        !sign ? `M${a.x+95} ${a.y} c60 0 60 ${b.y-a.y} 0 ${b.y-a.y}` :
        `M${a.x+95*sign} ${a.y+shift} C${mid} ${a.y+shift} ${mid} ${b.y+shift} ${b.x-95*sign} ${b.y+shift}`;
      const path=svg(group,'path',{d,fill:'none',stroke:palette[edge.kind],'stroke-width':2,
        'stroke-dasharray':edge.status==='candidate'?'5 4':'none','marker-end':'url(#tip-'+edge.kind+')'});
      svg(path,'title',{},edge.kind+' · '+edge.status+(edge.count?' · '+edge.count+' sites · first #'+edge.firstSite:''));
    }
    function action(parent,label,run) {
      const item=svg(parent,'g',{tabindex:0,role:'button','aria-label':label});
      svg(item,'title',{},label);
      item.onclick=run;
      item.onkeydown=e=>{
        if(e.key==='Enter'||e.key===' '){e.preventDefault();run();}
      };
      return item;
    }
    for(const n of r.nodes){
      const p=points.get(n.id);
      const g=svg(group,'g',{transform:`translate(${p.x} ${p.y})`});
      const item=action(g,name(n)+' · '+kind(n)+' · '+location(n),()=>choose(n));
      svg(item,'rect',{x:-94,y:-29,width:188,height:58,rx:8,fill:n.rank?'#202932':'#243f37',stroke:n.rank?'#556371':'#9be0c3'});
      const label=name(n);
      svg(item,'text',{x:-84,y:-4,fill:'#e5e9ef','font-size':13},shortSymbol(label));
      const sub=kind(n)+' · '+n.file.split('/').pop()+(n.line?':'+n.line:'');
      svg(item,'text',{x:-84,y:15,fill:'#bdcad9','font-size':10},sub.length>29?sub.slice(0,11)+'…'+sub.slice(-16):sub);
      if(Math.abs(n.rank)>=+input('depth').value){
        const more=action(g,'Expand or collapse '+name(n),()=>{
          if(expanded.has(n.id)) expanded.delete(n.id);
          else expanded.add(n.id);
          graph();
        });
        svg(more,'rect',{x:66,y:-24,width:23,height:23,rx:5,fill:'#344552'});
        svg(more,'text',{x:71,y:-7,fill:'#9be0c3','font-size':17},expanded.has(n.id)?'−':'+');
      }
    }
    fit(.82);
    input('count').textContent=r.nodes.length+' nodes · '+r.edges.length+' edges · Hidden by limits: '+r.hiddenNodes+' nodes, '+r.hiddenEdges+' edges';
  }

  for(const [key,color] of Object.entries(palette)){
    const label=el('label'), box=el('input');
    box.type='checkbox';
    box.value=key;
    box.checked=['call','new'].includes(key);
    label.style.color=color;
    label.append(box,key.replace('_',' '));
    input('kinds').append(label);
  }
  input('controls').onchange=e=>{
    expanded=new Set();
    if(e.target.id.startsWith('sym-is_')) search();
    graph();
  };
  input('search').oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>search(),180);};
  for (const key of ['directory','file','language','kind']) input(key).onchange=()=>search();
  input('recommend').onchange=()=>search();
  input('clear').onclick=()=>{
    input('is_test').checked=input('is_config').checked=false;
    input('recommend').checked=true;
    scope();
    expanded=new Set();
    graph();
  };
  input('back').onclick=()=>dialog.close();
  $('source-close').onclick=()=>$('source').close();
  $('symbol-open').onclick=()=>open(selection||'');

  function reset(id) {
    if(dialog.open) dialog.close();
    $('source-code').replaceChildren();
    scanId=id;
    clearTimeout(timer);
    for(const c of pending.values()) c.abort();
    pending.clear();
    active=previousFile=lastGraph=null;
    section='calls';
    stage.replaceChildren();
    detail.replaceChildren();
    input('list').replaceChildren();
    input('count').textContent='';
    input('kind').replaceChildren();
    input('recommend').checked=true;
    $('symbol-open').disabled=false;
    for(const b of input('kinds').querySelectorAll('input')) b.checked=['call','new'].includes(b.value);
    input('candidates').checked=false;
    for(const key of ['limit','direction','depth']) input(key).selectedIndex=0;
  }

  function open(file) {
    dialog.showModal();
    if(previousFile!==file){
      pending.get('neighborhood')?.abort();
      previousFile=file;
      active=lastGraph=null;
      detail.replaceChildren(el('p', file ?
        'Recommended functions, classes and methods from this file are listed first. Select one to see resolved callers and references. Uncheck Recommended symbols to browse every declaration kind.' :
        'Select a recommended function, class or method to see its declaration, callers and references. Uncheck Recommended symbols to browse every declaration kind.','empty'));
      stage.replaceChildren(el('p', file ?
        'Choose a recommended symbol from this file to begin.' :
        'Choose a symbol from the list to begin.','graph-empty'));
      input('count').textContent='';
      fillSelect(input('file'),[...files.keys()].sort(),'All files','');
      fillSelect(input('directory'),directoryOptions(report.nodes).filter(d=>d!=='.'),'All directories','');
      fillSelect(input('language'),Object.keys(report.stats.languages),'All languages','');
      crumbs(file);
      scope(file);
    } else if (!lastGraph && !pending.size) search();
    input('q').focus();
  }
  return {open,reset,source,choose};
})();


