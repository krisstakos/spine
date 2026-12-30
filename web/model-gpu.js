// Orthographic model rendering. Keep the visible canvas 2D for snapshots and CPU fallback.
const meshVertex = `#version 300 es
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
uniform vec4 rotation; // cos(yaw), sin(yaw), cos(pitch), sin(pitch)
uniform vec3 scale;
uniform vec2 offset;
uniform vec3 color;
out vec3 lit;

vec3 rotateView(vec3 v) {
  float z = rotation.y * v.x + rotation.x * v.z;
  return vec3(rotation.x * v.x - rotation.y * v.z,
              rotation.z * v.y - rotation.w * z,
              rotation.w * v.y + rotation.z * z);
}
void main() {
  gl_Position = vec4(rotateView(position) * scale + vec3(offset, 0.0), 1.0);
  vec3 n = rotateView(normal);
  float diffuse = max(0.0, dot(n, vec3(-0.52, 0.66, 0.54)));
  float edge = pow(clamp(1.0 - n.z, 0.0, 1.0), 3.0);
  float spec = pow(max(0.0, dot(n, vec3(-0.285, 0.376, 0.881))), 24.0);
  float sh = 0.5 + 0.51 * diffuse + 0.1 * n.y + 0.05 * n.z;
  // Interpolate unclamped vertex colours, then let RGBA8 clamp at the pixel.
  lit = (color * sh + vec3(16.0 * spec + 23.0 * edge)) / 255.0;
}`

const meshFragment = `#version 300 es
precision highp float;
in vec3 lit;
out vec4 pixel;
void main() { pixel = vec4(lit, 1.0); }`

const screenVertex = `#version 300 es
void main() {
  vec2 p = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0);
  gl_Position = vec4(p, 0.0, 1.0);
}`

const compositeFragment = `#version 300 es
precision highp float;
uniform highp sampler2DArray colors;
uniform highp sampler2DArray depths;
uniform vec4 opacity;
uniform int count;
out vec4 pixel;
void main() {
  float z[4];
  vec4 layers[4];
  int used = 0;
  // Stable front-to-back insertion. The opaque group wins equal-depth ties.
  for (int i = 0; i < count; ++i) {
    ivec3 p = ivec3(gl_FragCoord.xy, i);
    float depth = texelFetch(depths, p, 0).r;
    if (depth == 0.0) continue;
    int j = used++;
    while (j > 0 && z[j-1] < depth) {
      z[j] = z[j-1];
      layers[j] = layers[j-1];
      --j;
    }
    z[j] = depth;
    layers[j] = texelFetch(colors, p, 0) * opacity[i];
  }
  // drawImage consumes premultiplied RGBA.
  pixel = vec4(0.0);
  for (int i = 0; i < used; ++i) pixel += (1.0 - pixel.a) * layers[i];
}`

function program(gl, vertex, fragment) {
  const result = gl.createProgram()
  for (const [type, source] of [
    [gl.VERTEX_SHADER, vertex],
    [gl.FRAGMENT_SHADER, fragment],
  ]) {
    const shader = gl.createShader(type)
    gl.shaderSource(shader, source)
    gl.compileShader(shader)
    gl.attachShader(result, shader)
    gl.deleteShader(shader)
  }
  gl.linkProgram(result)
  if (!gl.getProgramParameter(result, gl.LINK_STATUS)) {
    gl.deleteProgram(result)
    throw new Error('Model shader unavailable')
  }
  return result
}

function decode(s) {
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(s).buffer
  const raw = atob(s)
  const bytes = new Uint8Array(raw.length)
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i)
  return bytes.buffer
}

