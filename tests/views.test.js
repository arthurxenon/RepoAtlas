const test=require('node:test');
const assert=require('node:assert/strict');
const V=require('../repotrellis/web/views.js');
const nodes=['a/x','a/sub/y','b/z','c/w','d/t'].map((id,i)=>({
  id,directory:id.slice(0,id.lastIndexOf('/')),language:i===4?'Python':'TypeScript',
  is_config:i===3,is_test:i===1,cycle:i<3?1:null,runtime_cycle:i===0?1:null
}));
const edge=(a,b,count=1,type_only=false)=>({source:nodes[a].id,target:nodes[b].id,count,type_only});
const graph={nodes,edges:[edge(0,2,2,true),edge(1,2),edge(2,0),edge(2,3),edge(3,4),edge(0,1)]};

test('direction, import counts, depth and matrix diagonal',()=>{
  const g=V.directories(graph,1,new Set(),true);
  assert.equal(g.nodes.length,4);
  assert.equal(g.cells.get('/a\0/b').count,3);
  assert.equal(g.cells.get('/a\0/b').mixed,true);
  assert.equal(g.cells.get('/b\0/a').count,1);
  assert.equal(g.cells.get('/a\0/a').parts.length,1);
  assert.equal(V.directories(graph,1).cells.has('/a\0/a'),false);
  assert.equal(V.directories(graph,2).nodes.length,5);
  assert.equal(V.directories(graph,1,new Set(['/a'])).nodes.length,5);
});

test('condensation preserves ranks when expanded',()=>{
  const g=V.condense(graph);
  assert.equal(g.components[0].length,3);
  assert.equal(g.edges.length,2);
  assert.equal(g.levels.get('d/t'),2);
  const h=V.condense(graph,new Set([g.owners.get('a/x')]));
  assert.equal(h.nodes.length,5);
  const points=V.layered(h);
  assert.equal(points.get('a/x').y,points.get('b/z').y);
  assert.ok(points.get('b/z').y<points.get('c/w').y);
});

test('filters intersect without changing export',()=>{
  const saved=JSON.stringify(graph);
  const f=V.filter(graph,{directory:'a',query:'a/',language:'TypeScript',cycles:true,tests:true,types:true,config:true});
  assert.deepEqual(f.nodes,[nodes[0]]);
  assert.equal(f.edges.length,0);
  assert.equal(V.filter(graph,{types:true}).edges.length,5);
  assert.equal(V.filter(graph,{config:true}).nodes.length,4);
  assert.equal(JSON.stringify(graph),saved);
});

test('directed traversal up to three hops',()=>{
  assert.equal(V.focus(graph,'a/x',1,'out').nodes.length,3);
  assert.equal(V.focus(graph,'a/x',2,'out').nodes.length,4);
  assert.equal(V.focus(graph,'a/x',3,'out').nodes.length,5);
  assert.equal(V.focus(graph,'d/t',1,'out').nodes.length,1);
  assert.equal(V.focus(graph,'d/t',1,'in').nodes.length,2);
});

test('directory cycles and immutable input',()=>{
  const g=V.directories(graph,1);
  const saved=JSON.stringify(g.nodes);
  assert.deepEqual(V.condense(g).components[0].sort(),['/a','/b']);
  assert.equal(JSON.stringify(g.nodes),saved);
});

test('small layout can remove a crossing',()=>{
  const points=new Map([['a',{x:0,y:0}],['b',{x:1,y:1}],['c',{x:0,y:1}],['d',{x:1,y:0}]]);
  V.untangle(points,[{source:'a',target:'b'},{source:'c',target:'d'}]);
  assert.equal(points.get('a').y,points.get('b').y);
});

test('iterative condensation with 5000 vertices',()=>{
  const nodes=Array.from({length:5000},(_,i)=>({id:String(i)}));
  const edges=nodes.slice(1).map(({id},i)=>({source:String(i),target:id,count:1,type_only:false}));
  const g=V.condense({nodes,edges});
  assert.equal(g.levels.get('4999'),4999);
});

test('overview descends through dominant src and counts imports',()=>{
  const sample=[...Array(10)].map((_,i)=>({directory:i===0?'.':'src/pkg'+i}));
  assert.equal(V.autoDepth(sample),2);
  const a=V.directories(graph,1).nodes.find(n=>n.id==='/a');
  assert.deepEqual([a.internal,a.incoming,a.outgoing],[1,1,3]);
});
test('layered layout is repeatable after filtering',()=>{
  const g=V.condense(V.filter(graph,{types:true}));
  assert.deepEqual([...V.layered(g)],[...V.layered(g)]);
});

const {symbolLayout}=require('../repotrellis/web/symbols.js');
test('symbol ranks put callers left and targets right without merging names',()=>{
  const rows=[0,-1,1,1].map((rank,id)=>({rank,id,name:'same'}));
  const points=symbolLayout(rows);
  assert.equal(points.size,4);
  assert.ok(points.get(1).x<points.get(0).x && points.get(0).x<points.get(2).x);
  assert.notEqual(points.get(2).y,points.get(3).y);
  assert.deepEqual(points,symbolLayout(rows));
});
test('a wide frontier has distinct positions, including isolated root',()=>{
  const rows=Array.from({length:40},(_,id)=>({id,rank:id?1:0}));
  const points=symbolLayout(rows);
  assert.equal(new Set([...points.values()].map(p=>JSON.stringify(p))).size,40);
  assert.deepEqual(symbolLayout(rows.slice(0,1)).get(0),{x:0,y:0});
});

test('display filters preserve graph inputs',()=>{
  const {displayMatch}=require('../repotrellis/web/impact.js');
  assert.deepEqual(nodes.filter(n=>displayMatch(n,'TypeScript','','test')), [nodes[1]]);
  assert.ok(displayMatch({...nodes[2],is_config:true},'','b','config'));
  assert.deepEqual(nodes.filter(n=>displayMatch(n,'Python','','other')), [nodes[4]]);
  assert.equal(graph.nodes.length,5);
});

test('symbol labels retain scope and suffix',()=>{
  const {shortSymbol}=require('../repotrellis/web/symbols.js');
  assert.equal(shortSymbol('short'),'short');
  assert.equal(shortSymbol('Widget.longImplementation.initialize'),'Widget…initialize');
});
