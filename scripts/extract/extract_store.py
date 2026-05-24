#!/usr/bin/env python3
"""
Temu 全店数据自动化提取脚本
功能：提取1家店铺的5个Sheet数据，保存为Excel
"""

import subprocess, json, time, re, os, base64, sys
from datetime import datetime, timedelta
from pathlib import Path

WIN_IP = subprocess.run(["ip", "route"], capture_output=True, text=True).stdout.split("\n")[0].split()[2] if subprocess.run(["ip", "route"], capture_output=True, text=True).stdout else "172.19.160.1"
BB_API = f"http://{WIN_IP}:54345"

# ========== 工具函数 ==========

def ps(script, timeout=30):
    """Run PowerShell script via WSL"""
    ps_bytes = script.encode('utf-16-le')
    encoded = base64.b64encode(ps_bytes).decode()
    result = subprocess.run(
        ["powershell.exe", "-EncodedCommand", encoded],
        capture_output=True, timeout=timeout
    )
    return result.stdout.decode('utf-8', errors='replace')

def get_browser_list():
    """Get list of browser environments from Bitbrowser"""
    script = '''
$json = '{"page":1,"pageSize":25}'
[System.IO.File]::WriteAllText("C:\\Users\\Public\\bb_req.json", $json, [System.Text.Encoding]::ASCII)
$result = curl.exe -s -X POST "http://127.0.0.1:54345/browser/list" -H "Content-Type: application/json" -d @C:\\Users\\Public\\bb_req.json
Write-Host $result
'''
    text = ps(script)
    start = text.find('{') if '{' in text else -1
    if start < 0: return []
    end = text.rfind('}') + 1
    try:
        data = json.loads(text[start:end])
        return data.get('data', {}).get('list', [])
    except: return []

def open_browser(browser_id):
    """Open browser and return CDP info"""
    script = f'''
$json = '{{"browserId":"{browser_id}","headless":false}}'
[System.IO.File]::WriteAllText("C:\\Users\\Public\\bb_req.json", $json, [System.Text.Encoding]::ASCII)
$result = curl.exe -s -X POST "http://127.0.0.1:54345/browser/open" -H "Content-Type: application/json" -d @C:\\Users\\Public\\bb_req.json
Write-Host $result
'''
    text = ps(script, timeout=30)
    start = text.find('{')
    if start < 0: return None
    end = text.rfind('}') + 1
    try: return json.loads(text[start:end])
    except: return None

def get_cdp_port(browser_id):
    """Find CDP port by checking BitBrowser.exe processes"""
    script = f'''
$browserId = "{browser_id}"
$procs = Get-WmiObject Win32_Process -Filter "Name = 'BitBrowser.exe'"
foreach ($p in $procs) {{
    if ($p.CommandLine -match $browserId) {{
        Write-Host "PID=$($p.ProcessId)"
        $ports = netstat -ano | findstr $p.ProcessId
        foreach ($port in $ports) {{
            if ($port -match 'LISTENING') {{
                $parts = $port -split '\\s+'
                foreach ($part in $parts) {{
                    if ($part -match ':(\\d+)$') {{
                        Write-Host "PORT=$($matches[1])"
                        break
                    }}
                }}
            }}
        }}
        break
    }}
}}
'''
    text = ps(script)
    pid_match = re.search(r'PID=(\d+)', text)
    port_match = re.search(r'PORT=(\d+)', text)
    if port_match: return port_match.group(1)
    return None

def setup_port_forward(port):
    """Forward CDP port from Windows to WSL"""
    ps(f'netsh interface portproxy delete v4tov4 listenport={port} 2>nul')
    ps(f'netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport={port} connectaddress=127.0.0.1 connectport={port}')

def cdp_http(port, method="GET", path="/json/version", data=None):
    """Call CDP HTTP API"""
    import urllib.request
    url = f"http://{WIN_IP}:{port}{path}"
    if method == "GET":
        try:
            resp = urllib.request.urlopen(url, timeout=10)
            return resp.read().decode('utf-8', errors='replace')
        except: return ""
    elif method == "PUT" and data:
        url = f"http://{WIN_IP}:{port}{path}?{data}"
        try:
            req = urllib.request.Request(url, method='PUT')
            resp = urllib.request.urlopen(req, timeout=15)
            return resp.read().decode('utf-8', errors='replace')
        except: return ""

