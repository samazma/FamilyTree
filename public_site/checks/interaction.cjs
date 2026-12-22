'use strict';
// Usage: node interaction.cjs http://127.0.0.1:8720/tree/ [--isolated] [--screenshots]
const assert = require('node:assert/strict');
const {chromium} = require('playwright-core');
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');

const site = new URL(process.argv[2]);
assert.equal(site.hostname, '127.0.0.1');
assert.equal(site.pathname, '/tree/');
const save = process.argv.includes('--screenshots');
const isolated = process.argv.includes('--isolated');
const reviewBranches = process.argv.includes('--branch-screenshots');
const socialCases = require('./social_urls.json');
const referenceCases = require('./reference_urls.json');
const folder = path.resolve(__dirname,'../../Codex/phase3/screenshots');
const failed = new Set(), external = new Set(), errors = new Set();
let requests = 0;
function observe(page) {
  page.on('request', r => {
    requests++;
    if(new URL(r.url()).origin !== site.origin) external.add(r.url());
  });
  page.on('requestfailed', r => failed.add(r.url()));
  page.on('response', r => {if(r.status() >= 400) failed.add(r.url());});
  page.on('pageerror', e => errors.add(e.message));
}

async function checkBranch(page,people,key) {
  // Derive the entire branch from the export, including rows absent from the DOM.
  const children=new Map(),expected=[];
  for(const {father_id,row_id} of people){
    if(!children.has(father_id))children.set(father_id,[]);
    children.get(father_id).push(row_id);
  }
  let parent=key;
  while(children.has(parent) && expected.length<4){
    const ids=children.get(parent);
    expected.push({parent,ids});
    if(ids.length!==1 && ids.length!==3)break;
    const sources=ids.filter(id=>children.has(id));
    if(sources.length!==1 || children.get(sources[0]).length>3)break;
    parent=sources[0];
  }
  const orchard=page.locator('main .orchard');
  assert.equal(await orchard.locator('.headName .who').getAttribute('href'),'#person/'+key);
  const groups=orchard.locator(':scope > .row,:scope > .twigs');
  const rows=await groups.evaluateAll(groups=>groups.map(group=>({
    ids:[...group.querySelectorAll('.member .who')].map(a=>Number(a.hash.split('/')[1])),
    twigs:group.classList.contains('twigs'),
    paths:group.previousElementSibling?.matches('.joint') ?
      group.previousElementSibling.querySelectorAll('path').length : 0
  })));
  assert.deepEqual(rows,expected.map(({ids})=>({
    ids,twigs:ids.length>3,paths:ids.length>3?1:ids.length
  })),'Rows, sibling order and connector counts in branch '+key);
  assert.equal(await orchard.locator(':scope > .joint').count(),expected.length);

  const geometry=await groups.evaluateAll(groups=>groups.map(group=>{
    const centre=node=>{const r=node.getBoundingClientRect();return r.left+r.width/2;};
    const xs=[...group.querySelectorAll('.member .who')].map(centre);
    const joint=group.previousElementSibling;
    const coords=[...joint.querySelectorAll('path')].map(path=>
      [0,path.getTotalLength()].map(length=>path.getPointAtLength(length).matrixTransform(path.getScreenCTM()).x));
    // Centred decorative joints draw the two sides first. Match targets right to left.
    if(joint.querySelector('g'))coords.sort((a,b)=>b[1]-a[1]);
    return {xs,coords,centre:centre(group)};
  }));
  for(const [i,{parent,ids}] of expected.entries()){
    const {xs,coords,centre}=geometry[i];
    const startX=i?geometry[i-1].xs[expected[i-1].ids.indexOf(parent)]:centre;
    const ends=ids.length>3?[centre]:xs;
    assert(ends.every((x,j)=>!j || x<ends[j-1]),'RTL order under '+parent);
    coords.forEach(([start,end],col)=>{
      assert(Math.abs(start-startX)<2,'Connector parent '+parent);
      assert(Math.abs(end-ends[col])<2,'Connector child '+ids[col]);
    });
  }
}

