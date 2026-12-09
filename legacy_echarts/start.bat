@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ================================================
echo   退货与履约风险驾驶舱 · 一键启动
echo ================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo [错误] 未找到 Python。请先安装 Python 3.10+ 并勾选 Add to PATH。
  pause
  exit /b 1
)

python -c "import pandas, numpy, pyecharts" >nul 2>nul
if errorlevel 1 (
  echo [1/3] 正在安装依赖，请稍候……
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [错误] 依赖安装失败，请检查网络或手动执行：pip install -r requirements.txt
    pause
    exit /b 1
  )
) else (
  echo [1/3] 依赖检查通过
)

if not exist "data\source\online_retail.csv.gz" (
  echo [2/4] 未找到原始数据，正在下载 UCI Online Retail 镜像……
  python scripts\00_prepare_data.py
  if errorlevel 1 (
    echo [错误] 数据下载失败，请检查网络后重试。
    pause
    exit /b 1
  )
) else (
  echo [2/4] 原始数据已就位
)

if not exist "data\processed\return_clean.csv.gz" (
  echo [3/4] 首次运行，正在清洗数据……
  python scripts\01_clean_data.py
  if errorlevel 1 (
    echo [错误] 数据清洗失败。
    pause
    exit /b 1
  )
) else (
  echo [3/4] 清洗数据已就位
)

if not exist "reports\return_risk_report.html" (
  echo [4/4] 正在生成静态报告……
  python scripts\02_build_report.py
) else (
  echo [4/4] 静态报告已就位
)

echo.
echo 正在启动服务并打开浏览器（关闭窗口即停止）……
echo.
python app.py --open
pause
