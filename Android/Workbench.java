// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;
import android.app.AlertDialog;
import android.security.KeyChain;
import android.text.InputFilter;
import android.view.*;
import android.widget.*;
import java.util.*;
import java.io.*;
import static dev.filer.reader.Book.*;

final class Workbench {
    final MainActivity a;
    Scan.Job running;
    Workbench(MainActivity a){this.a=a;}
    void tools(){
        LinearLayout body=a.col();a.pad(body,14,8);body.setBackgroundColor(a.card);
        AlertDialog d=a.dialog(null).create();
        LinearLayout panel=a.col();panel.setBackgroundColor(a.card);
        LinearLayout header=a.row();a.pad(header,12,4);
        TextView title=a.label("PDF tools",18,a.ink,true);a.pad(title,6,0);header.addView(title,a.expand());
        EditText search=a.entry("");search.setSingleLine(true);search.setHint("Find tools");search.setVisibility(View.GONE);
        header.addView(search,a.expand());
        a.addIcon(header,"search","Search tools",()->{
            boolean show=search.getVisibility()!=View.VISIBLE;
            title.setVisibility(show?View.GONE:View.VISIBLE);search.setVisibility(show?View.VISIBLE:View.GONE);
            if(show){
                search.requestFocus();
                search.post(()->a.getSystemService(android.view.inputmethod.InputMethodManager.class).showSoftInput(search,0));
            }else{
                search.setText("");a.getSystemService(android.view.inputmethod.InputMethodManager.class).hideSoftInputFromWindow(search.getWindowToken(),0);
            }
        });
        a.addIcon(header,"close","Close",d::dismiss);
        panel.addView(header);a.line(panel);
        row(body,d,"book","Reading view","Continuous scroll, reflow text and night mode",a.study::open);
        row(body,d,"note","Comments","Add sticky notes or review PDF comments",a.review::comments);
        row(body,d,"contents","Contents","Jump to a chapter in the PDF outline",a.review::contents);
        row(body,d,"split","Split view","Read two PDFs or compare pages",a.workspace::choose);
        row(body,d,"select","Select text","Copy, highlight, underline or strike through",()->a.select(SELECT));
        row(body,d,"export","Export a copy","Password, compression, text, comments or ZIP",a.output::menu);
        row(body,d,"audio","Read aloud","Use an installed offline voice",a.reading::aloud);
        row(body,d,"bookmark","Bookmarks","Save a place or pin this PDF",a.workspace::places);
        row(body,d,"scan","Scan & OCR","Make scans searchable offline",this::scan);
        row(body,d,"replace","Edit existing text","Replace a line or paragraph",this::replace);
        row(body,d,"field","Forms","Add fields or fill a PDF form",this::forms);
        row(body,d,"redact","Redact","Remove a region in an image-only copy",this::redact);
        row(body,d,"cert","Sign with certificate","Use an identity from Android",this::sign);
        row(body,d,"text","Headers and page numbers","Label selected pages in one step",a.output::labelPages);
        row(body,d,"pages","Organize pages","Reorder, merge, rotate or extract",a::grid);
        row(body,d,"tune","Customize toolbar","Put your favorite tools first",a::favorites);
        row(body,d,"split",a.prefs.getBoolean("compact",false)?"Show tool labels":"Compact toolbar","Change the space used by tools",a::compact);
        TextView empty=a.label("No matching tools",14,a.muted,false);empty.setVisibility(View.GONE);a.pad(empty,8,15);body.addView(empty);
        ScrollView sc=new ScrollView(a);sc.addView(body);panel.addView(sc,new LinearLayout.LayoutParams(-1,0,1));
        search.addTextChangedListener(new android.text.TextWatcher(){
            public void beforeTextChanged(CharSequence s,int start,int count,int after){}
            public void onTextChanged(CharSequence s,int start,int before,int count){}
            public void afterTextChanged(android.text.Editable text){
                String q=text.toString().trim().toLowerCase(Locale.ROOT);
                boolean match=false;
                for(int i=0;i<body.getChildCount()-1;i++){
                    View view=body.getChildAt(i);boolean ok=view.getTag().toString().contains(q);
                    view.setVisibility(ok?View.VISIBLE:View.GONE);match|=ok;
                }
                empty.setVisibility(match?View.GONE:View.VISIBLE);sc.scrollTo(0,0);
            }
        });
        d.setView(panel);d.show();
        Window win=d.getWindow();win.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        int height=Math.min(a.dp(760),(int)(a.getResources().getDisplayMetrics().heightPixels*.90));
        panel.setMinimumHeight(height);
        win.setLayout(Math.min(a.dp(510),a.getResources().getDisplayMetrics().widthPixels-a.dp(10)),height);
        if(a.getResources().getConfiguration().screenWidthDp<570)win.setGravity(Gravity.BOTTOM);
    }
    void row(LinearLayout group,AlertDialog d,String glyph,String name,String detail,Runnable action){
        LinearLayout item=a.row();a.pad(item,5,10);
        Icons i=new Icons(a,glyph,a.green,21);i.setBackground(a.shape(a.tint,12));
        item.addView(i,a.lp(a.dp(39),a.dp(39)));a.gap(item,11);
        LinearLayout labels=a.col();labels.addView(a.label(name,15,a.ink,true));a.gap(labels,3);
        labels.addView(a.label(detail,12,a.muted,false));item.addView(labels,a.expand());
        item.setTag((name+" "+detail).toLowerCase(Locale.ROOT));a.tap(item,a.card,12,()->{d.dismiss();action.run();});group.addView(item);
    }
    void redact(){
        a.dialog("Redact in a separate copy").setMessage("Drag over everything to remove. Cover a little extra at each edge. All pages in the saved copy become images. This removes text layers, comments, links, form fields and document metadata. The original remains unchanged.\n\nReview the saved copy before sharing. You can undo before closing.")
          .setPositiveButton("Draw regions",(d,i)->a.select(REDACT)).setNegativeButton("Cancel",null).show();
    }
    void forms(){
        a.menu("Forms",new String[]{"Fill an existing form","Draw a text field","Draw a checkbox"},i->{
            if(i==0)fill();else if(PdfTools.hasRedaction(a.book.state.pages))a.note("A redacted copy cannot keep fillable fields.");
            else a.select(i==1?FIELD:CHECK);
        });
    }
    void configure(Mark m,int index){
        if(m.type==CHECK){
            Mark copy=m.copy();copy.text="Yes".equals(copy.text)?"Off":"Yes";a.mark(copy,index);return;
        }
        EditText e=a.entry(m.text==null?"":m.text);e.setSingleLine(true);e.setHint("Leave blank for the recipient");
        a.ask("Text field value",e,"Apply",s->{Mark copy=m.copy();copy.text=s;a.mark(copy,index);});
    }
    void fill(){
        Book b=a.book;
        a.task("Reading form…",()->PdfTools.fields(b),list->{
            if(list.isEmpty()){a.note("No editable text fields or checkboxes found.");return;}
            String[] choices=new String[list.size()];
            for(int i=0;i<list.size();i++){
                PdfTools.Field f=list.get(i);choices[i]=f.name+(f.value.isEmpty()?"":"  ·  "+f.value);
            }
            a.menu("Fill form",choices,j->{
                PdfTools.Field f=list.get(j);
                if(f.box)a.menu(f.name,new String[]{"Checked","Unchecked"},i->applyValue(b,f.name,i==0?"Yes":"Off"));
                else a.ask(f.name,a.entry(f.value),"Apply",s->applyValue(b,f.name,s));
            });
        });
    }
    void applyValue(Book b,String name,String s){
        a.task("Updating field…",()->PdfTools.fill(b,name,s),frame->{b.commit(frame);a.update(true);a.note("Field updated. Use Save a copy to keep it.");});
    }
    void replace(){
        a.menu("Edit existing text",new String[]{"Choose a paragraph","Choose a line"},i->listText(i==0));
    }
    void listText(boolean para){
        Book b=a.book;Leaf p=b.state.page();
        a.task("Finding editable text…",()->Paragraphs.get(b,p,para),blocks->{
            if(blocks.isEmpty()){
                a.dialog("No supported text here").setMessage("Scans, outlines and some rotated or grouped text can’t be edited directly. Try OCR to read a scan or use Text to add a note.")
                    .setNeutralButton("Scan & OCR",(d,i)->scan()).setPositiveButton("Close",null).show();return;
            }
            String[] items=new String[blocks.size()];
            for(int i=0;i<items.length;i++){String v=blocks.get(i).value.trim();items[i]=v.length()>120?v.substring(0,119)+"…":v;}
            a.menu(para?"Choose a paragraph":"Choose a line",items,i->{
                Paragraphs.Block block=blocks.get(i);
                EditText e=a.entry(block.value);e.setMinLines(2);e.setMaxLines(7);
                e.setFilters(new InputFilter[]{new InputFilter.LengthFilter(Math.max(3000,block.value.length()+800))});
                a.ask("Replace using black sans serif",e,"Apply",s->{
                    if(s.equals(block.value))return;
                    Runnable edit=()->a.task("Replacing text…",()->Paragraphs.replace(b,block,s),frame->{
                        b.commit(frame);a.select(HAND);a.update(false);
                        a.note("Review the change. Use Text to edit it again.");
                    });
                    if(s.trim().isEmpty())a.dialog("Remove this text?").setMessage("Use Redact to remove sensitive information.").setPositiveButton("Remove",(d,j)->edit.run()).setNegativeButton("Cancel",null).show();
                    else if(Paragraphs.replacement(p,block,s).width<5)a.dialog("Small text").setMessage("The replacement will be smaller than 5 pt to fit the original space.").setPositiveButton("Apply",(d,j)->edit.run()).setNegativeButton("Cancel",null).show();
                    else edit.run();
                });
            });
        });
    }
    void scan(){
        Book b=a.book;if(b==null||b.locked)return;
        if(PdfTools.hasRedaction(b.state.pages)){a.note("Reopen the redacted copy to scan it.");return;}
        LinearLayout panel=a.col();panel.setBackgroundColor(a.card);a.pad(panel,20,15);
        panel.addView(a.label("Recognize words on this device. Filer skips areas with selectable text when adding a search layer.",14,a.muted,false));
        a.gap(panel,14);panel.addView(a.label("Pages",14,a.ink,true));
        EditText pages=a.entry(""+(b.state.index+1));pages.setSingleLine(true);pages.setHint("1-3,5 or odd, even, all");panel.addView(pages);
        LinearLayout picks=a.row();picks.addView(a.pill("Current",a.tint,a.green,()->pages.setText(""+(b.state.index+1))));a.gap(picks,10);
        picks.addView(a.pill("All pages",a.tint,a.green,()->pages.setText("1-"+b.state.pages.size())));panel.addView(picks);
        a.gap(panel,17);panel.addView(a.label("Recognition language",14,a.ink,true));
        RadioGroup languages=new RadioGroup(a);int prior=a.prefs.getInt("ocr-language",0);
        String[] names={"English","Uzbek (Latin)","English + Uzbek"};String[] codes={"eng","uzb","eng+uzb"};
        for(int j=0;j<3;j++){
            RadioButton r=new RadioButton(a);r.setId(View.generateViewId());r.setText(names[j]);r.setTextColor(a.ink);
            languages.addView(r);if(j==prior)r.setChecked(true);
        }
        panel.addView(languages);ScrollView scroll=new ScrollView(a);scroll.addView(panel);
        AlertDialog box=a.dialog("Scan & OCR").setView(scroll).setNegativeButton("Cancel",null).setPositiveButton("Recognize",null).create();
        box.show();box.getButton(-1).setOnClickListener(v->{
            try{
                int[] list=range(pages.getText().toString(),b.state.pages.size());
                if(list.length>60)throw new IllegalArgumentException("Scan up to 60 pages per batch.");
                int k=languages.indexOfChild(languages.findViewById(languages.getCheckedRadioButtonId()));
                if(k<0)k=0;a.prefs.edit().putInt("ocr-language",k).apply();
                box.dismiss();scanPages(b,list,codes[k]);
            }catch(IllegalArgumentException e){pages.setError(e.getMessage());}
        });
    }
    void scanPages(Book b,int[] pages,String code){
        Scan.Job job=new Scan.Job(b,pages,code,a::progress);running=job;
        a.task("Preparing offline OCR…",job::run,results->{
            running=null;
            if(job.cancelled.get()){a.note("OCR stopped. No pages changed.");return;}
            if(results.isEmpty()){a.note("No words recognized. Try a clearer, upright image.");return;}
            StringBuilder words=new StringBuilder();int confidence=0;
            for(int i:pages){
                Scan.Layer layer=results.get(i);if(layer==null)continue;
                if(pages.length>1)words.append("Page ").append(i+1).append("\n");
                words.append(layer.text).append("\n\n");confidence+=layer.confidence;
            }
            boolean hasNew=false;for(Scan.Layer layer:results.values())if(!layer.words.isEmpty())hasNew=true;
            final String result=words.toString().trim();LinearLayout view=a.col();view.setBackgroundColor(a.card);a.pad(view,18,14);
            view.addView(a.label(results.size()+" of "+pages.length+" pages  ·  "+confidence/results.size()+"% mean confidence",13,a.green,true));
            a.gap(view,8);view.addView(a.label(hasNew?"Check for mistakes. Adding a layer makes the page searchable when you save a copy.":"These words are already selectable. No new layer is needed.",13,a.muted,false));
            TextView content=a.label(result,15,a.ink,false);content.setTextIsSelectable(true);ScrollView scroll=new ScrollView(a);
            scroll.addView(content);a.gap(view,11);view.addView(scroll,a.lp(-1,a.dp(225)));
            a.dialog("Recognized text").setView(view).setNegativeButton("Close",null)
                .setNeutralButton("Copy",(d,i)->{a.getSystemService(android.content.ClipboardManager.class).setPrimaryClip(android.content.ClipData.newPlainText("OCR",result));a.note("Copied");})
                .setPositiveButton(hasNew?"Add layer":null,(d,i)->{Scan.apply(b,results);a.update(false);a.note("OCR added. Save a copy to keep it.");}).show();
        },e->{running=null;if(job.cancelled.get())a.note("OCR stopped.");else a.error(e);},job.cancelled);
    }
    void sign(){
        Book b=a.book;if(b==null||b.locked)return;
        a.dialog("Sign a separate PDF").setMessage("Choose a certificate installed in Android. Your name and certificate will be embedded in the signed file. Filer checks the signature locally. Recipients decide which certificates they trust. Use an unsigned PDF.")
            .setNegativeButton("Cancel",null).setPositiveButton("Choose certificate",(d,i)->{
                try{
                    KeyChain.choosePrivateKeyAlias(a,alias->a.runOnUiThread(()->{
                        if(!a.alive||a.book!=b||alias==null||a.busy)return;
                        a.dialog("Sign with "+alias+"?").setMessage(b.title).setNegativeButton("Cancel",null)
                          .setPositiveButton("Sign copy",(dlg,x)->a.task("Signing and checking PDF…",()->CertificatePdf.sign(b,alias),file->
                            a.chooseDestination(file,b,b.state,stem(b.title)+" - signed.pdf","application/pdf",false,false))).show();
                    }),new String[]{"RSA","EC"},null,(String)null,-1,null);
                }catch(Exception ex){a.error(ex);}
            }).show();
    }
}
