# 抽签助手

面向 Windows、macOS 的离线中文桌面抽签应用。名单、抽签记录和设置保存在本机，不需要云端账号。

## 当前功能

- 单人、多人、连续抽签；支持重复或不重复抽取。
- 自动滚动（时长可调，0 秒直接揭晓）和手动停止。
- 名单粘贴、文本/Word/CSV/Excel 导入，支持自定义分隔符、正则提取和表格范围。
- 名单保存、锁定、计数统计、抽签历史与 CSV 导出。
- 随机分组和按组抽签的核心逻辑。
- 全屏、标题、背景色和本机配置。

## 运行

需要 Python 3.11 或更新版本。

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
raffle-assistant
```

也可以运行 `python -m raffle_assistant`。

## 测试与 Windows 打包

```bash
pytest
python scripts/build_windows.py
```

Windows 打包命令需要在 Windows 环境运行；生成物位于 `dist/抽签助手/`。
macOS 应在 macOS 环境单独构建应用包。

## 数据位置

数据保存在系统用户数据目录下的 `抽签助手/raffle.db` 和 `settings.json`。
从应用设置中可打开数据目录并导出配置。导出配置目前包含设置文件；背景及音频资源可在资源目录中自行备份。

## 抽签公平性

抽取使用操作系统安全随机源，抽取候选人在同一轮内等概率。软件不提供概率权重或隐藏的结果调整项。抽签历史记录名单快照、规则与结果，方便追溯；日志不承诺使用未来版本重放到完全相同的结果。