async function checkSize(browser, data, width, height, label) {
  const touch = width <= 390 || height < 500;
  const context = await browser.newContext({viewport:{width,height},deviceScaleFactor:1,
    locale:'ar',isMobile:touch,hasTouch:touch,serviceWorkers:'block',reducedMotion:'reduce'});
  const page = await context.newPage();
  page.setDefaultTimeout(7000);
  observe(page);
  const main=page.locator('main'), field=page.locator('#search');
  const click=el=>touch?el.tap():el.click();
  const visits=[];
  async function ready(kind) {
    await page.locator('main[data-page="'+kind+'"]').waitFor();
    await page.evaluate(async()=>{
      await document.fonts.ready;
      await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
    });
    const text=await main.innerText();
    assert.doesNotMatch(text.normalize('NFD').replace(/\p{M}/gu,''), /العينة|عينه|عيّنة|عينة|[٠-٩۰-۹]/);
    assert.equal(await main.locator('a[href="/"]:visible').count(),1);
    const issues=await page.evaluate(()=>{
      const list=[];
      for(const node of document.querySelectorAll('main a, main button, main input, main select, .member, .kinRow, .record, .familyLine')){
        if(!node.offsetWidth || node.closest('.srOnly'))continue;
        const r=node.getBoundingClientRect();
        if(r.left < -1 || r.right>innerWidth+1)list.push(node.className);
      }
      if(document.documentElement.scrollWidth>innerWidth)list.push('screen');
      return list.slice(0,3);
    });
    assert.deepEqual(issues,[],width+' '+kind+' '+issues.join());
    visits.push(kind);
  }
  async function go(hash,kind) {
    await page.goto(new URL('#'+hash,site).href);
    await ready(kind);
  }
  async function capture(name) {
    if(save && label) {
      fs.mkdirSync(folder,{recursive:true});
      await page.screenshot({path:path.join(folder,label+'-'+name+'.png'),animations:'disabled',fullPage:name!=='index'});
    }
  }
  await page.goto(site.href);
  if(!data.people.length) {
    await ready('empty');
    await context.close();
    return;
  }
  await ready('home');
  const total=data.people.length;
  const counts=(await main.locator('.edition').innerText()).match(/[0-9]+/g);
  assert.equal(Number(counts[0]),total);
  const byId=new Map(data.people.map(p=>[p.row_id,p]));
  const examples=await main.locator('.examples .who').evaluateAll(links=>links.map(a=>Number(a.hash.split('/')[1])));
  const p=byId.get(examples[0])||data.people[0];
  const q=byId.get(examples[1])||data.people.find(x=>x!==p)||p;
  const style=await page.evaluate(()=>[getComputedStyle(document.querySelector('h1')).fontFamily,
    getComputedStyle(document.querySelector('input')).fontFamily,
    document.fonts.check('700 22px Amiri','دمشق'),document.fonts.check('400 16px "IBM Plex Sans Arabic"','البحث')]);
  assert.match(style[0],/Amiri/);
  assert.match(style[1],/IBM Plex/);
  assert(style[2] && style[3]);
  assert(await page.locator('#rim .trim svg path').count());
  if(height<500)assert((await field.boundingBox()).y+44<=height);
  await capture('home');

  const result=id=>page.locator('[data-result="'+id+'"]');
  const query=p.name.trim();
  await field.fill(query);
  await result(p.row_id).waitFor();
  const matches=await main.locator('[data-result]').count();
  assert.equal(Number((await main.locator('[role=status]').innerText()).match(/[0-9]+/)[0]),matches);
  await capture('search');
  await field.fill(query.replace(/\p{M}/gu,'')+'ـ');
  assert.equal(await main.locator('[data-result]').count(),matches);
  await field.press('Escape');
  assert(await field.evaluate(n=>n===document.activeElement));
  await field.fill(String(p.row_id));
  await field.press('ArrowDown');
  await field.press('Enter');
  await ready('person');
  assert.equal(new URL(page.url()).hash,'#person/'+p.row_id);
  await capture('person');
  await page.goBack();
  await ready('home');
  assert.equal(await field.inputValue(),String(p.row_id));
  assert(await field.evaluate(n=>n===document.activeElement));
  await go('person/'+p.row_id,'person');
  await click(main.locator('a[href="#kin/'+p.row_id+'"]').first());
  await ready('kin');
  await capture('kin-picker');
  await field.fill(String(q.row_id));
  await click(result(q.row_id));
  await ready('result');
  const pair='kin/'+p.row_id+'/'+q.row_id;
  assert.equal(new URL(page.url()).hash,'#'+pair);
  await capture('kinship');
  await page.reload();
  await ready('result');
  assert.equal(new URL(page.url()).hash,'#'+pair);
  async function checkBridge() {
    const geometry=await main.locator('.kinRow').evaluateAll(rows=>rows.map(row=>{
      const rank=row.querySelector('.level bdi')||row.querySelector('.level');
      const center=el=>{const r=el.getBoundingClientRect();return r.top+r.height/2;};
      return [...row.querySelectorAll('.step')].map(el=>{
        const end=el.classList.contains('endpoint');
        return [Math.abs(center(el.querySelector('a'))-center(rank)),end||getComputedStyle(el,'::after').transform==='none',
          !end||!!el.querySelector('small.distance')];
      });
    }));
    assert(geometry.flat().every(([d,v,e])=>d<2 && v && e),JSON.stringify(geometry));
    return geometry.length;
  }
  const levels=await checkBridge();
  if(levels)assert(await page.getByRole('columnheader').count()>=2);
  await go('kin/'+p.row_id,'kin');
  await page.reload();
  await ready('kin');
  const long=data.people.filter(x=>x.father_id!==null).sort((a,b)=>b.name.length-a.name.length)[0];
  if(long){
    let top=long;
    while(top.father_id!==null)top=byId.get(top.father_id);
    await go('kin/'+long.row_id+'/'+top.row_id,'result');
    assert(await checkBridge()>0);
  }
  await go('tree','tree');
  await capture('tree');
  // Roots follow the visible father links. The v1 anchor may itself have a father.
  const roots=await main.locator('.registry > li > .familyLine > .who').evaluateAll(
    links=>links.map(a=>Number(a.hash.split('/')[1])));
  assert.deepEqual(roots,data.people.filter(p=>p.father_id===null).map(p=>p.row_id));
  const father=byId.get(data.root_id)?.father_id;
  if(father!=null){
    const level=main.locator(`.familyLine:has(> .who[href="#person/${father}"]) .lineLevel`);
    assert.equal(await level.innerText(),'0');
    assert.equal(await level.getAttribute('href'),'#gen/0');
  }
  const open=main.locator('[data-all="open"]');
  if(await open.isEnabled())await click(open);
  assert.equal(await main.locator('.familyLine:visible').count(),total);
  const gens=await main.locator('.registry a.lineLevel').allInnerTexts();
  const unique=new Set(gens);
  if(unique.size)assert.equal(Number(counts[1]),unique.size);
  await ready('tree');
  const close=main.locator('[data-all="close"]');
  if(await close.isEnabled())await click(close);
  const bud=main.locator('.bud:visible').first();
  if(await bud.count()){
    await click(bud);
    assert.equal(await bud.getAttribute('aria-expanded'),'true');
  }
  const parentCounts=new Map();
  for(const child of data.people)if(child.father_id!==null)
    parentCounts.set(child.father_id,(parentCounts.get(child.father_id)||0)+1);
  const branch=[...parentCounts].find(([,n])=>n>=4)?.[0]??p.row_id;
  // Prefer the approved reference branch when present, without fixing its child count.
  const anchor=parentCounts.get(10)>=4?10:branch;
  await go('branch/'+anchor,'branch');
  await checkBranch(page,data.people,anchor);
  const arms=await main.locator('.twigs .member').evaluateAll(items=>items.map(el=>parseFloat(getComputedStyle(el,'::before').width)));
  if(parentCounts.get(anchor)>=4){
    assert.equal(arms.length,parentCounts.get(anchor));
    assert(arms.every(n=>n>0 && Math.abs(n-arms[0])<1));
  }
  await capture('branch');
  // A sole continuation on either side must not be moved to the centre.
  for(const key of [2,47,442]){
    if(!parentCounts.has(key))continue;
    await go('branch/'+key,'branch');
    await checkBranch(page,data.people,key);
    if(reviewBranches && label){
      const dest=path.resolve(__dirname,'../../Codex/phase3/fixes/screenshots');
      fs.mkdirSync(dest,{recursive:true});
      await page.screenshot({path:path.join(dest,label+'-branch-'+key+'.png'),animations:'disabled',fullPage:true});
    }
  }
  const g=unique.has('7')?'7':gens[0]||'';
  await go('gen/'+g,'generation');
  await capture('generation');
  if(g)assert.equal(await main.locator('.record').count(),gens.filter(x=>x===g).length);
  await go('index','index');
  assert.equal(await main.locator('[data-result]').count(),total);
  await capture('index');
  await go('about','about');
  await capture('about');
  await click(main.locator('a[href="/"]'));
  await page.waitForURL(site.origin+'/');
  console.log(JSON.stringify({width,height,people:total,generations:unique.size,pair,levels,branch:anchor,
    arms:arms.length,armWidth:arms[0],screens:[...new Set(visits)]}));
  await context.close();
}

