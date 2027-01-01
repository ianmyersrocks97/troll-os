package dev.hexgenie.trollie.mobile;

import android.content.Context;
import android.media.AudioDeviceInfo;
import android.media.AudioManager;
import android.media.audiofx.AcousticEchoCanceler;
import android.media.audiofx.NoiseSuppressor;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/**
 * Capacitor Android native audio plugin for Trollie's hands-free voice loop.
 * - Idempotently enables AudioManager.MODE_IN_COMMUNICATION without clobbering saved state on repeat calls.
 * - Respects wired / Bluetooth headsets instead of forcing speakerphone over them.
 * - Reports honest hardware AEC/NS platform capability flags.
 */
@CapacitorPlugin(name = "TrollieAudio")
public class TrollieAudioPlugin extends Plugin {
    private boolean voiceModeEnabled = false;
    private int previousMode = AudioManager.MODE_NORMAL;
    private boolean previousSpeaker = false;

    private boolean hasExternalHeadset(AudioManager am) {
        AudioDeviceInfo[] outputs = am.getDevices(AudioManager.GET_DEVICES_OUTPUTS);
        for (AudioDeviceInfo dev : outputs) {
            int t = dev.getType();
            if (t == AudioDeviceInfo.TYPE_WIRED_HEADSET
                    || t == AudioDeviceInfo.TYPE_WIRED_HEADPHONES
                    || t == AudioDeviceInfo.TYPE_USB_HEADSET
                    || t == AudioDeviceInfo.TYPE_BLUETOOTH_SCO
                    || t == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP
                    || t == AudioDeviceInfo.TYPE_BLE_HEADSET) {
                return true;
            }
        }
        return false;
    }

    @PluginMethod
    public void enableVoiceCommunicationMode(PluginCall call) {
        AudioManager am = (AudioManager) getContext().getSystemService(Context.AUDIO_SERVICE);
        boolean aecAvail = AcousticEchoCanceler.isAvailable();
        boolean nsAvail = NoiseSuppressor.isAvailable();
        boolean modeActive = false;
        if (am != null) {
            if (!voiceModeEnabled) {
                previousMode = am.getMode();
                previousSpeaker = am.isSpeakerphoneOn();
                voiceModeEnabled = true;
            }
            am.setMode(AudioManager.MODE_IN_COMMUNICATION);
            if (!hasExternalHeadset(am)) {
                am.setSpeakerphoneOn(true);
            }
            modeActive = am.getMode() == AudioManager.MODE_IN_COMMUNICATION;
        }
        JSObject res = new JSObject();
        res.put("aecAvailable", aecAvail);
        res.put("nsAvailable", nsAvail);
        res.put("modeActive", modeActive);
        call.resolve(res);
    }

    @PluginMethod
    public void disableVoiceCommunicationMode(PluginCall call) {
        AudioManager am = (AudioManager) getContext().getSystemService(Context.AUDIO_SERVICE);
        if (am != null && voiceModeEnabled) {
            am.setMode(previousMode);
            am.setSpeakerphoneOn(previousSpeaker);
            voiceModeEnabled = false;
        }
        call.resolve();
    }
}
