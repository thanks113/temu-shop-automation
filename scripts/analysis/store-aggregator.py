#!/home/hermes/.local/bin/uv run
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "openpyxl",
# ]
# ///
"""
JIT销售数据聚合分析 — 从config.yaml读取配置
分析每日JIT销售数据，生成按店铺/组别/款号的汇总报告。

用法:
  uv run store-aggregator.py                          # 使用config.yaml
  uv run store-aggregator.py --output ./report.md
  uv run store-aggregator.py --jit-dir /path/to/jit
"""

import argparse
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict

# 找到仓库根目录并加入 sys.path
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_SCRIPT_DIR, '..', '..'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from scripts.utils.config_loader import load_config  # noqa: E402

NS = {'ns': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def parse_args():
    parser = argparse.ArgumentParser(
        description='JIT销售数据聚合分析 — 按店铺/组别/款号汇总'
    )
    parser.add_argument('--config', '-c', default=None,
                        help='配置文件路径')
    parser.add_argument('--jit-dir', '-d', default=None,
                        help='JIT销售数据目录（覆盖config.yaml配置）')
    parser.add_argument('--output', '-o', default=None,
                        help='报告输出文件（覆盖config.yaml配置）')
    return parser.parse_args()


def get_shared_strings(z):
    try:
        shared_xml = z.read('xl/sharedStrings.xml')
        root = ET.fromstring(shared_xml)
        return [''.join(t.text for t in si.findall('.//ns:t', NS))
                for si in root.findall('ns:si', NS)]
    except KeyError:
        return []


def parse_xlsx(filepath):
    orders = []
    with zipfile.ZipFile(filepath) as z:
        strings = get_shared_strings(z)
        sheet_xml = z.read('xl/worksheets/sheet1.xml')
        root = ET.fromstring(sheet_xml)

        rows = root.findall('.//ns:row', NS)
        header = {}
        for i, row in enumerate(rows):
            cells = []
            for c in row.findall('ns:c', NS):
                val = ''
                v_el = c.find('ns:v', NS)
                if v_el is not None:
                    t = c.get('t')
                    if t == 's':
                        val = strings[int(v_el.text)]
                    else:
                        val = v_el.text
                cells.append(val)

            if i == 0:
                for idx, col_name in enumerate(cells):
                    header[col_name] = idx
                continue

            try:
                order_id = cells[header.get('线上单号', 1)]
                qty = int(cells[header.get('数量', 6)])
                store = cells[header.get('店铺名称', 7)]
                style = cells[header.get('款号', 4)]
                orders.append({
                    'order_id': order_id,
                    'qty': qty,
                    'store': store,
                    'style': style
                })
            except (IndexError, ValueError, KeyError):
                continue
    return orders


def main():
    args = parse_args()
    config = load_config(args.config)

    data_dir = args.jit_dir or config.get('data', {}).get(
        'jit_sales_dir', r'E:\temu店铺数据\每日JIT销售数据')
    output_file = args.output or config.get('data', {}).get(
        'aggregate_output', r'E:\temu店铺数据\JIT销售分析汇总.md')
    routing = config.get('routing', {})
    store_name_map = config.get('store_name_map', {})

    if not os.path.isdir(data_dir):
        print(f"❌ JIT数据目录不存在: {data_dir}")
        print(f"   请检查 config.yaml 中的 jit_sales_dir 配置")
        sys.exit(1)

    print(f"📊 JIT销售数据聚合分析")
    print(f"  数据目录: {data_dir}")
    print(f"  输出文件: {output_file}")

    sys.stdout.reconfigure(encoding='utf-8')

    # 处理所有文件
    all_orders = {}
    daily_stats = defaultdict(lambda: {'orders': 0, 'qty': 0})

    files = [f for f in os.listdir(data_dir) if f.endswith('.xlsx')]
    if not files:
        print(f"❌ 目录中没有xlsx文件: {data_dir}")
        sys.exit(1)

    for filename in files:
        match = re.search(r'(\d{4}[.·]\d{1,2}[.·]\d{1,2})', filename)
        if not match:
            continue
        date_str = match.group(1).replace('·', '.')

        filepath = os.path.join(data_dir, filename)
        file_orders = parse_xlsx(filepath)

        for o in file_orders:
            oid = o['order_id']
            if oid not in all_orders:
                all_orders[oid] = o
                all_orders[oid]['date'] = date_str

    # 聚合统计
    store_stats = defaultdict(lambda: {'orders': 0, 'qty': 0})
    group_stats = defaultdict(lambda: {'orders': 0, 'qty': 0})
    date_stats = defaultdict(lambda: {'orders': 0, 'qty': 0})
    style_stats = defaultdict(int)

    for oid, o in all_orders.items():
        raw_store = o['store']
        clean_store = store_name_map.get(raw_store, raw_store)
        group = routing.get(clean_store, '其他')

        qty = o['qty']
        date = o['date']

        store_stats[clean_store]['orders'] += 1
        store_stats[clean_store]['qty'] += qty
        group_stats[group]['orders'] += 1
        group_stats[group]['qty'] += qty
        date_stats[date]['orders'] += 1
        date_stats[date]['qty'] += qty
        style_stats[o['style']] += qty

    # 生成报告
    report = []
    report.append("# JIT 销售数据分析汇总报告")
    dates = sorted(date_stats.keys())
    report.append(f"\n**分析日期**: {datetime.now().strftime('%Y年%m月%d日')} | **数据范围**: {dates[0] if dates else 'N/A'} 至 {dates[-1] if dates else 'N/A'}")
    report.append("\n> 注：以下数据基于 JIT 订单快照统计，仅包含部分销售渠道。")

    report.append("\n## 一、每日销售趋势")
    report.append("| 日期 | 订单量 | 商品数量 |")
    report.append("|------|--------|----------|")
    for d in dates:
        s = date_stats[d]
        report.append(f"| {d} | {s['orders']} | {s['qty']} |")

    report.append("\n## 二、组别表现")
    report.append("| 排名 | 组别 | 订单量 | 商品数量 | 占比 |")
    report.append("|------|------|--------|----------|------|")
    total_qty = sum(s['qty'] for s in group_stats.values())
    sorted_groups = sorted(group_stats.items(), key=lambda x: x[1]['qty'], reverse=True)
    for i, (g, s) in enumerate(sorted_groups):
        pct = (s['qty'] / total_qty * 100) if total_qty > 0 else 0
        report.append(f"| {i+1} | {g} | {s['orders']} | {s['qty']} | {pct:.1f}% |")

    report.append("\n## 三、店铺排名 (TOP 10)")
    report.append("| 排名 | 店铺 | 组别 | 订单量 | 商品数量 |")
    report.append("|------|------|------|--------|----------|")
    sorted_stores = sorted(store_stats.items(), key=lambda x: x[1]['qty'], reverse=True)
    for i, (st, s) in enumerate(sorted_stores[:10]):
        group = routing.get(st, '其他')
        report.append(f"| {i+1} | {st} | {group} | {s['orders']} | {s['qty']} |")

    report.append("\n## 四、热销款号 (TOP 10)")
    report.append("| 排名 | 款号 | 销量 (双) |")
    report.append("|------|------|-----------|")
    sorted_styles = sorted(style_stats.items(), key=lambda x: x[1], reverse=True)
    for i, (sty, q) in enumerate(sorted_styles[:10]):
        report.append(f"| {i+1} | {sty} | {q} |")

    # 保存报告
    os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write('\n'.join(report))

    print(f"\n📁 报告已生成: {output_file}")
    print(f"   总订单数: {len(all_orders)}")
    print(f"   总销量: {total_qty}")
    print(f"   数据天数: {len(dates)}")


from datetime import datetime  # noqa: E402


if __name__ == '__main__':
    main()
