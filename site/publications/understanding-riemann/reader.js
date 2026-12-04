(() => {
  'use strict';
  const el = id => document.getElementById(id);
  if (!el('rt-title')) return;
  const ns = 'http://www.w3.org/2000/svg';
  const colors = { ink:'#253c39', grid:'#b4c4be', prime:'#126052', wave:'#984626' };
  function svgPart(tag, attrs, content) {
    const node=document.createElementNS(ns,tag);
    for(const [k,v] of Object.entries(attrs)) node.setAttribute(k,String(v));
    if(content!==undefined) node.textContent=content;
    return node;
  }
  function chart(id, bounds, ticksX, ticksY, label) {
    const svg=el(id), old=svg.querySelector('[data-drawing]');
    if(old) old.remove();
    const g=svgPart('g',{'data-drawing':'true'});svg.append(g);
    const [x0,x1,y0,y1]=bounds,W=640,H=218,L=52,R=14,T=12,B=42;
    const X=v=>L+(W-L-R)*(v-x0)/(x1-x0),Y=v=>H-B-(H-T-B)*(v-y0)/(y1-y0);
    const line=(x,y,xx,yy,col,w=1,dash='')=>g.append(svgPart('line',{x1:x,y1:y,x2:xx,y2:yy,stroke:col,'stroke-width':w,'stroke-dasharray':dash}));
    const labelAt=(x,y,v,align='middle')=>g.append(svgPart('text',{x,y,'text-anchor':align,'font-size':12,fill:colors.ink},v));
    for(const v of ticksY){line(X(x0),Y(v),X(x1),Y(v),colors.grid,.7);labelAt(L-7,Y(v)+4,Number.isInteger(v)?v.toLocaleString('en-US'):Number(v.toPrecision(2)),'end');}
    line(X(x0),Y(y0),X(x1),Y(y0),colors.ink);
    for(const [v,txt] of ticksX){line(X(v),Y(y0),X(v),Y(y0)+4,colors.ink);labelAt(X(v),Y(y0)+19,txt);}
    labelAt((L+W-R)/2,H-2,label);
    return function series(fn,stroke,width,dash='') {
      const d=fn.map(([x,y],i)=>(i?'L':'M')+X(x).toFixed(2)+' '+Y(y).toFixed(2)).join(' ');
      g.append(svgPart('path',{d,fill:'none',stroke,'stroke-width':width,'stroke-dasharray':dash,'stroke-linejoin':'round'}));
    };
  }
  const prime=new Uint8Array(5001);prime.fill(1,2);
  for(let p=2;p*p<prime.length;p++) if(prime[p]) for(let k=p*p;k<prime.length;k+=p) prime[k]=0;
  const counts=new Uint16Array(5001);
  for(let k=1;k<counts.length;k++) counts[k]=counts[k-1]+prime[k];
  function setCount(){
    const n=+el('rt-cutoff').value,ref=n/Math.log(n),max=Math.ceil(Math.max(ref,counts[n])*1.08);
    const tickList=[0,Math.floor(max/2),max];
    const plot=chart('rt-prime-plot',[0,n,0,max],[[0,'0'],[Math.round(n/2),Math.round(n/2).toLocaleString('en-US')],[n,n.toLocaleString('en-US')]],tickList,'Cutoff x');
    const exact=[[0,0]], smooth=[];
    for(let k=2;k<=n;k++)if(prime[k]) exact.push([k,counts[k]-1],[k,counts[k]]);
    exact.push([n,counts[n]]);
    for(let x=2;x<n;x+=Math.max(.2,n/220))smooth.push([x,x/Math.log(x)]);smooth.push([n,ref]);
    plot(smooth,colors.wave,2,'6 5');plot(exact,colors.prime,2.2);
    el('rt-cutoff-val').textContent=n.toLocaleString('en-US');
    el('rt-prime-read').textContent='There are '+counts[n].toLocaleString('en-US')+' primes up to '+n.toLocaleString('en-US')+'. The smooth reference gives '+ref.toFixed(2)+'.';
  }
  el('rt-cutoff').addEventListener('input',setCount);
  for(const b of document.querySelectorAll('[data-cut]')) b.addEventListener('click',()=>{el('rt-cutoff').value=b.dataset.cut;setCount();});
  function euler(){
    const ps=[2,3,5,7,11].filter(p=>p<=+el('rt-pmax').value);
    const grid=el('rt-factor-grid');grid.replaceChildren();let used=0;
    for(let n=1;n<=36;n++){
      let m=n;for(const p of ps)while(m%p===0)m/=p;
      const cell=document.createElement('span');cell.className='rt-number';cell.textContent=n;
      cell.setAttribute('aria-label',n+(m===1?' available':' requires another prime'));grid.append(cell);if(m===1)used++;
    }
    const prod=ps.reduce((v,p)=>v/(1-1/(p*p)),1);
    el('rt-product-read').textContent=used+' of the first 36 integers can be built. The Euler product using '+ps.join(', ')+' is '+prod.toFixed(6)+' at s = 2. Using all primes gives π²/6 ≈ 1.644934.';
  }
  el('rt-pmax').addEventListener('change',euler);
  function wave(){
    const beta=+el('rt-beta').value/100,gamma=+el('rt-gamma').value/100,U=6;
    const root=Math.hypot(beta,gamma),am=u=>2*Math.exp((beta-.5)*u)/root,top=am(U)*1.12;
    const plot=chart('rt-wave-plot',[0,U,-top,top],[[0,'0'],[2,'2'],[4,'4'],[6,'6']],[-top*.8,0,top*.8],'Logarithmic cutoff u = log x');
    const up=[],lo=[],w=[];for(let i=0;i<=560;i++){
      const u=U*i/560,ang=gamma*u,z=-2*Math.exp((beta-.5)*u)*(beta*Math.cos(ang)+gamma*Math.sin(ang))/(root*root);
      up.push([u,am(u)]);lo.push([u,-am(u)]);w.push([u,z]);}
    plot(up,colors.prime,1.4,'5 5');plot(lo,colors.prime,1.4,'5 5');plot(w,colors.wave,2);
    el('rt-beta-val').textContent=beta.toFixed(2);el('rt-gamma-val').textContent=gamma.toFixed(2);
    el('rt-wave-read').textContent='The envelope changes by a factor of '+Math.exp((beta-.5)*U).toFixed(2)+' from u = 0 to 6. One cycle takes '+(2*Math.PI/gamma).toFixed(3)+' units of log x. Dashed lines mark the pair’s envelope.';
  }
  el('rt-beta').addEventListener('input',wave);el('rt-gamma').addEventListener('input',wave);
  function trays(){
    const n=+el('rt-trays').value;const gcd=(a,b)=>b?gcd(b,a%b):a;
    const size=9*n/gcd(n,9);
    el('rt-tray-read').textContent='The least common multiple of '+n+' and 9 is '+size+'. It fills '+(size/n)+' trays of '+n+' or '+(size/9)+' trays of 9.';
  }
  el('rt-trays').addEventListener('change',trays);
  function tent(){
    const angle=+el('rt-angle').value,rad=angle*Math.PI/180,S=77,x=14,y=94;
    const ax=S, bx=S*Math.cos(rad),by=-S*Math.sin(rad),svg=el('rt-tent');
    svg.replaceChildren(svgPart('polygon',{points:[[x,y],[x+ax,y],[x+ax+bx,y+by],[x+bx,y+by]].map(v=>v.join(',')).join(' '),fill:'#bddbd2',stroke:colors.prime,'stroke-width':2}));
    for(const [dx,dy] of [[ax,0],[bx,by]])svg.append(svgPart('line',{x1:x,y1:y,x2:x+dx,y2:y+dy,stroke:colors.ink,'stroke-width':3}));
    el('rt-angle-val').textContent=angle+'°';el('rt-area-read').textContent='At '+angle+'°, squared area (the Gram determinant) is '+(Math.sin(rad)**2).toFixed(4)+'.';
  }
  el('rt-angle').addEventListener('input',tent);

  const zeroHeights=[14.134725142,21.022039639,25.01085758,30.424876126,32.935061588,37.586178159,40.918719012,43.327073281,48.005150881,49.773832478,52.970321478,56.446247697,59.347044003,60.831778525,65.112544048,67.079810529,69.546401711,72.067157674,75.704690699,77.144840069,79.33737502,82.910380854,84.735492981,87.425274613,88.809111208,92.491899271,94.651344041,95.870634228,98.831194218,101.317851006,103.72553804,105.446623052];
  const historyData=JSON.parse(el('rt-history-data').textContent);
  const historyStages=historyData.stages;
  const roomPath='../../hpc/workspace/workroom.html?publication=riemann-history&output=';
  const figureColors={muted:'#99a7a1', active:'#126052', hypothetical:'#983817'};
  function labelNode(text, tag='span'){
    const node=document.createElement(tag);node.textContent=text;return node;
  }
  function offlineLink(url){
    return url.startsWith('../')?url.replace(/\/(?=[?#]|$)/,'/index.html'):url;
  }
  const stageSelect=el('rt-stage');
  function showStage(){
    const index=stageSelect.selectedIndex,s=historyStages[index];
    el('rt-stage-title').textContent=s.title;
    el('rt-stage-origin').textContent=s.provenance+' · '+s.status;
    el('rt-stage-in').textContent=s.inherited;el('rt-stage-add').textContent=s.added;el('rt-stage-next').textContent=s.remaining;
    el('rt-stage-back').disabled=index===0;el('rt-stage-forward').disabled=index===historyStages.length-1;
    const parents=el('rt-stage-parents');parents.replaceChildren();
    if(s.parents.length){
      parents.append(labelNode('How earlier work enters this stage'));
      s.parents.forEach(id=>{
        const entry=historyStages.find(q=>q.id===id),b=labelNode(entry.date,'button');
        const rel=s.relations.find(r=>r.from===id),item=document.createElement('p'); b.type='button';b.setAttribute('aria-label',entry.date+' · '+entry.title);b.addEventListener('click',()=>{stageSelect.value=id;showStage();});item.append(b,document.createTextNode(' '+historyData.relation_types[rel.kind]+'. '+rel.description));parents.append(item);
      });
    }
    const prior=el('rt-stage-prior');prior.replaceChildren();
    historyStages.slice(0,index).filter(t=>!(t.id==='workbook'&&s.provenance==='Observed research record')).forEach(t=>{
      const li=labelNode(t.date+' · '+t.title+' ('+t.status+')','li');prior.append(li);
    });
    if(!prior.children.length)prior.append(labelNode('This is the first selected record.','li'));
    const refs=el('rt-stage-sources');refs.replaceChildren();
    for(const [i,item] of s.sources.entries()){
      if(i) refs.append(document.createTextNode(' · '));
      const a=labelNode(item.label,'a');a.setAttribute('href',offlineLink(item.url));refs.append(a);
    }
    el('rt-stage-room').setAttribute('href',roomPath+encodeURIComponent(s.id));
    if(el('rt-history-instrument').contains(document.activeElement)){
      try{const loc=new URL(location.href);loc.searchParams.set('stage',s.id);history.replaceState(null,'',loc.href);}catch(e){}
    }
  }
  const requestedStage=new URL(location.href).searchParams.get('stage');
  if(historyStages.some(s=>s.id===requestedStage))stageSelect.value=requestedStage;
  stageSelect.addEventListener('change',showStage);
  for(const [id,step] of [['rt-stage-back',-1],['rt-stage-forward',1]])el(id).addEventListener('click',()=>{
    stageSelect.selectedIndex=Math.min(historyStages.length-1,Math.max(0,stageSelect.selectedIndex+step));showStage();
  });

  function plane(){
    const svg=el('rt-plane'),prior=svg.querySelector('[data-drawing]');if(prior)prior.remove();
    const g=svgPart('g',{'data-drawing':'true'});svg.append(g);
    const left=66,right=602,top=17,bottom=174,upper=115,X=x=>left+(right-left)*x,Y=y=>bottom-(bottom-top)*y/upper;
    function line(x1,y1,x2,y2,stroke,dash=''){g.append(svgPart('line',{x1,y1,x2,y2,stroke,'stroke-width':1,'stroke-dasharray':dash}));}
    function label(x,y,v,align='middle'){g.append(svgPart('text',{x,y,'text-anchor':align,'font-size':12,fill:colors.ink},v));}
    g.append(svgPart('rect',{x:left,y:top,width:right-left,height:bottom-top,fill:'#f4f8f4',stroke:colors.grid}));
    for(const v of [0,50,100]){line(left,Y(v),right,Y(v),colors.grid,'4 4');label(left-7,Y(v)+4,String(v),'end');}
    for(const x of [0,.5,1])label(X(x),bottom+19,String(x));
    line(X(.5),top,X(.5),bottom,colors.ink,'5 4');label((left+right)/2,214,'Horizontal position β');label(left+5,top+13,'Height γ','start');
    const N=+el('rt-pairs').value;
    zeroHeights.forEach((z,i)=>{const on=i<N;g.append(svgPart('circle',{cx:X(.5),cy:Y(z),r:on?3.8:2.6,fill:on?figureColors.active:'#fff',stroke:on?figureColors.active:figureColors.muted,'stroke-width':1}));});
    const xx=X(+el('rt-beta').value/100),yy=Y(+el('rt-gamma').value/100),r=7;
    g.append(svgPart('polygon',{points:[[xx,yy-r],[xx+r,yy],[xx,yy+r],[xx-r,yy]].map(p=>p.join(',')).join(' '),fill:'none',stroke:figureColors.hypothetical,'stroke-width':2}));
  }
  const powerMass=new Float64Array(101);
  for(let p=2;p<=100;p++)if(prime[p])for(let k=p;k<=100;k*=p)powerMass[k]+=Math.log(p);
  const psi=new Float64Array(101);
  for(let k=1;k<=100;k++)psi[k]=psi[k-1]+powerMass[k];
  function explicit(){
    const N=+el('rt-pairs').value,index=+el('rt-xpoint').value,x0=2.5,x1=100.5,real=[],waveSum=[];
    let largest=-Infinity,smallest=Infinity;
    for(let m=2;m<=100;m++){
      const x=m+.5,u=Math.log(x),root=Math.sqrt(x),v=(psi[m]-x)/root;
      let vApprox=(-Math.log(2*Math.PI)-.5*Math.log1p(-1/(x*x)))/root;
      for(const gamma of zeroHeights.slice(0,N)){
        const phase=gamma*u;
        vApprox-=2*(.5*Math.cos(phase)+gamma*Math.sin(phase))/(.25+gamma*gamma);
      }
      real.push([x,v]);waveSum.push([x,vApprox]);largest=Math.max(largest,v,vApprox);smallest=Math.min(smallest,v,vApprox);
    }
    const low=Math.floor(smallest*2)/2,high=Math.ceil(largest*2)/2,point=index+.5;
    const plot=chart('rt-reconstruct',[x0,x1,low,high],[[x0,'2.5'],[50.5,'50.5'],[x1,'100.5']],[low,0,high],'Cutoff x, sampled at half-integers');
    plot([[point,low],[point,high]],colors.grid,1.6,'3 3');plot(real,colors.prime,2.4);plot(waveSum,colors.wave,2,'5 4');
    el('rt-pairs-val').textContent=String(N);el('rt-xpoint-val').textContent=point.toFixed(1);
    el('rt-reconstruct-read').textContent='At x = '+point.toFixed(1)+', the arithmetic count gives '+real[index-2][1].toFixed(4)+' after normalization. Using '+N+' zero pairs gives '+waveSum[index-2][1].toFixed(4)+'.';
    plane();
  }
  el('rt-pairs').addEventListener('input',explicit);el('rt-xpoint').addEventListener('input',explicit);
  el('rt-beta').addEventListener('input',plane);el('rt-gamma').addEventListener('input',plane);
  const smallData=JSON.parse(document.getElementById('rt-small-data').textContent);
  function smallField(){
    const withPrimes=el('rt-kicks').value==='all',key=withPrimes?3:2;
    const rows=smallData.rows,green=rows.map(r=>[r[0],r[key]]),orange=rows.map(r=>[r[0],r[1]]);
    const ys=[...green,...orange].map(r=>r[1]),low=Math.floor(Math.min(...ys)*2)/2,high=Math.ceil(Math.max(...ys)*2)/2;
    const plot=chart('rt-field-plot',[0,Math.log(2000),low,high],[[0,'1'],[Math.log(17),'17'],[Math.log(200),'200'],[Math.log(2000),'2,000']],[low,0,high],'Cutoff y on a logarithmic scale');
    plot([[Math.log(17),low],[Math.log(17),high]],colors.grid,1.5,'2 4');plot(green,colors.prime,2.6);plot(orange,colors.wave,1.7,'5 5');
    const end=rows[rows.length-1];el('rt-field-read').textContent='At cutoff 2,000 the selected arithmetic rule gives '+end[key].toFixed(4)+'. The truncated zero calculation gives '+end[1].toFixed(4)+'. The first qualifying prime is 17.';
  }
  el('rt-kicks').addEventListener('change',smallField);

  const scopeClaims=['The 32 marked zeros lie on the line.','Every zero up to height H lies on the line.','Infinitely many zeros lie on the line.','At least two fifths lie on the line asymptotically.','Every nontrivial zero lies on the line.'];
  const logical=[[1,0,0,0,0],[1,1,0,0,0],[0,0,1,0,0],[0,0,1,1,0],[1,1,1,1,1]];
  const issues=['A general statement about the share or number on the line can leave exceptions among these particular dots.',
    'Accounting for dots on the line still leaves open a missed off-line zero below H, unless the check covers every zero in that region.',
    'A finite list, even a complete finite region, gives no conclusion about infinitely many heights.',
    'An infinite subset can have limiting proportion zero; a finite inspection gives no asymptotic proportion.',
    'A finite result, an infinite subset or a positive proportion can each leave exceptional zeros elsewhere.'];
  const premise=el('rt-premise'),conclusion=el('rt-conclusion');
  scopeClaims.forEach((s,i)=>{for(const sel of [premise,conclusion]){const opt=labelNode(s,'option');opt.value=i;sel.append(opt);}});
  premise.value='1';conclusion.value='4';
  function grade(input){
    const p=+premise.value,c=+conclusion.value,holds=!!logical[p][c];
    const why=p===c?'The two statements coincide.':p===4?'The universal statement includes every listed restricted case, and the total number of zeros is infinite.':p===1&&c===0?'The displayed points all lie inside the verified region.':p===3&&c===2?'A positive limiting lower proportion in an infinite growing count requires infinitely many on-line zeros.':issues[c];
    el('rt-infer-result').textContent=(holds===input?'Correct. ':'Consider the quantifiers. ')+(holds?'That conclusion follows. ':'That conclusion needs additional evidence. ')+why;
  }
  el('rt-infer-yes').addEventListener('click',()=>grade(true));el('rt-infer-no').addEventListener('click',()=>grade(false));
  for(const s of [premise,conclusion])s.addEventListener('change',()=>{el('rt-infer-result').textContent='Choose a prediction for these statements.';});
  const pairData=JSON.parse(el('rt-pair-data').textContent);
  function pairPlot(){
    const row=pairData.samples[+el('rt-pair-block').value],sine=el('rt-pair-law').value==='sine',width=pairData.bin_width;
    const plot=chart('rt-pair-plot',[0,3,0,1.5],[[0,'0'],[1,'1'],[2,'2'],[3,'3']],[0,.5,1,1.5],'Unfolded separation s');
    const empirical=[],reference=[];
    row.displayed_density.forEach((v,i)=>empirical.push([i*width,v],[(i+1)*width,v]));
    for(let k=0;k<=300;k++){const x=k*.01,a=Math.PI*x;reference.push([x,sine?(x?1-(Math.sin(a)/a)**2:0):1]);}
    plot(empirical,colors.prime,2.3);plot(reference,colors.wave,2,'5 4');
    el('rt-pair-read').textContent='Of 4,000 anchor zeros, the sample contains '+row.counts[0]+' forward pairs below 0.15 local mean spacings. Bin heights count forward pairs per anchor per unit separation.';
  }
  for(const id of ['rt-pair-block','rt-pair-law'])el(id).addEventListener('change',pairPlot);
  function binomial(){
    const n=+el('rt-bin-n').value,p=+el('rt-bin-p').value;
    function power(m){let v=0;for(let q=p;q<=m;q*=p)v+=Math.floor(m/q);return v;}
    let entry=1;for(let i=1;i<=n;i++)entry=entry*(n+i)/i;
    const a=power(2*n)-power(n),b=power(n);
    el('rt-bin-read').textContent='The numerator ('+(n+1)+' to '+(2*n)+') supplies '+a+' factor'+(a===1?'':'s')+' of '+p+'; '+n+'! uses '+b+'. The middle entry '+Math.round(entry).toLocaleString('en-US')+' retains '+(a-b)+'. The entire row sums to '+(4**n).toLocaleString('en-US')+'.';
  }
  for(const id of ['rt-bin-n','rt-bin-p'])el(id).addEventListener('change',binomial);
  setCount();euler();wave();trays();tent();explicit();showStage();smallField();pairPlot();binomial();
})();
