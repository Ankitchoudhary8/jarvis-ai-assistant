using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("JARVIS Setup")]
[assembly: AssemblyProduct("JARVIS Ambient Personal Intelligence")]
[assembly: AssemblyVersion("12.1.0.0")]

internal static class Setup
{
    internal const string StartupLink = "JARVIS V12.1.lnk";
    internal const string RelativeExe = @"desktop\bin\JARVIS.exe";

    [STAThread]
    private static int Main(string[] args)
    {
        bool quiet = args.Contains("--quiet");
        string root = Option(args, "--workspace") ?? FindWorkspace();
        string startup = Option(args, "--startup-dir") ?? Environment.GetFolderPath(Environment.SpecialFolder.Startup);
        if (root == null && !quiet)
        {
            using (var dialog = new FolderBrowserDialog { Description = "Select your existing JARVIS workspace." })
                if (dialog.ShowDialog() == DialogResult.OK) root = dialog.SelectedPath;
        }
        try
        {
            if (!Workspace(root)) throw new InvalidOperationException("Select the existing JARVIS workspace with its backend Python environments.");
            Mutex running;
            if (Mutex.TryOpenExisting(@"Local\JARVIS.V12.1.Desktop", out running))
            {
                running.Dispose();
                throw new InvalidOperationException("Choose Exit from the current JARVIS tray before upgrading.");
            }
            root = Path.GetFullPath(root);
            Deploy(root, startup);
            if (!args.Contains("--skip-launch"))
                Process.Start(new ProcessStartInfo(Path.Combine(root, RelativeExe)) { WorkingDirectory = root });
            return 0;
        }
        catch (Exception error)
        {
            if (!quiet) MessageBox.Show(error.Message, "JARVIS Setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    private static string Option(string[] args, string option)
    {
        int index = Array.IndexOf(args, option);
        return index >= 0 && index + 1 < args.Length ? args[index + 1] : null;
    }

    private static string FindWorkspace()
    {
        for (var directory = new DirectoryInfo(AppDomain.CurrentDomain.BaseDirectory); directory != null; directory = directory.Parent)
            if (Workspace(directory.FullName)) return directory.FullName;
        return Workspace(Environment.CurrentDirectory) ? Environment.CurrentDirectory : null;
    }

    private static bool Workspace(string root)
    {
        return !String.IsNullOrWhiteSpace(root) &&
            File.Exists(Path.Combine(root, "backend", "main.py")) &&
            File.Exists(Path.Combine(root, "backend", ".venv", "Scripts", "python.exe")) &&
            File.Exists(Path.Combine(root, "backend", ".ambient-venv", "Scripts", "python.exe"));
    }

    private static void Deploy(string root, string startup)
    {
        var backup = Path.Combine(root, ".backups", "v12.1-setup-" + DateTime.UtcNow.ToString("yyyyMMdd-HHmmss-fff"));
        var changes = new List<KeyValuePair<string, string>>();
        string destination = Path.Combine(Path.GetFullPath(startup), StartupLink);
        var legacy = new List<KeyValuePair<string, string>>();
        bool installedLink = false;
        try
        {
            using (Stream data = Assembly.GetExecutingAssembly().GetManifestResourceStream("JarvisRelease.zip"))
            using (var release = new ZipArchive(data, ZipArchiveMode.Read))
            {
                foreach (ZipArchiveEntry entry in release.Entries)
                {
                    var relative = entry.FullName.Replace('/', Path.DirectorySeparatorChar);
                    var path = Path.GetFullPath(Path.Combine(root, relative));
                    if (!path.StartsWith(root.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("Release contains an invalid workspace path.");
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    string copy = null;
                    if (File.Exists(path))
                    {
                        copy = Path.Combine(backup, "workspace", relative);
                        Directory.CreateDirectory(Path.GetDirectoryName(copy));
                        File.Copy(path, copy);
                    }
                    var temporary = path + "." + Guid.NewGuid().ToString("N") + ".install";
                    try
                    {
                        entry.ExtractToFile(temporary);
                        if (File.Exists(path)) File.Replace(temporary, path, null);
                        else File.Move(temporary, path);
                    }
                    finally { if (File.Exists(temporary)) File.Delete(temporary); }
                    changes.Add(new KeyValuePair<string, string>(path, copy));
                }
            }
            var shellType = Type.GetTypeFromProgID("WScript.Shell", true);
            dynamic shell = Activator.CreateInstance(shellType);
            var previous = new List<string>();
            Directory.CreateDirectory(startup);
            foreach (string existing in Directory.GetFiles(startup, "*JARVIS*.lnk"))
            {
                dynamic link = shell.CreateShortcut(existing);
                string target = link.TargetPath;
                string arguments = link.Arguments;
                string working = link.WorkingDirectory;
                string expected = Path.Combine(root, RelativeExe);
                bool sameTarget = String.Equals(target, expected, StringComparison.OrdinalIgnoreCase);
                bool workspaceLegacy = String.Equals(working.TrimEnd('\\'), root.TrimEnd('\\'), StringComparison.OrdinalIgnoreCase) &&
                    (String.Equals(target, Path.Combine(root, "Start-Jarvis.cmd"), StringComparison.OrdinalIgnoreCase) ||
                     (String.Equals(Path.GetFileName(target), "powershell.exe", StringComparison.OrdinalIgnoreCase) &&
                      arguments.IndexOf("-File \"" + Path.Combine(root, "Start-Jarvis.ps1") + "\"", StringComparison.OrdinalIgnoreCase) >= 0));
                if (String.Equals(existing, destination, StringComparison.OrdinalIgnoreCase) && !sameTarget && !workspaceLegacy)
                    throw new InvalidOperationException("The new Startup shortcut name is already occupied by another program.");
                if (sameTarget || workspaceLegacy) previous.Add(existing);
            }
            foreach (var existing in previous)
            {
                string path = Path.Combine(backup, "startup", Path.GetFileName(existing));
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                File.Copy(existing, path);
                legacy.Add(new KeyValuePair<string, string>(existing, path));
            }
            dynamic shortcut = shell.CreateShortcut(destination);
            shortcut.TargetPath = Path.Combine(root, RelativeExe);
            shortcut.Arguments = "--background";
            shortcut.WorkingDirectory = root;
            shortcut.IconLocation = shortcut.TargetPath + ",0";
            shortcut.Description = "Start JARVIS in the Windows tray";
            shortcut.Save();
            installedLink = true;
            foreach (string existing in previous)
                if (!String.Equals(existing, destination, StringComparison.OrdinalIgnoreCase)) File.Delete(existing);
        }
        catch
        {
            if (installedLink) File.Delete(destination);
            foreach (var link in legacy) File.Copy(link.Value, link.Key, true);
            changes.Reverse();
            foreach (var change in changes)
            {
                if (change.Value == null) File.Delete(change.Key);
                else File.Copy(change.Value, change.Key, true);
            }
            throw;
        }
    }
}
