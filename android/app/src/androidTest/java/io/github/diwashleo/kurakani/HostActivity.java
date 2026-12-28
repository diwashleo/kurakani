package io.github.diwashleo.kurakani;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputType;
import android.text.SpannableString;
import android.text.TextWatcher;
import android.text.style.StyleSpan;
import android.util.Log;
import android.view.WindowInsets;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.widget.LinearLayout;
import java.util.HashMap;
import java.util.Map;
import java.util.Random;

/** Runs as another app. In Java, because the test APK has no Kotlin library of its own. */
public class HostActivity extends Activity {
    private static final String TAG = "Host";
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Map<String, EditText> fields = new HashMap<>();
    private final Random random = new Random(7);
    private LinearLayout page;
    private int seen;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setFitsSystemWindows(true);
        page.setPadding(40, 160, 40, 40);
        int text = InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS;
        add("message", "Message", "", text).requestFocus();
        EditText middle = add("middle", "Middle", "Hello world", text);
        middle.setOnFocusChangeListener((view, focused) -> middle.post(() -> middle.setSelection(5)));
        EditText selected = add("selected", "Selected", "one two three", text);
        selected.setOnFocusChangeListener((view, focused) -> selected.post(() -> selected.setSelection(4, 7)));
        EditText bold = add("bold", "Bold", "", text);
        SpannableString formatted = new SpannableString("bold");
        formatted.setSpan(new StyleSpan(Typeface.BOLD), 0, 4, 0);
        bold.setText(formatted);
        bold.setOnFocusChangeListener((view, focused) -> bold.post(() -> bold.setSelection(4)));
        add("password", "Secret", "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        add("pin", "Enter your PIN", "", InputType.TYPE_CLASS_NUMBER);
        setContentView(page);
        obey(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        obey(intent);
    }

    /** What android/stress.py asks for. */
    private void obey(Intent intent) {
        String field = intent.getStringExtra("focus");
        if (field != null) main.postDelayed(() -> open(field, 30), 150);
        if (intent.hasExtra("hide")) keyboard("message", false);
        int times = intent.getIntExtra("flicker", 0);
        if (times > 0) main.postDelayed(() -> flicker(1, times), 1000);
        int freeze = intent.getIntExtra("freeze", 0);
        if (freeze > 0) {
            // Like a slow app on a cheap phone, which does not answer for a while.
            main.postDelayed(() -> {
                Log.i(TAG, "frozen");
                fields.get("middle").requestFocus();
                try {
                    Thread.sleep(freeze);
                } catch (InterruptedException ignored) {
                }
                Log.i(TAG, "awake");
            }, 100);
        }
    }

    /** Until it is there: Android ignores it as long as the window is not ready. */
    private void open(String name, int tries) {
        if (hasWindowFocus()) keyboard(name, true);
        main.postDelayed(() -> {
            WindowInsets now = page.getRootWindowInsets();
            boolean there = now != null && now.isVisible(WindowInsets.Type.ime());
            if (!there && tries > 0) open(name, tries - 1);
        }, 400);
    }

    private void keyboard(String name, boolean open) {
        EditText field = fields.get(name);
        InputMethodManager keyboard = getSystemService(InputMethodManager.class);
        if (open) {
            if (name.equals("message")) field.setText("");
            field.requestFocus();
            keyboard.showSoftInput(field, 0);
        } else {
            keyboard.hideSoftInputFromWindow(page.getWindowToken(), 0);
        }
    }

    /** Opens and closes the keyboard, sometimes faster than it can move. */
    private void flicker(int i, int times) {
        String[] names = {"message", "middle", "selected", "bold", "password"};
        WindowInsets now = page.getRootWindowInsets();
        if (now != null && now.isVisible(WindowInsets.Type.ime())) seen++;
        keyboard(names[i % names.length], true);
        main.postDelayed(() -> {
            WindowInsets then = page.getRootWindowInsets();
            if (then != null && then.isVisible(WindowInsets.Type.ime())) seen++;
            keyboard(names[i % names.length], false);
            if (i % 25 == 0 || i == times) Log.i(TAG, "flicker " + i + " open " + seen);
            if (i < times) main.postDelayed(() -> flicker(i + 1, times), 30 + random.nextInt(300));
        }, 30 + random.nextInt(500));
    }

    private EditText add(String name, String hint, String content, int type) {
        EditText field = new EditText(this);
        field.setContentDescription(name);
        field.setHint(hint);
        field.setInputType(type);
        field.setText(content);
        field.setImeOptions(EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        page.addView(field);
        fields.put(name, field);
        field.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence text, int start, int count, int after) {}

            @Override public void onTextChanged(CharSequence text, int start, int before, int count) {
                if (count > before + 1) Log.i(TAG, "typed " + name);
            }

            @Override public void afterTextChanged(Editable text) {}
        });
        return field;
    }
}
