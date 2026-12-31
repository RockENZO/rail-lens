import {expect,test} from '@playwright/test'
import {spawn} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {once} from 'node:events'
const root=fileURLToPath(new URL('../../',import.meta.url))
const dsn=process.env.RAIL_LENS_TEST_DATABASE_URL
test('live acquisition, freeze, resume cursor, controls and replay',async({page})=>{
 test.skip(!dsn,'Needs isolated PostgreSQL')
 const child=spawn(root+'.venv/bin/python',['-m','uvicorn','backend.workbench.api:app','--port','0'],{cwd:root,env:{...process.env,RAIL_LENS_DATABASE_URL:dsn}})
 let logs=''
 child.stderr.on('data',d=>logs+=d)
 const errors:string[]=[]
 page.on('pageerror',e=>errors.push(e.message))
 try{
 await expect.poll(()=>logs,{timeout:15000}).toMatch(/http:\/\/127.0.0.1:\d+/)
 const url=logs.match(/http:\/\/127.0.0.1:\d+/)![0]
 await page.setViewportSize({width:1440,height:1024})
 await page.goto(url+'/workbench/#live')
 const click=(name:string)=>page.getByRole('button',{name,exact:true}).click({timeout:9000})
 await click('Load live demo')
 await click('Start')
 await expect(page.locator('.live canvas')).toBeVisible()
 await expect(page.locator('.live section')).toContainText('valid')
 await click('Freeze view')
 await expect(page.locator('.live section')).toContainText('Jump to latest')
 await click('Jump to latest')
 await page.reload()
 await expect(page.locator('.live section')).toContainText('valid')
 await click('Pause acquisition')
 await click('Resume')
 await page.getByLabel('Scenario').selectOption('drop')
 await expect(page.locator('.live .finding')).toContainText('deterministic evidence summary')
 await expect(page.locator('.network')).toContainText('V+ #2')
 await click('Evidence · p.1')
 await expect(page.getByLabel('Evidence region')).toBeVisible()
 await click('Live Testing')
 await click('Acknowledge')
 await expect(page.locator('.live aside').last()).toContainText('ACKNOWLEDGED')
 await page.getByLabel('Live question').fill('Did temperature rise before the drop?')
 await click('Ask')
 await expect(page.locator('.finding')).toContainText('compare_windows')
 await click('Pause auto AI')
 await page.getByLabel('Scenario').selectOption('normal')
 await click('Resolve')
 await click('Resume auto AI')
 await click('Stop')
 await click('Replay')
 await expect(page.locator('.live footer')).toContainText('Replay')
 await click('Exit replay')
 await page.setViewportSize({width:390,height:840})
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy()
 expect(errors).toEqual([])
 }catch(e){console.error(logs.slice(-1400));throw e}
 finally{if(child.exitCode===null){const end=once(child,'exit');child.kill('SIGTERM');await end}}
})
