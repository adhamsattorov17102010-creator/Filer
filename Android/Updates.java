// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;
import android.content.*;
import android.content.pm.*;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import java.util.*;
import java.io.*;
import java.net.*;
import java.security.MessageDigest;
import java.util.concurrent.atomic.AtomicBoolean;
import javax.net.ssl.HttpsURLConnection;
import org.json.*;

/** Optional checks against the Android tags. No document or personal data in requests. */
final class Updates {
    static final String REPO="adhamsattorov17102010-creator/Filer";
    static final String WEB="https://github.com/"+REPO+"/releases";
    static final String FEED="https://api.github.com/repos/"+REPO+"/releases?per_page=50";
    static final String MIME="application/vnd.android.package-archive",VERSION="1.2.0";
    static class Release {
        String name,url,digest,notes;long size;
    }
    static long number(String s){
        if(s==null||!s.matches("[0-9]{1,4}\\.[0-9]{1,4}\\.[0-9]{1,4}"))return -1;
        String[] n=s.split("\\.");return Long.parseLong(n[0])*100000000L+Long.parseLong(n[1])*10000L+Long.parseLong(n[2]);
    }
    static Release latest(String response)throws Exception{
        JSONArray tags=new JSONArray(response);long best=number(VERSION);Release result=null;
        for(int i=0;i<tags.length();i++){
            JSONObject tag=tags.getJSONObject(i);String id=tag.optString("tag_name");
            if(tag.optBoolean("draft")||!id.startsWith("android-v"))continue;
            String ver=id.substring(9);long num=number(ver);if(num<=best)continue;
            JSONArray files=tag.optJSONArray("assets");if(files==null)continue;
            for(int j=0;j<files.length();j++){
                JSONObject f=files.getJSONObject(j);String url=WEB+"/download/"+id+"/Filer.apk",digest=f.optString("digest");
                long size=f.optLong("size");
                if(!"Filer.apk".equals(f.optString("name"))||!url.equals(f.optString("browser_download_url"))||
                    !digest.matches("sha256:[a-f0-9]{64}")||size<1000||size>145000000)continue;
                Release rel=new Release();rel.name=ver;rel.url=url;rel.digest=digest.substring(7);rel.size=size;
                rel.notes=tag.optString("body","").replace("**","").trim();
                if(rel.notes.length()>550)rel.notes=rel.notes.substring(0,550)+"…";
                result=rel;best=num;
            }
        }
        return result;
    }
    static void receive(String location,OutputStream to,long max,AtomicBoolean cancelled,MainActivity activity)throws Exception{
        URL url=new URL(location);
        for(int count=0;count<5;count++){
            String host=url.getHost().toLowerCase(Locale.ROOT);
            if(!url.getProtocol().equals("https")||url.getUserInfo()!=null||url.getPort()!=-1||
                !(host.equals("api.github.com")||host.equals("github.com")||host.equals("release-assets.githubusercontent.com")||host.equals("objects.githubusercontent.com")))
                throw new IOException("Unknown release location.");
            HttpsURLConnection c=(HttpsURLConnection)url.openConnection();
            c.setInstanceFollowRedirects(false);c.setConnectTimeout(10000);c.setReadTimeout(18000);
            c.setRequestProperty("User-Agent","Filer-Android/"+VERSION);c.setUseCaches(false);
            try{
                int status=c.getResponseCode();
                if(status==301||status==302||status==303||status==307||status==308){
                    String dest=c.getHeaderField("Location");if(dest==null)throw new IOException("Missing download location.");
                    url=new URL(url,dest);continue;
                }
                if(status!=200)throw new IOException("GitHub could not provide the release. Try again later.");
                try(InputStream in=c.getInputStream()){
                    long total=0;int last=-1;byte[] bytes=new byte[65536];int n;
                    while((n=in.read(bytes))>=0){
                        if(cancelled.get())throw new InterruptedIOException();
                        if((total+=n)>max)throw new IOException("Unexpected file size.");
                        to.write(bytes,0,n);int pct=(int)(total*100/max);
                        if(activity!=null&&pct!=last){last=pct;activity.progress("Downloading Filer  ·  "+pct+"%");}
                    }
                    to.flush();return;
                }
            }finally{c.disconnect();}
        }throw new IOException("Too many download redirects.");
    }
    static Release check()throws Exception{
        ByteArrayOutputStream out=new ByteArrayOutputStream();receive(FEED,out,3000000,new AtomicBoolean(),null);
        return latest(out.toString("UTF-8"));
    }
    static File packageFile(Context a){return new File(a.getCacheDir(),"Filer-update.apk");}
    static void verifyBytes(File file,Release rel)throws Exception{
        if(file.length()!=rel.size)throw new IOException("Incomplete download.");
        MessageDigest digest=MessageDigest.getInstance("SHA-256");
        try(InputStream in=new BufferedInputStream(new FileInputStream(file))){
            byte[] buf=new byte[65536];int n;while((n=in.read(buf))>0)digest.update(buf,0,n);
        }
        StringBuilder hex=new StringBuilder();for(byte x:digest.digest())hex.append(String.format(Locale.ROOT,"%02x",x&255));
        if(!rel.digest.contentEquals(hex))throw new IOException("File verification failed.");
    }
    @SuppressWarnings("deprecation")
    static void verify(Context a,File file,Release rel)throws Exception{
        verifyBytes(file,rel);PackageManager pm=a.getPackageManager();
        int flags=Build.VERSION.SDK_INT>=28?PackageManager.GET_SIGNING_CERTIFICATES:PackageManager.GET_SIGNATURES;
        PackageInfo me=pm.getPackageInfo(a.getPackageName(),flags),apk=pm.getPackageArchiveInfo(file.getAbsolutePath(),flags);
        if(apk==null||!me.packageName.equals(apk.packageName)||apk.versionCode<=me.versionCode||!rel.name.equals(apk.versionName))
            throw new IOException("This is not a newer Filer build.");
        Signature[] local=Build.VERSION.SDK_INT>=28?me.signingInfo.getApkContentsSigners():me.signatures;
        Signature[] next=Build.VERSION.SDK_INT>=28?apk.signingInfo.getApkContentsSigners():apk.signatures;
        if(local==null||next==null||next.length!=1||local.length!=1||!next[0].equals(local[0]))
            throw new IOException("Publisher verification failed. Installation stopped.");
    }
    final MainActivity a;
    Updates(MainActivity a){this.a=a;}
    void options(){
        boolean enabled=a.prefs.getBoolean("auto",false);
        a.menu("Updates  ·  "+VERSION,new String[]{"Check for updates",enabled?"Turn off daily checks":"Turn on daily checks","Releases on GitHub"},i->{
            if(i==0)manual();
            if(i==1){a.prefs.edit().putBoolean("auto",!enabled).apply();
                a.note(enabled?"Daily checks off":"Checks GitHub once a day when you open Filer.");if(!enabled)manual();}
            if(i==2)a.startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(WEB)));
        });
    }
    void manual(){a.task("Checking GitHub…",Updates::check,r->{record();available=null;if(r==null)a.note("No newer Android release found.");else offer(r);},
        e->a.dialog("Update check unavailable").setMessage("Check your internet connection or try later.").setPositiveButton("OK",null).show(),null);}
    void record(){a.prefs.edit().putLong("checkTime",System.currentTimeMillis()).apply();}
    Release available;
    void showOnHome(){
        if(available==null||!a.alive||a.isFinishing()||!a.hasWindowFocus()||a.book!=null||a.busy||a.workspace.restoring)return;
        Release r=available;available=null;
        if(a.prefs.getBoolean("auto",false)&&!r.name.equals(a.prefs.getString("skipVersion","")))offer(r);
    }
    void automatic(){
        if(!a.prefs.getBoolean("auto",false)||System.currentTimeMillis()-a.prefs.getLong("checkTime",0)<86400000L)return;
        Thread t=new Thread(()->{try{Release r=check();record();a.runOnUiThread(()->{
            if(r!=null&&a.alive){available=r;showOnHome();}
        });}catch(Exception ignored){}},"Filer release check");t.setDaemon(true);t.start();
    }
    boolean clean(){
        for(Book b:a.tabs)if(b.dirty()){a.note("Save or close edited documents first.");return false;}return true;
    }
    void offer(Release rel){
        String size=String.format(Locale.ROOT,"%.1f MB",rel.size/1000000d);
        a.dialog("Filer "+rel.name+" is available").setMessage("Android update  ·  "+size+"\n\n"+rel.notes)
            .setNegativeButton("Later",null).setNeutralButton("Skip",(d,k)->{
                a.prefs.edit().putString("skipVersion",rel.name).apply();
                a.note("Skipped "+rel.name+". You can still check manually.");
            }).setPositiveButton("Download",(d,k)->download(rel)).show();
    }
    void download(Release rel){
        if(!clean())return;AtomicBoolean stop=new AtomicBoolean();
        a.task("Downloading…",()->{
            File temp=File.createTempFile("update-",".apk",a.getCacheDir());
            try{
                try(OutputStream to=new FileOutputStream(temp)){receive(rel.url,to,rel.size,stop,a);}
                if(stop.get())throw new InterruptedIOException();verify(a,temp,rel);
                if(!temp.renameTo(packageFile(a)))throw new IOException("Unable to prepare installer.");return rel;
            }finally{temp.delete();}
        },r->{if(!stop.get())confirm(r);},e->{if(!stop.get())a.note("Download or verification failed. Update stopped.");},stop);
    }
    Release waiting;
    void confirm(Release rel){
        if(!clean())return;
        boolean ok=a.getPackageManager().canRequestPackageInstalls();
        a.dialog("Verified Filer "+rel.name).setMessage(ok?"The file and signing certificate match. Android will ask you to confirm installation.":
            "Android requires per-app installation permission for direct updates. You can review this setting or cancel.")
            .setNegativeButton("Cancel",null).setPositiveButton(ok?"Install":"Review setting",(d,k)->{
                if(!clean())return;
                try{
                    if(!a.getPackageManager().canRequestPackageInstalls()){
                        waiting=rel;a.startActivityForResult(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,Uri.parse("package:"+a.getPackageName())),81);return;
                    }
                    a.task("Verifying installer…",()->{verify(a,packageFile(a),rel);return rel;},r->{
                        if(clean())a.startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(ShareProvider.UPDATE,MIME).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
                    });
                }catch(Exception e){a.error(e);}
            }).show();
    }
}
