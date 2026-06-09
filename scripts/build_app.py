"""Build an extensible, TREE-structured Public APIs viewer from multiple GitHub sources.

Hierarchy:  그룹(대분류)  →  출처(GitHub repo/file)  →  카테고리  →  API

Outputs (data and presentation are separated, so a future web app can reuse the data):
  - viewer/data.json        : structured data, the single source of truth for any frontend
  - public_apis_app.html    : self-contained tree viewer (embeds data.json; works on file://)

To add data: append to viewer/sources.json (a source) and/or its "groups" list. No code change.

Usage:
  python scripts/build_app.py            # fetch each source from GitHub, then build
  python scripts/build_app.py --no-fetch  # build from already-fetched refs (offline)
"""
import json
import re
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "viewer" / "sources.json"
DATA_OUT = ROOT / "viewer" / "data.json"
HTML_OUT = ROOT / "public_apis_app.html"

ROW_RE = re.compile(r"^\|\s*\[(?P<name>[^\]]+)\]\((?P<url>[^)]+)\)\s*\|(?P<rest>.*)$")
CALL_RE = re.compile(r"\[[^\]]*\]\((?P<url>[^)]+)\)")  # extract URL from a "호출하기" button cell


def git(*args):
    p = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True)
    return p.returncode == 0, p.stdout.decode("utf-8", "replace")


def owner_of(git_url):
    m = re.search(r"github\.com[:/]+([^/]+)/", git_url)
    return m.group(1) if m else re.sub(r"\W+", "_", git_url)


def existing_remotes():
    ok, out = git("remote", "-v")
    url2name = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            url2name[parts[1].rstrip("/")] = parts[0]
    return url2name


def ensure_remote(git_url, fetch):
    url2name = existing_remotes()
    name = url2name.get(git_url.rstrip("/"))
    if not name:
        name = owner_of(git_url)
        if name in url2name.values():
            name += "_src"
        git("remote", "add", name, git_url)
        fetch = True
    if fetch:
        ok, _ = git("fetch", "--quiet", name)
        if not ok:
            print(f"  ! fetch failed for {name} (using cached refs if any)")
    return name


def parse(md, columns):
    rows, category = [], None
    for line in md.splitlines():
        if line.startswith("### "):
            category = line[4:].strip()
            continue
        m = ROW_RE.match(line)
        if not m or category is None:
            continue
        cells = [c.strip() for c in m.group("rest").split("|")]
        rec = {"category": category, "name": m.group("name").strip(),
               "url": m.group("url").strip(),
               "desc": "", "auth": "", "https": "", "cors": "", "call": ""}
        for i, key in enumerate(columns):
            val = cells[i] if i < len(cells) else ""
            if key == "auth":
                val = val.strip("`").strip()
            elif key == "call":
                cm = CALL_RE.search(val)
                val = cm.group("url") if cm else ""
            rec[key] = val
        rows.append(rec)
    return rows


def build_source_tree(rows):
    """Group a source's rows into sorted categories -> apis."""
    by_cat = {}
    for r in rows:
        by_cat.setdefault(r["category"], []).append(r)
    cats = []
    for name in sorted(by_cat):
        apis = sorted(by_cat[name], key=lambda r: r["name"].lower())
        apis = [{k: a[k] for k in ("name", "url", "desc", "auth", "https", "cors")} for a in apis]
        cats.append({"name": name, "count": len(apis), "apis": apis})
    return cats


