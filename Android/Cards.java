// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.app.AlertDialog;
import android.graphics.*;
import android.text.*;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.atomic.AtomicBoolean;
import static dev.filer.reader.Book.*;

/** Question and answer are intentionally visible in a regular PDF note on the source page. */
final class Cards {
    static final String PREFIX="Study card\n",BREAK="\n\nAnswer\n";
    final MainActivity a;
    Cards(MainActivity a){this.a=a;}
    static class Card {
        String question,answer;
        Review.Item origin;
        Card(String q,String ans,Review.Item item){question=q;answer=ans;origin=item;}
    }
    static String encode(String q,String answer){return PREFIX+q.trim()+BREAK+answer.trim();}
    static Card decode(Review.Item row){
        if(row==null||row.title==null)return null;
        String t=row.title.replace("\r\n","\n").replace('\r','\n');
        if(!t.startsWith(PREFIX))return null;
        int split=t.indexOf(BREAK,PREFIX.length());
        if(split<0)return null;
        String q=t.substring(PREFIX.length(),split).trim(),answer=t.substring(split+BREAK.length()).trim();
        if(q.isEmpty()||answer.isEmpty()||q.length()>480||answer.length()>3000)return null;
        return new Card(q,answer,row);
    }
    static ArrayList<Card> load(Book doc,AtomicBoolean stop)throws IOException{
        if(doc.locked||PdfTools.hasRedaction(doc.state.pages))throw new IOException("Cards are unavailable in protected documents and during redaction.");
        Review.Index notes=Review.notes(doc,stop);
        if(notes.partial)throw new IOException("Some notes are unreadable. Check the comments list first.");
        ArrayList<Card> rows=new ArrayList<>();
        for(Review.Item item:notes){Card card=decode(item);if(card!=null)rows.add(card);}
        return rows;
    }
    boolean available(){
        if(a.book==null||a.book.locked)return false;
        if(PdfTools.hasRedaction(a.book.state.pages)){a.note("Save and reopen the redacted copy before creating cards.");return false;}
        return true;
    }
    void menu(){
        if(!available())return;
        Book b=a.book;AtomicBoolean stop=new AtomicBoolean();
        a.task("Finding study cards…",()->load(b,stop),cards->{
            if(stop.get())return;
            if(cards.isEmpty()){
                a.dialog("Study cards").setMessage("Select a passage and choose Make a study card to use it as the answer. Or write both sides yourself.\n\nCards are ordinary PDF notes. Anyone who opens your saved copy can read the answers.")
                  .setPositiveButton("New card",(d,i)->create("",null))
                  .setNeutralButton("Select text",(d,i)->a.select(SELECT)).setNegativeButton("Close",null).show();
                return;
            }
            a.menu(cards.size()+(cards.size()==1?" study card":" study cards"),new String[]{
                "Practice","Browse cards","New card","Export practice PDF"},i->{
                if(i==0){Collections.shuffle(cards);practice(new Round(cards));}
                if(i==1)browse(cards);
                if(i==2)create("",null);
                if(i==3)export(cards);
            });
        },a::error,stop);
    }
    void browse(List<Card> cards){
        Review.Index rows=new Review.Index();Map<Review.Item,Card> items=new IdentityHashMap<>();
        for(Card c:cards){
            Review.Item row=new Review.Item(c.origin.page,c.question,"Page "+(c.origin.page+1));rows.add(row);items.put(row,c);
        }
        a.review.show("Study cards","Search questions",rows,row->{
            Card card=items.get(row);
            boolean edit=card.origin.id!=null||card.origin.mark>=0;
            String[] options=edit?new String[]{"Practice this card","Open source page","Edit card"}:new String[]{"Practice this card","Open source page"};
            a.menu(card.question,options,i->{
                if(i==0)practice(new Round(Collections.singletonList(card)));
                else{a.go(row.page);a.select(HAND);if(i==2)compose(card,null);}
            });
        },"New card",()->create("",null));
    }
    static final class Round {
        final ArrayDeque<Card> pending;
        final int total;
        int retries=0;
        Round(List<Card> cards){pending=new ArrayDeque<>(cards);total=cards.size();}
        void score(boolean known){Card c=pending.removeFirst();if(!known){pending.addLast(c);retries++;}}
    }
    void practice(Round round){
        if(round.pending.isEmpty()){
            a.dialog("Practice complete").setMessage(round.total+" learned   ·   "+round.retries+" repeated")
                .setNegativeButton("Done",null).setPositiveButton("Study cards",(d,i)->menu()).show();return;
        }
        Card c=round.pending.peekFirst();AlertDialog d=a.dialog(null).create();
        LinearLayout body=a.col();a.pad(body,18,13);body.setBackgroundColor(a.card);
        LinearLayout head=a.row();head.addView(a.label((round.total-round.pending.size())+" of "+round.total+" learned",14,a.green,true),a.expand());
        a.addIcon(head,"close","End practice",d::dismiss);body.addView(head);
        LinearLayout content=a.col();a.gap(content,10);
        TextView q=a.label(c.question,21,a.ink,true);q.setLineSpacing(0,1.15f);content.addView(q);
        a.gap(content,20);
        LinearLayout reveal=a.col();a.line(reveal);a.gap(reveal,18);reveal.addView(a.label("Answer",13,a.green,true));
        a.gap(reveal,6);TextView answer=a.label(c.answer,17,a.ink,false);answer.setLineSpacing(0,1.2f);
        answer.setTextIsSelectable(true);reveal.addView(answer);a.gap(reveal,14);content.addView(reveal);reveal.setVisibility(View.GONE);
        ScrollView sc=new ScrollView(a);sc.addView(content);
        body.addView(sc,new LinearLayout.LayoutParams(-1,-2,1));
        body.addView(a.pill("Open source · page "+(c.origin.page+1),0,a.green,()->{d.dismiss();a.go(c.origin.page);a.select(HAND);}));
        a.gap(body,8);
        LinearLayout answers=a.row();
        answers.addView(a.pill("Again",a.tint,a.green,()->{d.dismiss();round.score(false);practice(round);}),a.expand());
        a.gap(answers,8);answers.addView(a.pill("Got it",MainActivity.mint,0xff072619,()->{d.dismiss();round.score(true);practice(round);}),a.expand());
        answers.setVisibility(View.GONE);
        TextView see=a.pill("Reveal answer",a.tint,a.green,()->{});
        see.setOnClickListener(v->{reveal.setVisibility(View.VISIBLE);v.setVisibility(View.GONE);answers.setVisibility(View.VISIBLE);});
        body.addView(see);body.addView(answers);d.setView(body);d.show();
    }
    void create(String text,RectF quote){
        if(!available())return;
        if(text.length()>3000){a.note("Select a shorter passage for the answer.");return;}
        compose(new Card("",text,null),quote);
    }
    void compose(Card c,RectF quote){
        if(!available())return;
        Book b=a.book;Leaf leaf=b.state.page();boolean fresh=c.origin==null;
        LinearLayout body=a.col();a.pad(body,18,13);body.setBackgroundColor(a.card);
        body.addView(a.label("Question   ·   page "+(b.state.index+1),13,a.green,true));
        EditText q=a.entry(c.question);q.setSingleLine(true);q.setFilters(new InputFilter[]{new InputFilter.LengthFilter(480)});
        q.setHint("What do you want to remember?");body.addView(q);a.gap(body,12);
        body.addView(a.label("Answer",13,a.green,true));EditText t=a.entry(c.answer);
        t.setMinLines(2);t.setMaxLines(6);t.setGravity(Gravity.START|Gravity.TOP);t.setHint("Type your answer");
        t.setFilters(new InputFilter[]{new InputFilter.LengthFilter(3000)});body.addView(t);
        body.addView(a.label("Both sides appear in the PDF’s comments. Save a copy to keep this card.",13,a.muted,false));
        ScrollView sc=new ScrollView(a);sc.addView(body);
        AlertDialog d=a.dialog(fresh?"New study card":"Edit card").setView(sc).setNegativeButton("Cancel",null)
            .setPositiveButton(fresh?"Add card":"Apply",null).create();
        d.show();d.getButton(-1).setOnClickListener(v->{
            String question=q.getText().toString().trim(),answer=t.getText().toString().trim();
            if(question.isEmpty()){q.setError("Add a question.");return;}
            if(answer.isEmpty()){t.setError("Add an answer.");return;}
            if(a.book!=b||b.state.page()!=leaf){d.dismiss();return;}
            String text=encode(question,answer);
            if(fresh){
                Mark mark=new Mark(NOTE,0xffffcb43,1);mark.text=text;mark.turn=leaf.turn;
                mark.w=mark.h=Math.min(24,Math.min(leaf.viewWidth(),leaf.viewHeight()));
                int n=Review.targets(leaf).size();for(Mark m:leaf.marks)if(m.type==NOTE)n++;
                float base=quote==null?22+30*n:quote.top;
                mark.x=Math.max(0,leaf.viewWidth()-mark.w-9);
                mark.y=Math.max(0,Math.min(leaf.viewHeight()-mark.h,base%Math.max(1,leaf.viewHeight()-mark.h)));
                a.mark(mark,-1);
            }else if(c.origin.mark>=0){
                Mark m=leaf.marks.get(c.origin.mark).copy();m.text=text;a.mark(m,c.origin.mark);
            }else if(c.origin.id!=null){b.changedPage().revisions.put(c.origin.id,text);a.update(false);}
            d.dismiss();a.select(HAND);a.note("Saved in this tab. Practice in Tools → Study cards.");
        });
        q.requestFocus();d.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE|WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
    }
    void export(List<Card> cards){
        a.menu("Practice PDF",new String[]{"Questions only","Questions with separate answer key"},pick->{
            Book b=a.book;AtomicBoolean stop=new AtomicBoolean();
            a.task("Preparing practice pages…",()->worksheet(b,cards,pick==1,stop),file->{
                if(stop.get())file.delete();else a.output.destination(b,file," - practice.pdf","application/pdf");
            },err->{if(!stop.get())a.error(err);},stop);
        });
    }
    static List<String> wrap(String text,float size){
        Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);paint.setTextSize(size);List<String> lines=new ArrayList<>();
        for(String raw:text.replace('\r','\n').split("\n")){
            String left=raw.trim().replaceAll("\\s+"," ");
            while(!left.isEmpty()){
                int n=paint.breakText(left,true,445,null);
                if(n<=0)n=Character.charCount(left.codePointAt(0));
                if(n<left.length()){
                    if(Character.isHighSurrogate(left.charAt(n-1)))n--;
                    int k=left.lastIndexOf(' ',n);if(k>0)n=k;
                }
                n=Math.max(n,Character.charCount(left.codePointAt(0)));
                lines.add(left.substring(0,n));left=left.substring(n).trim();
            }
        }
        return lines;
    }
    static class Sheet {
        final List<Leaf> pages=new ArrayList<>();Leaf p;float y;
        void page(boolean answers)throws IOException{
            if(pages.size()>=500)throw new IOException("Use fewer cards for this worksheet.");
            p=blank();pages.add(p);
            p.marks.add(MainActivity.sampleLine("F I L E R     /     S T U D Y",46,36,10,0xff08724e));
            p.marks.add(MainActivity.sampleLine(answers?"Answer key":"Practice questions",45,56,26,0xff102b22));
            p.marks.add(MainActivity.rule(46,102,549,102,0xff238262));
            p.marks.add(MainActivity.sampleLine("Filer     /     "+pages.size(),46,802,10,0xff546860));y=122;
        }
        void block(int index,Card c,boolean answers)throws IOException{
            List<String> lines=wrap(answers?c.answer:c.question,14);
            if(y+Math.min(650,lines.size()*20+(answers?55:124))>782)page(answers);
            String label=(answers?"ANSWER  ":"QUESTION  ")+index+"      /      SOURCE PAGE  "+(c.origin.page+1);
            p.marks.add(MainActivity.sampleLine(label,46,y,10,0xff08724e));y+=23;
            for(String line:lines){
                if(y+20>777){page(answers);p.marks.add(MainActivity.sampleLine(label+"   (continued)",46,y,10,0xff08724e));y+=23;}
                p.marks.add(MainActivity.sampleLine(line,46,y,14,0xff182820));y+=20;
            }
            if(!answers)for(int i=0;i<3;i++){
                y+=24;p.marks.add(MainActivity.rule(46,y,549,y,0xff9eafa6));
            }
            y+=25;
        }
    }
    static File worksheet(Book b,List<Card> cards,boolean answers,AtomicBoolean stop)throws IOException{
        if(b.locked||PdfTools.hasRedaction(b.state.pages)||cards.isEmpty())throw new IOException("Choose study cards from an unprotected PDF without redactions.");
        Sheet sheet=new Sheet();
        for(int pass=0;pass<(answers?2:1);pass++){
            sheet.page(pass==1);int number=0;
            for(Card c:cards){
                if(stop.get())throw new InterruptedIOException();
                sheet.block(++number,c,pass==1);
            }
        }
        return b.export(sheet.pages);
    }
}
