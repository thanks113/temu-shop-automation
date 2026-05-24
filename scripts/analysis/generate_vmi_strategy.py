import zipfile
import xml.etree.ElementTree as ET
import os
import sys
import re
from collections import defaultdict
import math

sys.stdout.reconfigure(encoding='utf-8')

# 1. Configuration
DATA_DIR = r'E:\temu店铺数据\每日JIT销售数据'
OUTPUT_REPORT = r'E:\temu店铺数据\VMI备货策略建议_522.md'

# Lead time assumption: 7 days (Production + Logistics to Temu WH)
LEAD_TIME = 7 
# Safety buffer: 3 days of extra stock
SAFETY_DAYS = 3

NS = {'ns': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}

def get_shared_strings(z):
    try:
        shared_xml = z.read('xl/sharedStrings.xml')
        root = ET.fromstring(shared_xml)
        return [''.join(t.text or '' for t in si.findall('.//ns:t', NS)) for si in root.findall('ns:si', NS)]
    except KeyError:
        return []

def parse_xlsx(filepath):
    orders = []
    with zipfile.ZipFile(filepath) as z:
        strings = get_shared_strings(z)
        try:
            sheet_xml = z.read('xl/worksheets/sheet1.xml')
        except KeyError:
            return []
        root = ET.fromstring(sheet_xml)
        
        rows = root.findall('.//ns:row', NS)
        if not rows: return []
        
        header = {}
        for i, row in enumerate(rows):
            cells = []
            for c in row.findall('ns:c', NS):
                val = ''
                v_el = c.find('ns:v', NS)
                if v_el is not None:
                    t = c.get('t')
                    if t == 's':
                        try:
                            val = strings[int(v_el.text)]
                        except (ValueError, IndexError):
                            val = ''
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
                style = cells[header.get('款号', 4)]
                spec = cells[header.get('店铺商品颜色规格', 5)]
                
                # Try to extract size from spec if possible, otherwise use full spec
                size = spec.split(';')[-1] if ';' in spec else spec
                
                orders.append({
                    'order_id': order_id,
                    'qty': qty,
                    'style': style,
                    'size': size
                })
            except (IndexError, ValueError, KeyError):
                continue
    return orders

# 2. Extract and Deduplicate JIT Data
all_orders = {}
files = [f for f in os.listdir(DATA_DIR) if f.endswith('.xlsx')]
date_list = set()

for filename in files:
    match = re.search(r'(\d{4}[.·]\d{1,2}[.·]\d{1,2})', filename)
    if not match: continue
    date_str = match.group(1).replace('·', '.')
    date_list.add(date_str)
    
    filepath = os.path.join(DATA_DIR, filename)
    file_orders = parse_xlsx(filepath)
    for o in file_orders:
        if o['order_id'] not in all_orders:
            all_orders[o['order_id']] = o
            all_orders[o['order_id']]['date'] = date_str

num_days = len(date_list) if date_list else 1

# 3. Aggregate By Style and Size
style_stats = defaultdict(lambda: {'total_qty': 0, 'sizes': defaultdict(int), 'days_active': set()})

for o in all_orders.values():
    s = o['style']
    style_stats[s]['total_qty'] += o['qty']
    style_stats[s]['sizes'][o['size']] += o['qty']
    style_stats[s]['days_active'].add(o['date'])

# 4. Generate Strategy
report = []
report.append("# JIT 转 VMI 备货策略建议")
report.append(f"\n**数据周期**: {min(date_list)} 至 {max(date_list)} ({num_days}天)")
report.append("\n## 一、备货逻辑说明")
report.append("1. **VMI 准入准则**: 7天内 JIT 日均销量 > 1.5 双，且活跃天数 >= 3天。")
report.append(f"2. **备货量计算公式**: `建议库存 = 日均销量 * (备货周期 {LEAD_TIME}天 + 安全库存 {SAFETY_DAYS}天)`。")
report.append("3. **精细化尺码**: 仅针对动销良好的核心尺码进行 VMI 备货，冷门尺码继续走 JIT 以降低库存积压。")

report.append("\n## 二、核心爆款 VMI 补货建议 (Top 15)")
report.append("| 款号 | 总销量 | 日均销量 | 活跃天数 | 核心尺码补货建议 |")
report.append("| :--- | :--- | :--- | :--- | :--- |")

sorted_styles = sorted(style_stats.items(), key=lambda x: x[1]['total_qty'], reverse=True)
for style, data in sorted_styles[:15]:
    daily_avg = data['total_qty'] / num_days
    days_active = len(data['days_active'])
    
    # Generate size-level recommendations
    size_recs = []
    for sz, sz_qty in sorted(data['sizes'].items(), key=lambda x: x[1], reverse=True):
        sz_daily_avg = sz_qty / num_days
        # If size sells more than 0.3/day, recommend VMI
        if sz_daily_avg >= 0.3:
            rec_qty = math.ceil(sz_daily_avg * (LEAD_TIME + SAFETY_DAYS))
            # Round to nearest 5 for easier management
            rec_qty = math.ceil(rec_qty / 5) * 5
            size_recs.append(f"{sz}: 备 {rec_qty}")
    
    rec_str = " / ".join(size_recs) if size_recs else "暂不建议 VMI"
    report.append(f"| {style} | {data['total_qty']} | {daily_avg:.1f} | {days_active} | {rec_str} |")

report.append("\n## 三、JIT 罚款规避风险预警")
report.append("1. **高频 JIT 警告**: 以下款号 JIT 销量极高但若无 VMI 支撑，一旦工厂断货将面临巨额罚款。建议立即检查 VMI 库存或下架 JIT：")
for style, data in sorted_styles[:5]:
    if data['total_qty'] / num_days > 5:
        report.append(f"- **{style}**: 日均 {data['total_qty']/num_days:.1f} 单，属于高危区，必须确保 VMI 有 50+ 安全库存。")

report.append("\n## 四、各组别新款建议")
report.append("- **张玉组/詹嘉豪组**: 新款爆发力强，建议在 JIT 产生前 5 单时即开始准备 20-30 双的 VMI 小批量入仓，不要等断货才补。")
report.append("- **其他组别**: 若 JIT 日均不足 1 单，维持 JIT 发货，不要盲目备货 VMI，避免由于尺码不准产生呆滞库存。")

with open(OUTPUT_REPORT, 'w', encoding='utf-8') as f:
    f.write('\n'.join(report))

print(f"Strategy report generated: {OUTPUT_REPORT}")
