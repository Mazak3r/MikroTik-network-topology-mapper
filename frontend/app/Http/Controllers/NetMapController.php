<?php

namespace App\Http\Controllers;

use Illuminate\Http\Request;
use Illuminate\Support\Facades\Http;

class NetMapController extends Controller
{
    private function api(int $timeout = 3)
    {
        return Http::baseUrl(config('services.netmap.url'))
                   ->connectTimeout(2)
                   ->timeout($timeout);
    }

    public function index()
    {
        // NOTE: seeding from bts_config.json is disabled — it blocks page load.
        // Add routers manually via the Add Device form instead.

        $routers = [];
        try {
            $routers = $this->api(2)->get('/api/routers')->json() ?? [];
        } catch (\Throwable $e) {
            $routers = [];
        }

        return view('network.map', compact('routers'));
    }

    public function addRouter(Request $request)
    {
        $data = $request->validate([
            'host'             => ['required', 'ip'],
            'community'        => ['nullable', 'string', 'max:64'],
            'connecting_iface' => ['nullable', 'string'],
        ]);

        try {
            $res = $this->api(100)->post('/api/routers', [
                'host'             => $data['host'],
                'community'        => $data['community'] ?? 'public',
                'connecting_iface' => $data['connecting_iface'] ?? null,
            ]);
        } catch (\Illuminate\Http\Client\ConnectionException $e) {
            return back()->withErrors(['host' => 'Backend unreachable or SNMP timed out.']);
        }

        if ($res->failed()) {
            return back()->withErrors(['host' => $res->json('detail') ?? 'Add failed']);
        }

        return redirect()->route('network.map')->with('status', 'Router added.');
    }

    public function removeRouter(string $host)
    {
        try {
            $this->api()->delete("/api/routers/{$host}");
        } catch (\Throwable $e) {
            return back()->withErrors(['host' => 'Backend unreachable.']);
        }
        return redirect()->route('network.map')->with('status', 'Router removed.');
    }

    public function links()
    {
        try {
            $links = $this->api()->get('/api/links')->json() ?? [];
        } catch (\Throwable $e) {
            $links = [];
        }
        return response()->json($links);
    }

    public function topology()
    {
        try {
            $data = $this->api()->get('/api/topology')->json()
                    ?? ['nodes' => [], 'edges' => [], 'generated_at' => 0];
        } catch (\Throwable $e) {
            $data = ['nodes' => [], 'edges' => [], 'generated_at' => 0];
        }
        return response()->json($data);
    }
}
