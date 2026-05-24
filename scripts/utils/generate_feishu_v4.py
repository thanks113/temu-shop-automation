# -*- coding: utf-8 -*-
"""V4: Full 5-section report with cross-day comparison (5-14, 5-15, 5-16)."""
import zipfile, xml.etree.ElementTree as ET, os, sys, re, json
from collections import defaultdict

sys.stdout.reconfigure(encoding='utf-8')
NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'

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


def _load_strings_and_sheets(z, sheet_names):
    """Load shared strings and parse specified sheets. Returns {sheet_name: row_data}."""
    shared_xml = z.read('xl/sharedStrings.xml').decode('utf-8')
    ss_root = ET.fromstring(shared_xml)
    strings = []
    for si in ss_root:
        t_els = si.findall('.//{%s}t' % NS)
        strings.append(''.join(t.text or '' for t in t_els))

    rels_xml = z.read('xl/_rels/workbook.xml.rels').decode('utf-8')
    rels_root = ET.fromstring(rels_xml)
    rid_to_file = {rel.get('Id'): rel.get('Target') for rel in rels_root}

    wb_xml = z.read('xl/workbook.xml').decode('utf-8')
    wb_root = ET.fromstring(wb_xml)
    sheet_rids = {}
    for sheet in wb_root.findall('.//{%s}sheet' % NS):
        sheet_rids[sheet.get('name')] = sheet.get('{%s}id' % R_NS)

    results = {}
    for sname in sheet_names:
        if sname in sheet_rids and sheet_rids[sname] in rid_to_file:
            target = rid_to_file[sheet_rids[sname]]
            sheet_xml = z.read('xl/' + target).decode('utf-8')
            s_root = ET.fromstring(sheet_xml)
            rows_data = []
            for r in s_root.findall('.//{%s}row' % NS):
                cells = r.findall('{%s}c' % NS)
                row_vals = {}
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
                        row_vals[col] = v
                if row_vals:
                    rows_data.append(row_vals)
            results[sname] = rows_data
    return results


def parse_quality_board(quality_rows):
    """Parse 商品品质看板: returns (store_rate, list of SPU dicts)."""
    store_rate = 'N/A'
    spus = []
    for row in quality_rows:
        a = str(row.get('A', ''))
        b = str(row.get('B', ''))
        # Row 1: store-level
        if '品质售后率' in a and not store_rate or ('品质售后率' in a and '近90天' in a):
            try:
                store_rate = f"{float(b) * 100:.2f}%"
            except:
                store_rate = b
            continue
        # Skip header
        if '商品信息' in a or '品质分' in a:
            continue
        # SPU row
        spu_match = re.search(r'SPU[：:\s]*(\d+)', a)
        if not spu_match:
            continue
        spu_id = spu_match.group(1)

        # 品质分
        try:
            q_score = float(b)
        except:
            q_score = None

        # 售后问题, 负向评价类型, 建议优化方案
        c_val = str(row.get('C', '-'))
        d_val = str(row.get('D', '-'))
        e_val = str(row.get('E', '-'))
        f_val = str(row.get('F', '-'))
        h_val = str(row.get('H', ''))
        j_val = str(row.get('J', '0'))

        # Parse size rate
        size_big = size_small = 0
        if h_val:
            m_big = re.search(r'偏大[：:\s]*([\d.]+)%', h_val)
            m_small = re.search(r'偏小[：:\s]*([\d.]+)%', h_val)
            if m_big:
                try: size_big = float(m_big.group(1))
                except: pass
            if m_small:
                try: size_small = float(m_small.group(1))
                except: pass

        spus.append({
            'spu': spu_id,
            'score': q_score,
            'after_sale_rate': f_val,
            'issues': c_val if len(c_val) > 5 else '',
            'negative': d_val if len(d_val) > 5 else '',
            'suggestion': e_val if len(e_val) > 5 else '',
            'size_big': size_big,
            'size_small': size_small,
            'reviews': j_val,
        })
    return store_rate, spus


def parse_violations(viol_rows):
    """Parse 违规处理单号: returns list of dicts."""
    viols = []
    for row in viol_rows:
        a = str(row.get('A', ''))
        d = str(row.get('D', ''))
        f = str(row.get('F', ''))
        g = str(row.get('G', ''))
        h = str(row.get('H', ''))
        if a in ('违规描述', '') or not a.strip():
            continue
        if not f or not f.strip() or f == '违规类型':
            continue
        # Extract SPU from column D
        spu_match = re.search(r'SPU\s*ID[：:\s]*(\d+)', d)
        viols.append({
            'desc': a,
            'type': f,
            'detail': g[:120],
            'status': h,
            'spu': spu_match.group(1) if spu_match else '',
            'product_preview': d[:100],
        })
    return viols


