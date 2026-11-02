/* 装备库：只读统计、筛选和图片导出。所有评分与速度组合来自账号快照。 */
(() => {
  const SLOTS = ['weapon','helmet','armor','necklace','ring','boots'];
  const NAMES = {weapon:'武器',helmet:'头盔',armor:'铠甲',necklace:'项链',ring:'戒指',boots:'鞋子'};
  const PATHS = {weapon:'M5 19 19 5M13 4h7v7M4 14l6 6M3 21l3-3',helmet:'M4 16v-3a8 8 0 0 1 16 0v3H4Zm3 0v4m10-4v4M9 5V3h6v2',armor:'m8 3-5 4 3 5 2-2v11h8V10l2 2 3-5-5-4-4 3-4-3Z',necklace:'M5 4c0 11 14 11 14 0M12 12l4 5-4 5-4-5 4-5Z',ring:'M9 3h6l2 4-5 4-5-4 2-4Zm-3 9a7 7 0 1 0 12 0',boots:'M8 3h8v10l5 3v5H4v-6l4-2V3Z'};
  const GRADES = ['大毕业','小毕业','及格','入门','待提升'];
  const SHORT = {AttackValue:'攻',AttackRate:'攻',DefenceValue:'防',DefenceRate:'防',HPValue:'生',HPRate:'生',SpeedValue:'速',CriticalRate:'暴',CriticalDamageRate:'伤',EffectHitRate:'命',ResistanceRate:'抗'};
  const state = {account:null,panel:'overview',slot:'',enhance:'max',set:'',sort:'score',query:'',grade:'',chart:'radar',speedSet:false};
  const el = (tag,cls,text) => {const n=document.createElement(tag);if(cls)n.className=cls;if(text!=null)n.textContent=text;return n;};
  const button = (label,cls,fn) => {const n=el('button',cls,label);n.type='button';n.addEventListener('click',fn);return n;};
  const image = (src,cls) => {const n=el('img',cls);n.src=src;n.alt='';n.loading='lazy';return n;};
  function svgNode(name,attrs={}){const n=document.createElementNS('http://www.w3.org/2000/svg',name);for(const [key,value] of Object.entries(attrs))n.setAttribute(key,value);return n;}
  function slotIcon(slot){const n=svgNode('svg',{viewBox:'0 0 24 24','aria-hidden':'true'});n.append(svgNode('path',{d:PATHS[slot],fill:'none',stroke:'currentColor','stroke-width':1.8,'stroke-linecap':'round','stroke-linejoin':'round'}));return n;}
  function radar(axes,compact=false){
    const center=compact?105:150,centerX=compact?130:180,radius=compact?70:100;
    const svg=svgNode('svg',{viewBox:compact?'0 0 260 210':'0 0 360 300',role:'img','aria-label':axes.map(a=>`${a.label} ${a.value}`).join('，')});svg.classList.add('eqp-library-radar');
    const point=(i,r)=>[centerX+Math.cos(-Math.PI/2+i*Math.PI/3)*r,center+Math.sin(-Math.PI/2+i*Math.PI/3)*r];
    const grid=svgNode('g',{class:'eqp-library-radar-grid'});
    for(let i=1;i<=5;i++)grid.append(svgNode('circle',{cx:centerX,cy:center,r:radius*i/5}));
    axes.forEach((a,i)=>{const [x,y]=point(i,radius);grid.append(svgNode('line',{x1:centerX,y1:center,x2:x,y2:y}));const [tx,ty]=point(i,compact?94:134),text=svgNode('text',{x:tx,y:ty+4,'text-anchor':'middle'});text.textContent=`${a.label} ${a.value}`;svg.append(text);});
    svg.prepend(grid);svg.append(svgNode('polygon',{points:axes.map((a,i)=>point(i,Math.min(1,a.value/a.target)*radius).join(',')).join(' ')}));return svg;
  }
  function metric(value,label,fn){const n=fn?button('','eqp-library-metric',fn):el('div','eqp-library-metric');n.append(el('strong','',value),el('span','',label));return n;}
  function ruleDetails(){const d=el('details','eqp-library-rules');d.append(el('summary','','评分与统计说明'),el('p','','装备分仅计算副属性：攻防生百分比、命中、抵抗每 1% 计 1 分；暴击率 ×1.5，暴击伤害 ×1.1，速度 ×2。固定攻防生按兔女郎爱莉卡 Lv60 基础属性折成百分比。此分数与商店的副属性评分口径不同。'),el('p','','大毕业 ≥62，小毕业 ≥57，及格 ≥48，入门 ≥40。总览各项只统计 +15 装备；胚子为未满强化且装备分 ≥20 或副速度 ≥4 的装备。16/18/20速统计只看副速度，括号内含所有套装，括号外为速度套。'),el('p','','一速：最高副速度；高速：副速度 ≥16 的件数；输出/肉装：装备分 ≥48 且输出/生存分 ≥30；双效：命中与抵抗合计 ≥30%；半肉：装备分 ≥48 且输出、生存分各 ≥20。六轴参考上限依次为 30、20、80、80、40、80；综合指数为各轴达成率的平均值 ×100。'),el('p','','前五套速度每次选出当前最快的完整六部位组合，再移除这六件继续计算；五套装备互不重复。计入主副速度与速度/复仇套的常驻加成，使用 Lv60 满觉醒兔女郎爱莉卡，无羁绊及战斗触发效果。只统计现有 +15 装备，不模拟强化。'));return d;}
  async function exportImage(data,account){
    const summary=data.library;if(!summary)return;
    const canvas=el('canvas');canvas.width=900;canvas.height=1220;const ctx=canvas.getContext('2d');if(!ctx)throw Error('无法创建图片');
    ctx.fillStyle='#101e28';ctx.fillRect(0,0,900,1220);ctx.fillStyle='#1b2e3c';ctx.fillRect(24,24,852,1172);
    ctx.font='bold 34px sans-serif';const titleWidth=ctx.measureText('装备战力雷达').width;ctx.font='20px sans-serif';const description='（总分100分）',left=(900-titleWidth-ctx.measureText(description).width-8)/2;
    ctx.textAlign='left';ctx.fillStyle='#ecf4fc';ctx.font='bold 34px sans-serif';ctx.fillText('装备战力雷达',left,82);ctx.font='20px sans-serif';ctx.fillStyle='#a8bac7';ctx.fillText(description,left+titleWidth+8,82);
    ctx.textAlign='center';ctx.font='22px sans-serif';ctx.fillText(account,450,122);ctx.font='bold 64px sans-serif';ctx.fillStyle='#fff';ctx.fillText(summary.power.toFixed(1),450,204);ctx.font='20px sans-serif';ctx.fillStyle='#a8bac7';ctx.fillText(`刷新时间：${new Date(summary.updatedAt).toLocaleString()}`,450,246);
    const chart=radar(summary.axes);chart.setAttribute('xmlns','http://www.w3.org/2000/svg');chart.querySelectorAll('text').forEach(n=>{n.setAttribute('fill','#a8bac7');n.setAttribute('font-size','13');});chart.querySelector('g').setAttribute('stroke','#3a4e60');chart.querySelector('g').setAttribute('fill','none');chart.querySelector('polygon').setAttribute('fill','#6465cc');chart.querySelector('polygon').setAttribute('stroke','#7778ff');
    const img=new Image();img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(new XMLSerializer().serializeToString(chart));await img.decode();ctx.drawImage(img,90,270,720,600);
    const rows=[[summary.maxed,'+15'],[summary.qualified,'及格+'],[summary.small,'小毕业+'],[summary.large,'大毕业'],[summary.embryos,'装备胚子'],...summary.speedCounts.map(v=>[`${v.speedSet}(${v.all})`,`${v.threshold}速+`])];
    rows.forEach(([value,label],i)=>{const x=135+i%4*210,y=885+Math.floor(i/4)*100;ctx.fillStyle='#fff';ctx.font='bold 32px sans-serif';ctx.fillText(String(value),x,y);ctx.fillStyle='#a8bac7';ctx.font='20px sans-serif';ctx.fillText(label,x,y+31);});
    const builds=state.speedSet?summary.speedSetBuilds:summary.speedBuilds;ctx.font='20px sans-serif';ctx.fillText(state.speedSet?'速度套 · 前五套':'所有套装 · 前五套',450,1088);for(let i=0;i<5;i++){ctx.fillStyle='#fff';ctx.font='bold 30px sans-serif';ctx.fillText(String(builds[i]?.speed??'—'),110+i*170,1137);}ctx.fillStyle='#a8bac7';ctx.font='17px sans-serif';ctx.fillText(summary.reference,450,1178);
    const uri=canvas.toDataURL('image/png'),filename=`LucimaTools-装备库-${new Date(summary.updatedAt).toISOString().slice(0,10)}.png`;
    if(typeof runtimePlatform!=='undefined'&&runtimePlatform==='android')return saveEncyclopediaImageAndroid(filename,uri.split(',')[1]);
    const a=el('a');a.href=uri;a.download=filename;a.click();return {ok:true,path:filename};
  }
  function details(e,data,root){
    const dialog=el('dialog','eqp-dialog eqp-library-detail');dialog.setAttribute('aria-label','装备详情');
    const close=button('关闭','',()=>dialog.close());dialog.append(el('h3','',`${e.name||e.staticID} +${e.enhance||0}`));
    if(e.img)dialog.append(image(e.img,'eqp-library-detail-art'));
    const meta=el('p','eqp-library-detail-meta');if(e.setIcon){const set=image(e.setIcon,'');set.alt=e.setCN||'套装';set.title=e.setCN||'套装';meta.append(set);}meta.append(el('span','',`${e.slotCN||NAMES[e.slot]||''} · Lv${e.level??'—'} · ${e.tierName||''}`));dialog.append(meta);
    dialog.append(el('strong','eqp-library-detail-score',`装备分 ${Number(e.quality?.score||0).toFixed(1)} · ${e.quality?.grade||'待提升'}`));
    dialog.append(el('p','',`主属性：${e.mainProp?.label||'—'} ${e.mainProp?.text||''}`));
    const props=el('dl');for(const p of e.subProps||[]){props.append(el('dt','',p.label),el('dd','',p.text));}dialog.append(props,el('p','',`${e.locked?'已锁定':'未锁定'} · ${e.role?`穿戴中：${e.roleName||'其他角色'}`:'未穿戴'}`),close);root.append(dialog);
    const outside=event=>{const rect=dialog.getBoundingClientRect();return event.target===dialog&&(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom);};
    let outsideStart=false;dialog.addEventListener('pointerdown',event=>{outsideStart=outside(event);});dialog.addEventListener('click',event=>{if(outsideStart&&outside(event))dialog.close();});
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});if(dialog.showModal)dialog.showModal();else dialog.setAttribute('open','');close.focus();
  }
  function gearCard(e,data,root){
    const card=button('','eqp-library-card',()=>details(e,data,root));card.setAttribute('aria-label',`${e.setCN||''}${e.slotCN||NAMES[e.slot]||''}，装备分 ${e.quality?.score??0}，查看装备详情`);
    const top=el('div','eqp-library-card-top'),art=el('div','eqp-library-art');if(e.img)art.append(image(e.img,''));else art.append(slotIcon(e.slot));
    art.append(el('span','eqp-library-level',e.level??'—'),el('span','eqp-library-enhance',`+${e.enhance||0}`));
    const owner=(data.roles||[]).find(r=>r.id===e.role);
    const props=el('div','eqp-library-props');props.append(el('strong','eqp-library-main',`${SHORT[e.mainProp?.type]||e.mainProp?.label||'—'} ${e.mainProp?.text||''}`));
    for(const p of e.subProps||[])props.append(el('span','',`${SHORT[p.type]||p.label} ${p.text}`));top.append(art,props);
    const meta=el('span','eqp-library-item-meta');if(owner?.avatar){const portrait=image(owner.avatar,'eqp-library-owner-icon');portrait.alt=owner.name||e.roleName||'穿戴角色';portrait.title=portrait.alt;meta.append(portrait);}
    if(e.setIcon){const set=image(e.setIcon,'eqp-library-set-icon');set.alt=e.setCN||'套装';set.title=e.setCN||'套装';meta.append(set);}meta.append(el('span','eqp-library-item-slot',NAMES[e.slot]||e.slotCN||'未知部位'));
    card.append(top,meta,el('span','eqp-library-card-score',`装备分：${Number(e.quality?.score||0).toFixed(1)} ›`));
    card.dataset.equipId=e.id;card.dataset.grade=e.quality?.grade||'待提升';return card;
  }
  function render({pane,data,account,onRefresh}){
    if(state.account!==account){Object.assign(state,{account,panel:'overview',slot:'',enhance:'max',set:'',sort:'score',query:'',grade:'',chart:'radar',speedSet:false});}
    const root=el('div','eqp-library'),nav=el('div','eqp-library-nav'),body=el('div','eqp-library-body');root.append(nav,body);pane.append(root);
    function navigate(panel){state.panel=panel;draw();}
    function drill({grade='',enhance='max'}={}){Object.assign(state,{panel:'list',grade,enhance,slot:'',set:'',query:''});draw();}
    function draw(){
      const focus=document.activeElement,key=focus?.dataset.libraryFocus,start=focus?.selectionStart;nav.replaceChildren();body.replaceChildren();
      for(const [panel,label] of [['overview','战力'],['list','清单']]){const b=button(label,panel===state.panel?'active':'',()=>navigate(panel));b.setAttribute('aria-label',panel==='overview'?'战力总览':'装备清单');b.setAttribute('aria-pressed',String(panel===state.panel));nav.append(b);}
      if(state.panel==='overview')drawOverview();else drawList();
      if(key){const target=[...root.querySelectorAll('[data-library-focus]')].find(n=>n.dataset.libraryFocus===key);target?.focus({preventScroll:true});if(typeof start==='number'&&target?.setSelectionRange)target.setSelectionRange(start,start);}
    }
    function drawOverview(){
      const s=data.library;if(!s){body.append(el('p','eqp-empty','请刷新账号以读取装备库统计'));return;}
      const card=el('section','eqp-library-overview'),head=el('div','eqp-library-title'),tools=el('div','eqp-library-tools'),heading=el('h3','','装备战力雷达');heading.append(el('small','eqp-library-total','（总分100分）'));head.append(heading);
      const refresh=button('↻','',onRefresh);refresh.setAttribute('aria-label','刷新装备库');
      const save=button('⇩','',async()=>{save.disabled=true;try{const r=await exportImage(data,account);if(!r?.ok)throw Error(r?.detail||'保存失败');showMessageToast(`装备库图片已保存：${r.path}`,'ok');}catch(error){showMessageToast(`保存失败：${error.message}`,'err');}finally{save.disabled=false;}});save.setAttribute('aria-label','保存装备战力图片');
      const toggle=button(state.chart==='radar'?'▥':'◇','',()=>{state.chart=state.chart==='radar'?'bars':'radar';draw();});toggle.setAttribute('aria-label','切换雷达与条形图');tools.append(refresh,save,toggle);head.append(tools);card.append(head);
      const visual=el('div','eqp-library-visual'),score=el('div','eqp-library-score-block');score.append(el('strong','eqp-library-power',s.power.toFixed(1)),el('p','eqp-library-updated',`刷新时间：${new Date(s.updatedAt).toLocaleString()}`));visual.append(score);
      if(state.chart==='radar')visual.append(radar(s.axes,true));else{const bars=el('div','eqp-library-bars');for(const axis of s.axes){const row=el('div');row.append(el('span','',`${axis.label} ${axis.value}`));const meter=el('progress');meter.max=axis.target;meter.value=axis.value;meter.setAttribute('aria-label',`${axis.label} ${axis.value}`);row.append(meter);bars.append(row);}visual.append(bars);}card.append(visual);
      const metrics=el('div','eqp-library-metrics');for(const [value,label,filter] of [[s.maxed,'+15',{}],[s.qualified,'及格+', {grade:'qualified'}],[s.small,'小毕业+',{grade:'small'}],[s.large,'大毕业',{grade:'大毕业'}],[s.embryos,'装备胚子',{enhance:'embryo'}]])metrics.append(metric(value,label,()=>drill(filter)));
      for(const row of s.speedCounts)metrics.append(metric(`${row.speedSet}(${row.all})`,`${row.threshold}速+`));card.append(metrics);
      const speedHead=el('div','eqp-library-speed-head');speedHead.append(el('span','','前五套速度'));const mode=button(state.speedSet?'速度套（至少4件）':'所有套装','',()=>{state.speedSet=!state.speedSet;draw();});mode.setAttribute('aria-label','切换前五套速度的套装范围');speedHead.append(mode);card.append(speedHead);
      const speeds=el('div','eqp-library-speeds'),builds=state.speedSet?s.speedSetBuilds:s.speedBuilds;for(let i=0;i<5;i++)speeds.append(metric(builds[i]?.speed??'—',['一速','二速','三速','四速','五速'][i]));card.append(speeds,el('p','eqp-library-reference',`${s.reference} · 仅 +15`));
      const go=button(`查看装备库 · ${s.total} 件`,'eqp-library-open',()=>drill());card.append(go);body.append(card,ruleDetails());
    }
    function select(label,value,options,key,change){
      const wrap=el('div');wrap.innerHTML=dropdownHTML('eqp-library-dropdown',options.map(([val,text,src])=>({val,label:`${src?`<img class="eqp-library-option-icon" src="${filterEscape(src)}" alt="">`:''}<span>${filterEscape(text)}</span>`})),value,label);
      const control=wrap.firstElementChild,trigger=control.querySelector('.dd-btn'),menu=control.querySelector('.dd-menu');trigger.setAttribute('aria-label',label);trigger.setAttribute('aria-haspopup','listbox');trigger.dataset.libraryFocus=key;menu.setAttribute('role','listbox');menu.setAttribute('aria-label',label);
      for(const opt of menu.querySelectorAll('.dd-opt')){opt.setAttribute('role','option');opt.setAttribute('aria-selected',String(opt.dataset.val===value));opt.tabIndex=-1;opt.dataset.libraryFocus=key;}
      bindDropdown(control,v=>{change(v);draw();});
      control.addEventListener('keydown',event=>{
        const open=control.classList.contains('open');if(event.key==='Escape'||event.key==='Tab'){if(open)trigger.click();if(event.key==='Escape'){event.preventDefault();trigger.focus();}return;}
        if(!['ArrowDown','ArrowUp','Home','End','Enter',' '].includes(event.key))return;
        if((event.key==='Enter'||event.key===' ')&&document.activeElement!==trigger){event.preventDefault();document.activeElement.click();return;}
        if(event.key==='Enter'||event.key===' ')return;
        event.preventDefault();if(!open)trigger.click();const choices=[...menu.querySelectorAll('.dd-opt')],current=choices.indexOf(document.activeElement),selected=choices.findIndex(n=>n.dataset.val===value);
        const index=event.key==='Home'?0:event.key==='End'?choices.length-1:current<0?Math.max(0,selected):Math.max(0,Math.min(choices.length-1,current+(event.key==='ArrowUp'?-1:1)));choices[index]?.focus({preventScroll:true});if(choices[index])menu.scrollTop=choices[index].offsetTop-menu.clientHeight/2;
      });return control;
    }
    function drawList(){
      const slots=el('div','eqp-library-slots');slots.setAttribute('aria-label','按装备部位筛选');
      const all=button('全部',state.slot===''?'active':'',()=>{state.slot='';draw();});all.setAttribute('aria-pressed',String(!state.slot));slots.append(all);
      for(const slot of SLOTS){const b=button('',state.slot===slot?'active':'',()=>{state.slot=slot;draw();});b.setAttribute('aria-label',NAMES[slot]);b.title=NAMES[slot];b.setAttribute('aria-pressed',String(state.slot===slot));b.append(slotIcon(slot));slots.append(b);}body.append(slots);
      const toolbar=el('div','eqp-library-filters');toolbar.append(
        select('装备库排序',state.sort,[['score','排序：装备分'],['speed','排序：副速度'],['level','排序：等级'],['enhance','排序：强化']],'sort',v=>state.sort=v),
        select('强化筛选',state.enhance,[['max','强化：+15'],['all','强化：全部'],['unfinished','强化：未满'],['embryo','强化：胚子']],'enhance',v=>state.enhance=v),
        select('套装筛选',state.set,[['','套装：全部'],...(data.sets||[]).map(s=>[s.id,s.name,s.icon])],'set',v=>state.set=v));body.append(toolbar);
      const search=el('input');search.type='search';search.placeholder='搜索装备、套装或穿戴角色';search.setAttribute('aria-label','搜索装备库');search.dataset.libraryFocus='query';search.value=state.query;search.addEventListener('input',()=>{state.query=search.value;draw();});body.append(search);
      let rows=(data.equips||[]).filter(e=>(!state.slot||e.slot===state.slot)&&(!state.set||e.set===state.set)&&(state.enhance==='all'||state.enhance==='max'&&e.enhance>=15||state.enhance==='unfinished'&&e.enhance<15||state.enhance==='embryo'&&e.enhance<15&&(e.quality?.score>=20||e.quality?.speed>=4)));
      if(state.query.trim()){const q=state.query.trim().toLocaleLowerCase();rows=rows.filter(e=>[e.name,e.staticID,e.setCN,e.slotCN,e.roleName].some(v=>String(v||'').toLocaleLowerCase().includes(q)));}
      if(state.grade)rows=rows.filter(e=>state.grade==='qualified'?e.quality?.score>=48:state.grade==='small'?e.quality?.score>=57:e.quality?.grade===state.grade);
      const value=e=>state.sort==='score'?e.quality?.score||0:state.sort==='speed'?e.quality?.speed||0:Number(e[state.sort]||0);rows.sort((a,b)=>value(b)-value(a)||String(a.id).localeCompare(String(b.id)));
      const caption=el('div','eqp-library-caption');caption.append(el('span','',`共 ${rows.length} 件${state.enhance==='max'?'+15':''}装备 · ${state.sort==='score'?'装备分':state.sort==='speed'?'副速度':state.sort==='level'?'等级':'强化'}从高到低`));if(state.grade)caption.append(button(`${state.grade==='qualified'?'及格+':state.grade==='small'?'小毕业+':state.grade} ×`,'',()=>{state.grade='';draw();}));body.append(caption);
      if(!rows.length){body.append(el('div','eqp-empty-state','暂无符合条件的装备'),button('重置筛选','',()=>{Object.assign(state,{slot:'',set:'',enhance:'all',grade:'',query:''});draw();}));return;}
      const groups=state.sort==='score'?GRADES:['全部'];for(const grade of groups){const items=grade==='全部'?rows:rows.filter(e=>(e.quality?.grade||'待提升')===grade);if(!items.length)continue;const section=el('section','eqp-library-group');section.append(el('h4','',`${grade} · ${items.length}件`));const grid=el('div','eqp-library-grid');items.forEach(e=>grid.append(gearCard(e,data,root)));section.append(grid);body.append(section);}body.append(ruleDetails());
    }
    draw();
  }
  window.EquipmentLibrary={render};
})();
