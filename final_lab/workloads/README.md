# 公开工作负载

资产供两轮共用。实验使用单核 RISC-V SE 模式和预取关闭的 128 KiB、8 路 L2，算法与输入来源如下。

| 案例族 | 软件与输入 | gem5 测量区间 |
| --- | --- | --- |
| NPB IS | 课程目录的 `lab2/bench/npb_is_s`，NAS Integer Sort Class S。 [NASA NPB](https://www.nas.nasa.gov/software/npb.html) | 完整程序 |
| STREAM | 课程目录的 `lab2/bench/stream_s`，STREAM 5.10，三条各 100,000 元素的 double 数组。 [STREAM 官方主页](https://www.cs.virginia.edu/stream/) | 完整程序 |
| Embench UD | 课程目录的 `lab2/bench/em_ud_x16`，Embench 的整型 LU 分解内核。 [Embench IoT](https://github.com/embench/embench-iot) | 完整程序 |
| GAPBS | 固定在提交 `941462c7c42e786e4e006a9211b0576ef78d23f7`，串行构建。输入是 SNAP 的真实有向图。 [GAPBS 原始仓库](https://github.com/sbeamer/gapbs/tree/941462c7c42e786e4e006a9211b0576ef78d23f7) | 一次 GAPBS 原生 kernel 调用 |
| Zstandard | 编译 Zstandard v1.5.7 原生 C 库，输入为仓库现有的 `src/arch/riscv/isa/decoder.isa`（312,213 字节，SHA-256 `3aa7f2ed43bf05fe13ac55cbeda385de867ec322da071c578c568399d6c41122`）。 [Zstandard v1.5.7](https://github.com/facebook/zstd/releases/tag/v1.5.7) | 一次压缩调用，级别 3 |

GAPBS 运行 PageRank、BFS、Connected Components。Email-Eu-core 是机构内邮件通信图，原始边列表为 1,005 个节点、25,571 条边。Gnutella08 是 2002 年 8 月 8 日的 P2P 网络快照，有 6,301 个节点、20,777 条边。预处理只去掉注释、改成 GAPBS 接受的 `.el` 文件格式，并校验节点与边数。GAPBS 自带的建图步骤仍在每次运行开始执行，程序输出的图规模以它实际构建的图为准。PageRank 保持默认误差阈值，最多 40 次迭代，BFS 的根为节点 0。 [Email-Eu-core](https://snap.stanford.edu/data/email-Eu-core.html) · [Gnutella08](https://snap.stanford.edu/data/p2p-Gnutella08.html)

GAPBS 在调用原有 kernel 前后插入 gem5 `work_begin`、`work_end`，建图和原有 `-v` 校验在区间外。Zstandard 的 [驱动程序](zstd_roi.c) 调用未修改的库，文件读入、解压和逐字节校验在压缩区间之外。两种程序都在退出前完成校验。

第 2.3 轮的扩展筛选增加了 CollegeMsg 上的 PageRank。原始 SNAP gzip 的 SHA-256 是 `50ae2d98ed3bad9ddb18dbd495a89e5e10cfb8f7e86932827db29fc41b41f9fa`。去掉时间列，对 1,899 个顶点按原 ID 从小到大重编号到 0–1898，去重并按 `(起点, 终点)` 排序，得到 20,296 条有向边。转换后边表的 SHA-256 是 `a32d90d0bd407495182ea5be27b4ebd9bfbd46d59aa3c207dc0f96c3cef2a4c8`。[Stanford SNAP CollegeMsg](https://snap.stanford.edu/data/CollegeMsg.html)

## 重建资产

当前 `assets/` 含实验用静态 RISC-V ELF 与转换后的边文本。重建使用 Bootlin 的 **riscv64-lp64d glibc stable-2024.05-1**，GCC 13.3.0，工具链包 SHA-256 为 `78e16f3def8b2ff3da09c16155f993ac7e4dc1791d0904ada03fcb2e04910aab`。归档完整性由 [build.py](build.py) 检查，资产中保留了各项目的许可文件。 [Bootlin 官方下载](https://toolchains.bootlin.com/releases_riscv64-lp64d.html)

从仓库根目录用 Python 3.12 或更新版运行：

```bash
workload_archive_dir=$(mktemp -d)
curl -fL https://codeload.github.com/sbeamer/gapbs/tar.gz/941462c7c42e786e4e006a9211b0576ef78d23f7 -o "$workload_archive_dir/gapbs.tar.gz"
curl -fL https://codeload.github.com/facebook/zstd/tar.gz/refs/tags/v1.5.7 -o "$workload_archive_dir/zstd-1.5.7.tar.gz"
curl -fL https://snap.stanford.edu/data/email-Eu-core.txt.gz -o "$workload_archive_dir/email-Eu-core.txt.gz"
curl -fL https://snap.stanford.edu/data/p2p-Gnutella08.txt.gz -o "$workload_archive_dir/p2p-Gnutella08.txt.gz"
riscv_toolchain=/path/to/riscv64-lp64d--glibc--stable-2024.05-1
python3 final_lab/workloads/build.py --archives "$workload_archive_dir" \
  --cc "$riscv_toolchain/bin/riscv64-linux-gcc" \
  --cxx "$riscv_toolchain/bin/riscv64-linux-g++"
```
