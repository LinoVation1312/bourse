"""Tableau de bord HTML autonome (aucune ressource externe) et résumé Telegram."""
import json

from ..fmt import esc, pct
from .regime import REGIMES

ORDRE_REGIMES = ["hausse", "baisse", "oscillant", "calme", "inconnu"]


def html(backtest=None, paper=None):
    donnees = json.dumps({"backtest": backtest, "paper": paper, "regimes": REGIMES, "ordre_regimes": ORDRE_REGIMES},
                         ensure_ascii=False, default=float).replace("</", "<\\/")
    return GABARIT.replace("/*DONNEES*/", donnees)


def _ligne(nom, m):
    sh = f"{m['sharpe']:.2f}".replace(".", ",") if m.get("sharpe") is not None else "n/a"
    tr = f"{m['taux_reussite'] * 100:.0f} %" if m.get("taux_reussite") is not None else "n/a"
    return (f"• <b>{esc(nom)}</b> : {pct(m['rendement'])}, baisse max {pct(m['drawdown_max'])}, Sharpe {sh}, "
            f"{m['nb_trades']} trades ({tr} gagnants)")


def telegram(res, titre):
    lignes = [f"🤖 <b>{esc(titre)}</b>", "<i>Simulation uniquement : aucun ordre réel.</i>"]
    for sym, s in (res or {}).get("symboles", {}).items():
        lignes += ["", f"<b>{esc(sym)}</b> · {s.get('debut')} → {s.get('fin')} ({s.get('jours')} séances)"]
        tri = sorted(s["strategies"].items(), key=lambda kv: -kv[1]["metriques"]["rendement"])
        lignes += [_ligne(v["nom"], v["metriques"]) for _, v in tri]
    for sym, h in ((res or {}).get("hebdo_long") or {}).items():
        lignes += ["", f"<b>{esc(sym)} · stratégies à la semaine sur 10 ans</b> ({h['debut']} → {h['fin']})"]
        tri = sorted(h["strategies"].values(), key=lambda v: -v["metriques"]["rendement"])
        lignes += [_ligne(v["nom"], v["metriques"]) for v in tri]
    for g, v in ((res or {}).get("copie") or {}).get("groupes", {}).items():
        a, b = v["avec_retard"]["metriques"], v["sans_retard"]["metriques"]
        lignes.append(f"• <b>Copie {esc(g)}</b> : {pct(a['rendement'])} avec le retard réel "
                      f"({v['delai_moyen_jours']} j en moyenne), {pct(b['rendement'])} sans retard")
    return "\n".join(lignes)


def telegram_jour(nouveaux, journal_resume):
    lignes = ["📒 <b>Paper trading : séance du jour</b>", "<i>Capital virtuel, aucun ordre réel.</i>"]
    for sym, d in nouveaux.items():
        s = journal_resume["symboles"].get(sym, {})
        lignes.append(f"\n<b>{esc(sym)}</b>")
        for cle, pnl in d.items():
            st = s.get("strategies", {}).get(cle)
            if st:
                lignes.append(f"• {esc(st['nom'])} : {'+' if pnl >= 0 else '−'}{abs(pnl):.0f} $ aujourd'hui, "
                              f"{pct(st['metriques']['rendement'])} depuis le {journal_resume.get('debut')}")
        for cle, st in s.get("strategies", {}).items():
            if st.get("famille") == "semaine":
                p = st.get("position_ouverte")
                etat = f"en position depuis le {p['depuis']} (stop {p['stop']})" if p else "à plat"
                lignes.append(f"• {esc(st['nom'])} : {etat}, {pct(st['metriques']['rendement'])} depuis le "
                              f"{journal_resume.get('debut')}")
    return "\n".join(lignes)