function upload(gl, item) {
  const v = new Float32Array(decode(item.verts))
  const indices = new Uint32Array(decode(item.faces))
  if (v.length % 3 || indices.length % 3) throw new Error('Invalid model triples')
  // Accumulate area-weighted normals exactly once, in source triangle order.
  const n = new Float32Array(v.length)
  for (let i = 0; i < indices.length; i += 3) {
    const a = 3 * indices[i],
      b = 3 * indices[i + 1],
      c = 3 * indices[i + 2]
    if (Math.max(a, b, c) >= v.length) throw new Error('Invalid model index')
    const x = v[b] - v[a],
      y = v[b + 1] - v[a + 1],
      z = v[b + 2] - v[a + 2]
    const x2 = v[c] - v[a],
      y2 = v[c + 1] - v[a + 1],
      z2 = v[c + 2] - v[a + 2]
    const nx = y * z2 - y2 * z,
      ny = z * x2 - z2 * x,
      nz = x * y2 - x2 * y
    for (let j = i; j < i + 3; j++) {
      const k = 3 * indices[j]
      n[k] += nx
      n[k + 1] += ny
      n[k + 2] += nz
    }
  }
  item.filterNormals?.(n, indices)
  let radius2 = 0
  for (let i = 0; i < n.length; i += 3) {
    radius2 = Math.max(radius2, v[i] ** 2 + v[i + 1] ** 2 + v[i + 2] ** 2)
    const length = Math.hypot(n[i], n[i + 1], n[i + 2]) || 1
    n[i] /= length
    n[i + 1] /= length
    n[i + 2] /= length
  }
  if (!Number.isFinite(radius2)) throw new Error('Invalid model coordinates')
  const vao = gl.createVertexArray()
  gl.bindVertexArray(vao)
  const buffers = [v, n, indices].map((array, i) => {
    const buffer = gl.createBuffer()
    const target = i === 2 ? gl.ELEMENT_ARRAY_BUFFER : gl.ARRAY_BUFFER
    gl.bindBuffer(target, buffer)
    gl.bufferData(target, array, gl.STATIC_DRAW)
    if (i !== 2) {
      gl.enableVertexAttribArray(i)
      gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 0, 0)
    }
    return buffer
  })
  gl.bindVertexArray(null)
  return { vao, buffers, count: indices.length, radius: Math.sqrt(radius2) }
}

