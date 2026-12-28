using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

sealed class Iniciar : Form
{
    [DllImport("user32.dll")]
    static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")]
    static extern bool AllowSetForegroundWindow(int pid);
    [DllImport("user32.dll")]
    static extern bool SetForegroundWindow(IntPtr hwnd);
    readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    readonly Button start = new Button();
    readonly Label message = new Label();
    readonly System.Windows.Forms.Timer poll = new System.Windows.Forms.Timer();
    Process game;
    DateTime since;
    bool auto = true;
    int ticks;
    public Iniciar()
    {
        Text = "Crusaders of Might and Magic  |  PT-BR 0.6.1";
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        ClientSize = new Size(460, 172);
        BackColor = Color.FromArgb(32, 27, 24);
        ForeColor = Color.AntiqueWhite;
        Font = new Font("Segoe UI", 11f);
        message.SetBounds(16, 14, 428, 78);
        message.TextAlign = ContentAlignment.MiddleCenter;
        message.Text = "Aguardando o foco da janela para iniciar o jogo.\nMantenha o jogo em primeiro plano até o menu.";
        start.SetBounds(139, 105, 182, 42);
        start.Text = "Iniciar jogo";
        start.BackColor = Color.FromArgb(111, 69, 32);
        start.FlatStyle = FlatStyle.Flat;
        start.Click += delegate
        {
            Launch();
        };
        Controls.Add(message);
        Controls.Add(start);
        AcceptButton = start;
        poll.Interval = 50;
        poll.Tick += delegate
        {
            try
            {
                Check();
            }
            catch (Exception ex)
            {
                Fail(ex.Message);
            }
        };
        Shown += delegate
        {
            poll.Start();
        };
    }

    void Fail(string cause)
    {
        auto = false;
        ticks = 0;
        poll.Stop();
        if (game != null)
        {
            game.Dispose();
            game = null;
        }

        message.Text = cause;
        start.Enabled = true;
        start.Text = "Tentar novamente";
        Show();
    }

    void Launch()
    {
        if (game != null || GetForegroundWindow() != Handle)
            return;
        auto = false;
        try
        {
            foreach (string n in new[]
            {
                "crusaders",
                "cmm_diario",
                "cmm_ptbr03",
                "cmm_ptbr04",
                "cmm_ptbr05",
                "cmm_ptbr06"
            })
            {
                if (Process.GetProcessesByName(n).Length != 0)
                {
                    Fail("Já há uma sessão do jogo aberta.\nSalve e feche a sessão antes de continuar.");
                    return;
                }
            }

            if (root.Length > 90)
            {
                Fail("Use uma pasta curta para manter as vozes do jogo.");
                return;
            }

            foreach (string f in new[]
            {
                "cmm_ptbr06.exe",
                "Mp3dec.asi",
                "mss32.dll",
                "script/data.czx",
                "Media/Movies/CMMIntro.bik"
            })
                if (!File.Exists(Path.Combine(root, f)))
                {
                    Fail("Arquivo ausente: " + f);
                    return;
                }

            var si = new ProcessStartInfo(Path.Combine(root, "cmm_ptbr06.exe"));
            si.WorkingDirectory = root;
            si.UseShellExecute = false;
            si.EnvironmentVariables["__COMPAT_LAYER"] = "DWM8And16BitMitigation HIGHDPIAWARE";
            start.Enabled = false;
            message.Text = "Carregando o jogo...\nMantenha esta janela ativa até a abertura.";
            game = Process.Start(si);
            AllowSetForegroundWindow(game.Id);
            since = DateTime.UtcNow;
            poll.Interval = 20;
            poll.Start();
        }
        catch (Exception ex)
        {
            Fail(ex.Message);
        }
    }

    void Check()
    {
        if (game == null)
        {
            if (!auto)
                return;
            if (GetForegroundWindow() != Handle)
            {
                ticks = 0;
                return;
            }

            if (++ticks == 15)
                Launch();
            return;
        }

        if (game.HasExited)
        {
            var exit = game.ExitCode;
            if (exit == 13750762 && (DateTime.UtcNow - since).TotalSeconds < 60)
            {
                Fail("A abertura foi interrompida. Se o DirectInput não obteve o teclado, clique abaixo e mantenha a janela ativa.");
                return;
            }

            game.Dispose();
            game = null;
            Close();
            return;
        }

        if (!Visible)
            return;
        game.Refresh();
        IntPtr h = game.MainWindowHandle;
        if (h != IntPtr.Zero)
        {
            // Hand off focus only if our own window still owns it. Never steal it from another app.
            if (GetForegroundWindow() == Handle)
                SetForegroundWindow(h);
            if (GetForegroundWindow() == h)
            {
                Hide();
                poll.Interval = 900;
                return;
            }
        }

        if ((DateTime.UtcNow - since).TotalSeconds > 12)
        {
            Hide();
            poll.Interval = 900;
        }
    }

    [STAThread]
    static void Main()
    {
        bool first;
        using (var gate = new Mutex(true, @"Local\CMM_PTBR_06_Launcher", out first))
        {
            if (!first)
            {
                MessageBox.Show("O jogo ou o iniciador já está aberto.", "Crusaders PT-BR");
                return;
            }

            Application.EnableVisualStyles();
            Application.Run(new Iniciar());
        }
    }
}
