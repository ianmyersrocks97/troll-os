// Runs inside the Home Room, in its own script world, once per step from troll_senses.py: x, y, dy and act.
// It draws the dot and presses what is under it. These presses are not a person's own (isTrusted is false), and Trollie's
// adapter refuses them wherever a yes or a request to the AI is meant: a hand can look around, never approve.
const id = 'troll-dot'
let dot = document.getElementById(id)
if (act === 'hide') { dot?.remove(); return true }
if (!dot) {
  dot = document.createElement('div')
  dot.id = id
  dot.popover = 'manual' // the top layer: also above an open dialog
  dot.setAttribute('aria-hidden', 'true')
  dot.style.cssText = 'position:fixed;inset:auto;margin:0;padding:0;width:26px;height:26px;border:3px solid #fff;border-radius:50%;' +
    'background:rgba(0,0,0,.35);box-shadow:0 0 0 2px #000;pointer-events:none;transform:translate(-50%,-50%);overflow:visible'
  document.documentElement.append(dot)
}
const px = Math.min(innerWidth - 1, x * innerWidth), py = Math.min(innerHeight - 1, y * innerHeight)
dot.style.left = px + 'px'
dot.style.top = py + 'px'
const top = document.querySelectorAll('dialog[open]').length
if (dot.dataset.top !== String(top) || !dot.matches(':popover-open')) { // a dialog opened after the dot: go above it again
  if (dot.matches(':popover-open')) dot.hidePopover()
  dot.showPopover()
  dot.dataset.top = top
}
const under = document.elementFromPoint(px, py)
const key = k => (under?.closest('#homeRoom') ?? document.querySelector('#homeRoom') ?? document.body)
  .dispatchEvent(new KeyboardEvent('keydown', {key: k, bubbles: true, cancelable: true}))
if (act === 'click' && under) {
  under.closest('button,a,input,select,textarea,[tabindex]')?.focus({preventScroll: true})
  const at = {bubbles: true, cancelable: true, composed: true, view: window, clientX: px, clientY: py, button: 0, detail: 1}
  for (const kind of ['pointerdown', 'pointerup']) under.dispatchEvent(new PointerEvent(kind, {...at, pointerType: 'mouse', isPrimary: true}))
  under.dispatchEvent(new MouseEvent('click', at))
  dot.animate([{transform: 'translate(-50%,-50%) scale(.5)'}, {transform: 'translate(-50%,-50%)'}], 180)
} else if (act === 'scroll') {
  let box = under
  while (box && !(box.scrollHeight > box.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(box).overflowY))) box = box.parentElement
  ;(box ?? document.scrollingElement).scrollBy(0, dy * innerHeight)
} else if (act === 'zoom_in') key('+')
else if (act === 'zoom_out') key('-')
else if (act === 'stop') key('Pause')
return true
