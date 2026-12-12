"""Interactive sign-in in a dedicated, non-persistent macOS WebKit window."""
from .client import Client, SESSION, ServiceError, save


def login():
    from AppKit import NSApplication, NSWindow
    from Foundation import NSURL, NSURLRequest
    from PyObjCTools.AppHelper import callLater, runEventLoop
    from WebKit import WKWebView, WKWebViewConfiguration, WKWebsiteDataStore

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(0)
    frame = ((0, 0), (1100, 755))
    window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(frame, 15, 2, False)
    window.setReleasedWhenClosed_(False)
    window.setTitle_("网易云音乐 MCP · 请登录网易云音乐，验证成功后窗口将自动关闭")
    config = WKWebViewConfiguration.alloc().init()
    store = WKWebsiteDataStore.nonPersistentDataStore()
    config.setWebsiteDataStore_(store)
    view = WKWebView.alloc().initWithFrame_configuration_(frame, config)
    view.setAutoresizingMask_(18)
    window.setContentView_(view)
    view.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_("https://music.163.com/")))
    window.center()
    window.makeKeyAndOrderFront_(None)
    app.activateIgnoringOtherApps_(True)
    attempts = 0

    def poll():
        if not window.isVisible():
            print("用户已关闭登录窗口", flush=True)
            app.terminate_(None)
            return
        store.httpCookieStore().getAllCookies_(received)

    def received(entries):
        nonlocal attempts
        cookies = {str(c.name()): str(c.value()) for c in entries
                   if str(c.domain()).lstrip(".") in {"music.163.com", "163.com"}
                   and str(c.name()) in {"MUSIC_U", "__csrf", "NMTID"}}
        if not cookies.get("MUSIC_U"):
            callLater(2, poll)
            return
        client = Client(False)
        try:
            client.http.cookies.update(cookies)
            uid = client.user_id()
            save(SESSION, {"user_id": uid, "cookies": cookies})
        except ServiceError as exc:
            attempts += 1
            print("登录校验未通过", exc, flush=True)
            if attempts < 3:
                callLater(3, poll)
                return
        else:
            print("网易云音乐登录验证成功", flush=True)
        finally:
            client.close()
        app.terminate_(None)

    callLater(2, poll)
    print("已打开独立的网易云官网登录窗口", flush=True)
    runEventLoop()


if __name__ == "__main__":
    login()
