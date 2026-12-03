/*
 * Inspectr.exe  v1.5.3
 * Unofficial Windows desktop launcher for plottr-inspectr (QCoDeS).
 * https://github.com/Yeep112/inspectr-launcher   (MIT License)
 *
 *   Inspectr.exe                 start plottr-inspectr (no console window)
 *   Inspectr.exe "file.db"       start with this database (drag & drop works)
 *   Inspectr.exe --settings      settings window (environment, packages, updates,
 *                                .db file association)
 *   Inspectr.exe --choose-env    choose the Python/conda environment
 *                                (or hold Shift while starting Inspectr)
 *   Inspectr.exe --debug         start with a console window to see errors
 *   Inspectr.exe --install       Start menu / Desktop / Send-to shortcuts + Apps list
 *   Inspectr.exe --uninstall     remove them again
 *
 * The environment is found automatically on every computer:
 *   conda environments.txt, CONDA_EXE, registry, PATH, common install folders.
 * The choice is saved per computer in %LOCALAPPDATA%\Inspectr\settings.ini.
 */
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#define COBJMACROS
#include <windows.h>
#include <shellapi.h>
#include <shlobj.h>
#include <shobjidl.h>
#include <propsys.h>
#include <wchar.h>
#include <stdlib.h>

#define APP_NAME      L"Inspectr"
#define APP_VERSION   L"1.5.3"
#define APP_ID        L"Yeep.Inspectr"
#define UNINSTALL_KEY L"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Inspectr"
#define SETTINGS_KEY  L"Software\\Yeep\\Inspectr"
#define MAX_CANDIDATES 256
#define DB_PROGID     L"Yeep.Inspectr.db"

/* PKEY_AppUserModel_ID = {9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}, 5 */
static const PROPERTYKEY PKEY_AUMID = {
    {0x9F4C2855, 0x9F79, 0x4B39, {0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3}}, 5};

static wchar_t g_exe[MAX_PATH];
static wchar_t g_dir[MAX_PATH];
static wchar_t g_settings_dir[MAX_PATH];
static wchar_t g_ini[MAX_PATH];

static wchar_t g_cand[MAX_CANDIDATES][MAX_PATH];
static int g_ncand = 0;

/* ------------------------------------------------------------------ utils */
static void msg(const wchar_t *text, UINT flags) {
    MessageBoxW(NULL, text, APP_NAME, flags | MB_SETFOREGROUND);
}

static int file_exists(const wchar_t *p) {
    DWORD a = GetFileAttributesW(p);
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}

static int dir_exists(const wchar_t *p) {
    DWORD a = GetFileAttributesW(p);
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
}

static void strip_trailing_slash(wchar_t *p) {
    size_t n = wcslen(p);
    while (n > 3 && (p[n - 1] == L'\\' || p[n - 1] == L'/')) p[--n] = 0;
}

static void parent_dir(wchar_t *p) {          /* in place: C:\a\b -> C:\a */
    strip_trailing_slash(p);
    wchar_t *s = wcsrchr(p, L'\\');
    if (s && s > p + 2) *s = 0;
}

static const wchar_t *base_name(const wchar_t *p) {
    const wchar_t *s = wcsrchr(p, L'\\');
    return s ? s + 1 : p;
}

static void init_paths(void) {
    GetModuleFileNameW(NULL, g_exe, MAX_PATH);
    wcscpy(g_dir, g_exe);
    parent_dir(g_dir);

    PWSTR local = NULL;
    if (SUCCEEDED(SHGetKnownFolderPath(&FOLDERID_LocalAppData, 0, NULL, &local))) {
        swprintf(g_settings_dir, MAX_PATH, L"%ls\\Inspectr", local);
        CoTaskMemFree(local);
    } else {
        wcscpy(g_settings_dir, g_dir);
    }
    CreateDirectoryW(g_settings_dir, NULL);
    swprintf(g_ini, MAX_PATH, L"%ls\\settings.ini", g_settings_dir);
    if (!file_exists(g_ini)) {
        /* UTF-16 BOM so the profile API stores non-ASCII paths correctly */
        HANDLE h = CreateFileW(g_ini, GENERIC_WRITE, 0, NULL, CREATE_NEW,
                               FILE_ATTRIBUTE_NORMAL, NULL);
        if (h != INVALID_HANDLE_VALUE) {
            const BYTE bom[2] = {0xFF, 0xFE};
            DWORD written;
            WriteFile(h, bom, 2, &written, NULL);
            CloseHandle(h);
        }
    }
}

/* ------------------------------------------------------- environment check */
static int env_python(const wchar_t *env, wchar_t *pythonw, wchar_t *python) {
    swprintf(pythonw, MAX_PATH, L"%ls\\pythonw.exe", env);          /* conda / plain */
    if (file_exists(pythonw)) {
        swprintf(python, MAX_PATH, L"%ls\\python.exe", env);
        return 1;
    }
    swprintf(pythonw, MAX_PATH, L"%ls\\Scripts\\pythonw.exe", env); /* venv */
    if (file_exists(pythonw)) {
        swprintf(python, MAX_PATH, L"%ls\\Scripts\\python.exe", env);
        return 1;
    }
    return 0;
}

static int is_valid_env(const wchar_t *env) {
    wchar_t a[MAX_PATH], b[MAX_PATH], module[MAX_PATH];
    if (!env || !*env || !env_python(env, a, b)) return 0;
    swprintf(module, MAX_PATH, L"%ls\\Lib\\site-packages\\plottr\\apps\\inspectr.py", env);
    return file_exists(module);
}

