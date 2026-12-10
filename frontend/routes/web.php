<?php

use Illuminate\Support\Facades\Route;
use App\Http\Controllers\NetMapController;

// NetMap routes — drop these into your existing routes/web.php
// inside your auth middleware group (or replace the file if this is
// the only feature you need).
//
// All routes are prefixed with /network and named network.*

Route::middleware(['auth'])->group(function () {
    // Page
    Route::get('/network/map', [NetMapController::class, 'index'])
         ->name('network.map');

    // Router CRUD (proxied to the Python backend)
    Route::post('/network/routers', [NetMapController::class, 'addRouter'])
         ->name('network.routers.add');
    Route::delete('/network/routers/{host}', [NetMapController::class, 'removeRouter'])
         ->name('network.routers.remove');

    // JSON proxies (also proxied to the Python backend)
    Route::get('/network/api/links', [NetMapController::class, 'links'])
         ->name('network.links');
    Route::get('/network/api/topology', [NetMapController::class, 'topology'])
         ->name('network.topology');
});
