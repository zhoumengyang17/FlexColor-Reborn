// FlexColor Reborn 本地安装向导（C# 5 / .NET Framework 4.8 WinForms）
// 自包含：应用载荷以 payload.zip 资源内嵌在本 exe 中；安装到当前用户目录，无需管理员权限。
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Management;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("FlexColor Reborn 安装向导")]
[assembly: AssemblyDescription("FlexColor Reborn 4.8.9.1.12 本地安装程序")]
[assembly: AssemblyProduct("FlexColor Reborn")]
[assembly: AssemblyCompany("FlexColor Reborn (Clean-room)")]
[assembly: AssemblyInformationalVersion("4.8.9.1.12")]
[assembly: AssemblyVersion("4.8.9.1")]
[assembly: AssemblyFileVersion("4.8.9.1.12")]

namespace FlexColorSetup
{
    public sealed class InstallOptions
    {
        public bool Silent;
        public bool NoDesktop;
        public bool NoStartMenu;
        public bool Launch;
        public string Dir;

        public static InstallOptions Parse(string[] args)
        {
            InstallOptions o = new InstallOptions();
            o.Dir = SetupEngine.DefaultInstallDir;
            o.Launch = true;
            bool launchSpecified = false;
            for (int i = 0; i < args.Length; i++)
            {
                string a = (args[i] ?? "").Trim();
                string low = a.ToLowerInvariant();
                if (low == "/s" || low == "/silent" || low == "/verysilent") { o.Silent = true; }
                else if (low == "/nodesktop" || low == "/noicons") { o.NoDesktop = true; }
                else if (low == "/nostartmenu") { o.NoStartMenu = true; }
                else if (low == "/nolaunch") { o.Launch = false; launchSpecified = true; }
                else if (low == "/launch") { o.Launch = true; launchSpecified = true; }
                else if (low.StartsWith("/dir=")) { o.Dir = a.Substring(5).Trim().Trim('"'); }
                else if (low == "/dir" && i + 1 < args.Length) { i++; o.Dir = (args[i] ?? "").Trim().Trim('"'); }
            }
            if (o.Silent && !launchSpecified) { o.Launch = false; }
            return o;
        }
    }

    public static class SetupEngine
    {
        public const string AppName = "FlexColor Reborn";
        public const string Version = "4.8.9.1.12";
        public const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\FlexColorReborn";
        public const string AppPathsKey = @"Software\Microsoft\Windows\CurrentVersion\App Paths\FlexColorReborn.exe";

        public static string DefaultInstallDir
        {
            get
            {
                string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                return Path.Combine(Path.Combine(local, "Programs"), AppName);
            }
        }

        public static string NormalizeDir(string dir)
        {
            if (dir == null) { throw new Exception("安装位置不能为空。"); }
            string s = dir.Trim().Trim('"');
            if (s.Length == 0) { throw new Exception("安装位置不能为空。"); }
            string full = Path.GetFullPath(s);
            string root = Path.GetPathRoot(full);
            if (root != null && full.Length > root.Length)
            {
                full = full.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            }
            return full;
        }

        public static void ValidateDir(string dir)
        {
            string full = NormalizeDir(dir);
            string root = Path.GetPathRoot(full);
            if (root != null && string.Equals(full.TrimEnd('\\'), root.TrimEnd('\\'), StringComparison.OrdinalIgnoreCase))
            {
                throw new Exception("不能把软件直接安装到磁盘根目录，请选择子目录。");
            }
            if (full.Length > 220) { throw new Exception("安装路径过长，请选择较短的目录。"); }
            char[] bad = Path.GetInvalidPathChars();
            if (full.IndexOfAny(bad) >= 0) { throw new Exception("安装路径包含非法字符。"); }
        }

        public static void EnsureWritable(string dir)
        {
            try
            {
                Directory.CreateDirectory(dir);
                string probe = Path.Combine(dir, ".fcr_write_test_" + Guid.NewGuid().ToString("N") + ".tmp");
                File.WriteAllText(probe, "ok");
                File.Delete(probe);
            }
            catch (Exception ex)
            {
                throw new Exception("无法写入安装目录：\n" + dir + "\n\n" + ex.Message +
                                    "\n\n请选择当前用户有写入权限的目录（例如默认目录）。");
            }
        }