static int has_python(const wchar_t *env) {
    wchar_t a[MAX_PATH], b[MAX_PATH];
    return env && *env && env_python(env, a, b);
}

static void prepend_path(const wchar_t *env);   /* defined below */

/* run "python -m pip install <packages>" in a visible console and wait */
static void run_pip_install(const wchar_t *env, const wchar_t *packages) {
    wchar_t pythonw[MAX_PATH], python[MAX_PATH], cmd_exe[MAX_PATH];
    if (!env_python(env, pythonw, python)) return;
    GetSystemDirectoryW(cmd_exe, MAX_PATH);
    wcscat(cmd_exe, L"\\cmd.exe");
    prepend_path(env);                       /* conda DLLs (e.g. SSL for pip) */
    wchar_t command[4 * MAX_PATH];
    swprintf(command, 4 * MAX_PATH,
             L"\"%ls\" /c \"\"%ls\" -m pip install %ls || "
             L"(echo. & echo Install failed - see the messages above. & pause)\"",
             cmd_exe, python, packages);
    STARTUPINFOW si;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(cmd_exe, command, NULL, NULL, FALSE, CREATE_NEW_CONSOLE, NULL, NULL,
                        &si, &pi))
        return;
    WaitForSingleObject(pi.hProcess, INFINITE);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
}

/* env has Python but no plottr: offer to install it. returns 1 if plottr is now there */
static int offer_install_plottr(const wchar_t *env) {
    wchar_t text[MAX_PATH + 300];
    swprintf(text, MAX_PATH + 300,
             L"這個環境還沒有安裝 plottr：\n%ls\n\n"
             L"要現在幫你安裝嗎？\n（會開一個視窗顯示安裝進度，需要網路，約 1～3 分鐘）",
             env);
    if (MessageBoxW(NULL, text, APP_NAME, MB_YESNO | MB_ICONQUESTION | MB_SETFOREGROUND) != IDYES)
        return 0;
    run_pip_install(env, L"plottr");
    if (is_valid_env(env)) return 1;
    msg(L"plottr 沒有安裝成功，請查看安裝視窗中的錯誤訊息。", MB_ICONERROR);
    return 0;
}

/* user picked e.g. ...\Scripts or ...\Lib\site-packages\plottr: walk up a bit */
static int normalize_env(wchar_t *path) {
    wchar_t p[MAX_PATH];
    wcsncpy(p, path, MAX_PATH - 1);
    p[MAX_PATH - 1] = 0;
    strip_trailing_slash(p);
    for (int i = 0; i < 5; i++) {
        if (is_valid_env(p)) {
            wcscpy(path, p);
            return 1;
        }
        size_t before = wcslen(p);
        parent_dir(p);
        if (wcslen(p) == before) break;
    }
    return 0;
}

static int normalize_python_env(wchar_t *path) {
    wchar_t p[MAX_PATH];
    wcsncpy(p, path, MAX_PATH - 1);
    p[MAX_PATH - 1] = 0;
    strip_trailing_slash(p);
    for (int i = 0; i < 3; i++) {
        if (has_python(p)) {
            wcscpy(path, p);
            return 1;
        }
        size_t before = wcslen(p);
        parent_dir(p);
        if (wcslen(p) == before) break;
    }
    return 0;
}

/* -------------------------------------------------------- candidate search */
static void add_cand(const wchar_t *path) {
    wchar_t full[MAX_PATH];
    if (!path || !*path || !GetFullPathNameW(path, MAX_PATH, full, NULL)) return;
    strip_trailing_slash(full);
    if (!dir_exists(full)) return;
    for (int i = 0; i < g_ncand; i++)
        if (_wcsicmp(g_cand[i], full) == 0) return;
    if (g_ncand < MAX_CANDIDATES) wcscpy(g_cand[g_ncand++], full);
}

static void add_subdirs(const wchar_t *parent) {
    wchar_t pattern[MAX_PATH], child[MAX_PATH];
    swprintf(pattern, MAX_PATH, L"%ls\\*", parent);
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        if ((fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) && fd.cFileName[0] != L'.') {
            swprintf(child, MAX_PATH, L"%ls\\%ls", parent, fd.cFileName);
            add_cand(child);
        }
    } while (FindNextFileW(h, &fd));
    FindClose(h);
}

static void add_root(const wchar_t *root) {   /* conda root: itself + root\envs\* */
    if (!root || !*root || !dir_exists(root)) return;
    add_cand(root);
    wchar_t envs[MAX_PATH];
    swprintf(envs, MAX_PATH, L"%ls\\envs", root);
    add_subdirs(envs);
}

static void add_from_environments_txt(void) {
    wchar_t path[MAX_PATH];
    if (!GetEnvironmentVariableW(L"USERPROFILE", path, MAX_PATH)) return;
    wcscat(path, L"\\.conda\\environments.txt");
    HANDLE h = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING,
                           FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) return;
    DWORD size = GetFileSize(h, NULL), got = 0;
    if (size == INVALID_FILE_SIZE || size > (1u << 20)) { CloseHandle(h); return; }
    char *buf = (char *)malloc(size + 1);
    if (!buf) { CloseHandle(h); return; }
    ReadFile(h, buf, size, &got, NULL);
    CloseHandle(h);
    buf[got] = 0;
    int wlen = MultiByteToWideChar(CP_UTF8, 0, buf, -1, NULL, 0);
    wchar_t *text = (wchar_t *)malloc(sizeof(wchar_t) * (wlen + 1));
    if (text) {
        MultiByteToWideChar(CP_UTF8, 0, buf, -1, text, wlen);
        wchar_t *ctx = NULL;
        for (wchar_t *line = wcstok(text, L"\r\n", &ctx); line; line = wcstok(NULL, L"\r\n", &ctx)) {
            while (*line == L' ' || *line == L'\t') line++;
            add_root(line);
        }
        free(text);
    }
    free(buf);
}

