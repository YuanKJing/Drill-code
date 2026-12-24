"""Guard for program code the inner-loop service runs on the agent's behalf (service.py, search.py workers).

The service executes the agent's blocks (spec.json + ground/verify/primitives/costs.py in its workspace) in our own
process, outside the agent's sandbox. ``install(workspace)`` makes that code run under a policy, enforced by a CPython
audit hook (which cannot be removed once added) and a wrapper of ``builtins.__import__``:

- **Attribution.** An audited operation is the program's when, walking the stack from the operation outwards, a frame
  of code from a file under the workspace comes before a *gateway* frame. A gateway is the frame of a
  ``runtime._gw_robot`` generator that our runtime created and ``authorize()``d: the only path from program code into
  the real robot (the simulator), which lives in that frame alone (reachable only through ``gi_frame``, refused).
  Everything our runtime, search and the simulator do outside program calls, or inside a gateway, is not restricted.
- **Files (a).** The program may open, list and change files under its workspace, and read (only) the Python
  installation it runs on (``sys.prefix``: the standard library and site-packages) and the newstruct runtime core
  (``motion``, ``robot``, ``runtime``, ``library``). Nothing else: no file under /home/ywang/rax outside the workspace,
  /home/ywang/rapid_port, the DexJoCo sources, the RAX checkout, the session's operator files.
- **Imports (b).** Never ``dexjoco*``, ``mujoco*``, ``dexjoco_openpi_client``, gym(nasium), RAX ``services``/``harness``,
  ``ctypes``, or a ``newstruct`` module other than the core (``newstruct.sim``, ``.search``, ``.bridge.*``,
  ``.service``, ``.guard``, ``.brief`` ...), directly or through a library, loaded or not. A block's own ``import``
  statements are further limited to ``ALLOWED_DIRECT`` (numpy, scipy, the plain standard-library modules, PIL, cv2,
  the newstruct core).
- **No escape hatches.** No subprocesses, os.system, fork/exec, sockets, ctypes, environment changes, tracing or
  profiling hooks, new audit hooks, frame objects (``sys._getframe``, ``inspect``, ``traceback`` frame walks,
  ``tb_frame``/``gi_frame``), ``gc`` object walks, code-object access or construction, or compiling source text
  (``exec``/``eval``/``compile`` of strings; ``namedtuple``/``dataclass`` still work).
- **Robot (c).** ``runtime.robot_view`` hands the blocks a view with only ``state step move hold world remaining ended
  complete cmd`` (+ ``observe calibration frame`` when deployed); arguments are converted to plain arrays, and the
  gateway accepts only those (exact types, allowed operations) before anything reaches the real robot; ``cmd`` is a
  copy. Program code also cannot rebind attributes of loaded modules (``numpy.asarray = ...``).

Violations raise ``PermissionError("newstruct guard: ...")``, which the service returns in its reply.

Known limits (CPython audit hooks do not see attribute access): program code can still reach every loaded module
by plain attribute chains (``os.sys.modules[...]``, ``pathlib.os.sys`` ...) and read their classes, functions,
docstrings and module constants (not their source: open and ``__code__`` are refused; a Sim cannot be constructed).
Class attributes are not audited, so it can rebind methods of our or the simulator's classes (``SomeClass.method =
...``); a rebound method then runs inside a gateway with our rights (module attributes are guarded, classes cannot
be). Rebinding through ``vars()``/``__dict__``/``__globals__`` and closure cells is unaudited too. File reads done
in C by an extension module (``cv2.imread``; a loaded ``mujoco``'s XML loader) are not audited. Full isolation needs
the blocks in a separate sandboxed process.
"""
from __future__ import annotations

import builtins
import os
import sys
import threading
import types

import numpy as np

ALLOWED_DIRECT = frozenset({
    "numpy", "scipy", "math", "cmath", "json", "itertools", "functools", "collections", "dataclasses", "typing",
    "copy", "random", "statistics", "enum", "abc", "re", "operator", "heapq", "bisect", "string", "time", "os",
    "pathlib", "warnings", "decimal", "fractions", "numbers", "textwrap", "__future__", "PIL", "cv2", "newstruct"})
