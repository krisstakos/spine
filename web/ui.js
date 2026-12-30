import { ic } from './icons.js'

// These templates receive app-owned labels and icons. Set study text via textContent.
export function studyHeading(title, detail, action = '') {
  return `<div class="study">
    <div><h1>${title}</h1><p>${detail}</p></div>${action}
  </div>`
}

export function control(name, icon, label) {
  return `<button type="button" class="ctl ${name}" title="${label}" aria-label="${label}">${ic(icon)}</button>`
}

// Only the image viewer has a fit-to-view action on the percentage.
export function zoomControl({ zoomOut, zoomIn, fit }) {
  const value = fit
    ? `<button class="zoomVal" title="${fit}" aria-label="${fit}"></button>`
    : '<output>100%</output>'
  return `<div class="zoomCtl">
    ${control('less', 'minus', zoomOut)}${value}${control('more', 'plus', zoomIn)}
  </div>`
}

export function bindTabs(nav, selected, change) {
  const tabs = [...nav.querySelectorAll('button')]
  nav.setAttribute('role', 'tablist')
  for (const [i, button] of tabs.entries()) {
    const id = button.dataset.id
    button.id = 'tab-' + id
    button.setAttribute('role', 'tab')
    button.setAttribute('aria-controls', 'view')
    button.setAttribute('aria-selected', String(id === selected))
    button.tabIndex = id === selected ? 0 : -1
    button.onclick = () => {
      if (id !== selected) change(id)
    }
    button.onkeydown = (event) => {
      const index = {
        ArrowLeft: (i + tabs.length - 1) % tabs.length,
        ArrowRight: (i + 1) % tabs.length,
        Home: 0,
        End: tabs.length - 1,
      }[event.key]
      if (index === undefined) return
      event.preventDefault()
      event.stopPropagation()
      tabs[index].click()
    }
  }
}
