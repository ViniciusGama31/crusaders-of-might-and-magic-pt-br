using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Collections.Generic;

public class Rotulos
{
    class Tga
    {
        public int w, h, n;
        public byte[] raw;
        public Tga(string f)
        {
            raw = File.ReadAllBytes(f);
            w = BitConverter.ToUInt16(raw, 12);
            h = BitConverter.ToUInt16(raw, 14);
            n = raw[16] / 8;
            if (raw[0] != 0 || raw[1] != 0 || raw[2] != 2 || (raw[17] & 0x30) != 0 || (n != 3 && n != 4) || raw.Length < 18 + w * h * n)
                throw new InvalidDataException(f);
        }

        public int Pos(int x, int y)
        {
            return 18 + ((h - y - 1) * w + x) * n;
        }

        public Color Read(int x, int y)
        {
            int k = Pos(x, y);
            return Color.FromArgb(n == 4 ? raw[k + 3] : 255, raw[k + 2], raw[k + 1], raw[k]);
        }

        public void Set(int x, int y, Color c, bool alpha = false)
        {
            int k = Pos(x, y);
            raw[k] = c.B;
            raw[k + 1] = c.G;
            raw[k + 2] = c.R;
            if (alpha && n == 4)
                raw[k + 3] = c.A;
        }

        public void Save(string dir, string name)
        {
            using (var file = new FileStream(Path.Combine(dir, name + ".tga"), FileMode.CreateNew))
                file.Write(raw, 0, raw.Length);
            using (var b = new Bitmap(w, h))
            {
                for (int y = 0; y < h; y++)
                    for (int x = 0; x < w; x++)
                    {
                        Color c = Read(x, y);
                        b.SetPixel(x, y, name.StartsWith("ui-playgame") ? Color.FromArgb(c.R, c.G, c.B) : c);
                    }

                b.Save(Path.Combine(dir, name + ".png"), ImageFormat.Png);
            }
        }
    }

    Bitmap atlas;
    Dictionary<string, Tga> images = new Dictionary<string, Tga>();
    string root;
    Tga Load(string name)
    {
        if (!images.ContainsKey(name))
            images.Add(name, new Tga(Path.Combine(root, name + ".tga")));
        return images[name];
    }

    static Color Blend(Color a, Color b, double t)
    {
        t = Math.Min(1, Math.Max(0, t));
        return Color.FromArgb((int)(a.R + (b.R - a.R) * t), (int)(a.G + (b.G - a.G) * t), (int)(a.B + (b.B - a.B) * t));
    }

    // Rasterize each localized label at high resolution before fitting its allocated slot.
    static Bitmap Type(string title, int width, int height, int style, int state)
    {
        int z = 5;
        using (var b = new Bitmap(width * z, height * z))
        using (var g = Graphics.FromImage(b))
        using (var path = new GraphicsPath())
        using (var family = new FontFamily("Palatino Linotype"))
        {
            g.SmoothingMode = SmoothingMode.AntiAlias;
            path.AddString(title, family, (int)FontStyle.Bold, 110, new Point(0, 0), StringFormat.GenericTypographic);
            RectangleF rect = path.GetBounds();
            float high = (height - 4) * z;
            float sx = Math.Min((width - 5) * z / rect.Width, high / rect.Height * 1.14f);
            float sy = high / rect.Height;
            using (var m = new Matrix(sx, 0, 0, sy, (width * z - rect.Width * sx) / 2 - rect.X * sx, 2 * z - rect.Y * sy))
                path.Transform(m);
            Color light = Color.FromArgb(255, 245, 192), dark = Color.FromArgb(213, 145, 70), stroke = Color.FromArgb(56, 21, 10);
            if (style == 0)
            {
                light = Color.FromArgb(255, 221, 175);
                dark = Color.FromArgb(206, 140, 101);
                stroke = Color.FromArgb(37, 12, 6);
            }

            if (style == 1)
            {
                light = Color.FromArgb(255, 255, 214);
                dark = Color.FromArgb(247, 208, 122);
            }

            if (style == 4)
            {
                light = Color.White;
                dark = Color.FromArgb(182, 177, 180);
                stroke = Color.FromArgb(37, 27, 32);
            }

            if (state == 1)
            {
                light = Color.White;
                dark = Color.FromArgb(254, 237, 160);
            }

            if (state == 2)
            {
                light = Color.FromArgb(231, 255, 253);
                dark = Color.FromArgb(95, 211, 240);
            }

            using (var pen = new Pen(Color.FromArgb(180, 14, 6, 2), 2.3f * z))
            {
                pen.LineJoin = LineJoin.Round;
                g.TranslateTransform(0.7f * z, 1 * z);
                g.DrawPath(pen, path);
                g.ResetTransform();
                pen.Width = 1.6f * z;
                pen.Color = stroke;
                g.DrawPath(pen, path);
            }

            using (var brush = new LinearGradientBrush(new Point(0, z), new Point(0, (height - 1) * z), light, dark))
                g.FillPath(brush, path);
            var result = new Bitmap(width, height);
            using (var target = Graphics.FromImage(result))
            {
                target.InterpolationMode = InterpolationMode.HighQualityBicubic;
                target.PixelOffsetMode = PixelOffsetMode.HighQuality;
                target.DrawImage(b, 0, 0, width, height);
            }

            return result;
        }
    }

