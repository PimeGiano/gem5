# gem5 课程设计｜L2 SRRIP 的同分淘汰

研究问题是，当多条 L2 缓存行的 RRPV 同为最大值时，改选受害行能减少多少缺失，以及在线能否预测这个顺序。

| 入口 | 内容 |
| --- | --- |
| [第一轮报告](round1/README.md) | 同分 oracle、公开负载筛选、原始轨迹、离线结果与复现。 |
| [第二轮报告](round2/README.md) | 在线预测器、timing 对照、改选质量与额外状态。 |
| [第 2.1 轮报告](round2.1/README.md) | 1-bit 同分策略，以及与 2-bit、3-bit SRRIP-FP 的比较。 |
| [第 2.2 轮报告](round2.2/README.md) | 从真实同分候选学习 RRPV 转移历史，并比较原有和高压力缓存配置。 |
| [第 2.3 轮报告](round2.3/README.md) | 十二项负载的统一缺失率与周期柱状图、两类理想参考和公开负载扩展筛选。 |
| [Round 3 报告](round3/README.md) | 近期顺序与自适应的 RRIP 同分替换、纯 MRU 和等位宽 SRRIP 对照。 |
| [公开负载来源与构建](workloads/README.md) | GAPBS、Stanford SNAP 和 Zstandard 的来源、输入与交叉编译命令。 |

各轮子目录保存自己的入口、分析和运行输出。根目录的 [system.py](system.py) 配置模拟系统，[experiment.py](experiment.py) 管理实验负载和运行命令，[microbench.py](microbench.py) 生成共用的控制负载，[trace_io.py](trace_io.py) 解析共同格式，[charts.py](charts.py) 提供共用的图表绘制函数。`workloads/` 保存公开负载的共享资产。

实验矩阵共有 **12 个案例**，包括四个自编控制案例和八个公开负载。每轮的 `results/` 只有当前合并版，运行日志保存在 `runs/`。

已有带观测代码的 `build/RISCV/gem5.opt` 时，可以直接从仓库根目录运行：

```bash
python3 final_lab/round1/replay.py
python3 final_lab/round1/plot.py
python3 final_lab/round2/analyze.py
python3 final_lab/round2/plot_online.py
```
