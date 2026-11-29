"""System memory and model-server memory, for the live status bar."""
import psutil


def snapshot(server_pid=None) -> dict:
    vm, sw = psutil.virtual_memory(), psutil.swap_memory()
    out = dict(ram_used_gb=(vm.total - vm.available) / (1024 ** 3), ram_total_gb=vm.total / (1024 ** 3), swap_used_gb=sw.used / (1024 ** 3),
               server_gb=None)
    if server_pid:
        try:
            p = psutil.Process(server_pid)
            rss = p.memory_info().rss + sum(c.memory_info().rss for c in p.children(recursive=True))
            out["server_gb"] = rss / (1024 ** 3)
        except (psutil.Error, OSError):
            pass
    return out
