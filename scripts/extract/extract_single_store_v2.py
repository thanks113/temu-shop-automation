#!/usr/bin/env python3
"""
Temu 单店全量数据提取脚本 —— 完善版 v2

提取一个店铺的所有商品数据（全部页面），包括：
  - SKC 级信息（类目、图片、JIT/VMI）
  - SKU 级详情（尺码颜色、价格、ID）
  - 销售数据（今日/近7天/近30天）
  - 库存数据

用法:
  python3 extract_single_store.py --store xinlongtong
  python3 extract_single_store.py --bid 5fc8a71597bd4f8495c898d88a8ff502
  python3 extract_single_store.py --all               # 所有store（先single验证）
"""

import requests, json, time, os, sys, subprocess, re, csv
from datetime import datetime
from playwright.sync_api import sync_playwright

# ========== 配置 ==========
API = "http://172.19.160.1:54345"
WIN_HOST = "172.19.160.1"
OUTPUT_DIR = "/home/hermes/temu-automation/data_v3"  # 新版数据
MAX_PAGES = 999  # 不限制页数，全部抓取
PAGE_WAIT = 5     # 翻页等待秒数
NAV_TIMEOUT = 45  # 页面加载超时
RETRY_OPEN = 2    # 打开浏览器的重试次数

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ========== 店铺映射 ==========
STORES = [
    {"name": "云顶", "bid": "0229e004f240424e822377ebddb64e15", "mall_name": "yundingmaoyi"},
    {"name": "隆壹", "bid": "025590901ec14264b9ee116a51068cc6", "mall_name": "longyinvxie"},
    {"name": "翊萱", "bid": "065de5c7787b42fabe6e943b992bb693", "mall_name": "yixuashisxuan"},
    {"name": "星瑜", "bid": "0ac75d5516bc40d0b63a725153fd96e6", "mall_name": "Xingyunvxie"},
    {"name": "温州煌耀", "bid": "209c33202e8d4de58d74d9604733bb0f", "mall_name": "huangyaonvxie"},
    {"name": "芭诗", "bid": "22fba0a580e94e1ab9dd63c566abb8fe", "mall_name": "bashinvxie"},
    {"name": "一元", "bid": "23f2c3a5fa514724887ecabef1e3e8f7", "mall_name": "yiyuanshangmao"},
    {"name": "彦朵", "bid": "28439d6d4e4a421a8e9a27f0c122cd0f", "mall_name": "Yanduo"},
    {"name": "凯途", "bid": "2cf4bff928e6438fb681e755aa028bd1", "mall_name": "Kaitunvxie"},
    {"name": "安瑜", "bid": "407d0df3ddc9463db34b22d306e60b43", "mall_name": "Anyunvxie"},
    {"name": "蓝弧", "bid": "52f7b7162dab44b09687bc847495b5a2", "mall_name": "Lanhuxieye"},
    {"name": "践邺", "bid": "5f45ce98058448febc3f238b18c5ce8a", "mall_name": "Jianyenvxie"},
    {"name": "芯隆一店", "bid": "5fc8a71597bd4f8495c898d88a8ff502", "mall_name": "xinlongtong"},
    {"name": "靖宸", "bid": "72428071ed9641fea01be28fa6c92118", "mall_name": "jingchengnvxie"},
    {"name": "曜泽", "bid": "7ad21efa28504e0d9f19049715d6eeb8", "mall_name": "Yaoyenvxie"},
    {"name": "涵灏", "bid": "8021648c927446a0bc8ac0fdaded8fc9", "mall_name": "Hanyingnvxie"},
    {"name": "怡隆", "bid": "87006ac5583043d8b2540c20e455d0b2", "mall_name": "yilongnvxie"},
    {"name": "宸源", "bid": "889192ffedf64c42aca37c3b8a25c3b7", "mall_name": "Chegnyuan"},
    {"name": "隆济", "bid": "9290774024f24f8d8d3820930afcecfa", "mall_name": "longjimaoyi"},
    {"name": "骏驰", "bid": "9e96305ad9fe44c59141e382ca57e4cf", "mall_name": "JUNchinvxie"},
    {"name": "广汇", "bid": "e42d94ee7d624c5aaa8895f401bdf899", "mall_name": "yunbunvxie"},
    {"name": "浩泽", "bid": "e49f86e467a640f793030a690b7af377", "mall_name": "Haozenvxie"},
]


def log(msg):
    t = datetime.now().strftime("%H:%M:%S")
    print(f"[{t}] {msg}", flush=True)


def port_forward(port):
    subprocess.run(
        ['/mnt/c/Windows/System32/cmd.exe', '/c',
         f'netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport={port} connectaddress=127.0.0.1 connectport={port}'],
        capture_output=True, timeout=5)


