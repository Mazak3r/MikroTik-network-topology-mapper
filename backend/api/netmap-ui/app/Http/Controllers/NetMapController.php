<?php

namespace App\Http\Controllers;

use Illuminate\Http\Request;
use Illuminate\Support\Facades\Http;

class NetMapController extends Controller
{
    private function api() { return Http::baseUrl(config('services.netmap.url')); }

    public function index()
    {
        $routers = $this->api()->get('/api/routers')->json() ?? [];
        return view('netmap.index', compact('routers'));
    }

    public function addRouter(Request $request)
    {
        $data = $request->validate([
            'host'      => ['required', 'ip'],
            'community' => ['nullable', 'string', 'max:64'],
            'connecting_iface' => ['nullable', 'string'],
        ]);

        $res = $this->api()->post('/api/routers', [
            'host'             => $data['host'],
            'community'        => $data['community'] ?? 'public',
            'connecting_iface' => $data['connecting_iface'] ?? null,
        ]);

        if ($res->failed()) {
            return back()->withErrors(['host' => $res->json('detail') ?? 'Add failed']);
        }

        return redirect()->route('netmap.index')->with('status', 'Router added.');
    }

    public function removeRouter(string $host)
    {
        $this->api()->delete("/api/routers/{$host}");
        return redirect()->route('netmap.index')->with('status', 'Router removed.');
    }

    /** JSON proxy for the live poller (avoids CORS). */
    public function links()
    {
        $links = $this->api()->get('/api/links')->json() ?? [];
        return response()->json($links);
    }
}
