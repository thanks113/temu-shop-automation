#!/usr/bin/env python3
"""
Temu 25店批量提取 - 今日销售数据前5页
通过 jtkjSaleOrderLabelData 获取结构化数据
"""
import requests, json, time, os, sys, sqlite3, subprocess
from playwright.sync_api import sync_playwright

API = "http://172.19.160.1:54345"
OUTPUT_DIR = "/home/hermes/temu-automation/data_v2"
WIN_HOST = "172.19.160.1"

os.makedirs(OUTPUT_DIR, exist_ok=True)

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

def setup_port_forward(port):
    subprocess.run(
        ['/mnt/c/Windows/System32/cmd.exe', '/c',
         f'netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport={port} connectaddress=127.0.0.1 connectport={port}'],
        capture_output=True, timeout=5)

def clear_port_forwarding():
    subprocess.run(
        ['/mnt/c/Windows/System32/cmd.exe', '/c', 'netsh interface portproxy reset'],
        capture_output=True, timeout=5)

def wait_for_cdp(host, port, max_wait=20):
    deadline = time.time() + max_wait
    while time.time() < deadline:
        try:
            if requests.get(f"http://{host}:{port}/json/version", timeout=3).status_code == 200:
                return True
        except:
            pass
        time.sleep(1)
    return False

def extract_stock_data(page, port, store_name, mall_id):
    """从页面提取库存相关数据"""
    try:
        stock_info = page.evaluate("""
        () => {
            const text = document.body.innerText;
            
            // 找库存不足/缺货/断货的统计
            const lackMatch = text.match(/已缺货\\s*(\\d+)/);
            const outOfStockMatch = text.match(/已断货\\s*(\\d+)/);
            const brokenSizeMatch = text.match(/已断码\\s*(\\d+)/);
            
            return {
                lackCount: lackMatch ? parseInt(lackMatch[1]) : 0,
                outOfStockCount: outOfStockMatch ? parseInt(outOfStockMatch[1]) : 0,
                brokenSizeCount: brokenSizeMatch ? parseInt(brokenSizeMatch[1]) : 0
            };
        }
        """)
        return stock_info
    except:
        return {"lackCount": 0, "outOfStockCount": 0, "brokenSizeCount": 0}

def extract_page_data(page):
    """从 jtkjSaleOrderLabelData 提取当前页数据"""
    try:
        data = page.evaluate("() => JSON.parse(JSON.stringify(window.jtkjSaleOrderLabelData || []))")
        if not data:
            # 回退：从页面文本提取
            text = page.evaluate("() => document.body.innerText")
            skcs = [m.group(1) for m in __import__('re').finditer(r'SKC：(\d+)', text)]
            spus = [m.group(1) for m in __import__('re').finditer(r'SPU：(\d+)', text)]
            data = [{"productSkcId": s, "spuId": spus[i] if i < len(spus) else "?"} for i, s in enumerate(skcs)]
        return data
    except:
        return []

