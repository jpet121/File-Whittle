"""Run each suite in a fresh process from the source directory."""
import os
import subprocess
import sys

checks = ['audit_test', 'test_regressions', 'test_repocheck', 'edges', 'reviewer .',
          'more .', 'stress', 'layout']
checks += ['windows_limits', 'windows_check'] if os.name == 'nt' else ['limits', 'linux_check']
failed = []
for name in checks:
    command = [sys.executable, '-B', '-m', *('tests.' + name).split()]
    if name.startswith('test_'):
        command[3:3] = ['unittest', '-v']
    print(command, flush=True)
    code = subprocess.call(command, timeout=300)
    print(name, 'exit', code, flush=True)
    if code:
        failed.append(name)
print('Failed:', failed)
sys.exit(bool(failed))
