using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using Microsoft.Win32;

[assembly: System.Reflection.AssemblyTitle("JARVIS")]
[assembly: System.Reflection.AssemblyProduct("JARVIS Ambient Personal Intelligence")]
[assembly: System.Reflection.AssemblyVersion("12.1.0.0")]

internal static class Program
{
    internal const string InstanceName = @"Local\JARVIS.V12.1.Desktop";

    [STAThread]
    private static void Main(string[] args)
    {
        var workspace = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..", ".."));
        var mailbox = new DesktopMailbox(workspace);
        bool exit = Array.IndexOf(args, "--exit") >= 0;
        bool background = Array.IndexOf(args, "--background") >= 0;
        using (Mutex instance = new Mutex(false, InstanceName))
        {
            bool acquired;
            try { acquired = instance.WaitOne(0); }
            catch (AbandonedMutexException) { acquired = true; }
            if (!acquired)
            {
                if (exit) mailbox.Send("desktop-exit");
                else if (!background) mailbox.Send("dashboard-show");
                return;
            }
            try
            {
                if (exit) return;
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                using (var host = new DesktopHost(workspace, mailbox, !background))
                    Application.Run(host);
            }
            finally { instance.ReleaseMutex(); }
        }
    }
}

internal sealed class DesktopMailbox
{
    internal readonly string DirectoryPath;
    internal DesktopMailbox(string workspace)
    {
        DirectoryPath = Path.Combine(workspace, ".runtime", "ambient");
    }
    internal void Send(string message)
    {
        Directory.CreateDirectory(DirectoryPath);
        using (new FileStream(Path.Combine(DirectoryPath, message), FileMode.OpenOrCreate,
                              FileAccess.Write, FileShare.ReadWrite | FileShare.Delete)) { }
    }
    internal bool Receive(string message)
    {
        string path = Path.Combine(DirectoryPath, message);
        try
        {
            if (!File.Exists(path)) return false;
            File.Delete(path);
            return true;
        }
        catch (IOException) { return false; }
        catch (UnauthorizedAccessException) { return false; }
    }
}

internal sealed class DesktopHost : ApplicationContext
{
    internal static readonly Uri DashboardUri = new Uri("http://localhost:8000/dashboard/");
    private const string HealthUrl = "http://127.0.0.1:8000/";
    private readonly string workspace;
    private readonly string logs;
    private readonly DesktopMailbox mailbox;
    private readonly NotifyIcon tray;
    private readonly Icon icon;
    private readonly System.Windows.Forms.Timer timer;
    private readonly HttpClient client;
    private DashboardWindow dashboard;
    private BackendProcess backend;
    private bool initialized;
    private bool online;
    private bool checking;
    private bool exiting;
    private int launchAttempts;
    private DateTime nextCheck;
    private DateTime started;
    private DateTime exitDeadline;

    internal DesktopHost(string workspace, DesktopMailbox mailbox, bool openDashboard)
    {
        this.workspace = workspace;
        this.mailbox = mailbox;
        logs = Path.Combine(workspace, ".runtime", "logs");
        icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        tray = new NotifyIcon { Icon = icon, Text = "JARVIS V12.1", Visible = true };
        var menu = new ContextMenuStrip();
        menu.Items.Add("Open Dashboard", null, (s, e) => ShowDashboard());
        menu.Items.Add("Wake Up", null, (s, e) => Send("desktop-wake"));
        menu.Items.Add("Sleep", null, (s, e) => Send("desktop-sleep"));
        menu.Items.Add("Privacy Mode", null, (s, e) => Send("desktop-privacy"));
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Exit", null, (s, e) => RequestExit());
        tray.ContextMenuStrip = menu;
        tray.DoubleClick += (s, e) => ShowDashboard();
        client = new HttpClient(new HttpClientHandler { UseProxy = false, AllowAutoRedirect = false });
        client.Timeout = TimeSpan.FromSeconds(2);
        timer = new System.Windows.Forms.Timer { Interval = 500 };
        timer.Tick += Tick;
        SystemEvents.SessionEnding += SessionEnding;
        SystemEvents.PowerModeChanged += PowerChanged;
        Log("Native tray started.");
        if (openDashboard) ShowDashboard();
        timer.Start();
    }

