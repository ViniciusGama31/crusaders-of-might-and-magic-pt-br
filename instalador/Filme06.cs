using System;
using System.IO;
using System.IO.Compression;
using System.Runtime.InteropServices;
using System.Threading;
using System.Reflection;

// BIKf, 640 x 480, 15 fps. Only the specific GOG movie and library are accepted.
internal sealed class Filme06
{
    public const string Filme = "Media/Movies/CMMIntro.bik", Lib = "Media/Movies/binkw32.dll";
    public const string VideoSHA = "d619cfd927a3021d3112eea6cc1df1a33d0b1f9d7563f5b73408ef2f165cc5bc";
    public const string LibSHA = "3f752bb18969fd0e8f606376b55e83e6528e77ba3b7ce182d9b350c3ac23afce";
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr LoadLibraryEx(string name, IntPtr file, uint flags);
    [DllImport("kernel32.dll")]
    static extern bool FreeLibrary(IntPtr lib);
    [DllImport("binkw32.dll", EntryPoint = "_BinkOpen@8", ExactSpelling = true)]
    static extern IntPtr Open(string name, int flags);
    [DllImport("binkw32.dll", EntryPoint = "_BinkClose@4", ExactSpelling = true)]
    static extern void Close(IntPtr p);
    [DllImport("binkw32.dll", EntryPoint = "_BinkDoFrame@4", ExactSpelling = true)]
    static extern int Decode(IntPtr p);
    [DllImport("binkw32.dll", EntryPoint = "_BinkWait@4", ExactSpelling = true)]
    static extern int Wait(IntPtr p);
    [DllImport("binkw32.dll", EntryPoint = "_BinkNextFrame@4", ExactSpelling = true)]
    static extern void Next(IntPtr p);
    [DllImport("binkw32.dll", EntryPoint = "_BinkCopyToBuffer@28", ExactSpelling = true)]
    static extern int Copy(IntPtr p, IntPtr dest, int pitch, int height, int x, int y, int flags);
    const int N = 2100;
    readonly byte[] y = new byte[307200], u = new byte[76800], v = new byte[76800], codes = new byte[256];
    readonly short[] rgb = new short[307200];
    readonly int[] cy = new int[65536], cu = new int[65536], cv = new int[65536];
    readonly byte[][] labels = new byte[N][];
    readonly byte[] packed = new byte[312000];
    public Filme06()
    {
        for (int i = 0; i < 65536; i++)
        {
            int r = ((i >> 11) * 255 + 15) / 31, g = (((i >> 5) & 63) * 255 + 31) / 63, b = ((i & 31) * 255 + 15) / 31;
            cy[i] = 16 + ((66 * r + 129 * g + 25 * b + 128) >> 8);
            cu[i] = -38 * r - 74 * g + 112 * b;
            cv[i] = 112 * r - 94 * g - 18 * b;
        }

        for (int i = 0; i < 256; i++)
        {
            int val = i >= 128 ? i - 128 : 256 - Math.Max(1, i);
            codes[i] = (byte)((val >> 4) | ((val & 15) << 4));
        }

        using (var raw = Assembly.GetExecutingAssembly().GetManifestResourceStream("Legendas"))
        using (var input = new BinaryReader(new DeflateStream(raw, CompressionMode.Decompress)))
        {
            for (int j = 0; j < 31; j++)
            {
                int a = input.ReadInt32(), b = input.ReadInt32();
                var mask = input.ReadBytes(640 * 96 * 2 + 320 * 48);
                if (a < 0 || a >= b || b > N || mask.Length != 138240)
                    throw new InvalidDataException("Legenda incompleta");
                for (int i = a; i < b; i++)
                {
                    if (labels[i] != null)
                        throw new InvalidDataException();
                    labels[i] = mask;
                }
            }
        }
    }

    void ConvertFrame(byte[] mask)
    {
        int j = 0;
        for (int row = 0; row < 480; row += 2)
        {
            for (int i = row * 640; i < (row + 1) * 640; i += 2)
            {
                int a = (ushort)rgb[i], b = (ushort)rgb[i + 1], c = (ushort)rgb[i + 640], d = (ushort)rgb[i + 641];
                y[i] = (byte)cy[a];
                y[i + 1] = (byte)cy[b];
                y[i + 640] = (byte)cy[c];
                y[i + 641] = (byte)cy[d];
                u[j] = (byte)(128 + ((cu[a] + cu[b] + cu[c] + cu[d] + 512) >> 10));
                v[j++] = (byte)(128 + ((cv[a] + cv[b] + cv[c] + cv[d] + 512) >> 10));
            }
        }

        if (mask == null)
            return;
        for (int i = 0; i < 61440; i++)
        {
            int alpha = mask[61440 + i], p = 245760 + i;
            if (alpha != 0)
                y[p] = (byte)((y[p] * (255 - alpha) + mask[i] * alpha + 127) / 255);
        }

        for (int i = 0; i < 15360; i++)
        {
            int alpha = mask[122880 + i], p = 61440 + i;
            if (alpha == 0)
                continue;
            u[p] = (byte)((u[p] * (255 - alpha) + 128 * alpha + 127) / 255);
            v[p] = (byte)((v[p] * (255 - alpha) + 128 * alpha + 127) / 255);
        }
    }

