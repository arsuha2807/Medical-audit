<?php

namespace App\Http\Controllers\Admin;

use App\Http\Controllers\Controller;
use App\Models\User;
use Illuminate\Http\Request;

class UserController extends Controller
{
    public function index()
    {
        abort_unless(auth()->user()->isAdmin(), 403);
        $users = User::where('id', '!=', auth()->id())->orderBy('name')->paginate(10);
        return view('admin.users.index', compact('users'));
    }

    public function updateRole(Request $request, User $user)
    {
        abort_unless(auth()->user()->isAdmin(), 403);
        abort_if($user->id === auth()->id(), 403);
        $data = $request->validate(['role' => 'required|in:doctor,chief,admin']);
        $user->update(['role' => $data['role']]);
        return back()->with('success', 'Роль пользователя обновлена.');
    }

    public function destroy(User $user)
    {
        abort_unless(auth()->user()->isAdmin(), 403);
        abort_if($user->id === auth()->id(), 403);
        $user->delete();
        return back()->with('success', 'Учётная запись удалена. Медицинские документы сохранены.');
    }
}