def telegram_bilan(res, n):
    """Bilan au bout d'un mois de paper trading : classement et comparaison au buy & hold."""
    lignes = [f"🏁 <b>Bilan du paper trading : {n} séances depuis le {esc(res.get('debut'))}</b>",
              f"<i>Capital virtuel de {res.get('capital', 0):.0f} par stratégie et par indice, aucun ordre réel.</i>"]
    for sym, s in res.get("symboles", {}).items():
        st = s["strategies"]
        bh = st.get("buy_hold", {}).get("metriques", {}).get("rendement")
        tri = sorted(((k, v) for k, v in st.items() if k != "buy_hold"), key=lambda kv: -kv[1]["metriques"]["rendement"])
        lignes += ["", f"<b>{esc(sym)}</b>" + (f" · buy & hold : {pct(bh)}" if bh is not None else "")]
        for rang, (_, v) in enumerate(tri, 1):
            lignes.append(f"{rang}. " + _ligne(v["nom"], v["metriques"])[2:])
        if tri:
            meilleur = tri[0][1]
            bat = bh is not None and meilleur["metriques"]["rendement"] > bh
            lignes.append(f"→ Meilleure : {esc(meilleur['nom'])}, " + ("devant" if bat else "derrière") + " le buy & hold.")
    lignes += ["", "⚠️ Un mois, c'est une vingtaine de séances : un écart de quelques % peut venir du hasard. "
               "Garde la stratégie qui reste devant le buy & hold avec une baisse max limitée, et prolonge le test "
               "avant d'engager de l'argent réel."]
    return "\n".join(lignes)


GABARIT = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bot intraday : comparatif des stratégies</title>
<style>
.viz-root{color-scheme:light;--surface-0:#f6f6f4;--surface-1:#ffffff;--text-primary:#191919;--text-secondary:#666666;--grid:#e6e6e6;--border:#dcdcdc;
--s1:#257de0;--s2:#f47230;--s3:#00b894;--s4:#f2a600;--s5:#ee7fac;--s6:#008a17;--s7:#6a4ce2;--s8:#ec4647;--ref:#7a7a7a;
--pos:#257de0;--neg:#ec4647;--warn-bg:#fff4e0;--warn-text:#6b4600}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-0:#111111;--surface-1:#191919;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#2c2c2c;--border:#333333;
--s1:#338ced;--s2:#e76624;--s3:#00a888;--s4:#d28e05;--s5:#e24d8b;--s6:#0aac23;--s7:#9887ef;--s8:#eb6263;--ref:#9a9a9a;--pos:#338ced;--neg:#eb6263;--warn-bg:#2e2410;--warn-text:#f2c46b}}
*{box-sizing:border-box}
body{margin:0;font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
.viz-root{background:var(--surface-0);color:var(--text-primary);min-height:100vh;padding:24px}
.wrap{max-width:1180px;margin:0 auto}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:0 0 12px}
.sub{color:var(--text-secondary);margin-bottom:16px}
.warn{background:var(--warn-bg);color:var(--warn-text);padding:10px 14px;border-radius:8px;margin-bottom:16px}
.card{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:16px;margin-bottom:16px;overflow-x:auto}
.bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:16px}
.seg button{border:1px solid var(--border);background:var(--surface-1);color:var(--text-primary);padding:6px 12px;cursor:pointer;font:inherit}
.seg button:first-child{border-radius:6px 0 0 6px}.seg button:last-child{border-radius:0 6px 6px 0}
.seg button+button{border-left:none}.seg button[aria-pressed=true]{background:var(--text-primary);color:var(--surface-1)}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:6px 8px;text-align:right;border-bottom:1px solid var(--grid);white-space:nowrap}
th:first-child,td:first-child{text-align:left}th{color:var(--text-secondary);font-weight:600;font-size:12px}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:baseline}
.muted{color:var(--text-secondary)}.small{font-size:12px}
.legend{display:flex;flex-wrap:wrap;gap:4px 14px;margin:6px 0 4px;font-size:12px}
.legend label{cursor:pointer;user-select:none}.legend input{margin:0 4px 0 0;vertical-align:middle}
.chart{position:relative}.chart svg{display:block;width:100%;height:auto}
.tip{position:absolute;pointer-events:none;background:var(--surface-1);border:1px solid var(--border);border-radius:6px;padding:6px 8px;font-size:12px;box-shadow:0 2px 8px rgba(0,0,0,.15);display:none;white-space:nowrap;z-index:2}
.cell{border-radius:4px;padding:2px 6px}
select{font:inherit;padding:4px 6px;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--border);border-radius:6px}
.empty{color:var(--text-secondary);padding:12px 0}
ul.desc{margin:0;padding-left:18px}ul.desc li{margin-bottom:4px}
</style>
</head>
<body>
<div class="viz-root"><div class="wrap">
<h1>Bot intraday : comparatif des stratégies</h1>
<div class="sub" id="sous-titre"></div>
<div class="warn">Simulation uniquement : aucun ordre réel n'est passé. Les résultats passés ne garantissent rien ; frais et glissement sont inclus mais restent des estimations.</div>
<div class="bar">
 <div class="seg" id="vues"></div>
 <div class="seg" id="symboles"></div>
