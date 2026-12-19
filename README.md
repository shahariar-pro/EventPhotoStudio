# Event Photo Studio

![Python](https://img.shields.io/badge/Python-3.11%2B-blue)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6)
![License](https://img.shields.io/badge/License-MIT-green)

A lightweight Windows & macOS desktop application for preparing event photos (iPhone `.heic` and DSLR `.jpg`/`.png`) for websites under **1 MB** without sacrificing visual quality—plus an interactive **2–4 photo collage maker**.

---

## Screenshots

### Batch Photo Optimizer (`< 1 MB` JPG)
![Batch Photo Optimizer](docs/screenshots/batch-optimizer.png)

### Interactive Collage Maker (2–4 Photos)
![Collage Maker](docs/screenshots/collage-maker.png)

---

## Features

### 1. Batch Photo Optimizer (`< 1 MB` JPG)
- **HEIC & DSLR Ready:** Supports `.heic`, `.heif`, `.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, and `.tiff`.
- **Accurate Colors & Orientation:** Automatically applies EXIF orientation and converts embedded color profiles (such as iPhone Display P3) to web-standard sRGB.
- **Quality-First Compression:** Caps oversized dimensions (default `2560 px` long edge) and binary-searches the highest progressive JPEG quality (`68–94`) that fits under your target size (default `950 KB`, safely under `1 MB`).
- **Batch Processing:** Queue individual photos or entire folders (with optional subfolder scanning) with live progress and before/after size stats.

### 2. Interactive Collage Maker (2–4 Photos)
- **Flexible Layouts:**
  - **2 photos:** Side by Side, Top & Bottom
  - **3 photos:** 1 Left + 2 Right, 1 Top + 2 Bottom, 3 Columns, 3 Rows
  - **4 photos:** 2×2 Grid, 1 Left + 3 Right, 1 Top + 3 Bottom
- **Interactive Framing:** Click any photo in the preview and **drag** to reposition or **scroll** (or use the Zoom slider) to zoom in/out.
- **Borderless or Framed:** Toggle **No Border (Edge-to-Edge)** for seamless collages, or customize spacing, rounded corners, and background color.
- **Web-Ready Export:** Exports directly as a `< 1 MB` `.jpg` using the same quality-first optimizer.

---

## Quick Start (Windows)

### Option A: One-Click Launcher (Recommended — No Smart App Control Block)
1. Download the repository (**Code → Download ZIP** and extract it, or `git clone https://github.com/shahariar-pro/EventPhotoStudio.git`).
2. Double-click **`Launch_EventPhotoStudio.bat`**.
   - On the first run, it automatically checks for Python (installing it via `winget` if needed), creates `.venv`, installs dependencies, and launches the app.
   - On every run after that, it opens instantly.

### Option B: Run via PowerShell
```powershell
git clone https://github.com/shahariar-pro/EventPhotoStudio.git
cd EventPhotoStudio
.\Launch_EventPhotoStudio.bat
```

### macOS Quick Start
1. Install Python 3.11+ from [python.org/downloads/macos](https://www.python.org/downloads/macos/) *(includes `tkinter`; if using Homebrew, run `brew install python python-tk`)*.
2. Clone or download the repo, open **Terminal** in the `EventPhotoStudio` folder, and run:
   ```bash
   chmod +x Launch_EventPhotoStudio.command
   ./Launch_EventPhotoStudio.command
   ```
   *(After the first run, you can also double-click `Launch_EventPhotoStudio.command` in Finder.)*

### Option C: Standalone `.exe` (Releases)
1. Download `EventPhotoStudio.exe` from the **Releases** page.
2. Double-click to run.
   > **Note on Windows 11 Smart App Control / SmartScreen:** Because this open-source `.exe` is not signed with a paid code-signing certificate, Windows SmartScreen may show *"More info → Run anyway"*, or Windows 11 **Smart App Control** (when enabled) may block unsigned `.exe` downloads altogether. If that happens, use **Option A (`Launch_EventPhotoStudio.bat`)**.

---

## Building the Standalone `.exe`

```powershell
.\.venv\Scripts\pip install pyinstaller
.\.venv\Scripts\pyinstaller --noconfirm --clean --onefile --windowed --name EventPhotoStudio --collect-all customtkinter --collect-all pillow_heif app.py
```

The executable will be generated at `dist/EventPhotoStudio.exe`.

---

## License

MIT License — see [LICENSE](LICENSE) for details.
