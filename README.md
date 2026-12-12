# 网易云音乐 MCP 与 QQ 音乐歌单迁移

本地运行的 Python MCP 服务。可搜索网易云音乐、管理个人歌单，也可按 QQ 音乐的原顺序，把确认匹配的录音复制到一个新的网易云私密歌单。同步只涉及曲目 ID 和元数据，无需下载音频。

## 安装

推荐在 macOS 上使用 Python 3.12。项目使用 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 通过标准输入输出提供工具。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
codex mcp add netease-music -- "$PWD/.venv/bin/netease-music-mcp"
codex mcp get netease-music
.venv/bin/netease-music-login
```

在 Mac 的独立窗口中完成[网易云音乐官网](https://music.163.com/)登录。服务端验证成功后保存当前账号的会话，窗口自动关闭。也可运行 `.venv/bin/netease-music-login --qr`，用网易云音乐 App 扫描终端给出的本地图片。二维码过期时重新生成。若扫码返回 8821，可使用官网窗口完成平台要求的验证。不要在聊天、仓库或工单中发送会话文件。

服务使用网易云音乐网页接口，协议可能变化。接口路径与参数可对照 [NeteaseCloudMusicApi](https://www.npmjs.com/package/NeteaseCloudMusicApi)。本项目与音乐平台无隶属关系。版权、地区及账号权限可能影响搜索、收藏或播放。歌单成员读回验证只确认 ID 与顺序。

## MCP 工具

| 名称 | 用途 |
| --- | --- |
| `login_status` | 在线核验会话 |
| `search_music` | 匿名搜索歌曲、歌手、专辑名和时长 |
| `list_my_playlists` | 读取登录账号的自建歌单 |
| `get_playlist_detail` | 分页读回歌单，缺失详情时保留 ID 和位置 |
| `create_private_playlist` | 新建私密歌单，遇到同名歌单会停止 |
| `add_playlist_songs` | 一次添加最多 100 个不同的曲目 ID，跳过已有成员并读回 |
| `order_playlist` | 接收现有歌单的完整排列，成员有变时拒绝写入 |

## 按原顺序复制

先准备已登录的 QQ 音乐 Python 环境。导出模块依赖 `qq_music_api.client.QQMusicClient` 及其 `list_my_playlists` 和 `_musicu` 接口，需使用支持自建歌单完整分页的版本。将 `QQ_PYTHON` 设为该环境的 Python 路径，将 `QQ_PLAYLIST_ID` 设为数字歌单 ID。以下命令在项目目录运行。已有符合 `qq_source.py` 格式的导出时，可从生成计划开始。

```sh
"$QQ_PYTHON" -m netease_mcp.qq_source "$QQ_PLAYLIST_ID" data/source.json
.venv/bin/python -m netease_mcp.plan data/source.json data/plan.json --extended
.venv/bin/python -m netease_mcp.albums data/plan.json data/albums.json
.venv/bin/python -m netease_mcp.refine data/source.json data/plan.json data/albums.json data/verified-plan.json
.venv/bin/python -m netease_mcp.report data/verified-plan.json data/review.csv --pending-only
.venv/bin/python -m netease_mcp.sync data/source.json data/verified-plan.json data/sync
```

上面的流程只读远端。写入前重新导出 QQ 歌单，核对计划和来源一致后再执行以下命令。

```sh
"$QQ_PYTHON" -m netease_mcp.qq_source "$QQ_PLAYLIST_ID" data/fresh.json
.venv/bin/python -m netease_mcp.sync data/fresh.json data/verified-plan.json data/sync --apply
```

- QQ 导出核对两轮分页的顺序、数量和歌单归属。匹配时保留原有多版本和低评论歌曲，检查曲名、艺人、专辑、时长和录音版本。遇到同名歧义时，用专辑发行日和曲序复核。多条 QQ 记录指向同一目标 ID 时，保留一个，其他逐条列入待核表。
- 搜索缓存保存在输出目录。开始独立的新一轮检索时可换用新的缓存目录。继续同步到原目标时保留同一 `data/sync` 目录及其中的 `binding.json`。更换绑定目录将启动新的迁移。
- 首次写入独立的私密歌单。若目标名称已被使用，会尝试追加“（QQ 同步）”。绑定后按 ID 检查账号和目标，保留手动改名，发现成员或顺序有手动变动时暂停。不会清空现有歌单或自动删除歌曲。
- 每批最多 100 首，写前保存意图，写后核对完整成员。结果未知时先读回。若创建未确认、写入不全或目标异常，请检查绑定和当次快照，避免重复创建。完成标志为对应运行目录的 `verified.json`。
- 缓存与快照含个人收藏信息，保存在被 Git 忽略的 `data/`。登录信息位于当前账号的 `~/.config/netease-music-mcp/session.json`，以本地明文、仅文件所有者可读写的方式保存。请勿上传这些文件。

## 复核后补入

若已逐曲核对过待定项，可在本地准备 `data/review-decisions.json`，内容为对象数组。每项填写来源录音的 `source_id`、`source_type`、已检索候选的 `target_id` 和具体依据 `reason`。仅对曲名、版本、时长一致的候选开放复核。程序会核实在线详情，拒绝重复 ID、已确认项变更和不在原计划内的候选。

```sh
.venv/bin/python -m netease_mcp.review data/verified-plan.json data/review-decisions.json data/final-plan.json
.venv/bin/python -m netease_mcp.report data/final-plan.json data/pending.csv --pending-only
"$QQ_PYTHON" -m netease_mcp.qq_source "$QQ_PLAYLIST_ID" data/fresh.json
.venv/bin/python -m netease_mcp.sync data/fresh.json data/final-plan.json data/sync --apply
```

## 开发与验证

```sh
.venv/bin/python -m unittest discover -s tests
```

测试使用合成数据和模拟服务，无需登录。版本变更见 [项目记录](CHANGELOG.md)。
