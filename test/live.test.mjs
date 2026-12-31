import {test} from 'node:test'
import assert from 'node:assert/strict'
import {Ring,envelope} from '../ui/src/live/data.ts'
test('ring overwrites oldest points and envelope preserves spike and dropout',()=>{
 const r=new Ring(10)
 for(let i=0;i<30;i++)r.push({mv:i===24?999:i===21?null:i})
 const rows=r.list()
 assert.equal(rows.length,10)
 assert.equal(rows[0].mv,20)
 assert.deepEqual(envelope(rows,'mv',1),[0,1,4])
})
