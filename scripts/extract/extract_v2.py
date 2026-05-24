#!/usr/bin/env python3
"""
Temu 自动化数据提取 v2
Python编排 + PowerShell执行CDP
"""
import subprocess, json, time, re, os, base64
from datetime import datetime

# ====== 工具函数 ======

def ps(script, timeout=60):
    """执行PowerShell脚本并返回stdout"""
    ps_bytes = script.encode('utf-16-le')
    encoded = base64.b64encode(ps_bytes).decode()
    result = subprocess.run(
        ["powershell.exe", "-EncodedCommand", encoded],
        capture_output=True, timeout=timeout
    )
    return result.stdout.decode('utf-8', errors='replace')

def bb_api(endpoint, data=None):
    """调用Bitbrowser API (从Windows侧)"""
    if data is None: data = {}
    json_str = json.dumps(data, ensure_ascii=False)
    script = f'''
$json = '{json_str}'
[System.IO.File]::WriteAllText("C:\\Users\\Public\\bb_api.json", $json, [System.Text.Encoding]::UTF8)
$r = curl.exe -s -X POST "http://127.0.0.1:54345{endpoint}" -H "Content-Type: application/json" -d "@C:\\Users\\Public\\bb_api.json"
Write-Host $r
'''
    text = ps(script, timeout=30)
    start = text.find('{')
    if start < 0: return None
    end = text.rfind('}') + 1
    try: return json.loads(text[start:end])
    except: return None

def cdp_get(port, path):
    """通过PowerShell执行CDP HTTP GET"""
    script = f'curl.exe -s "http://127.0.0.1:{port}{path}"'
    return ps(script, timeout=10)

def cdp_put(port, path, query=""):
    """通过PowerShell执行CDP HTTP PUT"""
    import urllib.parse
    if query:
        script = f'curl.exe -s -X PUT "http://127.0.0.1:{port}{path}?{query}"'
    else:
        script = f'curl.exe -s -X PUT "http://127.0.0.1:{port}{path}"'
    return ps(script, timeout=15)

def cdp_eval(port, tab_id, js):
    """通过CDP WebSocket执行JavaScript"""
    js_escaped = js.replace('"', '\\"').replace("'", "\\'")
    script = f'''
$tabId="{tab_id}";$p={port}
Add-Type -AssemblyName System.Net.WebSockets
$ws=[System.Net.WebSockets.ClientWebSocket]::new()
$ws.ConnectAsync([System.Uri]"ws://127.0.0.1:$p/devtools/page/$tabId",[System.Threading.CancellationToken]::None).Wait(5000)
if($ws.State -eq 'Open'){{
$j="{{""id"":1,""method"":""Runtime.evaluate"",""params"":{{""expression"":""{js_escaped}"",""returnByValue"":true}}}}"
$b=[System.Text.Encoding]::UTF8.GetBytes($j)
$ws.SendAsync([System.ArraySegment[byte]]::new($b),[System.Net.WebSockets.WebSocketMessageType]::Text,$true,[System.Threading.CancellationToken]::None).Wait(3000)
Start-Sleep -Seconds 5
$buf=New-Object byte[] 500000;$sb=New-Object System.Text.StringBuilder
do{{$recv=$ws.ReceiveAsync([System.ArraySegment[byte]]::new($buf),[System.Threading.CancellationToken]::None);$recv.Wait(10000);[void]$sb.Append([System.Text.Encoding]::UTF8.GetString($buf,0,$recv.Result.Count))}}while(-not$recv.Result.EndOfMessage)
$r=$sb.ToString();$idx=$r.IndexOf('"value"')
if($idx-ge0){{
$s=$r.IndexOf('"',$idx+8)+1;$e=$s;$esc=$false
while($e-lt$r.Length){{if($esc){{$esc=$false}}elseif($r[$e]-eq'\\'){{$esc=$true}}elseif($r[$e]-eq'"'){{break}};$e++}}
Write-Host $r.Substring($s,$e-$s)
}}
$ws.Dispose()
}}'''
    text = ps(script, timeout=25)
    # Parse value field
    idx = text.find('"value"')
    if idx < 0: return text
    s = text.find('"', idx+8)
    if s < 0: return text
    s += 1; e = s; esc = False
    while e < len(text):
        if esc: esc = False
        elif text[e] == '\\': esc = True
        elif text[e] == '"': break
        e += 1
    val = text[s:e]
    val = val.replace('\\n', '\n').replace('\\t', '\t').replace('\\r', '').replace('\\"', '"').replace('\\\\', '\\')
    val = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), val)
    return val

def find_tab(tabs_json, keyword):
    """在CDP tabs列表中查找匹配的tab"""
    ids = re.findall(r'"id"\s*:\s*"([^"]*)"', tabs_json)
    urls = re.findall(r'"url"\s*:\s*"([^"]*)"', tabs_json)
    titles = re.findall(r'"title"\s*:\s*"([^"]*)"', tabs_json)
    for tid, url, title in zip(ids, urls, titles):
        t = re.sub(r'\\u[0-9a-fA-F]{4}', '', title)
        if keyword in url or keyword in t:
            return tid
    return None

