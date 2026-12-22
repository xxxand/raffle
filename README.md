# 抽签助手

[English](README.en.md) | 简体中文

一款离线、公平、可回溯的桌面抽签工具。界面与提示均为中文，数据只保存在本机，不需要联网或云端账号。

## 功能概览

- **抽签模式**：单人抽签、多人抽签、连续抽签、重复抽签、不重复抽签、随机分组、分组抽签。
- **展示方式**：
  - 自动滚动：快速轮流展示候选人，默认 2 秒，可调为任意 `>= 0` 秒，滚动期间不可跳过；0 秒直接揭晓。
  - 手动停止：快速轮播，按下“停止”时现场抽取。
  - 单指针转盘：等概率扇形，仅用于每次抽 1 人的模式。
  - 趣味翻牌：候选随机映射到牌背；超过 20 人时先选一摞再选牌；抽完可展示所有牌。
- **模式与展示兼容性**：程序会根据模式与人数自动过滤不兼容的展示方式（例如多人抽签不提供转盘，随机分组仅提供自动/手动滚动）。
- **导入方式**：
  - 文本：直接粘贴、`.txt` / `.md` / `.csv` / `.tsv`，以及 Word `.docx`。
  - 任意分隔符：换行、Tab、逗号、分号、空格、自动识别或自定义正则分隔符。
  - 表格：`.xlsx` / `.xlsm` / `.csv` / `.tsv`，支持选取单元格范围（如 `A1:B40`），每个非空单元格为一个项目。
  - 统一正则提取：可对每一项应用统一正则，支持分组取第一个非空分组。
  - 快速分组：按 `[组名]` / `# 组名` 标题、每行“姓名 + 组名”两列，或按人数自动分组；无需手动建组。
- **多套名单**：可新建、导入、编辑成员、重命名、导出、锁定和删除（进入回收站，可撤销）。
- **锁定与忘记密码**：锁定后编辑需要密码，仍可抽签和导出；密码仅在本机以 PBKDF2 哈希保存。忘记密码无法绕过，只能从备份恢复或删除名单重建。
- **记录与统计**：每次抽签都会记录时间、名单、模式、规则、展示方式、结果和详情；支持按名单与时间筛选、导出中奖名单/完整记录/统计结果，并统计每个人被抽中的次数。
- **外观与声音**：默认标题“抽签助手”，上半部分标题、下半部分白色姓名；默认背景 `RGB(4, 5, 95)`，可换任意本地背景图；支持背景音乐与抽中音效（默认关闭）。菜单与控件界面默认使用 Noto Sans CJK SC / Noto Sans SC（思源黑体），缺失时回退到微软雅黑、苹方等系统字体。舞台中文字体默认思源宋体，英文默认 Lora；中英文字体分别设置，可从系统已有字体中选择，也可导入 `.ttf` / `.otf` / `.ttc` 字体文件；标题/姓名可分别设置字号与是否加粗，并在设置中实时预览，字体缺失时自动回退。
- **窗口与全屏**：默认目标 1920×1080 以内，并自动限制在当前显示器可用区域内；支持 F11 切换全屏，`Esc` 退出全屏。支持界面缩放；WSLg 下自动读取 Windows 的 DPI 缩放（修复下拉框不自动收起与错位的问题），也可在设置中手动指定。
- **配置迁移**：可导出/导入全套配置 ZIP，包含设置、背景图、音乐、音效，并可选择带入名单与历史记录。
- **二次确认与撤销**：删除名单、删除记录、重新抽签均有二次确认；删除可撤销，回收站可恢复。

## 预设正则

| 示例 | 提取结果 | 正则 |
|---|---|---|
| `张三2510` | `张三` | `^([^\d]+?)\d+$` |
| `张三2510` | `2510` | `(\d+)$` |
| `2510张三` | `张三` | `^\d+([^\d]+)$` |
| `2510张三` | `2510` | `^(\d+)` |

未匹配的项默认丢弃并在预览中提示数量，也可选择保留原项。

## 模式与展示兼容性

| 模式 | 自动滚动 | 手动停止 | 单指针转盘 | 趣味翻牌 |
|---|---|---|---|---|
| 单人抽签 | ✓ | ✓ | ✓ | ✓ |
| 多人抽签（>1 人） | ✓ | ✓ | — | ✓ |
| 连续抽签（每次 1 人） | ✓ | ✓ | ✓ | ✓ |
| 分组抽签（每次 1 人） | ✓ | ✓ | ✓ | ✓ |
| 随机分组 | ✓ | ✓（滚动后停止） | — | — |

## 公平性与可复现性

- 所有抽取使用 Python `secrets` / `SystemRandom`（操作系统安全随机源）从当前候选集合中均匀抽样，不设权重、不设任何结果调整后门。
- 名单里重复出现的同名项会被当作独立项目，这是导入内容本身决定的。
- 不重复抽签在当前一轮中排除已抽中姓名；切换模式/规则/名单/分组或点击“重新抽签”会开启新一轮，并在确认框中说明会清空本轮已抽记录。
- 每次结果都会追加日志，旧记录不会被覆盖。重新抽签会保留旧记录并追加新记录。
- 日志不承诺跨设备或跨版本精确复现同一随机结果；如需核查，可导出完整记录。

