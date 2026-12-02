'use strict';

// Request timelines panel for pras.html: one row per PRA, a bar from filing to
// closure (or to today while open), with a mark for each records release,
// each new "no later than" date the City set, each other City message, and
// each requester follow-up. Rows follow the page's status/tag/search filters.
//
// Loaded before pras.js; uses its globals (state, el, svg, focusPra,
// STATUS_LABELS) only at call time, after both scripts have loaded.

const TL_OPEN_STATUSES = new Set(['rolling_production', 'overdue', 'awaiting_initial']);
const TL_ROW_H = 24;
const TL_AXIS_H = 26;
const TL_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const tlState = {
  order: 'filed',   // 'filed' (oldest first) | 'days' (longest first)
  rows: [],
  tooltip: null,
  resizeWired: false,
};

// Whole days since epoch, in UTC, so a date never shifts with the viewer's zone.
function tlDay(iso) {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  return Date.UTC(y, m - 1, d) / 86400000;
}

function tlTodayIso() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function tlFmt(iso, withYear = true) {
  if (!iso) return '—';
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  return `${TL_MONTHS[m - 1]} ${d}${withYear ? ', ' + y : ''}`;
}

function tlMedian(nums) {
  if (!nums.length) return null;
  const s = nums.slice().sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

// Where a request's bar ends, and how to describe that end.
function tlRow(p, todayIso) {
  const t = p.derived.timeline || {};
  const filed = p.derived.filed_date;
  const status = p.display_status;
  let end;
  let endKind;
  if (status === 'withdrawn') {
    end = t.closed_date || t.last_reply_date || filed;
    endKind = 'withdrawn';
  } else if (TL_OPEN_STATUSES.has(status)) {
    end = todayIso;
    endKind = 'open';
  } else if (t.closed_date) {
    end = t.closed_date;
    endKind = 'closed';
  } else {
    // Answered but never sent a portal closure notice (closed by email, or a
    // reply with no closure sentence). The bar stops at the City's last message.
    end = t.last_reply_date || filed;
    endKind = 'unmarked';
  }
  return {
    pra: p,
    id: p.id,
    short: p.id.slice(0, 7),
    title: p.curated.title || '',
    status,
    filed,
    tenDay: p.derived.statutory_10day,
    end,
    endKind,
    days: tlDay(end) - tlDay(filed),
    t,
    events: p.derived.events || [],
  };
}

function tlEventLabel(e) {
  if (e.who === 'requester') {
    return e.kinds.includes('withdrawn') ? 'Requester withdrew the request' : 'Requester follow-up';
  }
  const parts = [];
  const nothing = e.kinds.includes('no_records') && e.kinds.includes('new_date')
    && !e.kinds.includes('release') && !e.kinds.includes('closed');
  if (nothing) parts.push('says no responsive records were found');
  if (e.kinds.includes('release')) parts.push('records released');
  if (e.kinds.includes('new_date')) {
    let s = `${nothing ? 'another' : 'new'} "no later than" date: ${tlFmt(e.promise_date)}`;
    if (e.promise_date && e.promise_date < e.date) s += ' (earlier than the notice itself, as written)';
    parts.push(s);
  }
  if (e.kinds.includes('no_records') && !nothing) parts.push('reports no responsive records (for some item)');
  if (e.kinds.includes('closed')) parts.push('closure notice');
  if (!parts.length) parts.push('other City message');
  const text = parts.join('; ');
  return 'City: ' + text;
}

function renderRequestTimelines(filtered) {
  const root = document.getElementById('timeline');
  if (!root) return;
  const wasOpen = root.open;
  root.innerHTML = '';
  const todayIso = tlTodayIso();
  const rows = filtered
    .filter(p => p.derived.filed_date)
    .map(p => tlRow(p, todayIso));
  if (tlState.order === 'days') {
    rows.sort((a, b) => b.days - a.days || a.filed.localeCompare(b.filed));
  } else {
    rows.sort((a, b) => a.filed.localeCompare(b.filed) || a.id.localeCompare(b.id));
  }
  tlState.rows = rows;

  const summary = el('summary', {});
  summary.appendChild(el('span', { class: 'title' }, 'Request timelines'));
  const openCount = rows.filter(r => r.endKind === 'open').length;
  summary.appendChild(document.createTextNode(
    `  · ${rows.length} requests · ${openCount} open`));
  summary.appendChild(el('span', { class: 'blurb' },
    'Each request from filing to closure, with every records release, every new "no later than" date the City set, and every follow-up. Follows the filters above.'));
  root.appendChild(summary);
  root.open = wasOpen;

  const body = el('div', { class: 'productivity-body tl-body' });
  root.appendChild(body);
  if (!rows.length) {
    body.appendChild(el('div', { class: 'empty' }, 'No PRAs match the current filters.'));
    return;
  }
  body.appendChild(renderTlTiles(rows));
  body.appendChild(renderTlControls());
  const chart = el('div', { class: 'tl-chart' });
  body.appendChild(chart);
  body.appendChild(el('div', { class: 'tl-note' },
    'Dates come from the City\'s portal messages. A release mark means that message says records came with it ("the next batch of records has been released", "see attached", "these records are available on the portal"). The rolling-production sentence that appears on every update ("we are releasing records on a rolling basis") is not counted as a release. A "no later than" date is the date the City gave for its next update, not a completion date. The orange stretch starts at an update that said the search found nothing ("A good faith and diligent search yielded no records responsive to your request", or "At this time there are no responsive records to your request") and set another date ("If any responsive records are located, we will further respond to your request with updates no later than …"). It runs until an update that releases records, closes the request, or sets a date without saying that. The tick on each row is the 10th day after filing, when Gov. Code § 7922.535(a) requires a determination.'));
  body.appendChild(renderTlTable(rows));

  if (root.open) drawTlChart(chart, rows, todayIso);
  if (!root.dataset.toggleWired) {
    root.dataset.toggleWired = '1';
    root.addEventListener('toggle', () => {
      if (root.open) {
        const c = root.querySelector('.tl-chart');
        if (c) drawTlChart(c, tlState.rows, tlTodayIso());
      }
    });
  }
  if (!tlState.resizeWired) {
    tlState.resizeWired = true;
    let timer = null;
    window.addEventListener('resize', () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        const r = document.getElementById('timeline');
        const c = r && r.querySelector('.tl-chart');
        if (r && r.open && c) drawTlChart(c, tlState.rows, tlTodayIso());
      }, 150);
    });
  }
}

