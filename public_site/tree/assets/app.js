'use strict';

function validateRecords(data) {
  const rootFields = ['schema_version', 'root_id', 'people'];
  const legacyFields = ['row_id', 'name', 'family_name', 'father_id', 'birth_year', 'death_year',
                  'facebook_url', 'linkedin_url'];
  const fields = [...legacyFields, 'note', 'wikipedia_url', 'bio_url'];
  const matches = (record, keys) => record !== null && typeof record === 'object' &&
    !Array.isArray(record) && Object.keys(record).length === keys.length &&
    keys.every(key => Object.hasOwn(record, key));
  const isYear = n => n === null || (Number.isInteger(n) && n >= 1000 && n <= 9999);
  const isName = s => typeof s === 'string' && s.trim() !== '';
  if (!matches(data, rootFields) || data.schema_version !== 1 || !Array.isArray(data.people)) {
    throw new TypeError('Invalid tree format');
  }

  const fathers = new Map();
  for (const p of data.people) {
    // Allow the previous v1 payload while the client and data update separately.
    if ((!matches(p, fields) && !matches(p, legacyFields)) ||
        (p.note != null && typeof p.note !== 'string') ||
        !Number.isSafeInteger(p.row_id) || fathers.has(p.row_id) ||
        !isName(p.name) || !isName(p.family_name) ||
        !isYear(p.birth_year) || !isYear(p.death_year)) {
      throw new TypeError('Invalid person');
    }
    fathers.set(p.row_id, p.father_id);
  }
  if (data.root_id !== (fathers.has(1) ? 1 : null)) throw new TypeError('Invalid root');

  // A valid chain ends at null or a previously verified ancestor.
  const checked = new Set();
  for (const id of fathers.keys()) {
    if (checked.has(id)) continue;
    const line = new Set();
    for (let key = id; key !== null && !checked.has(key); key = fathers.get(key)) {
      if (!fathers.has(key) || line.has(key)) throw new TypeError('Invalid paternal chain');
      line.add(key);
    }
    for (const key of line) checked.add(key);
  }
}