def extract_jit_info(product_text):
    """Extract JIT shipping status and countdown from A-column product info text.
    
    JIT status priority (most urgent first):
    - COUNTDOWN: JIT有待发货备货单X天X小时X分后自动关 → 🔴 即将自动关闭
    - 已缺货热销款JIT (no countdown) → 🟠 热销已缺货
    - 已断货JIT → 🔴 已断货
    - 已缺货JIT → 🟠 已缺货
    - 热销款JIT → 🟡 热销注意补货
    - 普通JIT → ✅ 正常备货模式
    """
    if not product_text or 'JIT' not in product_text:
        return None
    
    # Extract SKC code from product text
    skc_match = re.search(r'SKC货号[：:]\s*(\S+)', product_text)
    skc_code = skc_match.group(1) if skc_match else ''
    
    # Check for countdown (most urgent)
    cd_match = re.search(r'JIT有待发货备货单(\d+)天(\d+)小时(\d+)分后自动关JIT', product_text)
    if cd_match:
        return {
            'skc': skc_code,
            'status': 'countdown',
            'label': '🔴 即将自动关闭',
            'days': int(cd_match.group(1)),
            'hours': int(cd_match.group(2)),
            'minutes': int(cd_match.group(3)),
            'countdown_str': f'{cd_match.group(1)}天{cd_match.group(2)}小时{cd_match.group(3)}分',
            'priority': 0,
        }
    
    # Check for 已断货JIT
    if '已断货JIT' in product_text:
        return {
            'skc': skc_code,
            'status': 'discontinued',
            'label': '🔴 已断货',
            'priority': 1,
        }
    
    # Check for 已缺货热销款JIT
    if '已缺货热销款JIT' in product_text:
        return {
            'skc': skc_code,
            'status': 'hot_oos',
            'label': '🟠 热销已缺货',
            'priority': 2,
        }
    
    # Check for 已缺货JIT
    if '已缺货JIT' in product_text:
        return {
            'skc': skc_code,
            'status': 'oos',
            'label': '🟠 已缺货',
            'priority': 3,
        }
    
    # Check for 热销款JIT
    if '热销款JIT' in product_text:
        return {
            'skc': skc_code,
            'status': 'hot',
            'label': '🟡 热销注意补货',
            'priority': 4,
        }
    
    # Regular JIT (JIT国内备货 / JIT转备货-待调价)
    if 'JIT' in product_text:
        return {
            'skc': skc_code,
            'status': 'jit_normal',
            'label': '✅ 正常备货中',
            'priority': 5,
        }
    
    return None