function renderTlTiles(rows) {
  const replied = rows.filter(r => r.t.days_to_first_reply !== null && r.t.days_to_first_reply !== undefined);
  const within10 = replied.filter(r => r.t.days_to_first_reply <= 10).length;
  const closed = rows.filter(r => r.endKind === 'closed');
  const medClose = tlMedian(closed.map(r => r.days));
  const open = rows.filter(r => r.endKind === 'open').sort((a, b) => b.days - a.days);
  const totalNR = rows.reduce((s, r) => s + (r.t.no_records_notice_count || 0), 0);
  const nrRows = rows.filter(r => r.t.no_records_notice_count);
  let longestRun = null;
  for (const r of nrRows) {
    const run = r.t.longest_no_records_run;
    if (run && (!longestRun || run.notices > longestRun.run.notices)) longestRun = { r, run };
  }

  const tile = (label, value, sub) => el('div', { class: 'tl-tile' },
    el('div', { class: 'tl-tile-label' }, label),
    el('div', { class: 'tl-tile-value' }, value),
    sub ? el('div', { class: 'tl-tile-sub' }, sub) : null);

  const wrap = el('div', { class: 'tl-tiles' });
  wrap.appendChild(tile('First City reply by day 10',
    `${within10} of ${replied.length}`,
    `median ${tlMedian(replied.map(r => r.t.days_to_first_reply)) ?? '—'} days to first reply`));
  wrap.appendChild(tile('Median days to closure notice',
    medClose === null ? '—' : String(medClose),
    `${closed.length} requests closed on the portal`));
  wrap.appendChild(tile('"No records found," new date set',
    `${totalNR} notices`,
    longestRun
      ? `${nrRows.length} requests · longest: ${longestRun.r.short}, ${longestRun.run.notices} in a row, `
        + `${tlFmt(longestRun.run.start, false)} – ${tlFmt(longestRun.run.last_notice, false)}`
      : 'none in the requests shown'));
  if (open.length) {
    const o = open[0];
    wrap.appendChild(tile('Open longest',
      `${o.days} days`,
      `${o.short} · ${o.t.new_date_count || 0} new dates · ${o.t.release_count || 0} releases`));
  } else {
    wrap.appendChild(tile('Open requests', '0', null));
  }
  return wrap;
}

