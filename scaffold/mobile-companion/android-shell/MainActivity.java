package dev.hexgenie.trollie.mobile;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

/**
 * Copy into android/app/src/main/java/dev/hexgenie/trollie/mobile/MainActivity.java
 * alongside TrollieAudioPlugin.java and TrollieTTSPlugin.java after `npx cap add android`.
 */
public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(TrollieAudioPlugin.class);
        registerPlugin(TrollieTTSPlugin.class);
        super.onCreate(savedInstanceState);
    }
}
