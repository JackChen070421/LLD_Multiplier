/**
 * 内核测试：不变量、接口契约、边界。
 * 运行：node --test tests/
 */
'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

const LLD = require('../src/core/lld-core.js');
const rawModel = require('../data/v0.2/model.js');

const model = LLD.createModel(rawModel);

test('模型：两个性别、两种队列、逐月 217 节点', () => {
  assert.equal(model.version, rawModel.version);
  ['male', 'female'].forEach((sex) => {
    const s = model.sexes[sex];
    assert.equal(s.months.length, 217);
    assert.equal(s.months[0], 0);
    assert.equal(s.months[216], 216);
    assert.ok(s.series.chemo.femur);
    assert.ok(s.series.chemo.tibia);
    assert.ok(s.series.chemo.total);
    assert.ok(s.series.normal.total);
  });
});

test('数据不变量：乘数单调不增，末节点为 1', () => {
  const series = rawModel.sexes;
  Object.keys(series).forEach((sex) => {
    ['chemo', 'paley'].forEach((cohort) => {
      ['femur', 'tibia', 'total'].forEach((seg) => {
        const values = series[sex].series[cohort][seg];
        for (let i = 1; i < values.length; i++) {
          assert.ok(values[i] <= values[i - 1] + 1e-9, `${sex}.${cohort}.${seg} 第 ${i} 个月递增`);
        }
        assert.ok(Math.abs(values[values.length - 1] - 1) < 1e-6);
      });
    });
    const normal = series[sex].series.normal.total.slice(0, 97);
    assert.ok(normal.every((v) => v !== null));
    assert.ok(series[sex].series.normal.total.slice(97).every((v) => v === null));
  });
});

test('预测：8 岁化疗节点与 Li 表一致，且 预计 = 当前 × M', () => {
  const r = LLD.predict(model, { sex: 'male', ageYears: 8, lengths: { femur: 30, tibia: 27 } });
  assert.equal(r.grade, 'A');
  assert.ok(Math.abs(r.multipliers.femur - 1.397) < 1e-9);
  assert.ok(Math.abs(r.multipliers.tibia - 1.39) < 1e-9);

  r.rows.forEach((row) => {
    assert.ok(Math.abs(row.predictedCm - row.currentCm * row.multiplier) < 1e-9);
    assert.ok(Math.abs(row.remainingCm - row.currentCm * (row.multiplier - 1)) < 1e-9);
  });

  assert.ok(Math.abs(r.totals.predictedCm - (30 * 1.397 + 27 * 1.39)) < 1e-9);
  assert.ok(Math.abs(r.totals.currentCm - 57) < 1e-9);
});

test('等级：<8 岁为 C，8 岁整为 A，8–18 岁非节点为 B', () => {
  assert.equal(LLD.predict(model, { sex: 'male', ageYears: 7.9, lengths: { total: 55 } }).grade, 'C');
  assert.equal(LLD.predict(model, { sex: 'male', ageYears: 8, lengths: { total: 59 } }).grade, 'A');
  assert.equal(LLD.predict(model, { sex: 'male', ageYears: 8.25, lengths: { total: 60 } }).grade, 'B');
});

test('正常队列：只覆盖 0–8 岁，且只有总长乘数', () => {
  const ok = LLD.predict(model, { sex: 'female', ageYears: 7, cohort: 'normal', lengths: { femur: 25, tibia: 21 } });
  assert.equal(ok.rows.length, 0, '正常队列不应产生分骨行');
  assert.ok(ok.totals, '正常队列应由股骨+胫骨折算出总长');
  assert.ok(Math.abs(ok.totals.currentCm - 46) < 1e-9);

  assert.throws(
    () => LLD.predict(model, { sex: 'female', ageYears: 9, cohort: 'normal', lengths: { total: 60 } }),
    (err) => err.name === 'ModelError' && err.code === 'OUT_OF_RANGE'
  );
});

test('边界：年龄越界、非法性别、无长度', () => {
  assert.throws(
    () => LLD.predict(model, { sex: 'male', ageYears: 19, lengths: { total: 60 } }),
    (err) => err.code === 'OUT_OF_RANGE'
  );
  assert.throws(
    () => LLD.predict(model, { sex: 'other', ageYears: 9, lengths: { total: 60 } }),
    (err) => err.code === 'INVALID_INPUT'
  );
  const none = LLD.predict(model, { sex: 'male', ageYears: 9, lengths: {} });
  assert.equal(none.totals, null);
  assert.equal(none.rows.length, 0);
});

test('双侧：LLD 与短侧判断，且左右互换对称', () => {
  const a = LLD.compareSides(model, {
    sex: 'male', ageYears: 9.5,
    right: { femur: 32, tibia: 27 },
    left: { femur: 30.5, tibia: 26 },
  });
  assert.ok(a.lld);
  assert.equal(a.lld.shortSide, 'left');
  assert.ok(a.lld.totalCm > 0);

  const b = LLD.compareSides(model, {
    sex: 'male', ageYears: 9.5,
    right: { femur: 30.5, tibia: 26 },
    left: { femur: 32, tibia: 27 },
  });
  assert.equal(b.lld.shortSide, 'right');
  assert.ok(Math.abs(a.lld.totalCm - b.lld.totalCm) < 1e-9);
});

test('插值：PCHIP 过点且保持单调', () => {
  const xs = [0, 1, 2, 3];
  const ys = [4, 3, 2, 1.5];
  const f = LLD.pchip(xs, ys);
  xs.forEach((x, i) => assert.ok(Math.abs(f(x) - ys[i]) < 1e-12));
  let prev = Infinity;
  for (let x = 0; x <= 3; x += 0.01) {
    const v = f(x);
    assert.ok(v <= prev + 1e-12, `在 ${x} 处递增`);
    prev = v;
  }
});
