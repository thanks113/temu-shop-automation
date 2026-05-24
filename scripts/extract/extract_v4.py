#!/usr/bin/env python3
"""Temu 自动化提取 v4 - 稳定版"""
import subprocess, json, time, re, base64
from datetime import datetime

def ps(script, timeout=60):
    ps_bytes = script.encode('utf-16-le')
    enc = base64.b64encode(ps_bytes).decode()
    r = subprocess.run(["powershell.exe", "-EncodedCommand", enc],
                       capture_output=True, timeout=timeout)
    return r.stdout.decode('utf-8', errors='replace')

def bb_api(endpoint, data=None):
    s = json.dumps(data or {}, ensure_ascii=False)
    script = (
        "$j='" + s + "'\n"
        '[System.IO.File]::WriteAllText("C:\\Users\\Public\\bb_.json",$j,[System.Text.Encoding]::UTF8)\n'
        '$r=curl.exe -s -X POST "http://127.0.0.1:54345' + endpoint + '" -H "Content-Type:application/json" -d "@C:\\Users\\Public\\bb_.json"\n'
        'Write-Host $r'
    )
    t = ps(script, 30)
    a = t.find('{'); b = t.rfind('}')
    return json.loads(t[a:b+1]) if a>=0 else None

def cdp_tabs(port):
    t = ps('curl.exe -s "http://127.0.0.1:' + str(port) + '/json"', 10)
    ids = re.findall(r'"id"\s*:\s*"([^"]*)"', t)
    urls = re.findall(r'"url"\s*:\s*"([^"]*)"', t)
    return list(zip(ids, urls))

def cdp_new_tab(port, url):
    import urllib.parse
    return ps('curl.exe -s -X PUT "http://127.0.0.1:' + str(port) + '/json/new?' + urllib.parse.quote(url) + '"', 15)

