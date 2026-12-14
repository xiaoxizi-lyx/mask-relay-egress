"""Parse Apple's geofeed and describe changes between two daily snapshots."""

import csv
import html
import io
import ipaddress
import re
from collections import Counter
from datetime import timedelta

SOURCE = "https://mask-api.icloud.com/egress-ip-ranges.csv"
CSV_NAME = "egress-ip-ranges.csv"
DIFF_NAME = "changes.csv"
# Leave room for the summary and links. Never split a Markdown row.
NOTES_BUDGET = 100_000
LABELS = {"added": "新增", "removed": "移除", "changed": "位置变化"}
FIELDS = ("country", "region", "city", "postal_code")


def parse(raw):
    """Return one location per canonical IP network, independent of CSV ordering."""
    records = {}
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    for row in reader:
        if not row:
            continue
        if len(row) != 5 or "/" not in row[0] or not re.fullmatch(r"[A-Z]{2}", row[1]):
            raise ValueError(f"CSV 第 {reader.line_num} 行的列数、网段或国家代码异常")
        network = ipaddress.ip_network(row[0])
        if network in records:
            raise ValueError(f"CSV 第 {reader.line_num} 行网段重复 {network}")
        records[network] = tuple(row[1:])
    if not records:
        raise ValueError("CSV 为空")
    return records


def compare(before, after):
    """A reassignment of an existing CIDR is a single change."""
    old, new = before.keys(), after.keys()
    return {
        "added": new - old,
        "removed": old - new,
        "changed": {net for net in old & new if before[net] != after[net]},
    }


def family_counts(records):
    return Counter(net.version for net in records)


def counts_row(name, counts):
    return f"| {name} | {counts[4]:,} | {counts[6]:,} | {sum(counts.values()):,} |"


def display(location):
    if not location:
        return "—"
    # Keep four slots so even changes involving empty fields are unambiguous.
    text = " / ".join(value or "—" for value in location)
    text = html.escape(text, quote=False).replace("\r", " ").replace("\n", " ")
    return re.sub(r"([\\`*_{}\[\]|~])", r"\\\1", text).replace("@", "&#64;")


def details(changes, before, after, diff_path, budget):
    """Write the complete CSV, reserving part of the inline space for each kind."""
    groups = [(key, nets) for key, nets in changes.items() if nets]
    shown = []
    blank = ("",) * len(FIELDS)
    with diff_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["change", "cidr"] + [s + "_" + k for s in ("old", "new") for k in FIELDS])
        for i, (kind, nets) in enumerate(sorted(groups, key=lambda item: len(item[1]))):
            # Render small categories in full before sharing space among large ones.
            allowance = budget // (len(groups) - i)
            rows = []
            for net in sorted(nets, key=lambda n: (n.version, n)):
                old, new = before.get(net), after.get(net)
                writer.writerow([kind, str(net), *(old or blank), *(new or blank)])
                if allowance > 0:
                    row = f"| {LABELS[kind]} | `{net}` | {display(old)} | {display(new)} |"
                    size = len(row.encode("utf-8")) + 1
                    if size <= allowance:
                        rows.append(row)
                        budget -= size
                    allowance -= size
            shown.extend(rows)
    return shown


def render(day, repo, current, digest, output, previous_day=None, previous=None):
    """Return the Release title and Markdown, writing changes.csv when needed."""
    if (previous_day is None) != (previous is None):
        raise ValueError("对比日期与数据必须同时提供")
    url = f"https://github.com/{repo}/releases"
    assets = f"{url}/download/{day}"
    countries = {v[0] for v in current.values()}
    summary = [f"[下载原始 CSV]({assets}/{CSV_NAME}) · [Apple 数据源]({SOURCE})",
               "", f"本期收录 **{len(current):,}** 个网段，覆盖 **{len(countries)}** 个国家和地区。", ""]
    table = ["| 网段 | IPv4 | IPv6 | 合计 |", "|---|---:|---:|---:|"]
    footer = ["", f"原始 CSV 的 SHA-256 为 `{digest}`。"]
    if previous is None:
        title = f"{day} · 首期归档 · {len(current):,} 个网段"
        summary.append("首次归档，作为以后每日对比的基线。")
        changes = {}
    else:
        changes = compare(previous, current)
        title = f"{day} · " + (" · ".join(f"{LABELS[k]} {len(v):,}" for k, v in changes.items())
                              if any(changes.values()) else "无变化")
        summary.append(f"## 与 [{previous_day}]({url}/tag/{previous_day}) 对比")
        if day - previous_day != timedelta(days=1):
            summary.extend(["", "> 前一天没有归档，本期与上一次成功归档对比。"])
        if not any(changes.values()):
            summary.extend(["", "网段与位置均无变化。"])
        old_countries = {v[0] for v in previous.values()}
        for label, codes in (("新增", countries - old_countries), ("移除", old_countries - countries)):
            if codes:
                summary.extend(["", f"{label}国家和地区代码 " + "、".join(sorted(codes))])
        table.append(counts_row(str(previous_day), family_counts(previous)))
    table.append(counts_row(str(day), family_counts(current)))
    for key, nets in changes.items():
        table.append(counts_row(LABELS[key], family_counts(nets)))
    lines = summary + [""] + table
    if any(changes.values()):
        lines.extend(["", "## 变更明细", "",
                      f"[下载全部变化]({assets}/{DIFF_NAME}) · 位置按国家或地区、省州、城市、邮编排列，空字段显示为「—」。", ""])
        budget = NOTES_BUDGET - len("\n".join(lines + footer).encode()) - 500
        rows = details(changes, previous, current, output / DIFF_NAME, budget)
        total = sum(map(len, changes.values()))
        if len(rows) < total:
            lines.extend([f"本期有 {total:,} 条变化，正文列出 {len(rows):,} 条，完整明细见附件 `{DIFF_NAME}`。", ""])
        if rows:
            lines.extend(["| 变化 | 网段 | 原位置 | 新位置 |", "|---|---|---|---|", *rows])
    return title, "\n".join(lines + footer) + "\n"
