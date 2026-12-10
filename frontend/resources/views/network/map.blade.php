<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>NetMap</title>
<meta name="csrf-token" content="{{ csrf_token() }}">
<script src="https://unpkg.com/cytoscape@3.30.2/dist/cytoscape.min.js"></script>
<script src="https://unpkg.com/dagre@0.8.5/dist/dagre.min.js"></script>
<script src="https://unpkg.com/cytoscape-dagre@2.5.0/cytoscape-dagre.js"></script>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css">
<style>
:root{
  --bg:#f4f6fb; --panel:#fff; --line:#e3e7ef; --fg:#1c2233; --muted:#6b7280;
  --accent:#2563eb; --rx:#16a34a; --down:#dc2626;
  --sidebar:#111827; --sidebar-fg:#e5e7eb;
}
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--fg);height:100vh;display:grid;grid-template-columns:220px 1fr 320px;grid-template-rows:60px 1fr}
/* Full-page mode — hides sidebar + side panel, canvas fills viewport */
body.is-fullpage {
    grid-template-columns: 0 1fr 0 !important;
    grid-template-rows: 0 1fr !important;
}
body.is-fullpage .sidebar,
body.is-fullpage .side-panel {
    display: none !important;
}
body.is-fullpage .topbar {
    display: none !important;
}
body.is-fullpage .canvas-wrap {
    padding: 0;
    grid-row: 1 / 3 !important;
    grid-column: 1 / 4 !important;
}
body.is-fullpage .panel {
    border-radius: 0;
    border: none;
}
#fullpageExit {
    display: none;
    position: fixed;
    bottom: 16px;
    right: 16px;
    background: #111827;
    color: #fff;
    padding: 8px 14px;
    border-radius: 6px;
    font-size: 12px;
    z-index: 999;
    cursor: pointer;
    box-shadow: 0 4px 12px rgba(0,0,0,0.15);
}
body.is-fullpage #fullpageExit {
    display: block;
}