        public static bool HasRunningApp()
        {
            try
            {
                if (Process.GetProcessesByName("FlexColorReborn").Length > 0) { return true; }
            }
            catch (Exception) { }
            try
            {
                string q = "SELECT ProcessId FROM Win32_Process WHERE (Name='msedge.exe' OR Name='chrome.exe') " +
                           "AND CommandLine LIKE '%FlexColor Reborn%browser-profile%'";
                using (ManagementObjectSearcher searcher = new ManagementObjectSearcher(q))
                {
                    foreach (ManagementObject mo in searcher.Get()) { return true; }
                }
            }
            catch (Exception) { }
            return false;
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

        public static void ExtractResourceToFile(string resourceName, string targetPath)
        {
            Assembly asm = Assembly.GetExecutingAssembly();
            Stream stream = asm.GetManifestResourceStream(resourceName);
            if (stream == null)
            {
                string[] names = asm.GetManifestResourceNames();
                for (int i = 0; i < names.Length; i++)
                {
                    if (names[i].EndsWith(".zip", StringComparison.OrdinalIgnoreCase))
                    {
                        stream = asm.GetManifestResourceStream(names[i]);
                        break;
                    }
                }
            }
            if (stream == null) { throw new Exception("安装包损坏：找不到内嵌的 payload 资源。"); }
            using (Stream s = stream)
            using (FileStream fs = new FileStream(targetPath, FileMode.Create, FileAccess.Write, FileShare.None))
            {
                byte[] buf = new byte[131072];
                int n;
                while ((n = s.Read(buf, 0, buf.Length)) > 0) { fs.Write(buf, 0, n); }
            }
        }

        public static long Install(string dir, bool desktopShortcut, bool startMenuShortcut,
                                   Action<int, string> progress, bool killExisting)
        {
            string full = NormalizeDir(dir);
            ValidateDir(full);
            if (killExisting) { KillRunningApp(); }
            EnsureWritable(full);

            string tmpZip = Path.Combine(Path.GetTempPath(), "fcr_payload_" + Guid.NewGuid().ToString("N") + ".zip");
            try
            {
                ExtractResourceToFile("payload.zip", tmpZip);
                using (ZipArchive zip = ZipFile.OpenRead(tmpZip))
                {
                    int total = zip.Entries.Count;
                    if (total == 0) { throw new Exception("安装包损坏：payload 为空。"); }
                    int idx = 0;
                    string rootFull = full + Path.DirectorySeparatorChar;
                    foreach (ZipArchiveEntry entry in zip.Entries)
                    {
                        idx++;
                        string rel = entry.FullName.Replace('/', Path.DirectorySeparatorChar);
                        string dest = Path.GetFullPath(Path.Combine(full, rel));
                        bool inside = dest.StartsWith(rootFull, StringComparison.OrdinalIgnoreCase) ||
                                      string.Equals(dest, full, StringComparison.OrdinalIgnoreCase);
                        if (!inside) { throw new Exception("安装包路径异常：" + entry.FullName); }
                        if (entry.FullName.EndsWith("/"))
                        {
                            Directory.CreateDirectory(dest);
                        }
                        else
                        {
                            string parent = Path.GetDirectoryName(dest);
                            if (!string.IsNullOrEmpty(parent)) { Directory.CreateDirectory(parent); }
                            entry.ExtractToFile(dest, true);
                        }
                        if (progress != null)
                        {
                            int pct = (int)(idx * 100L / total);
                            progress(pct, entry.FullName);
                        }
                    }
                }
            }
            finally
            {
                try { if (File.Exists(tmpZip)) { File.Delete(tmpZip); } } catch (Exception) { }
            }

            string appDir = Path.Combine(full, "app");
            string appExe = Path.Combine(appDir, "FlexColorReborn.exe");
            string uninstExe = Path.Combine(full, "Uninstall.exe");
            if (!File.Exists(appExe)) { throw new Exception("安装包不完整：缺少 app\\FlexColorReborn.exe"); }
            if (!File.Exists(uninstExe)) { throw new Exception("安装包不完整：缺少 Uninstall.exe"); }

            if (desktopShortcut) { CreateDesktopShortcut(full); }
            if (startMenuShortcut) { CreateStartMenuShortcuts(full); }

            long size = DirectorySize(full);
            WriteRegistry(full, size);
            WriteInstallLog(full, desktopShortcut, startMenuShortcut, size);
            return size;
        }

        public static void LaunchApp(string dir)
        {
            string full = NormalizeDir(dir);
            string appDir = Path.Combine(full, "app");
            string exe = Path.Combine(appDir, "FlexColorReborn.exe");
            if (!File.Exists(exe)) { throw new Exception("找不到 FlexColorReborn.exe：" + exe); }
            ProcessStartInfo psi = new ProcessStartInfo(exe);
            psi.WorkingDirectory = appDir;
            psi.UseShellExecute = true;
            Process.Start(psi);
        }

        public static void CreateDesktopShortcut(string full)
        {
            string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            string appDir = Path.Combine(full, "app");
            string exe = Path.Combine(appDir, "FlexColorReborn.exe");
            string lnk = Path.Combine(desktop, AppName + ".lnk");
            CreateShortcut(lnk, exe, appDir, "FlexColor Reborn · 3F 显影工作台", exe + ",0");
        }

        public static void CreateStartMenuShortcuts(string full)
        {
            string programs = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
            string folder = Path.Combine(programs, AppName);
            string appDir = Path.Combine(full, "app");
            string exe = Path.Combine(appDir, "FlexColorReborn.exe");
            string uninst = Path.Combine(full, "Uninstall.exe");
            CreateShortcut(Path.Combine(folder, AppName + ".lnk"), exe, appDir,
                           "FlexColor Reborn · 3F 显影工作台", exe + ",0");
            CreateShortcut(Path.Combine(folder, "卸载 " + AppName + ".lnk"), uninst, full,
                           "卸载 FlexColor Reborn", uninst + ",0");
        }

        public static void CreateShortcut(string lnkPath, string targetPath, string workingDir,
                                          string description, string iconLocation)
        {
            string parent = Path.GetDirectoryName(lnkPath);
            if (!string.IsNullOrEmpty(parent)) { Directory.CreateDirectory(parent); }
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            if (shellType == null) { throw new Exception("系统缺少 WScript.Shell，无法创建快捷方式。"); }
            object shell = null;
            object shortcut = null;
            try
            {
                shell = Activator.CreateInstance(shellType);
                shortcut = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell,
                                                  new object[] { lnkPath });
                Type st = shortcut.GetType();
                st.InvokeMember("TargetPath", BindingFlags.SetProperty, null, shortcut, new object[] { targetPath });
                st.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, shortcut, new object[] { workingDir });
                st.InvokeMember("Description", BindingFlags.SetProperty, null, shortcut, new object[] { description });
                st.InvokeMember("IconLocation", BindingFlags.SetProperty, null, shortcut, new object[] { iconLocation });
                st.InvokeMember("Save", BindingFlags.InvokeMethod, null, shortcut, null);
            }
            finally
            {
                if (shortcut != null) { try { Marshal.FinalReleaseComObject(shortcut); } catch (Exception) { } }
                if (shell != null) { try { Marshal.FinalReleaseComObject(shell); } catch (Exception) { } }
            }
        }

