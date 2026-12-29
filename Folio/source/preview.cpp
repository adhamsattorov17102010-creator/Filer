// SPDX-License-Identifier: AGPL-3.0-or-later
// Filer preview handler for the Windows x64 preview surrogate.
#define UNICODE
#define _UNICODE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shobjidl.h>
#include <propsys.h>
#include <wchar.h>
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
static HINSTANCE module;
static LONG objects;
static SRWLOCK engine=SRWLOCK_INIT;
static const GUID clsid={0x6ba59fe8,0x0da7,0x41db,{0x83,0xdb,0xb4,0x79,0x3a,0xa7,0x76,0x12}};
static void* alloc(size_t n){return HeapAlloc(GetProcessHeap(),HEAP_ZERO_MEMORY,n);}
static void drop(void *p){if(p)HeapFree(GetProcessHeap(),0,p);}
void* operator new(size_t,void*p)noexcept{return p;}
BOOL WINAPI DllMain(HINSTANCE inst,DWORD reason,void*){
 if(reason==DLL_PROCESS_ATTACH){module=inst;DisableThreadLibraryCalls(inst);}return TRUE;
}
struct Worker {
 LONG ref,dead;
 BYTE *bytes; size_t len;
 HANDLE wake;
 SRWLOCK lock;
 int width,height,page,zoom,count,error,bw,bh;
 LONG serial,done;
 BYTE *pixels;
 void release(){
    if(InterlockedDecrement(&ref)==0){CloseHandle(wake);drop(pixels);drop(bytes);drop(this);}
 }
 void run(){
    WCHAR path[2048];
    DWORD n=GetModuleFileNameW(module,path,2000);
    if(!n||n>=2000||!wcsrchr(path,L'\\')){InterlockedExchange((LONG*)&error,1);return;}
    wcscpy(wcsrchr(path,L'\\'),L"\\runtime\\pdfium.dll");
    HMODULE lib=LoadLibraryExW(path,NULL,LOAD_LIBRARY_SEARCH_SYSTEM32|LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR);
    if(!lib){InterlockedExchange((LONG*)&error,1);return;}
    render(lib);
    FreeLibrary(lib);
 }
 void render(HMODULE lib){
    #define API(name,ret,...) auto name=(ret (__cdecl *)(__VA_ARGS__))GetProcAddress(lib,#name);if(!name){InterlockedExchange((LONG*)&error,1);return;}
    API(FPDF_InitLibrary,void,void)
    API(FPDF_DestroyLibrary,void,void)
    API(FPDF_LoadMemDocument64,void*,const void*,size_t,const char*)
    API(FPDF_GetPageCount,int,void*)
    API(FPDF_LoadPage,void*,void*,int)
    API(FPDF_GetPageWidthF,float,void*)
    API(FPDF_GetPageHeightF,float,void*)
    API(FPDFBitmap_CreateEx,void*,int,int,int,void*,int)
    API(FPDF_RenderPageBitmap,void,void*,void*,int,int,int,int,int,int)
    API(FPDFBitmap_Destroy,void,void*)
    API(FPDF_ClosePage,void,void*)
    API(FPDF_CloseDocument,void,void*)
    // Serialize PDFium operations across open preview instances.
    while(!InterlockedCompareExchange(&dead,0,0)&&WaitForSingleObject(wake,INFINITE)==WAIT_OBJECT_0){
        if(InterlockedCompareExchange(&dead,0,0))return;
        AcquireSRWLockShared(&lock);
        int pw=width,ph=height,j=page,z=zoom,g=serial;
        ReleaseSRWLockShared(&lock);
        if(pw<4||ph<4)continue;
        int x=0,y=0,pages=0; BYTE*bits=nullptr;
        AcquireSRWLockExclusive(&engine);
        FPDF_InitLibrary();
        void* doc=FPDF_LoadMemDocument64(bytes,len,nullptr);
        if(doc){
            pages=FPDF_GetPageCount(doc);
            void* pg=FPDF_LoadPage(doc,j);
            if(pg){
                float w=FPDF_GetPageWidthF(pg),h=FPDF_GetPageHeightF(pg);
                if(w>0.01f&&w<1e7f&&h>0.01f&&h<1e7f){
                    double scale=min(pw/w,ph/h)*z/100.0;
                    scale=min(scale,3600.0/max(w,h));
                    x=max(1,(int)(w*scale));y=max(1,(int)(h*scale));
                    bits=(BYTE*)alloc((size_t)x*y*4);
                    if(bits){
                        memset(bits,255,(size_t)x*y*4);
                        void* bm=FPDFBitmap_CreateEx(x,y,4,bits,x*4);
                        if(bm){
                            FPDF_RenderPageBitmap(bm,pg,0,0,x,y,0,1);
                            FPDFBitmap_Destroy(bm);
                        }else{drop(bits);bits=nullptr;}
                    }
                }
                FPDF_ClosePage(pg);
            }
            FPDF_CloseDocument(doc);
        }
        FPDF_DestroyLibrary();
        ReleaseSRWLockExclusive(&engine);
        AcquireSRWLockExclusive(&lock);
        if(g==serial){
            drop(pixels);pixels=bits;bits=nullptr;bw=x;bh=y;count=pages;done=g;
            error=pixels?0:1;
        }
        ReleaseSRWLockExclusive(&lock);
        drop(bits);
    }
 }
};
static DWORD WINAPI work(void*p){
 Worker *w=(Worker*)p;w->run();w->release();
 InterlockedDecrement(&objects);
 FreeLibraryAndExitThread(module,0);
}
static int lim(int x,int a,int b){return min(b,max(a,x));}
class Preview:public IPreviewHandler,public IInitializeWithStream,public IObjectWithSite {
 LONG refs=1;
 IUnknown *site=nullptr;
 HWND parent=nullptr,hwnd=nullptr;
 Worker *w=nullptr;
 RECT area={};
 int ox=0,oy=0,px=0,py=0;
 int unit=30;
 void request(int step=0,int dz=0,bool fit=false){
    if(!w||!hwnd)return;
    RECT r;GetClientRect(hwnd,&r);
    AcquireSRWLockExclusive(&w->lock);
    w->width=max(1,r.right-10);w->height=max(1,r.bottom-unit-10);
    w->page=lim(w->page+step,0,max(0,w->count-1));
    w->zoom=fit?100:lim(w->zoom+dz,50,400);
    ++w->serial;
    ox=oy=0;
    ReleaseSRWLockExclusive(&w->lock);
    SetEvent(w->wake);SetTimer(hwnd,1,65,nullptr);InvalidateRect(hwnd,NULL,FALSE);
 }
 void paint(){
    PAINTSTRUCT ps;HDC dc=BeginPaint(hwnd,&ps);
    RECT r;GetClientRect(hwnd,&r);FillRect(dc,&r,GetSysColorBrush(COLOR_BTNFACE));
    SetBkMode(dc,TRANSPARENT);SetTextColor(dc,GetSysColor(COLOR_BTNTEXT));
    auto old=SelectObject(dc,GetStockObject(DEFAULT_GUI_FONT));
    AcquireSRWLockShared(&w->lock);
    bool ready=w->done==w->serial;
    if(ready||w->error)KillTimer(hwnd,1);
    r.top=unit;
    if(ready&&w->pixels){
        BITMAPINFO bi={};bi.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);bi.bmiHeader.biWidth=w->bw;
        bi.bmiHeader.biHeight=-w->bh;bi.bmiHeader.biPlanes=1;bi.bmiHeader.biBitCount=32;
        int dx=max(0,(w->bw-r.right)/2),dy=max(0,(w->bh-r.bottom+unit)/2);
        ox=lim(ox,-dx,dx);oy=lim(oy,-dy,dy);
        int saved=SaveDC(dc);IntersectClipRect(dc,0,unit,r.right,r.bottom);
        SetDIBitsToDevice(dc,(r.right-w->bw)/2+ox,unit+(r.bottom-unit-w->bh)/2+oy,w->bw,w->bh,0,0,0,w->bh,w->pixels,&bi,DIB_RGB_COLORS);
        RestoreDC(dc,saved);
    }else DrawTextW(dc,w->error?L"Preview unavailable. Open in Filer.":L"Loading PDF...",-1,&r,DT_CENTER|DT_WORDBREAK);
    const wchar_t* symbols[]={L"<",L">",L"-",L"+",L"Fit"};
    for(int i=0;i<5;i++){
        RECT b={i*unit,1,(i+1)*unit-1,unit-1};
        DrawEdge(dc,&b,BDR_RAISEDINNER,BF_RECT);
        DrawTextW(dc,symbols[i],-1,&b,DT_SINGLELINE|DT_CENTER|DT_VCENTER);
    }
    WCHAR text[72];swprintf(text,72,L"%d / %d   %d%%",w->page+1,w->count,w->zoom);
    RECT b={5*unit+4,0,r.right,unit};
    DrawTextW(dc,text,-1,&b,DT_SINGLELINE|DT_VCENTER|DT_END_ELLIPSIS);
    ReleaseSRWLockShared(&w->lock);
    SelectObject(dc,old);EndPaint(hwnd,&ps);
 }
 static LRESULT CALLBACK proc(HWND h,UINT m,WPARAM a,LPARAM b){
    auto self=(Preview*)GetWindowLongPtrW(h,GWLP_USERDATA);
    if(!self||!self->w)return DefWindowProcW(h,m,a,b);
    int x=(short)LOWORD(b),y=(short)HIWORD(b);
    switch(m){
    case WM_NCHITTEST:return HTCLIENT;
    case WM_ERASEBKGND:return TRUE;
    case WM_TIMER:InvalidateRect(h,NULL,FALSE);return 0;
    case WM_SIZE:self->request();return 0;
    case WM_PAINT:self->paint();return 0;
    case WM_LBUTTONDOWN:
        ::SetFocus(h);
        if(y<self->unit){
            int i=x/self->unit;
            if(i<5)self->request(i==0?-1:i==1?1:0,i==2?-25:i==3?25:0,i==4);
        }else{self->px=x;self->py=y;SetCapture(h);}
        return 0;
    case WM_MOUSEMOVE:
        if(GetCapture()==h){
            self->ox+=x-self->px;self->oy+=y-self->py;
            self->px=x;self->py=y;InvalidateRect(h,NULL,FALSE);
        }return 0;
    case WM_LBUTTONUP:if(GetCapture()==h)ReleaseCapture();return 0;
    case WM_MOUSEWHEEL:{
        int dir=(short)HIWORD(a)>0?1:-1;
        if(a&MK_CONTROL)self->request(0,25*dir);else self->request(-dir);
        return 0;}
    case WM_KEYDOWN:
        if(a==VK_LEFT||a==VK_PRIOR)self->request(-1);
        else if(a==VK_RIGHT||a==VK_NEXT)self->request(1);
        else if(a==VK_ADD||a==VK_OEM_PLUS)self->request(0,25);
        else if(a==VK_SUBTRACT||a==VK_OEM_MINUS)self->request(0,-25);
        else break;
        return 0;
    case WM_NCDESTROY:self->hwnd=nullptr;SetWindowLongPtrW(h,GWLP_USERDATA,0);break;
    }
    return DefWindowProcW(h,m,a,b);
 }