    private void Log(string message)
    {
        try
        {
            Directory.CreateDirectory(logs);
            var log = new FileInfo(Path.Combine(logs, "native-desktop.log"));
            if (log.Exists && log.Length > 262144) File.Delete(log.FullName);
            File.AppendAllText(log.FullName, DateTimeOffset.Now.ToString("o") + " " + message + Environment.NewLine);
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    private void Send(string message)
    {
        try { mailbox.Send(message); }
        catch (IOException) { Log("Could not write the local service control."); }
        catch (UnauthorizedAccessException) { Log("Local service control access denied."); }
    }

    private void SessionEnding(object sender, SessionEndingEventArgs args) { Send("desktop-exit"); }
    private void PowerChanged(object sender, PowerModeChangedEventArgs args)
    {
        if (args.Mode == PowerModes.Resume) Log("Windows resumed.");
    }

    private void ShowDashboard()
    {
        if (exiting) return;
        if (dashboard == null || dashboard.IsDisposed)
            dashboard = new DashboardWindow(icon, Path.Combine(workspace, ".runtime", "webview2-profile"), Log);
        if (online) dashboard.DisplayDashboard();
        else dashboard.DisplayStatus("Starting local JARVIS services…");
        dashboard.Show();
        if (dashboard.WindowState == FormWindowState.Minimized) dashboard.WindowState = FormWindowState.Normal;
        dashboard.Activate();
    }

    private void RequestExit()
    {
        if (exiting) return;
        exiting = true;
        exitDeadline = DateTime.UtcNow.AddSeconds(6);
        Send("desktop-exit");
        if (dashboard != null) dashboard.Hide();
    }

    private void StopBackend()
    {
        if (backend == null) return;
        backend.Dispose();
        backend = null;
        online = false;
    }

    private async void Tick(object sender, EventArgs args)
    {
        if (mailbox.Receive("assistant-exit"))
        {
            exiting = true;
            exitDeadline = DateTime.UtcNow.AddSeconds(5);
            if (dashboard != null) dashboard.Hide();
        }
        if (exiting)
        {
            if (backend == null || backend.HasExited || DateTime.UtcNow >= exitDeadline)
            {
                mailbox.Receive("desktop-exit");
                ExitThread();
            }
            return;
        }
        if (mailbox.Receive("dashboard-show")) ShowDashboard();
        if (mailbox.Receive("dashboard-hide") && dashboard != null) dashboard.Hide();
        if (checking || DateTime.UtcNow < nextCheck) return;
        checking = true;
        try { await VerifyBackend(); }
        catch (Exception error) { Log("Local supervisor retry (" + error.GetType().Name + ")."); }
        finally { checking = false; }
    }

    private async Task VerifyBackend()
    {
        nextCheck = DateTime.UtcNow.AddSeconds(3);
        if (backend != null && backend.HasExited)
        {
            Log("Owned backend exited. Scheduling recovery.");
            StopBackend();
            if (dashboard != null) dashboard.DisplayStatus("Reconnecting to the local JARVIS service…");
            nextCheck = DateTime.UtcNow.AddSeconds(Math.Min(30, 2 * ++launchAttempts));
            return;
        }
        if (backend == null)
        {
            if (await PortOccupied())
            {
                if (exiting) return;
                tray.Text = "JARVIS: port 8000 occupied";
                if (dashboard != null) dashboard.DisplayStatus("Port 8000 is already in use. Exit the other service to continue.");
                return;
            }
            if (exiting) return;
            if (!initialized)
            {
                // A stale command cannot stop or wake a new Windows session.
                mailbox.Receive("desktop-exit");
                mailbox.Receive("desktop-wake");
                mailbox.Receive("desktop-sleep");
                mailbox.Receive("desktop-privacy");
                initialized = true;
            }
            string directory = Path.Combine(workspace, "backend");
            backend = BackendProcess.Start(
                Path.Combine(directory, ".venv", "Scripts", "python.exe"), "-B run_desktop.py", directory);
            started = DateTime.UtcNow;
            Log("Started the workspace backend.");
            return;
        }
        try
        {
            string result = await client.GetStringAsync(HealthUrl);
            if (exiting) return;
            if (result.IndexOf("\"version\":\"12.1.0\"", StringComparison.Ordinal) >= 0 &&
                result.IndexOf("\"assistant\":\"JARVIS\"", StringComparison.Ordinal) >= 0)
            {
                if (!online)
                {
                    Log("JARVIS V12.1 backend ready.");
                    if (dashboard != null && dashboard.Visible) dashboard.DisplayDashboard();
                }
                online = true;
                tray.Text = "JARVIS V12.1 - online";
                launchAttempts = 0;
                started = DateTime.UtcNow;
                return;
            }
        }
        catch (HttpRequestException) { }
        catch (TaskCanceledException) { }
        if (exiting || DateTime.UtcNow - started < TimeSpan.FromSeconds(40)) return;
        Log("Owned backend did not respond. Scheduling recovery.");
        StopBackend();
        if (dashboard != null) dashboard.DisplayStatus("Recovering the local JARVIS service…");
        nextCheck = DateTime.UtcNow.AddSeconds(Math.Min(30, 2 * ++launchAttempts));
    }

    private static async Task<bool> PortOccupied()
    {
        using (var probe = new System.Net.Sockets.TcpClient())
        {
            try
            {
                var connection = probe.ConnectAsync(System.Net.IPAddress.Loopback, 8000);
                if (await Task.WhenAny(connection, Task.Delay(500)) != connection) return true;
                await connection;
                return probe.Connected;
            }
            catch (System.Net.Sockets.SocketException) { return false; }
        }
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            exiting = true;
            timer.Stop();
            timer.Dispose();
            SystemEvents.SessionEnding -= SessionEnding;
            SystemEvents.PowerModeChanged -= PowerChanged;
            tray.Visible = false;
            tray.ContextMenuStrip.Dispose();
            tray.Dispose();
            if (dashboard != null) dashboard.Dispose();
            icon.Dispose();
            StopBackend();
            client.Dispose();
        }
        base.Dispose(disposing);
    }
}

internal sealed class DashboardWindow : Form
{
    private readonly string profile;
    private readonly Action<string> log;
    private readonly Label status;
    private WebView2 webview;