# ====== 主提取函数 ======

def extract_one_store(browser_id, store_name, output_dir):
    """提取一家店铺的所有数据"""
    today = datetime.now().strftime('%Y-%m-%d')
    os.makedirs(output_dir, exist_ok=True)
    
    print(f"\n{'='*60}")
    print(f"  提取: {store_name}")
    
    # 1. 打开浏览器
    print(f"  [1/5] 打开浏览器...")
    result = bb_api("/browser/open", {"id": browser_id, "headless": False})
    if not result or not result.get('success'):
        print(f"  ❌ 打开失败: {result}")
        return None
    
    ws_url = result['data']['ws']
    cdp_port = ws_url.split(':')[2].split('/')[0]
    print(f"  ✅ CDP端口: {cdp_port}")
    time.sleep(5)
    
    # 2. 导航到Temu销售管理页
    print(f"  [2/5] 打开Temu销售管理...")
    import urllib.parse
    cdp_put(cdp_port, "/json/new", f"url={urllib.parse.quote('https://agentseller.temu.com/stock/fully-mgt/sale-manage/main')}")
    time.sleep(8)
    
    tabs = cdp_get(cdp_port, "/json")
    tab_id = find_tab(tabs, 'agentseller')
    if not tab_id:
        print(f"  ❌ 找不到Temu页面")
        return None
    print(f"  ✅ 页面已加载")
    
    # 3. 提取销售管理数据
    print(f"  [3/5] 提取销售数据...")
    page_text = cdp_eval(cdp_port, tab_id, "document.body.innerText")
    skcs = re.findall(r'SKC[：:]\s*(\d+)', page_text)
    spus = list(set(re.findall(r'SPU[：:]\s*(\d+)', page_text)))
    print(f"  SKC: {len(skcs)}, SPU: {len(spus)}")
    
    # 4. 提取品质看板
    print(f"  [4/5] 提取品质看板...")
    cdp_put(cdp_port, "/json/new", f"url={urllib.parse.quote('https://agentseller.temu.com/main/quality/dashboard')}")
    time.sleep(8)
    tabs2 = cdp_get(cdp_port, "/json")
    q_tab = find_tab(tabs2, 'quality')
    
    quality_data = {}
    if q_tab:
        q_text = cdp_eval(cdp_port, q_tab, "document.body.innerText")
        rate_m = re.search(r'近90天品质售后率\s*([\d.]+%)', q_text)
        score_m = re.search(r'近90天店铺评价均分\s*([\d.]+)', q_text)
        quality_data['rate'] = rate_m.group(1) if rate_m else 'N/A'
        quality_data['score'] = score_m.group(1) if score_m else 'N/A'
        print(f"  品质售后率: {quality_data['rate']}")
        print(f"  评价均分: {quality_data['score']}")
    
    # 5. 提取违规数据
    print(f"  [5/5] 提取违规数据...")
    cdp_put(cdp_port, "/json/new", f"url={urllib.parse.quote('https://agentseller.temu.com/govern/offending-appeal-quick')}")
    time.sleep(8)
    tabs3 = cdp_get(cdp_port, "/json")
    v_tab = find_tab(tabs3, 'offending')
    
    violation_count = 0
    if v_tab:
        v_text = cdp_eval(cdp_port, v_tab, "document.body.innerText")
        total_m = re.search(r'共有\s*(\d+)\s*条', v_text)
        if total_m: violation_count = int(total_m.group(1))
        print(f"  违规记录: {violation_count}条")
    
    # 关闭
    bb_api("/browser/close", {"id": browser_id})
    
    result = {
        "store": store_name,
        "date": today,
        "skc_count": len(skcs),
        "spu_count": len(spus),
        "quality_rate": quality_data.get('rate', 'N/A'),
        "quality_score": quality_data.get('score', 'N/A'),
        "violation_count": violation_count,
        "status": "success"
    }
    
    print(f"  ✅ 完成!")
    return result

# ====== 主程序 ======
if __name__ == '__main__':
    # 获取环境列表
    print("获取环境列表...")
    browsers = bb_api("/browser/list", {"page": 1, "pageSize": 25})
    if browsers and browsers.get('success'):
        for b in browsers['data']['list']:
            name = b.get('name', '?')
            bid = b.get('id', '?')
            print(f"  {name:30s} ID:{bid[:20]}...")
    else:
        print("获取列表失败")
    
    print(f"\n{'='*60}")
    print("先跑芯隆一店测试")
    print(f"{'='*60}")
    
    result = extract_one_store(
        browser_id="5fc8a71597bd4f8495c898d88a8ff502",
        store_name="芯隆一店xinlongtong",
        output_dir="/mnt/e/temu店铺数据/芯隆一店xinlongtong"
    )
    
    if result:
        print(f"\n{'='*60}")
        print("  提取结果:")
        for k, v in result.items():
            print(f"    {k}: {v}")
        print(f"{'='*60}")