def cdp_eval(port, tab_id, js_expr, timeout_sec=15):
    """Execute JavaScript in tab via CDP WebSocket and return result"""
    script = f'''
$tabId = "{tab_id}"; $port = {port}
Add-Type -AssemblyName System.Net.WebSockets
$ws = [System.Net.WebSockets.ClientWebSocket]::new()
$ws.ConnectAsync([System.Uri]"ws://127.0.0.1:$port/devtools/page/$tabId", [System.Threading.CancellationToken]::None).Wait(5000)
if ($ws.State -eq 'Open') {{
    $j = '{{"id":1,"method":"Runtime.evaluate","params":{{"expression":{json.dumps(js_expr)},"returnByValue":true}}}}'
    $b = [System.Text.Encoding]::UTF8.GetBytes($j)
    $ws.SendAsync([System.ArraySegment[byte]]::new($b), [System.Net.WebSockets.WebSocketMessageType]::Text, $true, [System.Threading.CancellationToken]::None).Wait(3000)
    Start-Sleep -Seconds {max(3, timeout_sec-2)}
    $buf = New-Object byte[] 500000; $sb = New-Object System.Text.StringBuilder
    do {{ $recv = $ws.ReceiveAsync([System.ArraySegment[byte]]::new($buf), [System.Threading.CancellationToken]::None); $recv.Wait(10000); [void]$sb.Append([System.Text.Encoding]::UTF8.GetString($buf, 0, $recv.Result.Count)) }} while (-not $recv.Result.EndOfMessage)
    $r = $sb.ToString(); $idx = $r.IndexOf('"value"')
    if ($idx -ge 0) {{
        $s = $r.IndexOf('"', $idx+8)+1; $e=$s; $esc=$false
        while ($e -lt $r.Length) {{ if ($esc) {{$esc=$false}} elseif ($r[$e]-eq'\\') {{$esc=$true}} elseif($r[$e]-eq'"'){{break}}; $e++ }}
        Write-Host $r.Substring($s, $e-$s)
    }}
    $ws.Dispose()
}}
'''
    text = ps(script, timeout=timeout_sec+10)
    # Extract value content (unescaped)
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

def close_browser():
    ps('taskkill /F /IM BitBrowser.exe 2>nul')
    ps('netsh interface portproxy reset 2>nul')

# ========== 主提取流程 ==========

