// SPDX-License-Identifier: AGPL-3.0-or-later
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <shellapi.h>
#include <shobjidl.h>
#include <propsys.h>
#include <wchar.h>
static WCHAR id[]=L"Folio.Desktop.PDF";
static int fail(const wchar_t *message){
 MessageBoxW(NULL,message,L"Filer",MB_OK | MB_ICONERROR);return 1;
}
// Associate the shortcut created by Setup with the installed window.
static int set_shortcut_id(const WCHAR *link){
 HRESULT hr=CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
 if(FAILED(hr)) return 2;
 IShellLinkW *sl=NULL;
 IPersistFile *pf=NULL;
 IPropertyStore *ps=NULL;
 hr=CoCreateInstance(&CLSID_ShellLink,NULL,CLSCTX_INPROC_SERVER,&IID_IShellLinkW,(void **)&sl);
 if(SUCCEEDED(hr))hr=IShellLinkW_QueryInterface(sl,&IID_IPersistFile,(void **)&pf);
 if(SUCCEEDED(hr))hr=IPersistFile_Load(pf,link,STGM_READWRITE);
 if(SUCCEEDED(hr))hr=IShellLinkW_QueryInterface(sl,&IID_IPropertyStore,(void **)&ps);
 if(SUCCEEDED(hr)){
  const PROPERTYKEY key={{0x9f4c2855,0x9f79,0x4b39,{0xa8,0xd0,0xe1,0xd4,0x2d,0xe1,0xd5,0xf3}},5};
  PROPVARIANT value={0};value.vt=VT_LPWSTR;value.pwszVal=id;
  hr=IPropertyStore_SetValue(ps,&key,&value);
  if(SUCCEEDED(hr))hr=IPropertyStore_Commit(ps);
  if(SUCCEEDED(hr))hr=IPersistFile_Save(pf,link,TRUE);
 }
 if(ps)IPropertyStore_Release(ps);
 if(pf)IPersistFile_Release(pf);
 if(sl)IShellLinkW_Release(sl);
 CoUninitialize();return FAILED(hr)?3:0;
}
int WINAPI wWinMain(HINSTANCE h,HINSTANCE prev,LPWSTR args,int show){
 static wchar_t path[32768],runtime[32768],python[32768],script[32768];
 int argc=0;
 LPWSTR *av=CommandLineToArgvW(GetCommandLineW(),&argc);
 if(!av||!argc)return 1;
 if(argc==3&&!wcscmp(av[1],L"--setup-shortcut"))return set_shortcut_id(av[2]);
 SetCurrentProcessExplicitAppUserModelID(id);

 DWORD n=GetModuleFileNameW(NULL,path,32768);
 if(!n || n>=32710 || !wcsrchr(path,L'\\'))return fail(L"Could not determine the application folder.");
 *wcsrchr(path,L'\\')=0;
 swprintf(runtime,32768,L"%ls\\portable.flag",path);
 int portable=GetFileAttributesW(runtime)!=INVALID_FILE_ATTRIBUTES;
 HANDLE running=portable?NULL:CreateMutexW(NULL,FALSE,L"Local\\Folio.Desktop.Running.v1");
 swprintf(runtime,32768,L"%ls\\runtime",path);
 swprintf(python,32768,L"%ls\\python312.dll",runtime);
 swprintf(script,32768,L"%ls\\folio.py",path);
 SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
 AddDllDirectory(runtime);
 HMODULE dll=LoadLibraryExW(python,NULL,LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
 typedef int (__cdecl *entry)(int,wchar_t **);
 entry run=dll?(entry)GetProcAddress(dll,"Py_Main"):NULL;
 if(!run || GetFileAttributesW(script)==INVALID_FILE_ATTRIBUTES)return fail(L"Filer could not load its installed files. Run Filer Setup again to repair the installation.");
 wchar_t **argv=(wchar_t**)HeapAlloc(GetProcessHeap(),HEAP_ZERO_MEMORY,(argc+6)*sizeof(wchar_t*));
 if(!argv)return 1;
 argv[0]=av[0];argv[1]=L"-I";argv[2]=L"-B";argv[3]=script;
 for(int i=1;i<argc;++i)argv[i+3]=av[i];
 int rc=run(argc+3,argv);
 HeapFree(GetProcessHeap(),0,argv);LocalFree(av);
 if(running)CloseHandle(running);
 return rc;
}
