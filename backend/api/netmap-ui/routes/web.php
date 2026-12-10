use App\Http\Controllers\NetMapController;

Route::get('/',               [NetMapController::class, 'index'])->name('netmap.index');
Route::post('/routers',       [NetMapController::class, 'addRouter'])->name('netmap.add');
Route::delete('/routers/{host}', [NetMapController::class, 'removeRouter'])->name('netmap.remove');
Route::get('/api/links',      [NetMapController::class, 'links'])->name('netmap.links');
