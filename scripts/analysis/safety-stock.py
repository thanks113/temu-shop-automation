#!/home/hermes/.local/bin/uv run
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "openpyxl",
#   "pandas",
# ]
# ///
"""
安全库存计算 — 3天备货量计算
从 config.yaml 读取店铺路径和运营组映射。

用法:
  uv run safety-stock.py                              # 使用config.yaml
  uv run safety-stock.py --date 2026-05-10
  uv run safety-stock.py --base-dir E:\\temu店铺数据
"""

import argparse
import math
import os
import re
import sys

import pandas as pd

# 找到仓库根目录并加入 sys.path
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_SCRIPT_DIR, '..', '..'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from scripts.utils.config_loader import load_config  # noqa: E402


def parse_args():
    parser = argparse.ArgumentParser(
        description='3天备货量计算 — 基于近30天销售数据'
    )
    parser.add_argument('--config', '-c', default=None,
                        help='配置文件路径')
    parser.add_argument('--date', '-d', default=None,
                        help='分析日期 (YYYY-MM-DD，覆盖config.yaml中的restock_date)')
    parser.add_argument('--base-dir', '-b', default=None,
                        help='数据根目录（覆盖config.yaml配置）')
    parser.add_argument('--output', '-o', default=None,
                        help='结果输出文件路径')
    return parser.parse_args()


def parse_size_info(sku_text):
    sku_text = str(sku_text)
    match_no = re.search(r'(?:SKU|SKC)?货号[：:]\s*([^\s,]+)', sku_text)
    cargo_no = "未知货号"
    size = "未知尺码"
    if match_no:
        full_no = match_no.group(1)
        if '-' in full_no:
            parts = full_no.split('-')
            cargo_no = parts[0]
            size = parts[-1]
        else:
            cargo_no = full_no
    return cargo_no, size


def main():
    args = parse_args()
    config = load_config(args.config)

    # 配置项
    routing = config.get('routing', {})
    base_dir = args.base_dir or config.get('data', {}).get(
        'base_dir', r'E:\temu店铺数据')
    date_str = args.date or config.get('analysis', {}).get(
        'restock_date', '2026-05-10')

    output_file = args.output

    if not os.path.isdir(base_dir):
        print(f"❌ 数据目录不存在: {base_dir}")
        print(f"   请检查 config.yaml 中的 base_dir 配置")
        sys.exit(1)

    print(f"📊 安全库存计算")
    print(f"  数据目录: {base_dir}")
    print(f"  分析日期: {date_str}")
    print(f"  店铺数量: {len(routing)}")

    folders = [f for f in os.listdir(base_dir)
               if os.path.isdir(os.path.join(base_dir, f))]

    style_data = {}

    for store_name in routing.keys():
        target_folder = next((f for f in folders if store_name in f), None)
        if not target_folder:
            continue
        folder_path = os.path.join(base_dir, target_folder)
        file_path = None
        for f in os.listdir(folder_path):
            if date_str in f and f.endswith('.xlsx') and not f.startswith('~$'):
                file_path = os.path.join(folder_path, f)
                break
        if not file_path:
            continue

        try:
            df = pd.read_excel(file_path, sheet_name='销售管理')
            df = df[~df['SKU信息'].astype(str).str.contains('合计', na=False)]
            df['近30天'] = pd.to_numeric(df['近30天'], errors='coerce').fillna(0)

            for _, row in df.iterrows():
                cargo_no, size = parse_size_info(row['SKU信息'])
                sales = int(row['近30天'])
                if sales <= 0:
                    continue

                if cargo_no not in style_data:
                    style_data[cargo_no] = {}
                style_data[cargo_no][size] = style_data[cargo_no].get(size, 0) + sales
        except Exception as e:
            print(f"  ⚠️ 跳过 {store_name}: {e}")
            continue

    style_totals = []
    for cargo_no, sizes in style_data.items():
        total = sum(sizes.values())
        style_totals.append((cargo_no, total, sizes))

    style_totals.sort(key=lambda x: x[1], reverse=True)

    lines = []
    lines.append("RESTOCK_PLAN_START")
    for cargo, total, sizes in style_totals:
        avg_daily_total = total / 30
        restock_items = []
        sorted_sizes = sorted(sizes.items(), key=lambda x: x[0])
        for sz, sz_sales in sorted_sizes:
            restock_qty = math.ceil(sz_sales / 10)
            if restock_qty > 0:
                restock_items.append(f"{sz}({restock_qty})")
        line = f"{cargo}|{total}|{avg_daily_total:.1f}|{' / '.join(restock_items)}"
        lines.append(line)
        print(line)
    lines.append("RESTOCK_PLAN_END")
    print("RESTOCK_PLAN_END")

    if output_file:
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))
        print(f"\n📁 结果已保存: {output_file}")

    print(f"\n✅ 共分析 {len(style_totals)} 个款号")
    print(f"   TOP 10 已显示在输出中")


if __name__ == '__main__':
    main()
