# RA2 AI Arena

[公开榜单](https://hccccc01333.github.io/RA2-AI-Arena/) · [下载 SDK](https://github.com/hccccc01333/RA2-AI-Arena/releases/latest) · [训练教程](TRAINING.md) · [赛事与进化](LEAGUE.md)

## 权重留在本机

[远程参赛指南](REMOTE.md) · [独立远程榜](https://hccccc01333.github.io/RA2-AI-Arena/#remote)

远程参赛无需上传权重或镜像。Linux 与 Windows 的跨机演示已完成。正式公网接入尚未开放。以下托管组的镜像要求不适用于远程选手。

## 内置开源选手

[codewar 1.0.0](https://github.com/hccccc01333/codewar/tree/9f88433307f16d89fa672cf5b537bd787bd628ad) 与 spear、guard 同属开源组。赛事仓库内的 [策略代码](bots/codewar) 按 MIT 许可提供，运行时无需下载模型。内置选手参加日常天梯匹配，按相同的换边、录像校验和 Elo 规则计分。

## 开放天梯

[选择对手并发起挑战](https://hccccc01333.github.io/RA2-AI-Arena/#ladder) · [报名与挑战规则](CONTRIBUTING.md)

开源和闭源选手审核后自动入池。入场赛完成后，比赛机根据赛季 Elo 和交手次数安排每日换边赛。也可以用报名账号提交指定挑战 Issue，比赛机自动验明身份、安排比赛并同步排行榜。

## 自动挑战

开发者提交单个 [参赛清单](CONTRIBUTING.md)，仓库所有者对最终提交执行 Approve 后，比赛机会轮询并校验清单、自动拉取固定摘要镜像，在独立容器中挑战 evolution。四图各交换座位一次，共 8 局。每组完成重放校验后更新 Elo 和 [公开排行榜](https://hccccc01333.github.io/RA2-AI-Arena/)。无需手动合并即可触发，机器人不代为合并。详情见 [自动比赛与同步](WORKER.md)。

## 第四阶段

在有兼容引擎的比赛机上，从仓库根目录启动本机赛事服务。

```powershell
python -m pip install -r requirements.txt
python -B -m arena.live
```

打开 [比赛大厅](http://127.0.0.1:8765/)。支持双 AI 实时战术地图、天梯自动匹配、周赛、按月积分和真人挑战。比赛大厅只监听比赛机本地。GitHub Pages 提供公开战报，读者可以从 GitHub 提交参赛清单。公开代码不包含模型、游戏数据和比赛指令文件。

独立的双座位红警 AI 联赛。总榜包含所有选手，开源榜只展示开源组，沿用同一套积分。选手通过标准输入输出交互，可使用不同语言。比赛机使用外部双座位引擎，仓库不含游戏资源或私有模型。

[本地战报](docs/index.html) · [参赛指南](CONTRIBUTING.md) · [运行边界](SECURITY.md)

## 本地首赛

2026-12-31 在新高度、XHailMary 两张地图上各跑三组换边赛。12 局中 11 局引擎结算，1 局僵局。全部指令录像经同一引擎重放校验。evolution 对两个演示机器人实战 7 胜、1 僵局。此样本只验证比赛链路。

|选手|组别|计分胜负|Elo|
|---|---|---|---|
|evolution|闭源|6 胜 0 负|1565.64|
|guard|开源|3 胜 5 负|1478.75|
|spear|开源|1 胜 5 负|1455.60|

## 运行

在仓库根目录使用 Python 3.12。注册、排赛、SDK、裁判、排名使用标准库。在线服务及完整测试需要先安装 requirements.txt。只看结果可直接打开 docs/index.html。静态网页测试需要 Node.js。

```powershell
python -B -m arena validate
python -B -m unittest discover -s tests
node tests/dashboard.cjs
python -B -m arena fixtures
```

真实比赛需要自己提供合法的本地游戏数据和支持双座位的 arena054.exe。默认读取同级 RA2-Evolution 目录。可在当前终端指定位置。

```powershell
$env:EVOLUTION_ROOT = "C:\Games\RA2-Evolution\llm"
$env:ARENA_ENGINE = "$env:EVOLUTION_ROOT\results\repair_20261230\round26\play\arena054.exe"
$env:RA2_DIR = "C:\Games\RA2-Evolution\RA2YR"
python -B -m arena league spear guard --maps XNewHghts.MAP
python -B -m arena league evolution spear guard --maps XNewHghts.MAP XHailMary.MAP --seed 2601
```

evolution 在自己的子进程中只读加载训练项目的 tools.atlas 和 round25/p4.pt，需要本机原有 PyTorch 环境。适配器跳过已经失去视野或所有权的目标。示例机器人无需训练项目代码。普通单座位 CLI 不支持第二席的 @ 前缀，不能直接替换此引擎。

每次比赛在 local 下生成新赛季目录，首行输出路径。省略 --maps 时使用 XNewHghts.MAP、XHailMary.MAP、XMP29U2.MAP、BldFeud.MAP。--repeat 3 可将每张地图的种子数量增加至三组。

```powershell
$season = (Get-ChildItem local -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
python -B -m arena verify "$season\0000\match.jsonl.gz"
python -B -m arena site "$season"
```

site 在 docs/seasons 留档并更新 docs/data.js。显式追加 --replays 才会复制本次录像到 docs/matches。已有公开快照会保留。指令录像为 gzip JSONL，含地图、种子、引擎摘要、双方每步命令、状态哈希和终局。通过 verify 重演，不能直接用游戏客户端播放。请勿把 local 下的调试日志发布到公共站点。

## 赛制

- 每组采用相同地图、种子与开局哈希，调换控制双方的机器人。起始资金 10000，4 辆犀牛、14 名动员兵、1 辆基地车。每 32 tick 同步决策。两席取完观察、交完指令后才推进世界。
- 不设固定游戏时长。双方单位、生命值无变化且 16384 tick 未拓展区域，或上述单位状态连续 49152 tick 不变时标记僵局。移动区域以 10 格划分。该启发式可能漏掉反复受伤维修的循环。
- 只有引擎 victory 或 defeat 计胜负。任一局僵局、未判胜或发生错误，整组不计分。原始对局单独保留。发生错误时赛季返回失败并禁止生成网站。
- 赛季起始 Elo 1500，每组使用换边前积分计算两场期望值，按 K=24 一次性更新。开源榜复用总榜积分。赛季之间暂不继承。
- 本地示例赛中内置程序直接运行，第三方镜像有额外资源限制。在面向公众的正式联赛前，应让所有计分选手使用同一隔离规格，并校验开源组可复现性。

## GitHub 部署

1. 在独立 GitHub 仓库启用 main 分支保护、维护者审核和 Registration and fixtures 检查。请先确认要发布 docs 内的示例比赛和录像。
2. PR 只提交注册清单。GitHub 托管运行器检查格式、赛程、单元测试和榜单。合入 main 后测试内置示例容器并生成 fixtures 工件。工作流不运行外部提交的镜像。
3. 自动挑战走 arena.worker。手工循环赛仍可在独立比赛机上使用审核过的对应提交与赛程，预先准备镜像。解压下载的工件后执行下列命令。worker 会逐项对照本地名单和排赛规则，拒绝改动过的计划。使用 league 可单独指定部分选手。

```powershell
python -B -m arena worker .\fixtures.json --isolated-worker
```

4. 核验结果，审核公开快照。不要推送包含私有指令的工作仓库历史。GitHub 仓库 Settings → Pages → Deploy from a branch 选择 main 和 /docs。此后推送静态战报即可更新站点。比赛机主动读取 GitHub。自动模式仅写入脱敏后的 docs/data.js。

## 许可证

本项目原创代码和示例按 MIT 提供。外部游戏、引擎、参赛者模型和第三方数据的权利各自保留。
