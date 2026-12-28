using System;
using System.IO;
using System.Drawing;
using System.Windows.Forms;
using System.Threading;
using System.Threading.Tasks;

sealed class Janela : Form
{
    readonly TextBox source = new TextBox(), dest = new TextBox(), profile = new TextBox();
    readonly CheckBox movie = new CheckBox(), import = new CheckBox();
    readonly ProgressBar bar = new ProgressBar();
    readonly Label status = new Label();
    readonly Button action = new Button(), cancel = new Button();
    readonly Color gold = Color.FromArgb(238, 201, 133), paper = Color.FromArgb(240, 235, 216);
    readonly Panel options = new Panel();
    Button profileBtn;
    CancellationTokenSource running;
    bool done;
    Label Caption(Control root, string text, int x, int y, int w, int h, float size, Color color)
    {
        var c = new Label
        {
            Text = text,
            ForeColor = color,
            Font = new Font("Segoe UI", size)
        };
        c.SetBounds(x, y, w, h);
        root.Controls.Add(c);
        return c;
    }

    Button Btn(Control root, string text, int x, int y, int w, int h)
    {
        var b = new Button
        {
            Text = text,
            ForeColor = paper,
            BackColor = Color.FromArgb(52, 62, 57),
            FlatStyle = FlatStyle.Flat
        };
        b.FlatAppearance.BorderColor = Color.FromArgb(109, 112, 94);
        b.SetBounds(x, y, w, h);
        root.Controls.Add(b);
        return b;
    }

    Button Field(TextBox box, int y, bool newPath)
    {
        box.SetBounds(2, y, 477, 32);
        box.BackColor = Color.FromArgb(243, 239, 223);
        box.ForeColor = Color.FromArgb(25, 40, 36);
        options.Controls.Add(box);
        var b = Btn(options, "Procurar…", 490, y - 2, 100, 31);
        b.Click += delegate
        {
            using (var dialog = new FolderBrowserDialog())
            {
                dialog.Description = newPath ? "Selecione onde criar a pasta CMM-PTBR-0.6.1." : "Selecione a pasta do jogo.";
                dialog.ShowNewFolderButton = false;
                if (dialog.ShowDialog(this) == DialogResult.OK)
                    box.Text = newPath ? Path.Combine(dialog.SelectedPath, "CMM-PTBR-0.6.1") : dialog.SelectedPath;
            }
        };
        return b;
    }

