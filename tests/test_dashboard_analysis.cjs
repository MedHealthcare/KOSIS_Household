'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {analyze, describe} = require('../docs/analysis.js');

function fixture() {
  const series = [];
  const health_metrics = [];
  for (const [code, household] of [['T110', '전체가구'], ['T120', '근로자가구'], ['T150', '근로자외가구']]) {
    for (const [band, name] of [['Q0', '전체 평균'], ['Q1', '100만원 미만'], ['Q5', '400만원이상']]) {
      const group_id = `1:${band}|0:${code}`;
      const dimensions = [{level: 1, code: band, name}, {level: 0, code, name: household}];
      series.push({category: '보건 전체', group_id, dimensions});
      const amount = band === 'Q1' ? 20 : band === 'Q5' ? (code === 'T120' ? 100 : 200) : 120;
      const share = band === 'Q1' ? (code === 'T150' ? 10 : 6) : code === 'T150' ? 9.4 : 7.1;
      for (const period of ['2025Q3', '2026Q3']) {
        const current = period === '2026Q3';
        const observation = current ? amount : amount / 1.2;
        health_metrics.push({period, group_id, group: `${name} / ${household}`,
          health_won: observation,
          share_consumption_pct: current ? share : share - 1,
          components: [
            {category: '외래의료서비스', won: observation*.4, share_health_pct: 40, contribution_yoy_pp: 5},
            {category: '입원서비스', won: observation*.25, share_health_pct: 25, contribution_yoy_pp: 20},
            ...['의약품', '의료용 소모품', '보건의료용품·기구', '치과서비스', '기타의료서비스'].map(category => ({category, won: observation*.07, share_health_pct: 7, contribution_yoy_pp: -1}))
          ]});
      }
    }
  }
  const metrics = series.map(s => ({...s, unit: '원', annual_average: {'2019': 100, '2025': 200, '2026': 99999}}));
  return {series, health_metrics, metrics};
}

test('annual comparison excludes the incomplete selected year', () => {
  const a = analyze(fixture(), '1:Q0|0:T110', '2026Q3');
  assert.equal(a.trend.first.year, 2019);
  assert.equal(a.trend.last.year, 2025);
  assert.equal(a.trend.pct, 100);
  assert.ok(Math.abs(a.trend.cagr - 12.2462048309373) < 1e-9);
  assert.ok(Math.abs(a.change.pct - 20) < 1e-10);
  assert.equal(a.burden.difference, 1);
});

test('historical selection never uses a future completed annual value', () => {
  const data = fixture();
  data.health_metrics.push({...data.health_metrics[0], period: '2020Q2'});
  data.metrics.forEach(m => {m.annual_average['2020'] = 500;});
  const a = analyze(data, '1:Q0|0:T110', '2020Q2');
  assert.equal(a.trend, null);
  assert.match(describe(a).find(c => c.id === 'trend').body, /완결된 연도/);
});

test('household comparison holds the spending band fixed', () => {
  const a = analyze(fixture(), '1:Q1|0:T120', '2026Q3');
  assert.equal(a.households.difference, 4);
  assert.equal(a.households.band, '100만원 미만');
});

test('spending band comparison holds household type fixed', () => {
  const all = analyze(fixture(), '1:Q0|0:T110', '2026Q3');
  const worker = analyze(fixture(), '1:Q0|0:T120', '2026Q3');
  assert.equal(all.consumption.ratio, 10);
  assert.equal(worker.consumption.ratio, 5);
  assert.equal(worker.consumption.household, '근로자가구');
});

test('missing components do not imply a complete ranking', () => {
  const data = fixture();
  data.health_metrics.find(m => m.group_id === '1:Q0|0:T110' && m.period === '2026Q3').components[2].won = null;
  const a = analyze(data, '1:Q0|0:T110', '2026Q3');
  assert.equal(a.composition.share, null);
  assert.match(describe(a).find(c => c.id === 'composition').body, /일부가 없어/);
});

test('a decline uses the negative contribution rather than a positive driver', () => {
  const data = fixture();
  const m = data.health_metrics.find(m => m.group_id === '1:Q0|0:T110' && m.period === '2026Q3');
  m.health_won = 80;
  m.components[1].contribution_yoy_pp = -20;
  const a = analyze(data, '1:Q0|0:T110', '2026Q3');
  assert.ok(a.change.pct < 0);
  assert.equal(a.composition.driver.category, '입원서비스');
  assert.match(describe(a).find(c => c.id === 'composition').body, /감소 기여도/);
});

test('zero is preserved and a zero base does not create an infinite rate', () => {
  const data = fixture();
  const m = data.health_metrics.find(m => m.group_id === '1:Q0|0:T110' && m.period === '2026Q3');
  m.health_won = 0;
  m.share_consumption_pct = 0;
  let a = analyze(data, '1:Q0|0:T110', '2026Q3');
  assert.equal(a.change.pct, -100);
  assert.equal(a.burden.share, 0);
  const previous = data.health_metrics.find(m => m.group_id === '1:Q0|0:T110' && m.period === '2025Q3');
  previous.health_won = 0;
  a = analyze(data, '1:Q0|0:T110', '2026Q3');
  assert.equal(a.change.pct, null);
  assert.doesNotMatch(JSON.stringify(describe(a)), /NaN|Infinity|undefined/);
});

test('missing comparison group is shown as unavailable', () => {
  const data = fixture();
  data.health_metrics = data.health_metrics.filter(m => !m.group_id.includes('T150'));
  const a = analyze(data, '1:Q0|0:T110', '2026Q3');
  assert.equal(a.households, null);
  assert.match(describe(a).find(c => c.id === 'households').value, /자료 부족/);
});