    void Label(string name, string title, int x, int y, int w, int h, int tw, int th, int style, int state = 0)
    {
        Tga t = Load(name);
        using (var text = Type(title, tw, th, style, state))
        {
            for (int j = 0; j < h; j++)
                for (int i = 0; i < w; i++)
                {
                    int xx = x + i, yy = y + j;
                    Tga dest = t;
                    if (name == "mmenuA" && yy >= 256)
                    {
                        dest = Load("mmenuC");
                        yy -= 256;
                    }

                    Color prev = dest.Read(xx, yy);
                    int tx = i - (w - tw) / 2, ty = j - (h - th) / 2;
                    Color glyph = tx >= 0 && tx < tw && ty >= 0 && ty < th ? text.GetPixel(tx, ty) : Color.Transparent;
                    if (style == 4)
                    {
                        // The heading and rule are the only text stored in the alpha channel.
                        if (glyph.A == 0 && (yy < 125 || yy > 144 || xx > 114))
                            continue;
                        dest.Set(xx, yy, glyph.A == 0 ? Color.FromArgb(0, 0, 0, 0) : glyph, true);
                        continue;
                    }

                    if (t.n == 4 && prev.A < 160 && !name.StartsWith("ui-playgame"))
                        continue;
                    if (prev.R > 238 && prev.B > 238 && prev.G < 24)
                        continue;
                    double u = (i + .5) / w, v = (j + .5) / h;
                    int mat = style;
                    int mx = (int)(atlas.Width * ((mat % 2) * .5 + .015 + .47 * u));
                    int my = (int)(atlas.Height * ((mat / 2) * .5 + .015 + .47 * v));
                    Color fill = atlas.GetPixel(mx, my);
                    double blend = Math.Min(Math.Min(i + 1, w - i) / 3.0, Math.Min(j + 1, h - j) / 3.0);
                    if (style == 0)
                        fill = Blend(fill, Color.FromArgb(146, 119, 103), .37);
                    if (style == 1)
                        fill = Blend(fill, Color.FromArgb(215, 180, 107), .35);
                    if (style == 0 || style == 1)
                    {
                        double border = Math.Min(Math.Min(i + 1, w - i) / 5.0, Math.Min(j + 1, h - j) / (h * .26));
                        blend = Math.Min(1, border);
                        blend = blend * blend * (3 - 2 * blend);
                    }

                    if (style >= 2)
                    {
                        blend = Math.Min(Math.Min(i + 1, w - i) / 12.0, Math.Min(j + 1, h - j) / 16.0);
                        if (style == 3)
                            blend *= Math.Min(1.0, Math.Max(0, 1.9 - 3.6 * ((u - .5) * (u - .5) + (v - .5) * (v - .5))));
                        if (state == 1)
                            fill = Blend(fill, Color.FromArgb(247, 196, 100), .36);
                        if (state == 2)
                            fill = Blend(fill, Color.FromArgb(35, 76, 159), .50);
                    }

                    if (style == 1 && state == 1)
                        fill = Blend(fill, Color.FromArgb(255, 226, 132), .25);
                    Color bg = Blend(prev, fill, blend);
                    dest.Set(xx, yy, Blend(bg, glyph, glyph.A / 255.0));
                }
        }
    }

