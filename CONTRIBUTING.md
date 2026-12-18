# Contributing to Event Photo Studio

Contributions, bug reports, and feature ideas are welcome!

## Local Development Setup

```powershell
git clone https://github.com/shahariar-pro/EventPhotoStudio.git
cd EventPhotoStudio
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py
```

## Guidelines

- Keep image processing logic in `image_engine.py` and UI code in `app.py`.
- Test both batch optimization (`.heic` + `.jpg` under 1 MB) and collage rendering before opening a pull request.
- Do not commit `.venv/`, `build/`, or `dist/` artifacts.