        public static long DirectorySize(string dir)
        {
            long total = 0;
            try
            {
                foreach (string f in Directory.GetFiles(dir, "*", SearchOption.AllDirectories))
                {
                    try { total += new FileInfo(f).Length; } catch (Exception) { }
                }
            }
            catch (Exception) { }
            return total;
        }

        public static void WriteRegistry(string full, long sizeBytes)
        {
            string appDir = Path.Combine(full, "app");
            string appExe = Path.Combine(appDir, "FlexColorReborn.exe");
            string uninstExe = Path.Combine(full, "Uninstall.exe");
            using (RegistryKey k = Registry.CurrentUser.CreateSubKey(UninstallKey))
            {
                k.SetValue("DisplayName", AppName + " " + Version, RegistryValueKind.String);
                k.SetValue("DisplayVersion", Version, RegistryValueKind.String);
                k.SetValue("Publisher", "FlexColor Reborn (Clean-room)", RegistryValueKind.String);
                k.SetValue("DisplayIcon", appExe + ",0", RegistryValueKind.String);
                k.SetValue("InstallLocation", full, RegistryValueKind.String);
                k.SetValue("UninstallString", "\"" + uninstExe + "\"", RegistryValueKind.String);
                k.SetValue("QuietUninstallString", "\"" + uninstExe + "\" /S", RegistryValueKind.String);
                k.SetValue("InstallDate", DateTime.Now.ToString("yyyyMMdd"), RegistryValueKind.String);
                k.SetValue("EstimatedSize", (int)Math.Max(1, sizeBytes / 1024), RegistryValueKind.DWord);
                k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
            using (RegistryKey k = Registry.CurrentUser.CreateSubKey(AppPathsKey))
            {
                k.SetValue("", appExe, RegistryValueKind.String);
                k.SetValue("Path", appDir, RegistryValueKind.String);
            }
        }

        private static void WriteInstallLog(string full, bool desktop, bool startMenu, long size)
        {
            try
            {
                string log = "FlexColor Reborn " + Version + " installed at " +
                             DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + Environment.NewLine +
                             "dir=" + full + Environment.NewLine +
                             "desktop=" + desktop + " startmenu=" + startMenu + Environment.NewLine +
                             "bytes=" + size + Environment.NewLine;
                File.WriteAllText(Path.Combine(full, "install.log"), log);
            }
            catch (Exception) { }
        }
    }