    void Field(ref int bit, int value, int bits)
    {
        int pos = bit >> 3, word = value << (bit & 7);
        packed[pos] |= (byte)word;
        packed[pos + 1] |= (byte)(word >> 8);
        packed[pos + 2] |= (byte)(word >> 16);
        bit += bits;
    }

    void Plane(BinaryWriter output, byte[] plane, int width)
    {
        int bw = width / 8, bit = 92;
        Array.Clear(packed, 0, plane.Length + 512);
        for (int row = 0; row < plane.Length; row += 8 * width)
        {
            Field(ref bit, bw | 1024 | (9 << 11), 15);
            if (row == 0)
                bit += 10;
            Field(ref bit, bw * 64, width == 640 ? 14 : 13);
            int s = bit & 7, at = bit >> 3, carry = packed[at];
            for (int x = 0; x < width; x += 8)
            {
                for (int k = row + x; k < row + x + 8 * width; k += width)
                {
                    for (int n = k; n < k + 8; n++)
                    {
                        int value = (codes[plane[n]] << s) | carry;
                        packed[at++] = (byte)value;
                        carry = value >> 8;
                    }
                }
            }

            packed[at] = (byte)carry;
            bit += width * 64;
            if (row == 0)
                bit += width == 640 ? 64 : 62;
        }

        output.Write(packed, 0, ((bit + 31) / 32) * 4);
    }

    public void Render(string src, string file, Action<int> progress)
    {
        string lib = Path.Combine(src, Lib), original = Path.Combine(src, Filme);
        if (Instalador.Hash(lib) != LibSHA || Instalador.Hash(original) != VideoSHA)
            throw new InvalidDataException("Bink incompatível");
        byte[] video = File.ReadAllBytes(original);
        IntPtr module = LoadLibraryEx(lib, IntPtr.Zero, 0x800);
        if (module == IntPtr.Zero)
            throw new IOException("Falha ao abrir o decodificador da GOG.");
        try
        {
            IntPtr p = Open(original, 0);
            if (p == IntPtr.Zero)
                throw new IOException("O decodificador não abriu a introdução. Verifique o caminho do jogo.");
            try
            {
                if (Marshal.ReadInt32(p) != 640 || Marshal.ReadInt32(p, 4) != 480 || Marshal.ReadInt32(p, 16) != N || Marshal.ReadInt32(p, 28) != 15 || Marshal.ReadInt32(p, 32) != 1)
                    throw new InvalidDataException("Formato inesperado.");
                var pinned = GCHandle.Alloc(rgb, GCHandleType.Pinned);
                try
                {
                    using (var stream = new FileStream(file, FileMode.CreateNew, FileAccess.Write, FileShare.None, 524288))
                    using (var dst = new BinaryWriter(stream))
                    {
                        int[] index = new int[N + 1];
                        dst.Write(video, 0, 56);
                        dst.Write(new byte[(N + 1) * 4]);
                        int peak = 0;
                        for (int i = 0; i < N; i++)
                        {
                            if (i % 10 == 0)
                                progress(i);
                            // O decodificador do jogo precisa seguir a cadência original de 15 fps.
                            var espera = System.Diagnostics.Stopwatch.StartNew();
                            while (Wait(p) != 0)
                            {
                                if (espera.Elapsed.TotalSeconds > 15)
                                    throw new IOException("O decodificador parou de responder. Tente instalar sem legendar a abertura.");
                                Thread.Sleep(1);
                            }
                            Decode(p);
                            Copy(p, pinned.AddrOfPinnedObject(), 1280, 480, 0, 0, 3);
                            ConvertFrame(labels[i]);
                            int start = (int)stream.Position, offset = BitConverter.ToInt32(video, 56 + i * 4);
                            index[i] = start | (offset & 1);
                            offset &= ~1;
                            int bytes = 4 + BitConverter.ToInt32(video, offset);
                            dst.Write(video, offset, bytes);
                            Plane(dst, y, 640);
                            Plane(dst, u, 320);
                            Plane(dst, v, 320);
                            peak = Math.Max(peak, (int)stream.Position - start);
                            if (i + 1 < N)
                                Next(p);
                        }

                        index[N] = (int)stream.Position;
                        if (index[N] != 971493060 || peak != 470528)
                            throw new InvalidDataException("Tamanho inesperado na abertura.");
                        stream.Position = 4;
                        dst.Write(index[N] - 8);
                        dst.Write(N);
                        dst.Write(peak);
                        dst.Write(N);
                        stream.Position = 56;
                        foreach (int value in index)
                            dst.Write(value);
                    }
                }
                finally
                {
                    pinned.Free();
                }
            }
            finally
            {
                Close(p);
            }
        }
        finally
        {
            FreeLibrary(module);
        }

        progress(N);
    }
}