</div>
<div id="contenu"></div>
</div></div>
<script type="application/json" id="donnees">/*DONNEES*/</script>
<script>
const D = JSON.parse(document.getElementById('donnees').textContent);
const COUL = {orb:'--s1', ema:'--s2', retour_moyenne:'--s3', adaptative:'--s4', sem_repli:'--s5', sem_cassure:'--s6',
  sem_rebond:'--s7', sem_elan:'--s8', buy_hold:'--ref'};
const COPIE_COUL = ['--s5','--s6','--s7','--s8'];
const css = v => getComputedStyle(document.querySelector('.viz-root')).getPropertyValue(v).trim();
const fmtPct = (x, d=1) => x==null ? 'n/a' : (x>=0?'+':'−') + Math.abs(x*100).toFixed(d).replace('.', ',') + ' %';
const fmtNum = (x, d=2) => x==null ? 'n/a' : x.toFixed(d).replace('.', ',').replace('-', '−');
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let vue = D.backtest ? 'backtest' : 'paper', sym = null, masques = new Set();

function series(){
  const src = D[vue]; if(!src || !src.symboles[sym]) return [];
  const out = Object.entries(src.symboles[sym].strategies).map(([k,v]) => ({cle:k, ...v, couleur: COUL[v.base || k] || '--s8',
    ref: k==='buy_hold', variante: !!(v.base && v.base !== k)}));
  if(vue==='backtest' && src.copie){
    Object.entries(src.copie.groupes).slice(0,4).forEach(([g,v],i) => {
      out.push({cle:'copie:'+g, ...v.avec_retard, couleur: COPIE_COUL[i], copie:true});
    });
  }
  return out;
}

function boutons(){
  const vues = [['backtest','Backtest'],['paper','Paper trading']].filter(([k]) => D[k]);
  document.getElementById('vues').innerHTML = vues.map(([k,l]) => `<button aria-pressed="${k===vue}" data-v="${k}">${l}</button>`).join('');
  document.querySelectorAll('#vues button').forEach(b => b.onclick = () => {vue=b.dataset.v; sym=null; rendre();});
  const syms = D[vue] ? Object.keys(D[vue].symboles) : [];
  if(!sym || !syms.includes(sym)) sym = syms[0];
  document.getElementById('symboles').innerHTML = syms.map(s => `<button aria-pressed="${s===sym}" data-s="${s}">${esc(s)}</button>`).join('');
  document.querySelectorAll('#symboles button').forEach(b => b.onclick = () => {sym=b.dataset.s; rendre();});
}

function sousTitre(){
  const src = D[vue], s = src && src.symboles[sym];
  let t = '';
  if(vue==='backtest' && src) t = `Généré le ${esc(src.genere)} · données ${esc(src.source)}`;
  if(vue==='paper' && src) t = `Paper trading depuis le ${esc(src.debut || '—')}`;
  if(s) t += ` · ${esc(s.debut)} → ${esc(s.fin)} (${s.jours} séances${s.minutes_barre ? ', barres de '+s.minutes_barre+' min' : ''})`;
  document.getElementById('sous-titre').textContent = t.replace(/&amp;/g,'&');
}

