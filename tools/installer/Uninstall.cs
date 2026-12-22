// FlexColor Reborn 卸载程序（C# 5 / .NET Framework 4.8 WinForms）
// 交互模式：确认后将自身复制到 %TEMP% 并以 /CLEANUP 运行，随后清理快捷方式、
// 注册表与安装目录。静默模式：Uninstall.exe /S [/PURGE]。
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Management;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("FlexColor Reborn 卸载程序")]
[assembly: AssemblyDescription("卸载 FlexColor Reborn")]
[assembly: AssemblyProduct("FlexColor Reborn")]
[assembly: AssemblyCompany("FlexColor Reborn (Clean-room)")]
[assembly: AssemblyInformationalVersion("4.8.9.1.12")]
[assembly: AssemblyVersion("4.8.9.1")]
[assembly: AssemblyFileVersion("4.8.9.1.12")]

namespace FlexColorUninstall
{
    internal static class UninstallEngine
    {
        public const string AppName = "FlexColor Reborn";
        public const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\FlexColorReborn";
        public const string AppPathsKey = @"Software\Microsoft\Windows\CurrentVersion\App Paths\FlexColorReborn.exe";

        public static bool HasArg(string[] args, string flag)
        {
            for (int i = 0; i < args.Length; i++)
            {
                if (string.Equals((args[i] ?? "").Trim(), flag, StringComparison.OrdinalIgnoreCase)) { return true; }
            }
            return false;
        }

        public static string ArgValue(string[] args, string flag)
        {
            for (int i = 0; i < args.Length - 1; i++)
            {
                if (string.Equals((args[i] ?? "").Trim(), flag, StringComparison.OrdinalIgnoreCase))
                {
                    return (args[i + 1] ?? "").Trim().Trim('"');
                }
            }
            return null;
        }

        public static void KillRunningApp()
        {
            try
            {
                foreach (Process p in Process.GetProcessesByName("FlexColorReborn"))
                {
                    try { p.Kill(); p.WaitForExit(2500); } catch (Exception) { }
                }
            }
            catch (Exception) { }
            try
            {
                string q = "SELECT ProcessId FROM Win32_Process WHERE (Name='msedge.exe' OR Name='chrome.exe') " +
                           "AND CommandLine LIKE '%FlexColor Reborn%browser-profile%'";
                using (ManagementObjectSearcher searcher = new ManagementObjectSearcher(q))
                {
                    List<int> pids = new List<int>();
                    foreach (ManagementObject mo in searcher.Get())
                    {
                        try { pids.Add(Convert.ToInt32(mo["ProcessId"])); } catch (Exception) { }
                    }
                    foreach (int pid in pids)
                    {
                        try
                        {
                            Process p = Process.GetProcessById(pid);
                            p.Kill();
                            p.WaitForExit(2000);
                        }
                        catch (Exception) { }
                    }
                }
            }
            catch (Exception) { }
        }

        public static void RemoveShortcuts()
        {
            try
            {
                string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                string lnk = Path.Combine(desktop, AppName + ".lnk");
                if (File.Exists(lnk)) { File.Delete(lnk); }
            }
            catch (Exception) { }
            try
            {
                string programs = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
                string folder = Path.Combine(programs, AppName);
                if (Directory.Exists(folder)) { Directory.Delete(folder, true); }
            }
            catch (Exception) { }
        }

        public static void RemoveRegistry()
        {
            try { Registry.CurrentUser.DeleteSubKeyTree(UninstallKey, false); } catch (Exception) { }
            try { Registry.CurrentUser.DeleteSubKeyTree(AppPathsKey, false); } catch (Exception) { }
        }

        public static bool TryDeleteDir(string dir)
        {
            if (string.IsNullOrEmpty(dir)) { return true; }
            try
            {
                if (!Directory.Exists(dir)) { return true; }
                foreach (string f in Directory.GetFiles(dir, "*", SearchOption.AllDirectories))
                {
                    try { File.SetAttributes(f, FileAttributes.Normal); } catch (Exception) { }
                }
                Directory.Delete(dir, true);
                return !Directory.Exists(dir);
            }
            catch (Exception)
            {
                return false;
            }
        }

