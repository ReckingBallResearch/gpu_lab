/* GPU Lab's own program: it runs the Python inside the app. Being a program of its own, and not Python's, is what gives it
   its name and icon in the Dock, the taskbar and the list of what's running.

   Isolated: nothing about another Python on this computer (its settings, its libraries) can reach the app, and nothing is
   set that a tool the app starts would inherit. sys.executable is the real Python beside it, for the lab's own MCP server. */
#include <Python.h>

#ifdef _WIN32
#include <windows.h>
#define JOIN(to, a, b) swprintf(to, MAX_LONG, L"%ls%ls", a, b)
#define MAX_LONG 4096
#else
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdlib.h>
#include <string.h>
#endif

static int stop(PyStatus status, PyConfig *config) {
    PyConfig_Clear(config);
    Py_ExitStatusException(status);
    return 1;
}

#define TRY(call) do { status = (call); if (PyStatus_Exception(status)) return stop(status, &config); } while (0)

static PyStatus begin(PyConfig *config) {
    PyPreConfig before;
    PyPreConfig_InitIsolatedConfig(&before);
    before.utf8_mode = 1;
    PyStatus status = Py_PreInitialize(&before);
    PyConfig_InitIsolatedConfig(config);
    config->write_bytecode = 0; /* a file more in the app would break its seal, or be left behind by the uninstaller */
    config->install_signal_handlers = 1;
    return status;
}

#ifdef _WIN32
int wmain(int argc, wchar_t **argv) {
    static wchar_t home[MAX_LONG], python[MAX_LONG];
    PyConfig config;
    PyStatus status;
    DWORD length = GetModuleFileNameW(NULL, home, MAX_LONG);
    if (!length || length >= MAX_LONG) return 1;
    *wcsrchr(home, L'\\') = 0;
    JOIN(python, home, L"\\pythonw.exe");
    CreateMutexW(NULL, FALSE, L"GPULabApp"); /* held until it ends: the installer asks for it to be closed first */
    TRY(begin(&config));
    TRY(PyConfig_SetString(&config, &config.home, home));
    TRY(PyConfig_SetString(&config, &config.executable, python));
    TRY(PyConfig_SetString(&config, &config.run_module, L"gpulab"));
    TRY(PyConfig_SetArgv(&config, argc, argv));
#else
int main(int argc, char **argv) {
    char given[PATH_MAX], home[PATH_MAX], python[PATH_MAX + 16];
    uint32_t size = sizeof given;
    PyConfig config;
    PyStatus status;
    if (_NSGetExecutablePath(given, &size) || !realpath(given, home)) return 1;
    for (int up = 0; up < 2; up++) *strrchr(home, '/') = 0; /* GPU Lab.app/Contents */
    if (strlen(home) + sizeof "/Resources/python" > sizeof home) return 1;
    strcat(home, "/Resources/python");
    snprintf(python, sizeof python, "%s/bin/python3", home);
    TRY(begin(&config));
    TRY(PyConfig_SetBytesString(&config, &config.home, home));
    TRY(PyConfig_SetBytesString(&config, &config.executable, python));
    TRY(PyConfig_SetString(&config, &config.run_module, L"gpulab"));
    TRY(PyConfig_SetBytesArgv(&config, argc, argv));
#endif
    TRY(Py_InitializeFromConfig(&config));
    PyConfig_Clear(&config);
    return Py_RunMain();
}