static void add_from_registry(HKEY hive, const wchar_t *base, int as_root) {
    HKEY key;
    if (RegOpenKeyExW(hive, base, 0, KEY_READ, &key) != ERROR_SUCCESS) return;
    wchar_t name[256];
    for (DWORD i = 0;; i++) {
        DWORD len = 256;
        if (RegEnumKeyExW(key, i, name, &len, NULL, NULL, NULL, NULL) != ERROR_SUCCESS) break;
        wchar_t sub[512], value[MAX_PATH];
        DWORD size = sizeof(value);
        swprintf(sub, 512, L"%ls\\%ls\\InstallPath", base, name);
        if (RegGetValueW(hive, sub, NULL, RRF_RT_REG_SZ, NULL, value, &size) == ERROR_SUCCESS) {
            if (as_root) add_root(value);
            else add_cand(value);
        }
    }
    RegCloseKey(key);
}

static void add_from_search_path(const wchar_t *file, int levels_up, int as_root) {
    wchar_t found[MAX_PATH];
    if (!SearchPathW(NULL, file, NULL, MAX_PATH, found, NULL)) return;
    for (int i = 0; i < levels_up; i++) parent_dir(found);
    if (as_root) add_root(found);
    else add_cand(found);
}

static void collect_candidates(void) {
    g_ncand = 0;
    wchar_t buf[MAX_PATH], path[MAX_PATH];

    add_from_environments_txt();                       /* every conda env/root ever used */

    if (GetEnvironmentVariableW(L"CONDA_EXE", buf, MAX_PATH)) {   /* ...\Scripts\conda.exe */
        parent_dir(buf);
        parent_dir(buf);
        add_root(buf);
    }

    add_from_registry(HKEY_CURRENT_USER, L"Software\\Python\\ContinuumAnalytics", 1);
    add_from_registry(HKEY_LOCAL_MACHINE, L"Software\\Python\\ContinuumAnalytics", 1);
    add_from_registry(HKEY_CURRENT_USER, L"Software\\Python\\PythonCore", 0);
    add_from_registry(HKEY_LOCAL_MACHINE, L"Software\\Python\\PythonCore", 0);

    add_from_search_path(L"plottr-inspectr.exe", 2, 0);   /* env\Scripts\plottr-inspectr.exe */
    add_from_search_path(L"conda.exe", 2, 1);             /* root\Scripts\conda.exe */
    add_from_search_path(L"conda.bat", 2, 1);             /* root\condabin\conda.bat */

    static const wchar_t *home_names[] = {
        L"anaconda3", L"miniconda3", L"miniforge3", L"mambaforge", L"Anaconda", NULL};
    static const wchar_t *home_vars[] = {L"USERPROFILE", L"LOCALAPPDATA", L"ProgramData", NULL};
    for (int v = 0; home_vars[v]; v++) {
        if (!GetEnvironmentVariableW(home_vars[v], buf, MAX_PATH)) continue;
        for (int n = 0; home_names[n]; n++) {
            swprintf(path, MAX_PATH, L"%ls\\%ls", buf, home_names[n]);
            add_root(path);
        }
    }
    if (GetEnvironmentVariableW(L"USERPROFILE", buf, MAX_PATH)) {
        swprintf(path, MAX_PATH, L"%ls\\.conda\\envs", buf);
        add_subdirs(path);
    }

    static const wchar_t *drive_names[] = {
        L"Anaconda", L"Anaconda3", L"Miniconda3", L"miniforge3", L"mambaforge",
        L"ProgramData\\Anaconda3", L"ProgramData\\Miniconda3", L"ProgramData\\miniforge3",
        L"Tools\\Anaconda3", NULL};
    DWORD drives = GetLogicalDrives();
    for (int d = 0; d < 26; d++) {
        if (!(drives & (1u << d))) continue;
        wchar_t rootdir[4] = {(wchar_t)(L'A' + d), L':', L'\\', 0};
        if (GetDriveTypeW(rootdir) != DRIVE_FIXED) continue;
        for (int n = 0; drive_names[n]; n++) {
            swprintf(path, MAX_PATH, L"%c:\\%ls", (wchar_t)(L'A' + d), drive_names[n]);
            add_root(path);
        }
    }
}

/* ---------------------------------------------------------------- settings */
static void load_env(wchar_t *out) {
    GetPrivateProfileStringW(L"Inspectr", L"PythonEnv", L"", out, MAX_PATH, g_ini);
}

static void save_env(const wchar_t *env) {
    WritePrivateProfileStringW(L"Inspectr", L"PythonEnv", env, g_ini);
}

