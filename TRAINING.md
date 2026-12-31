# 从示例到第一场训练赛

## 开发机

Python 3.12。下载 GitHub Release 的 SDK，解压后可直接在目录中使用 sdk.py。也可在独立虚拟环境内运行 `python -m pip install .`。完整源代码另含裁判。协议说明见 [参赛手册](CONTRIBUTING.md)。

```python
from sdk import serve

class Bot:
    def reset(self, game):
        self.goal = game["goal"]

    def act(self, obs):
        orders = []
        for u in obs["units"]:
            if u["type_name"] == "SMCV":
                orders.append({"action":"deploy","unit":u["id"]})
            elif obs["tick"] % 128 == 0 and u["type_name"] == "HTNK":
                orders.append({"action":"attack_move","unit":u["id"],
                               "x":self.goal[0],"y":self.goal[1]})
        return orders

serve(Bot())
```

## 没有游戏也能试跑

在 SDK 解压目录执行下列命令。输出须为新目录。示例生成三段合成指令，出击时间依次为 32、64 和 320 tick，拟合并启动真实的 Python 机器人子进程。脚本自动检查前两帧等待、第三帧下令。示例数据仅用于演示接口，不含原游戏资源，也不代表真实性能。

```powershell
python -B -m training.demo local/tutorial-01
```

## 学习首次出击时间

下载自己有权使用的 Arena 指令录像，存到 demonstrations 的不同子目录，文件名为 match.jsonl.gz。也可在具备引擎和数据的完整仓库运行以下示例。赛季目录由第一条命令打印。

```powershell
python -B -m arena league spear guard --maps XNewHghts.MAP XHailMary.MAP --seed 724
python -B -m training.fit local/<赛季目录名> local/student.json
python -B -m training.play local/student.json
```

最后一条命令等待标准输入。一局胜者首次下达 attack_move 的帧构成一个标签。按地图取下中位数，忽略僵局及没有进攻命令的对局。该例只拟合出击时机，未拟合完整战术。用另一批种子评测，整个换边对留在同一集合。原型可沿用示例镜像结构，把训练后的 JSON 和 training 模块放入私有构建上下文，入口改为 python -B -u -m training.play student.json。不要将私有数据放进公共仓库。

## 训练对手

在比赛机运行 `python -B -m arena.pool train`，使用不同风格对手及已归档冠军生成真实换边对局和失败诊断。训练仅对示例的出击时机做拟合。外部开发者可用自己的学习器读取对局数据。竞技场不会直接加载他人提交的模型文件。
