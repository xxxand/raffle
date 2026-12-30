# 抽签助手

离线中文抽签工具，提供桌面和命令行两种界面。Windows 版双击 `抽签助手.exe`，macOS 版解压后打开 `抽签助手.app`。在终端运行 `raffle cli` 可用键盘操作。两种界面共用本机的名单、候选池、设置和历史，无需账号和网络。

## 第一次抽签

1. 点 **导入名单**，粘贴姓名或打开文件。点 **预览** 核对分组、姓名、重复项和未匹配项，再选择追加、替换或新建名单。
2. 在下方选名单、抽签模式、人数和展示方式。默认不重复，自动滚动 2 秒后揭晓。**F11** 切换全屏，**Esc** 退出全屏。
3. 点 **开始抽签**。需要回看时，打开 **历史与导出**，按名单、日期、抽签模式、姓名或组名筛选。可多选记录导出，未选中时导出全部筛选结果。

| 模式 | 规则 |
| --- | --- |
| 单人抽签 | 每次一人，可用单指针转盘。 |
| 多人抽签 | 同时抽出指定人数。 |
| 连续抽签 | 分别设置每轮人数和轮数。每轮单独揭晓、记账；每轮一人时也能用转盘。可在当前轮结束后停止。 |
| 按组抽签 | 各组抽相同人数，或只抽指定组。每组可用人数在开始前统一检查。 |
| 随机分组 | 按组数均分，或按每组人数分配、余数单列最后一组。可直接展示或逐组揭晓。结果写入当前名单和历史，不计入中奖次数。 |

自动滚动逐渐减速，进行中不可跳过；时长设为 0 即直接揭晓。手动模式点 **停止并揭晓**。翻牌时先洗牌，每摞最多 18 张，选完后高亮选中的牌。允许重复时，每选一张重新洗牌。

## 命令行

安装 Python 包后可用 `raffle` 或 `python -m raffle`。下载独立版后，在程序所在目录用 `./raffle`（Linux、macOS）或 `.\raffle.exe`（Windows PowerShell）替换下文的 `raffle`。终端独立版支持无图形环境的 Linux、WSL 和 SSH。

```bash
raffle                       # 启动桌面版，也可用 raffle gui
raffle cli                   # 中文交互菜单
raffle --version
raffle --help
raffle draw --help           # 每条命令都可用 --help 查看参数
```

独立版通过同目录的 `抽签助手`、`抽签助手.exe` 或 `抽签助手.app` 启动桌面版。只安装终端独立版时，不带参数进入交互菜单。

菜单用 **↑↓** 选择、**Enter** 确认，也可直接按数字。**Esc** 返回，主菜单按 **q** 退出。抽签可选自动减速、手动按 **空格** 揭晓或立即揭晓。结果页按 **Enter** 再抽一次，按 **H** 查看历史。`raffle cli --no-animation` 跳过动画，`--no-color` 关闭颜色。

### 临时抽签

```bash
raffle draw 张三 李四 王五 -n 2
raffle draw 张三 李四 --repeat -r 3 --json
raffle draw -f 名单.xlsx --sheet 一班 --range B2:B50 --animate 3
raffle group -f 名单.txt --size 4
printf '张三\n李四\n王五\n' | raffle draw --plain
```

直接给姓名、用 `-f` 读文件或传入管道文本时，只使用本次输入，**不写入名单或历史**。管道默认每行一个姓名，也可用 `-f -` 明确读取标准输入。空管道会报错。文件支持下文的导入格式，`--separator 逗号` 可拆分文本，`--regex '(\D+)'` 可提取姓名，`--dedup` 按组名和姓名去重。

### 使用已保存的名单

```bash
raffle list create 一班       # 新建并切换
raffle list add 张三 李四 王五 赵六
raffle list                  # 星号标出当前名单
raffle list show 一班
raffle draw -l 一班 -n 2 -r 2
raffle history -l 一班 --search 张三
raffle history show 1        # 按记录编号查看候选快照和结果
raffle stats -l 一班
raffle reset -l 一班         # 确认后重置候选池，保留累计次数
raffle group -l 一班 -n 2 --save
raffle draw -l 一班 --each-group --manual
raffle draw -l 一班 --group "第 1 组"
```

在终端直接运行 `raffle draw` 使用当前名单；脚本中建议用 `-l` 明确指定。直接命令默认抽一轮、一人、不重复，`--repeat` 开启有放回抽取。`-n` 指每轮人数，按组时指每组人数；`-r` 指轮数。开始前检查所有轮次，每轮保存成功后再公布结果。中途取消会保留已完成的轮次。`group` 默认只展示，加 `--save` 才更新成员组别并记录分组。

```bash
raffle import 名单.csv --layout group-first --skip-header --dedup --preview
raffle import 名单.csv --layout group-first --skip-header --dedup -l 一班
raffle list use 一班
raffle list lock 一班
raffle list unlock 一班
raffle list delete 一班
```

`import` 默认追加，`--preview` 只预览，`--replace` 替换成员。`--layout` 可选 `normal`（普通名单）、`group-first`（组名在前）、`name-first`（姓名在前）和 `headings`（组名标题行）。锁定和解锁时在终端隐式输入密码。删除的名单可在桌面版回收站找回。

### 导出、设置和脚本

```bash
raffle export 中奖名单.xlsx -l 一班
raffle export 抽签日志.json --log
raffle config
raffle config set duration 3
raffle config set repeat true
raffle data-dir
raffle backup 备份.zip
raffle restore 备份.zip
```