NEWSTRUCT_CORE = frozenset({"newstruct", "newstruct.motion", "newstruct.robot", "newstruct.runtime", "newstruct.library"})
DENIED_ROOTS = frozenset({"dexjoco", "mujoco", "dexjoco_openpi_client", "openpi_client", "gymnasium", "gym", "services",
                          "harness", "ctypes", "_ctypes", "glfw", "OpenGL"})
# Events denied outright when the program causes them.
DENY = frozenset({
    "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty", "os.kill",
    "os.killpg", "os.startfile", "pty.spawn", "os.putenv", "os.unsetenv", "os.chdir", "os.fchdir",
    "ctypes.dlopen", "ctypes.dlsym", "ctypes.dlsym/handle", "ctypes.cdata", "ctypes.cdata/buffer", "ctypes.addressof",
    "ctypes.string_at", "ctypes.wstring_at", "ctypes.call_function", "ctypes.get_errno", "ctypes.set_errno",
    "socket.__new__", "socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg", "socket.getaddrinfo",
    "socket.gethostbyname", "urllib.Request", "http.client.connect", "ftplib.connect", "smtplib.connect",
    "sys.settrace", "sys.setprofile", "sys._current_frames", "sys._current_exceptions", "sys.unraisablehook",
    "gc.get_objects", "gc.get_referrers", "gc.get_referents", "code.__new__", "function.__new__", "builtins.input", "builtins.breakpoint", "pickle.find_class",
    "mmap.__new__", "resource.setrlimit", "resource.prlimit", "sqlite3.connect", "tempfile.mkstemp",
    "tempfile.mkdtemp", "shutil.unpack_archive", "shutil.make_archive", "fcntl.fcntl", "fcntl.ioctl", "fcntl.flock",
    "fcntl.lockf", "os.setxattr", "os.removexattr", "os.listxattr", "os.getxattr", "signal.pthread_kill",
    "sys.set_asyncgen_hooks_firstiter", "sys.set_asyncgen_hooks_finalizer"})
# Attributes whose assignment (audited as object.__setattr__) would rewrite code we run.
SETATTR_DENIED = frozenset({"__code__", "__defaults__", "__kwdefaults__", "__bases__", "__class__", "__dict__"})
# Events whose path arguments must all lie in the workspace.
PATH_WRITE = frozenset({"os.remove", "os.rmdir", "os.mkdir", "os.rename", "os.symlink", "os.link", "os.truncate",
                        "os.chmod", "os.chown", "os.utime", "os.chflags", "os.lchflags", "os.mkfifo", "os.mknod",
                        "shutil.rmtree", "shutil.copyfile", "shutil.copymode", "shutil.copystat", "shutil.move",
                        "shutil.chown", "shutil.copytree"})
IMPORTLIB = ("<frozen importlib._bootstrap", )
ALLOWED_DIRECT_MODULES = frozenset({"posixpath"})  # what os.path is
# Standard-library callers that may compile generated code or look at their caller's frame for themselves (and
# scipy.stats, which compiles each distribution's argument parser when a frozen distribution like norm(1, 2) is made).
COMPILE_OK = ("collections/__init__.py", "dataclasses.py", "typing.py", "scipy/stats/_distn_infrastructure.py")
# Allowed modules whose own import does what program code may not (cv2 execs its config files and sets PATH /
# LD_LIBRARY_PATH; scipy's subpackages load ctypes and exec generated wrappers, e.g. scipy.optimize._nonlin; PIL.Image
# sets __defaults__): imported by install() before the hook, so a program's import finds them loaded.
PRELOAD = ("cv2", "PIL.Image", "scipy.cluster", "scipy.constants", "scipy.fft", "scipy.integrate", "scipy.interpolate",
           "scipy.io", "scipy.linalg", "scipy.ndimage", "scipy.optimize", "scipy.signal", "scipy.sparse",
           "scipy.sparse.csgraph", "scipy.sparse.linalg", "scipy.spatial", "scipy.spatial.transform", "scipy.special",
           "scipy.stats")