def cdp_js(port, tab_id, js, wait=5):
    """Execute JS and return result"""
    p = str(port)
    w = str(wait)
    js_e = js.replace('"', '\\"').replace("'", "\\'").replace('\n', '\\n')
    script = (
        '$i="' + tab_id + '";$p=' + p + '\n'
        'Add-Type -AssemblyName System.Net.WebSockets\n'
        '$w=[System.Net.WebSockets.ClientWebSocket]::new()\n'
        '$w.ConnectAsync([System.Uri]"ws://127.0.0.1:$p/devtools/page/$i",[System.Threading.CancellationToken]::None).Wait(5000)\n'
        'if($w.State -ne "Open"){Write-Host "WS_FAIL";exit}\n'
        '$j=\'{"id":1,"method":"Runtime.evaluate","params":{"expression":"' + js_e + '","returnByValue":true}}\'\n'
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

def cdp_text(port, tab_id, wait=6):
    return cdp_js(port, tab_id, "document.body.innerText.substring(0,80000)", wait)

def close_browser():
    ps('taskkill /F /IM BitBrowser.exe 2>$null', 5)
    ps('netsh interface portproxy reset 2>$null', 5)

# ====== MAIN ======
browser_id = "5fc8a71597bd4f8495c898d88a8ff502"
store_name = "芯隆一店xinlongtong"
skcs, spus, prices = [], [], []

print("="*60)
print("  Temu 自动化提取 v4")
print("="*60)

# 1. Open browser
print(f"\n[1] 打开浏览器: {store_name}")
r = bb_api("/browser/open", {"id": browser_id, "headless": False})
if not r or not r.get('success'):
    print(f"FAIL: {r}"); exit(1)
cdp_port = r['data']['ws'].split(':')[2].split('/')[0]
print(f"  CDP端口: {cdp_port}")
time.sleep(5)

# 2. Navigate to Temu login page
print(f"\n[2] 打开Temu登录页...")
cdp_new_tab(cdp_port, "https://seller.kuajingmaihuo.com/")
time.sleep(10)
tab_id = None
for tid, url in cdp_tabs(cdp_port):
    if 'seller.kuajing' in url or 'agentseller' in url:
        tab_id = tid; break
if not tab_id:
    print("  ❌ 找不到页面"); close_browser(); exit(1)
print(f"  页面已加载")

# 3. Login
print(f"\n[3] 自动登录...")
# Switch to phone login
r1 = cdp_js(cdp_port, tab_id,
    '(function(){var items=document.querySelectorAll("span,div");for(var i=0;i<items.length;i++){var t=items[i].textContent.trim();if(t==="\\u624b\\u673a\\u53f7\\u767b\\u5f55"&&items[i].offsetParent){items[i].click();return"switched"}}return"nf"})()')
time.sleep(2)
r2 = cdp_js(cdp_port, tab_id,
    '(function(){var cb=document.querySelector("input[type=checkbox]");if(cb&&!cb.checked)cb.click();var btn=document.querySelector("button");if(btn){btn.click();return"clicked"}return"nb"})()')
print(f"  登录: {r2[:50]}")
print(f"  等待自动重定向到Temu后台...")
time.sleep(30)

# Check current URL
for tid, url in cdp_tabs(cdp_port):
    if 'agentseller' in url or 'stock' in url or 'seller' in url:
        tab_id = tid
        print(f"  当前: {url[:80]}")
        break

# If still on login page, the login might need the user's phone code
# Try to navigate directly
print(f"\n[4] 导航到销售管理...")
cdp_js(cdp_port, tab_id, 'window.location.href="https://agentseller.temu.com/stock/fully-mgt/sale-manage/main"')
time.sleep(15)
for tid, url in cdp_tabs(cdp_port):
    if 'sale-manage' in url:
        tab_id = tid; print(f"  ✅ 销售管理: {url[:60]}"); break
else:
    # Try opening new tab
    cdp_new_tab(cdp_port, "https://agentseller.temu.com/stock/fully-mgt/sale-manage/main")
    time.sleep(10)
    for tid, url in cdp_tabs(cdp_port):
        if 'sale-manage' in url:
            tab_id = tid; print(f"  ✅ 销售管理: {url[:60]}"); break

# 5. Extract sales data
print(f"\n[5] 提取数据...")
text = cdp_text(cdp_port, tab_id)
if text:
    skcs = re.findall(r'SKC[：:]\s*(\d+)', text)
    spus = list(set(re.findall(r'SPU[：:]\s*(\d+)', text)))
    prices = re.findall(r'¥(\d+\.?\d*)', text)
    print(f"  SKC: {len(skcs)}, SPU: {len(spus)}")
    if prices: print(f"  价格: ¥{min(prices)} ~ ¥{max(prices)}")

# 6. Quality dashboard
print(f"\n[6] 品质看板...")
cdp_new_tab(cdp_port, "https://agentseller.temu.com/main/quality/dashboard")
time.sleep(10)
qt_id = None
for tid, url in cdp_tabs(cdp_port):
    if 'quality' in url: qt_id = tid; break
if qt_id:
    qtext = cdp_text(cdp_port, qt_id)
    if qtext:
        rate = re.search(r'近90天品质售后率\s*([\d.]+%)', qtext)
        score = re.search(r'近90天店铺评价均分\s*([\d.]+)', qtext)
        print(f"  售后率: {rate.group(1) if rate else 'N/A'}")
        print(f"  评价分: {score.group(1) if score else 'N/A'}")

# 7. Violation data
print(f"\n[7] 违规数据...")
cdp_new_tab(cdp_port, "https://agentseller.temu.com/govern/offending-appeal-quick")
time.sleep(10)
vt_id = None
for tid, url in cdp_tabs(cdp_port):
    if 'offending' in url: vt_id = tid; break
if vt_id:
    vtext = cdp_text(cdp_port, vt_id)
    if vtext:
        tm = re.search(r'共有\s*(\d+)\s*条', vtext)
        if tm: print(f"  违规: {tm.group(1)}条")

print(f"\n{'='*60}")
print(f"  ✅ 完成!")
print(f"  SKC:{len(skcs)} SPU:{len(spus)}")
print(f"{'='*60}")
close_browser()