def analyze_store(filepath_16, filepath_15, filepath_14):
    """Full analysis with cross-day comparison."""
    result = {
        'total_sku': 0, 'total_stock': 0, 'total_shipped': 0,
        'total_today': 0, 'total_7d': 0, 'total_30d': 0,
        'skcs': {},  # SKC-level aggregation
        'spu_map': {},  # SKC -> SPU
        'quality_rate_16': 'N/A',
        'violations_16': [],
        'sku_alerts': [],
        'stagnant_spus': [],  # SPU-level stagnant
        'quality_low': [],    # 评分<70新增/变化
        'quality_size_warn': [],  # 尺码匹配预警
        'quality_good_suggest': [],  # 评分>70整改意见
        'violations_new': [],  # 新增违规（3日去重）
        'jit_urgent': [],      # JIT countdown items (倒计时)
        'jit_warnings': [],    # JIT out-of-stock / discontinued (无倒计时但紧急)
        'jit_hot': [],         # JIT hot items
    }
    # ---- Load 5-16 full data ----
    with zipfile.ZipFile(filepath_16) as z16:
        sheets_16 = _load_strings_and_sheets(z16, ['销售管理', '商品品质看板', '违规处理单号', '抽检结果明细'])

    # ---- Sales Management ----
    if '销售管理' in sheets_16:
        sales_data = sheets_16['销售管理']
        skcs = {}
        current_product = None
        current_skc_code = None

        for row in sales_data:
            a, b = str(row.get('A', '')), str(row.get('B', ''))
            if '商品信息' in a or 'SKU信息' in b:
                continue
            if '合计' in b:
                continue
            if a and len(a) > 20 and ('SKC' in a or 'SPU' in a) and not a.startswith(' '):
                current_product = a
                skc_match = re.search(r'SKC货号[：:]\s*(\S+)', a)
                current_skc_code = skc_match.group(1) if skc_match else None
            if not current_product:
                continue

            # SKU info
            b_lines = b.strip().split('\n')
            color_size = b_lines[0].strip() if b_lines else ''
            try:
                tv, d7v, d30v, sv, shv = (
                    int(float(row.get('C', '0') or 0)), int(float(row.get('D', '0') or 0)),
                    int(float(row.get('E', '0') or 0)), int(float(row.get('F', '0') or 0)),
                    int(float(row.get('G', '0') or 0)))
            except:
                tv = d7v = d30v = sv = shv = 0

            # SKC-level
            rating_match = re.search(r'(\d+\.?\d*)分', current_product)
            rating = rating_match.group(1) + '分' if rating_match else '暂无评分'
            spu_match = re.search(r'SPU[：:\s]*(\d+)', current_product)
            spu_id = spu_match.group(1) if spu_match else ''

            group_code = current_skc_code or '未知'

            if group_code not in skcs:
                jit = extract_jit_info(current_product)
                skcs[group_code] = {
                    'skc': group_code, 'rating': rating,
                    'after_sale': '',  # Will be filled from quality board
                    'today': 0, 'd7': 0, 'd30': 0, 'stock': 0, 'shipped': 0,
                    'sku_count': 0, 'spu': spu_id,
                    'jit': jit,  # JIT status from A-column text
                }
            skcs[group_code]['today'] += tv
            skcs[group_code]['d7'] += d7v
            skcs[group_code]['d30'] += d30v
            skcs[group_code]['stock'] += sv
            skcs[group_code]['shipped'] += shv
            skcs[group_code]['sku_count'] += 1

            # SKU-level inventory alert
            daily = d7v / 7
            if daily > 1 and sv > 0:
                days = sv / daily
                level = None
                if days <= 3: level = 'red'
                elif days <= 7: level = 'orange'
                elif days <= 15: level = 'yellow'
                if level:
                    result['sku_alerts'].append({
                        'skc': group_code, 'color_size': color_size,
                        'today': tv, 'daily': round(daily, 1),
                        'stock': sv, 'days': round(days, 1), 'level': level,
                        'spu': spu_id
                    })

        result['skcs'] = skcs
        result['total_sku'] = sum(s['sku_count'] for s in skcs.values())
        result['total_today'] = sum(s['today'] for s in skcs.values())
        result['total_7d'] = sum(s['d7'] for s in skcs.values())
        result['total_30d'] = sum(s['d30'] for s in skcs.values())
        result['total_stock'] = sum(s['stock'] for s in skcs.values())
        result['total_shipped'] = sum(s['shipped'] for s in skcs.values())

        # ---- JIT Aggregation ----
        for sc, s in skcs.items():
            jit = s.get('jit')
            if not jit:
                continue
            # Enrich with sales/stock data
            item = {
                'skc': sc,
                'spu': s.get('spu', ''),
                'status': jit['status'],
                'label': jit['label'],
                'today': s['today'],
                'stock': s['stock'],
                'priority': jit.get('priority', 99),
            }
            if jit['status'] == 'countdown':
                item['countdown'] = jit.get('countdown_str', '')
                item['days'] = jit.get('days', 0)
                item['hours'] = jit.get('hours', 0)
            result['jit_urgent' if jit['status'] == 'countdown' else 'jit_warnings' if jit['priority'] <= 3 else 'jit_hot'].append(item)

        # Sort by urgency
        result['jit_urgent'].sort(key=lambda x: (x['days'], x['hours']))
        result['jit_warnings'].sort(key=lambda x: x['priority'])

        # ---- Stagnant: SPU-level, 近30天=0 + 库存>10 ----
        spu_stagnant = defaultdict(lambda: {'d30': 0, 'stock': 0, 'skcs': []})
        for sc, s in skcs.items():
            spu = s.get('spu', '')
            if spu:
                spu_stagnant[spu]['d30'] += s['d30']
                spu_stagnant[spu]['stock'] += s['stock']
                spu_stagnant[spu]['skcs'].append(sc)
        for spu, data in spu_stagnant.items():
            if data['d30'] == 0 and data['stock'] > 10:
                result['stagnant_spus'].append({
                    'spu': spu, 'stock': data['stock'], 'skc_count': len(data['skcs'])
                })

    # ---- Quality board (5-16) ----
    if '商品品质看板' in sheets_16:
        store_rate, spus_16 = parse_quality_board(sheets_16['商品品质看板'])
        result['quality_rate_16'] = store_rate

        # Build SPU -> quality_rate for TOP5 cross-reference
        spu_quality_map = {s['spu']: f"{float(s['after_sale_rate']) * 100:.1f}%"
                           for s in spus_16 if s['after_sale_rate'] not in ('-', '', None)}
        for sc in result['skcs']:
            spu = result['skcs'][sc].get('spu', '')
            if spu in spu_quality_map:
                result['skcs'][sc]['after_sale'] = spu_quality_map[spu]
            else:
                result['skcs'][sc]['after_sale'] = '暂无'

        # ---- 评分<70: need to compare with previous days ----
        # Build SPU score maps for comparison
        spu_score_16 = {s['spu']: s['score'] for s in spus_16 if s['score'] is not None}

        # Load 5-15 quality board
        spu_score_15 = {}
        spu_score_14 = {}
        if filepath_15 and os.path.exists(filepath_15):
            try:
                with zipfile.ZipFile(filepath_15) as z15:
                    sheets_15 = _load_strings_and_sheets(z15, ['商品品质看板'])
                if '商品品质看板' in sheets_15:
                    _, spus_15 = parse_quality_board(sheets_15['商品品质看板'])
                    spu_score_15 = {s['spu']: s['score'] for s in spus_15 if s['score'] is not None}
            except:
                pass
        if filepath_14 and os.path.exists(filepath_14):
            try:
                with zipfile.ZipFile(filepath_14) as z14:
                    sheets_14 = _load_strings_and_sheets(z14, ['商品品质看板'])
                if '商品品质看板' in sheets_14:
                    _, spus_14 = parse_quality_board(sheets_14['商品品质看板'])
                    spu_score_14 = {s['spu']: s['score'] for s in spus_14 if s['score'] is not None}
            except:
                pass

        prev_scores = {**spu_score_14, **spu_score_15}

        for s in spus_16:
            if s['score'] is None:
                continue
            prev = prev_scores.get(s['spu'])
            if s['score'] < 70:
                change = ''
                score_diff = abs(s['score'] - prev) if prev is not None else 999
                if prev is None or score_diff > 100:
                    change = '新增'
                elif s['score'] < prev - 3:
                    change = f'↓{prev - s["score"]:.0f}分'
                elif s['score'] > prev + 3:
                    change = f'↑{s["score"] - prev:.0f}分'
                elif score_diff >= 1:
                    change = f'±{score_diff:.0f}分'
                if change:
                    # Clean text: replace \n with space
                    clean_issues = s['issues'].replace('\n', ' ')[:80]
                    clean_neg = s['negative'].replace('\n', ' ')[:80]
                    result['quality_low'].append({
                        'spu': s['spu'], 'score': s['score'],
                        'change': change,
                        'issues': clean_issues,
                        'negative': clean_neg,
                        'suggestion': s['suggestion'].replace('\n', ' ')[:60],
                    })

        # ---- 尺码匹配预警 ----
        for s in spus_16:
            sizew = []
            if s['size_big'] > 20:
                sizew.append(f'偏大{s["size_big"]:.1f}%')
            if s['size_small'] > 20:
                sizew.append(f'偏小{s["size_small"]:.1f}%')
            if sizew:
                result['quality_size_warn'].append({
                    'spu': s['spu'], 'warnings': '、'.join(sizew),
                    'score': s['score'],
                })

        # ---- 评分>70 整改意见（限有明确建议方案的）----
        for s in spus_16:
            if s['score'] is not None and s['score'] > 70:
                sug = s['suggestion']
                if sug and len(sug) > 5:  # Only if E column has real content
                    result['quality_good_suggest'].append({
                        'spu': s['spu'], 'score': s['score'],
                        'suggestion': sug.replace('\n', ' ')[:80],
                    })

    # ---- Violations (5-16 vs 5-15/5-14) ----
    if '违规处理单号' in sheets_16:
        viols_16 = parse_violations(sheets_16['违规处理单号'])
        result['violations_16'] = viols_16

        # Load previous violations
        prev_viol_spus = set()
        if filepath_15 and os.path.exists(filepath_15):
            try:
                with zipfile.ZipFile(filepath_15) as z15:
                    sheets_15 = _load_strings_and_sheets(z15, ['违规处理单号'])
                if '违规处理单号' in sheets_15:
                    viols_15 = parse_violations(sheets_15['违规处理单号'])
                    prev_viol_spus.update(v['spu'] for v in viols_15 if v['spu'])
                    prev_viol_spus.update(v['desc'] + v['detail'] for v in viols_15)
            except:
                pass
        if filepath_14 and os.path.exists(filepath_14):
            try:
                with zipfile.ZipFile(filepath_14) as z14:
                    sheets_14 = _load_strings_and_sheets(z14, ['违规处理单号'])
                if '违规处理单号' in sheets_14:
                    viols_14 = parse_violations(sheets_14['违规处理单号'])
                    prev_viol_spus.update(v['spu'] for v in viols_14 if v['spu'])
                    prev_viol_spus.update(v['desc'] + v['detail'] for v in viols_14)
            except:
                pass

        for v in viols_16:
            key = v['desc'] + v['detail']
            is_new = True
            if key in prev_viol_spus:
                is_new = False
            elif v['spu'] and v['spu'] in prev_viol_spus:
                is_new = False
            if is_new:
                result['violations_new'].append(v)

    # ---- Inspection results (抽检结果明细) ----
    if '抽检结果明细' in sheets_16:
        inspect_rows = sheets_16['抽检结果明细']
        defects = []
        for row in inspect_rows:
            a = str(row.get('A', ''))
            d = str(row.get('D', ''))
            c = str(row.get('C', ''))
            if '商品信息' in a or 'SKU 信息' in a:
                continue
            if not d or not d.strip():
                continue
            spu_match = re.search(r'SPU\s*ID[：:]\s*(\d+)', a)
            skc_match = re.search(r'SKC\s*ID[：:]\s*(\d+)', a)
            defects.append({
                'spu': spu_match.group(1) if spu_match else '',
                'skc': skc_match.group(1) if skc_match else '',
                'defect': d.strip(),
                'order': c.strip(),
            })
        result['inspection_defects'] = defects
    else:
        result['inspection_defects'] = []

    return result


