'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const valid = v => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v));
  const fmt = (v, digits=0) => valid(v) ? Number(v).toLocaleString('ko-KR', {minimumFractionDigits:digits,maximumFractionDigits:digits}) : '—';
  const signed = v => valid(v) ? `${Number(v)>0?'+':''}${fmt(v,1)}` : '—';
  const notice = message => { $('notice').textContent=message; $('notice').hidden=false; };
  const colors=['#155eef','#087f8c','#8455cf','#e89524','#de6869','#58a879','#7e94ae'];
  let data;

  function chart(target, labels, values, bars=false) {
    if (!values.some(valid)) { $(target).innerHTML='<p class="empty">표시할 수치가 없습니다.</p>'; return; }
    const w=730,h=290,l=65,r=38,t=20,b=48,max=Math.max(...values.filter(valid).map(Number),1)*1.12;
    const x=i=>l+(w-l-r)*(bars ? (i+.5)/labels.length : labels.length===1 ? .5 : i/(labels.length-1));
    const y=v=>h-b-(h-t-b)*Number(v)/max;
    let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${bars?'완결 연도별':'분기별'} 월평균 보건지출 그래프">`;
    for(let i=0;i<=4;i++){const v=max*i/4,yy=y(v);svg+=`<line class="axis" x1="${l}" y1="${yy}" x2="${w-r}" y2="${yy}"/><text x="${l-8}" y="${yy+4}" text-anchor="end">${fmt(v/10000,1)}만</text>`;}
    const step=Math.max(1,Math.ceil(labels.length/7));
    labels.forEach((label,i)=>{if(i%step===0||i===labels.length-1)svg+=`<text x="${x(i)}" y="${h-17}" text-anchor="middle">${esc(label)}</text>`;});
    if(bars){
      const bw=Math.min(48,(w-l-r)/Math.max(labels.length,1)*.65);
      values.forEach((v,i)=>{if(valid(v))svg+=`<rect x="${x(i)-bw/2}" y="${y(v)}" width="${bw}" height="${h-b-y(v)}" rx="3" fill="#155eef"><title>${esc(labels[i])}: ${fmt(v)}원</title></rect>`;});
    }else{
      let path='',started=false;
      values.forEach((v,i)=>{if(!valid(v)){started=false;return;}path+=`${started?'L':'M'}${x(i)},${y(v)} `;started=true;});
      svg+=`<path class="line" d="${path}"/>`;
      values.forEach((v,i)=>{if(valid(v))svg+=`<circle cx="${x(i)}" cy="${y(v)}" r="3.2"><title>${esc(labels[i])}: ${fmt(v)}원</title></circle>`;});
    }
    $(target).innerHTML=svg+'</svg>';
  }

  function renderStats(){
    const q=$('search').value.toLocaleLowerCase('ko-KR');
    const rows=data.metrics.filter(r=>r.label.toLocaleLowerCase('ko-KR').includes(q)).sort((a,b)=>Number(b.health_related)-Number(a.health_related)||a.label.localeCompare(b.label,'ko'));
    $('count').textContent=`${fmt(rows.length)}개 시계열 · 각 시계열의 마지막 공표 분기 기준`;
    $('metrics').innerHTML=rows.slice(0,300).map(r=>`<tr><td>${esc(r.label)}</td><td>${esc(r.unit)}</td><td>${fmt(r.n)}</td><td>${fmt(r.latest_value)}</td><td>${signed(r.yoy_pct)}</td><td>${fmt(r.mean)}</td><td>${fmt(r.median)}</td><td>${fmt(r.min)}</td><td>${fmt(r.max)}</td><td>${fmt(r.stddev)}</td><td>${fmt(r.cv_pct,1)}</td><td title="${esc(r.cagr_start)}–${esc(r.cagr_end)}">${signed(r.cagr_pct)}</td></tr>`).join('');
  }

  function render(){
    const group=$('group').value,period=$('period').value;
    const m=data.health_metrics.find(r=>r.group_id===group&&r.period===period);
    if(!m){notice('선택한 분기·분류의 보건 합계가 없습니다. 다른 조합을 선택해 주세요.');return;}
    $('notice').hidden=true;
    const summary=data.metrics.find(r=>r.group_id===group&&r.category==='보건 전체');
    $('kpis').innerHTML=[['월평균 보건지출',`${fmt(m.health_won)}원`,`${period} · 가구당`],['전년 동분기 대비',`${signed(m.yoy_pct)}%`,'같은 분기와 비교'],['소비지출 중 보건 비중',`${fmt(m.share_consumption_pct,2)}%`,'보건지출 ÷ 소비지출'],['월평균 × 12 환산',`${fmt(m.annualized_won)}원`,'연간 실측 총액과 다름']].map(([title,v,note])=>`<article class="card"><span class="label">${title}</span><div class="value">${v}</div><span class="label">${note}</span></article>`).join('');
    const year=Number(period.slice(0,4)),quarter=Number(period.slice(-1));
    const prior=data.health_metrics.find(r=>r.group_id===group&&r.period===`${year-1}Q${quarter}`);
    const shareDiff=valid(m.share_consumption_pct)&&valid(prior?.share_consumption_pct)?m.share_consumption_pct-prior.share_consumption_pct:null;
    const driver=m.components.filter(c=>valid(c.contribution_yoy_pp)&&c.contribution_yoy_pp>0).sort((a,b)=>b.contribution_yoy_pp-a.contribution_yoy_pp)[0];
    const change=valid(m.yoy_pct)?(m.yoy_pct===0?'보건지출은 전년 동분기와 같습니다.':`보건지출은 전년 동분기보다 ${fmt(Math.abs(m.yoy_pct),1)}% ${m.yoy_pct>0?'증가':'감소'}했습니다.`):'전년 동분기 관측값이 없어 증가율을 계산하지 않았습니다.';
    $('insights').innerHTML=[['같은 분기 대비',change],['소비지출에서 차지하는 몫',valid(shareDiff)?`지출비중은 ${fmt(m.share_consumption_pct,2)}%로 전년보다 ${signed(shareDiff)}%p 변했습니다.`:'같은 분기의 소비지출 관측값이 필요합니다.'],['증가 기여도가 큰 항목',driver?`${driver.category}의 기여도는 ${signed(driver.contribution_yoy_pp)}%p입니다. 금액 변화를 분해한 결과입니다.`:'양의 기여도를 확인할 수 있는 세부 항목이 없습니다.']].map(([title,text])=>`<div><strong>${esc(title)}</strong><p>${esc(text)}</p></div>`).join('');
    const selected=data.series.find(s=>s.group_id===group&&s.category===$('item').value);
    const points=(selected?.points||[]).filter(p=>p.period<=period);
    chart('trend',points.map(p=>p.period),points.map(p=>p.won));
    $('composition').innerHTML=m.components.map((c,i)=>`<div class="barrow"><span>${esc(c.category)}</span><div class="track"><div class="fill" style="width:${Math.max(0,Math.min(100,c.share_health_pct||0))}%;background:${colors[i%colors.length]}"></div></div><span>${fmt(c.share_health_pct,1)}%</span></div>`).join('');
    $('components').innerHTML=m.components.map(c=>`<tr><td>${esc(c.category)}</td><td>${fmt(c.won)}</td><td>${fmt(c.share_health_pct,1)}</td><td>${signed(c.yoy_pct)}</td><td>${signed(c.contribution_yoy_pp)}</td></tr>`).join('');
    const factor={'원':1,'천원':1000,'만원':10000}[summary?.unit];
    const annual=Object.entries(summary?.annual_average||{}).filter(([y])=>Number(y)<year||(quarter===4&&Number(y)===year));
    chart('annualChart',annual.map(([y])=>y),annual.map(([,v])=>factor?v*factor:null),true);
    $('annualNote').textContent=data.metadata.annual_method;
    const comparison=data.health_metrics.filter(r=>r.period===period).sort((a,b)=>Number(b.is_overall)-Number(a.is_overall)||a.group.localeCompare(b.group,'ko'));
    $('comparison').innerHTML=comparison.map(r=>`<tr><td>${esc(r.group)}</td><td>${fmt(r.health_won)}</td><td>${fmt(r.share_consumption_pct,2)}</td><td>${fmt(r.share_income_pct,2)}</td><td>${fmt(r.per_member_won)}</td><td>${signed(r.yoy_pct)}</td></tr>`).join('');
  }

  async function start(){
    try{
      const response=await fetch('data.json',{cache:'no-cache'});
      if(!response.ok)throw new Error(`HTTP ${response.status}`);
      data=await response.json();
      if(!data.primary||!Array.isArray(data.series)||!data.health_metrics?.length)throw new Error('수집 결과 형식 확인 필요');
      const m=data.metadata;
      $('state').textContent=m.verified_live_api?'KOSIS API 수집 확인':'입력파일 재계산 · API 미확인';
      $('coverage').textContent=`${m.first_period}–${m.latest_period} · ${fmt(m.period_count)}개 분기 · ${fmt(m.observation_count)}개 관측값`;
      $('retrieved').textContent=`자료 조회: ${new Date(m.retrieved_at_utc).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})} (한국시간)`;
      const groups=[...new Map(data.series.filter(s=>s.category==='보건 전체').map(s=>[s.group_id,s])).values()].sort((a,b)=>Number(b.is_overall)-Number(a.is_overall)||a.group.localeCompare(b.group,'ko'));
      $('group').innerHTML=groups.map(g=>`<option value="${esc(g.group_id)}">${esc(g.group)}</option>`).join('');
      $('group').value=data.primary.group_id;
      const periods=[...new Set(data.health_metrics.map(r=>r.period))].sort().reverse();
      $('period').innerHTML=periods.map(p=>`<option>${esc(p)}</option>`).join('');
      const items=[...new Set(data.series.filter(s=>s.category).map(s=>s.category))];
      $('item').innerHTML=items.map(c=>`<option>${esc(c)}</option>`).join('');$('item').value='보건 전체';
      $('app').hidden=false;
      ['group','period','item'].forEach(id=>$(id).addEventListener('change',render));
      $('search').addEventListener('input',renderStats);
      render();renderStats();
    }catch(error){
      $('state').textContent='데이터 수집 대기';
      $('coverage').textContent='공식 원자료 수집과 확인이 완료되면 수치가 표시됩니다.';
      notice(`데이터를 불러오지 못했습니다 (${error.message}). 저장소 Actions의 수집·배포 실행 결과를 확인해 주세요.`);
    }
  }
  start();
})();
