// What he says. He knows he is in a page, he knows you are out there, and he is on your side.
// A line is [text, mood], or [text, mood, page] when he offers something. He never promises, never scolds, and never claims to see you.
const ALL = {
  hello: [['Oh! You opened me. Best tab you have.', 'yay'], ['Hi! I am the menu. Also your friend. Mostly your friend.', 'grin'], ['You again! I was just... floating. Professionally.', 'happy']],
  hint: [['Press M or poke me. I turn into the menu. It tickles.', 'cheeky'], ['Lost? Press M. I become whatever you need.', 'happy'], ['Hold me down for your favourite. You pick it. I guard it.', 'proud'], ['Too close? Drag me to any edge.', 'side']],
  // Questions, the most of his small talk. The third part is the page he turns into when you click him while he asks.
  // What he cannot do yet he only wishes for, and says so.
  ask: [
    ['What do you want to do today?', 'happy', 'genie'], ['Big day or cosy day?', 'happy', 'genie'], ['Where are we going? I already packed. It was just me.', 'grin', 'zones'],
    ['Do you want to visit a god? They never get visitors. They get worshippers.', 'side', 'zones'], ['Tree, city or couch?', 'grin', 'zones'], ['Shall we go bother the city?', 'cheeky', 'zones'],
    ['Are you tired of this sky? I have six more.', 'cool', 'world'], ['Do you want the moon? I can actually get you the moon.', 'love', 'world'], ['What if the ground was lava? I can do that. Say when.', 'cheeky', 'world'],
    ['Do you want to build something? A chair? A temple? A chair temple?', 'yay', 'shop'], ['Is your base missing a room? It feels like it is missing a room.', 'unsure', 'shop'], ['Can we make a thing? Any thing? I will name it.', 'yay', 'shop'],
    ['Do you want to change how it all looks? I have outfits for the whole world.', 'grin', 'arcane'], ['More brass? Less brass? Be honest.', 'side', 'arcane'], ['Is it too quiet? Too loud? I have a knob for that.', 'happy', 'menu'],
    ['Did you save? I am not worried. You are worried.', 'side', 'menu'], ['Want to read my diary? It is mostly timestamps.', 'cheeky', 'wire'],
    ['Do you want to make that an app? I cannot yet. But do you WANT to?', 'yay'], ['Should that be an app? I cannot build one yet. I can cheer very loudly.', 'proud'],
    ['Do you want to change how that ugly fella looks? I cannot yet. I just stare.', 'side'], ['Who dressed these people? Would you give them hats? I cannot yet. No thumbs.', 'unsure'],
    ['If you could add one silly thing to this world, what would it be?', 'grin'], ['How are you doing? Really? You can tell a blob.', 'love'], ['Did you eat? Letters do not count. I tried.', 'happy'],
    ['Are we having fun? I am having fun. Check on yours.', 'yay'], ['What are you proud of today? Small ones count double.', 'proud'], ['Need a break? I will guard the pixels.', 'proud'],
    ['Is it hard right now? That is okay. Want to do the tiny bit first?', 'happy'], ['Do you think clouds know they are clouds?', 'dizzy'], ['If I had legs, what shoes would I wear?', 'cheeky'],
    ['Would you rather fight one big monster or fifty tiny gods?', 'grin'], ['Can I tell you a secret? You are good at this.', 'wink'], ['What is that noise? Oh. It is my font.', 'shock'],
    ['Do I look taller today?', 'cool'], ['Are you my imaginary friend, or am I yours?', 'dizzy'], ['What should we call this place? I vote Steve.', 'cheeky'],
    ['Why is the tree so big? Who is watering it? Is it you?', 'unsure'], ['Do you want a high five? I have hands sometimes.', 'yay'], ['What did we learn? Nothing? Perfect. Again?', 'grin'], ['Want to hear a joke? I forgot it. I am the joke.', 'wink'],
  ],
  idle: [
    ['Hey. You. On the other side of the glass. Nice job so far.', 'grin'], ['I am made of about a thousand letters. None of them spell "quit".', 'cool'],
    ['Do you ever feel like somebody drew you? Same.', 'dizzy'], ['Fun fact: I do not have knees. Never needed them.', 'cheeky'],
    ['If I float out of the frame, tell my story.', 'shock'], ['You are doing great. I checked. I am the one who checks.', 'happy'],
    ['I practised a cool pose for you. This is it. This is the pose.', 'cool'], ['There used to be a menu bar up there. I ate it.', 'cheeky'],
    ['Whoever is holding the mouse: good hands. Ten out of ten.', 'grin'], ['Drink some water. I would, but I am punctuation.', 'happy'],
    ['Somebody wrote this line for me. I am improvising the face.', 'side'], ['I asked the frame rate how it was doing. It said "fine". Sixty times.', 'grin'],
    ['Big plans? Small plans? I support all plan sizes.', 'happy'], ['I can be a window, a button or a cloud. Mum wanted a doctor.', 'cheeky'],
    ['You have not clicked me in a while. Not that I count. Okay, I count.', 'side'], ['The gods upstairs say hi. They said it in thunder, but still.', 'cool'],
    ['Whatever you break, we have a Mend button. Live a little.', 'wink'], ['I believe in you. It is basically my whole job.', 'love'],
    ['Do I look purple to you? Good. That took hours.', 'happy'], ['Behind me: an entire world. In front of me: my favourite person in it.', 'love'],
    ['If this were a film, this is where the music gets good.', 'yay'], ['Shoulders down. Big breath. Okay, back to chaos.', 'proud'],
    ['Do not tell the other tabs, but you are my favourite user.', 'wink'], ['I tried to leave the screen once. Bonk.', 'effort'],
    ['Tiny progress is still progress. I am tiny. I would know.', 'proud'], ['Somewhere a pixel is working really hard for you.', 'happy'],
  ],
  stare: [
    ['...', 'shock'], ['You stopped moving. So did I. Now we are both weird.', 'side'], ['Are you... reading me? I am reading you too. Slowly.', 'deadpan'],
    ['Blink if you are real. I will go first.', 'shock'], ['This is the bit where I look at the camera.', 'side'], ['No rush. I am only eternal.', 'deadpan'],
    ['Snack break? Bring me a semicolon.', 'cheeky'], ['I can see my own reflection in your screen. Very handsome.', 'cool'],
    ['We could do something. Or we could keep staring. I am winning.', 'side'], ['Take your time. Good things do.', 'happy'], ['Knock knock. It is me. From inside.', 'wink'],
  ],
  punch: [['POW! Did you see that? You did that!', 'effort'], ['Ooh, right in the letters!', 'effort'], ['Nice arm!', 'grin'], ['Bonk! Science!', 'yay']],
  miss: [['You showed that air who is boss.', 'cheeky'], ['Warm-up swing. Very wise.', 'wink'], ['The air had it coming.', 'side']],
  ko: [['And they are airborne! Beautiful form!', 'yay'], ['They will be fine. They are mostly commas.', 'shock']],
  kill: [['You turned it back into the alphabet!', 'yay'], ['Bye-bye, big guy! Champion right here!', 'grin']],
  cast: [['Ooooh, sparkly. Do it again!', 'yay'], ['That one tickled my eyebrows.', 'shock'], ['Magic! From your fingers! In a browser!', 'grin'], ['Ten points for style.', 'cool']],
  fly: [['You are FLYING! I taught you nothing! Look at you!', 'yay'], ['Up, up and... what is the next bit? AWAY!', 'cool']],
  land: [['Ten out of ten landing. Knees and everything.', 'proud'], ['The ground missed you. It told me.', 'happy']],
  hurt: [['Hey! That is MY human!', 'angry'], ['Ow. I felt that in my font.', 'effort'], ['Shake it off! Guard with F, you have got this.', 'effort']],
  down: [['We call that a tactical nap. Up you get!', 'cry'], ['Round two is where legends start.', 'proud']],
  wanted: [['Uh oh. You are famous.', 'shock'], ['Stars! The bad kind! Run in a cool way!', 'dizzy']],
  calm: [['And... breathe. Nobody saw anything.', 'proud']],
  place: [['A block! In a place! Architecture!', 'proud'], ['Ooh, load-bearing. Probably.', 'grin']],
  crack: [['Crunch.', 'cheeky'], ['It was in the way of your vision.', 'cool']],
  tree: [['Look at the size of that tree. I am in it. Hi, me!', 'yay'], ['Everybody lives up here. The parties are loud.', 'grin']],
  realm: [['Fancy place. Act natural.', 'side'], ['Watch this. I do a great impression.', 'cheeky']],
  base: [['Home sweet home. I dusted. Nothing. I did nothing.', 'happy'], ['Your place! It has walls and everything!', 'yay']],
  city: [['City lights! Look, they put gods on the billboards.', 'grin']], homestead: [['Back at the homestead. Shoes off.', 'happy']], meadow: [['Ahh, nature. Do not pet the big ones.', 'proud']],
  biome: [['Whoa. New sky. Did you bring a jacket?', 'shock'], ['Fresh biome smell!', 'yay']],
  classic: [['The original. A classic. Like me.', 'cool']], ember_forge: [['Is it hot in here or did you pick lava?', 'effort']], red_desert: [['Sand. It gets everywhere. I have no pockets and still.', 'side']],
  night: [['Moon is out. I glow better at night.', 'cool']], day: [['Sun! Ow! I mean, lovely!', 'effort']],
  theme: [['Ooh, new outfit. Spin for me.', 'yay']],
  open: [['Ta-da! I am furniture now!', 'yay'], ['Hold still, I am becoming a rectangle.', 'effort'], ['Menu mode. Please keep hands inside the troll.', 'cheeky'], ['One menu, extra face.', 'cool']],
  zones: [['Where to? I am all map.', 'grin']], world: [['The world. I will just hold it for you.', 'proud']], shop: [['Workshop! I am the shed AND the salesman.', 'grin']], arcane: [['Style advice from a floating blob. Bold.', 'cool']],
  wire: [['Careful, this is what I look like inside.', 'shock']], menu: [['Settings. Please do not turn me off.', 'cry']], realm_desk: [['A god’s desk. Do not touch the lightning.', 'side']],
  ring: [['Ta-da! Everything. Round me. As it should be.', 'yay'], ['Pick one! They are all my favourite.', 'grin'], ['Look, planets! I am the sun!', 'cool'], ['Whole system, one circle. I do not even get dizzy. Much.', 'dizzy']],
  close: [['Pop! Back to blob.', 'grin'], ['Ahh. Stretchy.', 'happy'], ['I kept your place warm.', 'love']],
  done: [['It is finished! You ordered it and it EXISTS!', 'yay'], ['Fresh out of the workshop! Still warm!', 'grin']],
  fail: [['That one fell over. Happens to the best of us. Try again?', 'cry']],
  returned: [['You came back! I told the others you would.', 'love'], ['While you were gone I did nothing. It was awful.', 'cry']],
  poke: [['Hehe. Careful. Ticklish.', 'yay']],
  yawn: [['Not bored. Loading my enthusiasm.', 'sleep']], tapping: [['Not rushing you. My foot is.', 'side']], juggling: [['Look! No hands! Well. Two hands!', 'yay']], 'yo-yo': [['It always comes back. Like you.', 'love']],
  whistle: [['Fweee fwee. That is my whole album.', 'proud']], bubblegum: [['Do not make me laugh, it will p...', 'shock']], headstand: [['The whole world is upside down. Oh. It is me.', 'cheeky']], snooze: [['Zzz... five more frames...', 'sleep']],
  wiping: [['You have a smudge. Right... there. Got it.', 'proud']], chasing: [['Come here, little arrow!', 'effort']], love: [['This is my heart. It is also my body. Efficient.', 'love']], confusion: [['I turned into a question. What was the question?', 'dizzy']],
}

