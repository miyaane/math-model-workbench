using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;

class Launcher {
    [STAThread]
    static int Main(string[] args) {
        try {
            var home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MathModelWorkbench");
            Directory.CreateDirectory(home);
            var dest = Path.Combine(home, "app-BUILDID");
            if (!Directory.Exists(dest)) {
                var temp = Directory.CreateDirectory(Path.Combine(home, Guid.NewGuid().ToString("N"))).FullName;
                using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload"))
                using (var zip = new ZipArchive(stream, ZipArchiveMode.Read))
                    zip.ExtractToDirectory(temp);
                try { Directory.Move(temp, dest); }
                catch (IOException) { if (!Directory.Exists(dest)) throw; }
            }
            bool test = args.Length == 1 && args[0] == "--self-test";
            var start = new ProcessStartInfo(Path.Combine(dest, "runtime", "pythonw.exe"),
                "-E -s -X utf8 tools\\" + (test ? "portable_test.py" : "desktop.py"));
            start.UseShellExecute = false;
            start.WorkingDirectory = dest;
            start.EnvironmentVariables["MW_DESKTOP_HOME"] = home;
            start.EnvironmentVariables.Remove("TCL_LIBRARY");
            start.EnvironmentVariables.Remove("TK_LIBRARY");
            using (var p = Process.Start(start)) {
                p.WaitForExit();
                if (p.ExitCode != 0 && !test) MessageBox.Show("Startup failed. Exit code " + p.ExitCode, "Math Model Workbench");
                return p.ExitCode;
            }
        } catch (Exception ex) {
            if (args.Length == 0) MessageBox.Show(ex.Message, "Math Model Workbench");
            return 1;
        }
    }
}