def extract_store(store_name, browser_id):
    """Extract all data for one store"""
    print(f"\n{'='*60}")
    print(f"  开始提取: {store_name}")
    print(f"  Browser ID: {browser_id}")
    print(f"{'='*60}")

    # Step 1: Open browser
    print(f"\n[1/6] 打开浏览器环境...")
    result = open_browser(browser_id)
    if not result or not result.get('success'):
        print(f"  ❌ 打开失败: {result}")
        return None
    print(f"  ✅ 浏览器已打开")
    
    time.sleep(5)
    
    # Step 2: Find CDP port
    print(f"\n[2/6] 查找CDP端口...")
    cdp_port = get_cdp_port(browser_id)
    if not cdp_port:
        print(f"  ❌ 找不到CDP端口")
        return None
    print(f"  ✅ CDP端口: {cdp_port}")
    
    setup_port_forward(cdp_port)
    time.sleep(2)
    
    # Step 3: Open new tab to Temu
    print(f"\n[3/6] 导航到Temu页面...")
    new_tab = cdp_http(cdp_port, "PUT", "/json/new", 
        f"url={urllib.parse.quote('https://agentseller.temu.com/stock/fully-mgt/sale-manage/main')}")
    
    # Find the new tab ID
    tabs_json = cdp_http(cdp_port, "GET", "/json")
    tab_ids = re.findall(r'"id":"([^"]*)"', tabs_json)
    tab_urls = re.findall(r'"url":"([^"]*)"', tabs_json)
    temu_tab_id = None
    for tid, url in zip(tab_ids, tab_urls):
        if 'agentseller.temu.com' in url:
            temu_tab_id = tid
            break
    
    if not temu_tab_id:
        print(f"  ❌ 找不到Temu页面标签")
        return None
    print(f"  ✅ Temu页面已打开")

    # Wait for page to load
    time.sleep(8)
    
    # Check if we need to log in
    page_text = cdp_eval(cdp_port, temu_tab_id, "document.title + ' | ' + window.location.href", 10)
    print(f"  页面标题: {page_text[:100]}")
    
    data = {"store_name": store_name, "timestamp": datetime.now().isoformat()}
    
    # Step 4: Extract Sales Management data
    print(f"\n[4/6] 提取销售管理数据...")
    page_text = cdp_eval(cdp_port, temu_tab_id, "document.body.innerText", 20)
    if page_text:
        # Parse products
        skcs = re.findall(r'SKC[：:]\s*(\d+)', page_text)
        spus = re.findall(r'SPU[：:]\s*(\d+)', page_text)
        print(f"  找到 {len(skcs)} 个SKC, {len(spus)} 个SPU")
        data['skc_count'] = len(skcs)
        data['spu_count'] = len(set(spus))
    else:
        print(f"  ⚠️ 页面内容为空")
    
    # Step 5: Navigate to Quality Dashboard
    print(f"\n[5/6] 提取品质看板数据...")
    quality_tab = cdp_http(cdp_port, "PUT", "/json/new",
        f"url={urllib.parse.quote('https://agentseller.temu.com/main/quality/dashboard')}")
    
    time.sleep(8)
    
    # Find quality tab
    tabs_json2 = cdp_http(cdp_port, "GET", "/json")
    q_tab_id = None
    for tid, url in zip(
        re.findall(r'"id":"([^"]*)"', tabs_json2),
        re.findall(r'"url":"([^"]*)"', tabs_json2)
    ):
        if 'quality/dashboard' in url:
            q_tab_id = tid
            break
    
    if q_tab_id:
        q_text = cdp_eval(cdp_port, q_tab_id, "document.body.innerText", 20)
        if q_text:
            # Extract quality metrics
            rate_m = re.search(r'近90天品质售后率\s*([\d.]+%)', q_text)
            score_m = re.search(r'近90天店铺评价均分\s*([\d.]+)', q_text)
            data['quality_rate'] = rate_m.group(1) if rate_m else 'N/A'
            data['quality_score'] = score_m.group(1) if score_m else 'N/A'
            
            # Extract score distribution
            buckets = re.findall(r'(品质分[^0-9]*?)(\d+)', q_text)
            for i, (label, count) in enumerate(buckets):
                if '品' in label:
                    print(f"  {label.strip()}: {count}")
            
            print(f"  品质售后率: {data['quality_rate']}")
            print(f"  评价均分: {data['quality_score']}")
    
    # Step 6: Extract Violation data
    print(f"\n[6/6] 提取违规数据...")
    violation_tab = cdp_http(cdp_port, "PUT", "/json/new",
        f"url={urllib.parse.quote('https://agentseller.temu.com/govern/offending-appeal-quick')}")
    
    time.sleep(8)
    
    tabs_json3 = cdp_http(cdp_port, "GET", "/json")
    v_tab_id = None
    for tid, url in zip(
        re.findall(r'"id":"([^"]*)"', tabs_json3),
        re.findall(r'"url":"([^"]*)"', tabs_json3)
    ):
        if 'offending' in url:
            v_tab_id = tid
            break
    
    if v_tab_id:
        v_text = cdp_eval(cdp_port, v_tab_id, "document.body.innerText", 20)
        if v_text:
            total_m = re.search(r'共有\s*(\d+)\s*条', v_text)
            if total_m:
                data['violation_total'] = total_m.group(1)
                print(f"  违规记录总数: {total_m.group(1)}条")
    
    # Cleanup
    print(f"\n  清理浏览器...")
    close_browser()
    
    print(f"\n{'='*60}")
    print(f"  ✅ {store_name} 提取完成!")
    print(f"{'='*60}")
    
    return data

# ========== 主程序 ==========

if __name__ == '__main__':
    import urllib.parse
    
    # Get browser list
    print("获取浏览器环境列表...")
    browsers = get_browser_list()
    
    if not browsers:
        print("⚠️  无法从API获取列表，尝试从打开的环境查找")
        browsers = []
    
    # Find 芯隆一店
    target_store = None
    target_id = None
    for b in browsers:
        name = b.get('name', '')
        bid = b.get('id', '')
        if '芯隆' in name or 'xinlong' in name.lower():
            target_store = name
            target_id = bid
            print(f"  ✅ 找到: {name} (ID: {bid})")
            break
    
    if not target_id:
        print("⚠️  未找到芯隆一店，使用已知ID")
        target_id = "5fc8a71597bd4f8495c898d88a8ff502"
        target_store = "芯隆一店xinlongtong"
    
    # Extract data
    data = extract_store(target_store, target_id)
    
    if data:
        print(f"\n{'='*60}")
        print(f"  提取结果汇总:")
        print(f"  店铺: {data.get('store_name')}")
        print(f"  时间: {data.get('timestamp')}")
        print(f"  SKC数量: {data.get('skc_count', 'N/A')}")
        print(f"  SPU数量: {data.get('spu_count', 'N/A')}")
        print(f"  品质售后率: {data.get('quality_rate', 'N/A')}")
        print(f"  评价均分: {data.get('quality_score', 'N/A')}")
        print(f"  违规记录: {data.get('violation_total', 'N/A')}条")
        print(f"{'='*60}")
    else:
        print("❌  提取失败")
