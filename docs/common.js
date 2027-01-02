// Shared math and helpers for the Prop Ladder pages.
const PL = (() => {
  const fmtOdds = (a) => (a > 0 ? '+' : '') + a;
  const pct = (p, d = 1) => (p * 100).toFixed(d) + '%';
  const signedPct = (x) => (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(x * 100).toFixed(1) + '%';
  const money = (x) => (x >= 0 ? '+$' : '−$') + Math.abs(x).toFixed(2);
  const fair = (p) => { const v = p >= 0.5 ? -100 * p / (1 - p) : 100 * (1 - p) / p; return fmtOdds(Math.round(v)); };

  // Price one side of one rung at one book. pW win, pL lose (a push is neither).
  // boost = profit boost as a fraction (0.25 = 25%). Stake $10.
  function price(a, pW, pL, boost) {
    const profit = (a > 0 ? a / 10 : 1000 / -a) * (1 + boost);
    const be = 10 / (10 + profit);            // book's implied (break-even) probability
    const pTrue = pW / Math.max(pW + pL, 1e-9); // true probability, pushes removed
    return { be, pTrue, edge: pTrue - be, ev: pW * profit - pL * 10 };
  }

  // A sack count moves in halves, so "1+" can't name a sack rung: Over 0.25 and Over 0.5 both read "1+" until Jan 2, 2027
  // (Outstanding tracker L26). Sack rungs show the book's own line.
  const halves = (stat) => stat === 'defense_sacks';
  function rungLabel(line, side, stat) {
    if (Number.isInteger(line) || halves(stat)) return (side === 'o' ? 'Over ' : 'Under ') + line;
    return side === 'o' ? Math.ceil(line) + '+' : Math.floor(line) + ' or fewer';
  }
  function sideProbs(r, side) {
    const push = r.pp || 0;
    return side === 'o' ? { pW: r.po, pL: r.pu } : { pW: r.pu, pL: r.po, push };
  }
  const when = (iso) => iso ? new Date(iso).toLocaleString('en-US', { timeZone: 'America/New_York', weekday: 'short', hour: 'numeric', minute: '2-digit' }) : '';
  const stamp = (iso) => 'Prices pulled ' + new Date(iso).toLocaleString('en-US', { timeZone: 'America/New_York', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) + ' ET';
  // Each game has its own price time (`asOf`): a run that pulls only the near games keeps the others' last prices (L26).
  const dayET = (d) => d.toLocaleDateString('en-US', { timeZone: 'America/New_York', month: 'short', day: 'numeric' });
  const priceTime = (iso) => { const d = new Date(iso), t = d.toLocaleTimeString('en-US', { timeZone: 'America/New_York', hour: 'numeric', minute: '2-digit' });
    return (dayET(d) === dayET(new Date()) ? '' : dayET(d) + ', ') + t + ' ET'; };
  function stampOf(data) {
    const t = (data.games || []).map((g) => +new Date(g.asOf || data.pulledAt)), lo = Math.min(...t), hi = Math.max(...t);
    return t.length && hi - lo > 6e5 ? `Newest prices ${priceTime(hi)}, oldest ${priceTime(lo)}. Each game shows its own time` : stamp(data.pulledAt);
  }

  async function load() {
    const r = await fetch('data.json', { cache: 'no-store' });
    if (!r.ok) throw new Error('data.json ' + r.status);
    return r.json();
  }
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  // Sortable tables. Each row carries k: {columnKey: value}; nulls sort last.
  function sortRows(rows, sort) {
    return rows.slice().sort((a, b) => {
      const x = a.k[sort.key], y = b.k[sort.key];
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      const c = typeof x === 'string' ? x.localeCompare(y) : x - y;
      return sort.dir === 'asc' ? c : -c;
    });
  }
  // th[data-k] become sort buttons; data-first="asc" for text-like columns.
  function sortHeaders(tr, S, render) {
    tr.querySelectorAll('th[data-k]').forEach((th) => {
      const k = th.dataset.k;
      if (!th.dataset.label) th.dataset.label = th.textContent.trim();
      const on = S.sort.key === k;
      th.setAttribute('aria-sort', on ? (S.sort.dir === 'asc' ? 'ascending' : 'descending') : 'none');
      th.innerHTML = `<button type="button" class="sort">${th.dataset.label}<span class="arr" aria-hidden="true">${on ? (S.sort.dir === 'asc' ? ' ▲' : ' ▼') : ''}</span></button>`;
      th.querySelector('button').onclick = () => {
        S.sort = on ? { key: k, dir: S.sort.dir === 'asc' ? 'desc' : 'asc' } : { key: k, dir: th.dataset.first || 'desc' };
        render();
      };
    });
  }
  // Results page: the same summary track.py's summarize() makes, from results_plays.json rows
  // ([6 breakdown indexes, first price, true x1e4, last true x1e6, result 0/1/2/3, day, prop, …,
  // game at 23, Pinnacle CLV x1e6 or null at 24]). ROI SE clustered by game (fix A2, Dec 3, 2026;
  // files from before then have no column 23 and fall back to the prop).
  // Void plays (result 3) are left out, as they are there.
  const r4 = (x) => Math.round(x * 1e4) / 1e4;
  function cents(a) {            // profit on $10 in cents, rounded like Python (halves to even)
    if (a > 0) return Math.round(a * 10);
    const c = 100000 / -a, f = Math.floor(c), d = c - f;
    return d > 0.5 ? f + 1 : d < 0.5 ? f : f + (f % 2);
  }
  function sumPlays(rows, days) {
    rows = rows.filter((r) => r[9] !== 3);
    const n = rows.length;
    if (!n) return null;
    let w = 0, l = 0, p = 0, pc = 0, expW = 0, expP = 0, clv = 0, beat = 0;
    const by = new Map(), daily = days ? days.map(() => 0) : null, pin = [];
    for (const r of rows) {
      const a = r[6], t = r[7] / 1e4, win = a > 0 ? a / 10 : 1000 / -a;
      const c = r[8] / 1e6 - (a > 0 ? 100 / (a + 100) : -a / (-a + 100));
      clv += c; if (c > 0) beat++;
      if (r[24] != null) pin.push([r[23], r[24] / 1e6]);
      if (r[9] === 2) { p++; continue; }
      const pf = r[9] === 1 ? cents(a) : -1000;
      if (r[9] === 1) w++; else l++;
      pc += pf; expW += t; expP += t * win - (1 - t) * 10;
      const g = r[23] != null ? r[23] : r[11];
      const k = by.get(g) || [0, 0]; k[0] += pf / 100; k[1] += 10; by.set(g, k);
      if (daily) daily[r[10]] += pf;
    }
    const staked = 10 * (w + l), profit = pc / 100;
    let se = null;
    if (by.size > 1 && staked) {
      const roi = profit / staked; let ss = 0;
      for (const [pf, stk] of by.values()) ss += (pf - roi * stk) ** 2;
      se = r4(Math.sqrt(by.size / (by.size - 1) * ss) / staked);
    }
    const out = { n, w, l, p, profit, roi: staked ? r4(profit / staked) : null, roiSE: se,
      winRate: w + l ? r4(w / (w + l)) : null, expWinRate: w + l ? r4(expW / (w + l)) : null,
      expProfit: Math.round(expP * 100) / 100, clv: r4(clv / n), beatClose: r4(beat / n),
      pclv: null, pclvSE: null, pclvN: pin.length, pclvBeat: null };
    if (pin.length) {             // CLV against Pinnacle's close, SE clustered by game (as track.py)
      const mu = pin.reduce((s, x) => s + x[1], 0) / pin.length, g = new Map();
      for (const [k, x] of pin) g.set(k, (g.get(k) || 0) + x - mu);
      out.pclv = r4(mu); out.pclvBeat = r4(pin.filter((x) => x[1] > 0).length / pin.length);
      if (g.size > 1) { let ss = 0; for (const v of g.values()) ss += v * v; out.pclvSE = r4(Math.sqrt(g.size / (g.size - 1) * ss) / pin.length); }
    }
    if (daily) {
      const seen = new Set(rows.map((r) => r[10])); let run = 0; out.curve = [];
      days.forEach((d, i) => { if (seen.has(i)) { run += daily[i]; out.curve.push({ date: d, profit: run / 100 }); } });
    }
    return out;
  }
  const payout = (a) => a > 0 ? 1 + a / 100 : 1 + 100 / -a;   // decimal odds, for sorting prices
  const SPORTS = ['NFL', 'CFB', 'NBA', 'NCAAB'];
  const BOOSTS = [0, 25, 30, 50, 100];
  // Edge bar: off since Dec 27, 2026 (Ryan). Any edge above 0 is painted green again. The 2.5-point
  // bar of review item I14 (Dec 21, 2026) is withdrawn; BAR stays so one helper still decides the
  // colour everywhere (CONVENTIONS.md, "How the true probability is made").
  const BAR = 0;
  const clears = (edge) => edge > BAR;
  return { sumPlays, cents, sortRows, sortHeaders, payout, fmtOdds, pct, signedPct, money, fair, price, rungLabel, sideProbs, when, stamp, stampOf, priceTime, halves, load, esc, SPORTS, BOOSTS, BAR, clears };
})();
