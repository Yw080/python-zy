# Gitee 提交与外网发布

> 目标：满足「源码通过 Gitee 提交，且有 3 次以上有意义的版本迭代记录」这一加分项。  
> 说明：本机当前未安装 Git（`git` 不在 PATH），下面的命令请在安装 Git for Windows 后执行。

---

## 1. 安装 Git（Windows）

任选一种：

```powershell
winget install --id Git.Git -e --source winget
```

或到 https://git-scm.com/download/win 下载安装包，安装时保持默认选项即可。安装完成后重开终端，执行：

```bash
git --version
```

首次使用配置身份（提交记录会显示这个名字）：

```bash
git config --global user.name "你的名字"
git config --global user.email "你的邮箱"
```

---

## 2. 初始化仓库

在项目根目录 `D:\Users\Administrator\Desktop\python zy` 执行：

```bash
git init
git branch -M main
git add .gitignore
git commit -m "chore: 初始化仓库与忽略规则"
```

`.gitignore` 已忽略原始/清洗后的大文件、缓存与日志；`data_quality.json`、`analysis_summary.json`、`customer_rfm.csv` 会保留，保证别人 clone 后能看到口径结果。

---

## 3. 三次有意义的提交

### 第 1 次：数据管线（可复现的清洗与口径）

```bash
git add src/config.py src/data_pipeline.py scripts/00_prepare_data.py scripts/01_clean_data.py
git add data/processed/data_quality.json data/processed/analysis_summary.json data/processed/customer_rfm.csv
git add tests/test_pipeline.py requirements.txt
git commit -m "feat(data): 完成五步清洗、取消规模拆分与 RFM 分层

- 剔除 1,915 非商品行 / 33 零负单价 / 2 重复行，保留 399,654 行
- 新增 IsReturn、ReturnKind、CancelScale、PriceBand 等派生字段
- 质量 JSON 记录每步 removed/remaining/reason 与大额单敏感性
- 补齐清洗不变量测试"
```

### 第 2 次：分析与图表（10 张图 + 静态报告）

```bash
git add src/analytics.py scripts/02_build_report.py scripts/03_eda_figures.py scripts/04_capture_report.py
git add tests/test_analytics.py tests/test_report.py
git add reports/return_risk_report.html outputs/eda/eda_summary.csv outputs/figures/eda_overview.png
git commit -m "feat(charts): 实现 10 图分析层、帕累托分位与离线报告

- KPI/趋势/取消构成/日历/周内/市场/帕累托/价格带/风险矩阵/客群/商品榜
- 大额单口径开关：默认剔除 33 单，可切全量复核
- pyecharts 报告内联 runtime，断网可开
- 补齐分析层与报告离线测试"
```

### 第 3 次：仪表板与文档（交互、联动、答辩材料）

```bash
git add app.py start.bat src/dashboard_service.py dashboard/ tests/test_server.py capture_ui.py
git add README.md docs/ GITEE.md CHANGELOG.md render.yaml
git add outputs/figures/*.png
git commit -m "feat(dashboard): 完成交互驾驶舱、商品下钻与交付文档

- 6 个 API + 静态服务，支持日期/市场/客群/大额单四类筛选
- 点市场/客群/趋势联动，点商品开抽屉；URL 同步筛选状态
- 极简白 + 商务蓝视觉，12 列响应式布局与打印样式
- 补齐数据说明、设计说明、答辩手册与部署配置"
```

检查：

```bash
git log --oneline --graph --decorate
```

应能看到 3 条业务提交（外加 1 条初始化提交），满足「版本迭代记录」。

---

## 4. 推送到 Gitee

1. 打开 https://gitee.com ，新建仓库 `return-cockpit`，**不要**勾选「使用 README 初始化」（避免冲突）。
2. 复制仓库地址，执行：

```bash
git remote add origin https://gitee.com/你的用户名/return-cockpit.git
git push -u origin main
```

3. 如果提示身份验证，用 Gitee 的账号密码或私人令牌（推荐令牌）。
4. 推送后在仓库「提交」页确认 4 条记录都在，且时间、说明完整。

> 如果仓库已由网页初始化过 README，先 `git pull --rebase origin main` 再 push。

---

## 5. 外网发布

### 方案 A：只交静态报告（最稳）

`reports/return_risk_report.html` 是单文件、1.12 MB、ECharts 已内联，断网可开。可以直接作为附件提交，或拖到任意静态托管（如 Netlify Drop）获得外链，不需要后端。

### 方案 B：部署交互驾驶舱到 Render（免费）

Render 不能直接读 Gitee，需要先把仓库镜像到 GitHub（Gitee 仓库页有「导入到 GitHub」或手动 push 到 GitHub），然后：

1. 登录 https://render.com ，New → Web Service，选择该 GitHub 仓库；
2. Render 会自动读取根目录的 `render.yaml`，或手动填写：
   - Build Command：`pip install -r requirements.txt && python scripts/00_prepare_data.py && python scripts/01_clean_data.py`
   - Start Command：`python app.py --host 0.0.0.0 --port $PORT`
3. 免费实例内存 512 MB，首次构建会下载并清洗 40 万行数据，约 1–2 分钟；
4. 部署完成后获得 `https://xxx.onrender.com` 外链。免费实例闲置会休眠，首次访问需等待唤醒。

### 方案 C：校内服务器 / 云主机（最可控）

```bash
git clone https://gitee.com/你的用户名/return-cockpit.git
cd return-cockpit
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/00_prepare_data.py && python scripts/01_clean_data.py
nohup python app.py --host 0.0.0.0 --port 8766 > server.log 2>&1 &
```

再用 Nginx 反代到 8766，或直接开放安全组端口访问 `http://服务器IP:8766/`。

> 注意：本项目不是 Streamlit 应用，因此**不适用 Streamlit Community Cloud**；它的交互由自建 HTTP 服务提供。如果评委明确要求 Streamlit 链接，可另做一版薄封装，但当前交付以离线可运行 + 公网可部署为准。

---

## 6. 提交前自检

```bash
python -m unittest discover -s tests -v     # 31 项应全绿
python scripts/02_build_report.py           # 报告可重建
python app.py --open                        # 页面可打开
```

确认没有把 `.venv/`、`__pycache__/`、`server_out.log`、`data/source/*.gz` 提交上去。
