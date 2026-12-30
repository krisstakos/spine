import { ic } from './icons.js'

const labels = {
  en: {
    group: 'Model controls',
    saved: 'Saved views',
    opacity: 'Layer opacity',
    create: 'Save current view',
    name: 'View name',
    view: 'View',
    cancel: 'Cancel',
    save: 'Save',
    undo: 'Undo',
    duplicate: 'Choose a different name',
    recall: (name) => 'Restore ' + name,
    remove: (name) => 'Remove ' + name,
    removed: 'View removed',
    reset: 'Reset opacity',
    slider: (name) => name + ' opacity',
  },
  de: {
    group: 'Modellsteuerung',
    saved: 'Gespeichert',
    opacity: 'Deckkraft',
    create: 'Ansicht speichern',
    name: 'Name der Ansicht',
    view: 'Ansicht',
    cancel: 'Abbrechen',
    save: 'Speichern',
    undo: 'Rückgängig',
    duplicate: 'Anderen Namen wählen',
    recall: (name) => name + ' wiederherstellen',
    remove: (name) => name + ' entfernen',
    removed: 'Ansicht entfernt',
    reset: 'Deckkraft zurücksetzen',
    slider: (name) => 'Deckkraft für ' + name,
  },
}

function sameView(a, b) {
  return (
    ['yaw', 'pitch', 'zoom', 'panX', 'panY'].every((k) => a[k] === b[k]) &&
    a.flags.every((v, i) => v === b.flags[i] && a.opacity[i] === b.opacity[i])
  )
}

