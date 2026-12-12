"""Local stdio MCP tools for searching and managing NetEase Cloud Music."""

import logging
from contextlib import closing, contextmanager
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from .client import Client, ServiceError

mcp = FastMCP("netease-music", log_level="WARNING")
READ = ToolAnnotations(readOnlyHint=True)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False)
PositiveID = Annotated[int, Field(gt=0, strict=True)]


@contextmanager
def _connection(*, authenticated=True, writing=False):
    # Keep HTTP URLs, response bodies and local session contents out of MCP errors.
    try:
        with closing(Client(authenticated=authenticated)) as client:
            yield client
    except Exception:
        if writing:
            raise RuntimeError("写入未确认，请先读回歌单检查结果，勿直接重试。") from None
        raise RuntimeError("网易云读取失败，请检查网络和登录状态。") from None


@mcp.tool(annotations=READ)
def login_status() -> dict:
    """向网易云音乐服务端核验当前本地会话，隐藏账号和凭据。"""
    with _connection() as client:
        try:
            client.user_id()
        except ServiceError:
            return {"verified": False, "message": "未能验证会话，请检查网络，必要时运行 netease-music-login。"}
        return {"verified": True}


@mcp.tool(annotations=READ)
def search_music(query: str, limit: Annotated[int, Field(ge=1, le=100)] = 20) -> dict:
    """按歌曲名和歌手匿名搜索网易云音乐，返回歌曲 ID、歌手、专辑和毫秒时长。"""
    if not query.strip():
        raise ValueError("请输入搜索关键词。")
    with _connection(authenticated=False) as client:
        return {"songs": client.search(query.strip(), limit=limit)}


@mcp.tool(annotations=READ)
def list_my_playlists() -> dict:
    """登录后列出当前账号创建的所有网易云歌单。"""
    with _connection() as client:
        return {"playlists": client.owned()}


@mcp.tool(annotations=READ)
def get_playlist_detail(
    playlist_id: PositiveID,
    page: Annotated[int, Field(ge=1)] = 1,
    page_size: Annotated[int, Field(ge=1, le=100)] = 100,
) -> dict:
    """按网易云歌单顺序分页读取曲目。页码从 1 开始，按 has_more 继续。"""
    with _connection() as client:
        client.user_id()
        playlist = client.playlist(playlist_id)
        ids = playlist["track_ids"]
        start = (page - 1) * page_size
        requested = ids[start:start + page_size]
        details = {song["id"]: song for song in client.details(requested)}
        # Song details can arrive out of order or omit unavailable recordings.
        return {
            "playlist_id": playlist_id, "name": playlist["name"],
            "page": page, "page_size": page_size, "total": len(ids),
            "has_more": start + page_size < len(ids),
            "songs": [details.get(i, {"id": i, "detail_missing": True}) for i in requested],
        }


@mcp.tool(annotations=WRITE)
def create_private_playlist(name: Annotated[str, Field(min_length=1, max_length=40)]) -> dict:
    """登录后创建私密歌单并核实结果。请先检查同名歌单，避免重复创建。"""
    from .sync import create_private

    if not name.strip():
        raise ValueError("请输入歌单名。")
    with _connection(writing=True) as client:
        client.user_id()
        return create_private(client, name.strip())


@mcp.tool(annotations=WRITE)
def add_playlist_songs(
    playlist_id: PositiveID,
    song_ids: Annotated[list[PositiveID], Field(min_length=1, max_length=100)],
) -> dict:
    """向当前账号的网易云歌单添加最多 100 首歌，使用网易云歌曲 ID 并核实结果。"""
    from .sync import add_tracks

    if not 1 <= len(song_ids) <= 100 or len(set(song_ids)) != len(song_ids):
        raise ValueError("请传入 1 至 100 个不同的歌曲 ID。")
    with _connection(writing=True) as client:
        client.user_id()
        return add_tracks(client, playlist_id, song_ids)


@mcp.tool(annotations=WRITE)
def order_playlist(playlist_id: PositiveID, song_ids: list[PositiveID]) -> dict:
    """调整自建歌单顺序。必须提供全部现有网易云歌曲 ID，每个 ID 恰好一次。"""
    from .sync import order_tracks

    if not song_ids or len(set(song_ids)) != len(song_ids):
        raise ValueError("请提供完整且不重复的歌曲 ID 列表。")
    with _connection(writing=True) as client:
        client.user_id()
        if set(client.playlist(playlist_id)["track_ids"]) != set(song_ids):
            raise ValueError("目标顺序与现有歌单成员不一致。")
        return order_tracks(client, playlist_id, song_ids)


def main():
    # httpx request logging can include the session's CSRF query parameter.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
