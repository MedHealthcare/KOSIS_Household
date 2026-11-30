(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.HouseholdAnalysis = factory();
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';
  const valid = v => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v));
  const norm = v => String(v || '').replace(/\s/g, '');
  const fmt = (v, digits = 0) => valid(v) ? Number(v).toLocaleString('ko-KR', {minimumFractionDigits: digits, maximumFractionDigits: digits}) : '—';
  const pct = (a, b) => valid(a) && valid(b) && Number(b) !== 0 ? (Number(a) / Number(b) - 1) * 100 : null;
  const same = (a, b) => String(a) === String(b);
  const dimension = (s, level) => s?.dimensions?.find(d => Number(d.level) === level);
  const moneyFactor = unit => ({'원': 1, '천원': 1000, '만원': 10000}[unit]);

  function analyze(data, groupId, period) {
    const all = data.health_metrics || [];
    const m = all.find(r => r.group_id === groupId && r.period === period);
    if (!m) return null;
    const year = Number(period.slice(0, 4)), quarter = Number(period.slice(-1));
    const previous = all.find(r => r.group_id === groupId && r.period === `${year - 1}Q${quarter}`);
    const summary = (data.metrics || []).find(s => s.group_id === groupId && s.category === '보건 전체');
    const groups = (data.series || []).filter(s => s.category === '보건 전체');
    const selected = groups.find(s => s.group_id === groupId);
    const band = dimension(selected, 1), household = dimension(selected, 0);
    const change = {amount: m.health_won, previous: previous?.health_won,
      delta: valid(m.health_won) && valid(previous?.health_won) ? Number(m.health_won) - Number(previous.health_won) : null,
      pct: pct(m.health_won, previous?.health_won)};
    const factor = moneyFactor(summary?.unit);
    const annual = Object.entries(summary?.annual_average || {}).filter(([y, v]) =>
      valid(v) && (Number(y) < year || (Number(y) === year && quarter === 4)))
      .map(([y, v]) => ({year: Number(y), amount: factor ? Number(v) * factor : null})).sort((a, b) => a.year - b.year);
    let trend = null;
    if (annual.length >= 2 && annual.every(a => valid(a.amount))) {
      const first = annual[0], last = annual.at(-1);
      trend = {first, last, pct: pct(last.amount, first.amount),
        cagr: first.amount > 0 && last.amount >= 0 ? ((last.amount / first.amount) ** (1 / (last.year - first.year)) - 1) * 100 : null};
    }
    const burden = {share: m.share_consumption_pct, previous: previous?.share_consumption_pct,
      difference: valid(m.share_consumption_pct) && valid(previous?.share_consumption_pct) ? Number(m.share_consumption_pct) - Number(previous.share_consumption_pct) : null};
    const components = m.components || [];
    const complete = components.length === 7 && components.every(c => valid(c.won) && valid(c.share_health_pct));
    const top = complete ? [...components].sort((a, b) => Number(b.won) - Number(a.won)).slice(0, 2) : [];
    const drivers = components.filter(c => valid(c.contribution_yoy_pp));
    let driver = null, direction = 'flat';
    if (valid(change.pct) && change.pct > 0) {
      direction = 'increase'; driver = drivers.filter(c => c.contribution_yoy_pp > 0).sort((a, b) => b.contribution_yoy_pp - a.contribution_yoy_pp)[0] || null;
    } else if (valid(change.pct) && change.pct < 0) {
      direction = 'decrease'; driver = drivers.filter(c => c.contribution_yoy_pp < 0).sort((a, b) => a.contribution_yoy_pp - b.contribution_yoy_pp)[0] || null;
    }
    const composition = {top, share: top.length === 2 ? Number(top[0].share_health_pct) + Number(top[1].share_health_pct) : null, driver, direction};

    function pointFor(s) { return all.find(r => r.group_id === s?.group_id && r.period === period); }
    const sameBand = band ? groups.filter(s => same(dimension(s, 1)?.code, band.code)) : [];
    const worker = pointFor(sameBand.find(s => norm(dimension(s, 0)?.name) === '근로자가구'));
    const nonworker = pointFor(sameBand.find(s => norm(dimension(s, 0)?.name) === '근로자외가구'));
    const households = valid(worker?.share_consumption_pct) && valid(nonworker?.share_consumption_pct) ? {
      worker: Number(worker.share_consumption_pct), nonworker: Number(nonworker.share_consumption_pct),
      difference: Number(nonworker.share_consumption_pct) - Number(worker.share_consumption_pct), band: band?.name} : null;

    // Q1..Q5 are the ordered spending bands in this source table; Q0 is total.
    const spendingGroups = household ? groups.filter(s => same(dimension(s, 0)?.code, household.code) && /^Q[1-9]\d*$/.test(dimension(s, 1)?.code || ''))
      .sort((a, b) => Number(dimension(a, 1).code.slice(1)) - Number(dimension(b, 1).code.slice(1))) : [];
    let consumption = null;
    if (spendingGroups.length >= 2) {
      const lowSeries = spendingGroups[0], highSeries = spendingGroups.at(-1);
      const low = pointFor(lowSeries), high = pointFor(highSeries);
      if (valid(low?.health_won) && valid(high?.health_won)) consumption = {
        low: {name: dimension(lowSeries, 1).name, amount: Number(low.health_won)},
        high: {name: dimension(highSeries, 1).name, amount: Number(high.health_won)}, household: household.name,
        ratio: Number(low.health_won) > 0 ? Number(high.health_won) / Number(low.health_won) : null};
    }
    return {groupId, group: m.group, period, year, quarter, change, trend, burden, composition, households, consumption};
  }

  function describe(a) {
    if (!a) return [];
    const {change: c, trend: t, burden: b, composition: p, households: h, consumption: s} = a;
    const signed = (v, digits = 1) => valid(v) ? `${Number(v) > 0 ? '+' : ''}${fmt(v, digits)}` : '—';
    const moved = (v, up, down) => Number(v) > 0 ? up : Number(v) < 0 ? down : '같습니다';
    const changeBody = valid(c.delta) ? (c.delta === 0 ? `월평균 ${fmt(c.amount)}원으로 전년 동분기와 같습니다.` :
      `월평균 ${fmt(c.amount)}원으로 전년 같은 분기보다 ${fmt(Math.abs(c.delta))}원 ${c.delta > 0 ? '늘었습니다' : '줄었습니다'}.`) :
      `월평균 ${fmt(c.amount)}원입니다. 전년 동분기 금액이 없어 증감액을 비교하지 않았습니다.`;
    let trendBody = '선택 분기까지 완결된 연도 두 개가 있어야 장기 증가율을 계산할 수 있습니다.';
    if (t) trendBody = `${t.first.year}년 ${fmt(t.first.amount)}원에서 ${t.last.year}년 ${fmt(t.last.amount)}원으로 변했습니다.` +
      (valid(t.cagr) ? ` 연평균 증가율은 ${signed(t.cagr, 2)}%입니다.` : ' 시작 금액이 0이어서 연평균 증가율은 계산하지 않았습니다.');
    let burdenBody = valid(b.share) ? `소비지출 100원 중 약 ${fmt(b.share, 2)}원이 보건지출입니다.` : '같은 분기의 소비지출 금액이 없어 비중을 계산하지 않았습니다.';
    if (valid(b.difference)) burdenBody += b.difference === 0 ? ' 비중은 전년 동분기와 같습니다.' : ` 전년 동분기보다 ${fmt(Math.abs(b.difference), 2)}%p ${moved(b.difference, '높아졌습니다', '낮아졌습니다')}.`;
    let compositionBody = p.top.length === 2 ? `${p.top[0].category}(${fmt(p.top[0].share_health_pct, 1)}%)와 ${p.top[1].category}(${fmt(p.top[1].share_health_pct, 1)}%)가 보건지출에서 가장 큰 두 항목입니다.` : '세부 항목 일부가 없어 전체 구성비 순위를 비교하지 않았습니다.';
    if (p.driver) compositionBody += ` 전년 대비 ${p.direction === 'increase' ? '증가' : '감소'} 기여도가 가장 큰 항목은 ${p.driver.category}(${signed(p.driver.contribution_yoy_pp, 2)}%p)입니다.`;
    let householdBody = '같은 소비구간의 근로자가구와 근로자외가구 자료가 모두 있어야 비교할 수 있습니다.';
    if (h) householdBody = `같은 소비구간(${h.band})에서 보건지출 비중은 근로자가구 ${fmt(h.worker, 2)}%, 근로자외가구 ${fmt(h.nonworker, 2)}%입니다.` +
      (h.difference === 0 ? ' 두 비중은 같습니다.' : ` ${h.difference > 0 ? '근로자외가구' : '근로자가구'}가 ${fmt(Math.abs(h.difference), 2)}%p 높습니다.`);
    const spendingBody = s ? `${s.household}의 월평균 보건지출은 ${s.low.name} 구간 ${fmt(s.low.amount)}원, ${s.high.name} 구간 ${fmt(s.high.amount)}원입니다.` :
      '선택한 가구유형의 최저·최고 소비구간 관측값이 모두 있어야 비교할 수 있습니다.';
    return [
      {id: 'change', title: '최근 지출 변화', value: valid(c.pct) ? `${signed(c.pct)}%` : valid(c.previous) && Number(c.previous) === 0 ? '증감률 계산 불가' : '비교자료 부족', body: changeBody, note: '전년 동분기 대비 · 분기별 계절성을 고려한 비교'},
      {id: 'trend', title: '장기 지출 추이', value: valid(t?.pct) ? `${signed(t.pct)}%` : t ? '증가율 계산 불가' : '비교자료 부족', body: trendBody, note: t ? `${t.first.year}–${t.last.year} 완결 연도 비교 · 분기 단순평균 · 물가조정 전 명목값` : '연간 자료와 미완결 연도 자료를 구분합니다.'},
      {id: 'burden', title: '소비지출에서 차지하는 비중', value: valid(b.share) ? `${fmt(b.share, 2)}%` : '자료 없음', body: burdenBody, note: '보건지출 ÷ 전체 소비지출 × 100으로 계산한 지출 구성비'},
      {id: 'composition', title: '큰 지출 항목과 변화 기여', value: valid(p.share) ? `${fmt(p.share, 1)}%` : '자료 부족', body: compositionBody, note: '큰 두 항목의 합산 비중 · 증가·감소 기여도는 금액 변화의 분해입니다.'},
      {id: 'households', title: '가구유형별 지출 비중 차이', value: h ? `${fmt(Math.abs(h.difference), 2)}%p` : '비교자료 부족', body: householdBody, note: '같은 소비구간끼리 비교 · 가구규모·연령 등 구성 차이를 통제하지 않았습니다.'},
      {id: 'consumption', title: '소비구간별 보건지출 차이', value: valid(s?.ratio) ? `${fmt(s.ratio, 1)}배` : s ? '배율 계산 불가' : '비교자료 부족', body: spendingBody, note: '최고·최저 소비구간 금액의 비율 · 소비구간은 소득분위가 아닙니다.'}
    ];
  }
  return {analyze, describe};
});