.sidebar{grid-row:1/3;background:var(--sidebar);color:var(--sidebar-fg);padding:16px 0;display:flex;flex-direction:column;gap:4px}
.brand{display:flex;align-items:center;gap:10px;padding:0 20px 20px;font-size:18px;font-weight:600;color:#fff}
.brand i{color:var(--accent)}
.nav-item{display:flex;align-items:center;gap:12px;padding:10px 20px;color:var(--sidebar-fg);text-decoration:none;font-size:14px;border-left:3px solid transparent}
.nav-item.active{background:rgba(37,99,235,.15);border-left-color:var(--accent);color:#fff}
.nav-item .badge{margin-left:auto;background:var(--down);color:#fff;font-size:11px;border-radius:10px;padding:1px 7px}
.topbar{grid-column:2/4;background:var(--panel);border-bottom:1px solid var(--line);display:flex;align-items:center;gap:16px;padding:0 24px}
.status-dot{width:10px;height:10px;border-radius:50%;background:var(--rx);display:inline-block}
.title{font-size:16px;font-weight:600;display:flex;align-items:center;gap:10px}
.subtitle{color:var(--muted);font-size:13px;padding-left:16px;border-left:1px solid var(--line)}
.user{display:flex;align-items:center;gap:8px;font-size:13px;font-weight:500;margin-left:auto}
.user .avatar{width:32px;height:32px;border-radius:50%;background:var(--accent);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:600}
.canvas-wrap{position:relative;padding:16px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;height:100%;overflow:hidden;position:relative}
.toolbar{position:absolute;top:16px;left:16px;right:16px;display:flex;gap:8px;z-index:10}
.btn{display:inline-flex;align-items:center;gap:8px;padding:9px 14px;border-radius:8px;border:1px solid var(--line);background:#fff;color:var(--fg);font:inherit;font-size:13px;cursor:pointer}
.btn.primary{background:var(--accent);color:#fff;border-color:var(--accent);font-weight:600}
.tools-right{margin-left:auto;display:flex;gap:8px}
.icon-btn{width:36px;height:36px;display:inline-flex;align-items:center;justify-content:center;border-radius:8px;border:1px solid var(--line);background:#fff;cursor:pointer}
#cy{position:absolute;inset:0}
.legend{position:absolute;bottom:16px;left:16px;background:#fff;border:1px solid var(--line);border-radius:8px;padding:10px 14px;font-size:12px;line-height:1.8}
.legend .row{display:flex;align-items:center;gap:8px}
.legend .dot{width:10px;height:10px;border-radius:50%}
.side-panel{background:var(--panel);border-left:1px solid var(--line);padding:20px;overflow-y:auto}
.tabs{display:flex;gap:20px;border-bottom:1px solid var(--line);margin-bottom:16px}
.tab{padding:8px 0;font-size:13px;color:var(--muted);cursor:pointer;border-bottom:2px solid transparent;font-weight:500}
.tab.active{color:var(--accent);border-bottom-color:var(--accent)}
.device-card{border:1px solid var(--line);border-radius:10px;padding:14px;display:flex;gap:12px;align-items:flex-start;margin-bottom:16px}
.device-icon{width:48px;height:48px;border-radius:10px;background:linear-gradient(135deg,#2563eb,#1e40af);display:flex;align-items:center;justify-content:center;color:#fff;font-size:20px;flex-shrink:0}
.device-meta h3{margin:0 0 4px;font-size:15px;display:flex;align-items:center;gap:8px}
.device-meta .status{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--rx);font-weight:500}
.device-meta .status::before{content:'';width:8px;height:8px;border-radius:50%;background:currentColor}
.device-meta p{margin:6px 0 0;font-size:12px;color:var(--muted);line-height:1.6}
.section-title{font-size:13px;font-weight:600;margin:20px 0 10px}
.iface{display:flex;justify-content:space-between;align-items:center;padding:8px 12px;border:1px solid var(--line);border-radius:8px;font-size:12px;margin-bottom:6px}
.iface .up{color:var(--rx)}
.quick{border:1px solid var(--line);border-radius:8px;padding:10px 12px;font-size:12px;display:flex;align-items:center;gap:10px;margin-bottom:6px;cursor:pointer}
.quick.primary{background:var(--accent);color:#fff;border-color:var(--accent)}
.muted{color:var(--muted)}
</style>
</head>
<body>

<aside class="sidebar">
  <div class="brand"><i class="fa-solid fa-share-nodes"></i> NetMap</div>
  <a class="nav-item active" href="#"><i class="fa-solid fa-diagram-project"></i> Network Map</a>
  <a class="nav-item" href="#"><i class="fa-solid fa-server"></i> Devices</a>
  <a class="nav-item" href="#" onclick="document.getElementById('addForm').style.display='block';return false;"><i class="fa-solid fa-plus"></i> Add Device</a>
  <a class="nav-item" href="#"><i class="fa-solid fa-bell"></i> Alerts <span class="badge">3</span></a>
</aside>

<header class="topbar">
  <div class="title"><span class="status-dot"></span> Live Network Map</div>
  <div class="subtitle" id="clock"></div>
  <div class="user"><div class="avatar">M</div> Muslim</div>
</header>

<div class="canvas-wrap">
  <div class="panel">
    <div class="toolbar">
      <button class="btn primary" onclick="document.getElementById('addForm').style.display='block'"><i class="fa-solid fa-plus"></i> Add Device</button>
      <button class="btn" onclick="relayout()"><i class="fa-solid fa-wand-magic-sparkles"></i> Auto Layout</button>
      <button class="btn" onclick="loadTopology()"><i class="fa-solid fa-rotate"></i> Refresh</button>
      <div class="tools-right">
        <button class="icon-btn" id="expandBtn" onclick="toggleFullpage()" title="Full page"><i class="fa-solid fa-expand"></i></button>
        <button class="icon-btn" onclick="cy.zoom(cy.zoom()*1.2)"><i class="fa-solid fa-plus"></i></button>
        <button class="icon-btn" onclick="cy.zoom(cy.zoom()/1.2)"><i class="fa-solid fa-minus"></i></button>
      </div>
    </div>
    <div id="cy"></div>
    <div id="linkPopup" style="
        position:absolute; bottom:16px; right:16px;
        background:#fff; border:1px solid var(--line);
        border-radius:10px; padding:14px;
        width:280px; font-size:12px;
        box-shadow:0 8px 24px rgba(0,0,0,0.10);
        display:none; z-index:30;
    ">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
        <strong id="lp-title" style="font-size:13px;">Link</strong>
        <button onclick="hideLinkPopup()" style="
            background:none;border:none;cursor:pointer;
            font-size:14px;color:#6b7280;line-height:1;
        ">&times;</button>
      </div>
      <div id="lp-body"></div>
    </div>
    <div class="legend">
      <div class="row"><span class="dot" style="background:var(--rx)"></span> Up</div>
      <div class="row"><span class="dot" style="background:var(--down)"></span> Down</div>
      <div class="row"><span class="dot" style="background:#9ca3af"></span> Unknown</div>
    </div>
  </div>
</div>

<aside class="side-panel">
  <div class="tabs">
    <div class="tab active">Device Info</div>
    <div class="tab">Interfaces</div>
    <div class="tab">Logs</div>
  </div>

  <div id="deviceInfo" style="display:none">
    <div class="device-card">
      <div class="device-icon"><i class="fa-solid fa-router"></i></div>
      <div class="device-meta">
        <h3><span id="di-name">—</span></h3>
        <span class="status">Online</span>
        <p><span id="di-ip">—</span><br><span id="di-kind" class="muted">Router</span></p>
      </div>
    </div>
    <div class="section-title">Interfaces</div>
    <div id="di-ifaces"></div>
    <div class="section-title">Quick Actions</div>
    <div class="quick primary"><i class="fa-solid fa-satellite-dish"></i> Ping Device</div>
    <div class="quick"><i class="fa-solid fa-terminal"></i> SSH / Web Access</div>
    <div class="quick"><i class="fa-solid fa-file-lines"></i> View Logs</div>
    <button id="deleteRouterBtn" type="button" style="
        margin-top: 16px;
        width: 100%;
        padding: 10px;
        background: #dc2626;
        color: #fff;
        border: none;
        border-radius: 8px;
        cursor: pointer;
        font-size: 13px;
        font-weight: 600;
        display: none;
    ">
      <i class="fa-solid fa-trash"></i> Delete router
    </button>
  </div>

  <div id="placeholder" style="text-align:center;padding:40px 20px;color:var(--muted);font-size:13px">
    <i class="fa-solid fa-hand-pointer" style="font-size:28px;display:block;margin-bottom:12px;opacity:.4"></i>
    Click a node to see details
  </div>

  <form id="addForm" method="POST" action="{{ route('network.routers.add') }}" style="display:none;margin-top:20px;border-top:1px solid var(--line);padding-top:16px">
    @csrf
    <div class="section-title">Add Router</div>
    @if(session('status')) <div style="background:#dcfce7;color:#166534;padding:8px;border-radius:6px;font-size:12px;margin-bottom:10px">{{ session('status') }}</div> @endif
    @error('host') <div style="background:#fee2e2;color:#991b1b;padding:8px;border-radius:6px;font-size:12px;margin-bottom:10px">{{ $message }}</div> @enderror
    <label style="font-size:12px;color:var(--muted);display:block;margin:8px 0 4px">Router IP</label>
    <input name="host" required placeholder="192.168.47.1" style="width:100%;padding:8px;border:1px solid var(--line);border-radius:6px;font:inherit;font-size:13px">
    <label style="font-size:12px;color:var(--muted);display:block;margin:8px 0 4px">Community</label>
    <input name="community" value="public" style="width:100%;padding:8px;border:1px solid var(--line);border-radius:6px;font:inherit;font-size:13px">
    <label style="font-size:12px;color:var(--muted);display:block;margin:8px 0 4px">Connecting iface (optional)</label>
    <input name="connecting_iface" placeholder="auto" style="width:100%;padding:8px;border:1px solid var(--line);border-radius:6px;font:inherit;font-size:13px">
    <button type="submit" class="btn primary" style="width:100%;justify-content:center;margin-top:12px">Add Router</button>
  </form>
</aside>

<script>
// CLOCK
const fmtDate = d => d.toLocaleString('en-GB',{weekday:'short',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'});
function tickClock(){ document.getElementById('clock').textContent = fmtDate(new Date()); }
tickClock(); setInterval(tickClock, 1000);

// RATE FORMAT
function fmtRate(v){
  v = Number(v) || 0;
  if (v >= 1e9) return (v/1e9).toFixed(1)+'GB/s';
  if (v >= 1e6) return (v/1e6).toFixed(1)+'MB/s';
  if (v >= 1e3) return (v/1e3).toFixed(0)+'KB/s';
  return v.toFixed(0)+'B/s';
}

// CYTOSCAPE — kind drives color
const cy = cytoscape({
  container: document.getElementById('cy'),
    style: [
    { selector: 'node[kind = "location"]', style: {
        'background-color': '#eef2f7',
        'background-opacity': 1,
        'border-width': 2,
        'border-color': '#9ca3af',
        'border-style': 'dashed',
        'shape': 'roundrectangle',
        'label': 'data(label)',
        'text-valign': 'top',
        'text-halign': 'center',
        'text-margin-y': -6,
        'font-size': 12,
        'font-weight': 700,
        'color': '#6b7280',
        'padding': 40,
        'compound-sizing-wrt-labels': 'include',
    }},
{ selector: 'node', style: {
        'background-color': '#2563eb',
        'label': 'data(label)',
        'color': '#1c2233',
        'font-size': 12,
        'text-valign': 'bottom',
        'text-margin-y': 8,
        'width': 54, 'height': 54,
        'border-width': 3,
        'border-color': '#ffffff',
        'shape': 'round-rectangle',
        'text-wrap': 'wrap',
        'text-max-width': 140,
    }},
    { selector: 'node:selected', style: {
        'border-color': '#2563eb',
        'border-width': 4,
    }},
    { selector: 'node[health = "down"]', style: {
        'background-color': '#dc2626',
        'border-color': '#fecaca',
        'color': '#dc2626',
        'label': 'data(label)',
        'text-valign': 'bottom',
        'text-halign': 'center',
        'text-margin-y': 8,
        'font-size': 12,
        'font-weight': 600,
        'text-wrap': 'wrap',
        'text-max-width': 140,
        'width': 54, 'height': 54,
        'shape': 'round-rectangle',
        'border-width': 3,
    }},
    // ---------- ARP children (OLTs / APs) ----------
    { selector: 'node[kind = "olt"][health = "down"]', style: {
        'background-color': '#dc2626',
        'border-color': '#fecaca',
    }},
    { selector: 'node[kind = "ap"][health = "down"]', style: {
        'background-color': '#dc2626',
        'border-color': '#fecaca',
    }},

    { selector: 'node[kind = "olt"]', style: {
        'background-color': '#22c55e',
        'border-color': '#86efac',
        'shape': 'ellipse',
        'width': 28, 'height': 28,
        'label': 'data(label)',
        'color': '#111827',
        'font-size': 8,
        'text-valign': 'bottom',
        'text-margin-y': 3,
        'text-wrap': 'wrap',
        'text-max-width': 60,
    }},
    { selector: 'node[kind = "ap"]', style: {
        'background-color': '#6b21a8',
        'border-color': '#c4b5fd',
        'shape': 'ellipse',
        'width': 28, 'height': 28,
        'label': '',
    }},

    // ---- Radio link: two routers joined by a wireless AP ----
    { selector: 'edge[subnet = "radio"]', style: {
        'line-color': '#7c3aed',
        'line-style': 'dashed',
        'line-dash-pattern': [8, 4],
        'width': 2,
        'opacity': 0.85,
        'label': 'data(ap_label)',
        'font-size': 10,
        'color': '#111827',
        'text-background-color': '#ffffff',
        'text-background-opacity': 0.9,
        'text-background-padding': 3,
        'text-wrap': 'wrap',
        'text-max-width': 140,
    }},

    { selector: 'edge[subnet = "arp"][?is_radio]', style: {
        'line-style': 'dashed',
        'line-dash-pattern': [8, 4],
        'width': 2,
        'opacity': 0.85,
    }},

    { selector: 'edge[subnet = "arp"]', style: {
        'line-color': '#cbd5e1',
        'width': 1,
        'line-opacity': 0.5,
        'curve-style': 'bezier',
        'target-arrow-shape': 'none',
    }},
    { selector: 'edge', style: {
        'width': 2,
        'line-color': '#cbd5e1',       // pale slate grey - idle
        'opacity': 0.85,
        'curve-style': 'bezier',
        'target-arrow-shape': 'none',
    }},
    { selector: 'edge.is-running', style: {
        'line-color': '#22c55e',       // green - running
        'width': 4,
        'opacity': 1,
    }},

    // ---- ping health ----
    { selector: 'edge[health = "up"]', style: {
        'line-color': '#cbd5e1',       // grey (explicit)
    }},
    { selector: 'edge[health = "degraded"]', style: {
        'line-color': '#fbbf24',       // yellow
        'width': 3,
    }},
    { selector: 'edge[health = "down"]', style: {
        'line-color': '#f87171',       // red
        'width': 3,
    }},

    // ---- running (busiest at either endpoint): green ----
    { selector: 'edge.is-running', style: {
        'line-color': '#22c55e',
        'width': 4,
        'opacity': 1,
    }},
  ],
  wheelSensitivity: 0.2,
  layout: { name: 'preset' },
});

// LAYOUT — only run manually or on first load
function applyDagre(animate) {
  try {
    cy.layout({
      name: 'dagre',
      rankDir: 'TB',
      nodeSep: 80,
      rankSep: 130,
      animate: !!animate,
      animationDuration: 300,
      fit: true,
      padding: 60,
    }).run();
  } catch (e) {
    cy.layout({ name: 'cose', animate: !!animate, fit: true, padding: 60 }).run();
  }
}
function relayout() {
    // Unlock children so dagre can reposition everything
    cy.nodes('[kind = "olt"], [kind = "ap"]').unlock();
    applyDagre(true);
    // Re-cluster after dagre settles
    setTimeout(() => clusterChildren(true), 500);
}

let firstLoad = true;

  function ifaceWithComment(iface, comment) {
    const i = (iface || '').trim();
    const c = (comment || '').trim();
    if (!i) return '';
    return c ? `${i} (${c})` : i;
  }

// ============================================================
// Cluster layout — children orbit around their parent router
// ============================================================
function clusterChildren(animate) {
    const RADIUS_BASE = 110;
    const RADIUS_PER_CHILD = 30;
    const routers = cy.nodes('[kind = "router"]');

    routers.forEach(router => {
        const children = router.connectedEdges()
            .filter(e => e.data('subnet') === 'arp' && !e.data('is_radio'))
            .connectedNodes()
            .filter(n => n.id() !== router.id());

        const n = children.length;
        if (n === 0) return;

        // Adaptive radius: more children → wider ring
        const radius = Math.max(RADIUS_BASE, (n * RADIUS_PER_CHILD) / (2 * Math.PI) * 2.0);
        const center = router.position();

        children.forEach((child, i) => {
            child.unlock();   // allow position update
            const angle = (2 * Math.PI * i) / n - Math.PI / 2;
            const pos = {
                x: center.x + radius * Math.cos(angle),
                y: center.y + radius * Math.sin(angle),
            };
            if (animate) {
                child.animate({ position: pos }, { duration: 200 });
            } else {
                child.position(pos);
            }
            child.lock();
        });
    });
}

// Drag handler — children follow their router live
cy.on('drag', 'node[kind = "router"]', evt => {
    const router = evt.target;
    const children = router.connectedEdges()
        .filter(e => e.data('subnet') === 'arp' && !e.data('is_radio'))
        .connectedNodes()
        .filter(n => n.id() !== router.id());
    const n = children.length;
    if (n === 0) return;
    const radius = Math.max(70, (n * 30) / (2 * Math.PI) * 2.0);
    const center = router.position();
    children.forEach((child, i) => {
        const angle = (2 * Math.PI * i) / n - Math.PI / 2;
        child.position({
            x: center.x + radius * Math.cos(angle),
            y: center.y + radius * Math.sin(angle),
        });
    });
});

async function loadTopology() {
  let data;
  try {
    const res = await fetch('{{ route('network.topology') }}', { headers: {'Accept':'application/json'} });
    data = await res.json();
  } catch (e) { console.error('topology fetch failed', e); return; }

  // ============================================================
  // Per-node "busiest link" calculation.
  //
  // For every node in the graph, find the one edge attached to it
  // with the highest (link_rx + link_tx). Mark that edge as the
  // running link FOR THAT NODE.
  //
  // An edge is highlighted (green) if it is the running link for
  // EITHER of its endpoints.
  // ============================================================
  const edges = data.edges || [];

  // score helper
  const score = e => (Number(e.link_rx) || 0) + (Number(e.link_tx) || 0);

  // nodeId -> { edgeId, bestScore }
  const bestByNode = new Map();

  edges.forEach(e => {
    const s = score(e);
    const endpoints = [e.source, e.target];
    endpoints.forEach(nodeId => {
      const cur = bestByNode.get(nodeId);
      if (!cur || s > cur.bestScore) {
        bestByNode.set(nodeId, { edgeId: e.id, bestScore: s });
      }
    });
  });

  // Set of edge ids that are the winner for at least one endpoint
  // AND have traffic >= 1 MB/s (real wire rate, before the 10x display multiplier).
  const MIN_GREEN_BYTES = 1024 * 1024 * 10;   // 1 MB/s real = 10 MB/s displayed
  const runningEdgeIds = new Set();
  bestByNode.forEach(({ edgeId, bestScore }) => {
    if (bestScore >= MIN_GREEN_BYTES) runningEdgeIds.add(edgeId);
  });

  // ============================================================
  // Merge graph (do NOT rebuild — keeps node positions)
  // ============================================================
  const incomingNodeIds = new Set((data.nodes || []).map(n => n.id));
  const incomingEdgeIds = new Set(edges.map(e => e.id));

  cy.edges().forEach(edge => { if (!incomingEdgeIds.has(edge.id())) edge.remove(); });
  cy.nodes().forEach(node => { if (!incomingNodeIds.has(node.id())) node.remove(); });

  (data.nodes || []).forEach(n => {
    const ex = cy.getElementById(n.id);
    if (ex.length) ex.data(n);
    else cy.add({ group: 'nodes', data: n });
  });

  edges.forEach(e => {
    const ex = cy.getElementById(e.id);
    if (ex.length) ex.data(e);
    else cy.add({ group: 'edges', data: e });
  });

  // ============================================================
  // Apply the is-running class to every winning edge
  // ============================================================
  cy.edges().forEach(edge => {
    if (runningEdgeIds.has(edge.id())) edge.addClass('is-running');
    else edge.removeClass('is-running');
  });

  if (firstLoad && data.nodes && data.nodes.length) {
    firstLoad = false;
    applyDagre(true);
    // After dagre settles, cluster children around their routers
    setTimeout(() => clusterChildren(true), 400);
  } else {
    // Subsequent polls: reposition any NEW children (existing ones are locked)
    setTimeout(() => clusterChildren(false), 100);
  }
}

cy.on('tap', 'node', evt => {
  const n = evt.target.data();
  document.getElementById('placeholder').style.display = 'none';
  document.getElementById('deviceInfo').style.display = 'block';
  document.getElementById('di-name').textContent = n.label || n.id;
  document.getElementById('di-ip').textContent = n.ip || '—';
  document.getElementById('di-kind').textContent = n.kind ? (n.kind[0].toUpperCase()+n.kind.slice(1)) : 'Device';

  const ifaces = document.getElementById('di-ifaces');
  let html = '';
  if (n.connecting_iface) html += `<div class="iface"><span>${n.connecting_iface} (uplink)</span><span class="up">Up</span></div>`;
  if (!html) html = `<div class="iface"><span class="muted">No interface info</span></div>`;
  ifaces.innerHTML = html;

  // ---- Delete button visibility + wiring ----
  const delBtn = document.getElementById('deleteRouterBtn');
  if (delBtn) {
    if (n.kind === 'location') {
      delBtn.style.display = 'none';
    } else {
      delBtn.style.display = 'block';
      delBtn.innerHTML = '<i class="fa-solid fa-trash"></i> Delete ' + (n.label || n.id);
      delBtn.onclick = async () => {
        const label = n.label || n.id;
        if (!confirm('Delete router ' + label + ' (' + n.id + ')?')) return;

        const csrf = document.querySelector('meta[name="csrf-token"]').content;
        delBtn.disabled = true;
        delBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Deleting...';

        try {
          const res = await fetch('/network/routers/' + encodeURIComponent(n.id), {
            method: 'POST',
            headers: {
              'X-CSRF-TOKEN': csrf,
              'Content-Type': 'application/x-www-form-urlencoded',
            },
            body: '_method=DELETE',
          });
          if (res.ok || res.redirected) {
            window.location.reload();
          } else {
            const txt = await res.text();
            alert('Delete failed: ' + res.status + ' ' + txt.slice(0, 200));
            delBtn.disabled = false;
            delBtn.innerHTML = '<i class="fa-solid fa-trash"></i> Delete ' + label;
          }
        } catch (e) {
          alert('Delete failed: ' + e);
          delBtn.disabled = false;
          delBtn.innerHTML = '<i class="fa-solid fa-trash"></i> Delete ' + label;
        }
      };
    }
  }

});

loadTopology();
setInterval(loadTopology, 5000);

// ---------- Link popup ----------
function fmtBytes(v) {
  v = Number(v) || 0;
  if (v >= 1e9) return (v/1e9).toFixed(1)+'GB/s';
  if (v >= 1e6) return (v/1e6).toFixed(1)+'MB/s';
  if (v >= 1e3) return (v/1e3).toFixed(0)+'KB/s';
  return v.toFixed(0)+'B/s';
}

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"]/g,
    c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}

function showLinkPopup(e) {
  const popup = document.getElementById('linkPopup');
  const title = document.getElementById('lp-title');
  const body  = document.getElementById('lp-body');

  const aName = e.a_hostname || e.a_host || '?';
  const bName = e.b_hostname || e.b_host || '?';
  const aIface = e.a_iface || '';
  const bIface = e.b_iface || '';

  title.textContent = e.subnet || 'Link';

  // ---- Radio link branch: show AP details ----
  if (e.subnet === 'radio') {
    title.textContent = e.ap_label || 'Radio link';
    body.innerHTML = `
      <div style="border-bottom:1px solid var(--line);padding-bottom:8px;margin-bottom:8px;">
        <div style="font-weight:600;margin-bottom:4px;color:#7c3aed;">Radio AP</div>
        <div style="font-size:11px;color:#6b7280;">${esc(e.ap_label || '?')}</div>
      </div>
      <div style="display:flex;justify-content:space-between;padding:3px 0;">
        <span style="color:#6b7280;">MAC</span>
        <span style="font-weight:600;">${esc(e.ap_mac || '?')}</span>
      </div>
      <div style="display:flex;justify-content:space-between;padding:3px 0;">
        <span style="color:#6b7280;">IP</span>
        <span style="font-weight:600;">${esc(e.ap_ip || '?')}</span>
      </div>
      <div style="display:flex;justify-content:space-between;padding:3px 0;">
        <span style="color:#6b7280;">Vendor</span>
        <span style="font-weight:600;">${esc(e.ap_vendor || '?')}</span>
      </div>
      <div style="border-top:1px solid var(--line);margin-top:8px;padding-top:8px;">
        <div style="font-weight:600;margin-bottom:4px;">Connected routers</div>
        <div style="display:flex;justify-content:space-between;padding:3px 0;">
          <span style="color:#6b7280;">Parent A</span>
          <span>${esc(e.a_hostname || '?')}</span>
        </div>
        <div style="display:flex;justify-content:space-between;padding:3px 0;">
          <span style="color:#6b7280;">Parent B</span>
          <span>${esc(e.b_hostname || '?')}</span>
        </div>
      </div>
    `;
    popup.style.display = 'block';
    return;
  }

  const aRx = fmtBytes(e.a_rx || 0);
  const aTx = fmtBytes(e.a_tx || 0);
  const bRx = fmtBytes(e.b_rx || 0);
  const bTx = fmtBytes(e.b_tx || 0);
  const linkRx = fmtBytes((e.a_rx||0) + (e.b_rx||0));
  const linkTx = fmtBytes((e.a_tx||0) + (e.b_tx||0));

  const row = (label, value, color) =>
    `<div style="display:flex;justify-content:space-between;padding:3px 0;">
       <span style="color:#6b7280;">${label}</span>
       <span style="font-weight:600;color:${color || '#111827'};">${value}</span>
     </div>`;

  body.innerHTML = `
    <div style="border-bottom:1px solid var(--line);padding-bottom:8px;margin-bottom:8px;">
      <div style="font-weight:600;margin-bottom:4px;">${esc(aName)}</div>
      <div style="color:#6b7280;font-size:11px;">${esc(ifaceWithComment(aIface, e.a_iface_comment)) || '—'}</div>
      ${row('down', aRx, '#16a34a')}
      ${row('up',   aTx, '#ea580c')}
    </div>
    <div style="border-bottom:1px solid var(--line);padding-bottom:8px;margin-bottom:8px;">
      <div style="font-weight:600;margin-bottom:4px;">${esc(bName)}</div>
      <div style="color:#6b7280;font-size:11px;">${esc(ifaceWithComment(bIface, e.b_iface_comment)) || '—'}</div>
      ${row('down', bRx, '#16a34a')}
      ${row('up',   bTx, '#ea580c')}
    </div>
    <div style="border-bottom:1px solid var(--line);padding-bottom:8px;margin-bottom:8px;">
      <div style="font-weight:600;margin-bottom:4px;">Link total</div>
      ${row('down', linkRx, '#16a34a')}
      ${row('up',   linkTx, '#ea580c')}
    </div>
    ${(() => {
      const h = e.health || 'unknown';
      if (h === 'unknown') {
        return `<div>
          <div style="font-weight:600;margin-bottom:4px;">Health</div>
          <div style="color:#6b7280;">— not monitored —</div>
        </div>`;
      }
      const aMs = (e.ping_a_ms != null) ? e.ping_a_ms.toFixed(1) + ' ms' : '—';
      const bMs = (e.ping_b_ms != null) ? e.ping_b_ms.toFixed(1) + ' ms' : '—';
      const label = h === 'up' ? '🟢 UP'
                  : h === 'degraded' ? '🟡 DEGRADED'
                  : h === 'down' ? '🔴 DOWN'
                  : h;
      const color = h === 'up' ? '#16a34a'
                  : h === 'degraded' ? '#f59e0b'
                  : h === 'down' ? '#dc2626'
                  : '#111827';
      return `<div>
        <div style="font-weight:600;margin-bottom:4px;">Health</div>
        <div style="display:flex;justify-content:space-between;padding:3px 0;">
          <span style="color:#6b7280;">state</span>
          <span style="font-weight:600;color:${color};">${label}</span>
        </div>
        <div style="display:flex;justify-content:space-between;padding:3px 0;">
          <span style="color:#6b7280;">A latency</span>
          <span>${aMs}</span>
        </div>
        <div style="display:flex;justify-content:space-between;padding:3px 0;">
          <span style="color:#6b7280;">B latency</span>
          <span>${bMs}</span>
        </div>
      </div>`;
    })()}
  `;

  popup.style.display = 'block';
}

function hideLinkPopup() {
  const p = document.getElementById('linkPopup');
  if (p) p.style.display = 'none';
}

// Click an edge -> popup. Click empty canvas -> close.
cy.on('tap', 'edge', evt => {
  showLinkPopup(evt.target.data());
});
cy.on('tap', evt => {
  if (evt.target === cy) hideLinkPopup();
});

// ---------- Full-page toggle ----------
let fullpage = false;

function toggleFullpage() {
    fullpage = !fullpage;
    document.body.classList.toggle('is-fullpage', fullpage);

    // Swap icon
    const btn = document.getElementById('expandBtn');
    if (btn) {
        btn.innerHTML = fullpage
            ? '<i class="fa-solid fa-compress"></i>'
            : '<i class="fa-solid fa-expand"></i>';
        btn.title = fullpage ? 'Exit full page' : 'Full page';
    }

    // Give the layout a moment to settle, then resize Cytoscape
    setTimeout(() => {
        cy.resize();
        cy.fit(undefined, 40);
    }, 60);
}

// Escape key exits full-page
document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && fullpage) {
        toggleFullpage();
    }
});

</script>
<div id="fullpageExit" onclick="toggleFullpage()">✕ Exit full page (Esc)</div>
</body>
</html>
