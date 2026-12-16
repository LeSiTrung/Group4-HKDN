import { chromium } from 'playwright-core'
import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { execFileSync } from 'node:child_process'

const browser = await chromium.launch({channel:'chrome'})
const dir = await mkdtemp(join(tmpdir(),'uth-pilot-'))
try {
  const files = []
  for (const [i,plan] of ['AXBY','AYBX','BXAY','BYAX'].entries()) {
    const p = await browser.newPage({viewport:{width:i%2?1440:390,height:850}})
    p.setDefaultTimeout(4000)
    const errors = []
    p.on('pageerror', e=>{console.log(e);errors.push(e.message)}); p.on('console', m=>console.log(m.text()))
    p.on('request', r=>{if(r.url().startsWith('http'))errors.push(r.url())})
    await p.clock.install()
    await p.goto(new URL('../docs/thesis/khao-sat.html',import.meta.url).href)
    const submit=()=>p.locator('form button').first().click()
    await p.fill('[name=code]','P00'+(i+1))
    await submit()
    await p.check('[type=checkbox]')
    await submit()
    for (let j=0;j<2;j++) {
      const title = await p.locator('h1').innerText()
      assert.ok(title.includes(plan[j*2]==='A'?'Danh mục':'Trợ lý') && title.endsWith(plan[j*2+1]))
      await submit()
      if (!i && !j) {
        await p.locator('form button').last().click()
        await submit()

        await p.clock.fastForward(181000)
        await p.clock.runFor(200)
        assert.equal(await p.inputValue('[name=f0]'),'0')
      } else {
        await submit()
        await p.selectOption('[name=f0]','1')
      }
      await p.selectOption('[name=f1]','1')
      await p.selectOption('[name=f2]','0')
      await submit()
    }
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    for(let k=0;k<10;k++)await p.check('[name=q'+k+'][value="3"]')
    const [download]=await Promise.all([p.waitForEvent('download'),submit()])
    files.push(join(dir,download.suggestedFilename()))
    await download.saveAs(files.at(-1))
    assert.deepEqual(errors,[])
    await p.close()
  }
  const report=execFileSync(process.env.PYTHON || 'python',[fileURLToPath(new URL('../scripts/pilot_study.py',import.meta.url)),...files],{encoding:'utf8',env:{...process.env,PYTHONIOENCODING:'utf8'}})
  assert.match(report,/AX–BY 1, AY–BX 1, BX–AY 1, BY–AX 1/)
  assert.match(report,/thử lại đã ghi 1/)
  assert.match(report,/50.00\/100/)
  assert.match(report,/75.0%/)
  console.log('PASS 4 synthetic sessions, timeout, retry, CSV and SUS')
} finally {
  await browser.close()
  await rm(dir,{recursive:true,force:true})
}
