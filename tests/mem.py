import os
def peak():
    if os.name!='nt':
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    import ctypes as c
    mem=(c.c_size_t*9)()
    assert c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1),c.byref(mem),c.sizeof(mem))
    return mem[1]

