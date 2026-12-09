# 推送到 Gitee（版本迭代记录）

课程评分表里有"通过 Gitee 提交源码并有版本迭代记录"这一加分项。本文件说明
**怎么把本地仓库推上去**，以及被问到时怎么讲这套迭代。

> 前提：本机需要安装 Git（<https://git-scm.com/download/win>）。装完在项目根目录
> 打开 PowerShell，`git --version` 能看到版本号即可。

---

## 1. 一次性配置

```powershell
git config --global user.name  "你的名字"
git config --global user.email "你的邮箱"
```

## 2. 在 Gitee 建空仓库

- 打开 <https://gitee.com/projects/new>；
- 仓库名建议 `retail-insight-dashboard`；
- **不要**勾选"使用 README 文件初始化仓库"（否则首次推送要处理冲突）；
- 公开仓库即可，老师能直接打开。

## 3. 推送

```powershell
# 在项目根目录 D:\Users\Administrator\Desktop\python zy 下执行
powershell -ExecutionPolicy Bypass -File .\scripts\push_gitee.ps1 `
  -RepoUrl https://gitee.com/<你的用户名>/retail-insight-dashboard.git
```

脚本会依次：检查 git → 初始化仓库（若还没有）→ 添加 origin → 提交全部改动 →
打 6 个阶段性 tag → 推送 `main` 与全部 tag。

等价的纯 Git 命令：

```bash
git init
git add .
git commit -m "chore: scaffold project and data pipeline"
git branch -M main
git remote add origin https://gitee.com/<你的用户名>/retail-insight-dashboard.git
git push -u origin main --tags
```

## 4. 迭代记录怎么讲（答辩用）

| Tag | 提交主题 | 这一版做完了什么 |
| --- | --- | --- |
| `v0.1.0` | `chore: scaffold project and data pipeline` | 目录结构、官方数据下载 + sha256 校验、8 步清洗漏斗 |
| `v0.2.0` | `feat: add analysis layer with adaptive granularity` | KPI、自适应日/周/月趋势、帕累托、RFM、时段热力 |
| `v0.3.0` | `feat: build streamlit dashboard with linked filters` | 五个分页、筛选联动、国家/客群/退货格下钻 |
| `v0.4.0` | `feat: add self-contained static report` | 静态 HTML 报告生成器与 6.5MB 成品 |
| `v1.0.0` | `docs: finalize docs, tests and release` | 33 项测试、三份文档、README、LICENSE |
| `v1.0.1` | `chore: add gitee push helper and changelog` | 推送脚本、CHANGELOG、发布物料 |

讲的时候强调两点：
1. **每个 tag 都能跑**：从 v0.2.0 起，任何一个版本 `python -m unittest` 都是绿的；
2. **修 bug 也留痕**：CHANGELOG 里记了 6 处开发期修正（品类匹配、大额订单阈值、
   末月误导、热力图小分母、帕累托切点、漏斗语义），这些是真实迭代证据。

## 5. 常见问题

**Q：`git push` 提示 `Authentication failed`？**
A：Gitee 需要邮箱 + 密码或私人令牌。推荐用 SSH：

```bash
ssh-keygen -t ed25519 -C "你的邮箱"
# 把 ~/.ssh/id_ed25519.pub 的内容贴到 Gitee → 设置 → SSH 公钥
git remote set-url origin git@gitee.com:<你的用户名>/retail-insight-dashboard.git
```

**Q：仓库太大被拒？**
A：`data/raw/` 已在 `.gitignore` 里（40MB+ 的原始数据不进库，靠 `scripts/fetch_data.py` 复现）。
如果误提交过，用 `git rm -r --cached data/raw` 再提交。

**Q：老师要能直接看，不想装环境？**
A：把 `reports/retail_insight_report.html` 一起提交，双击即可离线查看，
或者在 Gitee 仓库里用"原始数据"视图直接预览该 HTML。

**Q：还需要公网部署吗？**
A：本次按你的要求暂不部署。若以后要放公网，Streamlit Community Cloud
（<https://share.streamlit.io>）连上 GitHub 仓库即可，注意把 `data/processed/*.parquet`
一并提交（约 9MB），入口填 `app.py`。