function renderTlControls() {
  const bar = el('div', { class: 'tl-controls' });
  const group = el('div', { class: 'tl-order', role: 'group', 'aria-label': 'Row order' });
  group.appendChild(el('span', { class: 'tl-order-label' }, 'Order'));
  for (const [key, label] of [['filed', 'Filing date'], ['days', 'Longest first']]) {
    group.appendChild(el('button', {
      type: 'button',
      class: 'tl-order-btn' + (tlState.order === key ? ' active' : ''),
      'aria-pressed': tlState.order === key ? 'true' : 'false',
      onclick: () => {
        if (tlState.order === key) return;
        tlState.order = key;
        render();
      },
    }, label));
  }
  bar.appendChild(group);

  const legend = el('div', { class: 'tl-legend' });
  const item = (swatchSvg, label) => {
    const s = svg('svg', { width: 18, height: 14, viewBox: '0 0 18 14', 'aria-hidden': 'true' });
    for (const n of swatchSvg) s.appendChild(n);
    return el('span', { class: 'tl-legend-item' }, s, label);
  };
  legend.appendChild(item([svg('rect', { class: 'tl-bar', x: 1, y: 5, width: 16, height: 6, rx: 3 })],
    'Request open (filing → closure)'));
  legend.appendChild(item([svg('rect', { class: 'tl-norecords', x: 1, y: 5, width: 16, height: 6, rx: 3 })],
    '"No records found," new date set'));
  legend.appendChild(item([svg('circle', { class: 'tl-release', cx: 9, cy: 8, r: 4 })],
    'Records released'));
  legend.appendChild(item([svg('path', { class: 'tl-newdate', d: 'M5 2 L13 2 L9 8 Z' })],
    'New "no later than" date'));
  legend.appendChild(item([svg('circle', { class: 'tl-reply', cx: 9, cy: 8, r: 3 })],
    'Other City message'));
  legend.appendChild(item([svg('path', { class: 'tl-followup', d: 'M9 6 L13 12 L5 12 Z' })],
    'Requester follow-up'));
  legend.appendChild(item([svg('line', { class: 'tl-tenday', x1: 9, x2: 9, y1: 0, y2: 14 })],
    'Day 10'));
  legend.appendChild(item([svg('rect', { class: 'tl-cap', x: 8, y: 3, width: 2, height: 10 })],
    'Closure notice'));
  bar.appendChild(legend);
  return bar;
}

