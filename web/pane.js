import { control, zoomControl } from './ui.js'
import { ic } from './icons.js'
const SLICES_PER_SECOND = 6.5
const clamp = (x, l, h) => Math.max(l, Math.min(x, h))
// Weak keys release frame buffers and measurements when a file is closed.
const cache = new WeakMap()
const measures = new WeakMap()
async function load(im) {
  if (!cache.has(im)) cache.set(im, im.readPixels())
  return cache.get(im)
}
// DICOM LINEAR window for an unsigned 16-bit pixel buffer.
function frame(im, data, w, c) {
  const can = document.createElement('canvas')
  can.width = im.cols
  can.height = im.rows
  const ctx = can.getContext('2d', { alpha: false })
  const image = ctx.createImageData(im.cols, im.rows),
    pixels = new Uint32Array(image.data.buffer)
  const lut = new Uint32Array(65536),
    k = 255 / Math.max(1, w - 1)
  for (let i = 0; i < lut.length; i++) {
    const g = w === 1 ? (i > c - 0.5 ? 255 : 0) : clamp(Math.round((i - c + 0.5) * k + 127.5), 0, 255)
    lut[i] = 0xff000000 | (g * 0x010101)
  }
  for (let i = 0; i < data.length; i++) pixels[i] = lut[data[i]]
  ctx.putImageData(image, 0, 0)
  return can
}
export async function thumbnail(canvas, im) {
  const ctx = canvas.getContext('2d', { alpha: false })
  try {
    const src = frame(im, await load(im), im.width, im.center)
    const scale = Math.min(
      canvas.width / (im.cols * im.spacing[1]),
      canvas.height / (im.rows * im.spacing[0]),
    )
    const w = im.cols * im.spacing[1] * scale,
      h = im.rows * im.spacing[0] * scale
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(src, (canvas.width - w) / 2, (canvas.height - h) / 2, w, h)
  } catch {
    canvas.classList.add('failed')
  }
}
function direction(v, sign) {
  return v
    .map((n, i) => [Math.abs(n), (n * sign > 0 ? 'LPH' : 'RAF')[i]])
    .sort((a, b) => b[0] - a[0])
    .filter((v) => v[0] > 0.25)
    .map((v) => v[1])
    .join('')
}
export function homeIndex(s) {
  return Math.floor(s.images.length / 2)
}
export function defaultState(s) {
  return { series: s, index: homeIndex(s), zoom: 1, x: 0, y: 0, window: null }
}
export class Pane {
  constructor(el, state, app) {
    this.el = el
    this.state = state
    this.app = app
    this.dead = false
    this.seq = 0
    this.raf = 0
    this.timer = 0
    this.wheel = 0
    const t = app.t
    el.innerHTML =
      '<div class="surface" tabindex="0" role="group">' +
      '<canvas class="scan"></canvas><div class="indicator" role="status" hidden></div>' +
      '<div class="corner upper"><strong></strong><div class="dim"></div></div>' +
      '<div class="corner technical"></div>' +
      '<div class="compass north"></div><div class="compass east"></div><div class="compass south"></div><div class="compass west"></div>' +
      '<div class="corner windowText"></div>' +
      zoomControl({
        zoomOut: t('Zoom out', 'Verkleinern'),
        zoomIn: t('Zoom in', 'Vergrößern'),
        fit: t('Fit to view', 'Einpassen'),
      }) +
      '<button class="clearLine" hidden>' +
      ic('close', 16) +
      t('Clear measurement', 'Messung löschen') +
      '</button></div>' +
      '<div class="transport"><div class="track">' +
      control('play', 'play', t('Play', 'Abspielen')) +
      '<span class="vsep"></span>' +
      control('prev', 'left', t('Previous slice', 'Vorheriges Bild')) +
      '<input class="slider" type="range" min="1" step="1" aria-label="' +
      t('Slice', 'Schicht') +
      '">' +
      control('next', 'right', t('Next slice', 'Nächstes Bild')) +
      '<div class="counter"></div></div></div>'
    this.q = (s) => el.querySelector(s)
    this.stage = this.q('.surface')
    this.canvas = this.q('.scan')
    this.ctx = this.canvas.getContext('2d', { alpha: false })
    this.range = this.q('input')
    this.events()
    this.ro = new ResizeObserver(() => this.requestDraw())
    this.ro.observe(this.stage)
    this.show()
  }
  destroy() {
    this.dead = true
    this.seq++
    this.stop()
    this.ro.disconnect()
    cancelAnimationFrame(this.raf)
  }
  get image() {
    return this.state.series.images[this.state.index]
  }
  get win() {
    return this.state.window || [this.image.width, this.image.center]
  }
  get line() {
    return measures.get(this.image)
  }
  setLine(image, line) {
    if (line) measures.set(image, line)
    else measures.delete(image)
    this.app.measurementChanged(image)
  }
  activate() {
    this.app.activate(this)
  }
  async show() {
    const version = ++this.seq,
      im = this.image,
      st = this.state,
      s = st.series,
      t = this.app.t
    const n = s.images.length
    this.q('strong').textContent = this.app.title(s)
    this.q('.dim').textContent = t('Series ', 'Serie ') + s.number + '  ·  ' + im.cols + ' × ' + im.rows
    this.stage.setAttribute(
      'aria-label',
      this.app.title(s) + ', ' + t('image ', 'Bild ') + (st.index + 1),
    )
    this.q('.technical').textContent = s.description + '\n' + im.thickness.toFixed(1) + ' mm'
    this.q('.technical').title = t('Sequence and slice thickness', 'Sequenz und Schichtdicke')
    const x = im.orientation.slice(0, 3),
      y = im.orientation.slice(3)
    for (const [name, v, sign] of [
      ['west', x, -1],
      ['east', x, 1],
      ['north', y, -1],
      ['south', y, 1],
    ]) {
      this.q('.' + name).textContent = direction(v, sign)
    }
    this.range.max = n
    this.range.value = st.index + 1
    this.range.style.setProperty('--pos', (st.index / Math.max(1, n - 1)) * 100 + '%')
    this.q('.counter').style.setProperty('--digits', String(n).length)
    this.q('.counter').innerHTML =
      '<span>' + t('Slice', 'Bild') + '</span> <b>' + (st.index + 1) + '</b><i>/</i>' + n
    this.q('.prev').disabled = st.index === 0
    this.q('.next').disabled = st.index === n - 1
    this.data = null
    this.source = null
    this.q('.indicator').hidden = true
    this.q('.windowText').textContent = ''
    this.requestDraw()
    try {
      const data = await load(im)
      if (this.seq !== version) return
      this.data = data
      this.rewindow()
      for (let delta of [1, -1, 2, -2]) {
        const target = s.images[st.index + delta]
        if (target) load(target).catch(() => {})
      }
    } catch {
      if (this.seq !== version) return
      this.stop()
      const msg = this.q('.indicator')
      msg.hidden = false
      msg.textContent = t(
        'Image unavailable. Reopen Spine.',
        'Bild nicht verfügbar. Spine erneut öffnen.',
      )
    }
    if (version === this.seq) this.requestDraw()
  }
  rewindow() {
    const [w, c] = this.win
    if (this.data) this.source = frame(this.image, this.data, w, c)
    this.q('.windowText').innerHTML = `<div><span>W</span> ${w}</div><div><span>L</span> ${c}</div>`
    this.requestDraw()
  }
  requestDraw() {
    if (!this.raf && !this.dead)
      this.raf = requestAnimationFrame(() => {
        this.raf = 0
        this.draw()
      })
  }
  geometry() {
    const s = this.state,
      im = this.image,
      W = this.stage.clientWidth,
      H = this.stage.clientHeight
    const w = im.spacing[1] * im.cols,
      h = im.spacing[0] * im.rows
    const fit = Math.max(0.001, Math.min((W - 14) / w, (H - 12) / h))
    const z = fit * s.zoom
    s.x = clamp(s.x, -w * z * 0.78, w * z * 0.78)
    s.y = clamp(s.y, -h * z * 0.78, h * z * 0.78)
    return { W, H, x: (W - w * z) / 2 + s.x, y: (H - h * z) / 2 + s.y, w: w * z, h: h * z, z }
  }
  draw() {
    const { W, H, x, y, w, h, z } = this.geometry(),
      d = window.devicePixelRatio || 1
    if (!W || !H) return
    const can = this.canvas,
      ctx = this.ctx
    if (can.width !== Math.round(W * d) || can.height !== Math.round(H * d)) {
      can.width = Math.round(W * d)
      can.height = Math.round(H * d)
    }
    ctx.setTransform(d, 0, 0, d, 0, 0)
    ctx.fillStyle = 'black'
    ctx.fillRect(0, 0, W, H)
    this.q('.zoomVal').textContent = Math.round(100 * this.state.zoom) + '%'
    this.q('.clearLine').hidden = !this.line
    if (!this.source) return
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(this.source, x, y, w, h)
    if (this.line) {
      const { a, b } = this.line
      const x1 = x + a[0] * z,
        y1 = y + a[1] * z,
        x2 = x + b[0] * z,
        y2 = y + b[1] * z
      const label = Math.hypot(a[0] - b[0], a[1] - b[1]).toFixed(1) + ' mm'
      ctx.beginPath()
      ctx.moveTo(x1, y1)
      ctx.lineTo(x2, y2)
      ctx.strokeStyle = '#0009'
      ctx.lineWidth = 4
      ctx.stroke()
      ctx.strokeStyle = ctx.fillStyle = '#73f6e2'
      ctx.lineWidth = 1.8
      ctx.stroke()
      for (const [xc, yc] of [
        [x1, y1],
        [x2, y2],
      ]) {
        ctx.beginPath()
        ctx.arc(xc, yc, 3.8, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.font = '600 13px SpineDM, Arial, sans-serif'
      const l = ctx.measureText(label).width + 14,
        tx = clamp((x1 + x2 - l) / 2, 4, W - l - 4),
        ty = clamp((y1 + y2) / 2 - 36, 4, H - 30)
      ctx.beginPath()
      ctx.roundRect(tx, ty, l, 24, 5)
      ctx.fill()
      ctx.fillStyle = '#00241f'
      ctx.fillText(label, tx + 7, ty + 17)
    }
  }
  step(n) {
    this.go(this.state.index + n)
  }
  go(i) {
    const k = clamp(i, 0, this.state.series.images.length - 1)
    if (k === this.state.index) return
    this.state.index = k
    this.show()
  }
  setZoom(v, px, py) {
    const st = this.state,
      { W, H } = this.geometry(),
      scale = clamp(v, 0.3, 12) / st.zoom
    st.x = (st.x - (px ?? W / 2) + W / 2) * scale + (px ?? W / 2) - W / 2
    st.y = (st.y - (py ?? H / 2) + H / 2) * scale + (py ?? H / 2) - H / 2
    st.zoom = clamp(v, 0.3, 12)
    this.requestDraw()
  }
  fit() {
    Object.assign(this.state, { x: 0, y: 0, zoom: 1 })
    this.requestDraw()
  }
  reset() {
    this.stop()
    this.fit()
    this.state.window = null
    this.setLine(this.image, null)
    this.rewindow()
  }
  choose(series) {
    this.stop()
    Object.assign(this.state, defaultState(series))
    this.show()
  }
  stop() {
    if (!this.timer) return
    clearInterval(this.timer)
    this.timer = 0
    const btn = this.q('.play')
    btn.innerHTML = ic('play')
    btn.title = this.app.t('Play', 'Abspielen')
    btn.setAttribute('aria-label', btn.title)
  }
  toggle() {
    if (this.timer) {
      this.stop()
      return
    }
    this.app.pause()
    const b = this.q('.play')
    b.innerHTML = ic('pause')
    b.title = this.app.t('Pause', 'Pause')
    b.setAttribute('aria-label', b.title)
    this.timer = setInterval(
      () => this.go((this.state.index + 1) % this.state.series.images.length),
      1000 / SLICES_PER_SECOND,
    )
  }
  events() {
    this.el.addEventListener('pointerdown', () => this.activate(), { capture: true })
    const bind = (s, fn) =>
      (this.q(s).onclick = () => {
        this.activate()
        fn()
      })
    bind('.prev', () => {
      this.stop()
      this.step(-1)
    })
    bind('.next', () => {
      this.stop()
      this.step(1)
    })
    bind('.less', () => this.setZoom(this.state.zoom / 1.2))
    bind('.more', () => this.setZoom(this.state.zoom * 1.2))
    bind('.zoomVal', () => this.fit())
    bind('.clearLine', () => this.setLine(this.image, null))
    bind('.play', () => this.toggle())
    this.range.oninput = () => {
      this.activate()
      this.stop()
      this.go(+this.range.value - 1)
    }
    const canvas = this.canvas,
      st = this.state
    canvas.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault()
        this.activate()
        this.stop()
        if (e.ctrlKey || e.metaKey) {
          this.setZoom(st.zoom * Math.exp(-e.deltaY * 0.01), e.offsetX, e.offsetY)
          return
        }
        const delta = e.deltaMode ? e.deltaY * 20 : e.deltaY
        if (performance.now() - this.lastWheel > 180 || delta * this.wheel < 0) this.wheel = 0
        this.wheel += delta
        this.lastWheel = performance.now()
        if (Math.abs(this.wheel) >= 32) {
          this.step(Math.sign(this.wheel))
          this.wheel = 0
        }
      },
      { passive: false },
    )
    this.stage.oncontextmenu = (e) => e.preventDefault()
    let drag,
      points = new Map()
    const pt = (e) => {
      const rect = canvas.getBoundingClientRect()
      return [e.clientX - rect.left, e.clientY - rect.top]
    }
    const inImage = (a, b, clip) => {
      const { x, y, z, w, h } = this.geometry()
      if (!clip && (a < x || b < y || a > x + w || b > y + h)) return null
      return [clamp(a - x, 0, w) / z, clamp(b - y, 0, h) / z]
    }
    function pinch() {
      const [a, b] = [...points.values()]
      return [Math.max(1, Math.hypot(a[0] - b[0], a[1] - b[1])), (a[0] + b[0]) / 2, (a[1] + b[1]) / 2]
    }
    canvas.onpointerdown = (e) => {
      if (!this.data) return
      this.stop()
      canvas.setPointerCapture(e.pointerId)
      const [x, y] = pt(e)
      points.set(e.pointerId, [x, y])
      if (points.size === 2) {
        if (drag?.tool === 'measure') this.setLine(drag.image, drag.prev)
        drag = { tool: 'pinch', pinch: pinch(), z: st.zoom }
        return
      }
      if (points.size > 2) return
      const tool = e.button === 1 ? 'pan' : e.button === 2 ? 'window' : this.app.tool()
      drag = {
        tool,
        x,
        y,
        sx: st.x,
        sy: st.y,
        z: st.zoom,
        index: st.index,
        win: this.win,
        image: this.image,
      }
      if (tool === 'measure') {
        const a = inImage(x, y, false)
        if (!a) {
          drag = null
          return
        }
        drag.prev = this.line
        this.setLine(drag.image, { a, b: a })
      }
    }
    canvas.onpointermove = (e) => {
      if (!points.has(e.pointerId) || !drag) return
      const [x, y] = pt(e)
      points.set(e.pointerId, [x, y])
      const dx = x - drag.x,
        dy = y - drag.y
      switch (drag.tool) {
        case 'pinch': {
          if (points.size !== 2) return
          const [d, u, v] = pinch()
          this.setZoom((drag.z * d) / drag.pinch[0], u, v)
          break
        }
        case 'scroll':
          this.go(drag.index + Math.round(dy / 15))
          break
        case 'pan':
          st.x = drag.sx + dx
          st.y = drag.sy + dy
          this.requestDraw()
          break
        case 'zoom':
          this.setZoom(drag.z * Math.exp(-dy / 155), drag.x, drag.y)
          break
        case 'window': {
          const scale = Math.max(0.5, this.image.width / 340)
          st.window = [
            clamp(Math.round(drag.win[0] + dx * scale), 1, 131072),
            clamp(Math.round(drag.win[1] + dy * scale), -65536, 131072),
          ]
          this.rewindow()
          break
        }
        case 'measure':
          if (this.image === drag.image && this.line) {
            this.setLine(drag.image, { a: this.line.a, b: inImage(x, y, true) })
          }
      }
    }
    canvas.onlostpointercapture = (e) => {
      points.delete(e.pointerId)
      if (drag?.tool === 'measure') {
        const line = measures.get(drag.image)
        if (line && (line.a === line.b || e.type === 'pointercancel' || this.image !== drag.image))
          this.setLine(drag.image, drag.prev)
      }
      drag = null
    }
    canvas.onpointercancel = canvas.onlostpointercapture
    canvas.ondblclick = () => {
      if (this.app.tool() !== 'measure') this.fit()
    }
  }
}
