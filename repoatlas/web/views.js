'use strict';

// Pure projections of a report. Never mutate the export.
const Views = (() => {
  function filter(report, options) {
    const {query, language, directory, cycles, tests, config, types} = options;
    const nodes = report.nodes.filter(n =>
      (!query || n.id.toLowerCase().includes(query)) &&
      (!language || language === 'all' || n.language === language) &&
      (!directory || directory === 'all' || (directory === '.' ? !n.id.includes('/') : n.id.startsWith(directory+'/'))) &&
      (!cycles || (types ? n.runtime_cycle : n.cycle) != null) &&
      !(tests && n.is_test) && !(config && n.is_config));
    const ids = new Set(nodes.map(n=>n.id));
    const edges = report.edges.filter(e=>ids.has(e.source) && ids.has(e.target) && !(types && e.type_only));
    return {nodes, edges};
  }

  function focus(graph, id, depth, direction) {
    const keep = new Set([id]);
    for (const way of direction === 'both' ? ['in','out'] : [direction]) {
      let frontier = new Set([id]);
      for (let i=0; i<depth; i++) {
        const next = new Set();
        for (const {source,target} of graph.edges) {
          const [a,b] = way === 'out' ? [source,target] : [target,source];
          if (frontier.has(a)) next.add(b);
        }
        for (const n of next) keep.add(n);
        frontier = next;
      }
    }
    return {nodes:graph.nodes.filter(n=>keep.has(n.id)),
      edges:graph.edges.filter(e=>keep.has(e.source) && keep.has(e.target))};
  }

  function aggregate(graph, key, diagonal=false) {
    const created = new Set();
    const groups = new Map(), owners = new Map(), cells = new Map();
    for (const n of graph.nodes) {
      const id = key(n);
      owners.set(n.id,id);
      if (!groups.has(id)) groups.set(id,id===n.id ? n : {
        id, directory:id.slice(1), members:[], internal:0, incoming:0, outgoing:0, in_degree:0, out_degree:0, cycle:null
      });
      if (id!==n.id) {
        created.add(id);
        groups.get(id).members.push(n.id);
      }
    }
    for (const n of groups.values()) {
      if (created.has(n.id)) n.name = n.directory==='.' ? '(root)' : n.directory;
    }
    for (const e of graph.edges) {
      const source = owners.get(e.source), target = owners.get(e.target);
      if (source===target) {
        if (created.has(source)) groups.get(source).internal+=e.count;
      } else {
        if (created.has(source)) groups.get(source).outgoing+=e.count;
        if (created.has(target)) groups.get(target).incoming+=e.count;
      }
      if (source===target && !diagonal) continue;
      const k = source+'\0'+target;
      if (!cells.has(k)) {
        cells.set(k,{source,target,count:0,type_only:true,mixed:false,parts:[]});
        if (created.has(source)) groups.get(source).out_degree++;
        if (created.has(target)) groups.get(target).in_degree++;
      }
      const cell = cells.get(k);
      cell.mixed ||= e.mixed || (cell.count>0 && e.type_only!==cell.type_only);
      cell.type_only &&= e.type_only;
      cell.count += e.count;
      cell.parts.push(e);
    }
    return {nodes:[...groups.values()],edges:[...cells.values()],cells,owners};
  }

  function autoDepth(nodes) {
    const paths=nodes.map(n=>n.directory.split('/'));
    let best=1, score=Infinity;
    for(let d=1;d<=99;d++) {
      const counts=new Map();
      for(const path of paths) {
        const key=path.slice(0,d).join('/');
        counts.set(key,(counts.get(key)||0)+1);
      }
      if(counts.size>48 && d>1) break;
      const largest=Math.max(0,...counts.values());
      if(largest<score){best=d;score=largest;}
      if(largest<=nodes.length*.6 || paths.every(p=>p.length<=d)) break;
    }
    return best;
  }

  function directories(graph, depth, expanded=new Set(), diagonal=false) {
    return aggregate(graph,n=>{
      const id = '/'+n.directory.split('/').slice(0,depth).join('/');
      return expanded.has(id) ? n.id : id;
    },diagonal);
  }

  // Iterative Kosaraju, followed by longest-path ranking on the DAG.
  function condense(graph, expanded=new Set()) {
    const out = new Map(), incoming = new Map(), order = [], seen = new Set();
    for (const {id} of graph.nodes) { out.set(id,[]); incoming.set(id,[]); }
    for (const {source,target} of graph.edges) {
      out.get(source).push(target);
      incoming.get(target).push(source);
    }
    function visit(start, links, finish) {
      if (seen.has(start)) return;
      const stack = [[start,0]];
      seen.add(start);
      while (stack.length) {
        const top = stack.at(-1), id = top[0], list = links.get(id);
        if (top[1] === list.length) { finish.push(id); stack.pop(); continue; }
        const next = list[top[1]++];
        if (!seen.has(next)) { seen.add(next); stack.push([next,0]); }
      }
    }
    for (const id of out.keys()) visit(id,out,order);
    seen.clear();
    const components = [], owner = new Map(), levels = new Map();
    for (const id of order.reverse()) {
      if (seen.has(id)) continue;
      const members = [];
      visit(id,incoming,members);
      const key = members.length>1 ? '/Cycle '+(components.length+1)+' · '+id : id;
      if (members.length>1) components.push(members);
      for (const member of members) owner.set(member,key);
      levels.set(key,0);
    }
    // SCCs above are already in topological order.
    const arcs = new Map([...levels.keys()].map(k=>[k,new Set()]));
    for (const e of graph.edges) {
      const a=owner.get(e.source), b=owner.get(e.target);
      if (a!==b) arcs.get(a).add(b);
    }
    for (const [a,targets] of arcs) {
      for (const b of targets) levels.set(b,Math.max(levels.get(b),levels.get(a)+1));
    }
    const result = aggregate(graph,n=>expanded.has(owner.get(n.id)) ? n.id : owner.get(n.id));
    for (const [id,key] of owner) levels.set(id,levels.get(key));
    return {...result,components,levels};
  }

  function layered(graph) {
    const rows = [], links = new Map(), points = new Map(), rank = new Map();
    for (const {id} of graph.nodes) {
      const level = graph.levels.get(id);
      (rows[level] ??= []).push(id);
      links.set(id,[]);
      rank.set(id,rows[level].length);
    }
    for (const {source,target} of graph.edges) {
      links.get(source).push(target);
      links.get(target).push(source);
    }
    for (let sweep=0;sweep<4;sweep++) {
      const sign = sweep%2 ? -1 : 1;
      for (const row of sign===1 ? rows : [...rows].reverse()) {
        if (!row) continue;
        const scores = new Map();
        for (const id of row) {
          const neighbors = links.get(id).filter(n=>sign*(graph.levels.get(id)-graph.levels.get(n))>0);
          scores.set(id,neighbors.length ? neighbors.reduce((a,n)=>a+rank.get(n),0)/neighbors.length : rank.get(id));
        }
        row.sort((a,b)=>scores.get(a)-scores.get(b));
        row.forEach((id,i)=>rank.set(id,i-(row.length-1)/2));
      }
    }
    rows.forEach((row,i)=>row.forEach(id=>points.set(id,{x:rank.get(id)*172,y:i*116})));
    untangle(points,graph.edges,true);
    return points;
  }
  // Swap endpoints only when a swap strictly reduces the crossing count.
  // Bound the search for dense graphs where the matrix is more useful.
  function untangle(points, edges, layered=false) {
    if (edges.length>(layered?180:90) || points.size>65) return;
    const pairs=edges.map(e=>[e.source,e.target]);
    const side=(a,b,c)=>(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);
    function crossing(i,j) {
      const a=points.get(pairs[i][0]), b=points.get(pairs[i][1]);
      const c=points.get(pairs[j][0]), d=points.get(pairs[j][1]);
      return side(a,b,c)*side(a,b,d)<0 && side(c,d,a)*side(c,d,b)<0;
    }
    function score() {
      let count=0;
      for(let i=0;i<pairs.length;i++) for(let j=0;j<i;j++) if(crossing(i,j)) count++;
      return count;
    }
    function swap(a,b) {
      const p=points.get(a);
      points.set(a,points.get(b));
      points.set(b,p);
    }
    let best=score(), budget=60;
    if(layered) {
      const rows=new Map();
      for(const [id,p] of points){
        if(!rows.has(p.y)) rows.set(p.y,[]);
        rows.get(p.y).push(id);
      }
      // Keep SCC ranks fixed. Compare adjacent transpositions in both directions.
      budget=Math.min(240,Math.floor(1800000/Math.max(1,pairs.length**2)));
      for(let pass=0;pass<6 && best;pass++){
        let changed=false;
        for(const row of rows.values()){
          row.reverse();
          for(let i=1;i<row.length;i++){
            const a=row[i-1], b=row[i];
            swap(a,b);
            const value=score();
            if(value<best){
              best=value; changed=true;
              row[i-1]=b; row[i]=a;
            } else swap(a,b);
            if(--budget===0) return;
          }
        }
        if(!changed) break;
      }
      return;
    }
    for(let i=0;i<pairs.length && best;i++) for(let j=0;j<i;j++) {
      if(!crossing(i,j)) continue;
      for(const a of pairs[i]) for(const b of pairs[j]) {
        swap(a,b);
        const value=score();
        if(value<best) best=value;
        else swap(a,b);
        if(--budget===0) return;
      }
    }
  }
  return {autoDepth,filter,focus,aggregate,directories,condense,layered,untangle};
})();
if (typeof module !== 'undefined') module.exports = Views;
