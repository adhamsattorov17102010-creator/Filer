// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;
import android.content.*;
import android.database.*;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.*;
import java.util.*;

/** Read-only exports and verified updates. A camera can write only its random, pre-created photo. */
public final class ShareProvider extends ContentProvider {
    static final String AUTHORITY="dev.filer.reader.files";
    static final Uri UPDATE=Uri.parse("content://"+AUTHORITY+"/updates/Filer.apk");
    static Uri createPhoto(Context c)throws IOException{
        File dir=new File(c.getCacheDir(),"captures");
        if(!dir.isDirectory()&&!dir.mkdirs())throw new IOException("Camera storage unavailable.");
        String token=UUID.randomUUID().toString()+".jpg";
        if(!new File(dir,token).createNewFile())throw new IOException("Could not prepare the photo.");
        return new Uri.Builder().scheme("content").authority(AUTHORITY).appendPath("camera").appendPath(token).build();
    }
    static File photo(Context c,Uri u){
        if(u==null||!AUTHORITY.equals(u.getAuthority()))return null;
        List<String> p=u.getPathSegments();
        if(p.size()!=2||!"camera".equals(p.get(0))||!p.get(1).matches("[a-f0-9-]{36}\\.jpg"))return null;
        File f=new File(new File(c.getCacheDir(),"captures"),p.get(1));return f.isFile()?f:null;
    }
    static Uri prepare(Context c,File source,String label)throws IOException {
        File folder=new File(c.getCacheDir(),"shared");folder.mkdirs();
        String token=UUID.randomUUID().toString();
        File target=new File(folder,token+".pdf");
        try(InputStream in=new FileInputStream(source);OutputStream out=new FileOutputStream(target)){Book.copy(in,out,Long.MAX_VALUE);}
        return new Uri.Builder().scheme("content").authority(AUTHORITY).appendPath(token).appendPath(label).build();
    }
    private File check(Uri u)throws FileNotFoundException{
        File capture=photo(getContext(),u);if(capture!=null)return capture;
        if(UPDATE.equals(u)&&Updates.packageFile(getContext()).isFile())return Updates.packageFile(getContext());
        List<String> path=u.getPathSegments();
        if(!AUTHORITY.equals(u.getAuthority())||path.size()!=2||!path.get(0).matches("[0-9a-f-]{36}"))throw new FileNotFoundException();
        File f=new File(new File(getContext().getCacheDir(),"shared"),path.get(0)+".pdf");
        if(!f.isFile())throw new FileNotFoundException();return f;
    }
    public boolean onCreate(){return true;}
    public String getType(Uri u){return UPDATE.equals(u)?Updates.MIME:photo(getContext(),u)!=null?"image/jpeg":"application/pdf";}
    public ParcelFileDescriptor openFile(Uri u,String mode)throws FileNotFoundException{
        File f=photo(getContext(),u);
        if(f!=null&&("w".equals(mode)||"wt".equals(mode)||"rw".equals(mode)||"rwt".equals(mode)))
            return ParcelFileDescriptor.open(f,ParcelFileDescriptor.parseMode(mode)&~ParcelFileDescriptor.MODE_CREATE);
        if(!"r".equals(mode))throw new FileNotFoundException();return ParcelFileDescriptor.open(check(u),ParcelFileDescriptor.MODE_READ_ONLY);
    }
    public Cursor query(Uri u,String[] fields,String sel,String[] args,String order){
        try{
            File f=check(u);String[] keys=fields==null?new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE}:fields;
            MatrixCursor cursor=new MatrixCursor(keys);Object[] row=new Object[keys.length];
            for(int i=0;i<keys.length;i++){
                if(keys[i].equals(OpenableColumns.DISPLAY_NAME))row[i]=u.getLastPathSegment();
                else if(keys[i].equals(OpenableColumns.SIZE))row[i]=f.length();
            }
            cursor.addRow(row);return cursor;
        }catch(IOException e){return null;}
    }
    public Uri insert(Uri u,ContentValues values){throw new UnsupportedOperationException();}
    public int delete(Uri u,String s,String[] a){throw new UnsupportedOperationException();}
    public int update(Uri u,ContentValues v,String s,String[] a){throw new UnsupportedOperationException();}
}
