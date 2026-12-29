using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using UnityEditor;
using UnityEngine;

namespace TrollOS.VisualSuite.Editor
{
    public static class TrollCatalogImporter
    {
        #pragma warning disable CS0649 // Assigned by JsonUtility.
        [Serializable] sealed class MaterialRow
        {
            public string name, glyphs;
            public int family, pattern;
            public float glyphScale, density, cellJitter;
            public float[] glyphAspect;
        }
        [Serializable] sealed class SymbolFamily { public string ramp, edges; }
        [Serializable] sealed class Registry { public MaterialRow[] materials; public SymbolFamily[] families; public string atlas; }
        [Serializable] sealed class EngravedLookup { public string source, cases, tones; }
        [Serializable] sealed class DistanceAtlas
        {
            public int width, height, columns, tile, range;
            public string rgb;
            public float[] bounds;
        }
        #pragma warning restore CS0649

        [MenuItem("Assets/Troll OS/Import Shared Glyph Catalog")]
        static void Import()
        {
            string folder = EditorUtility.OpenFolderPanel("Choose the shared Troll OS ASCII catalog folder", "", "");
            if (string.IsNullOrEmpty(folder)) return;
            string asset = EditorUtility.SaveFilePanelInProject("Save generated glyph catalog", "TrollOSGlyphCatalog", "asset", "Choose a new asset path.");
            if (string.IsNullOrEmpty(asset)) return;
            Selection.activeObject = Create(folder, asset);
        }