- `config set` 修改共享设置，交互菜单读取重复规则、滚动时长、顺序和速度。`RAFFLE_DATA_DIR` 可为两个界面指定独立的数据目录。
- `--plain` 在抽签时每行输出一个姓名。`--json` 输出结构化结果，单轮为对象，多轮为数组。每轮含 `list`、`round`、`count`、`remaining`、`winners` 和 `record_id`；中奖条目含 `id`、`name`、`group`。临时抽签的 `list` 和 `record_id` 为 `null`。
- 诊断信息写入标准错误。成功退出码为 `0`，操作失败为 `1`，参数解析失败为 `2`，中止为 `130`。重定向或使用 `--plain`、`--json` 时关闭动画；`--manual` 需要交互式终端。
- 覆盖文件、替换成员、覆盖分组、删除、重置和恢复需要确认。非交互脚本需显式传 `--yes`。恢复前自动备份本机数据。

## 快速导入

- 文本：粘贴、TXT、Markdown、Word（DOCX），支持换行、逗号、空格、制表符、自定义分隔符和正则分隔。
- 表格：CSV、TSV、Excel（XLSX、XLSM），可选工作表和 `A1:B40` 等范围。普通模式每个非空单元格是一项。旧版 DOC、XLS 请先另存为 DOCX、XLSX。
- 分组：选 **组名在前** 或 **姓名在前**，直接粘贴两列或导入表格。有表头时勾选 **跳过首行**。也可选 **组名标题行**，粘贴下面的文本：

```text
[一组]
张三
李四
[二组]
王五
赵六
```

正则提取在拆分后逐项执行。内置 `张三2510`、`2510张三` 提取姓名或编号的四种规则。自定义表达式优先取第一个捕获组，无捕获组时取完整匹配。未匹配项在预览中计数，确认后只导入表中所列内容。

## 公平性和记录

抽取使用 Python `secrets` 调用操作系统随机源。候选池中每个条目等概率；按组抽签时每组独立抽取。重复姓名按不同编号计数，默认保留，导入时可勾选组内去重。滚动顺序仅影响显示。

- **不重复**：已抽中条目退出本名单的候选池，重启后继续有效。人数不足时停止，需明确确认重置。**允许重复**：每抽一人立即放回，同轮可能重名，不改变原有的不重复池。
- **重新抽签** 需要确认，保留原记录并另记重抽。不重复时从剩余人员抽取。**重置候选池** 经确认后恢复整套名单的资格，保留累计次数并写入日志。
- 每轮保存时间、规则、候选快照、结果和条目编号。记录用于回看，不保存可重放的随机种子。旧版记录缺少条目编号，升级时无法推断旧版候选池或区分过去同名者。
- 名单、统计、抽签日志和中奖名单可导出为 Excel、CSV、TXT、Word 或 JSON。导出长日志建议用 JSON，Excel 单元格有长度上限。

## 名单、设置和备份

**名单管理** 可新建、改名、复制、编辑及锁定。锁定限制应用内的修改，仍可抽签和导出。忘记密码可复制为新名单，原件保持锁定；副本从零次开始。名单、成员或记录删除前会要求确认，可在 **名单管理 → 回收站** 恢复。删除记录不回滚中奖次数或抽签资格。

**设置** 可修改标题、字号、滚动顺序和速度、转盘时长、翻牌后是否展示全部、背景色、图片、背景音乐、揭晓音效和音量。默认背景为 RGB `(4, 5, 95)`，默认静音。显示区使用 Lora 和 Noto Serif SC，初始窗口按屏幕可用区域缩放，最高 1920 × 1080。

**设置 → 数据与备份** 可打开本机目录，或将已保存的设置、图片、音频、名单、回收站和历史打成 ZIP。换电脑时在此导入 ZIP，确认覆盖前会自动备份本机数据。名单锁用于防误改，数据库和备份包均为明文，请妥善保管。

## 开发和打包

安装 Python 3.11 或更新版本，在项目目录创建并激活虚拟环境：

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
raffle
```

```bash
python -m pytest -q
ruff check src tests scripts
python scripts/build_windows.py
```

打包脚本使用当前操作系统的 PyInstaller，产物在 `dist/`。Windows 生成 `抽签助手.exe` 和 `raffle.exe`，Linux 生成 `抽签助手` 和 `raffle`，macOS 生成 `抽签助手.app` 和 `raffle`。终端程序单独打包，不依赖 Qt。也可在 GitHub Actions 手动运行 `Build macOS app` 构建 Intel 版的两个 ZIP。发行包没有商业代码签名或 Apple 公证。

项目采用 [MITNC-1.1](LICENSE)。随附的 Lora 和 Noto Serif SC 字体使用 [SIL Open Font License 1.1](src/raffle/fonts/OFL.txt)。

## Linux 与 WSLg

在 WSL2 的 Ubuntu 终端进入项目目录。已安装项目时，运行 `raffle` 或 `python -m raffle`；使用 Linux 独立版时，运行 `./dist/抽签助手`。Windows 和 WSL 各自保存数据，可用完整配置 ZIP 互相迁移。

WSLg 使用 Wayland 显示窗口，音频通过 WSLg 的音频设备播放。如果终端预设了其他 Qt 显示后端，可运行：

```bash
QT_QPA_PLATFORM=wayland ./dist/抽签助手
```

Linux 独立程序依赖构建机的系统库版本。其他发行版或较旧的 glibc 系统建议在目标机器按上方步骤运行源码或重新打包。使用 X11 时需安装 Qt 所需的 XCB 库。
