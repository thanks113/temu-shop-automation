
import pandas as pd
import os
import re
import math

ROUTING = {
    "芯隆一店": "詹嘉豪组", "芯隆二店": "詹嘉豪组", "翊萱": "詹嘉豪组", 
    "彦朵": "詹嘉豪组", "安瑜": "詹嘉豪组", "凯途": "詹嘉豪组",
    "煌威": "杨青青组", "温州煌耀": "杨青青组", "涵灏": "杨青青组", "践邺": "杨青青组",
    "浩泽": "徐莲莲组", "曜泽": "徐莲莲组", "一元": "徐莲莲组", 
    "宸源": "徐莲莲组", "温州煌熠": "徐莲莲组", "广汇": "徐莲莲组",
    "隆济": "张小勇组", "云顶": "张小勇组", "星瑜": "张小勇组",
    "隆壹": "张玉组", "芭诗": "张玉组", "怡隆": "张玉组", 
    "骏驰": "张玉组", "靖宸": "张玉组", "蓝弧": "张玉组"
}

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
    base_dir = r'G:\temu店铺数据'
    date_str = '2026-05-10'
    folders = [f for f in os.listdir(base_dir) if os.path.isdir(os.path.join(base_dir, f))]
    
    # style_data[cargo_no][size] = 30_day_sales
    style_data = {}
    
    for store_name in ROUTING.keys():
        target_folder = next((f for f in folders if store_name in f), None)
        if not target_folder: continue
        folder_path = os.path.join(base_dir, target_folder)
        file_path = None
        for f in os.listdir(folder_path):
            if date_str in f and f.endswith('.xlsx') and not f.startswith('~$'):
                file_path = os.path.join(folder_path, f)
                break
        if not file_path: continue
            
        try:
            df = pd.read_excel(file_path, sheet_name='销售管理')
            df = df[~df['SKU信息'].astype(str).str.contains('合计', na=False)]
            df['近30天'] = pd.to_numeric(df['近30天'], errors='coerce').fillna(0)
            
            for _, row in df.iterrows():
                cargo_no, size = parse_size_info(row['SKU信息'])
                sales = int(row['近30天'])
                if sales <= 0: continue
                
                if cargo_no not in style_data:
                    style_data[cargo_no] = {}
                style_data[cargo_no][size] = style_data[cargo_no].get(size, 0) + sales
        except: continue
            
    # Calculate style totals
    style_totals = []
    for cargo_no, sizes in style_data.items():
        total = sum(sizes.values())
        style_totals.append((cargo_no, total, sizes))
        
    style_totals.sort(key=lambda x: x[1], reverse=True)
    top_10 = style_totals[:10]
    
    print("RESTOCK_PLAN_START")
    for cargo, total, sizes in top_10:
        avg_daily_total = total / 30
        restock_items = []
        # Sort sizes to display logically
        sorted_sizes = sorted(sizes.items(), key=lambda x: x[0])
        for sz, sz_sales in sorted_sizes:
            # 3-day restock = (30-day sales / 30) * 3 = 30-day sales / 10
            restock_qty = math.ceil(sz_sales / 10)
            if restock_qty > 0:
                restock_items.append(f"{sz}({restock_qty})")
        
        print(f"{cargo}|{total}|{avg_daily_total:.1f}|{' / '.join(restock_items)}")
    print("RESTOCK_PLAN_END")

if __name__ == "__main__":
    main()
