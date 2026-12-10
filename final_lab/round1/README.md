# 第一次汇报｜同一套实验比较控制负载与公开负载

**主结论。** 只在最高 RRPV 并列时改变淘汰选择，在 **GAPBS PageRank / Email-Eu-core** 的 L2 读流上可少 **72.78%** 的缺失，在 **BFS / Gnutella08** 上可少 **28.96%**。把同一个 PageRank 程序换到 Gnutella08，降幅是 **9.53%**。统一对照也包含最初的 `stable`、`mixed` 和 NPB IS。第一次汇报先用完美的未来信息测量机会，第二次再测在线策略的实际缺失率与周期数。[GAPBS](https://github.com/sbeamer/gapbs) · [Email-Eu-core 数据集](https://snap.stanford.edu/data/email-Eu-core.html) · [Gnutella08 数据集](https://snap.stanford.edu/data/p2p-Gnutella08.html) · [第二轮报告](../round2/README.md)

## 1. 为什么 Cache 要在同分候选中选择？

Cache 按固定大小的**缓存行**保存数据。本实验每行 64 B。物理地址先映射到一个**组**，一个组内有若干位置，每个位置叫一路。8 路 Cache 的每个组可以并排放 8 条缓存行，数据块只能进入它映射到的组。组已满时，填入一行要淘汰一条原有的行，称为**受害行**。

普通 LRU 偏向淘汰最久没用的行。SRRIP 给每条行额外维护两位 **RRPV**，取值 0 到 3，越大越优先淘汰。实验使用 gem5 自带的两位频度优先模式（FP）。

| Cache 事件 | RRPV 或选择规则 |
| --- | --- |
| 新行进入 Cache | RRPV 置 2。 |
| 驻留行命中 | RRPV 减 1，最低为 0。 |
| 组内有无效位置 | 使用第一个无效位置。 |
| 组满 | 找到最大的 RRPV。若它小于 3，给所有候选等量加值直到最大值到 3。按路遍历顺序选择第一个最大值。 |

例如组内状态为 `[1, 2, 2, 0]`。统一加 1 后变为 `[2, 3, 3, 1]`，第二、第三路同为最高分。这里有一个可独立研究的问题：如果知道其中谁在更晚时才会回来，改选它能少多少缺失？这次实验保持插入、命中更新和老化规则，比较不同的同分选路。[RRIP 原论文](https://jaleels.org/ajaleel/publications/isca2010-rrip.pdf#page=5) · [gem5 选路代码](../../src/mem/cache/replacement_policies/brrip_rp.cc)

四篇论文给出的思路可以串成一条线。**DIP** 将插入位置作为可调的决策。**RRIP** 用有限的状态管理重用优先级，也自然产生了并列候选。**Hawkeye** 用历史重用推断哪些由某条指令带来的行值得保留。**Mockingjay** 进一步比较各行预计下次出现的时间。这里用真实的下次出现时间做离线实验，先弄清这一信息放在 RRIP 的同分候选内能有多大作用。[DIP](https://jaleels.org/ajaleel/publications/isca2007-dip.pdf) · [RRIP](https://jaleels.org/ajaleel/publications/isca2010-rrip.pdf) · [Hawkeye](https://www.cs.utexas.edu/~lin/papers/isca16.pdf) · [Mockingjay](https://www.cs.utexas.edu/~lin/papers/hpca22.pdf)

## 2. 用什么数据，怎样测？

同一实验矩阵包含 **12 个案例**。自制控制负载用于检验在预期访问模式下的机制，公开程序提供现实输入和不同类型的访存。所有运行统一使用单核 RV64 O3、16 KiB L1D、64 B 缓存行、256 个 L2 组，两级预取均关闭。公开负载统一为 128 KiB、8 路，`stable` 与 `mixed` 各跑 64 KiB／4 路和 128 KiB／8 路。4 路与 8 路的组数相同，路数和总容量一同变化。

| 案例组 | 测量内容 |
| --- | --- |
| `stable`（两档）、`mixed`（两档） | 完整运行自制指针链。前者的热点按固定周期访问，后者以同一静态 load PC 产生长短不同的重用间隔。 |
| NPB IS Class S、STREAM、Embench UD | 完整运行整数排序、连续流式带宽和嵌入式 LU 分解负载。 |
| PageRank / Email-Eu-core、PageRank / Gnutella08 | 对机构邮件图和 P2P 网络图运行同一 GAPBS 内核。 |
| BFS / Gnutella08、CC / Gnutella08 | 从节点 0 搜索，或计算连通分量。 |
| Zstandard / 解码器源码 | 用级别 3 压缩 312,213 字节的 gem5 RISC-V 解码器源码。 |

GAPBS 和 Zstandard 用 `work_begin` / `work_end` 标出核心测量区间（ROI）。建图与文件读入在 ROI 前，校验在 ROI 后。统计在 ROI 开始时重置，真实 Cache 继续使用准备阶段留下的状态。表中比较始终在同一案例之内使用相同的输入与测量口径。采集记录包括到达 L2 的需求型数据读、块地址、PC（有则记录）、标签命中和满组淘汰时的并列数。[负载来源](../workloads/README.md) · [共用配置](../system.py) · [共用运行器](../experiment.py)

### 2.1 固定读流上的四种规则

每个负载单独采集一条 gem5 SRRIP 读流。四种回放规则均从空 Cache 开始，在同一读流、同一组映射下逐条执行。回放中的一次缺失立即分配新行。实际 gem5 的请求合并、填充延迟、取指与写回等效应由在线实验观察。

| 回放规则 | 满组时如何选受害行 |
| --- | --- |
| **SRRIP** | 在最高 RRPV 的候选中取第一路。 |
| **SRRIP + recency** | 在同分候选中选上次访问最早的行。 |
| **SRRIP + 同分 oracle** | 在同分候选中选下次访问最晚的行。 |
| **全组 Belady MIN** | 在全组的驻留行中选下次访问最晚的行。 |

缓存行如果在剩余轨迹里未出现，未来时间视为无穷远。同分 oracle 是受候选限制的逐次贪心规则。全组 MIN 是该固定读流、相同缓存几何和强制分配模型下的最少缺失基准。所谓“差距覆盖率”是 `(SRRIP 缺失 − 同分 oracle 缺失) / (SRRIP 缺失 − MIN 缺失)`。它回答改同分能挽回多少可见差距。分母为零时留空。[回放实现](replay.py)

## 3. 统一实验结果

### 3.1 在 gem5 里，同分到底有多常见？

![全部案例的满组选路候选分布](results/01-gem5-ties.svg)

每行以本次 gem5 的满组选路事件为分母，颜色表示候选数。PageRank / Email-Eu-core 有 11,726 次满组选路，其中 **75.21%** 出现同分。Zstandard 的同分率也有 **71.88%**，两者的离线缺失降幅却相差很大。看同分直方图可以知道预测器有多少次介入机会，接下来需要看这些机会的成绩。[每组候选数原始计数](results/ties.csv)

### 3.2 四种规则在同一轨迹上的缺失

![全部案例的四种策略缺失率](results/02-replay-miss-rate.svg)

| 案例 | 数据读数 | gem5 同分率 | SRRIP | Recency | 同分 oracle | 全组 MIN | 离线降幅 | 差距覆盖率 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| stable-4 | 138,240 | 74.97% | 138,240 | 138,240 | 92,256 | 69,264 | 33.26% | 66.67% |
| stable-8 | 138,240 | 75.00% | 46,272 | 46,272 | 46,272 | 26,688 | 0.00% | 0.00% |
| mixed-4 | 155,520 | 70.82% | 144,000 | 144,000 | 136,800 | 100,896 | 5.00% | 16.70% |
| mixed-8 | 155,520 | 72.39% | 121,056 | 122,688 | 75,936 | 49,248 | 37.27% | 62.83% |
| NPB IS Class S | 503,680 | 70.12% | 196,953 | 198,292 | 193,655 | 151,990 | 1.67% | 7.33% |
| STREAM | 463,007 | 76.71% | 462,978 | 462,978 | 462,978 | 436,312 | 0.00% | 0.00% |
| Embench UD | 237 | — | 229 | 229 | 229 | 229 | 0.00% | — |
| PageRank / Email-Eu-core | 40,312 | 75.21% | 12,036 | 12,071 | 3,276 | 3,262 | 72.78% | 99.84% |
| PageRank / Gnutella08 | 65,731 | 69.30% | 24,195 | 24,212 | 21,889 | 14,152 | 9.53% | 22.96% |
| BFS / Gnutella08 | 13,227 | 71.69% | 6,603 | 6,628 | 4,691 | 4,301 | 28.96% | 83.06% |
| CC / Gnutella08 | 15,715 | 70.22% | 7,752 | 7,753 | 5,927 | 5,164 | 23.54% | 70.52% |
| Zstandard / 解码器源码 | 91,073 | 71.88% | 59,023 | 59,094 | 56,104 | 44,670 | 4.95% | 20.34% |

- **PageRank / Email-Eu-core 是主案例。** 同分 oracle 比默认 SRRIP 少 8,760 次缺失，离全组 MIN 只差 14 次。轨迹总共有 1,964 个不同块，虽比 L2 的 2,048 个位置少，仍有 **98 个组各自收到超过 8 个不同块**。这是组内受害行选择值得研究的具体场景。
- **BFS / Gnutella08 是另一项明显正例。** 每千次数据读少 **144.55** 次缺失，低于 Email PageRank 的 **217.31** 次，但能覆盖大部分与 MIN 的差距。
- **PageRank / Gnutella08 与 Zstandard 提供范围对照。** 相同 PageRank 代码换输入图后，缺失降幅从 72.78% 变成 9.53%。Zstandard 全组 MIN 可以少 14,353 次缺失，但同分 oracle 只少 2,919 次。这说明同分预测能触及多大部分的机会，也受候选生成规则与输入制约。

- **保留的控制和旧程序给出机制边界。** `mixed-8` 的同分 oracle 少 **45,120 次（37.27%）**，而 `stable-8` 在 **75%** 的满组选路存在并列时，少掉 **0 次**缺失。NPB IS 的全组 MIN 可少 44,963 次，同分 oracle 仅少 3,298 次。STREAM 频繁出现并列，但缺失数持平。Embench UD 只有 237 次 L2 读，整次运行没有满组受害行，因此表中并列率留空。

筛选图用每千次读节省的缺失排序，避免长轨迹仅靠总缺失数占前。四种策略计数和完整统计可分别查看。[筛选图](results/04-real-workload-screening.svg) · [统一汇总 CSV](results/summary.csv)

### 3.3 用真实负载重做阶段分析

![每组负载在五个连续窗口的缺失节省](results/03-workload-windows.svg)

每个案例的 L2 读轨迹按请求数切成五段。缓存状态和向后查找下次访问的范围都跨窗口连续。图中数值表示每千次读由于同分 oracle 减少多少缺失。表中的百分比是在每个窗口分别相对该窗口自己的 SRRIP 缺失数计算。

- **Email PageRank 的收益跨多个阶段。** 五窗分别少 **1,266、1,793、1,849、1,916、1,936** 次缺失。只统计中间三个窗口，仍少 **86.64%** 的缺失。
- **Gnutella BFS 的机会集中在中间。** 五窗分别少 **4、434、942、461、71** 次缺失。中间三个窗口少 **46.52%**。所以，这项改动在同一程序的不同时段也能有明显不同的价值。
- **旧负载的分窗结果也在图中。** NPB IS 五窗分别少 592、599、615、839 和 653 次缺失，每千读节省 5.88～8.33 次。STREAM 的五窗都少 0 次。
- 每个案例的分窗口读数、四个规则的缺失数、归一化收益和差距覆盖率都由同一次回放生成。[全部窗口明细](results/windows.csv)

### 3.4 用真实 PageRank 核对时序日志

全部案例分别用 ROI 的模拟统计核对满组选路数。对 Email PageRank 还重跑了一次，开启 gem5 的 `Cache,CacheRepl` 详细日志。详细版与普通版逐条比较读和受害行事件，并用 gem5 的标签查找与实际候选路输出独立核对事件的命中位、地址、set 和 way。详细日志中，**40,312 条读记录和 11,726 次满组选路全部吻合**。[审计脚本](audit_timing.py) · [审计结果](results/timing-audit.json)

`stable-4` 的冷启动诊断也保留在同一个审计 JSON 中。用真实填充位置重建组内 RRPV，计入 CleanEvict 命中引发的更新时，**2,024 次**路号和候选状态全部相符。忽略该更新时有 **1,256 次**不符。两个诊断核查不同层次：控制负载验证状态更新，PageRank 核对完整 ROI 观测。[控制负载详细轨迹](diagnostics/stable-4/cache.log.gz)

只读回放为 Email PageRank 计出 12,036 次缺失，gem5 线上需求型读包标签缺失是 11,526。逐条判定有 658 处不同，包含两个方向的差异。真实 ROI 带着准备阶段的 Cache 状态，详细日志还记录到 **35,881 次 CleanEvict 标签查找，其中 35,816 次命中**。gem5 Classic Cache 会先做标签查找，匹配的行可以调用替换策略的 `touch()`。这一轮的离线收益始终在同一抽象读流上对比。gem5 timing 的 L2 demand 缺失率和 CPU 周期数则按实际运行报告。[标签更新路径](../../src/mem/cache/tags/base_set_assoc.hh) · [详细 ROI 原始日志](diagnostics/gapbs-pr-email-8/trace.log.gz)

### 3.5 离线潜力落实到在线能有多少？

第二轮在同一批负载上对照 SRRIP、纯 ETA 和 SRRIP + ETA。**Email PageRank** 中，混合版的 L2 demand 缺失率从 28.678% 降到 9.689%，周期减少 19.30%。纯 ETA 的缺失率为 8.066%，周期减少 21.22%。**Gnutella BFS** 中，混合版的缺失率从 48.529% 降到 43.870%，周期减少 2.65%。纯 ETA 的缺失率为 41.092%，周期减少 4.81%。**Gnutella CC** 的同分 oracle 在只读回放中减少了 23.54% 的缺失，线上混合版的周期基本持平，纯 ETA 则减少了 2.28%。这三个案例用 gem5 timing 的相同核心计算区间比较，三种策略在各自区间内提交的指令数一致。结合两种在线选路的收益，第二轮再讨论 SRRIP 的候选范围在哪些负载上值得保留。[在线复验结果](../round2/results/performance.csv) · [在线实现与分析](../round2/README.md)

## 4. 复现命令与讲法

从仓库根目录运行。现有带 CacheRepl 观测的 gem5 二进制可以直接使用，跨编译负载资产随工作区保存。

```bash
python3 final_lab/round1/run.py
python3 final_lab/round1/replay.py
python3 final_lab/round1/plot.py
python3 final_lab/round1/run.py --case gapbs-pr-email-8 --detailed --out final_lab/round1/diagnostics
python3 final_lab/round1/audit_timing.py
```

`runs/<case>/` 包含配置、退出日志、模拟器统计和压缩 trace。只复跑一项可以用 `run.py --case` 和一个新 `--out` 目录，再让 `replay.py --runs` 指到该目录。阅读图表时，优先以 [统一汇总 CSV](results/summary.csv) 和 [完整分析](results/analysis.json) 核对精确数值。

| 时间 | 内容 |
| --- | --- |
| 0–4 分钟 | 用四路示意解释 Cache 组、RRPV 与同分决策，串起四篇论文。 |
| 4–8 分钟 | 交代公开程序、真实输入、测量区间，以及同分 oracle 与全组 MIN 的可选范围。 |
| 8–14 分钟 | 展示全部案例的并列图、四策略缺失图和筛选图，对照两张图上的 PageRank。 |
| 14–17 分钟 | 展示连续窗口，解释 BFS 的收益阶段，并用详细日志说明线上与只读回放口径。 |
| 17–20 分钟 | 给出 Email PageRank 和 BFS 的在线实测，最后用 CC 的差异提出预测精度问题。 |
