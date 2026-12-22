package com.pliplip.companion;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.widget.*;
import android.view.View;
import android.graphics.Color;
import android.net.Uri;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.*;
import java.util.concurrent.Executors;
import java.util.concurrent.ExecutorService;

public class MainActivity extends Activity {
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private TextView status; private EditText url; private CheckBox permission;
    private Button start, save; private File output;
    private File receiptQueue(){return new File(getFilesDir(),"completion-receipts");}
    private static void validateMedia(File file) throws IOException {
        if(!file.isFile()||file.length()<=0)throw new IOException("Empty output");
        MediaExtractor extractor=new MediaExtractor();
        try {
            extractor.setDataSource(file.getAbsolutePath()); boolean video=false,audio=false;
            for(int i=0;i<extractor.getTrackCount();i++){String mime=extractor.getTrackFormat(i).getString(MediaFormat.KEY_MIME);if(mime!=null){video|=mime.startsWith("video/");audio|=mime.startsWith("audio/");}}
            if(!video||!audio)throw new IOException("Missing media tracks");
        }finally{extractor.release();}
    }
    @Override public void onCreate(Bundle b) {
        super.onCreate(b);
        LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);
        l.setPadding(24,40,24,24);l.setBackgroundColor(Color.WHITE);
        TextView title=new TextView(this);title.setText("PLIPLIP");title.setTextSize(34);title.setTextColor(Color.BLACK);l.addView(title);
        TextView note=new TextView(this);note.setText("Android beta · progressive MP4 only. Anonymous completion receipt; no video or URL is sent to PLIPLIP.");l.addView(note);
        url=new EditText(this);url.setHint("https://www.youtube.com/…");url.setSingleLine(true);url.setInputType(17);l.addView(url);
        permission=new CheckBox(this);permission.setText("I own this video or have permission to download it.");l.addView(permission);
        start=new Button(this);start.setText("Download");start.setEnabled(false);l.addView(start);
        save=new Button(this);save.setText("Save video");save.setVisibility(View.GONE);l.addView(save);
        status=new TextView(this);status.setText("Starting local Python…");l.addView(status);
        setContentView(l);
        worker.submit(()->{try{
            if(!Python.isStarted())Python.start(new AndroidPlatform(this));
            String v=Python.getInstance().getModule("local_engine").callAttr("self_test").toString();
            runOnUiThread(()->{status.setText(v);start.setEnabled(true);});
            try{Python.getInstance().getModule("completion_report").callAttr("flush",receiptQueue().getAbsolutePath());}catch(Exception ignored){}
        }catch(Exception e){android.util.Log.e("PLIPLIP_PYTHON", "Local Python initialization failed", e);runOnUiThread(()->status.setText("Local engine unavailable"));}});
        start.setOnClickListener(v->{
            if(!permission.isChecked()){status.setText("Confirm download permission.");return;}
            String link=url.getText().toString().trim();start.setEnabled(false);save.setVisibility(View.GONE);status.setText("Preparing…");
            worker.submit(()->{
                try{
                    File dir=new File(getCacheDir(),"download-"+System.nanoTime());
                    PyObject reporter=Python.getInstance().getModule("completion_report"),receipt=null;
                    try{receipt=reporter.callAttr("begin");}catch(Exception ignored){}
                    String file=Python.getInstance().getModule("local_engine").callAttr("download",link,dir.getAbsolutePath(),new Progress()).toString();
                    output=new File(file);validateMedia(output);
                    try{if(receipt!=null)reporter.callAttr("record",receiptQueue().getAbsolutePath(),receipt);}catch(Exception ignored){}
                    runOnUiThread(()->{status.setText("100% · MP4 ready");save.setVisibility(View.VISIBLE);start.setEnabled(true);});
                    try{reporter.callAttr("flush",receiptQueue().getAbsolutePath());}catch(Exception ignored){}
                }catch(Exception e){runOnUiThread(()->{status.setText("Download unavailable or source refused access. No retry bypass.");start.setEnabled(true);});}
            });
        });
        save.setOnClickListener(v->{Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT);i.setType("video/mp4");i.addCategory(Intent.CATEGORY_OPENABLE);i.putExtra(Intent.EXTRA_TITLE,"PLIPLIP-video.mp4");startActivityForResult(i,1);});
    }
    public class Progress {public void update(int value){runOnUiThread(()->status.setText(value+"%"));}}
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request!=1||result!=RESULT_OK||data==null||output==null)return;
        Uri uri=data.getData();File src=output;
        worker.submit(()->{try(InputStream in=new FileInputStream(src);OutputStream out=getContentResolver().openOutputStream(uri)){
            if(out==null)throw new IOException("Missing destination");byte[] b=new byte[65536];int n;while((n=in.read(b))!=-1)out.write(b,0,n);
            runOnUiThread(()->status.setText("File saved"));
        }catch(IOException e){runOnUiThread(()->status.setText("Unable to save file"));}});
    }
}