function drawTlChart(chart, rows, todayIso) {
  chart.innerHTML = '';
  const width = chart.clientWidth;
  if (!width) return;
  const narrow = width < 640;
  const labelW = narrow ? 92 : Math.min(340, Math.round(width * 0.34));
  const plotW = Math.max(200, width - labelW);
  const padL = 6;
  const padR = 14;

  const firstDay = Math.min(...rows.map(r => tlDay(r.filed))) - 4;
  const lastDay = tlDay(todayIso) + 6;
  const x = d => padL + ((d - firstDay) / (lastDay - firstDay)) * (plotW - padL - padR);
  const todayX = x(tlDay(todayIso));

  // Month starts inside the domain, for the axis and gridlines.
  const months = [];
  {
    const start = new Date(firstDay * 86400000);
    let y = start.getUTCFullYear();
    let m = start.getUTCMonth() + 1;
    for (;;) {
      if (m > 11) { m = 0; y += 1; }
      const d = Date.UTC(y, m, 1) / 86400000;
      if (d > lastDay) break;
      months.push({ d, label: TL_MONTHS[m] + (m === 0 ? ` ${y}` : '') });
      m += 1;
    }
  }
  const minLabelGap = 34;

  // Axis row.
  const axis = el('div', { class: 'tl-row tl-axis-row' });
  axis.appendChild(el('div', { class: 'tl-label tl-axis-label', style: `width:${labelW}px` },
    el('span', { class: 'tl-id' }, 'Request'),
    narrow ? null : el('span', { class: 'tl-days-head' }, 'Days')));
  const axisSvg = svg('svg', { width: plotW, height: TL_AXIS_H, class: 'tl-svg' });
  let lastLabelX = -Infinity;
  for (const mo of months) {
    const mx = x(mo.d);
    axisSvg.appendChild(svg('line', { class: 'tl-grid', x1: mx, x2: mx, y1: TL_AXIS_H - 6, y2: TL_AXIS_H }));
    // Leave room for the "Today" label, which sits just left of today's line.
    if (mx - lastLabelX >= minLabelGap && Math.abs(mx - todayX) > 40) {
      axisSvg.appendChild(svg('text', { class: 'tl-axis-text', x: mx + 3, y: TL_AXIS_H - 10 }, mo.label));
      lastLabelX = mx;
    }
  }
  axisSvg.appendChild(svg('line', { class: 'tl-today', x1: todayX, x2: todayX, y1: 4, y2: TL_AXIS_H }));
  axisSvg.appendChild(svg('text', {
    class: 'tl-axis-text tl-today-text', x: todayX - 4, y: TL_AXIS_H - 10, 'text-anchor': 'end',
  }, 'Today'));
  axis.appendChild(axisSvg);
  chart.appendChild(axis);

  const cy = Math.round(TL_ROW_H / 2) + 1;
  for (const r of rows) {
    const row = el('div', {
      class: `tl-row tl-data-row tl-end-${r.endKind}`,
      tabindex: '0',
      role: 'button',
      'aria-label': tlRowAria(r),
      dataset: { id: r.id },
    });
    const label = el('div', { class: 'tl-label', style: `width:${labelW}px` },
      el('span', { class: 'tl-id' }, r.short),
      narrow ? null : el('span', { class: 'tl-title' }, r.title),
      narrow ? null : el('span', { class: 'tl-days' + (r.endKind === 'open' ? ' open' : '') },
        String(r.days)));
    row.appendChild(label);

    const s = svg('svg', { width: plotW, height: TL_ROW_H, class: 'tl-svg' });
    for (const mo of months) {
      const mx = x(mo.d);
      s.appendChild(svg('line', { class: 'tl-grid', x1: mx, x2: mx, y1: 0, y2: TL_ROW_H }));
    }
    s.appendChild(svg('line', { class: 'tl-today', x1: todayX, x2: todayX, y1: 0, y2: TL_ROW_H }));

    const x0 = x(tlDay(r.filed));
    const x1 = Math.max(x0 + 3, x(tlDay(r.end)));
    // The bar is split into plain stretches and "no records found, new date
    // set" stretches, with a 2px surface gap where they meet.
    const baseClass = 'tl-bar' + (r.endKind === 'withdrawn' || r.endKind === 'unmarked' ? ' muted' : '');
    const pieces = [];
    let cursor = x0;
    for (const sp of (r.t.no_records_spans || [])) {
      const a = Math.max(x0, Math.min(x1, x(tlDay(sp.start))));
      const b = sp.end ? Math.max(a, Math.min(x1, x(tlDay(sp.end)))) : x1;
      if (a > cursor) pieces.push([cursor, a, baseClass]);
      pieces.push([a, b, 'tl-norecords']);
      cursor = b;
    }
    if (cursor < x1) pieces.push([cursor, x1, baseClass]);
    for (let i = 0; i < pieces.length; i++) {
      const [a, b, cls] = pieces[i];
      const left = i > 0 ? a + 1 : a;
      const right = i < pieces.length - 1 ? b - 1 : b;
      if (right - left < 1) continue;
      s.appendChild(svg('rect', {
        class: cls, x: left, y: cy - 3, width: right - left, height: 6, rx: 3,
      }));
    }
    if (r.tenDay) {
      const tx = x(tlDay(r.tenDay));
      s.appendChild(svg('line', { class: 'tl-tenday', x1: tx, x2: tx, y1: 1, y2: TL_ROW_H - 1 }));
    }
    if (r.endKind === 'closed') {
      s.appendChild(svg('rect', { class: 'tl-cap', x: x1 - 1, y: cy - 6, width: 2, height: 12 }));
    }
    for (const e of r.events) {
      const ex = x(tlDay(e.date));
      if (e.who === 'requester') {
        s.appendChild(svg('path', {
          class: 'tl-followup', d: `M${ex} ${cy + 4} L${ex + 4} ${cy + 10} L${ex - 4} ${cy + 10} Z`,
        }));
        continue;
      }
      if (e.kinds.includes('new_date')) {
        s.appendChild(svg('path', {
          class: 'tl-newdate', d: `M${ex - 4} ${cy - 10} L${ex + 4} ${cy - 10} L${ex} ${cy - 4} Z`,
        }));
      }
      if (e.kinds.includes('release')) {
        s.appendChild(svg('circle', { class: 'tl-release', cx: ex, cy, r: 4 }));
      } else if (!e.kinds.includes('new_date')) {
        s.appendChild(svg('circle', { class: 'tl-reply', cx: ex, cy, r: 3 }));
      }
    }
    row.appendChild(s);

    const plotLeft = () => s.getBoundingClientRect().left;
    const nearest = clientX => {
      if (!r.events.length) return null;
      const px = clientX - plotLeft();
      let best = null;
      let bestD = Infinity;
      for (const e of r.events) {
        const d = Math.abs(x(tlDay(e.date)) - px);
        if (d < bestD) { bestD = d; best = e; }
      }
      return bestD <= 14 ? best : null;
    };
    const sameDay = e => r.events.filter(o => o.date === e.date);
    row.addEventListener('pointermove', ev => {
      const near = nearest(ev.clientX);
      showTlTooltip(r, near ? sameDay(near) : null, ev.clientX, ev.clientY);
    });
    row.addEventListener('pointerleave', hideTlTooltip);
    row.addEventListener('focus', () => {
      const b = row.getBoundingClientRect();
      showTlTooltip(r, null, b.left + labelW + 20, b.bottom);
    });
    row.addEventListener('blur', hideTlTooltip);
    const go = () => {
      hideTlTooltip();
      // Same hash twice fires no hashchange, so focus the card directly then.
      if (window.location.hash.slice(1) === r.id) focusPra(r.id, null);
      else window.location.hash = r.id;
    };
    row.addEventListener('click', go);
    row.addEventListener('keydown', ev => {
      if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); go(); }
    });
    chart.appendChild(row);
  }
}

