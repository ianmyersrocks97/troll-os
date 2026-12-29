// GNOME opens its overview at login, which would show Trollie as a small picture: skip that once.
// And the AI core is sealed and cannot see the screen, so it is told one word: is another app full screen, yes or no.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const READY = '/run/hexgenie/coordinator.json', SOCKET = '/run/hexgenie/coordinator.sock';
const EVERY_S = 20;  // the core forgets a word after 75 s, and then waits as if a game were running

Gio._promisify(Gio.File.prototype, 'load_contents_async');
Gio._promisify(Gio.SocketClient.prototype, 'connect_async');
Gio._promisify(Gio.OutputStream.prototype, 'write_bytes_async');
Gio._promisify(Gio.InputStream.prototype, 'read_bytes_async');

function anotherAppIsFullScreen() {
    const apps = Shell.WindowTracker.get_default();
    return global.get_window_actors().map(a => a.meta_window).some(w =>
        w.is_fullscreen() && !w.minimized && apps.get_window_app(w)?.get_id() !== 'troll-home.desktop');
}

export default class Trollie {
    enable() {
        if (Main.layoutManager._startingUp) {
            this._had = Main.sessionMode.hasOverview;
            Main.sessionMode.hasOverview = false;
            this._started = Main.layoutManager.connect('startup-complete', () => this._overviewBack());
        }
        this._stop = new Gio.Cancellable();
        // On Wayland the minimized kiosk cannot focus itself. Only raise an existing
        // Home window when the user's Ask shortcut creates its one-shot flag.
        const runtime = Gio.File.new_for_path(GLib.build_filenamev(
            [GLib.get_user_runtime_dir(), 'troll-home']));
        try {
            this._ask = runtime.monitor_directory(Gio.FileMonitorFlags.NONE, this._stop);
        } catch {
            console.warn('Ask Trollie cannot follow the shortcut. Use Super+Home to return.');
        }
        this._ask?.connect('changed', (_monitor, file, _other, event) => {
            if (event !== Gio.FileMonitorEvent.CREATED || Main.sessionMode.isLocked)
                return;
            const name = file.get_basename();
            // A successful picker launch may target an existing window on another
            // workspace. Never execute an entry or read a file from this event.
            const selected = /^present-([A-Za-z0-9][A-Za-z0-9._-]{0,200}\.desktop)-[a-z0-9_]+$/.exec(name);
            if (selected) {
                const app = Shell.AppSystem.get_default().lookup_app(selected[1]);
                const window = app?.get_windows().find(w => !w.get_transient_for());
                if (window)
                    Main.activateWindow(window);
                return;
            }
            if (name !== 'kiosk-focus-intent')
                return;
            // A service restart recreates the runtime directory. Ignore directory
            // notifications and never follow a link in place of a shortcut flag.
            if (file.query_file_type(Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, this._stop) !== Gio.FileType.REGULAR)
                return;
            const app = Shell.AppSystem.get_default().lookup_app('troll-home.desktop');
            const home = app?.get_windows().find(w => !w.get_transient_for());
            if (home)
                Main.activateWindow(home);
        });
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_LOW, EVERY_S, () => {
            this._tell(this._stop);
            return GLib.SOURCE_CONTINUE;
        });
        global.display.connectObject('notify::focus-window', () => this._soon(), 'in-fullscreen-changed', () => this._soon(), this);
        this._soon();
    }

    disable() {
        this._overviewBack();
        global.display.disconnectObject(this);
        this._ask?.cancel();
        this._ask = null;
        this._stop.cancel();
        GLib.source_remove(this._timer);
        if (this._wait)
            GLib.source_remove(this._wait);
        this._wait = 0;
    }

    _overviewBack() {
        if (!this._started)
            return;
        Main.layoutManager.disconnect(this._started);
        this._started = 0;
        Main.sessionMode.hasOverview = this._had;
    }

    _soon() {  // a new window becomes full screen a moment after it opens
        this._wait ||= GLib.timeout_add_seconds(GLib.PRIORITY_LOW, 1, () => {
            this._wait = 0;
            this._tell(this._stop);
            return GLib.SOURCE_REMOVE;
        });
    }

    async _tell(stop) {
        let line = null;
        try {
            // Read each time: only the person now at the screen may read it, so a session in the background says nothing.
            const [raw] = await Gio.File.new_for_path(READY).load_contents_async(stop);
            const {token} = JSON.parse(new TextDecoder().decode(raw));
            line = await new Gio.SocketClient({timeout: 5}).connect_async(Gio.UnixSocketAddress.new(SOCKET), stop);
            const word = JSON.stringify({full: anotherAppIsFullScreen(), at: GLib.get_monotonic_time() / 1e6});
            await line.get_output_stream().write_bytes_async(new TextEncoder().encode(
                `POST /api/self-tune/screen HTTP/1.1\r\nHost: localhost\r\nX-HG-Token: ${token}\r\nConnection: close\r\n` +
                `Content-Type: application/json\r\nContent-Length: ${word.length}\r\n\r\n${word}`), GLib.PRIORITY_LOW, stop);
            await line.get_input_stream().read_bytes_async(1024, GLib.PRIORITY_LOW, stop);
        } catch {
            // No core, or not this person's turn. The core then counts the PC as busy.
        } finally {
            line?.close_async(GLib.PRIORITY_LOW, null, null);
        }
    }
}
