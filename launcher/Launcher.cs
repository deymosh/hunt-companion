// "Hunt Companion.exe": Python inside a program of our own, so Task Manager, Startup apps and the
// taskbar show Hunt Companion and its icon instead of "Python". It runs from two places: the packaged app
// (<root>\this.exe, with its own Python in <root>\python) and a checkout (<root>\venv\Scripts). It does what pythonw.exe does (load
// python3XX.dll, call Py_Main with the same arguments), in this process: no python.exe is started.
// With no arguments it opens the app. Built by scripts\build_launcher.ps1 with the C# compiler that
// ships with Windows, so the code stays within C# 5.
using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;

static class Launcher
{
    const uint LOAD_WITH_ALTERED_SEARCH_PATH = 8;  // python3XX.dll finds vcruntime beside itself

    [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr LoadLibraryEx(string path, IntPtr reserved, uint flags);

    [DllImport("kernel32", CharSet = CharSet.Ansi, SetLastError = true)]
    static extern IntPtr GetProcAddress(IntPtr module, string name);

    [DllImport("user32", CharSet = CharSet.Unicode)]
    static extern int MessageBox(IntPtr owner, string text, string caption, uint type);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate int PyMain(int argc, IntPtr argv);

    // STA: an MTA main thread would make COM calls in Python code that ask for STA fail.
    [STAThread]
    static int Main(string[] args)
    {
        try
        {
            string exe = System.Reflection.Assembly.GetExecutingAssembly().Location;
            string here = Path.GetDirectoryName(exe);
            bool packaged = Directory.Exists(Path.Combine(here, "python"));
            string venv = Path.GetDirectoryName(here);  // in a checkout: <root>\venv
            if (args.Length == 0)
            {
                args = new[] { "-m", "hunt_companion", "app" };
                Directory.SetCurrentDirectory(packaged ? here : Path.GetDirectoryName(venv));  // -m looks in the working folder
            }
            return Run(PythonDll(packaged ? Path.Combine(here, "python") : VenvHome(venv)), new[] { exe }.Concat(args).ToArray());
        }
        catch (Exception e)
        {
            MessageBox(IntPtr.Zero, e.Message + "\n\nInstall Hunt Companion again, or run scripts\\setup.ps1 in a checkout.",
                       "Hunt Companion", 0x10);
            return 1;
        }
    }

    static string VenvHome(string venv)
    {
        // pyvenv.cfg names the Python the environment was made from: "home = C:\...\Python312"
        string cfg = File.ReadAllText(Path.Combine(venv, "pyvenv.cfg"));
        Match home = Regex.Match(cfg, @"^home\s*=\s*(.+?)\s*$", RegexOptions.Multiline);
        if (!home.Success) throw new InvalidOperationException("The Python environment has no home folder.");
        return home.Groups[1].Value;
    }

    static string PythonDll(string home)
    {
        string dll = Directory.GetFiles(home, "python3*.dll")
            .FirstOrDefault(f => Regex.IsMatch(Path.GetFileName(f), @"^python3\d+\.dll$", RegexOptions.IgnoreCase));
        if (dll == null) throw new FileNotFoundException("Python was not found in " + home + ".");
        return dll;
    }

    static int Run(string dll, string[] argv)
    {
        IntPtr module = LoadLibraryEx(dll, IntPtr.Zero, LOAD_WITH_ALTERED_SEARCH_PATH);
        IntPtr entry = module == IntPtr.Zero ? IntPtr.Zero : GetProcAddress(module, "Py_Main");
        if (entry == IntPtr.Zero) throw new InvalidOperationException("Python could not be loaded from " + dll + ".");
        IntPtr array = Marshal.AllocHGlobal(IntPtr.Size * (argv.Length + 1));  // lives as long as the process
        for (int i = 0; i < argv.Length; i++)
            Marshal.WriteIntPtr(array, i * IntPtr.Size, Marshal.StringToHGlobalUni(argv[i]));
        Marshal.WriteIntPtr(array, argv.Length * IntPtr.Size, IntPtr.Zero);
        return ((PyMain)Marshal.GetDelegateForFunctionPointer(entry, typeof(PyMain)))(argv.Length, array);
    }
}
