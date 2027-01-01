"""The running-process list, against the process that runs the tests."""
import subprocess
import sys
from pathlib import Path

from hunt_companion import processes


def test_names_lists_this_process_in_lower_case():
    got = processes.names()
    assert Path(sys.executable).name.lower() in got
    assert all(n == n.lower() for n in got)


def test_running_ignores_case_and_needs_the_whole_name():
    exe = Path(sys.executable).name
    assert processes.running(exe.upper())
    assert not processes.running(exe[:-1])


def test_stay_out_of_the_way_lowers_the_priority():
    code = ("import ctypes; from hunt_companion import processes; processes.stay_out_of_the_way();"
            "k = ctypes.WinDLL('kernel32'); k.GetCurrentProcess.restype = ctypes.c_void_p;"
            "k.GetPriorityClass.argtypes = [ctypes.c_void_p]; print(k.GetPriorityClass(k.GetCurrentProcess()))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                         cwd=Path(__file__).resolve().parent.parent)
    assert int(out.stdout) == subprocess.BELOW_NORMAL_PRIORITY_CLASS
