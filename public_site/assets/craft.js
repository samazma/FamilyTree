function CabinetArt(){
  const seq=(n,f)=>Array.from({length:n},(_,i)=>f(i)).join('');
  const svg=(box,content,cls='')=>`<svg class="${cls}" aria-hidden="true" focusable="false" viewBox="${box}" xmlns="http://www.w3.org/2000/svg">${content}</svg>`;
  const at=(id,x,y,size=1,angle=0,flip=1)=>`<use href="#${id}" transform="translate(${x} ${y}) rotate(${angle}) scale(${flip*size} ${size})"/>`;
  const path=(d,color='none',stroke='none',w=1)=>`<path d="${d}" fill="${color}" stroke="${stroke}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`;
  const gold="url(#leafGold)", rim="url(#gilt)", white="url(#nacre)", shine='#ffedac', ink='#301910', red='url(#garnet)';
  const outline=(d,w=3)=>path(d,'none','#3d2018',w+1.7)+path(d,'none',rim,w)+path(d,'none','#ffeda7',.65);
  const circ=(x,y,r,c,s='none',w=1)=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${c}" stroke="${s}" stroke-width="${w}"/>`;
  const grad=(id,c,tilt=0)=>`<linearGradient id="${id}" x2="1" y2="${tilt}">${c.map((color,i)=>`<stop offset="${i/(c.length-1)}" stop-color="${color}"/>`).join('')}</linearGradient>`;
  const rotate=(n,content,offset=0)=>seq(n,i=>`<g transform="rotate(${i*360/n+offset})">${content}</g>`);
  const mirror=(body,w=0)=>body+`<g transform="translate(${w} 0) scale(-1 1)">${body}</g>`;
  function rose(id,palette,count){
    const [dark,petal,hi,stroke]=palette;
    const outer=path('M0 -2 Q-15 -16 -9 -22 Q-6 -27 -2 -24 Q1 -30 5 -25 Q12 -25 10 -15 Q9 -10 0 -2Z',petal,stroke,1.25)+path('M-8 -20 Q-2 -18 0 -24 Q2 -21 7 -22 Q2 -17 1 -12 Q-1 -19 -8 -20',hi)+path('M-5 -16Q-4 -12 0 -8L4 -18',dark);
    const inner=path('M0 1 Q-13 -11 -3 -15 Q6 -18 7 -10 Q5 -4 0 1',hi,dark,.8)+path('M0 -1Q-8 -10 -3 -12Q-1 -10 4 -13Q0 -9 0 -1',petal);
    return `<g id="${id}">${circ(0,0,22,dark,ink,3)}${rotate(count,outer)}${rotate(count-1,inner,18)}${circ(0,0,7,dark,shine,.6)}${rotate(9,circ(0,-5.7,1.15,'#ffd788'))}${circ(0,0,3.5,gold)}</g>`;
  }
  function mosaic(){
    const ray=path('M0 0L-5 -12 0 -24 5 -12Z',white,ink,1.2)+path('M0 0L0 -24 5 -12Z','#daba88')+path('M0 -7L-2 -12 0 -17 2 -12Z','#532521')+path('M5 -13L10 -24 14 -20 12 -12Z','#a8592f','#f4bb75',.6);
    return `<pattern id="marquetry" width="56" height="56" patternUnits="userSpaceOnUse">
      <rect width="56" height="56" fill="#2e180e"/>
      <g transform="translate(28 28)">${rotate(8,ray)}${circ(0,0,4,'#2a1b14',white)}</g>
      ${[0,56].map(x=>[0,56].map(y=>`<g transform="translate(${x} ${y})">${rotate(4,path('M0 0L-9 -9 0 -18 9 -9Z','#f5cf8a','#281817')+path('M-4 -9L0 -17 4 -9 0 -4Z','#813b25'))}${path('M-8 0L0 -8 8 0 0 8Z',white,ink,1.2)}</g>`).join('')).join('')}
    </pattern>`;
  }
  function definitions() {
    return `<svg width="0" height="0" focusable="false" aria-hidden="true" style="position:absolute;pointer-events:none" xmlns="http://www.w3.org/2000/svg"><defs>
    ${grad('leafGold',['#835223','#e4b961','#fff0a4','#cf9041','#925320'],1)}
    ${grad('gilt',['#a66c30','#ffdc81','#d8a454','#b97b31','#f1cb79','#af6b28'])}
    ${grad('nacre',['#b0bca7','#f7ecda','#f8f9d8','#b6d1c5','#fbede7','#ead2ac'],1)}
    ${grad('garnet',['#61121d','#b5242b','#ea5d40','#ae2630','#7a1722'])}
    ${grad('jade',['#186054','#459982','#7eb994','#176759'],1)}
    ${grad('urnBlue',['#171c3b','#224984','#467ea4','#193962','#111f39'])}
    ${mosaic()}
    <g id="leaf">
    ${path('M0 1Q3 -15 18 -24 Q29 -30 26 -40 Q33 -36 30 -26 Q32 -25 34 -29 Q33 -21 26 -18 Q27 -16 31 -18 Q28 -12 19 -11 L22 -9 Q11 -10 0 1Z',gold,ink,.95)}
    ${path('M0 0Q4 -13 16 -18 Q28 -23 28 -34Q28 -22 17 -17Q7 -12 0 0','#ffe7a0')}
    ${path('M8 -7Q14 -13 19 -15 M15 -11L20 -11 M20 -18L27 -20 M22 -22L23 -25','none','#7d481d',.73)}
    </g>
    <g id="spear">
    ${path('M0 0Q-6 -14 6 -25Q14 -31 14 -40Q21 -28 16 -18Q13 -11 0 0Z','url(#jade)','#deb36a',1.25)}
    ${path('M0 -1Q8 -24 12 -24 M5 -14L5 -20 M7 -16L13 -20','none','#f0cd78',1)}
    </g>
    <g id="bud">
    ${path('M0 0Q-16 -8 -5 -20Q-4 -16 -2 -16Q0 -24 3 -23Q4 -18 8 -18Q11 -7 0 0Z',red,'#f3ca77',1)}
    ${path('M0 3Q0 -6 -10 -13Q-8 -4 -3 -3Q2 -5 10 -11Q6 -1 0 3',gold)}
    </g>
    <g id="tulip">
    ${path('M0 -5Q-16 -21 0 -57Q16 -26 0 -5Z',red,'#eaaa54',1)}
    ${mirror(path('M0 0Q-18 -4 -16 -25 Q-14 -38 -20 -46Q-3 -34 -1 -18L2 -36 Q5 -33 0 0Z',red,'#efbf70',1)+path('M-5 -8Q-14 -16 -12 -32 M-4 -11Q-9 -19 -8 -24','none','#f88754',1.4)+path('M0 5Q-3 -4 -20 -12Q-12 -2 0 5',gold,ink,.6))}
    </g>
    ${rose('rose',['#6c1723',red,'#fc8860','#f5be6d'],8)}
    ${rose('pearlFlower',['#5b4328',white,'#fff4c3','#c0914d'],7)}
    <g id="iris">${rotate(6,path('M0 1Q-9 -6 0 -15Q9 -6 0 1Z',white,'#8d5c26',1))}${circ(0,0,4,red,'#ffc572')}</g>
    <g id="pin">${rotate(4,path('M0 0L-3 -4 0 -12 3 -4Z',gold))}${circ(0,0,3,white)}</g>
    <g id="pearl">${path('M0 -8L5 0 0 8 -5 0Z',white,'#d49c4e',.8)}</g>
    <g id="vase">
    ${mirror(path('M-15 -69C-42 -83 -52 -61 -38 -45Q-30 -33 -15 -28 M-40 -56Q-34 -46 -29 -56','none','#673012',5)+path('M-15 -69C-42 -83 -52 -61 -38 -45Q-30 -33 -15 -28 M-40 -56Q-34 -46 -29 -56','none',gold,3))}
    ${path('M-22 -83Q-9 -65 -21 -53C-54 -31 -27 -13 -8 -8L-22 -2H22L8 -8C27 -13 54 -31 21 -53Q9 -65 22 -83Z','url(#urnBlue)','#f2c477',2)}
    ${path('M-18 -60Q0 -54 18 -60 M-23 -51Q0 -44 23 -51 M-31 -42Q0 -30 31 -42 M-29 -23Q0 -13 29 -23 M-10 -10H10 M-23 0H23 M-21 -80H21','none',gold,2)}
    ${mirror(at('leaf',3,-29,.54,8)+at('iris',23,-32,.38))}
    ${at('rose',0,-33,.53)}${seq(7,i=>at('pearl',i*5-15,-70,.52))}
    ${path('M-24 -84H24M-24 1H24','none',gold,5)}
    </g>
    </defs></svg>`;
  }

  function side(){
    const vines=[
    'M160 536 C150 430 78 399 136 312C186 236 258 207 207 146C166 98 65 155 99 209C127 251 172 213 149 189C141 180 129 187 131 197',
    'M161 506C91 469 21 416 63 354C100 299 167 353 133 385C114 403 94 379 109 371',
    'M168 517C186 428 313 415 269 330C247 286 187 302 186 345C184 390 237 387 230 355C226 340 214 343 214 350',
    'M142 306C110 232 9 254 38 174C50 138 85 133 117 135',
    'M196 243C304 225 302 129 246 116C204 106 190 65 228 43',
    'M126 133Q161 124 148 63',
    'M160 487Q204 425 159 378',
    'M157 450C109 407 68 458 71 492C74 529 125 525 117 500Q113 485 101 499',
    'M171 500C220 456 278 499 254 531Q226 560 218 526Q216 516 227 515',
    'M126 294Q157 250 146 230',
    'M253 425Q209 453 208 412',
    'M49 384Q32 287 83 273'
    ];
    const leaves=[
    [131,438,.98,-80],[118,417,.84,-30],[116,337,.75,-18],[184,259,1.07,38],[220,211,.94,-30],[221,168,.72,27],
    [85,449,1,-95],[54,391,.82,-63],[59,368,.77,14],[127,344,.6,98],[180,477,.92,-13],[258,411,.83,19],[279,361,.74,6],
    [206,310,.9,-105],[187,343,.8,145],[81,255,.84,-68],[39,212,.79,-34],[45,163,.75,-42],[145,118,.95,-77],[146,105,.87,23],[222,108,.85,22],
    [204,77,.82,-91],[285,175,.66,-34],[111,220,.56,83],[193,412,.76,-120],[101,329,.61,-98],[83,506,.8,-129],[234,500,.65,139],
    [223,458,.83,0],[101,329,.61,-98],[134,490,.67,-18]
    ];
    const small=[
    [110,464,.7,-117],[210,453,.95,12],[265,413,.86,117],[123,424,.7,-120],[55,336,.68,-65],[45,244,.85,-81],[96,245,.76,-33],[218,218,.82,38],[140,271,.88,-53],[244,122,.77,-3],[108,135,.86,-68],[200,90,.8,-10],[181,260,.88,-10],[172,320,.97,17],[246,269,.95,-15],[179,399,.96,0],[98,432,.85,85],[248,535,.86,116],[60,453,.96,-69],[66,509,.76,134],[272,335,.77,-63]
    ];
    const blossoms=[
    ['tulip',148,81,1.03,-9],['bud',228,47,1.2,27],['iris',110,92,.7],['rose',131,195,1.05],['pearlFlower',244,117,.72],
    ['iris',44,158,.84],['rose',81,269,.78],['tulip',246,288,.79,20],['pearlFlower',179,299,.65],['rose',214,351,.96],
    ['iris',109,370,1.08],['pearlFlower',67,408,.78],['rose',158,383,.75],['bud',208,415,1.1,-12],
    ['iris',265,422,.88],['rose',104,499,.57],['pearlFlower',231,519,.61],['bud',54,466,1,-40],['iris',167,463,1],
    ['bud',47,307,1,-26],['bud',255,212,1,46],['bud',98,129,.98,-34],['pin',251,70,.78],['pin',72,199,.7],
    ['pin',199,173,.9],['pin',176,110,.67],['pin',40,432,.74],['pin',286,446,.6],['pin',282,286,.72],['pin',130,240,.65]];
    return vines.map((d,i)=>outline(d,i<3?3.2:1.85)).join('')+
      leaves.map(args=>at('leaf',...args)).join('')+small.map(args=>at('spear',...args)).join('')+
      blossoms.map(args=>at(...args)).join('')+at('vase',162,620,1.23)+
      mirror(outline('M162 629H100Q75 629 72 612Q71 594 85 596Q99 598 89 607',2)+at('leaf',113,626,.83,-95)+at('bud',76,619,.78,-51),324);
  }
  function corsage(){
    return mirror(outline('M0 0 C34 -4 43 -24 75 -16 Q101 -8 121 -10 M46 -13Q62 1 90 0',1.9)+
      at('leaf',29,-7,.59,4)+at('spear',54,-15,.49,83)+at('bud',101,-11,.74,73)+at('iris',76,-15,.6)+at('pearl',92,.1,.7,90))+at('rose',0,-7,.82);
  }
  function corner(){
    const lines=[
      'M4 194C13 137 68 136 62 91C56 53 18 48 15 81C13 104 42 110 42 89Q41 80 35 85',
      'M9 137Q14 65 93 54Q132 49 161 6',
      'M41 73Q45 20 96 16C131 13 132 44 111 44Q91 43 104 34',
      'M7 40Q47 45 58 7',
      'M40 150Q78 135 85 74'
    ];
    return lines.map(d=>outline(d,2.25)).join('')+
      [[9,171,.68,-26],[32,136,.53,18],[52,121,.61,40],[19,117,.67,-60],[52,69,.66,-21],[68,59,.51,90],[42,46,.61,-72],[134,30,.55,11],[72,23,.56,-59],[22,42,.55,-65],[89,55,.69,14],[13,68,.55,-32],[62,124,.53,-5]].map(a=>at('leaf',...a)).join('')+
      at('tulip',81,95,.59,26)+at('bud',32,153,.8,30)+at('rose',45,49,.73)+at('iris',34,86,.79)+at('iris',116,24,.7)+at('bud',145,24,.74,60)+at('pin',64,85,.55)+at('spear',20,115,.69,18)+at('iris',19,128,.7)+at('pearl',6,190,.76)+at('pin',17,17,.84);
  }
  const cornerDrawing=corner();
  const vase=side();
  function surround(host){
    // One continuous ring with a whole number of inlaid stars on each edge.
    host.innerHTML=`<div class="trim" aria-hidden="true">
      <svg width="100%" height="100%" preserveAspectRatio="none" focusable="false">
        <path fill="url(#marquetry)" fill-rule="evenodd" stroke="#c2914f" vector-effect="non-scaling-stroke"/>
      </svg>
    </div>`;
    const trim=host.firstElementChild, frame=trim.firstElementChild, ring=frame.firstElementChild;
    const tile=56;
    const resize=new ResizeObserver(([entry])=>{
      const {width,height}=entry.contentRect;
      if(!width||!height)return;
      const pitch=parseFloat(getComputedStyle(trim).getPropertyValue('--strip'));
      const size=length=>tile*Math.max(3,Math.round(length/pitch));
      const w=size(width),h=size(height);
      frame.setAttribute('viewBox',`0 0 ${w} ${h}`);
      ring.setAttribute('d',`M0 0H${w}V${h}H0Z M${tile} ${tile}H${w-tile}V${h-tile}H${tile}Z`);
    });
    resize.observe(trim);
  }
  function details(){
    return `<div class="arabesques" aria-hidden="true">${['tl','tr','bl','br'].map(name=>svg('0 0 177 202',cornerDrawing,'sprig '+name)).join('')}
      <div class="vessels">${svg('0 0 324 644',vase,'urn left')}${svg('0 0 324 644',vase,'urn right')}</div></div>`;
  }
  const finial=svg('-122 -32 244 52',corsage(),'crest');
  const flower=svg('-30 -30 60 60',at('rose',0,0,1),'flower');
  const pearl=svg('-14 -14 28 28',at('pin',0,0,1),'gem');
  const separator=svg('-114 -12 228 24',mirror(path('M16 0H110','none','#d19c50',1.5)+at('pearl',23,0,.8,90)+at('pearl',99,0,.52,90))+at('iris',0,0,.79),'separator');
  return {defs:definitions(),border:surround,details,finial,flower,pearl,separator};
}

// Load with defer. A page only needs the frame elements and cabinet.css.
const cabinet = CabinetArt();
{
  const inlay = document.getElementById('inlay');
  const rim = document.getElementById('rim');
  const ornaments = document.getElementById('ornaments');
  if (inlay) {
    inlay.innerHTML = cabinet.defs;
    if (rim) cabinet.border(rim);
    if (ornaments) ornaments.innerHTML = cabinet.details();
  }
}
