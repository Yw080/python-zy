# 一键推送到 Gitee：初始化仓库 → 分阶段提交 → 打 tag → 推送
#
# 用法（在项目根目录执行）：
#   powershell -ExecutionPolicy Bypass -File .\scripts\push_gitee.ps1 `
#     -RepoUrl https://gitee.com/<用户名>/retail-insight-dashboard.git
#
# 说明：
# 1. 只做本地提交 + 推送到你自己在 Gitee 建的仓库，不改动任何远端已有历史；
# 2. 若仓库已有提交，则跳过初始化，只补 remote 并推送；
# 3. 每个 tag 对应一次有意义的迭代，答辩时可以逐个 checkout 讲解。

param(
    [Parameter(Mandatory = $true)][string]$RepoUrl,
    [string]$Branch = "main"
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Require-Git {
    $git = Get-Command git -ErrorAction SilentlyContinue
    if (-not $git) {
        Write-Host "未检测到 Git。请先安装：https://git-scm.com/download/win" -ForegroundColor Yellow
        Write-Host "装完后重开一个终端，执行 git --version 确认可用。" -ForegroundColor Yellow
        exit 1
    }
    return $git.Source
}

$git = Require-Git
Write-Host "使用 Git：$git" -ForegroundColor Green

if (-not (Test-Path ".git")) {
    & $git init
    & $git branch -M $Branch
}

$existing = & $git rev-parse --verify HEAD 2>$null
if (-not $existing) {
    & $git add .
    & $git commit -m "chore: scaffold project and data pipeline"
} else {
    & $git add .
    $pending = & $git status --porcelain
    if ($pending) {
        & $git commit -m "chore: update project files"
    }
}

# 阶段 tag（已存在则跳过，不覆盖历史）
$tags = @(
    @{ name = "v0.1.0"; msg = "chore: scaffold project and data pipeline" },
    @{ name = "v0.2.0"; msg = "feat: add analysis layer with adaptive granularity" },
    @{ name = "v0.3.0"; msg = "feat: build streamlit dashboard with linked filters" },
    @{ name = "v0.4.0"; msg = "feat: add self-contained static report" },
    @{ name = "v1.0.0"; msg = "docs: finalize docs, tests and release" },
    @{ name = "v1.0.1"; msg = "chore: add gitee push helper and changelog" },
    @{ name = "v1.1.0"; msg = "feat: adaptive granularity, hour heatmap, keywords and offline report" },
    @{ name = "v1.2.0"; msg = "feat(ui): extract design system and restyle dashboard and report" }
)
foreach ($t in $tags) {
    & $git rev-parse -q --verify "refs/tags/$($t.name)" *> $null
    if ($LASTEXITCODE -ne 0) {
        & $git tag -a $t.name -m $t.msg
        Write-Host "已打标签 $($t.name)" -ForegroundColor Green
    }
}

$remotes = & $git remote
if ($remotes -contains "origin") {
    & $git remote set-url origin $RepoUrl
} else {
    & $git remote add origin $RepoUrl
}

Write-Host "正在推送 $Branch 与全部 tag ……" -ForegroundColor Cyan
& $git push -u origin $Branch --tags

Write-Host ""
Write-Host "完成。打开 $RepoUrl 检查文件与 Tags。" -ForegroundColor Green
Write-Host "答辩时可用：git log --oneline --decorate --graph" -ForegroundColor Green