// Use the same authority and control checks as public_link (checks/social_urls.json).
const socialControl = /[\x00-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/;
const socialAuthority = /^(?:[^:@/?#]+(?::[^:@/?#]*)?@)?(\[[a-f0-9:.]+\]|[a-z0-9\u00a1-\uffff.-]+)(?::[0-9]{1,5})?$/iu;
function socialHref(value) {
  if (typeof value !== 'string' || /[\s\\]/.test(value)) return null;
  const authority = /^https?:\/\/([^/?#]+)/i.exec(value);
  const match = authority && socialAuthority.exec(authority[1]);
  if (!match || match[1].length>253 || /[\u3002\uff0e\uff61]/.test(match[1])) return null;
  try {
    // Inspect decoded characters, but never navigate to a decoded query string.
    if (socialControl.test(decodeURIComponent(value))) return null;
    const url = new URL(value);
    const host = url.hostname;
    // URL accepts abbreviated numeric IPs and normalizes them. Django requires four octets.
    if (/^[0-9.]+$/.test(host)) return host===match[1] ? url.href : null;
    if (host !== 'localhost' && !host.startsWith('[')) {
      const labels = host.replace(/\.$/, '').split('.');
      if (labels.length<2 || !/^(?:[a-z-]{2,63}|xn--[a-z0-9]{1,59})$/i.test(labels.at(-1)) ||
          labels.some(label => !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(label))) return null;
    }
    return url.href;
  } catch {
    return null;
  }
}

function referenceHref(value, field, rowId) {
  const href = socialHref(value);
  if (!href || [...value].length > 500) return null;
  const url = new URL(href);
  const inherited = field === 'bio_url' && rowId === 562 &&
    value === 'http://www.albabtainpoeticprize.org/Encyclopedia/poet/1842.htm';
  if ((!inherited && url.protocol !== 'https:') || /^https?:\/\/[^/?#]*@/i.test(value)) return null;
  const host = url.hostname.replace(/\.$/, '');
  if (field === 'wikipedia_url' && host !== 'wikipedia.org' && !host.endsWith('.wikipedia.org')) return null;
  return href;
}

// Keep the offline email in the same format as functions/api/report.js.
function reportText(report) {
  const human = [
    'بلاغ عن بطاقة في شجرة آل العظَمة',
    `رقم البطاقة: ${report.row_id}`,
    `الاسم: ${report.person_name}`,
    `الأب: ${report.father_name || '—'}`,
    `رابط البطاقة: ${report.person_url}`,
    `نوع البلاغ: ${report.report_type}`,
    `اسم المرسل: ${report.reporter_name || '—'}`,
    `للتواصل: ${report.reporter_contact || '—'}`,
    `وقت الإرسال: ${report.submitted_at}`,
    '', 'تفاصيل التصحيح', report.message,
  ].join('\n');
  // Only the delimiters below are literal. JSON.parse restores even quoted markers.
  const marker = /---(?=(?:BEGIN|END)-REPORT-JSON---)/g;
  return [
    human.replace(marker, '—'), '',
    '---BEGIN-REPORT-JSON---',
    JSON.stringify(report, null, 2).replace(marker, '\\u002d--'),
    '---END-REPORT-JSON---',
  ].join('\n');
}

function reportDialog() {
  const dialog = document.getElementById('report-dialog');
  const find = selector => dialog.querySelector(selector);
  const form = find('#report-form');
  const fields = form.elements;
  const message = fields.namedItem('message');
  const send = find('#report-send');
  const done = find('#report-done');
  const failure = find('#report-failure');
  const mail = find('#report-mail');
  const status = find('#report-status');
  let card, request, fallbackText;

  function busy(sending) {
    form.setAttribute('aria-busy', String(sending));
    find('fieldset').disabled = send.disabled = sending;
    send.textContent = sending ? 'جارٍ إرسال البلاغ…' : 'إرسال البلاغ';
  }

  function clearFallback() {
    failure.hidden = true;
    mail.removeAttribute('href');
    fallbackText = '';
    status.textContent = '';
  }

  function edit() {
    clearFallback();
    message.setCustomValidity('');
    find('#report-limit').textContent = message.value.length + ' / ' + message.maxLength;
  }

  function close() {
    request?.abort();
    request = null;
    dialog.close();
    form.reset();
    clearFallback();
    card = null;
  }

  function fallback(report) {
    const subject = `[Alazma-Tree #${report.row_id}] ${report.report_type}: ${report.person_name}`;
    fallbackText = reportText({...report, submitted_at: new Date().toISOString()});
    mail.href = 'mailto:tree@alazma.org?subject=' + encodeURIComponent(subject) +
      '&body=' + encodeURIComponent(fallbackText.replace(/\r?\n/g, '\r\n'));
    failure.hidden = false;
    mail.focus({preventScroll: true});
    failure.scrollIntoView({block: 'nearest'});
  }

  find('#report-copy').onclick = async () => {
    try {
      await navigator.clipboard.writeText(fallbackText);
      status.textContent = 'نُسخ نص البلاغ.';
    } catch {
      status.textContent = 'تعذّر النسخ التلقائي. افتح رابط البريد لإرسال البلاغ.';
    }
  };
  find('#report-close').onclick = find('#report-finish').onclick = close;
  dialog.oncancel = event => { event.preventDefault(); close(); };
  addEventListener('hashchange', () => { if (dialog.open) close(); });
  form.oninput = edit;
  form.onsubmit = async event => {
    event.preventDefault();
    if (request || !card) return;
    if (!message.value.trim()) {
      message.setCustomValidity('اكتب تفاصيل التصحيح قبل الإرسال.');
      message.reportValidity();
      return;
    }
    const report = {
      ...card, report_type: fields.report_type.value, message: message.value.trim(),
      reporter_name: fields.reporter_name.value.trim(),
      reporter_contact: fields.reporter_contact.value.trim()
    };
    const body = JSON.stringify({...report, website: fields.website.value, opened_at: Number(fields.opened_at.value)});
    const controller = new AbortController();
    request = controller;
    clearFallback();
    busy(true);
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch('/api/report', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body, signal: controller.signal, credentials: 'omit', redirect: 'error'
      });
      if (!response.ok || (await response.json()).ok !== true) throw new Error('Report not accepted');
      if (request !== controller) return;
      form.hidden = true;
      done.hidden = false;
      done.querySelector('h3').focus();
    } catch {
      if (request === controller) fallback(report);
    } finally {
      clearTimeout(timeout);
      if (request === controller) {
        request = null;
        busy(false);
      }
    }
  };

  return (row_id, person_name, father_name) => {
    const person_url = 'https://alazma.org/tree/#person/' + row_id;
    card = {row_id, person_name, father_name, person_url};
    find('#report-person').textContent = person_name;
    find('#report-id').textContent = row_id;
    find('#report-father-line').hidden = !father_name;
    find('#report-father').textContent = father_name;
    find('#report-url').href = find('#report-url').textContent = person_url;
    form.hidden = false;
    done.hidden = true;
    form.reset();
    fields.opened_at.value = Date.now();
    busy(false);
    edit();
    dialog.showModal();
    dialog.scrollTop = 0;
  };
}

function FamilyReader() {
  const openReport = reportDialog();
  const $ = s => document.querySelector(s), main = $('main'), art = cabinet;
  let tree, root, examples;
  const safe=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const id=p=>p.row_id, name=p=>safe(p.name), label=p=>safe(tree.label(id(p))), generation=p=>tree.generation(id(p))??'غير محدد';
  const person=(p,text=name(p),cls='')=>`<a href="#person/${id(p)}" class="who ${cls}">${text}</a>`;
  const paths={
    pen:'<path d="m15 5 4 4M4 20l4-1 12-12a2.8 2.8 0 0 0-4-4L4 15l-1 6Z"/><path d="M12 21h9"/>',
    loupe:'<circle cx="10" cy="10" r="6.7"/><path d="m15 15 6 6"/>',
    pedigree:'<circle cx="12" cy="4" r="2.8"/><path d="M12 7v8m-8 0v-4h16v4"/><circle cx="4" cy="18" r="2.6"/><circle cx="12" cy="18" r="2.6"/><circle cx="20" cy="18" r="2.6"/>',
    pair:'<circle cx="12" cy="4.5" r="2.6"/><circle cx="5" cy="19" r="2.6"/><circle cx="19" cy="19" r="2.6"/><path d="M5 16v-2Q5 11 8 11h8q3 0 3 3v2M12 7v4"/>',
    tree:'<path d="M12 20V9M12 16Q6 16 5 12M12 16Q18 16 19 12M8 21h8"/><path d="M12 10Q6 7 12 1Q18 7 12 10Zm-7 2Q1 12 1 6q6 1 4 6Zm14 0q4 0 4-6-6 1-4 6Z"/>',
    book:'<path d="M12 6Q8 3 2 4v15q6-1 10 2 4-3 10-2V4q-6-1-10 2v15"/>',
    layers:'<path d="m12 3 10 5-10 5L2 8l10-5ZM2 12l10 5 10-5M2 16l10 5 10-5"/>',
    left:'<path d="M21 12H3m7-7-7 7 7 7"/>',
    right:'<path d="M3 12h18m-7-7 7 7-7 7"/>',
    x:'<path d="m6 6 12 12M6 18 18 6"/>',
    down:'<path d="m6 9 6 6 6-6"/>',
    swap:'<path d="M3 8h17l-5-5M21 16H4l5 5"/>'
  };
  const icon=key=>`<svg aria-hidden="true" class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${paths[key]}</svg>`;
  const siteHome = '<a class="siteHome" href="/">الرئيسية</a>';
  const mast=page=>`<header><a class="signature" href="#home">${art.flower}آل العظَمة</a>
    <nav aria-label="التصفّح">${siteHome}<a href="#home" aria-label="بحث">${icon('loupe')}<span>بحث</span></a>
    <a href="#kin" ${['kin','result'].includes(page)?'aria-current="page"':''}>القرابة</a>
    <a href="#tree" ${['generation','tree','branch'].includes(page)?'aria-current="page"':''}>الشجرة</a></nav></header>`;
  function render(page,title,html){
    const home=page==='home';
    document.title=home?'شجرة عائلة العظَمة':title+' | آل العظَمة';
    document.body.className=home?'open':'reading';
    main.dataset.page=page;
    if (!tree?.people.length) {
      main.innerHTML=`<header>${siteHome}</header><article class="sheet">${html}</article>`;
      return;
    }
    main.innerHTML=home?html:`${mast(page)}<article class="sheet">${html}</article><footer><a href="#index">${icon('book')}فهرس الأسماء</a>${art.pearl}<a href="#about">عن السجلّ</a></footer>`;
  }
  const input=q=>`<form role="search" class="lookup"><input type="search" id="search" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="options" aria-label="${q}" placeholder="${q}" autocomplete="off" enterkeyhint="search"><button aria-label="بحث" class="searchButton" type="submit">${icon('loupe')}</button></form>
    <div class="findings" hidden><div class="count"><span role="status"></span><button type="button" id="dismiss">${icon('x')}إغلاق</button></div><div id="options" role="listbox" aria-label="الأسماء المطابقة"></div></div>`;
  function totals() {
    const n = tree.generations.length;
    return `عدد الأسماء ${tree.people.length}، ${n ? 'عدد الأجيال ' + n : 'الجيل غير محدد'}`;
  }
  function home(){
    render('home','',`<section class="welcome">
      ${siteHome}
      ${art.finial}
      <h1><span>شجرة عائلة</span><strong>العظَمة</strong></h1>
      <div class="city"><i></i>دمشق<i></i></div>
      <div class="entry">${input('ابحث عن اسم في العائلة')}
      ${examples.length?`<div class="examples"><span>جرّب</span>${examples.map(p=>person(p,label(p))).join(art.pearl)}</div>`:''}</div>
      <div class="homeLinks">
        <a href="#kin" class="enamel">${icon('pair')}القرابة بين شخصين</a>
        <nav><a href="#tree">${icon('tree')}تصفّح الشجرة</a>${art.pearl}<a href="#index">${icon('book')}فهرس الأسماء</a></nav>
      </div>
      <a class="edition" href="#about">${totals()}</a>
    </section>`);
    bindSearch(p=>'#person/'+id(p));
  }


  let prevBranch, prevGen, mountedHash, nextFocus;
  const focusables=()=>[...main.querySelectorAll('a,button,input,select')];
  const showFather=p=>{const f=tree.father(id(p));return f?'الأب '+name(f):p===root?'مرجع الأجيال':'الأب غير متاح'};
  function record(p,to,i=-1){
    return `<a class="record" href="${to}" ${i<0?'':`role="option" aria-selected="false" tabindex="-1" data-result="${id(p)}" id="option-${i}"`}>
      <span><b>${label(p)}</b><small>${showFather(p)}${p.birth_year?'، مواليد '+p.birth_year:''}</small></span>
      <span><small>الجيل <bdi>${generation(p)}</bdi></small><small>رقم ${id(p)}</small></span>
    </a>`;
  }
  function keep(target=document.activeElement){
    if(location.hash!==mountedHash)return;
    const state={key:mountedHash,y:window.scrollY,query:$('#search')?.value||'',offset:$('#options')?.scrollTop||0};
    if(target?.matches('[data-result],#search,.searchButton')){
      state.search=true;
      state.expanded=$('#search').getAttribute('aria-expanded')==='true';
      state.result=target.dataset.result||$('#options [aria-selected=true]')?.dataset.result;
    }else state.focus=focusables().indexOf(target);
    if(main.dataset.page==='tree'){
      state.branches=[...openBranches];
      lastTreeY=state.y;
    }
    history.replaceState(state,'');
  }
  main.addEventListener('click',e=>{const link=e.target.closest('a');if(link)keep(link)},true);
  history.scrollRestoration='manual';
  function bindSearch(destination,all=false){
    const field=$('#search'), results=$('.findings'), list=$('#options'), status=$('.count span');
    let hits=[],index=-1;
    function update(force=false){
      const query=field.value.trim(), opened=force||all||!!query;
      results.hidden=!opened;
      document.body.classList.toggle('searching',opened&&!all);
      document.body.classList.toggle('compact',opened && main.dataset.page==='home');
      field.setAttribute('aria-expanded',String(opened));
      index=-1;
      field.removeAttribute('aria-activedescendant');
      if(!opened){hits=[];list.textContent='';return}
      hits=tree.search(query);
      if(!query)hits=[...hits].sort((a,b)=>tree.normalize(a.name).localeCompare(tree.normalize(b.name),'ar'));
      status.textContent='عدد الأسماء '+hits.length+(hits.length?'':'. جرّب جزءاً أقصر من الاسم.');
      list.innerHTML=hits.map((p,i)=>record(p,destination(p),i)).join('');
      list.scrollTop=0;
    }
    function reset(){
      field.value='';update();field.focus({preventScroll:true});
    }
    $('#dismiss').onclick=reset;
    if(all)$('#dismiss').innerHTML=icon('x')+'مسح';
    field.oninput=()=>{update();window.scrollTo(0,0)};
    function choose(i,scroll=true){
      if(i<0||i>=hits.length)return;
      if(index>=0)list.children[index].setAttribute('aria-selected','false');
      index=i;
      const item=list.children[index];
      item.setAttribute('aria-selected','true');
      field.setAttribute('aria-activedescendant',item.id);
      if(scroll)item.scrollIntoView({block:'nearest'});
    }
    field.onkeydown=e=>{
      if(e.key==='Escape'){e.preventDefault();reset();return}
      const columns=all&&getComputedStyle(list).gridTemplateColumns.split(' ').length===2?2:1;
      const horizontal=columns===2&&index>=0&&['ArrowLeft','ArrowRight'].includes(e.key);
      if(!horizontal&&!['ArrowDown','ArrowUp'].includes(e.key))return;
      e.preventDefault();
      if(results.hidden)update(true);
      if(!hits.length)return;
      if(horizontal)choose(e.key==='ArrowLeft'?index+(1-index%2):index-index%2);
      else if(index<0)choose(e.key==='ArrowDown'?0:hits.length-1);
      else if(e.key==='ArrowDown')choose(index+columns<hits.length?index+columns:index%columns);
      else choose(index>=columns?index-columns:index+columns*Math.floor((hits.length-1-index)/columns));
    };
    field.form.onsubmit=e=>{
      e.preventDefault();
      if(results.hidden)update(true);
      if(index>=0||hits.length===1){
        const current=index<0?0:index;
        keep(list.children[current]);
        location.hash=destination(hits[current]);
      }else field.focus();
    };
    const past=history.state;
    const returning=past?.key===location.hash;
    if(returning)field.value=past.query;
    update(returning&&past.expanded);
    if(returning){
      choose(hits.findIndex(p=>String(id(p))===past.result),false);
      list.scrollTop=past.offset;
    }
  }
  function generationLink(p){
    const g=tree.generation(id(p));
    return g==null?'<span>الجيل غير محدد</span>':`<a href="#gen/${g}">الجيل <bdi dir="ltr">${g}</bdi></a>`;
  }
  function facts(p){
    let text='';
    if(p.birth_year&&p.death_year)text=`<bdi dir="ltr">${p.birth_year} – ${p.death_year}</bdi> م`;
    else if(p.birth_year)text='الميلاد '+p.birth_year+' م';
    else if(p.death_year)text='الوفاة '+p.death_year+' م';
    const links=[
      ['facebook_url','Facebook',socialHref], ['linkedin_url','LinkedIn',socialHref],
      ['wikipedia_url','ويكيبيديا',referenceHref], ['bio_url','السيرة أو المرجع',referenceHref]
    ].map(([field,title,validate])=>{
      const href = validate(p[field],field,id(p));
      return href ? `<a href="${safe(href)}" target="_blank" rel="noopener noreferrer">${title}</a>` : '';
    }).join('');
    return `<div class="facts">${generationLink(p)}${text?art.pearl+'<span>'+text+'</span>':''}${links}</div>`;
  }
  function relatives(title,rows){
    return `<section class="relations"><h2>${title} <span>${rows.length}</span></h2>${rows.length?'<div>'+rows.map(p=>person(p)).join('')+'</div>':'<p class="note">لا توجد أسماء متاحة.</p>'}</section>`;
  }
  function profile(p){
    const line=tree.path(id(p)).slice(1);
    const names=line.map((f,i)=>`<span>${i?'<em>بن</em> ':''}${person(f)}</span>`).join(' ');
    render('person',tree.label(id(p)),`<div class="inscription">
      ${art.finial}
      <h1>${label(p)}</h1>
      ${facts(p)}
      <nav class="moves"><a href="#kin/${id(p)}">${icon('pair')}احسب القرابة</a><a href="#branch/${id(p)}">${icon('tree')}اعرض الفرع</a>
        <button type="button" class="report-open" aria-haspopup="dialog" aria-controls="report-dialog">${icon('pen')}الإبلاغ عن خطأ</button>
      </nav>
      </div>
      <div class="leaves">
        <section class="descent"><h2>الأب وسلسلة النسب</h2>
          <p class="lineage">${names||'اسم الأب غير متاح.'}</p>
          ${p.note?.trim() ? `<section class="relations biography"><h2>نبذة</h2>
            <p class="lineage"><span dir="auto">${safe(p.note).replace(/\r?\n/g,'<br>')}</span></p></section>` : ''}
        </section>
        <div>${line.length?relatives('الإخوة من جهة الأب',tree.siblings(id(p))):''}${relatives('الأبناء',tree.children(id(p)))}</div>
      </div>`);
    $('.report-open').onclick = () => openReport(id(p), tree.label(id(p)), line[0]?.name || '');
  }
  function indexPage(){
    render('index','فهرس الأسماء',`<section class="directory"><h1>فهرس الأسماء</h1>${input('الاسم أو الرقم')}</section>`);
    bindSearch(p=>'#person/'+id(p),true);
  }
  function pick(first){
    const hint=first?'ابحث عن الشخص الثاني':'ابحث عن الشخص الأول';
    const sample=first||examples[0];
    const other=examples.find(p=>p!==sample);
    const hintLink=sample&&other?`<a class="try" href="#kin/${id(sample)}/${id(other)}">${first?'احسب القرابة مع '+label(other):'ما صلة القرابة بين '+label(sample)+' و'+label(other)+'؟'}</a>`:'';
    render('kin','حساب القرابة',`<section class="picker">
      ${art.finial}
      <h1>صلة القرابة</h1>
      ${first?`<div class="chosen"><span>الشخص الأول</span>${person(first,label(first))}<small>${showFather(first)}، رقم ${id(first)}</small><a href="#kin" aria-label="تغيير الشخص الأول">${icon('x')}</a></div>`:'<p>اختر اسمين لتتبع نسبهما من جهة الأب.</p>'}
      ${input(hint)}
      ${hintLink}
      </section>`);
    bindSearch(p=>first?'#kin/'+id(first)+'/'+id(p):'#kin/'+id(p));
  }
  function distance(n){return n===1?'جيل واحد':n===2?'جيلان':n<11?n+' أجيال':n+' جيلاً'}
  function levelLink(p, cls, prefix=''){
    const g=tree.generation(id(p));
    return g==null?`<span class="${cls}" aria-label="الجيل غير محدد">${prefix?'الجيل غير محدد':'—'}</span>`:
      `<a class="${cls}" href="#gen/${g}" aria-label="الجيل ${g}">${prefix}<bdi dir="ltr">${g}</bdi></a>`;
  }
  function kinRows(a,b){
    const right=a.slice(0,-1).reverse(),left=b.slice(0,-1).reverse();
    const single=!right.length||!left.length;
    const count=Math.max(left.length,right.length);
    // Read each column as the named person's path, each row as one generation.
    const heading=line=>`مسار نسب ${label(line.at(-1))}، سجلّ ${id(line.at(-1))}`;
    const only=right.length?right:left;
    const columns=single?[heading(only),'الجيل']:[heading(right),'الجيل',heading(left)];
    const entry=(line,i)=>{
      if(i>=line.length)return '<div role="cell"></div>';
      const atEnd=i===line.length-1;
      const p=line[i];
      const gap=atEnd?`<small class="distance">${distance(line.length)}</small>`:'';
      return `<div role="cell" class="step${atEnd?' endpoint':''}">${person(p,atEnd?label(p):name(p))}${gap}</div>`;
    };
    let rows='';
    for(let i=0;i<count;i++){
      const rank=`<div role="cell" class="rank">${levelLink(right[i]||left[i],'level')}</div>`;
      const cells=single?entry(only,i)+rank:entry(right,i)+rank+entry(left,i);
      rows+=`<div role="row" class="kinRow">${cells}</div>`;
    }
    return `<div class="fork">${joint(single?1:2,true)}
      <div role="table" aria-label="النسب من السلف المشترك حسب الجيل">
        <div role="row" class="srOnly">${columns.map(title=>`<div role="columnheader">${title}</div>`).join('')}</div>
        ${rows}
      </div></div>`;
  }
  function together(p,q){
    const pair=tree.kinship(id(p),id(q));
    let html='';
    if(!pair)html='<p class="note">تعذّر إثبات سلف مشترك من البيانات المتاحة.</p>';
    else if(p===q)html='<p class="note">اخترت الشخص نفسه مرتين.</p>';
    else{
      const {ancestor,a,b}=pair;
      const direct=Math.min(a.length,b.length)===1, father=tree.father(id(ancestor));
      const x=a.length-1,y=b.length-1;
      const title=direct?(Math.max(x,y)===1?'الأب':Math.max(x,y)===2?'الجدّ':'نسب مباشر'):
        x===1&&y===1?'إخوة من جهة الأب':x===2&&y===2?'أبناء عمومة':
        x+y===3?'قرابة العمومة من جهة الأب':'أقرب جدّ مشترك';
      html=`<section class="paths ${direct?'one':''}"><h2>${title}</h2>
        <div class="common">${person(ancestor)}${father&&!direct?' بن '+person(father):''}</div>
        ${levelLink(ancestor,'sourceLevel','الجيل ')}
        ${kinRows(a,b)}
      </section>`;
    }
    render('result','نتيجة القرابة',`<section class="union"><h1>صلة القرابة</h1>
      <p class="between">${person(p,label(p))} <span>و</span> ${person(q,label(q))}</p>
      ${label(p)===label(q)&&id(p)!==id(q)?`<p>السجلّ ${id(p)} والسجلّ ${id(q)}</p>`:''}
      ${art.separator}${html}
      <nav class="adjust"><a href="#kin/${id(p)}">${icon('swap')}تغيير الثاني</a><a href="#kin">${icon('pair')}قرابة أخرى</a></nav></section>`);
  }
  function tabbar(view){
    const select=key=>view===key?'aria-current="page"':'';
    return `<nav class="tabbar" aria-label="تصفّح الشجرة">
      <a ${select('tree')} href="#tree">${icon('tree')}الفروع</a>
      <a ${select('generation')} href="#gen/${prevGen??tree.generation(prevBranch)??tree.generations[0]??''}">${icon('layers')}الأجيال</a>
      <a ${select('branch')} href="#branch/${prevBranch??id(root||tree.people[0])}">${icon('pedigree')}فرع مركّز</a>
    </nav>`;
  }
  function cohort(n){
    const gens=tree.generations;
    if(!gens.length){
      render('generation','الأجيال',`<section class="directory"><h1>شجرة العائلة</h1>${tabbar('generation')}
        <p class="note">لا يمكن تحديد الأجيال لغياب الشخص المرجعي.</p><a class="try" href="#tree">تصفّح الفروع</a></section>`);
      return;
    }
    if(!gens.includes(n))n=gens.includes(1)?1:gens[0];
    prevGen=n;
    const k=gens.indexOf(n);
    const group=tree.people.filter(p=>generation(p)===n);
    const arrow=(i,ico,title)=>gens[i]===undefined?'<span></span>':`<a aria-label="${title}" href="#gen/${gens[i]}">${icon(ico)}</a>`;
    render('generation','الجيل '+n,`<section class="directory"><h1>شجرة العائلة</h1>
      ${tabbar('generation')}<div class="pagination">${arrow(k-1,'right','الجيل السابق')}
        <label>الجيل <select aria-label="الجيل" dir="ltr" id="gen">${gens.map(g=>`<option ${g===n?'selected':''} value="${g}">${g}</option>`).join('')}</select> من ${gens.length}</label>${arrow(k+1,'left','الجيل التالي')}</div>
      <p class="note">عدد الأسماء في هذا الجيل ${group.length}</p>
      <div class="records">${group.map(p=>record(p,'#person/'+id(p))).join('')}</div>
    </section>`);
    $('#gen').onchange=e=>{
      keep(e.target);
      nextFocus='gen';
      location.hash='gen/'+e.target.value;
    };
  }


  // Expansion belongs to the index. A focused drawing never replaces its open branches.
  let openBranches, lastTreeY=0;
  function treeIndex(){
    const roots=tree.people.filter(p=>!tree.father(id(p)));
    const visited=new Set();
    const restoring=history.state?.key===location.hash&&Array.isArray(history.state.branches);
    if(restoring)openBranches=new Set(history.state.branches);
    const initial=!openBranches;
    openBranches??=new Set();
    function node(p,depth){
      const key=id(p);
      if(visited.has(key))return '';
      visited.add(key);
      const kids=tree.children(key).filter(child=>!visited.has(id(child)));
      if(initial&&depth<4&&kids.length)openBranches.add(key);
      const expanded=openBranches.has(key);
      const toggle=kids.length?
        `<button class="bud" type="button" aria-label="فرع ${name(p)}" aria-expanded="${expanded}" aria-controls="kids-${key}" data-key="${key}"><i></i></button>`:
        '<span class="seed" aria-hidden="true"></span>';
      const spacing=depth>=6?'deep':depth>=4?'middle':'outer';
      return `<li><div class="familyLine">${toggle}
        ${person(p)}<span class="dots" aria-hidden="true"></span>
        ${levelLink(p,'lineLevel')}
        <a href="#branch/${key}" class="zoom" title="عرض فرع مركّز" aria-label="عرض فرع ${name(p)} مركّزاً">${icon('pedigree')}</a>
        </div>${kids.length?`<ul class="${spacing}" id="kids-${key}"${expanded?'':' hidden'}>${kids.map(child=>node(child,depth+1)).join('')}</ul>`:''}</li>`;
    }
    render('tree','شجرة العائلة',`<section class="treePage">
      <h1>شجرة العائلة</h1>${tabbar('tree')}
      <div class="ledger">
        <div class="ledgerHead">
          <div><button type="button" data-all="open">فتح الكل</button><i></i><button type="button" data-all="close">طيّ الكل</button></div>
          <span>الجيل</span><span>الفرع</span>
        </div>
        <ul class="registry" aria-label="فروع العائلة">${roots.map(p=>node(p,0)).join('')}</ul>
      </div>
    </section>`);
    const list=$('.ledger'),buds=[...list.querySelectorAll('.bud')];
    function setOpen(btn,opened){
      const key=Number(btn.dataset.key);
      btn.setAttribute('aria-expanded',String(opened));
      document.getElementById(btn.getAttribute('aria-controls')).hidden=!opened;
      if(opened)openBranches.add(key);
      else openBranches.delete(key);
    }
    function sync(){
      $('[data-all="open"]').disabled=buds.length===openBranches.size;
      $('[data-all="close"]').disabled=!openBranches.size;
    }
    sync();
    list.addEventListener('click',e=>{
      const btn=e.target.closest('button');
      if(!btn)return;
      if(btn.hasAttribute('data-all')){
        for(const bud of buds)setOpen(bud,btn.dataset.all==='open');
        if(btn.dataset.all==='close')list.scrollIntoView({block:'nearest'});
      }else setOpen(btn,btn.getAttribute('aria-expanded')!=='true');
      sync();
      if(btn.disabled)list.querySelector('[data-all]:enabled')?.focus({preventScroll:true});
    });
  }
  function joint(count,kin=false){
    const half=~~(count/2);
    const factor=count===2?(kin?90:75):100;
    const sides=half?[-1,1].map(f=>`<g transform="translate(150 0) scale(${f} 1)">
      <path d="M0 1 C0 25 ${factor} 0 ${factor} 31" stroke="#d6a353" fill="none" stroke-width="1.6"/>
      <use href="#leaf" transform="translate(22 12) rotate(18) scale(.4)"/>
      <use href="#spear" transform="translate(50 14) rotate(114) scale(.42)"/>
    </g>`).join(''):'';
    return `<svg focusable="false" aria-hidden="true" class="joint" preserveAspectRatio="none" viewBox="0 0 300 32">${sides}
      ${count!==2?'<path d="M150 0V32" stroke="#e8ba6c" stroke-width="1.5"/>':''}
      ${count===1?'<use href="#leaf" transform="translate(150 21) scale(.5) rotate(15)"/><use href="#spear" transform="translate(150 26) scale(-.48 .48) rotate(30)"/>':'<use href="#iris" transform="translate(150 9) scale(.47)"/>'}</svg>`;
  }
  const columnX=(index,count)=>300-(index+.5)*300/count;
  function branchJoint(count, parentX){
    if(parentX===150)return joint(count);
    // The SVG and the RTL row share 300 units. Start at the actual parent's column.
    const paths=Array.from({length:count},(_,index)=>{
      const end=columnX(index,count);
      return `<path d="M${parentX} 1 C${parentX} 23 ${end} 9 ${end} 31" stroke="#e8ba6c" fill="none" stroke-width="1.5"/>`;
    }).join('');
    return `<svg class="joint" aria-hidden="true" focusable="false" preserveAspectRatio="none" viewBox="0 0 300 32">
      ${paths}<use href="#leaf" transform="translate(${parentX} 8) scale(${parentX>150?-.4:.4} .4)"/>
    </svg>`;
  }
  function branch(anchor){
    const key=id(anchor), dad=tree.father(key);
    prevBranch=key;
    const toNode=p=>{
      const n=tree.children(id(p)).length;
      return `<div class="member">${person(p)}${n?`<a class="expand" href="#branch/${id(p)}" aria-label="عرض فرع ${name(p)}، عدد الأبناء ${n}">${icon('pedigree')}<span>الأبناء <bdi dir="ltr">${n}</bdi></span></a>`:''}</div>`;
    };
    let current=anchor,draw='',parentX=150;
    for(let i=0;i<4;i++){
      const row=tree.children(id(current));
      if(!row.length)break;
      if(row.length>3){
        draw+=joint(1)+`<div class="twigs">${row.map(toNode).join('')}</div>`;
        break;
      }
      const sources=row.filter(x=>tree.children(id(x)).length);
      const next=sources.length===1&&row.length!==2&&i<3&&tree.children(id(sources[0])).length<=3?sources[0]:null;
      draw+=branchJoint(row.length,parentX)+`<div class="row">${row.map(p=>p===next?'<div class="member">'+person(p)+'</div>':toNode(p)).join('')}</div>`;
      if(!next)break;
      parentX=columnX(row.indexOf(next),row.length);
      current=next;
    }
    const up=dad?`<nav class="up"><a href="#branch/${id(dad)}">${icon('right')}فرع ${name(dad)}</a>${root?`<a href="#branch/${id(root)}">مرجع الأجيال</a>`:''}</nav>`:'';
    render('branch','فرع '+anchor.name,`<section class="treePage">
       <h1>شجرة العائلة</h1>${tabbar('branch')}${up}
       ${!dad?'<p class="note">اختر الاسم لقراءة نسبه، أو عدد الأبناء لفتح فرعه.</p>':''}
       <section class="orchard" aria-label="فرع ${name(anchor)}">
         <div class="headName">${art.flower}${person(anchor)}${art.flower}</div>
         ${draw||'<p class="note">لا توجد أسماء أبناء متاحة.</p>'}
       </section>
       ${dad?`<div class="adjust">${person(anchor,'سجلّ '+name(anchor))}${generationLink(anchor)}</div>`:''}
    </section>`);
  }
  function about(){
    render('about','عن السجلّ',`<section class="info">${art.finial}<h1>سجلّ العائلة</h1>
      <p>${totals()}.</p>
      <p>${root?`يُحسب الجيل من جهة الأب، ابتداءً من ${person(root)} في الجيل 1.`:'الجيل غير محدد لغياب الشخص المرجعي.'} وفي حساب القرابة نتتبّع آباء الشخصين حتى يلتقي نسبهما.</p>
      <p>يمكنك البحث بالاسم أو برقم السجلّ. عند تشابه الأسماء، قارن اسم الأب ورقم&nbsp;الجيل.</p>
      <a href="#home" class="enamel">العودة إلى البحث</a></section>`);
  }
  function route(){
    const [screen,a,b]=location.hash.slice(1).split('/');
    const first=tree.get(Number(a)),second=tree.get(Number(b));
    mountedHash=location.hash;
    if(!tree.people.length){
      render('empty','سجلّ العائلة','<section class="info"><h1>سجلّ العائلة</h1><p>لا توجد أسماء متاحة للعرض</p></section>');
    }else if((['person','branch','kin'].includes(screen)&&a&&!first)||(screen==='kin'&&b&&!second)||(screen==='person'&&!first)){
      render('missing','سجلّ غير متاح','<section class="info"><h1>صفحة الشخص غير متاحة</h1><a href="#home" class="enamel">العودة إلى البحث</a></section>');
    }else if(screen==='person') profile(first);
    else if(screen==='kin'&&first&&second)together(first,second);
    else if(screen==='kin')pick(first);
    else if(screen==='tree')treeIndex();
    else if(screen==='branch')branch(first||root||tree.people[0]);
    else if(screen==='index')indexPage();
    else if(screen==='gen')cohort(Number(a));
    else if(screen==='about')about();
    else home();
    const past=history.state;
    let focus=nextFocus&&document.getElementById(nextFocus);
    nextFocus=null;
    if(past?.key===mountedHash)focus=past.search?$('#search'):focusables()[past.focus];
    (focus||main).focus({preventScroll:true});
    window.scrollTo(0,past?.key===mountedHash?past.y:screen==='tree'?lastTreeY:0);
  }
  async function loadRecords() {
    render('loading', 'سجلّ العائلة',
      '<section class="info"><h1>شجرة عائلة العظَمة</h1><p role="status">جارٍ تحميل السجلّ…</p></section>');
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    let data;
    try {
      const response = await fetch('./data/tree.v1.json', {
        cache: 'no-cache',
        signal: controller.signal
      });
      if (!response.ok) throw new Error('Tree unavailable');
      data = await response.json();
      validateRecords(data);
    } catch {
      render('unavailable', 'تعذّر عرض السجلّ',
        '<section class="info"><h1 role="alert">تعذّر تحميل سجلّ العائلة</h1><button class="enamel" id="retry" type="button">أعد المحاولة</button></section>');
      $('#retry').onclick = loadRecords;
      main.focus({preventScroll:true});
      return;
    } finally {
      clearTimeout(timer);
    }
    tree = FamilyTree(data);
    root = tree.get(data.root_id);
    // Retain the preferred suggestions only while their records are public.
    examples = [tree.get(418), tree.get(193)].filter(Boolean);
    for (const p of tree.people) {
      if (examples.length === 2) break;
      const text = tree.label(id(p));
      if (text.length <= 12 && !examples.some(other => tree.label(id(other)) === text)) examples.push(p);
    }
    addEventListener('hashchange', route);
    route();
  }
  loadRecords();
}
FamilyReader();
