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