## 运行

需要 Python 3.10+。

```bash
python -m pip install -r requirements.txt
python -m raffle
# 或
python run.py
```

运行测试：

```bash
python -m pip install pytest
python -m pytest -q tests
```

## 数据保存位置

- Windows：`%LOCALAPPDATA%\RaffleHelper`
- macOS：`~/Library/Application Support/RaffleHelper`
- Linux：`~/.local/share/RaffleHelper`（或 `$XDG_DATA_HOME/RaffleHelper`）

数据库文件为 `raffle.db`，配置为 `config.json`，导入的配置包资源保存在 `assets/` 下。可通过环境变量 `RAFFLE_DATA_DIR` 指定其它目录。

## 编译为可执行程序

Windows（生成 `dist\抽签助手.exe`，目标电脑无需安装 Python）：

```bat
scripts\build_windows.bat
```

macOS（生成 `dist/抽签助手.app`）：

```bash
bash scripts/build_macos.sh
```

Linux（生成 `dist/抽签助手`）：

```bash
bash scripts/build_linux.sh
```

打包使用 PyInstaller，`assets/` 会一并打入。可选字体放在 `assets/fonts/` 即可在启动时自动加载；字体文件较大，请按需放入并遵守字体授权。Windows 的 `.exe` 与 macOS 的 `.app` 需分别在对应系统上构建。

### 可选字体下载

| 用途 | 字体 | 链接 | 授权 |
|---|---|---|---|
| 界面默认 | Noto Sans CJK SC / Noto Sans SC（思源黑体） | https://fonts.google.com/noto/specimen/Noto+Sans+SC <br> https://github.com/notofonts/noto-cjk | SIL OFL 1.1 |
| 中文默认 | Noto Serif CJK SC / Noto Serif SC（思源宋体同源） | https://fonts.google.com/noto/specimen/Noto+Serif+SC <br> https://github.com/notofonts/noto-cjk | SIL OFL 1.1 |
| 中文替代 | 思源宋体 Source Han Serif SC | https://github.com/adobe-fonts/source-han-serif/releases | SIL OFL 1.1 |
| 英文默认 | Lora | https://fonts.google.com/specimen/Lora <br> https://github.com/googlefonts/lora | SIL OFL 1.1 |

下载 `.ttf` / `.otf` / `.ttc` 后，可直接在 **设置 → 字体** 中点击“导入字体文件…”选择并预览；也可以放入 `assets/fonts/`，或在系统中安装后在字体下拉列表中直接选择。

## GitHub Actions 手动构建

仓库包含 `.github/workflows/build.yml`，仅支持手动触发：

1. 打开 GitHub 仓库的 **Actions** 页面。
2. 选择 **Manual Build**。
3. 点击 **Run workflow**，选择分支后运行。

构建完成后，在该次运行的 Artifacts 中下载：

- `raffle-windows`：Windows 单文件 `抽签助手.exe`
- `raffle-macos`：macOS 应用压缩包 `raffle-macos.zip`

工作流会先运行测试，再分别在 `windows-latest` 和 `macos-latest` 上打包。

## 目录结构

```
.
├── .github/workflows/build.yml   # 手动构建工作流
├── raffle/                       # 应用包
│   ├── __init__.py
│   ├── __main__.py               # python -m raffle 入口
│   ├── main.py                   # 程序入口与字体加载
│   ├── models.py                 # 数据模型与设置
│   ├── storage.py                # SQLite 存储、锁定、统计、回收站
│   ├── importers.py              # 文本/Word/表格导入、正则、分组
│   ├── draw.py                   # 安全随机抽签与随机分组
│   ├── exporter.py               # 导出与配置包
│   └── ui/
│       ├── __init__.py
│       ├── main_window.py        # 主窗口与抽签流程
│       ├── widgets.py            # 舞台、滚动、转盘、翻牌
│       ├── import_dialog.py      # 导入向导
│       ├── roster_dialogs.py     # 名单管理、编辑、解锁、回收站
│       ├── history_dialog.py     # 抽签记录与统计
│       └── settings_dialog.py    # 设置、字体导入预览、配置包
├── tests/                        # 核心与界面测试
│   ├── test_core.py
│   └── test_ui.py
├── scripts/                      # 本地打包脚本
│   ├── build_windows.bat
│   ├── build_macos.sh
│   └── build_linux.sh
├── assets/                       # 可选字体等打包资源
│   └── README.md
├── run.py                        # 启动脚本
├── requirements.txt
├── ruff.toml
├── LICENSE                       # MITNC-1.0
├── README.md                     # 中文说明
└── README.en.md                  # English README
```
