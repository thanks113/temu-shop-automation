const { chromium } = require('playwright');
const fs = require('fs');

const COOKIES = [
  { name: 'api_uid', value: 'Cm2YJmnKXKSrWBFaPrTlAg==', domain: '.temu.com', path: '/' },
  { name: '_nano_fp', value: 'GWZoS1i2t_RoL_iAZ1itF#OhnIIR5rRJ6-IreFxGGgK', domain: '.temu.com', path: '/' },
  { name: '_bee', value: 'aDkYhe06ftf5oxMVqxaI5mvts8LFvapA', domain: '.temu.com', path: '/' },
  { name: 'njrpl', value: 'aDkYhe06ftf5oxMVqxaI5mvts8LFvapA', domain: '.temu.com', path: '/' },
  { name: 'dilx', value: 'OeHuDWWmSFMqD5iWNCR4I', domain: '.temu.com', path: '/' },
  { name: 'hfsc', value: 'L3yNfIE24Dj/0ZDPeg==', domain: '.temu.com', path: '/' },
  { name: 'mallid', value: '634418221145041', domain: '.temu.com', path: '/' },
  { name: 'seller_temp', value: 'N_eyJ0IjoiVjRGajBiR0pPc0tQWUtkVFVkTDZDTGZ3SjV0VjcyVjJtYWI2MEd4VG9IL0hVK0huRktqZUVtMG1ENldHL1lyLzBuQktqS3pYZ2ovNm9kNWdLMnVKemc9PSIsInYiOjEsInMiOjEwMDAxLCJ1IjoyMzY1MjEzNzkwMzIzNH0=', domain: '.temu.com', path: '/' },
];

async function main() {
  console.log('[1] Launching headless browser...');
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36',
    viewport: { width: 1920, height: 1080 },
    locale: 'zh-CN',
  });
  await context.addCookies(COOKIES);
  console.log('[2] Cookies loaded');

  const page = await context.newPage();
  
  // Track ALL API calls
  const apis = [];
  const bigResponses = [];

  // Intercept API responses
  page.on('response', async (resp) => {
    const url = resp.url();
    if (!url.includes('agentseller.temu.com')) return;
    const ct = resp.headers()['content-type'] || '';
    if (!ct.includes('json')) return;
    
    try {
      const body = await resp.text();
      const size = body.length;
      apis.push({ url: url.substring(0, 150), status: resp.status(), size });
      
      // Captured large responses (>1KB = has real data)
      if (size > 1000) {
        console.log(`  >> BIG: ${url.substring(0, 100)}... [${size} bytes]`);
        bigResponses.push({
          url: url,
          status: resp.status(),
          size: size,
          body: body.substring(0, 10000),
        });
      }
    } catch(e) {}
  });

  // Intercept API requests to capture POST data (for phantom API)
  const requestData = [];
  page.on('request', (req) => {
    const url = req.url();
    if (url.includes('agentseller.temu.com') && url.includes('/api/')) {
      const postData = req.postData();
      if (postData && postData.length > 100) {
        requestData.push({
          url: url,
          postData: postData.substring(0, 2000),
          headers: req.headers(),
        });
      }
    }
  });

  // Navigate to sales management page
  console.log('[3] Navigating to sales management...');
  await page.goto('https://agentseller.temu.com/stock/fully-mgt/sale-manage/main', {
    waitUntil: 'networkidle',
    timeout: 60000,
  });
  
  console.log('[4] Waiting for data to load...');
  await page.waitForTimeout(10000);

  // Take screenshot
  await page.screenshot({ path: '/home/hermes/temu-automation/ss.png' });
  console.log('[5] Screenshot saved');

  // Save all captured data
  console.log(`\n[6] Summary:`);
  console.log(`  Total API calls: ${apis.length}`);
  console.log(`  Big responses (>1KB): ${bigResponses.length}`);
  console.log(`  Phantom requests captured: ${requestData.filter(r => r.url.includes('phantom')).length}`);

  // Show all API URLs
  console.log('\n[7] All API endpoints hit:');
  const uniqueUrls = [...new Set(apis.map(a => a.url))];
  uniqueUrls.forEach(u => {
    const items = apis.filter(a => a.url === u);
    const maxSize = Math.max(...items.map(i => i.size));
    console.log(`  ${u}`);
    console.log(`    Calls: ${items.length}, Max Size: ${maxSize} bytes`);
  });

  // Save big responses to files
  if (bigResponses.length > 0) {
    console.log(`\n[8] Saving ${bigResponses.length} big responses...`);
    bigResponses.forEach((r, i) => {
      const fname = `/home/hermes/temu-automation/response-${i+1}.json`;
      fs.writeFileSync(fname, r.body);
      console.log(`  Saved ${fname} (${r.size} bytes)`);
    });
  }

  // Save request data
  if (requestData.length > 0) {
    console.log(`\n[9] Saving ${requestData.length} request payloads...`);
    requestData.forEach((r, i) => {
      const fname = `/home/hermes/temu-automation/request-${i+1}.sh`;
      const curlCmd = `curl '${r.url}' -H 'Content-Type: application/json' --data-raw '${r.postData}'`;
      fs.writeFileSync(fname, curlCmd);
      console.log(`  Saved ${fname}`);
    });
  }

  // Full dump
  fs.writeFileSync('/home/hermes/temu-automation/apis-summary.json', JSON.stringify({
    apis,
    bigResponses: bigResponses.map(r => ({ url: r.url, status: r.status, size: r.size, preview: r.body.substring(0, 500) })),
    requests: requestData.map(r => ({ url: r.url, postDataPreview: r.postData.substring(0, 300) })),
  }, null, 2));
  console.log('\n[10] All data saved to apis-summary.json');

  await browser.close();
  console.log('[11] Done!');
}

main().catch(e => {
  console.error('FATAL:', e.message);
  process.exit(1);
});
