// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;
import android.content.Context;
import android.graphics.*;
import android.view.View;
import java.util.*;

final class Icons extends View {
    final Path path=new Path();
    final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
    int tint;float dp;
    Icons(Context c,String name,int color,float size){
        super(c);dp=size;tint=color;
        String data;
        switch(name) {
            case "contents":data="M8 5 L21 5 M8 12 L18 12 M8 19 L21 19 O3 5 1 O3 12 1 O3 19 1";break;
            case "note":data="M4 3 L20 3 Q21 3 21 5 L21 16 Q21 18 19 18 L10 18 L4 22 L4 18 Q2 18 2 16 L2 5 Q2 3 4 3 Z M7 8 L16 8 M7 13 L13 13";break;
            case "scroll":data="M4 2 L4 6 L20 6 L20 2 M4 22 L4 10 L20 10 L20 22 M8 14 L16 14 M8 18 L13 18";break;
            case "tune":data="M3 7 L7 7 M13 7 L21 7 O10 7 3 M3 17 L11 17 M17 17 L21 17 O14 17 3";break;
            case "flow":data="M3 4 L21 4 M3 9 L16 9 M3 14 L21 14 M3 19 L13 19";break;
            case "cards":data="M3 7 L18 7 L18 21 L3 21 Z M7 3 L22 3 L22 17 M7 12 L14 12 M7 16 L11 16";break;
            case "split":data="M3 4 L21 4 L21 20 L3 20 Z M12 4 L12 20";break;
            case "swap":data="M3 8 L21 8 L16 3 M21 16 L3 16 L8 21";break;
            case "bookmark":data="M6 3 L18 3 L18 21 L12 17 L6 21 Z";break;
            case "select":data="M4 3 L9 3 L9 5 M20 3 L15 3 L15 5 M12 5 L12 19 M8 19 L16 19 M3 9 L3 16 M21 9 L21 16";break;
            case "export":data="M4 10 L4 20 L20 20 L20 10 M7 8 L12 3 L17 8 M12 3 L12 15";break;
            case "audio":data="M2 9 L6 9 L12 4 L12 20 L6 15 L2 15 Z M16 9 Q19 12 16 15 M19 5 Q25 12 19 19";break;
            case "open":data="M2 18 L2 6 Q2 4 4 4 L9 4 L12 7 L19 7 Q21 7 21 9 L21 10 M2 19 L5 11 L23 11 L20 20 L3 20 Z";break;
            case "file":data="M5 21 L5 3 L14 3 L19 8 L19 21 Z M14 3 L14 8 L19 8 M8 13 L16 13 M8 16 L14 16";break;
            case "new":data="M5 21 L5 3 L14 3 L19 8 L19 21 Z M14 3 L14 8 L19 8 M9 14 L15 14 M12 11 L12 17";break;
            case "add":data="M12 4 L12 20 M4 12 L20 12";break;
            case "moon":data="M20 16 C12 20 4 11 9 3 C2 5 0 16 8 20 Q16 24 20 16 Z";break;
            case "sun":data="O12 12 4 M12 1 L12 4 M12 20 L12 23 M1 12 L4 12 M20 12 L23 12 M4 4 L6 6 M18 18 L20 20 M4 20 L6 18 M18 6 L20 4";break;
            case "next":data="M9 5 L16 12 L9 19";break;
            case "prev":data="M15 5 L8 12 L15 19";break;
            case "close":data="M5 5 L19 19 M19 5 L5 19";break;
            case "back":data="M11 5 L4 12 L11 19 M4 12 L21 12";break;
            case "search":data="O10 10 7 M15 15 L21 21";break;
            case "save":data="M12 2 L12 15 M6 10 L12 16 L18 10 M3 15 L3 21 L21 21 L21 15";break;
            case "check":data="M3 12 L9 18 L21 6";break;
            case "more":data="O12 5 1 O12 12 1 O12 19 1";break;
            case "undo":data="M9 5 L3 11 L9 17 M3 11 L14 11 Q21 11 21 19";break;
            case "redo":data="M15 5 L21 11 L15 17 M21 11 L10 11 Q3 11 3 19";break;
            case "pages":data="M3 3 L10 3 L10 10 L3 10 Z M14 3 L21 3 L21 10 L14 10 Z M3 14 L10 14 L10 21 L3 21 Z M14 14 L21 14 L21 21 L14 21 Z";break;
            case "pen":data="M4 15 L16 3 Q17 2 18 3 L21 6 L8 19 L3 20 Z M13 6 L18 10 M3 15 L8 19";break;
            case "highlight":data="M7 12 L16 3 L22 9 L13 18 L7 12 M11 16 L7 20 L4 17 L8 13 M2 21 L14 21";break;
            case "text":data="M4 8 L4 4 L20 4 L20 8 M12 4 L12 20 M8 20 L16 20";break;
            case "all":data="M3 3 L10 3 L10 10 L3 10 Z M14 7 L18 3 L22 7 L18 11 Z M3 14 L10 14 L10 21 L3 21 Z O18 17.5 3.5";break;
            case "replace":data="M3 4 L14 4 M8.5 4 L8.5 17 M5 17 L11 17 M12 21 L13 17 L20 10 L23 13 L16 20 Z";break;
            case "scan":data="M3 9 L3 4 L8 4 M16 4 L21 4 L21 9 M3 15 L3 20 L8 20 M16 20 L21 20 L21 15 M7 9 L17 9 M7 12 L17 12 M7 15 L13 15";break;
            case "redact":data="M3 5 L18 5 M3 10 L21 10 L21 14 L3 14 Z M3 19 L14 19 M4 12 L20 12";break;
            case "field":data="M3 5 L21 5 L21 19 L3 19 Z M7 9 L7 15 M10 12 L17 12";break;
            case "tick":data="M3 3 L21 3 L21 21 L3 21 Z M7 12 L10 15 L17 8";break;
            case "cert":data="O12 9 6 M8 14 L6 22 L12 19 L18 22 L16 14 M9 9 L11 11 L15 7";break;
            case "box":data="M3 4 L21 4 L21 20 L3 20 Z";break;
            case "line":data="M4 20 L20 4 O4 20 1 O20 4 1";break;
            case "sign":data="M2 17 C8 15 17 1 11 3 C5 5 2 21 9 18 L15 11 Q11 19 17 15 Q19 14 22 15 M3 21 L21 21";break;
            case "photo":data="M3 4 L21 4 L21 20 L3 20 Z O8 9 2 M4 18 L10 12 L13 15 L16 12 L21 17";break;
            case "move":data="M3 12 L21 12 M12 3 L12 21 M9 6 L12 3 L15 6 M9 18 L12 21 L15 18 M6 9 L3 12 L6 15 M18 9 L21 12 L18 15";break;
            case "erase":data="M3 14 L14 3 L22 11 L12 21 L9 21 Z M8 9 L16 17 M10 21 L21 21";break;
            case "rotate":data="M3 11 Q5 2 14 4 C23 6 23 20 13 21 Q7 21 5 17 M3 5 L3 11 L9 11";break;
            case "copy":data="M8 8 L21 8 L21 21 L8 21 Z M16 5 L16 3 L3 3 L3 16 L5 16";break;
            case "merge":data="M3 4 L8 4 L8 9 L16 9 L16 4 L21 4 M12 9 L12 19 M7 15 L12 20 L17 15";break;
            case "fit":data="M3 9 L3 3 L9 3 M15 3 L21 3 L21 9 M21 15 L21 21 L15 21 M9 21 L3 21 L3 15";break;
            case "trash":data="M3 6 L21 6 M5 6 L6 21 L18 21 L19 6 M9 6 L9 3 L15 3 L15 6 M10 10 L10 17 M14 10 L14 17";break;
            case "book":data="M12 6 Q7 3 2 5 L2 19 Q8 17 12 20 Q16 17 22 19 L22 5 Q16 3 12 6 L12 20";break;
            case "star":data="M12 2 L15 9 L22 9 L16 14 L18 21 L12 17 L6 21 L8 14 L2 9 L9 9 Z";break;
            case "info":data="O12 12 9 M12 11 L12 16 M12 7 L12 7.5";break;
            case "share":data="O5 12 3 O18 5 3 O18 19 3 M8 11 L15 6 M8 13 L15 18";break;
            default:data="O12 12 9 M8 12 L16 12";
        }
        String[] parts=data.replaceAll("([MLQCOZ])"," $1 ").trim().split("\\s+");
        int i=0;
        while(i<parts.length){
            char cmd=parts[i++].charAt(0);
            if(cmd=='Z'){path.close();continue;}
            float x=Float.parseFloat(parts[i++]),y=Float.parseFloat(parts[i++]);
            switch(cmd){
                case 'M':path.moveTo(x,y);break;
                case 'L':path.lineTo(x,y);break;
                case 'O':path.addCircle(x,y,Float.parseFloat(parts[i++]),Path.Direction.CW);break;
                case 'Q':path.quadTo(x,y,Float.parseFloat(parts[i++]),Float.parseFloat(parts[i++]));break;
                case 'C':path.cubicTo(x,y,Float.parseFloat(parts[i++]),Float.parseFloat(parts[i++]),Float.parseFloat(parts[i++]),Float.parseFloat(parts[i++]));break;
            }
        }
    }
    public void onDraw(Canvas c){
        float s=Math.min(dp*getResources().getDisplayMetrics().density,Math.min(getWidth(),getHeight()))/24f;
        c.save();c.translate((getWidth()-24*s)/2,(getHeight()-24*s)/2);c.scale(s,s);
        p.setColor(tint);p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(1.9f);
        p.setStrokeCap(Paint.Cap.ROUND);p.setStrokeJoin(Paint.Join.ROUND);c.drawPath(path,p);c.restore();
    }
}