    internal DashboardWindow(Icon icon, string profile, Action<string> log)
    {
        this.profile = profile;
        this.log = log;
        Text = "JARVIS V12.1 · Ambient Personal Intelligence";
        Icon = icon;
        StartPosition = FormStartPosition.CenterScreen;
        Size = new Size(1320, 880);
        MinimumSize = new Size(380, 420);
        BackColor = Color.FromArgb(8, 15, 28);
        status = new Label { Dock = DockStyle.Fill, ForeColor = Color.FromArgb(166, 226, 247),
            TextAlign = ContentAlignment.MiddleCenter, Font = new Font("Segoe UI", 13) };
        Controls.Add(status);
    }

    protected override void OnFormClosing(FormClosingEventArgs args)
    {
        if (args.CloseReason == CloseReason.UserClosing)
        {
            args.Cancel = true;
            Hide();
            log("Dashboard hidden; tray and service remain active.");
        }
        base.OnFormClosing(args);
    }

    internal void DisplayStatus(string text)
    {
        status.Text = text;
        status.BringToFront();
    }

    internal async void DisplayDashboard()
    {
        if (webview != null)
        {
            if (webview.CoreWebView2 != null)
            {
                bool retry = Controls.GetChildIndex(status) == 0;
                webview.BringToFront();
                if (webview.Source == null) webview.Source = DesktopHost.DashboardUri;
                else if (retry) webview.Reload();
            }
            return;
        }
        var view = new WebView2 { Dock = DockStyle.Fill };
        webview = view;
        Controls.Add(view);
        try
        {
            Directory.CreateDirectory(profile);
            var environment = await CoreWebView2Environment.CreateAsync(null, profile);
            if (IsDisposed || webview != view) return;
            await view.EnsureCoreWebView2Async(environment);
            if (IsDisposed || webview != view) return;
            var core = view.CoreWebView2;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.AreHostObjectsAllowed = false;
            core.NavigationStarting += (s, e) => { e.Cancel = !DashboardPage(e.Uri); };
            core.NewWindowRequested += (s, e) =>
            {
                e.Handled = true;
                Uri uri;
                if (e.IsUserInitiated && Uri.TryCreate(e.Uri, UriKind.Absolute, out uri) && uri.Scheme == Uri.UriSchemeHttps)
                {
                    try { Process.Start(new ProcessStartInfo(uri.AbsoluteUri) { UseShellExecute = true }); }
                    catch (System.ComponentModel.Win32Exception) { }
                }
            };
            core.WindowCloseRequested += (s, e) => Hide();
            core.ProcessFailed += (s, e) =>
            {
                if (e.ProcessFailedKind != CoreWebView2ProcessFailedKind.BrowserProcessExited &&
                    e.ProcessFailedKind != CoreWebView2ProcessFailedKind.RenderProcessExited) return;
                BeginInvoke(new Action(() =>
                {
                    if (view != webview || IsDisposed) return;
                    webview = null;
                    view.Dispose();
                    DisplayStatus("Reconnecting the dashboard…");
                    DisplayDashboard();
                }));
            };
            core.NavigationCompleted += (s, e) =>
            {
                if (e.IsSuccess)
                {
                    view.BringToFront();
                    log("Embedded production dashboard loaded.");
                }
                else DisplayStatus("Could not load the local dashboard. Reopen it from the tray to retry.");
            };
            core.Navigate(DesktopHost.DashboardUri.AbsoluteUri);
        }
        catch (Exception error)
        {
            log("WebView2 initialization failed (" + error.GetType().Name + ").");
            if (IsDisposed) return;
            view.Dispose();
            if (webview == view) webview = null;
            DisplayStatus("Microsoft Edge WebView2 Runtime is required to display the dashboard.");
        }
    }

