#!/usr/bin/env python3
"""Temu 自动化提取 v3 - 稳定版"""
import subprocess, json, time, re, os, base64
from datetime import datetime

def ps(script, timeout=60):
    ps_bytes = script.encode('utf-16-le')
    enc = base64.b64encode(ps_bytes).decode()
    r = subprocess.run(["powershell.exe", "-EncodedCommand", enc],
                       capture_output=True, timeout=timeout)
    return r.stdout.decode('utf-8', errors='replace')

def bb_api(endpoint, data=None):
    if data is None: data = {}
    s = json.dumps(data, ensure_ascii=False)
    script = "$j='" + s + "'\n"
    script += '[System.IO.File]::WriteAllText("C:\\Users\\Public\\bb_.json",$j,[System.Text.Encoding]::UTF8)\n'
    script += '$r=curl.exe -s -X POST "http://127.0.0.1:54345' + endpoint + '" -H "Content-Type:application/json" -d "@C:\\Users\\Public\\bb_.json"\n'
    script += 'Write-Host $r'
    t = ps(script, 30)
    a = t.find('{'); b = t.rfind('}')
    if a>=0: return json.loads(t[a:b+1])
    return None

def cdp_tabs(port):
    t = ps('curl.exe -s "http://127.0.0.1:' + str(port) + '/json"', 10)
    ids = re.findall(r'"id"\s*:\s*"([^"]*)"', t)
    urls = re.findall(r'"url"\s*:\s*"([^"]*)"', t)
    return list(zip(ids, urls))

def cdp_new_tab(port, url):
    import urllib.parse
    eu = urllib.parse.quote(url)
    return ps('curl.exe -s -X PUT "http://127.0.0.1:' + str(port) + '/json/new?' + eu + '"', 15)

def cdp_text(port, tab_id, wait=6):
    p = str(port)
    i = tab_id
    w = str(wait)
    script = (
        '$i="' + i + '";$p=' + p + '\n'
        'Add-Type -AssemblyName System.Net.WebSockets\n'
        '$w=[System.Net.WebSockets.ClientWebSocket]::new()\n'
        '$w.ConnectAsync([System.Uri]"ws://127.0.0.1:$p/devtools/page/$i",[System.Threading.CancellationToken]::None).Wait(5000)\n'
        'if($w.State -ne "Open"){exit}\n'
        '$j=\'{"id":1,"method":"Runtime.evaluate","params":{"expression":"document.body.innerText.substring(0,80000)","returnByValue":true}}\'\n'
        '$b=[System.Text.Encoding]::UTF8.GetBytes($j)\n'
        '$w.SendAsync([System.ArraySegment[byte]]::new($b),[System.Net.WebSockets.WebSocketMessageType]::Text,$true,[System.Threading.CancellationToken]::None).Wait(3000)\n'
        'Start-Sleep -Seconds ' + w + '\n'
        '$v=New-Object byte[] 500000;$s=New-Object System.Text.StringBuilder\n'
        'do{$r=$w.ReceiveAsync([System.ArraySegment[byte]]::new($v),[System.Threading.CancellationToken]::None);$r.Wait(10000);[void]$s.Append([System.Text.Encoding]::UTF8.GetString($v,0,$r.Result.Count))}while(-not$r.Result.EndOfMessage)\n'
        '$x=$s.ToString();$q=$x.IndexOf("""value""")\n'
        'if($q-ge0){\n'
        '$c=$x.IndexOf("""",$q+8)+1;$d=$c;$e=$false\n'
        'while($d-lt$x.Length){if($e){$e=$false}elseif($x[$d]-eq"\\"){$e=$true}elseif($x[$d]-eq""""){break};$d++}\n'
        'Write-Host $x.Substring($c,$d-$c)}\n'
        '$w.Dispose()\n'
    )
    t = ps(script, 25)
    q = t.find('"value"')
    if q < 0: return t
    c = t.find('"', q+8)
    if c < 0: return t
    c += 1; d = c; e = False
    while d < len(t):
        if e: e = False
        elif t[d] == '\\': e = True
        elif t[d] == '"': break
        d += 1
    v = t[c:d]
    v = v.replace('\\n','\n').replace('\\t','\t').replace('\\r','').replace('\\"','"').replace('\\\\','\\')
    v = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1),16)), v)
    return v

