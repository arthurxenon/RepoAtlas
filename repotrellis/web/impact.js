'use strict';

function displayMatch(n,lang,dir,category){
  if(lang&&lang!==n.language||dir&&dir!==n.directory) return false;
  if(category==='test') return n.is_test;
  if(category==='config') return n.is_config;
  return category!=='other'||(!n.is_config&&!n.is_test);
}

if(typeof module!=='undefined') module.exports={displayMatch};

const Impact = typeof document==='undefined'?null:(() => {
  const dialog=$('analysis'), form=$('analysis-form'), output=$('a-output');
  const field=k=>$('a-'+k);
  let scan, start, file, revision=0, page=0;
  const label=n=>n.kind==='file'?n.file:(n.qualified||n.name)+' · '+n.file+':'+(n.line||1);
  function button(text, action, style='detail-link'){
    const b=el('button',text,style);
    b.type='button';
    b.onclick=action;
    return b;
  }
  function reset(id){
    revision++;
    scan=id;
    dialog.close();
    output.replaceChildren();
  }
  function jump(n){
    dialog.close();
    $('diagnostics').close();
    if(n.kind==='file'){
      $('symbols').close();
      if(!filteredFiles().some(f=>f.id===n.file)){
        $('file-search').value='';
        for(const k of ['language','directory']) $(k).value='all';
        for(const k of ['hide-tests','hide-config','cycles-only']) $(k).checked=false;
        renderList();
      }
      select(n.file);
    } else {
      Symbols.open(n.file);
      Symbols.choose(n);
    }
  }
  const link=n=>button(label(n),()=>jump(n));
  async function request(route,data,render){
    const token=++revision;
    output.textContent='Loading…';
    try {
      const response=await fetch('/api/'+route,{method:'POST',
        headers:{'Content-Type':'application/json','X-RepoTrellis-Token':config.token},
        body:JSON.stringify({...data,scan})});
      const result=await response.json();
      if(token!==revision) return;
      if(!response.ok) throw new Error(result.error);
      output.replaceChildren();
      render(result);
    } catch(error){
      if(token===revision) output.textContent=error.message;
    }
  }
  function targets(offset=0){
    page=offset;
    const q=field('query').value, select=field('end');
    select.replaceChildren();
    select.required=true;
    field('prev').disabled=field('next').disabled=true;
    function show({items,total}){
      for(const n of items) select.add(new Option(label(n),n.id));
      field('prev').disabled=!offset;
      field('next').disabled=offset+items.length>=total;
      if(!total) output.textContent='No matching endpoints.';
    }
    if(file){
      const matches=[...files.keys()].filter(p=>p.toLowerCase().includes(q.toLowerCase()));
      show({items:matches.slice(offset,offset+40).map(id=>({id,file:id,kind:'file'})),total:matches.length});
    } else request('symbols',{q,offset},show);
  }
  function modeChanged(){
    const path=field('mode').value==='path';
    field('picker').hidden=!path;
    field('end').disabled=!path;
    field('direction').value=path?'downstream':'upstream';
    field('limit').max=path?8:200;
    field('limit').value=path?3:100;
    if(path) targets();
  }
  form.oninput=()=>{
    revision++;
    output.replaceChildren();
    if(!field('picker').hidden&&!field('end').options.length) targets();
  };
  field('mode').onchange=modeChanged;
  field('query').oninput=e=>{e.stopPropagation();output.replaceChildren();targets();};
  field('prev').onclick=()=>{output.replaceChildren();targets(page-40);};
  field('next').onclick=()=>{output.replaceChildren();targets(page+40);};
  $('analysis-close').onclick=()=>dialog.close();
  function launch(n){
    return button('Impact Analysis · Dependency Path',()=>{
      revision++;
      file=!n.file;
      if(file) field('types').checked=!$('hide-type-only').checked;
      start=n.id;
      $('analysis-title').textContent=file?n.id:label(n);
      form.hidden=false;
      field('graph').hidden=file;
      field('types').parentElement.hidden=!file;
      field('candidates').parentElement.hidden=file;
      field('query').value='';
      output.replaceChildren();
      dialog.showModal();
      modeChanged();
    });
  }
  form.onsubmit=e=>{
    e.preventDefault();
    const route=field('mode').value;
    const query={start,graph:file?'file':field('graph').value,direction:field('direction').value,
      candidates:!file&&field('candidates').checked,depth:+field('depth').value,limit:+field('limit').value};
    if(file) query.include_types=field('types').checked;
    if(route==='path') query.end=field('end').value;
    request(route,query,r=>results(r,query));
  };
  function chain(item,r,reverse){
    const box=el('div',undefined,'witness');
    box.append(link(r.nodes[item.path[0]]));
    item.edges.forEach((id,i)=>{
      const edge=r.edges[id];
      const step=el('div',(reverse?'← ':'→ ')+edge.kind+' · '+edge.status+(edge.dependency?' / '+edge.dependency:''),edge.status);
      for(const site of edge.sites){
        const text=(site.site===undefined?'':' #'+site.site)+' '+site.file+':'+site.line+
          (site.column?':'+site.column:'')+(site.alternatives>1?' · '+site.alternatives+' targets':'');
        step.append(button(text,()=>Symbols.source(site),'text-button'));
      }
      box.append(step,link(r.nodes[item.path[i+1]]));
    });
    return box;
  }
  function results(r,query){
    const mode=file?(r.include_types?'all imports':'potential runtime including mixed'):
      (r.candidates?'resolved + candidates':'resolved only');
    output.append(el('p',r.graph+' / '+r.direction+' / '+mode));
    output.append(el('p',r.items.length+' chains · '+r.files.length+' files · '+r.testFiles.length+
      ' test files · '+r.testSymbols.length+' test symbols · '+r.examined+' edges examined'));
    if(r.limits.length||r.truncated||r.skipped) output.append(el('p',
      'Partial coverage · '+r.limits.join(', ')+' · '+r.skipped+' files skipped'+(r.truncated?' · scan truncated':''),'error-box'));
    let coverage = r.items.length ? 'Potential exposure only.' : 'No resolved path found within this search.';
    if (!r.items.length && r.candidates_available) {
      coverage = 'No resolved path found. Candidate links exist, but they are uncertain and are not shown as reliable paths.';
    } else if (!r.items.length && r.graph !== 'file') {
      coverage = 'No resolved or candidate path found within this search. Missing edges do not prove independence.';
    }
    output.append(el('p', coverage + ' Static analysis can miss real dependencies. Direct results are one hop; longer chains are transitive.','metric-note'));
    if (!r.items.length && r.candidates_available && !query.candidates) {
      output.append(button('Include candidates and run again', () => {
        field('candidates').checked = true;
        form.requestSubmit();
      }, 'detail-link'));
    }
    const bar=el('div',undefined,'analysis-bar'), list=el('div');
    output.append(bar,list);
    const filters=['language','directory','category'].map(k=>{
      const select=el('select');
      select.setAttribute('aria-label','Display '+k);
      const values=k==='category'?['test','config','other']:[...new Set(r.items.map(i=>r.nodes[i.id][k]))].sort();
      fillSelect(select,values,'All '+k,'');
      select.onchange=draw;
      bar.append(select);
      return select;
    });
    bar.prepend('Display only');
    bar.append(button('Export all JSON',()=>{
      const a=el('a');
      a.download='repotrellis-analysis.json';
      a.href=URL.createObjectURL(new Blob([JSON.stringify({query,...r})],{type:'application/json'}));
      a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),1000);
    },''));
    function draw(){
      const [lang,dir,category]=filters.map(s=>s.value);
      const groups=new Map();
      list.replaceChildren();
      for(const item of r.items){
        const n=r.nodes[item.id];
        if(!displayMatch(n,lang,dir,category)) continue;
        if(!groups.has(n.file)) groups.set(n.file,[]);
        groups.get(n.file).push(item);
      }
      if(!groups.size&&r.items.length) list.append(el('p','No displayed matches.'));
      const directories=new Map();
      for(const [path,items] of [...groups].sort(([a],[b])=>a.localeCompare(b))){
        const dir=r.nodes[items[0].id].directory;
        if(!directories.has(dir)){
          const folder=el('details');
          folder.append(el('summary',dir+'/'));
          folder.open=groups.size<=10;
          directories.set(dir,folder);
          list.append(folder);
        }
        const group=el('details'), meta=files.get(path);
        group.append(el('summary',path+' · '+items.length+(meta?.is_test?' · test':'')+(meta?.is_config?' · config':'')));
        group.open=groups.size<=6;
        for(const item of items){
          const row=el('details'), n=r.nodes[item.id];
          row.append(el('summary',item.distance+' hops · '+(item.distance===1?'direct':item.distance?'transitive':'self')+
            ' · '+item.status+
            (item.resolvedPath?' / resolved in '+item.resolvedPath.distance+' hops':
              item.resolvedSearch==='limited'?' / resolved search limited':
              item.resolvedSearch==='not-found-in-graph'?' / no resolved route in indexed graph':'')+' · '+(n.qualified||n.name),item.status));
          row.ontoggle=()=>{
            if(!row.open||row.children.length!==1) return;
            const reverse=query.direction==='upstream';
            row.append(chain(item,r,reverse));
            if(item.resolvedPath){
              const alt=el('details');
              alt.append(el('summary','Show fully resolved static path'),chain(item.resolvedPath,r,reverse));
              row.append(alt);
            }
          };
          row.open=!!query.end||r.items.length===1;
          group.append(row);
        }
        if(file){
          const declarations=r.symbols.filter(n=>n.file===path);
          if(declarations.length){
            const block=el('details');
            block.append(el('summary','Declarations in scope · individual impact unknown'));
            block.ontoggle=()=>{if(block.open&&block.children.length===1) block.append(...declarations.map(link));};
            group.append(block);
          }
        }
        directories.get(dir).append(group);
      }
    }
    draw();
  }
  function diagnostics(){
    return button('Connectivity & recursion →',()=>{
      form.hidden=true;
      $('analysis-title').textContent='Architecture · resolved links';
      dialog.showModal();
      request('architecture',{},r=>{
        if(r.skipped||r.truncated) output.append(el('p','Partial scan · '+r.skipped+' files skipped','error-box'));
        output.append(el('p','Fan-in counts unique callers or importers. Fan-out counts direct targets. Reach counts upstream neighbors within four hops. + marks a search boundary. Counts depend on coverage and do not measure design quality.'));
        for(const key of ['file','calls']){
          for(const side of ['fanIn','fanOut']){
            const block=el('details');
            block.append(el('summary',key+' · top '+side));
            for(const row of r[key][side]) block.append(el('small','In '+row.incoming+' · Out '+row.outgoing+' · Reach '+row.reach+(row.limited?'+':'')),link(row.node));
            output.append(block);
          }
        }
        output.append(el('h3','Possible direct recursion · '+r.direct),...r.recursive.map(link),
          el('h3','Mutual call cycles · '+r.mutual),el('p','Self-calls and mutually reachable groups may never execute. Showing up to 20 self-calls and 10 groups of up to 10 examples.'));
        for(const g of r.groups) output.append(el('strong',g.size+' members'),...g.members.map(link));
        output.append(el('h3','Review unreferenced symbols · '+r.calls.unused),
          el('p','Up to 20 declarations without recorded exports or incoming references. Public APIs, entry points and dynamic dispatch may still use them.'),...r.calls.review.map(link));
      });
    });
  }
  return {launch,diagnostics,reset};
})();
