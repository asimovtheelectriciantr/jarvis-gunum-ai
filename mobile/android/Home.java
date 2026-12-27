package org.jarvis.personal;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.content.Intent;
import android.content.ActivityNotFoundException;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.text.InputType;
import android.view.View;
import android.widget.*;

public final class Home extends Activity {
    private LinearLayout box;
    private int dp(int n) { return (int)(getResources().getDisplayMetrics().density*n); }
    private TextView label(String s, int size, int color, boolean bold) {
        TextView v = new TextView(this);
        v.setText(s); v.setTextSize(size); v.setTextColor(color);
        if(bold) v.setTypeface(Typeface.DEFAULT_BOLD);
        v.setPadding(0,dp(10),0,dp(10)); box.addView(v);
        return v;
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        final SharedPreferences prefs = getSharedPreferences("server",MODE_PRIVATE);
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.rgb(7,18,31));
        box = new LinearLayout(this); box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(24),dp(64),dp(24),dp(40)); scroll.addView(box);
        final int cyan=Color.rgb(94,221,255), muted=Color.rgb(183,204,222);
        label("J . A . R . V . I . S    /    MOBİL",14,cyan,true);
        label("Günüme bağlan",30,Color.WHITE,true);
        label("Bilgisayarındaki hatırlatıcılarını ve günlük özetini güvenli tarayıcı sekmesinde görüntüle.",16,muted,false);
        label("Kendi sunucunun alan adı",14,cyan,true);
        final EditText input=new EditText(this);
        input.setHint("asistan.example.com"); input.setSingleLine(true);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setText(prefs.getString("host","")); box.addView(input);
        Button go=new Button(this); go.setText("Sunucuya bağlan"); go.setAllCaps(false);
        go.setBackgroundTintList(android.content.res.ColorStateList.valueOf(cyan));
        go.setTextColor(Color.rgb(4,17,32));box.addView(go);
        go.setOnClickListener(v -> {
            String url=Address.parse(input.getText().toString());
            if(url==null){ input.setError("Yalnızca kendi alan adını gir. Yol, port ve bağlantı ekleme.");return; }
            new AlertDialog.Builder(this).setTitle("Adresi doğrula")
                .setMessage(url+"\n\nBu adresi sen yönetiyorsan devam et. Oturum ve eşleştirme tarayıcıda yapılır.")
                .setNegativeButton("Vazgeç",null).setPositiveButton("Aç",(dialog,which)->{
                    Uri uri=Uri.parse(url);
                    Intent browse=new Intent(Intent.ACTION_VIEW,uri);
                    browse.addCategory(Intent.CATEGORY_BROWSABLE);
                    Bundle custom=new Bundle();custom.putBinder("android.support.customtabs.extra.SESSION",null);
                    browse.putExtras(custom);
                    browse.putExtra("android.support.customtabs.extra.TOOLBAR_COLOR",Color.rgb(7,18,31));
                    try {
                        startActivity(browse);
                        prefs.edit().putString("host",uri.getHost()).apply();
                    } catch(ActivityNotFoundException e) {
                        input.setError("HTTPS destekleyen bir tarayıcı bulunamadı.");
                    }
                }).show();
        });
        label("İlk bağlantı",17,Color.WHITE,true);
        label("1. Bilgisayarda JARVIS açık kalmalı.\n2. Access oturumunu kendi adresinde aç.\n3. Kurulum bölümünden üretilen 6 haneli sahip kodunu gir.",15,muted,false);
        Button forget=new Button(this);forget.setText("Kayıtlı adresi unut");forget.setAllCaps(false);
        forget.setOnClickListener(v->{prefs.edit().clear().apply();input.setText("");});box.addView(forget);
        label("Adresin silinmesi oturumu kapatmaz. Eşleşmeyi JARVIS’te Kurulum → Telefon bölümünden kaldırabilirsin.",13,muted,false);
        setContentView(scroll);
    }
}