    // Labels spanning two tiles are drawn once, then split at x=256.
    void MapLabel(Bitmap paper, string tile, string right, int x, int y, int w, int h, string caption)
    {
        int s = 6;
        using (var ink = new Bitmap(w * s, h * s))
        using (var g = Graphics.FromImage(ink))
        using (var family = new FontFamily("Palatino Linotype"))
        using (var brush = new SolidBrush(Color.FromArgb(37, 29, 19)))
        {
            string[] lines = caption.Split('|');
            g.SmoothingMode = SmoothingMode.AntiAlias;
            for (int i = 0; i < lines.Length; i++)
            {
                using (var path = new GraphicsPath())
                {
                    path.AddString(lines[i], family, (int)(FontStyle.Bold | FontStyle.Italic), 100, new Point(0, 0), StringFormat.GenericTypographic);
                    RectangleF bounds = path.GetBounds();
                    float rowHeight = (h - 2) * s / (float)lines.Length;
                    float sy = Math.Min(11 * s, rowHeight - s * 1.4f) / bounds.Height;
                    float sx = Math.Min((w - 3.5f) * s / bounds.Width, sy * 1.27f);
                    using (var mat = new Matrix(sx, 0, 0, sy, (w * s - bounds.Width * sx) / 2 - bounds.X * sx, s + i * rowHeight + (rowHeight - bounds.Height * sy) / 2 - bounds.Y * sy))
                        path.Transform(mat);
                    g.FillPath(brush, path);
                }
            }

            for (int j = 0; j < h; j++)
                for (int i = 0; i < w; i++)
                {
                    int xx = x + i, yy = y + j;
                    Tga t = Load(xx >= 256 ? right : tile);
                    xx %= 256;
                    Color prev = t.Read(xx, yy);
                    double v = (double)j / h, u = (double)i / w;
                    Color fill = paper.GetPixel((int)(paper.Width * u), (int)(paper.Height * v));
                    double edge = Math.Min(Math.Min(i + 1, w - i), Math.Min(j + 1, h - j));
                    double shadow = (Math.Pow(2 * u - 1, 4) + Math.Pow(2 * v - 1, 4)) * .16;
                    fill = Blend(fill, Color.FromArgb(69, 71, 35), shadow);
                    int cover = 0;
                    for (int a = 0; a < s; a++)
                        for (int b = 0; b < s; b++)
                            cover += ink.GetPixel(i * s + a, j * s + b).A;
                    t.Set(xx, yy, Blend(Blend(prev, fill, edge / 1.65), brush.Color, (double)cover / (255 * s * s)));
                }
        }
    }

    void World(Bitmap p)
    {
        foreach (string variant in new[]
        {
            "map1",
            "map1a"
        })
        {
            MapLabel(p, variant, null, 21, 52, 53, 15, "Cidadela");
            MapLabel(p, variant, null, 35, 236, 58, 15, "Catacumbas");
            MapLabel(p, variant, "map2", 213, 172, 56, 19, "Fortaleza|Ocidental");
        }

        MapLabel(p, "map1a", null, 146, 66, 58, 20, "Nau de guerra|de Necros");
        MapLabel(p, "map2", null, 38, 171, 53, 20, "Fortaleza|Oriental");
        MapLabel(p, "map3", "map4", 215, 98, 57, 16, "Geleiras");
        MapLabel(p, "map4", null, 9, 9, 56, 18, "Mata do|Crepúsculo");
        MapLabel(p, "map4", null, 177, 81, 52, 21, "Minas de|Corantha");
    }

