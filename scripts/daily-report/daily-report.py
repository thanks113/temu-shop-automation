#!/home/hermes/.local/bin/uv run
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "openpyxl",
# ]
# ///
"""
每日JIT漏单分析报告 — 配置文件版
从 config.yaml 读取路径、Webhook、店铺名映射等。
支持命令行参数覆盖配置。

用法:
  uv run daily-report.py                        # 使用config.yaml
  uv run daily-report.py --config /path/config.yaml
  uv run daily-report.py --no-send              # 只生成报告，不发飞书
"""

import argparse
import glob
import json
import os
import sys
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime

import openpyxl

# 找到仓库根目录并加入 sys.path
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_SCRIPT_DIR, '..', '..'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from scripts.utils.config_loader import load_config  # noqa: E402


def parse_args():
    parser = argparse.ArgumentParser(
        description='每日JIT漏单分析报告 — 从config.yaml读取配置'
    )
    parser.add_argument('--config', '-c', default=None,
                        help='配置文件路径（默认自动查找config.yaml）')
    parser.add_argument('--report-dir', '-o', default=None,
                        help='报告输出目录（覆盖config.yaml配置）')
    parser.add_argument('--shengdan-dir', '-s', default=None,
                        help='JIT剩单目录（覆盖config.yaml配置）')
    parser.add_argument('--no-send', action='store_true',
                        help='只生成报告，不发送飞书')
    parser.add_argument('--webhook', default=None,
                        help='飞书Webhook URL（覆盖config.yaml配置）')
    return parser.parse_args()


