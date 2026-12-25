const assert = require('node:assert/strict')
const {chromium, webkit} = require('playwright')

async function check(engine) {
 const browser = await engine.launch()
 try {
  const page = await browser.newPage()
  page.setDefaultTimeout(6000)
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('request', r => {
   if (/^\/(certificate|renew)\//.test(new URL(r.url()).pathname)) errors.push(r.url())
  })
  await page.goto('http://127.0.0.1:8080')
  await page.waitForSelector('#servers tr')
  for (let mode=0; mode<2; mode++) {
   const originalSize = page.viewportSize()
   for (const width of [390,1280]) {
    await page.setViewportSize({width,height:800})
    const modeIcon = await page.locator('#mode svg').boundingBox()
    const gear = await page.locator('#settingsNav svg').boundingBox()
    assert.equal(modeIcon.y+modeIcon.height/2,gear.y+gear.height/2)
    assert(modeIcon.x+modeIcon.width <= gear.x)
   }
   await page.setViewportSize(originalSize)
   const colors = new Set()
   for (const [name, art] of Object.entries({Violet:'sky', Lagoon:'lagoon', Amber:'amber', Rose:'rose'})) {
    await page.selectOption('#palette',name)
    const [image,color] = await page.evaluate(async art => {
     const img = new Image()
     img.src = '/static/'+art+'.svg'
     await img.decode()
     return [getComputedStyle(document.querySelector('section')).backgroundImage,
             getComputedStyle(document.body).backgroundColor]
    },art)
    assert(image.includes('/'+art+'.svg'))
    colors.add(color)
   }
   assert.equal(colors.size,4)
   await page.click('#mode')
  }
  await page.reload()
  assert.equal(await page.inputValue('#palette'),'Rose')
  await page.click('#certNav')
  for (const name of ['Atlas','Orion']) {
   const row = page.locator('#certRows tr').filter({hasText:name})
   await row.locator('button').click()
   await page.click('#prepare')
   if (name==='Orion') await page.fill('[name=verified]',await page.innerText('#samplePin'))
   await page.fill('[name=confirm]',name.toLowerCase()+'.example:10000')
   await page.click('#renewForm button')
   await page.getByText('Simulated renewal complete').waitFor()
   await page.click('#closeBtn')
   assert.match(await row.innerText(),/Valid dates/)
  }
  assert.equal(await page.isVisible('#expiryNotice'),false)
  await page.click('#historyBtn')
  await page.waitForSelector('#logRows details')
  assert.equal(await page.locator('#logRows details').filter({hasText:'Certificate renewed'}).count(),2)
  await page.click('#fleet')
  const atlas=page.locator('#servers tr').filter({hasText:'Atlas'})
  await atlas.locator('.rebootBadge').click()
  await page.check('#stopDocker')
  await page.click('#reviewDocker')
  await page.waitForSelector('#changeDocker')
  assert.match(await page.innerText('#content'),/postgres, reverse-proxy/)
  await page.fill('#rebootForm input','REBOOT 1 WITH DOCKER')
  await page.click('#rebootForm .danger')
  await page.waitForSelector('.rebootProgress')
  await atlas.locator('.rebootProgress').waitFor({state:'hidden',timeout:22000})
  await atlas.locator('.uptime').waitFor()
  assert.equal(await atlas.locator('.rebootBadge').count(),0)
  await page.click('#historyBtn')
  await page.locator('#logRows > details').filter({hasText:'Reboot confirmed'}).locator(':scope > summary').click()
  assert.match(await page.innerText('.rebootReport'),/2 of 2/)
  assert.match(await page.innerText('.rebootReport'),/postgres/)
  const longName='archive-'+ 'x'.repeat(80)
  const sample={id:'reboot',kind:'Reboot',name:'Atlas',address:'atlas.example',time:1700000000,
   duration:102,status:'Reboot confirmed',outcome:'Completed',packages:[],detail:'Stopping web, db, '+longName,
   dockerResult:{stopped:['web','db',longName],requested:['db',longName],healthy:['web']}}
  await page.route('**/activity',route=>route.fulfill({json:[sample,
   {...sample,id:'skip',dockerResult:{stopped:['web']}}]}))
  await page.click('#historyBtn')
  const report=page.locator('[data-id="reboot"]')
  await report.locator(':scope > summary').click()
  assert.match(await report.innerText(),/1m 42s/)
  assert.match(await report.innerText(),/3 of 3/)
  await report.locator('[data-id="reboot-requested"] summary').click()
  assert((await report.innerText()).includes(longName))
  await page.fill('#logSearch','archive-')
  assert(await page.isVisible('[data-id="reboot-requested"] ul'))
  for(const width of [390,1280]){
   await page.setViewportSize({width,height:844})
   for(let mode=0;mode<2;mode++){
    for(const name of ['Violet','Lagoon','Amber','Rose']){
     await page.selectOption('#palette',name)
     assert(await report.evaluate(el=>el.scrollWidth<=el.clientWidth+1&&el.getBoundingClientRect().right<=innerWidth))
    }
    await page.click('#mode')
   }
  }
  await page.fill('#logSearch','')
  await page.click('[data-id="skip"] > summary')
  assert.match(await page.innerText('[data-id="skip"]'),/Not checked/)
  await page.click('#settingsNav')
  await page.waitForSelector('#cfg-schedule')
  assert(await page.isDisabled('#saveAlerts'))
  assert.equal(await page.locator('#releaseInfo').count(),0)
  assert.deepEqual(errors,[])
  console.log(engine.name(),'demo passed')
 } finally { await browser.close() }
}
check({chromium,webkit}[process.argv[2]]).catch(e=>{console.error(e);process.exitCode=1})
