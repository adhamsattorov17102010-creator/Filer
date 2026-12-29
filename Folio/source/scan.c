// SPDX-License-Identifier: AGPL-3.0-or-later
// One WIA acquisition in its own process. Send the resulting image via stdout.
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <oleauto.h>
#include <objbase.h>

static HRESULT call(IDispatch *object, WCHAR *method, WORD flags, VARIANT *args, UINT count, VARIANT *result){
    DISPID id=0;
    HRESULT hr=IDispatch_GetIDsOfNames(object,&IID_NULL,&method,1,LOCALE_USER_DEFAULT,&id);
    if(FAILED(hr))return hr;
    DISPPARAMS params={args,NULL,count,0};
    return IDispatch_Invoke(object,id,&IID_NULL,LOCALE_USER_DEFAULT,flags,&params,result,NULL,NULL);
}
static int getpage(void){
    CLSID clsid;
    IDispatch *dialog=NULL;
    VARIANT image, vector, data;
    VariantInit(&image); VariantInit(&vector); VariantInit(&data);
    int result=11;
    HRESULT hr=CLSIDFromProgID(L"WIA.CommonDialog",&clsid);
    if(FAILED(hr))return 10;
    hr=CoCreateInstance(&clsid,NULL,CLSCTX_INPROC_SERVER|CLSCTX_LOCAL_SERVER,&IID_IDispatch,(void**)&dialog);
    if(FAILED(hr))return 10;
    VARIANT args[7];
    for(int i=0;i<7;i++)VariantInit(&args[i]);
    for(int i=0;i<3;i++){
        V_VT(&args[i])=VT_BOOL;
        V_BOOL(&args[i])=i==1 ? VARIANT_TRUE : VARIANT_FALSE;
    }
    V_VT(&args[3])=VT_BSTR;
    V_BSTR(&args[3])=SysAllocString(L"{B96B3CAF-0728-11D3-9D7B-0000F81EF32E}");
    for(int i=4;i<7;i++){V_VT(&args[i])=VT_I4;V_I4(&args[i])=i==6 ? 1 : 0;}
    hr=call(dialog,L"ShowAcquireImage",DISPATCH_METHOD,args,7,&image);
    VariantClear(&args[3]);
    if(hr==HRESULT_FROM_WIN32(ERROR_CANCELLED)||hr==E_ABORT){result=2;goto done;}
    if(FAILED(hr))goto done;
    if(V_VT(&image)!=VT_DISPATCH||!V_DISPATCH(&image)){result=2;goto done;}
    result=12;
    hr=call(V_DISPATCH(&image),L"FileData",DISPATCH_PROPERTYGET,NULL,0,&vector);
    if(FAILED(hr)||V_VT(&vector)!=VT_DISPATCH||!V_DISPATCH(&vector))goto done;
    hr=call(V_DISPATCH(&vector),L"BinaryData",DISPATCH_PROPERTYGET,NULL,0,&data);
    if(FAILED(hr)||V_VT(&data)!=(VT_ARRAY|VT_UI1))goto done;
    SAFEARRAY *sa=V_ARRAY(&data);LONG first,last;
    if(!sa||SafeArrayGetDim(sa)!=1||FAILED(SafeArrayGetLBound(sa,1,&first))||FAILED(SafeArrayGetUBound(sa,1,&last))||last<first)goto done;
    LONGLONG size=1LL+last-first;
    if(size>268435456){result=13;goto done;}
    BYTE *ptr=NULL;
    if(FAILED(SafeArrayAccessData(sa,(void**)&ptr)))goto done;
    HANDLE pipe=GetStdHandle(STD_OUTPUT_HANDLE);
    DWORD n=0;
    while(size>0){
        if(!WriteFile(pipe,ptr,size>65536?65536:(DWORD)size,&n,NULL)||!n)break;
        size-=n;ptr+=n;
    }
    if(!size)result=0;
    SafeArrayUnaccessData(sa);
done:
    VariantClear(&data);VariantClear(&vector);VariantClear(&image);
    IDispatch_Release(dialog);
    return result;
}
int main(void){
    if(FAILED(CoInitializeEx(NULL,COINIT_APARTMENTTHREADED)))return 10;
    int code=getpage();
    CoUninitialize();return code;
}
