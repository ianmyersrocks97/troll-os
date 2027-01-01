# Tier 3 Native iOS Sideloading Guide (PC-Signed IPA / AltStore / AltServer)

Zero App Store friction and zero paid SaaS lock-in:

1. **Build the Web + Capacitor iOS Bundle (macOS with Xcode 16+):**
   ```bash
   npm run build
   npx cap add ios
   npx cap sync ios
   ```
2. **Link the `TrollieMobileOS` Swift Package:**
   - Open `ios/App/App.xcworkspace` in Xcode.
   - Add local Swift Package `ios-shell/` (`TrollieMobileOS`) to the `App` target.
   - Link Apple MLX (`mlx-swift`) or `llama.cpp` XCFramework conforming to `MetalInferenceBackend`.
3. **Export PC-Signed IPA for AltStore / AltServer (or Standard Developer Build):**
   - Archive in Xcode (`Product -> Archive -> Distribute App -> Development / Debugging`).
   - Drop the signed `.ipa` into **AltServer** on your Home PC (macOS or Windows) connected to your iPhone over LAN Wi-Fi or USB.
   - AltStore automatically refreshes the 7-day signing window over LAN when your phone is on the same network as your Home PC.
4. **Required `Info.plist` Keys for LAN mDNS Discovery:**
   - Add `NSLocalNetworkUsageDescription` (e.g. `"Trollie discovers your Home PC on the local network."`)
   - Add `NSBonjourServices` containing `_trollos._tcp`
5. **iOS Guardrails Enforced by `TrollieMobileOS`:**
   - Strictly caps dirty memory below ~55% of physical RAM via `IOSMemoryGuard` (`os_proc_available_memory()`).
   - Unloads Slot 1 & Slot 2 cleanly on `UIApplication.didEnterBackgroundNotification`.
   - Zero Shizuku or process-killing code exists anywhere in the iOS target.
