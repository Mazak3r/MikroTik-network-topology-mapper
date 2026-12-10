<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <title>NetMap</title>
    <meta name="csrf-token" content="{{ csrf_token() }}">
    <style>
        :root { --bg:#0f1115; --panel:#171a21; --line:#262b36; --fg:#e6e9ef; --muted:#8b93a7; --accent:#4ea1ff; --rx:#3ddc84; --tx:#ffa94d; }
        * { box-sizing: border-box; }
        body { margin:0; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; background:var(--bg); color:var(--fg); }
        header { padding:16px 24px; border-bottom:1px solid var(--line); display:flex; justify-content:space-between; align-items:center; }
        h1 { font-size:18px; margin:0; letter-spacing:.5px; }
        main { padding:24px; display:grid; grid-template-columns: 360px 1fr; gap:24px; }
        .panel { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:16px; }
        .panel h2 { margin:0 0 12px; font-size:14px; color:var(--muted); text-transform:uppercase; letter-spacing:1px; }
        label { display:block; font-size:12px; color:var(--muted); margin:8px 0 4px; }
        input, select, button { width:100%; padding:8px 10px; background:#0c0e13; border:1px solid var(--line); color:var(--fg); border-radius:6px; font:inherit; }
        button { background:var(--accent); color:#001; border:none; cursor:pointer; font-weight:600; margin-top:12px; }
        button:hover { filter:brightness(1.1); }
        .router { display:flex; justify-content:space-between; align-items:center; padding:8px 10px; border-bottom:1px solid var(--line); font-size:13px; }
        .router:last-child { border-bottom:none; }
        .tag { font-size:10px; background:#2a3b55; color:#9dc7ff; padding:2px 6px; border-radius:10px; margin-left:6px; }
        .tag.rt1 { background:#3b2a55; color:#d0b3ff; }
        .rm { background:transparent; color:#ff6b6b; border:1px solid #442; padding:2px 8px; width:auto; margin:0; font-size:11px; }
        table { width:100%; border-collapse:collapse; font-size:13px; }
        th, td { text-align:left; padding:8px 10px; border-bottom:1px solid var(--line); }
        th { color:var(--muted); font-weight:500; text-transform:uppercase; font-size:11px; letter-spacing:.5px; }
        .rx { color:var(--rx); } .tx { color:var(--tx); }
        .muted { color:var(--muted); }
        .empty { color:var(--muted); padding:24px; text-align:center; }
        .flash { background:#1e3a2a; border:1px solid #2f6a4a; color:#a8f0c6; padding:8px 12px; border-radius:6px; margin-bottom:12px; font-size:12px; }
        .err { background:#3a1e1e; border-color:#6a2f2f; color:#f0a8a8; }
    </style>
</head>
<body>
<header>
    <h1>🗺️ NetMap</h1>
    <span class="muted" id="clock"></span>
</header>

<main>
    <section class="panel">
        <h2>Routers</h2>

        @if(session('status')) <div class="flash">{{ session('status') }}</div> @endif
        @error('host') <div class="flash err">{{ $message }}</div> @enderror

        <form method="POST" action="{{ route('netmap.add') }}">
            @csrf
            <label>Router IP</label>
            <input name="host" placeholder="192.168.88.1" required>
            <label>SNMP community</label>
            <input name="community" value="public">
            <label>Connecting interface (optional)</label>
            <input name="connecting_iface" placeholder="auto">
            <button type="submit">Add router</button>
        </form>

        <h2 style="margin-top:24px;">Added ({{ count($routers) }})</h2>
        @forelse($routers as $r)
            <div class="router">
                <div>
                    <strong>{{ $r['hostname'] ?? $r['host'] }}</strong>
                    <span class="muted"> · {{ $r['host'] }}</span>
                    @if($r['is_rt1'] ?? false)<span class="tag rt1">RT1</span>@endif
                    @if($r['connecting_iface'] ?? null)<span class="tag">{{ $r['connecting_iface'] }}</span>@endif
                </div>
                <form method="POST" action="{{ route('netmap.remove', $r['host']) }}"
                      onsubmit="return confirm('Remove {{ $r['host'] }}?')">
                    @csrf @method('DELETE')
                    <button class="rm" type="submit">remove</button>
                </form>
            </div>
        @empty
            <div class="empty">No routers yet.</div>
        @endforelse
    </section>

    <section class="panel">
        <h2>Links — live traffic</h2>
        <table id="links">
            <thead>
                <tr>
                    <th>Link</th>
                    <th>Side A</th>
                    <th>Side B</th>
                    <th class="rx">A RX</th>
                    <th class="tx">A TX</th>
                    <th class="rx">B RX</th>
                    <th class="tx">B TX</th>
                    <th class="rx">Σ RX</th>
                    <th class="tx">Σ TX</th>
                </tr>
            </thead>
            <tbody>
                <tr><td colspan="9" class="empty">Waiting for data…</td></tr>
            </tbody>
        </table>
    </section>
</main>

<script>
const rate = v => {
    v = Number(v) || 0;
    if (v >= 1e9) return (v/1e9).toFixed(1)+'GB/s';
    if (v >= 1e6) return (v/1e6).toFixed(1)+'MB/s';
    if (v >= 1e3) return (v/1e3).toFixed(0)+'KB/s';
    return v.toFixed(0)+'B/s';
};
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

async function refresh() {
    try {
        const res = await fetch('{{ route('netmap.links') }}', { headers: { 'Accept': 'application/json' }});
        const links = await res.json();
        const tbody = document.querySelector('#links tbody');
        if (!links.length) {
            tbody.innerHTML = '<tr><td colspan="9" class="empty">No links discovered yet. Add at least 2 routers sharing a subnet.</td></tr>';
            return;
        }
        tbody.innerHTML = links.map(l => `
            <tr>
                <td><strong>${esc(l.name)}</strong>${l.is_rt1_link ? ' <span class="tag rt1">RT1</span>' : ''}</td>
                <td>${esc(l.a_hostname)}<br><span class="muted">${esc(l.a_iface)} · ${esc(l.a_ip)}</span></td>
                <td>${esc(l.b_hostname)}<br><span class="muted">${esc(l.b_iface)} · ${esc(l.b_ip)}</span></td>
                <td class="rx">${rate(l.a_rx)}</td>
                <td class="tx">${rate(l.a_tx)}</td>
                <td class="rx">${rate(l.b_rx)}</td>
                <td class="tx">${rate(l.b_tx)}</td>
                <td class="rx"><strong>${rate(l.link_rx)}</strong></td>
                <td class="tx"><strong>${rate(l.link_tx)}</strong></td>
            </tr>
        `).join('');
    } catch (e) {
        console.error(e);
    }
}

document.getElementById('clock').textContent = new Date().toLocaleTimeString();
setInterval(() => {
    document.getElementById('clock').textContent = new Date().toLocaleTimeString();
}, 1000);

refresh();
setInterval(refresh, 5000);
</script>
</body>
</html>
