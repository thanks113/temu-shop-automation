import zipfile
import xml.etree.ElementTree as ET
import os
import sys
import re

sys.stdout.reconfigure(encoding='utf-8')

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
NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'

def parse_xlsx_sales(filepath):
    """Parse xlsx and return (total_today, total_7d, total_30d, sku_count)"""
    with zipfile.ZipFile(filepath) as z:
        # Read shared strings
        shared_xml = z.read('xl/sharedStrings.xml').decode('utf-8')
        ss_root = ET.fromstring(shared_xml)
        strings = []
        for si in ss_root:
            t_els = si.findall('.//{%s}t' % NS)
            text = ''.join(t.text or '' for t in t_els)
            strings.append(text)

        # Parse sheet1
        sheet_xml = z.read('xl/worksheets/sheet1.xml').decode('utf-8')
        s_root = ET.fromstring(sheet_xml)
        rows = s_root.findall('.//{%s}row' % NS)

        total_today = 0
        total_7d = 0
        total_30d = 0
        sku_count = 0
        header_found = False

        for r in rows:
            cells = r.findall('{%s}c' % NS)
            vals = {}
            for c in cells:
                ref = c.get('r')
                col = re.match(r'([A-Z]+)', ref).group(1)
                v_el = c.find('{%s}v' % NS)
                t = c.get('t', '')
                if v_el is not None:
                    v = v_el.text
                    if t == 's' and v:
                        idx = int(v)
                        if idx < len(strings):
                            v = strings[idx]
                    vals[col] = v

            # Check if header row
            col_a = vals.get('A', '')
            col_b = vals.get('B', '')

            # Skip header
            if '商品信息' in str(col_a) or 'SKU信息' in str(col_b):
                header_found = True
                continue

            if not header_found:
                continue

            # Skip total/合计 rows
            if '合计' in str(col_b) or '合计' in str(col_a):
                continue

            # Get numeric values
            try:
                today = int(float(vals.get('C', '0') or 0))
            except:
                today = 0
            try:
                d7 = int(float(vals.get('D', '0') or 0))
            except:
                d7 = 0
            try:
                d30 = int(float(vals.get('E', '0') or 0))
            except:
                d30 = 0

            total_today += today
            total_7d += d7
            total_30d += d30
            sku_count += 1

    return total_today, total_7d, total_30d, sku_count


def main():
    base_dir = r'E:\temu店铺数据'
    folders = {f: os.path.join(base_dir, f) for f in os.listdir(base_dir)
               if os.path.isdir(os.path.join(base_dir, f))}

    results = []
    missing = []
    grand_today = 0
    grand_7d = 0
    grand_30d = 0
    grand_sku = 0

    for store, group in ROUTING.items():
        target = next((f for f in folders if store in f), None)
        if not target:
            missing.append(f'{store}(无目录)')
            continue

        folder_path = folders[target]
        date_files = [f for f in os.listdir(folder_path)
                      if '2026-05-16' in f and f.endswith('.xlsx') and not f.startswith('~$')]

        if not date_files:
            results.append({'store': store, 'group': group, 'today': 0, 'd7': 0, 'd30': 0, 'sku': 0, 'error': '无文件'})
            continue

        filepath = os.path.join(folder_path, date_files[0])
        try:
            today, d7, d30, sku = parse_xlsx_sales(filepath)
            results.append({'store': store, 'group': group, 'today': today, 'd7': d7, 'd30': d30, 'sku': sku})
            grand_today += today
            grand_7d += d7
            grand_30d += d30
            grand_sku += sku
        except Exception as e:
            results.append({'store': store, 'group': group, 'today': 0, 'd7': 0, 'd30': 0, 'sku': 0, 'error': str(e)[:60]})

    # Print results
    print('=' * 80)
    print('25家店铺 5月16日 销售数据分析报告')
    print('=' * 80)
    print()

    # Group summary
    groups = {}
    for r in results:
        g = r['group']
        if g not in groups:
            groups[g] = {'today': 0, 'd7': 0, 'd30': 0, 'sku': 0, 'stores': 0}
        groups[g]['today'] += r['today']
        groups[g]['d7'] += r['d7']
        groups[g]['d30'] += r['d30']
        groups[g]['sku'] += r['sku']
        groups[g]['stores'] += 1

    print('【按组别汇总】')
    print(f"{'组别':<12} {'店铺数':>6} {'SKU数':>6} {'今日销量':>8} {'近7日均':>10} {'近30日均':>10} {'占总比':>8}")
    print('-' * 70)
    for g in ['詹嘉豪组', '杨青青组', '徐莲莲组', '张小勇组', '张玉组']:
        if g in groups:
            d = groups[g]
            pct = d['today'] / grand_today * 100 if grand_today else 0
            avg7 = d['d7'] / 7
            avg30 = d['d30'] / 30
            print(f'{g:<12} {d["stores"]:>6} {d["sku"]:>6} {d["today"]:>8} {avg7:>10.1f} {avg30:>10.1f} {pct:>7.1f}%')

    print('-' * 70)
    avg7_all = grand_7d / 7
    avg30_all = grand_30d / 30
    print(f'{"总计":<12} {len(results):>6} {grand_sku:>6} {grand_today:>8} {avg7_all:>10.1f} {avg30_all:>10.1f} {"100.0%":>8}')
    print()
    print(f'整体近7日均销: {avg7_all:.1f} | 近30日均销: {avg30_all:.1f}')
    print()

    # Store detail
    print('【各店铺明细】')
    print(f"{'店铺':<10} {'组别':<10} {'SKU数':>6} {'今日':>6} {'近7天':>7} {'7日均':>8} {'排名':>5}")
    print('-' * 65)
    sorted_results = sorted(results, key=lambda x: x['today'], reverse=True)
    for i, r in enumerate(sorted_results):
        marker = '⚠' if r.get('error') else ''
        avg7 = r['d7'] / 7
        print(f'{r["store"]:<10} {r["group"]:<10} {r["sku"]:>6} {r["today"]:>6} {r["d7"]:>7} {avg7:>8.1f} {i+1:>5} {marker}')

    if missing:
        print()
        print(f'缺失店铺: {", ".join(missing)}')

    # Top/Bottom analysis
    print()
    print('=' * 80)
    print('【关键洞察】')
    print(f'TOP1 店铺: {sorted_results[0]["store"]} = {sorted_results[0]["today"]} 单')
    bottom_stores = [r for r in sorted_results if r['today'] == 0 and not r.get('error')]
    zero_sale = [r for r in sorted_results if r['today'] == 0]
    if zero_sale:
        print(f'零销店铺: {len(zero_sale)}家 - {", ".join([r["store"] for r in zero_sale])}')

    # Group ranking
    print()
    print('组别销量排名:')
    sorted_groups = sorted(groups.items(), key=lambda x: x[1]['today'], reverse=True)
    for i, (g, d) in enumerate(sorted_groups):
        print(f'  {i+1}. {g}: {d["today"]}单 ({d["today"]/grand_today*100:.1f}%)')

    # Average per store
    print(f'\n店均销量: {grand_today/len(results):.1f}单')
    above_avg = len([r for r in results if r['today'] > grand_today/len(results)])
    print(f'高于均值店铺: {above_avg}/{len(results)}家')


if __name__ == '__main__':
    main()