    void Render()
    {
        Label("mmenuA", "DIÁRIO", 125, 114, 111, 40, 99, 26, 0);
        Label("mmenuA", "INVENTÁRIO", 125, 179, 112, 40, 111, 24, 0);
        Label("mmenuA", "MAPA", 126, 242, 111, 38, 99, 23, 0);
        Label("mmenuB", "CARREGAR", 18, 147, 112, 40, 109, 23, 0);
        Label("mmenuB", "SALVAR", 18, 208, 112, 40, 104, 23, 0);
        Label("mmenuC", "ATRIBUTOS", 127, 56, 111, 40, 107, 23, 0);
        Label("mmenuD", "OPÇÕES", 18, 22, 112, 40, 105, 26, 0);
        Label("mmenuD", "SAIR", 18, 86, 112, 40, 96, 25, 0);
        Label("questbook5", "MISSÕES", 24, 119, 94, 28, 91, 21, 4);
        string[] labels =
        {
            "VOLTAR",
            "AVANÇAR",
            "ATIVAS",
            "CONCLUÍDAS",
            "NOTAS"
        };
        int[] bx =
        {
            151,
            152,
            152,
            32,
            32
        }, by =
        {
            169,
            114,
            226,
            28,
            82
        }, bw =
        {
            84,
            82,
            85,
            86,
            85
        };
        for (int i = 0; i < 5; i++)
        {
            int th = i == 3 ? 16 : 18;
            Label(i < 3 ? "questbook5" : "questbook6", labels[i], bx[i], by[i], bw[i], 29, bw[i] - 3, th, 1);
            Label("Questbookb" + (i + 1), labels[i], 12, 12, 86, 29, bw[i] - 3, th, 1, 1);
        }

        string[] names =
        {
            "playgame",
            "options",
            "Quit",
            "cancel",
            "default",
            "delete"
        };
        string[] words =
        {
            "JOGAR",
            "OPÇÕES",
            "SAIR",
            "CANCELAR",
            "PADRÃO",
            "EXCLUIR"
        };
        int[] px =
        {
            50,
            421,
            236
        }, py =
        {
            116,
            116,
            304
        };
        for (int i = 0; i < 6; i++)
            for (int k = 0; k < 3; k++)
            {
                string name = "ui-" + names[i] + "-" + "nrs"[k];
                if (i == 0)
                    Label(name, words[i], 22, 13, 124, 95, 117, 30, 2, k);
                if (i == 1)
                    Label(name, words[i], 3, 29, 162, 70, 146, 32, 2, k);
                if (i == 2)
                    Label(name, words[i], 21, 26, 126, 71, 105, 30, 3, k);
                if (i >= 3)
                    Label(name, words[i], 8, 16, 102, 41, 98, 21, 1, k);
                if (i < 3 && k == 0)
                {
                    Tga menu = Load("ui-bkg-main"), button = Load(name);
                    for (int y = 0; y < 120; y++)
                        for (int x = 0; x < 168; x++)
                            menu.Set(px[i] + x, py[i] + y, button.Read(x, y));
                }
            }
    }

    static void Main(string[] args)
    {
        if (args.Length != 3)
            throw new ArgumentException("Informe a pasta original, o material e o destino.");
        Build(args[0], args[1], args[2]);
    }

    public static void Build(string source, string materials, string target)
    {
        if (Directory.Exists(target))
            throw new IOException("Destination exists");
        using (var bmp = new Bitmap(materials))
        {
            var b = new Rotulos
            {
                root = source,
                atlas = bmp
            };
            b.Render();
            using (var paper = new Bitmap(Path.Combine(Path.GetDirectoryName(materials), "pergaminho.png")))
                b.World(paper);
            Directory.CreateDirectory(target);
            foreach (var item in b.images)
                item.Value.Save(target, item.Key);
            using (var preview = new Bitmap(1024, 768))
            using (var g = Graphics.FromImage(preview))
            {
                g.InterpolationMode = InterpolationMode.NearestNeighbor;
                g.PixelOffsetMode = PixelOffsetMode.Half;
                int index = 0;
                foreach (string name in new[]
                {
                    "map1a",
                    "map2",
                    "map3",
                    "map4"
                })
                {
                    using (var img = new Bitmap(Path.Combine(target, name + ".png")))
                        g.DrawImage(img, (index % 2) * 512, (index / 2) * 512, 512, 512);
                    index++;
                }

                preview.Save(Path.Combine(target, "mapa.png"), ImageFormat.Png);
            }

            Console.WriteLine("TGA: " + b.images.Count);
        }
    }
}
