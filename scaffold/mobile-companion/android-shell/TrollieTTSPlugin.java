package dev.hexgenie.trollie.mobile;

import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Native Android TextToSpeech plugin so Trollie has reliable offline/local spoken output
 * inside Android WebView (where window.speechSynthesis is unsupported).
 */
@CapacitorPlugin(name = "TrollieTTS")
public class TrollieTTSPlugin extends Plugin {
    private TextToSpeech tts;
    private volatile boolean ready = false;
    private final ConcurrentHashMap<String, PluginCall> pending = new ConcurrentHashMap<>();

    @Override
    public void load() {
        tts = new TextToSpeech(getContext(), status -> {
            if (status == TextToSpeech.SUCCESS) {
                tts.setLanguage(Locale.US);
                tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                    @Override public void onStart(String utteranceId) {}
                    @Override public void onDone(String utteranceId) { finishCall(utteranceId, true); }
                    @Override public void onError(String utteranceId) { finishCall(utteranceId, false); }
                    @Override public void onStop(String utteranceId, boolean interrupted) { finishCall(utteranceId, false); }
                });
                ready = true;
            }
        });
    }

    private void finishCall(String id, boolean completed) {
        PluginCall call = pending.remove(id);
        if (call != null) {
            JSObject out = new JSObject();
            out.put("completed", completed);
            call.resolve(out);
        }
    }

    @PluginMethod
    public void speak(PluginCall call) {
        String text = call.getString("text", "");
        if (!ready || tts == null || text == null || text.trim().isEmpty()) {
            JSObject out = new JSObject();
            out.put("completed", false);
            call.resolve(out);
            return;
        }
        float rate = call.getFloat("rate", 1.02f);
        float pitch = call.getFloat("pitch", 1.04f);
        tts.setSpeechRate(rate);
        tts.setPitch(pitch);
        String uttId = "trollie-" + UUID.randomUUID();
        pending.put(uttId, call);
        Bundle params = new Bundle();
        params.putString(TextToSpeech.Engine.KEY_PARAM_UTTERANCE_ID, uttId);
        tts.speak(text, TextToSpeech.QUEUE_FLUSH, params, uttId);
    }

    @PluginMethod
    public void stop(PluginCall call) {
        if (tts != null) {
            tts.stop();
        }
        for (String id : pending.keySet()) {
            finishCall(id, false);
        }
        call.resolve();
    }

    @Override
    protected void handleOnDestroy() {
        if (tts != null) {
            tts.stop();
            tts.shutdown();
            tts = null;
        }
        super.handleOnDestroy();
    }
}
