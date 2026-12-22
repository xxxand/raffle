# Raffle Helper (抽签助手)

[简体中文](README.md) | English

An offline, fair and traceable desktop raffle tool. The interface is in Chinese, all data stays on the local machine, and no network connection or cloud account is required.

## Features

- **Draw modes**: single draw, multi-person draw, continuous draw, repeatable draw, non-repeating draw, random grouping, and group draw.
- **Display styles**:
  - Auto roll: rapidly cycles through candidates and stops on the result. Default duration is 2 seconds and can be set to any value `>= 0`; it cannot be skipped. `0` seconds reveals the result immediately.
  - Manual stop: names keep rolling until the user presses Stop.
  - Single-pointer wheel: equal-probability sectors, only available for modes that draw one person at a time.
  - Fun card reveal: candidates are randomly mapped to card backs. With more than 20 people, users first pick a stack and then a card. All cards can be revealed after the draw.
- **Mode/display compatibility**: incompatible display styles are hidden automatically (for example, the wheel is not offered for multi-person draws, and random grouping only offers auto/manual roll).
- **Import**:
  - Text: paste directly, or load `.txt` / `.md` / `.csv` / `.tsv`, plus Word `.docx` files.
  - Any delimiter: newline, tab, comma, semicolon, space, auto-detection, or a custom regular expression.
  - Tables: `.xlsx` / `.xlsm` / `.csv` / `.tsv`; supports cell ranges such as `A1:B40`, with every non-empty cell treated as one entry.
  - Per-item regex extraction: apply one regex to every item, using the first non-empty capture group if present.
  - Quick grouping: `[Group]` / `# Group` headings, two columns (`name + group`), or automatic grouping by group size. No manual group creation required.
- **Multiple rosters**: create, import, edit members, rename, export, lock, and delete (moved to a recycle bin with undo).
- **Locking and forgotten passwords**: a locked roster still allows drawing and exporting, but editing requires its password. Passwords are stored locally only as PBKDF2 hashes. A forgotten password cannot be bypassed; restore from a backup or delete and rebuild the roster.
- **History and statistics**: every draw records time, roster, mode, rule, display style, results, and details. Filter by roster and time, export winners / full history / statistics, and view how many times each person has been drawn.
- **Appearance and audio**: default title “抽签助手”, white names under the title, default background `RGB(4, 5, 95)`, optional local background image, background music and result sound (off by default). Menus and controls default to Noto Sans CJK SC / Noto Sans SC (Source Han Sans), falling back to Microsoft YaHei, PingFang, etc. Stage Chinese defaults to Noto Serif CJK SC (Source Han Serif), English defaults to Lora. Chinese and English fonts are configured separately; choose any installed system font and/or import `.ttf` / `.otf` / `.ttc` files, with live preview, separate title/name sizes, and independent bold toggles. Missing fonts fall back automatically.
- **Window and fullscreen**: targets up to 1920×1080 and is always clamped to the available screen area. `F11` toggles fullscreen; `Esc` leaves fullscreen. UI scaling is supported; under WSLg the Windows DPI scale is detected automatically (fixing combo-box popups that failed to close or were mispositioned), and a manual scale can be set in Settings.
- **Configuration backup**: export/import a complete configuration ZIP containing settings, background image, music, sound effects, and optionally rosters, history, and imported font files.
- **Confirmation and undo**: deleting rosters/records and redrawing require confirmation. Deleted items go to the recycle bin and can be restored.

## Preset Regexes

| Example | Extracted | Regex |
|---|---|---|
| `张三2510` | `张三` | `^([^\d]+?)\d+$` |
| `张三2510` | `2510` | `(\d+)$` |
| `2510张三` | `张三` | `^\d+([^\d]+)$` |
| `2510张三` | `2510` | `^(\d+)` |

Unmatched items are dropped by default and counted in the preview; you may choose to keep the original value instead.

## Mode and Display Compatibility

| Mode | Auto roll | Manual stop | Wheel | Cards |
|---|---|---|---|---|
| Single draw | ✓ | ✓ | ✓ | ✓ |
| Multi-person draw (>1) | ✓ | ✓ | — | ✓ |
| Continuous draw (1 each) | ✓ | ✓ | ✓ | ✓ |
| Group draw (1 each) | ✓ | ✓ | ✓ | ✓ |
| Random grouping | ✓ | ✓ (stop manually) | — | — |

## Fairness

