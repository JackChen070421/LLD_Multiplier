/**
 * 页面逻辑：只负责「读输入 → 调内核 → 渲染」，不做任何计算。
 * 计算规则全部在 src/core/lld-core.js；数据在 data/<版本>/model.js。
 */
(function () {
  'use strict';

  var SEGMENT_LABEL = { femur: '股骨', tibia: '胫骨', total: '总长' };

  var COHORT_HINT = {
    chemo: '0–18 岁。0–8 岁为外推情景（C 级），8–18 岁为 Li 2016 实测节点。',
    normal: '0–8 岁。中国正常儿童只有总长乘数，超过 8 岁无参照数据。',
  };

  var model = null;
  var els = {};
  var lastMode = 'segments';

  function $(id) {
    return document.getElementById(id);
  }

  function init() {
    [
      'model-badge', 'cohort-hint', 'age-years', 'age-months', 'r-1', 'r-2', 'l-1', 'l-2',
      'reset', 'state-empty', 'state-error', 'state-result', 'error-text',
      'res-age', 'res-cohort', 'res-grade', 'result-body',
      'lld-value', 'lld-side', 'lld-inhibition', 'warnings',
    ].forEach(function (id) {
      els[id] = $(id);
    });
    els.inputsTable = document.querySelector('table.inputs');
    els.col1 = $('col-seg-1');

    if (!window.LLD_MODEL) {
      showError('模型数据未加载。请检查 index.html 里 data/<版本>/model.js 的路径。');
      return;
    }
    if (!window.LLD) {
      showError('计算内核未加载。请检查 src/core/lld-core.js 的路径。');
      return;
    }

    try {
      model = window.LLD.createModel(window.LLD_MODEL);
    } catch (err) {
      showError('模型校验失败：' + err.message);
      return;
    }

    els['model-badge'].textContent =
      '模型 v' + model.version + (model.raw.generatedAt ? ' · ' + model.raw.generatedAt : '');

    document.querySelectorAll('input[name="sex"], input[name="cohort"], input[name="mode"]').forEach(function (node) {
      node.addEventListener('change', update);
    });
    ['age-years', 'age-months', 'r-1', 'r-2', 'l-1', 'l-2'].forEach(function (id) {
      els[id].addEventListener('input', update);
    });
    els.reset.addEventListener('click', function () {
      ['r-1', 'r-2', 'l-1', 'l-2'].forEach(function (id) {
        els[id].value = '';
      });
      update();
    });

    update();
  }

  function checkedValue(name) {
    var node = document.querySelector('input[name="' + name + '"]:checked');
    return node ? node.value : null;
  }

  function positiveOrUndefined(raw) {
    if (raw === '' || raw === null || raw === undefined) return undefined;
    var n = Number(raw);
    return isFinite(n) && n > 0 ? n : undefined;
  }

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function applyMode(mode) {
    var isTotal = mode === 'total';
    els.inputsTable.classList.toggle('mode-total', isTotal);
    els.col1.textContent = isTotal ? '总长' : '股骨';
    els['r-2'].disabled = isTotal;
    els['l-2'].disabled = isTotal;
  }

  /** 同步分段选择器的选中态（不依赖 :checked 的重绘行为，截图/打印更稳） */
  function syncSegmented() {
    document.querySelectorAll('.segmented input').forEach(function (input) {
      input.closest('label').classList.toggle('is-active', input.checked);
    });
  }

  function update() {
    if (!model) return;

    var sex = checkedValue('sex') || 'male';
    var cohort = checkedValue('cohort') || 'chemo';
    var mode = checkedValue('mode') || 'segments';

    applyMode(mode);
    lastMode = mode;
    syncSegmented();
    els['cohort-hint'].textContent = COHORT_HINT[cohort] || '';

    var years = clamp(Number(els['age-years'].value) || 0, 0, 18);
    var months = clamp(Number(els['age-months'].value) || 0, 0, 11);
    var ageYears = years + months / 12;

    var right;
    var left;
    if (mode === 'total') {
      right = { total: positiveOrUndefined(els['r-1'].value) };
      left = { total: positiveOrUndefined(els['l-1'].value) };
    } else {
      right = { femur: positiveOrUndefined(els['r-1'].value), tibia: positiveOrUndefined(els['r-2'].value) };
      left = { femur: positiveOrUndefined(els['l-1'].value), tibia: positiveOrUndefined(els['l-2'].value) };
    }

    var hasAny = ['total', 'femur', 'tibia'].some(function (k) {
      return right[k] !== undefined || left[k] !== undefined;
    });
    if (!hasAny) {
      showEmpty();
      return;
    }

    var result;
    try {
      result = window.LLD.compareSides(model, { sex: sex, ageYears: ageYears, cohort: cohort, right: right, left: left });
    } catch (err) {
      showError(err.message || String(err));
      return;
    }
    render(result);
  }

  function showEmpty() {
    els['state-empty'].hidden = false;
    els['state-error'].hidden = true;
    els['state-result'].hidden = true;
  }

  function showError(message) {
    els['state-empty'].hidden = true;
    els['state-result'].hidden = true;
    els['state-error'].hidden = false;
    els['error-text'].textContent = message;
  }

  function gradeBadge(grade) {
    if (!grade) return '<span class="muted">—</span>';
    return '<span class="grade grade-' + grade + '">' + grade + '</span>';
  }

  function fmt(value, digits) {
    return value === null || value === undefined || !isFinite(value) ? '—' : value.toFixed(digits);
  }

  function rowHtml(label, item, isTotal) {
    return (
      '<tr' + (isTotal ? ' class="is-total"' : '') + '>' +
      '<td>' + label + '</td>' +
      '<td class="num">' + fmt(item.currentCm, 1) + '</td>' +
      '<td class="num">' + fmt(item.multiplier, 3) + '</td>' +
      '<td class="num">' + fmt(item.predictedCm, 1) + '</td>' +
      '<td class="num">' + fmt(item.remainingCm, 1) + '</td>' +
      '<td class="num">' + gradeBadge(item.grade) + '</td>' +
      '</tr>'
    );
  }

  function sideHtml(sideLabel, res) {
    if (!res) return '';
    var html = '';
    res.rows.forEach(function (row) {
      html += rowHtml(sideLabel + ' · ' + SEGMENT_LABEL[row.segment], row, false);
    });
    if (res.totals) {
      var label = res.rows.length > 0 || lastMode !== 'total' ? sideLabel + ' · 合计' : sideLabel + ' · 总长';
      html += rowHtml(label, res.totals, true);
    }
    return html;
  }

  function render(result) {
    els['state-empty'].hidden = true;
    els['state-error'].hidden = true;
    els['state-result'].hidden = false;

    var shown = result.right.totals || result.right.rows.length ? result.right : result.left;

    els['res-age'].textContent = shown.ageDisplay;
    els['res-cohort'].textContent = shown.cohortLabel;
    els['res-grade'].innerHTML = gradeBadge(shown.grade);

    els['result-body'].innerHTML = sideHtml('右', result.right) + sideHtml('左', result.left);

    if (result.lld) {
      els['lld-value'].textContent = fmt(result.lld.totalCm, 1) + ' cm';
      els['lld-side'].textContent = result.lld.shortSide
        ? '短侧：' + (result.lld.shortSide === 'right' ? '右' : '左')
        : '两侧预计等长';
      els['lld-inhibition'].textContent =
        result.lld.growthInhibitionPct === null ? '—' : fmt(result.lld.growthInhibitionPct, 1) + ' %';
    } else {
      els['lld-value'].textContent = '—';
      els['lld-side'].textContent = '需要左右两侧都填写';
      els['lld-inhibition'].textContent = '—';
    }

    var seen = {};
    var warnings = [];
    result.warnings.forEach(function (w) {
      if (seen[w]) return;
      seen[w] = true;
      warnings.push('<li>' + w + '</li>');
    });
    els.warnings.innerHTML = warnings.join('');
  }

  document.addEventListener('DOMContentLoaded', init);
})();