        public static int RunCleanup(string[] args)
        {
            string dir = ArgValue(args, "/CLEANUP");
            if (string.IsNullOrEmpty(dir))
            {
                dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            }
            bool purge = HasArg(args, "/PURGE") || HasArg(args, "/REMOVEDATA");
            bool silent = HasArg(args, "/S") || HasArg(args, "/SILENT");
            Thread.Sleep(700); // 等待原卸载程序退出并释放 Uninstall.exe 文件锁

            KillRunningApp();
            RemoveShortcuts();
            RemoveRegistry();

            if (purge)
            {
                try
                {
                    string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                    string dataHome = Path.Combine(local, AppName);
                    for (int i = 0; i < 20; i++)
                    {
                        if (TryDeleteDir(dataHome)) { break; }
                        Thread.Sleep(350);
                    }
                }
                catch (Exception) { }
            }

            bool ok = false;
            for (int i = 0; i < 40; i++)
            {
                if (TryDeleteDir(dir)) { ok = true; break; }
                Thread.Sleep(400);
            }
            if (!ok)
            {
                try
                {
                    File.AppendAllText(Path.Combine(Path.GetTempPath(), "FlexColorReborn_uninstall.log"),
                        DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " 无法完全删除目录：" + dir + "\r\n");
                }
                catch (Exception) { }
            }

            ScheduleSelfDelete(Application.ExecutablePath);
            if (!silent) { /* 后台清理，无窗口 */ }
            return ok ? 0 : 1;
        }

        public static void ScheduleSelfDelete(string selfPath)
        {
            try
            {
                if (string.IsNullOrEmpty(selfPath) || !File.Exists(selfPath)) { return; }
                string temp = Path.GetTempPath().TrimEnd('\\');
                if (!selfPath.StartsWith(temp, StringComparison.OrdinalIgnoreCase)) { return; }
                ProcessStartInfo psi = new ProcessStartInfo("cmd.exe",
                    "/c ping -n 2 127.0.0.1 >nul & del /f /q \"" + selfPath + "\"");
                psi.CreateNoWindow = true;
                psi.UseShellExecute = false;
                psi.WorkingDirectory = Path.GetTempPath();
                Process.Start(psi);
            }
            catch (Exception) { }
        }

        public static int DelegateToTemp(string installDir, bool purge)
        {
            try
            {
                string tempExe = Path.Combine(Path.GetTempPath(),
                    "FlexColorReborn_uninstall_" + Guid.NewGuid().ToString("N") + ".exe");
                File.Copy(Application.ExecutablePath, tempExe, true);
                string args = "/CLEANUP \"" + installDir + "\"";
                if (purge) { args += " /PURGE"; }
                args += " /SILENT";
                ProcessStartInfo psi = new ProcessStartInfo(tempExe, args);
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.WorkingDirectory = Path.GetTempPath();
                Process.Start(psi);
                return 0;
            }
            catch (Exception ex)
            {
                try
                {
                    File.AppendAllText(Path.Combine(Path.GetTempPath(), "FlexColorReborn_uninstall.log"),
                        DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " 启动卸载失败：" + ex + "\r\n");
                }
                catch (Exception) { }
                return 1;
            }
        }
    }

    public sealed class UninstallForm : Form
    {
        private readonly CheckBox chkPurge;
        private readonly Button btnUninstall;
        private readonly Button btnCancel;