    public sealed class SetupForm : Form
    {
        private readonly InstallOptions opt;
        private Panel panelHeader;
        private Panel panelBody;
        private Panel panelFooter;
        private Panel pageOptions;
        private Panel pageProgress;
        private Panel pageFinish;
        private PictureBox picIcon;
        private Label lblTitle;
        private Label lblSubtitle;

        private TextBox txtDir;
        private CheckBox chkDesktop;
        private CheckBox chkStartMenu;
        private CheckBox chkLaunch;
        private Button btnInstall;
        private Button btnCancel;
        private Button btnFinish;

        private Label lblProgressStatus;
        private ProgressBar progressBar;
        private Label lblProgressDetail;
        private Label lblFinishPath;
        private Label lblFinishInfo;
        private CheckBox chkFinishLaunch;

        private bool installing;
        private int lastPct = -1;

        public SetupForm(InstallOptions options)
        {
            opt = options;
            InitializeUi();
        }

        private void InitializeUi()
        {
            Text = "FlexColor Reborn " + SetupEngine.Version + " 安装向导";
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;
            ClientSize = new Size(660, 500);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = true;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.FromArgb(240, 240, 240);
            Font = new Font("Microsoft YaHei UI", 9F, FontStyle.Regular, GraphicsUnit.Point);
            try
            {
                Icon appIcon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
                if (appIcon != null) { Icon = appIcon; }
            }
            catch (Exception) { }

            // 顶部白色标题区
            panelHeader = new Panel();
            panelHeader.Dock = DockStyle.Top;
            panelHeader.Height = 86;
            panelHeader.BackColor = Color.White;
            panelHeader.Paint += delegate(object s, PaintEventArgs e)
            {
                using (Pen pen = new Pen(Color.FromArgb(160, 160, 160)))
                {
                    e.Graphics.DrawLine(pen, 0, panelHeader.Height - 1, panelHeader.Width, panelHeader.Height - 1);
                }
            };
            Controls.Add(panelHeader);

            picIcon = new PictureBox();
            picIcon.Location = new Point(24, 18);
            picIcon.Size = new Size(50, 50);
            picIcon.SizeMode = PictureBoxSizeMode.StretchImage;
            picIcon.BackColor = Color.Transparent;
            try
            {
                Icon appIcon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
                if (appIcon != null) { picIcon.Image = appIcon.ToBitmap(); }
            }
            catch (Exception) { }
            panelHeader.Controls.Add(picIcon);

            lblTitle = new Label();
            lblTitle.AutoSize = false;
            lblTitle.Location = new Point(90, 16);
            lblTitle.Size = new Size(545, 30);
            lblTitle.Font = new Font("Microsoft YaHei UI", 14.5F, FontStyle.Bold, GraphicsUnit.Point);
            lblTitle.ForeColor = Color.FromArgb(16, 40, 70);
            lblTitle.BackColor = Color.Transparent;
            lblTitle.Text = "欢迎使用 FlexColor Reborn 安装向导";
            panelHeader.Controls.Add(lblTitle);

            lblSubtitle = new Label();
            lblSubtitle.AutoSize = false;
            lblSubtitle.Location = new Point(92, 49);
            lblSubtitle.Size = new Size(545, 26);
            lblSubtitle.ForeColor = Color.FromArgb(70, 70, 70);
            lblSubtitle.BackColor = Color.Transparent;
            lblSubtitle.Text = "将洁净室重写的 FlexColor 4.8.x 显影工作台与模拟扫描器安装到本机。";
            panelHeader.Controls.Add(lblSubtitle);

            // 底部按钮区
            panelFooter = new Panel();
            panelFooter.Dock = DockStyle.Bottom;
            panelFooter.Height = 56;
            panelFooter.BackColor = Color.FromArgb(240, 240, 240);
            panelFooter.Paint += delegate(object s, PaintEventArgs e)
            {
                using (Pen pen = new Pen(Color.FromArgb(180, 180, 180)))
                {
                    e.Graphics.DrawLine(pen, 0, 0, panelFooter.Width, 0);
                }
            };
            Controls.Add(panelFooter);

            btnInstall = new Button();
            btnInstall.Text = "安装(&I)";
            btnInstall.Size = new Size(92, 30);
            btnInstall.Location = new Point(444, 13);
            btnInstall.UseVisualStyleBackColor = true;
            btnInstall.Click += delegate(object s, EventArgs e) { StartInstall(); };
            panelFooter.Controls.Add(btnInstall);

            btnCancel = new Button();
            btnCancel.Text = "取消";
            btnCancel.Size = new Size(92, 30);
            btnCancel.Location = new Point(546, 13);
            btnCancel.UseVisualStyleBackColor = true;
            btnCancel.Click += delegate(object s, EventArgs e) { if (!installing) { Close(); } };
            panelFooter.Controls.Add(btnCancel);

            btnFinish = new Button();
            btnFinish.Text = "完成(&F)";
            btnFinish.Size = new Size(92, 30);
            btnFinish.Location = new Point(546, 13);
            btnFinish.UseVisualStyleBackColor = true;
            btnFinish.Visible = false;
            btnFinish.Click += delegate(object s, EventArgs e) { FinishSetup(); };
            panelFooter.Controls.Add(btnFinish);

            AcceptButton = btnInstall;
            CancelButton = btnCancel;

            // 主体区（三个页面叠放）
            panelBody = new Panel();
            panelBody.Dock = DockStyle.Fill;
            panelBody.BackColor = Color.FromArgb(240, 240, 240);
            Controls.Add(panelBody);
            panelBody.BringToFront();

            BuildOptionsPage();
            BuildProgressPage();
            BuildFinishPage();
            ShowPage(pageOptions);
        }

