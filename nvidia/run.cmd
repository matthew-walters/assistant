@echo off
setlocal
cd /d "%~dp0"
uv run --no-project --python 3.12 --with-requirements torch.txt python speak.py torch %*
