"""Parse README.md into a standalone, searchable HTML viewer of all public APIs."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
OUT = ROOT / "public_apis_viewer.html"

row_re = re.compile(r"^\|\s*\[(?P<name>[^\]]+)\]\((?P<url>[^)]+)\)\s*\|(?P<rest>.*)\|?\s*$")

apis = []
category = None
for line in README.read_text(encoding="utf-8").splitlines():
    if line.startswith("### "):
        category = line[4:].strip()
        continue
    m = row_re.match(line)
    if not m or category is None:
        continue
    cells = [c.strip() for c in m.group("rest").split("|")]
    # cells: description, auth, https, cors (trailing empties ignored)
    desc = cells[0] if len(cells) > 0 else ""
    auth = cells[1].strip("`") if len(cells) > 1 else ""
    https = cells[2] if len(cells) > 2 else ""
    cors = cells[3] if len(cells) > 3 else ""
    apis.append({
        "category": category,
        "name": m.group("name").strip(),
        "url": m.group("url").strip(),
        "desc": desc,
        "auth": auth or "No",
        "https": https,
        "cors": cors,
    })

categories = sorted({a["category"] for a in apis})
data_json = json.dumps(apis, ensure_ascii=False)

html = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Public APIs Viewer</title>
<style>
  :root { --bg:#ffffff; --panel:#f6f8fa; --border:#d0d7de; --text:#1f2328; --muted:#656d76; --accent:#0969da; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--text); }
  header { position:sticky; top:0; z-index:10; background:var(--panel); border-bottom:1px solid var(--border); padding:16px 20px; }
  h1 { margin:0 0 12px; font-size:20px; }
  h1 small { color:var(--muted); font-weight:normal; font-size:14px; margin-left:8px; }
  .controls { display:flex; gap:10px; flex-wrap:wrap; align-items:center; }
  input, select { background:var(--bg); color:var(--text); border:1px solid var(--border); border-radius:6px; padding:8px 10px; font-size:14px; }
  input#q { flex:1; min-width:220px; }
  label.chk { color:var(--muted); font-size:13px; display:inline-flex; gap:5px; align-items:center; cursor:pointer; }
  main { padding:16px 20px 60px; }
  table { width:100%; border-collapse:collapse; font-size:13.5px; }
  th, td { text-align:left; padding:8px 10px; border-bottom:1px solid var(--border); vertical-align:top; }
  th { position:sticky; top:104px; background:var(--bg); color:var(--muted); font-weight:600; cursor:pointer; user-select:none; }
  tr:hover td { background:#f6f8fa; }
  a { color:var(--accent); text-decoration:none; }
  a:hover { text-decoration:underline; }
  .cat { color:var(--muted); white-space:nowrap; }
  .badge { display:inline-block; padding:2px 7px; border-radius:10px; font-size:11px; }
  .yes { background:#dafbe1; color:#1a7f37; }
  .no { background:#ffebe9; color:#cf222e; }
  .auth { background:#fff8c5; color:#9a6700; }
  .auth.none { background:#eaeef2; color:#656d76; }
  #count { color:var(--muted); font-size:13px; margin-left:auto; }
</style>
</head>
<body>
<header>
  <h1>Public APIs <small>__TOTAL__개 API · __NCAT__개 카테고리</small></h1>
  <div class="controls">
    <input id="q" type="search" placeholder="이름·설명 검색...">
    <select id="cat"><option value="">전체 카테고리</option>__CATOPTS__</select>
    <select id="auth"><option value="">전체 인증</option></select>
    <label class="chk"><input type="checkbox" id="https"> HTTPS만</label>
    <span id="count"></span>
  </div>
</header>
<main>
  <table>
    <thead><tr>
      <th data-k="category">카테고리</th>
      <th data-k="name">이름</th>
      <th data-k="desc">설명</th>
      <th data-k="auth">인증</th>
      <th data-k="https">HTTPS</th>
      <th data-k="cors">CORS</th>
    </tr></thead>
    <tbody id="rows"></tbody>
  </table>
</main>
<script>
const DATA = __DATA__;
const q=document.getElementById('q'), cat=document.getElementById('cat'),
      authSel=document.getElementById('auth'), httpsOnly=document.getElementById('https'),
      rows=document.getElementById('rows'), count=document.getElementById('count');
[...new Set(DATA.map(d=>d.auth))].sort().forEach(a=>{
  const o=document.createElement('option'); o.value=a; o.textContent=a; authSel.appendChild(o);
});
let sortK='category', sortDir=1;
const esc = s => String(s==null?'':s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safeUrl = u => /^https?:\\/\\//i.test(u||'') ? u : '#';
function badge(v,cls){ const t=(v||'').toLowerCase(); if(t==='yes')return `<span class="badge yes">Yes</span>`;
  if(t==='no')return `<span class="badge no">No</span>`; return `<span class="badge ${esc(cls)}">${esc(v||'-')}</span>`; }
function render(){
  const term=q.value.toLowerCase(), c=cat.value, a=authSel.value, h=httpsOnly.checked;
  let list=DATA.filter(d=>
    (!c||d.category===c) && (!a||d.auth===a) && (!h||d.https.toLowerCase()==='yes') &&
    (!term || d.name.toLowerCase().includes(term) || d.desc.toLowerCase().includes(term)));
  list.sort((x,y)=>{ const A=(x[sortK]||'').toLowerCase(), B=(y[sortK]||'').toLowerCase();
    return A<B?-sortDir:A>B?sortDir:0; });
  rows.innerHTML=list.map(d=>`<tr>
    <td class="cat">${esc(d.category)}</td>
    <td><a href="${esc(safeUrl(d.url))}" target="_blank" rel="noopener noreferrer">${esc(d.name)}</a></td>
    <td>${esc(d.desc)}</td>
    <td>${badge(d.auth, d.auth==='No'?'auth none':'auth')}</td>
    <td>${badge(d.https)}</td>
    <td>${badge(d.cors)}</td></tr>`).join('');
  count.textContent=`${list.length} / ${DATA.length}`;
}
document.querySelectorAll('th').forEach(th=>th.onclick=()=>{
  const k=th.dataset.k; sortDir=(sortK===k)?-sortDir:1; sortK=k; render(); });
[q,cat,authSel].forEach(el=>el.oninput=render); httpsOnly.onchange=render;
render();
</script>
</body>
</html>
"""

catopts = "".join(f'<option value="{c}">{c}</option>' for c in categories)
html = (html
        .replace("__TOTAL__", str(len(apis)))
        .replace("__NCAT__", str(len(categories)))
        .replace("__CATOPTS__", catopts)
        .replace("__DATA__", data_json))

OUT.write_text(html, encoding="utf-8")
print(f"Parsed {len(apis)} APIs across {len(categories)} categories")
print(f"Wrote {OUT}")