// Invalid data and a stalled response are separate, intentionally failing HTTP scenarios.
// Serve only synthetic records here, retaining exactly the exported JS, CSS and HTML.
async function failures(browser) {
  const user={row_id:1,name:'حسن بك',family_name:'العظمة',father_id:null,
    birth_year:null,death_year:null,facebook_url:null,linkedin_url:null};
  const good={schema_version:1,root_id:1,people:[user]};
  let payload;
  const server=http.createServer(async(req,res)=>{
    if(req.url==='/tree/data/tree.v1.json'){
      res.setHeader('Content-Type','application/json');
      res.setHeader('Cache-Control','no-store');
      if(payload==='stalled'){res.write('{"schema_version":1,');return;}
      if(payload==='status'){res.writeHead(503);res.end();return;}
      res.end(typeof payload==='string'?payload:JSON.stringify(payload));
      return;
    }
    if(!req.url.startsWith('/')||req.url.startsWith('//')){res.writeHead(404).end();return;}
    const response=await fetch(site.origin+req.url);
    res.writeHead(response.status,{'content-type':response.headers.get('content-type')||'text/plain'});
    res.end(Buffer.from(await response.arrayBuffer()));
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const page=await browser.newPage({viewport:{width:390,height:844}});
  const bad=[
    'status','{',{...good,schema_version:2},{...good,people:null},{...good,root_id:null},
    {...good,people:[user,user]}, ...[{father_id:99},{father_id:1},{name:5},{birth_year:'???'},
        {email_address:'private'},{family_name:null},{private_note:'never public'},
        {note:3,wikipedia_url:null,bio_url:null}].map(fields=>({...good,people:[{...user,...fields}]})),
    'stalled'
  ];
  const url='http://127.0.0.1:'+server.address().port+'/tree/';
  try {
    for(const [i,entry] of bad.entries()){
      payload=entry;
      const start=Date.now();
      await page.goto(url+'?test='+i+'#person/1');
      await page.locator('main[data-page=unavailable] #retry').waitFor({timeout:entry==='stalled'?22000:4500});
      if(entry==='stalled')assert(Date.now()-start>=14500);
    }
    payload=good;
    await page.locator('#retry').click();
    await page.locator('main[data-page=person]').waitFor({timeout:5000});
    assert.equal(new URL(page.url()).hash,'#person/1');
    payload={...good,root_id:null,people:[]};
    await page.goto(url+'?empty');
    await page.locator('main[data-page=empty]').waitFor({timeout:5000});
    payload={...good,root_id:null,people:[{...user,row_id:3}]};
    await page.goto(url+'?detached#person/3');
    await page.locator('main[data-page=person]').waitFor({timeout:5000});
    assert.match(await page.locator('main').innerText(),/غير محدد/);
    // Keep both outer RTL parents covered even when the real families change.
    for(const father of [2,4])for(const count of [1,2,3]){
      const people=[null,1,1,1,...Array(count).fill(father)].map((father_id,i)=>
        ({...user,row_id:i+1,father_id}));
      payload={...good,people};
      await page.goto(url+'?branch='+father+'-'+count+'#branch/1');
      await page.locator('main[data-page=branch]').waitFor({timeout:5000});
      await page.evaluate(()=>document.fonts.ready.then(()=>true));
      await checkBranch(page,people,1);
    }
    console.log('Both outer RTL parents with 1, 2 and 3 children passed');
    // Malformed social values affect only their own link, never the ancestry or the other URL.
    const validLink=socialCases.valid[0];
    for(const [i,fields] of [
      {facebook_url:'javascript:void(0)',linkedin_url:validLink},
      {facebook_url:validLink,linkedin_url:'https://www.linkedin.com:65536/bad'},
      {facebook_url:{},linkedin_url:'ftp://example.org'}
    ].entries()){
      payload={...good,people:[{...user,...fields}]};
      await page.goto(url+'?social='+i+'#person/1');
      await page.locator('main[data-page=person]').waitFor({timeout:5000});
      const links=await page.locator('.facts a[target="_blank"]').evaluateAll(list=>
        list.map(a=>[a.textContent,a.href,a.rel]));
      assert.deepEqual(links,i===2?[]:[[i===0?'LinkedIn':'Facebook',validLink,'noopener noreferrer']]);
    }
    const references=await page.evaluate(({valid,invalid})=>[
      valid.every(([pk,field,s])=>referenceHref(s,field,pk)===new URL(s).href),
      invalid.every(([pk,field,s])=>referenceHref(s,field,pk)===null)
    ],referenceCases);
    assert.deepEqual(references,[true,true]);
    const note='<b>شاهد نصي</b> & تجربة';
    for(const [i,fields] of [
      {wikipedia_url:'https://ar.wikipedia.org/wiki/دمشق',bio_url:'javascript:alert(1)'},
      {wikipedia_url:{},bio_url:'https://example.org/reference'},
      {wikipedia_url:'https://wikipedia.org.evil.example/',bio_url:null}
    ].entries()){
      payload={...good,people:[{...user,note,...fields}]};
      await page.goto(url+'?ref='+i+'#person/1');
      await page.locator('main[data-page=person]').waitFor({timeout:5000});
      const links=await page.locator('.facts a[target="_blank"]').evaluateAll(list=>list.map(a=>a.href));
      assert.deepEqual(links,i===2?[]:[new URL(i===0?fields.wikipedia_url:fields.bio_url).href]);
      assert.equal(await page.locator('.biography .lineage').textContent(),note);
      assert.equal(await page.locator('.biography .lineage b').count(),0);
    }
    console.log('Reference validators, escaped notes, legacy data and independent bad links passed');
    const validation=await page.evaluate(({valid,invalid})=>[
      valid.every(s=>socialHref(s)===new URL(s).href),
      [...invalid,null,undefined,1,true,{},[],''].every(s=>socialHref(s)===null)
    ],socialCases);
    assert.deepEqual(validation,[true,true]);
    console.log('Social URLs: '+socialCases.valid.length+' valid, '+socialCases.invalid.length+' invalid, 3 partial-render cases passed');
    console.log(bad.length+' negative cases, stalled response, retry, empty and detached data passed');
  } finally {
    await page.close();
    server.closeAllConnections();
    server.close();
  }
}

(async()=>{
  const response = await fetch(new URL('data/tree.v1.json',site));
  assert(response.ok);
  const data = await response.json();
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {
    if(isolated){
      const page=await browser.newPage();
      observe(page);
      await page.goto(site.origin+'/a/b/');
      assert(await page.locator('#rim .trim svg path').count());
      assert.equal(await page.evaluate(()=>performance.getEntriesByType('resource').filter(r=>r.name.includes('/tree/')).length),0);
      await page.close();
    }
    for(const [w,h,label] of [[390,844,'mobile'],[1440,900,'desktop'],[320,680],[844,390]]) {
      await checkSize(browser,data,w,h,label);
    }
    assert.deepEqual([...errors],[]);
    assert.deepEqual([...failed],[]);
    assert.deepEqual([...external],[]);
    console.log(JSON.stringify({requests,failed:failed.size,external:external.size,errors:errors.size}));
    if(isolated)await failures(browser);
  } finally {await browser.close();}
  if(data.people.length){
    const enlarged=await chromium.launch({channel:'chrome',headless:true,args:['--blink-settings=minimumFontSize=24']});
    try {
      const page=await enlarged.newPage({viewport:{width:320,height:844},isMobile:true,hasTouch:true});
      observe(page);
      await page.goto(site.href+'#tree');
      await page.locator('main[data-page="tree"]').waitFor({timeout:7000});
      assert(await page.evaluate(async()=>{
        await document.fonts.ready;
        const head=document.querySelector('header').getBoundingClientRect();
        return [...document.querySelectorAll('header a')].every(a=>{
          const box=a.getBoundingClientRect();
          return box.left>=head.left-1 && box.right<=head.right+1;
        });
      }),'Navigation must remain inside the header at 320px with enlarged text');
      assert.deepEqual([...errors,...failed,...external],[]);
      console.log('Enlarged navigation 320px / minimum font 24px passed. Total normal requests:',requests);
    } finally {await enlarged.close();}
  }
})().catch(e=>{console.error(e);process.exitCode=1;});