        private void BuildOptionsPage()
        {
            pageOptions = new Panel();
            pageOptions.Dock = DockStyle.Fill;
            pageOptions.BackColor = Color.FromArgb(240, 240, 240);

            Label intro = new Label();
            intro.Location = new Point(24, 14);
            intro.Size = new Size(610, 36);
            intro.Text = "安装程序会把自带运行时的桌面应用安装到所选目录，并创建快捷方式；无需单独安装 Python。";
            pageOptions.Controls.Add(intro);

            GroupBox grpDir = new GroupBox();
            grpDir.Text = "安装位置";
            grpDir.Location = new Point(24, 56);
            grpDir.Size = new Size(610, 88);
            pageOptions.Controls.Add(grpDir);

            txtDir = new TextBox();
            txtDir.Location = new Point(16, 26);
            txtDir.Size = new Size(494, 24);
            txtDir.Text = opt.Dir;
            grpDir.Controls.Add(txtDir);

            Button btnBrowse = new Button();
            btnBrowse.Text = "浏览(&B)...";
            btnBrowse.Location = new Point(518, 24);
            btnBrowse.Size = new Size(76, 28);
            btnBrowse.UseVisualStyleBackColor = true;
            btnBrowse.Click += delegate(object s, EventArgs e)
            {
                using (FolderBrowserDialog dlg = new FolderBrowserDialog())
                {
                    dlg.Description = "选择 FlexColor Reborn 的安装目录";
                    dlg.ShowNewFolderButton = true;
                    dlg.SelectedPath = txtDir.Text;
                    if (dlg.ShowDialog(this) == DialogResult.OK) { txtDir.Text = dlg.SelectedPath; }
                }
            };
            grpDir.Controls.Add(btnBrowse);

            Label dirHint = new Label();
            dirHint.Location = new Point(16, 57);
            dirHint.Size = new Size(580, 22);
            dirHint.ForeColor = Color.FromArgb(90, 90, 90);
            dirHint.Text = "建议使用默认的当前用户目录（无需管理员权限）；应用约占 100 MB。";
            grpDir.Controls.Add(dirHint);

            GroupBox grpOpt = new GroupBox();
            grpOpt.Text = "安装选项";
            grpOpt.Location = new Point(24, 154);
            grpOpt.Size = new Size(610, 106);
            pageOptions.Controls.Add(grpOpt);

            chkDesktop = new CheckBox();
            chkDesktop.Text = "创建桌面快捷方式";
            chkDesktop.Location = new Point(18, 24);
            chkDesktop.Size = new Size(260, 24);
            chkDesktop.Checked = !opt.NoDesktop;
            grpOpt.Controls.Add(chkDesktop);

            chkStartMenu = new CheckBox();
            chkStartMenu.Text = "创建开始菜单快捷方式（含卸载入口）";
            chkStartMenu.Location = new Point(18, 50);
            chkStartMenu.Size = new Size(340, 24);
            chkStartMenu.Checked = !opt.NoStartMenu;
            grpOpt.Controls.Add(chkStartMenu);

            chkLaunch = new CheckBox();
            chkLaunch.Text = "安装完成后启动 FlexColor Reborn";
            chkLaunch.Location = new Point(18, 76);
            chkLaunch.Size = new Size(340, 24);
            chkLaunch.Checked = opt.Launch;
            grpOpt.Controls.Add(chkLaunch);

            Label legal = new Label();
            legal.Location = new Point(24, 270);
            legal.Size = new Size(610, 42);
            legal.ForeColor = Color.FromArgb(90, 90, 90);
            legal.Text = "洁净室声明：本软件为独立重写版，不包含或分发任何 Hasselblad / Imacon 二进制、固件或 ICC 资源。\r\n许可证：MIT License。";
            pageOptions.Controls.Add(legal);

            panelBody.Controls.Add(pageOptions);
        }

