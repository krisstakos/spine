const paths = {
  images: '<path d="m12 2 10 5-10 5L2 7l10-5ZM2 12l10 5 10-5M2 17l10 5 10-5"/>',
  model: '<path d="M12 2 3.3 6.8v10.4L12 22l8.7-4.8V6.8L12 2Zm0 20V11.7L3.6 7m8.4 4.7 8.4-4.7"/>',
  help: '<circle cx="12" cy="12" r="9.5"/><path d="M9 9a3 3 0 1 1 4.8 2.4c-1 .6-1.8.8-1.8 2.1M12 17h.01"/>',
  lang: '<circle cx="12" cy="12" r="9.5"/><ellipse cx="12" cy="12" rx="4" ry="9.5"/><path d="M3 12h18"/>',
  open: '<path d="M3 19V5a1 1 0 0 1 1-1h5l3 3h7a1 1 0 0 1 1 1v2M3 19l3-9h16l-3 9H3Z"/>',
  arrow: '<path d="M6 18 18 6M6 6h12v12"/>',
  external:
    '<path d="M10 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5M10 14 21 3m-7 0h7v7"/>',
  panel: '<rect x="2.5" y="4" width="19" height="16" rx="2.3"/><path d="M9.5 4v16"/>',
  stack: '<rect x="6" y="3" width="15" height="15" rx="2"/><path d="M3 7v12a2 2 0 0 0 2 2h12"/>',
  scroll: '<rect x="5.5" y="2" width="13" height="20" rx="6.5"/><path d="M12 6v4"/>',
  pan: '<path d="M8.5 11V4.7a1.6 1.6 0 0 1 3.2 0v5.1-6.2a1.6 1.6 0 0 1 3.2 0v6.2-5.0a1.6 1.6 0 0 1 3.2 0V11 7.8a1.6 1.6 0 0 1 3.2 0V14c0 5-2.4 8-7.4 8h-1.3c-2.9 0-4.7-1.4-6.5-4.2l-3.4-5.1c-1.1-1.8 1.2-3.4 2.5-2l3.3 3.6Z"/>',
  zoom: '<circle cx="10.5" cy="10.5" r="7.5"/><path d="m16 16 5.2 5.2M7.5 10.5h6m-3-3v6"/>',
  window:
    '<circle cx="12" cy="12" r="9"/><path fill="currentColor" stroke="none" d="M12 3a9 9 0 0 1 0 18Z"/>',
  measure: '<path d="M2 15.5 15.5 2 22 8.5 8.5 22 2 15.5ZM6 12l2 2m1-5 3 3m0-6 2 2"/>',
  reset: '<path d="M3 11a9 9 0 1 1 2.3 7M3 4v7h7"/>',
  compare:
    '<rect x="2.5" y="4" width="8" height="16" rx="1.5"/><rect x="13.5" y="4" width="8" height="16" rx="1.5"/>',
  full: '<path d="M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6"/>',
  exit: '<path d="M9 3v6H3m18 0h-6V3m0 18v-6h6M3 15h6v6"/>',
  right: '<path d="m9 6 6 6-6 6"/>',
  left: '<path d="m15 6-6 6 6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  play: '<path fill="currentColor" stroke-width="1" d="M6 4.6a1.2 1.2 0 0 1 1.8-1.1l12 7.4a1.3 1.3 0 0 1 0 2.2l-12 7.4A1.2 1.2 0 0 1 6 19.4Z"/>',
  pause: '<path d="M8 5v14m8-14v14" stroke-width="4"/>',
  plus: '<path d="M5 12h14M12 5v14"/>',
  minus: '<path d="M5 12h14"/>',
  close: '<path d="M6 6l12 12M6 18 18 6"/>',
  info: '<circle cx="12" cy="12" r="9.5"/><path d="M12 11v5m0-9v.1"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  sort: '<path d="M3 6h18M6 12h12m-9 6h6"/>',
  hidden:
    '<path d="M3 3l18 18M10 5.2c.65-.13 1.3-.2 2-.2 6.3 0 10 7 10 7s-.85 1.6-2.45 3.28M6.5 6.8A18 18 0 0 0 2 12s3.7 7 10 7c2.1 0 3.9-.76 5.4-1.74M10 10a3 3 0 0 0 4 4"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
  keyboard:
    '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M6 9h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M6 12h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M9 15h6"/>',
}
export function ic(name, size = 18) {
  return (
    '<svg class="icon" aria-hidden="true" width="' +
    size +
    '" height="' +
    size +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">' +
    paths[name] +
    '</svg>'
  )
}