def cdp_eval(port, tab_id, js, wait=4):
    """Execute JavaScript via CDP and return result"""
    p = str(port)
    i = tab_id
    w = str(wait)
    js_escaped = js.replace('"', '\\"').replace("'", "\\'").replace('\n', '\\n')
    script = (
        '$i="' + i + '";$p=' + p + '\n'
        'Add-Type -AssemblyName System.Net.WebSockets\n'
        '$w=[System.Net.WebSockets.ClientWebSocket]::new()\n'
        '$w.ConnectAsync([System.Uri]"ws://127.0.0.1:$p/devtools/page/$i",[System.Threading.CancellationToken]::None).Wait(5000)\n'
        'if($w.State -ne "Open"){Write-Host "WS_FAIL";exit}\n'
        '$j=\'{"id":1,"method":"Runtime.evaluate","params":{"expression":"' + js_escaped + '","returnByValue":true}}\'\n'
        '$b=[System.Text.Encoding]::UTF8.GetBytes($j)\n'
        '$w.SendAsync([System.ArraySegment[byte]]::new($b),[System.Net.WebSockets.WebSocketMessageType]::Text,$true,[System.Threading.CancellationToken]::None).Wait(3000)\n'
        'Start-Sleep -Seconds ' + w + '\n'
        '$v=New-Object byte[] 500000;$s=New-Object System.Text.StringBuilder\n'
        'do{$r=$w.ReceiveAsync([System.ArraySegment[byte]]::new($v),[System.Threading.CancellationToken]::None);$r.Wait(10000);[void]$s.Append([System.Text.Encoding]::UTF8.GetString($v,0,$r.Result.Count))}while(-not$r.Result.EndOfMessage)\n'
        '$x=$s.ToString();$q=$x.IndexOf("""value""")\n'
        'if($q-ge0){\n'
        '$c=$x.IndexOf("""",$q+8)+1;$d=$c;$e=$false\n'
        'while($d-lt$x.Length){if($e){$e=$false}elseif($x[$d]-eq"\\"){$e=$true}elseif($x[$d]-eq""""){break};$d++}\n'
        'Write-Host $x.Substring($c,$d-$c)}\n'
        '$w.Dispose()\n'
    )
    t = ps(script, 25)
    q = t.find('"value"')
    if q < 0: return t
    c = t.find('"', q+8)
    if c < 0: return t
    c += 1; d = c; e = False
    while d < len(t):
        if e: e = False
        elif t[d] == '\\': e = True
        elif t[d] == '"': break
        d += 1
    v = t[c:d]
    v = v.replace('\\n','\n').replace('\\t','\t').replace('\\r','').replace('\\"','"').replace('\\\\','\\')
    v = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1),16)), v)
    return v

def close_browser():
    ps('taskkill /F /IM BitBrowser.exe 2>$null', 5)
    ps('netsh interface portproxy reset 2>$null', 5)

# ====== MAIN ======
print("="*60)
print("  Temu 自动化数据提取 v3")
print("="*60)

browser_id = "5fc8a71597bd4f8495c898d88a8ff502"
store_name = "芯隆一店xinlongtong"

# 1. Open browser
print(f"\n[1] 打开浏览器: {store_name}")
r = bb_api("/browser/open", {"id": browser_id, "headless": False})
if not r or not r.get('success'):
    print(f"FAIL: {r}")
    exit(1)
ws_url = r['data']['ws']
cdp_port = ws_url.split(':')[2].split('/')[0]
print(f"  CDP端口: {cdp_port}")
time.sleep(5)

# 2. Navigate to Temu
print(f"\n[2] 打开Temu页面...")
cdp_new_tab(cdp_port, "https://seller.kuajingmaihuo.com/")
time.sleep(10)

tabs = cdp_tabs(cdp_port)
tab_id = None
for tid, url in tabs:
    if 'seller.kuajing' in url or 'agentseller' in url:
        tab_id = tid
        print(f"  页面: {url[:80]}")
        break

