# mask-relay-egress

每天归档 Apple 公布的 iCloud 专用代理（Private Relay）出口 IP 网段。打开 [最新 Release](https://github.com/xiaoxizi-lyx/mask-relay-egress/releases/latest) 即可看到新增和移除的网段，以及哪些网段的位置发生了变化。

[下载最新原始 CSV](https://github.com/xiaoxizi-lyx/mask-relay-egress/releases/latest/download/egress-ip-ranges.csv) · [按日期查看历史归档](https://github.com/xiaoxizi-lyx/mask-relay-egress/releases) · [查看运行记录](https://github.com/xiaoxizi-lyx/mask-relay-egress/actions/workflows/archive.yml)

## 每期包含什么

- `egress-ip-ranges.csv` 保留 [Apple 原始文件](https://mask-api.icloud.com/egress-ip-ranges.csv) 的全部字节，包括行序、空字段和换行符。Release 正文给出文件的 SHA-256。
- 有变化时，正文按 IPv4 和 IPv6 统计变动，并列出网段及其前后位置。附件 `changes.csv` 提供完整明细。变化量过大时，正文会标明展示了多少条。
- [第一期（2026-12-15）](https://github.com/xiaoxizi-lyx/mask-relay-egress/releases/tag/2026-12-15) 与 [2026-12-13 的基线 CSV](https://github.com/xiaoxizi-lyx/mask-relay-egress/releases/download/2026-12-15/egress-ip-ranges-2026-12-13.csv) 对比，两份原件均收录在第一期。此后每天单独发布，即使内容没有变化。
- [latest.json](latest.json) 记录最新归档日期、下载链接、字节数和校验值。历史 CSV 均保存在 Releases 中。

下载指定日期的文件时，将链接中的日期替换为对应的 Release 标签即可。

```sh
day=2026-12-15
curl -fL "https://github.com/xiaoxizi-lyx/mask-relay-egress/releases/download/${day}/egress-ip-ranges.csv" -o "egress-ip-ranges-${day}.csv"
```

## 如何计算变化

以规范化的 IPv4 或 IPv6 网段（CIDR）为键，比较国家或地区代码、省州代码、城市和邮编四个字段。原始 CSV 无表头。行顺序、换行符或等价的 IPv6 地址写法不影响对比。

| 类型 | 判断条件 | `changes.csv` 中的标记 |
|---|---|---|
| 新增 | 上期没有、本期出现的网段 | `added` |
| 移除 | 上期有、本期没有的网段 | `removed` |
| 位置变化 | 相同网段的任一位置字段发生变化 | `changed` |

网段拆分或合并按原网段移除、新网段新增统计。位置指 Apple 在文件中标注的位置。网段数按 CIDR 条目计数。

## 更新与校验

[GitHub Actions](.github/workflows/archive.yml) 按 UTC+8 的自然日归档，标签格式为 `YYYY-MM-DD`。计划每天 01:17 执行，09:17 再检查一次。实际启动时间取决于 [GitHub 调度](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)。也可在 Actions 页面手动运行。同一天已发布的文件不会被覆盖。

工作流先校验下载的 CSV，再从前一天的 Release 读取原件并核对 SHA-256。若前一天没有发布，则明确标注实际对比日期，使用最近一次成功归档的数据。若历史附件缺失或校验失败，工作流会报错。新附件在草稿中上传，核对大小和 SHA-256 后再发布。同日重试可以接续未发布的草稿。

在仓库目录运行离线测试只需要 Python 3.9 或更新版本。发布步骤使用 GitHub 托管运行器提供的 `gh`、`curl` 和自带的 `GITHUB_TOKEN`。

```sh
python3 -m unittest discover -s tests -v
```

[Apple 对专用代理的介绍](https://developer.apple.com/icloud/prepare-your-network-for-icloud-private-relay/) · [入口节点项目 mask-relay-hosts](https://github.com/xiaoxizi-lyx/mask-relay-hosts)
