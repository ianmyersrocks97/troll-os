// One private place in every visual mode. P0 values never enter localStorage or HTML.
import {button, el, h, line, p, row} from './controls.mjs'

const glyphs = {star: '✦', diamond: '◆', hexagon: '⬡', flower: '✿'}
const quiet = text => p(text, 'quiet')
const strong = text => el('strong', {}, text)
const details = (label, ...kids) => el('details', {}, el('summary', {}, label), ...kids)
const field = (label, props) => el('input', {'aria-label': label, placeholder: label, autocomplete: 'off', ...props})
const handle = id => '@' + id.slice(-8)
const select = (label, pairs) => el('select', {'aria-label': label},
  ...pairs.map(([value, name]) => el('option', {value}, name)))

function badge({glyph, accent}) {
  const mark = el('span', {'aria-hidden': 'true'}, glyphs[glyph] || '')
  if (/^#[0-9a-f]{6}$/i.test(accent)) mark.style.color = accent
  mark.style.fontSize = '1.65em'
  return mark
}

export function createCirclesPanel(api) {
  const client = api.coordinator
  const root = el('section', {id: 'hgCircles', 'aria-label': 'Local circles'})
  const status = el('div', {role: 'status', 'aria-live': 'polite'})
  const body = el('div')
  let epoch = 0, busy = false, model = null, selected = '', tab = 'Circles', author = ''

  function reset() {
    epoch++
    busy = false
    model = null
    selected = author = ''
    tab = 'Circles'
    status.replaceChildren()
    body.replaceChildren()
    root.replaceChildren()
  }

  function fail(error) {
    const stale = [401, 403, 409].includes(error?.status)
    if (stale) {
      body.replaceChildren()
      model = null
      selected = author = ''
    }
    status.replaceChildren(p(String(error?.message || 'Could not open Circles.')), button('Reload', () => load()))
  }

  async function load(note = '', code = '', hint = null) {
    const token = ++epoch
    busy = true
    try {
      const data = await client.circles()
      if (token !== epoch) return
      if (model && (data.profile !== model.profile || data.profile_generation !== model.profile_generation)) {
        tab = 'Circles'
        selected = author = note = code = ''
      }
      model = data
      const focus = hint?.profile === data.profile && hint.profile_generation === data.profile_generation &&
        data.drafts?.find(item => item.item_id === hint.draft_id)
      if (focus) {
        tab = 'My tools'
        author = ''
        note = 'Saved privately. Only this profile can use this draft.'
      }
      if (!data.circles.some(g => g.circle_id === selected)) selected = data.circles[0]?.circle_id || ''
      status.replaceChildren(...(note ? [p(note)] : []))
      if (code) {
        const invite = field('Single-use invite', {value: code, readOnly: true, spellcheck: false})
        status.append(quiet('For one other local profile. Expires after 24 hours.'),
          row(invite, button('Select code', () => invite.select()), button('Hide', () => status.replaceChildren())))
      }
      draw()
      if (focus) {
        const target = [...body.querySelectorAll('[data-circle-draft]')]
          .find(node => node.dataset.circleDraft === focus.item_id)
        target?.focus()
      }
    } catch (error) {
      if (token === epoch) fail(error)
    } finally {
      if (token === epoch) busy = false
    }
  }

  async function act(action, values = {}, note = '', files = null) {
    if (busy || !model) return
    const token = epoch
    busy = true
    status.replaceChildren()
    try {
      const reply = await client.circleAction({profile: model.profile,
        profile_generation: model.profile_generation, action, ...values})
      if (token !== epoch) return
      if (action === 'keep') return await load(note, '', reply)
      if (action === 'prepare') {
        if ((reply.recipe?.action === 'circle_slot') !== Boolean(files)) {
          throw new Error('The tool changed. Reopen Circles and choose your files again.')
        }
        await api.runRecipe(reply.recipe, () => {
          if (token === epoch) return load('Completed. Your output stays in your profile.')
        }, {circle_use_id: reply.use_id, ...(files ? {input_files: files} : {})})
        return
      }
      if (reply.circle_id) selected = reply.circle_id
      await load(note, reply.code)
    } catch (error) {
      if (token === epoch) fail(error)
    } finally {
      if (token === epoch) busy = false
    }
  }

  function controls(group) {
    const circle_id = group.circle_id
    if (!group.owner) return button('Leave circle', () => {
      if (globalThis.confirm('Leave this circle and remove your shares here?')) act('leave', {circle_id}, 'You left the circle.')
    })
    const invite = button(group.invite_active ? 'Replace invite' : 'Invite a member',
      () => act('invite', {circle_id}, 'Share this code in person. It will only be shown once.'))
    const revoke = button('Revoke invite', () => act('revoke', {circle_id}, 'Invite revoked.'))
    return details('Manage members', row(invite, ...(group.invite_active ? [revoke] : [])),
      ...group.members.map(member => line(handle(member), button('Remove member', () => {
        if (globalThis.confirm('Remove ' + handle(member) + ' and their shares here?')) {
          act('remove', {circle_id, member}, 'Member removed.')
        }
      }))))
  }

  function starter() {
    const name = field('New circle name', {maxLength: 40})
    const code = field('One-time code', {maxLength: 20, spellcheck: false})
    const box = details('Create or join a circle',
      row(name, button('Create circle', () => act('create', {name: name.value}, 'Private circle created.'), 'primary')),
      row(code, button('Join circle', () => act('join', {code: code.value}, 'You joined this circle.'))),
      quiet('An owner can invite another profile on this device. Only members see private shares.'))
    box.open = !model.circles.length
    return box
  }

  function shareTools(circle_id) {
    const choices = model.shareable.filter(x => !x.circle_use_id)
    const box = details('Share a tool',
      quiet('Members get the settings below. Your prompt, files, commands and output stay private.'))
    if (!choices.length) {
      box.append(p('Finish a creation or file tool in Trollie first. Try “Draw a blue rose with 12 petals” or “Convert this CSV to Excel.”'))
    } else {
      const pick = select('Verified creation', choices.map(x => [x.task_id, x.label]))
      const settings = quiet('')
      pick.onchange = () => { settings.textContent = pick.selectedOptions[0].textContent }
      pick.onchange()
      box.append(row(pick), settings, row(button('Share settings', () =>
        act('share', {circle_id, task_id: pick.value}, 'Members can now review and run this tool.'), 'primary')))
    }
    return [box, badgeDesigner(circle_id)]
  }

  function badgeDesigner(circle_id = '') {
    const glyph = select('Badge shape', Object.entries(glyphs).map(([id, shape]) => [id, shape + ' ' + id]))
    const color = field('Badge color', {type: 'color', value: '#c595f6'})
    const preview = el('span')
    const update = () => preview.replaceChildren(badge({glyph: glyph.value, accent: color.value}))
    color.oninput = glyph.onchange = update
    update()
    const submit = () => {
      const style = {glyph: glyph.value, accent: color.value}
      return circle_id ? act('style', {circle_id, ...style}, 'Badge shared.')
        : act('keep_badge', style, 'Badge saved privately. Wear it during a run to mark it worn.')
    }
    return details(circle_id ? 'Design a circle badge' : 'Design a private badge',
      quiet(circle_id ? 'Members can wear the badge here. The shape and color are the only shared settings.'
        : 'Preview your shape and color. Your badge stays in this profile.'),
      row(preview, glyph, color, button(circle_id ? 'Share badge' : 'Keep badge', submit)))
  }

  function fileControls(item, circle_id) {
    const {accept, min, max} = item.input_slot
    const eligible = ['.csv:1:1', '.pdf:2:12', '.png,.jpg,.jpeg,.webp:1:1', '.png,.jpg,.jpeg,.webp:1:12']
    if (!eligible.includes([accept, min, max].join(':'))) {
      return quiet('The selected tool needs a newer file picker.')
    }
    // Keep the actual File objects in this card. Only membership and item IDs go
    // to Circles. The regular private approval path handles the selected bytes.
    let files = []
    const suffixes = accept.split(',')
    const picker = field('Your files for this tool', {type: 'file', accept, multiple: max > 1})
    const list = el('div', {'aria-label': 'Selected files in order'})
    const note = quiet('')
    note.setAttribute('role', 'status')
    const review = button('Review with my files', () => {
      if (busy || files.length < min || files.length > max || !list.isConnected) return
      const chosen = files
      files = []
      render()
      act('prepare', {circle_id, item_id: item.item_id}, '', chosen)
    }, 'primary')
    const render = () => {
      list.replaceChildren()
      note.textContent = ''
      review.disabled = files.length < min || files.length > max
      files.forEach((file, i) => {
        const before = i > 0 ? [button('Move earlier', () => {
          files.splice(i - 1, 0, files.splice(i, 1)[0])
          render()
        })] : []
        list.append(row(quiet((i + 1) + '. ' + file.name), ...before,
          button('Remove file', () => { files.splice(i, 1); render() })))
      })
    }
    picker.onchange = () => {
      const added = Array.from(picker.files || [])
      picker.value = ''
      if (!added.length) return
      const next = max === 1 ? added : [...files, ...added]
      if (next.length > max || next.some(f => !f.size || !suffixes.some(s => f.name.toLowerCase().endsWith(s))) ||
          next.reduce((bytes, f) => bytes + f.size, 0) > 8 * 1024 * 1024 ||
          new Set(next.map(f => f.name.normalize().toLowerCase())).size !== next.length) {
        note.textContent = 'Use distinct, nonempty files of the listed types, up to 8 MiB total.'
        return
      }
      files = next
      render()
    }
    render()
    const count = max === 1 ? 'one file' : min + '–' + max + ' files'
    return details('Choose your files', quiet('Choose ' + count + ' · ' + suffixes.join(', ') +
      ' · 8 MiB total. Your files and results stay in your profile.'), picker, list, note, row(review))
  }

  function reviewTool(item, circle_id) {
    if (typeof api.runRecipe !== 'function') return quiet('The local approval screen is unavailable in this build.')
    return item.input_slot ? fileControls(item, circle_id) :
      row(button('Review and run', () => act('prepare', {circle_id, item_id: item.item_id}), 'primary'))
  }

  function privateTools() {
    const drafts = model.drafts || []
    const originals = model.shareable.filter(item => !item.circle_use_id)
    body.append(h('My tools'), quiet('Keep reusable settings here without inviting anyone. Each run needs your approval and any new files you choose.'))
    const choices = originals.filter(item => !item.kept_id)
    if (choices.length) {
      const pick = select('Original result', choices.map(item => [item.task_id, item.label]))
      body.append(row(pick, button('Keep as tool', () => act('keep', {task_id: pick.value}))))
    }
    if (!drafts.length) {
      body.append(quiet(choices.length ? 'Choose a finished tool above to keep it privately.' :
        'Ask Trollie to draw a rose or convert a CSV to Excel, then choose Keep as tool on the result.'))
    }
    for (const item of drafts) {
      const item_id = item.item_id
      const draft = el('article', {className: 'hold-frame', 'data-circle-draft': item_id,
        tabIndex: -1, 'aria-label': item.label || 'Unavailable private tool'})
      draft.append(strong(item.label || 'Private tool on hold'),
        quiet('Private draft' + (item.tried ? ' · Tried this season' : '')))
      if (item.available) {
        draft.append(reviewTool(item, ''))
        const source = originals.find(entry => entry.kept_id === item_id)
        if (source && model.circles.length) {
          const pick = select('Share with a circle', model.circles.map(group => [group.circle_id, group.name]))
          draft.append(details('Share a separate version', quiet('Only the settings go to members. The draft stays private.'),
            row(pick, button('Share settings', () => act('share', {circle_id: pick.value, task_id: source.task_id},
              'Shared a separate version. This draft stays private.')))))
        } else if (!source) {
          draft.append(quiet('A recent original result is required to share these settings.'))
        }
      } else {
        draft.append(quiet('The original settings are paused, under review or no longer accepted.'))
      }
      draft.append(row(button('Remove draft', () => {
        if (globalThis.confirm('Remove this private draft and cancel its open reviews? Your results and separate shares will remain.')) {
          act('discard', {item_id}, 'Private draft removed.')
        }
      })))
      body.append(draft)
    }
    body.append(h('My badges'), badgeDesigner())
    for (const item of model.private_badges || []) {
      const item_id = item.item_id
      const card = el('article', {className: 'hold-frame', 'data-private-badge': item_id})
      if (item.available) {
        card.append(row(badge(item), strong(item.glyph + ' · ' + item.accent)),
          quiet(item.tried ? 'Worn this season' : 'Wear during a private tool or free-track run.'),
          row(model.equipped === item_id ? button('Remove badge', () => act('unequip'))
            : button('Wear badge', () => act('equip', {item_id, circle_id: ''}, 'Private badge equipped.'))))
        if (model.circles.length) {
          const group = select('Share badge with a circle', model.circles.map(g => [g.circle_id, g.name]))
          card.append(details('Share a separate badge', row(group, button('Share badge', () =>
            act('style', {circle_id: group.value, glyph: item.glyph, accent: item.accent},
              'Shared a separate badge. This one stays private.')))))
        }
      } else {
        card.append(quiet('This badge is on hold.'))
      }
      card.append(button('Delete private badge', () => {
        if (globalThis.confirm('Remove this private badge? Separate shared badges will remain.')) {
          act('discard', {item_id}, 'Private badge removed.')
        }
      }))
      body.append(card)
    }
  }

  function card(item, circle_id, creator = false) {
    const {item_id, creator_id} = item
    const card = el('article', {className: 'hold-frame', 'data-circle-item': item_id})
    const title = item.label || (item.glyph ? item.glyph + ' badge ' + item.accent : 'Shared ' + item.type)
    const who = button(handle(creator_id), () => { author = creator_id; draw() })
    who.title = 'See this creator’s shared work'
    card.append(row(...(item.glyph ? [badge(item)] : []), strong(title)),
      row(who, quiet((item.mine ? 'Yours · ' : '') + (item.tier === 'communal' ? 'Free community' : 'Private circle'))))
    if (item.tried) card.append(quiet(item.type === 'tool' ? 'Tried this season' : 'Worn this season'))
    if (item.returning) card.append(quiet('In the community since an earlier season'))
    if (!item.available) {
      card.append(quiet(item.flagged ? 'On hold for a safety report.' :
        item.paused ? 'Paused by the creator.' : 'This version failed its integrity or settings check.'))
    } else if (!creator && !circle_id && item.tier !== 'communal') {
      card.append(quiet('This version has no active share. Choose a group in My creations.'))
    } else if (!creator) {
      if (item.type === 'tool') {
        card.append(reviewTool(item, circle_id))
      } else {
        const here = model.equipped === item_id && model.equipped_circle === circle_id
        card.append(row(here ? button('Remove badge', () => act('unequip'))
          : button('Wear badge', () => act('equip', {item_id, circle_id}, 'Badge equipped for this profile.'))))
      }
    }
    const report = button(item.reported ? 'Withdraw my report' : 'Report a safety issue', () => {
      if (item.reported || globalThis.confirm('This will pause the version for everyone until the report clears.')) {
        act(item.reported ? 'unflag' : 'flag', {item_id})
      }
    })
    card.append(details('Version and safety', quiet('Version ' + item.version + ' · ' + item.license_boundary),
      quiet(item.content_hash), row(report)))
    if (creator) card.append(...ownerTools(item))
    return card
  }

  function ownerTools(item) {
    const {item_id, metrics: m} = item
    const featured = model.tracks[item.type].indexOf(item_id)
    const toggle = (value, on, off, yes, no) => button(value ? yes : no, () => act(value ? on : off, {item_id}))
    const where = details('Choose private circles', ...model.circles.map(g => {
      const circle_id = g.circle_id, shared = item.circles.includes(circle_id)
      return line(g.name, button(shared ? 'Unshare' : 'Share here', () =>
        act(shared ? 'unshare' : 'extend', {circle_id, item_id})))
    }))
    return [
      quiet(m.circle_adoptions + ' active members · ' + m.independent_circles + ' independent circles · ' +
        Math.round(m.retention_14d * 100) + '% returned · score ' + m.active_promotion_score),
      ...(featured >= 0 ? [quiet('Featured · ' + model.season + ' · Slot ' + (featured + 1))] : []),
      where,
      row(toggle(item.paused, 'resume', 'pause', 'Resume', 'Pause everywhere'),
        toggle(item.discovery, 'private', 'discover', 'Keep in circles', 'Allow free discovery'),
        ...(item.type === 'cosmetic' ? [toggle(item.in_set, 'uncurate', 'curate', 'Remove from Set Style', 'Add to Set Style')] : [])),
      quiet(!item.discovery ? 'Discovery is off.' : !item.available ? 'Discovery is paused.' : item.tier === 'communal' ?
        'Listed in the local community library.' : 'Discovery allowed when the origin and four other independent circles qualify.'),
      ...(item.store_usage_met ? [quiet('Store usage gates met. Licensing, signed consent and payouts remain disabled.')] : [])
    ]
  }

  function freeTracks() {
    const {tool, cosmetic} = model.progress || {tool: 0, cosmetic: 0}
    body.append(h(model.season + ' · Free Troll-Toll Pass'),
      strong('Your season · ' + tool + (tool === 1 ? ' tool tried' : ' tools tried') + ' · ' +
        cosmetic + (cosmetic === 1 ? ' badge worn' : ' badges worn')),
      quiet('Run a tool to mark it tried. Wear a badge during that run to mark it worn. Your progress is private and every slot is free now.'),
      quiet('Choose both in one circle, or pair a private tool or badge with anything from the free tracks.'))
    const featured = new Set()
    for (const [kind, name] of [['tool', 'Community Utility Track'], ['cosmetic', 'Cosmetic Track']]) {
      const items = model.tracks[kind].map(id => model.items.find(item => item.item_id === id))
        .filter(item => item?.available && item.type === kind && item.tier === 'communal')
      body.append(h(name))
      if (!items.length) {
        body.append(quiet('No creations have met the local promotion requirements yet.'))
        continue
      }
      const count = items.filter(item => item.tried).length
      const label = count + ' of ' + items.length + (kind === 'tool' ? ' featured tools tried' : ' featured badges worn')
      body.append(row(el('progress', {max: items.length, value: count, 'aria-label': label}), quiet(label)))
      for (let start = 0; start < items.length; start += 4) {
        const batch = items.slice(start, start + 4)
        const done = batch.filter(item => item.tried).length
        const tier = details('Tier ' + (start / 4 + 1) + ' · ' + done + ' of ' + batch.length)
        tier.open = start === 0 || done < batch.length
        for (const [offset, item] of batch.entries()) {
          featured.add(item.item_id)
          tier.append(quiet('Slot ' + (start + offset + 1)), card(item, ''))
        }
        body.append(tier)
      }
    }
    const other = model.items.filter(item => item.tier === 'communal' && item.available && !featured.has(item.item_id))
    if (other.length) body.append(h('Community library'), ...other.map(item => card(item, '')))
    const held = model.items.filter(item => item.tier === 'communal' && item.reported)
    if (held.length) body.append(h('Your safety reports'), ...held.map(item => card(item, '')))
    if (!featured.size) body.append(row(button('Try a private tool', () => { tab = 'My tools'; draw() }),
      button('Open my circles', () => { tab = 'Circles'; draw() })))
    body.append(quiet('Each quarter starts fresh. Creator credit and eligible community versions stay in the library.'))
  }

  function draw() {
    const equipped = [...model.items, ...(model.private_badges || [])].find(i => i.item_id === model.equipped)
    const nav = ['Circles', 'My tools', 'Free tracks', 'My creations'].map(value => {
      const btn = button(value, () => { tab = value; author = ''; status.replaceChildren(); draw() })
      btn.setAttribute('aria-pressed', String(value === tab && !author))
      return btn
    })
    body.replaceChildren(
      row(...(equipped ? [badge(equipped)] : []), strong('On this device'),
        ...(model.actor ? [quiet(handle(model.actor))] : []),
        ...(equipped ? [button('Remove badge', () => act('unequip'))] : [])),
      row(...nav, button('Refresh', () => load())))
    if (author) {
      body.append(h('Work by ' + handle(author)), button('Back', () => { author = ''; draw() }),
        ...model.items.filter(item => item.creator_id === author)
          .map(item => card(item, item.tier === 'communal' ? '' : item.circles[0] || '')))
      return
    }
    if (tab === 'Circles') {
      const group = model.circles.find(g => g.circle_id === selected)
      if (group) {
        const pick = select('Current circle', model.circles.map(g => [g.circle_id, g.name]))
        pick.value = selected
        pick.onchange = () => { selected = pick.value; status.replaceChildren(); draw() }
        body.append(row(pick, quiet(group.count + (group.count === 1 ? ' member' : ' members'))),
          controls(group), ...shareTools(selected), h('Shared here'))
        const items = model.items.filter(item => item.circles.includes(selected))
        body.append(...items.map(item => card(item, selected)))
        if (!items.length) body.append(quiet('Share a verified tool or design the first badge for this group.'))
      }
      body.append(starter())
    } else if (tab === 'My tools') {
      privateTools()
    } else if (tab === 'Free tracks') {
      freeTracks()
    } else {
      const mine = model.items.filter(item => item.mine)
      body.append(h('Your shared versions'), quiet('Allow discovery to make eligible work available to other profiles on this device.'))
      if (!mine.length) body.append(quiet('Your versions will appear after you share a tool or a badge.'))
      body.append(...mine.map(item => card(item, '', true)))
      const set = mine.filter(item => item.in_set)
      if (set.length) body.append(h('Set Style draft'), row(...set.map(item => item.available ?
        row(badge(item), quiet(item.glyph + ' ' + item.accent)) : quiet('Unavailable version'))))
      body.append(details('Store and payouts', quiet('Store access requires 14 days in the community, then 25 independent circles or top-quarter retention.'),
        quiet('Creator approval, rights checks and verified payout destinations are unavailable. No checkout or balances are connected.'),
        quiet('Tools can only enter a named, fixed bundle. Only cosmetics qualify for random packs.')))
    }
    body.append(details('How free discovery works',
      quiet('Five independent circles, including the original group, and 60% of week-one users returning in week two. Safety reports pause the version.'),
      quiet('Promotion counts a completed approved session of at least ' + model.minimum_ms / 1000 + ' seconds from opening review through completion. Waiting or wearing a badge alone earns nothing. Creators cannot promote their own work by running it.'),
      quiet('Only the last 14 days count for promotion. Older records clear on the next change. The group, alias, time and duration stay on this device.'),
      quiet('Private season marks include quick runs and your own creations. Only distinct versions you can still use appear in your counts.'),
      button('Recalculate now', () => act('refresh', {}, 'Local discovery updated.'))))
  }

  function panel() {
    reset()
    const hint = api.state?.circleDraft
    if (api.state && hint) delete api.state.circleDraft
    root.append(status, body)
    if (client?.baseUrl === 'kiosk://native') {
      status.append(h('Open your local circles'),
        p('Press Super + Space, then choose Circles to join a group or review a shared tool.'),
        quiet('The native approval window keeps your credentials and private profile on this device.'))
    } else if (!client?.isLive?.() || !client.circles || !client.circleAction) {
      status.append(quiet('Open the local HIVE Coordinator and choose a private profile to use Circles.'))
    } else {
      status.append(quiet('Opening your circles…'))
      load('', '', hint)
    }
    return [root]
  }

  return {panel, reset, dispose: reset}
}
