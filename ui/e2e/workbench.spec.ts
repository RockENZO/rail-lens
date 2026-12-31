import {expect,test} from '@playwright/test';
import {spawn,type ChildProcess} from 'node:child_process';
import {readFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {fileURLToPath} from 'node:url';

const root = fileURLToPath(new URL('../../',import.meta.url));
const pdf = process.env.TMP116_PDF;
const dsn = process.env.RAIL_LENS_TEST_DATABASE_URL;

async function openPort() {
  const server=createServer();
  await new Promise<void>(resolve=>server.listen(0,'127.0.0.1',resolve));
  const address=server.address();
  if(!address || typeof address==='string') throw new Error('No local port available.');
  await new Promise<void>((resolve,reject)=>server.close(error=>error?reject(error):resolve()));
  return address.port;
}

async function stop(child:ChildProcess) {
  if(child.exitCode!==null) return;
  const finished=new Promise<void>(resolve=>child.once('exit',()=>resolve()));
  child.kill('SIGTERM');
  await finished;
}

test('public datasheet and original board survive restart and produce grounded outcomes',async({page})=>{
  test.skip(!pdf||!dsn,'Requires the public datasheet and an isolated PostgreSQL DSN');
  const port=await openPort();
  const base='http://127.0.0.1:'+port;
  const logs:string[]=[];
  let child:ChildProcess|undefined;
  async function start() {
    child=spawn(root+'.venv/bin/python',['-m','uvicorn','backend.workbench.api:app','--host','127.0.0.1','--port',String(port)],{
      cwd:root,env:{...process.env,RAIL_LENS_DATABASE_URL:dsn},stdio:['ignore','ignore','pipe'],
    });
    child.stderr?.on('data', (chunk:Buffer)=>logs.push(chunk.toString()));
    await expect.poll(async()=>fetch(base+'/api/health').then(response=>response.ok).catch(()=>false),{
      timeout:15_000,message:'Wait for PostgreSQL-backed workbench',
    }).toBe(true);
  }
  try {
    await start();
    const errors:string[]=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.goto(base+'/workbench/');
    await expect(page.getByRole('heading',{name:'Engineering workbench'})).toBeVisible();

    await page.getByLabel('Document',{exact:true}).setInputFiles(pdf!);
    await page.getByLabel('Public source URL').fill('https://www.ti.com/lit/ds/symlink/tmp116.pdf');
    await page.getByLabel('Focus page').fill('4');
    await page.getByRole('button',{name:'Upload source'}).click();
    await expect(page.getByRole('img',{name:'Original source, page 4'})).toBeVisible({timeout:35_000});
    await expect.poll(()=>page.getByRole('img',{name:'Original source, page 4'}).evaluate(
      (image:HTMLImageElement)=>image.naturalWidth)).toBeGreaterThan(0);
    await expect(page.getByLabel('Review records (JSON)')).toHaveValue(/"minimum": "1.9"/);
    await page.getByLabel('Reviewer',{exact:true}).fill('Browser reviewer');
    await page.getByRole('button',{name:'Approve reviewed records'}).click();
    await expect(page.getByText('Approved by Browser reviewer · SBOS740A')).toBeVisible();

    await page.getByLabel('Document',{exact:true}).setInputFiles(root+'demo/board.png');
    await page.getByLabel('Revision',{exact:true}).fill('bench-1');
    await page.getByRole('button',{name:'Upload source'}).click();
    await expect(page.getByLabel('Review records (JSON)')).toHaveValue(/"target": "U1"/);
    const editor=page.getByLabel('Review records (JSON)');
    const candidates=await editor.inputValue();
    await editor.fill(candidates.replace('"target": "U1"','"target": "WRONG"'));
    await page.getByLabel('Reviewer',{exact:true}).fill('Browser reviewer');
    await page.getByRole('button',{name:'Approve reviewed records'}).click();
    await expect(page.getByRole('alert')).toHaveText(/opposite kinds/);
    await editor.fill(candidates);
    await page.getByRole('button',{name:'Approve reviewed records'}).click();
    await expect(page.getByText('Approved by Browser reviewer · bench-1')).toBeVisible();

    await stop(child!);
    await start();
    await page.reload();
    await page.getByRole('button',{name:'Board & copilot'}).click();
    const boardOption=page.getByRole('option',{name:'board.png · bench-1'});
    await expect(boardOption).toBeAttached();
    await page.getByLabel('Approved board').selectOption(await boardOption.getAttribute('value')||'');
    await page.getByRole('button',{name:'VDD Power rail'}).click();
    await page.getByRole('button',{name:'Trace upstream'}).click();
    await expect(page.getByText(/Upstream paths · VDD → U0/)).toBeVisible();
    await expect(page.getByRole('button',{name:'VIN Power rail'})).not.toHaveClass(/affected/);

    await page.getByLabel('Measurement CSV').setInputFiles(root+'demo/measurements.csv');
    await page.getByRole('button',{name:'Import measurements'}).click();
    const measurement=page.getByLabel('Selected measurement');
    const checks=page.getByRole('region',{name:'Voltage checks'});
    await measurement.selectOption({label:'Nominal bench sample · 2 V'});
    await page.getByRole('button',{name:'Verify voltage'}).click();
    await expect(checks.getByText('Nominal bench sample · 2 V')).toBeVisible();
    await measurement.selectOption({label:'Droop bench sample · 1.8 V'});
    await expect(checks).toBeHidden();
    await measurement.selectOption({label:'Nominal bench sample · 2 V'});
    let release = () => {};
    const waiting = new Promise<void>(resolve=>{release=resolve;});
    await page.route('**/api/verify', async route=>{await waiting;await route.continue();},{times:1});
    const request = page.waitForRequest('**/api/verify');
    await page.getByRole('button',{name:'Verify voltage'}).click();
    await request;
    await measurement.selectOption({label:'Droop bench sample · 1.8 V'});
    release();
    await expect(page.getByRole('button',{name:'Verify voltage'})).toBeEnabled();
    await expect(checks).toBeHidden();
    const answer=page.getByRole('region',{name:'Grounded answer'});
    for (const [sample,outcome] of [['Nominal bench sample · 2 V','PASS'],
      ['Droop bench sample · 1.8 V','FAIL'],['Missing voltage · Unknown','UNKNOWN']]) {
      await page.getByLabel('Selected measurement').selectOption({label:sample});
      await page.getByRole('button',{name:'Ask copilot'}).click();
      await expect(answer.getByText(new RegExp('TMP116 · V\\+: '+outcome))).toBeVisible();
      await expect(answer.getByText(/Potential downstream impact: VDD → U1/)).toBeVisible();
    }
    await expect(page.getByRole('button',{name:'U1 TMP116'})).toHaveClass(/affected/);
    await answer.getByText('Execution trace',{exact:true}).click();
    await expect(answer.getByText(/verify_voltage ·/)).toBeVisible();
    const downloadEvent=page.waitForEvent('download');
    await page.getByRole('link',{name:'Download review report'}).click();
    const download=await downloadEvent;
    const report=JSON.parse(await readFile((await download.path())!,'utf8'));
    expect(report.trace.map((entry:{tool:string})=>entry.tool)).toContain('verify_voltage');
    expect(report.trace.find((entry:{tool:string})=>entry.tool==='verify_voltage').sources).toHaveLength(4);
    await answer.getByRole('button',{name:'Evidence · SBOS740A p. 4'}).click();
    await expect(page.getByRole('img',{name:'Original source, page 4'})).toBeVisible();
    await expect(page.getByLabel('Evidence region')).toBeVisible();
    await page.setViewportSize({width:390,height:844});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
    await page.setViewportSize({width:1280,height:900});
    await page.getByLabel('Document',{exact:true}).setInputFiles(root+'demo/sensor.xml');
    await page.getByRole('button',{name:'Upload source'}).click();
    await page.getByRole('button',{name:'Inspect U9'}).click();
    await expect(page.getByLabel('XML connectivity').getByText(/U9.2 · V/)).toBeVisible();
    await page.getByLabel('Reviewer',{exact:true}).fill('Browser reviewer');
    await page.getByRole('button',{name:'Approve reviewed records'}).click();
    await expect(page.getByText('Approved by Browser reviewer · A')).toBeVisible();
    await page.getByRole('button',{name:'Board & copilot'}).click();
    await page.getByLabel('Approved board').selectOption({label:'sensor.xml · A'});
    await page.getByRole('button',{name:'U9 TMP116'}).waitFor();
    await page.getByLabel('Measurement CSV').setInputFiles(root+'demo/measurements.csv');
    await page.getByRole('button',{name:'Import measurements'}).click();
    await measurement.selectOption({label:'Droop bench sample · 1.8 V'});
    await page.getByRole('button',{name:'Ask copilot'}).click();
    await expect(answer.getByText(/TMP116 · V[+]: FAIL/)).toBeVisible();
    await expect(answer.getByText(/Potential downstream impact: VDD → U9/)).toBeVisible();
    await page.getByRole('button',{name:'View XML evidence · VDD'}).click();
    await expect(page.getByLabel('XML connectivity').locator('pre')).toContainText('/export/nets/net[1] 1 VDD');
    expect(errors).toEqual([]);
  } catch(error) {
    console.error(logs.join('').slice(-2500));
    throw error;
  } finally {
    if(child) await stop(child);
  }
});

test('visual review, scoped tools, evidence and downloadable checks',async({page})=>{
 test.skip(!dsn,'Needs isolated pgvector')
 const port=await openPort()
 const base='http://127.0.0.1:'+port
 const child=spawn(root+'.venv/bin/python',['-m','uvicorn','backend.workbench.api:app','--port',String(port)],{
 cwd:root,env:{...process.env,RAIL_LENS_DATABASE_URL:dsn},stdio:['ignore','ignore','pipe']})
 const logs:string[]=[], errors:string[]=[]
 child.stderr?.on('data',chunk=>logs.push(chunk.toString()))
 page.on('pageerror',error=>errors.push(error.message))
 page.on('response',async r=>{if(!r.ok())logs.push(r.url()+' '+await r.text().catch(()=>''))})
 try{
 await expect.poll(()=>fetch(base+'/api/health').then(r=>r.ok).catch(()=>false),{timeout:15000}).toBeTruthy()
 await page.setViewportSize({width:1440,height:1024})
 await page.goto(base+'/workbench/')
 const click=async(name:string)=>page.getByRole('button',{name,exact:true}).click({timeout:7000})
 await click('Visual studio')
 await click('Load sensor demo')
 await expect(page.getByText('Review queue · 3')).toBeVisible({timeout:15000})
 for(const n of [2,1,0]){
 await click('Confirm link')
 await expect(page.getByText('Review queue · '+n)).toBeVisible()
 }
 await click('Region U9')
 await expect(page.getByText('Pin 2 · V+ → VDD')).toBeVisible()
 await click('Zoom in')
 const alignment=async()=>page.evaluate(()=>{
 const box=document.querySelector('[aria-label="Region U9"]')!.getBoundingClientRect()
 const img=document.querySelector('.sheet img')!.getBoundingClientRect()
 return (box.x-img.x)/img.width
 })
 expect(await alignment()).toBeCloseTo(800/1100,3)
 await click('125%')
 const shot=async(name:string)=>{
 if(process.env.RAIL_SCREENSHOTS)await page.screenshot({path:root+'docs/screens/'+name+'.png',fullPage:true})
 }
 for(const [label,status] of [['A · Nominal','PASS'],['B · Droop','FAIL'],['C · No ambient','UNKNOWN']]){
 await page.getByLabel('Bench sample').selectOption({label})
 await click('Run analysis')
 await expect(page.locator('.answer')).toContainText('TMP116 · V+ · '+status)
 await expect(page.locator('button.lit')).toHaveAttribute('aria-label','Region U9')
 await expect(page.locator('.studio footer')).toContainText('verify_voltage')
 await shot(status)
 if(status==='FAIL'){
 const event=page.waitForEvent('download')
 await page.getByText('Export JSON ↓').click()
 const download=await event
 const report=JSON.parse(await readFile((await download.path())!,'utf8'))
 expect(report.results[1].status).toBe('fail')
 await page.locator('.answer .source').first().click()
 await expect(page.getByTestId('citation')).toBeVisible()
 await shot('citation')
 await click('Back to diagram')
 }
 }
 if(pdf){
 const docs=await (await page.request.get(base+'/api/documents')).json()
 if(!docs.some((d:{revision:string})=>d.revision==='SBOS740A')){
 await click('Sources')
 await page.getByLabel('Document',{exact:true}).setInputFiles(pdf)
 await page.getByLabel('Public source URL').fill('https://www.ti.com/lit/ds/symlink/tmp116.pdf')
 await page.getByLabel('Focus page').fill('4')
 await click('Upload source')
 await page.getByLabel('Reviewer',{exact:true}).fill('QA')
 await click('Approve reviewed records')
 await expect(page.getByText('Approved by QA · SBOS740A')).toBeVisible()
 await click('Visual studio')
 }
 await page.getByLabel('Spec revision').fill('SBOS740A')
 await click('Region U9')
 await click('Inspect tmp116.pdf · V+ p.4')
 await expect(page.getByTestId('citation')).toBeVisible()
 await click('Back to diagram')
 await page.getByLabel('Bench sample').selectOption({label:'B · Droop'})
 await click('Run analysis')
 await page.locator('.answer .source').first().click()
 await expect(page.getByTestId('citation')).toBeInViewport({ratio:0.98})
 const pageSize=await page.getByAltText('Cited page').evaluate((img:HTMLImageElement)=>[img.naturalWidth,img.naturalHeight])
 expect(pageSize[0]).toBeGreaterThan(500)
 expect(pageSize[1]).toBeGreaterThan(pageSize[0])
 if(process.env.RAIL_PDF_SCREENSHOT)await page.screenshot({path:process.env.RAIL_PDF_SCREENSHOT})
 await click('Back to diagram')
 }
 await page.getByLabel('Engineering question').fill('What could be affected if U7 loses power?')
 await click('Run analysis')
 await expect(page.locator('.paths')).toContainText('U7 → VDD → U9')
 await page.setViewportSize({width:390,height:844})
 expect(await alignment()).toBeCloseTo(800/1100,3)
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy()
 await page.setViewportSize({width:1440,height:1024})
 await click('Region U9')
 await click('Draw box')
 const rect=(await page.locator('.sheet img').boundingBox())!
 await page.mouse.move(rect.x+.73*rect.width,rect.y+.22*rect.height)
 await page.mouse.down()
 await page.mouse.move(rect.x+.97*rect.width,rect.y+.79*rect.height,{steps:5})
 await page.mouse.up()
 await expect(page.getByText(/New bounds ready/)).toBeVisible()
 await click('Confirm link')
 await expect.poll(alignment).toBeCloseTo(.73,2)
 expect(errors).toEqual([])
 }catch(error){console.error(logs.join('').slice(-1800));throw error}
 finally{await stop(child)}
})
