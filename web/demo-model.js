// A procedural teaching phantom. Distances are illustrative scene units.
const count = 12
const span = 231

function center(t) {
  return {
    x: 2.4 * Math.sin(1.35 * Math.PI * t) - 0.7,
    y: span * (0.5 - t),
    z: 15 - 8.4 * Math.sin(2 * Math.PI * t - 0.13),
    rz: 11.6 + 5.2 * t,
  }
}

export function demoLevels() {
  return Array.from({ length: count }, (_, i) => {
    const s = i / (count - 1)
    const t = s * (0.84 + 0.16 * s)
    return { ...center(t), rx: 16.8 + 7.6 * t, ry: 6.85 + 2.05 * t }
  })
}

// Bend all components in the same frame so each endplate follows the
// local slope and the cord stays inside the arch throughout the bend.
function world(x, y, z) {
  const t = 0.5 - y / span
  const c = center(t)
  const slope = ((8.4 * 2 * Math.PI) / span) * Math.cos(2 * Math.PI * t - 0.13)
  const depth = z / Math.hypot(1, slope)
  return [c.x + x, y - depth * slope, c.z + depth]
}

function encode(values, float) {
  const bytes = new Uint8Array(values.length * 4)
  const view = new DataView(bytes.buffer)
  values.forEach((v, i) => {
    if (float) view.setFloat32(i * 4, v, true)
    else view.setUint32(i * 4, v, true)
  })
  let binary = ''
  for (let i = 0; i < bytes.length; i += 16384) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 16384))
  }
  return btoa(binary)
}

class Mesh {
  verts = []
  faces = []

  // A closed surface with shared rings and a single vertex at each pole.
  // The section axes are oriented so V cross U follows the loft.
  loft(rows, sides, point) {
    let prev
    for (let i = 0; i < rows; i++) {
      const first = this.verts.length / 3
      const pole = i === 0 || i === rows - 1
      for (let j = 0; j < (pole ? 1 : sides); j++) {
        const angle = (2 * Math.PI * j) / sides
        this.verts.push(...world(...point(i, Math.cos(angle), Math.sin(angle))))
      }
      if (i > 0) {
        for (let j = 0; j < sides; j++) {
          const k = (j + 1) % sides
          if (i === 1) this.faces.push(prev, first + j, first + k)
          else if (pole) this.faces.push(prev + j, first, prev + k)
          else this.faces.push(prev + j, first + j, first + k, prev + j, first + k, prev + k)
        }
      }
      prev = first
    }
  }

  pack() {
    return { verts: encode(this.verts, true), faces: encode(this.faces, false) }
  }
}

const boneProfile = [
  [-0.96, 0],
  [-0.98, 0.68],
  [-1, 0.86],
  [-0.97, 0.95],
  [-0.86, 1],
  [-0.7, 0.998],
  [-0.35, 0.952],
  [0, 0.94],
  [0.35, 0.952],
  [0.7, 0.998],
  [0.86, 1],
  [0.97, 0.95],
  [1, 0.86],
  [0.98, 0.68],
  [0.96, 0],
]
const discProfile = [
  [-1, 0],
  [-0.98, 0.75],
  [-0.89, 0.93],
  [-0.57, 0.98],
  [0, 1],
  [0.57, 0.98],
  [0.89, 0.93],
  [0.98, 0.75],
  [1, 0],
]

function endplates(mesh, profile, y, rx, ry, rz) {
  mesh.loft(profile.length, 40, (i, u, v) => {
    const [h, r] = profile[i]
    // Broad posterior corners and a shallow recess facing the canal.
    const x = u * (1 - 0.105 * v + 0.115 * v * v)
    const z = v + 0.135 * Math.max(0, -v) ** 8
    return [rx * r * x, y + ry * h, rz * r * z]
  })
}

// Sweep oval sections along a process. Each station gives its local
// center, horizontal radius and vertical radius.
function sweep(mesh, y, path) {
  mesh.loft(path.length, 16, (i, u, v) => {
    const [x, h, z, width, height] = path[i]
    const a = path[Math.max(0, i - 1)]
    const b = path[Math.min(i + 1, path.length - 1)]
    const dx = b[0] - a[0],
      dz = b[2] - a[2]
    const offset = (u * width) / Math.hypot(dx, dz)
    return [x - dz * offset, y + h + v * height, z + dx * offset]
  })
}