static int pick_folder(wchar_t *out, const wchar_t *start) {
    IFileOpenDialog *dlg = NULL;
    if (FAILED(CoCreateInstance(&CLSID_FileOpenDialog, NULL, CLSCTX_INPROC_SERVER,
                                &IID_IFileOpenDialog, (void **)&dlg)))
        return 0;
    DWORD opts = 0;
    IFileOpenDialog_GetOptions(dlg, &opts);
    IFileOpenDialog_SetOptions(dlg, opts | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM);
    IFileOpenDialog_SetTitle(dlg, L"選擇有安裝 plottr 的環境資料夾（例如 E:\\Anaconda\\envs\\qcodes）");
    if (start && *start && dir_exists(start)) {
        IShellItem *folder = NULL;
        if (SUCCEEDED(SHCreateItemFromParsingName(start, NULL, &IID_IShellItem, (void **)&folder))) {
            IFileOpenDialog_SetFolder(dlg, folder);
            IShellItem_Release(folder);
        }
    }
    int ok = 0;
    if (SUCCEEDED(IFileOpenDialog_Show(dlg, NULL))) {
        IShellItem *item = NULL;
        if (SUCCEEDED(IFileOpenDialog_GetResult(dlg, &item))) {
            PWSTR p = NULL;
            if (SUCCEEDED(IShellItem_GetDisplayName(item, SIGDN_FILESYSPATH, &p))) {
                wcsncpy(out, p, MAX_PATH - 1);
                out[MAX_PATH - 1] = 0;
                CoTaskMemFree(p);
                ok = 1;
            }
            IShellItem_Release(item);
        }
    }
    IFileOpenDialog_Release(dlg);
    return ok;
}

static int ask_user_for_env(wchar_t *env, const wchar_t *start) {
    for (;;) {
        wchar_t picked[MAX_PATH] = L"";
        if (!pick_folder(picked, start)) return 0;
        if (normalize_env(picked)) {
            wcscpy(env, picked);
            return 1;
        }
        wchar_t py_env[MAX_PATH];
        wcscpy(py_env, picked);
        if (normalize_python_env(py_env)) {
            if (offer_install_plottr(py_env)) {
                wcscpy(env, py_env);
                return 1;
            }
            continue;                         /* let the user pick again */
        }
        wchar_t text[MAX_PATH + 400];
        swprintf(text, MAX_PATH + 400,
                 L"這個資料夾裡找不到 plottr：\n%ls\n\n"
                 L"請選擇 conda / Python 環境本身的資料夾，\n"
                 L"例如 E:\\Anaconda\\envs\\qcodes（裡面有 pythonw.exe）。\n\n"
                 L"在 Anaconda Prompt 輸入 conda env list 可以看到每個環境的位置。",
                 picked);
        if (MessageBoxW(NULL, text, APP_NAME, MB_RETRYCANCEL | MB_ICONWARNING | MB_SETFOREGROUND)
            != IDRETRY)
            return 0;
    }
}

/* returns 1 and fills env, or 0 if the user cancelled */
static int resolve_env(int force_choose, wchar_t *env) {
    wchar_t saved[MAX_PATH] = L"";
    load_env(saved);

    if (force_choose) {
        wchar_t text[MAX_PATH + 300];
        swprintf(text, MAX_PATH + 300,
                 L"目前使用的環境：\n%ls\n\n下一個視窗請選擇要使用的 conda / Python 環境資料夾。",
                 *saved ? saved : L"（尚未設定）");
        if (MessageBoxW(NULL, text, APP_NAME, MB_OKCANCEL | MB_ICONINFORMATION | MB_SETFOREGROUND)
            != IDOK)
            return 0;
        if (!ask_user_for_env(env, saved)) return 0;
        save_env(env);
        return 1;
    }

    if (is_valid_env(saved)) {
        wcscpy(env, saved);
        return 1;
    }

    collect_candidates();
    wchar_t valid[MAX_CANDIDATES][MAX_PATH];
    int nvalid = 0, qcodes_index = -1, qcodes_count = 0;
    for (int i = 0; i < g_ncand; i++) {
        if (!is_valid_env(g_cand[i])) continue;
        wcscpy(valid[nvalid], g_cand[i]);
        if (_wcsicmp(base_name(g_cand[i]), L"qcodes") == 0) {
            qcodes_index = nvalid;
            qcodes_count++;
        }
        nvalid++;
    }

    if (nvalid == 1) {
        wcscpy(env, valid[0]);
    } else if (nvalid > 1 && qcodes_count == 1) {
        wcscpy(env, valid[qcodes_index]);
    } else if (nvalid > 1) {
        int chosen = 0;
        for (int i = 0; i < nvalid && !chosen; i++) {
            wchar_t text[MAX_PATH + 300];
            swprintf(text, MAX_PATH + 300,
                     L"這台電腦有 %d 個環境安裝了 plottr（第 %d 個）：\n\n%ls\n\n"
                     L"要使用這個環境嗎？\n"
                     L"是：使用　　否：看下一個　　取消：自己選資料夾",
                     nvalid, i + 1, valid[i]);
            int answer = MessageBoxW(NULL, text, APP_NAME,
                                     MB_YESNOCANCEL | MB_ICONQUESTION | MB_SETFOREGROUND);
            if (answer == IDYES) {
                wcscpy(env, valid[i]);
                chosen = 1;
            } else if (answer == IDCANCEL) {
                break;
            }
        }
        if (!chosen && !ask_user_for_env(env, NULL)) return 0;
    } else {
        for (int i = 0; i < g_ncand; i++) {         /* qcodes env without plottr? */
            if (_wcsicmp(base_name(g_cand[i]), L"qcodes") == 0 && has_python(g_cand[i]) &&
                offer_install_plottr(g_cand[i])) {
                wcscpy(env, g_cand[i]);
                save_env(env);
                return 1;
            }
        }
        if (MessageBoxW(NULL,
                        L"這台電腦找不到安裝了 plottr 的 Python 環境。\n\n"
                        L"• 已經安裝：按「確定」，選擇那個環境的資料夾\n"
                        L"  （例如 E:\\Anaconda\\envs\\qcodes）\n"
                        L"• 還沒安裝：按「確定」選擇你的 conda 環境資料夾，\n"
                        L"  Inspectr 會詢問是否幫你安裝 plottr",
                        APP_NAME, MB_OKCANCEL | MB_ICONWARNING | MB_SETFOREGROUND) != IDOK)
            return 0;
        if (!ask_user_for_env(env, NULL)) return 0;
    }
    save_env(env);
    return 1;
}

