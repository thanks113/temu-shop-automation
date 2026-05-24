#!/home/hermes/.local/bin/uv run
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "openpyxl",
# ]
# ///
"""
每日JIT剩单分析报告 — 早上8点自动执行
分析 E:\temu店铺数据\每日JIT剩单 文件夹里的漏单情况
"""

import openpyxl
import os
import glob
from datetime import datetime, timezone, timedelta
from collections import Counter, defaultdict

# ============================================================
# 配置
# ============================================================
SHENGDAN_DIR = "/mnt/e/temu店铺数据/每日JIT剩单"
REPORT_DIR = "/home/hermes/temu-automation/daily-reports"
REPORT_FILE = os.path.join(REPORT_DIR, f"漏单报告_{datetime.now().strftime('%Y%m%d')}.txt")

# 中英文店铺名映射（如果已知）
SHOP_NAMES_CN = {
    'yilongnvxie': '怡隆女鞋',
    'longyinvxie': '隆壹女鞋',
    'longjimaoyi': '隆济贸易',
    'bashinvxie': '芭诗女鞋',
    'yixuashisxuan': '翊萱',
    'yundingmaoyi': '云顶贸易',
    'yiyuanshangmao': '一元商贸',
    'huangyaonvxie': '曜泽女鞋',
    'hanyingnvxie': '涵灏女鞋',
    'Xingyunvxie': '星瑜女鞋',
    'Yaoyenvxie': '曜泽女鞋',
    'jingcheng': '靖宸',
    'Huangweinvxie': '煌威女鞋',
    'Haozenvxie': '浩泽女鞋',
    'xinlongtong': '芯隆一店',
    'huangyanvxie': '煌熠女鞋',
    'anyunvxie': '安瑜女鞋',
}

# ============================================================
# 读取数据
# ============================================================
def read_shengdan_files():
    """读取剩单文件夹所有xlsx文件"""
    all_records = []
    files = sorted(glob.glob(os.path.join(SHENGDAN_DIR, "*.xlsx")))
    
    for f in files:
        try:
            wb = openpyxl.load_workbook(f, read_only=True)
            ws = wb.active
            headers = [cell.value for cell in ws[1]]
            
            records = []
            for row in ws.iter_rows(min_row=2, values_only=True):
                record = dict(zip(headers, row))
                if record.get('款号') is not None:  # Skip empty rows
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

def cn_name(name):
    """店铺名中文化"""
    return SHOP_NAMES_CN.get(str(name), str(name))