def main():
    fetch = "--no-fetch" not in sys.argv
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))

    group_defs = cfg.get("groups") or [{"id": "all", "label": "전체"}]
    group_order = {g["id"]: i for i, g in enumerate(group_defs)}
    groups = {g["id"]: {"id": g["id"], "label": g["label"], "count": 0, "sources": []}
              for g in group_defs}
    default_gid = group_defs[0]["id"]

    total = 0
    for s in cfg["sources"]:
        print(f"- [{s.get('group','-')}] {s['id']}: {s['label']}")
        remote = ensure_remote(s["git_url"], fetch)
        ok, md = git("show", f"{remote}/{s['branch']}:{s['file']}")
        if not ok:
            print(f"  ! could not read {s['file']} @ {remote}/{s['branch']} — skipped")
            continue
        rows = parse(md, s["columns"])
        cats = build_source_tree(rows)
        gid = s.get("group") if s.get("group") in groups else default_gid
        groups[gid]["sources"].append({
            "id": s["id"], "label": s["label"], "count": len(rows),
            "repo": s["git_url"], "branch": s["branch"], "file": s["file"],
            "categories": cats,
        })
        groups[gid]["count"] += len(rows)
        total += len(rows)
        print(f"  {len(rows)} APIs / {len(cats)} categories")

    ordered_groups = [groups[g["id"]] for g in sorted(group_defs, key=lambda g: group_order[g["id"]])]
    ordered_groups = [g for g in ordered_groups if g["sources"]]

    data = {"title": cfg.get("title", "Public APIs Explorer"),
            "total": total, "groups": ordered_groups}

    DATA_OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # Embed data.json into the standalone viewer, escaping any sequence that could
    # break out of the <script> tag (source data is from external repos = untrusted).
    payload_json = (json.dumps(data, ensure_ascii=False)
                    .replace("</", "<\\/")
                    .replace("<!--", "<\\!--")
                    .replace(" ", "\\u2028")
                    .replace(" ", "\\u2029"))
    HTML_OUT.write_text(TEMPLATE.replace("__PAYLOAD__", payload_json), encoding="utf-8")

    print(f"\nTotal: {total} APIs · {len(ordered_groups)} groups")
    print(f"Wrote {DATA_OUT}")
    print(f"Wrote {HTML_OUT}")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Public APIs Explorer</title>