function tlEndText(r) {
  switch (r.endKind) {
    case 'open': return `Open ${r.days} days (${STATUS_LABELS[r.status] || r.status})`;
    case 'closed': return `Closure notice ${tlFmt(r.end)} · day ${r.days}`;
    case 'withdrawn': return `Withdrawn ${tlFmt(r.end)} · day ${r.days}`;
    default: return `No closure notice on the portal; last City message ${tlFmt(r.end)} · day ${r.days}`;
  }
}

// "13 · longest 11 in a row, May 28 – Oct 14" (or "…, since Sep 16" when the
// latest update still says no records and the request is open).
function tlRunText(r) {
  const t = r.t;
  const n = t.no_records_notice_count || 0;
  const run = t.longest_no_records_run;
  if (!n || !run) return '0';
  const ongoing = !run.end && r.endKind === 'open';
  const when = ongoing
    ? `since ${tlFmt(run.start, false)}, still going`
    : `${tlFmt(run.start, false)} – ${tlFmt(run.last_notice, false)}`;
  return run.notices > 1 ? `${n} · longest ${run.notices} in a row, ${when}` : `${n} · ${when}`;
}

function tlRowAria(r) {
  const t = r.t;
  return `${r.id}: ${r.title}. Filed ${tlFmt(r.filed)}. ${tlEndText(r)}. `
    + `${t.release_count || 0} releases, ${t.new_date_count || 0} new no-later-than dates, `
    + `${t.no_records_notice_count || 0} notices saying no records were found. `
    + 'Press Enter to open the request card.';
}

