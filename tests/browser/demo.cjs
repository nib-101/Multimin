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
  await page.click('#settingsNav')
  await page.waitForSelector('#cfg-schedule')
  assert(await page.isDisabled('#saveAlerts'))
  assert.equal(await page.locator('#releaseInfo').count(),0)
  assert.deepEqual(errors,[])
  console.log(engine.name(),'demo passed')
 } finally { await browser.close() }
}
check({chromium,webkit}[process.argv[2]]).catch(e=>{console.error(e);process.exitCode=1})