<style>
  :root { --bg:#ffffff; --panel:#f6f8fa; --border:#d0d7de; --text:#1f2328; --muted:#656d76; --accent:#0969da; --sel:#ddf4ff; }
  * { box-sizing:border-box; }
  html,body { height:100%; margin:0; }
  body { font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Malgun Gothic",sans-serif; background:var(--bg); color:var(--text); display:flex; flex-direction:column; }
  header { background:var(--panel); border-bottom:1px solid var(--border); padding:12px 18px; }
  header h1 { margin:0; font-size:18px; }
  header h1 small { color:var(--muted); font-weight:normal; font-size:13px; margin-left:8px; }
  .layout { flex:1; display:flex; min-height:0; }
  aside { width:300px; min-width:220px; border-right:1px solid var(--border); overflow:auto; padding:10px 6px; background:#fbfcfd; }
  aside ul { list-style:none; margin:0; padding:0; }
  aside li > .row { display:flex; align-items:center; gap:4px; padding:4px 6px; border-radius:6px; cursor:pointer; font-size:13.5px; white-space:nowrap; }
  aside li > .row:hover { background:#eef1f4; }
  aside li > .row.active { background:var(--sel); font-weight:600; }
  .twist { width:14px; display:inline-block; color:var(--muted); font-size:11px; }
  .num { color:var(--accent); font-variant-numeric:tabular-nums; font-size:12px; margin-right:5px; min-width:34px; }
  .cnt { color:var(--muted); font-size:11px; margin-left:auto; padding-left:8px; }
  .g-label { font-weight:700; }
  .s-label { } .c-label { color:#444; }
  ul.children { padding-left:14px; }
  ul.collapsed { display:none; }
  section { flex:1; display:flex; flex-direction:column; min-width:0; }
  .toolbar { padding:10px 16px; border-bottom:1px solid var(--border); display:flex; gap:10px; align-items:center; }
  #crumb { color:var(--muted); font-size:13px; }
  #crumb b { color:var(--text); }
  input#q { flex:1; max-width:360px; background:var(--bg); color:var(--text); border:1px solid var(--border); border-radius:6px; padding:7px 9px; font-size:14px; }
  .tablewrap { overflow:auto; flex:1; }
  table { width:100%; border-collapse:collapse; font-size:13.5px; }
  th, td { text-align:left; padding:8px 12px; border-bottom:1px solid var(--border); vertical-align:top; }
  th { position:sticky; top:0; background:var(--bg); color:var(--muted); font-weight:600; cursor:pointer; user-select:none; }
  tr:hover td { background:#f6f8fa; }
  a { color:var(--accent); text-decoration:none; } a:hover { text-decoration:underline; }
  .cat { color:var(--muted); white-space:nowrap; }
  .badge { display:inline-block; padding:2px 7px; border-radius:10px; font-size:11px; }
  .yes { background:#dafbe1; color:#1a7f37; } .no { background:#ffebe9; color:#cf222e; }
  .auth { background:#fff8c5; color:#9a6700; } .auth.none { background:#eaeef2; color:#656d76; }
  #count { color:var(--muted); font-size:13px; margin-left:auto; }
</style>
</head>
<body>
<header><h1 id="title"></h1></header>
<div class="layout">
  <aside id="tree"></aside>
  <section>
    <div class="toolbar">
      <span id="crumb"></span>
      <input id="q" type="search" placeholder="현재 선택 범위에서 검색...">
      <span id="count"></span>
    </div>
    <div class="tablewrap">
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
    </div>
  </section>
</div>
<script>
const P = __PAYLOAD__;
const $ = id => document.getElementById(id);
const esc = s => String(s==null?'':s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safeUrl = u => /^https?:\/\//i.test(u||'') ? u : '#';

// Flatten the tree once for table/search; keep group/source/category labels on each row.
const FLAT = [];
P.groups.forEach(g => g.sources.forEach(s => s.categories.forEach(c => c.apis.forEach(a =>
  FLAT.push(Object.assign({gid:g.id, sid:s.id, group:g.label, source:s.label, category:c.name}, a))))));

$('title').innerHTML = esc(P.title) + ' <small>' + P.total + '개 API · ' +
  P.groups.map(g => esc(g.label) + ' ' + g.count).join(' · ') + '</small>';

let sel = {gid:null, sid:null, cat:null};   // current tree selection (null = 전체)
let sortK='name', sortDir=1;

// ---- tree ----
function node(num, label, cls, cnt, onClick, hasChildren, expanded){
  const li=document.createElement('li');
  const row=document.createElement('div'); row.className='row';
  const tw=document.createElement('span'); tw.className='twist';
  tw.textContent = hasChildren ? (expanded?'▾':'▸') : '';
  if(num){ const n=document.createElement('span'); n.className='num'; n.textContent=num; row.appendChild(tw); row.appendChild(n); }
  else row.appendChild(tw);
  const lb=document.createElement('span'); lb.className=cls; lb.textContent=label;
  const c=document.createElement('span'); c.className='cnt'; c.textContent=cnt;
  row.appendChild(lb); row.appendChild(c);
  row.onclick=onClick; li.appendChild(row); li._row=row; li._twist=tw;
  return li;
}
function buildTree(){
  const tree=$('tree'); tree.innerHTML='';
  const root=document.createElement('ul');
  const all=node('','전체 보기','g-label',P.total,()=>select({}),false,false);
  root.appendChild(all);
  P.groups.forEach((g, gi) => {
    const gn = String(gi+1);                                 // 1, 2, 3
    const gKids=document.createElement('ul'); gKids.className='children';
    const gLi=node(gn, g.label,'g-label',g.count,e=>{toggle(gLi,gKids);select({gid:g.id});},true,true);
    g.sources.forEach((s, si) => {
      const sn = gn+'.'+(si+1);                              // 1.1, 1.2
      const sKids=document.createElement('ul'); sKids.className='children collapsed';
      const sLi=node(sn, s.label,'s-label',s.count,e=>{toggle(sLi,sKids);select({gid:g.id,sid:s.id});},true,false);
      s.categories.forEach((c, ci) => {
        const cn = sn+'.'+(ci+1);                            // 1.1.1, 1.1.2
        const cLi=node(cn, c.name,'c-label',c.count,e=>select({gid:g.id,sid:s.id,cat:c.name}),false,false);
        cLi.dataset.key=g.id+'|'+s.id+'|'+c.name; sKids.appendChild(cLi);
      });
      sLi.appendChild(sKids); sLi.dataset.key=g.id+'|'+s.id; gKids.appendChild(sLi);
    });
    gLi.appendChild(gKids); gLi.dataset.key=g.id; root.appendChild(gLi);
  });
  tree.appendChild(root);
}
function toggle(li, kids){
  const open=kids.classList.toggle('collapsed')===false;
  li._twist.textContent = open ? '▾' : '▸';
}
function markActive(){
  document.querySelectorAll('aside .row').forEach(r=>r.classList.remove('active'));
  const key = sel.cat ? sel.gid+'|'+sel.sid+'|'+sel.cat : sel.sid ? sel.gid+'|'+sel.sid : sel.gid || null;
  if(key){ const li=document.querySelector('aside li[data-key="'+CSS.escape(key)+'"]'); if(li) li._row.classList.add('active'); }
}

// ---- selection + table ----
function select(s){ sel={gid:s.gid||null, sid:s.sid||null, cat:s.cat||null}; markActive(); render(); }
function crumb(){
  const parts=['<span>'+ (sel.gid?'<a href="#" onclick="select({});return false">전체</a>':'<b>전체</b>') +'</span>'];
  if(sel.gid){ const g=P.groups.find(x=>x.id===sel.gid);
    parts.push(sel.sid? '<a href="#" onclick=\'select({gid:"'+g.id+'"});return false\'>'+esc(g.label)+'</a>' : '<b>'+esc(g.label)+'</b>');
    if(sel.sid){ const s=g.sources.find(x=>x.id===sel.sid);
      parts.push(sel.cat? '<a href="#" onclick=\'select({gid:"'+g.id+'",sid:"'+s.id+'"});return false\'>'+esc(s.label)+'</a>' : '<b>'+esc(s.label)+'</b>');
      if(sel.cat) parts.push('<b>'+esc(sel.cat)+'</b>'); } }
  $('crumb').innerHTML = parts.join(' <span style="color:#aaa">/</span> ');
}
function badge(v){ const t=(v||'').toLowerCase();
  if(t==='yes'||t==='true') return '<span class="badge yes">Yes</span>';
  if(t==='no'||t==='false') return '<span class="badge no">No</span>';
  if(!v) return '<span class="cat">-</span>';
  return '<span class="badge auth'+(/^(no|없음|none|✕)$/i.test(v)?' none':'')+'">'+esc(v)+'</span>'; }
function render(){
  crumb();
  const term=$('q').value.toLowerCase();
  let list=FLAT.filter(d=>
    (!sel.gid||d.gid===sel.gid) && (!sel.sid||d.sid===sel.sid) && (!sel.cat||d.category===sel.cat) &&
    (!term || d.name.toLowerCase().includes(term) || (d.desc||'').toLowerCase().includes(term)));
  list.sort((x,y)=>{ const A=(x[sortK]||'').toLowerCase(), B=(y[sortK]||'').toLowerCase();
    return A<B?-sortDir:A>B?sortDir:0; });
  $('rows').innerHTML=list.map(d=>'<tr>'+
    '<td class="cat">'+esc(d.category)+'</td>'+
    '<td><a href="'+esc(safeUrl(d.url))+'" target="_blank" rel="noopener noreferrer">'+esc(d.name)+'</a></td>'+
    '<td>'+esc(d.desc)+'</td>'+
    '<td>'+badge(d.auth)+'</td>'+
    '<td>'+badge(d.https)+'</td>'+
    '<td>'+badge(d.cors)+'</td></tr>').join('');
  $('count').textContent=list.length+' / '+FLAT.length;
}
window.select=select;
document.querySelectorAll('th').forEach(th=>th.onclick=()=>{
  const k=th.dataset.k; sortDir=(sortK===k)?-sortDir:1; sortK=k; render(); });
$('q').oninput=render;
buildTree(); select({});
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