public:
 Preview(){InterlockedIncrement(&objects);}
 HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id,void**pp) override{
    if(!pp)return E_POINTER;*pp=nullptr;
    if(id==IID_IUnknown||id==__uuidof(IPreviewHandler))*pp=static_cast<IPreviewHandler*>(this);
    else if(id==__uuidof(IInitializeWithStream))*pp=static_cast<IInitializeWithStream*>(this);
    else if(id==__uuidof(IObjectWithSite))*pp=static_cast<IObjectWithSite*>(this);
    else return E_NOINTERFACE;
    AddRef();return S_OK;
 }
 ULONG STDMETHODCALLTYPE AddRef()override{return InterlockedIncrement(&refs);}
 ULONG STDMETHODCALLTYPE Release()override{
    LONG n=InterlockedDecrement(&refs);
    if(!n){Unload();SetSite(nullptr);drop(this);InterlockedDecrement(&objects);}return n;
 }
 HRESULT STDMETHODCALLTYPE Initialize(IStream *s,DWORD)override{
    if(!s)return E_POINTER;if(w)return HRESULT_FROM_WIN32(ERROR_ALREADY_INITIALIZED);
    STATSTG st={}; if(FAILED(s->Stat(&st,STATFLAG_NONAME))||!st.cbSize.QuadPart||st.cbSize.QuadPart>134217728)return E_FAIL;
    auto p=(Worker*)alloc(sizeof(Worker));if(!p)return E_OUTOFMEMORY;
    p->ref=1;p->zoom=100;p->len=st.cbSize.LowPart;
    p->wake=CreateEventW(nullptr,FALSE,FALSE,nullptr);p->bytes=(BYTE*)alloc(p->len);
    if(!p->bytes||!p->wake){p->release();return E_OUTOFMEMORY;}
    LARGE_INTEGER zero={};s->Seek(zero,STREAM_SEEK_SET,nullptr);
    for(ULONG i=0;i<p->len;){
        ULONG got=0;HRESULT hr=s->Read(p->bytes+i,min(1048576,p->len-i),&got);
        if(FAILED(hr)||!got){p->release();return E_FAIL;}i+=got;
    }
    w=p;return S_OK;
 }
 HRESULT STDMETHODCALLTYPE SetWindow(HWND h,const RECT*r)override{
    parent=h;if(hwnd)SetParent(hwnd,h);return SetRect(r);
 }
 HRESULT STDMETHODCALLTYPE SetRect(const RECT*r)override{
    if(!r)return E_POINTER;area=*r;
    if(hwnd)MoveWindow(hwnd,r->left,r->top,r->right-r->left,r->bottom-r->top,TRUE);
    return S_OK;
 }
 HRESULT STDMETHODCALLTYPE DoPreview() override{
    if(!parent||hwnd||!w)return E_UNEXPECTED;
    hwnd=CreateWindowExW(0,L"STATIC",L"",WS_CHILD|WS_TABSTOP|WS_CLIPSIBLINGS|SS_NOTIFY,area.left,area.top,area.right-area.left,area.bottom-area.top,parent,nullptr,module,nullptr);
    if(!hwnd)return E_FAIL;
    HMODULE keep;
    if(!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS,(LPCWSTR)module,&keep)){Unload();return E_FAIL;}
    InterlockedIncrement(&w->ref);InterlockedIncrement(&objects);
    HANDLE thread=CreateThread(NULL,0,work,w,0,NULL);
    if(!thread){InterlockedDecrement(&objects);w->release();FreeLibrary(keep);Unload();return E_FAIL;}
    CloseHandle(thread);
    SetWindowLongPtrW(hwnd,GWLP_USERDATA,(LONG_PTR)this);
    SetWindowLongPtrW(hwnd,GWLP_WNDPROC,(LONG_PTR)proc);
    auto dpi=(UINT(WINAPI*)(HWND))GetProcAddress(GetModuleHandleW(L"user32.dll"),"GetDpiForWindow");
    unit=lim(MulDiv(29,dpi?dpi(hwnd):96,96),25,54);
    ShowWindow(hwnd,SW_SHOWNA);request();return S_OK;
 }
 HRESULT STDMETHODCALLTYPE Unload()override{
    if(hwnd){DestroyWindow(hwnd);hwnd=nullptr;}
    if(w){InterlockedExchange(&w->dead,1);SetEvent(w->wake);w->release();w=nullptr;}
    return S_OK;
 }
 HRESULT STDMETHODCALLTYPE SetFocus()override{if(hwnd)::SetFocus(hwnd);return S_OK;}
 HRESULT STDMETHODCALLTYPE QueryFocus(HWND *p)override{if(!p)return E_POINTER;*p=GetFocus();return S_OK;}
 HRESULT STDMETHODCALLTYPE TranslateAccelerator(MSG *m)override{
    if(!m)return E_POINTER;
    IPreviewHandlerFrame*f=nullptr;HRESULT hr=S_FALSE;
    if(site&&SUCCEEDED(site->QueryInterface(__uuidof(IPreviewHandlerFrame),(void**)&f))){
        hr=f->TranslateAccelerator(m);f->Release();
    }return hr;
 }
 HRESULT STDMETHODCALLTYPE SetSite(IUnknown*p)override{if(p)p->AddRef();if(site)site->Release();site=p;return S_OK;}
 HRESULT STDMETHODCALLTYPE GetSite(REFIID id,void **p)override{if(site)return site->QueryInterface(id,p);if(p)*p=nullptr;return E_FAIL;}
};
class Factory:public IClassFactory {
public:
 HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id,void**p)override{
    if(!p)return E_POINTER;*p=nullptr;if(id!=IID_IUnknown&&id!=IID_IClassFactory)return E_NOINTERFACE;
    *p=this;AddRef();return S_OK;
 }
 ULONG STDMETHODCALLTYPE AddRef()override{InterlockedIncrement(&objects);return 2;}
 ULONG STDMETHODCALLTYPE Release()override{InterlockedDecrement(&objects);return 1;}
 HRESULT STDMETHODCALLTYPE CreateInstance(IUnknown*outer,REFIID id,void**pp)override{
    if(outer)return CLASS_E_NOAGGREGATION;
    void*p=alloc(sizeof(Preview));if(!p)return E_OUTOFMEMORY;
    auto pv=new(p)Preview();auto hr=pv->QueryInterface(id,pp);pv->Release();return hr;
 }
 HRESULT STDMETHODCALLTYPE LockServer(BOOL on)override{if(on)AddRef();else Release();return S_OK;}
};
static Factory factory;
extern "C" __declspec(dllexport) HRESULT WINAPI DllGetClassObject(REFCLSID c,REFIID i,void**p){
 return c==clsid?factory.QueryInterface(i,p):CLASS_E_CLASSNOTAVAILABLE;
}
extern "C" __declspec(dllexport) HRESULT WINAPI DllCanUnloadNow(){return InterlockedCompareExchange(&objects,0,0)?S_FALSE:S_OK;}