function posteriorElements(mesh, { y, rx, ry, rz }, t) {
  const root = 0.73 * rx
  const back = -rz - 18.8
  const half = [
    [0.51 * rx, 1, -0.35 * rz, 0, 0],
    [0.6 * rx, 1.3, -0.54 * rz, 4.3, 5.7],
    [0.67 * rx, 1.6, -0.79 * rz, 4.1, 5.2],
    [root, 1.9, -rz - 2, 3.7, 4.6],
    [root + 0.35, 1.55, -rz - 6, 4.2, 5.4],
    [root, 1, -rz - 10, 4.4, 6.1],
    [0.9 * root, 0.4, -rz - 13, 3.8, 6],
    [0.68 * root, -0.2, back + 3, 3.1, 5.3],
    [0.37 * root, -0.6, back + 0.9, 2.85, 5.1],
  ]
  sweep(mesh, y, [
    ...half.map(([x, ...rest]) => [-x, ...rest]),
    [0, -0.9, back, 3, 5.6],
    ...half.reverse(),
  ])

  for (const sign of [-1, 1]) {
    const length = 37 + 8.5 * t
    const rise = 4.8 - 6 * t
    const wing = [
      [root - 2, 1, -rz - 8, 0, 0],
      [root, 1, -rz - 8.5, 3.9, 4.4],
      [root + 4, 1.3, -rz - 9.5, 4.2, 4.1],
      [length * 0.67, 1.4 + rise * 0.33, -rz - 11.5, 3.35, 3],
      [length * 0.81, 1.2 + rise * 0.68, -rz - 13.3, 2.95, 2.8],
      [length - 4.7, 1 + rise, -rz - 14, 3.6, 3.6],
      [length - 2.4, 1 + rise, -rz - 14.2, 3.4, 3.4],
      [length - 0.8, 1 + rise, -rz - 14.3, 2.15, 2.3],
      [length, 1 + rise, -rz - 14.4, 0, 0],
    ]
    sweep(
      mesh,
      y,
      wing.map(([x, ...rest]) => [sign * x, ...rest]),
    )

    // Paired articular pillars, angled towards the neighboring level.
    for (const dir of [-1, 1]) {
      mesh.loft(13, 16, (i, u, v) => {
        const angle = Math.PI * (i / 12 - 0.5)
        const h = Math.sin(angle),
          r = Math.cos(angle)
        return [
          sign * (root - 0.9 + dir * 1.25) + r * u * 3.8,
          y + (dir * 0.78 + h * 0.66) * ry,
          -rz - 11.6 + dir * 1.7 + h * 1.6 + r * v * 3.3,
        ]
      })
    }
  }

  const drop = 14 - 7 * t
  sweep(mesh, y, [
    [0, -0.75, back + 2.8, 0, 0],
    [0, -1.25, back, 4.55, 5.2],
    [0, -2, back - 3, 4.15, 4.8],
    [0, -drop * 0.42, back - 7, 2.9, 4.4],
    [0, -drop * 0.73, back - 12, 2.45, 4.2],
    [0, -drop * 0.94, back - 16, 2.85, 4.2],
    [0, -drop, back - 18.5, 3.2, 4.1],
    [0, -drop, back - 20, 2.5, 3],
    [0, -drop, back - 21, 0, 0],
  ])
}

function neuralTube(rx, rz) {
  const mesh = new Mesh()
  const steps = 96
  const cap = [
    [1.6, 0],
    [1.6, 0.74],
    [1.3, 0.91],
    [0.8, 0.98],
  ]
  const end = steps + 2 * cap.length
  mesh.loft(end + 1, 32, (i, u, v) => {
    const t = Math.min(1, Math.max(0, (i - cap.length) / steps))
    const [offset, scale] = cap[Math.min(i, end - i)] ?? [0, 1]
    const y = (0.5 - t) * (span + 13 + 2 * offset)
    const depth = center(0.5 - y / span).rz + 8.6
    const r = scale * (1 + 0.075 * Math.sin(2 * Math.PI * t))
    return [u * rx * r, y, -depth - v * rz * r]
  })
  return mesh.pack()
}

export function demoModel() {
  const bones = new Mesh()
  const discs = new Mesh()
  const levels = demoLevels()
  levels.forEach((level, i) => {
    const { y, rx, ry, rz } = level
    endplates(bones, boneProfile, y, rx, ry, rz)
    posteriorElements(bones, level, i / (count - 1))
    const next = levels[i + 1]
    if (next) {
      const top = y - ry,
        bottom = next.y + next.ry
      endplates(
        discs,
        discProfile,
        (top + bottom) / 2,
        (rx + next.rx) * 0.46,
        (top - bottom) / 2 + 0.38,
        (rz + next.rz) * 0.46,
      )
    }
  })
  return [bones.pack(), discs.pack(), neuralTube(7.1, 6.7), neuralTube(4.2, 4.1)]
}
