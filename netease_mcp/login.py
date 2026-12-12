"""Sign in using the official NetEase app. Keep credentials out of tool output."""
import argparse
import os
import sys
import time
from uuid import uuid4

import qrcode

from .client import Client, CONFIG, SESSION, ServiceError, save


def login():
    client = Client(authenticated=False)
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = client.call("login/qrcode/unikey", type=3)["unikey"]
    path = CONFIG / f"login-{uuid4().hex}.png"
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
        qrcode.make(f"https://music.163.com/login?codekey={key}", box_size=6).save(f, format="PNG")
    print(path, flush=True)
    previous = None
    for _ in range(90):
        time.sleep(2)
        status = client.call("login/qrcode/client/login", key=key, type=3)["code"]
        if status == 803:
            uid = client.user_id()
            cookies = {c.name: c.value for c in client.http.cookies.jar if c.name in {"MUSIC_U", "__csrf", "MUSIC_A", "NMTID"}}
            if "MUSIC_U" not in cookies:
                raise ServiceError("未取得会话，请重新扫码")
            check = Client(False)
            check.http.cookies.update(cookies)
            if check.user_id() != uid:
                raise ServiceError("会话校验失败")
            save(SESSION, {"user_id": uid, "cookies": cookies})
            print("已登录，服务端验证通过", flush=True)
            return
        if status == 800:
            break
        if status not in (801, 802):
            raise ServiceError(f"扫码状态异常 {status}")
        if status != previous:
            print("等待扫码" if status == 801 else "等待手机确认", flush=True)
            previous = status
    raise SystemExit("登录二维码过期")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qr", action="store_true", help="直接生成网易云 App 扫码登录二维码")
    args = parser.parse_args()
    try:
        if sys.platform == "darwin" and not args.qr:
            from .web_login import login as interactive
            interactive()
        else:
            login()
    except ServiceError as exc:
        if "8821" in str(exc):
            raise SystemExit("网易云拒绝本次扫码登录。请更新手机 App 或在 macOS 上使用官网登录窗口。")
        raise SystemExit(str(exc))


if __name__ == "__main__":
    main()