/* ---------------------------------------------------------------- shortcuts */
static HRESULT make_link(REFKNOWNFOLDERID folder, const wchar_t *name, const wchar_t *args,
                         int with_app_id) {
    PWSTR base = NULL;
    HRESULT hr = SHGetKnownFolderPath(folder, 0, NULL, &base);
    if (FAILED(hr)) return hr;
    wchar_t link_path[MAX_PATH];
    swprintf(link_path, MAX_PATH, L"%ls\\%ls.lnk", base, name);
    CoTaskMemFree(base);

    IShellLinkW *link = NULL;
    hr = CoCreateInstance(&CLSID_ShellLink, NULL, CLSCTX_INPROC_SERVER, &IID_IShellLinkW,
                          (void **)&link);
    if (FAILED(hr)) return hr;
    IShellLinkW_SetPath(link, g_exe);
    if (args) IShellLinkW_SetArguments(link, args);
    IShellLinkW_SetWorkingDirectory(link, g_dir);
    IShellLinkW_SetIconLocation(link, g_exe, 0);
    IShellLinkW_SetDescription(link, L"Launcher for plottr-inspectr (QCoDeS)");

    if (with_app_id) {   /* running window groups with / pins to this shortcut */
        IPropertyStore *store = NULL;
        if (SUCCEEDED(IShellLinkW_QueryInterface(link, &IID_IPropertyStore, (void **)&store))) {
            PROPVARIANT pv;
            PropVariantInit(&pv);
            pv.vt = VT_LPWSTR;
            size_t bytes = (wcslen(APP_ID) + 1) * sizeof(wchar_t);
            pv.pwszVal = (LPWSTR)CoTaskMemAlloc(bytes);
            if (pv.pwszVal) {
                memcpy(pv.pwszVal, APP_ID, bytes);
                IPropertyStore_SetValue(store, &PKEY_AUMID, &pv);
                IPropertyStore_Commit(store);
                PropVariantClear(&pv);
            }
            IPropertyStore_Release(store);
        }
    }

    IPersistFile *file = NULL;
    hr = IShellLinkW_QueryInterface(link, &IID_IPersistFile, (void **)&file);
    if (SUCCEEDED(hr)) {
        hr = IPersistFile_Save(file, link_path, TRUE);
        IPersistFile_Release(file);
    }
    IShellLinkW_Release(link);
    return hr;
}

static void remove_link(REFKNOWNFOLDERID folder, const wchar_t *name) {
    PWSTR base = NULL;
    if (FAILED(SHGetKnownFolderPath(folder, 0, NULL, &base))) return;
    wchar_t link_path[MAX_PATH];
    swprintf(link_path, MAX_PATH, L"%ls\\%ls.lnk", base, name);
    CoTaskMemFree(base);
    DeleteFileW(link_path);
}

/* --------------------------------------------------------- Apps-list entry */
static void reg_str(HKEY key, const wchar_t *name, const wchar_t *value) {
    RegSetValueExW(key, name, 0, REG_SZ, (const BYTE *)value,
                   (DWORD)((wcslen(value) + 1) * sizeof(wchar_t)));
}

static int register_app(void) {
    HKEY key;
    if (RegCreateKeyExW(HKEY_CURRENT_USER, UNINSTALL_KEY, 0, NULL, 0, KEY_WRITE, NULL, &key,
                        NULL) != ERROR_SUCCESS)
        return 0;
    wchar_t uninstall[MAX_PATH + 32];
    swprintf(uninstall, MAX_PATH + 32, L"\"%ls\" --uninstall", g_exe);
    DWORD one = 1;
    reg_str(key, L"DisplayName", APP_NAME);
    reg_str(key, L"DisplayVersion", APP_VERSION);
    reg_str(key, L"Publisher", L"Yeep112");
    reg_str(key, L"URLInfoAbout", L"https://github.com/Yeep112/inspectr-launcher");
    reg_str(key, L"DisplayIcon", g_exe);
    reg_str(key, L"InstallLocation", g_dir);
    reg_str(key, L"UninstallString", uninstall);
    RegSetValueExW(key, L"NoModify", 0, REG_DWORD, (const BYTE *)&one, sizeof(one));
    RegSetValueExW(key, L"NoRepair", 0, REG_DWORD, (const BYTE *)&one, sizeof(one));
    RegCloseKey(key);
    return 1;
}

static int reg_matches_exe(const wchar_t *key_path, const wchar_t *name) {
    wchar_t value[MAX_PATH];
    DWORD size = sizeof(value);
    if (RegGetValueW(HKEY_CURRENT_USER, key_path, name, RRF_RT_REG_SZ, NULL, value, &size)
        != ERROR_SUCCESS)
        return 0;
    return _wcsicmp(value, g_exe) == 0;
}

static int already_asked(void) {
    return reg_matches_exe(UNINSTALL_KEY, L"DisplayIcon") ||
           reg_matches_exe(SETTINGS_KEY, L"DeclinedInstallFor");
}