export function createGpuRenderer(data, colors) {
  let canvas, gl, mesh, composite, uniforms, depthScale, maxSize
  let disposed = false
  const layers = [],
    textures = [],
    targets = []
  const alpha = new Float32Array(4)

  function releaseTargets() {
    for (const f of targets) gl.deleteFramebuffer(f)
    for (const t of textures) gl.deleteTexture(t)
    targets.length = textures.length = 0
  }

  function dispose() {
    if (disposed || !gl) return
    disposed = true
    releaseTargets()
    for (const layer of layers) {
      gl.deleteVertexArray(layer.vao)
      for (const buffer of layer.buffers) gl.deleteBuffer(buffer)
    }
    if (mesh) gl.deleteProgram(mesh)
    if (composite) gl.deleteProgram(composite)
    if (!gl.isContextLost?.()) gl.getExtension?.('WEBGL_lose_context')?.loseContext()
  }

  try {
    if (data.length !== 4 || colors.length !== 4) return null
    canvas = document.createElement('canvas')
    gl = canvas.getContext('webgl2', {
      alpha: true,
      premultipliedAlpha: true,
      depth: true,
      antialias: false,
    })
    if (!gl) return null
    maxSize = Math.min(gl.getParameter(gl.MAX_TEXTURE_SIZE), gl.getParameter(gl.MAX_RENDERBUFFER_SIZE))
    if (!gl.getParameter(gl.DEPTH_BITS)) throw new Error('Missing depth buffer')
    mesh = program(gl, meshVertex, meshFragment)
    uniforms = {}
    for (const key of ['rotation', 'offset', 'scale', 'color']) {
      uniforms[key] = gl.getUniformLocation(mesh, key)
    }
    for (const item of data) layers.push(upload(gl, item))
    // All rotations fit inside this sphere. Reserve depth zero for empty pixels.
    depthScale = 0.99999 / Math.max(1, ...layers.map((layer) => layer.radius))
    gl.disable(gl.DITHER)
    gl.enable(gl.CULL_FACE) // CCW in GL corresponds to negative determinant in canvas coordinates.
    gl.depthFunc(gl.GREATER)
    gl.clearDepth(0)
    if (gl.getError() !== gl.NO_ERROR || gl.isContextLost()) throw new Error('Model upload failed')
  } catch {
    dispose()
    return null
  }

  // Allocate only for transparency, one slice per CPU surface group.
  function prepareTargets(W, H, count) {
    if (targets.length === count) return
    releaseTargets()
    if (!count) return
    if (!composite) {
      composite = program(gl, screenVertex, compositeFragment)
      gl.useProgram(composite)
      for (const key of ['opacity', 'count', 'colors', 'depths']) {
        uniforms[key] = gl.getUniformLocation(composite, key)
      }
      gl.uniform1i(uniforms.colors, 0)
      gl.uniform1i(uniforms.depths, 1)
    }
    const type = gl.TEXTURE_2D_ARRAY
    for (const format of [gl.RGBA8, gl.DEPTH_COMPONENT24]) {
      const texture = gl.createTexture()
      gl.activeTexture(gl.TEXTURE0 + textures.length)
      textures.push(texture)
      gl.bindTexture(type, texture)
      gl.texParameteri(type, gl.TEXTURE_MIN_FILTER, gl.NEAREST)
      gl.texParameteri(type, gl.TEXTURE_MAG_FILTER, gl.NEAREST)
      gl.texStorage3D(type, 1, format, W, H, count)
    }
    for (let i = 0; i < count; i++) {
      const target = gl.createFramebuffer()
      targets.push(target)
      gl.bindFramebuffer(gl.FRAMEBUFFER, target)
      gl.framebufferTextureLayer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, textures[0], 0, i)
      gl.framebufferTextureLayer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, textures[1], 0, i)
      if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) {
        releaseTargets()
        throw new Error('Missing model surface')
      }
    }
  }

  function draw(ctx, W, H, state) {
    try {
      if (disposed || gl.isContextLost() || !ctx || ctx.isContextLost?.()) return false
      if (!Number.isInteger(W) || !Number.isInteger(H) || W < 1 || H < 1 || W > maxSize || H > maxSize)
        return false
      const { yaw, pitch, panX, panY, zoom, flags, opacity } = state
      if (![yaw, pitch, panX, panY, zoom].every(Number.isFinite)) return false
      const opaque = [],
        groups = []
      for (let i = 0; i < 4; i++) {
        if (!flags[i] || opacity[i] === 0) continue
        if (!(opacity[i] > 0 && opacity[i] <= 100)) return false
        if (opacity[i] === 100) opaque.push(i)
        else groups.push([i])
      }
      const transparent = groups.length > 0
      if (opaque.length) groups.unshift(opaque)
      if (W !== canvas.width || H !== canvas.height) {
        releaseTargets()
        // Shrink before growing to avoid an oversized intermediate buffer.
        if (H < canvas.height) canvas.height = H
        if (W !== canvas.width) canvas.width = W
        if (H !== canvas.height) canvas.height = H
      }
      if (gl.drawingBufferWidth !== W || gl.drawingBufferHeight !== H) return false
      prepareTargets(W, H, transparent ? groups.length : 0)
      gl.viewport(0, 0, W, H)
      gl.useProgram(mesh)
      gl.enable(gl.DEPTH_TEST)
      const unit = Math.min(W / 260, H / 334)
      const s = 1.1 * zoom * unit
      gl.uniform4f(uniforms.rotation, Math.cos(yaw), Math.sin(yaw), Math.cos(pitch), Math.sin(pitch))
      gl.uniform3f(uniforms.scale, (2 * s) / W, (2 * s) / H, depthScale)
      // CPU samples integer screen coordinates. GL samples half-pixel centres.
      gl.uniform2f(uniforms.offset, (2 * panX * unit + 1) / W, -(2 * panY * unit + 1) / H)
      for (let i = 0; i < groups.length; i++) {
        gl.bindFramebuffer(gl.FRAMEBUFFER, targets[i] || null)
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT)
        alpha[i] = opacity[groups[i][0]] / 100
        for (const ix of groups[i]) {
          const layer = layers[ix]
          if (!layer.count) continue
          gl.uniform3fv(uniforms.color, colors[ix])
          gl.bindVertexArray(layer.vao)
          gl.drawElements(gl.TRIANGLES, layer.count, gl.UNSIGNED_INT, 0)
        }
      }
      if (transparent) {
        gl.bindFramebuffer(gl.FRAMEBUFFER, null)
        gl.disable(gl.DEPTH_TEST)
        gl.useProgram(composite)
        gl.uniform4fv(uniforms.opacity, alpha)
        gl.uniform1i(uniforms.count, groups.length)
        gl.bindVertexArray(null)
        gl.drawArrays(gl.TRIANGLES, 0, 3)
      }
      if (gl.getError() !== gl.NO_ERROR || gl.isContextLost()) return false
      ctx.save()
      try {
        ctx.resetTransform()
        ctx.globalAlpha = 1
        ctx.globalCompositeOperation = 'source-over'
        ctx.clearRect(0, 0, ctx.canvas.width, ctx.canvas.height)
        if (groups.length) ctx.drawImage(canvas, 0, 0)
      } finally {
        ctx.restore()
      }
      return !gl.isContextLost() && !ctx.isContextLost?.()
    } catch {
      return false
    }
  }

  return { draw, dispose }
}
