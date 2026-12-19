import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../network.js',import.meta.url),'utf8');

function client(health,post){
  let now=1000000;
  const window={addEventListener(){}};
  const document={getElementById:()=>({style:{},dataset:{}}),addEventListener(){}};
  const fetch=async url=>url.includes('health')?health():post();
  vm.runInNewContext(source,{window,document,navigator:{onLine:true},fetch,AbortController,
    Date:{now:()=>now},clearTimeout(){},setTimeout(fn,ms){
      if(ms<=6000||ms===8000){now+=ms;queueMicrotask(fn);}
    }});
  return window;
}
const ready=()=>Response.json({ok:true,gemini:true});
test('loading HTML is retried and simultaneous calls share one warmup',async()=>{
  let n=0,posts=0;
  const c=client(()=>++n<9?new Response('<html>Loading</html>'):ready(),()=>{
    posts++;return Response.json({answer:'ok'});
  });
  await Promise.all([c.mvPost('/api/a',{}),c.mvPost('/api/b',{})]);
  assert.equal(n,9);
  assert.equal(posts,2);
});
test('a short quota delay is retried once',async()=>{
  let n=0;
  const c=client(ready,()=>++n===1?Response.json({retry_after:3},{status:429}):Response.json({answer:1}));
  assert.equal((await c.mvPost('/api/a',{})).answer,1);
  assert.equal(n,2);
});
test('daily limits and uncertain network failures never replay the submission',async()=>{
  for(const daily of [true,false]){
    let n=0;
    const c=client(ready,()=>{n++;if(!daily)throw Error('network');return Response.json({daily,error:'daily'},{status:429});});
    await assert.rejects(c.mvPost('/api/a',{}));
    assert.equal(n,1);
  }
});
