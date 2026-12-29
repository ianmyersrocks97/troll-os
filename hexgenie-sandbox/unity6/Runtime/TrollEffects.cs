using System.Collections.Generic;
using UnityEngine;

namespace TrollOS.VisualSuite
{
    public enum RenderMode { Standard, AsciiMultiScale, PixelArt3D, RippedPaper, Hybrid }
    public enum HybridLayer { Auto, Ascii, Pixel, Paper, Standard }
    public enum VirtualHeight { P270 = 270, P360 = 360 }
    public enum Samples { X2 = 2, X4 = 4 }
    public enum ColorPalette { Off, Colors32 = 32, Colors64 = 64 }

    [RequireComponent(typeof(Camera)), DisallowMultipleComponent]
    public sealed partial class TrollEffects : MonoBehaviour
    {
        public TrollCatalog Catalog;
        public RenderMode Mode;
        public VirtualHeight Resolution = VirtualHeight.P270;
        public Samples Supersampling = Samples.X2;
        public ColorPalette Palette;
        [Range(16, 32)] public int TexelsPerMeter = 24;
        [Range(3, 4)] public int CelBands = 4;
        [Range(0, 1)] public float FeaturePreservation = .85f;
        [Range(0, 1)] public float StructuralMix = 1f;
        [Range(.35f, 3f)] public float ReferenceCell = 1f;
        public bool Dither, CloudShadow, SnapOrthoPan;
        public bool ShowControls;

        readonly Dictionary<int, Vector2> glyphOverrides = new();
        readonly Dictionary<int, HybridLayer> hybridLayers = new();
        readonly Color[] data = new Color[TrollCatalog.Count];
        Texture2D lookup;
        bool dirty = true;

        public int OverrideCount => glyphOverrides.Count;
        public Vector2 GetGlyph(int row)
        {
            if (glyphOverrides.TryGetValue(row, out Vector2 value)) return value;
            return Catalog && Catalog.Ready && Valid(row) ? Catalog.Defaults[row] : new Vector2(.3f, .9f);
        }

        public bool SetGlyph(int row, float scale, float density)
        {
            if (!Valid(row) || !float.IsFinite(scale) || !float.IsFinite(density)) return false;
            glyphOverrides[row] = new Vector2(Mathf.Clamp(scale, .08f, 1.5f), Mathf.Clamp01(density));
            dirty = true;
            return true;
        }

        public bool ResetGlyph(int row)
        {
            if (!glyphOverrides.Remove(row)) return false;
            dirty = true;
            return true;
        }

        public void ResetGlyphs()
        {
            glyphOverrides.Clear();
            dirty = true;
        }

        public HybridLayer GetHybridLayer(int row) => hybridLayers.TryGetValue(row, out var layer) ? layer : HybridLayer.Auto;

        public void SetHybridLayer(int row, HybridLayer layer)
        {
            if (!Valid(row) || layer < HybridLayer.Auto || layer > HybridLayer.Standard) return;
            if (layer == HybridLayer.Auto) hybridLayers.Remove(row);
            else hybridLayers[row] = layer;
            dirty = true;
        }

        internal Texture2D Lookup
        {
            get
            {
                if (!lookup)
                {
                    lookup = new Texture2D(1, TrollCatalog.Count, TextureFormat.RGBAFloat, false, true)
                    {
                        name = "Troll OS glyph overrides", filterMode = FilterMode.Point,
                        wrapMode = TextureWrapMode.Clamp, hideFlags = HideFlags.HideAndDontSave
                    };
                    dirty = true;
                }
                if (!dirty) return lookup;
                for (int row = 0; row < data.Length; row++)
                {
                    Vector2 value = glyphOverrides.TryGetValue(row, out var settings) ? settings : new Vector2(0, -1);
                    data[row] = new Color(value.x, value.y, (int)GetHybridLayer(row), 0);
                }
                lookup.SetPixels(data);
                lookup.Apply(false, false);
                dirty = false;
                return lookup;
            }
        }

        static bool Valid(int row) => row >= 0 && row < TrollCatalog.Count;

        void OnDisable()
        {
            if (!lookup) return;
            if (Application.isPlaying) Destroy(lookup);
            else DestroyImmediate(lookup);
            lookup = null;
        }
    }
}