static void remember_declined(void) {
    HKEY key;
    if (RegCreateKeyExW(HKEY_CURRENT_USER, SETTINGS_KEY, 0, NULL, 0, KEY_WRITE, NULL, &key,
                        NULL) == ERROR_SUCCESS) {
        reg_str(key, L"DeclinedInstallFor", g_exe);
        RegCloseKey(key);
    }
}

/* if the .db association exists (enabled in Settings), point it at this exe */
static void refresh_db_association(void) {
    HKEY key;
    if (RegOpenKeyExW(HKEY_CURRENT_USER, L"Software\\Classes\\" DB_PROGID, 0, KEY_READ, &key)
        != ERROR_SUCCESS)
        return;
    RegCloseKey(key);
    wchar_t command[MAX_PATH + 16], icon[MAX_PATH + 4];
    swprintf(command, MAX_PATH + 16, L"\"%ls\" \"%%1\"", g_exe);
    swprintf(icon, MAX_PATH + 4, L"%ls,0", g_exe);
    if (RegCreateKeyExW(HKEY_CURRENT_USER, L"Software\\Classes\\" DB_PROGID L"\\shell\\open\\command",
                        0, NULL, 0, KEY_WRITE, NULL, &key, NULL) == ERROR_SUCCESS) {
        reg_str(key, NULL, command);
        RegCloseKey(key);
    }
    if (RegCreateKeyExW(HKEY_CURRENT_USER, L"Software\\Classes\\" DB_PROGID L"\\DefaultIcon", 0,
                        NULL, 0, KEY_WRITE, NULL, &key, NULL) == ERROR_SUCCESS) {
        reg_str(key, NULL, icon);
        RegCloseKey(key);
    }
    SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, NULL, NULL);
}

static void remove_db_association(void) {
    RegDeleteTreeW(HKEY_CURRENT_USER, L"Software\\Classes\\" DB_PROGID);
    RegDeleteKeyValueW(HKEY_CURRENT_USER, L"Software\\Classes\\.db\\OpenWithProgids", DB_PROGID);
    wchar_t value[128];
    DWORD size = sizeof(value);
    if (RegGetValueW(HKEY_CURRENT_USER, L"Software\\Classes\\.db", NULL, RRF_RT_REG_SZ, NULL, value,
                     &size) == ERROR_SUCCESS && _wcsicmp(value, DB_PROGID) == 0) {
        HKEY key;
        if (RegOpenKeyExW(HKEY_CURRENT_USER, L"Software\\Classes\\.db", 0, KEY_SET_VALUE, &key)
            == ERROR_SUCCESS) {
            RegDeleteValueW(key, NULL);
            RegCloseKey(key);
        }
    }
    SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, NULL, NULL);
}

static int install(int quiet) {
    HRESULT a = make_link(&FOLDERID_Programs, APP_NAME, NULL, 1);
    HRESULT b = make_link(&FOLDERID_Programs, L"Inspectr 設定", L"--settings", 0);
    HRESULT c = make_link(&FOLDERID_Desktop, APP_NAME, NULL, 0);
    HRESULT d = make_link(&FOLDERID_SendTo, APP_NAME, NULL, 0);
    int r = register_app();
    refresh_db_association();
    if (FAILED(a) || FAILED(b) || FAILED(c) || FAILED(d) || !r) {
        msg(L"安裝時有部分步驟失敗（捷徑或應用程式清單）。\n"
            L"程式本身仍可直接雙擊 Inspectr.exe 使用。", MB_ICONWARNING);
        return 1;
    }
    if (!quiet)
        msg(L"安裝完成！\n\n"
            L"• 開始功能表搜尋「Inspectr」，右鍵可釘選到工作列\n"
            L"• 桌面已建立捷徑\n"
            L"• .db 檔按右鍵 → 傳送到 → Inspectr\n"
            L"• 設定（環境、套件、更新、雙擊 .db 開啟）：開始功能表「Inspectr 設定」\n"
            L"• 移除：設定 → 應用程式 → Inspectr → 解除安裝\n\n"
            L"※ 之後若移動 Inspectr 資料夾，開一次新位置的 Inspectr.exe 就會自動更新捷徑。",
            MB_ICONINFORMATION);
    return 0;
}

/* ------------------------------------------- self-repair after the folder was moved */
/* Windows link tracking updates a shortcut's target when Inspectr.exe is moved, but not its
   icon location: once the old folder is deleted, the taskbar / Start menu icon turns blank. */
static int repair_link(const wchar_t *link_path) {
    IShellLinkW *link = NULL;
    IPersistFile *file = NULL;
    int changed = 0;
    if (FAILED(CoCreateInstance(&CLSID_ShellLink, NULL, CLSCTX_INPROC_SERVER, &IID_IShellLinkW,
                                (void **)&link)))
        return 0;
    if (SUCCEEDED(IShellLinkW_QueryInterface(link, &IID_IPersistFile, (void **)&file)) &&
        SUCCEEDED(IPersistFile_Load(file, link_path, STGM_READWRITE))) {
        wchar_t raw[MAX_PATH] = L"", target[MAX_PATH] = L"", icon[MAX_PATH] = L"";
        int index = 0;
        IShellLinkW_GetPath(link, raw, MAX_PATH, NULL, 0);
        ExpandEnvironmentStringsW(raw, target, MAX_PATH);
        raw[0] = 0;
        IShellLinkW_GetIconLocation(link, raw, MAX_PATH, &index);
        ExpandEnvironmentStringsW(raw, icon, MAX_PATH);
        int ours = target[0] && _wcsicmp(base_name(target), base_name(g_exe)) == 0;
        int target_is_me = _wcsicmp(target, g_exe) == 0;
        int target_gone = target[0] && !target_is_me && !file_exists(target);
        int icon_stale = icon[0] && _wcsicmp(icon, g_exe) != 0 &&
                         (!file_exists(icon) || _wcsicmp(base_name(icon), base_name(g_exe)) == 0);
        if (ours && (target_is_me || target_gone) && (target_gone || icon_stale)) {
            IShellLinkW_SetPath(link, g_exe);
            IShellLinkW_SetWorkingDirectory(link, g_dir);
            IShellLinkW_SetIconLocation(link, g_exe, 0);
            if (SUCCEEDED(IPersistFile_Save(file, link_path, TRUE))) {
                SHChangeNotify(SHCNE_UPDATEITEM, SHCNF_PATHW, link_path, NULL);
                changed = 1;
            }
        }
    }
    if (file) IPersistFile_Release(file);
    IShellLinkW_Release(link);
    return changed;
}