function tableauKPI(S){
  const lignes = [...S].sort((a,b) => b.metriques.rendement - a.metriques.rendement).map(s => {
    const m = s.metriques;
    return `<tr><td><span class="sw" style="background:var(${s.couleur})"></span>${esc(s.nom)}${s.copie?' <span class="muted small">(quotidien)</span>':''}</td>
      <td>${fmtPct(m.rendement)}</td><td>${fmtPct(m.rendement_annuel)}</td><td>${fmtPct(m.drawdown_max)}</td>
      <td>${fmtNum(m.sharpe)}</td><td>${m.taux_reussite==null?'n/a':Math.round(m.taux_reussite*100)+' %'}</td>
      <td>${s.nb_trades_total ?? m.nb_trades}</td><td>${fmtNum(m.profit_factor)}</td></tr>`;
  }).join('');
  return `<div class="card"><h2>Comparatif côte à côte (du meilleur au moins bon)</h2><table><thead><tr><th>Stratégie</th><th>Rendement</th><th>Rendement annualisé</th>
  <th>Drawdown max</th><th>Sharpe</th><th>Trades gagnants</th><th>Nombre de trades</th><th>Profit factor</th></tr></thead><tbody>${lignes}</tbody></table>
  <div class="muted small" style="margin-top:8px">Sharpe calculé sur les rendements quotidiens, annualisé (√252). Profit factor = gains bruts / pertes brutes. Les variantes ont la couleur de leur stratégie de base, en pointillés.</div></div>`;
}

function graphe(id, S, valeurs, titre, fmtY){
  return `<div class="card"><h2>${titre}</h2><div class="legend" id="lg-${id}"></div><div class="chart" id="${id}"></div></div>`;
}

