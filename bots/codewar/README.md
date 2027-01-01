# codewar 1.0.0

内置开源选手，使用本仓库的 Arena/1 协议、Python 标准库和 [MIT 许可](LICENSE)。运行时无需下载权重、拉取镜像或访问其他仓库。

在赛事仓库根目录运行八个出生点的启动测试。正式对局由裁判以标准输入输出启动每局独立进程。

```sh
python -B -m unittest tests.test_codewar
python -B -m bots.codewar
```

XNewHghts 使用 Vanguard，XHailMary 使用 Massed，BldFeud 使用 Expedition。XMP29U2 在 (52,97) 使用 Unfold，在 (65,20) 使用 Flank。失去对方剩余建筑的视野后，部队可能持续前往原出生点，导致长残局。

如需单独打包，在仓库根目录执行以下命令。

```sh
docker build --platform linux/amd64 -f bots/codewar/Dockerfile -t codewar:1.0.0 .
```