        public static TrollCatalog Create(string folder, string assetPath)
        {
            if (AssetDatabase.LoadMainAssetAtPath(assetPath))
                throw new InvalidOperationException("Choose a new path for the generated catalog asset.");
            var registry = JsonUtility.FromJson<Registry>(File.ReadAllText(Path.Combine(folder, "semantic-catalog.json")));
            var atlas = JsonUtility.FromJson<DistanceAtlas>(File.ReadAllText(Path.Combine(folder, "msdf-atlas.json")));
            if (registry?.materials?.Length != TrollCatalog.Count || registry.families?.Length != 6)
                throw new InvalidDataException("The Troll OS catalog must contain 300 materials and six Symbols families.");
            if (atlas == null || atlas.width <= 0 || atlas.height <= 0 || atlas.tile < 8 || atlas.columns <= 0 ||
                atlas.width != atlas.columns * atlas.tile || atlas.height % atlas.tile != 0 ||
                atlas.height / atlas.tile * atlas.columns < 127 || atlas.bounds?.Length != 4 || atlas.range <= 0)
                throw new InvalidDataException("The shared MSDF layout is invalid.");
            byte[] rgb = Convert.FromBase64String(atlas.rgb);
            if (rgb.Length != atlas.width * atlas.height * 3)
                throw new InvalidDataException("The shared MSDF image size does not match its layout.");
            var engraving = LoadEngraving(registry);
            byte[] cases = Convert.FromBase64String(engraving.cases);
            byte[] tones = Convert.FromBase64String(engraving.tones);
            if (cases.Length != 96 * 32 * 4 || tones.Length != TrollCatalog.Count * 12)
                throw new InvalidDataException("The shared engraved lookups have invalid dimensions.");

            var names = new string[TrollCatalog.Count];
            var defaults = new Vector2[TrollCatalog.Count];
            var symbols = new Color32[TrollCatalog.Count * 32];
            var profiles = new Color[TrollCatalog.Count * 2];
            for (int row = 0; row < TrollCatalog.Count; row++)
            {
                MaterialRow material = registry.materials[row];
                if (string.IsNullOrWhiteSpace(material.name) || material.glyphs?.Length is not (>= 1 and <= 31) ||
                    material.family < 0 || material.family >= registry.families.Length || material.glyphAspect?.Length != 2 ||
                    material.glyphScale <= 0 || material.glyphAspect[0] <= 0 || material.glyphAspect[1] <= 0 ||
                    material.density < 0 || material.density > 1 || material.cellJitter < 0)
                    throw new InvalidDataException($"Invalid glyph profile at row {row}.");
                SymbolFamily family = registry.families[material.family];
                if (family.ramp?.Length != 12 || family.edges?.Length != 4)
                    throw new InvalidDataException($"The Symbols family for row {row} has an invalid ramp or edge set.");
                string oldAlphabet = family.ramp + family.edges;
                names[row] = material.name;
                defaults[row] = new Vector2(material.glyphScale, material.density);
                profiles[row * 2] = new Color(material.glyphScale, material.glyphAspect[0], material.glyphAspect[1], material.density);
                profiles[row * 2 + 1] = new Color(material.cellJitter, 0, material.family, material.pattern);
                symbols[row * 32] = new Color32((byte)material.glyphs.Length, (byte)material.family, 0, 0);
                for (int i = 0; i < Math.Max(material.glyphs.Length, oldAlphabet.Length); i++)
                {
                    byte glyph = i < material.glyphs.Length ? Code(material.glyphs[i]) : (byte)32;
                    byte legacy = i < oldAlphabet.Length ? Code(oldAlphabet[i]) : (byte)32;
                    byte weight = i < 12 ? tones[row * 12 + i] : (byte)0;
                    symbols[row * 32 + i + 1] = new Color32(glyph, (byte)material.family, legacy, weight);
                }
            }

            var asset = ScriptableObject.CreateInstance<TrollCatalog>();
            asset.MaterialNames = names;
            asset.Defaults = defaults;
            var bounds = atlas.bounds;
            asset.AtlasBounds = new Vector4(bounds[0], bounds[1], bounds[2], bounds[3]);
            asset.AtlasLayout = new Vector4(atlas.tile, atlas.columns, 1f / atlas.width, 1f / atlas.height);
            asset.AtlasRange = atlas.range;
            asset.Atlas = Texture("Shared MSDF", atlas.width, atlas.height, TextureFormat.RGB24, FilterMode.Bilinear);
            asset.Atlas.LoadRawTextureData(rgb);
            asset.Glyphs = Texture("Glyph alphabets", 32, TrollCatalog.Count, TextureFormat.RGBA32, FilterMode.Point);
            asset.Glyphs.SetPixels32(symbols);
            asset.Profiles = Texture("Material profiles", 2, TrollCatalog.Count, TextureFormat.RGBAFloat, FilterMode.Point);
            asset.Profiles.SetPixels(profiles);
            asset.TypeCases = Texture("Engraved stroke variants", 96, 32, TextureFormat.RGBA32, FilterMode.Point);
            asset.TypeCases.LoadRawTextureData(cases);
            Texture2D[] textures = { asset.Atlas, asset.Glyphs, asset.Profiles, asset.TypeCases };
            foreach (var texture in textures) texture.Apply(false, true);
            AssetDatabase.CreateAsset(asset, assetPath);
            foreach (var texture in textures) AssetDatabase.AddObjectToAsset(texture, asset);
            AssetDatabase.SaveAssets();
            return asset;
        }

        static EngravedLookup LoadEngraving(Registry registry)
        {
            var lookup = AssetDatabase.LoadAssetAtPath<TextAsset>(
                "Packages/online.mominc.trollos.visual-suite/Editor/Generated/SymbolsTypeCases.json");
            var data = lookup ? JsonUtility.FromJson<EngravedLookup>(lookup.text) : null;
            var source = new StringBuilder(registry.atlas);
            foreach (var row in registry.materials) source.Append('\n').Append(row?.glyphs);
            using var sha = SHA256.Create();
            string digest = BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(source.ToString()))).Replace("-", "").ToLowerInvariant();
            if (data?.source != digest)
                throw new InvalidDataException("Regenerate the Unity engraving table with Editor/Generated/generate-type-cases.mjs for this shared catalog.");
            return data;
        }

        static byte Code(char value) => (byte)(value >= 32 && value < 127 ? value : '?');
        static Texture2D Texture(string name, int width, int height, TextureFormat format, FilterMode filter) =>
            new(width, height, format, false, true) { name = name, filterMode = filter, wrapMode = TextureWrapMode.Clamp };
    }
}
