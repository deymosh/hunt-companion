"""Windows tray icon (Shell_NotifyIcon via ctypes, no extra packages) for Hunt Companion.

- status dot drawn onto assets/icon.ico (ok / warn / off), tooltip text
- right-click menu rebuilt on every open (so it always shows the current state)
- left click / double click -> on_open()
- notify(): a balloon, which Windows 10/11 shows as a toast; clicking it calls on_balloon(payload)

Everything Win32 runs on the tray's own thread (it owns the message loop); menu callbacks run
on short-lived worker threads so a slow action never freezes the tray.
"""
from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes as W
from typing import Callable

u32, k32, s32, g32 = ctypes.windll.user32, ctypes.windll.kernel32, ctypes.windll.shell32, ctypes.windll.gdi32
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)

WM_APP_TRAY, WM_APP_CALL = 0x8001, 0x8002
WM_DESTROY, WM_CLOSE, WM_NULL, WM_COMMAND = 0x0002, 0x0010, 0x0000, 0x0111
WM_CONTEXTMENU, WM_LBUTTONUP, WM_LBUTTONDBLCLK = 0x007B, 0x0202, 0x0203
NIN_SELECT, NIN_KEYSELECT, NIN_BALLOONUSERCLICK = 0x0400, 0x0401, 0x0405
NIM_ADD, NIM_MODIFY, NIM_DELETE, NIM_SETVERSION = 0, 1, 2, 4
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO, NIF_SHOWTIP = 0x1, 0x2, 0x4, 0x10, 0x80
NIIF_USER, NIIF_LARGE_ICON = 0x4, 0x20
MF_STRING, MF_GRAYED, MF_SEPARATOR, MF_CHECKED, MF_DEFAULT_ITEM = 0x0, 0x1, 0x800, 0x8, 0x1000
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY, TPM_BOTTOMALIGN = 0x2, 0x100, 0x80, 0x20
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10

# status dot colours (RGB): brass = all good, amber = needs attention, oxblood = watcher stopped
DOT = {"ok": (0x7F, 0xB0, 0x69), "warn": (0xD6, 0x9A, 0x3A), "off": (0xB0, 0x2A, 0x2A)}


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT),
                ("uCallbackMessage", W.UINT), ("hIcon", W.HICON), ("szTip", W.WCHAR * 128),
                ("dwState", W.DWORD), ("dwStateMask", W.DWORD), ("szInfo", W.WCHAR * 256),
                ("uVersion", W.UINT), ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", W.HICON)]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR),
                ("lpszClassName", W.LPCWSTR)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                ("biClrImportant", W.DWORD)]


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", W.BOOL), ("xHotspot", W.DWORD), ("yHotspot", W.DWORD),
                ("hbmMask", W.HBITMAP), ("hbmColor", W.HBITMAP)]


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, list(args)