        private void BuildProgressPage()
        {
            pageProgress = new Panel();
            pageProgress.Dock = DockStyle.Fill;
            pageProgress.BackColor = Color.FromArgb(240, 240, 240);

            lblProgressStatus = new Label();
            lblProgressStatus.Location = new Point(24, 22);
            lblProgressStatus.Size = new Size(610, 24);
            lblProgressStatus.Text = "正在准备安装...";
            pageProgress.Controls.Add(lblProgressStatus);

            progressBar = new ProgressBar();
            progressBar.Location = new Point(24, 54);
            progressBar.Size = new Size(610, 24);
            progressBar.Minimum = 0;
            progressBar.Maximum = 100;
            progressBar.Value = 0;
            pageProgress.Controls.Add(progressBar);

            lblProgressDetail = new Label();
            lblProgressDetail.Location = new Point(24, 92);
            lblProgressDetail.Size = new Size(610, 180);
            lblProgressDetail.ForeColor = Color.FromArgb(80, 80, 80);
            lblProgressDetail.Text = "";
            pageProgress.Controls.Add(lblProgressDetail);

            panelBody.Controls.Add(pageProgress);
        }

        private void BuildFinishPage()
        {
            pageFinish = new Panel();
            pageFinish.Dock = DockStyle.Fill;
            pageFinish.BackColor = Color.FromArgb(240, 240, 240);
            pageFinish.Paint += delegate(object s, PaintEventArgs e)
            {
                using (Pen pen = new Pen(Color.FromArgb(46, 150, 80), 4F))
                {
                    e.Graphics.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
                    e.Graphics.DrawLines(pen, new Point[]
                    {
                        new Point(27, 35), new Point(36, 44), new Point(52, 25)
                    });
                }
            };

            Label done = new Label();
            done.Location = new Point(70, 20);
            done.Size = new Size(560, 28);
            done.Font = new Font("Microsoft YaHei UI", 11F, FontStyle.Bold, GraphicsUnit.Point);
            done.Text = "FlexColor Reborn 已成功安装到本机";
            pageFinish.Controls.Add(done);

            lblFinishPath = new Label();
            lblFinishPath.Location = new Point(24, 64);
            lblFinishPath.Size = new Size(610, 46);
            lblFinishPath.Text = "";
            pageFinish.Controls.Add(lblFinishPath);

            lblFinishInfo = new Label();
            lblFinishInfo.Location = new Point(24, 120);
            lblFinishInfo.Size = new Size(610, 90);
            lblFinishInfo.ForeColor = Color.FromArgb(70, 70, 70);
            lblFinishInfo.Text = "";
            pageFinish.Controls.Add(lblFinishInfo);

            chkFinishLaunch = new CheckBox();
            chkFinishLaunch.Location = new Point(26, 226);
            chkFinishLaunch.Size = new Size(420, 24);
            chkFinishLaunch.Text = "立即启动 FlexColor Reborn";
            chkFinishLaunch.Checked = opt.Launch;
            pageFinish.Controls.Add(chkFinishLaunch);

            panelBody.Controls.Add(pageFinish);
        }

