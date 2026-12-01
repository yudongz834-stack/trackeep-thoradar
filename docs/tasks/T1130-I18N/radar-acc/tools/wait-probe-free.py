# Orchestrator: before starting a browser check, wait until no other probe browser is running (one browser check at a time).
# Asks probe-busy.ps1 every 20 seconds; gives up after the given number of minutes (then exits 3 and nothing is started).
# usage: E:/Python/python.exe wait-probe-free.py <minutes>
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
limit = time.time() + float(sys.argv[1]) * 60
waited = 0
while True:
    n = subprocess.run(['pwsh', '-NoProfile', '-File', 'D:/claude-tmp/T1130-I18N-BUILD/probe-busy.ps1'],
                       capture_output=True, text=True).stdout.strip()
    if n == '0':
        # a second look a few seconds later: two seats that both saw "free" at the same instant would otherwise both start
        time.sleep(4)
        n2 = subprocess.run(['pwsh', '-NoProfile', '-File', 'D:/claude-tmp/T1130-I18N-BUILD/probe-busy.ps1'],
                            capture_output=True, text=True).stdout.strip()
        if n2 == '0':
            print(f'no other probe browser running (looked twice) | waited {waited}s')
            sys.exit(0)
        n = n2
        waited += 4
    if time.time() > limit:
        print(f'still busy after {waited}s (count {n}); nothing started')
        sys.exit(3)
    time.sleep(20)
    waited += 20
