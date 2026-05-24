#!/home/hermes/.local/bin/uv run
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "openpyxl",
# ]
# ///
"""
每日JIT剩单分析报告 — 早上8点自动执行 + 发送到飞书
"""

import openpyxl
import os
import glob
import subprocess
import urllib.request
import json
from datetime import datetime
from collections import Counter, defaultdict

# ============================================================
# 配置
# ============================================================
SHENGDAN_DIR = "/mnt/e/temu店铺数据/02_JIT数据/每日JIT剩单"
REPORT_DIR = "/home/hermes/temu-automation/daily-reports"

# === 飞书Webhook（张小勇运营群） ===
FEISHU_WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/0e434a93-31e6-40c8-aad2-c06675acd95b"
TODAY = datetime.now().strftime('%Y%m%d')
REPORT_FILE = os.path.join(REPORT_DIR, f"漏单报告_{TODAY}.txt")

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
}

def cn_name(name):
    return SHOP_NAMES_CN.get(str(name), str(name))

def read_shengdan_files():
    """读取剩单文件夹所有xlsx文件，识别颜色分类"""
    all_records = []
    files = sorted(glob.glob(os.path.join(SHENGDAN_DIR, "*.xlsx")))
    
    # Excel颜色对照
    YELLOW = 'FFFFFF00'  # 黄色 = 没拿到货
    
    for f in files:
        try:
            # 用可读写模式打开以读取颜色
            wb = openpyxl.load_workbook(f)
            ws = wb.active
            headers = [cell.value for cell in ws[1]]
            
            records = []
            for row in ws.iter_rows(min_row=2):
                vals = [c.value for c in row]
                if vals[4] is None:  # 款号为空跳过
                    continue
                
                record = dict(zip(headers, vals))
                
                # 检测颜色
                cell_colors = set()
                for c in row:
                    if c.fill and c.fill.fgColor and c.fill.fgColor.rgb:
                        rgb = str(c.fill.fgColor.rgb)
                        if rgb not in ('00000000', '0'):
                            cell_colors.add(rgb)
                
                # 分类：黄色=没拿到，其他颜色=质量换货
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
    """生成简短版报告（适合飞书发送）"""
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
    
    # 按类型分类
    no_stock = [r for r in all_records if r.get('_type') == '没拿到货']
    quality = [r for r in all_records if r.get('_type') == '质量换货']
    unmarked = [r for r in all_records if r.get('_type') == '未标记']
    
    lines.append(f"🔴 今日漏单：{total_shengdan} 条")
    lines.append(f"  🟡 没拿到货：{len(no_stock)} 条")
    if quality:
        lines.append(f"  🔵 质量换货：{len(quality)} 条")
    
    lines.append("")
    
    # 没拿到货 - 按款号统计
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
    
    # 质量换货 - 按款号统计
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
    
    # 建议
    lines.append("💡 建议：立即联系对应工厂确认备货")
    lines.append("详细报告：漏单报告_" + TODAY + ".txt")
    
    return '\n'.join(lines)

def generate_full_report(data):
    """生成完整报告（保存到文件）"""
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
    
    # 按款号排名
    lines.append(f"🔴 今日漏单款号排名")
    lines.append(f"{'─'*55}")
    for i, (kh, cnt) in enumerate(kuaihao_counter.most_common(20), 1):
        shops = '/'.join([cn_name(s) for s in kuaihao_shop[kh]])
        lines.append(f"  {i:>2}. {kh:<28} ×{cnt}次（{shops}）")
    lines.append("")
    
    # 按店铺排名
    lines.append(f"🟠 按店铺分布")
    lines.append(f"{'─'*55}")
    for i, (shop, cnt) in enumerate(shop_counter.most_common(), 1):
        kh_count = len(kuaihao_shop_counter[shop])
        lines.append(f"  {i:>2}. {cn_name(shop):<12} 漏单{cnt}条 涉及{kh_count}个款号")
    lines.append("")
    
    # 重点关注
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
    
    # 文件明细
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
    """通过飞书Webhook发送到张小勇运营群"""
    try:
        # Feishu webhook 目前消息长度有限制，截断一下
        if len(summary) > 1500:
            summary = summary[:1450] + "\n📄 完整报告见漏单报告_" + TODAY + ".txt"
        
        payload = json.dumps({
            "msg_type": "text",
            "content": {
                "text": summary
            }
        }).encode('utf-8')
        
        req = urllib.request.Request(
            FEISHU_WEBHOOK,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        resp = urllib.request.urlopen(req, timeout=15)
        result = json.loads(resp.read())
        
        if result.get("StatusCode") == 0 or result.get("code") == 0:
            print("✅ 已发送到飞书【张小勇运营群】")
        else:
            print(f"❌ 飞书发送失败: {result}")
    except Exception as e:
        print(f"❌ 飞书发送异常: {e}")

def main():
    os.makedirs(REPORT_DIR, exist_ok=True)
    
    # 读取数据
    data = read_shengdan_files()
    
    # 完整报告 → 保存文件
    full_report = generate_full_report(data)
    with open(REPORT_FILE, 'w', encoding='utf-8') as f:
        f.write(full_report)
    
    # 最新报告（覆盖）
    latest_file = os.path.join(REPORT_DIR, "漏单报告_最新.txt")
    with open(latest_file, 'w', encoding='utf-8') as f:
        f.write(full_report)
    
    # 简短版 → 发送飞书
    summary = generate_summary(data)
    print(summary)
    send_to_feishu(summary)
    
    print(f"\n📁 完整报告: {REPORT_FILE}")

if __name__ == '__main__':
    main()