        public UninstallForm()
        {
            Text = "卸载 FlexColor Reborn";
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;
            ClientSize = new Size(500, 292);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.FromArgb(240, 240, 240);
            Font = new Font("Microsoft YaHei UI", 9F, FontStyle.Regular, GraphicsUnit.Point);
            try
            {
                Icon ic = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
                if (ic != null) { Icon = ic; }
            }
            catch (Exception) { }

            Panel header = new Panel();
            header.Dock = DockStyle.Top;
            header.Height = 82;
            header.BackColor = Color.White;
            header.Paint += delegate(object s, PaintEventArgs e)
            {
                using (Pen pen = new Pen(Color.FromArgb(160, 160, 160)))
                {
                    e.Graphics.DrawLine(pen, 0, header.Height - 1, header.Width, header.Height - 1);
                }
            };
            Controls.Add(header);

            PictureBox pic = new PictureBox();
            pic.Location = new Point(22, 16);
            pic.Size = new Size(48, 48);
            pic.SizeMode = PictureBoxSizeMode.StretchImage;
            try
            {
                Icon ic = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
                if (ic != null) { pic.Image = ic.ToBitmap(); }
            }
            catch (Exception) { }
            header.Controls.Add(pic);

            Label title = new Label();
            title.Location = new Point(86, 16);
            title.Size = new Size(390, 32);
            title.Font = new Font("Microsoft YaHei UI", 14F, FontStyle.Bold, GraphicsUnit.Point);
            title.ForeColor = Color.FromArgb(16, 40, 70);
            title.Text = "卸载 FlexColor Reborn";
            header.Controls.Add(title);

            Label sub = new Label();
            sub.Location = new Point(88, 48);
            sub.Size = new Size(390, 24);
            sub.ForeColor = Color.FromArgb(70, 70, 70);
            sub.Text = "从本机移除 FlexColor Reborn 4.8.9.1.12 及快捷方式。";
            header.Controls.Add(sub);

            Label msg = new Label();
            msg.Location = new Point(24, 98);
            msg.Size = new Size(452, 52);
            msg.Text = "卸载程序会关闭正在运行的 FlexColor Reborn，删除程序文件、\r\n桌面与开始菜单快捷方式，并移除当前用户的卸载注册项。";
            Controls.Add(msg);

            chkPurge = new CheckBox();
            chkPurge.Location = new Point(26, 156);
            chkPurge.Size = new Size(450, 44);
            chkPurge.Text = "同时删除用户数据与导出文件（%LOCALAPPDATA%\\FlexColor Reborn）";
            chkPurge.Checked = false;
            Controls.Add(chkPurge);

            Label hint = new Label();
            hint.Location = new Point(26, 204);
            hint.Size = new Size(450, 22);
            hint.ForeColor = Color.FromArgb(100, 100, 100);
            hint.Text = "不勾选时会保留示例文件、输出目录与浏览器配置，方便再次安装。";
            Controls.Add(hint);

            Panel footer = new Panel();
            footer.Dock = DockStyle.Bottom;
            footer.Height = 54;
            footer.Paint += delegate(object s, PaintEventArgs e)
            {
                using (Pen pen = new Pen(Color.FromArgb(180, 180, 180)))
                {
                    e.Graphics.DrawLine(pen, 0, 0, footer.Width, 0);
                }
            };
            Controls.Add(footer);

            btnUninstall = new Button();
            btnUninstall.Text = "卸载(&U)";
            btnUninstall.Location = new Point(284, 12);
            btnUninstall.Size = new Size(92, 30);
            btnUninstall.UseVisualStyleBackColor = true;
            btnUninstall.Click += delegate(object s, EventArgs e) { DoUninstall(); };
            footer.Controls.Add(btnUninstall);

            btnCancel = new Button();
            btnCancel.Text = "取消";
            btnCancel.Location = new Point(386, 12);
            btnCancel.Size = new Size(92, 30);
            btnCancel.UseVisualStyleBackColor = true;
            btnCancel.Click += delegate(object s, EventArgs e) { Close(); };
            footer.Controls.Add(btnCancel);

            AcceptButton = btnUninstall;
            CancelButton = btnCancel;
        }

        private void DoUninstall()
        {
            btnUninstall.Enabled = false;
            btnCancel.Enabled = false;
            string installDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            UninstallEngine.DelegateToTemp(installDir, chkPurge.Checked);
            Close();
        }
    }

    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            if (UninstallEngine.HasArg(args, "/CLEANUP"))
            {
                return UninstallEngine.RunCleanup(args);
            }
            bool silent = UninstallEngine.HasArg(args, "/S") || UninstallEngine.HasArg(args, "/SILENT");
            bool purge = UninstallEngine.HasArg(args, "/PURGE") || UninstallEngine.HasArg(args, "/REMOVEDATA");
            string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            if (silent)
            {
                return UninstallEngine.DelegateToTemp(dir, purge);
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new UninstallForm());
            return 0;
        }
    }
}