/** About things that only the World Tree has. */
const TREE = /\btree\b|Mend button|gods upstairs|entire world|fifty tiny gods/i
/** What he only says on one screen. */
const HERE = {
  tree: {},
  home: {
    hello: [['Oh! You opened me. Best desk you have.', 'yay'], ['Hi! I am the menu. Also your friend. Mostly your friend.', 'grin'], ['You again! I was just... floating. Professionally.', 'happy']],
    hint: [['Tap me or press F2. Everything lives in my ring.', 'cheeky'], ['I am in your way? Drag me to any edge. I do not mind. I mind a little.', 'side'], ['Hold me down for your favourite. You pick it. I guard it.', 'proud']],
    ask: [
      ['Want to play something? I know where the games are. They are in me.', 'yay', 'games'], ['One round of 2048? For science?', 'cheeky', '2048'], ['Got a mess of pictures? I like messes.', 'grin', 'sort'],
      ['Shall we write a thing? One line counts as a thing.', 'happy', 'work'], ['Do you want to squeeze an orb? It is allowed here.', 'dizzy', 'hold'], ['Rest a bit? I will hold the screen up.', 'proud', 'sleep'],
      ['What are we planning? World peace? Lunch?', 'grin', 'planning'], ['Lost? I have a guide. I am also a guide. Read the guide.', 'side', 'help'], ['Too bright? Too small? I have a page of knobs.', 'happy', 'settings'],
    ],
    idle: [['This desk is very tidy. I float so I do not leave rings.', 'proud'], ['There was a tiny menu here once. I ate it. Now every page is in me.', 'cheeky'], ['I am made of letters. You type letters. We are basically cousins.', 'side']],
  },
  arena: {
    hello: [['Two Trollies! One fights. I do the talking.', 'yay'], ['Welcome to the arena! I brought snacks. They are commas.', 'grin']],
    hint: [['Tap me or press M. The spell book is in my ring.', 'cheeky'], ['Hold me down for your favourite. Or drag me to the edge, ringside.', 'wink']],
    ask: [['Want to learn a spell? The gods teach. I heckle.', 'yay', 'gods'], ['Shall we set up a fight? Nobody gets hurt. They are letters.', 'grin', 'fights'], ['City, meadow or building yard?', 'happy', 'places'], ['Do you want Golem to build you something?', 'proud', 'build']],
    idle: [['That one down there also says he is Trollie. We are both right.', 'side'], ['I would fight too, but somebody has to be the button.', 'cool'], ['Reset puts every brick back. I love that about bricks.', 'happy']],
  },
  flat: {
    hello: [['Flat day! No 3D here. I look good in any number of D.', 'cool']],
    hint: [['The fights need 3D. The gods and their spells you can read right here.', 'happy']],
    ask: [], idle: [['Two dimensions. Cosy. Less to dust.', 'happy']],
  },
}
export const LINES = ALL, PLACE_LINES = HERE

