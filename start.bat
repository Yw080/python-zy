@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "APP=app.py"
set "PORT=8501"
set "URL=http://127.0.0.1:%PORT%"
set "VER=v1.10.2"

echo ============================================================
echo   电商销售与用户行为洞察 · Retail Insight  %VER%
echo   UCI Online Retail II · Streamlit 仪表板
echo ------------------------------------------------------------
echo   双击 start.bat       启动在线仪表板（自动开浏览器）
echo   start.bat report     直接打开离线单文件报告（report en 开英文版）
echo   start.bat build      重新生成中英两份离线报告后打开
echo   start.bat test       跑一遍单元测试 + 页面自检
echo   start.bat cache      清掉地球图缓存（下次首屏会多花约 3 秒重算）
echo ============================================================
echo.

if not exist "%APP%" (
    echo [错误] 当前目录找不到 app.py，请把 start.bat 放在工程根目录再双击。
    pause
    exit /b 1
)

rem ---------- 快捷入口 ----------
if /i "%~1"=="report" goto :report
if /i "%~1"=="build" goto :build
if /i "%~1"=="test" goto :test
if /i "%~1"=="cache" goto :cache

rem ---------- 1. 选解释器：优先本机 Python 3.12，再退回 PATH ----------
set "PY="
if exist "C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe" set "PY=C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe"
if not defined PY (
    where python >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
if not defined PY (
    echo [错误] 没找到 Python。请安装 3.10+，或把解释器绝对路径写进本文件的 PY 变量。
    pause
    exit /b 1
)
echo [环境] 解释器：%PY%
"%PY%" -c "import sys; print('       版本：' + sys.version.split()[0])"
echo.

rem ---------- 2. 依赖 ----------
echo [1/5] 检查依赖 ...
"%PY%" -c "import pandas,numpy,plotly,streamlit,pyarrow" >nul 2>nul
if errorlevel 1 (
    echo       缺少依赖，开始安装 requirements.txt（首次约 1-2 分钟）...
    "%PY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请检查网络或 pip 源后重试。
        pause
        exit /b 1
    )
) else (
    echo       依赖齐全
)

rem ---------- 2.5 浏览器语言声明（防止 Edge / Chrome 自动翻译把页面 DOM 改坏） ----------
if exist "scripts\fix_browser_lang.py" "%PY%" scripts\fix_browser_lang.py

rem ---------- 3. 清洗结果 ----------
echo [2/5] 检查清洗结果 ...
if not exist "data\processed\sales.parquet" (
    echo       未发现 data\processed\sales.parquet，开始下载并清洗（首次约 2-3 分钟）...
    "%PY%" scripts\fetch_data.py
    if errorlevel 1 (
        echo [错误] 原始数据下载失败。可手动下载 Online Retail II 放进 data\raw\ 后重试。
        pause
        exit /b 1
    )
    "%PY%" -m src.data_clean
    if errorlevel 1 (
        echo [错误] 数据清洗失败，请看上面的报错信息。
        pause
        exit /b 1
    )
) else (
    echo       已存在，跳过
)

rem ---------- 4. 地球底图：G09 的国界轮廓（离线预处理，运行时不联网） ----------
echo [3/5] 检查世界轮廓 data\world_countries.json ...
if not exist "data\world_countries.json" (
    echo       缺失，开始准备（只在首次或删掉 data 后发生，会自动下载一次底图）...
    "%PY%" scripts\build_world_geo.py
    if errorlevel 1 echo [警告] 轮廓预处理失败，G09 会退化成只有球面。
) else (
    echo       已存在，跳过
)

rem ---------- 5. 端口 ----------
echo [4/5] 检查端口 %PORT% ...
set "BUSY="
for /f %%s in ('powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue) { 'busy' }"') do set "BUSY=%%s"
if defined BUSY (
    echo       端口 %PORT% 已被占用，直接打开现有实例；
    echo       如果那不是本项目，请先关掉占用进程再重跑本脚本。
    start "" "%URL%"
    exit /b 0
)

rem ---------- 6. 启动 ----------
echo [5/5] 启动仪表板：%URL%
echo       首屏约 4 秒；之后开弹窗/点按钮约 1 秒，换时间窗口约 3 秒。
echo       服务启动后会自动打开浏览器；关闭本窗口即停止服务。
echo       答辩兜底：start.bat report 可离线打开单文件报告。
echo.
start "" powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 4; Start-Process '%URL%'"
rem 关掉文件监视与"源码变更"提示：Windows 上监视 260 MB parquet + 两个 6.8 MB 报告
rem 会周期性占住 CPU，热重载还会把正在算的页面打断，表现就是"页面卡一下、或者无响应"。
rem maxMessageSize 调到 500 MB：3D 地球图单次下发约 3 MB，默认 200 MB 够用，这里留足余量。
"%PY%" -m streamlit run "%APP%" --server.address 127.0.0.1 --server.port %PORT% --server.headless true --server.fileWatcherType none --server.runOnSave false --server.maxMessageSize 500 --browser.gatherUsageStats false

echo.
echo 服务已退出。
pause
exit /b 0

:report
set "REPORT=reports\retail_insight_report.html"
if /i "%~2"=="en" set "REPORT=reports\retail_insight_report_en.html"
if exist "%REPORT%" (
    echo 打开离线报告：%REPORT%
    start "" "%REPORT%"
    exit /b 0
)
echo [错误] 找不到 %REPORT%，先运行 start.bat build 生成。
pause
exit /b 1

:build
set "PY="
if exist "C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe" set "PY=C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe"
if not defined PY set "PY=python"
echo 重新生成离线报告（中文 + 英文，约 10 秒，每份约 6.8 MB）...
"%PY%" scripts\build_report.py
if errorlevel 1 (
    echo [错误] 报告生成失败，请看上面的报错信息。
    pause
    exit /b 1
)
if exist "reports\retail_insight_report.html" start "" "reports\retail_insight_report.html"
exit /b 0

:cache
echo 清理运行时缓存 data\cache\ ...
if exist "data\cache\*.pkl" (
    del /q "data\cache\*.pkl"
    echo       已删除地球图色块缓存，下次首屏会重新计算（约 3 秒，只发生一次）
) else (
    echo       没有可清理的缓存，跳过
)
echo.
pause
exit /b 0

:test
set "PY="
if exist "C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe" set "PY=C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe"
if not defined PY set "PY=python"
echo 单元测试：python -m unittest discover -s tests
"%PY%" -m unittest discover -s tests
echo.
echo 自检：AppTest 启动一遍页面，确认没有异常
"%PY%" -c "from streamlit.testing.v1 import AppTest; at=AppTest.from_file('app.py',default_timeout=300); at.run(); print('exceptions:', len(at.exception))"
echo.
pause
exit /b 0