# ============================================================
# 分析逻辑
# ============================================================
def analyze(data):
    """分析漏单数据，返回报告文本"""
    lines = []
    lines.append("=" * 65)
    lines.append(f"  📋 每日JIT漏单分析报告")
    lines.append(f"  报告时间: {datetime.now().strftime('%Y年%m月%d日 %H:%M')}")
    lines.append("=" * 65)
    lines.append("")
    
    # 汇总
    total_shengdan = sum(d['count'] for d in data)
    file_count = sum(1 for d in data if d['count'] > 0)
    
    lines.append(f"📊 今日概览")
    lines.append(f"{'─'*55}")
    lines.append(f"  共扫描 {len(data)} 个文件")
    if file_count > 0:
        lines.append(f"  今日漏单总数: {total_shengdan} 条")
        lines.append(f"")
        
        # 合并所有记录
        all_records = []
        for d in data:
            all_records.extend(d['records'])
        
        # 按款号统计
        kuaihao_counter = Counter()
        kuaihao_detail = defaultdict(list)
        shop_counter = Counter()
        kuaihao_shop = defaultdict(set)
        
        for r in all_records:
            kh = str(r.get('款号', '未知'))
            shop = str(r.get('店铺名称', '未知'))
            color = str(r.get('店铺商品颜色规格', '未知'))
            warehouse = str(r.get('收货仓', '未知'))
            
            kuaihao_counter[kh] += 1
            kuaihao_detail[kh].append(r)
            shop_counter[shop] += 1
            kuaihao_shop[kh].add(shop)
        
        # ---- 漏单按款号排名 ----
        lines.append(f"🔴 今日漏单款号排名")
        lines.append(f"{'─'*55}")
        lines.append(f"{'排名':>4} {'款号':<28} {'漏单数':>6} {'涉及店铺':>8}")
        lines.append(f"{'─'*55}")
        
        for i, (kh, cnt) in enumerate(kuaihao_counter.most_common(20), 1):
            shops = ', '.join([cn_name(s) for s in kuaihao_shop[kh]])
            lines.append(f"{i:>4} {kh:<28} {cnt:>6} {shops:>8}")
        
        lines.append("")
        
        # ---- 漏单按店铺排名 ----
        lines.append(f"🟠 按店铺分布")
        lines.append(f"{'─'*55}")
        lines.append(f"{'排名':>4} {'店铺':<18} {'漏单数':>6} {'问题款号数':>10}")
        lines.append(f"{'─'*55}")
        
        # Count unique problematic SKUs per shop
        shop_kuaihao = defaultdict(set)
        for r in all_records:
            shop = str(r.get('店铺名称', '未知'))
            kh = str(r.get('款号', '未知'))
            shop_kuaihao[shop].add(kh)
        
        for i, (shop, cnt) in enumerate(shop_counter.most_common(), 1):
            kh_count = len(shop_kuaihao[shop])
            lines.append(f"{i:>4} {cn_name(shop):<18} {cnt:>6} {kh_count:>10}")
        
        lines.append("")
        
        # ---- 严重标注 ----
        lines.append(f"⚠️ 需重点关注")
        lines.append(f"{'─'*55}")
        
        # 漏单≥2次的款号标红
        repeating = [(kh, cnt, kuaihao_shop[kh]) for kh, cnt in kuaihao_counter.most_common() if cnt >= 2]
        if repeating:
            lines.append(f"  以下款号出现≥2次漏单，建议立即追工厂：")
            for kh, cnt, shops in repeating:
                shop_str = '、'.join([cn_name(s) for s in shops])
                lines.append(f"    🔴 {kh} — {cnt}次漏单，涉及{shop_str}")
        else:
            lines.append(f"  无连续漏单款号 ✅")
        
        lines.append("")
        
        # ---- 日期标注 ----
        lines.append(f"📅 文件明细")
        lines.append(f"{'─'*55}")
        for d in data:
            if d['count'] > 0:
                lines.append(f"  📄 {d['file']}: {d['count']} 条漏单")
            elif 'error' in d:
                lines.append(f"  ❌ {d['file']}: 读取失败 - {d['error']}")
        
        lines.append("")
        lines.append(f"{'─'*55}")
        if total_shengdan == 0:
            lines.append(f"  ✅ 今日无漏单！")
        else:
            lines.append(f"  💡 建议：立即联系对应工厂确认上述款号备货")
            lines.append(f"  💡 连续漏单款号建议启动备选供应商预案")
        lines.append(f"{'─'*55}")
    
    else:
        lines.append(f"  ✅ 今日无漏单文件或所有文件为空")
        lines.append("")
    
    lines.append("")
    lines.append(f"报告结束 — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    
    return '\n'.join(lines)

# ============================================================
# 主函数
# ============================================================
def main():
    os.makedirs(REPORT_DIR, exist_ok=True)
    
    # 读取数据
    data = read_shengdan_files()
    
    # 生成报告
    report = analyze(data)
    
    # 写入文件
    with open(REPORT_FILE, 'w', encoding='utf-8') as f:
        f.write(report)
    
    print(report)
    print(f"\n报告已保存: {REPORT_FILE}")
    
    # 也保存一份到固定名称（方便覆盖查看）
    latest_file = os.path.join(REPORT_DIR, "漏单报告_最新.txt")
    with open(latest_file, 'w', encoding='utf-8') as f:
        f.write(report)

if __name__ == '__main__':
    main()