/** Draws lines without saying the same thing twice in a row, or soon again. */
export function createLines(rng = Math.random, place = 'tree') {
  // Off the World Tree he does not offer what only stands there, and says what is so where he is.
  const LINES = {...ALL, ...Object.fromEntries(Object.entries(HERE[place] ?? {}).map(([k, l]) => [k, k === 'ask' || k === 'idle' ? [...(place === 'tree' ? [] : ALL[k].filter(([text, , page]) => (!page || page === 'genie') && !TREE.test(text))), ...l] : l]))}, heaps = new Map()
  if (place !== 'tree') for (const k of ['meadow', 'base', 'realm', 'zones', 'shop', 'arcane', 'wire', 'menu', 'realm_desk']) delete LINES[k]
  return {
    has: topic => Object.hasOwn(LINES, topic),
    pick(topic) {
      if (!Object.hasOwn(LINES, topic)) return null
      let heap = heaps.get(topic)
      if (!heap?.length) { const last = heap?.last; heap = [...LINES[topic]].sort(() => rng() - .5); if (heap.length > 1 && heap.at(-1) === last) heap.unshift(heap.pop()); heaps.set(topic, heap) }
      const line = heap.pop(); heap.last = line
      return {text: line[0], mood: line[1], page: line[2]}
    },
  }
}
