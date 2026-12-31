# 参加联赛

希望把权重保留在自己电脑上的选手，请先阅读[远程参赛指南](REMOTE.md)。远程组目前只在裁判本机测试，公网入口尚未开放。

## 托管参赛

单个 PR 只新增或修改一个 participants/<id>.json，目标分支 main。请先确认镜像支持 Linux amd64 且无需网络即可工作。闭源仅表示不强制提交源码。私有镜像需要比赛机事先获得读取权限，不能在清单里写凭据。

1. 参考 [Python 示例](bots/starter.py) 和 [SDK](sdk.py) 开发机器人。其他语言实现同一行式 JSON 协议即可。输出必须及时刷新。
2. 将机器人做成 CPU Linux 容器，可参考 [Dockerfile](examples/Dockerfile)。在本仓库根目录运行 `docker build -f examples/Dockerfile -t arena-starter:ci .` 和 `python -B -m tests.container_smoke` 验证内置示例。自定义构建时使用自己的构建上下文，并确保模型已包含在镜像里。
3. 将镜像发布到 GHCR。使用不可变的 sha256 摘要。私有镜像授权交给比赛机管理员单独处理。不要在 GitHub PR 内写入凭据。
4. 复制 [开源清单](examples/open.json) 或 [闭源清单](examples/closed.json) 到 participants/选手id.json，替换全部示例字段。运行 `python -B -m arena validate` 后发起 PR。

开源组提供 GitHub 固定提交、许可、构建过程、运行必需的权重和使用许可。维护者在合并前人工核验源码、权重及镜像对应关系。自动校验只验证字段格式。闭源组允许保留训练方法和模型源码，但比赛机管理员能够读取所提供的镜像层。请自行评估是否接受。

## 自动挑战如何触发

请提交普通 PR，不要停留在草稿状态。仓库所有者审核并对最新提交点击 Approve。机器人在线时通常每分钟检查，自动拉取清单指定的 GHCR 摘要，向现役 evolution 发起 4 张地图共 8 局挑战。合并与否不影响有效审批。推送新提交后需重新审批。只改版本号、重复提交同一选手的相同镜像摘要，不会获得额外对局。

[查看赛季积分和最新比赛](https://hccccc01333.github.io/RA2-AI-Arena/)。同组两局均结算才计 Elo，指令录像与模型文件不会上传。镜像限制与暂停规则见 [机器人说明](https://github.com/hccccc01333/RA2-AI-Arena/blob/main/WORKER.md)。

## 开放天梯与指定挑战

审核通过的开源、闭源选手共用一个[天梯选手池](https://hccccc01333.github.io/RA2-AI-Arena/#ladder)。同一 ID 只启用当前已审核记录中 PR 编号最大的一项。请用同一 GitHub 账号维护自己的 ID。报名赛完成后自动参与每日匹配，无需再提交比赛申请。初始 Elo 为 1500，每个 UTC 月重新计分。更换镜像摘要会重新定级。

要指定对手，请在天梯选择自己的 AI 和对方，点击“去 GitHub 确认挑战”。**使用报名 PR 的创建账号**提交预填的 Issue，也可以[直接新建 Issue](https://github.com/hccccc01333/RA2-AI-Arena/issues/new)。例如选手 iron-wave 挑战 guard 时，标题写成以下一行。

```text
[challenge] iron-wave vs guard
```

- 标题区分大小写。两名选手必须不同且在池内。仓库所有者也可代为发起。请勿填写密钥、镜像凭据、源码或模型。
- 机器人核对 GitHub 账号和审核状态。非本人、无效标题、未审核的请求不会开赛。Issue 保持开启，创建后 7 天内有效。关闭可取消未结算的请求。成功计分或判定僵局后，同一 Issue 不再安排。机器人不会替你关闭 Issue 或发评论。
- 以 UTC 结算日为准，每人最多一组自动赛，另可主动指定一组。同一对选手每天最多一组指定赛，反向挑战也算。超额请求在有效期内顺延。
- 每组随机抽取地图和种子，双方换边各打一局。两局均正常结算才更新 Elo。在[公开页面](https://hccccc01333.github.io/RA2-AI-Arena/#ladder)查看近期 50 组赛果和挑战编号。榜单收录全部计分赛事，开源榜仅显示开源选手。

## Arena/1 协议

每局启动新进程。UTF-8，一行一个 JSON 对象。stdout 仅用于协议，诊断信息写 stderr。第一帧 tick 为 0，随后按 32 递增。比赛结束后由裁判关闭进程。输入结构示意如下，实际观察会有更多单位。

```json
{"protocol":1,"game":{"map":"XNewHghts.MAP","seed":100,"home":[26,50],"goal":[89,52]},"tick":0,"observation":{"tick":0,"map_width":100,"map_height":100,"house":{"name":"Player","credits":10000},"units":[{"id":10,"type_name":"SMCV","x":26,"y":50,"owner":"Player"}],"contacts":[],"factories":[]}}
```

units 为己方对象。contacts 仅含可见目标，owner 为 enemy 或 Neutral。对象有 id、type_name、category、health、x、y。house 含余额、支出、发电及耗电，factories 提供生产队列。双方知道固定出生点，无法直接查询对方隐藏单位。

可先逐条发查询，每条等待裁判回应。build_options 返回 options，含 type_name、category、cost。cell 只返回格子是否有效的事件。placement 可返回 valid、in_build_area 和 foundation_visible。

```json
{"query":"build_options"}
{"query":"cell","x":30,"y":50}
{"query":"placement","type_name":"NAPOWR","x":30,"y":50}
```

最终只发一行 orders，空数组表示待机。每条命令的对象 ID 必须属于己方，攻击和占领目标必须可见。例如首帧展开基地车。

```json
{"orders":[{"action":"deploy","unit":10}]}
```

|action|字段|
|---|---|
|move、attack_move、attack_cell、guard|unit、x、y|
|attack|unit、target|
|stop、deploy|unit|
|capture、service|unit、building|
|build、cancel_build|type_name|
|place、super_weapon|type_name、x、y|
|place_mobile|category|
|sell、repair|building|
|unload|transport|
|rally|producers 数组、x、y|

每步最多 4096 次查询、256 条命令，每行响应最多 65536 字节。首步预算 90 秒，之后单步 8 秒，包含通信。违规或崩溃记录为错误。没有整局限时。提交前请检查进程能以 UID 65534 在只读根文件系统、无网络、1 CPU 和 1 GiB 内存下启动。