def format_feishu(result, store_name, group, date='2026-05-23'):
    s = result
    lines = []
    lines.append(f"**{store_name}**（{group}）运营分析 ({date})")
    lines.append('')

    # ---- 概况 ----
    lines.append('**【概况】**')
    lines.append(f'- SKU总数：**{s["total_sku"]}** 个')
    lines.append(f'- 仓内可用库存：**{s["total_stock"]}** 件')
    lines.append(f'- 已发货库存：**{s["total_shipped"]}** 件')
    lines.append(f'- 订单量：今日 **{s["total_today"]}** 单，近7天 **{s["total_7d"]}** 单，近30天 **{s["total_30d"]}** 单')
    lines.append('')

    # ---- 一、销售排行 TOP 5 ----
    lines.append('**一、销售排行 TOP 5**')
    lines.append('')
    skcs_sorted = sorted(s['skcs'].values(), key=lambda x: x['today'], reverse=True)
    top5 = [x for x in skcs_sorted[:5] if x['today'] > 0]
    if top5:
        lines.append('| 排名 | SKC货号 | 今日 | 近7天 | 近30天 | 评分 | 售后率 |')
        lines.append('|:--:|------|:--:|:--:|:--:|:--:|:--:|')
        for i, skc in enumerate(top5):
            lines.append(f'| {i+1} | {skc["skc"]} | {skc["today"]} | {skc["d7"]} | {skc["d30"]} | {skc["rating"]} | {skc["after_sale"]} |')
    else:
        lines.append('今日无出单SKC')
    lines.append('')

    # ---- 二、商品预警（库存预警）----
    lines.append('**二、商品预警（库存预警）**')
    lines.append('')
    alerts = s['sku_alerts']
    if not alerts:
        lines.append('✅ 当前无库存预警商品（日均销量>1且库存不足）')
    else:
        reds = [a for a in alerts if a['level'] == 'red']
        oranges = [a for a in alerts if a['level'] == 'orange']
        yellows = [a for a in alerts if a['level'] == 'yellow']
        alert_skcs = set(a['skc'] for a in alerts)
        lines.append(f'- 预警SKC数：**{len(alert_skcs)}** 个，预警SKU数：**{len(alerts)}** 个')
        lines.append(f'- 🔴 ≤3天：**{len(reds)}** 个   🟠 ≤7天：**{len(oranges)}** 个   🟡 ≤15天：**{len(yellows)}** 个')
        lines.append('')
        grouped = defaultdict(list)
        for a in alerts:
            grouped[a['skc']].append(a)
        for skc_code in sorted(grouped.keys(), key=lambda k: sum(a['today'] for a in grouped[k]), reverse=True):
            items = grouped[skc_code]
            lines.append(f'**{skc_code}**：今日{sum(a["today"] for a in items)}  库存{sum(a["stock"] for a in items)}')
            for a in sorted(items, key=lambda x: x['days']):
                emoji = {'red': '🔴', 'orange': '🟠', 'yellow': '🟡'}[a['level']]
                lines.append(f'  {a["color_size"]}  今日{a["today"]}  日均{a["daily"]}  库存{a["stock"]}  可支撑{a["days"]}天 {emoji}')
            lines.append('')
    if not alerts:
        lines.append('')

    # ---- 三、滞销库存预警 ----
    lines.append('**三、滞销库存预警**')
    lines.append('')
    lines.append(f'- 条件：近30天0销量且库存 > 10')
    lines.append(f'- 滞销SPU数：**{len(s["stagnant_spus"])}**')
    if not s['stagnant_spus']:
        lines.append('✅ 当前无滞销库存预警')
    else:
        for st in s['stagnant_spus'][:10]:
            lines.append(f'  - SPU {st["spu"]}：库存{st["stock"]}，关联{st["skc_count"]}个SKC')
        if len(s['stagnant_spus']) > 10:
            lines.append(f'  - ... 共{len(s["stagnant_spus"])}个')
    lines.append('')

    # ---- 四、品质看板 ----
    lines.append('**四、品质看板**')
    lines.append('')
    lines.append(f'- 全店品质售后率（近90天）：**{s["quality_rate_16"]}**')
    lines.append('')

    # 4a. 评分<70 新增/变化
    lines.append(f'**① 评分<70新增/变化（SPU）: {len(s["quality_low"])} 个**')
    if not s['quality_low']:
        lines.append('✅ 对比前3日无新增低分SPU')
    else:
        for q in s['quality_low'][:5]:
            lines.append(f'  - SPU {q["spu"]}  品质分**{q["score"]}** ({q["change"]})')
            if q['issues']:
                lines.append(f'    售后问题：{q["issues"]}')
            if q['negative']:
                lines.append(f'    负向评价：{q["negative"]}')
        if len(s['quality_low']) > 5:
            lines.append(f'  ... 共{len(s["quality_low"])}个')
    lines.append('')

    # 4b. 尺码匹配预警
    lines.append(f'**② 尺码匹配预警（偏大/偏小>20%）: {len(s["quality_size_warn"])} 个**')
    if not s['quality_size_warn']:
        lines.append('✅ 无尺码异常SPU')
    else:
        for sw in s['quality_size_warn'][:5]:
            lines.append(f'  - SPU {sw["spu"]}  品质分{sw["score"]}  {sw["warnings"]}')
    lines.append('')

    # 4c. 评分>70 整改意见
    high_spus = [q for q in s['quality_good_suggest'] if q['suggestion']]
    lines.append(f'**③ 评分>70 整改意见: {len(high_spus)} 个**')
    if not high_spus:
        lines.append('✅ 当前无需整改')
    else:
        for q in high_spus[:5]:
            lines.append(f'  - SPU {q["spu"]}  品质分**{q["score"]}** → {q["suggestion"]}')
    lines.append('')

    # ---- 五、违规信息 ----
    lines.append('**五、违规信息**')
    lines.append('')
    viols = s['violations_16']
    if not viols:
        lines.append('✅ 当前无违规记录')
    else:
        type_counts = defaultdict(int)
        for v in viols:
            type_counts[v['type']] += 1
        lines.append(f'- 违规总数：**{len(viols)}** 条')
        for t, c in sorted(type_counts.items(), key=lambda x: -x[1]):
            lines.append(f'  - {t}：**{c}** 条')
        lines.append('')

        # 新增违规（3日去重）
        new_v = s['violations_new']
        lines.append(f'**新增违规（对比前3日去重）: {len(new_v)} 条**')
        if new_v:
            # Group by type
            new_types = defaultdict(list)
            for v in new_v:
                new_types[v['type']].append(v)
            for t, vs in sorted(new_types.items(), key=lambda x: -len(x[1])):
                spus = [v['spu'] for v in vs if v['spu']]
                spu_str = ', '.join(spus[:5])
                lines.append(f'  - {t}：**{len(vs)}** 条')
                if spu_str:
                    lines.append(f'    SPU：{spu_str}')
        else:
            lines.append('✅ 对比前3日无新增违规')
    lines.append('')

    # ---- 六、抽检结果 ----
    lines.append('**六、抽检结果**')
    lines.append('')
    defects = s.get('inspection_defects', [])
    if not defects:
        lines.append('✅ 当前无抽检疵点')
    else:
        lines.append(f'- 疵点总数：**{len(defects)}** 个')
        spu_defects = defaultdict(list)
        for d in defects:
            spu_defects[d['spu'] or '未知'].append(d)
        for spu, items in spu_defects.items():
            lines.append(f'  - SPU {spu}')
            for item in items:
                lines.append(f'    疵点：{item["defect"]}')
    lines.append('')

    # ---- 七、总结 ----
    lines.append('**七、总结**')
    lines.append('')
    total = s['total_today']
    avg7 = s['total_7d'] / 7 if s['total_7d'] else 0
    stock = s['total_stock']
    n_alerts = len(s['sku_alerts'])
    n_stagnant = len(s['stagnant_spus'])
    n_low = len(s['quality_low'])
    n_size = len(s['quality_size_warn'])
    n_viol = len(s['violations_16'])
    n_newv = len(s['violations_new'])
    n_defect = len(defects)

    status = '🟢 健康' if total >= 20 and n_viol == 0 and n_low == 0 else \
             '🟡 关注' if total >= 5 else '🔴 预警'
    lines.append(f'- 综合评级：{status}')
    if total > 0:
        trend = '↑ 上升' if total > avg7 else '↓ 下滑' if total < avg7 * 0.5 else '→ 平稳'
        lines.append(f'- 销量趋势：今日{total}单 vs 7日均{avg7:.1f}单 {trend}')
    else:
        lines.append(f'- 销量：今日零单，近7天{s["total_7d"]}单，店铺可能受限或商品下架')
    if n_alerts > 0:
        lines.append(f'- 风险点：{n_alerts}个SKU库存不足需紧急补货')
    if n_stagnant > 0:
        lines.append(f'- 风险点：{n_stagnant}个SPU滞销积压库存需清理')
    if n_low > 0:
        lines.append(f'- 风险点：{n_low}个SPU品质分<70且对比前3日有变化')
    if n_size > 0:
        lines.append(f'- 风险点：{n_size}个SPU尺码偏差>20%需优化尺码表')
    if n_viol > 0:
        lines.append(f'- 风险点：{n_viol}条违规记录需处理')
    if n_newv > 0:
        lines.append(f'- 风险点：{n_newv}条新增违规')
    if n_defect > 0:
        lines.append(f'- 风险点：{n_defect}个抽检疵点需整改')
    if total == 0 and stock == 0:
        lines.append('- ⚠ 零销零库存，建议排查店铺状态及商品上架情况')
    lines.append('')

    # ---- 八、运营处理优先级 ----
    lines.append('**八、运营处理优先级**')
    lines.append('')
    priorities = []
    # P0: 库存≤3天 SKUs
    reds = [a for a in s['sku_alerts'] if a['level'] == 'red']
    if reds:
        skcs = list(set(a['skc'] for a in reds))
        priorities.append(('🔴 P0 紧急', f'{len(reds)}个SKU库存≤3天，涉及{", ".join(skcs[:3])}'))
    # P0: 新增违规
    if n_newv > 0:
        violations_new = s['violations_new']
        vtypes = list(set(v['type'] for v in violations_new))
        spus_new = list(set(v['spu'] for v in violations_new if v['spu']))
        priorities.append(('🔴 P0 紧急', f'{n_newv}条新增违规[{", ".join(vtypes[:2])}]，涉及SPU {", ".join(spus_new[:3])}'))
    # P1: 库存≤7天
    oranges = [a for a in s['sku_alerts'] if a['level'] == 'orange']
    if oranges:
        skcs_o = list(set(a['skc'] for a in oranges))
        priorities.append(('🟠 P1 重要', f'{len(oranges)}个SKU库存≤7天，涉及{", ".join(skcs_o[:3])}'))
    # P1: 低分SPU
    if n_low > 0:
        low_spus = [q['spu'] for q in s['quality_low']]
        priorities.append(('🟠 P1 重要', f'{n_low}个SPU品质分<70，涉及{", ".join(low_spus[:3])}'))
    # P1: 尺码异常
    if n_size > 0:
        size_spus = [q['spu'] for q in s['quality_size_warn']]
        priorities.append(('🟠 P1 重要', f'{n_size}个SPU尺码偏差>20%，涉及{", ".join(size_spus[:3])}'))
    # P2: 库存≤15天
    yellows = [a for a in s['sku_alerts'] if a['level'] == 'yellow']
    if yellows:
        skcs_y = list(set(a['skc'] for a in yellows))
        priorities.append(('🟡 P2 关注', f'{len(yellows)}个SKU库存≤15天，涉及{", ".join(skcs_y[:3])}'))
    # P2: 滞销清理
    if n_stagnant > 0:
        spus_st = [st['spu'] for st in s['stagnant_spus'][:3]]
        priorities.append(('🟡 P2 关注', f'{n_stagnant}个SPU滞销积压，涉及{", ".join(spus_st)}'))
    # P2: 已有违规
    if n_viol > 0 and n_newv == 0:
        vtypes_all = list(set(v['type'] for v in s['violations_16']))
        priorities.append(('🟡 P2 关注', f'{n_viol}条存量违规[{", ".join(vtypes_all[:2])}]，持续跟进处理'))

    if not priorities:
        priorities.append(('✅', '当前无紧急事项'))
    for level, desc in priorities:
        lines.append(f'{level}：{desc}')
    lines.append('')

    # ---- 九、JIT 紧急发货提醒 ----
    # 数据来源: A列商品信息中的 JIT 标签和倒计时
    lines.append('**九、JIT 紧急发货提醒**')
    lines.append('')
    lines.append(f'共识别 **{len(s["skcs"])}** 个SKC，其中JIT备货模式 **{len([v for v in s["skcs"].values() if v.get("jit")])}** 个。')
    lines.append('')

    urgent = s.get('jit_urgent', [])
    warnings = s.get('jit_warnings', [])
    hot = s.get('jit_hot', [])

    # 1) Countdown items (most urgent)
    if urgent:
        lines.append(f'### 🔴 即将自动关闭（{len(urgent)}个SKC）')
        lines.append('')
        lines.append('| SKC货号 | 状态 | 倒计时 | 今日销量 | 库存 | 操作建议 |')
        lines.append('|---------|------|--------|----------|------|----------|')
        for item in urgent:
            skc = item['skc']
            cd = item.get('countdown', '')
            td = item['today']
            stk = item['stock']
            suggestion = '⚡ 立即调货' if item.get('days', 99) < 1 else '🚨 尽快发货' if item.get('days', 99) < 3 else '⚠️ 关注进度'
            lines.append(f'| {skc} | 已缺货热销款 | {cd} | {td} | {stk} | {suggestion} |')
        lines.append('')

    # 2) Out-of-stock / discontinued (no countdown but urgent)
    if warnings:
        lines.append(f'### 🟠 缺货/断货JIT（{len(warnings)}个SKC）')
        lines.append('')
        lines.append('| SKC货号 | 状态 | 今日销量 | 库存 | 建议 |')
        lines.append('|---------|------|----------|------|------|')
        for item in warnings[:15]:
            skc = item['skc']
            status = item['label'].replace('🟠 ', '')
            td = item['today']
            stk = item['stock']
            suggestion = '确认是否恢复供应' if '断货' in item.get('label','') else '紧急补货' if td > 0 else '确认库存计划'
            lines.append(f'| {skc} | {status} | {td} | {stk} | {suggestion} |')
        if len(warnings) > 15:
            lines.append(f'| ... | ... 共{len(warnings)}个 | | | |')
        lines.append('')

    # 3) Hot items (reminder level)
    if hot:
        today_hot = [h for h in hot if h['today'] > 0]
        if today_hot:
            lines.append(f'### 🟡 热销JIT关注（{len(today_hot)}个SKC有今日销量）')
            lines.append('')
            lines.append('| SKC货号 | 状态 | 今日销量 | 库存 | 建议 |')
            lines.append('|---------|------|----------|------|------|')
            for item in today_hot[:10]:
                skc = item['skc']
                td = item['today']
                stk = item['stock']
                gap = td - stk
                suggestion = '⚠️ 库存不足，备货' if gap > 0 else '✅ 关注销量走势'
                lines.append(f'| {skc} | 热销款JIT | {td} | {stk} | {suggestion} |')
            if len(today_hot) > 10:
                lines.append(f'| ... | ... 共{len(today_hot)}个 | | | |')
            lines.append('')

    # 4) Gap analysis (sales > stock) — exclude JIT items already shown above
    shown_skcs = set()
    for item in (urgent + warnings + hot):
        shown_skcs.add(item['skc'])
    
    gap_items = []
    for sc, skc in s['skcs'].items():
        if sc in shown_skcs:
            continue
        if skc['today'] > skc['stock'] and skc['stock'] >= 0:
            gap_items.append({'skc': sc, 'today': skc['today'], 'stock': skc['stock'], 'gap': skc['today'] - skc['stock']})

    if gap_items:
        lines.append(f'### 📊 库存缺口预警（今日销量>库存，{len(gap_items)}个SKC）')
        lines.append('')
        gap_items.sort(key=lambda x: -x['gap'])
        for item in gap_items[:8]:
            skc = item['skc']
            td = item['today']
            stk = item['stock']
            gap = item['gap']
            lines.append(f'  - **{skc}**：今日{td}单 / 库存{stk} → 缺口**{gap}**，需紧急调货')
        if len(gap_items) > 8:
            lines.append(f'  - ... 共{len(gap_items)}个')
        lines.append('')

    if not urgent and not warnings and not hot and not gap_items:
        lines.append('✅ 当前无JIT紧急发货风险')

    lines.append('')
    lines.append('---')

    return '\n'.join(lines)