if not tab_id:
    print("  ❌ 找不到Temu页面")
    close_browser()
    exit(1)

# 2.5 Auto-login
print(f"\n[2.5] 自动登录Temu...")

# First check if we need to click phone login tab
click_phone = '(function(){var items=document.querySelectorAll("span,div");for(var i=0;i<items.length;i++){var t=items[i].textContent.trim();if(t==="\\u624b\\u673a\\u53f7\\u767b\\u5f55"&&items[i].offsetParent){items[i].click();return"switched"}}return"no_phone_tab"})()'
result = cdp_eval(cdp_port, tab_id, click_phone, wait=2)
print(f"  手机号切换: {result[:50]}")
time.sleep(2)

# Now try to login
do_login = '(function(){var btn=document.querySelector("button");if(!btn)return"no_button";var cb=document.querySelector("input[type=checkbox]");if(cb&&!cb.checked)cb.click();btn.click();return"login_clicked"})()'
result2 = cdp_eval(cdp_port, tab_id, do_login, wait=2)
print(f"  登录点击: {result2[:50]}")
print(f"  等待Temu重定向...")
time.sleep(15)

# Check what URL we're on now
tabs_after = cdp_tabs(cdp_port)
for tid, url in tabs_after:
    if 'agentseller.temu.com' in url or 'seller.kuajing' in url:
        tab_id = tid
        print(f"  当前页面: {url[:80]}")
        break

# Navigate current tab directly to sales page
print(f"  导航到销售管理...")
nav_js = 'window.location.href="https://agentseller.temu.com/stock/fully-mgt/sale-manage/main"'
nav_result = cdp_eval(cdp_port, tab_id, nav_js, wait=2)
print(f"  导航指令已发送")
time.sleep(12)

# Check URL
tabs_sale = cdp_tabs(cdp_port)
for tid, url in tabs_sale:
    if 'sale-manage' in url or 'stock' in url:
        tab_id = tid
        print(f"  ✅ 销售管理: {url[:80]}")
        break

# Extract sales data
print(f"\n[4] 提取销售管理数据...")
text = cdp_text(cdp_port, tab_id)
if text:
    skcs = re.findall(r'SKC[：:]\s*(\d+)', text)
    spus = list(set(re.findall(r'SPU[：:]\s*(\d+)', text)))
    prices = re.findall(r'¥(\d+\.?\d*)', text)
    print(f"  SKC: {len(skcs)}, SPU: {len(spus)}")
    if prices:
        print(f"  价格: ¥{min(prices)} ~ ¥{max(prices)}")

# Quality dashboard
print(f"\n[5] 提取品质看板...")
    cdp_new_tab(cdp_port, "https://agentseller.temu.com/main/quality/dashboard")
    time.sleep(10)
    tabs3 = cdp_tabs(cdp_port)
    qt = None
    for tid, url in tabs3:
        if 'quality' in url:
            qt = tid; break
    if qt:
        qtext = cdp_text(cdp_port, qt)
        if qtext:
            rate = re.search(r'近90天品质售后率\s*([\d.]+%)', qtext)
            score = re.search(r'近90天店铺评价均分\s*([\d.]+)', qtext)
            print(f"  品质售后率: {rate.group(1) if rate else 'N/A'}")
            print(f"  评价均分: {score.group(1) if score else 'N/A'}")
    
    # Violation data
    print(f"\n[6] 提取违规数据...")
    cdp_new_tab(cdp_port, "https://agentseller.temu.com/govern/offending-appeal-quick")
    time.sleep(10)
    tabs4 = cdp_tabs(cdp_port)
    vt = None
    for tid, url in tabs4:
        if 'offending' in url:
            vt = tid; break
    if vt:
        vtext = cdp_text(cdp_port, vt)
        if vtext:
            tm = re.search(r'共有\s*(\d+)\s*条', vtext)
            if tm: print(f"  违规记录: {tm.group(1)}条")

print(f"\n{'='*60}")
print(f"  ✅ 完成!")
if 'skcs' in dir(): print(f"  SKC:{len(skcs)} SPU:{len(spus)}")
print(f"{'='*60}")
close_browser()