static int repair_links_in(const wchar_t *folder) {      /* every *.lnk in folder */
    wchar_t pattern[MAX_PATH], path[MAX_PATH];
    WIN32_FIND_DATAW fd;
    int changed = 0;
    swprintf(pattern, MAX_PATH, L"%ls\\*.lnk", folder);
    HANDLE h = FindFirstFileW(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) return 0;
    do {
        swprintf(path, MAX_PATH, L"%ls\\%ls", folder, fd.cFileName);
        changed |= repair_link(path);
    } while (FindNextFileW(h, &fd));
    FindClose(h);
    return changed;
}

static void repair_links(void) {
    static const KNOWNFOLDERID *folders[] = {&FOLDERID_Programs, &FOLDERID_Desktop,
                                             &FOLDERID_SendTo};
    static const wchar_t *names[] = {APP_NAME L".lnk", L"Inspectr 設定.lnk"};
    wchar_t path[MAX_PATH];
    int changed = 0;
    for (int f = 0; f < 3; f++) {
        PWSTR base = NULL;
        if (FAILED(SHGetKnownFolderPath(folders[f], 0, NULL, &base))) continue;
        for (int n = 0; n < 2; n++) {
            swprintf(path, MAX_PATH, L"%ls\\%ls", base, names[n]);
            if (file_exists(path)) changed |= repair_link(path);
        }
        CoTaskMemFree(base);
    }
    PWSTR roaming = NULL;           /* pinned to the taskbar / Start menu (any shortcut name) */
    if (SUCCEEDED(SHGetKnownFolderPath(&FOLDERID_RoamingAppData, 0, NULL, &roaming))) {
        swprintf(path, MAX_PATH,
                 L"%ls\\Microsoft\\Internet Explorer\\Quick Launch\\User Pinned\\TaskBar", roaming);
        changed |= repair_links_in(path);
        swprintf(path, MAX_PATH,
                 L"%ls\\Microsoft\\Internet Explorer\\Quick Launch\\User Pinned\\StartMenu", roaming);
        changed |= repair_links_in(path);
        CoTaskMemFree(roaming);
    }
    if (changed) SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, NULL, NULL);   /* refresh icons */
}

/* installed before, but that Inspectr.exe no longer exists: the folder was moved */
static int registered_exe_gone(void) {
    wchar_t value[MAX_PATH];
    DWORD size = sizeof(value);
    if (RegGetValueW(HKEY_CURRENT_USER, UNINSTALL_KEY, L"DisplayIcon", RRF_RT_REG_SZ, NULL, value,
                     &size) != ERROR_SUCCESS || !value[0])
        return 0;
    return _wcsicmp(base_name(value), base_name(g_exe)) == 0 && _wcsicmp(value, g_exe) != 0 &&
           !file_exists(value);
}

static int uninstall(void) {
    remove_link(&FOLDERID_Programs, APP_NAME);
    remove_link(&FOLDERID_Programs, L"Inspectr 設定");
    remove_link(&FOLDERID_Desktop, APP_NAME);
    remove_link(&FOLDERID_SendTo, APP_NAME);
    RegDeleteTreeW(HKEY_CURRENT_USER, UNINSTALL_KEY);
    RegDeleteTreeW(HKEY_CURRENT_USER, SETTINGS_KEY);
    remove_db_association();
    DeleteFileW(g_ini);
    msg(L"Inspectr 的捷徑、應用程式清單項目、.db 檔案關聯與設定已移除。\n"
        L"如果不再需要，可以直接刪除 Inspectr 資料夾。", MB_ICONINFORMATION);
    return 0;
}

/* --------------------------------------------------------------- launching */
static void prepend_path(const wchar_t *env) {
    /* same PATH entries that `conda activate` adds on Windows */
    DWORD old_len = GetEnvironmentVariableW(L"PATH", NULL, 0);
    size_t total = (size_t)old_len + 6 * MAX_PATH + 16;
    wchar_t *path = (wchar_t *)malloc(total * sizeof(wchar_t));
    if (!path) return;
    int n = swprintf(path, total,
                     L"%ls;%ls\\Library\\mingw-w64\\bin;%ls\\Library\\usr\\bin;"
                     L"%ls\\Library\\bin;%ls\\Scripts;%ls\\bin;",
                     env, env, env, env, env, env);
    if (n > 0 && old_len) GetEnvironmentVariableW(L"PATH", path + n, (DWORD)(total - n));
    SetEnvironmentVariableW(L"PATH", path);
    free(path);
}