_sig(u32.DefWindowProcW, LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(u32.CreateWindowExW, W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
_sig(u32.RegisterClassW, W.ATOM, ctypes.POINTER(WNDCLASSW))
_sig(u32.LoadImageW, W.HANDLE, W.HINSTANCE, W.LPCWSTR, W.UINT, ctypes.c_int, ctypes.c_int, W.UINT)
_sig(u32.TrackPopupMenu, W.BOOL, W.HMENU, W.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.LPVOID)
_sig(u32.AppendMenuW, W.BOOL, W.HMENU, W.UINT, ctypes.c_size_t, W.LPCWSTR)
_sig(u32.PostMessageW, W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(u32.SetForegroundWindow, W.BOOL, W.HWND)
_sig(u32.DestroyMenu, W.BOOL, W.HMENU)
_sig(u32.CreatePopupMenu, W.HMENU)
_sig(u32.SetMenuDefaultItem, W.BOOL, W.HMENU, W.UINT, W.UINT)
_sig(u32.RegisterWindowMessageW, W.UINT, W.LPCWSTR)
_sig(u32.GetMessageW, W.BOOL, ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)
_sig(u32.TranslateMessage, W.BOOL, ctypes.POINTER(W.MSG))
_sig(u32.DispatchMessageW, LRESULT, ctypes.POINTER(W.MSG))
_sig(u32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
_sig(u32.DestroyIcon, W.BOOL, W.HICON)
_sig(u32.DestroyWindow, W.BOOL, W.HWND)
_sig(u32.DrawIconEx, W.BOOL, W.HDC, ctypes.c_int, ctypes.c_int, W.HICON, ctypes.c_int, ctypes.c_int,
     W.UINT, W.HBRUSH, W.UINT)
_sig(u32.CreateIconIndirect, W.HICON, ctypes.POINTER(ICONINFO))
_sig(u32.GetCursorPos, W.BOOL, ctypes.POINTER(W.POINT))
_sig(s32.Shell_NotifyIconW, W.BOOL, W.DWORD, ctypes.POINTER(NOTIFYICONDATAW))
_sig(g32.CreateCompatibleDC, W.HDC, W.HDC)
_sig(g32.CreateDIBSection, W.HBITMAP, W.HDC, ctypes.c_void_p, W.UINT, ctypes.POINTER(ctypes.c_void_p),
     W.HANDLE, W.DWORD)
_sig(g32.CreateBitmap, W.HBITMAP, ctypes.c_int, ctypes.c_int, W.UINT, W.UINT, W.LPVOID)
_sig(g32.SelectObject, W.HGDIOBJ, W.HDC, W.HGDIOBJ)
_sig(g32.DeleteObject, W.BOOL, W.HGDIOBJ)
_sig(g32.DeleteDC, W.BOOL, W.HDC)
_sig(k32.GetModuleHandleW, W.HMODULE, W.LPCWSTR)


def load_icon(path: str, size: int) -> int:
    return u32.LoadImageW(None, path, IMAGE_ICON, size, size, LR_LOADFROMFILE) or 0


def icon_with_dot(path: str, size: int, rgb: tuple[int, int, int] | None) -> int:
    """The app icon at `size` px with a status dot (bottom right); a plain icon if rgb is None."""
    base = load_icon(path, size)
    if not rgb or not base:
        return base
    bih = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), size, -size, 1, 32, 0)  # top-down BGRA
    bits = ctypes.c_void_p()
    hbm = g32.CreateDIBSection(None, ctypes.byref(bih), 0, ctypes.byref(bits), None, 0)
    dc = g32.CreateCompatibleDC(None)
    old = g32.SelectObject(dc, hbm)
    u32.DrawIconEx(dc, 0, 0, base, size, size, 0, None, 3)  # DI_NORMAL
    g32.SelectObject(dc, old)
    px = (ctypes.c_uint32 * (size * size)).from_address(bits.value)
    if not any(p >> 24 for p in px):  # icon drawn without alpha: make it opaque
        for i in range(size * size):
            px[i] |= 0xFF000000
    r_out = size * 0.25          # dark ring, then the coloured dot
    r_in = r_out - max(1.0, size / 16)
    cx = cy = size - r_out - 0.5
    for y in range(size):
        for x in range(size):
            d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            if d <= r_in:
                px[y * size + x] = 0xFF000000 | (rgb[0] << 16) | (rgb[1] << 8) | rgb[2]
            elif d <= r_out:
                px[y * size + x] = 0xFF0F0D0B
    mask = g32.CreateBitmap(size, size, 1, 1, None)
    ii = ICONINFO(True, 0, 0, mask, hbm)
    h = u32.CreateIconIndirect(ctypes.byref(ii))
    g32.DeleteObject(mask), g32.DeleteObject(hbm), g32.DeleteDC(dc), u32.DestroyIcon(base)
    return h or 0


MenuItem = tuple  # (label, callback | None, {"checked": bool, "default": bool}) or None = separator


class Tray:
    def __init__(self, icon_path: str, tip: str, menu: Callable[[], list], on_open: Callable[[], None],
                 on_balloon: Callable[[object], None] | None = None, small: int = 0):
        self.icon_path, self.tip, self.menu_fn = icon_path, tip, menu
        self.on_open, self.on_balloon = on_open, on_balloon
        self.small = small or u32.GetSystemMetrics(49) or 16  # SM_CXSMICON
        self.hwnd = None
        self.state = "ok"
        self.icons: dict[str, int] = {}
        self.big_icon = 0
        self.balloon_payload = None
        self.ready = threading.Event()
        self.lock = threading.Lock()
        self._calls: list[Callable] = []
        self._wndproc = WNDPROC(self._proc)  # keep a reference: ctypes callbacks must not be GC'd
        self.thread = threading.Thread(target=self._run, name="tray", daemon=True)

    # ---- public (any thread) -------------------------------------------------------------------
    def start(self) -> "Tray":
        self.thread.start()
        self.ready.wait(5)
        return self

    def set_state(self, state: str, tip: str):
        """state: ok | warn | off; tip: tooltip text (max 127 chars)."""
        if (state, tip) != (self.state, self.tip):
            self.state, self.tip = state, tip
            self._post(lambda: self._notify_icon(NIM_MODIFY))

    def notify(self, title: str, text: str, payload=None):
        self.balloon_payload = payload
        self._post(lambda: self._balloon(title, text))

    def stop(self):
        if self.hwnd:
            u32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)

    # ---- tray thread ---------------------------------------------------------------------------
    def _post(self, fn: Callable):
        with self.lock:
            self._calls.append(fn)
        if self.hwnd:
            u32.PostMessageW(self.hwnd, WM_APP_CALL, 0, 0)

    def _nid(self, flags: int) -> NOTIFYICONDATAW:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd, nid.uID, nid.uFlags = self.hwnd, 1, flags
        return nid

    def _icon(self, state: str) -> int:
        if state not in self.icons:
            self.icons[state] = icon_with_dot(self.icon_path, self.small, DOT.get(state))
        return self.icons[state]

    def _notify_icon(self, op: int):
        nid = self._nid(NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP)
        nid.uCallbackMessage = WM_APP_TRAY
        nid.hIcon = self._icon(self.state)
        nid.szTip = self.tip[:127]
        ok = s32.Shell_NotifyIconW(op, ctypes.byref(nid))
        if op == NIM_ADD and ok:
            nid.uVersion = 4  # NOTIFYICON_VERSION_4: event in LOWORD(lParam)
            s32.Shell_NotifyIconW(NIM_SETVERSION, ctypes.byref(nid))
        return ok

    def _balloon(self, title: str, text: str):
        nid = self._nid(NIF_INFO)
        nid.szInfoTitle, nid.szInfo = title[:63], text[:255]
        if not self.big_icon:
            self.big_icon = load_icon(self.icon_path, 64)
        nid.dwInfoFlags = NIIF_USER | NIIF_LARGE_ICON
        nid.hBalloonIcon = self.big_icon
        s32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def _show_menu(self):
        items = [i for i in (self.menu_fn() or [])]
        h = u32.CreatePopupMenu()
        cbs = {}
        for n, it in enumerate(items, 1):
            if it is None:
                u32.AppendMenuW(h, MF_SEPARATOR, 0, None)
                continue
            label, cb, *opt = it
            o = opt[0] if opt else {}
            flags = MF_STRING | (MF_GRAYED if cb is None else 0) | (MF_CHECKED if o.get("checked") else 0)
            u32.AppendMenuW(h, flags, n, label)
            if o.get("default"):
                u32.SetMenuDefaultItem(h, n, False)
            cbs[n] = cb
        pt = W.POINT()
        u32.GetCursorPos(ctypes.byref(pt))
        u32.SetForegroundWindow(self.hwnd)  # otherwise the menu doesn't close when clicking elsewhere
        cmd = u32.TrackPopupMenu(h, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY | TPM_BOTTOMALIGN,
                                 pt.x, pt.y, 0, self.hwnd, None)
        u32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        u32.DestroyMenu(h)
        if cbs.get(cmd):
            threading.Thread(target=cbs[cmd], daemon=True).start()

    def _proc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_APP_TRAY:
                ev = lp & 0xFFFF
                if ev == WM_CONTEXTMENU:
                    self._show_menu()
                elif ev in (NIN_SELECT, NIN_KEYSELECT, WM_LBUTTONDBLCLK):
                    threading.Thread(target=self.on_open, daemon=True).start()
                elif ev == NIN_BALLOONUSERCLICK and self.on_balloon:
                    payload = self.balloon_payload
                    threading.Thread(target=self.on_balloon, args=(payload,), daemon=True).start()
                return 0
            if msg == WM_APP_CALL:
                with self.lock:
                    calls, self._calls = self._calls, []
                for fn in calls:
                    fn()
                return 0
            if msg == self.taskbar_created:  # Explorer restarted: the icon must be added again
                self._notify_icon(NIM_ADD)
                return 0
            if msg == WM_CLOSE:
                s32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid(0)))
                u32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                u32.PostQuitMessage(0)
                return 0
        except Exception:  # never let an exception escape into the Win32 callback
            import logging
            logging.getLogger("tray").exception("tray message %#x", msg)
        return u32.DefWindowProcW(hwnd, msg, wp, lp)

    def _run(self):
        hinst = k32.GetModuleHandleW(None)
        self.taskbar_created = u32.RegisterWindowMessageW("TaskbarCreated")
        wc = WNDCLASSW()
        wc.lpfnWndProc, wc.hInstance, wc.lpszClassName = self._wndproc, hinst, "HuntCompanionTray"
        u32.RegisterClassW(ctypes.byref(wc))
        # a real (never shown) top-level window: message-only windows don't get TaskbarCreated
        self.hwnd = u32.CreateWindowExW(0, wc.lpszClassName, "Hunt Companion tray", 0, 0, 0, 0, 0,
                                        None, None, hinst, None)
        self._notify_icon(NIM_ADD)
        self.ready.set()
        if self._calls:
            u32.PostMessageW(self.hwnd, WM_APP_CALL, 0, 0)
        msg = W.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))
        for h in self.icons.values():
            u32.DestroyIcon(h)
        self.hwnd = None