function dessiner(id, S, transfo, fmtY){
  const el = document.getElementById(id), lg = document.getElementById('lg-'+id);
  lg.innerHTML = S.map(s => `<label><input type="checkbox" data-k="${esc(s.cle)}" ${masques.has(s.cle)?'':'checked'}><span class="sw" style="background:var(${s.couleur})"></span>${esc(s.nom)}</label>`).join('');
  lg.querySelectorAll('input').forEach(i => i.onchange = () => {i.checked ? masques.delete(i.dataset.k) : masques.add(i.dataset.k); rendre();});
  const vis = S.filter(s => !masques.has(s.cle) && s.courbe.length);
  if(!vis.length){ el.innerHTML = '<div class="empty">Aucune donnée.</div>'; return; }
  const W = 1100, H = 320, m = {l:56, r:16, t:10, b:28};
  const pts = vis.map(s => ({s, p: transfo(s.courbe).map(([d,v]) => [new Date(d+'T00:00:00').getTime(), v])}));
  const xs = pts.flatMap(o => o.p.map(p => p[0])), ys = pts.flatMap(o => o.p.map(p => p[1]));
  let x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  if(x1===x0) x1 = x0 + 864e5; const pad = (y1-y0)*0.06 || 1; y0 -= pad; y1 += pad;
  const X = x => m.l + (x-x0)/(x1-x0)*(W-m.l-m.r), Y = y => H-m.b - (y-y0)/(y1-y0)*(H-m.t-m.b);
  const ticks = 5, gy = [];
  for(let i=0;i<=ticks;i++){ const v = y0 + (y1-y0)*i/ticks; gy.push(`<line x1="${m.l}" x2="${W-m.r}" y1="${Y(v)}" y2="${Y(v)}" stroke="${css('--grid')}"/><text x="${m.l-6}" y="${Y(v)+4}" text-anchor="end" font-size="11" fill="${css('--text-secondary')}">${fmtY(v)}</text>`); }
  const gx = []; for(let i=0;i<=5;i++){ const t = x0 + (x1-x0)*i/5, d = new Date(t); gx.push(`<text x="${X(t)}" y="${H-8}" text-anchor="middle" font-size="11" fill="${css('--text-secondary')}">${d.toLocaleDateString('fr-FR',{month:'short',year:'2-digit'})}</text>`); }
  const lignes = pts.map(o => `<path d="${o.p.map((p,i) => (i?'L':'M')+X(p[0]).toFixed(1)+','+Y(p[1]).toFixed(1)).join('')}" fill="none" stroke="${css(o.s.couleur)}" stroke-width="2" ${o.s.ref?'stroke-dasharray="6 4"':(o.s.variante?'stroke-dasharray="2 3"':(o.s.copie?'stroke-dasharray="9 3 2 3"':''))} stroke-linejoin="round"/>`).join('');
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(id)}">${gy.join('')}${gx.join('')}${lignes}<line id="${id}-x" y1="${m.t}" y2="${H-m.b}" stroke="${css('--text-secondary')}" stroke-width="1" visibility="hidden"/><rect x="${m.l}" y="${m.t}" width="${W-m.l-m.r}" height="${H-m.t-m.b}" fill="transparent" id="${id}-hit"/></svg><div class="tip" id="${id}-tip"></div>`;
  const svg = el.querySelector('svg'), hit = document.getElementById(id+'-hit'), vl = document.getElementById(id+'-x'), tip = document.getElementById(id+'-tip');
  hit.addEventListener('mousemove', ev => {
    const r = svg.getBoundingClientRect(), sx = (ev.clientX - r.left) * W / r.width, t = x0 + (sx-m.l)/(W-m.l-m.r)*(x1-x0);
    vl.setAttribute('x1', sx); vl.setAttribute('x2', sx); vl.setAttribute('visibility','visible');
    const rows = pts.map(o => { let best = o.p[0]; for(const p of o.p){ if(Math.abs(p[0]-t) < Math.abs(best[0]-t)) best = p; } return [o.s, best]; })
      .sort((a,b) => b[1][1]-a[1][1]);
    tip.innerHTML = `<div class="muted">${new Date(rows[0][1][0]).toLocaleDateString('fr-FR')}</div>` + rows.map(([s,p]) => `<div><span class="sw" style="background:var(${s.couleur})"></span>${esc(s.nom)} : <b>${fmtY(p[1])}</b></div>`).join('');
    tip.style.display = 'block';
    const left = (ev.clientX - r.left) + 14; tip.style.left = Math.min(left, r.width - tip.offsetWidth - 4) + 'px'; tip.style.top = '10px';
  });
  hit.addEventListener('mouseleave', () => { tip.style.display='none'; vl.setAttribute('visibility','hidden'); });
}

const base100 = c => c.length ? c.map(([d,v]) => [d, v / (D[vue].capital || 10000) * 100]) : [];
const drawdown = c => { let pic = -Infinity; return c.map(([d,v]) => { pic = Math.max(pic, v); return [d, (v/pic - 1)*100]; }); };

function cellule(x, max){
  if(x==null) return '<td class="muted">—</td>';
  const a = Math.min(1, Math.abs(x)/(max||1)) * 0.35, c = x>=0 ? css('--pos') : css('--neg');
  const hex = Math.round(a*255).toString(16).padStart(2,'0');
  return `<td><span class="cell" style="background:${c}${hex}">${fmtPct(x, 2)}</span></td>`;
}

