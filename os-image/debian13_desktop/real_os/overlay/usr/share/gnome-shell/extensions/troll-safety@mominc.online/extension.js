// Three small things for the safety services, which run outside the desktop:
//   what they have to say (/run/troll-safety/notices/*.json, written by root) becomes a notification,
//   remote help stays visible in the top bar as long as it is on, also on the lock screen,
//   every 20 seconds one line says that this desktop is alive, whether another app is full screen, and whether the picture is black.
import Clutter from 'gi://Clutter';
import GdkPixbuf from 'gi://GdkPixbuf';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

const NOTICES = '/run/troll-safety/notices';
const EVERY_S = 20;

Gio._promisify(Gio.File.prototype, 'load_contents_async');
Gio._promisify(Gio.File.prototype, 'replace_contents_bytes_async', 'replace_contents_finish');
Gio._promisify(Shell.Screenshot.prototype, 'screenshot_area', 'screenshot_area_finish');

function anotherAppIsFullScreen() {
    const apps = Shell.WindowTracker.get_default();
    return global.get_window_actors().map(a => a.meta_window).some(w =>
        w.is_fullscreen() && !w.minimized && apps.get_window_app(w)?.get_id() !== 'troll-home.desktop');
}

// The clock is white on black and always drawn. Without one light point in it nothing is being drawn. Only the clock is
// looked at, in memory. null: the clock is not on the screen now, so this says nothing.
async function black() {
    const clock = Main.panel.statusArea.dateMenu;
    if (Main.sessionMode.isLocked || Main.layoutManager.primaryMonitor?.inFullscreen || !clock?.mapped || !Main.panel.visible)
        return null;
    const [x, y] = clock.get_transformed_position(), [w, h] = clock.get_transformed_size();
    if (!(w >= 8 && h >= 8))
        return null;
    const to = Gio.MemoryOutputStream.new_resizable();
    await new Shell.Screenshot().screenshot_area(Math.floor(x), Math.floor(y), Math.floor(w), Math.floor(h), to);
    to.close(null);
    const picture = GdkPixbuf.Pixbuf.new_from_stream(Gio.MemoryInputStream.new_from_bytes(to.steal_as_bytes()), null);
    const n = picture.get_n_channels(), row = picture.get_rowstride(), px = picture.get_pixels();
    for (let j = 0; j < picture.get_height(); j++) {
        for (let i = 0; i < picture.get_width(); i++) {
            const at = j * row + i * n;
            if (px[at] > 40 || px[at + 1] > 40 || px[at + 2] > 40)
                return false;
        }
    }
    return true;
}

export default class TrollSafety {
    enable() {
        this._stop = new Gio.Cancellable();
        this._said = new Map();
        this._folder = Gio.File.new_for_path(NOTICES);
        try {
            this._watch = this._folder.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, this._stop);
            this._watch.connect('changed', () => this._soon());
        } catch {
            // The timer below looks as well.
        }
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, EVERY_S, () => {
            this._look(this._stop);
            this._beat(this._stop);
            return GLib.SOURCE_CONTINUE;
        });
        this._look(this._stop);
        this._beat(this._stop);
    }

    disable() {
        this._stop.cancel();
        this._watch?.cancel();
        this._watch = null;
        GLib.source_remove(this._timer);
        if (this._wait)
            GLib.source_remove(this._wait);
        this._wait = 0;
        this._helpOff();
    }

    _soon() {
        this._wait ||= GLib.timeout_add(GLib.PRIORITY_DEFAULT, 300, () => {
            this._wait = 0;
            this._look(this._stop);
            return GLib.SOURCE_REMOVE;
        });
    }

    async _look(stop) {
        const now = new Map();
        try {
            const list = this._folder.enumerate_children('standard::name', Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, stop);
            for (let info = list.next_file(stop); info; info = list.next_file(stop)) {
                const name = info.get_name();
                if (!/^[a-z-]{1,40}\.json$/.test(name))
                    continue;
                try {
                    const [raw] = await this._folder.get_child(name).load_contents_async(stop);
                    const {title, text} = JSON.parse(new TextDecoder().decode(raw));
                    now.set(name.slice(0, -5), {title: String(title), text: String(text)});
                } catch {
                    // It was taken away while we looked.
                }
            }
            list.close(null);
        } catch {
            // Nothing was ever said since the start.
        }
        if (stop.is_cancelled())
            return;
        for (const [name, {title, text}] of now) {
            if (this._said.get(name) !== text)
                Main.notify(title, text);
        }
        this._said = new Map([...now].map(([name, {text}]) => [name, text]));
        if (now.has('help'))
            this._helpOn(now.get('help').text);
        else
            this._helpOff();
    }

    _helpOn(text) {
        if (!this._help) {
            this._help = new PanelMenu.Button(0.5, 'Remote help');
            this._help.add_child(new St.Label({text: 'Remote help is ON', y_align: Clutter.ActorAlign.CENTER, style: 'color: #ffb347; font-weight: bold;'}));
            this._helpText = new PopupMenu.PopupMenuItem('', {reactive: false});
            this._helpText.label.clutter_text.line_wrap = true;
            this._helpText.label.style = 'max-width: 22em;';
            this._help.menu.addMenuItem(this._helpText);
            Main.panel.addToStatusArea('troll-safety-help', this._help, 0, 'right');
        }
        this._helpText.label.text = text;
    }

    _helpOff() {
        this._help?.destroy();
        this._help = this._helpText = null;
    }

    async _beat(stop) {
        try {
            const dark = await black().catch(() => null);
            const [up] = await Gio.File.new_for_path('/proc/uptime').load_contents_async(stop);  // counts sleep too, as troll_safe.py does
            const word = JSON.stringify({at: parseFloat(new TextDecoder().decode(up)), full: anotherAppIsFullScreen(), dark});
            await Gio.File.new_for_path(GLib.build_filenamev([GLib.get_user_runtime_dir(), 'troll-desktop.json'])).replace_contents_bytes_async(
                new GLib.Bytes(new TextEncoder().encode(word)), null, false, Gio.FileCreateFlags.PRIVATE | Gio.FileCreateFlags.REPLACE_DESTINATION, stop);
        } catch {
            // Without this line the watchdog still asks the desktop itself.
        }
    }
}