GETFRAME_OK = ("collections/__init__.py", "enum.py", "typing.py")
FRAME_HELPERS = ("/inspect.py", "/traceback.py")
FRAME_ATTRS = frozenset({"tb_frame", "gi_frame", "cr_frame", "ag_frame"})

_installed = None


class GuardError(PermissionError):
    pass


def _deny(what):
    raise GuardError(f"newstruct guard: {what} is not allowed in program code (the simulator service runs the "
                     f"program's blocks with access to their workspace and numpy/scipy only)")


def _name_denied(name: str) -> bool:
    root = name.partition(".")[0]
    if root in DENIED_ROOTS:
        return True
    return root == "newstruct" and name not in NEWSTRUCT_CORE


def install(workspace):
    """Install the guard for programs under ``workspace`` in this process (idempotent for the same workspace)."""
    global _installed, authorize, protect_modules
    ws = os.path.realpath(os.fspath(workspace))
    if _installed is not None:
        if _installed != ws:
            raise RuntimeError(f"guard already installed for {_installed}")
        return
    for name in PRELOAD:
        try:
            __import__(name)
        except Exception as e:  # not installed here: a program's import then fails as it would anyway
            print(f"newstruct guard: preload of {name} failed: {type(e).__name__}: {e}", file=sys.stderr)
    import weakref
    gateways = weakref.WeakValueDictionary()  # id(frame) -> the runtime's robot gateway generator owning that frame
    ws_prefix = ws + os.sep
    here = os.path.dirname(os.path.realpath(__file__))
    read_roots = tuple(sorted({os.path.realpath(p) + os.sep for p in (sys.prefix, sys.base_prefix, sys.exec_prefix)}))
    core_files = frozenset(os.path.join(here, f) for f in ("__init__.py", "motion.py", "robot.py", "runtime.py",
                                                           "library.py"))
    import importlib.util
    read_exact = frozenset({"/dev/null", "/dev/urandom"}) | core_files | frozenset(
        importlib.util.cache_from_source(f) for f in core_files)
    local = threading.local()
    path_types = (str, bytes)
    import pathlib
    pure_paths = (pathlib.PosixPath, pathlib.PurePosixPath)

    def program_frame(frame):
        """The program frame that owns an operation started at ``frame``, or None (ours, or inside a gateway)."""
        f = frame
        while f is not None:
            gate = gateways.get(id(f))
            if gate is not None and gate.gi_frame is f:
                return None
            if f.f_code.co_filename.startswith(ws_prefix):
                return f
            f = f.f_back
        return None

    def real(path):
        t = type(path)
        if t in pure_paths:
            path = str(path)
        elif t not in path_types:
            return None  # a file descriptor or another object: refused (never call program code from here)
        if isinstance(path, bytes):
            path = os.fsdecode(path)
        return os.path.realpath(os.path.join(os.getcwd(), path))

    def in_ws(p):
        return p is not None and (p == ws or p.startswith(ws_prefix))

    def readable(p):
        return in_ws(p) or (p is not None and (p in read_exact or p.startswith(read_roots)))

    def writes(mode, flags):
        if isinstance(mode, str):
            return any(c in mode for c in "wax+")
        if isinstance(flags, int):
            return bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        return True

    def hook(event, args):
        if getattr(local, "busy", False):
            return
        if not (event in DENY or event in PATH_WRITE or event in HANDLED):
            return
        local.busy = True
        try:
            try:
                caller = sys._getframe(1)
            except ValueError:  # an event with no Python caller (interpreter shutdown): no program code involved
                return
            prog = program_frame(caller)
            if prog is None:
                return
            src = caller.f_code.co_filename
            if event == "open":
                path, mode, flags = (tuple(args) + (None, None, None))[:3]
                p = real(path)
                if in_ws(p) or (readable(p) and not writes(mode, flags)):
                    return
                _deny(f"opening {path!r}" if isinstance(path, (str, bytes)) else f"opening {type(path).__name__}")
            if event in ("os.listdir", "os.scandir"):
                if src.startswith(IMPORTLIB):
                    return  # the import system scanning sys.path
                path = args[0] if args else None
                p = real(path if path is not None else ".")
                if readable(p):
                    return
                _deny(f"listing {path!r}")
            if event in PATH_WRITE:
                if all(in_ws(real(a)) for a in args if isinstance(a, (str, bytes)) or type(a) in pure_paths):
                    return
                _deny(f"{event}{tuple(a for a in args if isinstance(a, (str, bytes)))}")
            if event == "import":
                if _name_denied(str(args[0])):
                    _deny(f"importing {args[0]}")
                return
            if event == "compile":
                if src.startswith(IMPORTLIB) or (src.endswith(COMPILE_OK) and not src.startswith(ws_prefix)):
                    return
                _deny("compiling source text (exec/eval/compile)")
            if event == "marshal.loads" or event == "marshal.load":
                if src.startswith(IMPORTLIB):
                    return
                _deny("marshal")
            if event == "sys._getframe":
                if src.endswith(GETFRAME_OK) and not src.startswith(ws_prefix):
                    return
                _deny("frame access (sys._getframe / inspect)")
            if event == "object.__getattr__":  # __code__ of functions, frames of tracebacks and generators
                name = args[1] if len(args) > 1 else "?"
                if src.startswith(ws_prefix) or (name in FRAME_ATTRS and src.endswith(FRAME_HELPERS)):
                    _deny(f"reading .{name}")
                return
            if event in ("object.__setattr__", "object.__delattr__"):
                target, name = (tuple(args) + (None, None))[:2]
                if name in SETATTR_DENIED:
                    _deny(f"setting .{name}")
                if src.startswith(ws_prefix) and not own(target):
                    _deny(f"changing {getattr(target, '__name__', type(target).__name__)}.{name}")
                return
            if event == "sys.addaudithook":
                raise RuntimeError("newstruct guard: no new audit hooks")  # suppressed by CPython: hook not added
            if event in DENY:
                _deny(event)
        finally:
            local.busy = False

    HANDLED = frozenset({"open", "os.listdir", "os.scandir", "import", "compile", "marshal.loads", "marshal.load",
                         "sys._getframe", "object.__getattr__", "object.__setattr__", "object.__delattr__",
                         "sys.addaudithook"})

    def caller_program(depth):
        """program_frame() of our caller's caller, with the hook quiet while we look at the stack ourselves."""
        busy = getattr(local, "busy", False)
        local.busy = True
        try:
            return program_frame(sys._getframe(depth + 1))
        finally:
            local.busy = busy
    original_import = builtins.__import__

    def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 0 and not fromlist and not _name_denied(name) and name.partition(".")[0] in ALLOWED_DIRECT:
            fast = True  # an allowed name for anyone
        else:
            fast = False
        if fast:
            return original_import(name, globals, locals, fromlist, level)
        file = globals.get("__file__") if isinstance(globals, dict) else None
        direct = isinstance(file, str) and file.startswith(ws_prefix)
        if not direct and not isinstance(globals, dict):
            direct = caller_program(1) is not None
        absolute = name
        if level:
            package = (globals or {}).get("__package__") or ""
            absolute = ".".join(package.split(".")[:len(package.split(".")) - level + 1] + ([name] if name else []))
        if direct:
            root = absolute.partition(".")[0]
            if (root not in ALLOWED_DIRECT and absolute not in ALLOWED_DIRECT_MODULES) or _name_denied(absolute):
                _deny(f"importing {absolute} (allowed: {', '.join(sorted(ALLOWED_DIRECT))}; newstruct: "
                      f"{', '.join(sorted(NEWSTRUCT_CORE))})")
        elif _name_denied(absolute) and caller_program(1) is not None:
            _deny(f"importing {absolute}")
        module = original_import(name, globals, locals, fromlist, level)
        if direct and fromlist:
            for item in fromlist:
                value = module.__dict__.get(item) if isinstance(item, str) else None
                if isinstance(value, types.ModuleType) and value.__name__ not in ALLOWED_DIRECT_MODULES and (
                        value.__name__.partition(".")[0] not in ALLOWED_DIRECT or _name_denied(value.__name__)):
                    _deny(f"importing {value.__name__} (as {absolute}.{item})")
        return module

    def own(target):
        """A class or function of the program itself (defined in one of its block modules)."""
        if isinstance(target, type):
            module = vars(target).get("__module__")
        elif type(target) is types.FunctionType:
            module = target.__module__
        else:
            return False
        return type(module) is str and module.startswith("nsprog_")

    class GuardedModule(types.ModuleType):
        """Modules of the process: program code cannot rebind their attributes (monkeypatching what we run)."""
        __slots__ = ()

        def __setattr__(self, name, value):
            if caller_program(1) is not None and direct_caller(1):
                _deny(f"changing {types.ModuleType.__getattribute__(self, '__name__')}.{name}")
            types.ModuleType.__setattr__(self, name, value)

        def __delattr__(self, name):
            if caller_program(1) is not None and direct_caller(1):
                _deny(f"deleting {types.ModuleType.__getattribute__(self, '__name__')}.{name}")
            types.ModuleType.__delattr__(self, name)

    def direct_caller(depth):
        busy = getattr(local, "busy", False)
        local.busy = True
        try:
            return sys._getframe(depth + 1).f_code.co_filename.startswith(ws_prefix)
        finally:
            local.busy = busy

    def _protect():
        """Give every loaded module (but the program's own) the guarded module class; call again after imports."""
        if caller_program(1) is not None:
            _deny("protect_modules")
        for name, module in list(sys.modules.items()):
            if type(module) is types.ModuleType and not name.startswith("nsprog_"):
                try:
                    module.__class__ = GuardedModule
                except TypeError:
                    pass

    def _authorize(gate):
        """Make a robot gateway generator (runtime._gw_robot) of our runtime a gateway; refused to program code."""
        if caller_program(1) is not None:
            _deny("authorizing a gateway")
        if type(gate) is not types.GeneratorType or gate.gi_code.co_name != "_gw_robot":
            raise TypeError("not a robot gateway")
        gateways[id(gate.gi_frame)] = gate

    original_start = threading.Thread.start

    def guarded_start(self):
        if caller_program(1) is not None:
            _deny("starting a thread")
        return original_start(self)

    sys.addaudithook(hook)
    builtins.__import__ = guarded_import
    threading.Thread.start = guarded_start
    authorize, protect_modules = _authorize, _protect
    _installed = ws
    _protect()