function regimes(S){
  const src = D[vue].symboles[sym], cpt = src.compte_regimes || {}, ordre = D.ordre_regimes.filter(r => cpt[r]);
  if(!ordre.length) return '';
  const tot = ordre.reduce((a,r) => a+cpt[r], 0);
  const entete = ordre.map(r => `<th>${esc(D.regimes[r])}<br><span class="muted">${cpt[r]} j (${Math.round(cpt[r]/tot*100)} %)</span></th>`).join('');
  const max = Math.max(...S.flatMap(s => ordre.map(r => Math.abs((s.par_regime[r]||{}).rendement||0))));
  const lignes = S.map(s => `<tr><td><span class="sw" style="background:var(${s.couleur})"></span>${esc(s.nom)}</td>` +
    ordre.map(r => { const o = s.par_regime[r]; if(!o) return '<td class="muted">—</td>';
      const c = cellule(o.rendement, max);
      return c.replace('</span></td>', `</span><div class="muted small">${o.trades} trades${o.taux_reussite!=null?', '+Math.round(o.taux_reussite*100)+' % gagnants':''}</div></td>`); }).join('') + '</tr>').join('');
  return `<div class="card"><h2>Détail par régime de marché</h2><div class="muted small" style="margin-bottom:8px">Contribution de chaque type de journée au rendement (en % du capital de départ). Régime déterminé après coup avec l'ATR, la volatilité 5 min, l'ADX et la pente de la VWAP.</div>
  <table><thead><tr><th>Stratégie</th>${entete}</tr></thead><tbody>${lignes}</tbody></table></div>`;
}

function copie(){
  const c = vue==='backtest' && D.backtest && D.backtest.copie;
  if(!c) return '';
  const g = Object.entries(c.groupes);
  const err = (c.erreurs||[]).map(e => `<li>${esc(e)}</li>`).join('');
  if(!g.length) return `<div class="card"><h2>Copy-trading</h2><div class="empty">Aucune source de copy-trading active.</div>${err?'<ul class="small muted">'+err+'</ul>':''}</div>`;
  const lignes = g.map(([n,v],i) => `<tr><td>${i<4?`<span class="sw" style="background:var(${COPIE_COUL[i]})"></span>`:''}${esc(n)}</td><td>${esc(v.source)}</td><td>${v.nb_evenements}</td>
    <td>${v.delai_moyen_jours ?? 'n/a'} j</td><td>${fmtPct(v.avec_retard.metriques.rendement)}</td><td>${fmtPct(v.sans_retard.metriques.rendement)}</td>
    <td>${fmtPct(-v.cout_du_retard)}</td><td>${fmtPct(v.avec_retard.metriques.drawdown_max)}</td><td>${fmtNum(v.avec_retard.metriques.sharpe)}</td></tr>`).join('');
  return `<div class="card"><h2>Copy-trading : l'effet du retard de publication</h2>
  <div class="muted small" style="margin-bottom:8px">« Avec retard » = achat à l'ouverture qui suit la publication (ce qui est réellement faisable). « Sans retard » = achat le lendemain de l'opération du trader (théorique). Portefeuilles quotidiens, ligne plafonnée à ${Math.round((D.backtest.reglages_copie||{}).poids_max_ligne*100||10)} % du capital, stop par ligne.</div>
  <table><thead><tr><th>Trader / fonds</th><th>Source</th><th>Publications</th><th>Retard moyen</th><th>Rendement avec retard</th><th>Sans retard</th><th>Effet du retard</th><th>Drawdown max</th><th>Sharpe</th></tr></thead><tbody>${lignes}</tbody></table>
  ${err?'<div class="small muted" style="margin-top:8px">Sources ignorées :</div><ul class="small muted">'+err+'</ul>':''}</div>`;
}

function hebdoLong(){
  const h = vue==='backtest' && D.backtest && D.backtest.hebdo_long && D.backtest.hebdo_long[sym];
  if(!h) return '';
  const L = Object.entries(h.strategies).sort((a,b) => b[1].metriques.rendement - a[1].metriques.rendement);
  const lignes = L.map(([k,v]) => { const m = v.metriques; return `<tr><td><span class="sw" style="background:var(${COUL[v.base||k]||'--ref'})"></span>${esc(v.nom)}</td>
    <td>${fmtPct(m.rendement)}</td><td>${fmtPct(m.rendement_annuel)}</td><td>${fmtPct(m.drawdown_max)}</td><td>${fmtNum(m.sharpe)}</td>
    <td>${m.taux_reussite==null?'n/a':Math.round(m.taux_reussite*100)+' %'}</td><td>${m.nb_trades}</td></tr>`; }).join('');
  return `<div class="card"><h2>Stratégies à la semaine sur 10 ans (${esc(h.debut)} → ${esc(h.fin)})</h2>
  <div class="muted small" style="margin-bottom:8px">Plus de recul que les 2 ans de l'intraday : barres journalières Yahoo, même gestion du risque.</div>
  <table><thead><tr><th>Stratégie</th><th>Rendement</th><th>Rendement annualisé</th><th>Drawdown max</th><th>Sharpe</th><th>Trades gagnants</th><th>Nombre de trades</th></tr></thead><tbody>${lignes}</tbody></table></div>`;
}