def main():
    base_dir = r'E:\temu店铺数据'
    folders = {}
    for f in os.listdir(base_dir):
        full = os.path.join(base_dir, f)
        if os.path.isdir(full) and not f.startswith('.'):
            folders[f] = full

    output_dir = os.path.join(base_dir, '飞书报告')
    os.makedirs(output_dir, exist_ok=True)
    all_reports = []

    for store_name, group in ROUTING.items():
        target = next((f for f in folders if store_name in f), None)
        if not target:
            print(f'  [SKIP] {store_name}')
            continue

        folder_path = folders[target]
        # Find 5-16, 5-15, 5-14 files
        def find_file(date_str):
            files = [f for f in os.listdir(folder_path) if date_str in f and f.endswith('.xlsx') and not f.startswith('~$')]
            return os.path.join(folder_path, files[0]) if files else None

        fp16 = find_file('2026-05-23')  # target date
        fp15 = find_file('2026-05-22')  # day-1 comparison
        fp14 = find_file('2026-05-21')  # day-2 comparison (may not exist)

        if not fp16:
            print(f'  [SKIP] {store_name}: 无5-16文件')
            continue

        print(f'  {store_name} ...', end='', flush=True)
        result = analyze_store(fp16, fp15, fp14)
        report = format_feishu(result, store_name, group)
        all_reports.append((store_name, group, result, report))

        safe_name = store_name.replace('/', '_')
        with open(os.path.join(output_dir, f'{safe_name}.md'), 'w', encoding='utf-8') as fp:
            fp.write(report)

        low_n = len(result['quality_low'])
        size_n = len(result['quality_size_warn'])
        new_v = len(result['violations_new'])
        st_n = len(result['stagnant_spus'])
        def_n = len(result.get('inspection_defects', []))
        print(f' {result["total_today"]}单 [预警{len(result["sku_alerts"])}/滞销{st_n}/低分{low_n}/尺码{size_n}/新违规{new_v}/疵点{def_n}] 完成', flush=True)

    # Group by team
    team_reports = defaultdict(list)
    for store_name, group, result, report in all_reports:
        team_reports[group].append(report)
    for team, reports in team_reports.items():
        combined_text = '\n\n'.join(reports)
        with open(os.path.join(output_dir, f'团队_{team}.md'), 'w', encoding='utf-8') as fp:
            fp.write(combined_text)

    with open(os.path.join(output_dir, 'all_reports.json'), 'w', encoding='utf-8') as fp:
        json.dump([{'store': n, 'group': g, 'report': r, 'today': s['total_today']}
                   for n, g, s, r in all_reports], fp, ensure_ascii=False, indent=2)

    print(f'\n===== 完成 =====')
    print(f'共 {len(all_reports)} 份（含3日对比）→ {output_dir}')


if __name__ == '__main__':
    main()
