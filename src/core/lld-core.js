/**
 * lld-core —— 乘数法预测内核
 *
 * 设计约束：
 * - 纯函数，不碰 DOM / 网络 / 存储，浏览器与 Node 都能用；
 * - 只用 ES5+ 语法与全局命名空间，便于直接 <script> 引入（file:// 也可用）；
 * - 数据全部来自传入的 model（见 data/v0.2/model.json），内核不内嵌任何数字。
 *
 * 对外接口（唯一入口）：
 *   LLD.createModel(raw)                    校验并编译模型
 *   LLD.predict(model, input)               单侧预测
 *   LLD.compareSides(model, input)          双侧预测 + LLD / 生长抑制
 *   LLD.pchip(xs, ys)                       保形单调三次插值（可选，供复用/测试）
 *
 * input 形状：
 *   {
 *     sex: 'male' | 'female',
 *     ageYears: number,                       0–18
 *     cohort: 'chemo' | 'normal',             默认 'chemo'
 *     lengths: { femur?: cm, tibia?: cm, total?: cm }
 *   }
 */
(function (global) {
  'use strict';

  var SCHEMA = 'lld-multiplier/1';
  var API_VERSION = '1.0.0';

  // ---------------------------------------------------------------- 错误

  function ModelError(code, message, detail) {
    this.name = 'ModelError';
    this.code = code;
    this.message = message;
    this.detail = detail || null;
  }
  ModelError.prototype = Object.create(Error.prototype);
  ModelError.prototype.constructor = ModelError;

  function fail(code, message, detail) {
    throw new ModelError(code, message, detail);
  }

  // ---------------------------------------------------------------- PCHIP

  /**
   * 保形分段三次 Hermite 插值（Fritsch–Carlson），单调数据插值后仍单调。
   * @param {number[]} xs 严格递增
   * @param {number[]} ys
   * @returns {(t:number)=>number} 端点外做常数外推
   */
  function pchip(xs, ys) {
    var n = xs.length;
    if (n < 2) fail('INVALID_MODEL', 'pchip 至少需要 2 个节点');
    var i;
    var h = new Array(n - 1);
    var d = new Array(n - 1);
    for (i = 0; i < n - 1; i++) {
      h[i] = xs[i + 1] - xs[i];
      if (!(h[i] > 0)) fail('INVALID_MODEL', 'pchip 的 x 必须严格递增');
      d[i] = (ys[i + 1] - ys[i]) / h[i];
    }

    var m = new Array(n);
    if (n === 2) {
      m[0] = d[0];
      m[1] = d[0];
    } else {
      for (i = 1; i < n - 1; i++) {
        if (d[i - 1] * d[i] <= 0) {
          m[i] = 0;
        } else {
          var w1 = 2 * h[i] + h[i - 1];
          var w2 = h[i] + 2 * h[i - 1];
          m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i]);
        }
      }
      m[0] = edgeSlope(h[0], h[1], d[0], d[1]);
      m[n - 1] = edgeSlope(h[n - 2], h[n - 3], d[n - 2], d[n - 3]);
    }

    function edgeSlope(h0, h1, d0, d1) {
      var slope = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1);
      if (slope * d0 <= 0) return 0;
      if (d0 * d1 < 0 && Math.abs(slope) > Math.abs(3 * d0)) return 3 * d0;
      return slope;
    }

    return function (t) {
      if (t <= xs[0]) return ys[0];
      if (t >= xs[n - 1]) return ys[n - 1];
      var lo = 0;
      var hi = n - 1;
      while (hi - lo > 1) {
        var mid = (lo + hi) >> 1;
        if (xs[mid] <= t) lo = mid;
        else hi = mid;
      }
      var s = (t - xs[lo]) / h[lo];
      var s2 = s * s;
      var s3 = s2 * s;
      return (
        (2 * s3 - 3 * s2 + 1) * ys[lo] +
        (s3 - 2 * s2 + s) * h[lo] * m[lo] +
        (-2 * s3 + 3 * s2) * ys[lo + 1] +
        (s3 - s2) * h[lo] * m[lo + 1]
      );
    };
  }

  // ---------------------------------------------------------------- 模型

  var GRADE_ORDER = { A: 0, B: 1, C: 2 };

  function worstGrade(a, b) {
    if (!a) return b || null;
    if (!b) return a;
    return GRADE_ORDER[a] >= GRADE_ORDER[b] ? a : b;
  }

  function finiteRange(values) {
    var start = -1;
    var end = -1;
    for (var i = 0; i < values.length; i++) {
      if (values[i] !== null && values[i] !== undefined) {
        if (start < 0) start = i;
        end = i;
      } else if (start >= 0) {
        break;
      }
    }
    return [start, end];
  }

  function buildSeries(months, values, label) {
    if (!Array.isArray(values) || values.length !== months.length) {
      fail('INVALID_MODEL', label + '：序列长度与 ageMonths 不一致');
    }
    var range = finiteRange(values);
    if (range[0] < 0) fail('INVALID_MODEL', label + '：全部为空');
    var xs = [];
    var ys = [];
    for (var i = range[0]; i <= range[1]; i++) {
      xs.push(months[i]);
      ys.push(values[i]);
    }
    var f = pchip(xs, ys);
    return { f: f, startMonth: xs[0], endMonth: xs[xs.length - 1], label: label };
  }

  /**
   * 校验并编译模型。返回的模型不可变（冻结）。
   */
  function createModel(raw) {
    if (!raw || typeof raw !== 'object') fail('INVALID_MODEL', '模型为空');
    if (raw.schema !== SCHEMA) {
      fail('INVALID_MODEL', '模型 schema 不匹配：期望 ' + SCHEMA + '，实际 ' + raw.schema);
    }
    if (!raw.sexes || !raw.cohorts) fail('INVALID_MODEL', '模型缺少 sexes / cohorts');

    var compiled = { raw: raw, apiVersion: API_VERSION, version: raw.version, sexes: {} };

    Object.keys(raw.sexes).forEach(function (sexKey) {
      var src = raw.sexes[sexKey];
      var months = src.ageMonths;
      if (!Array.isArray(months) || months.length < 2) {
        fail('INVALID_MODEL', sexKey + '：ageMonths 无效');
      }
      var series = {};
      Object.keys(src.series).forEach(function (cohort) {
        series[cohort] = {};
        Object.keys(src.series[cohort]).forEach(function (segment) {
          series[cohort][segment] = buildSeries(
            months,
            src.series[cohort][segment],
            sexKey + '.' + cohort + '.' + segment
          );
        });
      });
      compiled.sexes[sexKey] = {
        label: src.label,
        months: months,
        series: series,
        grade: src.grade || {},
      };
    });

    return deepFreeze(compiled);
  }

  function deepFreeze(obj) {
    Object.keys(obj).forEach(function (k) {
      var v = obj[k];
      if (v && typeof v === 'object' && !Object.isFrozen(v)) deepFreeze(v);
    });
    return Object.freeze(obj);
  }

  // ---------------------------------------------------------------- 工具

  function gradeAt(gradeArray, months) {
    if (!gradeArray) return null;
    var i0 = Math.floor(months);
    if (i0 < 0 || i0 >= gradeArray.length) return null;
    var g0 = gradeArray[i0];
    if (Math.abs(months - i0) < 1e-9) return g0;
    var g1 = gradeArray[Math.min(i0 + 1, gradeArray.length - 1)];
    return worstGrade(g0, g1);
  }

  function ageDisplay(ageYears) {
    var totalMonths = Math.round(ageYears * 12);
    var y = Math.floor(totalMonths / 12 + 1e-9);
    var m = totalMonths - y * 12;
    return m === 0 ? y + ' 岁' : y + ' 岁 ' + m + ' 个月';
  }

  function isPositiveNumber(v) {
    return typeof v === 'number' && isFinite(v) && v > 0;
  }

  // ---------------------------------------------------------------- 预测

  /**
   * 单侧预测。
   * @returns {{rows: object[], totals: object|null, multipliers: object, grade: string, warnings: string[]}}
   */
  function predict(model, input) {
    if (!model || !model.sexes) fail('INVALID_MODEL', '请先调用 createModel()');
    input = input || {};

    var sex = input.sex;
    if (sex !== 'male' && sex !== 'female') fail('INVALID_INPUT', '性别必须是 male 或 female');

    var ageYears = input.ageYears;
    if (typeof ageYears !== 'number' || !isFinite(ageYears)) {
      fail('INVALID_INPUT', '年龄必须是数字');
    }
    if (ageYears < 0 || ageYears > 18) fail('OUT_OF_RANGE', '年龄超出 0–18 岁范围');

    var cohort = input.cohort || 'chemo';
    var cohortDef = model.raw.cohorts[cohort];
    if (!cohortDef) fail('INVALID_INPUT', '未知队列：' + cohort);

    var months = ageYears * 12;
    var maxMonths = cohortDef.ageRangeYears[1] * 12;
    if (months > maxMonths + 1e-9) {
      fail(
        'OUT_OF_RANGE',
        cohortDef.label + '只覆盖 ' + cohortDef.ageRangeYears[0] + '–' + cohortDef.ageRangeYears[1] + ' 岁'
      );
    }

    var sexData = model.sexes[sex];
    var lengths = input.lengths || {};
    var warnings = [];

    // 乘数
    var multipliers = {};
    var grades = {};
    cohortDef.segments.forEach(function (segment) {
      var s = sexData.series[cohort] && sexData.series[cohort][segment];
      if (!s) fail('INVALID_MODEL', '模型缺少 ' + cohort + '.' + segment + ' 序列');
      multipliers[segment] = s.f(months);
      grades[segment] = gradeAt(sexData.grade[cohort], months);
    });

    // 分段行：只对「该队列有分骨乘数 + 用户填了该段」的组合生成
    var rows = [];
    var segmentKeys = cohortDef.segments.filter(function (s) {
      return s !== 'total';
    });

    segmentKeys.forEach(function (segment) {
      if (!isPositiveNumber(lengths[segment])) return;
      var current = lengths[segment];
      var m = multipliers[segment];
      rows.push({
        segment: segment,
        currentCm: current,
        multiplier: m,
        predictedCm: current * m,
        remainingCm: current * (m - 1),
        grade: grades[segment],
      });
    });

    // 合计：优先用分段预测之和；其次用总长输入；最后（正常队列）用总长乘数折算
    var totals = null;
    var bothSegmentsGiven =
      isPositiveNumber(lengths.femur) && isPositiveNumber(lengths.tibia);

    if (segmentKeys.length > 0 && rows.length === segmentKeys.length) {
      var cur = 0;
      var pred = 0;
      var g = null;
      rows.forEach(function (r) {
        cur += r.currentCm;
        pred += r.predictedCm;
        g = worstGrade(g, r.grade);
      });
      totals = {
        currentCm: cur,
        multiplier: pred / cur,
        predictedCm: pred,
        remainingCm: pred - cur,
        grade: g,
      };
    } else if (isPositiveNumber(lengths.total)) {
      var mt = multipliers.total;
      totals = {
        currentCm: lengths.total,
        multiplier: mt,
        predictedCm: lengths.total * mt,
        remainingCm: lengths.total * (mt - 1),
        grade: grades.total || null,
      };
    } else if (segmentKeys.length === 0 && bothSegmentsGiven) {
      // 该队列只有总长乘数（中国正常儿童），用总长折算
      var totalCurrent = lengths.femur + lengths.tibia;
      var mtotal = multipliers.total;
      totals = {
        currentCm: totalCurrent,
        multiplier: mtotal,
        predictedCm: totalCurrent * mtotal,
        remainingCm: totalCurrent * (mtotal - 1),
        grade: grades.total || null,
      };
    }

    // 提示
    if (cohort === 'chemo' && months < 96) {
      warnings.push('该年龄段（<8 岁）的化疗乘数为外推情景，C 级，不是实测');
    }
    if (cohort === 'chemo' && months >= 90 && months <= 102) {
      warnings.push('靠近 8 岁拼接区，生长速度与单骨比例为建模值');
    }
    if (cohort === 'normal' && months >= 90 && months <= 96) {
      warnings.push('已接近中国正常儿童参照数据的 8 岁上限');
    }

    return {
      modelVersion: model.version,
      cohort: cohort,
      cohortLabel: cohortDef.label,
      sex: sex,
      ageYears: ageYears,
      ageMonths: Math.round(months),
      ageDisplay: ageDisplay(ageYears),
      grade: worstGrade(
        totals ? totals.grade : null,
        rows.reduce(function (acc, r) {
          return worstGrade(acc, r.grade);
        }, null)
      ),
      multipliers: multipliers,
      rows: rows,
      totals: totals,
      warnings: warnings,
    };
  }

  /**
   * 双侧预测 + LLD + 生长抑制。
   */
  function compareSides(model, input) {
    var base = {
      sex: input.sex,
      ageYears: input.ageYears,
      cohort: input.cohort,
    };

    var right = predict(model, {
      sex: base.sex,
      ageYears: base.ageYears,
      cohort: base.cohort,
      lengths: input.right || {},
    });
    var left = predict(model, {
      sex: base.sex,
      ageYears: base.ageYears,
      cohort: base.cohort,
      lengths: input.left || {},
    });

    var lld = null;
    if (right.totals && left.totals) {
      var diff = Math.abs(right.totals.predictedCm - left.totals.predictedCm);
      var shortSide = null;
      if (right.totals.predictedCm < left.totals.predictedCm - 1e-9) shortSide = 'right';
      else if (left.totals.predictedCm < right.totals.predictedCm - 1e-9) shortSide = 'left';

      var inhibition = null;
      var longGrowth = Math.max(right.totals.remainingCm, left.totals.remainingCm);
      var shortGrowth = Math.min(right.totals.remainingCm, left.totals.remainingCm);
      if (longGrowth > 0) inhibition = (1 - shortGrowth / longGrowth) * 100;

      lld = {
        totalCm: diff,
        shortSide: shortSide,
        growthInhibitionPct: inhibition,
      };
    }

    return {
      right: right,
      left: left,
      lld: lld,
      warnings: right.warnings.concat(left.warnings),
    };
  }

  // ---------------------------------------------------------------- 导出

  var LLD = {
    API_VERSION: API_VERSION,
    SCHEMA: SCHEMA,
    ModelError: ModelError,
    createModel: createModel,
    predict: predict,
    compareSides: compareSides,
    pchip: pchip,
  };

  if (typeof module !== 'undefined' && module.exports) module.exports = LLD;
  global.LLD = LLD;
})(typeof globalThis !== 'undefined' ? globalThis : this);
