using System;
using System.IO;
using System.Collections.Generic;
using System.Reflection;
using System.Security.Cryptography;
using System.IO.Compression;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal sealed class Instalador
{
    const string Texturas = "Textures/textures.zip";
    public static string Hash(string path)
    {
        using (var fs = File.OpenRead(path))
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(fs)).Replace("-", "").ToLowerInvariant();
    }

    static string HashData(byte[] bytes)
    {
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
    }

    static string Str(BinaryReader r)
    {
        int size = r.ReadInt32();
        if (size < 1 || size > 1024)
            throw new InvalidDataException();
        return Encoding.UTF8.GetString(r.ReadBytes(size));
    }

    static byte[] Change(BinaryReader r, byte[] before)
    {
        string expected = Str(r);
        int count = r.ReadInt32();
        if (count <= 0 || count > 16000000)
            throw new InvalidDataException();
        byte[] updated = r.ReadBytes(count);
        for (int i = 0; i < Math.Min(before.Length, updated.Length); i++)
            updated[i] ^= before[i];
        if (HashData(updated) != expected)
            throw new InvalidDataException("Falha ao reconstruir recurso.");
        return updated;
    }

    static byte[] Read(ZipArchiveEntry e)
    {
        using (var f = e.Open())
        using (var ms = new MemoryStream())
        {
            f.CopyTo(ms);
            return ms.ToArray();
        }
    }

    static void PatchTextures(string path, BinaryReader r)
    {
        int total = r.ReadInt32();
        if (total != 37)
            throw new InvalidDataException("Total de texturas inválido.");
        var edited = new Dictionary<string, string>();
        using (var z = ZipFile.Open(path, ZipArchiveMode.Update))
        {
            if (z.Entries.Count != 2045)
                throw new InvalidDataException("Arquivo de texturas incompatível.");
            for (int i = 0; i < total; i++)
            {
                string k = Str(r);
                var e = z.GetEntry(k);
                var bytes = Change(r, Read(e));
                using (var f = e.Open())
                {
                    f.SetLength(0);
                    f.Write(bytes, 0, bytes.Length);
                }

                edited.Add(k, HashData(bytes));
            }
        }

        using (var z = ZipFile.OpenRead(path))
        {
            foreach (var e in edited)
                if (HashData(Read(z.GetEntry(e.Key))) != e.Value)
                    throw new InvalidDataException("Erro na textura " + e.Key);
        }
    }

    static void NoLinks(string path)
    {
        DirectoryInfo info = new DirectoryInfo(path);
        while (info != null)
        {
            if (info.Exists && (info.Attributes & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Use uma pasta local sem links ou junções.");
            info = info.Parent;
        }
    }

    static string Clean(string path)
    {
        if (String.IsNullOrWhiteSpace(path) || path.Length < 4 || path[1] != ':' || (path[2] != '\\' && path[2] != '/'))
            throw new IOException("Escolha um caminho absoluto, como C:\\Jogos\\CMM.");
        string value = Path.GetFullPath(path).TrimEnd('\\', '/');
        if (value.Length < 4 || value.StartsWith(@"\\") || value[1] != ':' || value[2] != '\\')
            throw new IOException("Use uma pasta local.");
        return value;
    }

    static bool Under(string path, string basePath)
    {
        return (path + "\\").StartsWith(basePath + "\\", StringComparison.OrdinalIgnoreCase);
    }

    static string LocalFile(string root, string name)
    {
        string file = Path.GetFullPath(Path.Combine(root, name));
        if (!Under(file, root) || !File.Exists(file))
            throw new FileNotFoundException("Arquivo ausente: " + name);
        if ((File.GetAttributes(file) & FileAttributes.ReparsePoint) != 0)
            throw new IOException("Link em " + name);
        return file;
    }

    static void Profile(string folder, string stage)
    {
        string old = Path.Combine(folder, "Gamers"), dest = Path.Combine(stage, "Gamers");
        Directory.CreateDirectory(dest);
        if (!Directory.Exists(old))
            return;
        NoLinks(old);
        foreach (var p in Directory.GetFiles(old))
        {
            string ext = Path.GetExtension(p).ToLowerInvariant();
            if (ext == ".cfg" || ext == ".sav")
            {
                string name = Path.GetFileName(p);
                var target = Path.Combine(dest, name);
                File.Copy(LocalFile(old, name), target, false);
                File.SetAttributes(target, FileAttributes.Normal);
            }
        }
    }

    static void PublishFile(string resource, string dst)
    {
        using (Stream data = Assembly.GetExecutingAssembly().GetManifestResourceStream(resource))
        using (var f = new FileStream(dst, FileMode.CreateNew, FileAccess.Write))
        {
            data.CopyTo(f);
        }
    }

    public static void Run(string origem, string destino, bool traduzirVideo, string perfil, bool verificar, Action<int, string> report, CancellationToken token)
    {
        string src = Clean(origem);
        if (!Directory.Exists(src) || !File.Exists(Path.Combine(src, "crusaders.exe")))
            throw new IOException("Escolha a pasta do jogo em inglês da GOG.");
        NoLinks(src);
        string outDir = null, parent = null, stage = null;
        if (!verificar)
        {
            outDir = Clean(destino);
            parent = Path.GetDirectoryName(outDir);
            if (Under(outDir, src) || Under(src, outDir) || Directory.Exists(outDir) || File.Exists(outDir))
                throw new IOException("Escolha uma pasta nova fora da instalação original.");
            if (outDir.Length > 89 || !Directory.Exists(parent))
                throw new IOException("Use até 89 caracteres no destino e selecione uma pasta pai existente.");
            NoLinks(parent);
            if (new DriveInfo(Path.GetPathRoot(outDir)).AvailableFreeSpace < (traduzirVideo ? 2300000000L : 1100000000L))
                throw new IOException(traduzirVideo ? "Reserve 2,3 GB para a versão completa." : "Reserve 1,1 GB para instalar sem legendar a abertura.");
            stage = Path.Combine(parent, "CMM-temp-" + Guid.NewGuid().ToString("N"));
            if (Directory.Exists(stage))
                throw new IOException("Pasta de trabalho ocupada.");
        }

        bool created = false;
        try
        {
            using (var data = Assembly.GetExecutingAssembly().GetManifestResourceStream("Patch"))
            using (var r = new BinaryReader(new DeflateStream(data, CompressionMode.Decompress)))
            {
                int count = r.ReadInt32();
                if (count != 1853)
                    throw new InvalidDataException("Inventário de arquivos inválido.");
                var dirs = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                var list = new Dictionary<string, string>();
                for (int i = 0; i < count; i++)
                {
                    token.ThrowIfCancellationRequested();
                    string key = Str(r), expected = Str(r), file = LocalFile(src, key);
                    if (dirs.Add(Path.GetDirectoryName(file)))
                        NoLinks(Path.GetDirectoryName(file));
                    if (i % 40 == 0)
                        report(i * (verificar ? 100 : 12) / count, "Conferindo a edição GOG em inglês…");
                    if (Hash(file) != expected)
                        throw new InvalidDataException("Versão incompatível de " + key + ". Use os arquivos originais em inglês.");
                    list.Add(key, expected);
                }

                if (verificar)
                {
                    report(100, "Instalação compatível.");
                    return;
                }

                Directory.CreateDirectory(stage);
                created = true;
                int index = 0;
                foreach (var entry in list)
                {
                    token.ThrowIfCancellationRequested();
                    string key = entry.Key, dest = Path.Combine(stage, key);
                    if (index++ % 40 == 0)
                        report(12 + index * 12 / count, "Criando uma cópia independente…");
                    Directory.CreateDirectory(Path.GetDirectoryName(dest));
                    if (traduzirVideo && key == Filme06.Filme)
                        continue;
                    File.Copy(LocalFile(src, key), dest);
                    File.SetAttributes(dest, FileAttributes.Normal);
                    if (Hash(dest) != entry.Value)
                        throw new IOException("Erro de cópia em " + key);
                }

                foreach (var doc in new[]
                {
                    "EULA.txt",
                    "Readme.txt"
                })
                {
                    if (File.Exists(Path.Combine(src, doc)))
                    {
                        var target = Path.Combine(stage, doc);
                        File.Copy(LocalFile(src, doc), target);
                        File.SetAttributes(target, FileAttributes.Normal);
                    }
                }

                string profile = String.IsNullOrWhiteSpace(perfil) ? src : Clean(perfil);
                NoLinks(profile);
                if (!String.IsNullOrWhiteSpace(perfil) && !Directory.Exists(Path.Combine(profile, "Gamers")))
                    throw new IOException("Selecione a pasta da cópia que contém a subpasta Gamers.");
                Profile(profile, stage);
                string cfg = File.Exists(Path.Combine(profile, "gfxdll.cfg")) ? profile : src;
                if (File.Exists(Path.Combine(cfg, "gfxdll.cfg")))
                {
                    string target = Path.Combine(stage, "gfxdll.cfg");
                    File.Copy(LocalFile(cfg, "gfxdll.cfg"), target);
                    File.SetAttributes(target, FileAttributes.Normal);
                }
                int num = r.ReadInt32();
                if (num != 7)
                    throw new InvalidDataException();
                report(25, "Aplicando os textos e os nomes dos itens…");
                for (int i = 0; i < num; i++)
                {
                    string key = Str(r), path = LocalFile(stage, key);
                    byte[] result = Change(r, File.ReadAllBytes(path));
                    File.SetAttributes(path, FileAttributes.Normal);
                    File.WriteAllBytes(path, result);
                    if (Hash(path) != HashData(result))
                        throw new IOException("Erro em " + key);
                }

                report(27, "Aplicando os mapas, os menus e as fontes…");
                string textures = LocalFile(stage, Texturas);
                File.SetAttributes(textures, FileAttributes.Normal);
                PatchTextures(textures, r);
            }

            token.ThrowIfCancellationRequested();
            if (traduzirVideo)
            {
                report(30, "Preparando a abertura legendada…");
                new Filme06().Render(src, Path.Combine(stage, Filme06.Filme), delegate (int frame)
                {
                    token.ThrowIfCancellationRequested();
                    report(30 + frame * 68 / 2100, "Legendando a abertura   •   " + frame + " de 2.100 quadros");
                });
            }

            token.ThrowIfCancellationRequested();
            report(99, "Conferindo o iniciador…");
            File.Copy(Path.Combine(stage, "crusaders.exe"), Path.Combine(stage, "cmm_ptbr06.exe"));
            PublishFile("Iniciar", Path.Combine(stage, "Jogar_PTBR.exe"));
            if (!File.Exists(Path.Combine(stage, "Jogar_PTBR.exe")))
                throw new IOException("Iniciador indisponível.");
            Directory.Move(stage, outDir);
            created = false;
            report(100, "Tudo pronto. Abra Jogar_PTBR.exe na nova pasta.");
        }
        finally
        {
            if (created && Directory.Exists(stage) && Path.GetDirectoryName(stage) == parent && Path.GetFileName(stage).StartsWith("CMM-temp-"))
            {
                NoLinks(stage);
                Directory.Delete(stage, true);
            }
        }
    }

    [STAThread]
    static int Main(string[] args)
    {
        if (args.Length == 0)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new Janela());
            return 0;
        }

        try
        {
            bool verificar = args[0] == "--verificar";
            if (verificar ? (args.Length < 2 || args.Length > 3) : (args[0] != "--instalar" || args.Length < 3))
                return 64;
            string perfil = null;
            bool video = true;
            for (int n = 3; n < args.Length; n++)
            {
                if (args[n] == "--sem-video")
                    video = false;
                else if (args[n] == "--perfil" && n + 1 < args.Length)
                    perfil = args[++n];
                else
                    return 64;
            }

            int last = -1;
            Run(args[1], verificar ? null : args[2], video, perfil, verificar, delegate (int pct, string status)
            {
                if (pct / 5 != last || pct == 100)
                {
                    Console.WriteLine(pct + "% " + status);
                    last = pct / 5;
                }
            }, CancellationToken.None);
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine(ex.ToString());
            return 1;
        }
    }
}