    public Janela()
    {
        Text = "Crusaders of Might and Magic   •   PT-BR 0.6.1";
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        AutoScaleDimensions = new SizeF(96, 96);
        AutoScaleMode = AutoScaleMode.Dpi;
        MaximizeBox = false;
        ClientSize = new Size(660, 615);
        BackColor = Color.FromArgb(26, 35, 32);
        ForeColor = paper;
        Font = new Font("Segoe UI", 10);
        Caption(this, "EDIÇÃO GOG      /      TRADUÇÃO PT-BR      /      0.6.1", 32, 22, 596, 23, 9, gold);
        Caption(this, "Crusaders of Might and Magic", 30, 49, 600, 49, 22, paper).Font = new Font("Palatino Linotype", 22, FontStyle.Bold);
        Caption(this, "Os arquivos originais e as versões anteriores permanecerão intactos.", 33, 103, 610, 28, 10, paper);
        var line = new Panel
        {
            BackColor = Color.FromArgb(146, 120, 75)
        };
        line.SetBounds(34, 140, 590, 1);
        Controls.Add(line);
        options.SetBounds(32, 156, 600, 302);
        Controls.Add(options);
        Caption(options, "Jogo original em inglês", 0, 0, 550, 27, 10, gold);
        Field(source, 28, false);
        Caption(options, "Nova pasta da tradução", 0, 70, 550, 27, 10, gold);
        Field(dest, 98, true);
        string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        dest.Text = Path.Combine(home, "CMM-PTBR-0.6.1");
        foreach (var drive in DriveInfo.GetDrives())
        {
            if (drive.DriveType != DriveType.Fixed || !drive.IsReady)
                continue;
            foreach (var folder in new[]
            {
                @"Jogos\GOG Games",
                @"GOG Games",
                @"Program Files (x86)\GOG Galaxy\Games"
            })
            {
                var s = Path.Combine(drive.Name, folder, "Crusaders of Might and Magic");
                if (File.Exists(Path.Combine(s, "crusaders.exe")))
                    source.Text = s;
            }
        }

        import.Text = "Importar salvamentos e configurações de outra cópia";
        import.SetBounds(2, 142, 570, 26);
        options.Controls.Add(import);
        profileBtn = Field(profile, 175, false);
        var old = Path.Combine(home, "CMM-PTBR-06");
        if (Directory.Exists(Path.Combine(old, "Gamers")))
            profile.Text = old;
        profile.Enabled = profileBtn.Enabled = false;
        import.CheckedChanged += delegate
        {
            profile.Enabled = profileBtn.Enabled = import.Checked;
        };
        movie.Text = "Incluir a abertura legendada em português";
        movie.Checked = true;
        movie.SetBounds(2, 219, 570, 26);
        options.Controls.Add(movie);
        Caption(options, "A abertura leva cerca de 3 minutos para ser gerada. Reserve 2,3 GB livres.", 1, 249, 588, 44, 9, paper);
        status.SetBounds(33, 451, 592, 52);
        status.Text = "Escolha a pasta do jogo e um destino novo para começar.";
        status.ForeColor = gold;
        Controls.Add(status);
        bar.SetBounds(34, 507, 590, 10);
        Controls.Add(bar);
        cancel.Text = "Fechar";
        cancel.SetBounds(319, 545, 116, 43);
        cancel.FlatStyle = FlatStyle.Flat;
        Controls.Add(cancel);
        action.Text = "Instalar tradução";
        action.SetBounds(451, 545, 173, 43);
        action.FlatStyle = FlatStyle.Flat;
        action.BackColor = gold;
        action.ForeColor = BackColor;
        action.Font = new Font(Font, FontStyle.Bold);
        Controls.Add(action);
        cancel.Click += delegate
        {
            if (running == null)
                Close();
            else
                running.Cancel();
        };
        action.Click += delegate
        {
            if (done)
                Close();
            else
                Install();
        };
        FormClosing += delegate (object o, FormClosingEventArgs e)
        {
            if (running != null)
            {
                running.Cancel();
                e.Cancel = true;
            }
        };
    }

    async void Install()
    {
        if (import.Checked && String.IsNullOrWhiteSpace(profile.Text))
        {
            status.Text = "Informe a pasta da cópia com os salvamentos.";
            return;
        }

        string src = source.Text.Trim().Trim('"'), dst = dest.Text.Trim().Trim('"'), prev = import.Checked ? profile.Text.Trim().Trim('"') : null;
        bool video = movie.Checked;
        running = new CancellationTokenSource();
        options.Enabled = action.Enabled = false;
        cancel.Text = "Cancelar";
        bar.Value = 0;
        var progress = new Progress<Tuple<int, string>>(v =>
        {
            if (running != null)
            {
                bar.Value = v.Item1;
                status.Text = v.Item2;
            }
        });
        try
        {
            await Task.Run(() => Instalador.Run(src, dst, video, prev, false, (n, s) => ((IProgress<Tuple<int, string>>)progress).Report(Tuple.Create(n, s)), running.Token));
            done = true;
            bar.Value = 100;
            cancel.Visible = false;
            action.Text = "Concluir";
            status.Text = "Tradução instalada. Para jogar, abra " + Path.Combine(dst, "Jogar_PTBR.exe");
        }
        catch (OperationCanceledException)
        {
            status.Text = "Instalação cancelada. A origem foi preservada.";
        }
        catch (Exception ex)
        {
            status.Text = ex.Message;
            MessageBox.Show(this, ex.Message, "Não foi possível instalar", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
        finally
        {
            running.Dispose();
            running = null;
            options.Enabled = !done;
            action.Enabled = true;
            cancel.Text = "Fechar";
        }
    }
}
