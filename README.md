# X 互动星球

把 X（推特）的回复与提及记录排成一个可以旋转的 3D 头像球。搜索昵称或 `@用户名` 就能把对方转到正面，点击头像可以查看双方的互动次数。

支持 Grok Bot 私有 Skill 和本地命令行。已有头像 ZIP 时，无需 X API 密钥。生成的 HTML 内嵌头像和渲染代码，可在浏览器中离线打开。

## 给 Grok Bot 使用

[下载完整工具包](https://github.com/ShouyiLee/x-interaction-sphere/archive/refs/heads/main.zip)，发给 Grok Bot，并附上下面这段话。请保留 `SKILL.md`、`scripts/` 和 `assets/` 的相对位置。

> 请把附件中的工具解压到云端电脑的持久目录，找到 SKILL.md 所在文件夹，命名为 interaction-sphere。按照 SKILL.md 准备环境，用自带的模拟数据运行自检。通过后把这个流程保存为私有技能“互动星球”，记住脚本和模板的位置。不要把我的头像或令牌存进技能。

然后附上自己的互动数据 ZIP，告诉 Bot 想要什么效果。例如：

> 用这份数据生成可旋转的互动星球，给我离线 HTML 和 16 秒循环视频。

> 只保留双向互动的账号，给互动总数超过 5 次的人加金圈，再导出一张高清图片。

如果 Bot 已能导出 X 互动数据，也可以让它沿用原来的导出流程。详见 [技能说明](SKILL.md) 和 [Grok Bot 私有技能文档](https://docs.grok.com/grok-bot/skills-routines-and-automations)。

## 本地运行

需要 Python 3.10 或更新版本。以下命令在 macOS 或 Linux 终端中执行。

```sh
git clone https://github.com/ShouyiLee/x-interaction-sphere.git interaction-sphere
cd interaction-sphere
python3 -m venv .venv
. .venv/bin/activate
python -m pip install "Pillow>=10.1"
python scripts/selftest.py
```

自检只使用虚构账号，无需提供真实数据。准备好自己的 ZIP 后，将示例路径替换为实际文件路径。

```sh
python scripts/sphere.py "data/2026-01-02-interaction-avatars.zip" -o outputs/sphere.html
```

在浏览器中打开 `outputs/sphere.html`，拖动旋转，用滚轮或双指缩放。按 `/` 搜索，空格暂停或继续。点击「保存图片」可直接下载 PNG。

### 导出视频和高清图

命令行导出媒体时再安装 Playwright、Chromium 和 FFmpeg。若已有 Chromium，可用环境变量 `SPHERE_CHROME` 指向浏览器可执行文件。

```sh
python -m pip install playwright imageio-ffmpeg
python -m playwright install chromium
python scripts/selftest.py --media
python scripts/sphere.py "data/2026-01-02-interaction-avatars.zip" \
  -o outputs/mutual.html --only mutual --gold-over 5 --png --video --seconds 16
```

这条命令生成离线 HTML、2160 × 2160 PNG 和 1080 × 1080、30 帧/秒的静音 MP4。已有同名文件时请换名，确认需要覆盖才使用 `--force`。

| 常用参数 | 效果 |
| --- | --- |
| `--date YYYY-MM-DD` | 指定数据日期，默认从输入文件名识别 |
| `--only mutual` | 只保留双向互动 |
| `--only in` 或 `--only out` | 只保留对方单向互动或自己单向互动 |
| `--top 30` | 按互动总数取前 30 人 |
| `--mode classic`、`heat`、`direction` | 等大排列、按互动量改变大小、按方向描边 |
| `--gold-over 5` | 互动总数大于 5 次的头像加金圈 |

## 数据格式

ZIP 内放一份 `manifest.json` 或 UTF-8 的 `manifest.csv`，以及清单列出的头像。两种清单同时存在时优先读取 JSON。可以直接传入含清单的目录或清单文件路径。每个账号一条记录，支持 1 至 2500 个账号。

```json
[
  {
    "username": "example_01",
    "user_id": "10001",
    "name": "示例用户",
    "filename": "example_01.jpg",
    "inbound_count": 2,
    "outbound_count": 1
  }
]
```

必填项为 `username`、`inbound_count`（对方回复或提及我）和 `outbound_count`（我回复或提及对方）。计数须为非负整数且合计大于零。建议将用户 ID 保存为字符串。头像路径相对于清单，缺图时使用用户名首字母占位。

## 数据和隐私

- 默认从本地文件读取。可选的 [X 采集脚本](scripts/collect.py) 只在单独运行时访问 X，需自行授权并通过环境变量 `X_BEARER_TOKEN` 提供令牌，API 可能计费。结果受可访问范围和历史窗口限制。
- 导出的 HTML 包含本次生成时选入的账号、头像和双向计数。页面上临时筛选后，其他账号仍在文件中。需要分享部分账号时，请先用 `--only` 或 `--top` 重新生成。
- 工具包可以单独传给 Bot。请将个人数据、导出结果和凭据留在仓库之外。