export function bindModelControls(
  root,
  { session, lang, names, available, colors, thumbnail, update },
) {
  const { current, saved } = session
  const t = labels[lang] || labels.en
  const q = (selector) => root.querySelector(selector)
  root.innerHTML = `
    <div class="segments" role="group" aria-label="${t.group}">
      <button data-page="saved">${t.saved}</button>
      <button data-page="opacity">${t.opacity}</button>
    </div>
    <div data-section="saved">
      <div class="sr3d-list"></div>
      <button class="sr3d-save">${ic('plus', 16)}${t.create}</button>
      <form hidden>
        <label>${t.name}<input type="text" maxlength="32" autocomplete="off" spellcheck="false" required></label>
        <p id="sr3d-name-error" role="alert"></p>
        <div><button type="button">${t.cancel}</button><button type="submit">${t.save}</button></div>
      </form>
      <div class="sr3d-feedback" hidden>
        <span id="sr3d-removed" role="status">${t.removed}</span>
        <button aria-describedby="sr3d-removed">${t.undo}</button>
      </div>
    </div>
    <div data-section="opacity">
      <div class="sr3d-ranges"></div>
      <button class="sr3d-solid">${t.reset}</button>
    </div>`

  const list = q('.sr3d-list')
  const create = q('.sr3d-save')
  const form = q('form')
  const field = form.querySelector('input')
  const error = q('#sr3d-name-error')
  const submit = q('[type=submit]')
  const removal = q('.sr3d-feedback')
  const undo = removal.querySelector('button')
  const pages = root.querySelectorAll('[data-page]')
  function showPage(page) {
    session.page = page
    for (const button of pages)
      button.setAttribute('aria-pressed', String(button.dataset.page === page))
    for (const panel of root.querySelectorAll('[data-section]'))
      panel.hidden = panel.dataset.section !== page
  }
  for (const button of pages) button.onclick = () => showPage(button.dataset.page)

  function feedback() {
    removal.hidden = !session.removed || !form.hidden
  }

  function select(entry) {
    session.selected = entry
    const buttons = list.querySelectorAll('.sr3d-recall')
    buttons.forEach((b, i) => b.setAttribute('aria-pressed', String(saved[i] === entry)))
  }

  function drawList() {
    list.replaceChildren()
    for (const entry of saved) {
      const row = document.createElement('div')
      row.className = 'sr3d-bookmark'
      row.innerHTML = `<button class="sr3d-recall"><canvas aria-hidden="true"></canvas><span></span></button>
        <button class="ctl">${ic('close', 16)}</button>`
      const [recall, remove] = row.querySelectorAll('button')
      const canvas = row.querySelector('canvas')
      canvas.width = entry.image.width
      canvas.height = entry.image.height
      canvas.getContext('2d').putImageData(entry.image, 0, 0)
      row.querySelector('span').textContent = entry.name
      for (const [button, action] of [
        [recall, t.recall],
        [remove, t.remove],
      ]) {
        button.title = action(entry.name)
        button.setAttribute('aria-label', button.title)
      }
      recall.onclick = () => {
        Object.assign(current, structuredClone(entry.state))
        select(entry)
        update()
      }
      remove.onclick = () => {
        const index = saved.indexOf(entry)
        session.removed = { entry, index }
        saved.splice(index, 1)
        if (session.selected === entry) session.selected = null
        drawList()
        undo.focus()
      }
      list.append(row)
    }
    list.hidden = saved.length === 0
    select(session.selected)
    feedback()
  }

  undo.onclick = () => {
    const { entry, index } = session.removed
    saved.splice(index, 0, entry)
    session.removed = null
    drawList()
    list.children[index].querySelector('button').focus()
  }

  const taken = (name) => saved.some((item) => item.name.toLowerCase() === name.toLowerCase())
  create.onclick = () => {
    let n = session.next
    while (taken(t.view + ' ' + n)) n++
    field.value = t.view + ' ' + n
    create.hidden = list.hidden = true
    form.hidden = false
    validate()
    field.focus()
    form.scrollIntoView({ block: 'nearest' })
    field.select()
  }
  function cancel() {
    form.hidden = true
    create.hidden = false
    list.hidden = saved.length === 0
    feedback()
    create.focus()
  }
  form.querySelector('[type=button]').onclick = cancel
  form.onkeydown = (event) => {
    if (event.key === 'Escape') {
      event.preventDefault()
      event.stopPropagation()
      cancel()
    }
  }
  field.oninput = validate
  function validate() {
    submit.disabled = !field.value.trim()
    field.removeAttribute('aria-invalid')
    field.removeAttribute('aria-describedby')
    error.textContent = ''
    feedback()
  }
  form.onsubmit = (event) => {
    event.preventDefault()
    const name = field.value.trim()
    if (!name) return
    if (taken(name)) {
      error.textContent = t.duplicate
      field.setAttribute('aria-describedby', error.id)
      field.setAttribute('aria-invalid', 'true')
      field.focus()
      field.select()
      form.scrollIntoView({ block: 'nearest' })
      return
    }
    const entry = { name, state: structuredClone(current), image: thumbnail() }
    saved.push(entry)
    session.next++
    session.selected = entry
    session.removed = null
    drawList()
    cancel()
    list.scrollTop = list.scrollHeight
  }

  const ranges = names.map((name, i) => {
    const label = document.createElement('label')
    label.hidden = !available[i]
    label.style.setProperty('--accent', 'rgb(' + colors[i].join(',') + ')')
    label.innerHTML = `<span><i></i>${name}</span>
      <input type="range" min="5" max="100" step="1" class="slider" aria-label="${t.slider(name)}">`
    const input = label.querySelector('input')
    input.oninput = () => {
      current.opacity[i] = input.valueAsNumber
      update(true)
    }
    q('.sr3d-ranges').append(label)
    return input
  })
  q('.sr3d-solid').onclick = () => {
    current.opacity.fill(100)
    update()
  }

  showPage(session.page)
  drawList()
  return function sync() {
    if (session.selected && !sameView(current, session.selected.state)) select(null)
    ranges.forEach((input, i) => {
      const value = current.opacity[i]
      input.disabled = !current.flags[i]
      if (input.getAttribute('aria-valuetext') === value + '%') return
      input.value = value
      input.style.setProperty('--pos', ((value - 5) * 100) / 95 + '%')
      input.setAttribute('aria-valuetext', value + '%')
    })
  }
}