def extract_store(browser_id):
    """提取单个店铺的数据（前5页）"""
    try:
        # 打开浏览器
        resp = requests.post(f"{API}/browser/open", json={"id": browser_id}, timeout=15)
        if not resp.json().get("success"):
            log(f"  ❌ 打开失败: {resp.json().get('msg','?')}")
            return None
        
        port = resp.json()["data"]["http"].split(":")[1]
        store_name = resp.json()["data"].get("name", "?")
        log(f"  ✅ {store_name} (端口: {port})")
        
        setup_port_forward(port)
        if not wait_for_cdp(WIN_HOST, int(port)):
            log(f"  ❌ CDP 未就绪")
            requests.post(f"{API}/browser/close", json={"id": browser_id}, timeout=5)
            return None
        
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(f"http://{WIN_HOST}:{port}")
            ctx = browser.contexts[0]
            page = ctx.new_page()
            
            # 导航到销售管理页面
            log(f"  📄 加载销售管理...")
            page.goto("https://agentseller.temu.com/stock/fully-mgt/sale-manage/main",
                      wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(12000)
            
            # 获取店铺和mall信息
            store_api_info = {"store": store_name, "mallId": "?"}
            try:
                # 从 userInfo API 获取
                api_data = []
                def on_resp(response):
                    if "userInfo" in response.url:
                        try:
                            api_data.append(response.body())
                        except:
                            pass
                page.on("response", on_resp)
                page.wait_for_timeout(2000)
                
                if api_data:
                    ui = json.loads(api_data[0].decode('utf-8'))
                    if ui.get("result", {}).get("mallList"):
                        m = ui["result"]["mallList"][0]
                        store_api_info = {"store": m.get("mallName","?"), "mallId": m.get("mallId","?")}
            except:
                pass
            
            store_name_clean = store_api_info["store"]
            mall_id = store_api_info["mallId"]
            log(f"  🏪 {store_name_clean} (mall: {mall_id})")
            
            # 提取第1页
            all_products = []
            stock_info = extract_stock_data(page, port, store_name_clean, mall_id)
            
            p1_data = extract_page_data(page)
            if p1_data:
                all_products.extend(p1_data)
                log(f"  第1页: {len(p1_data)} 个SKC")
            
            # 翻到第2-5页
            for pg_num in range(2, 6):
                try:
                    clicked = page.evaluate(f"""
                    () => {{
                        // 找第{pg_num}页按钮
                        const items = document.querySelectorAll('li');
                        for (const item of items) {{
                            if (item.innerText?.trim() === '{pg_num}' && item.className.includes('PGT_pagerItem')) {{
                                item.click();
                                return true;
                            }}
                        }}
                        return false;
                    }}
                    """)
                    
                    if clicked:
                        page.wait_for_timeout(5000)
                        
                        pg_data = extract_page_data(page)
                        if pg_data:
                            # 去重（基于 productSkcId）
                            existing_ids = {p.get("productSkcId") for p in all_products}
                            new_items = [p for p in pg_data if p.get("productSkcId") not in existing_ids]
                            all_products.extend(new_items)
                            log(f"  第{pg_num}页: {len(new_items)} 个新SKC")
                        else:
                            log(f"  第{pg_num}页: 无数据")
                    else:
                        log(f"  第{pg_num}页: 无法点击 (可能没有更多页)")
                        break
                except Exception as e:
                    log(f"  第{pg_num}页: 出错 {e}")
                    break
            
            # 汇总数据
            total_skus = 0
            price_list = []
            for p in all_products:
                skus = p.get("skuQuantityDetailList", [])
                total_skus += len(skus)
                for sku in skus:
                    price = sku.get("supplierPrice")
                    if price:
                        price_list.append(price / 100)
            
            log(f"  📊 合计: {len(all_products)} SKC, {total_skus} SKU")
            if price_list:
                log(f"  💰 价格范围: ¥{min(price_list):.2f} ~ ¥{max(price_list):.2f}")
            
            # 保存结果
            result = {
                "store": store_name_clean,
                "mallId": mall_id,
                "browserId": browser_id,
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "pages_extracted": min(5, len(all_products) // 10 + 1) if all_products else 1,
                "total_skc": len(all_products),
                "total_sku": total_skus,
                "stock_info": stock_info,
                "products": all_products
            }
            
            output_file = os.path.join(OUTPUT_DIR, f"{store_name_clean}_data_v2.json")
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            
            log(f"  ✅ 已保存: {output_file}")
            
            page.close()
            browser.close()
        
        # 关闭浏览器
        requests.post(f"{API}/browser/close", json={"id": browser_id}, timeout=5)
        clear_port_forwarding()
        
        return result
    
    except Exception as e:
        log(f"  ❌ 错误: {e}")
        try:
            requests.post(f"{API}/browser/close", json={"id": browser_id}, timeout=5)
        except:
            pass
        clear_port_forwarding()
        return None

def main():
    log("="*50)
    log("🚀 Temu 批量提取 - 今日销售数据前5页")
    log("="*50)
    
    # 获取 browser IDs
    db_path = '/mnt/c/Users/Administrator/AppData/Roaming/BitBrowser/db.sqlite'
    os.system(f'cp "{db_path}" /tmp/bb_batch2.db')
    conn = sqlite3.connect('/tmp/bb_batch2.db')
    cur = conn.cursor()
    cur.execute('SELECT DISTINCT browser_id FROM browser_persistent_data WHERE type="BOUNDS"')
    browser_ids = [r[0] for r in cur.fetchall()]
    conn.close()
    
    log(f"📋 共 {len(browser_ids)} 个浏览器环境")
    
    clear_port_forwarding()
    
    results = []
    success = 0
    fail = 0
    
    for i, bid in enumerate(browser_ids):
        log(f"\n{'─'*40}")
        log(f"🏪 [{i+1}/{len(browser_ids)}] 正在处理...")
        
        result = extract_store(bid)
        if result:
            results.append(result)
            success += 1
        else:
            fail_count = 0
            # 重试一次
            log(f"  🔄 重试...")
            time.sleep(3)
            result = extract_store(bid)
            if result:
                results.append(result)
                success += 1
            else:
                fail += 1
        
        time.sleep(2)
    
    # 生成汇总
    clear_port_forwarding()
    
    total_skc = sum(r.get("total_skc", 0) for r in results)
    total_sku = sum(r.get("total_sku", 0) for r in results)
    
    log(f"\n{'='*50}")
    log(f"📊 提取完成!")
    log(f"✅ 成功: {success}")
    log(f"❌ 失败: {fail}")
    log(f"📦 总计: {total_skc} SKC, {total_sku} SKU")
    
    summary = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "success": success,
        "fail": fail,
        "total_skc": total_skc,
        "total_sku": total_sku,
        "stores": [{
            "name": r["store"],
            "mallId": r["mallId"],
            "skc": r["total_skc"],
            "sku": r["total_sku"],
            "pages": r["pages_extracted"],
            "stock": r.get("stock_info", {}),
            "timestamp": r["timestamp"]
        } for r in results]
    }
    
    with open(os.path.join(OUTPUT_DIR, "_summary_v2.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    log(f"📄 汇总已保存")

if __name__ == "__main__":
    main()