def main():
    args = parse_args()

    # 加载配置
    config = load_config(args.config)

    # 读取配置项（支持命令行覆盖）
    shengdan_dir = args.shengdan_dir or config.get('data', {}).get(
        'jit_shengdan_dir', '/mnt/e/temu店铺数据/02_JIT数据/每日JIT剩单')
    report_dir = args.report_dir or config.get('data', {}).get(
        'report_dir', '/home/hermes/temu-automation/daily-reports')
    webhook = args.webhook or config.get('feishu', {}).get(
        'webhook', '')
    shop_names_cn = config.get('store_name_map', {})

    today = datetime.now().strftime('%Y%m%d')
    os.makedirs(report_dir, exist_ok=True)
    report_file = os.path.join(report_dir, f"漏单报告_{today}.txt")

    def cn_name(name):
        return shop_names_cn.get(str(name), str(name))

    def read_shengdan_files():
        """读取剩单文件夹所有xlsx文件，识别颜色分类"""
        all_records = []
        files = sorted(glob.glob(os.path.join(shengdan_dir, "*.xlsx")))

        YELLOW = 'FFFFFF00'

        for f in files:
            try:
                wb = openpyxl.load_workbook(f)
                ws = wb.active
                headers = [cell.value for cell in ws[1]]

                records = []
                for row in ws.iter_rows(min_row=2):
                    vals = [c.value for c in row]
                    if vals[4] is None:
                        continue

                    record = dict(zip(headers, vals))

                    cell_colors = set()
                    for c in row:
                        if c.fill and c.fill.fgColor and c.fill.fgColor.rgb:
                            rgb = str(c.fill.fgColor.rgb)
                            if rgb not in ('00000000', '0'):
                                cell_colors.add(rgb)

                    if YELLOW in cell_colors:
                        record['_type'] = '没拿到货'
                    elif cell_colors:
                        record['_type'] = '质量换货'
                        record['_color'] = list(cell_colors)[0]
                    else:
                        record['_type'] = '未标记'

                    records.append(record)

                all_records.append({
                    'file': os.path.basename(f),
                    'records': records,
                    'count': len(records)
                })
                wb.close()
            except Exception as e:
                all_records.append({
                    'file': os.path.basename(f),
                    'error': str(e),
                    'records': [],
                    'count': 0
                })

        return all_records

    def generate_summary(data):
        lines = []
        lines.append("📋 每日JIT漏单分析")
        lines.append(f"📅 {datetime.now().strftime('%m月%d日 %H:%M')}")
        lines.append("")

        total_shengdan = sum(d['count'] for d in data)
        file_count = sum(1 for d in data if d['count'] > 0)

        if file_count == 0 or total_shengdan == 0:
            lines.append("✅ 今日无漏单，一切正常！")
            return '\n'.join(lines)

        all_records = []
        for d in data:
            all_records.extend(d['records'])

        no_stock = [r for r in all_records if r.get('_type') == '没拿到货']
        quality = [r for r in all_records if r.get('_type') == '质量换货']
        unmarked = [r for r in all_records if r.get('_type') == '未标记']

        lines.append(f"🔴 今日漏单：{total_shengdan} 条")
        lines.append(f"  🟡 没拿到货：{len(no_stock)} 条")
        if quality:
            lines.append(f"  🔵 质量换货：{len(quality)} 条")

        lines.append("")

        if no_stock:
            kuaihao_counter = Counter()
            kuaihao_shop = defaultdict(set)
            for r in no_stock:
                kh = str(r.get('款号', '未知'))
                shop = str(r.get('店铺名称', '未知'))
                kuaihao_counter[kh] += 1
                kuaihao_shop[kh].add(shop)

            lines.append(f"🟡 没拿到货 - 需追工厂：")
            for kh, cnt in kuaihao_counter.most_common(8):
                shops = '/'.join([cn_name(s) for s in kuaihao_shop[kh]])
                lines.append(f"  🟡 {kh} ×{cnt}次（{shops}）")

            if not kuaihao_counter:
                lines.append(f"  无")
            lines.append("")

        if quality:
            qa_counter = Counter()
            qa_shop = defaultdict(set)
            for r in quality:
                kh = str(r.get('款号', '未知'))
                shop = str(r.get('店铺名称', '未知'))
                qa_counter[kh] += 1
                qa_shop[kh].add(shop)

            lines.append(f"🔵 质量换货：")
            for kh, cnt in qa_counter.most_common(8):
                shops = '/'.join([cn_name(s) for s in qa_shop[kh]])
                lines.append(f"  🔵 {kh} ×{cnt}次（{shops}）")
            lines.append("")

        lines.append("💡 建议：立即联系对应工厂确认备货")
        lines.append("详细报告：漏单报告_" + today + ".txt")

        return '\n'.join(lines)

    def generate_full_report(data):
        lines = []
        lines.append("=" * 65)
        lines.append(f"  📋 每日JIT漏单分析报告")
        lines.append(f"  报告时间: {datetime.now().strftime('%Y年%m月%d日 %H:%M')}")
        lines.append("=" * 65)
        lines.append("")

        total_shengdan = sum(d['count'] for d in data)
        file_count = sum(1 for d in data if d['count'] > 0)

        lines.append(f"📊 今日概览")
        lines.append(f"{'─'*55}")
        lines.append(f"  共扫描 {len(data)} 个文件")

        if file_count == 0 or total_shengdan == 0:
            lines.append(f"  ✅ 今日无漏单！")
            return '\n'.join(lines)

        lines.append(f"  今日漏单总数: {total_shengdan} 条")
        lines.append("")

        all_records = []
        for d in data:
            all_records.extend(d['records'])

        kuaihao_counter = Counter()
        kuaihao_shop = defaultdict(set)
        shop_counter = Counter()
        kuaihao_shop_counter = defaultdict(set)

        for r in all_records:
            kh = str(r.get('款号', '未知'))
            shop = str(r.get('店铺名称', '未知'))
            kuaihao_counter[kh] += 1
            kuaihao_shop[kh].add(shop)
            shop_counter[shop] += 1
            kuaihao_shop_counter[shop].add(kh)

        lines.append(f"🔴 今日漏单款号排名")
        lines.append(f"{'─'*55}")
        for i, (kh, cnt) in enumerate(kuaihao_counter.most_common(20), 1):
            shops = '/'.join([cn_name(s) for s in kuaihao_shop[kh]])
            lines.append(f"  {i:>2}. {kh:<28} ×{cnt}次（{shops}）")
        lines.append("")

        lines.append(f"🟠 按店铺分布")
        lines.append(f"{'─'*55}")
        for i, (shop, cnt) in enumerate(shop_counter.most_common(), 1):
            kh_count = len(kuaihao_shop_counter[shop])
            lines.append(f"  {i:>2}. {cn_name(shop):<12} 漏单{cnt}条 涉及{kh_count}个款号")
        lines.append("")

        lines.append(f"⚠️ 需重点关注（≥2次漏单）")
        lines.append(f"{'─'*55}")
        repeating = [(kh, cnt, kuaihao_shop[kh]) for kh, cnt in kuaihao_counter.most_common() if cnt >= 2]
        if repeating:
            for kh, cnt, shops in repeating:
                shop_str = '/'.join([cn_name(s) for s in shops])
                lines.append(f"  🔴 {kh} — {cnt}次，涉及{shop_str}")
        else:
            lines.append(f"  无 ✅")
        lines.append("")

        lines.append(f"📅 文件明细")
        lines.append(f"{'─'*55}")
        for d in data:
            if d['count'] > 0:
                lines.append(f"  📄 {d['file']}: {d['count']} 条")
            elif 'error' in d:
                lines.append(f"  ❌ {d['file']}: {d['error']}")
        lines.append("")
        lines.append(f"{'─'*55}")
        lines.append(f"  💡 立即联系对应工厂确认上述款号备货")
        lines.append(f"  💡 连续漏单款号建议启动备选供应商预案")
        lines.append(f"{'─'*55}")
        lines.append("")
        lines.append(f"报告结束 — {datetime.now().strftime('%Y-%m-%d %H:%M')}")

        return '\n'.join(lines)

    def send_to_feishu(summary):
        if not webhook:
            print("⚠️ 未配置飞书Webhook，跳过发送")
            return
        try:
            if len(summary) > 1500:
                summary = summary[:1450] + "\n📄 完整报告见漏单报告_" + today + ".txt"

            payload = json.dumps({
                "msg_type": "text",
                "content": {
                    "text": summary
                }
            }).encode('utf-8')

            req = urllib.request.Request(
                webhook,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            resp = urllib.request.urlopen(req, timeout=15)
            result = json.loads(resp.read())

            if result.get("StatusCode") == 0 or result.get("code") == 0:
                print("✅ 已发送到飞书")
            else:
                print(f"❌ 飞书发送失败: {result}")
        except Exception as e:
            print(f"❌ 飞书发送异常: {e}")

    # === 主流程 ===
    print(f"📁 扫描目录: {shengdan_dir}")
    data = read_shengdan_files()

    full_report = generate_full_report(data)
    with open(report_file, 'w', encoding='utf-8') as f:
        f.write(full_report)

    latest_file = os.path.join(report_dir, "漏单报告_最新.txt")
    with open(latest_file, 'w', encoding='utf-8') as f:
        f.write(full_report)

    summary = generate_summary(data)
    print(summary)

    if not args.no_send:
        send_to_feishu(summary)
    else:
        print("🔕 --no-send 已设置，跳过飞书发送")

    print(f"\n📁 完整报告: {report_file}")


if __name__ == '__main__':
    main()
