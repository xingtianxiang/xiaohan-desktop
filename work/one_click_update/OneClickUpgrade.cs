using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

internal static class Upgrade
{
    const string Pet = "小汉.exe";
    const string Title = "小汉 · 一键升级";
    delegate bool WindowVisitor(IntPtr window, IntPtr unused);
    [DllImport("user32.dll")] static extern bool EnumWindows(WindowVisitor visitor, IntPtr unused);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out int pid);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr window, StringBuilder title, int size);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window, uint message, IntPtr w, IntPtr l);

    static string Hash(Stream stream)
    {
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "");
    }

    static string ExeHash(string path)
    {
        using (var stream = File.OpenRead(path)) return Hash(stream);
    }

    static IEnumerable<string> RunningPaths()
    {
        var paths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var process in Process.GetProcessesByName("小汉"))
        using (process)
        {
            try { paths.Add(process.MainModule.FileName); }
            catch (InvalidOperationException) { } // Already exited.
            catch (Win32Exception) { } // Other user session.
        }
        return paths;
    }

    static string Locate()
    {
        var beside = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, Pet);
        if (File.Exists(beside)) return beside;
        var running = RunningPaths().ToArray();
        if (running.Length == 1) return running[0];
        using (var pick = new OpenFileDialog {
            Title = "选择平时打开的旧版小汉.exe", Filter = "小汉桌宠|小汉.exe",
            FileName = Pet, CheckFileExists = true })
            return pick.ShowDialog() == DialogResult.OK ? pick.FileName : null;
    }

    static int ClosePet(string exe)
    {
        int exitedPid = 0; // No previous process to wait for when the pet was closed.
        foreach (var process in Process.GetProcessesByName("小汉"))
        using (process)
        {
            string path;
            try { path = process.MainModule.FileName; }
            catch (InvalidOperationException) { continue; }
            catch (Win32Exception) { continue; }
            if (!String.Equals(path, exe, StringComparison.OrdinalIgnoreCase)) continue;
            int petPid = process.Id;
            EnumWindows(delegate(IntPtr window, IntPtr unused) {
                int pid;
                GetWindowThreadProcessId(window, out pid);
                if (pid != petPid) return true;
                var title = new StringBuilder(100);
                GetWindowText(window, title, title.Capacity);
                if (title.ToString() != "小汉 · 桌面宠物") return true;
                PostMessage(window, 0x0010, IntPtr.Zero, IntPtr.Zero); // WM_CLOSE runs the pet's save-and-exit handler.
                return false;
            }, IntPtr.Zero);
            exitedPid = petPid;
            if (!process.WaitForExit(30000))
                throw new IOException("旧版小汉仍在运行。请在小汉的「更多」里点「退出」，再打开升级工具。");
        }
        return exitedPid;
    }

    static void Install(string exe, IProgress<string> status)
    {
        string install = Path.GetDirectoryName(exe);
        string oldHash = ExeHash(exe);
        if (oldHash == Build.TargetExe)
            throw new InvalidOperationException("这个小汉已经是 " + Build.Version + "，可以直接打开。");
        if (oldHash != Build.SourceExe || !Directory.Exists(Path.Combine(install, "_internal")))
            throw new InvalidOperationException("这个工具适用于 Windows 便携版 1.1.0。请选择原来使用的“小汉.exe”。");

        string temp = Path.Combine(Path.GetTempPath(), "XiaohanUpgrade-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(temp);
        try
        {
            status.Report("正在校验并解压内置更新包…");
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("release.zip"))
            {
                if (Hash(stream) != Build.Archive) throw new InvalidDataException("升级工具下载不完整，请重新下载。");
                stream.Position = 0;
                using (var zip = new ZipArchive(stream)) zip.ExtractToDirectory(temp);
            }
            status.Report("正在等待旧版小汉保存进度并退出…");
            int exitedPid = ClosePet(exe);
            if (ExeHash(exe) != oldHash) throw new IOException("安装目录发生了变化，请重新打开升级工具。");
            status.Report("正在原目录更新小汉，完成后会自动打开…");
            string staged = Path.Combine(temp, "小汉", Pet);
            // The bundled updater owns rollback and excludes data/. The helper stays alive to clean its temp directory.
            using (var installer = Process.Start(new ProcessStartInfo(staged,
                "--apply-update \"" + install + "\" --wait-pid " + exitedPid) {
                UseShellExecute = false, WorkingDirectory = Path.GetDirectoryName(staged) }))
                installer.WaitForExit();
            if (ExeHash(exe) != Build.TargetExe)
                throw new IOException("未完成升级，请检查原目录是否可写，再试一次。");
        }
        finally
        {
            try { Directory.Delete(temp, true); }
            catch (IOException) { } // Antivirus may still have extracted program files open.
            catch (UnauthorizedAccessException) { }
        }
    }

    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        bool acquired;
        using (var guard = new Mutex(true, @"Local\XiaohanUpgrade110", out acquired))
        {
            if (!acquired) return;
            using (var form = new Form { Text = Title, ClientSize = new Size(390, 86),
                StartPosition = FormStartPosition.CenterScreen, FormBorderStyle = FormBorderStyle.FixedDialog,
                ControlBox = false, AutoScaleMode = AutoScaleMode.Dpi })
            {
                var label = new Label { Left=16, Top=18, AutoSize=true, Text="正在查找旧版小汉…" };
                form.Controls.Add(label);
                form.Controls.Add(new ProgressBar { Left=17, Top=51, Width=355, Height=13, Style=ProgressBarStyle.Marquee });
                form.Shown += async delegate {
                    try
                    {
                        string exe = Locate();
                        if (exe != null)
                        {
                            var status = new Progress<string>(message => label.Text = message);
                            await Task.Run(() => Install(exe, status));
                        }
                    }
                    catch (Exception error) { MessageBox.Show(form, error.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Information); }
                    finally { form.Close(); }
                };
                Application.Run(form);
            }
        }
    }
}
