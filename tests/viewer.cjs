// Run against serve.py. No disk imports or remote requests.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const origin = 'http://127.0.0.1:' + (process.env.SPINE_PORT || '8791')

function file(record) {
  return {
    name: 'synthetic.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(record)),
  }
}

async function test(page) {
  const unexpected = []
  const errors = []
  page.on('pageerror', (err) => errors.push(err.message))
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text())
  })
  await page.route('**/*', (route) => {
    const req = route.request()
    const url = new URL(req.url())
    if (
      url.origin !== origin ||
      req.method() !== 'GET' ||
      url.search ||
      !/^\/(?:[a-z-]+\.(?:css|js)|logo\.svg|fonts\/dm-sans\.woff2)?$/.test(url.pathname)
    ) {
      unexpected.push(url.pathname)
      return route.abort()
    }
    return route.continue()
  })
  const $ = (s) => page.locator(s)
  const click = (s) => $(s).click()
  const open = () => click('.mast .open-file')
  const drawn = (selector) =>
    page.waitForFunction((s) => {
      const canvas = document.querySelector(s)
      if (!canvas || canvas.width < 5) return false
      const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data
      for (let i = 0; i < pixels.length; i += 4 * 43) if (pixels[i] > 45 && pixels[i + 3]) return true
      return false
    }, selector)
  await page.goto(origin)
  await drawn('.scan')
  assert.equal(await $('.seriesItem').count(), 3)
  const slider = $('.panes input[type=range]')
  const initial = await slider.inputValue()
  await click('.play')
  await page.waitForFunction((v) => document.querySelector('.panes input').value !== v, initial)
  await click('.play')
  await click('[data-id=compare]')
  assert.equal(await $('.scan').count(), 2)
  await click('[data-id=window]')
  assert.equal(await $('[data-id=window]').getAttribute('aria-pressed'), 'true')
  await click('.language')
  assert.equal(await $('html').getAttribute('lang'), 'de')
  await click('.language')
  await click('#tab-model')
  await drawn('.sr3d-stage canvas')
  const renderer = await $('.sr3d-stage canvas').getAttribute('data-renderer')
  assert.ok(['webgl2', 'cpu'].includes(renderer))
  const discs = $('.sr3d-toggles button').nth(1)
  await discs.click()
  assert.equal(await discs.getAttribute('aria-pressed'), 'false')
  await click('.sr3d-save')
  await click('.sr3d-extras [type=submit]')
  assert.equal(await $('.sr3d-recall').count(), 1)
  await click('[data-page=opacity]')
  assert.equal(await $('.sr3d-ranges input').nth(1).isDisabled(), true)

  await open()
  await $('#file').setInputFiles(file({ format: 'unexpected' }))
  await $('.dialog-error').waitFor({ state: 'visible' })
  await $('#file').setInputFiles(
    file({
      format: 'spine-local-v1',
      series: [
        {
          title: 'Axial',
          images: [
            {
              rows: 2,
              cols: 2,
              spacing: [1, 1],
              thickness: 1,
              orientation: [1, 0, 0, 0, 1, 0],
              center: 100,
              width: 200,
              pixels: Buffer.from([0, 0, 64, 0, 128, 0, 200, 0]).toString('base64'),
            },
          ],
        },
      ],
    }),
  )
  await drawn('.scan')
  assert.equal(await $('#tab-model').count(), 0)
  assert.equal(await $('.study h1').innerText(), 'Local study')
  await open()
  const triangle = {
    verts: Buffer.from(new Float32Array([-90, -90, 0, 90, -90, 0, 0, 90, 0]).buffer).toString('base64'),
    faces: Buffer.from(new Uint32Array([0, 1, 2]).buffer).toString('base64'),
  }
  const empty = { verts: '', faces: '' }
  await $('#file').setInputFiles(
    file({ format: 'spine-model-v1', layers: [triangle, empty, empty, empty] }),
  )
  await drawn('.sr3d-stage canvas')
  assert.equal(await $('#tab-images').count(), 0)
  assert.equal(await $('.sr3d-toggles button:visible').count(), 1)
  assert.equal(await $('.sr3d-recall').count(), 0)
  await open()
  await click('.demo-return')
  await drawn('.scan')
  assert.equal(await $('.seriesItem').count(), 3)
  await page.setViewportSize({ width: 390, height: 844 })
  for (const selector of ['#tab-images', '#tab-model']) {
    await click(selector)
    await drawn(selector === '#tab-images' ? '.scan' : '.sr3d-stage canvas')
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  }
  assert.deepEqual(errors, [])
  assert.deepEqual(unexpected, [])
  console.log('Passed with', renderer, 'including synthetic file imports and request checks.')
}

async function run() {
  const browser = await chromium.launch({
    executablePath: process.env.SPINE_BROWSER,
    args: process.env.SPINE_CPU ? ['--disable-webgl'] : [],
  })
  try {
    const page = await browser.newPage({
      viewport: { width: 1360, height: 840 },
      serviceWorkers: 'block',
    })
    page.setDefaultTimeout(10000)
    await test(page)
  } finally {
    await browser.close()
  }
}
run().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
