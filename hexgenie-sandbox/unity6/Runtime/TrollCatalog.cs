using System;
using UnityEngine;

namespace TrollOS.VisualSuite
{
    public sealed class TrollCatalog : ScriptableObject
    {
        public const int Count = 300;
        public Texture2D Atlas;
        public Texture2D Glyphs;
        public Texture2D Profiles;
        public Texture2D TypeCases;
        public Vector4 AtlasBounds;
        public Vector4 AtlasLayout;
        public float AtlasRange = 4f;
        public string[] MaterialNames = Array.Empty<string>();
        public Vector2[] Defaults = Array.Empty<Vector2>();

        public bool Ready => Atlas && Glyphs && Profiles && TypeCases && MaterialNames.Length == Count && Defaults.Length == Count;
    }
}
