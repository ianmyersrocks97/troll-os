// A separate, local-only desk. No listener, extension, application URL handler
// or general-purpose native command API is installed on the machine.
import {createHash} from 'node:crypto'
import {createRequire} from 'node:module'
import {existsSync, lstatSync, mkdirSync, readFileSync, realpathSync, writeFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {checkedBytes, checks, launcherPins, requireSafe, root, session} from './bridge.mjs'

export const url = 'https://desk.hexgenie.invalid/'
const content = resolve(checks,'HexGenieOS-desktop.html')
const hash = '69de5e7d453a9e98fcfd3a0823cdd64f1d786c9a30902351b84696f8d953efd2'
const city = 'C:/Repos/hexgenie-city'
const local = createRequire(city+'/package.json')

function webRuntime() {
  checkedBytes(process.execPath,'3602f2bb1a10f2cbab4c36886218a33c1ab3db87290e73b033c46c77147d0237',112<<20)
  checkedBytes(city+'/package-lock.json','fa18da2453a8246d39a95c08ecdc2859aa5b782f7f07f2287c97c0dfe004ef0c')
  checkedBytes(city+'/node_modules/playwright/package.json',
    'd3b3f37fddb0762afacc4098a7bdd13c4ca321edd4645402bf9f739ecda69c0d')
  checkedBytes(city+'/node_modules/playwright-core/package.json',
    '96d8b553749b238389842ba6c1e534bf7956ed4f492910125eb58fb1304ea239')
  return local('playwright').chromium
}

function documentBytes() {
  const body = checkedBytes(content,hash,2<<20)
  const html = body.toString('utf8').replaceAll('\r\n','\n')
  const scripts = [...html.matchAll(/<script>([\s\S]+?)<\/script>/gi)]
  requireSafe(scripts.length === 1)
  const digest = createHash('sha256').update(scripts[0][1]).digest('base64')
  const headers = {
    'content-type':'text/html; charset=utf-8', 'cache-control':'no-store',
    'x-content-type-options':'nosniff', 'x-frame-options':'DENY',
    'referrer-policy':'no-referrer','cross-origin-opener-policy':'same-origin',
    'permissions-policy':'camera=(), microphone=(), geolocation=(), usb=(), serial=(), payment=()',
    'content-security-policy':"default-src 'none'; script-src 'sha256-"+digest+"'; style-src 'unsafe-inline'; "+
      "font-src data:; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; "+
      "frame-src 'none'; connect-src 'none'; worker-src 'none'; object-src 'none'"
  }
  return {status:200,body,headers}
}

function profile() {
  // New profile or a prior instance of this desk only. Never borrow the
  // operator's existing browser, login session or extension directory.
  const path = resolve(checks,'notes-desktop-chrome')
  const marker = resolve(path,'HexGenieOS.profile')
  const value = 'hexgenie-notes-private-v1\n'
  requireSafe(realpathSync.native(checks) === checks)
  if (!existsSync(path)) {
    mkdirSync(path,{mode:0o700})
    writeFileSync(marker,value,{flag:'wx',mode:0o600})
  }
  requireSafe(lstatSync(path).isDirectory() && realpathSync.native(path) === path &&
    lstatSync(marker).isFile() && lstatSync(marker).nlink === 1 &&
    lstatSync(marker).size === value.length && readFileSync(marker,'utf8') === value)
  return path
}

export function guard(source, trusted, page, context) {
  return trusted && source.context === context && source.page === page &&
    source.frame === page.mainFrame() && !page.isClosed() &&
    page.url() === url && source.frame.url() === url
}

export async function start({headless=true,viewport,transport}={}) {
  requireSafe(typeof headless === 'boolean' && (headless || transport === undefined))
  launcherPins()
  const chromium = webRuntime()
  const document = documentBytes()
  const dispatch = await session(transport)
  const evidence = {document_sha256:hash,loaded:0,blocked:0,errors:0,requests:0,refused:0}
  const contextOptions = {
    offline:true,serviceWorkers:'block',acceptDownloads:false,permissions:[],
    viewport:viewport ?? (headless ? {width:1250,height:880} : null)
  }
  const env = Object.fromEntries(['SYSTEMROOT','WINDIR','SYSTEMDRIVE','TEMP','TMP','PROGRAMFILES',
    'PROGRAMFILES(X86)','LOCALAPPDATA','USERPROFILE','APPDATA','COMSPEC'].flatMap(k=>process.env[k]?[[k,process.env[k]]]:[]))
  env.PATH = 'C:\\Windows\\System32'
  const launchOptions = {headless,env,chromiumSandbox:true,channel:'chrome',args:[
    '--disable-extensions','--disable-background-networking','--disable-component-update',
    '--disable-sync','--disable-default-apps','--no-first-run','--no-default-browser-check',
    '--disable-breakpad','--disable-domain-reliability','--disable-client-side-phishing-detection',
    '--host-resolver-rules=MAP * ~NOTFOUND','--disable-quic'
  ]}
  let browser, context, page, active = false, navigations = 0, closing
  const outstanding = new Set()
  function close() {
    active = false
    return closing ??= (async()=>{
      await Promise.allSettled([...outstanding])
      try { await context?.close() } finally { await browser?.close() }
    })()
  }
  try {
    if (headless) {
      browser = await chromium.launch(launchOptions)
      context = await browser.newContext(contextOptions)
      page = await context.newPage()
    } else {
      context = await chromium.launchPersistentContext(profile(),{...launchOptions,...contextOptions})
      browser = context.browser()
      requireSafe(context.pages().length === 1)
      page = context.pages()[0]
      requireSafe(page.url() === 'about:blank')
    }
    await context.setOffline(true)
    await context.route('**/*',async route=>{
      const r = route.request()
      if (!evidence.loaded && r.method() === 'GET' && r.url() === url &&
          r.isNavigationRequest() && r.frame() === page.mainFrame()) {
        evidence.loaded++
        await route.fulfill(document)
      } else {
        evidence.blocked++
        await route.abort('blockedbyclient')
      }
    })
    await context.routeWebSocket(/.*/,async socket=>{
      evidence.blocked++
      await socket.close()
    })
    context.on('page',tab=>{
      if (tab !== page) { evidence.blocked++; void tab.close().catch(()=>{}) }
    })
    page.on('pageerror',()=>{ evidence.errors++ })
    page.on('crash',()=>{ active = false; evidence.errors++ })
    page.on('close',()=>{ active = false })
    page.on('framenavigated',frame=>{
      if (frame === page.mainFrame()) {
        navigations++
        if (navigations !== 1 || frame.url() !== url) active = false
      }
    })
    await page.exposeBinding('hexGenieSample',async (source,...args)=>{
      evidence.requests++
      const trusted = ()=>guard(source,active && navigations === 1 && evidence.loaded === 1,page,context)
      try {
        requireSafe(trusted() && args.length === 1)
        const task = dispatch(args[0])
        outstanding.add(task)
        let result
        try { result = await task } finally { outstanding.delete(task) }
        requireSafe(trusted())
        return result
      } catch {
        evidence.refused++
        // Never serialize an application exception, stack or path.
        return null
      }
    })
    const response = await page.goto(url,{waitUntil:'load',timeout:30000})
    requireSafe(response?.status() === 200 && navigations === 1 && page.url() === url && evidence.loaded === 1)
    await page.locator('#command').waitFor({state:'visible',timeout:15000})
    requireSafe(!evidence.errors && !evidence.blocked && !evidence.requests)
    active = true
    return {browser,context,page,close,evidence}
  } catch (error) {
    await close()
    throw error
  }
}

if (process.argv[1] === import.meta.filename) {
  if (process.argv.length !== 3 || process.argv[2] !== '--open') {
    console.error('Run node host.mjs --open to open the dedicated local desk.')
    process.exitCode = 2
  } else {
    try {
      const desk = await start({headless:false})
      console.log('Local desk open. In Work, choose Run samples. Close the window to finish.')
      const shutdown = ()=>{ void desk.close().catch(()=>{ process.exitCode = 1 }) }
      desk.page.once('close',shutdown)
      process.once('SIGINT',shutdown)
      process.once('SIGTERM',shutdown)
    } catch {
      console.error('The desktop, pinned worker or private browser could not be verified.')
      process.exitCode = 1
    }
  }
}
