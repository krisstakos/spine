// Generate cross sections of the same four synthetic meshes shown in 3D.
// Viewer space has +X left, +Y superior and +Z anterior. Each entry describes
// the horizontal, vertical and through-plane axes and a sampling interval.
import { demoModel } from './demo-model.js'

const planes = [
  {
    title: 'Sagittal',
    axes: [2, 1, 0],
    orientation: [0, 1, 0, 0, 0, -1],
    slices: 31,
    step: 1.4,
    offset: 0,
    scale: 2,
  },
  {
    title: 'Coronal',
    axes: [0, 1, 2],
    orientation: [1, 0, 0, 0, 0, -1],
    slices: 35,
    step: 1.8,
    offset: 5,
    scale: 2,
  },
  {
    title: 'Axial',
    axes: [0, 2, 1],
    orientation: [1, 0, 0, 0, 1, 0],
    slices: 65,
    step: 3.8,
    offset: 0,
    scale: 4,
  },
]

function decode(s, Type) {
  return new Type(Uint8Array.from(atob(s), (c) => c.charCodeAt(0)).buffer)
}

// Accumulate signed intersections per row. Nonzero winding keeps overlapping
// solids filled, even where an arch connects to a vertebral body.
function section({ v, f }, spec, plane, rows, cols) {
  const [u, w, d] = spec.axes
  const sx = u === 2 ? -spec.scale : spec.scale
  const edges = new Int16Array(rows * (cols + 1))
  for (let i = 0; i < f.length; i += 3) {
    let a = 3 * f[i + 2],
      ax,
      ay,
      bx,
      by
    for (let j = i; j < i + 3; j++) {
      const b = 3 * f[j]
      const va = v[a + d],
        vb = v[b + d]
      if (va < plane !== vb < plane) {
        const t = (plane - va) / (vb - va)
        const x = cols / 2 + sx * (v[a + u] + (v[b + u] - v[a + u]) * t)
        const y = rows / 2 - spec.scale * (v[a + w] + (v[b + w] - v[a + w]) * t)
        if (va < plane) {
          ax = x
          ay = y
        } else {
          bx = x
          by = y
        }
      }
      a = b
    }
    if (ay === undefined || ay === by) continue
    const end = Math.min(rows, Math.ceil(Math.max(ay, by)))
    for (let y = Math.max(0, Math.ceil(Math.min(ay, by))); y < end; y++) {
      const x = Math.ceil(ax + ((bx - ax) * (y - ay)) / (by - ay))
      edges[y * (cols + 1) + Math.max(0, Math.min(cols, x))] += ay < by ? 1 : -1
    }
  }
  return edges
}

function slice(meshes, spec, index, rows, cols) {
  const plane = (index - (spec.slices - 1) / 2) * spec.step + spec.offset
  const labels = new Uint8Array(rows * cols)
  for (const [layer, mesh] of meshes.entries()) {
    const edges = section(mesh, spec, plane, rows, cols)
    for (let row = 0; row < rows; row++) {
      let inside = 0
      for (let col = 0; col < cols; col++) {
        inside += edges[row * (cols + 1) + col]
        if (inside) labels[row * cols + col] = layer + 1
      }
    }
  }
  // Procedural contrast and grain are visual aids, not MRI simulation.
  const data = new Uint16Array(rows * cols)
  let seed = 891 + index
  const noise = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296 - 0.5
  const tone = [0, 1470, 690, 2080, 960]
  for (let y = 1; y < rows - 1; y++)
    for (let x = 1; x < cols - 1; x++) {
      const i = y * cols + x,
        label = labels[i]
      const dx = (x - cols / 2) / (cols * 0.45),
        dy = (y - rows / 2) / (rows * 0.48)
      const r = dx * dx + dy * dy
      const grain = noise() + noise() + noise()
      if (label) {
        const border =
          labels[i - 1] !== label ||
          labels[i + 1] !== label ||
          labels[i - cols] !== label ||
          labels[i + cols] !== label
        const light =
          0.9 + 0.08 * Math.sin(0.063 * x + 0.034 * y) + 0.05 * Math.cos(0.19 * y - 0.09 * x)
        data[i] = Math.max(0, tone[label] * light * (border ? 0.49 : 1) + grain * 210)
      } else if (r < 1) {
        const rings = 210 * Math.exp(-900 * (r - 0.94) ** 2) + 65 * Math.cos(25 * r + 3 * dx)
        data[i] = Math.max(0, 235 + grain * 110 + rings + 100 * (1 - r))
      }
    }
  return data
}

export function demoStudy() {
  const layers = demoModel()
  const meshes = layers.map(({ verts, faces }) => ({
    v: decode(verts, Float32Array),
    f: decode(faces, Uint32Array),
  }))
  let id = 0
  const series = planes.map((spec, idx) => {
    const rows = spec.title === 'Axial' ? 448 : 576
    const cols = spec.title === 'Axial' ? 512 : 352
    const images = Array.from({ length: spec.slices }, (_, i) => ({
      id: id++,
      rows,
      cols,
      orientation: spec.orientation,
      spacing: [1 / spec.scale, 1 / spec.scale],
      thickness: spec.step,
      width: 2460,
      center: 1230,
      readPixels: () => slice(meshes, spec, i, rows, cols),
    }))
    return { number: idx + 1, title: spec.title, description: 'Synthetic · ' + spec.title, images }
  })
  return { demo: true, model: () => layers, series }
}
