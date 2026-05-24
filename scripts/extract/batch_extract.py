#!/usr/bin/env python3
"""
Temu 25家店铺批量数据提取脚本
通过 Bitbrowser CDP 直连方式自动化提取
"""
import requests, json, time, os, sys, sqlite3, subprocess
from playwright.sync_api import sync_playwright

# ========== 配置 ==========
API = "http://172.19.160.1:54345"
OUTPUT_DIR = "/home/hermes/temu-automation/data"
WIN_HOST = "172.19.160.1"
MAX_RETRIES = 2
BROWSER_TIMEOUT = 35  # 每个浏览器的最大处理时间

os.makedirs(OUTPUT_DIR, exist_ok=True)

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

def setup_port_forward(port):
    """设置 Windows 端口转发到所有接口"""
    cmd = f'netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport={port} connectaddress=127.0.0.1 connectport={port}'
    subprocess.run(
        ['/mnt/c/Windows/System32/cmd.exe', '/c', cmd],
        capture_output=True, timeout=5
    )

def clear_all_port_forwarding():
    """清除所有端口转发"""
    subprocess.run(
        ['/mnt/c/Windows/System32/cmd.exe', '/c', 'netsh interface portproxy reset'],
        capture_output=True, timeout=5
    )
    log("端口转发已清除")

def wait_for_cdp(host, port, max_wait=20):
    """等待 CDP 端口就绪"""
    url = f"http://{host}:{port}/json/version"
    deadline = time.time() + max_wait
    while time.time() < deadline:
        try:
            resp = requests.get(url, timeout=3)
            if resp.status_code == 200:
                return True
        except:
            pass
        time.sleep(1)
    return False