function showTlTooltip(r, eventsAtPoint, clientX, clientY) {
  let tip = tlState.tooltip;
  if (!tip) {
    tip = el('div', { class: 'tl-tooltip', role: 'tooltip' });
    document.body.appendChild(tip);
    tlState.tooltip = tip;
  }
  tip.innerHTML = '';
  const t = r.t;
  if (eventsAtPoint && eventsAtPoint.length) {
    const box = el('div', { class: 'tl-tip-event' });
    box.appendChild(el('div', { class: 'tl-tip-date' },
      `${tlFmt(eventsAtPoint[0].date)} · day ${tlDay(eventsAtPoint[0].date) - tlDay(r.filed)}`));
    for (const e of eventsAtPoint) box.appendChild(el('div', {}, tlEventLabel(e)));
    tip.appendChild(box);
  }
  tip.appendChild(el('div', { class: 'tl-tip-head' }, `${r.id}`));
  tip.appendChild(el('div', { class: 'tl-tip-title' }, r.title));
  const lines = [
    ['Filed', tlFmt(r.filed)],
    ['First City reply', t.first_reply_date
      ? `${tlFmt(t.first_reply_date)} · day ${t.days_to_first_reply}` : 'none yet'],
    ['Releases', String(t.release_count || 0)],
    ['New "no later than" dates', String(t.new_date_count || 0)],
    ['"No records found," new date', tlRunText(r)],
    ['Requester follow-ups', String(t.followup_count || 0)],
    ['Status', tlEndText(r)],
  ];
  const dl = el('div', { class: 'tl-tip-lines' });
  for (const [k, v] of lines) {
    dl.appendChild(el('div', { class: 'tl-tip-line' },
      el('span', { class: 'tl-tip-k' }, k), el('span', { class: 'tl-tip-v' }, v)));
  }
  tip.appendChild(dl);
  tip.style.display = 'block';
  const pad = 14;
  const w = tip.offsetWidth;
  const h = tip.offsetHeight;
  let left = clientX + pad;
  let top = clientY + pad;
  if (left + w > window.innerWidth - 8) left = clientX - w - pad;
  if (top + h > window.innerHeight - 8) top = clientY - h - pad;
  tip.style.left = `${Math.max(8, left)}px`;
  tip.style.top = `${Math.max(8, top)}px`;
}

function hideTlTooltip() {
  if (tlState.tooltip) tlState.tooltip.style.display = 'none';
}

function renderTlTable(rows) {
  const wrap = el('details', { class: 'tl-table-wrap' });
  wrap.appendChild(el('summary', {}, 'Table view'));
  const table = el('table', { class: 'productivity-table tl-table' });
  const head = el('tr', {});
  for (const [label, num] of [
    ['Request', false], ['Filed', false], ['First reply', false], ['Day', true],
    ['Releases', true], ['New dates', true], ['"No records," new date', false],
    ['Follow-ups', true], ['Ended', false], ['Days', true],
  ]) {
    head.appendChild(el('th', num ? { class: 'num' } : {}, label));
  }
  table.appendChild(el('thead', {}, head));
  const tbody = el('tbody', {});
  for (const r of rows) {
    const t = r.t;
    const ended = {
      open: `open (${STATUS_LABELS[r.status] || r.status})`,
      closed: `closed ${r.end}`,
      withdrawn: `withdrawn ${r.end}`,
      unmarked: `no closure notice; last reply ${r.end}`,
    }[r.endKind];
    const tr = el('tr', { class: 'week-row' });
    const idCell = el('td', {});
    idCell.appendChild(el('a', { href: '#' + r.id }, r.short));
    idCell.appendChild(document.createTextNode(' ' + r.title));
    tr.appendChild(idCell);
    tr.appendChild(el('td', { class: 'nowrap' }, r.filed));
    tr.appendChild(el('td', { class: 'nowrap' }, t.first_reply_date || '—'));
    tr.appendChild(el('td', { class: 'num' }, String(t.days_to_first_reply ?? '—')));
    tr.appendChild(el('td', { class: 'num' }, String(t.release_count || 0)));
    tr.appendChild(el('td', { class: 'num' }, String(t.new_date_count || 0)));
    tr.appendChild(el('td', {}, tlRunText(r)));
    tr.appendChild(el('td', { class: 'num' }, String(t.followup_count || 0)));
    tr.appendChild(el('td', {}, ended));
    tr.appendChild(el('td', { class: 'num' }, String(r.days)));
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  wrap.appendChild(table);
  return wrap;
}
