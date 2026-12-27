// GNOME opens its overview at login, which would show Trollie as a small picture. Skip that once; nothing else changes.
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

export default class TrollieFirst {
    enable() {
        if (!Main.layoutManager._startingUp)
            return;
        this._had = Main.sessionMode.hasOverview;
        Main.sessionMode.hasOverview = false;
        this._id = Main.layoutManager.connect('startup-complete', () => this.disable());
    }

    disable() {
        if (!this._id)
            return;
        Main.layoutManager.disconnect(this._id);
        this._id = 0;
        Main.sessionMode.hasOverview = this._had;
    }
}