def extract_store_data(port, browser_id):
    """通过 CDP 连接提取店铺数据"""
    cdp_host = f"http://{WIN_HOST}:{port}"
    
    if not wait_for_cdp(WIN_HOST, port):
        log(f"  ⚠️ CDP 端口 {port} 未就绪，跳过")
        return None
    
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_host)
        ctx = browser.contexts[0]
        page = ctx.new_page()
        
        # 拦截 API 响应
        api_responses = {}
        def on_response(response):
            url = response.url
            if "agentseller.temu.com/api/" in url:
                try:
                    body = response.body()
                    if len(body) > 100:
                        api_responses[url.split('?')[0]] = body.decode('utf-8', errors='replace')[:10000]
                except:
                    pass
        
        page.on("response", on_response)
        
        log(f"  📄 导航到销售管理页面...")
        try:
            page.goto("https://agentseller.temu.com/stock/fully-mgt/sale-manage/main",
                      wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(15000)  # 等数据加载
        except Exception as e:
            log(f"  ⚠️ 页面加载超时: {e}")
            # 仍然尝试获取已加载的数据
            time.sleep(5)
        
        # 获取店铺信息
        store_name = "?"
        mall_id = "?"
        try:
            ui = json.loads(api_responses.get("https://agentseller.temu.com/api/seller/auth/userInfo", "{}"))
            if ui.get("result", {}).get("mallList"):
                mall_info = ui["result"]["mallList"][0]
                store_name = mall_info.get("mallName", "?")
                mall_id = mall_info.get("mallId", "?")
        except:
            pass
        
        log(f"  🏪 店铺: {store_name} (mallId: {mall_id})")
        
        # 提取产品统计数据
        try:
            products = page.evaluate("""
            () => {
                const text = document.body.innerText;
                const skcs = [...text.matchAll(/SKC：(\d+)/g)].map(m => m[1]);
                const spus = [...text.matchAll(/SPU：(\d+)/g)].map(m => m[1]);
                const skus = [...text.matchAll(/SKU ID：(\d+)[\\s\\S]*?SKU货号：([^\\n]+)/g)].map(m => ({
                    id: m[1],
                    code: m[2].trim()
                }));
                const prices = [...text.matchAll(/¥([0-9.]+)/g)].map(m => parseFloat(m[1]));
                
                // 提取汇总数据行
                const summaryMatch = text.match(/合计[\\s\\S]{0,500}/);
                
                return {
                    skcCount: skcs.length,
                    spuCount: spus.length,
                    skuCount: skus.length,
                    skcs: skcs,
                    prices: Array.from(new Set(prices)).sort((a,b) => a-b).slice(0, 20),
                    summary: summaryMatch ? summaryMatch[0].substring(0, 500) : null
                };
            }
            """)
        except Exception as e:
            log(f"  ⚠️ 提取产品数据失败: {e}")
            products = {"skcCount": 0, "spuCount": 0, "skuCount": 0, "error": str(e)}
        
        # 获取 cookies
        cookies = ctx.cookies()
        temu_cookies = [c for c in cookies if 'temu.com' in c.get('domain','') or 'kuajingmaihuo.com' in c.get('domain','')]
        
        result = {
            "store": store_name,
            "mallId": mall_id,
            "browserId": browser_id,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "product_stats": products,
            "api_count": len(api_responses),
            "non_phantom_endpoints": [k for k in api_responses.keys() if "phantom" not in k.lower()],
            "cookies_count": len(temu_cookies)
        }
        
        page.close()
        browser.close()
        return result

def main():
    # 1. 从数据库获取所有 browser IDs
    db_path = '/mnt/c/Users/Administrator/AppData/Roaming/BitBrowser/db.sqlite'
    os.system(f'cp "{db_path}" /tmp/bb_batch.db')
    conn = sqlite3.connect('/tmp/bb_batch.db')
    cur = conn.cursor()
    cur.execute('SELECT DISTINCT browser_id FROM browser_persistent_data WHERE type="BOUNDS"')
    browser_ids = [r[0] for r in cur.fetchall()]
    conn.close()
    
    log(f"📋 共 {len(browser_ids)} 个浏览器环境")
    
    # 2. 清除之前的端口转发
    clear_all_port_forwarding()
    
    # 3. 逐店处理
    results = []
    success_count = 0
    fail_count = 0
    
    for i, bid in enumerate(browser_ids):
        log(f"\n{'='*50}")
        log(f"🏪 [{i+1}/{len(browser_ids)}] 正在处理 browser_id: {bid[:12]}...")
        
        # 打开浏览器
        try:
            resp = requests.post(f"{API}/browser/open", json={"id": bid}, timeout=15)
            data = resp.json()
            if not data.get("success"):
                log(f"  ❌ 打开失败: {data.get('msg','?')}")
                fail_count += 1
                continue
            
            port = data["data"]["http"].split(":")[1]
            store_name = data["data"].get("name", "?")
            log(f"  ✅ 已打开: {store_name} (端口: {port})")
            
            # 设置端口转发
            setup_port_forward(port)
            
            # 等待 CDP 就绪
            if not wait_for_cdp(WIN_HOST, int(port)):
                log(f"  ❌ CDP 端口 {port} 未能就绪")
                fail_count += 1
                # 关闭
                requests.post(f"{API}/browser/close", json={"id": bid}, timeout=5)
                continue
            
            # 提取数据
            result = extract_store_data(int(port), bid)
            
            if result:
                # 保存结果
                safe_name = result["store"].replace("/", "-").replace("\\", "-") or f"store_{i+1}"
                output_file = os.path.join(OUTPUT_DIR, f"{safe_name}_data.json")
                with open(output_file, "w", encoding="utf-8") as f:
                    json.dump(result, f, ensure_ascii=False, indent=2)
                
                results.append(result)
                success_count += 1
                log(f"  ✅ 数据已保存: {output_file}")
                log(f"     SKC: {result['product_stats'].get('skcCount',0)}个 | SKU: {result['product_stats'].get('skuCount',0)}个")
            else:
                fail_count += 1
                log(f"  ❌ 数据提取失败")
            
            # 关闭浏览器
            time.sleep(1)
            try:
                requests.post(f"{API}/browser/close", json={"id": bid}, timeout=5)
                log(f"  🔒 已关闭")
            except:
                pass
            
            # 清理端口转发
            clear_all_port_forwarding()
            
        except Exception as e:
            log(f"  ❌ 处理出错: {e}")
            fail_count += 1
            try:
                requests.post(f"{API}/browser/close", json={"id": bid}, timeout=5)
            except:
                pass
            clear_all_port_forwarding()
        
        # 店与店之间留出间隔
        time.sleep(2)
    
    # 4. 总结
    log(f"\n{'='*50}")
    log(f"📊 批量提取完成!")
    log(f"✅ 成功: {success_count}")
    log(f"❌ 失败: {fail_count}")
    log(f"📁 数据目录: {OUTPUT_DIR}")
    
    # 生成汇总
    summary = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_stores": len(browser_ids),
        "success": success_count,
        "fail": fail_count,
        "stores": []
    }
    
    for r in results:
        summary["stores"].append({
            "name": r["store"],
            "mallId": r["mallId"],
            "skcCount": r["product_stats"].get("skcCount", 0),
            "skuCount": r["product_stats"].get("skuCount", 0),
            "apiCount": r["api_count"],
            "timestamp": r["timestamp"]
        })
    
    summary_file = os.path.join(OUTPUT_DIR, "_summary.json")
    with open(summary_file, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    log(f"📄 汇总已保存: {summary_file}")

if __name__ == "__main__":
    main()
