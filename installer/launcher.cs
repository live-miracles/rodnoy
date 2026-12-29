// rodnoy.exe: installs Python and rodnoy's small packages if needed, then starts the app.
// Everything it downloads goes into %LOCALAPPDATA%\rodnoy (ADR 0002).
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Forms;

static class Launcher
{
    static readonly string App = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
    static readonly string Data =
        Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA"), "rodnoy");
    static readonly string Packages = Path.Combine(Data, "env");

    [STAThread]
    static int Main()
    {
        Application.EnableVisualStyles();
        Directory.CreateDirectory(Data);
        Set("RODNOY_UV", Path.Combine(App, "uv.exe"));
        Set("UV_CACHE_DIR", Path.Combine(Data, "cache"));
        Set("UV_PYTHON_INSTALL_DIR", Path.Combine(Data, "python"));
        Set("UV_PROJECT_ENVIRONMENT", Packages);
        // Never a Python of the PC's own, which may be changed or removed.
        Set("UV_PYTHON_PREFERENCE", "only-managed");
        Set("UV_NO_CONFIG", "1");
        Set("UV_PYTHON", File.ReadAllText(Path.Combine(App, ".python-version")).Trim());
        Set("PYTHONPATH", Path.Combine(App, "src"));

        string error = null;
        using (Form waiting = WaitingWindow())
        {
            Task<string> preparing = Task.Run(() => Prepare());
            // Usually there is nothing to install, and no window appears.
            if (!preparing.Wait(1500))
            {
                preparing.ContinueWith(_ => waiting.BeginInvoke((Action)waiting.Close));
                waiting.ShowDialog();
            }
            error = preparing.Result;
        }
        if (error != null)
        {
            MessageBox.Show(
                "Rodnoy could not install what it needs to start. " +
                "Check the internet connection and start it again.\n\n" + error,
                "rodnoy", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        Process.Start(new ProcessStartInfo(
            Path.Combine(Packages, "Scripts", "pythonw.exe"), "-m rodnoy")
        { UseShellExecute = false, WorkingDirectory = Data });
        return 0;
    }

    static void Set(string name, string value)
    {
        Environment.SetEnvironmentVariable(name, value);
    }

    // Returns what went wrong, or null.
    static string Prepare()
    {
        var start = new ProcessStartInfo(
            Path.Combine(App, "uv.exe"),
            "sync --frozen --inexact --no-dev --no-install-project --project \"" + App + "\"")
        { UseShellExecute = false, CreateNoWindow = true, RedirectStandardError = true };
        using (Process uv = Process.Start(start))
        {
            string output = uv.StandardError.ReadToEnd();
            uv.WaitForExit();
            File.WriteAllText(Path.Combine(Data, "start.log"), output);
            if (uv.ExitCode == 0) return null;
            int error = output.LastIndexOf("error:");
            string reason = output.Substring(Math.Max(error, 0)).Split('\n')[0].Trim();
            return reason + "\n\nThe details are in " + Path.Combine(Data, "start.log");
        }
    }

    static Form WaitingWindow()
    {
        var form = new Form
        {
            Text = "rodnoy",
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath),
            ClientSize = new Size(360, 90),
            StartPosition = FormStartPosition.CenterScreen,
            FormBorderStyle = FormBorderStyle.FixedDialog,
            ControlBox = false,
        };
        form.Controls.Add(new Label
        {
            Text = "Preparing rodnoy for its first start…",
            Location = new Point(16, 14),
            AutoSize = true,
        });
        form.Controls.Add(new ProgressBar
        {
            Style = ProgressBarStyle.Marquee,
            Location = new Point(16, 46),
            Size = new Size(328, 20),
        });
        return form;
    }
}
