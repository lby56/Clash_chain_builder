// Two small .NET Framework entry points. Python and its libraries are external.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Windows.Forms;

class Launcher
{
#if DESKTOP
    static readonly bool Desktop = true;
#else
    static readonly bool Desktop = false;
#endif

    // Quote Windows argv entries without invoking cmd.exe (URLs may contain &, % etc.).
    static string Quote(string value)
    {
        var escaped = Regex.Replace(value, "(\\\\*)\"", "$1$1\\\"");
        return "\"" + Regex.Replace(escaped, "(\\\\+)$", "$1$1") + "\"";
    }

    static string Find(string exe)
    {
        foreach (string folder in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'))
        {
            string dir = folder.Trim().Trim('"');
            if (dir.Length == 0 || !Path.IsPathRooted(dir)) continue;
            // Avoid invoking the Microsoft Store's python.exe placeholder.
            if (dir.TrimEnd('\\').EndsWith(@"\Microsoft\WindowsApps", StringComparison.OrdinalIgnoreCase)) continue;
            string path = Path.Combine(dir, exe);
            if (File.Exists(path)) return path;
        }
        return null;
    }

    static int Main(string[] args)
    {
        try
        {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string script = Path.Combine(root, "scripts", "launch_windows.py");
            if (!File.Exists(script)) throw new Exception("请先完整解压 ZIP，并保留 scripts 目录。");
            string python = Find("python.exe");
            string prefix = "";
            if (python == null)
            {
                python = Find("py.exe");
                prefix = "-3 ";
            }
            if (python == null)
            {
                python = Find("uv.exe");
                prefix = "run --no-project --no-python-downloads --python \">=3.9,<3.15\" python ";
            }
            if (python == null) throw new Exception("未找到本机 Python。请安装 64 位 Python 3.12 并勾选 Add Python to PATH。");

            string mode = Desktop ? "desktop" : "console";
            var info = new ProcessStartInfo(python, prefix + "-I -B " + Quote(script) + " " + mode + " " +
                                            string.Join(" ", args.Select(Quote)));
            info.CreateNoWindow = Desktop;
            info.UseShellExecute = false;
            info.EnvironmentVariables["UV_PYTHON_DOWNLOADS"] = "never";
            info.EnvironmentVariables["PYTHON_MANAGER_AUTOMATIC_INSTALL"] = "false";
            using (var child = Process.Start(info))
            {
                child.WaitForExit();
                if (Desktop && child.ExitCode != 0)
                    throw new Exception("无法启动，请检查 Python 和网络，或在终端运行 chain-builder.exe gui 查看详情。");
                return child.ExitCode;
            }
        }
        catch (Exception error)
        {
            if (Desktop) MessageBox.Show(error.Message, "Clash Chain Builder", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            else Console.Error.WriteLine(error.Message);
            return 1;
        }
    }
}
