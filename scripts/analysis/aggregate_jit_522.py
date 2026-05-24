import zipfile
import xml.etree.ElementTree as ET
import os
import sys
import re
from collections import defaultdict

sys.stdout.reconfigure(encoding='utf-8')

# 1. Configuration
DATA_DIR = r'E:\temu店铺数据\每日JIT销售数据'
OUTPUT_FILE = r'E:\temu店铺数据\JIT销售分析汇总_522.md'

ROUTING = {
    '芯隆一店': '詹嘉豪组', '芯隆二店': '詹嘉豪组', '翊萱': '詹嘉豪组',
    '彦朵': '詹嘉豪组', '安瑜': '詹嘉豪组', '凯途': '詹嘉豪组',
    '煌威': '杨青青组', '温州煌耀': '杨青青组', '涵灏': '杨青青组', '践邺': '杨青青组',
    '浩泽': '徐莲莲组', '曜泽': '徐莲莲组', '一元': '徐莲莲组',
    '宸源': '徐莲莲组', '温州煌熠': '徐莲莲组', '广汇': '徐莲莲组',
    '隆济': '张小勇组', '云顶': '张小勇组', '星瑜': '张小勇组',
    '隆壹': '张玉组', '芭诗': '张玉组', '怡隆': '张玉组',
    '骏驰': '张玉组', '靖宸': '张玉组', '蓝弧': '张玉组'
}

STORE_NAME_MAP = {
    'Yaoyenvxie': '曜泽',
    'bashinvxie': '芭诗',
    'xinlongtong': '芯隆一店',
    'yilongnvxie': '怡隆',
    'yiyuanshangmao': '一元',
    'jingchengnvxie': '靖宸',
    'yundingmaoyi': '云顶',
    'Kaitunvxie': '凯途',
    'Anyunvxie': '安瑜',
    'Yanduo': '彦朵',
    'yixuashisxuan': '翊萱',
    'Xinlong Trading Co Ltd': '芯隆二店',
    'Haozenvxie': '浩泽',
    'Jianyenvxie': '践邺',
    'longyinvxie': '隆壹',
    'longjimaoyi': '隆济',
    'xinlong': '芯隆一店',
    '煌威': '煌威',
    '温州煌耀': '温州煌耀',
    '涵灏': '涵灏',
    '践邺': '践邺',
    '浩泽': '浩泽',
    '曜泽': '曜泽',
    '一元': '一元',
    '宸源': '宸源',
    '温州煌熠': '温州煌熠',
    '广汇': '广汇',
    '隆济': '隆济',
    '云顶': '云顶',
    '星瑜': '星瑜',
    '隆壹': '隆壹',
    '芭诗': '芭诗',
    '怡隆': '怡隆',
    '骏驰': '骏驰',
    '靖宸': '靖宸',
    '蓝弧': '蓝弧',
    '安瑜': '安瑜',
    '凯途': '凯途',
}

NS = {'ns': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}

def get_shared_strings(z):
    try:
        shared_xml = z.read('xl/sharedStrings.xml')
        root = ET.fromstring(shared_xml)
        return [''.join(t.text for t in si.findall('.//ns:t', NS)) for si in root.findall('ns:si', NS)]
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
                # Identify column indices
                for idx, col_name in enumerate(cells):
                    header[col_name] = idx
                continue
            
            # Extract data using header indices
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

# 2. Process Files
all_orders = {} # Use order_id as key for deduplication
daily_stats = defaultdict(lambda: {'orders': 0, 'qty': 0})

files = [f for f in os.listdir(DATA_DIR) if f.endswith('.xlsx')]
for filename in files:
    # Extract date: e.g. 2026.5.21
    match = re.search(r'(\d{4}[.·]\d{1,2}[.·]\d{1,2})', filename)
    if not match: continue
    date_str = match.group(1).replace('·', '.')
    
    filepath = os.path.join(DATA_DIR, filename)
    file_orders = parse_xlsx(filepath)
    
    for o in file_orders:
        oid = o['order_id']
        if oid not in all_orders:
            all_orders[oid] = o
            all_orders[oid]['date'] = date_str
            
# 3. Aggregate
store_stats = defaultdict(lambda: {'orders': 0, 'qty': 0})
group_stats = defaultdict(lambda: {'orders': 0, 'qty': 0})
date_stats = defaultdict(lambda: {'orders': 0, 'qty': 0})
style_stats = defaultdict(int)

for oid, o in all_orders.items():
    raw_store = o['store']
    clean_store = STORE_NAME_MAP.get(raw_store, raw_store)
    group = ROUTING.get(clean_store, '其他')
    
    qty = o['qty']
    date = o['date']
    
    store_stats[clean_store]['orders'] += 1
    store_stats[clean_store]['qty'] += qty
    
    group_stats[group]['orders'] += 1
    group_stats[group]['qty'] += qty
    
    date_stats[date]['orders'] += 1
    date_stats[date]['qty'] += qty
    
    style_stats[o['style']] += qty

# 4. Generate Report
report = []
report.append(f"# JIT 销售数据分析汇总报告 (5.16 - 5.22)")
report.append(f"\n**分析日期**: 2026年5月22日 | **数据范围**: {min(date_stats.keys())} 至 {max(date_stats.keys())}")
report.append(f"\n> 注：以下数据基于 JIT 订单快照统计，可能仅包含部分销售渠道。")

report.append("\n## 一、每日销售趋势")
report.append("| 日期 | 订单量 | 商品数量 |")
report.append("|------|--------|----------|")
for d in sorted(date_stats.keys()):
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
    group = ROUTING.get(st, '其他')
    report.append(f"| {i+1} | {st} | {group} | {s['orders']} | {s['qty']} |")

report.append("\n## 四、热销款号 (TOP 10)")
report.append("| 排名 | 款号 | 销量 (双) |")
report.append("|------|------|-----------|")
sorted_styles = sorted(style_stats.items(), key=lambda x: x[1], reverse=True)
for i, (sty, q) in enumerate(sorted_styles[:10]):
    report.append(f"| {i+1} | {sty} | {q} |")

with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
    f.write('\n'.join(report))

print(f"Report generated: {OUTPUT_FILE}")
print(f"Total Unique Orders: {len(all_orders)}")
print(f"Total Quantity: {total_qty}")