function trades(S){
  const opts = S.filter(s => s.trades && s.trades.length).map(s => `<option value="${esc(s.cle)}">${esc(s.nom)}</option>`).join('');
  if(!opts) return '';
  return `<div class="card"><h2>Derniers trades (30 plus récents)</h2><select id="choix-trades">${opts}</select><div id="liste-trades" style="margin-top:8px"></div></div>`;
}

function listeTrades(S){
  const sel = document.getElementById('choix-trades'); if(!sel) return;
  const aff = () => {
    const s = S.find(x => x.cle === sel.value), t = s.trades.slice(-30).reverse();
    document.getElementById('liste-trades').innerHTML = `<table><thead><tr><th>Entrée</th><th>Sortie</th><th>Sens</th><th>Qté</th><th>Prix entrée</th><th>Prix sortie</th><th>P&amp;L</th><th>R</th><th>Pourquoi</th><th>Régime</th></tr></thead><tbody>` +
      t.map(x => `<tr><td>${esc((x.ticker?x.ticker+' · ':'')+String(x.entree).slice(0,16))}</td><td>${esc(String(x.sortie).slice(0,16))}</td><td>${x.sens>0?'achat':'vente'}</td><td>${x.qte}</td>
      <td>${fmtNum(x.prix_entree)}</td><td>${fmtNum(x.prix_sortie)}</td><td>${fmtNum(x.pnl)} $</td><td>${fmtNum(x.r)}</td>
      <td class="small">${esc(x.motif_entree)} → ${esc(x.motif_sortie)}</td><td class="small">${esc(D.regimes[x.regime]||'')}</td></tr>`).join('') + '</tbody></table>';
  };
  sel.onchange = aff; aff();
}

function descriptions(S){
  const l = S.filter(s => s.description).map(s => `<li><b>${esc(s.nom)}</b> : ${esc(s.description)}</li>`).join('');
  const r = D[vue].risque;
  const risque = r ? `<p class="small muted">Risque commun : ${(r.risque_par_trade*100).toFixed(1).replace('.',',')} % du capital par trade, perte max ${(r.perte_max_jour*100).toFixed(1).replace('.',',')} %/jour, tout est clôturé ${r.minutes_avant_cloture} min avant la fin de séance, frais ${r.frais_ordre} $/ordre, glissement ${r.glissement_bps} pb.</p>` : '';
  return l ? `<div class="card"><h2>Règles des stratégies</h2><ul class="desc small">${l}</ul>${risque}</div>` : '';
}

function rendre(){
  boutons(); sousTitre();
  const c = document.getElementById('contenu');
  if(!D[vue] || !sym){ c.innerHTML = '<div class="card empty">Pas encore de résultats pour cette vue.</div>'; return; }
  const S = series();
  c.innerHTML = tableauKPI(S) + graphe('courbe', S, null, 'Courbe de capital (base 100)') + graphe('dd', S, null, 'Drawdown (baisse depuis le plus haut, en %)') + regimes(S) + hebdoLong() + copie() + trades(S) + descriptions(S);
  dessiner('courbe', S, base100, v => v.toFixed(0));
  dessiner('dd', S, drawdown, v => v.toFixed(1).replace('.', ',') + ' %');
  listeTrades(S);
}
rendre();
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', rendre);
</script>
</body>
</html>
"""
