package dev.hexgenie.trollie.mobile.slots

/**
 * Native C++ NDK JNI Bridge to llama.cpp (allocated on C++ heap, bypassing ART/Java heap caps).
 * Supports Vulkan GPU offload where available.
 */
interface NativeSlotRuntime {
    fun loadSlot(slot: Int, modelPath: String, nCtx: Int, nGpuLayers: Int, useVulkan: Boolean): Boolean
    fun applyLora(slot: Int, loraPath: String, scale: Float): Boolean
    fun clearLora(slot: Int): Boolean
    fun unloadSlot(slot: Int): Boolean
    fun generateBatch(slot: Int, prompt: String, maxTokens: Int, batchSize: Int): String
    fun activeNativeBytes(): Long
    fun currentThreadId(): Int
}

class LlamaCppJniRuntime : NativeSlotRuntime {
    companion object {
        init {
            System.loadLibrary("trollie_llama_jni")
        }
    }

    override external fun loadSlot(slot: Int, modelPath: String, nCtx: Int, nGpuLayers: Int, useVulkan: Boolean): Boolean
    override external fun applyLora(slot: Int, loraPath: String, scale: Float): Boolean
    override external fun clearLora(slot: Int): Boolean
    override external fun unloadSlot(slot: Int): Boolean
    override external fun generateBatch(slot: Int, prompt: String, maxTokens: Int, batchSize: Int): String
    override external fun activeNativeBytes(): Long
    override external fun currentThreadId(): Int
}
