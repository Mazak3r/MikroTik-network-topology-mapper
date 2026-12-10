
# NetMap Frontend (Laravel)

Drop-in Laravel files that talk to the NetMap Python backend.

## Files

| Path | Destination |
| :--- | :--- |
| `app/Http/Controllers/NetMapController.php` | `YOUR_LARAVEL/app/Http/Controllers/` |
| `resources/views/network/map.blade.php` | `YOUR_LARAVEL/resources/views/network/` |
| `routes/web.php` | Merge into `YOUR_LARAVEL/routes/web.php` |

## Setup

### 1. Start the backend
```bash
cd ../backend
source venv/bin/activate
uvicorn api.main:app --host 0.0.0.0 --port 8300
```

## Copy files
```
cp -r app/* YOUR_LARAVEL/app/
cp -r resources/* YOUR_LARAVEL/resources/
```

### 3. Merge routes
Open routes/web.php. Copy the Route::middleware(['auth'])->group(...) block into your Laravel routes/web.php. That's the 5 routes NetMap needs.

If your Laravel app doesn't use auth, remove 'auth' from the group.

### 4. Configure backend URL
Add to YOUR_LARAVEL/.env:

```
NETMAP_API=[http://127.0.0.1:8300](http://127.0.0.1:8300)
```


### 5. Register the service
Add to YOUR_LARAVEL/config/services.php (inside the returned array):
```
'netmap' => [
    'url' => env('NETMAP_API', '[http://127.0.0.1:8300](http://127.0.0.1:8300)'),
],

```


### 6. Load the map
Visit https://your-laravel-app/network/map.



## Routes

| Method | URI | Name |
| :--- | :--- | :--- |
| `GET` | `/network/map` | `network.map` |
| `POST` | `/network/routers` | `network.routers.add` |
| `DELETE` | `/network/routers/{host}` | `network.routers.remove` |
| `GET` | `/network/api/links` | `network.links` |
| `GET` | `/network/api/topology` | `network.topology` |

## How It Works

The controller is a thin proxy — every call is forwarded to the Python backend on port `8300`. All business logic (SNMP, topology, ARP discovery, traffic counters) lives in the backend.

The map page loads Cytoscape.js from a CDN. No build step needed.

## Troubleshooting

* **Blank map** — Check browser console and Python backend logs. The proxy may be failing.
* **Backend unreachable** — Run `curl http://127.0.0.1:8300/api/health`. If that fails, the backend isn't running.
* **Timeout** — Increase the HTTP client timeout in `NetMapController::api()` if routers are slow.

