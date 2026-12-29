using System;
using UnityEngine;

namespace TrollOS.VisualSuite
{
    public sealed partial class TrollEffects
    {
        static readonly string[] Titles = { "Standard", "ASCII Multi-Scale", "3D Pixel Art", "Ripped Paper", "Hybrid Mask" };
        static readonly string[] Layers = { "Auto", "ASCII", "Pixel", "Paper", "Standard" };
        string search = "";
        int row, page;
        Vector2 scroll;

        void OnGUI()
        {
            if (Event.current is { type: EventType.KeyDown, keyCode: KeyCode.F7 })
            {
                ShowControls = !ShowControls;
                GUI.FocusControl(null);
                Event.current.Use();
            }
            Rect safe = Screen.safeArea;
            float right = safe.xMax - 12;
            float top = Screen.height - safe.yMax + 12;
            if (!ShowControls)
            {
                if (GUI.Button(new Rect(right - 96, top, 96, 42), "Effects")) ShowControls = true;
                return;
            }
            float width = Mathf.Min(372, safe.width - 24);
            GUILayout.BeginArea(new Rect(right - width, top, width, safe.height - 24), GUI.skin.box);
            GUILayout.BeginHorizontal();
            GUILayout.Label("Troll OS Effects", GUI.skin.label);
            if (GUILayout.Button("Close", GUILayout.Width(72), GUILayout.Height(40))) ShowControls = false;
            GUILayout.EndHorizontal();
            scroll = GUILayout.BeginScrollView(scroll);
            Mode = (RenderMode)GUILayout.SelectionGrid((int)Mode, Titles, 2, GUILayout.Height(124));
            if (Mode == RenderMode.AsciiMultiScale || Mode == RenderMode.Hybrid) AsciiControls();
            if (Mode == RenderMode.PixelArt3D || Mode == RenderMode.Hybrid) PixelControls();
            CloudShadow = GUILayout.Toggle(CloudShadow, "Three-band cloud shadows", GUILayout.Height(34));
            SnapOrthoPan = GUILayout.Toggle(SnapOrthoPan, "Snap orthographic pixel pan", GUILayout.Height(34));
            GUILayout.EndScrollView();
            GUILayout.EndArea();
        }

        void AsciiControls()
        {
            StructuralMix = Slider("Structural patterns", StructuralMix, 0, 1);
            ReferenceCell = Slider("Reference cell scale", ReferenceCell, .35f, 3f);
            if (!Catalog || !Catalog.Ready)
            {
                GUILayout.Label("Assign an imported Troll OS glyph catalog.");
                return;
            }
            GUILayout.Label("Find a material by name or public ID");
            string query = GUILayout.TextField(search, 80, GUILayout.Height(34));
            if (query != search) { search = query; page = 0; }
            string term = search.Trim().TrimStart('#');
            int count = 0;
            for (int i = 0; i < TrollCatalog.Count; i++)
            {
                string label = Catalog.MaterialNames[i];
                bool match = int.TryParse(term, out int id) ? id == i + 1 : label.Contains(term, StringComparison.OrdinalIgnoreCase);
                if (!match) continue;
                if (count >= page * 5 && count < (page + 1) * 5 && GUILayout.Button($"#{i + 1} {label}", GUILayout.Height(34))) row = i;
                count++;
            }
            GUILayout.BeginHorizontal();
            if (GUILayout.Button("Previous", GUILayout.Height(34))) page = Mathf.Max(0, page - 1);
            GUILayout.Label($"{count} matches");
            if (GUILayout.Button("Next", GUILayout.Height(34)) && (page + 1) * 5 < count) page++;
            GUILayout.EndHorizontal();
            GUILayout.Label($"#{row + 1} {Catalog.MaterialNames[row]}");
            Vector2 value = GetGlyph(row);
            float scale = Slider("Glyph scale (m)", value.x, .08f, 1.5f);
            float density = Slider("Glyph density", value.y, 0, 1);
            if (!Mathf.Approximately(scale, value.x) || !Mathf.Approximately(density, value.y)) SetGlyph(row, scale, density);
            GUILayout.BeginHorizontal();
            if (GUILayout.Button("Reset material", GUILayout.Height(34))) ResetGlyph(row);
            if (GUILayout.Button($"Reset all ({OverrideCount})", GUILayout.Height(34))) ResetGlyphs();
            GUILayout.EndHorizontal();
            if (Mode == RenderMode.Hybrid)
            {
                GUILayout.Label("Hybrid layer for selected material");
                HybridLayer previous = GetHybridLayer(row);
                var layer = (HybridLayer)GUILayout.SelectionGrid((int)previous, Layers, 3, GUILayout.Height(64));
                if (layer != previous) SetHybridLayer(row, layer);
            }
        }

        void PixelControls()
        {
            Resolution = GUILayout.SelectionGrid(Resolution == VirtualHeight.P270 ? 0 : 1,
                new[] { "480 × 270", "640 × 360" }, 2, GUILayout.Height(34)) == 0 ? VirtualHeight.P270 : VirtualHeight.P360;
            Supersampling = GUILayout.SelectionGrid(Supersampling == Samples.X2 ? 0 : 1,
                new[] { "2×", "4×" }, 2, GUILayout.Height(34)) == 0 ? Samples.X2 : Samples.X4;
            FeaturePreservation = Slider("Feature preservation", FeaturePreservation, 0, 1);
            TexelsPerMeter = Mathf.RoundToInt(Slider("Texels per meter", TexelsPerMeter, 16, 32));
            CelBands = GUILayout.SelectionGrid(CelBands == 3 ? 0 : 1, new[] { "3 bands", "4 bands" }, 2, GUILayout.Height(34)) + 3;
            int palette = Palette == ColorPalette.Off ? 0 : (int)Palette / 32;
            Palette = (ColorPalette)(GUILayout.SelectionGrid(palette, new[] { "Palette off", "32 colors", "64 colors" }, 3, GUILayout.Height(34)) * 32);
            Dither = GUILayout.Toggle(Dither, "Dither", GUILayout.Height(34));
        }

        static float Slider(string label, float value, float min, float max)
        {
            GUILayout.Label($"{label}  {value:0.##}");
            return GUILayout.HorizontalSlider(value, min, max, GUILayout.Height(22));
        }
    }
}