        private void ShowPage(Panel page)
        {
            pageOptions.Visible = page == pageOptions;
            pageProgress.Visible = page == pageProgress;
            pageFinish.Visible = page == pageFinish;
            page.BringToFront();
        }

        private void StartInstall()
        {
            string dir;
            try
            {
                dir = SetupEngine.NormalizeDir(txtDir.Text);
                SetupEngine.ValidateDir(dir);
                SetupEngine.EnsureWritable(dir);
            }
            catch (Exception ex)
            {
                MessageBox.Show(this, ex.Message, "FlexColor Reborn 安装向导",
                                MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            bool killExisting = false;
            if (SetupEngine.HasRunningApp())
            {
                DialogResult r = MessageBox.Show(this,
                    "检测到 FlexColor Reborn 正在运行。\n\n安装前需要关闭已运行的窗口，是否继续？",
                    "FlexColor Reborn 安装向导", MessageBoxButtons.YesNo, MessageBoxIcon.Question);
                if (r != DialogResult.Yes) { return; }
                killExisting = true;
            }

            txtDir.Text = dir;
            bool desktop = chkDesktop.Checked;
            bool startMenu = chkStartMenu.Checked;
            bool autoLaunch = chkLaunch.Checked;

            installing = true;
            lastPct = -1;
            btnCancel.Enabled = false;
            btnCancel.Visible = false;
            btnInstall.Visible = false;
            btnFinish.Visible = false;
            lblTitle.Text = "正在安装 FlexColor Reborn";
            lblSubtitle.Text = "正在把应用文件写入本地磁盘，请稍候。";
            progressBar.Value = 0;
            lblProgressStatus.Text = "正在准备安装...";
            lblProgressDetail.Text = "目标目录：" + dir;
            ShowPage(pageProgress);

            Thread th = new Thread(delegate()
            {
                try
                {
                    long size = SetupEngine.Install(dir, desktop, startMenu,
                        delegate(int pct, string name)
                        {
                            try
                            {
                                if (!IsDisposed)
                                {
                                    BeginInvoke((MethodInvoker)delegate
                                    {
                                        if (pct != lastPct)
                                        {
                                            lastPct = pct;
                                            progressBar.Value = Math.Min(100, Math.Max(0, pct));
                                            lblProgressStatus.Text = "正在安装文件... " + pct + "%";
                                        }
                                        lblProgressDetail.Text = "正在释放：" + name;
                                    });
                                }
                            }
                            catch (Exception) { }
                        }, killExisting);
                    try
                    {
                        if (!IsDisposed)
                        {
                            BeginInvoke((MethodInvoker)delegate
                            {
                                OnInstallDone(dir, size, desktop, startMenu, autoLaunch);
                            });
                        }
                    }
                    catch (Exception) { }
                }
                catch (Exception ex)
                {
                    try
                    {
                        if (!IsDisposed)
                        {
                            BeginInvoke((MethodInvoker)delegate { OnInstallError(ex); });
                        }
                    }
                    catch (Exception) { }
                }
            });
            th.IsBackground = true;
            th.Start();
        }

        private void OnInstallDone(string dir, long size, bool desktop, bool startMenu, bool autoLaunch)
        {
            installing = false;
            progressBar.Value = 100;
            lblTitle.Text = "FlexColor Reborn 已安装完成";
            lblSubtitle.Text = "安装向导已完成。点击「完成」即可结束，或立即启动应用。";
            ShowPage(pageFinish);
            lblFinishPath.Text = "安装位置：" + dir;
            long mb = Math.Max(1, size / (1024 * 1024));
            string shortcuts = "";
            if (desktop) { shortcuts += "桌面快捷方式"; }
            if (startMenu) { shortcuts += (shortcuts.Length > 0 ? "、" : "") + "开始菜单快捷方式"; }
            string shortcutsLine = shortcuts.Length == 0 ? "未创建快捷方式。" : (shortcuts + "已创建。");
            lblFinishInfo.Text = "已释放约 " + mb + " MB 文件。\r\n" + shortcutsLine +
                                 "\r\n已在系统「应用和功能」中注册卸载入口。\r\n\r\n" +
                                 "首次启动会在当前用户目录准备示例文件，不修改系统 Python 环境。";
            chkFinishLaunch.Visible = autoLaunch;
            chkFinishLaunch.Checked = autoLaunch;
            btnCancel.Enabled = false;
            btnCancel.Visible = false;
            btnInstall.Visible = false;
            btnFinish.Visible = true;
            btnFinish.Enabled = true;
            btnFinish.BringToFront();
            btnFinish.Focus();
            AcceptButton = btnFinish;
        }

        private void OnInstallError(Exception ex)
        {
            installing = false;
            btnCancel.Enabled = true;
            btnCancel.Visible = true;
            btnInstall.Visible = true;
            btnInstall.BringToFront();
            btnFinish.Visible = false;
            lblTitle.Text = "欢迎使用 FlexColor Reborn 安装向导";
            lblSubtitle.Text = "将洁净室重写的 FlexColor 4.8.x 显影工作台与模拟扫描器安装到本机。";
            ShowPage(pageOptions);
            MessageBox.Show(this, "安装失败：\n\n" + ex.Message, "FlexColor Reborn 安装向导",
                            MessageBoxButtons.OK, MessageBoxIcon.Error);
        }

        private void FinishSetup()
        {
            if (chkFinishLaunch.Visible && chkFinishLaunch.Checked)
            {
                try { SetupEngine.LaunchApp(txtDir.Text); }
                catch (Exception ex)
                {
                    MessageBox.Show(this, "启动 FlexColor Reborn 失败：\n\n" + ex.Message + "\n\n" +
                                          "请稍后从开始菜单或桌面快捷方式启动。",
                                    "FlexColor Reborn", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
            }
            Close();
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (installing && e.CloseReason == CloseReason.UserClosing)
            {
                e.Cancel = true;
                return;
            }
            base.OnFormClosing(e);
        }
    }

    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            InstallOptions opt = InstallOptions.Parse(args);
            if (opt.Silent)
            {
                try
                {
                    SetupEngine.Install(opt.Dir, !opt.NoDesktop, !opt.NoStartMenu, null, true);
                    if (opt.Launch) { SetupEngine.LaunchApp(opt.Dir); }
                    return 0;
                }
                catch (Exception ex)
                {
                    try
                    {
                        File.WriteAllText(Path.Combine(Path.GetTempPath(), "FlexColorReborn_setup_error.log"),
                                          DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "\r\n" + ex.ToString());
                    }
                    catch (Exception) { }
                    return 1;
                }
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm(opt));
            return 0;
        }
    }
}