def port_forward_clear():
    subprocess.run(
        ['/mnt/c/Windows/System32/cmd.exe', '/c', 'netsh interface portproxy reset'],
        capture_output=True, timeout=5)


def wait_for_cdp(host, port, max_wait=30):
    """等待 CDP 端口可用"""
    for i in range(max_wait):
        try:
            r = requests.get(f"http://{host}:{port}/json/version", timeout=3)
            if r.status_code == 200:
                return True
        except:
            pass
        time.sleep(1)
    return False


def extract_single_store(store_info, pages_to_get=MAX_PAGES):
    """提取一个店铺的所有数据"""
    name = store_info["name"]
    bid = store_info["bid"]
    mall_name = store_info.get("mall_name", "?")
    
    log(f"▶ 开始提取: {name} ({mall_name}) bid={bid[:12]}...")
    
    # ---- 1. 打开浏览器 ----
    for attempt in range(RETRY_OPEN):
        resp = requests.post(f"{API}/browser/open", json={"id": bid}, timeout=15)
        data = resp.json()
        if data.get("success"):
            break
        log(f"   ⚠ 打开浏览器失败(尝试{attempt+1}): {data}")
        time.sleep(3)
    else:
        log(f"   ❌ 无法打开浏览器，跳过")
        return None
    
    http_url = data["data"]["http"]
    port = http_url.split(":")[1]
    store_display = data["data"].get("name", name)
    log(f"   🔗 CDP 端口: {port}, 名称: {store_display}")
    
    # ---- 2. 端口转发 ----
    port_forward(port)
    if not wait_for_cdp(WIN_HOST, port, 20):
        log("   ❌ CDP 端口不可用，跳过")
        requests.post(f"{API}/browser/close", json={"id": bid}, timeout=3)
        port_forward_clear()
        return None
    
    # ---- 3. Playwright CDP 连接 ----
    try:
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(f"http://{WIN_HOST}:{port}")
            if not browser.contexts:
                log("   ⚠ 无现有 contexts，使用默认 CDP session")
                ctx = browser.new_context() if browser.contexts else None
                page = ctx.new_page() if ctx else None
                if not page:
                    log("   ❌ 无法创建页面")
                    browser.close()
                    return None
            else:
                ctx = browser.contexts[0]
                page = ctx.new_page()
            
            # ---- 4. 导航到销售管理页面 ----
            log("   🌐 导航到销售管理页面...")
            try:
                page.goto(
                    "https://agentseller.temu.com/stock/fully-mgt/sale-manage/main",
                    wait_until="domcontentloaded", timeout=NAV_TIMEOUT * 1000
                )
            except Exception as e:
                log(f"   ⚠ 导航超时但继续: {e}")
            
            # 等待页面加载
            log("   ⏳ 等待页面渲染...")
            page.wait_for_timeout(12000)
            
            # ---- 5. 获取店铺信息 ----
            store_info_data = {"name": store_display, "mall_name": mall_name}
            try:
                user_info = page.evaluate(
                    """() => {
                        return fetch('/api/seller/auth/userInfo')
                            .then(r => r.json())
                            .catch(() => null);
                    }"""
                )
                if user_info and user_info.get("success"):
                    malls = user_info.get("result", {}).get("mallList", [])
                    for m in malls:
                        if m.get("managedType") == 0:  # 全托管
                            store_info_data["mall_name"] = m.get("mallName", mall_name)
                            store_info_data["mall_id"] = m.get("mallId", "")
                            break
            except Exception as e:
                log(f"   ⚠ 获取userInfo失败: {e}")
            
            # ---- 6. 点击"今日"筛选 ----
            log("   🔘 点击「今日」筛选...")
            clicked_today = page.evaluate("""() => {
                for (const el of document.querySelectorAll('span, th, div, button')) {
                    if (el.innerText?.trim() === '今日' && el.offsetParent !== null) {
                        el.click();
                        return true;
                    }
                }
                return false;
            }""")
            if clicked_today:
                log("   ✅ 已点击「今日」")
                page.wait_for_timeout(5000)
            else:
                log("   ⚠ 未找到「今日」按钮，继续")
            
            # ---- 7. 获取总页数 ----
            total_pages = page.evaluate("""() => {
                const items = document.querySelectorAll('li');
                let maxPage = 0;
                for (const item of items) {
                    const text = item.innerText?.trim();
                    if (/^\\d+$/.test(text) && item.className.includes('PGT_pagerItem')) {
                        const n = parseInt(text);
                        if (n > maxPage) maxPage = n;
                    }
                }
                return maxPage;
            }""")
            log(f"   📄 总页数: {total_pages}")
            
            pages_to_get = min(pages_to_get, total_pages) if total_pages > 0 else 1
            if pages_to_get < 1:
                pages_to_get = 1
            
            # ---- 8. 逐页提取 ----
            all_products = []
            found_skc_ids = set()
            
            for pg in range(1, pages_to_get + 1):
                if pg > 1:
                    log(f"   📄 翻到第 {pg}/{pages_to_get} 页...")
                    clicked = page.evaluate(f"""pg => {{
                        const items = document.querySelectorAll('li');
                        for (const item of items) {{
                            if (item.innerText?.trim() === String(pg) &&
                                item.className.includes('PGT_pagerItem')) {{
                                item.click();
                                return true;
                            }}
                        }}
                        return false;
                    }}""", pg)
                    
                    if not clicked:
                        log(f"   ⚠ 翻到第 {pg} 页失败，停止翻页")
                        break
                    page.wait_for_timeout(PAGE_WAIT * 1000)
                
                # ---- 8a. 从 jtkjSaleOrderLabelData 提取 ----
                try:
                    jtkj_data = page.evaluate(
                        "() => JSON.parse(JSON.stringify(window.jtkjSaleOrderLabelData || []))"
                    )
                except Exception:
                    jtkj_data = []
                
                # ---- 8b. 也从 jtkjSkuGoodsData 提取 (可能有额外字段) ----
                try:
                    sku_goods = page.evaluate(
                        "() => JSON.parse(JSON.stringify(window.jtkjSkuGoodsData || []))"
                    )
                except Exception:
                    sku_goods = []
                
                new_count = 0
                for item in jtkj_data:
                    skc_id = item.get("productSkcId")
                    if skc_id and skc_id not in found_skc_ids:
                        found_skc_ids.add(skc_id)
                        all_products.append(item)
                        new_count += 1
                
                # 也尝试从 DOM 文本补漏
                if not jtkj_data:
                    log(f"   ⚠ jtkj 数据为空，尝试 DOM 提取")
                    body_text = page.evaluate("() => document.body.innerText")
                    skc_ids_in_text = list(dict.fromkeys(
                        re.findall(r'SKC[：:]\s*(\d+)', body_text)
                    ))
                    for sid in skc_ids_in_text:
                        if sid not in found_skc_ids:
                            found_skc_ids.add(sid)
                            all_products.append({
                                "productSkcId": sid,
                                "_source": "dom_fallback"
                            })
                            new_count += 1
                
                log(f"   ✅ 第 {pg} 页: jtkj={len(jtkj_data)}条, 新增SKC={new_count}, 累计={len(all_products)}")
                
                # 如果该页没有 jtkj 数据、也没有 DOM 数据，可能页面加载有问题
                if not jtkj_data and not sku_cids_from_dom:
                    log(f"   ⚠ 第 {pg} 页无数据，可能已翻到尽头")
                    # 再等一等试试
                    page.wait_for_timeout(3000)
                    # 检查当前是否还在正确页面
                    current_page = page.evaluate("""() => {
                        const items = document.querySelectorAll('li');
                        for (const item of items) {
                            if (item.className.includes('PGT_pagerItemActive')) {
                                return item.innerText?.trim();
                            }
                        }
                        return null;
                    }""")
                    if current_page and current_page != str(pg):
                        log(f"   ⚠ 实际在 {current_page} 页，不是目标 {pg} 页，停止翻页")
                        break
            
            # ---- 9. 汇总统计 ----
            total_sku_count = 0
            jit_count = 0
            vmi_count = 0
            prices = []
            sku_entries = []
            
            for p in all_products:
                sku_list = p.get("skuQuantityDetailList", [])
                total_sku_count += len(sku_list)
                
                settlement = p.get("settlementType", 1)
                if settlement == 2:
                    jit_count += 1
                    # 检查 JIT 自动关闭倒计时
                    jit_countdown = p.get("autoCloseJitCountDown", 0)
                    if jit_countdown and jit_countdown > 0:
                        pass  # 记录JIT信息
                else:
                    vmi_count += 1
                
                for sku in sku_list:
                    price = sku.get("supplierPrice")
                    if price:
                        prices.append(float(price) / 100)
                    
                    sku_entries.append({
                        "productSkcId": p.get("productSkcId"),
                        "productName": p.get("productName", ""),
                        "category": p.get("category", ""),
                        "productSkcPicture": p.get("productSkcPicture", ""),
                        "settlementType": settlement,
                        "skuId": sku.get("productSkuId"),
                        "skuClass": sku.get("className", ""),
                        "currency": sku.get("currencyType", "CNY"),
                        "price": float(sku.get("supplierPrice", 0)) / 100 if sku.get("supplierPrice") else 0,
                        "originalPrice": float(sku.get("originSupplierPrice", 0)) / 100 if sku.get("originSupplierPrice") else None,
                        "status": sku.get("supplierSkuStatusDesc", ""),
                    })
            
            # ---- 10. 保存数据 ----
            result = {
                "store": store_display,
                "mall_name": store_info_data.get("mall_name", mall_name),
                "mall_id": store_info_data.get("mall_id", ""),
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "extract_info": {
                    "total_pages": total_pages,
                    "pages_extracted": min(pg, pages_to_get),
                    "total_skc": len(all_products),
                    "total_sku": total_sku_count,
                    "jit_skc": jit_count,
                    "vmi_skc": vmi_count,
                    "price_min": min(prices) if prices else 0,
                    "price_max": max(prices) if prices else 0,
                    "price_avg": round(sum(prices) / len(prices), 2) if prices else 0,
                },
                "products": all_products,
            }
            
            # 写 JSON
            safe_name = re.sub(r'[\\/:*?"<>|]', '_', store_display)
            json_path = os.path.join(OUTPUT_DIR, f"{safe_name}_full.json")
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            
            # 写 CSV（SKU 级别明细）
            csv_path = os.path.join(OUTPUT_DIR, f"{safe_name}_skus.csv")
            if sku_entries:
                fieldnames = list(sku_entries[0].keys())
                with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                    writer.writerows(sku_entries)
            
            log(f"   💾 保存: {json_path}")
            if sku_entries:
                log(f"   💾 CSV: {csv_path} ({len(sku_entries)}行)")
            
            info = result["extract_info"]
            log(f"   📊 {store_display}: {info['total_skc']} SKC, {info['total_sku']} SKU, "
                f"JIT={info['jit_skc']}, VMI={info['vmi_skc']}, "
                f"价格¥{info['price_min']}~{info['price_max']}")
            
            page.close()
            browser.close()
    
    except Exception as e:
        log(f"   ❌ 异常: {e}")
        try:
            browser.close()
        except:
            pass
        result = None
    
    finally:
        # ---- 11. 关闭浏览器 + 清理端口 ----
        try:
            requests.post(f"{API}/browser/close", json={"id": bid}, timeout=5)
        except:
            pass
        port_forward_clear()
    
    return result


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Temu 单店全量数据提取 v2")
    parser.add_argument("--store", help="店铺名称（如 xinlongtong、芯隆一店）")
    parser.add_argument("--bid", help="浏览器 ID")
    parser.add_argument("--pages", type=int, default=MAX_PAGES, help="最多提取页数")
    parser.add_argument("--all", action="store_true", help="提取全部 22 家店铺")
    args = parser.parse_args()
    
    if args.all:
        targets = STORES
    elif args.bid:
        targets = [s for s in STORES if s["bid"] == args.bid] or [{"name": args.bid[:8], "bid": args.bid}]
    elif args.store:
        targets = [s for s in STORES if args.store.lower() in s["name"].lower() or args.store.lower() in s["mall_name"].lower()]
        if not targets:
            targets = [{"name": args.store, "bid": args.store}]
    else:
        parser.print_help()
        print("\n💡 示例:")
        print("  python3 extract_single_store.py --store 芯隆一店")
        print("  python3 extract_single_store.py --bid 5fc8a71597bd4f8495c898d88a8ff502")
        print("  python3 extract_single_store.py --all")
        return
    
    log(f"🎯 目标店铺: {[t['name'] for t in targets]}")
    log(f"📄 每店最多 {args.pages} 页")
    log(f"📁 输出目录: {OUTPUT_DIR}")
    
    all_results = []
    for i, store in enumerate(targets):
        log(f"\n{'='*60}")
        log(f"  [{i+1}/{len(targets)}] {store['name']}")
        log(f"{'='*60}")
        
        result = extract_single_store(store, args.pages)
        if result:
            all_results.append(result)
        log(f"  ⏱  等待 3 秒..." if not args.all else "")
        time.sleep(3)
    
    # 汇总
    if all_results:
        summary = {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "total_stores": len(all_results),
            "stores": []
        }
        total_skc = total_sku = 0
        for r in all_results:
            info = r["extract_info"]
            summary["stores"].append({
                "name": r["store"],
                "mall_name": r["mall_name"],
                "pages": info["pages_extracted"],
                "skc": info["total_skc"],
                "sku": info["total_sku"],
                "jit": info["jit_skc"],
                "vmi": info["vmi_skc"],
                "price": f"¥{info['price_min']}~¥{info['price_max']}",
            })
            total_skc += info["total_skc"]
            total_sku += info["total_sku"]
        
        summary["total_skc"] = total_skc
        summary["total_sku"] = total_sku
        
        sum_path = os.path.join(OUTPUT_DIR, "_summary.json")
        with open(sum_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
        
        log(f"\n{'='*60}")
        log(f"✅ 完成！共 {len(all_results)} 家店")
        log(f"   总 SKC: {total_skc}, 总 SKU: {total_sku}")
        log(f"   汇总: {sum_path}")
    
    return all_results


if __name__ == "__main__":
    main()