def installed():
    return _installed


def authorize(gate):  # replaced by install()
    raise RuntimeError("guard not installed")


def protect_modules():  # replaced by install()
    raise RuntimeError("guard not installed")


def plain(value, what="value", depth=0):
    """A copy of ``value`` made only of JSON-like types and numpy arrays/scalars, checked by exact type (no program
    method is ever called); anything else raises TypeError."""
    if depth > 20:
        raise TypeError(f"{what}: nested too deeply")
    t = type(value)
    if value is None or t in (bool, int, float, str):
        return value
    if t in _NP_SCALARS:
        return value.item()
    if t is np.ndarray:
        if value.dtype.kind not in "biuf":
            raise TypeError(f"{what}: arrays must be numeric")
        return value.copy()
    if t is list or t is tuple:
        return t(plain(v, what, depth + 1) for v in value)
    if t is dict:
        out = {}
        for k, v in value.items():
            if type(k) is not str:
                raise TypeError(f"{what}: dict keys must be str")
            out[k] = plain(v, what, depth + 1)
        return out
    raise TypeError(f"{what}: {t.__name__} is not allowed (use numbers, strings, lists, dicts and numpy arrays)")


_NP_SCALARS = frozenset(t for t in set(np.sctypeDict.values()) if issubclass(t, np.generic) and t.__module__ == "numpy")


def check_block_callable(fn, program_dir, what):
    """A block's entry must be a plain function defined in the program's own files."""
    if type(fn) is not types.FunctionType:
        raise TypeError(f"{what} must be a function defined in the program (got {type(fn).__name__})")
    filename = os.path.realpath(fn.__code__.co_filename)
    if not filename.startswith(os.path.realpath(os.fspath(program_dir)) + os.sep):
        raise TypeError(f"{what} must be defined in the program's own files")
    return fn
