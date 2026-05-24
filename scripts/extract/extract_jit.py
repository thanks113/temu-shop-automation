#!/usr/bin/env python3
"""
提取所有店铺的 JIT 倒计时信息
"""
import requests, json, time, os, sqlite3, subprocess, re
from playwright.sync_api import sync_playwright

API = "http://172.19.160.1:54345"
WIN_HOST = "172.19.160.1"
OUTPUT_DIR = "/home/hermes/temu-automation/data_jit"
os.makedirs(OUTPUT_DIR, exist_ok=True)

def log(msg): print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

def setup_port(port):
    subprocess.run(['/mnt/c/Windows/System32/cmd.exe', '/c',
        f'netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport={port} connectaddress=127.0.0.1 connectport={port}'],
        capture_output=True, timeout=5)

def clear_port():
    subprocess.run(['/mnt/c/Windows/System32/cmd.exe', '/c', 'netsh interface portproxy reset'],
                   capture_output=True, timeout=5)

def wait_cdp(host, port, max_wait=20):
    deadline = time.time() + max_wait
    while time.time() < deadline:
        try:
            if requests.get(f"http://{host}:{port}/json/version", timeout=3).status_code == 200: return True
        except: pass
        time.sleep(1)
    return False

def extract_store(bid):
    try:
        resp = requests.post(f"{API}/browser/open", json={"id": bid}, timeout=15)
        if not resp.json().get("success"):
            log(f"  ❌ 打开失败: {resp.json().get('msg','?')}")
            return None
        
        port = resp.json()["data"]["http"].split(":")[1]
        sname = resp.json()["data"].get("name", "?")
        log(f"  ✅ {sname} (端口: {port})")
        
        setup_port(port)
        if not wait_cdp(WIN_HOST, int(port)):
            log(f"  ❌ CDP 未就绪")
            requests.post(f"{API}/browser/close", json={"id": bid}, timeout=5)
            return None
        
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(f"http://{WIN_HOST}:{port}")
            ctx = browser.contexts[0]
            page = ctx.new_page()
            
            page.goto("https://agentseller.temu.com/stock/fully-mgt/sale-manage/main",
                      wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(12000)
            
            # 点"今日"
            page.evaluate("""
            () => {
                const all = document.querySelectorAll('span, th');
                for (const el of all) {
                    if (el.innerText?.trim() === '今日' && el.offsetParent !== null) {
                        el.click(); return;
                    }
                }
            }
            """)
            page.wait_for_timeout(5000)
            
            # 获取 store name
            store_name = sname
            mall_id = "?"
            api_resp = []
            def on_resp(r):
                if "userInfo" in r.url:
                    try: api_resp.append(r.body())
                    except: pass
            page.on("response", on_resp)
            page.wait_for_timeout(2000)
            if api_resp:
                ui = json.loads(api_resp[0])
                m = ui.get("result",{}).get("mallList",[{}])[0]
                if m.get("mallName"): store_name = m["mallName"]
                if m.get("mallId"): mall_id = m["mallId"]
            
            log(f"  🏪 {store_name}")
            
            # 翻5页
            all_products = []
            for pg in range(1, 6):
                if pg > 1:
                    clicked = page.evaluate(f"""
                    () => {{const items=document.querySelectorAll('li');
                    for(const i of items){{if(i.innerText?.trim()==='{pg}'&&i.className.includes('PGT_pagerItem')){{i.click();return true}}}}
                    return false}}
                    """)
                    if not clicked:
                        log(f"  第{pg}页: 翻页失败"); break
                    page.wait_for_timeout(5000)
                
                jt = page.evaluate("() => JSON.parse(JSON.stringify(window.jtkjSaleOrderLabelData || []))")
                if jt:
                    for d in jt:
                        all_products.append({
                            "skcId": d.get("productSkcId"),
                            "name": (d.get("productName","") or "")[:60],
                            "settlementType": d.get("settlementType"),  # 1=VMI, 2=JIT
                            "autoCloseJit": d.get("autoCloseJit"),
                            "autoCloseJitCountDown": d.get("autoCloseJitCountDown"),
                            "closeJitStatus": d.get("closeJitStatus"),
                            "supplyStatus": d.get("supplyStatus"),
                            "supplyStatusRemark": d.get("supplyStatusRemark"),
                            "suggestCloseJit": d.get("suggestCloseJit"),
                            "expectNormalSupplyTime": d.get("expectNormalSupplyTime"),
                            "purchaseStockType": d.get("purchaseStockType"),
                            "stockStatus": d.get("stockStatus"),
                            "isLack": d.get("isLack"),
                            "inventoryRegion": d.get("inventoryRegion"),
                        })
                log(f"  第{pg}页: {len(jt or [])} SKC")
            
            # 统计
            jit_products = [d for d in all_products if d.get("settlementType") == 2]
            vmi_products = [d for d in all_products if d.get("settlementType") == 1]
            countdown = [d for d in all_products if d.get("autoCloseJitCountDown") is not None]
            auto_close = [d for d in all_products if d.get("autoCloseJit") == True]
            
            log(f"  📊 {store_name}: {len(all_products)}SKC | VMI={len(vmi_products)} JIT={len(jit_products)} 倒计时={len(countdown)} autoClose={len(auto_close)}")
            
            result = {
                "store": store_name, "mallId": mall_id,
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "total_skc": len(all_products),
                "vmi_count": len(vmi_products),
                "jit_count": len(jit_products),
                "countdown_count": len(countdown),
                "auto_close_count": len(auto_close),
                "jit_products": jit_products,
                "countdown_products": [{
                    "skcId": d["skcId"],
                    "name": d["name"],
                    "autoCloseJit": d["autoCloseJit"],
                    "autoCloseJitCountDown": d["autoCloseJitCountDown"],
                    "autoCloseJitDays": round(d["autoCloseJitCountDown"] / 86400000, 1) if d.get("autoCloseJitCountDown") else None,
                    "settlementType": d["settlementType"],
                    "supplyStatus": d["supplyStatus"]
                } for d in countdown],
                "all_products": all_products
            }
            
            out = os.path.join(OUTPUT_DIR, f"{store_name}_jit.json")
            with open(out, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            log(f"  ✅ 已保存 ({os.path.getsize(out)/1024:.0f}KB)")
            
            page.close()
            browser.close()
        
        requests.post(f"{API}/browser/close", json={"id": bid}, timeout=5)
        clear_port()
        return result
    
    except Exception as e:
        log(f"  ❌ 错误: {e}")
        try: requests.post(f"{API}/browser/close", json={"id": bid}, timeout=5)
        except: pass
        clear_port()
        return None

def main():
    log("="*50)
    log("🚀 JIT 倒计时批量提取")
    log("="*50)
    
    # 获取 browser IDs
    os.system('cp "/mnt/c/Users/Administrator/AppData/Roaming/BitBrowser/db.sqlite" /tmp/bb_jit.db')
    conn = sqlite3.connect('/tmp/bb_jit.db')
    cur = conn.cursor()
    cur.execute('SELECT DISTINCT browser_id FROM browser_persistent_data WHERE type="BOUNDS"')
    bids = [r[0] for r in cur.fetchall()]
    conn.close()
    
    log(f"📋 共 {len(bids)} 个浏览器环境")
    clear_port()
    
    results = []
    for i, bid in enumerate(bids):
        log(f"\n{'─'*40}")
        log(f"🏪 [{i+1}/{len(bids)}]")
        r = extract_store(bid)
        if r: results.append(r)
        time.sleep(2)
    
    clear_port()
    
    # 生成 JIT 汇总
    all_countdown = []
    for r in results:
        for cp in r.get("countdown_products", []):
            cp["store"] = r["store"]
            all_countdown.append(cp)
    
    all_jit = []
    for r in results:
        for jp in r.get("jit_products", []):
            jp["store"] = r["store"]
            all_jit.append(jp)
    
    total_skc = sum(r["total_skc"] for r in results)
    total_countdown = sum(r["countdown_count"] for r in results)
    total_jit = sum(r["jit_count"] for r in results)
    total_auto_close = sum(r["auto_close_count"] for r in results)
    
    log(f"\n{'='*50}")
    log(f"📊 JIT 汇总:")
    log(f"  店铺数: {len(results)}")
    log(f"  总SKC: {total_skc}")
    log(f"  JIT模式: {total_jit}")
    log(f"  有倒计时: {total_countdown}")
    log(f"  自动关闭: {total_auto_close}")
    
    if all_countdown:
        # 按倒计时排序
        all_countdown.sort(key=lambda x: x.get("autoCloseJitCountDown") or 0)
        log(f"\n📋 即将自动关闭的产品（按剩余时间排序）:")
        log(f"{'店铺':<15} {'SKC ID':<15} {'产品名':<35} {'剩余天数':<10}")
        log("-" * 75)
        for cp in all_countdown:
            d = cp.get("autoCloseJitDays", 0)
            log(f"{cp['store']:<15} {str(cp['skcId']):<15} {cp['name'][:35]:<35} {d:<10}")
    
    summary = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "stores_processed": len(results),
        "total_skc": total_skc,
        "total_jit": total_jit,
        "total_countdown": total_countdown,
        "total_auto_close": total_auto_close,
        "countdown_products": all_countdown,
        "jit_products": all_jit,
        "per_store": [{
            "name": r["store"], "skc": r["total_skc"],
            "jit": r["jit_count"], "countdown": r["countdown_count"],
            "auto_close": r["auto_close_count"]
        } for r in results]
    }
    
    with open(os.path.join(OUTPUT_DIR, "_jit_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    log(f"\n📄 汇总已保存")

if __name__ == "__main__":
    main()