    private static bool DashboardPage(string value)
    {
        Uri uri;
        return Uri.TryCreate(value, UriKind.Absolute, out uri) && uri.Scheme == Uri.UriSchemeHttp &&
            uri.Host == "localhost" && uri.Port == 8000 &&
            uri.AbsolutePath.StartsWith("/dashboard/", StringComparison.Ordinal);
    }
}

internal sealed class BackendProcess : IDisposable
{
    private IntPtr job;
    private readonly Process process;

    private BackendProcess(IntPtr job, Process process)
    {
        this.job = job;
        this.process = process;
    }

    internal bool HasExited { get { return process.HasExited; } }

    internal static BackendProcess Start(string exe, string args, string directory)
    {
        if (!File.Exists(exe)) throw new FileNotFoundException("Workspace Python environment missing.");
        IntPtr job = CreateJobObject(IntPtr.Zero, null);
        if (job == IntPtr.Zero) throw new System.ComponentModel.Win32Exception();
        var limit = new JobLimit();
        limit.Basic.Flags = 0x2000; // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        int size = Marshal.SizeOf(limit);
        IntPtr memory = Marshal.AllocHGlobal(size);
        try
        {
            Marshal.StructureToPtr(limit, memory, false);
            if (!SetInformationJobObject(job, 9, memory, (uint)size))
                throw new System.ComponentModel.Win32Exception();
            var startup = new StartupInfo { Size = Marshal.SizeOf(typeof(StartupInfo)) };
            ProcessInfo child;
            var command = new System.Text.StringBuilder("\"" + exe + "\" " + args);
            const uint createSuspendedWithoutConsole = 0x08000004;
            if (!CreateProcess(exe, command, IntPtr.Zero, IntPtr.Zero, false,
                               createSuspendedWithoutConsole, IntPtr.Zero, directory, ref startup, out child))
                throw new System.ComponentModel.Win32Exception();
            try
            {
                if (!AssignProcessToJobObject(job, child.Process))
                {
                    int error = Marshal.GetLastWin32Error();
                    TerminateProcess(child.Process, 1);
                    throw new System.ComponentModel.Win32Exception(error);
                }
                Process process = Process.GetProcessById(child.ProcessId);
                if (ResumeThread(child.Thread) == uint.MaxValue)
                {
                    process.Dispose();
                    throw new System.ComponentModel.Win32Exception();
                }
                var owned = new BackendProcess(job, process);
                job = IntPtr.Zero;
                return owned;
            }
            finally
            {
                CloseHandle(child.Thread);
                CloseHandle(child.Process);
            }
        }
        finally
        {
            Marshal.FreeHGlobal(memory);
            if (job != IntPtr.Zero) CloseHandle(job);
        }
    }

    public void Dispose()
    {
        if (job == IntPtr.Zero) return;
        CloseHandle(job);
        job = IntPtr.Zero;
        process.Dispose();
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct BasicLimit
    {
        public long PerProcessTime, PerJobTime;
        public uint Flags;
        public UIntPtr MinimumWorkingSet, MaximumWorkingSet;
        public uint ActiveProcessLimit;
        public UIntPtr Affinity;
        public uint PriorityClass, SchedulingClass;
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct Counters { public ulong A, B, C, D, E, F; }
    [StructLayout(LayoutKind.Sequential)]
    private struct JobLimit
    {
        public BasicLimit Basic;
        public Counters Io;
        public UIntPtr ProcessMemory, JobMemory, PeakProcessMemory, PeakJobMemory;
    }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct StartupInfo
    {
        public int Size;
        public string Reserved, Desktop, Title;
        public uint X, Y, XSize, YSize, XChars, YChars, Fill, Flags;
        public ushort Show, ReservedCount;
        public IntPtr ReservedData, Input, Output, Error;
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct ProcessInfo
    {
        public IntPtr Process, Thread;
        public int ProcessId, ThreadId;
    }
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern IntPtr CreateJobObject(IntPtr attributes, string name);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool SetInformationJobObject(IntPtr job, int type, IntPtr data, uint length);
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool CreateProcess(string app, System.Text.StringBuilder command, IntPtr processAttributes,
        IntPtr threadAttributes, bool inherit, uint flags, IntPtr environment, string workingDirectory,
        ref StartupInfo startup, out ProcessInfo process);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern uint ResumeThread(IntPtr thread);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool TerminateProcess(IntPtr process, uint exitCode);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool CloseHandle(IntPtr handle);
}
