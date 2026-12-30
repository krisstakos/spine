// The only source of input is a File chosen by the user. Never render file text as markup.
function check(ok) {
  if (!ok) throw new Error('Unsupported file')
}
const size = (n, limit) => Number.isInteger(n) && n > 0 && n <= limit
const positive = (n) => Number.isFinite(n) && n > 0 && n < 10000
const vector = (items, n) => Array.isArray(items) && items.length === n && items.every(Number.isFinite)
function decode(s) {
  check(typeof s === 'string')
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(s).buffer
  return Uint8Array.from(atob(s), (c) => c.charCodeAt(0)).buffer
}
function fromImages(items) {
  let id = 0,
    bytes = 0
  check(Array.isArray(items) && size(items.length, 32))
  const series = items.map(({ title, images }, index) => {
    check(['Axial', 'Sagittal', 'Coronal', 'Oblique'].includes(title))
    check(Array.isArray(images) && size(images.length, 512 - id))
    const frames = images.map(
      ({ rows, cols, spacing, thickness, orientation, width, center, pixels }) => {
        check(size(rows, 2048) && size(cols, 2048) && vector(spacing, 2) && spacing.every(positive))
        check(
          positive(thickness) &&
            vector(orientation, 6) &&
            orientation.every((v) => Math.abs(v) <= 1.0001),
        )
        check(Number.isFinite(width) && width >= 1 && Number.isFinite(center))
        const length = rows * cols * 2
        bytes += length
        check(
          bytes <= 128 * 1024 ** 2 &&
            typeof pixels === 'string' &&
            pixels.length === Math.ceil(length / 3) * 4,
        )
        const buffer = decode(pixels)
        check(buffer.byteLength === length)
        return {
          id: id++,
          rows,
          cols,
          spacing,
          thickness,
          orientation,
          width,
          center,
          readPixels: () => new Uint16Array(buffer),
        }
      },
    )
    return { number: index + 1, title, description: 'MR · ' + title, images: frames }
  })
  return { demo: false, series, model: null }
}

function fromMeshes(layers) {
  check(Array.isArray(layers) && layers.length === 4)
  let triangles = 0,
    vertices = 0
  const mesh = layers.map(({ verts, faces }) => {
    check(
      typeof verts === 'string' &&
        typeof faces === 'string' &&
        verts.length + faces.length <= 24 * 1024 ** 2,
    )
    const v = new Float32Array(decode(verts)),
      f = new Uint32Array(decode(faces))
    vertices += v.length / 3
    triangles += f.length / 3
    check(vertices <= 600000 && triangles <= 1000000 && v.length % 3 === 0 && f.length % 3 === 0)
    check(v.every((n) => Number.isFinite(n) && Math.abs(n) < 1000) && f.every((i) => i < v.length / 3))
    check(!v.length === !f.length)
    return { verts, faces }
  })
  check(triangles > 0)
  return { demo: false, series: [], model: () => mesh }
}

export async function readLocal(file) {
  check(size(file.size, 180 * 1024 ** 2))
  const record = JSON.parse(await file.text())
  if (record.format === 'spine-local-v1') return fromImages(record.series)
  if (record.format === 'spine-model-v1') return fromMeshes(record.layers)
  throw new Error('Unsupported file')
}