- Every draw uses Python's `secrets` / `SystemRandom` (the operating system's secure random source) to sample uniformly from the current candidate set. There are no weights and no hidden result adjustments.
- Duplicate names in a roster are treated as independent entries; this comes from the imported content itself.
- Non-repeating draws exclude previously drawn names within the current round. Changing mode/rule/roster/group or clicking “重新抽签” starts a new round and clearly explains that the drawn set will be reset.
- Every result is appended to the local log; old records are never overwritten. Redrawing keeps the old record and appends a new one.
- Logs do not promise bit-for-bit reproducibility across devices or versions. Export the full history for auditing.

## Run

Requires Python 3.10+.

```bash
python -m pip install -r requirements.txt
python -m raffle
# or
python run.py
```

Run tests:

```bash
python -m pip install pytest
python -m pytest -q tests
```

## Data Locations

- Windows: `%LOCALAPPDATA%\RaffleHelper`
- macOS: `~/Library/Application Support/RaffleHelper`
- Linux: `~/.local/share/RaffleHelper` (or `$XDG_DATA_HOME/RaffleHelper`)

The database is `raffle.db`, settings are `config.json`, and imported resources are stored under `assets/`. Set `RAFFLE_DATA_DIR` to use a different directory.

## Build Executables

Windows (creates `dist\抽签助手.exe`, no Python required on the target machine):

```bat
scripts\build_windows.bat
```

macOS (creates `dist/抽签助手.app`):

```bash
bash scripts/build_macos.sh
```

Linux (creates `dist/抽签助手`):

```bash
bash scripts/build_linux.sh
```

Packaging uses PyInstaller and includes the `assets/` directory. Optional fonts can be placed in `assets/fonts/` and are loaded at startup. Font files are large; add them as needed and follow their licenses. Windows `.exe` and macOS `.app` builds must be produced on their respective operating systems.

### Optional Fonts

| Purpose | Font | Link | License |
|---|---|---|---|
| UI default | Noto Sans CJK SC / Noto Sans SC | https://fonts.google.com/noto/specimen/Noto+Sans+SC <br> https://github.com/notofonts/noto-cjk | SIL OFL 1.1 |
| Chinese default | Noto Serif CJK SC / Noto Serif SC | https://fonts.google.com/noto/specimen/Noto+Serif+SC <br> https://github.com/notofonts/noto-cjk | SIL OFL 1.1 |
| Chinese alternative | Source Han Serif SC | https://github.com/adobe-fonts/source-han-serif/releases | SIL OFL 1.1 |
| English default | Lora | https://fonts.google.com/specimen/Lora <br> https://github.com/googlefonts/lora | SIL OFL 1.1 |

Download `.ttf` / `.otf` / `.ttc` files and use **Settings → Fonts → Import font file…** to select and preview them, or place them in `assets/fonts/`, or install them in the system and choose them from the font dropdown.

## Manual GitHub Actions Build

`.github/workflows/build.yml` is triggered manually only:

1. Open the repository's **Actions** page.
2. Select **Manual Build**.
3. Click **Run workflow** and choose a branch.

Artifacts from the run:

- `raffle-windows`: single-file Windows `抽签助手.exe`
- `raffle-macos`: macOS `raffle-macos.zip`

The workflow runs tests first, then packages on `windows-latest` and `macos-latest`.

## Project Structure

```
.
├── .github/workflows/build.yml   # Manual build workflow
├── raffle/                       # Application package
│   ├── __init__.py
│   ├── __main__.py               # `python -m raffle` entry point
│   ├── main.py                   # Entry point and bundled font loading
│   ├── models.py                 # Data models and settings
│   ├── storage.py                # SQLite storage, locking, stats, recycle bin
│   ├── importers.py              # Text/Word/spreadsheet import, regex, grouping
│   ├── draw.py                   # Secure random draws and random grouping
│   ├── exporter.py               # Exports and configuration bundles
│   └── ui/
│       ├── __init__.py
│       ├── main_window.py        # Main window and draw workflow
│       ├── widgets.py            # Stage, roll, wheel and card widgets
│       ├── import_dialog.py      # Import wizard
│       ├── roster_dialogs.py     # Roster manager, editor, unlock, recycle bin
│       ├── history_dialog.py     # Draw history and statistics
│       └── settings_dialog.py    # Settings, font import/preview, bundles
├── tests/                        # Core and UI tests
│   ├── test_core.py
│   └── test_ui.py
├── scripts/                      # Local packaging scripts
│   ├── build_windows.bat
│   ├── build_macos.sh
│   └── build_linux.sh
├── assets/                       # Optional fonts and packaged resources
│   └── README.md
├── run.py                        # Launch script
├── requirements.txt
├── ruff.toml
├── LICENSE                       # MITNC-1.0
├── README.md                     # Chinese README
└── README.en.md                  # English README
```

## License

This project is licensed under the **MIT + NO CLAUDE License (MITNC-1.0)**. See [LICENSE](LICENSE) for the full text.