static int launch(const wchar_t *env, const wchar_t *db_path, int debug, int settings) {
    wchar_t pythonw[MAX_PATH], python[MAX_PATH], script[MAX_PATH];
    if (!env_python(env, pythonw, python)) {
        msg(L"找不到環境裡的 pythonw.exe，請用「Inspectr 設定」重新選擇環境。", MB_ICONERROR);
        return 1;
    }
    swprintf(script, MAX_PATH, L"%ls\\inspectr_launcher.py", g_dir);
    if (!file_exists(script)) {
        msg(L"找不到 inspectr_launcher.py。\n請確認它和 Inspectr.exe 放在同一個資料夾。",
            MB_ICONERROR);
        return 1;
    }

    prepend_path(env);
    SetEnvironmentVariableW(L"CONDA_PREFIX", env);
    SetEnvironmentVariableW(L"CONDA_DEFAULT_ENV", base_name(env));
    /* conda's Python: also search the PATH entries above for DLLs of extension
       modules (Python 3.8+ ignores PATH there; e.g. matplotlib ft2font -> freetype) */
    SetEnvironmentVariableW(L"CONDA_DLL_SEARCH_MODIFICATION_ENABLE", L"1");
    SetEnvironmentVariableW(L"INSPECTR_EXE", g_exe);
    SetEnvironmentVariableW(L"INSPECTR_DATA_DIR", g_settings_dir);
    SetEnvironmentVariableW(L"INSPECTR_VERSION", APP_VERSION);
    if (debug) SetEnvironmentVariableW(L"INSPECTR_DEBUG", L"1");

    const wchar_t *program = debug ? python : pythonw;
    wchar_t command[4 * MAX_PATH];
    if (settings)
        swprintf(command, 4 * MAX_PATH, L"\"%ls\" \"%ls\" --inspectr-settings", program, script);
    else if (db_path && *db_path)
        swprintf(command, 4 * MAX_PATH, L"\"%ls\" \"%ls\" --dbpath \"%ls\"", program, script, db_path);
    else
        swprintf(command, 4 * MAX_PATH, L"\"%ls\" \"%ls\"", program, script);

    STARTUPINFOW si;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(program, command, NULL, NULL, FALSE,
                        debug ? CREATE_NEW_CONSOLE : 0, NULL, g_dir, &si, &pi)) {
        wchar_t text[MAX_PATH + 200];
        swprintf(text, MAX_PATH + 200, L"無法啟動 Python：\n%ls\n\n錯誤碼 %lu", program,
                 (unsigned long)GetLastError());
        msg(text, MB_ICONERROR);
        return 1;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}

/* the updater renames replaced files to *.old (a running file cannot be deleted) */
static void cleanup_old_files(void) {
    wchar_t pattern[MAX_PATH], file[MAX_PATH];
    swprintf(pattern, MAX_PATH, L"%ls\\*.old", g_dir);
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        if (!(fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) {
            swprintf(file, MAX_PATH, L"%ls\\%ls", g_dir, fd.cFileName);
            DeleteFileW(file);
        }
    } while (FindNextFileW(h, &fd));
    FindClose(h);
}

/* -------------------------------------------------------------------- main */
int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmdline, int show) {
    (void)inst; (void)prev; (void)cmdline; (void)show;
    SetCurrentProcessExplicitAppUserModelID(APP_ID);
    CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    init_paths();

    int argc = 0;
    LPWSTR *argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    int want_install = 0, want_uninstall = 0, want_settings = 0, want_debug = 0, want_choose = 0;
    const wchar_t *db_path = NULL;
    for (int i = 1; i < argc; i++) {
        if (_wcsicmp(argv[i], L"--install") == 0) want_install = 1;
        else if (_wcsicmp(argv[i], L"--uninstall") == 0) want_uninstall = 1;
        else if (_wcsicmp(argv[i], L"--settings") == 0) want_settings = 1;
        else if (_wcsicmp(argv[i], L"--debug") == 0) want_debug = 1;
        else if (_wcsicmp(argv[i], L"--choose-env") == 0) want_choose = 1;
        else if (!db_path) db_path = argv[i];
    }
    if (GetAsyncKeyState(VK_SHIFT) & 0x8000) want_choose = 1;     /* Shift + open */
    cleanup_old_files();

    int result = 0;
    if (want_install) {
        result = install(0);
    } else if (want_uninstall) {
        result = uninstall();
    } else {
        if (reg_matches_exe(UNINSTALL_KEY, L"DisplayIcon"))
            register_app();                     /* keep version in Apps list current */
        else if (registered_exe_gone())
            install(1);                         /* folder moved: shortcuts + Apps list here */
        repair_links();                         /* taskbar pins etc. keep the old icon path */
        if (!already_asked()) {
            int answer = MessageBoxW(NULL,
                L"要把 Inspectr 安裝到開始功能表、桌面與「傳送到」嗎？\n\n"
                L"（只建立捷徑並加入應用程式清單，不會複製或移動檔案）",
                APP_NAME, MB_YESNO | MB_ICONQUESTION | MB_SETFOREGROUND);
            if (answer == IDYES) install(1);
            else remember_declined();
        }
        wchar_t env[MAX_PATH] = L"";
        if (!resolve_env(want_choose, env)) {
            result = 1;
        } else if (want_choose && !db_path && !want_debug && !want_settings) {
            wchar_t text[MAX_PATH + 200];
            swprintf(text, MAX_PATH + 200,
                     L"已設定使用：\n%ls\n\n之後在這台電腦開啟 Inspectr 都會使用這個環境。", env);
            msg(text, MB_ICONINFORMATION);
        } else {
            result = launch(env, db_path, want_debug, want_settings);
        }
    }

    LocalFree(argv);
    CoUninitialize();
    return result;
}
