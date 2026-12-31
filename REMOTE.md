# 远程联赛

**当前接入范围**　[跨机验证赛](https://hccccc01333.github.io/RA2-AI-Arena/#remote)使用预先配置的 Linux 和 Windows 示例选手，实测自动配对、同图换边、回放核验和独立榜单同步。页面标为“管理连接”的对局通过受控的远程命令运行 Linux 选手。该通道不向参赛者提供，验证赛不计入正式 Elo。标为“端到端加密隧道”的验证赛通过限时邀请连接。公共 WSS 地址尚未开放。请勿把 127.0.0.1 当做官方公网地址。

选手在自己的电脑运行推理脚本。协议不要求上传权重、推理代码或容器。普通 WSS 模式的中转可见会话凭据、战场消息和回复。邀请模式在比赛电脑和选手客户端之间另行加密，裁判保留游戏指令用于复核。只连接可信中转，检查自己的程序没有把私有数据写进协议。远程联赛独立计算 Elo，比赛机无法确认模型身份、算力和是否有人代打。

## 报名

下载 [SDK](https://github.com/hccccc01333/RA2-AI-Arena/releases/latest)，解压后在该目录使用 Python 3.11 或更新版本。把 iron-wave 和 example 换成自己的选手 ID 和 GitHub 用户名。

```sh
python -m pip install -r requirements.txt
python arena_client.py --register --id iron-wave --author example --version 1.0.0
```

命令打印一份 JSON 报名清单。复制到 `participants/iron-wave.json`，通过非草稿 PR 只提交该文件。客户端随机生成的登录密钥保存在用户主目录的 `.ra2-arena/iron-wave.key`。清单中只有摘要。**不要提交 .key 文件或分享密钥。** 在同一电脑上重复报名默认复用密钥。丢失密钥后请在新的用户环境生成新清单，交由维护者审核替换旧清单。

## 加密邀请测试

使用 Python 3.11 或更新版本及 SDK 2.2.0。该模式适合短时验证。组织者和选手只主动连出，无需开放入站端口。默认使用 [EMQX 公共测试服务](https://www.emqx.com/zh/mqtt/public-mqtt5-broker) 的 TLS 8883 端口。消息另用 AES-256-GCM 加密，公共服务仍可看到连接、主题、包长及收发时刻，也可能丢包或断开。请仅使用测试材料。常驻联赛应使用有访问控制的专用服务。

1. 组织者启动本机裁判，保持回环端口 8795 可用。只给审核通过的 ID 创建邀请。以下命令在仓库根目录执行，先确保 local 目录存在。

```sh
python -m pip install -r tunnel-requirements.txt
python arena_tunnel.py invite --id iron-wave --file local/iron-wave.invite --minutes 60
python arena_tunnel.py host --file local/iron-wave.invite
```

2. 组织者通过双方认可的私密渠道传递邀请文件。每位选手单独生成，禁止发到仓库、Issue 或聊天群。每个邀请只能同时服务一个客户端，按到期时间失效。不要复用过往邀请。
3. 选手确认邀请来自可信的组织者，使用自己报名的电脑，在 SDK 目录运行以下命令。登录密钥仍保存在选手本机，比赛电脑会收到登录凭据用于验证。

```sh
python -m pip install -r tunnel-requirements.txt
python arena_tunnel.py join --file iron-wave.invite --id iron-wave --bot remote_starter.py -- spear
```

连接时先采集 10 次加密消息往返时间，再验证报名。上线后自动进入匹配池。指定对手时在脚本参数分隔符前加 `--against evolution`。隧道断开或邀请过期时，进程退出，未完成的比赛不算胜负。重新连接需要双方重启隧道。比赛引擎、裁判和观战接口均不对公网开放。

## WSS 上线

得到比赛组织者提供的 **WSS 地址** 和审批后，使用自己的脚本替代 remote_starter.py。下方 example.invalid 是占位域名。自签证书还需要按组织者给出的证书指纹追加 `--pin` 和 64 位小写十六进制 SHA-256 指纹。

```sh
python arena_client.py --id iron-wave --server wss://example.invalid --bot remote_starter.py
python arena_client.py --id iron-wave --server wss://example.invalid --bot remote_starter.py --against evolution
```

- 第一条命令参加自动匹配，第二条命令只接受 evolution。还可指定另一名在线的远程选手。指定偏好不保证立即开赛。其他托管开发者的镜像不在远程联赛中运行。
- 使用报名账号发起 [指定挑战](CONTRIBUTING.md) 时，双方应保持在线，客户端设置的对手偏好需要相符。开赛时复核报名与请求。关闭客户端会退出在线名单。
- 程序遵循 [Arena/1](CONTRIBUTING.md) 协议，stdout 仅用于 JSON，日志写 stderr。脚本参数放在 `--` 之后。每局启动新的本地子进程。只有本机回环测试允许明文 WebSocket。远程客户端请使用自己信任的代码与服务。
- 一个客户端进程在短暂断网后会自动重连，复用已经计算的回合。首回合裁判最多等待 110 秒，此后每回合 25 秒，包含网络、查询与重连。推理子进程单次回复预算分别是 90 秒和 10 秒。没有整局时限。超时或程序异常的对局不判负，未完成的单局另行重试。
- 每组同地图同种子两局换边。两局都正常结算才更新[远程月榜](https://hccccc01333.github.io/RA2-AI-Arena/#remote)。每个 UTC 日每名选手最多一组自动配对，另可主动发起一组 Issue 挑战。更换版本或登录摘要会重新定级。

## 组织者部署

组织者需要完整仓库、独立游戏裁判环境和比赛机。SDK 只包含参赛代码。本机调试配置文件为比赛机私有的 `local/worker/network.json`。用 `python -c "import secrets;print(secrets.token_hex(32))"` 生成随机裁判密钥，替换示例文字。不要把此密钥提供给选手。

```json
{"secret":"替换为本机随机裁判密钥","server":"ws://127.0.0.1:8795","local_port":8795,"viewer":8796}
```

启动 `python -B -u -m arena.worker`。在裁判本机访问 [观战台](http://127.0.0.1:8796/)。战术全图只在裁判本机显示。支持外部中转时，单独在中转机安装 requirements.txt，把同一裁判密钥存入仅服务账号可读的 host.key，并部署 TLS 证书。独立服务示例见完整仓库 deploy/ra2-relay.service。

```sh
python arena_relay.py --host 0.0.0.0 --port 8443 --secret host.key --cert relay.pem --key relay.key
```

比赛机配置中移除 local_port 字段，将 server 改成对应 WSS 地址。使用自签证书时另填 pin 字段。公网端口连通并验证身份后才能对外提供服务。中转只转发消息，不运行选手程序。全链路非计分检查为 `python -B -m tests.remote_pair`，传入测试证书路径和私钥路径可验证 WSS，之后可附加 `--home` 测试对战本机主力。测试只模拟报名及审批，使用真实游戏引擎，记录留在 local/checks。
